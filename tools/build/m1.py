#!/usr/bin/env python3
"""Milestone 1 build: the user's ROMs -> patched program image -> HAL payload -> bootable ADF.

  tools/.venv/bin/python tools/build/m1.py [--roms DIR|ZIP] [--out build/m1/mugsmash-m1.adf]
        [--scenario tools/scenarios/X.json | --dips default|freeplay] [--no-bg]
        [--debug-halt] [--pace CSV | --irqpts CSV] [--force-vbl N] [--boot-line L]
        [--cal-ticks N] [--shrink-level 1..9]

Steps (every output goes under build/, which is gitignored):
  1. tools/roms.py verifies every ROM file by SHA1 and loads the MAME regions.
  2. The maincpu region (512 KB, mapped at $000000) is patched with the table
     tools/build/m1_patches.tsv (addresses and our replacement values only).
  3. The image and the BG renderer's blobs (build/m1/bg/blobs.json, written by
     tools/build/bgtiles.py; optional) are packed with Shrinkler (raw data mode).
  4. The HAL (src/hal/hal.s, including src/hal/bg.s or the stand-in src/hal/nobg.s) is
     assembled with vasm into a 'MUGP' payload that carries the packed blobs.
  5. tools/amiga/adf.py writes the ADF with the bootblock (src/boot/boot.s).

Options:
  --scenario F   compile a scripted-input table (tools/analysis/m1_scenario.py format) into
                 the payload; the joystick is then ignored. Its "dips" preset sets the DIPs.
  --dips P       DIP preset without a scenario (default: freeplay); IN0 then comes from the
                 joystick in port 2.
  --no-bg        use the stand-in renderer (no display); default: src/hal/bg.s if present.
  --no-bgtiles   do not run tools/build/bgtiles.py first (use build/m1/bg/blobs.json as is).
  --debug-halt   the HAL waits at boot until the harness releases it (status block +$54),
                 so tools/build/m1run.py can set the first halt point (state dumps).
  --pace CSV     lockstep test builds: the HAL arms the main-loop flag of tick k only after
                 as many vblank bodies as on the arcade (MAME reference ticks.csv, column
                 vbl_end), so ticks that overran on the arcade overrun the same way here.
  --force-vbl N  vblank bodies to run back to back when the game first lowers its interrupt
                 mask (default 2, like the arcade at power-on; see docs/hal.md section 6).
  --boot-line L  jump to the reset entry when the beam is at line L, which fixes the time of
                 the first real vblank (default 61; -1 = at once).
  --irqpts CSV   exact-lockstep test builds: replay the arcade's interrupt points (irqpts.csv
                 from `m1run.py irqpts`, same scenario). Each vblank body that interrupted the
                 arcade's main thread outside its frame wait runs at the same PC and register
                 state (breakpoint); the others run only while the main loop waits. Implies
                 --force-vbl 0 --boot-line -1 and no --pace. Ticks with breakpoint activity
                 are marked perturbed in the tick records; the others are timed as usual.
  --cal-ticks N  empty ticks measured at boot to calibrate the measurement floor (default 16).
Outputs: build/m1/<name>.adf, build/m1/<name>.json (build report), build/m1/payload.bin,
build/m1/payload.lst (vasm listing with symbols), build/m1/image.bin (patched image).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import struct
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools" / "amiga"))
sys.path.insert(0, str(ROOT / "tools" / "analysis"))

import roms  # noqa: E402
import adf  # noqa: E402
import m1_scenario  # noqa: E402

BIN = ROOT / "tools" / "bin"
VASM = BIN / "vasmm68k_mot"
SHRINKLER = BIN / "shrinkler"
SHRINKLER_SRC = ROOT / "tools" / "src-ext" / "shrinkler" / "decrunchers"
HAL_DIR = ROOT / "src" / "hal"
BOOT_SRC = ROOT / "src" / "boot" / "boot.s"
PATCHES = ROOT / "tools" / "build" / "m1_patches.tsv"
BGTILES = ROOT / "tools" / "build" / "bgtiles.py"
OUT = ROOT / "build" / "m1"
GEN = OUT / "gen"
CACHE = OUT / "cache"

LOADADDR = 0x100800
RESIDENT_END = 0x140000        # HAL code + data must end below this
PAYLOAD_END = 0x1C0000         # the payload may extend up to $1BFFFF at load time
TICK_HOOK = LOADADDR + 12      # hal_tick_end (fixed by src/hal/hal.s)
ARC_SPRITE = (0x200000, 0x204000)
AMI_SPRITE = (0x1D0000, 0x1D4000)
# chip RAM that must not be a blob destination (HAL boot stack, status block)
RESERVED = [(0x1C0000, 0x1D0000, "boot stack / game work RAM"), (0x1FF000, 0x200000, "status block")]


class BuildError(Exception):
    pass


def run(cmd: list, **kw) -> subprocess.CompletedProcess:
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **kw)
    if r.returncode:
        raise BuildError(f"command failed ({r.returncode}): {' '.join(map(str, cmd))}\n{r.stdout}{r.stderr}")
    return r


# ---------------------------------------------------------------------------- patches
def load_patches(path: Path = PATCHES) -> list[dict]:
    out = []
    for ln in path.read_text().splitlines():
        if not ln.strip() or ln.startswith("#"):
            continue
        kind, site, off, size, value, *note = ln.split("\t")
        out.append(dict(kind=kind, site=int(site, 16), off=int(off), size=int(size),
                        value=int(value, 16), note=" ".join(note)))
    return out


def apply_patches(img: bytearray, patches: list[dict]) -> list[dict]:
    """Patch in place; check that each site holds what the table expects. Returns a log
    (addresses and our values only)."""
    log = []
    for p in patches:
        a = p["site"] + p["off"]
        if p["kind"] == "sprbuf":
            old = struct.unpack_from(">I", img, a)[0]
            want_old = p["value"] - AMI_SPRITE[0] + ARC_SPRITE[0]
            if not (AMI_SPRITE[0] <= p["value"] < AMI_SPRITE[1]) or old != want_old:
                raise BuildError(f"patch at ${p['site']:06X}: operand is not the expected sprite-RAM address")
            struct.pack_into(">I", img, a, p["value"])
        elif p["kind"] == "sr":
            old = struct.unpack_from(">H", img, a)[0]
            if (old ^ p["value"]) & ~0x0700 or not old & 0x2000:
                raise BuildError(f"patch at ${p['site']:06X}: operand is not an SR immediate differing in the mask only")
            struct.pack_into(">H", img, a, p["value"])
        elif p["kind"] == "hook":
            op, imm, disp = struct.unpack_from(">HHH", img, a)
            # documented main-loop store: move.w #1,$17AC(a5)
            if p["size"] != 6 or (op, imm, disp) != (0x3B7C, 1, 0x17AC):
                raise BuildError(f"hook at ${p['site']:06X}: unexpected instruction")
            if p["value"] != TICK_HOOK:
                raise BuildError(f"hook at ${p['site']:06X}: target must be hal_tick_end ${TICK_HOOK:06X}")
            struct.pack_into(">HI", img, a, 0x4EB9, p["value"])   # jsr abs.L
        else:
            raise BuildError(f"unknown patch kind {p['kind']!r}")
        log.append({"kind": p["kind"], "site": f"${p['site']:06X}", "offset": p["off"],
                    "size": p["size"], "value": f"${p['value']:X}"})
    return log


# ---------------------------------------------------------------------------- packing
def shrink(data: bytes, level: int, parity: bool = True) -> tuple[Path, dict]:
    """Shrinkler raw-data pack with a content-addressed cache."""
    CACHE.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(data + bytes([level, parity])).hexdigest()
    out = CACHE / f"{key}.shr"
    t0 = time.time()
    if not out.exists():
        src = CACHE / f"{key}.raw"
        src.write_bytes(data)
        cmd = [SHRINKLER, "-d", "-p", f"-{level}"] + ([] if parity else ["-b"]) + [src, out]
        run(cmd)
        src.unlink()
    return out, {"packed": out.stat().st_size, "unpacked": len(data), "pack_s": round(time.time() - t0, 2),
                 "cached": time.time() - t0 < 0.05}


def bg_blobs(use_bgtiles: bool, roms_src: str | None = None) -> list[dict]:
    if use_bgtiles and BGTILES.exists():
        cmd = [sys.executable, str(BGTILES)] + (["--roms", str(Path(roms_src).resolve())] if roms_src else [])
        r = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
        if r.returncode:
            raise BuildError(f"bgtiles.py failed:\n{r.stdout}{r.stderr}")
    jf = OUT / "bg" / "blobs.json"
    if not jf.exists():
        return []
    blobs = []
    for b in json.loads(jf.read_text()):
        p = Path(b["path"])
        p = p if p.is_absolute() else ROOT / p
        if not p.exists():
            print(f"m1.py: warning: BG blob {p} listed but missing; skipped", file=sys.stderr)
            continue
        blobs.append({"path": p, "dest": int(b["dest"]), "parity": not b.get("bytes", False)})
    return blobs


# ---------------------------------------------------------------------------- interrupt points
IDLE_PCS = (0x001A08, 0x001A0C)    # main loop's frame wait (tst/bne)


def reg_hash(regs: list[int], timers: list[int]) -> int:
    """The HAL's state hash (src/hal/hal.s, hal_illegal): h = rol(h,5) + v over D0-D7, A0-A6,
    then the 8 longs of the timer block $1C17AC-$1C17CB. Sprite-RAM addresses in registers are
    relocated as patch A1 does ($20xxxx -> $1Dxxxx)."""
    h = 0
    for r in regs:
        if ARC_SPRITE[0] <= r < ARC_SPRITE[1]:
            r += AMI_SPRITE[0] - ARC_SPRITE[0]
        h = (((h << 5) | (h >> 27)) + r) & 0xFFFFFFFF
    for v in timers:
        h = (((h << 5) | (h >> 27)) + v) & 0xFFFFFFFF
    return h


B2B_GAP = 200                       # 68000 cycles: acknowledge -> next vector fetch, back to back


def irq_points(path: Path) -> list[tuple[int, int, int]]:
    """(vbl, pc | back-to-back flag, hash) of every arcade body that interrupted the main
    thread outside its frame wait (irqpts.csv from tools/build/m1_irqpts.lua)."""
    out = []
    with open(path) as f:
        for r in csv.DictReader(f):
            if "gap" not in r or "t7" not in r:
                raise BuildError(f"{path}: no 'gap' column; regenerate it with m1run.py irqpts")
            pc, flag, gap = int(r["pc"], 16), int(r["flag"], 16), int(r["gap"])
            if flag == 1 and pc in IDLE_PCS:
                continue
            if 0 <= gap < B2B_GAP:
                pc |= 1
            regs = [int(r[k], 16) for k in ("d0", "d1", "d2", "d3", "d4", "d5", "d6", "d7",
                                            "a0", "a1", "a2", "a3", "a4", "a5", "a6")]
            timers = [int(r[f"t{i}"], 16) for i in range(8)]
            out.append((int(r["vbl"]), pc, reg_hash(regs, timers)))
    return out


# ---------------------------------------------------------------------------- assembly
def asm_bin(src: Path, out: Path, cpu: str, incs: list[Path], listing: Path | None = None) -> bytes:
    cmd = [VASM, "-Fbin", f"-m{cpu}", "-quiet"]
    for i in incs:
        cmd += ["-I", i]
    if listing:
        cmd += ["-L", listing, "-Lnf"]
    cmd += ["-o", out, src]
    run(cmd, cwd=ROOT)
    return out.read_bytes()


def symbols(listing: Path) -> dict[str, int]:
    """Global symbols from a vasm listing ("Symbols by name" table)."""
    syms, on = {}, False
    for ln in listing.read_text(errors="replace").splitlines():
        if ln.startswith("Symbols by name"):
            on = True
            continue
        if on:
            if ln.startswith("Symbols by value"):
                break
            parts = ln.split()
            if len(parts) >= 2 and ":" in parts[-1]:
                try:
                    syms[parts[0]] = int(parts[-1].split(":")[1], 16)
                except ValueError:
                    pass
    return syms


def build(a) -> dict:
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    GEN.mkdir(parents=True, exist_ok=True)

    # 1-2. ROMs, patched image
    regions = roms.load_regions(Path(a.roms)) if a.roms else roms.load_regions()
    img = bytearray(regions["maincpu"])
    plog = apply_patches(img, load_patches())
    (OUT / "image.bin").write_bytes(img)

    # inputs: scenario or DIP preset
    if a.scenario:
        sc = m1_scenario.load(Path(a.scenario))
    else:
        sc = {"name": f"joystick_{a.dips}", "dips": a.dips, "events": []}
        m1_scenario.validate(sc)
    has_scen = 1 if a.scenario else 0

    # BG renderer
    bg_src = HAL_DIR / "bg.s"
    has_bg = 0 if a.no_bg or not bg_src.exists() else 1
    blobs = [{"path": OUT / "image.bin", "dest": 0x000000, "parity": True, "name": "image"}]
    if has_bg:
        for i, b in enumerate(bg_blobs(not a.no_bgtiles, a.roms)):
            b["name"] = f"bg{i}"
            blobs.append(b)

    # 3. pack
    packed = []
    for b in blobs:
        data = Path(b["path"]).read_bytes()
        lo, hi = b["dest"], b["dest"] + len(data)
        for rlo, rhi, what in RESERVED:
            if lo < rhi and rlo < hi:
                raise BuildError(f"blob {b['name']} -> ${lo:06X}-${hi - 1:06X} overlaps the {what}")
        if hi > 0x200000:
            raise BuildError(f"blob {b['name']} ends beyond chip RAM")
        path, info = shrink(data, a.shrink_level, b["parity"])
        packed.append({**b, "packed_path": path, "range": (lo, hi), **info})

    # lockstep pacing table (test builds): bodies started at each arcade tick end
    pace = []
    if a.pace:
        with open(a.pace) as f:
            for r in csv.DictReader(f):
                if int(r["tick"]) != len(pace):
                    raise BuildError(f"{a.pace}: ticks not consecutive at {r['tick']}")
                pace.append(int(r.get("vbl_end", r.get("end_frame"))) + 1)
        pace = pace[:a.pace_max]

    irqs = irq_points(Path(a.irqpts)) if a.irqpts else []

    # 4. generated includes, assemble
    (GEN / "m1cfg.i").write_text(
        "; generated by tools/build/m1.py - do not edit\n"
        f"HAS_SCENARIO\t= {has_scen}\nHAS_BG\t\t= {has_bg}\nDEBUG_HALT\t= {1 if a.debug_halt else 0}\n"
        f"FORCE_VBL\t= {a.force_vbl}\nBOOT_LINE\t= {a.boot_line}\nCAL_TICKS\t= {a.cal_ticks}\nPACE\t\t= {1 if pace else 0}\n"
        + (f"PACE_N\t\t= {len(pace)}\n" if pace else "")
        + f"IRQPTS\t\t= {1 if a.irqpts else 0}\n" + (f"IRQ_N\t\t= {len(irqs)}\n" if a.irqpts else ""))
    data_i = ["; generated by tools/build/m1.py - do not edit",
              f"\tinclude\t\"{(bg_src if has_bg else HAL_DIR / 'nobg.s')}\"",
              "\tcnop\t0,4",
              m1_scenario.compile_asm(sc, "scen_table"),
              "\tcnop\t0,4",
              *(["pace_table:"] + [f"\tdc.l\t{",".join(str(v) for v in pace[i:i + 16])}" for i in range(0, len(pace), 16)]
                if pace else []),
              "\tcnop\t0,4",
              *(["irq_table:\t\t\t; vbl, PC, register hash (arcade interrupt points)"]
                + [f"\tdc.l\t{v},${pc:06X},${h:08X}" for v, pc, h in irqs] + ["\tdc.l\t-1,0,0"]
                if a.irqpts else []),
              "\tcnop\t0,4",
              "blob_table:\t\t\t; packed source, destination, parity-context flag"]
    for i, b in enumerate(packed):
        data_i.append(f"\tdc.l\tblob_{i},${b['dest']:06X},{1 if b['parity'] else 0}\t; {b['name']}")
    data_i += ["\tdc.l\t0", "\tcnop\t0,4", "hal_resident_end:\t\t; packed blobs follow (dead after unpacking)"]
    for i, b in enumerate(packed):
        data_i += [f"blob_{i}:\tincbin\t\"{b['packed_path']}\"", "\tdc.b\t0\t\t; Shrinkler may read one byte past the end",
                   "\tcnop\t0,4"]
    data_i.append("payload_end:")
    (GEN / "m1data.i").write_text("\n".join(data_i) + "\n")

    payload = OUT / "payload.bin"
    lst = OUT / "payload.lst"
    asm_bin(HAL_DIR / "hal.s", payload, "68020", [GEN, HAL_DIR, SHRINKLER_SRC, ROOT], lst)
    pb = payload.read_bytes()
    syms = symbols(lst)
    load = struct.unpack_from(">I", pb, 4)[0]
    if pb[:4] != b"MUGP" or load != LOADADDR:
        raise BuildError("payload header is not 'MUGP' at LOADADDR")
    resident_end = syms.get("hal_resident_end", LOADADDR + len(pb))
    pend = LOADADDR + len(pb)
    if resident_end > RESIDENT_END:
        raise BuildError(f"HAL code+data end ${resident_end:06X} > ${RESIDENT_END:06X}")
    if (pend - LOADADDR + 511) // 512 * 512 + LOADADDR > PAYLOAD_END:
        raise BuildError(f"payload end ${pend:06X} beyond ${PAYLOAD_END:06X}")
    for b in packed:
        lo, hi = b["range"]
        if lo < pend and LOADADDR < hi:
            raise BuildError(f"blob {b['name']} destination overlaps the payload ${LOADADDR:06X}-${pend:06X}")
    if syms.get("hal_tick_end", TICK_HOOK) != TICK_HOOK:
        raise BuildError("hal_tick_end moved")

    # 5. ADF
    boot = OUT / "boot.bin"
    asm_bin(BOOT_SRC, boot, "68000", [])
    out = Path(a.out)
    man = adf.build(boot, payload, out, [], 1)

    rep = {
        "adf": str(out), "payload_bytes": len(pb), "payload_range": f"${LOADADDR:06X}-${pend - 1:06X}",
        "hal_resident_end": f"${resident_end:06X}",
        "scenario": sc["name"], "dips": sc["dips"], "has_scenario": bool(has_scen), "has_bg": bool(has_bg),
        "debug_halt": bool(a.debug_halt), "force_vbl": a.force_vbl, "boot_line": a.boot_line,
        "pace": {"source": a.pace, "ticks": len(pace)} if pace else None,
        "irqpts": {"source": a.irqpts, "entries": len(irqs)} if a.irqpts else None, "cal_ticks": a.cal_ticks,
        "packer": f"shrinkler -d -{a.shrink_level}",
        "blobs": [{"name": b["name"], "dest": f"${b['dest']:06X}", "unpacked": b["unpacked"],
                   "packed": b["packed"], "parity": b["parity"]} for b in packed],
        "patches": plog, "symbols": {k: f"${v:06X}" for k, v in sorted(syms.items())
                                     if k.startswith(("hal_", "bg_init", "bg_frame", "bg_shadow", "bg_scroll",
                                                       "bg_stats", "scen_table", "blob_table"))},
        "adf_manifest": man["boot"], "build_s": round(time.time() - t0, 1),
    }
    out.with_suffix(".json").write_text(json.dumps(rep, indent=1) + "\n")
    return rep


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--roms", default=os.environ.get("MUG_ROMS"),
                    help="ROM directory or zip (default: $MUG_ROMS, else arc/mugsmash)")
    ap.add_argument("--out", default=str(OUT / "mugsmash-m1.adf"))
    ap.add_argument("--scenario", help="scripted-input scenario JSON (tools/scenarios/)")
    ap.add_argument("--dips", default="freeplay", choices=sorted(m1_scenario.DIPS))
    ap.add_argument("--no-bg", action="store_true")
    ap.add_argument("--no-bgtiles", action="store_true")
    ap.add_argument("--debug-halt", action="store_true")
    ap.add_argument("--force-vbl", type=int, default=2, choices=range(0, 4),
                    help="vblank bodies run back to back when the game first unmasks (default 2)")
    ap.add_argument("--boot-line", type=int, default=61,
                    help="jump to the reset entry at this beam line, -1 = at once (default 61)")
    ap.add_argument("--pace", help="MAME reference ticks.csv: lockstep pacing (test builds only)")
    ap.add_argument("--cal-ticks", type=int, default=16,
                    help="empty ticks measured at boot to calibrate the measurement floor (0 = off)")
    ap.add_argument("--pace-max", type=int, default=20000, help="pace at most this many ticks")
    ap.add_argument("--irqpts", help="irqpts.csv (m1run.py irqpts): exact interrupt-point replay")
    ap.add_argument("--shrink-level", type=int, default=1, choices=range(1, 10))
    a = ap.parse_args(argv)
    if a.irqpts:
        if a.pace:
            ap.error("--irqpts and --pace exclude each other")
        a.force_vbl, a.boot_line = 0, -1
    try:
        rep = build(a)
    except (BuildError, roms.RomError, m1_scenario.ScenarioError) as e:
        print(f"m1.py: {e}", file=sys.stderr)
        return 1
    print(json.dumps({k: rep[k] for k in ("adf", "payload_bytes", "payload_range", "hal_resident_end",
                                          "scenario", "has_bg", "build_s")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
