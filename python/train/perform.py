"""表演模型：情绪 / 强度 / 文本 (+随机) → 每个音的 时长、音高控制点、响度控制点。

一声“哦津津”= 5 个音 (o j in j in)，“津津”= 4 个（没有 o）。每个音 8 个数：
  log 时长、4 个音高点（半音，相对 A4）、3 个响度点（dB）。共 40 个数——就是编辑器里能拖的点。
模型是一个很小的条件 VAE（几万参数），在浏览器里跑也就是几次矩阵乘法。

python python/train/perform.py         训练 + 生成试听页 voice_data/model/samples/perform.html
"""
import html, json, math, random
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
import torch.nn as nn
import torch.nn.functional as F

ROOT = Path(__file__).resolve().parents[2]
PD = ROOT / "voice_data" / "model" / "perf"
OUT = ROOT / "voice_data" / "model" / "samples"
UNITS = ["o", "j", "in", "j", "in"]       # 津津 = 后 4 个
F0_PTS = [0.1, 0.37, 0.63, 0.9]
LD_PTS = [0.15, 0.5, 0.85]
PER = 1 + len(F0_PTS) + len(LD_PTS)
DIM = PER * len(UNITS)
PHONES = ["sil", "o", "j", "in"]
MAIN_MOODS = ["开心", "撒娇", "享受", "委屈", "惊讶", "生气", "疑问"]


def semi(f):
    return 12 * np.log2(np.maximum(f, 50) / 440)


def hz(s):
    return 440 * 2 ** (np.asarray(s) / 12)


def extract(it):
    """录音 → 40 维控制向量 + 掩码（津津没有 o）"""
    x = np.zeros(DIM, np.float32)
    m = np.zeros(DIM, np.float32)
    real = [k for k, p in enumerate(it["states"]) if p != "sil"]
    off = 0 if it["text"] == "哦津津" else 1
    for i, k in enumerate(real):
        fr = np.flatnonzero(it["unit"] == k)
        if len(fr) == 0:
            continue
        u = i + off
        n = len(fr)
        x[u * PER] = math.log(n)
        for j, q in enumerate(F0_PTS):
            c = fr[min(n - 1, int(q * n))]
            lo, hi = max(fr[0], c - 1), min(fr[-1], c + 1)
            x[u * PER + 1 + j] = np.median(semi(it["f0"][lo:hi + 1]))
        for j, q in enumerate(LD_PTS):
            c = fr[min(n - 1, int(q * n))]
            lo, hi = max(fr[0], c - 1), min(fr[-1], c + 1)
            x[u * PER + 1 + len(F0_PTS) + j] = np.mean(it["loud"][lo:hi + 1])
        m[u * PER:(u + 1) * PER] = 1
    return x, m


def to_frames(x, text, lead=3, tail=4):
    """40 维控制向量 → 逐帧 (phone, unit, f0, loud)。控制点之间用平滑插值。"""
    us = range(len(UNITS)) if text == "哦津津" else range(1, len(UNITS))
    ph, un, tpos, f0k, ldk = [], [], [], [], []
    t0 = lead
    f0_t, f0_v, ld_t, ld_v = [], [], [], []
    for k, u in enumerate(us):
        n = max(2, int(round(math.exp(x[u * PER]))))
        ph += [PHONES.index(UNITS[u])] * n
        un += [k + 1] * n
        for j, q in enumerate(F0_PTS):
            f0_t.append(t0 + q * n)
            f0_v.append(x[u * PER + 1 + j])
        for j, q in enumerate(LD_PTS):
            ld_t.append(t0 + q * n)
            ld_v.append(x[u * PER + 1 + len(F0_PTS) + j])
        t0 += n
    T = t0 + tail
    t = np.arange(T) + 0.5
    from scipy.interpolate import PchipInterpolator
    f0 = PchipInterpolator(f0_t, f0_v, extrapolate=True)(np.clip(t, f0_t[0], f0_t[-1]))
    ld = PchipInterpolator(ld_t, ld_v, extrapolate=True)(np.clip(t, ld_t[0], ld_t[-1]))
    # 首尾静音段：响度渐弱
    ld[:lead] = ld[lead] - 30 * (1 - np.arange(lead) / lead)
    ld[T - tail:] = ld[T - tail - 1] - 30 * (np.arange(1, tail + 1) / tail)
    phone = np.array([0] * lead + ph + [0] * tail)
    unit = np.array([0] * lead + un + [len(us) + 1] * tail)
    return phone, unit, hz(f0).astype(np.float32), ld.astype(np.float32)


def cond_of(moods, intensity, text, mood_list):
    v = np.zeros(len(mood_list) + 2, np.float32)
    for i, m in enumerate(moods):
        if m in mood_list:
            v[mood_list.index(m)] = max(v[mood_list.index(m)], 1.0 if i == 0 else 0.5)
    v[-2] = intensity - 2
    v[-1] = 1.0 if text == "哦津津" else 0.0
    return v


class CVAE(nn.Module):
    def __init__(self, cdim, z=6, h=128):
        super().__init__()
        self.enc = nn.Sequential(nn.Linear(DIM * 2 + cdim, h), nn.SiLU(), nn.Dropout(0.1), nn.Linear(h, h), nn.SiLU(),
                                 nn.Linear(h, z * 2))
        self.dec = nn.Sequential(nn.Linear(z + cdim, h), nn.SiLU(), nn.Dropout(0.1), nn.Linear(h, h), nn.SiLU(),
                                 nn.Linear(h, DIM))
        self.z = z

    def forward(self, x, m, c):
        mu, lv = self.enc(torch.cat([x * m, m, c], -1)).chunk(2, -1)
        z = mu + torch.randn_like(mu) * torch.exp(0.5 * lv)
        return self.dec(torch.cat([z, c], -1)), mu, lv

    def sample(self, c, temp=1.0, gen=None):
        z = torch.randn(c.shape[0], self.z, generator=gen) * temp
        return self.dec(torch.cat([z, c], -1))


def train_cvae(X, M, C, steps=6000):
    torch.manual_seed(0)
    model = CVAE(C.shape[1])
    opt = torch.optim.AdamW(model.parameters(), lr=2e-3, weight_decay=1e-3)
    for s in range(1, steps + 1):
        idx = torch.randint(0, len(X), (64,))
        x, m, c = X[idx], M[idx], C[idx]
        rec, mu, lv = model(x, m, c)
        rl = ((rec - x) ** 2 * m).sum() / m.sum()
        kl = (-0.5 * (1 + lv - mu ** 2 - lv.exp())).mean(0)
        kl = torch.clamp(kl, min=0.05).sum()  # free bits：每维至少用一点，防止 z 被忽略
        beta = min(1.0, s / 2000) * 0.02
        loss = rl + beta * kl
        opt.zero_grad()
        loss.backward()
        opt.step()
        if s % 1000 == 0:
            print(f"  step {s}: 重建 {rl.item():.3f}  KL {kl.item():.2f}", flush=True)
    return model.eval()


def svg_curve(phone, f0, loud, w=190, h=46):
    T = len(f0)
    s = semi(f0)
    lo, hi = -3, 12   # 半音范围（约 370–880 Hz）
    pts = " ".join(f"{i / (T - 1) * w:.1f},{h - (np.clip(v, lo, hi) - lo) / (hi - lo) * h:.1f}" for i, v in enumerate(s))
    lpts = " ".join(f"{i / (T - 1) * w:.1f},{h - np.clip((v + 45) / 30, 0, 1) * h:.1f}" for i, v in enumerate(loud))
    col = {0: "#333", 1: "#e66", 2: "#6c6", 3: "#69f"}
    bars, i = "", 0
    while i < T:
        j = i
        while j < T and phone[j] == phone[i]:
            j += 1
        bars += f'<rect x="{i / T * w:.1f}" y="{h - 3}" width="{(j - i) / T * w:.1f}" height="3" fill="{col[int(phone[i])]}"/>'
        i = j
    return (f'<svg width="{w}" height="{h}" style="background:#0d0f13;display:block">{bars}'
            f'<polyline points="{lpts}" fill="none" stroke="#555" stroke-width="1"/>'
            f'<polyline points="{pts}" fill="none" stroke="#fd6" stroke-width="1.6"/></svg>')


def main():
    from ddsp import SR, Renderer
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    d = torch.load(PD / "feats.pt", weights_only=False)
    items = d["items"]
    mood_list = sorted({m for it in items for m in it["moods"]})
    X, M, C = [], [], []
    for it in items:
        x, m = extract(it)
        X.append(x)
        M.append(m)
        C.append(cond_of(it["moods"], it["intensity"], it["text"], mood_list))
    X, M, C = map(lambda a: torch.tensor(np.stack(a)), (X, M, C))
    # 标准化（只用有效位置）
    mu = (X * M).sum(0) / M.sum(0).clamp(min=1)
    sd = (((X - mu) ** 2 * M).sum(0) / M.sum(0).clamp(min=1)).sqrt().clamp(min=1e-3)
    Xn = (X - mu) / sd
    print(f"{len(X)} 条，每条 {DIM} 个数，情绪 {mood_list}", flush=True)
    model = train_cvae(Xn, M, C)
    torch.save(dict(model=model.state_dict(), mu=mu, sd=sd, moods=mood_list, cdim=C.shape[1]), PD / "perform.pt")

    ren = Renderer().to(dev).eval()
    import sys
    ren.load_state_dict(torch.load(PD / (sys.argv[1] if len(sys.argv) > 1 else "renderer_12000.pt"), weights_only=False)["model"])
    from train_ddsp import unit_pos
    d_out = OUT / "perform"
    d_out.mkdir(parents=True, exist_ok=True)

    def render(x, text, name):
        phone, unit, f0, loud = to_frames(x, text)
        t = lambda a, dt=torch.float32: torch.tensor(np.asarray(a), dtype=dt, device=dev)[None]
        with torch.no_grad():
            y = ren(t(phone, torch.long), t(unit_pos(unit)), t(f0), t(loud), noise_seed=0)[0].cpu().numpy()
        sf.write(d_out / name, np.clip(y, -1, 1), SR)
        return svg_curve(phone, f0, loud)

    # 真实数据之间最近距离（标准化后），用来判断生成的是不是在背
    Xa, Ma = Xn.numpy(), M.numpy()

    def nearest(v, mask, skip=None):
        best = (1e9, None)
        for i in range(len(Xa)):
            if i == skip:
                continue
            mm = mask * Ma[i]
            if mm.sum() == 0:
                continue
            dd = np.sqrt((((v - Xa[i]) ** 2) * mm).sum() / mm.sum())
            best = min(best, (dd, items[i]["id"]))
        return best
    base = np.median([nearest(Xa[i], Ma[i], skip=i)[0] for i in range(0, len(Xa), 3)])

    sections = []
    # 1) 控制点还原：只用 40 个数重建原片
    rows = []
    for it in items[::40][:6]:
        x, m = extract(it)
        sf.write(d_out / f"{it['id']}_orig.wav", it["wav"], SR)
        rows.append((f"{it['id']} · {'/'.join(it['moods'])}",
                     [("原片", f"perform/{it['id']}_orig.wav", ""),
                      ("只用 40 个控制点还原", f"perform/{it['id']}_ctrl.wav", render(x, it["text"], f"{it['id']}_ctrl.wav"))]))
    sections.append(("控制点还原（检查 40 个数够不够描述一声）", rows))
    # 2) 生成：每种情绪 × 文本，4 条
    g = torch.Generator().manual_seed(7)
    rows = []
    for text in ["哦津津", "津津"]:
        for mood in MAIN_MOODS:
            c = torch.tensor(cond_of([mood], 3, text, mood_list))[None].repeat(4, 1)
            with torch.no_grad():
                xs = (model.sample(c, 1.0, g) * sd + mu).numpy()
            mask = np.ones(DIM, np.float32)
            if text == "津津":
                mask[:PER] = 0
            cells = []
            for k, x in enumerate(xs):
                nm = f"{mood}_{text}_{k}.wav"
                svg = render(x, text, nm)
                dd, rid = nearest((x - mu.numpy()) / sd.numpy(), mask)
                cells.append((f"最像 {rid} · {dd:.2f}", f"perform/{nm}", svg))
            rows.append((f"{mood} · {text} · 强", cells))
        print("生成完成", text, flush=True)
    sections.append((f"生成（每个条件 4 条；数字=离最像的真实录音多远，真实录音互相最近距离中位数 {base:.2f}）", rows))
    # 3) 强度
    rows = []
    for mood in ["开心", "撒娇"]:
        for inten, nm in [(1, "轻"), (2, "中"), (3, "强")]:
            c = torch.tensor(cond_of([mood], inten, "哦津津", mood_list))[None].repeat(3, 1)
            with torch.no_grad():
                xs = (model.sample(c, 1.0, torch.Generator().manual_seed(11)) * sd + mu).numpy()
            rows.append((f"{mood} · {nm}", [("", f"perform/{mood}_{inten}_{k}.wav", render(x, "哦津津", f"{mood}_{inten}_{k}.wav"))
                                            for k, x in enumerate(xs)]))
    sections.append(("强度对比（同样的随机种子）", rows))

    au = lambda s: f'<audio controls preload="none" src="{html.escape(s)}"></audio>'
    p = ["""<!doctype html><meta charset="utf-8"><title>表演模型 + DDSP</title>
<style>body{font:14px system-ui;background:#16181d;color:#ddd;margin:24px}h2{font-size:15px;color:#9cf;margin-top:26px}
table{border-collapse:collapse}td{padding:5px 8px;border-bottom:1px solid #2a2d35;vertical-align:top}
td.l{color:#fc9;white-space:nowrap;font-size:13px}.n{font-size:11px;color:#888}audio{height:28px;width:190px}</style>
<h1>表演模型 → DDSP 发声器</h1><p class="n">小图：黄线 = 音高，灰线 = 响度，底部色条 = 音素（红 o，绿 j，蓝 in）。</p>"""]
    for title, rows in sections:
        p.append(f"<h2>{html.escape(title)}</h2><table>")
        for label, cells in rows:
            p.append(f'<tr><td class="l">{html.escape(label)}</td>' + "".join(
                f'<td><div class="n">{html.escape(n)}</div>{svg}{au(s)}</td>' for n, s, svg in cells) + "</tr>")
        p.append("</table>")
    (OUT / "perform.html").write_text("\n".join(p), encoding="utf-8")
    print("完成：", OUT / "perform.html")


if __name__ == "__main__":
    main()
