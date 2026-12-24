#!/usr/bin/env python3
"""Summarise build/sound/z80load/z80load.tsv (tools/mame/lua/sound_z80load.lua).

Per video frame: Z80 T-states elapsed (4 MHz x emulated time), idle T-states
(idle-loop iterations x 73), busy share; then the busy share after removing the
driver's pure waiting (about 1,630 T-states of delay loop per OKI write, and about
100 T-states of YM2151 busy-flag polling and call overhead per YM register write:
estimates from the Z80 code, see docs/analysis/sound.md).

  tools/.venv/bin/python tools/analysis/sound_z80load.py [build/sound/z80load]
Writes <dir>/summary.json.
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
Z80_HZ = 4_000_000
IDLE_T = 73
OKI_WAIT_T = 1630
YM_WAIT_T = 100
SEGMENTS = [("title", 0), ("select", 488), ("stage1", 929), ("power_bonus", 14080),
            ("stage2", 15173), ("stage3", 27840)]


def main() -> int:
    d = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "build" / "sound" / "z80load"
    rows = [l.split("\t") for l in (d / "z80load.tsv").read_text().splitlines()[1:] if l.count("\t") == 4]
    a = np.array([[float(x) for x in r] for r in rows])
    f, t, idle, oki, ym = a.T
    dt = np.diff(t, prepend=t[0])
    m = dt > 0
    f, dt, idle, oki, ym = f[m][1:], dt[m][1:], idle[m][1:], oki[m][1:], ym[m][1:]
    tot = dt * Z80_HZ
    busy = np.clip(1 - idle * IDLE_T / tot, 0, 1)
    work = np.clip(busy - (oki * OKI_WAIT_T + ym * YM_WAIT_T) / tot, 0, 1)

    def stats(sel):
        return {"frames": int(sel.sum()),
                "busy_mean": round(float(busy[sel].mean()), 4), "busy_p95": round(float(np.percentile(busy[sel], 95)), 4),
                "busy_max": round(float(busy[sel].max()), 4),
                "work_mean": round(float(work[sel].mean()), 4), "work_p95": round(float(np.percentile(work[sel], 95)), 4),
                "work_max": round(float(work[sel].max()), 4),
                "oki_writes_per_s": round(float(oki[sel].sum() / dt[sel].sum()), 1),
                "ym_writes_per_s": round(float(ym[sel].sum() / dt[sel].sum()), 1)}
    out = {"method": "busy = 1 - idle_reads*73/T; work = busy - (oki_writes*1630 + ym_writes*100)/T; T = Z80 T-states in the frame (4 MHz)",
           "all": stats(np.ones_like(f, dtype=bool))}
    for k, (name, f0) in enumerate(SEGMENTS):
        f1 = SEGMENTS[k + 1][1] if k + 1 < len(SEGMENTS) else 1e9
        sel = (f >= f0) & (f < f1)
        if sel.any():
            out[name] = stats(sel)
    (d / "summary.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
