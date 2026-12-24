#!/usr/bin/env python3
"""Build and run the standalone BG renderer test (src/test/bgtest.s) on the emulated A1200.

  tools/.venv/bin/python tools/amiga/bgtest.py [--maxcells N] [--build-only] [--search]

1. tools/build/bgtiles.py builds the tile store (build/m1/bg/).
2. The snapshot list below (MAME captures in build/gfx/capture/, plus synthetic scroll values
   on real stage-1 VRAM for the vertical-wrap and fine-scroll cases) becomes
   build/m1/bgtest/bgtest_data.bin; vasm assembles src/test/bgtest.s with it, adf.py writes
   build/m1/bgtest/bgtest.adf. All of it is ROM-derived and stays under build/.
3. emu.py's Emu (A1200, headless, cycle-exact, turbo floppy) boots it. After every emulated
   frame in which a snapshot is up, tools/amiga/bgcheck.py compares the screenshot with the
   chip RAM of the same frame (status block -> bg_shadow, bg_scroll).
4. Results: build/m1/bgtest/results.json (per snapshot: frames checked, exact frames,
   mismatches, frames until the new picture was shown, bg_frame costs), and the last frame of
   each snapshot as sNN.png / sNN.diff.png. Exit code 0 = every checked frame pixel-exact.
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "amiga"))
sys.path.insert(0, str(ROOT / "tools" / "build"))
import bgcheck  # noqa: E402
import bgtiles  # noqa: E402

PY = ROOT / "tools" / ".venv" / "bin" / "python"
VASM = ROOT / "tools" / "bin" / "vasmm68k_mot"
OUT = ROOT / "build" / "m1" / "bgtest"
CAP = ROOT / "build" / "gfx" / "capture"
STATUS = bgcheck.STATUS
LOG = 0x1E0000                 # src/test/bgtest.s cost log
FRAME_CC = 313 * 227
HOLD = 56                      # frames per snapshot (a full redraw needs ~2 x 21 frames)
SWEEP0 = 48                    # src/test/bgtest.s

# (label, capture run/frame, overrides): sx/sy = effective scroll to force (synthetic),
# dx/dy = per-frame register change from frame SWEEP0 on, hold = frames.
SNAPSHOTS = [
    ("title", "attract/f000600", {}),
    ("story", "attract/f000900", {}),
    ("profile", "attract/f001200", {}),
    ("instructions", "attract/f002100", {}),
    ("seal_screen", "attract/f005400", {}),
    ("scores_factory", "attract/f005700", {}),
    ("select", "full1/f000750", {}),
    ("street_sx28", "full1/f001250", {}),
    ("street_sx354_hwrap", "full1/f002000", {}),
    ("street_sx194_flipx", "full1/f003500", {}),
    ("street_sx409_hwrap", "full1/f004250", {}),
    ("street_sx89", "full1/f004500", {}),
    ("street_sx473_hwrap", "full1/f008250", {}),
    ("street_sx491_hwrap", "full1/f010250", {}),
    ("street_sx37", "full1/f011000", {}),
    ("bonus", "full1/f014500", {}),
    ("vwrap_row420", "full1/f004250", {"sy": 412}),
    ("vwrap_line256", "full1/f004250", {"sy": 300}),
    ("vwrap_line257", "full1/f004250", {"sy": 299}),
    ("vwrap_line255", "full1/f004250", {"sy": 301}),
    ("vwrap_first", "full1/f003500", {"sy": 503}),
    ("vwrap_last", "full1/f003500", {"sy": 265, "sx": 511}),
    ("sweep", "full1/f008250", {"sx": 500, "sy": 290, "dx": 1, "dy": 3, "hold": 80}),
    # cost probes: one 16-px column changes from the snapshot before, as when the game streams
    # the map (column 5 also has the copy at words 33-52, column 25 has none)
    ("probe_base", "full1/f004250", {"sx": 0, "hold": 40}),
    ("probe_col5", "full1/f004250", {"sx": 0, "col": ("attract/f000900", 5), "hold": 24}),
    ("probe_base2", "full1/f004250", {"sx": 0, "hold": 24}),
    ("probe_col25", "full1/f004250", {"sx": 0, "col": ("attract/f000900", 25), "hold": 24}),
    ("probe_base3", "full1/f004250", {"sx": 497, "hold": 24}),
    ("probe_col31", "full1/f004250", {"sx": 497, "col": ("attract/f000900", 31), "hold": 24}),
]


def load_capture(ref: str) -> tuple[bytes, list[int]]:
    base = CAP / ref
    regs = json.loads(Path(str(base) + ".regs.json").read_text())["regs"]
    return Path(str(base) + ".vram1.bin").read_bytes(), regs


def make_data(store_blobs: list[dict]) -> tuple[bytes, list[dict]]:
    vrams: list[bytes] = []
    table = b""
    meta = []
    for label, ref, ov in SNAPSHOTS:
        vram, regs = load_capture(ref)
        if "col" in ov:                    # replace one tilemap column (32 cells, 4 bytes each)
            other = np.frombuffer(load_capture(ov["col"][0])[0], dtype=">u4").reshape(32, 32)
            v = np.frombuffer(vram, dtype=">u4").reshape(32, 32).copy()
            v[:, ov["col"][1]] = other[:, ov["col"][1]]
            vram = v.tobytes()
        if vram not in vrams:
            vrams.append(vram)
        r = list(regs)
        if "sx" in ov:
            r[2] = (ov["sx"] - 7) & 0x1FF
        if "sy" in ov:
            r[3] = (ov["sy"] - 4) & 0x1FF
        hold = ov.get("hold", HOLD)
        table += struct.pack(">8H", vrams.index(vram), *r, ov.get("dx", 0) & 0xFFFF,
                             ov.get("dy", 0) & 0xFFFF, hold)
        _vram_cache[label] = vram
        meta.append({"label": label, "capture": ref, "regs": r, "hold": hold,
                     "sx": (r[2] + 7) & 511, "sy": (r[3] + 4) & 511,
                     "dx": ov.get("dx", 0), "dy": ov.get("dy", 0)})
    hdr_len = 28
    off_tab = hdr_len
    off_vram = off_tab + len(table)
    off_btab = off_vram + 4096 * len(vrams)
    blobs = [(Path(ROOT / b["path"]).read_bytes(), b["dest"]) for b in store_blobs]
    off_b = off_btab + 12 * len(blobs)
    btab = b""
    body = b""
    for data, dest in blobs:
        data += bytes(-len(data) % 4)
        btab += struct.pack(">III", off_b + len(body), len(data), dest)
        body += data
    head = b"BGTD" + struct.pack(">6I", len(SNAPSHOTS), len(vrams), off_tab, off_vram,
                                 len(blobs), off_btab)
    out = head + table + b"".join(vrams) + btab + body
    assert len(head) == hdr_len
    return out, meta


def build(budget: int | None, nasty: bool = False) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    rep = bgtiles.build()
    data, meta = make_data(rep["blobs"])
    (OUT / "bgtest_data.bin").write_bytes(data)
    (OUT / "snapshots.json").write_text(json.dumps(meta, indent=1) + "\n")
    amiga = ROOT / "build" / "amiga"
    amiga.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(VASM), "-Fbin", "-m68000", "-quiet", "-o", str(amiga / "boot.bin"),
                    str(ROOT / "src/boot/boot.s")], check=True)
    defs = [f"-DBG_BUDGET={budget}"] if budget else []
    defs += ["-DBG_NASTY=1"] if nasty else []
    subprocess.run([str(VASM), "-Fbin", "-m68020", "-quiet", *defs, "-I", str(ROOT / "src"), "-I", str(OUT),
                    "-o", str(OUT / "bgtest.bin"), str(ROOT / "src/test/bgtest.s")], check=True, cwd=ROOT)
    subprocess.run([str(PY), str(ROOT / "tools/amiga/adf.py"), "build", "--boot", str(amiga / "boot.bin"),
                    "--payload", str(OUT / "bgtest.bin"), "--out", str(OUT / "bgtest.adf")],
                   check=True, stdout=subprocess.DEVNULL)
    return OUT / "bgtest.adf"


def stats_of(ram: bytes) -> dict:
    v = struct.unpack_from(">IHHIIIIIIIH", ram, STATUS + 0x50)
    keys = ["calls", "cells", "blits", "cpu", "cpu_max", "drain", "drain_max", "total_cells",
            "swaps", "partial", "cpu_max_cells"]
    return dict(zip(keys, v))


def run(adf: Path, search: bool, max_frames: int, say=print) -> dict:
    import emu
    from PIL import Image
    meta = json.loads((OUT / "snapshots.json").read_text())
    e = emu.Emu("a1200", [adf], {"puae_floppy_speed": "0"})
    offset = None if search else bgcheck.DEFAULT_OFFSET
    per = [{"label": m["label"], "frames": 0, "exact": 0, "mismatch_px": 0, "worst": None,
            "first_exact": None, "slots": {}} for m in meta]
    cache: dict = {}
    started = None
    t0 = time.time()
    last = {}
    for f in range(max_frames):
        e.run(1)
        ram = e.chip_ram()
        if ram[STATUS:STATUS + 4] != b"MUG1" or struct.unpack_from(">I", ram, STATUS + 0x10)[0] == 0:
            continue
        # The screenshot shows the frame before the one this dump was taken in (see bgcheck),
        # so it belongs to the snapshot/frame the previous dump reported.
        cur = struct.unpack_from(">III", ram, STATUS + 0x40)
        if started is None:
            started, prev = f, cur
            continue                      # the first frame still shows the boot screen
        (snap, fin, done), prev = prev, cur
        if done:
            break
        img = e.screenshot()
        if offset is None:
            st = bgcheck.read_state(ram)["slots"]["cur"]
            ox, oy, n = bgcheck.find_offset(img, bgcheck.expected_pens(st["vram1"], st["sx"], st["sy"]))
            offset = (ox, oy)
            say(f"window offset found: {offset} ({n} mismatches there)")
        res = bgcheck.check(img, ram, offset, cache=cache)
        p = per[snap]
        p["frames"] += 1
        p["exact"] += res["mismatches"] == 0
        p["mismatch_px"] += res["mismatches"]
        p["slots"][res["slot"]] = p["slots"].get(res["slot"], 0) + 1
        if res["mismatches"] and (p["worst"] is None or res["mismatches"] > p["worst"]["mismatches"]):
            p["worst"] = {"frame_in_snap": fin, **{k: res[k] for k in ("mismatches", "slot", "sx", "sy", "bbox")}}
            bgcheck.check(img, ram, offset, cache=cache, diff_png=OUT / f"s{snap:02d}.worst.diff.png")
        if p["first_exact"] is None and res["mismatches"] == 0:
            vr = bgcheck.read_state(ram)["slots"][res["slot"]]["vram1"]
            if vr == load_vram(meta[snap]):
                p["first_exact"] = fin
        last[snap] = (img, ram)
    for snap, (img, ram) in last.items():
        Image.fromarray(img).save(OUT / f"s{snap:02d}.png")
        if snap == max(last):              # one pair for trying the bgcheck CLI
            (OUT / f"s{snap:02d}.chip").write_bytes(ram)
        bgcheck.check(img, ram, offset, cache=cache, diff_png=OUT / f"s{snap:02d}.diff.png")
    ram = e.chip_ram()
    final = stats_of(ram)
    nv, = struct.unpack_from(">I", ram, STATUS + 4)
    log = [struct.unpack_from(">HHHHII", ram, LOG + 16 * (v & 4095)) for v in range(1, min(nv, 4096))]
    for i, p in enumerate(per):
        rows = [r for r in log if r[0] == i]
        c = np.array([r[2:] for r in rows] or [[0, 0, 0, 0]])
        p["costs_first"] = [list(r[1:]) for r in rows[:4]]   # [frame, cells, blits, cpu cc, drain cc]
        p["bg_frame"] = {"cells_max": int(c[:, 0].max()), "blits_max": int(c[:, 1].max()),
                         "cpu_cc_max": int(c[:, 2].max()), "cpu_cc_median": int(np.median(c[:, 2])),
                         "drain_cc_max": int(c[:, 3].max())}
    allc = np.array([r[2:] for r in log])
    idle = allc[allc[:, 0] == 0]
    busy = allc[allc[:, 0] > 0]
    idle_med = float(np.median(idle[:, 2])) if len(idle) else 0.0
    summary = {"frames": len(allc), "frame_cc": FRAME_CC,
               "idle_cpu_cc": ([int(idle[:, 2].min()), int(idle_med), int(idle[:, 2].max())]
                               if len(idle) else None),
               "drawing_frames": len(busy),
               "drawing_cpu_cc_max": int(busy[:, 2].max()) if len(busy) else 0,
               "drawing_drain_cc_max": int(busy[:, 3].max()) if len(busy) else 0,
               "cc_per_blit_median": (round(float(np.median((busy[:, 2] - idle_med) /
                                                             np.maximum(busy[:, 1], 1))), 1)
                                      if len(busy) else None)}
    return {"offset": list(offset) if offset else None, "started_frame": started,
            "wall_s": round(time.time() - t0, 1), "snapshots": per, "bg_stats_final": final,
            "cost_summary": summary}


_vram_cache: dict = {}


def load_vram(m: dict) -> bytes:
    return _vram_cache[m["label"]]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--budget", type=int, help="override BG_BUDGET (colour clocks per bg_frame)")
    ap.add_argument("--nasty", action="store_true", help="build with BG_NASTY (blitter priority while drawing)")
    ap.add_argument("--build-only", action="store_true")
    ap.add_argument("--search", action="store_true", help="search the window offset on the first frame")
    ap.add_argument("--max-frames", type=int, default=4000)
    a = ap.parse_args()
    adf = build(a.budget, a.nasty)
    print(f"built {adf}")
    if a.build_only:
        return 0
    import emu
    out_fd = emu._quiet_fds(OUT / "core.log")      # the core logs to stdout
    say = lambda msg: os.write(out_fd, (msg + "\n").encode())
    res = run(adf, a.search, a.max_frames, say)
    res["budget"] = a.budget
    res["nasty"] = a.nasty
    (OUT / "results.json").write_text(json.dumps(res, indent=1) + "\n")
    tot_f = sum(p["frames"] for p in res["snapshots"])
    tot_x = sum(p["exact"] for p in res["snapshots"])
    for i, p in enumerate(res["snapshots"]):
        say(f"s{i:02d} {p['label']:22s} frames {p['frames']:3d} exact {p['exact']:3d} "
              f"px {p['mismatch_px']:7d} shown@{p['first_exact']} slots {p['slots']} "
              f"cpu_max {p['bg_frame']['cpu_cc_max']:6d}cc cells_max {p['bg_frame']['cells_max']}")
    ok = tot_f > 0 and tot_x == tot_f and all(p["frames"] for p in res["snapshots"])
    say("bg_frame costs (emulated, colour clocks; 71,051 per frame): " + json.dumps(res["cost_summary"]))
    say(f"{tot_x}/{tot_f} frames pixel-exact, {sum(1 for p in res['snapshots'] if p['frames'] and p['exact'] == p['frames'])}"
          f"/{len(res['snapshots'])} snapshots all-exact; offset {res['offset']}; {res['wall_s']} s")
    emu._flush_c_stdio()
    os._exit(0 if ok else 1)


if __name__ == "__main__":
    sys.exit(main())
