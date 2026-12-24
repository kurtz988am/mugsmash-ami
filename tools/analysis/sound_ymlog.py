#!/usr/bin/env python3
"""Analyse the per-song YM2151 register logs and WAVs recorded by
tools/analysis/sound_record.py (MAME + tools/mame/lua/sound_trigger.lua).

  tools/.venv/bin/python tools/analysis/sound_ymlog.py [--dir build/sound/music]

Per song it measures (from the real register stream, independent of the static
simulation in sound_z80seq.py):
  * sequencer tick rate (writes to reg $14 happen once per timer-B IRQ)
  * key-ons per channel, channels used
  * distinct FM voices = full per-channel register image at key-on
    (CON/FB, DT1/MUL, KS/AR, AMS/D1R, DT2/D2R, D1L/RR of the 4 operators;
    TL excluded because it carries volume), plus LFO / noise use
  * time-weighted polyphony (channels between key-on and key-off)
  * audio check of the simulated loop length: normalised correlation of the
    WAV one loop apart, and duration until silence for one-shots
Writes <dir>/ymstats.json and prints a table.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "assets"))
import oki  # noqa: E402  (wav helpers)

VOICE_REGS = [0x20] + [b + 8 * s for b in (0x40, 0x80, 0xA0, 0xC0, 0xE0) for s in range(4)]


def load_log(p: Path):
    trig = None
    rows = []
    for line in p.read_text().splitlines():
        if line.startswith("#"):
            m = re.search(r"trigger \w+ \w+ at ([\d.]+)", line)
            if m:
                trig = float(m.group(1))
            continue
        t, r, v = line.split()
        rows.append((float(t), int(r, 16), int(v, 16)))
    return trig, rows


def analyse(rows, trig):
    regs = [0] * 256
    ticks = [t for t, r, v in rows if r == 0x14 and t >= trig]
    tick_hz = 1.0 / float(np.median(np.diff(ticks))) if len(ticks) > 10 else None
    keyon = Counter()
    voices = Counter()
    voice_by_ch: dict[int, set] = {}
    lfo_used = noise_used = False
    on_state = [False] * 8
    last_t = trig
    poly_time: Counter = Counter()
    first_on = last_on = None
    for t, r, v in rows:
        if t < trig:
            regs[r] = v
            continue
        n = sum(on_state)
        poly_time[n] += t - last_t
        last_t = t
        regs[r] = v
        if r == 0x08:
            ch = v & 7
            if v & 0x78:
                keyon[ch] += 1
                on_state[ch] = True
                first_on = t if first_on is None else first_on
                last_on = t
                img = tuple(regs[x + ch] for x in VOICE_REGS)
                voices[img] += 1
                voice_by_ch.setdefault(ch, set()).add(img)
            else:
                on_state[ch] = False
        elif r in (0x18, 0x19) and v & 0x7F:
            lfo_used = True
        elif r == 0x0F and v & 0x80:
            noise_used = True
    total = sum(poly_time.values()) or 1
    return {
        "tick_hz": tick_hz,
        "keyons": sum(keyon.values()),
        "keyons_by_ch": {str(k): v for k, v in sorted(keyon.items())},
        "channels": sorted(keyon),
        "voices": len(voices),
        "voice_images": [list(k) for k in voices],
        "lfo": lfo_used, "noise": noise_used,
        "first_keyon_s": None if first_on is None else round(first_on - trig, 3),
        "last_keyon_s": None if last_on is None else round(last_on - trig, 3),
        "poly_share": {k: round(v / total, 3) for k, v in sorted(poly_time.items())},
        "poly_mean": round(sum(k * v for k, v in poly_time.items()) / total, 2),
    }


def keyon_events(rows, trig):
    """[(t, ch, kc)] for every key-on after the trigger (kc = reg $28+ch at that time)."""
    regs = [0] * 256
    ev = []
    for t, r, v in rows:
        regs[r] = v
        if t >= trig and r == 0x08 and v & 0x78:
            ch = v & 7
            ev.append((t - trig, ch, regs[0x28 + ch] & 0x7F))
    return ev


def event_loop_check(ev, intro: float, loop: float, tol: float = 0.025):
    """Share of key-ons of the first loop pass that re-occur exactly one loop later
    (same channel and key code, within +-tol s); also search the best loop length
    within +-0.5 s of the simulated one."""
    def score(L):
        a = [e for e in ev if intro + 0.05 <= e[0] < intro + L - 0.05]
        if not a:
            return 0.0, 0
        idx: dict = {}
        for e in ev:
            idx.setdefault((e[1], e[2]), []).append(e[0])
        hit = 0
        for t, ch, kc in a:
            ts = idx[(ch, kc)]
            j = np.searchsorted(ts, t + L - tol)
            if j < len(ts) and ts[j] <= t + L + tol:
                hit += 1
        return hit / len(a), len(a)
    sim, n = score(loop)
    best = max(((score(loop + d / 100)[0], loop + d / 100) for d in range(-50, 51)), key=lambda x: x[0])
    return {"keyon_match_at_sim_loop": round(sim, 4), "keyons_checked": n,
            "best_loop_s": round(best[1], 2), "best_match": round(best[0], 4)}


def audio_checks(wav: Path, trig: float, info: dict):
    x, rate = oki.read_wav(wav)
    mono = x.mean(axis=1)
    res = {}
    # silence detection: last 50 ms window with RMS above -50 dBFS
    win = int(0.05 * rate)
    nwin = len(mono) // win
    rms = np.sqrt((mono[:nwin * win].reshape(nwin, win) ** 2).mean(axis=1) + 1e-9)
    loud = np.nonzero(20 * np.log10(rms / 32768) > -50)[0]
    if len(loud):
        res["audible_until_s"] = round(loud[-1] * win / rate - trig, 2)
        res["audible_from_s"] = round(loud[0] * win / rate - trig, 2)
    res["peak_dbfs"] = round(float(20 * np.log10(np.abs(mono).max() / 32768 + 1e-9)), 1)
    if info.get("loops"):
        L = info["loop_s"]
        t0 = trig + info["intro_s"] + 1.0
        seg = min(8.0, L - 1.0)
        a = mono[int(t0 * rate):int((t0 + seg) * rate)]
        best = (-1, 0)
        for lag_ms in range(-40, 41, 1):          # allow +-40 ms of tick jitter
            s = int((t0 + L + lag_ms / 1000) * rate)
            b = mono[s:s + len(a)]
            if len(b) < len(a):
                continue
            c = float(np.dot(a, b) / np.sqrt(np.dot(a, a) * np.dot(b, b) + 1e-9))
            if c > best[0]:
                best = (c, lag_ms)
        res["loop_corr"] = round(best[0], 4)
        res["loop_lag_ms"] = best[1]
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(ROOT / "build" / "sound" / "music"))
    a = ap.parse_args()
    d = Path(a.dir)
    cmds = {c["cmd"]: c for c in json.loads((ROOT / "build/sound/commands.json").read_text())["commands"]}
    out = {}
    all_voices = Counter()
    for log in sorted(d.glob("ym_*.log")):
        c = int(log.stem.split("_")[1], 16)
        trig, rows = load_log(log)
        if trig is None:
            continue
        st = analyse(rows, trig)
        for img in st["voice_images"]:
            all_voices[tuple(img)] += 1
        wav = d / f"cmd_{c:02x}.wav"
        if wav.exists():
            st.update(audio_checks(wav, trig, cmds.get(c, {})))
        if cmds.get(c, {}).get("loops"):
            st.update(event_loop_check(keyon_events(rows, trig), cmds[c]["intro_s"], cmds[c]["loop_s"]))
        st["sim"] = {k: cmds[c].get(k) for k in ("loops", "intro_s", "loop_s", "length_s", "notes") if k in cmds[c]}
        del st["voice_images"]
        out[f"{c:02x}"] = st
    summary = {"songs": out, "distinct_voices_all_songs": len(all_voices)}
    (d / "ymstats.json").write_text(json.dumps(summary, indent=1))
    print(f"{'cmd':>4} {'tick Hz':>8} {'keyons':>6} {'chans':>16} {'voices':>6} {'LFO':>4} {'noise':>5} "
          f"{'poly mean':>9} {'loop corr':>9} {'lag ms':>6} {'audible s':>9}  sim")
    for k, s in out.items():
        print(f"${k.upper():>3} {s['tick_hz'] or 0:8.3f} {s['keyons']:6d} {str(s['channels']):>16} {s['voices']:6d} "
              f"{'y' if s['lfo'] else '-':>4} {'y' if s['noise'] else '-':>5} {s['poly_mean']:9.2f} "
              f"{s.get('loop_corr', ''):>9} {s.get('loop_lag_ms', ''):>6} {s.get('audible_until_s', ''):>9} "
              f"keyon-loop-match {s.get('keyon_match_at_sim_loop', '-')} (best {s.get('best_loop_s', '-')}s:{s.get('best_match', '-')})  {s['sim']}")
    print(f"distinct FM voices (register images) over all songs: {len(all_voices)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
