#!/usr/bin/env python3
"""Record every distinct song (MAME WAV + YM2151 register log) by triggering
its command in a quiet machine (test mode) with tools/mame/lua/sound_trigger.lua.

Durations come from build/sound/commands.json (run sound_z80seq.py first):
looping songs are recorded for first pass + one more loop + 3 s, one-shots for
their length + 3 s.

  tools/.venv/bin/python tools/analysis/sound_record.py [--jobs 4] [--cmds 07,0d] [--out build/sound/music]

Outputs: <out>/cmd_<xx>.wav (48 kHz stereo, MAME -wavwrite with -sound none),
<out>/ym_<xx>.log, oki_<xx>.log, latch_<xx>.log
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = ROOT / "tools" / ".venv" / "bin" / "python"
TRIGGER_FRAME = 60


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--cmds", help="comma list of hex commands (default: every distinct song)")
    ap.add_argument("--out", default=str(ROOT / "build" / "sound" / "music"))
    ap.add_argument("--loops", type=float, default=1.0, help="extra loops to record after the first pass")
    a = ap.parse_args()
    info = json.loads((ROOT / "build" / "sound" / "commands.json").read_text())
    by_cmd = {d["cmd"]: d for d in info["commands"]}
    if a.cmds:
        cmds = [int(c, 16) for c in a.cmds.split(",")]
    else:
        cmds = info["distinct_songs"]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    def job(c: int) -> str:
        d = by_cmd[c]
        if d.get("loops"):
            secs = d["first_pass_s"] + a.loops * d["loop_s"] + 3
        else:
            secs = d.get("length_s", 10) + 3
        frames = TRIGGER_FRAME + int(secs * 60) + 1
        env = dict(os.environ, SND_TRIG=f"{TRIGGER_FRAME}:cmd:{c:02x}", SND_TAG=f"{c:02x}")
        cmd = [str(PY), str(ROOT / "tools/mame/run.py"), "--lua", str(ROOT / "tools/mame/lua/sound_trigger.lua"),
               "--frames", str(frames), "--out", str(out), "--wav", str(out / f"cmd_{c:02x}.wav"),
               "--", "-sound", "none"]
        r = subprocess.run(cmd, env=env, capture_output=True, text=True)
        return f"${c:02X}: {secs:.1f}s rc={r.returncode}"

    with ThreadPoolExecutor(a.jobs) as ex:
        for line in ex.map(job, cmds):
            print(line, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
