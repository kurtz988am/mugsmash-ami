#!/usr/bin/env python3
"""Validate tools/assets/oki.py against MAME's own OKI6295 output.

Input: a WAV recorded by MAME (-wavwrite) while tools/mame/lua/sound_trigger.lua
fired OKI phrases directly on the chip, plus the matching ym_<tag>.log whose
"# trigger oki <id> at <t>" lines give each phrase's start time.

For each phrase: decode with oki.py, resample to the WAV rate, align by
cross-correlation (+-60 ms around the trigger), and report the normalised
correlation and the residual error relative to the signal (dB).

  tools/.venv/bin/python tools/analysis/sound_okival.py build/sound/val/okiall.wav build/sound/val/ym_okiall.log
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "assets"))
sys.path.insert(0, str(ROOT / "tools"))
import oki  # noqa: E402


def main() -> int:
    wav, log = Path(sys.argv[1]), Path(sys.argv[2])
    x, rate = oki.read_wav(wav)
    mono = x[:, 0]
    rom = oki.load_oki_rom()
    ph = {p["id"]: p for p in oki.parse_phrases(rom)}
    trig = [(int(m.group(1), 16), float(m.group(2)))
            for m in re.finditer(r"# trigger oki (\w+) at ([\d.]+)", log.read_text())]
    rows = []
    for pid, t in trig:
        p = ph[pid]
        ref = oki.decode(rom, p["start"], p["end"]).astype(np.float64)
        ref48 = oki.resample(ref, oki.NATIVE_RATE, rate)
        n = len(ref48)
        s0 = int(t * rate)
        lo, hi = max(0, s0 - int(0.06 * rate)), s0 + int(0.06 * rate)
        seg = mono[lo:hi + n]
        if len(seg) < n:
            continue
        # cross-correlation via FFT
        L = 1 << int(np.ceil(np.log2(len(seg) + n)))
        cc = np.fft.irfft(np.fft.rfft(seg, L) * np.conj(np.fft.rfft(ref48, L)), L)[:len(seg) - n + 1]
        k = int(np.argmax(cc))
        y = seg[k:k + n]
        g = float(np.dot(y, ref48) / np.dot(ref48, ref48))       # gain MAME/ours
        corr = float(np.dot(y, ref48) / np.sqrt(np.dot(y, y) * np.dot(ref48, ref48) + 1e-12))
        err = y - g * ref48
        snr = 10 * np.log10(np.dot(y, y) / (np.dot(err, err) + 1e-12))
        rows.append({"id": pid, "corr": round(corr, 5), "gain": round(g, 3), "snr_db": round(float(snr), 1),
                     "lag_ms": round((lo + k - s0) / rate * 1000, 2)})
    for r in rows:
        print(f"phrase {r['id']:3d}: corr {r['corr']:.5f}  SNR {r['snr_db']:5.1f} dB  gain {r['gain']:.3f}  lag {r['lag_ms']:+.2f} ms")
    c = np.array([r["corr"] for r in rows])
    s = np.array([r["snr_db"] for r in rows])
    print(f"{len(rows)} phrases: corr min {c.min():.5f} median {np.median(c):.5f}; SNR min {s.min():.1f} median {np.median(s):.1f} dB")
    (wav.parent / "okival.json").write_text(json.dumps(rows, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
