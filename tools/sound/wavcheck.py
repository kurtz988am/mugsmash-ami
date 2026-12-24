#!/usr/bin/env python3
"""M5 T1: check a recorded stereo WAV (emu.py run --wav) against the known tone of tools/sound/tone/tone.s.

  wavcheck.py A.wav [B.wav ...] [--expect-left 436.38 --expect-right 346.38] [--json out.json]

Per file: rate, length, sha256, onset (first |sample| > 1 % of full scale), and over a steady window (onset
+0.5 s, up to 5 s): per side the fundamental (Hann FFT peak, parabolic interpolation), RMS, peak, DC, the
level ratio left : right in dB, and each side's level at the OTHER side's frequency (crosstalk, dB below the
side's own fundamental). With several files: whether they are byte-identical, and the onset differences.
"""
import argparse
import hashlib
import json
import sys
import wave

import numpy as np


def load(path):
    with wave.open(path, "rb") as w:
        assert w.getnchannels() == 2 and w.getsampwidth() == 2, "expect int16 stereo"
        rate = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").reshape(-1, 2).astype(np.float64)
    return rate, x


def peak_hz(sig, rate, fmin=50.0):
    n = 1 << int(np.ceil(np.log2(len(sig) * 4)))
    spec = np.abs(np.fft.rfft((sig - sig.mean()) * np.hanning(len(sig)), n))
    lo = int(fmin * n / rate)
    k = lo + int(np.argmax(spec[lo:]))
    a, b, c = np.log(spec[k - 1:k + 2] + 1e-12)
    off = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) else 0.0
    return (k + off) * rate / n, spec, n


def level_at(spec, n, rate, f):
    k = int(round(f * n / rate))
    return float(spec[max(k - 3, 0):k + 4].max())


def db(x):
    return round(20 * np.log10(max(x, 1e-12)), 2)


def check(path, el, er):
    rate, x = load(path)
    data = open(path, "rb").read()
    act = np.nonzero(np.abs(x).max(axis=1) > 327)[0]
    r = {"path": path, "rate": rate, "frames": len(x), "seconds": round(len(x) / rate, 3),
         "sha256": hashlib.sha256(data).hexdigest()[:16]}
    if not len(act):
        r["onset_s"] = None
        return r
    on = int(act[0])
    r["onset_s"] = round(on / rate, 4)
    r["onset_side"] = "L" if abs(x[on, 0]) > 327 else "R"
    a = on + rate // 2
    seg = x[a:a + 5 * rate]
    r["window_s"] = [round(a / rate, 3), round((a + len(seg)) / rate, 3)]
    out = {}
    for i, side in enumerate("LR"):
        s = seg[:, i]
        f, spec, n = peak_hz(s, rate)
        own = level_at(spec, n, rate, f)
        other = er if side == "L" else el
        out[side] = {"f0_hz": round(f, 3), "rms": round(float(np.sqrt(((s - s.mean()) ** 2).mean())), 1),
                     "peak": [int(s.min()), int(s.max())], "dc": round(float(s.mean()), 1),
                     "other_tone_db": db(level_at(spec, n, rate, other) / own) if other else None}
    r.update(out)
    r["exp_hz"] = {"L": el, "R": er}
    r["err_hz"] = {"L": round(out["L"]["f0_hz"] - el, 3), "R": round(out["R"]["f0_hz"] - er, 3)}
    r["ratio_LR_db"] = db(out["L"]["rms"] / max(out["R"]["rms"], 1e-9))
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("wav", nargs="+")
    ap.add_argument("--expect-left", type=float, default=3546895 / (254 * 32))
    ap.add_argument("--expect-right", type=float, default=3546895 / (320 * 32))
    ap.add_argument("--json")
    a = ap.parse_args()
    res = [check(p, a.expect_left, a.expect_right) for p in a.wav]
    summ = {"files": res}
    if len(res) > 1:
        summ["identical"] = len({r["sha256"] for r in res}) == 1
        summ["onsets_s"] = [r.get("onset_s") for r in res]
    txt = json.dumps(summ, indent=1)
    if a.json:
        open(a.json, "w").write(txt)
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
