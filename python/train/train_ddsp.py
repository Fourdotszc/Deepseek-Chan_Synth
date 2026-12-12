"""训练 DDSP 发声器：python python/train/train_ddsp.py [--steps 12000]
留 12 条不参与训练，用来听“没见过的录音”能还原到什么程度。"""
import argparse, random, time
from pathlib import Path

import numpy as np
import soundfile as sf
import torch

from ddsp import HOP, SR, Renderer, mss_loss

ROOT = Path(__file__).resolve().parents[2]
PD = ROOT / "voice_data" / "model" / "perf"


def unit_pos(unit):
    """每帧在所属音素里的相对位置 0~1"""
    pos = np.zeros(len(unit), np.float32)
    for k in np.unique(unit):
        fr = np.flatnonzero(unit == k)
        pos[fr] = (np.arange(len(fr)) + 0.5) / len(fr)
    return pos


def load():
    d = torch.load(PD / "feats.pt", weights_only=False)
    items = [it for it in d["items"] if it["quality"] not in ("有背景音", "有杂音")]
    for it in items:
        it["pos"] = unit_pos(it["unit"])
        T = len(it["phone"])
        w = np.zeros(T * HOP, np.float32)
        n = min(len(it["wav"]), T * HOP)
        w[:n] = it["wav"][:n]
        it["wav_t"] = w
    random.Random(0).shuffle(items)
    return items[12:], items[:12]


def to_batch(its, dev, seg=None):
    B = len(its)
    if seg is None:
        seg = max(len(it["phone"]) for it in its)
    P = torch.zeros(B, seg, dtype=torch.long)
    Q = torch.zeros(B, seg)
    F0 = torch.full((B, seg), 400.0)
    L = torch.full((B, seg), -80.0)
    W = torch.zeros(B, seg * HOP)
    for b, it in enumerate(its):
        T = len(it["phone"])
        o = random.randint(0, T - seg) if T > seg else 0
        n = min(seg, T - o)
        P[b, :n] = torch.from_numpy(it["phone"][o:o + n])
        Q[b, :n] = torch.from_numpy(it["pos"][o:o + n])
        F0[b, :n] = torch.from_numpy(it["f0"][o:o + n])
        F0[b, n:] = F0[b, n - 1]
        L[b, :n] = torch.from_numpy(it["loud"][o:o + n])
        W[b, :n * HOP] = torch.from_numpy(it["wav_t"][o * HOP:(o + n) * HOP])
    return [z.to(dev) for z in (P, Q, F0, L, W)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", type=int, default=12000)   # 发布的模型就是 12000 步
    ap.add_argument("--batch", type=int, default=16)
    args = ap.parse_args()
    random.seed(0)
    torch.manual_seed(0)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    train, val = load()
    print(f"训练 {len(train)} 条，验证 {len(val)} 条", flush=True)
    model = Renderer().to(dev)
    print(f"参数量 {sum(p.numel() for p in model.parameters()) / 1e3:.0f}K", flush=True)
    opt = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, 1e-3, total_steps=args.steps, pct_start=0.05)

    def val_loss(its=None):
        model.eval()
        with torch.no_grad():
            ls = []
            for it in (its or val):
                P, Q, F0, L, W = to_batch([it], dev)
                ls.append(mss_loss(model(P, Q, F0, L, noise_seed=0), W).item())
        model.train()
        return float(np.mean(ls))

    t0, run, best = time.time(), None, 1e9
    for step in range(1, args.steps + 1):
        P, Q, F0, L, W = to_batch(random.sample(train, args.batch), dev, seg=64)
        y = model(P, Q, F0, L)
        loss = mss_loss(y, W)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
        opt.step()
        sched.step()
        run = loss.item() if run is None else 0.98 * run + 0.02 * loss.item()
        if step % 500 == 0:
            v = val_loss()
            el = time.time() - t0
            vt = val_loss(train[:12])
            msg = f"step {step}/{args.steps}  训练片段 {run:.3f}  训练整段 {vt:.3f}  验证整段 {v:.3f}  {el / 60:.1f} 分钟，剩 {el / step * (args.steps - step) / 60:.1f} 分钟"
            if v < best:
                best = v
                torch.save(dict(model=model.state_dict(), step=step, val=v), PD / "renderer.pt")
                msg += "  已保存(最佳)"
            if step in (3000, 6000) or step == args.steps:
                torch.save(dict(model=model.state_dict(), step=step, val=v), PD / f"renderer_{step}.pt")
                msg += f"  已存 renderer_{step}.pt"
            print(msg, flush=True)


if __name__ == "__main__":
    main()
