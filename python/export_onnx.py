"""把训练好的 PyTorch 模型导出成桌面程序用的 ONNX + 元数据。

python python/export_onnx.py [--perf voice_data/model/perf] [--out app/public/models] [--testcase]

  --src   模型结构定义所在目录（默认 python/train）
  --perf  训练好的权重所在目录（默认 voice_data/model/perf，含 perform.pt / renderer_*.pt）

导出内容：
  perform_dec.onnx      表演模型的解码器：(z[1,6], c[1,C]) → 40 维控制向量（标准化后的）
  renderer.onnx         发声器的神经网络部分：逐帧特征 x[1,T,7] → amp[1,T,1], harm[1,T,80], noise[1,T,65]
  meta.json             情绪表、标准化参数、控制点位置、混响脉冲响应等，JS 端合成要用
  testcase.bin/.json    （--testcase 时）一条固定输入和 PyTorch 的完整输出，用来核对 JS 合成结果
"""
import argparse, json, math, sys
from pathlib import Path

import numpy as np
import torch

HERE = Path(__file__).resolve().parent


class Dec(torch.nn.Module):
    def __init__(self, cvae):
        super().__init__()
        self.dec = cvae.dec

    def forward(self, z, c):
        return self.dec(torch.cat([z, c], -1))


class Ctl(torch.nn.Module):
    def __init__(self, r):
        super().__init__()
        self.r = r

    def forward(self, x):
        return self.r.controls(x)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(HERE / "train"))
    ap.add_argument("--perf", default=str(HERE.parent / "voice_data" / "model" / "perf"))
    ap.add_argument("--renderer", default="renderer_12000.pt")
    ap.add_argument("--out", default=str(HERE.parent / "app" / "public" / "models"))
    ap.add_argument("--testcase", action="store_true")
    ap.add_argument("--testdir", default=str(HERE.parent / "app" / "test"))
    a = ap.parse_args()
    sys.path.insert(0, a.src)
    from ddsp import HOP, N_HARM, N_NOISE, SR, Renderer, frame_inputs
    from perform import F0_PTS, LD_PTS, PER, PHONES, UNITS, CVAE, cond_of, to_frames
    from train_ddsp import unit_pos

    perf, out = Path(a.perf), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    pk = torch.load(perf / "perform.pt", weights_only=False)
    cvae = CVAE(pk["cdim"])
    cvae.load_state_dict(pk["model"])
    cvae.eval()
    dec = Dec(cvae).eval()
    z0, c0 = torch.zeros(1, cvae.z), torch.zeros(1, pk["cdim"])
    torch.onnx.export(dec, (z0, c0), out / "perform_dec.onnx", input_names=["z", "c"], output_names=["x"],
                      opset_version=17, dynamo=False)

    r = Renderer()
    r.load_state_dict(torch.load(perf / a.renderer, weights_only=False, map_location="cpu")["model"])
    r.eval()
    x0 = torch.zeros(1, 50, 7)
    torch.onnx.export(Ctl(r).eval(), (x0,), out / "renderer.onnx", input_names=["x"],
                      output_names=["amp", "harm", "noise"], dynamic_axes={"x": {1: "T"}, "amp": {1: "T"},
                                                                           "harm": {1: "T"}, "noise": {1: "T"}},
                      opset_version=17, dynamo=False)

    with torch.no_grad():
        ir = r.ir.detach().clone()
        ir[0] = 0
        wet = float(torch.sigmoid(r.wet) / (ir.abs().sum() + 1e-3) * 4)
    meta = dict(moods=pk["moods"], cdim=int(pk["cdim"]), zdim=cvae.z, mu=pk["mu"].tolist(), sd=pk["sd"].tolist(),
                units=UNITS, phones=PHONES, per=PER, f0_pts=F0_PTS, ld_pts=LD_PTS, sr=SR, hop=HOP,
                n_harm=N_HARM, n_noise=N_NOISE, wet=wet, ir=[round(float(v), 9) for v in ir],
                renderer=a.renderer)
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    print("导出完成：", out)

    if a.testcase:
        # 固定一条：开心 · 强 · 哦津津，z 用固定随机数；发声器的随机数（初相位、白噪声）也一起存下来
        text = "哦津津"
        c = torch.tensor(cond_of(["开心"], 3.0, text, pk["moods"]))[None]
        z = torch.randn(1, cvae.z, generator=torch.Generator().manual_seed(3))
        with torch.no_grad():
            xn = dec(z, c)[0].numpy()
        x = xn * pk["sd"].numpy() + pk["mu"].numpy()
        phone, unit, f0, loud = to_frames(x, text)
        pos = unit_pos(unit)
        t = lambda v, dt=torch.float32: torch.tensor(np.asarray(v), dtype=dt)[None]
        seed = 1234
        T = len(f0)
        N = T * HOP
        g = torch.Generator().manual_seed(seed)
        phase0 = float(torch.rand(1, 1, generator=g)[0, 0] * 2 * math.pi)
        wn = (torch.rand(1, N, generator=g) * 2 - 1)[0].numpy()
        with torch.no_grad():
            y = r(t(phone, torch.long), t(pos), t(f0), t(loud), noise_seed=seed)[0].numpy()
            fx = frame_inputs(t(phone, torch.long), t(pos), t(f0), t(loud))[0].numpy()
        info = dict(text=text, z=z[0].tolist(), c=c[0].tolist(), x=x.tolist(), T=T, N=N, phase0=phase0,
                    phone=[int(v) for v in phone], pos=pos.tolist(), f0=f0.tolist(), loud=loud.tolist())
        td = Path(a.testdir)
        td.mkdir(parents=True, exist_ok=True)
        (td / "testcase.json").write_text(json.dumps(info), encoding="utf-8")
        np.concatenate([wn.astype(np.float32), y.astype(np.float32), fx.reshape(-1).astype(np.float32)]
                       ).tofile(td / "testcase.bin")
        print(f"测试用例：T={T} 帧，N={N} 采样")


if __name__ == "__main__":
    main()
