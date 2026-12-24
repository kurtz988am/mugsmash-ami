#!/usr/bin/env python3
"""Run one MAME coverage/measurement pass for the code-map analysis.

Wraps tools/mame/run.py + tools/mame/lua/code_cov.lua + code_trace_agg.py.
The instruction trace is streamed through a named pipe into the aggregator, so
arbitrarily long runs need no disk space.

Examples (from the repository root):
  # attract mode, 5 minutes, trace + IO/ROM-data taps
  tools/.venv/bin/python tools/analysis/code_cov_run.py --name attract --frames 18000 --taps io,romw,unmapped,romr
  # bot, 2 players, seed 3, 10 minutes, with work-RAM taps
  tools/.venv/bin/python tools/analysis/code_cov_run.py --name bot2_s3 --players 2 --seed 3 --frames 36000 --taps io,romw,unmapped,romr,ram
  # the user's recording (DIP settings from rec/cfg); stops when the playback ends
  tools/.venv/bin/python tools/analysis/code_cov_run.py --name full1 --playback rec/inp/full1.inp --cfg-from rec/cfg --frames 400000 --taps io,romw,unmapped,romr,ram

Outputs go to build/code/runs/<name>/ (pcs.json, taps.tsv, romdata.tsv, ...).
To end a long run early and keep its data: touch build/code/runs/<name>/STOP
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = sys.executable
# All 26 "wait for vblank" polling loops (tst.w <timer>(a5) / bne.s self) found by
# code_disasm.py (stats.json "wait_loops"); 25 poll the vblank-decremented timers
# $1C17AC-$1C17CA, one polls the palette-pending flag $1C01B6.
IDLE_DEFAULT = ("001002,001006,001a08,001a0c,0030b6,0030ba,003140,003144,003168,00316c,003254,003258,"
                "003296,00329a,003386,00338a,003420,003424,003452,003456,0034ce,0034d2,00350e,003512,"
                "00352c,003530,003838,00383c,0038d8,0038dc,003b0e,003b12,003f90,003f94,005a8c,005a90,"
                "01b1c0,01b1c4,01b45a,01b45e,01b574,01b578,01b5ac,01b5b0,01b7e4,01b7e8,01d6be,01d6c2,"
                "01d9cc,01d9d0,01df18,01df1c")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--frames", type=int, default=18000)
    ap.add_argument("--players", type=int, default=0, help="0 = attract/playback, 1 or 2 = bot")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--taps", default="io,romw,unmapped,romr")
    ap.add_argument("--no-trace", action="store_true")
    ap.add_argument("--snap", type=int, default=0)
    ap.add_argument("--watch", default="", help="hex RAM word addresses logged per frame")
    ap.add_argument("--regs", default="D5,D6", help="CPU registers logged per frame (main-loop state is in D6/D5)")
    ap.add_argument("--logw", default="140002", help="hex addresses whose writes are logged to events.tsv")
    ap.add_argument("--idle", default=IDLE_DEFAULT)
    ap.add_argument("--service", action="store_true", help="Service Mode DIP on from power-on")
    ap.add_argument("--service-at", type=int, default=-1, help="flip Service Mode on at this frame")
    ap.add_argument("--trace-from", type=int, default=0, help="start the instruction trace at this frame")
    ap.add_argument("--playback")
    ap.add_argument("--cfg-from")
    a = ap.parse_args()

    out = ROOT / "build" / "code" / "runs" / a.name
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.update(
        CODE_PLAYERS=str(a.players),
        CODE_SEED=str(a.seed),
        CODE_TAPS=a.taps,
        CODE_SNAP=str(a.snap),
        CODE_WATCH=a.watch,
        CODE_REGS=a.regs,
        CODE_LOGW=a.logw,
        CODE_SERVICE="1" if a.service else "0",
        CODE_SERVICE_AT=str(a.service_at),
        CODE_TRACE_FROM=str(a.trace_from),
    )
    cmd = [PY, str(ROOT / "tools/mame/run.py"), "--lua", str(ROOT / "tools/mame/lua/code_cov.lua"),
           "--out", str(out), "--frames", str(a.frames)]
    if a.playback:
        cmd += ["--playback", a.playback]
        if a.cfg_from:
            cmd += ["--cfg-from", a.cfg_from]
    agg = None
    tmpdir = None
    if not a.no_trace:
        tmpdir = tempfile.mkdtemp(prefix="code-fifo-", dir=out)
        fifo = Path(tmpdir) / "trace.fifo"
        os.mkfifo(fifo)
        env["CODE_TRACE"] = str(fifo)
        cmd += ["--debug"]
        agg = subprocess.Popen([PY, str(ROOT / "tools/analysis/code_trace_agg.py"), str(fifo),
                                str(out / "pcs.json"), "--idle", a.idle])
    if a.playback:
        cmd += ["--", "-exit_after_playback"]
    print("+", " ".join(cmd), file=sys.stderr)
    r = subprocess.run(cmd, env=env, cwd=ROOT)
    if agg is not None:
        if r.returncode != 0 and agg.poll() is None:
            # MAME never opened the FIFO: unblock the reader
            try:
                with open(env["CODE_TRACE"], "wb"):
                    pass
            except OSError:
                pass
        agg.wait()
        try:
            os.unlink(env["CODE_TRACE"])
            os.rmdir(tmpdir)
        except OSError:
            pass
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
