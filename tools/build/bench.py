#!/usr/bin/env python3
"""The M2 real-hardware benchmark disk (docs/bench.md): build, run in the emulator, parse and
compare results.

  bench.py build [--roms DIR|ZIP] [--out build/bench/mugbench.adf] [--runs SPEC] [--nowrite]
      The user's ROMs -> tools/build/m2.py (BENCH=1, src/bench/bench.s, both scenarios' tables
      in the program image's $FF fill) -> a Fast File System disk (DOS\\1, label MUGBENCH):
      MUGBENCH.BIN (the payload: data blocks 2-879 and 882 on, which the bootblock reads in two
      parts; delete-protected) and README.TXT; checked with tools/amiga/ffs.py. Personal: it
      holds ROM data, never distribute it. SPEC (test variants): comma list of
      SCEN:MODE:FROM-TO, SCEN m1|duo1, MODE seq|ovl (default the four runs of docs/bench.md).
  bench.py emu --adf X.adf --out DIR [--model a1200] [--log] [--wp] [--max-min M]
      Boots a copy of X.adf (DIR/disk.adf, written to in place) headless in PUAE until the
      benchmark has finished; DIR/screen.png, DIR/RESULTnn.TXT, DIR/emu.json (state, ffs.py
      check after the session, parsed results). --log also records the m2run.py frame log per
      run (DIR/runN/) and runs m2run.py rate on each window, for the comparison with the
      on-target figures (DIR/harness.json). --wp: the disk write-protected.
  bench.py parse RESULTnn.TXT [--json OUT]      the machine-readable block, with derived figures
  bench.py compare REAL.TXT [--emu build/bench/emu/RESULT01.TXT]
      A real-hardware results file against the emulated baseline of the same disk.
  bench.py fill --adf X.adf --out Y.adf --leave N [--step K]   a test disk with only N free
      blocks (every K-th free block: scattered), the rest taken by FILLER.DAT
  bench.py ostest --adf X.adf --out DIR STEP   AmigaOS 3.1 in the emulator (docs/bench.md 7):
      STEP = b (after a first session: list, read and copy RESULT01.TXT, Info, delete it,
      write foreign files), d (after the second session: read the new file, check the foreign
      files), v (validation of a copy whose bitmap flag is invalid).

All Amiga figures are emulated (PUAE) unless they come from a real machine's RESULTnn.TXT.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import struct
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for _p in ("tools", "tools/amiga", "tools/analysis", "tools/build"):
    if str(ROOT / _p) not in sys.path:
        sys.path.insert(0, str(ROOT / _p))
import ffs  # noqa: E402
import m1_scenario  # noqa: E402
import m1  # noqa: E402

VASM = ROOT / "tools" / "bin" / "vasmm68k_mot"
OUT = ROOT / "build" / "bench"
LOADADDR = 0x100800
HOLES = {"m1_stage1": 0x04AB00, "duo1_stage1": 0x057700}     # code-map.md: $FF fill
HOLE_END = {0x04AB00: 0x050000, 0x057700: 0x060000}
SCEN = ("m1_stage1", "duo1_stage1")
IRQPTS = {"m1_stage1": ["build/m2/irqpts/m1_stage1", "build/m1/irqpts/m1_stage1"],
          "duo1_stage1": ["build/m2/irqpts/duo1_stage1", "build/m1/irqpts/duo1_stage1"]}
DEFAULT_RUNS = "m1:seq:760-4360,m1:ovl:760-4360,duo1:seq:4400-12900,duo1:ovl:4400-12900"
DISK_DATE = dt.datetime(2026, 11, 21, 12, 0, 0)
DUMP_SLOTS, DUMP_SLOT = 2, 0x40000      # build --dump: bench.s BN_DUMP (slots), BN_DSLOT
DUMP_AUTO = "1:2180"                    # build --dump: the automatic pair (--dump-auto RUN:TAG | off): run 1's first export with tag >= 2180 (TIME 94)
BENCH_RELOC_WORDS = 608        # --profile fast: m2.py's relocation table (fast_reloc) for the resident part with bench.s
                               # (461 words needed on 2026-11-23; m2.py reserves 320 for its own builds)
                               # 576: S1 needs 520 (1040 bytes, m3s2l2) + 56 margin (~56 more fields; m3s2x)
README_FAST = """
This is the fast RAM build (--profile fast): on a 68020 or better with fast
RAM the program runs from a block of fast RAM, and the results file's first
line says "fast RAM profile"; without fast RAM it runs in chip RAM.
"""
FRAME_CCK = 313 * 227
SRC_GLOBS = ("src/bench/*.s", "src/hal/*.s", "src/hal/*.i", "src/boot/boot.s", "src/hwtest/text.s")
README = """Mug Smashers Amiga port - M2 benchmark disk (A1200, AGA, Kickstart 2.0 or later)

Boot this disk in DF0. It needs no Workbench. It runs the M2 game four times
(1-player and 2-player stage 1, each with the sequential and the overlap
scheduler), about 15 minutes in all, then shows the results.

After every run it writes the results so far to RESULTnn.TXT on this disk
(nn = one more than the highest RESULTnn.TXT already here, 01 if none). Leave
the disk write-enabled. Copy the file off with AmigaOS (for example
"copy DF0:RESULT01.TXT RAM:") and delete result files whenever you like.

MUGBENCH.BIN is the program; it is protected against deletion. Do not delete it.
Details: docs/bench.md in the project.
"""


class BenchError(Exception):
    pass


def rel(p: Path) -> str:
    try:
        return str(Path(p).resolve().relative_to(ROOT))
    except ValueError:
        return str(p)


# ------------------------------------------------------------------------------- build
def build_id() -> int:
    h = hashlib.sha1()
    for g in SRC_GLOBS:
        for p in sorted(ROOT.glob(g)):
            h.update(p.name.encode() + p.read_bytes())
    return int(h.hexdigest()[:8], 16) % 1000000


def scen_bin(name: str) -> tuple[bytes, bytes, int, dict]:
    sc = m1_scenario.load(ROOT / "tools" / "scenarios" / f"{name}.json")
    runs = m1_scenario.runs(sc)
    s = b"".join(struct.pack(">I4H", f, *w) for f, w in runs)
    s += struct.pack(">I4H", 0xFFFFFFFF, *m1_scenario.DIPS[sc["dips"]])
    src = next((ROOT / d / "irqpts.csv" for d in IRQPTS[name] if (ROOT / d / "irqpts.csv").exists()), None)
    if src is None:
        raise BenchError(f"no irqpts.csv for {name} in {IRQPTS[name]} "
                         f"(tools/build/m2run.py irqpts --scenario tools/scenarios/{name}.json)")
    irqs = m1.irq_points(src)
    q = b"".join(struct.pack(">III", v, pc, hh) for v, pc, hh in irqs) + struct.pack(">III", 0xFFFFFFFF, 0, 0)
    return s, q, len(irqs), {"dips": sc["dips"], "runs": len(runs), "irqpts": rel(src), "irq_entries": len(irqs)}


def parse_runs(spec: str) -> list[tuple[int, int, int, int]]:
    out = []
    for item in spec.split(","):
        sc, mode, win = item.split(":")
        f, t = win.split("-")
        out.append(({"m1": 0, "duo1": 1}[sc], {"seq": 0, "ovl": 1}[mode], int(f), int(t)))
    if not 1 <= len(out) <= 4:
        raise BenchError("--runs: 1 to 4 runs")
    return out


def bootblock(work: Path, n_blocks: int, set_id: int, fast_alloc: int = 0, fast_alloc_mmu: int = 0,
              gate: int = 0) -> tuple[bytes, int]:
    """The split-read bootblock and the bytes its code uses; fast_alloc (--profile fast, m2.FAST_ALLOC): also
    boot.s's AllocMem of the fast block (BOOT_FBASE), checked by its 'MUGF' marker as m2.py does."""
    import adf
    bb_bin = work / "boot_split.bin"
    fdef = [f"-DFAST_ALLOC={fast_alloc}"] if fast_alloc else []
    fdef += [f"-DFAST_ALLOC_MMU={fast_alloc_mmu}"] if fast_alloc_mmu else []      # --fast-mmu 1: the larger allocation first
    fdef += ["-DGATE=1"] if gate else []                                          # --gate 1: M6-2's boot gate (boot.s)
    subprocess.run([str(VASM), "-Fbin", "-m68000", "-quiet", "-DSPLIT_READ", *fdef, "-o", str(bb_bin),
                    str(ROOT / "src" / "boot" / "boot.s")], check=True, cwd=ROOT)
    raw = bb_bin.read_bytes()
    if len(raw) > 1024:
        raise BenchError(f"the split bootblock ({len(raw)} bytes) does not fit 1,024")
    if fast_alloc and raw.count(b"MUGF" + struct.pack(">I", fast_alloc)) != 1:
        raise BenchError(f"--profile fast: the bootblock does not allocate the fast block: its 'MUGF' marker for "
                         f"{fast_alloc} bytes is missing (src/boot/boot.s, FAST_ALLOC)")
    if fast_alloc_mmu and raw.count(b"MUGM" + struct.pack(">I", fast_alloc_mmu)) != 1:
        raise BenchError(f"--fast-mmu 1: the bootblock does not try the larger allocation: its 'MUGM' marker for "
                         f"{fast_alloc_mmu} bytes is missing (src/boot/boot.s, FAST_ALLOC_MMU)")
    bb = bytearray(raw.ljust(1024, b"\0"))
    if bb[:4] != b"DOS\x01" or bb[16:20] != b"MUGB":
        raise BenchError("split bootblock lacks 'DOS\\1' or 'MUGB'")
    n1 = min(n_blocks, ffs.ROOT - 2)
    n2 = n_blocks - n1
    for off, v in ((20, 2 * 512), (24, n1 * 512), (28, LOADADDR), (32, LOADADDR + 8), (36, set_id),
                   (40, (ffs.ROOT + 2) * 512 if n2 else 0), (44, n2 * 512)):
        struct.pack_into(">I", bb, off, v)
    struct.pack_into(">I", bb, 4, 0)
    struct.pack_into(">I", bb, 4, adf.bootblock_checksum(bytes(bb)))
    used = len(raw.rstrip(b"\0"))                  # boot.s pads to 1,024: the code's end (its last bytes may be 0)
    if fast_alloc:
        used = max(used, raw.find(b"MUGF") + 8)
    return bytes(bb), used


def patch_cfg(payload: bytearray, syms: dict, runs: list, nowrite: bool, nosample: bool = False):
    o = syms["bench_cfg"] - LOADADDR
    if payload[o:o + 4] != b"MBCF":
        raise BenchError("bench_cfg not found in the payload")
    struct.pack_into(">HH", payload, o + 6, len(runs), (1 if nowrite else 0) | (2 if nosample else 0))
    for i in range(4):
        sc, mode, f, t = runs[i] if i < len(runs) else (0, 0, 0, 0)
        struct.pack_into(">HHII", payload, o + 12 + 12 * i, sc, mode, f, t)


def make_disk(payload: bytes, boot: bytes, readme: str = README) -> ffs.Volume:
    v = ffs.mkfs("MUGBENCH", DISK_DATE, boot)
    n = (len(payload) + 511) // 512
    blocks = list(range(2, ffs.ROOT))[:n]
    blocks += list(range(ffs.ROOT + 2, ffs.ROOT + 2 + n - len(blocks)))
    if blocks[-1] >= ffs.NBLK - 40:
        raise BenchError(f"payload of {len(payload)} bytes leaves no room on the disk")
    ffs.add_file(v, "MUGBENCH.BIN", payload, DISK_DATE, data_blocks=blocks, protect=ffs.FIBF_DELETE)
    ffs.add_file(v, "README.TXT", readme.encode("ascii"), DISK_DATE)
    return v


def cmd_build(a) -> int:
    import m2
    fast = a.profile == "fast"
    fc = getattr(a, "fast_cache", None)
    if fc is None:                           # item 35: m2.py's default, 2 in the fast profile
        fc = 2 if fast else 0
    if fc and not fast:
        raise BenchError("--fast-cache needs --profile fast")
    fm = getattr(a, "fast_mmu", None)
    if fm is None:                           # item 4 step 3: m2.py's default, 1 in the fast profile
        fm = 1 if fast else 0
    if fm and not fast:
        raise BenchError("--fast-mmu needs --profile fast")
    # default output: build/bench/mugbench.adf; fast profile mugbench_fast.adf, or mugbench_fast_cN[m].adf when
    # --fast-cache or --fast-mmu is not the fast default (2, 1), so that a variant never replaces the default disk
    a.out = a.out or str(OUT / (("mugbench_fast.adf" if (fc, fm) == (2, 1) else f"mugbench_fast_c{fc}{'m' if fm else ''}.adf") if fast else "mugbench.adf"))
    out = Path(a.out) if Path(a.out).is_absolute() else ROOT / a.out
    work = out.parent / f"{out.stem}.work"
    work.mkdir(parents=True, exist_ok=True)
    xdefs = list(getattr(a, "define", None) or [])      # --define NAME=VALUE (deferred item 96); none: the disk as before
    bid = a.build_id if getattr(a, "build_id", None) is not None else build_id()
    if xdefs and getattr(a, "build_id", None) is None:   # other symbols = another build: its own id
        bid = (bid + int(hashlib.sha1(" ".join(xdefs).encode()).hexdigest()[:8], 16)) % 1000000
    tabs, info, defs, image_data = {}, {}, [], []
    for i, name in enumerate(SCEN):
        s, q, nq, inf = scen_bin(name)
        base = HOLES[name]
        qa = (base + len(s) + 3) & ~3
        if qa + len(q) > HOLE_END[base]:
            raise BenchError(f"{name}: tables of {len(s) + len(q)} bytes do not fit ${base:06X}-${HOLE_END[base]:06X}")
        (work / f"{name}_scen.bin").write_bytes(s)
        (work / f"{name}_irq.bin").write_bytes(q)
        image_data += [f"{work / f'{name}_scen.bin'}@${base:06X}", f"{work / f'{name}_irq.bin'}@${qa:06X}"]
        defs += [f"BN_S{i}SCEN=${base:06X}", f"BN_S{i}IRQ=${qa:06X}", f"BN_S{i}IRQN={nq}"]
        info[name] = inf | {"scen_at": f"${base:06X}", "scen_bytes": len(s), "irq_at": f"${qa:06X}", "irq_bytes": len(q)}
    dips = {info[n]["dips"] for n in SCEN}
    if len(dips) != 1:
        raise BenchError(f"the two scenarios use different DIP settings {dips}")
    dummy = work / "dummy.json"
    dummy.write_text(json.dumps({"name": "bench", "description": "benchmark disk: the real tables are in the "
                                 "image (bench.py)", "dips": dips.pop(), "end": 1, "events": []}) + "\n")
    dq = work / "dummy_irqpts.csv"
    dq.write_text("vbl,pc,flag,gap,d0,t7\n")
    argv = ["--out", str(work / "m2bench.adf"), "--work", str(work / "m2"), "--scenario", str(dummy),
            "--irqpts", str(dq), "--store", str(getattr(a, "store", None) or "m2"), "--tables", "hal", "--include", "src/bench/bench.s",
            "--define", "BENCH=1", "--define", "R_OVERLAP=1", "--define", f"BN_BUILD={bid}"]
    if fast:
        argv += ["--profile", "fast", "--fast-cache", str(fc), "--fast-mmu", str(fm)]       # explicit: m2.py's default is 2
        m2.FAST_RELOC_WORDS = max(m2.FAST_RELOC_WORDS, BENCH_RELOC_WORDS)
    for d in defs:
        argv += ["--define", d]
    for d in xdefs:
        argv += ["--define", d]
    for x in image_data:
        argv += ["--image-data", x]
    diag = 0x25000 if getattr(a, "diag", False) else 0     # bench.s BN_DIAG: the diagnostic records' bytes
    if diag:
        if not (fast and fm):
            raise BenchError("--diag needs --profile fast and --fast-mmu 1 (the records lie in that allocation)")
        argv += ["--define", f"BN_DIAG={diag}"]
        m2.FAST_ALLOC_MMU += diag              # boot.s, hal.s: the larger allocation; the records at its end
        m2.FAST_RELOC_WORDS += 64              # bn_dgrec / bn_dgsave: their absolute addresses
    force = getattr(a, "force", None)          # bench.s BN_FORCE: a forced render schedule (debug, build/perf/i4s3/z_note.md)
    if force:
        if not diag:
            raise BenchError("--force needs --diag (the records show the schedule reached)")
        argv += ["--define", "BN_FORCE=1", "--include", force]
        m2.FAST_RELOC_WORDS += 64              # bn_fdec / bn_fchk: their absolute addresses
    dump = getattr(a, "dump", False)           # bench.s BN_DUMP: blitter-busy counters, state dumps (debug, build/perf/i4s3/z2_note.md)
    dump_at = getattr(a, "dump_at", None)
    if dump_at and not dump:
        raise BenchError("--dump-at needs --dump")
    if dump:
        if not (fast and fm):
            raise BenchError("--dump needs --profile fast and --fast-mmu 1 (the dumps lie in that allocation)")
        argv += ["--define", f"BN_DUMP={DUMP_SLOTS}"]
        m2.FAST_ALLOC_MMU += (DUMP_SLOTS + 2) * DUMP_SLOT    # the slots and the pack area, before the records
        m2.FAST_RELOC_WORDS += 448             # bn_bbc / bn_dexp / bn_dcap / bn_dsave / bn_dtxt: absolute addresses (z4: + bn_dsec, bn_dreg2)
        # RUN:TAG,...: a pair of dumps from the first export of run RUN with tag >= TAG; and the
        # automatic pair (run | $8000: trigger 4; --dump-auto, default run 1 tag 2180: the TIME 94
        # moment of the blink on disks D, E, K2). 2 slots: the first trigger takes the only pair.
        ents = [tuple(int(v) for v in x.split(":")) for x in (dump_at or "").split(",") if x]
        for x in (getattr(a, "dump_press", None) or "").split(","):   # K4 test builds: emulated presses (run | $4000)
            if x:
                pr, pt = (int(v) for v in x.split(":"))
                ents.append((0x4000 | pr, pt))
        if getattr(a, "dump_wtest", None):                             # K4 test builds: the watchdog's test (bn_wtst)
            argv += ["--define", f"BN_WTEST={int(a.dump_wtest)}"]
        auto = getattr(a, "dump_auto", None) or DUMP_AUTO
        if auto != "off":
            ar, at = (int(v) for v in auto.split(":"))
            ents.append((0x8000 | ar, at))
        tab = out.parent / (out.stem + "_dumpat.s")
        tab.write_text("bn_dat:\n" + "".join(f"\tdc.w\t{r},0\n\tdc.l\t{t}\n" for r, t in ents) + "\tdc.w\t0,0\n")
        argv += ["--define", "BN_DAT=1", "--include", str(tab)]
    if a.roms:
        argv += ["--roms", a.roms]
    if m2.main(argv):
        raise BenchError("m2.py failed")
    rep = json.loads((work / "m2bench.json").read_text())
    syms = m1.symbols(work / "m2" / "payload.lst")
    payload = bytearray((work / "m2" / "payload.bin").read_bytes())
    if fast:                                   # payload.lst is m2.py's assembly A: symbols back at chip addresses
        syms = m2.fast_unshift(syms, len(payload), m2.fast_regions(None))
    runs = parse_runs(a.runs)
    patch_cfg(payload, syms, runs, a.nowrite, a.nosample)
    n = (len(payload) + 511) // 512
    if getattr(a, "gate", 0) and not fast:
        raise SystemExit("--gate 1 needs --profile fast")
    boot, boot_used = bootblock(work, n, bid, m2.FAST_ALLOC if fast else 0, m2.FAST_ALLOC_MMU if fm else 0,
                                getattr(a, "gate", 0))
    v = make_disk(bytes(payload), boot, README + README_FAST if fast else README)
    chk = v.check()
    if not chk["ok"]:
        raise BenchError("the new disk fails ffs.py check: " + "; ".join(chk["errors"]))
    out.write_bytes(v.d)
    names = ("bench_cfg", "bn_state", "bn_phase", "bn_run", "bn_done", "bn_saveres", "bn_savenn", "bn_saves",
             "bn_tracks_w", "bn_wretry", "bench_vertb", "bench_go", "hal_restart", "hal_resident_end", "payload_end",
             "ff_errtrk", "ff_nn")
    man = {"adf": rel(out), "sha1": hashlib.sha1(v.d).hexdigest(), "build": bid, "runs": a.runs, "nowrite": a.nowrite,
           "profile": a.profile, **({"defines": xdefs} if xdefs else {}), "fast_cache": fc, "fast_mmu": fm, "boot_bytes": boot_used, "payload_bytes": len(payload), "payload_blocks": n, "boot_parts": [min(n, 878), n - min(n, 878)],
           "resident_bytes_free": rep["resident_bytes_free"], "store": (rep.get("store") or {}).get("set"),
           "tables": info, "symbols": {k: f"${syms[k]:06X}" for k in names if k in syms},
           "disk": {"label": chk["label"], "used": chk["used"], "free": chk["free"],
                    "files": [{k: f[k] for k in ("path", "block", "size", "protect", "data_blocks", "ext_blocks")
                               if k in f} for f in chk["files"]]},
           "m2_report": rel(work / "m2bench.json")} | ({"fast": rep.get("fast")} if fast else {})
    if diag:
        man["diag_bytes"] = diag
    out.with_suffix(".json").write_text(json.dumps(man, indent=1) + "\n")
    print(json.dumps({k: man[k] for k in ("adf", "sha1", "build", "profile", "boot_bytes", "payload_bytes", "resident_bytes_free", "runs")}
                     | {"free_blocks": chk["free"]}))
    return 0


def manifest(adf: Path) -> dict:
    p = Path(adf).with_suffix(".json")
    if not p.exists():
        raise BenchError(f"{p} missing (made by bench.py build)")
    m = json.loads(p.read_text())
    m["sym"] = {k: int(v[1:], 16) for k, v in m["symbols"].items()}
    return m


# ------------------------------------------------------------------------------- parse
def pct(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    k = (len(xs) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def parse_text(text: str) -> dict:
    i = text.find("#MUGBENCH-DATA")
    if i < 0:
        raise BenchError("no #MUGBENCH-DATA block")
    j = text.find("#END", i)
    if j < 0:
        raise BenchError("the data block has no #END (file cut short?)")
    body = text[i:j]
    end = dict(x.split("=") for x in text[j:].split("\n")[0].split()[1:])
    data = body.encode("latin-1")
    ok = int(end["n"]) == len(data) and int(end["sum"]) == sum(data) & 0xFFFFFFFF
    res = {"checksum_ok": ok, "header": {}, "machine": {}, "mem": [], "runs": {}}
    for ln in body.split("\n"):
        f = ln.split()
        if not f:
            continue
        kv = {x.split("=")[0]: x.split("=")[1] for x in f[1:] if "=" in x}
        if f[0] == "#MUGBENCH-DATA":
            res["header"] = {k: int(v) for k, v in kv.items()}
        elif f[0] == "M":
            res["machine"] = {k: int(v) for k, v in kv.items()}
        elif f[0] == "MEM":
            res["mem"].append({k: int(v) for k, v in kv.items()})
        elif f[0] == "IK":                              # record 3, once per file: positional, IK_KINDS' order
            c = [int(x) for x in kv.get("c", "").split(",") if x != ""]
            if int(kv.get("n", -1)) != len(IK_KINDS) or len(c) != len(IK_KINDS):
                raise BenchError("record 3 (IK line): n=%s, %d values, this parser's table has %d kinds"
                                 % (kv.get("n"), len(c), len(IK_KINDS)))
            res["ik"] = {"void": int(kv["v"]), "cck": c}
        elif f[0][0] == "R":
            r = res["runs"].setdefault(int(f[0][1:]), {"hist": {}})
            r.update({k: int(v) - (1 << 32) if k == "debt" and int(v) >= 1 << 31 else int(v) for k, v in kv.items()})
        elif f[0][0] == "H":
            r = res["runs"].setdefault(int(f[0][1:]), {"hist": {}})
            c = [int(x) for x in kv.get("c", "").split(",") if x != ""]
            r["hist"][f[1]] = {"w": int(kv["w"]), "at": int(kv["at"]), "c": c}
    for r in res["runs"].values():
        r["derived"] = derive(r)
    if "ik" in res:
        res["ikinds"] = ik_derive(res["ik"], [r.get("dc_regb_min") for r in res["runs"].values()])
    return res


def _expand(h: dict, centre: bool = False) -> list[float]:
    out = []
    for i, n in enumerate(h["c"]):
        v = (h["at"] + i) * h["w"] + (h["w"] / 2 if centre and h["w"] > 1 else 0)
        out += [v] * n
    return out

# item 69, record 3 (bench.s bn_ikal, bn_iktab): one instruction kind per timed loop of 8 bodies and a dbf, 64 passes
# = 512 bodies, in the blank lines; chip profile only. The results file carries it once, behind the last run, as one
# positional line 'IK n=<kinds> v=<void bits> c=<CCK per kind>' in THIS table's order (a list of another length is
# refused). Name, instructions per body (k: bench.s' `rept 8*k`), body.
IK_BODIES = 512
IK_KINDS = (
    ("body", 5, "DC_BODY, the control: the loop of dc_regb (bn_dc_reg itself)"),
    ("empty", 0, "the dbf alone"),
    ("add", 7, "add.l d0,d1"),
    ("lsr1", 7, "lsr.l #1,d4"),
    ("lsrw4", 7, "lsr.w #4,d1"),
    ("rol5", 7, "rol.l #5,d1"),
    ("lsld", 7, "lsl.l d4,d1 with d4 = 8"),
    ("swap", 7, "swap d0"),
    ("mvq", 6, "moveq #$55,d0 + move.l d0,d1 (mean of the two)"),
    ("andi", 2, "and.l #$0f0f0f0f,d0"),
    ("mulu", 1, "mulu.w d4,d1 with d4 = $9e37 (odd: the product's low word never becomes 0)"),
    ("bra", 3, "bra.s taken, over one word"),
    ("bnent", 7, "bne.s not taken (Z set)"),
    ("lea", 4, "lea 4(a1),a1 + addq.l #4,a1 (mean of the two)"),
    ("rdl", 4, "move.l (a5),d0, chip RAM"),
    ("wrl", 4, "move.l d0,(a5), chip RAM"),
    ("rdw", 4, "move.w (a5),d0, chip RAM"),
    ("rdbx", 3, "move.b (a5,d1.w),d0 with d1 = 3, chip RAM"),
    ("mm", 2, "move.l (a5),(a0), chip RAM to chip RAM"),
    ("btst", 3, "btst #1,(a5), chip RAM"),
    ("eor", 7, "eor.l d1,d0 (gfx_decode: GFX_LINE's most frequent)"),
    ("addx", 6, "add.b d1,d1 + addx.l d0,d0 (gfx_unzx0's bit reader; mean)"),
    ("rdbp", 6, "move.b (a0)+,d1 + subq.l #1,a0, chip RAM (gfx_unzx0's byte fetch; mean)"),
)


def ik_derive(ik: dict, regb: list) -> dict:
    """Record 3, per kind: CCK for 512 bodies (the minimum over the file's runs) and CPU clocks (4 per CCK) per
    instruction: (minimum - the empty loop's) x 4 / (512 x k). void: a measure of the kind left the blank lines in
    some run (its bit of v; the minimum is then that of the other measures) or it was never measured (0).
    body_minus_regb: the control, body's minimum - the runs' smallest dc_regb_min, must be 0."""
    c, vb = ik["cck"], ik["void"]
    e = c[[n for n, _, _ in IK_KINDS].index("empty")] or None
    out = {"bodies": IK_BODIES, "void_mask": vb, "void": [], "kinds": {}}
    for i, (name, k, what) in enumerate(IK_KINDS):
        mn = c[i] or None
        if vb >> i & 1 or mn is None:
            out["void"].append(name)
        out["kinds"][name] = {
            "k": k, "what": what, "cck_min": mn,
            "clk_per_ins": round((mn - e) * 4 / (IK_BODIES * k), 3) if k and mn is not None and e is not None else None}
    g = [x for x in regb if x not in (None, 0, 0xFFFFFFFF)]
    b = out["kinds"]["body"]["cck_min"]
    out["body_minus_regb"] = b - min(g) if b is not None and g else None
    return out



def derive(r: dict) -> dict:
    """The figures of m2run.py rate/budget from a run's record (exact where the histogram has
    one-unit bins: display periods, latency; else bin centres, marked approx)."""
    if r.get("status", 0) < 2 or not r.get("frames"):
        return {}
    H = r["hist"]
    per = _expand(H["per"])
    rates = [50.0 / p for p in per if p > 0]
    lat = _expand(H["lat"])
    d = {"renders_per_s_mean": round(r["commits"] / r["frames"] * 50, 3),
         "renders_per_s_p50": round(pct(rates, 0.5), 2) if rates else None,
         "renders_per_s_p5": round(pct(rates, 0.05), 2) if rates else None,
         "latency_frames_p50": pct(lat, 0.5), "latency_frames_mean": round(r["latsum"] / r["nlat"], 2) if r["nlat"] else None,
         "fe_cck_mean": round(r["fesum"] / r["nrend"]) if r["nrend"] else None,
         "fe_cck_p50_approx": pct(_expand(H["fe"], True), 0.5), "fe_cck_p95_approx": pct(_expand(H["fe"], True), 0.95),
         "fe_cck_max": r["femax"],
         "blt_cck_mean": round(r["bltsum"] / r["nrend"]) if r["nrend"] else None,
         "blocks_mean": round(r["blksum"] / r["nrend"], 1) if r["nrend"] else None,
         "cpu_pct_mean": round(r["cpusum"] / r["ncpu"] / FRAME_CCK * 100, 1) if r["ncpu"] else None,
         "cpu_pct_p50_approx": pct(_expand(H["cpu"]), 0.5),
         "blitter_phase_pct_of_frame_mean": round(r["bltfsum"] / r["frames"] / FRAME_CCK * 100, 1),
         "tick_cck_mean": round(r["tsum"] / r["nticks"]) if r["nticks"] else None,
         "tick_cck_p50_approx": pct(_expand(H["tick"], True), 0.5), "tick_cck_p95_approx": pct(_expand(H["tick"], True), 0.95),
         "tick_cck_total": r["tsum"], "ticks": r["nticks"], "tick_range": [r["tfirst"], r["tlast"]],
         "renders": r["nrend"], "frames": r["frames"], "commits": r["commits"],
         "overruns": r["w_ovr"], "amiga_only_overruns": r["w_aovr"], "renderer_delayed_ticks": r["w_rovr"],
         "deadline_hits": r["w_dead"], "late_swaps": r["w_late"], "decmiss": r["w_decmiss"],
         "unexpected_irq": r["e_unexp"], "replay_sync_lost_vbl": r["irqfail"] - 1 if r["irqfail"] else None,
         "frames_to_window": r["wframe0"]}
    if "w_tdec" in r:
        # item 69, record 1: the renderer's phase sums over the window (spr.s SPR_T, the render's CPU clock)
        ph = {k[3:]: r[k] for k in ("w_tsnap", "w_tgroup", "w_tplan", "w_tcache", "w_tdec", "w_tmcomp", "w_tem23",
                                    "w_tem5") if k in r}
        d["dec_cck_total"] = r["w_tdec"]
        d["dec_misses"] = r["w_tmissc"]
        d["dec_cck_per_miss"] = round(r["w_tdec"] / r["w_tmissc"], 1) if r["w_tmissc"] else None
        d["dec_pct_of_fe"] = round(r["w_tdec"] / r["fesum"] * 100, 1) if r["fesum"] else None
        d["phase_cck_per_render"] = {k: round(v / r["nrend"]) for k, v in ph.items()} if r["nrend"] else None
        d["phase_sum_pct_of_fe"] = round(sum(ph.values()) / r["fesum"] * 100, 1) if r["fesum"] else None
    if r.get("dc_reps"):
        # item 69, record 2: the display calibration (bench.s bn_dcal). CCK per measure of dc_bodies loop bodies:
        # reg (registers, cached), mem (+ a chip-RAM long read and write per body), big (code not cached), each in
        # the blank lines (b) and inside the displayed lines (d). A void measure (its flag bit) gives None.
        dc = {"reps": r["dc_reps"], "bodies": r["dc_bodies"], "void": []}
        for i, k in enumerate(("regb", "regd", "memb", "memd", "bigb", "bigd")):
            void = bool(r["dc_flags"] >> i & 1) or r["dc_%s_min" % k] == 0xFFFFFFFF
            if void:
                dc["void"].append(k)
            dc[k + "_min"] = None if r["dc_%s_min" % k] == 0xFFFFFFFF else r["dc_%s_min" % k]
            dc[k + "_mean"] = None if void else round(r["dc_%s_sum" % k] / r["dc_reps"], 1)
        for v in ("reg", "mem", "big"):
            b, e = dc[v + "b_min"], dc[v + "d_min"]
            dc[v + "_displayed_over_blank"] = round(e / b, 4) if b and e else None
        for p in ("b", "d"):
            g = dc["reg%s_min" % p]
            for v in ("mem", "big"):
                x = dc["%s%s_min" % (v, p)]
                dc["%s%s_minus_reg_per_body" % (v, p)] = round((x - g) / r["dc_bodies"], 3) if x and g else None
        d["dispcal"] = dc
    return d


def cmd_parse(a) -> int:
    res = parse_text(Path(a.file).read_text(encoding="latin-1"))
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps({"checksum_ok": res["checksum_ok"], "header": res["header"], "machine": res["machine"],
                      "runs": {k: v["derived"] | {"status": v.get("status")} for k, v in res["runs"].items()}}
                     | ({"ikinds": res["ikinds"]} if "ikinds" in res else {}), indent=1))
    return 0 if res["checksum_ok"] else 1


SCEN_NAME = {0: "m1_stage1", 1: "duo1_stage1"}
MODE_NAME = {0: "sequential", 1: "overlap"}
# gameplay S medians of the M2 timing replay builds (docs/m2.md 0 / 2.4, emulated)
S_EMU = {0: 1.054, 1: 1.077}
# renders per second of the M2 timing replay builds, same windows (docs/m2.md 4.1, emulated): the
# disk's own sampling costs 1-2 % of that in the emulator (docs/bench.md 8), so the M2 figure
# on a real machine is estimated as real x M2_REF / emulated disk
M2_REF = {(0, 0): 9.36, (0, 1): 9.79, (1, 0): 5.12, (1, 1): 5.46}


def cmd_compare(a) -> int:
    emu_p = Path(a.emu) if a.emu else OUT / "emu" / "RESULT01.TXT"
    real = parse_text(Path(a.real).read_text(encoding="latin-1"))
    emu = parse_text(emu_p.read_text(encoding="latin-1"))
    print(f"real: {a.real} (build {real['header'].get('build')}, checksum {'ok' if real['checksum_ok'] else 'BAD'}), "
          f"cpu 680{real['machine'].get('cpu')}, kick {real['machine'].get('kick', 0) >> 16}.{real['machine'].get('kick', 0) & 0xffff}")
    print(f"emulated baseline: {rel(emu_p)} (build {emu['header'].get('build')})")
    if real["header"].get("build") != emu["header"].get("build"):
        print("WARNING: different builds: the comparison is only meaningful for the same disk")
    keys = [("renders_per_s_mean", "renders/s mean"), ("renders_per_s_p50", "renders/s p50"),
            ("renders_per_s_p5", "renders/s p5"), ("latency_frames_p50", "latency p50 (frames)"),
            ("fe_cck_mean", "front end CCK/render"), ("blt_cck_mean", "blitter CCK/render"),
            ("blocks_mean", "blocks/render"), ("cpu_pct_mean", "CPU % of frame"),
            ("tick_cck_mean", "logic CCK/tick"), ("amiga_only_overruns", "amiga-only overruns"),
            ("deadline_hits", "deadline hits"), ("decmiss", "decmiss")]
    out = {}
    for k in sorted(set(real["runs"]) | set(emu["runs"])):
        rr, er = real["runs"].get(k, {}), emu["runs"].get(k, {})
        rd, ed = rr.get("derived", {}), er.get("derived", {})
        sc, md = SCEN_NAME.get(rr.get("scen", er.get("scen"))), MODE_NAME.get(rr.get("mode", er.get("mode")))
        print(f"\nRUN {k} {sc} {md}: real {rr.get('status')} / emulated {er.get('status')}")
        print(f"  {'':24} {'real':>12} {'emulated':>12} {'real/emu':>9}")
        row = {}
        for key, label in keys:
            x, y = rd.get(key), ed.get(key)
            ratio = round(x / y, 3) if isinstance(x, (int, float)) and isinstance(y, (int, float)) and y else None
            row[key] = {"real": x, "emu": y, "ratio": ratio}
            print(f"  {label:24} {str(x):>12} {str(y):>12} {str(ratio or ''):>9}")
        if rd and ed and (rr["scen"], rr["mode"]) in M2_REF and ed.get("renders_per_s_mean"):
            ref = M2_REF[(rr["scen"], rr["mode"])]
            est = rd["renders_per_s_mean"] * ref / ed["renders_per_s_mean"]
            print(f"  M2 renders/s on this machine (est.): {est:.2f} (M2 timing build, emulated: {ref})")
            row["m2_renders_per_s_est"] = round(est, 2)
        if rd and ed:
            same = rd["tick_range"] == ed["tick_range"] and rd["ticks"] == ed["ticks"]
            if same and rd["tick_cck_total"]:
                speed = ed["tick_cck_total"] / rd["tick_cck_total"]
                s_est = S_EMU[rr["scen"]] * speed
                print(f"  logic speed real/emulated (same {rd['ticks']} ticks): {speed:.3f}; "
                      f"S (est., emulated median {S_EMU[rr['scen']]} x that) = {s_est:.3f}")
                row["logic_speed_real_over_emu"] = round(speed, 4)
                row["S_est"] = round(s_est, 3)
            else:
                print("  logic: the tick windows differ (replay lost sync?): no speed ratio")
        out[k] = row
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1) + "\n")
    return 0


# ------------------------------------------------------------------------------- emulator
def _rl(chip, addr):
    return struct.unpack(">I", chip.read(addr, 4))[0]


def cmd_emu(a) -> int:
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    src = Path(a.adf)
    man = manifest(src)
    disk = out / "disk.adf"
    disk.write_bytes(src.read_bytes())
    cmd = [sys.executable, str(Path(__file__)), "_emu", "--adf", str(disk), "--man", str(src.with_suffix(".json")),
           "--out", str(out), "--model", a.model, "--max-min", str(a.max_min)]
    if a.log:
        cmd.append("--log")
    if a.wp:
        cmd.append("--wp")
    t0 = time.time()
    rc = subprocess.run(cmd, cwd=ROOT).returncode          # one libretro core per process
    res = json.loads((out / "emu_run.json").read_text()) if (out / "emu_run.json").exists() else {"error": f"rc {rc}"}
    v = ffs.Volume(disk.read_bytes())
    chk = v.check()
    res["ffs_check"] = {k: chk[k] for k in ("ok", "errors", "used", "free", "bm_valid", "bitmap_equals_rebuilt")}
    res["files"] = [{k: f[k] for k in ("path", "block", "size", "protect") if k in f} for f in chk["files"]]
    res["disk_changed"] = disk.read_bytes() != src.read_bytes()
    res["results"] = {}
    for f in chk["files"]:
        if f["path"].upper().startswith("RESULT") and f["path"].upper().endswith(".TXT"):
            text = v.read(f["path"])
            (out / f["path"]).write_bytes(text)
            if text[:4] in (b"MBDG", b"MBDM"):  # diagnostic records (build --diag: bench.py diag), dumps (--dump: bench.py dump)
                res["results"][f["path"]] = {"diag": True}
                continue
            try:
                p = parse_text(text.decode("latin-1"))
                res["results"][f["path"]] = {"checksum_ok": p["checksum_ok"], "header": p["header"],
                                             "runs": {k: r["derived"] | {"status": r.get("status"),
                                                                         "flags": r.get("flags")}
                                                      for k, r in p["runs"].items()}}
            except BenchError as e:
                res["results"][f["path"]] = {"error": str(e)}
    if a.log and (out / "run1").exists():
        res["harness"] = harness_compare(out, res)
    res["wall_s"] = round(time.time() - t0, 1)
    (out / "emu.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps({k: res.get(k) for k in ("state", "phase", "done", "saveres", "frames", "wall_s", "ffs_check",
                                              "disk_changed")} | {"results": list(res["results"])}
                     | ({"fbase": res["fbase"]} if "fbase" in res else {}), indent=1))
    return 0 if res.get("phase") == 3 and chk["ok"] else 1


def harness_compare(out: Path, res: dict) -> dict:
    """m2run.py rate on each logged run window vs the on-target figures of the same run."""
    import m2run
    newest = sorted(res["results"])[-1] if res["results"] else None
    tgt = res["results"].get(newest, {}).get("runs", {}) if newest else {}
    cmp = {}
    for d in sorted(out.glob("run[0-9]")):
        k = int(d.name[3:])
        meta = json.loads((d / "meta.json").read_text())
        ns = argparse.Namespace(run=str(d), from_vbl=meta["from"], to_vbl=meta["to"], out=None)
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            m2run.cmd_rate(ns)
        rate = json.loads((d / "rate.json").read_text())
        rend = [r for r in csv_rows(d / "renders.csv") if meta["from"] <= int(r["tag"]) <= meta["to"]]
        fe = [int(r["fecck"]) for r in rend]
        t = tgt.get(str(k)) or tgt.get(k) or {}
        h = {"renders_per_s_mean": rate["display_rate_hz_mean"],
             "renders_per_s_p50": rate["display_rate_hz_per_render"]["p50"],
             "renders_per_s_p5": rate["display_rate_hz_per_render"]["p5"],
             "latency_frames_p50": rate["render_latency_frames_snapshot_to_shown"].get("median"),
             "cpu_pct_p50": rate["cpu_pct_of_frame"].get("median"),
             "fe_cck_mean": round(sum(fe) / len(fe)) if fe else None,
             "fe_cck_p50": pct(fe, 0.5), "renders": len(rend), "frames": rate["frames"], "commits": rate["commits"],
             "window_counters": rate["window_counters"]}
        diff = {}
        for key in ("renders_per_s_mean", "renders_per_s_p50", "renders_per_s_p5", "fe_cck_mean", "frames", "commits",
                    "renders"):
            x, y = t.get(key), h.get(key)
            if isinstance(x, (int, float)) and isinstance(y, (int, float)) and y:
                diff[key] = round((x - y) / y * 100, 3)
        cmp[k] = {"window": [meta["from"], meta["to"]], "harness": h,
                  "target": {kk: t.get(kk) for kk in h if kk in t}, "target_minus_harness_pct": diff}
    (out / "harness.json").write_text(json.dumps(cmp, indent=1) + "\n")
    return cmp


def csv_rows(p: Path) -> list[dict]:
    import csv
    return list(csv.DictReader(open(p))) if p.exists() else []


def cmd__emu(a) -> int:
    """The emulator process (one libretro core per process)."""
    from emu import Emu, _quiet_fds, _finish
    import m1run
    out = Path(a.out)
    man = json.loads(Path(a.man).read_text())
    S = {k: int(v[1:], 16) for k, v in man["symbols"].items()}
    out_fd = _quiet_fds(out / "emu.log")
    opts = {"puae_floppy_write_protection": "enabled" if a.wp else "disabled"}
    res = {"model": a.model, "adf": a.adf, "wp": a.wp}
    t0 = time.time()
    try:
        emu = Emu(a.model, [Path(a.adf)], opts)
        chip = m1run.Chip(emu)
        limit = int(a.max_min * 60 * 50)
        log = Logger(out, chip, S) if a.log else None
        phase = 0
        while emu.frames_run < limit:
            emu.run(1)
            if log:
                log.frame(emu.frames_run)
            if emu.frames_run % 25 == 0:
                if chip.read(S["bn_state"], 4) == b"MBST":
                    phase = chip.read(S["bn_phase"], 1)[0]
                    if phase in (3, 4):
                        break
        emu.run(150)                                   # let the final screen settle
        emu.save_png(out / "screen.png")
        if log:
            log.close()
        res.update({"frames": emu.frames_run, "emulated_min": round(emu.frames_run / 50 / 60, 2),
                    "phase": chip.read(S["bn_phase"], 1)[0], "done": struct.unpack(">H", chip.read(S["bn_done"], 2))[0],
                    "saveres": struct.unpack(">i", chip.read(S["bn_saveres"], 4))[0],
                    "savenn": struct.unpack(">H", chip.read(S["bn_savenn"], 2))[0],
                    "saves": struct.unpack(">H", chip.read(S["bn_saves"], 2))[0],
                    "tracks_written": _rl(chip, S["bn_tracks_w"]), "write_retries": _rl(chip, S["bn_wretry"]),
                    "crash": chip.read(0x1FF018, 4) == b"CRSH", "state": "finished" if phase == 3 else
                    ("fatal" if phase == 4 else "timeout")})
        if man.get("profile") == "fast":        # hal.s ST_FBASE (status +$14): where the program ran, 0 in place
            res["fbase"] = f"${_rl(chip, 0x1FF014):08X}"
        (out / "chip_final.bin").write_bytes(chip.read(0, 0x200000)) if a.dump else None
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        res["error"] = repr(e)
    res["wall_s"] = round(time.time() - t0, 1)
    (out / "emu_run.json").write_text(json.dumps(res, indent=1) + "\n")
    _finish(out_fd, {"state": res.get("state"), "wall_s": res["wall_s"]}, 0)
    return 0


class Logger:
    """m2run.py run's per-frame records (frames.csv, ticks.csv, renders.csv), split by run."""

    def __init__(self, out: Path, chip, S: dict):
        import m2check
        import m2run
        self.m2run, self.out, self.chip, self.S = m2run, out, chip, S
        self.A = m2check.api()
        self.RL_LONGS, self.RL_WORDS = m2check.RL_LONGS, m2check.RL_WORDS_
        self.run = None
        self.cfg = None

    def start(self, k: int):
        self.flush()
        self.run, self.rows, self.flog, self.renders, self.rlast = k, [], [], {}, 0
        o = self.S["bench_cfg"] + 12 + 12 * k
        sc, mode, f, t = struct.unpack(">HHII", self.chip.read(o, 12))
        self.meta = {"run": k + 1, "scen": sc, "mode": mode, "from": f, "to": t}

    def frame(self, fr: int):
        c, S, A = self.chip, self.S, self.A
        if c.read(S["bn_state"], 4) != b"MBST" or c.read(S["bn_phase"], 1)[0] != 1:
            if self.run is not None and c.read(S["bn_phase"], 1)[0] == 2:
                self.flush()
            return
        k = _rl(c, S["bn_run"])
        if k != self.run:
            self.start(k)
        st = 0x1FF000
        if c.read(st, 4) != b"MUG1" or not _rl(c, st + 0x90):
            return
        hs, _, bs, _, nm, fs, _ = struct.unpack(">7I", c.read(st + 0x60, 0x1C))
        v3 = struct.unpack(">8I", c.read(st + 0xE0, 32))
        cur = c.read(A["MAP_R_EXPORT"] + A["EX_CUR"], 48)
        ctag, = struct.unpack_from(">I", cur, A["ES_TAG"])
        csrc, = struct.unpack_from(">H", cur, A["ES_SRC"])
        cfr, = struct.unpack_from(">I", cur, A["ES_FRAME"])
        commits = _rl(c, A["MAP_R_EXPORT"] + A["EX_COMMITS"])
        aovr, rovr = struct.unpack(">II", c.read(st + 0xFF8, 8))
        vbl, ticks, frames = _rl(c, st + 8), _rl(c, st + 12), _rl(c, st + 4)
        self.flog.append(f"{fr},{vbl},{nm},{hs},{bs},{fs},{ticks},{frames}," + ",".join(str(x) for x in v3)
                         + f",{commits},{ctag},{csrc},{cfr},{aovr},{rovr},{_rl(c, st + 0x7C)}\n")
        stats = A["MAP_R_STATS"]
        cnt = _rl(c, stats + A["RT_LOGCOUNT"])
        rlog, rn, rsize = A["MAP_R_LOG"], A["MAP_RLOG_N"], A["RL_SIZE"]
        if cnt:
            ring = c.read(rlog, rn * rsize)
            for i in range(max(0, cnt - rn), cnt):
                o = (i % rn) * rsize
                rec = {k[3:].lower(): struct.unpack_from(">I", ring, o + A[k])[0] for k in self.RL_LONGS}
                rec.update({k[3:].lower(): struct.unpack_from(">H", ring, o + A[k])[0] for k in self.RL_WORDS})
                self.renders[i] = rec
        rc = _rl(c, st + 0x40)
        if rc != self.rlast:
            rnn, rsz, raddr = _rl(c, st + 0x44), _rl(c, st + 0x4C), _rl(c, st + 0x48)
            for i in range(max(self.rlast, rc - rnn), rc):
                tk, tv, busy, irq = struct.unpack(">IIII", c.read(raddr + (i % rnn) * rsz, 16))
                self.rows.append(f"{tk},{tv},{busy},{irq & 0xFFFFFF},{(irq >> 24) & 0x7F},{irq >> 31},{fr}\n")
            self.rlast = rc
        self.status = c.read(st, 0x1000)

    def flush(self):
        if self.run is None:
            return
        d = self.out / f"run{self.run + 1}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "ticks.csv").write_text("tick,vbl,busy_cck,irq_cck,nirq,perturbed,frame\n" + "".join(self.rows))
        (d / "frames.csv").write_text("frame,vbl,nmeas,hal_sum,body_sum,bgf_sum,ticks,st_frames,rstart,rdone,rblocks,"
                                      "rblt,rfe,rshown,rmode,rmiss,commits,cur_tag,cur_src,cur_frame,aovr,rovr,st_overrun\n"
                                      + "".join(self.flog))
        with open(d / "renders.csv", "w") as f:
            f.write("index," + ",".join(self.m2run.RING_FIELDS) + "\n")
            for i in sorted(self.renders):
                f.write(f"{i}," + ",".join(str(self.renders[i][k]) for k in self.m2run.RING_FIELDS) + "\n")
        st = self.m2run.decode_status(self.status[:0x100], None) if hasattr(self, "status") else {}
        st.update({"raddr": 0x1FF100, "rn": 236, "rsize": 16})
        (d / "status.json").write_text(json.dumps(st, indent=1, default=str) + "\n")
        (d / "meta.json").write_text(json.dumps(self.meta) + "\n")
        self.run = None

    def close(self):
        self.flush()


def cmd_fill(a) -> int:
    """Test disks (docs/bench.md 7): FILLER.DAT takes the free blocks so that `leave` stay free,
    every `step`-th of them (scattered) or the last ones."""
    src = Path(a.adf)
    v = ffs.Volume(src.read_bytes())
    free = sorted(v.free_set())
    keep_n = a.leave
    if a.step > 1:
        keep = set(free[::a.step][:keep_n])
    else:
        keep = set(free[-keep_n:]) if keep_n else set()
    # the header and extension blocks come from the free blocks too: reserve them first
    take = [b for b in free if b not in keep]
    nx = 1 + max(0, (len(take) - 2) // 72)
    data = take[nx:]
    ffs.add_file(v, "FILLER.DAT", bytes((i * 11 + 5) & 255 for i in range(len(data) * 512)), DISK_DATE,
                 data_blocks=data)
    out = Path(a.out)
    out.write_bytes(v.d)
    if src.with_suffix(".json").exists():
        out.with_suffix(".json").write_text(src.with_suffix(".json").read_text())
    chk = v.check()
    print(json.dumps({"out": rel(out), "free": chk["free"], "ok": chk["ok"], "free_blocks": sorted(v.free_set())[:40]}))
    return 0 if chk["ok"] else 1


# ------------------------------------------------------------------------------- AmigaOS
OS_DIR = OUT / "os"


def tool_disk(step: str, args: list[str]) -> Path:
    """A bootable FFS disk with our AmigaDOS tool (src/bench/ostool.s) as its startup."""
    OS_DIR.mkdir(parents=True, exist_ok=True)
    exe = OS_DIR / "mbtool"
    subprocess.run([str(VASM), "-Fhunkexe", "-m68000", "-quiet", "-nosym", "-I", str(ROOT), "-o", str(exe),
                    str(ROOT / "src" / "bench" / "ostool.s")], check=True, cwd=ROOT)
    bb = OS_DIR / "osboot.bin"
    subprocess.run([str(VASM), "-Fbin", "-m68000", "-quiet", "-o", str(bb), str(ROOT / "src" / "bench" / "osboot.s")],
                   check=True, cwd=ROOT)
    import adf
    boot = bytearray(bb.read_bytes().ljust(1024, b"\0"))
    struct.pack_into(">I", boot, 4, 0)
    struct.pack_into(">I", boot, 4, adf.bootblock_checksum(bytes(boot)))
    v = ffs.mkfs("MBTOOL", DISK_DATE, bytes(boot))
    sdir = ffs.mkdir(v, "S", DISK_DATE)
    ffs.add_file(v, "Startup-Sequence", (" ".join(["mbtool", step] + args) + "\n").encode(), DISK_DATE, parent=sdir)
    ffs.add_file(v, "mbtool", exe.read_bytes(), DISK_DATE)
    p = OS_DIR / f"tool_{step}.adf"
    p.write_bytes(v.d)
    return p


def collide_name(target: str) -> str:
    h = ffs.name_hash(target)
    import itertools
    for t in itertools.product("ABCDEFGHIJKLMNOPQRSTUVWXYZ", repeat=3):
        n = "C" + "".join(t) + ".DAT"
        if ffs.name_hash(n) == h:
            return n
    raise BenchError("no colliding name")


def cmd_ostest(a) -> int:
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    disk = out / "bench.adf"
    disk.write_bytes(Path(a.adf).read_bytes())
    args = [collide_name("RESULT01.TXT")] if a.step in ("b", "d") else []
    tool = out / "tool.adf"
    tool.write_bytes(tool_disk(a.step, args).read_bytes())
    cmd = [sys.executable, str(Path(__file__)), "_os", "--tool", str(tool), "--disk", str(disk), "--out", str(out),
           "--max-min", str(a.max_min)]
    subprocess.run(cmd, cwd=ROOT)
    res = json.loads((out / "os_run.json").read_text()) if (out / "os_run.json").exists() else {"error": "no result"}
    v = ffs.Volume(disk.read_bytes())
    chk = v.check()
    res["bench_disk_check"] = {k: chk[k] for k in ("ok", "errors", "used", "free", "bm_valid", "bitmap_equals_rebuilt")}
    res["bench_disk_files"] = [{k: f[k] for k in ("path", "block", "size", "protect") if k in f} for f in chk["files"]]
    tv = ffs.Volume(tool.read_bytes())
    res["tool_disk_files"] = [f["path"] for f in tv.entries()]
    for f in tv.entries():
        if f["path"].upper().endswith(".TXT"):
            (out / f"copied_{f['path']}").write_bytes(tv.read(f["path"]))
    if a.step == "v":
        # the bitmap AmigaOS rebuilt against the one on the disk before (ours), block by block
        src = ffs.Volume(Path(a.adf).read_bytes())
        before, after = src.free_set(), v.free_set()
        used_src, _ = src.structure()
        res["validated_free_blocks"] = len(after)
        res["validated_bitmap_equals_ours"] = before == after
        res["validated_bitmap_equals_structure"] = after == set(range(2, ffs.NBLK)) - set(used_src)
        res["validated_diff_blocks"] = sorted(before ^ after)[:40]
        prog = [e for e in src.entries() if e["path"] == "MUGBENCH.BIN"]
        if prog:
            res["payload_blocks_still_allocated"] = not (set(prog[0]["data"] + prog[0]["ext"] + [prog[0]["block"]]) & after)
    (out / "ostest.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps({k: res.get(k) for k in ("state", "frames", "log_tail", "bench_disk_check",
                                              "validated_bitmap_equals_ours", "payload_blocks_still_allocated")},
                     indent=1))
    return 0 if res.get("state") == "DONE" and chk["ok"] else 1


def cmd__os(a) -> int:
    from emu import Emu, _quiet_fds, _finish
    out = Path(a.out)
    out_fd = _quiet_fds(out / "emu.log")
    res = {}
    t0 = time.time()
    try:
        emu = Emu("a1200", [Path(a.tool), Path(a.disk)], {"puae_floppy_write_protection": "disabled",
                                                          "puae_floppy_multidrive": "enabled"})
        limit = int(a.max_min * 60 * 50)
        state, text = None, ""
        while emu.frames_run < limit:
            emu.run(50)
            ram = emu.chip_ram()
            i = ram.find(b"MBTL")
            while i >= 0:
                st = ram[i + 4:i + 8]
                if st in (b"RUN ", b"DONE", b"FAIL"):
                    n = struct.unpack(">I", ram[i + 12:i + 16])[0]
                    text = ram[i + 24:i + 24 + min(n, 16000)].decode("latin-1")
                    state = st.decode().strip()
                    break
                i = ram.find(b"MBTL", i + 4)
            if state in ("DONE", "FAIL"):
                break
        emu.run(50 * 8)                                 # AmigaOS writes its buffers back
        emu.save_png(out / "screen.png")
        res = {"state": state, "frames": emu.frames_run, "log": text, "log_tail": text.strip().split("\n")[-3:]}
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        res["error"] = repr(e)
    res["wall_s"] = round(time.time() - t0, 1)
    (out / "os_run.json").write_text(json.dumps(res, indent=1) + "\n")
    (out / "tool_log.txt").write_text(res.get("log", ""))
    _finish(out_fd, {"state": res.get("state")}, 0)
    return 0


# ------------------------------------------------------------------------------- main
def main(argv=None) -> int:
    _av = sys.argv[1:] if argv is None else list(argv)
    if _av[:1] == ["dump"]:                    # the dumps of a --dump disk (benchdump.py)
        import benchdump
        return benchdump.main(_av[1:])
    if _av[:1] == ["diag"]:                    # the diagnostic records of a --diag disk (benchdiag.py)
        import benchdiag
        return benchdiag.main(_av[1:])
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("build")
    p.add_argument("--roms")
    p.add_argument("--out", help="default build/bench/mugbench.adf (--profile fast: build/bench/mugbench_fast.adf; "
                   "mugbench_fast_cN[m].adf with a --fast-cache or --fast-mmu other than the fast default)")
    p.add_argument("--profile", default="chip", choices=("chip", "fast"),
                   help="fast: m2.py --profile fast, and the bootblock's AllocMem of the fast block")
    p.add_argument("--runs", default=DEFAULT_RUNS)
    p.add_argument("--nowrite", action="store_true")
    p.add_argument("--nosample", action="store_true", help="tests: no on-target sampling (harness only)")
    p.add_argument("--diag", action="store_true", help="diagnostic records (bench.s BN_DIAG, bench.py diag; fast + MMU)")
    p.add_argument("--force", help="debug: forced render schedule, a table .s from build/perf/i4s3/z/force_table.py (needs --diag)")
    p.add_argument("--build-id", type=int, help="tests: this build id instead of the sources' hash")
    p.add_argument("--store", default="m2", help="m2.py --store: a content set or a store directory (measuring builds: a smaller "
                   "set leaves S3's tail to --define SPR_DATA=); default m2, the disk as before; it does not change the build id")
    p.add_argument("--define", action="append", default=[], help="assembler symbol NAME=VALUE for the build (m2.py --define), "
                   "e.g. M3_DEBUGPAL=0: the game's colours (deferred item 96); it changes the default build id")
    p.add_argument("--dump", action="store_true", help="debug: BBUSY counters and state dumps (bench.s BN_DUMP; fast + MMU)")
    p.add_argument("--dump-at", help="debug, with --dump: RUN:TAG,... dumps at these tags")
    p.add_argument("--dump-auto", help="debug, with --dump: RUN:TAG of the automatic pair (default 1:2180), off: none")
    p.add_argument("--dump-press", help="TEST, with --dump: RUN:TAG,... emulated presses of the mouse button (K4)")
    p.add_argument("--dump-wtest", help="TEST, with --dump: no render start in run 4 from this tag on (the K4 watchdog)")
    p.add_argument("--fast-cache", type=int, default=None, choices=(0, 1, 2),
                   help="--profile fast: m2.py --fast-cache (0 none; 1 code cached from the fast block on a 040/060; "
                   "2 also data, copyback: the fast profile's default)")
    p.add_argument("--fast-mmu", type=int, default=None, choices=(0, 1),
                   help="--profile fast: m2.py --fast-mmu (1, the fast profile's default: the image through the 040/060 MMU "
                   "from a copy in fast RAM; 0 off)")
    p.add_argument("--gate", type=int, default=0, choices=(0, 1),
                   help="--profile fast: M6-2's boot gate (m2.py --gate; boot.s GATE); 0, the default: as before")
    p = sub.add_parser("emu")
    p.add_argument("--adf", default=str(OUT / "mugbench.adf"))
    p.add_argument("--out", required=True)
    p.add_argument("--model", default="a1200")
    p.add_argument("--log", action="store_true")
    p.add_argument("--wp", action="store_true")
    p.add_argument("--max-min", type=float, default=30.0)
    p = sub.add_parser("_emu")
    for k in ("--adf", "--man", "--out", "--model"):
        p.add_argument(k)
    p.add_argument("--max-min", type=float)
    p.add_argument("--log", action="store_true")
    p.add_argument("--wp", action="store_true")
    p.add_argument("--dump", action="store_true")
    p = sub.add_parser("parse")
    p.add_argument("file")
    p.add_argument("--json")
    p = sub.add_parser("compare")
    p.add_argument("real")
    p.add_argument("--emu")
    p.add_argument("--json")
    p = sub.add_parser("fill")
    p.add_argument("--adf", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--leave", type=int, required=True, help="free blocks to leave")
    p.add_argument("--step", type=int, default=1, help="leave every STEP-th free block (scattered)")
    p = sub.add_parser("ostest")
    p.add_argument("step", choices=("b", "d", "v"))
    p.add_argument("--adf", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--max-min", type=float, default=6.0)
    p = sub.add_parser("_os")
    for k in ("--tool", "--disk", "--out"):
        p.add_argument(k)
    p.add_argument("--max-min", type=float)
    a = ap.parse_args(argv)
    try:
        return {"build": cmd_build, "emu": cmd_emu, "_emu": cmd__emu, "parse": cmd_parse, "compare": cmd_compare,
                "ostest": cmd_ostest, "_os": cmd__os, "fill": cmd_fill}[a.cmd](a)
    except (BenchError, ffs.FFSError) as e:
        print(f"bench.py: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
