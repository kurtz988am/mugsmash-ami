#!/usr/bin/env python3
"""Render the phase-0 patch schedule (build/sound/patchrender/schedule.txt, made by
tools/analysis/sound_patchrender.py for MAME) with ymrender (ymfm) and compare it note by
note with MAME's render (patches.wav, ymwrite.log, render.json).

  tools/.venv/bin/python tools/sound/ym_compare.py [--no-render]

Timing: schedule lines are "<frame> <reg hex> <val hex>" or "<frame> # on <tag>"; MAME applies
them at 60 Hz frame ends and logs each marker's emulated time (ymwrite.log). Each write gets the
time of the latest marker with F_marker <= frame + 1, plus (frame - F_marker) / 60 s.
Outputs in build/m5/ym_compare/: ymr_schedule.txt (ymrender input), ymfm.wav, compare.json.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from resample import resample  # noqa: E402

PR = ROOT / "build" / "sound" / "patchrender"
OUT = ROOT / "build" / "m5" / "ym_compare"
BIN = ROOT / "build" / "m5" / "bin" / "ymrender"
CLOCK = 3579545
YR = CLOCK // 64
FPS = 60.0
HOLD_S, RELEASE_S = 1.5, 1.0            # as sound_patchrender.py
SEG_S = HOLD_S + RELEASE_S
MAXLAG_S = 0.05
LP_HZ = 6000                            # comparison band for corr_lp / rms_ratio_lp_db


def lowpass(v, rate, hz):
    f = np.fft.rfft(v)
    f[np.fft.rfftfreq(len(v), 1 / rate) > hz] = 0
    return np.fft.irfft(f, len(v))


def read_wav(p: Path):
    w = wave.open(str(p))
    x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float64)
    return x.reshape(-1, w.getnchannels()).mean(axis=1), w.getframerate()


def make_schedule() -> dict:
    marks = {}
    for line in (PR / "ymwrite.log").read_text().splitlines():
        t, _, _, tag = line.split()[:4]
        marks[tag] = float(t)
    rows = [l.split() for l in (PR / "schedule.txt").read_text().splitlines() if l.strip()]
    mk = [(int(r[0]), marks[r[3]], r[3]) for r in rows if r[1] == "#"]     # (frame, time, tag)
    fr = np.array([m[0] for m in mk])
    out = []
    for r in rows:
        if r[1] == "#":
            continue
        f = int(r[0])
        i = int(np.searchsorted(fr, f + 1, side="right")) - 1
        t = mk[i][1] + (f - mk[i][0]) / FPS if i >= 0 else f / FPS
        out.append((int(round(t * YR)), int(r[1], 16), int(r[2], 16)))
    out.sort(key=lambda w: w[0])                                           # stable: same-time order kept
    end = out[-1][0] + int(1.0 * YR)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "ymr_schedule.txt").write_text(
        "# made by tools/sound/ym_compare.py from build/sound/patchrender/schedule.txt\n"
        + "".join(f"{t} 0x{a:02X} 0x{v:02X}\n" for t, a, v in out) + f"end {end}\n")
    return {tag: t for _, t, tag in mk}


def env_db(seg, rate, ref_max):
    win = int(0.01 * rate)
    n = len(seg) // win
    e = np.sqrt((seg[:n * win].reshape(n, win) ** 2).mean(axis=1) + 1e-9)
    return 20 * np.log10(e / (ref_max + 1e-9)), e


def audible_s(seg, rate):                                                  # as sound_patchrender.analyse
    db, _ = env_db(seg, rate, 1.0)
    db = db - db.max()
    above = np.nonzero(db > -40)[0]
    return (above[-1] + 1) * 0.01 if len(above) else 0.0


def spec_diff_db(a, b, n=4096):
    """Phase-blind timbre check: mean |dB| difference of the Welch magnitude spectra, bins within 50 dB of a's peak."""
    def welch(v):
        k = len(v) // n
        f = np.abs(np.fft.rfft(v[:k * n].reshape(k, n) * np.hanning(n), axis=1)) ** 2
        return 10 * np.log10(f.mean(axis=0) + 1e-6)
    sa, sb = welch(a), welch(b)
    m = sa > sa.max() - 50
    return round(float(np.mean(np.abs(sa[m] - sb[m]))), 2)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-render", action="store_true")
    a = ap.parse_args()
    marks = make_schedule()
    if not a.no_render:
        subprocess.run([str(BIN), str(OUT / "ymr_schedule.txt"), str(OUT / "ymfm.wav")], check=True)
    ym, yr = read_wav(OUT / "ymfm.wav")
    ma, mr = read_wav(PR / "patches.wav")
    rj = {r["tag"]: r for r in json.loads((PR / "render.json").read_text())["rows"]}
    rows = []
    L = int(MAXLAG_S * mr)
    for tag, t in marks.items():
        m = ma[int(t * mr):int(t * mr) + int(SEG_S * mr)]
        y0 = int((t - MAXLAG_S) * yr)
        y = resample(ym[y0:y0 + int((SEG_S + 2 * MAXLAG_S) * yr) + 64], yr, mr)
        n = len(m)
        y = np.pad(y, (0, max(0, n + 2 * L + 1 - len(y))))               # last note: render ends 1 s after key-off
        cs = [np.dot(m, y[L + d:L + d + n]) for d in range(-L, L + 1)]
        d = int(np.argmax(cs)) - L                                     # no polarity flip allowed
        ya = y[L + d:L + d + n]
        corr = float(np.dot(m, ya) / (np.linalg.norm(m) * np.linalg.norm(ya) + 1e-9))
        rms = lambda v: np.sqrt(np.mean(v ** 2)) + 1e-9
        rdb = 20 * np.log10(rms(ya) / rms(m))
        em, _ = env_db(m, mr, np.sqrt(np.max(np.convolve(m ** 2, np.ones(int(0.01 * mr)) / int(0.01 * mr), "valid"))))
        ey, _ = env_db(ya, mr, np.sqrt(np.max(np.convolve(m ** 2, np.ones(int(0.01 * mr)) / int(0.01 * mr), "valid"))))
        act = np.maximum(em, ey) > -40
        eerr = float(np.mean(np.abs(np.maximum(em, -60) - np.maximum(ey, -60))[act])) if act.any() else 0.0
        spec = spec_diff_db(m, ya)
        ml, yl = lowpass(m, mr, LP_HZ), lowpass(ya, mr, LP_HZ)          # MAME's 48 kHz output rolls off above ~10 kHz
        corr_lp = float(np.dot(ml, yl) / (np.linalg.norm(ml) * np.linalg.norm(yl) + 1e-9))
        rdb_lp = 20 * np.log10(rms(yl) / rms(ml))
        resid = 20 * np.log10(rms(m - ya) / rms(m))
        rows.append({"tag": tag, "lag_ms": round(d / mr * 1000, 3), "corr": round(corr, 5),
                     "rms_ratio_db": round(float(rdb), 2), "residual_db": round(float(resid), 1),
                     "env_err_db": round(eerr, 2), "spec_diff_db": spec,
                     "corr_lp": round(corr_lp, 5), "rms_ratio_lp_db": round(float(rdb_lp), 2), "mame_audible_s": rj.get(tag, {}).get("audible_s"),
                     "ymfm_audible_s": round(float(audible_s(ya, mr)), 2),
                     "mame_peak_dbfs": rj.get(tag, {}).get("peak_dbfs")})
    corr = np.array([r["corr"] for r in rows])
    dl = np.array([abs(r["ymfm_audible_s"] - (r["mame_audible_s"] or 0)) for r in rows])
    summ = {"notes": len(rows), "corr_min": float(corr.min()), "corr_median": float(np.median(corr)),
            "corr_ge_0.99": int((corr >= 0.99).sum()), "corr_ge_0.9": int((corr >= 0.9).sum()),
            "corr_lp_median": float(np.median([r["corr_lp"] for r in rows])),
            "corr_lp_ge_0.99": sum(r["corr_lp"] >= 0.99 for r in rows), "corr_lp_ge_0.9": sum(r["corr_lp"] >= 0.9 for r in rows),
            "rms_ratio_lp_db_range": [min(r["rms_ratio_lp_db"] for r in rows), max(r["rms_ratio_lp_db"] for r in rows)],
            "rms_ratio_db_range": [min(r["rms_ratio_db"] for r in rows), max(r["rms_ratio_db"] for r in rows)],
            "spec_diff_db_median": float(np.median([r["spec_diff_db"] for r in rows])),
            "spec_diff_db_max": max(r["spec_diff_db"] for r in rows),
            "env_err_db_median": float(np.median([r["env_err_db"] for r in rows])),
            "env_err_db_max": max(r["env_err_db"] for r in rows),
            "lag_ms_set": sorted({r["lag_ms"] for r in rows}),
            "audible_diff_s_max": float(dl.max()), "audible_diff_gt_0.05": int((dl > 0.05).sum())}
    (OUT / "compare.json").write_text(json.dumps({"summary": summ, "rows": rows}, indent=1))
    print(json.dumps(summ))
    for key in ("corr_lp", "corr", "-env_err_db", "-spec_diff_db"):
        k = key.lstrip("-"); sg = -1 if key[0] == "-" else 1
        for r in sorted(rows, key=lambda r: sg * r[k])[:5]:
            print(f"worst {k}:", {x: r[x] for x in ("tag", "lag_ms", "corr", "corr_lp", "rms_ratio_lp_db", "rms_ratio_db", "env_err_db", "spec_diff_db", "mame_audible_s", "ymfm_audible_s", "mame_peak_dbfs")})
    return 0


if __name__ == "__main__":
    sys.exit(main())
