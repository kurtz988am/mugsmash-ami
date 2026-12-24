#!/usr/bin/env python3
"""Milestone 1 harness: boot the M1 ADF on the emulated A1200, take exact state dumps, collect
the per-tick timing records of the HAL, and compare with the MAME reference.

  m1run.py run --adf build/m1/X.adf --frames N --out DIR [--dump-vbl LIST] [--shot F:PNG]...
               [--turbo] [--until-vbl V]
      Boots headless (tools/amiga/emu.py, model a1200, cycle-exact). With an ADF built with
      `m1.py --debug-halt`, --dump-vbl writes DIR/chip_vNNNNNN.bin: the 2 MB chip RAM at the
      exact point where the HAL is about to call the game's vblank body for vbl N (the same
      point as the MAME reference dumps). LIST: "0,10,100" or "0-3000/100" (range/step), mixed.
      Writes DIR/ticks.csv (one row per logic tick, from the HAL's ring buffer),
      DIR/status.json (final status block), DIR/run.json. --dump-png also saves the emulator
      frame at each dump (DIR/chip_vNNNNNN.png); --frame-log writes DIR/frames.csv (the status
      block's handler counters after every frame); --final-dump writes DIR/chip_final.bin.
  m1run.py bgcheck --run DIR [--ref build/m1/ref/<scenario>]
      Pen check of the BG display at every dump with a screenshot: against the renderer's own
      exported state (tools/amiga/bgcheck.py) and, with --ref, against MAME's layer 1 in the
      same frame interval (mame_same) and one vblank earlier (mame_lag1). DIR/bgcheck.json.
  m1run.py budget --run DIR [--from-vbl V] [--to-vbl V]
      CPU load per emulated frame (VERTB handler + logic tick busy time) from a --frame-log run
      without halts. DIR/budget.json.
  m1run.py lockstep --run DIR --ref build/m1/ref/<scenario>
      Compares every chip_vNNNNNN.bin with the MAME dump at the same vbl
      (tools/analysis/m1_lockstep.py), prints one line per vbl and the first differing vbl.
  m1run.py irqpts --scenario tools/scenarios/X.json [--out build/m1/irqpts/<name>]
      Runs the scenario on MAME (tools/mame/run.py, headless) with tools/build/m1_irqpts.lua
      and writes DIR/irqpts.csv: the interrupted PC and registers of every arcade vblank body,
      the input of `m1.py --irqpts` (exact-lockstep test builds). --watch ADDR also logs every
      write to that word (DIR/watch.csv: vbl, PC, value).
  m1run.py speed --run DIR --mame build/m1/ref/<scenario>/ticks.csv
      Aligns the Amiga's per-tick busy time with MAME's per-tick busy cycles and reports the
      CPU speed factor S = arcade busy time / Amiga busy time per tick (min, median, p95, max).

All Amiga figures are emulated (PUAE, WinUAE 5.3.1 core, 68EC020 cycle-exact approximation),
not real hardware. Timing unit: PAL colour clock (CCK) = 1/3,546,895 s = 4 CPU clocks.
"""
from __future__ import annotations

import argparse
import csv
import ctypes as C
import json
import statistics
import struct
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "amiga"))
sys.path.insert(0, str(ROOT / "tools" / "analysis"))

STATUS = 0x1FF000
CCK_HZ = 3_546_895.0
ARCADE_HZ = 12_000_000.0

# status block fields (docs/hal.md)
F = dict(magic=0x00, frames=0x04, vbl=0x08, ticks=0x0C, bg_shadow=0x10, bg_scroll=0x14,
         crash=0x18, cr_vec=0x1C, cr_pc=0x20, cr_sr=0x24, cr_addr=0x28, cr_fmt=0x2C, cr_sp=0x30,
         cr_vbl=0x34, cr_frames=0x38, cr_a0=0x3C, rcount=0x40, rn=0x44, raddr=0x48, rsize=0x4C,
         halt_at=0x50, halted=0x54, attn=0x58, unexp=0x5C, hal_sum=0x60, hal_max=0x64,
         body_sum=0x68, body_max=0x6C, nmeas=0x70, bgf_sum=0x74, bgf_max=0x78, overrun=0x7C,
         bootfr=0x80, in01=0x84, in23=0x88, flags=0x8C, t0=0x90, maxv=0x94, own_max=0x98,
         version=0x9C, pace_late=0xA0, pace_late1=0xA4, firstv0=0xA8, firstv1=0xAC, firstv2=0xB0,
         cal_n=0xB4, cal_min=0xB8, cal_max=0xBC, cal_sum=0xC0, irq_fail=0xC4, irq_bp=0xC8,
         irq_miss=0xCC, irq_n=0xD0, debt=0xD4, clkback=0xD8, clkback_max=0xDC)
NEVER = 0xFFFFFFFF


def parse_vbls(s: str | None) -> list[int]:
    out = set()
    for part in (s or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            rng, _, step = part.partition("/")
            lo, hi = (int(x) for x in rng.split("-"))
            out.update(range(lo, hi + 1, int(step or 1)))
        else:
            out.add(int(part))
    return sorted(out)


class Chip:
    """Direct access to the emulated chip RAM (big-endian, as the Amiga sees it)."""

    def __init__(self, emu):
        self.ptr = emu.lib.retro_get_memory_data(2)
        self.size = emu.lib.retro_get_memory_size(2)
        if not self.ptr or self.size < 0x200000:
            raise RuntimeError("core exposes no 2 MB chip RAM")

    def read(self, addr: int, n: int) -> bytes:
        return C.string_at(self.ptr + addr, n)

    def rl(self, addr: int) -> int:
        return struct.unpack(">I", self.read(addr, 4))[0]

    def wl(self, addr: int, v: int):
        C.memmove(self.ptr + addr, struct.pack(">I", v & 0xFFFFFFFF), 4)

    def st(self, name: str) -> int:
        return self.rl(STATUS + F[name])


def decode_status(raw: bytes) -> dict:
    d = {k: struct.unpack_from(">I", raw, o)[0] for k, o in F.items() if k != "magic"}
    d["magic"] = raw[:4].decode(errors="replace")
    d["crash"] = raw[0x18:0x1C].decode(errors="replace") if any(raw[0x18:0x1C]) else None
    n = max(d["nmeas"], 1)
    d["derived"] = {
        "vertb_handler_mean_cck": round(d["hal_sum"] / n, 1),
        "vertb_body_mean_cck": round(d["body_sum"] / n, 1),
        "vertb_bg_frame_mean_cck": round(d["bgf_sum"] / n, 1),
        "vertb_hal_own_mean_cck": round((d["hal_sum"] - d["body_sum"] - d["bgf_sum"]) / n, 1),
        "vertb_handler_mean_us": round(d["hal_sum"] / n / CCK_HZ * 1e6, 1),
        "vertb_hal_own_mean_us": round((d["hal_sum"] - d["body_sum"] - d["bgf_sum"]) / n / CCK_HZ * 1e6, 1),
        "vertb_hal_own_max_us": round(d["own_max"] / CCK_HZ * 1e6, 1),
        "boot_frames": d["bootfr"],
        "empty_tick_floor_cck": {"n": d["cal_n"], "min": d["cal_min"], "max": d["cal_max"],
                                 "mean": round(d["cal_sum"] / d["cal_n"], 1) if d["cal_n"] else None},
    }
    for k in ("in01", "in23", "flags", "cr_pc", "cr_sr", "cr_addr", "cr_fmt", "cr_sp", "bg_shadow", "bg_scroll"):
        d[k] = f"${d[k]:08X}"
    return d


def cmd_run(a) -> int:
    from emu import Emu, WORK, _quiet_fds, _finish  # noqa: E402
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    want = parse_vbls(a.dump_vbl)
    shots = {}
    for s in a.shot:
        f, _, p = s.partition(":")
        shots[int(f)] = Path(p)
    opts = dict(kv.split("=", 1) for kv in a.opt)
    if a.turbo:
        opts.setdefault("puae_floppy_speed", "0")
    log = out / "emu.log"
    out_fd = _quiet_fds(None if a.verbose else log)
    t0 = time.time()
    emu = Emu("a1200", [Path(a.adf)], opts)
    chip = Chip(emu)
    ticks: list[tuple] = []
    lost = 0
    rlast = 0
    started = False
    dumps = []
    pending = list(want)
    first_frame = None
    rows: list[str] = []
    flog: list[str] = []
    for fr in range(1, a.frames + 1):
        emu.run(1)
        if fr in shots:
            emu.save_png(shots[fr])
        if chip.read(STATUS, 4) != b"MUG1":
            continue
        if first_frame is None:
            first_frame = fr
            if pending and not chip.st("halted"):
                chip.wl(STATUS + F["halt_at"], pending[0])   # builds without --debug-halt
        if chip.st("halted"):
            vbl = chip.st("vbl")
            boot = not started and chip.st("t0") == 0 and vbl == 0
            if not boot and pending and pending[0] == vbl:
                p = out / f"chip_v{vbl:06d}.bin"
                p.write_bytes(chip.read(0, 0x200000))
                if a.dump_png:          # the frame just shown, for m1run.py bgcheck
                    emu.save_png(p.with_suffix(".png"))
                dumps.append({"vbl": vbl, "frame": fr, "ticks": chip.st("ticks"), "file": p.name})
                pending.pop(0)
            while pending and pending[0] < vbl + (0 if boot else 1):
                pending.pop(0)          # missed (should not happen)
            chip.wl(STATUS + F["halt_at"], pending[0] if pending else NEVER)
            chip.wl(STATUS + F["halted"], 0)
        if chip.st("t0"):
            started = True
        if a.frame_log and started:     # cumulative handler counters, one row per emulated frame
            raw = chip.read(STATUS + 0x60, 0x1C)
            hs, _, bs, _, nm, fs, _ = struct.unpack(">7I", raw)
            flog.append(f"{fr},{chip.st('vbl')},{nm},{hs},{bs},{fs}\n")
        rc = chip.st("rcount")
        if rc < rlast:                  # the HAL reset the ring after its boot calibration
            rows.clear()
            rlast = 0
        if rc != rlast:
            rn, rsz, raddr = chip.st("rn"), chip.st("rsize"), chip.st("raddr")
            if rc - rlast > rn:
                lost += rc - rlast - rn
                rlast = rc - rn
            for i in range(rlast, rc):
                rec = chip.read(raddr + (i % rn) * rsz, 16)
                tk, vbl, busy, irq = struct.unpack(">IIII", rec)
                rows.append(f"{tk},{vbl},{busy},{irq & 0xFFFFFF},{(irq >> 24) & 0x7F},{irq >> 31},{fr}\n")
            rlast = rc
        if chip.read(STATUS + 0x18, 4) == b"CRSH":
            break
        if a.until_vbl and started and chip.st("vbl") >= a.until_vbl and not pending:
            break
    (out / "ticks.csv").write_text("tick,vbl,busy_cck,irq_cck,nirq,perturbed,frame\n" + "".join(rows))
    if a.frame_log:
        (out / "frames.csv").write_text("frame,vbl,nmeas,hal_sum,body_sum,bgf_sum\n" + "".join(flog))
    raw = chip.read(STATUS, 0x100)
    st = decode_status(raw)
    (out / "status.json").write_text(json.dumps(st, indent=1) + "\n")
    if a.png:
        emu.save_png(Path(a.png))
    if a.final_dump:
        (out / "chip_final.bin").write_bytes(chip.read(0, 0x200000))
    dt = time.time() - t0
    res = {"adf": a.adf, "frames": emu.frames_run, "wall_s": round(dt, 1),
           "speed_x": round(emu.frames_run / 50.0 / dt, 2), "hal_started_frame": first_frame,
           "vbl": st["vbl"], "ticks": st["ticks"], "crash": st["crash"], "dumps": dumps,
           "missed_dumps": pending, "lost_tick_records": lost, "out": str(out),
           "status": {k: st[k] for k in ("frames", "vbl", "ticks", "overrun", "unexp", "maxv", "pace_late",
                                         "pace_late1", "firstv0", "firstv1", "firstv2", "irq_n", "irq_bp",
                                         "irq_miss", "irq_fail", "clkback", "clkback_max")},
           "vertb": st["derived"]}
    (out / "run.json").write_text(json.dumps(res, indent=1) + "\n")
    _finish(out_fd, res, 0)
    return 0


def cmd_lockstep(a) -> int:
    import m1_lockstep as L
    run = Path(a.run)
    ref = Path(a.ref)
    mticks, mdumps = L.load_ref(ref)
    rows, first_bad = [], None
    for p in sorted(run.glob("chip_v*.bin")):
        vbl = int(p.stem[6:])
        if vbl not in mdumps:
            continue
        chip = p.read_bytes()
        st = L.status_block(chip)
        res = L.compare(chip, mdumps[vbl], L.DEFAULT_STACK, 4)
        bad = {k: v["diff_bytes"] for k, v in res["regions"].items() if v["strict"] and v["diff_bytes"]}
        row = {"vbl": vbl, "amiga_ticks": st["ticks"], "mame_ticks": mticks.get(vbl), "ok": res["strict_ok"],
               "diff": bad}
        if not res["strict_ok"]:
            row["first"] = {k: res["regions"][k]["first"][:2] for k in bad}
            if first_bad is None:
                first_bad = vbl
        rows.append(row)
        if not a.json:
            tick = "" if row["mame_ticks"] == st["ticks"] else f" (ticks amiga {st['ticks']} mame {row['mame_ticks']})"
            print(f"vbl {vbl:6d}: {'equal' if row['ok'] else 'DIFF ' + json.dumps(bad)}{tick}")
    summary = {"compared": len(rows), "equal": sum(r["ok"] for r in rows), "first_differing_vbl": first_bad,
               "last_equal_vbl": max((r["vbl"] for r in rows if r["ok"]), default=None)}
    (run / "lockstep.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=1) + "\n")
    print(json.dumps(summary))
    return 0 if first_bad is None else 1


def cmd_bgcheck(a) -> int:
    """Pen check of the BG display at every dump that has a screenshot (run --dump-png).
    renderer: screenshot vs the renderer's own exported state (tools/amiga/bgcheck.py; the
    better of its "cur"/"prev" slots). With --ref, also vs MAME's layer 1 rendered in pens with
    ref_render's tilemap model from layer-1 VRAM at vbl N-1 (dump .vram1_prev) and
      mame_same: MAME's effective BG scroll at vbl N (written by body N-1), the arcade frame
                 scanned out between bodies N-1 and N, the same interval as the screenshot;
      mame_lag1: the scroll at vbl N-1 (vbl.csv), i.e. that frame one vblank later."""
    import numpy as np
    from PIL import Image
    import bgcheck as B
    import m1_lockstep as L
    run = Path(a.run)
    ref = Path(a.ref) if a.ref else None
    mdumps = L.load_ref(ref)[1] if ref else {}
    mscroll = {}
    if ref:
        with open(ref / "vbl.csv") as f:
            for v in csv.DictReader(f):
                mscroll[int(v["vbl"])] = (int(v["bg_x"]) & 511, int(v["bg_y"]) & 511)
    rows, cache = [], {}
    for png in sorted(run.glob("chip_v*.png")):
        vbl = int(png.stem[6:])
        chip = png.with_suffix(".bin").read_bytes()
        img = np.asarray(Image.open(png).convert("RGB"))
        r = B.check(img, chip, cache=cache)
        row = {"vbl": vbl, "renderer_mismatches": r["mismatches"], "slot": r["slot"], "sx": r["sx"],
               "sy": r["sy"], "non_grey": r["non_grey"]}
        if r["mismatches"]:
            B.check(img, chip, cache=cache, diff_png=run / "bgcheck" / f"v{vbl:06d}.diff.png")
        base = mdumps.get(vbl)
        prev = Path(str(base) + ".vram1_prev.bin") if base else None
        if prev and prev.exists():
            vram = prev.read_bytes()
            ox, oy = r["offset"]
            sp = B.screen_pens(img)[oy:oy + B.VIS_H, ox:ox + B.VIS_W]
            st = L.status_block(chip)
            shadow = chip[st["bg_shadow"]:st["bg_shadow"] + 0x1000]
            row.update(shadow_eq_mame=shadow == vram,
                       shadow_diff_bytes=sum(x != y for x, y in zip(shadow, vram)))
            for key, sc in (("same", mscroll.get(vbl)), ("lag1", mscroll.get(vbl - 1))):
                if sc is None:
                    continue
                exp = B.expected_pens(vram, *sc)
                n = int((sp != exp).sum())
                row[f"mame_{key}"] = n
                row[f"mame_{key}_scroll"] = list(sc)
                if n and key == "lag1" and not r["mismatches"]:
                    B.save_diff(run / "bgcheck" / f"v{vbl:06d}.mame_lag1_diff.png",
                                img[oy:oy + B.VIS_H, ox:ox + B.VIS_W], exp, sp != exp)
        rows.append(row)
        if not a.json:
            m = "".join(f"  mame_{k} {row['mame_' + k]:6d}" for k in ("same", "lag1") if "mame_" + k in row)
            print(f"vbl {vbl:6d}: renderer {row['renderer_mismatches']:6d} ({row['slot']}, sx {row['sx']} "
                  f"sy {row['sy']}){m}")
    summ = {"frames": len(rows), "renderer_exact": sum(r["renderer_mismatches"] == 0 for r in rows),
            "renderer_mismatching_pixels": sum(r["renderer_mismatches"] for r in rows)}
    for k in ("same", "lag1"):
        summ[f"mame_{k}_compared"] = sum(f"mame_{k}" in r for r in rows)
        summ[f"mame_{k}_exact"] = sum(r.get(f"mame_{k}") == 0 for r in rows)
        summ[f"mame_{k}_mismatching_vbls"] = [r["vbl"] for r in rows if r.get(f"mame_{k}")]
    summ["shadow_behind_vbls"] = [r["vbl"] for r in rows if r.get("shadow_eq_mame") is False]
    (run / "bgcheck.json").write_text(json.dumps({"summary": summ, "rows": rows}, indent=1) + "\n")
    print(json.dumps(summ))
    return 0 if summ["renderer_exact"] == len(rows) else 1


def cmd_irqpts(a) -> int:
    import os
    import subprocess
    import m1_scenario
    sc = m1_scenario.load(Path(a.scenario))
    end = a.end or sc.get("end")
    if not end:
        raise SystemExit("scenario has no 'end'; pass --end")
    sc = dict(sc, end=end)
    out = Path(a.out or ROOT / "build" / "m1" / "irqpts" / sc["name"]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    (out / "inputs.txt").write_text(m1_scenario.compile_text(sc))
    env = dict(os.environ, M1_INPUTS=str(out / "inputs.txt"), M1_DUMP_AT="", M1_SNAP="0", CPU_SNAP="0",
               CPU_BOT="0", M1_WATCH=a.watch or "")
    cmd = [sys.executable, str(ROOT / "tools/mame/run.py"), "--lua", str(ROOT / "tools/build/m1_irqpts.lua"),
           "--out", str(out), "--frames", "0", "--seconds", str(end // 55 + 60)]
    with open(out / "mame.log", "w") as log:
        r = subprocess.run(cmd, env=env, stdout=log, stderr=subprocess.STDOUT)
    rows = list(csv.DictReader(open(out / "irqpts.csv")))
    busy = [x for x in rows if not (x["flag"] == "1" and x["pc"] in ("1a08", "1a0c"))]
    res = {"out": str(out), "mame_exit": r.returncode, "bodies": len(rows), "busy_points": len(busy),
           "distinct_pcs": len({x["pc"] for x in busy})}
    print(json.dumps(res))
    return 0 if rows and r.returncode == 0 else 1


def pct(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    if not xs:
        return float("nan")
    k = (len(xs) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def dist(xs: list[float], nd: int = 3) -> dict:
    if not xs:
        return {"n": 0}
    return {"n": len(xs), "min": round(min(xs), nd), "median": round(statistics.median(xs), nd),
            "p95": round(pct(xs, 0.95), nd), "max": round(max(xs), nd), "mean": round(statistics.fmean(xs), nd)}


def cmd_speed(a) -> int:
    """S = arcade busy time / Amiga busy time, per logic tick, aligned by tick index.

    A tick is used when it is not tick 0, has no scripted wait on MAME, was not halted on the
    Amiga, and neither it nor the tick before it ended later on the Amiga than on the arcade
    (so both machines started it after the same vblank body). S_corr subtracts the HAL's
    measured empty-tick floor (status block, boot calibration) from the Amiga time.
    Exact-replay builds (m1.py --irqpts) pair ticks by the vbl interval they end in, because
    the MAME tick count also counts some timer writes; there a tick is "perturbed" when a
    breakpoint was handled inside it."""
    run = Path(a.run)
    am = {}
    with open(run / "ticks.csv") as f:
        for r in csv.DictReader(f):
            am[int(r["tick"])] = r
    floor, exact = 0.0, False
    stp = run / "status.json"
    if stp.exists():
        st = json.loads(stp.read_text())
        fl = st["derived"].get("empty_tick_floor_cck") or {}
        floor = float(fl.get("mean") or 0.0)
        exact = bool(int(st["flags"].strip("$"), 16) & 0x20)
    mm = {}
    with open(a.mame) as f:
        for r in csv.DictReader(f):
            mm[int(r["tick"])] = r
    if exact:       # pair by the end interval: Amiga record vbl - 1 == MAME vbl_end
        by_end = {}
        for r in mm.values():
            by_end.setdefault(int(r["vbl_end"]), []).append(r)
        pairs = [(t, am[t], by_end[int(am[t]["vbl"]) - 1][0]) for t in sorted(am)
                 if len(by_end.get(int(am[t]["vbl"]) - 1, [])) == 1]
    else:
        pairs = [(t, am[t], mm[t]) for t in sorted(set(am) & set(mm))]
    rows, late_prev, nlate = [], True, 0
    for t, ar, mr in pairs:
        mvbl_end = int(mr.get("vbl_end", mr.get("end_frame")))
        late = int(ar["vbl"]) - 1 > mvbl_end
        nlate += late
        busy_m = float(mr.get("busy_cycles", mr.get("work")))
        idle_sec = float(mr.get("idle_sec_cycles", mr.get("idle_sec")))
        busy_a = float(ar["busy_cck"])
        use = (t > 0 and idle_sec == 0 and int(ar["perturbed"]) == 0 and busy_a > floor and busy_m > 0
               and not late and not late_prev)
        late_prev = late
        tm = busy_m / ARCADE_HZ
        s = tm / (busy_a / CCK_HZ) if busy_a > 0 else float("nan")
        sc = tm / ((busy_a - floor) / CCK_HZ) if busy_a > floor else float("nan")
        rows.append((t, int(ar["vbl"]), mvbl_end, int(mr.get("nirq", 1)), busy_m, busy_a, round(s, 4),
                     round(sc, 4), int(use)))
    with open(run / "speed.csv", "w") as f:
        f.write("amiga_tick,amiga_vbl_end,mame_vbl_end,mame_nirq,mame_busy_cycles,amiga_busy_cck,S,S_corr,used\n")
        for r in rows:
            f.write(",".join(str(x) for x in r) + "\n")
    used = [r for r in rows if r[8]]
    big = [r for r in used if r[4] >= a.big_cycles]

    def weighted(rs, fl):
        return round(sum(r[4] for r in rs) / ARCADE_HZ / (sum(r[5] - fl for r in rs) / CCK_HZ), 4) if rs else None

    res = {
        "pairing": "end vbl (exact replay)" if exact else "tick index", "ticks_compared": len(rows),
        "ticks_used": len(used), "ticks_late_on_amiga": nlate,
        "rule": "used = tick > 0, no scripted wait on MAME, not halted, it and the tick before it not later on the Amiga",
        "empty_tick_floor_cck": floor,
        "S": dist([r[6] for r in used]),
        "S_corr": dist([r[7] for r in used]),
        f"S_ticks_ge_{a.big_cycles}_arcade_cycles": dist([r[6] for r in big]),
        f"S_corr_ticks_ge_{a.big_cycles}_arcade_cycles": dist([r[7] for r in big]),
        "S_weighted": weighted(used, 0.0), "S_corr_weighted": weighted(used, floor),
        "mame_busy_ms": dist([r[4] / ARCADE_HZ * 1e3 for r in used]),
        "amiga_busy_ms": dist([r[5] / CCK_HZ * 1e3 for r in used]),
        "amiga_busy_pct_of_50hz_frame": dist([r[5] / (313 * 227) * 100 for r in used], 1),
    }
    (run / "speed.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))
    return 0


def cmd_budget(a) -> int:
    """CPU load per emulated frame from a run with --frame-log: the VERTB handler that completed
    in the frame (game body + bg_frame + HAL own, from the status block's sums) plus the busy
    time of the logic ticks that ended in it (ticks.csv). Frames with a halt or a breakpoint
    tick (perturbed), or without exactly one handler, are left out."""
    run = Path(a.run)
    fr = list(csv.DictReader(open(run / "frames.csv")))
    ticks: dict[int, list] = {}
    for r in csv.DictReader(open(run / "ticks.csv")):
        ticks.setdefault(int(r["frame"]), []).append(r)
    cols = {k: [] for k in ("handler", "body", "bg_frame", "hal_own", "tick_busy", "total")}
    worst = []
    skipped = 0
    for p_, c in zip(fr, fr[1:]):
        f, vbl = int(c["frame"]), int(c["vbl"])
        if int(c["nmeas"]) - int(p_["nmeas"]) != 1 or vbl < a.from_vbl or (a.to_vbl and vbl > a.to_vbl):
            skipped += vbl >= a.from_vbl
            continue
        tk = ticks.get(f, [])
        if any(int(t["perturbed"]) for t in tk):
            skipped += 1
            continue
        h = int(c["hal_sum"]) - int(p_["hal_sum"])
        b = int(c["body_sum"]) - int(p_["body_sum"])
        g = int(c["bgf_sum"]) - int(p_["bgf_sum"])
        t = sum(int(x["busy_cck"]) for x in tk)
        for k, v in (("handler", h), ("body", b), ("bg_frame", g), ("hal_own", h - b - g), ("tick_busy", t),
                     ("total", h + t)):
            cols[k].append(v)
        worst.append((h + t, vbl, h, b, g, t))
    fcck = 313 * 227
    res = {"run": str(run), "frames_used": len(cols["total"]), "frames_skipped": skipped,
           "vbl_range": [a.from_vbl, a.to_vbl], "frame_cck": fcck,
           "cck": {k: dist(v, 0) for k, v in cols.items()},
           "pct_of_50hz_frame": {k: dist([x / fcck * 100 for x in v], 1) for k, v in cols.items()},
           "remaining_pct_min": round(100 - max(cols["total"], default=0) / fcck * 100, 1),
           "worst_frames": [dict(zip(("total", "vbl", "handler", "body", "bg_frame", "tick_busy"), w))
                            for w in sorted(worst, reverse=True)[:5]]}
    (run / "budget.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--adf", required=True)
    r.add_argument("--frames", type=int, required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--dump-vbl")
    r.add_argument("--shot", action="append", default=[], help="FRAME:PNG")
    r.add_argument("--png", help="screenshot at the end")
    r.add_argument("--final-dump", action="store_true")
    r.add_argument("--frame-log", action="store_true",
                   help="DIR/frames.csv: the status block's handler counters after every frame (m1run.py budget)")
    r.add_argument("--dump-png", action="store_true",
                   help="also save the emulator frame at each dump as DIR/chip_vNNNNNN.png")
    r.add_argument("--turbo", action="store_true", help="puae_floppy_speed=0 (faster boot load)")
    r.add_argument("--until-vbl", type=int, help="stop once the game has started this many vblank bodies")
    r.add_argument("--opt", action="append", default=[], help="PUAE core option KEY=VALUE")
    r.add_argument("--verbose", action="store_true")
    ls = sub.add_parser("lockstep")
    ls.add_argument("--run", required=True)
    ls.add_argument("--ref", required=True)
    ls.add_argument("--json", action="store_true")
    bc = sub.add_parser("bgcheck")
    bc.add_argument("--run", required=True)
    bc.add_argument("--ref", help="MAME reference dir: also compare with MAME's layer 1")
    bc.add_argument("--json", action="store_true")
    bu = sub.add_parser("budget")
    bu.add_argument("--run", required=True)
    bu.add_argument("--from-vbl", type=int, default=1)
    bu.add_argument("--to-vbl", type=int, default=0)
    ip = sub.add_parser("irqpts")
    ip.add_argument("--scenario", required=True)
    ip.add_argument("--out")
    ip.add_argument("--end", type=int)
    ip.add_argument("--watch", help="hex address of a word to log writes to (diagnosis)")
    s = sub.add_parser("speed")
    s.add_argument("--run", required=True)
    s.add_argument("--mame", required=True)
    s.add_argument("--big-cycles", type=int, default=50000)
    a = ap.parse_args(argv)
    return {"run": cmd_run, "lockstep": cmd_lockstep, "speed": cmd_speed, "irqpts": cmd_irqpts,
            "bgcheck": cmd_bgcheck, "budget": cmd_budget}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
