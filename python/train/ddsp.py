"""DDSP 发声器：逐帧的 (音素, 音素内位置, 音高, 响度) → 波形。

谐波部分：K 个正弦振荡器，频率严格等于 f0 的整数倍（所以音高想改多少就是多少）；
噪声部分：白噪声经过逐帧滤波（负责 j 的摩擦音、气声）；最后过一个可学习的短混响。
神经网络只负责决定每帧各谐波的强弱和噪声滤波器的形状，参数量很小。
"""
import math

import torch
import torch.nn as nn
import torch.nn.functional as F

SR, HOP = 24000, 240
N_HARM = 80
N_NOISE = 65
N_PHONE = 4


def exp_sigmoid(x, exponent=10.0, max_value=2.0, threshold=1e-7):
    return max_value * torch.sigmoid(x) ** math.log(exponent) + threshold


def frame_inputs(phone, pos, f0, loud):
    """phone [B,T] long, pos [B,T] 0~1, f0 [B,T] Hz, loud [B,T] dB → [B,T,D]"""
    oh = F.one_hot(phone, N_PHONE).float()
    lf = (torch.log2(f0.clamp(min=50)) - math.log2(440)).unsqueeze(-1)
    ld = ((loud + 30) / 20).unsqueeze(-1)
    return torch.cat([oh, pos.unsqueeze(-1), lf, ld], -1)


class Renderer(nn.Module):
    def __init__(self, hidden=192, ir_len=2400):
        super().__init__()
        din = N_PHONE + 3
        self.pre = nn.Sequential(nn.Linear(din, hidden), nn.LayerNorm(hidden), nn.LeakyReLU(0.1),
                                 nn.Linear(hidden, hidden), nn.LayerNorm(hidden), nn.LeakyReLU(0.1))
        self.conv = nn.Conv1d(hidden, hidden, 5, padding=2)
        self.gru = nn.GRU(hidden, hidden, batch_first=True, bidirectional=True)
        self.post = nn.Sequential(nn.Linear(hidden * 2 + din, hidden), nn.LayerNorm(hidden), nn.LeakyReLU(0.1),
                                  nn.Linear(hidden, hidden), nn.LayerNorm(hidden), nn.LeakyReLU(0.1))
        self.out = nn.Linear(hidden, 1 + N_HARM + N_NOISE)
        ir = torch.randn(ir_len) * 1e-3 * torch.exp(-torch.arange(ir_len) / 400)
        self.ir = nn.Parameter(ir)
        self.wet = nn.Parameter(torch.tensor(-2.0))

    def controls(self, x):
        h = self.pre(x)
        h = h + F.leaky_relu(self.conv(h.transpose(1, 2)).transpose(1, 2), 0.1)
        g, _ = self.gru(h)
        h = self.post(torch.cat([g, x], -1))
        o = self.out(h)
        amp = exp_sigmoid(o[..., :1])
        harm = F.softmax(o[..., 1:1 + N_HARM], -1)
        noise = exp_sigmoid(o[..., 1 + N_HARM:] - 5.0)
        return amp, harm, noise

    def forward(self, phone, pos, f0, loud, noise_seed=None):
        x = frame_inputs(phone, pos, f0, loud)
        amp, harm, noise = self.controls(x)
        B, T = f0.shape
        N = T * HOP
        # 谐波：超过奈奎斯特频率的去掉
        k = torch.arange(1, N_HARM + 1, device=f0.device).float()
        hf = f0.unsqueeze(-1) * k
        harm = harm * (hf < SR / 2 - 200).float()
        harm = harm / (harm.sum(-1, keepdim=True) + 1e-7)
        ha = amp * harm  # [B,T,K]
        up = lambda z: F.interpolate(z.transpose(1, 2), size=N, mode="linear", align_corners=True)
        f0s = up(f0.unsqueeze(-1))[:, 0]               # [B,N]
        phase = torch.cumsum(2 * math.pi * f0s / SR, -1)
        gen = torch.Generator(device=f0.device)
        if noise_seed is not None:
            gen.manual_seed(noise_seed)
        else:
            gen.seed()
        phase = phase + torch.rand(B, 1, device=f0.device, generator=gen) * 2 * math.pi
        has = up(ha)                                   # [B,K,N]
        harmonic = (torch.sin(phase.unsqueeze(1) * k[None, :, None]) * has).sum(1)
        # 噪声：频域逐帧滤波
        n_fft = 512
        wn = torch.rand(B, N, device=f0.device, generator=gen) * 2 - 1
        win = torch.hann_window(n_fft, device=f0.device)
        W = torch.stft(wn, n_fft, HOP, window=win, return_complex=True)  # [B,257,T+1]
        mag = F.interpolate(noise, size=W.shape[1], mode="linear", align_corners=True).transpose(1, 2)  # 频率方向插值
        mag = F.pad(mag, (0, W.shape[2] - mag.shape[2]), mode="replicate")
        noise_sig = torch.istft(W * mag, n_fft, HOP, window=win, length=N)
        y = harmonic + noise_sig
        # 短混响
        L = self.ir.shape[0]
        ir = self.ir.clone()
        ir = torch.cat([torch.zeros(1, device=ir.device), ir[1:]])
        nfft = 1 << math.ceil(math.log2(N + L))
        wet = torch.fft.irfft(torch.fft.rfft(y, nfft) * torch.fft.rfft(ir, nfft), nfft)[:, :N]
        return y + torch.sigmoid(self.wet) * wet / (ir.abs().sum() + 1e-3) * 4


def mss_loss(y, t, ffts=(2048, 1024, 512, 256, 128, 64)):
    loss = 0
    for n in ffts:
        w = torch.hann_window(n, device=y.device)
        Y = torch.stft(y, n, n // 4, window=w, return_complex=True).abs()
        Tt = torch.stft(t, n, n // 4, window=w, return_complex=True).abs()
        loss = loss + (Y - Tt).abs().mean() + (torch.log(Y + 1e-5) - torch.log(Tt + 1e-5)).abs().mean()
    return loss
