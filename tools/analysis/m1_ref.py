#!/usr/bin/env python3
"""Milestone-1 MAME reference data: run a scripted-input scenario and post-process it.

  m1_ref.py run  tools/scenarios/m1_stage1.json [--out build/m1/ref/m1_stage1] [--end N]
                 [--dumps 0,60,...] [--no-snap] [--no-check]
  m1_ref.py post build/m1/ref/m1_stage1 [--no-check]     (post-processing only)
  m1_ref.py dumplist END                                   (print the default dump vbls)

`run` compiles the scenario (tools/analysis/m1_scenario.py), runs MAME headless through
tools/mame/run.py with tools/mame/lua/m1_scenario.lua (which also loads cpu_frames.lua) and
then `post`. Outputs (all under build/, never tracked; format in docs/m1-reference.md):
  scenario.json, inputs.txt   the scenario and its compiled input runs
  vbl.csv                     per IRQ entry: inputs, $1C17AC, scene bytes, D6/D5/SP
  ticks.csv                   per logic tick, with the vbl it started at (from cpu_frames.lua)
  frames.csv                  per vbl interval CPU accounting (cpu_frames.lua, + vbl column)
  timeline.json               vbl -> scene code (D6), phase (D5), RAM scene bytes, markers
  dumps/vNNNNNN.*             state at the IRQ entry of vbl NNNNNN + MAME snapshot
  index.json                  dump list with main-loop state at each dump
  render_check.json           tools/assets/ref_render.py against every dump's snapshot
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PY = ROOT / "tools" / ".venv" / "bin" / "python"
sys.path.insert(0, str(HERE))
import m1_scenario  # noqa: E402

# scene codes kept in D6 by main() (docs/analysis/code-map.md 7.2)
SCENES = {0x00: "attract", 0x01: "title/start", 0x10: "stage 1", 0x20: "stage 2",
          0x21: "stage 3 elevator", 0x22: "stage 3 hotel", 0x100: "ending"}


def default_dumps(end: int) -> list[int]:
    """Dense early (boot detail, then every 60 vbl to 600), then every 300 vbl, plus `end`."""
    v = {0, 1, 2, 3, 10, 30}
    v |= set(range(60, 601, 60))
    v |= set(range(900, end + 1, 300))
    v.add(end)
    return sorted(x for x in v if x <= end)


def cmd_run(a) -> int:
    sc = m1_scenario.load(a.scenario)
    end = a.end or sc.get("end")
    if not end:
        raise SystemExit("scenario has no 'end'; pass --end")
    sc = dict(sc, end=end)
    out = (a.out or ROOT / "build" / "m1" / "ref" / sc["name"]).resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / "scenario.json").write_text(json.dumps(sc, indent=1) + "\n")
    (out / "inputs.txt").write_text(m1_scenario.compile_text(sc))
    dumps = [int(x) for x in a.dumps.split(",") if x.strip()] if a.dumps else default_dumps(end)
    env = dict(os.environ, M1_INPUTS=str(out / "inputs.txt"), M1_DUMP_AT=",".join(map(str, dumps)),
               M1_SNAP="0" if a.no_snap else "1", CPU_SNAP="0", CPU_BOT="0")
    cmd = [str(PY), str(ROOT / "tools/mame/run.py"), "--lua", str(ROOT / "tools/mame/lua/m1_scenario.lua"),
           "--out", str(out), "--frames", "0", "--seconds", str(end // 55 + 60)]
    with open(out / "mame.log", "w") as log:
        r = subprocess.run(cmd, env=env, stdout=log, stderr=subprocess.STDOUT)
    if r.returncode:
        print(f"MAME exited with {r.returncode}; see {out / 'mame.log'}", file=sys.stderr)
    return post(out, check=not a.no_check)


def _read_csv(p: Path) -> list[dict]:
    with open(p) as f:
        return list(csv.DictReader(f))


def post(out: Path, check: bool = True) -> int:
    sc = json.loads((out / "scenario.json").read_text())
    # raw cpu_frames.lua outputs -> raw_*.csv; derived files with a vbl column
    for n in ("frames", "ticks"):
        if (out / f"{n}.csv").exists() and not (out / f"raw_{n}.csv").exists():
            (out / f"{n}.csv").rename(out / f"raw_{n}.csv")
    frames = _read_csv(out / "raw_frames.csv")
    ticks = _read_csv(out / "raw_ticks.csv")
    vbls = _read_csv(out / "vbl.csv")

    with open(out / "frames.csv", "w") as f:
        f.write("vbl,mame_frame,period,busy,irq,idle_main,idle_sec,irq_len,lag,nspr,d6\n")
        for r in frames:
            f.write(f"{r['frame']},{r['mame_frame']},{r['period']},{r['busy']},{r['irq']},{r['idle_main']},"
                    f"{r['idle_sec']},{r['irq_len']},{r['lag']},{r['nspr']},{r['d6']}\n")
    # busy at IRQ entry of vbl N  <=>  the interval N-1 ended with the main thread busy (lag)
    busy_at = {int(r["frame"]) + 1: int(r["lag"]) for r in frames}
    busy_at[0] = 1   # the first IRQ is taken right after the reset code lowers the mask, before main() runs

    with open(out / "ticks.csv", "w") as f:
        f.write("tick,vbl,vbl_end,busy_cycles,irq_cycles,idle_sec_cycles,nirq,overrun,nspr,d6,d5\n")
        for r in ticks:
            v0, v1 = int(r["start_frame"]), int(r["end_frame"])
            over = int(v1 > v0 and float(r["idle_sec"]) == 0)
            f.write(f"{r['tick']},{v0},{v1},{r['work']},{r['irq']},{r['idle_sec']},{r['nirq']},{over},"
                    f"{r['nspr']},{int(r['d6']):x},{int(r['d5']):x}\n")

    # timeline: runs of (d6, d5) from the ticks, and of the RAM scene bytes from vbl.csv
    tl = {"scenario": sc["name"], "vbls": len(vbls), "scene_names": {f"{k:x}": v for k, v in SCENES.items()},
          "d6_d5": [], "ram": [], "markers": []}
    prev = None
    for r in ticks:
        key = (int(r["d6"]), int(r["d5"]))
        if key != prev:
            tl["d6_d5"].append({"vbl": int(r["start_frame"]), "tick": int(r["tick"]), "d6": f"{key[0]:x}",
                                "d5": f"{key[1]:x}", "scene": SCENES.get(key[0], "?")})
            prev = key
    prev = None
    for r in vbls:
        key = (r["scene_171"], r["area_173"], r["players_1a9"])
        if key != prev:
            tl["ram"].append({"vbl": int(r["vbl"]), "scene_171": int(key[0]), "area_173": int(key[1]),
                              "players_1a9": int(key[2])})
            prev = key
    for e in sc["events"]:
        tl["markers"].append({"vbl": e["from"], **{k: v for k, v in e.items() if k != "from"}})
    ticks_n = len(ticks)
    over = sum(1 for r in ticks if int(r["end_frame"]) > int(r["start_frame"]) and float(r["idle_sec"]) == 0)
    tl["summary"] = {"ticks": ticks_n, "overrun_ticks": over,
                     "busy_at_irq_vbls": sum(busy_at.values())}
    tl["d6_mirror"] = find_d6_mirror(out, ticks)
    tl["overruns"] = [{"tick": int(r["tick"]), "vbl": int(r["start_frame"]), "vbl_end": int(r["end_frame"]),
                       "nirq": int(r["nirq"]), "busy_cycles": int(float(r["work"]))}
                      for r in ticks if int(r["end_frame"]) > int(r["start_frame"]) and float(r["idle_sec"]) == 0]
    # vbl intervals in which main() sat in a scripted "wait N vblanks" loop (cpu_frames idle_sec)
    waits, w0 = [], None
    for r in frames:
        v, sec = int(r["frame"]), float(r["idle_sec"]) > 0
        if sec and w0 is None:
            w0 = v
        elif not sec and w0 is not None:
            waits.append([w0, v]); w0 = None
    if w0 is not None:
        waits.append([w0, int(frames[-1]["frame"]) + 1])
    tl["secondary_waits"] = waits
    # BG x scroll progress, unwrapped (the effective scroll is a 9-bit value)
    tot, prev_x, path = 0, None, []
    for r in vbls:
        x = int(r["bg_x"]) & 511
        if prev_x is not None:
            d = (x - prev_x + 256) % 512 - 256
            tot += d
        prev_x = x
        if int(r["vbl"]) % 300 == 0:
            path.append([int(r["vbl"]), tot])
    tl["bg_scroll_x_unwrapped_every_300"] = path
    (out / "timeline.json").write_text(json.dumps(tl, indent=1) + "\n")

    # dump index
    idx = []
    for p in sorted((out / "dumps").glob("v*.regs.json")):
        regs = json.loads(p.read_text())
        n = regs["vbl"]
        idx.append({"vbl": n, "base": f"dumps/v{n:06d}", "mame_frame": regs["mame_frame"],
                    "main_busy_at_irq": busy_at.get(n, 0), "flag_17ac": regs["flag_17ac"],
                    "d6": f"{regs['d6'] & 0xffff:x}", "has_prev_vram1": (out / f"dumps/v{n:06d}.vram1_prev.bin").exists()})
    (out / "index.json").write_text(json.dumps({"scenario": sc["name"], "dumps": idx}, indent=1) + "\n")
    res = {"dumps": len(idx), "ticks": ticks_n, "overrun_ticks": over, "vbls": len(vbls)}
    if check and idx:
        res["render_check"] = render_check(out, idx)
    print(json.dumps(res))
    return 0


def find_d6_mirror(out: Path, ticks: list[dict]) -> list[str]:
    """Work-RAM words equal to the scene code (D6 at the end of the tick before each dump) in
    every dump, where the scene code takes at least two values."""
    import numpy as np
    d6_at = {}
    for r in ticks:
        d6_at[int(r["end_frame"]) + 1] = int(r["d6"])   # tick ended in interval e -> visible at IRQ e+1
    rows, vals = [], []
    for p in sorted((out / "dumps").glob("v*.work.bin")):
        n = int(p.name[1:7])
        if n in d6_at:
            rows.append(np.frombuffer(p.read_bytes(), dtype=">u2"))
            vals.append(d6_at[n])
    if len(set(vals)) < 2:
        return []
    m = np.ones(rows[0].shape, bool)
    for w, v in zip(rows, vals):
        m &= w == v
    return [f"${0x1C0000 + 2 * i:06X}" for i in np.nonzero(m)[0]][:16]


def render_check(out: Path, idx: list[dict]) -> dict:
    sys.path.insert(0, str(ROOT / "tools" / "assets"))
    import gfx  # noqa: E402
    import ref_render  # noqa: E402
    tiles = gfx.load_tiles()
    exact, bad = 0, []
    for d in idx:
        base = out / d["base"]
        if not Path(str(base) + ".png").exists():
            continue
        r = ref_render.compare(base, tiles)
        if r["status"] == "exact":
            exact += 1
        else:
            bad.append({"vbl": d["vbl"], **r})
    res = {"exact": exact, "checked": exact + len(bad), "differs": bad[:20]}
    (out / "render_check.json").write_text(json.dumps(res, indent=1) + "\n")
    return {"exact": exact, "checked": exact + len(bad)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("scenario", type=Path)
    r.add_argument("--out", type=Path)
    r.add_argument("--end", type=int)
    r.add_argument("--dumps", help="comma list of vbls (default: dense early, then every 300)")
    r.add_argument("--no-snap", action="store_true")
    r.add_argument("--no-check", action="store_true")
    p = sub.add_parser("post")
    p.add_argument("out", type=Path)
    p.add_argument("--no-check", action="store_true")
    d = sub.add_parser("dumplist")
    d.add_argument("end", type=int)
    a = ap.parse_args(argv)
    if a.cmd == "run":
        return cmd_run(a)
    if a.cmd == "post":
        return post(a.out.resolve(), check=not a.no_check)
    print(",".join(map(str, default_dumps(a.end))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
