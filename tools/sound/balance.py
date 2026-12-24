#!/usr/bin/env python3
"""Effects-to-music balance: MAME's ratio vs refplay's, -> the Paula volume of an effect at OKI att 0.

  tools/.venv/bin/python tools/sound/balance.py [--songs 17,0d,10,16] [--level L2] [--pct 90] [--json OUT]

Power = mean(L^2) + mean(R^2) (an effect sits on one Paula side, MAME's OKI on both: power is the fair sum).
MAME phrases: build/sound/val/okiall.wav + "# trigger oki <hex> at <s>" in build/sound/val/ym_okiall.log (att 0);
a phrase's power = energy over [t, t + dur + 0.15 s] / dur (robust to the trigger-to-sound offset).
Render phrases: refplay.fx_sample at vol 64 on AUD2 through the /2 mix. Music: per-second power of
build/sound/music/cmd_<cc>.wav (after the lead-in, one render length) and of refplay.render(cc, level) (plain, music gain on); loud = pct.
delta_dB = (MAME phrase - render phrase) - (MAME music - render music); fx_vol = 64 x 10^(delta/20).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import wave
from pathlib import Path

import numpy as np

M = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(M / "tools/sound"))
import refplay  # noqa: E402


def read_wav(p):
    with wave.open(str(p)) as w:
        fs, ch = w.getframerate(), w.getnchannels()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float64) / 32768.0
    return x.reshape(-1, ch), fs


def db(p):
    return 10 * np.log10(max(p, 1e-20))


def per_second(x, fs, skip=0.0):
    x = x[int(skip * fs):]
    n = len(x) // fs
    P = (x[:n * fs] ** 2).reshape(n, fs, -1).mean(axis=1).sum(axis=1)
    return P[P > 1e-9]                                           # drop digital silence


def mame_phrases():
    x, fs = read_wav(M / "build/sound/val/okiall.wav")
    out = {}
    for r in open(M / "build/sound/val/ym_okiall.log"):
        m = re.match(r"# trigger oki ([0-9a-f]+) at ([0-9.]+)", r)
        if not m:
            continue
        ph, t = int(m.group(1), 16), float(m.group(2))
        s = refplay.fx_sample(ph, 8500)
        if s is None:
            continue
        dur = len(s.x) * s.period / refplay.PAULA
        seg = x[int(t * fs):int((t + dur + 0.15) * fs)]
        out[ph] = ((seg ** 2).sum(axis=0).sum() / (dur * fs), dur)
    return out


def render_phrase(ph, rate):
    s = refplay.fx_sample(ph, rate)
    dur = len(s.x) * s.period / refplay.PAULA
    ch = refplay.Channel(int(dur * refplay.FS) + 2)
    ch.play(s, 64, 0, dur, period=s.period)
    y = ch.y / 2                                                 # one side, the mix's /2
    return (y ** 2).sum() / (dur * refplay.FS)                   # power of [0, y] (other side silent)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--songs", default="17,0d,10,16")
    ap.add_argument("--level", default="L2")
    ap.add_argument("--rates", default="11025,8500")
    ap.add_argument("--pct", type=float, default=90)
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    ir, fr = (int(v) if v.isdigit() else v for v in a.rates.split(","))   # b1k3: a named set, e.g. 11025p
    mp = mame_phrases()
    ph_d = np.array([db(p) - db(render_phrase(ph, fr)) for ph, (p, _) in mp.items()])
    res = {"phrases": len(mp), "phrase_mame_minus_render_db": {
        "median": round(float(np.median(ph_d)), 2), "p10": round(float(np.percentile(ph_d, 10)), 2),
        "p90": round(float(np.percentile(ph_d, 90)), 2)}, "songs": {}}
    print(json.dumps(res))
    for cc in a.songs.split(","):
        xm, fs = read_wav(M / f"build/sound/music/cmd_{cc}.wav")
        L, R, st = refplay.render(cc, a.level, ir, fr)
        lead = 1.27 if cc == "16" else 1.04                      # b1p check.py's measured lead-ins
        mm = db(np.percentile(per_second(xm, fs, lead)[:int(st["seconds"])], a.pct))
        mr = db(np.percentile(per_second(np.stack([L, R], 1), refplay.FS), a.pct))
        d = res["phrase_mame_minus_render_db"]["median"] - (mm - mr)
        res["songs"][cc] = r = {"music_mame_db": round(mm, 2), "music_render_db": round(mr, 2),
                                "music_gain": st["music_gain"], "delta_db": round(d, 2),
                                "fx_vol": round(64 * 10 ** (d / 20), 1),
                                "music_trim_db": round(min(0.0, -d), 2)}  # with fx_vol 64 when d > 0
        print(cc, json.dumps(r), flush=True)
    if a.json:
        json.dump(res, open(a.json, "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
