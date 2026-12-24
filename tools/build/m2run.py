#!/usr/bin/env python3
"""Milestone 2 harness (docs/m2-design.md section 11, docs/m2-reference.md): the successor of
tools/build/m1run.py. `run`, `lockstep`, `speed`, `budget` and `irqpts` behave as in m1run.py;
`run` also records the M2 renderer's state, and there are new commands.

  m2run.py run --adf build/m2/X.adf --frames N --out DIR [--dump-vbl LIST] [--dump-png] [--turbo]
               [--until-vbl V] [--frame-log] [--final-dump] [--gzip] [--shot F:PNG]... [--png F]
               [--renders-raw] [--ring NAME=ADDR:N:REC]...
      As m1run.py run (exact dumps at the HAL's halt before body N with `m2.py --debug-halt`,
      DIR/ticks.csv, status.json, run.json; --dump-png: the frame shown just before the halt as
      DIR/chip_vNNNNNN.png). M2 additions: DIR/renders.csv (the per-render ring RL_* of every
      render, read after every frame; m2api.i), --frame-log adds the status v3 fields and the
      export's cur slot to DIR/frames.csv, --gzip writes chip_vNNNNNN.bin.gz (all readers accept
      both), status.json decodes status v3 and r_stats.
      --renders-raw also writes DIR/renders.bin (per render: its index as a long, then the raw
      RL record); --ring NAME=ADDR:N:REC (diagnostic builds, repeatable) reads a ring of N
      records of REC bytes behind a long count at ADDR (spr.s SPR_TRACE) every frame and
      writes DIR/NAME.bin in the same layout. Neither halts the machine.
  m2run.py lockstep --run DIR --ref REFDIR [--out O]   as m1run.py (tools/analysis/m1_lockstep.py)
  m2run.py speed --run DIR --mame REFDIR/ticks.csv [--out O]  as m1run.py
  m2run.py budget --run DIR [--from-vbl V] [--to-vbl V] [--ref REFDIR] [--out O]
      As m1run.py (CPU per frame from --frame-log -> budget.json), plus the per-render parts of
      DIR/renders.csv in the offline model's fields (REC_FIELDS of tools/analysis/m2_cachesim.py)
      -> budget_render.json and renders_model.csv.
  m2run.py irqpts --scenario S.json [--out DIR] [--watch ADDR]   as m1run.py
  m2run.py m2check --run DIR [--ref REFDIR]... [--capture C.vfr.gz]... [--rule auto|cur|best]
                   [--list-rule records|flag|flag-v|design] [--scroll-rule latch|design] [--no-diffs] [--out O] [--mode pen|rgb]
      Every dump with a screenshot (run --dump-png): (a) renderer self-check against the export
      slot on screen, (b) with MAME references, the MAME check against R(Vref) (m2check.py), from
      the first reference that has states Vref and Vref + 1 (the --ref directories in order, then
      the --capture streams). DIR/m2check.json, diffs in DIR/m2check/. Exit 0 only if every frame
      is exact (m2check.run_verdict): a mismatch, a frame whose shown render is in no export slot
      (after the first commit), a slot without VRAM shadows, an unreadable dump, a dump whose
      r_stats count tiles missing from the store (RT_DECMISS, T7), or (with a reference) a MAME
      mismatch fails the run; frames without states Vref and Vref + 1 are only counted.
  m2run.py rate --run DIR [--from-vbl V] [--to-vbl V] [--out O]
      From a --frame-log run: display rate (commits per second, period per render p50/p5),
      displayed-tag lag per frame (histogram), CPU per frame (VERTB handler + tick) and blitter
      phase per frame, render latency (snapshot to screen), the overrun and render counters over
      the window (status +$7C, +$FF8, +$FFC; criterion 4) and, after `speed`, S over the window.
      DIR/rate.json.
  m2run.py lag --run DIR[@W0-W1] [--run ...]... [--json FILE]
      The lag distributions in frames (full histograms; `rate` prints p50 and p95 of the first):
      render latency = snapshot to screen per shown render whose tag lies in the window
      (renders.csv; also split into snapshot to planning-and-blits done and done to shown, and by
      snapshot source), displayed lag = (vbl - 1) - displayed tag per frame of the window (a
      --frame-log run), checked lag = the same at the frames `m2check` checked (m2check.json; all
      of the run and those in the window). Window in vbl: @W0-W1, else that of DIR/rate.json,
      else the whole run. Prints one block per run; --json writes all of it to FILE. Reads only.
  m2run.py ref --scenario tools/scenarios/m2_X.json [--out build/m2/ref/<name>] [--capture]
               [--capture-only [--inputs REF/inputs.txt]]
      MAME reference of an M2 scenario: tools/analysis/m1_ref.py run with the scenario's
      "ref_dumps" list (dense windows: dumps V and V + 1), optional per-frame capture stream
      (tools/mame/lua/video_capture.lua chained with m1_scenario.lua), list log (the game's
      record list every frame, for the list rules of m2check.py) and write log (body and tick
      writes per vbl, the scroll registers after each body, the list range as each body left
      it: the truth of m2check.py rvcheck) -> DIR/capture/. --capture-only runs only the capture
      pass, with the compiled inputs of an existing reference (its dumps are not rewritten).
  m2run.py plan --run DIR --workload W.npz [--grouping hudstrip32] [--tiles 768] [--comp-units 357]
                [--caches BUILD.json|design|payload] [--costs C.json] [--from-vbl V] [--to-vbl V] [--out O]
      The on-target renders (renders.csv) against tools/analysis/m2_cachesim.RenderSim on the same
      snapshots in the same order (the reference plan): counts per render side by side.
  --out O (analysis commands): write the outputs into O, a view of the run made of symbolic links
  to its inputs, so a run directory of someone else stays untouched.

All Amiga figures are emulated (PUAE, WinUAE 5.3.1 core, 68EC020 cycle-exact approximation), not
real hardware. Timing unit: PAL colour clock (CCK) = 1/3,546,895 s = 4 CPU clocks.
"""
from __future__ import annotations

import argparse
import csv
import ctypes as C
import gzip
import json
import os
import statistics
import struct
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for _p in ("tools/amiga", "tools/analysis", "tools/build", "tools/assets", "tools"):
    if str(ROOT / _p) not in sys.path:
        sys.path.insert(0, str(ROOT / _p))
import m1run  # noqa: E402  (unchanged commands are delegated to it)

STATUS = 0x1FF000
CCK_HZ = 3_546_895.0
FRAME_CCK = 313 * 227
F = dict(m1run.F)
V3 = dict(export=0x10, rstart=0xE0, rdone=0xE4, rblocks=0xE8, rblt=0xEC, rfe=0xF0, rshown=0xF4, rmode=0xF8,
          rmiss=0xFC)
NEVER = 0xFFFFFFFF
RING_FIELDS = ("tag", "tick", "fsnap", "fdone", "fshown", "fecck", "deccck", "cellcck", "bltcck", "blocks", "segs",
               "npieces", "nobj", "nobjdrawn", "nhuddrawn", "tacc", "tmiss", "oacc", "omiss", "cacc", "cmiss", "src",
               "flags", "wdraw", "wrest", "hdraw", "hrest", "nclean", "ncols", "nccopy", "ncomp", "pfwords",
               "compwords", "words", "buf")


def read_chip(p: Path) -> bytes:
    b = Path(p).read_bytes()
    return gzip.decompress(b) if str(p).endswith(".gz") else b


def chip_dumps(run: Path) -> dict[int, Path]:
    """vbl -> chip dump path (chip_vNNNNNN.bin or .bin.gz)."""
    out = {}
    for p in list(run.glob("chip_v*.bin")) + list(run.glob("chip_v*.bin.gz")):
        out[int(p.name[6:12])] = p
    return out


RUN_INPUTS = ("run.json", "status.json", "ticks.csv", "frames.csv", "renders.csv", "chip_final.bin")


def view_dir(run: Path, out: str | None) -> Path:
    """Where an analysis command writes: the run directory itself, or with --out DIR a view of the
    run: DIR gets symbolic links to the run's inputs (chip_v* dumps and screenshots, run.json,
    status.json, ticks.csv, frames.csv, renders.csv), never to outputs, so another person's run
    stays untouched. Outputs that are symbolic links in DIR are replaced, not written through."""
    if not out or Path(out).resolve() == run.resolve():
        return run
    o = Path(out)
    o.mkdir(parents=True, exist_ok=True)
    for p in run.iterdir():
        if p.is_file() and (p.name.startswith("chip_v") or p.name in RUN_INPUTS):
            d = o / p.name
            if d.is_symlink() or not d.exists():
                d.unlink(missing_ok=True)
                d.symlink_to(p.resolve())
    for name in ("lockstep.json", "m2check.json", "rate.json", "speed.csv", "speed.json", "budget.json",
                 "budget_render.json", "renders_model.csv", "plan.json"):
        if (o / name).is_symlink():
            (o / name).unlink()
    return o


NO_FAST = ("a1200", "a500", "a500c")     # emu.py models without fast RAM


def fast_state(ram: bytes, model: str) -> dict:
    """A fast-profile build's run (m2.py --profile fast): where the HAL runs (status +$14, hal.s ST_FBASE: the
    fast address of LOADADDR's copy, 0 = in place), against the ranges exec listed (status +$FC0)."""
    import m2
    base = struct.unpack_from(">I", ram, STATUS + 0x14)[0]
    n = struct.unpack_from(">H", ram, STATUS + 0xFC4)[0] if ram[STATUS + 0xFC0:STATUS + 0xFC4] == b"FMEM" else 0
    rng = [struct.unpack_from(">II", ram, STATUS + 0xFC8 + 8 * i) for i in range(min(n, 6))]
    lo = base - m2.FAST_CLASSES[0][2]
    inside = base != 0 and any(a <= lo and lo + m2.FAST_BLOCK <= b for a, b in rng)
    usable = any(a >= 0x200000 and not 0xC00000 <= a < 0xE00000 for a, _ in rng)
    why = ("the HAL did not start" if ram[STATUS:STATUS + 4] != b"MUG1" else
           "" if inside or (base == 0 and model in NO_FAST and not usable) else
           "the status block shows no relocation (ST_FBASE 0)" if base == 0 else
           "ST_FBASE is not inside a range exec reported")
    fc = struct.unpack_from(">4sIIHH", ram, STATUS + 0xFB0)
    mir = {"mirror": dict(zip(("magic", "hits", "first", "mask", "mirrors"), (fc[0].decode(), *fc[1:])))} \
        if fc[0] in (b"FCK1", b"FCMR") and inside else {}
    return {**mir, "base": f"${base:08X}", "relocated": inside, "ranges": [f"${a:08X}-${b:08X}" for a, b in rng],
            "ok": not why, "why": why}


def decode_status(raw: bytes, ram: bytes | None = None) -> dict:
    d = m1run.decode_status(raw)
    d["version"] = struct.unpack_from(">I", raw, 0x9C)[0]
    if d["version"] >= 3:
        d["v3"] = {k: struct.unpack_from(">I", raw, o)[0] for k, o in V3.items()}
        d["v3"]["export"] = f"${d['v3']['export']:06X}"
        if ram is not None:
            # T2's overrun counters (hal.s ST_AOVR / ST_ROVR, T6): +$FF8 = Amiga-only overruns in
            # replay builds (criterion 4 there; +$7C counts them in free-running builds), +$FFC =
            # VERTBs that found the next tick released while the main thread still planned.
            d["v3"]["aovr"], d["v3"]["rovr"] = struct.unpack_from(">II", ram, STATUS + 0xFF8)
            if not t2_counters_valid(d):
                d["v3"]["aovr"] = d["v3"]["rovr"] = None      # the M1 HAL's tick ring is there
            import m2check
            try:
                d["r_stats"] = m2check.read_stats(ram)
                ex = m2check.read_export(ram)
                d["export"] = {"commits": ex["commits"], "cur": {k: ex["cur"][k] for k in ("tag", "src", "frame", "buf")},
                               "prev": {k: ex["prev"][k] for k in ("tag", "src", "frame", "buf")}}
            except (ValueError, KeyError) as e:
                d["export_error"] = str(e)
    return d


# ---------------------------------------------------------------------------------------- run
def cmd_run(a) -> int:
    from emu import Emu, _quiet_fds, _finish  # noqa: E402
    import m2check
    A = m2check.api()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    fast = getattr(a, "profile", "chip") == "fast"
    a.model = a.model or ("a1200f" if fast else "a1200")
    if a.dump_vbl and a.dump_vbl.startswith("@"):      # @SCENARIO.json: its "amiga_dumps" list
        a.dump_vbl = json.loads(Path(a.dump_vbl[1:]).read_text()).get("amiga_dumps", "")
    want = m1run.parse_vbls(a.dump_vbl)
    shots = {}
    for s in a.shot:
        f, _, p = s.partition(":")
        shots[int(f)] = Path(p)
    opts = dict(kv.split("=", 1) for kv in a.opt)
    if a.turbo:
        opts.setdefault("puae_floppy_speed", "0")
    out_fd = _quiet_fds(None if a.verbose else out / "emu.log")
    t0 = time.time()
    emu = Emu(a.model, [Path(a.adf)], opts)
    chip = m1run.Chip(emu)
    rows: list[str] = []
    lost = 0
    rlast = 0
    started = False
    dumps = []
    pending = list(want)
    first_frame = None
    flog: list[str] = []
    renders: dict[int, dict] = {}
    raws: dict[int, bytes] = {}
    rings = []
    for spec in a.ring:
        name, _, rest = spec.partition("=")
        addr, n, rec = (int(x, 0) for x in rest.split(":"))
        rings.append({"name": name, "addr": addr, "n": n, "rec": rec, "count": 0, "again": False,
                      "lost": 0, "recs": {}})
    stats = A["MAP_R_STATS"]
    rlog, rn, rsize = A["MAP_R_LOG"], A["MAP_RLOG_N"], A["RL_SIZE"]
    ex_cur = A["MAP_R_EXPORT"] + A["EX_CUR"]
    shot = None         # frame at which a mirroring halt was first seen
    for fr in range(1, a.frames + 1):
        emu.run(1)
        if fr in shots:
            emu.save_png(shots[fr])
        if chip.read(STATUS, 4) != b"MUG1":
            continue
        if first_frame is None:
            first_frame = fr
            if pending and not chip.st("halted"):
                chip.wl(STATUS + F["halt_at"], pending[0])
        if chip.st("halted") == 2:      # fast profile: halted, the HAL mirrors the moved regions (about 3 frames)
            if shot is None and pending and pending[0] == chip.st("vbl"):
                shot = fr               # the screen of the halt's first frame, as without the mirror
                if a.dump_png:
                    emu.save_png(out / f"chip_v{pending[0]:06d}.png")
        elif chip.st("halted"):
            vbl = chip.st("vbl")
            boot = not started and chip.st("t0") == 0 and vbl == 0
            if not boot and pending and pending[0] == vbl:
                ram = chip.read(0, 0x200000)
                p = out / f"chip_v{vbl:06d}.bin"
                if a.gzip:
                    p = p.with_name(p.name + ".gz")
                    p.write_bytes(gzip.compress(ram, 1))
                else:
                    p.write_bytes(ram)
                if a.dump_png and shot is None:
                    emu.save_png(out / f"chip_v{vbl:06d}.png")
                dumps.append({"vbl": vbl, "frame": fr if shot is None else shot, "ticks": chip.st("ticks"), "file": p.name})
                pending.pop(0)
                shot = None
            while pending and pending[0] < vbl + (0 if boot else 1):
                pending.pop(0)
            chip.wl(STATUS + F["halt_at"], pending[0] if pending else NEVER)
            chip.wl(STATUS + F["halted"], 0)
        if chip.st("t0"):
            started = True
        if a.frame_log and started:
            raw = chip.read(STATUS + 0x60, 0x1C)
            hs, _, bs, _, nm, fs, _ = struct.unpack(">7I", raw)
            v3 = struct.unpack(">8I", chip.read(STATUS + 0xE0, 32))
            cur = chip.read(ex_cur, 48)
            ctag, = struct.unpack_from(">I", cur, A["ES_TAG"])
            csrc, = struct.unpack_from(">H", cur, A["ES_SRC"])
            cfr, = struct.unpack_from(">I", cur, A["ES_FRAME"])
            commits = chip.rl(A["MAP_R_EXPORT"] + A["EX_COMMITS"])
            aovr, rovr = struct.unpack(">II", chip.read(STATUS + 0xFF8, 8))      # T6: T2's counters
            flog.append(f"{fr},{chip.st('vbl')},{nm},{hs},{bs},{fs},{chip.st('ticks')},{chip.st('frames')},"
                        + ",".join(str(x) for x in v3) + f",{commits},{ctag},{csrc},{cfr},{aovr},{rovr},"
                        + f"{chip.rl(STATUS + 0x7C)}\n")
        if started:                     # the per-render ring: keep the latest copy of each record
            cnt = chip.rl(stats + A["RT_LOGCOUNT"])
            if cnt:
                ring = chip.read(rlog, rn * rsize)
                # not record cnt - rn: r_render clears its slot (cnt mod rn) for the new record
                # before it increments RT_LOGCOUNT (r_main.s .sc); a sample there reads zeros
                for i in range(max(0, cnt - rn + 1), cnt):
                    o = (i % rn) * rsize
                    rec = {k[3:].lower(): struct.unpack_from(">I", ring, o + A[k])[0] for k in m2check.RL_LONGS}
                    rec.update({k[3:].lower(): struct.unpack_from(">H", ring, o + A[k])[0] for k in m2check.RL_WORDS_})
                    renders[i] = rec
                    if a.renders_raw:
                        raws[i] = ring[o:o + rsize]
        if started:                     # --ring: keep the latest copy of each record
            for g in rings:
                c = chip.rl(g["addr"])
                if c < g["count"]:
                    g["recs"].clear()
                    g["count"], g["again"] = 0, False
                if c != g["count"] or g["again"]:
                    g["lost"] += max(0, c - g["count"] - g["n"])
                    for i in range(max(0, g["count"] - 1, c - g["n"]), c):
                        g["recs"][i] = chip.read(g["addr"] + 4 + (i % g["n"]) * g["rec"], g["rec"])
                    g["again"] = c != g["count"]    # the newest may be half written: once more
                    g["count"] = c
        rc = chip.st("rcount")
        if rc < rlast:
            rows.clear()
            rlast = 0
        if rc != rlast:
            rnn, rsz, raddr = chip.st("rn"), chip.st("rsize"), chip.st("raddr")
            if rc - rlast > rnn:
                lost += rc - rlast - rnn
                rlast = rc - rnn
            for i in range(rlast, rc):
                rec = chip.read(raddr + (i % rnn) * rsz, 16)
                tk, vbl, busy, irq = struct.unpack(">IIII", rec)
                rows.append(f"{tk},{vbl},{busy},{irq & 0xFFFFFF},{(irq >> 24) & 0x7F},{irq >> 31},{fr}\n")
            rlast = rc
        if chip.read(STATUS + 0x18, 4) == b"CRSH":
            break
        if a.until_vbl and started and chip.st("vbl") >= a.until_vbl and not pending:
            break
    (out / "ticks.csv").write_text("tick,vbl,busy_cck,irq_cck,nirq,perturbed,frame\n" + "".join(rows))
    if a.frame_log:
        (out / "frames.csv").write_text("frame,vbl,nmeas,hal_sum,body_sum,bgf_sum,ticks,st_frames,rstart,rdone,rblocks,"
                                        "rblt,rfe,rshown,rmode,rmiss,commits,cur_tag,cur_src,cur_frame,aovr,rovr,st_overrun\n"
                                        + "".join(flog))
    with open(out / "renders.csv", "w") as f:
        f.write("index," + ",".join(RING_FIELDS) + "\n")
        for i in sorted(renders):
            f.write(f"{i}," + ",".join(str(renders[i][k]) for k in RING_FIELDS) + "\n")
    if a.renders_raw:
        (out / "renders.bin").write_bytes(b"".join(struct.pack(">I", i) + raws[i] for i in sorted(raws)))
    for g in rings:
        if g["count"]:
            i = g["count"] - 1
            g["recs"][i] = chip.read(g["addr"] + 4 + (i % g["n"]) * g["rec"], g["rec"])
        (out / f"{g['name']}.bin").write_bytes(b"".join(struct.pack(">I", i) + g["recs"][i]
                                                         for i in sorted(g["recs"])))
    ram = chip.read(0, 0x200000)
    st = decode_status(ram[STATUS:STATUS + 0x100], ram)
    (out / "status.json").write_text(json.dumps(st, indent=1) + "\n")
    if a.png:
        emu.save_png(Path(a.png))
    if a.final_dump:
        (out / "chip_final.bin").write_bytes(ram)
    dt = time.time() - t0
    res = {"adf": a.adf, "frames": emu.frames_run, "wall_s": round(dt, 1),
           "speed_x": round(emu.frames_run / 50.0 / dt, 2), "hal_started_frame": first_frame,
           "vbl": st["vbl"], "ticks": st["ticks"], "crash": st["crash"], "dumps": dumps,
           "missed_dumps": pending, "lost_tick_records": lost, "renders_logged": len(renders), "out": str(out),
           **({"rings": {g["name"]: {"count": g["count"], "kept": len(g["recs"]), "lost": g["lost"]}
                         for g in rings}} if rings else {}),
           "status": {k: st[k] for k in ("frames", "vbl", "ticks", "overrun", "unexp", "maxv", "pace_late",
                                         "pace_late1", "firstv0", "firstv1", "firstv2", "irq_n", "irq_bp",
                                         "irq_miss", "irq_fail", "clkback", "clkback_max")},
           "v3": st.get("v3"), "vertb": st["derived"]}
    if fast:
        res["model"], res["fast"] = a.model, fast_state(ram, a.model)
    (out / "run.json").write_text(json.dumps(res, indent=1) + "\n")
    _finish(out_fd, res, 1 if fast and not res["fast"]["ok"] else 0)
    return 0


# ---------------------------------------------------------------------------------------- lockstep
def cmd_lockstep(a) -> int:
    """As m1run.py lockstep, also for gzip-compressed dumps (--out: lockstep.json elsewhere)."""
    import m1_lockstep as L
    run, ref = Path(a.run), Path(a.ref)
    dst = view_dir(run, getattr(a, "out", None))
    mticks, mdumps = L.load_ref(ref)
    rows, first_bad, fast_sum, unmoved = [], None, {}, {}
    for vbl, p in sorted(chip_dumps(run).items()):
        if vbl not in mdumps:
            continue
        chip = read_chip(p)
        st = L.status_block(chip)
        lay = L.fast_layout(chip, run)
        planted = []
        if getattr(a, "plant", None) == vbl and lay and lay["moved"]:
            chip = bytearray(chip)
            planted = L.plant(chip, mdumps[vbl], lay)
        res = L.compare(chip, mdumps[vbl], L.DEFAULT_STACK, 1 << 20 if planted else 4, lay)
        bad = {k: v["diff_bytes"] for k, v in res["regions"].items() if v["strict"] and v["diff_bytes"]}
        row = {"vbl": vbl, "amiga_ticks": st["ticks"], "mame_ticks": mticks.get(vbl), "ok": res["strict_ok"], "diff": bad}
        if not res["strict_ok"]:
            row["first"] = {k: res["regions"][k]["first"][:2] for k in bad}
            if first_bad is None:
                first_bad = vbl
        if "fast" in res:
            row["fast"] = {k: res["fast"][k] for k in ("accepted", "hits", "first", "checked", "mirrors")}
            for x in res["fast"].get("unmoved", []):
                unmoved.setdefault(x, []).append(row)
            if lay["hits"]:
                bad["old_locations_written"] = lay["hits"]
        for what, at in planted:
            hit = any(int(d["amiga_addr"][1:], 16) < at + 4 and at < int(d["amiga_addr"][1:], 16) + d["len"]
                      for d in res["regions"]["workram"]["first"])
            fast_sum.setdefault("planted", []).append({"fault": what, "addr": f"${at:06X}", "vbl": vbl, "reported": hit})
        rows.append(row)
        if not a.json:
            tick = "" if row["mame_ticks"] == st["ticks"] else f" (ticks amiga {st['ticks']} mame {row['mame_ticks']})"
            print(f"vbl {vbl:6d}: {'equal' if row['ok'] else 'DIFF ' + json.dumps(bad)}{tick}")
    # a work-RAM long that holds MAME's unrelocated pointer in most dumps is no chance value: a missed field
    stale = {x: rs for x, rs in unmoved.items() if len(rs) >= 3 and 2 * len(rs) > len(rows)}
    for x, rs in stale.items():
        for r in rs:
            r["ok"] = False
            r["diff"]["unrelocated_pointers"] = r["diff"].get("unrelocated_pointers", 0) + 1
    if stale:
        first_bad = min(r["vbl"] for r in rows if not r["ok"])
        fast_sum["unrelocated"] = [f"${x:06X}" for x in sorted(stale)]
        if not a.json:
            print("work-RAM longs that hold an unrelocated pointer in most dumps: " + ", ".join(fast_sum["unrelocated"]))
    summary = {"compared": len(rows), "equal": sum(r["ok"] for r in rows), "first_differing_vbl": first_bad,
               "last_equal_vbl": max((r["vbl"] for r in rows if r["ok"]), default=None)}
    fr = [r["fast"] for r in rows if "fast" in r]
    if fr:          # moved game regions (fast profile): what was accepted, what the poison check counted
        summary["fast"] = {"dumps": len(fr), "poison_checked": sum(x["checked"] for x in fr),
                           "strict_regions": sum(x[4] for x in L.REGIONS), "hits": max(x["hits"] for x in fr),
                           "accepted": {k: sum(x["accepted"].get(k, 0) for x in fr) for k in ("wram_ptr", "spr_ptr")},
                           **fast_sum}
    if getattr(a, "plant", None) is not None:
        print(json.dumps(summary))
        ok = bool(fast_sum.get("planted")) and all(x["reported"] for x in fast_sum["planted"])
        return 0 if ok and summary["equal"] == summary["compared"] - 1 else 1
    (dst / "lockstep.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=1) + "\n")
    print(json.dumps(summary))
    return 0 if first_bad is None else 1


# ---------------------------------------------------------------------------------------- m2check
def scenario_labels(run: Path) -> list[dict]:
    """Labelled vbl windows of the run's scenario (key "labels" of an M2 scenario JSON), found
    through the ADF's build report."""
    try:
        rj = json.loads((run / "run.json").read_text())
        rep = json.loads(Path(rj["adf"]).with_suffix(".json").read_text())
        name = rep.get("scenario")
        p = ROOT / "tools" / "scenarios" / f"{name}.json"
        return json.loads(p.read_text()).get("labels", []) if p.exists() else []
    except (OSError, KeyError, ValueError):
        return []


def label_of(labels: list[dict], v: int) -> str:
    for lb in labels:
        if lb["from"] <= v < lb["to"]:
            return lb["label"]
    return ""


def m2check_refs(a, pairs) -> tuple[object | None, list[dict]]:
    """The MAME reference of m2check: every --ref (dump pairs) and then every --capture (capture
    streams), in that order; R(Vref) comes from the first that has states Vref and Vref + 1."""
    import m2check as MC
    refs, info = [], []
    as_list = lambda x: [x] if isinstance(x, (str, Path)) else list(x or [])  # noqa: E731  (callers with one path)
    for r in as_list(getattr(a, "ref", None)):
        refs.append((f"ref:{Path(r).name}", MC.MameRef(Path(r), a.list_rule, a.scroll_rule)))
        info.append({"source": refs[-1][0], "path": str(r), "dumps": len(refs[-1][1].dumps)})
    caps = as_list(getattr(a, "capture", None))
    if caps:
        want = set()
        for v, png, p in pairs:
            try:
                ex = MC.read_export(read_chip(p))
                want |= {ex["cur"]["vref"], ex["prev"]["vref"]}
            except ValueError:
                pass
        for c in caps:
            cr = MC.CaptureRef(Path(c), want, a.list_rule, a.scroll_rule)
            refs.append((f"capture:{Path(c).parent.parent.name or Path(c).name}", cr))
            info.append({"source": refs[-1][0], "path": str(c), "list_log": cr.list_log})
    if not refs:
        return None, info
    return (refs[0][1] if len(refs) == 1 else MC.MultiRef(refs)), info


def cmd_m2check(a) -> int:
    import numpy as np
    from PIL import Image
    import m2check as MC
    run = Path(a.run)
    dst = view_dir(run, getattr(a, "out", None))
    dumps = chip_dumps(run)
    pairs = [(v, run / f"chip_v{v:06d}.png", p) for v, p in sorted(dumps.items()) if (run / f"chip_v{v:06d}.png").exists()]
    ref, ref_info = m2check_refs(a, pairs)
    labels = scenario_labels(run)
    R = MC.Renderer()
    rows, cache = [], {}
    diff_dir = dst / "m2check"
    for v, png, p in pairs:
        ram = read_chip(p)
        img = np.asarray(Image.open(png).convert("RGB"))
        try:
            r = MC.check_frame(img, ram, R, ref, a.rule, a.piece_y0, cache=cache, pieces_check=bool(ref), mame_banks=a.mame_banks, mode=getattr(a, "mode", "pen"), rgb_pal=getattr(a, "rgb_pal", "tag"))
        except ValueError as e:
            rows.append({"vbl": v, "status": "error", "error": str(e)})
            continue
        bad = r.get("status") not in ("exact", "no-shadow") or bool(r.get("mame_mismatch"))
        if bad and not a.no_diffs:
            MC.check_frame(img, ram, R, ref, a.rule, a.piece_y0, diff_png=diff_dir / f"v{v:06d}.png",
                           mame_banks=a.mame_banks, mode=getattr(a, "mode", "pen"), rgb_pal=getattr(a, "rgb_pal", "tag"))
        r = {"vbl": v, "label": label_of(labels, v), **{k: x for k, x in r.items() if k not in ("mismatch_by_slot", "vbl")},
             "ram_vbl": r.get("vbl"), "mismatch_by_slot": r.get("mismatch_by_slot"),
             "decmiss": MC.read_stats(ram)["decmiss"]}      # T7: tiles missing from the store (RT_DECMISS)
        rows.append(r)
        if not a.json:
            m = r.get("mame_mismatch")
            print(f"vbl {v:6d}: {r.get('status', '?'):9s} self {r.get('self_mismatch')} slot {r.get('slot')} "
                  f"({r.get('slot_rule')}) tag {r.get('tag')} src {r.get('src')} vref {r.get('vref')} "
                  f"lag {r.get('lag_tag')} mame {m} (slot {r.get('slot_mame_mismatch')}) border {r.get('border_bad')}"
                  + (f" rgb err {r['rgb_error']} ovf {r['rgb_overflow']} pal {r.get('rgb_pal_state')}" if "rgb_error" in r else "")
                  + (f" pieces {r['pieces']['equal']}" if "pieces" in r else "") + (f" [{r['label']}]" if r["label"] else ""))
    checked = [r for r in rows if r.get("self_mismatch") is not None]
    mame = [r for r in rows if r.get("mame_mismatch") is not None]
    hist: dict = {}
    for r in checked:
        hist[r["lag_tag"]] = hist.get(r["lag_tag"], 0) + 1
    hist_ref: dict = {}
    for r in checked:
        hist_ref[r["lag_ref"]] = hist_ref.get(r["lag_ref"], 0) + 1
    cov: dict = {}
    for r in checked:
        c = cov.setdefault(r["label"] or "-", {"frames": 0, "exact": 0, "mame_exact": 0, "mame_compared": 0})
        c["frames"] += 1
        c["exact"] += r["status"] == "exact"
        if r.get("mame_mismatch") is not None:
            c["mame_compared"] += 1
            c["mame_exact"] += r["mame_mismatch"] == 0
    summ = {"frames": len(rows), "checked": len(checked), "renderer_exact": sum(r["status"] == "exact" for r in checked),
            "renderer_mismatching_frames": [r["vbl"] for r in checked if r["status"] != "exact"][:30],
            "not_checkable": {s: sum(r.get("status") == s for r in rows) for s in ("no-shadow", "no-slot", "error")},
            "slot_rules": {k: sum(r.get("slot_rule") == k for r in rows) for k in ("tag-stripe", "frame-stripe", "cur", "best")},
            "mame_compared": len(mame), "mame_exact": sum(r["mame_mismatch"] == 0 for r in mame),
            "mame_mismatching_frames": [r["vbl"] for r in mame if r["mame_mismatch"]][:30],
            "store_misses": max((r.get("decmiss") or 0 for r in rows), default=0),
            "pieces_compared": sum("pieces" in r for r in rows),
            "pieces_equal": sum(r.get("pieces", {}).get("equal", False) for r in rows),
            "lag_tag_histogram": dict(sorted(hist.items())), "lag_ref_histogram": dict(sorted(hist_ref.items())),
            "vram_equal": sum(all(r.get("vram_equal") or [False]) for r in rows),
            "scroll_equal": sum(bool(r.get("scroll_equal")) for r in rows),
            "slot_vs_mame_compared": sum(r.get("slot_mame_mismatch") is not None for r in rows),
            "slot_vs_mame_exact": sum(r.get("slot_mame_mismatch") == 0 for r in rows),
            "slot_vs_mame_mismatching_frames": [r["vbl"] for r in rows if r.get("slot_mame_mismatch")][:30],
            "rv_cases": {k: sorted({str(r.get(k)) for r in mame}) for k in ("rv_list_case", "rv_scroll_case")},
            "mame_by_source": {src: {"compared": sum(1 for r in mame if r.get("rv_source", ref_info[0]["source"]) == src),
                                     "exact": sum(1 for r in mame if r.get("rv_source", ref_info[0]["source"]) == src
                                                  and r["mame_mismatch"] == 0)}
                               for src in [i["source"] for i in ref_info]},
            "references": ref_info,
            "list_rule": a.list_rule, "scroll_rule": a.scroll_rule,
            "coverage_by_label": cov, "piece_y0": a.piece_y0, "rule": a.rule}
    summ["verdict"] = MC.run_verdict(rows, ref is not None)
    if getattr(a, "mode", "pen") == "rgb":     # M3 S2: the RGB check (m2check._rgb_frame); errors fail the verdict
        rg = [r for r in rows if r.get("rgb_compared") is not None]
        summ["mode"] = "rgb"
        summ["rgb"] = {"compared_px": sum(r["rgb_compared"] for r in rg), "compared_frames": len(rg),
                       "error_px": sum(r["rgb_error"] for r in rg), "error_frames": sum(r["rgb_error"] > 0 for r in rg),
                       "overflow_px": sum(r["rgb_overflow"] for r in rg),
                       "overflow_frames": sum(r["rgb_overflow"] > 0 for r in rg),
                       "error_frame_list": [r["vbl"] for r in rg if r["rgb_error"]][:30],
                       "left_out_src": {k: sum(r.get("rgb_left_out_src") == k for r in rg) for k in ("given", "shared")},
                       "timing_px": sum(r.get("rgb_timing") or 0 for r in rg),    # item 88: V vs V + 1 refs
                       "timing_frames": sum(bool(r.get("rgb_timing")) for r in rg), "pal": getattr(a, "rgb_pal", "tag"),
                       "pal_states": {k: sum(r.get("rgb_pal_state") == k for r in rg) for k in ("v", "next")},
                       "no_ref": [r["vbl"] for r in rows if r.get("status") == "no-ref"][:30]}
        for k in ("compared", "error", "overflow"):
            print(f"rgb_{k}: {summ['rgb'][k + '_px']} px in {summ['rgb'][k + '_frames']} frames")
        print(f"rgb_timing: {summ['rgb']['timing_px']} px in {summ['rgb']['timing_frames']} frames (state Vref vs Vref + 1 references differ; reference rgb_pal {summ['rgb']['pal']}; never an error)")
    (dst / "m2check.json").write_text(json.dumps({"summary": summ, "rows": rows}, indent=1, default=str) + "\n")
    print(json.dumps(summ, default=str))
    return 0 if summ["verdict"]["pass"] else 1


# ---------------------------------------------------------------------------------------- rate
def t2_counters_valid(st: dict) -> bool:
    """Status +$FF8 / +$FFC hold T2's overrun counters only where the HAL's tick ring ends below
    them (T2's HAL: 236 records end at +$FC0; the M1 HAL's 240 records reach +$1000)."""
    try:
        return int(st["raddr"]) + int(st["rn"]) * int(st["rsize"]) <= STATUS + 0xFF8
    except (KeyError, TypeError, ValueError):
        return False


def window_counters(sel: list[dict], t2: bool = True) -> dict:
    """Counters of the frame log over the window: the last frame whose vbl is at most --to-vbl minus
    the first frame whose vbl is at least --from-vbl (what a pair of dumps at those two vbls
    gives). Columns that the run's HAL does not provide are left out."""
    if not sel:
        return {}
    base, last = sel[0], sel[-1]
    out = {}
    for k, name in (("commits", "commits"), ("rstart", "renders_started"), ("rdone", "renders_done"),
                    ("rblocks", "blocks"), ("rmiss", "mode_misses"), ("ticks", "ticks"),
                    ("st_overrun", "st_overrun_7c"), ("aovr", "amiga_only_overruns_ff8"),
                    ("rovr", "planning_overruns_ffc")):
        if k in ("aovr", "rovr") and not t2:
            out[name] = None            # the M1 HAL: tick records there, not counters
        elif k in last and last[k] not in ("", None):
            out[name] = int(last[k]) - int(base[k])
    return out


def speed_window(src: list[Path], w0: int, w1: int) -> dict | None:
    """S over the window from a speed.csv (m2run.py speed): ticks used whose Amiga end vbl is in
    (w0, w1]."""
    for d in src:
        p = d / "speed.csv"
        if p.exists():
            S = [float(x["S"]) for x in csv.DictReader(open(p)) if x["used"] == "1"
                 and w0 < int(x["amiga_vbl_end"]) <= (w1 or 1 << 30)]
            return {"file": str(p), **m1run.dist(S)} if S else {"file": str(p), "n": 0}
    return None


def cmd_rate(a) -> int:
    run = Path(a.run)
    dst = view_dir(run, getattr(a, "out", None))
    fr = list(csv.DictReader(open(run / "frames.csv")))
    if not fr or "commits" not in fr[0]:
        raise SystemExit("rate: frames.csv has no M2 columns (run with m2run.py run --frame-log)")
    ticks: dict[int, list] = {}
    for r in csv.DictReader(open(run / "ticks.csv")):
        ticks.setdefault(int(r["frame"]), []).append(r)
    sel = [r for r in fr if int(r["vbl"]) >= a.from_vbl and (not a.to_vbl or int(r["vbl"]) <= a.to_vbl)]
    periods, lags, lags_ref, cpu, blt, shown_changes = [], {}, {}, [], [], 0
    last_commit_frame = None
    prev = None
    for r in sel:
        f = int(r["frame"])
        if prev is not None and int(r["commits"]) != int(prev["commits"]):
            shown_changes += 1
            if last_commit_frame is not None:
                periods.append(f - last_commit_frame)
            last_commit_frame = f
        if int(r["cur_tag"]):
            lg = int(r["vbl"]) - 1 - int(r["cur_tag"])
            lr = lg + (1 if int(r["cur_src"]) == 1 else 0)
            lags[lg] = lags.get(lg, 0) + 1
            lags_ref[lr] = lags_ref.get(lr, 0) + 1
        if prev is not None and int(r["nmeas"]) - int(prev["nmeas"]) == 1:
            h = int(r["hal_sum"]) - int(prev["hal_sum"])
            t = sum(int(x["busy_cck"]) for x in ticks.get(f, []))
            cpu.append((h + t) / FRAME_CCK * 100)
        blt.append(int(r["rblt"]) / FRAME_CCK * 100)
        prev = r
    nfr = len(sel)
    rates = [50.0 / p for p in periods if p > 0]
    rend = list(csv.DictReader(open(run / "renders.csv"))) if (run / "renders.csv").exists() else []
    # T6: only the renders whose tag lies in the window (it counted every render of the run before)
    lat = [int(r["fshown"]) - int(r["fsnap"]) for r in rend if int(r["fshown"]) and int(r["fsnap"])
           and int(r["tag"]) >= a.from_vbl and (not a.to_vbl or int(r["tag"]) <= a.to_vbl)]
    res = {"run": str(run), "frames": nfr, "vbl_range": [a.from_vbl, a.to_vbl], "commits": shown_changes,
           "display_rate_hz_mean": round(shown_changes / nfr * 50, 2) if nfr else None,
           "display_period_frames": m1run.dist(periods, 2), "display_rate_hz_per_render": {
               "p50": round(m1run.pct(rates, 0.5), 2) if rates else None,
               "p5": round(m1run.pct(rates, 0.05), 2) if rates else None},
           "displayed_tag_lag_histogram": dict(sorted(lags.items())),
           "displayed_ref_lag_histogram": dict(sorted(lags_ref.items())),
           "cpu_pct_of_frame": m1run.dist(cpu, 1), "blitter_phase_pct_of_frame": m1run.dist(blt, 1),
           "render_latency_frames_snapshot_to_shown": m1run.dist(lat, 1), "renders_logged": len(rend),
           # criterion 4 (design 11): the overrun counters of T2's HAL over the window (+$7C counts
           # only replay bodies; +$FF8 = Amiga-only overruns in replay builds) and S over the window
           "window_counters": window_counters(sel, t2_counters_valid(json.loads((run / "status.json").read_text()))
                                               if (run / "status.json").exists() else False),
           "S_window": speed_window([dst, run], a.from_vbl, a.to_vbl),
           "note": "emulated (PUAE); lag = (vbl - 1) - displayed tag; ref lag uses Vref = tag - 1 for VERTB snapshots; "
                   "window counters need T2's HAL (the M1 HAL's status +$FC0-$FFF hold tick records)"}
    (dst / "rate.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))
    return 0


# ------------------------------------------------------------------------------------------- lag
def _hist(xs: list[int]) -> dict:
    """The figures of m1run.dist plus the full histogram {value: count}."""
    h: dict[int, int] = {}
    for x in xs:
        h[x] = h.get(x, 0) + 1
    return {**m1run.dist(xs, 2), "histogram": dict(sorted(h.items()))}


def lag_of_run(run: Path, w0: int | None = None, w1: int | None = None) -> dict:
    """The lag distributions of one run (module doc, `lag`). The selections are those of `rate`
    (renders with a snapshot and a shown frame whose tag lies in the window; frames of the window
    with a displayed tag), so the figures equal rate.json's for the same window."""
    window_from = "given"
    if w0 is None:
        if (run / "rate.json").exists():
            w0, w1 = json.loads((run / "rate.json").read_text())["vbl_range"]
            window_from = "rate.json"
        else:
            w0, w1, window_from = 1, 0, "whole run"

    def inw(v: int) -> bool:
        return v >= w0 and (not w1 or v <= w1)

    res: dict = {"run": str(run), "vbl_range": [w0, w1], "window_from": window_from}
    if (run / "renders.csv").exists():
        rend = [{k: int(v) for k, v in r.items()} for r in csv.DictReader(open(run / "renders.csv"))]
        sh = [r for r in rend if r["fshown"] and r["fsnap"] and inw(r["tag"])]
        res["render_latency"] = {
            "snapshot_to_shown": _hist([r["fshown"] - r["fsnap"] for r in sh]),
            "snapshot_to_done": _hist([r["fdone"] - r["fsnap"] for r in sh]),
            "done_to_shown": _hist([r["fshown"] - r["fdone"] for r in sh]),
            "tick_end_snapshots": _hist([r["fshown"] - r["fsnap"] for r in sh if r["src"] != 1]),
            "vertb_snapshots": _hist([r["fshown"] - r["fsnap"] for r in sh if r["src"] == 1])}
    if (run / "frames.csv").exists():
        fr = list(csv.DictReader(open(run / "frames.csv")))
        if fr and "cur_tag" in fr[0]:
            sel = [r for r in fr if inw(int(r["vbl"])) and int(r["cur_tag"])]
            lg = [int(r["vbl"]) - 1 - int(r["cur_tag"]) for r in sel]
            res["displayed_lag"] = {
                "to_tag": _hist(lg),
                "to_vref": _hist([x + (1 if int(r["cur_src"]) == 1 else 0) for x, r in zip(lg, sel)])}
    if (run / "m2check.json").exists():
        rows = [r for r in json.loads((run / "m2check.json").read_text())["rows"] if "lag_tag" in r]
        res["checked_lag"] = {
            "to_tag": _hist([r["lag_tag"] for r in rows]),
            "to_vref": _hist([r["lag_ref"] for r in rows]),
            "to_tag_in_window": _hist([r["lag_tag"] for r in rows if inw(r["vbl"])])}
    return res


def cmd_lag(a) -> int:
    out = []
    for spec in a.run:
        d, _, w = spec.partition("@")
        w0, w1 = (int(x) for x in w.split("-")) if w else (None, None)
        res = lag_of_run(Path(d), w0, w1)
        out.append(res)
        print(f"{Path(d).name}: vbl {res['vbl_range'][0]}-{res['vbl_range'][1] or 'end'} ({res['window_from']})")
        for grp, title in (("render_latency", "render latency"), ("displayed_lag", "displayed lag"),
                           ("checked_lag", "checked lag")):
            for k, h in res.get(grp, {}).items():
                if not h["n"]:
                    continue
                print(f"  {title + ', ' + k:42s} n {h['n']:6d}  p50 {h['median']:g}  p95 {h['p95']:g}  "
                      f"max {h['max']:g}  mean {h['mean']:g}")
                print("      " + " ".join(f"{v}:{c}" for v, c in h["histogram"].items()))
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps({"unit": "frames (emulated, PUAE)", "runs": out}, indent=1) + "\n")
    return 0 if all("render_latency" in r for r in out) else 1


# ---------------------------------------------------------------------------------------- budget
def per_render_fields(rend: list[dict], vbl_rows: dict | None = None) -> list[dict]:
    """renders.csv rows -> the offline model's REC_FIELDS (m2_cachesim.py), with the unit costs of
    its Costs() to turn word counts into CCK where the model counts CCK. Fields the target does not
    measure stay None. The raw RL_* values are kept under 'rl'."""
    import m2_cachesim as CS
    Cst = CS.Costs()
    out = []
    for i, r in enumerate(rend):
        g = {k: int(v) for k, v in r.items()}
        src = g["src"]
        vref = g["tag"] - (1 if src == 1 else 0)
        rec = dict.fromkeys(CS.REC_FIELDS)
        # RL_WDRAW/WREST/HDRAW/HREST are plane-words (spr.s: word columns x lines x 8 planes); the
        # model's w_dirty/h_dirty are word columns x lines and draw_wl/rest_wl cost one word column
        # and line over all 8 planes, so divide by 8 (T6; T4 had left the unit open).
        rec.update(i=i, w_obj=g["nobj"], w_dirty_obj=g["nobjdrawn"], h_dirty_obj=g["nhuddrawn"],
                   w_dirty=g["wdraw"] // 8, h_dirty=g["hdraw"] // 8,
                   w_draw=round(g["wdraw"] / 8 * Cst.draw_wl, 1), w_rest=round(g["wrest"] / 8 * Cst.rest_wl, 1),
                   h_draw=round(g["hdraw"] / 8 * Cst.draw_wl, 1), h_rest=round(g["hrest"] / 8 * Cst.rest_wl, 1),
                   cb_cells=g["nclean"], cb_cck=g["nclean"] * (Cst.cell_words * Cst.ad + Cst.gap),
                   cols=g["ncols"], cells=g["nccopy"], pf_cck=g["pfwords"] * Cst.ad,
                   comp_acc=g["oacc"], comp_miss=g["omiss"], comp_pieces=g["ncomp"], comp_cck=g["compwords"] * Cst.ad,
                   tile_acc=g["tacc"], tile_miss=g["tmiss"], cell_acc=g["cacc"], cell_miss=g["cmiss"],
                   # RL_FECCK is the whole planning's CPU (snapshot to bq_submit, every segment), so
                   # it already holds RL_DECCCK and RL_CELLCCK (T6: they were added on top before)
                   blit_cck=g["bltcck"], cpu_cck=g["fecck"])
        if vbl_rows and vref in vbl_rows:
            vr = vbl_rows[vref]
            rec.update(d6=int(vr["d6"], 16), d5=int(vr["d5"], 16), pl=int(vr["players_1a9"]))
        rec["rl"] = g
        rec["vref"] = vref
        out.append(rec)
    return out


def cmd_budget(a) -> int:
    """m1run.py budget unchanged (DIR/budget.json), then the per-render parts in the offline
    model's fields (DIR/budget_render.json, DIR/renders_model.csv)."""
    run = Path(a.run)
    res = {}
    if (run / "frames.csv").exists():
        m1run.cmd_budget(a)
    rp = run / "renders.csv"
    if rp.exists():
        rend = list(csv.DictReader(open(rp)))
        # T6: --from-vbl / --to-vbl also select the renders (by tag), as they select frames
        if a.from_vbl is not None:
            rend = [r for r in rend if int(r["tag"]) >= a.from_vbl]
        if a.to_vbl:
            rend = [r for r in rend if int(r["tag"]) <= a.to_vbl]
        vbl_rows = None
        if a.ref:
            vbl_rows = {int(r["vbl"]): r for r in csv.DictReader(open(Path(a.ref) / "vbl.csv"))}
        recs = per_render_fields(rend, vbl_rows)
        keys = [k for k in recs[0] if k not in ("rl", "i", "vref") and recs[0][k] is not None] if recs else []
        summ = {k: m1run.dist([r[k] for r in recs if r[k] is not None], 1) for k in keys}
        raw = {k: m1run.dist([r["rl"][k] for r in recs], 1) for k in RING_FIELDS if k not in ("tag", "tick", "buf")}
        res["per_render"] = {"renders": len(recs), "model_fields": summ, "raw_rl": raw,
                             "units": "counts as on target; *_draw/*_rest/cb_cck/pf_cck/comp_cck = target words x "
                                      "the model's Costs() unit costs (CCK, est.); blit_cck and cpu_cck measured "
                                      "(emulated); w_dirty/h_dirty = draw word columns x lines (RL_WDRAW/HDRAW plane-words / 8)"}
        with open(run / "renders_model.csv", "w") as f:
            cols = ["vref"] + [k for k in recs[0] if k not in ("rl", "vref")] if recs else []
            f.write(",".join(cols) + "\n")
            for r in recs:
                f.write(",".join("" if r[c] is None else str(r[c]) for c in cols) + "\n")
    if res:
        (run / "budget_render.json").write_text(json.dumps(res, indent=1) + "\n")
        print(json.dumps({"per_render": {"renders": res["per_render"]["renders"],
                                         "file": str(run / "budget_render.json")}}))
    return 0


# ---------------------------------------------------------------------------------------- ref
# The list log of a capture (m2check.LIST_LOG, read by m2check.CaptureRef): at every frame_done,
# the same point as video_capture.lua's capture frame, the game's record list (end pointer A5 +
# $168, flag byte A5 + $19E, high water A5 + $C76, the 5-byte records from A5 + $C7A; A5 = $1C0000;
# docs/spr-renderer.md 2). Written into the capture directory at run time (build/ only). It reads
# memory only.
LIST_LOG_LUA = r"""-- generated by tools/build/m2run.py ref --capture: the record list of every frame
local out = os.getenv("MUG_OUT")
local sp = manager.machine.devices[":maincpu"].spaces["program"]
local scr = manager.machine.screens[":screen"]
local f = assert(io.popen("gzip -1 > '" .. out .. "/lists.bin.gz'", "w"))
local closed = false
local function close() if not closed then closed = true; f:close() end end
m2_list_log_stop = emu.add_machine_stop_notifier(close)
m2_list_log_sub = emu.register_frame_done(function()
  if closed then return end
  local endp = sp:read_u32(0x1c0168)
  local n = (endp - 0x1c0c7a + 4) // 5
  if n < 0 then n = 0 end
  if n > 974 then n = 974 end
  f:write(string.pack(">c4I4I4BI4H", "LST1", scr:frame_number(), endp, sp:read_u8(0x1c019e), sp:read_u32(0x1c0c76), n))
  if n > 0 then f:write(sp:read_range(0x1c0c7a, 0x1c0c7a + 5 * n - 1, 8)) end
end)
"""

# The write log of a capture (m2check.WRITE_LOG and LIST_END_LOG, read by m2check.rvcheck): who
# wrote the video state in each vbl interval [IRQ entry V, IRQ entry V + 1). An IRQ entry is a read
# of the level-6 autovector $000078, counted as m1_scenario.lua counts vbls, so the interval of vbl V
# holds body V and then the tick code that runs until IRQ V + 1. A write is a body write when the
# CPU's interrupt mask (SR bits 8-10) is 6 or more (the level-6 handler runs at mask 6; the game's
# main loop runs below it, measured: mask 4), else a tick write. Per interval, one text line: the
# scroll-register shadow ($0C0000-$0C0007) at the IRQ entry and after the body's last write, the
# body and tick write counts of six regions (VRAM layer 0, layer 1, sprite entries 0-49 and
# 350-1023 ("fixed"), sprite entries 50-349 ("list"), the scroll registers, palette RAM), the
# number of body writes that came after a tick write in the same interval (0 expected), and 1 if
# the list range was saved. At the first tick write into entries 50-349 of an interval, those
# entries are saved before the write (listend.bin.gz: 'LEN1', vbl, 4,800 bytes): the list range as
# the body left it. It reads memory only. Written into the capture directory at run time (build/).
WRITE_LOG_LUA = r"""-- generated by tools/build/m2run.py ref --capture: who wrote the video state, per vbl
local out = os.getenv("MUG_OUT")
local cpu = manager.machine.devices[":maincpu"]
local sp = cpu.spaces["program"]
local srs = cpu.state["SR"]
local f = assert(io.popen("gzip -1 > '" .. out .. "/writes.txt.gz'", "w"))
local g = assert(io.popen("gzip -1 > '" .. out .. "/listend.bin.gz'", "w"))
local closed = false
local v = -1
local sh = {0, 0, 0, 0}
local pre = {0, 0, 0, 0}
local bend = {0, 0, 0, 0}
local n = {}
local NR = 6
local tick_seen, order, snap = false, 0, 0
local function reset() for i = 0, 2 * NR - 1 do n[i] = 0 end end
reset()
f:write("# vbl pre0 pre1 pre2 pre3 end0 end1 end2 end3 b_vram0 t_vram0 b_vram1 t_vram1 b_fixed t_fixed " ..
        "b_list t_list b_scroll t_scroll b_pal t_pal order listend\n")
local function flush()
  if v < 0 then return end
  local s = {v, pre[1], pre[2], pre[3], pre[4], bend[1], bend[2], bend[3], bend[4]}
  for i = 0, 2 * NR - 1 do s[#s + 1] = n[i] end
  s[#s + 1] = order; s[#s + 1] = snap
  f:write(table.concat(s, " "), "\n")
end
local function hit(r)
  local body = ((srs.value >> 8) & 7) >= 6
  if body then
    if tick_seen then order = order + 1 end
  else
    tick_seen = true
  end
  local k = 2 * r + (body and 0 or 1)
  n[k] = n[k] + 1
  return body
end
m2_wlog_taps = {}
local T = m2_wlog_taps
T[#T + 1] = sp:install_read_tap(0x78, 0x7b, "m2_wlog_vec", function(o, d, m)
  if o ~= 0x78 or closed then return end
  flush()
  v = v + 1
  for i = 1, 4 do pre[i] = sh[i]; bend[i] = sh[i] end
  reset(); tick_seen = false; order = 0; snap = 0
end)
T[#T + 1] = sp:install_write_tap(0x080000, 0x080fff, "m2_wlog_vram0", function(o, d, m) hit(0) end)
T[#T + 1] = sp:install_write_tap(0x082000, 0x082fff, "m2_wlog_vram1", function(o, d, m) hit(1) end)
T[#T + 1] = sp:install_write_tap(0x200000, 0x20031f, "m2_wlog_fixlo", function(o, d, m) hit(2) end)
T[#T + 1] = sp:install_write_tap(0x2015e0, 0x203fff, "m2_wlog_fixhi", function(o, d, m) hit(2) end)
T[#T + 1] = sp:install_write_tap(0x200320, 0x2015df, "m2_wlog_list", function(o, d, m)
  if not hit(3) and snap == 0 and not closed then
    snap = 1
    g:write(string.pack(">c4i4I2", "LEN1", v, 4800), sp:read_range(0x200320, 0x2015df, 8))
  end
end)
T[#T + 1] = sp:install_write_tap(0x0c0000, 0x0c0007, "m2_wlog_scroll", function(o, d, m)
  local body = hit(4)
  local r = ((o - 0x0c0000) >> 1) + 1
  sh[r] = (sh[r] & ~m) | (d & m)
  if body then for i = 1, 4 do bend[i] = sh[i] end end
end)
T[#T + 1] = sp:install_write_tap(0x100000, 0x1005ff, "m2_wlog_pal", function(o, d, m) hit(5) end)
m2_wlog_stop = emu.add_machine_stop_notifier(function()
  if closed then return end
  flush()
  closed = true
  f:close(); g:close()
end)
"""


def cmd_ref(a) -> int:
    """MAME reference of an M2 scenario: dumps from the scenario's "ref_dumps" (m1run list syntax)."""
    import m1_scenario
    sc = json.loads(Path(a.scenario).read_text())
    m1_scenario.validate(sc)
    out = Path(a.out or ROOT / "build" / "m2" / "ref" / sc["name"]).resolve()
    dumps = m1run.parse_vbls(sc.get("ref_dumps", "")) or None
    end = sc.get("end")
    t0 = time.time()
    inputs = Path(a.inputs).resolve() if a.inputs else out / "inputs.txt"
    if a.capture_only:
        # the capture pass alone, with the compiled inputs of an existing reference (its dumps stay
        # where they are; MAME is deterministic, and m2check.rvcheck checks the alignment)
        if not inputs.exists():
            raise SystemExit(f"--capture-only needs the compiled inputs: {inputs} (give --inputs REF/inputs.txt)")
        a.capture = True
        res, rc = {"out": str(out), "inputs": str(inputs)}, 0
    else:
        cmd = [sys.executable, str(ROOT / "tools/analysis/m1_ref.py"), "run", str(Path(a.scenario).resolve()),
               "--out", str(out)]
        if dumps:
            cmd += ["--dumps", ",".join(str(v) for v in dumps if v <= end)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        rc = r.returncode
        res = {"out": str(out), "rc": r.returncode, "dumps": len(dumps or []), "stdout": r.stdout.strip()[-800:],
               "seconds": round(time.time() - t0, 1)}
    if a.capture:
        cap = out / "capture"
        cap.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ, M1_INPUTS=str(inputs), M1_DUMP_AT="", M1_SNAP="0", CPU_SNAP="0",
                   CPU_BOT="0", VIDEO_SNAP_EVERY="0", VIDEO_RAM_EVERY="600")
        ll = cap / "list_log.lua"
        ll.write_text(LIST_LOG_LUA)
        wl = cap / "write_log.lua"
        wl.write_text(WRITE_LOG_LUA)
        c2 = [sys.executable, str(ROOT / "tools/mame/run.py"), "--pre-lua", str(ROOT / "tools/mame/lua/m1_scenario.lua"),
              "--pre-lua", str(ll), "--pre-lua", str(wl), "--lua", str(ROOT / "tools/mame/lua/video_capture.lua"),
              "--frames", "0", "--seconds", str(end // 55 + 60), "--out", str(cap)]
        with open(cap / "mame.log", "w") as log:
            r2 = subprocess.run(c2, env=env, stdout=log, stderr=subprocess.STDOUT)
        res["capture_rc"] = r2.returncode
        res["capture"] = str(cap / "capture.vfr.gz")
        res["list_log"] = str(cap / "lists.bin.gz")
        res["write_log"] = str(cap / "writes.txt.gz")
        res["seconds"] = round(time.time() - t0, 1)
        rc = rc or r2.returncode
    print(json.dumps(res, indent=1))
    return 0 if rc == 0 else 1


# ---------------------------------------------------------------------------------------- plan
def cmd_plan(a) -> int:
    """On-target renders vs m2_cachesim.RenderSim (the reference plan) for the same snapshots in
    the same order. Workload snapshot i holds R(frame[i]) (m2_workload.py), so a render whose Vref
    is V is the model's snapshot with frame V. Both run double-buffered; the model plans every
    on-target render in order (so its caches see the same history), with the payload's cache sizes
    (--tiles, --comp-units: spr.s's default placement, 768 tile entries and 357 composed units of
    160 bytes) and optionally the unit costs of --costs (m2_cachesim.load_costs); renders shown on
    screen (RL_FSHOWN != 0) with a tag in [--from-vbl, --to-vbl] are compared. Folds in T6's
    plancmp.py (build/m2/t6/scripts/)."""
    import numpy as np
    import m2_cachesim as CS
    from m2_workload import Workload
    run = Path(a.run)
    dst = view_dir(run, getattr(a, "out", None))
    rend = list(csv.DictReader(open(run / "renders.csv")))
    W = Workload(Path(a.workload), a.grouping)
    idx_of = {int(f): i for i, f in enumerate(W.frame)}
    fields, prov = CS.load_costs(a.costs) if a.costs else ({}, {})
    C = CS.Costs(**({"planner": "minimal"} | fields))
    if getattr(a, "caches", None):
        # T6 (T5's request): the sizes of the payload itself (an m2.py build report's
        # renderer_caches) or an m2_cachesim.CACHE_SIZES name; overrides --tiles / --comp-units
        cz = CS.cache_sizes(a.caches)
        a.tiles, a.comp_units = cz["tiles"], cz["comp_bytes"] // 160
        cells = cz["cells"]
    else:
        cells = CS.DEFAULT_CELLS
    sim = CS.RenderSim(W, nbuf=2, costs=C, tiles=a.tiles, cells=cells)
    sim.comp = CS.Ring(a.comp_units * 160)
    rows, skipped, outside = [], 0, 0
    cmp_fields = [("cb_cells", "nclean"), ("cols", "ncols"), ("cells", "nccopy"), ("w_obj", "nobj"),
                  ("w_dirty_obj", "nobjdrawn"), ("h_dirty_obj", "nhuddrawn"), ("comp_acc", "oacc"),
                  ("comp_miss", "omiss"), ("tile_acc", "tacc"), ("tile_miss", "tmiss"), ("cell_acc", "cacc"),
                  ("cell_miss", "cmiss")]
    last = -1
    for r in rend:
        g = {k: int(v) for k, v in r.items()}
        vref = g["tag"] - (1 if g["src"] == 1 else 0)
        i = idx_of.get(vref)
        if i is None or i <= last:
            skipped += 1
            continue
        rec = sim.render(i)
        last = i
        if g["tag"] < a.from_vbl or (a.to_vbl and g["tag"] > a.to_vbl) or (not a.all_renders and g["fshown"] == 0):
            outside += 1
            continue
        blit_model = sum(rec[k] or 0 for k in ("w_draw", "w_rest", "h_draw", "h_rest", "cb_cck", "pf_cck", "comp_cck"))
        rows.append({"vref": vref, **{m: (rec[m], g[t]) for m, t in cmp_fields},
                     "w_dirty_wl": (rec["w_dirty"], g["wdraw"] // 8), "h_dirty_wl": (rec["h_dirty"], g["hdraw"] // 8),
                     "blit_cck": (round(rec["blit_cck"]), g["bltcck"]), "cpu_cck": (round(rec["cpu_cck"]), g["fecck"]),
                     "blit_demand_model": round(blit_model), "words_target": g["words"]})

    def stat(k, j):
        v = np.array([x[k][j] for x in rows], dtype=float)
        return {"mean": round(float(v.mean()), 2), "p50": float(np.median(v))} if len(v) else None
    eq = {m: sum(1 for x in rows if x[m][0] == x[m][1]) for m, _ in cmp_fields}
    res = {"run": str(run), "workload": a.workload, "renders_compared": len(rows), "skipped": skipped,
           "not_compared_window_or_not_shown": outside, "equal_per_field": eq, "fields": [m for m, _ in cmp_fields],
           "cache": {"tiles": a.tiles, "comp_units": a.comp_units, "cells": cells, "from": getattr(a, "caches", None)},
           "costs": a.costs, "costs_provenance": prov,
           "model_vs_target": {k: {"model": stat(k, 0), "target": stat(k, 1)}
                               for k in [m for m, _ in cmp_fields] + ["w_dirty_wl", "h_dirty_wl", "blit_cck", "cpu_cck"]},
           "model_blit_demand_mean": round(float(np.mean([x["blit_demand_model"] for x in rows]))) if rows else None,
           "target_blit_words_mean": round(float(np.mean([x["words_target"] for x in rows]))) if rows else None,
           "note": "pairs are (model, target); the model plans the same snapshot sequence double-buffered; "
                   "blit_cck and cpu_cck of the target are measured (emulated), the model's are est."}
    (dst / "plan.json").write_text(json.dumps({"summary": res, "rows": rows}, indent=1, default=str) + "\n")
    print(json.dumps({k: v for k, v in res.items() if k != "costs_provenance"}, indent=1, default=str))
    return 0


# ---------------------------------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--adf", required=True)
    r.add_argument("--frames", type=int, required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--dump-vbl", help="vbl list (0,10,600-900/60) or @SCENARIO.json (its amiga_dumps)")
    r.add_argument("--shot", action="append", default=[], help="FRAME:PNG")
    r.add_argument("--png", help="screenshot at the end")
    r.add_argument("--final-dump", action="store_true")
    r.add_argument("--frame-log", action="store_true")
    r.add_argument("--dump-png", action="store_true")
    r.add_argument("--gzip", action="store_true", help="write chip_vNNNNNN.bin.gz")
    r.add_argument("--turbo", action="store_true")
    r.add_argument("--until-vbl", type=int)
    r.add_argument("--opt", action="append", default=[])
    r.add_argument("--model", help="emulated machine (tools/amiga/emu.py MODELS; default a1200, --profile fast: a1200f)")
    r.add_argument("--profile", default="chip", choices=("chip", "fast"),
                   help="fast: an m2.py --profile fast build; exit 1 unless the status block shows it relocated "
                        "(or in place, on a machine without fast RAM)")
    r.add_argument("--renders-raw", action="store_true", help="also write renders.bin (index, raw RL record)")
    r.add_argument("--ring", action="append", default=[], metavar="NAME=ADDR:N:REC",
                   help="read a count-prefixed record ring every frame -> NAME.bin (diagnostic builds)")
    r.add_argument("--verbose", action="store_true")
    ls = sub.add_parser("lockstep")
    ls.add_argument("--run", required=True)
    ls.add_argument("--ref", required=True)
    ls.add_argument("--json", action="store_true")
    ls.add_argument("--out", help="write lockstep.json here (a view of the run), not into the run")
    ls.add_argument("--plant", type=int, metavar="VBL", help="negative controls (fast profile with moved work RAM or sprite "
                    "buffer): plant faults into this dump's copy; exit 0 if all are reported and nothing else; writes no file")
    bu = sub.add_parser("budget")
    bu.add_argument("--run", required=True)
    bu.add_argument("--from-vbl", type=int, default=1)
    bu.add_argument("--to-vbl", type=int, default=0)
    bu.add_argument("--ref", help="MAME reference dir: scene labels (d6/d5/players) per render")
    bu.add_argument("--out", help="write budget.json, budget_render.json and renders_model.csv here (a view of the run)")
    ip = sub.add_parser("irqpts")
    ip.add_argument("--scenario", required=True)
    ip.add_argument("--out")
    ip.add_argument("--end", type=int)
    ip.add_argument("--watch")
    s = sub.add_parser("speed")
    s.add_argument("--run", required=True)
    s.add_argument("--mame", required=True)
    s.add_argument("--big-cycles", type=int, default=50000)
    s.add_argument("--out", help="write speed.csv and speed.json here (a view of the run)")
    c = sub.add_parser("m2check")
    c.add_argument("--run", required=True)
    c.add_argument("--ref", action="append", help="MAME reference directory (dump pairs); repeatable, "
                                                  "the first one with dumps Vref and Vref + 1 is used")
    c.add_argument("--capture", action="append", help="capture stream (capture.vfr.gz), used after the --ref "
                                                      "directories; repeatable")
    c.add_argument("--out", help="write m2check.json and the diffs here (a view of the run), not into the run")
    c.add_argument("--mode", default="pen", choices=("pen", "rgb"),
                   help="pen: the debug-palette shot in (bank, pen); rgb: a real-colour shot (M3_DEBUGPAL=0) "
                        "against MAME's RGB reference (m2check._rgb_frame; summary rgb_compared / rgb_error / "
                        "rgb_overflow, exit 1 on any error)")
    c.add_argument("--rgb-pal", default="tag", choices=("tag", "v", "next"),
                   help="rgb mode's reference palette (m2check --rgb-pal): tag (default) = the palette RAM state "
                        "of the slot's tag (Vref's at a tick-end snapshot, Vref + 1's at a VERTB fallback one: "
                        "the port's); forced controls: v = state Vref's, next = state Vref + 1's (MAME's); "
                        "rgb_timing counts the pixels where the two states differ (reported, never an error)")
    c.add_argument("--rule", default="auto", choices=("auto", "cur", "best", "frame", "tag"))
    c.add_argument("--piece-y0", type=int, default=0)
    c.add_argument("--list-rule", default="records", choices=("flag", "records", "flag-v", "design"),
                   help="R(V) entries 50-349 (m2check.LIST_RULES): records = body V's upload from dump V's "
                        "record list (default since T6); flag = from V + 1 only if the list-ready flag is set "
                        "in dumps V and V + 1 (the default until T6)")
    c.add_argument("--scroll-rule", default="latch", choices=("latch", "design", "log"),
                   help="R(V) scroll (m2check.SCROLL_RULES): latch = BG from MAME's latch, FG from dump V where "
                        "the tick wrote the registers (default); log = body V's registers from the reference's "
                        "write log (REF/capture/writes.txt.gz, m2run.py ref --capture)")
    c.add_argument("--no-diffs", action="store_true", help="do not write diff PNGs")
    c.add_argument("--mame-banks", default="identity", choices=("identity", "export"),
                   help="banks of the MAME check: identity (palette & 15) or export (each dump's EX_PAL2BANK, M3)")
    c.add_argument("--json", action="store_true")
    rt = sub.add_parser("rate")
    rt.add_argument("--run", required=True)
    rt.add_argument("--from-vbl", type=int, default=1)
    rt.add_argument("--to-vbl", type=int, default=0)
    rt.add_argument("--out", help="write rate.json here (a view of the run), not into the run")
    lg = sub.add_parser("lag")
    lg.add_argument("--run", action="append", required=True, metavar="DIR[@W0-W1]",
                    help="run directory, optionally with its window in vbl; repeatable")
    lg.add_argument("--json", help="write the histograms of all runs to this file")
    rf = sub.add_parser("ref")
    rf.add_argument("--scenario", required=True)
    rf.add_argument("--out")
    rf.add_argument("--capture", action="store_true", help="also a per-frame capture stream, list log and write "
                                                           "log in DIR/capture/")
    rf.add_argument("--capture-only", action="store_true", help="only the capture pass (DIR/capture/), with the "
                                                                "compiled inputs of --inputs or DIR/inputs.txt")
    rf.add_argument("--inputs", help="compiled inputs (an existing reference's inputs.txt) for --capture-only")
    pl = sub.add_parser("plan")
    pl.add_argument("--run", required=True)
    pl.add_argument("--workload", required=True)
    pl.add_argument("--grouping", default="hudstrip32")
    pl.add_argument("--tiles", type=int, default=768, help="tile cache entries (spr.s default placement: 768)")
    pl.add_argument("--comp-units", type=int, default=357, help="composed cache units of 160 bytes (spr.s: 357)")
    pl.add_argument("--caches", help="cache sizes from an m2.py build report (OUT.json: renderer_caches) or an "
                                     "m2_cachesim.CACHE_SIZES name (design, payload); overrides --tiles and --comp-units")
    pl.add_argument("--costs", help="unit costs: an m2_cachesim preset or a JSON file (e.g. build/m2/t6/model/costs_t6.json)")
    pl.add_argument("--from-vbl", type=int, default=0)
    pl.add_argument("--to-vbl", type=int, default=0)
    pl.add_argument("--all-renders", action="store_true", help="also compare renders that were never shown")
    pl.add_argument("--out", help="write plan.json here (a view of the run)")
    a = ap.parse_args(argv)
    if a.cmd in ("speed", "budget") and getattr(a, "out", None):
        a.run = str(view_dir(Path(a.run), a.out))       # m1run.py writes into the run directory
    if a.cmd == "speed":
        return m1run.cmd_speed(a)
    if a.cmd == "irqpts":
        if not a.out:                  # M2 scenarios: build/m2/irqpts/<name> (m1run.py: build/m1/irqpts)
            a.out = str(ROOT / "build" / "m2" / "irqpts" / json.loads(Path(a.scenario).read_text())["name"])
        return m1run.cmd_irqpts(a)
    return {"run": cmd_run, "lockstep": cmd_lockstep, "budget": cmd_budget, "m2check": cmd_m2check,
            "rate": cmd_rate, "lag": cmd_lag, "ref": cmd_ref, "plan": cmd_plan}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
