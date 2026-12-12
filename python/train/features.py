"""拆开做的第一步：从每条录音提取逐帧的 音高 / 响度 / 有声概率，并自动对齐 o / j / in。

输出 voice_data/model/perf/feats.pt：每条一个 dict
  id, wav(24k, 响度已统一), f0(Hz, 无声处插值), vprob, loud(dB), phone(每帧音素编号), meta(情绪等)
对齐用左到右 HMM：每种音素一个高斯（MFCC 等特征），先均匀切分，再反复 Viterbi 重新对齐。
"""
import csv
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
import torch

ROOT = Path(__file__).resolve().parents[2]
DS = ROOT / "voice_data" / "dataset"
OUT = ROOT / "voice_data" / "model" / "perf"
SR, HOP, WIN = 24000, 240, 1024        # 10 ms 一帧
PHONES = ["sil", "o", "j", "in"]
SEQ = {"哦津津": ["o", "j", "in", "j", "in"], "津津": ["j", "in", "j", "in"]}
MIN_DUR = {"sil": 1, "o": 4, "j": 2, "in": 4}
NSUB = {"sil": 1, "o": 3, "j": 3, "in": 3}
SUBS = [f"{p}{k}" for p in PHONES for k in range(NSUB[p])]


def a_weighted_loudness(y):
    S = np.abs(librosa.stft(y, n_fft=WIN, hop_length=HOP, center=True)) ** 2
    f = librosa.fft_frequencies(sr=SR, n_fft=WIN)
    aw = librosa.A_weighting(f, min_db=-80)
    p = (S * (10 ** (aw / 10))[:, None]).mean(0)
    return 10 * np.log10(p + 1e-10)


def frame_feats(y):
    mf = librosa.feature.mfcc(y=y, sr=SR, n_mfcc=13, n_fft=WIN, hop_length=HOP)
    mb = librosa.power_to_db(librosa.feature.melspectrogram(y=y, sr=SR, n_fft=WIN, hop_length=HOP, n_mels=20, fmax=10000))
    mb = mb - mb.max()
    mf = np.concatenate([mf, np.maximum(mb, -60) / 6], 0)
    d = librosa.feature.delta(mf, width=5)
    S = np.abs(librosa.stft(y, n_fft=WIN, hop_length=HOP)) ** 2
    f = librosa.fft_frequencies(sr=SR, n_fft=WIN)
    hf = 10 * np.log10(S[f > 3500].sum(0) / (S.sum(0) + 1e-10) + 1e-6)
    return mf, d, hf


def viterbi(ll, states):
    """ll: [T, len(SUBS)] 每个子状态的对数似然；states: 音素序列（首尾是可跳过的 sil）。
    每个音素展开成 NSUB 个子状态，只能停留或前进。返回 (每帧属于第几个音素, 每帧的子状态编号)。"""
    sub, owner = [], []
    for k, p in enumerate(states):
        for j in range(NSUB[p]):
            sub.append(SUBS.index(f"{p}{j}"))
            owner.append(k)
    sub, owner = np.array(sub), np.array(owner)
    S, T = len(sub), ll.shape[0]
    NEG = -1e18
    dp = np.full((T, S), NEG)
    bp = np.zeros((T, S), dtype=np.int32)
    first_real = NSUB["sil"]
    dp[0, 0] = ll[0, sub[0]]
    dp[0, first_real] = ll[0, sub[first_real]]
    idx = np.arange(S)
    for t in range(1, T):
        stay = dp[t - 1]
        adv = np.r_[NEG, dp[t - 1, :-1]]
        best = np.maximum(stay, adv)
        arg = np.where(adv > stay, idx - 1, idx)
        if dp[t - 1, 0] > best[first_real]:  # 跳过开头 sil
            best[first_real], arg[first_real] = dp[t - 1, 0], 0
        dp[t] = best + ll[t, sub]
        bp[t] = arg
    end_real = S - NSUB["sil"] - 1  # 也可以跳过结尾 sil
    s = S - 1 if dp[T - 1, S - 1] > dp[T - 1, end_real] else end_real
    po, ps = np.zeros(T, dtype=np.int64), np.zeros(T, dtype=np.int64)
    for t in range(T - 1, -1, -1):
        po[t], ps[t] = owner[s], sub[s]
        s = bp[t, s]
    return po, ps


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows = list(csv.DictReader(open(DS / "metadata.csv", encoding="utf-8-sig")))
    items = []
    for i, r in enumerate(rows):
        y, sr = sf.read(DS / r["file"], dtype="float32")
        if y.ndim > 1:
            y = y.mean(1)
        y = librosa.resample(y, orig_sr=sr, target_sr=SR)
        f0, vflag, vprob = librosa.pyin(y, fmin=150, fmax=1600, sr=SR, frame_length=WIN, hop_length=HOP)
        loud = a_weighted_loudness(y)
        # 统一响度：有声帧的平均响度对齐到同一水平（整体音量交给游戏按强度调）
        act = loud > loud.max() - 25
        g = 10 ** ((-20 - loud[act].mean()) / 20)
        y = np.clip(y * g, -1, 1)
        loud = loud + 20 * np.log10(g)
        mf, d, hf = frame_feats(y)
        T = min(len(f0), mf.shape[1], len(loud))
        f0i = f0[:T].copy()
        ok = ~np.isnan(f0i)
        if ok.sum() >= 2:
            f0i = np.interp(np.arange(T), np.flatnonzero(ok), f0i[ok])
        else:
            f0i[:] = 400.0
        X = np.concatenate([mf[:, :T], d[:, :T], hf[None, :T], loud[None, :T] / 10], 0).T
        items.append(dict(id=r["id"], wav=y, f0=f0i.astype(np.float32), vprob=vprob[:T].astype(np.float32),
                          loud=loud[:T].astype(np.float32), X=X.astype(np.float32),
                          text=r["text"], moods=r["moods"].split("|") if r["moods"] else [r["mood"]],
                          intensity=int(r["intensity"] or 2), quality=r["quality"], version=r["version"]))
        if (i + 1) % 50 == 0:
            print(f"特征 {i + 1}/{len(rows)}", flush=True)

    # 对齐：均匀初始化 → Viterbi 训练
    allX = np.concatenate([it["X"] for it in items])
    mu_all, sd_all = allX.mean(0), allX.std(0) + 1e-6
    for it in items:
        it["Xn"] = (it["X"] - mu_all) / sd_all
        st = ["sil"] + SEQ[it["text"]] + ["sil"]
        it["states"] = st
        T = len(it["Xn"])
        # 初始：用响度找出声音的起止，中间按大致比例切
        a = np.flatnonzero(it["loud"] > it["loud"].max() - 20)
        s0, s1 = a[0], a[-1] + 1
        w = {"o": 3, "j": 1, "in": 3}
        ws = np.array([w[p] for p in st[1:-1]], float)
        cuts = s0 + np.round(np.cumsum(np.r_[0, ws]) / ws.sum() * (s1 - s0)).astype(int)
        lab = np.zeros(T, dtype=int)
        lab[s1:] = len(st) - 1
        for k in range(len(st) - 2):
            lab[cuts[k]:cuts[k + 1]] = k + 1
        it["path"] = lab
    # 初始子状态：每个音素内部再三等分
    def subs_from(it):
        ps = np.zeros(len(it["path"]), dtype=np.int64)
        for k, p in enumerate(it["states"]):
            fr = np.flatnonzero(it["path"] == k)
            for n, f in enumerate(fr):
                ps[f] = SUBS.index(f"{p}{min(NSUB[p] - 1, n * NSUB[p] // max(1, len(fr)))}")
        return ps
    for it in items:
        it["sub"] = subs_from(it)
    for itr in range(20):
        stats = []
        for q in range(len(SUBS)):
            fr = np.concatenate([it["Xn"][it["sub"] == q] for it in items])
            stats.append((fr.mean(0), fr.var(0) + 0.05))
        changed = 0
        for it in items:
            ll = np.stack([-0.5 * (((it["Xn"] - m) ** 2) / v + np.log(v)).sum(1) for m, v in stats], 1)
            po, ps = viterbi(ll, it["states"])
            changed += int((po != it["path"]).sum())
            it["path"], it["sub"] = po, ps
        print(f"对齐迭代 {itr + 1}：音素边界变动帧数 {changed}", flush=True)
        if changed == 0:
            break
    for it in items:
        it["phone"] = np.array([PHONES.index(it["states"][k]) for k in it["path"]], dtype=np.int64)
        it["unit"] = it["path"].astype(np.int64)  # 第几个音（含首尾 sil）
        del it["Xn"], it["X"], it["sub"]
    torch.save(dict(items=items, phones=PHONES, sr=SR, hop=HOP), OUT / "feats.pt")
    durs = {p: [] for p in PHONES}
    for it in items:
        for k, p in enumerate(it["states"]):
            n = int((it["path"] == k).sum())
            if p != "sil":
                durs[p].append(n)
    print("每个音的时长（帧，10ms）中位数：", {p: int(np.median(v)) for p, v in durs.items() if v})


if __name__ == "__main__":
    main()
