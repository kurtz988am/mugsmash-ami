#!/usr/bin/env python3
"""One-stop driver for the video usage profile (docs/analysis/video-profile.md).

  capture  run MAME headless with tools/mame/lua/video_capture.lua
  analyze  per-frame pass over a capture (tools/analysis/video_analyze.py)
  report   aggregate several analysed runs (tools/analysis/video_report.py)

Examples
  # attract mode, 5 minutes
  tools/.venv/bin/python tools/analysis/video_profile.py capture --name attract --frames 18000
  # deterministic bot, 2 players, seed 3, 15 minutes
  tools/.venv/bin/python tools/analysis/video_profile.py capture --name bot2p_s3 --bot 2 --seed 3 --frames 54000
  # a recorded playthrough (DIP settings from rec/cfg); stops at the end of the recording
  tools/.venv/bin/python tools/analysis/video_profile.py capture --name full1 \\
      --playback rec/inp/full1.inp --cfg-from rec/cfg
  tools/.venv/bin/python tools/analysis/video_profile.py analyze build/video/runs/full1
  tools/.venv/bin/python tools/analysis/video_profile.py report build/video/runs/*

All outputs go to build/video/ (ROM-derived, never tracked).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = sys.executable


def capture(a) -> int:
    out = ROOT / "build" / "video" / "runs" / a.name
    env = dict(os.environ, VIDEO_BOT=str(a.bot), VIDEO_SEED=str(a.seed),
               VIDEO_SNAP_EVERY=str(a.snap_every), VIDEO_RAM_EVERY="60")
    cmd = [PY, str(ROOT / "tools/mame/run.py"), "--lua", str(ROOT / "tools/mame/lua/video_capture.lua"),
           "--out", str(out)]
    if a.playback:
        # run until the recording ends; --frames only bounds the emulated time
        frames = a.frames or 30 * 60 * 60 * 2       # 2 hours of emulated time as an upper bound
        cmd += ["--frames", "0", "--seconds", str(frames // 60 + 5), "--playback", a.playback]
        if a.cfg_from:
            cmd += ["--cfg-from", a.cfg_from]
        if a.nvram_from:
            cmd += ["--nvram-from", a.nvram_from]
        cmd += ["--", "-exit_after_playback"]
    else:
        cmd += ["--frames", str(a.frames or 18000)]
    print("+", " ".join(cmd), file=sys.stderr)
    return subprocess.call(cmd, env=env, cwd=ROOT)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("capture")
    c.add_argument("--name", required=True, help="run name -> build/video/runs/<name>")
    c.add_argument("--frames", type=int, default=0)
    c.add_argument("--bot", type=int, default=0, help="0 = no input, 1/2 = bot players")
    c.add_argument("--seed", type=int, default=1)
    c.add_argument("--snap-every", type=int, default=1800)
    c.add_argument("--playback")
    c.add_argument("--cfg-from")
    c.add_argument("--nvram-from")
    z = sub.add_parser("analyze")
    z.add_argument("runs", nargs="+")
    r = sub.add_parser("report")
    r.add_argument("runs", nargs="+")
    r.add_argument("--out", default=str(ROOT / "build" / "video"))
    a = ap.parse_args()
    if a.cmd == "capture":
        return capture(a)
    if a.cmd == "analyze":
        return subprocess.call([PY, str(ROOT / "tools/analysis/video_analyze.py"), *a.runs], cwd=ROOT)
    return subprocess.call([PY, str(ROOT / "tools/analysis/video_report.py"), *a.runs, "--out", a.out], cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main())
