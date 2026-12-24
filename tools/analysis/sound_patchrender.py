#!/usr/bin/env python3
"""Render every FM patch used by the music at one pitch per octave it is used
in, with MAME's YM2151 (proof of concept of the 'sampled instruments' route),
and measure how long each rendered note really lasts.

  tools/.venv/bin/python tools/analysis/sound_patchrender.py            # schedule + MAME run + analysis
  tools/.venv/bin/python tools/analysis/sound_patchrender.py --analyse  # analysis only

Needs build/sound/patches.json and estimates.json (sound_z80seq.py, sound_estimates.py).
Per note: key-on held HOLD_S, then key-off and RELEASE_S of release.
Simplification: operator TLs are the patch's base TLs (no velocity/key-scaling
curve from the driver), LFO registers as in the patch, channel 0, KF = 0.
Writes build/sound/patchrender/{schedule.txt, patches.wav, render.json} and one
WAV per note (notes/<patch>_<pitch>.wav, 11025 Hz mono 16-bit).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "assets"))
import oki  # noqa: E402  (wav helpers, resample)

B = ROOT / "build" / "sound"
OUT = B / "patchrender"
KC_NOTE = tuple(n + n // 3 for n in range(12))   # semitone -> YM2151 KC note code (codes 3, 7, 11, 15 unused)
HOLD_S, RELEASE_S, GAP_S = 1.5, 1.0, 0.2
START_FRAME = 60
CH = 0


def patch_writes(p: dict, ch: int) -> list[tuple[int, int]]:
    w = [(0x20 + ch, (p["rl"] << 6) | (p["fb"] << 3) | p["con"] | 0xC0)]
    for i, op in enumerate(p["ops"]):
        s = ch + 8 * i
        w += [(0x40 + s, op["dt1_mul"]), (0x60 + s, op["tl"] & 0x7F), (0x80 + s, op["ks_ar"]),
              (0xA0 + s, op["ame_d1r"]), (0xC0 + s, op["dt2_d2r"]), (0xE0 + s, op["d1l_rr"])]
    w += [(0x18, p["lfo_freq"]), (0x19, p["amd"] & 0x7F), (0x19, (p["pmd"] & 0x7F) | 0x80),
          (0x1B, p["lfo_wave"]), (0x38 + ch, p["pms_ams"] if p["lfo_on"] else 0)]
    return w


def build_schedule():
    patches = json.loads((B / "patches.json").read_text())
    est = json.loads((B / "estimates.json").read_text())
    notes = []
    f = START_FRAME
    lines = []
    for row in est["b_sampled_instruments"]["patches"]:
        p = patches[row["patch"]]
        lo, hi = row["pitch_min"], min(row["pitch_max"], 95)
        octs = sorted({x // 12 for x in range(lo, hi + 1)})
        for o in octs:
            pitch = max(lo, min(hi, o * 12 + 8))       # ~A in that octave, clamped to the used range
            kc = (min(pitch, 95) // 12) << 4 | KC_NOTE[min(pitch, 95) % 12]
            tag = f"{row['patch']}_{pitch}"
            lines.append(f"{f} 08 {CH:02x}")                         # key off
            for r, v in patch_writes(p, CH):
                lines.append(f"{f} {r:02x} {v:02x}")
            lines.append(f"{f} 28 {kc:02x}")
            lines.append(f"{f} 30 00")
            lines.append(f"{f + 1} # on {tag}")
            lines.append(f"{f + 1} 08 {0x78 | CH:02x}")              # all 4 slots on
            off = f + 1 + int(HOLD_S * 60)
            lines.append(f"{off} 08 {CH:02x}")
            notes.append({"tag": tag, "patch": row["patch"], "pitch": pitch, "class": row["class"]})
            f = off + int((RELEASE_S + GAP_S) * 60)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "schedule.txt").write_text("\n".join(lines) + "\n")
    (OUT / "notes.json").write_text(json.dumps(notes))
    return f + 30


def run_mame(frames: int):
    env = dict(os.environ, SND_SCHED=str(OUT / "schedule.txt"))
    cmd = [str(ROOT / "tools/.venv/bin/python"), str(ROOT / "tools/mame/run.py"), "--lua",
           str(ROOT / "tools/mame/lua/sound_ymwrite.lua"), "--frames", str(frames), "--out", str(OUT),
           "--wav", str(OUT / "patches.wav"), "--", "-sound", "none"]
    subprocess.run(cmd, env=env, check=True, capture_output=True)


def analyse():
    x, rate = oki.read_wav(OUT / "patches.wav")
    mono = x.mean(axis=1)
    notes = {n["tag"]: n for n in json.loads((OUT / "notes.json").read_text())}
    times = {}
    for line in (OUT / "ymwrite.log").read_text().splitlines():
        t, _, _, tag = line.split()[:4]
        times[tag] = float(t)
    (OUT / "notes").mkdir(exist_ok=True)
    rows = []
    total_held = total_full = 0
    sr = 11025
    for tag, t in times.items():
        s0 = int(t * rate)
        seg = mono[s0:s0 + int((HOLD_S + RELEASE_S) * rate)]
        win = int(0.01 * rate)
        n = len(seg) // win
        env = np.sqrt((seg[:n * win].reshape(n, win) ** 2).mean(axis=1) + 1e-9)
        db = 20 * np.log10(env / (env.max() + 1e-9))
        peak_dbfs = 20 * np.log10(env.max() / 32768 + 1e-12)
        above = np.nonzero(db > -40)[0]
        last = (above[-1] + 1) * 0.01 if len(above) else 0.0
        held = db[:int(HOLD_S / 0.01)]
        decays_while_held = bool(len(held) and held[-10:].max() < -30)
        sustain_db = float(held[-10:].mean()) if len(held) else -99.0
        # a converter would store: decaying -> one-shot until -40 dB;
        # sustaining -> 0.3 s one-shot + short loop
        need = last if decays_while_held else 0.35
        total_held += need
        total_full += last
        pcm = oki.resample(seg[:int(max(need, 0.05) * rate)], rate, sr)
        oki.write_wav(OUT / "notes" / f"{tag}.wav", np.clip(pcm, -32768, 32767).astype(np.int16), sr)
        rows.append({**notes[tag], "peak_dbfs": round(float(peak_dbfs), 1), "audible_s": round(float(last), 2),
                     "decays_while_held": decays_while_held, "sustain_db_at_end_of_hold": round(sustain_db, 1),
                     "sample_s": round(float(need), 2)})
    res = {"notes": len(rows), "sample_seconds": round(total_held, 1),
           "bytes_8bit": {str(r): int(total_held * r) for r in (11025, 8363, 5512)},
           "decaying": sum(r["decays_while_held"] for r in rows), "rows": rows,
           "class_agreement": sum((r["class"] == "decay") == r["decays_while_held"] for r in rows)}
    (OUT / "render.json").write_text(json.dumps(res, indent=1))
    print(f"rendered {len(rows)} patch/octave notes; {res['decaying']} decay to < -30 dB while held; "
          f"static class agrees for {res['class_agreement']}/{len(rows)}")
    print(f"instrument sample length if decaying=one-shot to -40 dB, sustaining=0.35 s+loop: {total_held:.1f} s "
          f"-> {', '.join(f'{k} Hz: {v / 1024:.0f} KB' for k, v in res['bytes_8bit'].items())}")
    quiet = [r["tag"] for r in rows if r["peak_dbfs"] < -40]
    if quiet:
        print("near-silent renders (TL simplification?):", quiet)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--analyse", action="store_true")
    a = ap.parse_args()
    if not a.analyse:
        frames = build_schedule()
        run_mame(frames)
    analyse()
    return 0


if __name__ == "__main__":
    sys.exit(main())
