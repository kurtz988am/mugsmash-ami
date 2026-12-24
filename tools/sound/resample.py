"""Band-limited resampling with a Kaiser-windowed sinc (numpy only).

  from resample import resample
  y = resample(x, sr_in, sr_out)          # x: 1-D or (n, channels) float array

Arbitrary (also irrational) ratios: every output sample is a direct windowed-sinc
sum over 2*half taps around its input position; cutoff = 0.5 * min(sr_in, sr_out)
* rolloff. Processed in blocks to keep memory bounded.
"""
from __future__ import annotations

import numpy as np


def resample(x, sr_in: float, sr_out: float, half: int = 24, rolloff: float = 0.94,
             beta: float = 8.6, block: int = 1 << 16) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    if sr_in == sr_out:
        return x.copy()
    mono = x.ndim == 1
    if mono:
        x = x[:, None]
    n_in = x.shape[0]
    n_out = int(np.floor(n_in * sr_out / sr_in))
    fc = 0.5 * min(1.0, sr_out / sr_in) * rolloff          # cutoff in cycles per input sample
    pad = np.vstack([np.zeros((half, x.shape[1])), x, np.zeros((half + 1, x.shape[1]))])
    out = np.empty((n_out, x.shape[1]))
    k = np.arange(-half + 1, half + 1)                       # tap offsets from floor(t)
    for s in range(0, n_out, block):
        t = np.arange(s, min(n_out, s + block)) * (sr_in / sr_out)
        i0 = np.floor(t).astype(np.int64)
        idx = i0[:, None] + k[None, :]                       # input indices
        d = t[:, None] - idx                                 # distance in input samples
        w = np.kaiser(2 * half + 1, beta)                    # sampled window, interpolated below
        wx = np.interp(d, np.linspace(-half, half, 2 * half + 1), w, left=0.0, right=0.0)
        h = 2 * fc * np.sinc(2 * fc * d) * wx
        out[s:s + len(t)] = np.einsum("nk,nkc->nc", h, pad[idx + half])
    return out[:, 0] if mono else out


if __name__ == "__main__":                                   # self-test with synthetic tones
    for sr_in, sr_out in ((55930, 48000), (48000, 55930), (55930, 11025)):
        n = sr_in
        tt = np.arange(n) / sr_in
        f = 1000.0
        y = resample(np.sin(2 * np.pi * f * tt), sr_in, sr_out)
        ref = np.sin(2 * np.pi * f * np.arange(len(y)) / sr_out)
        m = slice(200, len(y) - 200)
        err = np.sqrt(np.mean((y[m] - ref[m]) ** 2)) / np.sqrt(np.mean(ref[m] ** 2))
        print(f"{sr_in} -> {sr_out}: {len(y)} samples, 1 kHz error {20 * np.log10(err + 1e-15):.1f} dB")
