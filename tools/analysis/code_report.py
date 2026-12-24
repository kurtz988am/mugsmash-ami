#!/usr/bin/env python3
"""Supplementary numbers for docs/analysis/code-map.md.

Reads the user's ROMs, the outputs of tools/analysis/code_disasm.py
(build/code/listing.asm, refs.tsv, imm_pointers.tsv, pointers.tsv,
functions.tsv) and the MAME runs under build/code/runs/ (pcs.json = exact
executed PCs from debugger traces; fetch.tsv = opcode-fetch coverage from Lua
taps; romdata.tsv = ROM words read as data; taps.tsv; summary.txt), and writes
build/code/report.json (addresses and counts only - but it is a build output
anyway). It also appends the A2 site and the A3 sound-pointer pattern sites to
build/code/patches_A.tsv (written by code_disasm.py; run that first).

Usage: tools/.venv/bin/python tools/analysis/code_report.py
"""
from __future__ import annotations

import bisect
import collections
import json
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(HERE))
import roms  # noqa: E402
from code_m68k import Decoder  # noqa: E402

B = ROOT / "build/code"
RUNS = B / "runs"
CODE_END = 0x1E1FE          # end of the contiguous code region (code_disasm coarse map)
DATA_END = 0x7BD9C          # last non-fill ROM byte + 1
# full1 trace windows -> content (from snapshots / stage timeline)
SCENES = {0x01, 0x10, 0x20, 0x21, 0x22, 0x30, 0x31, 0x40, 0x41, 0x50, 0x51, 0x52, 0x60, 0x61, 0x70, 0x100}
FULL1_WINDOWS = ["cov_full1_w0", "cov_full1_w1", "cov_full1_w2", "cov_full1_w3"]


def hx(v):
    return f"{v:06x}"


def load_insns(rom):
    dec = Decoder(rom)
    pat = re.compile(r"^([XSDJ ]{2}) ([0-9a-f]{6})  (\S+)")
    insns = {}
    for line in open(B / "listing.asm"):
        m = pat.match(line)
        if not m or m.group(3).startswith("dc."):
            continue
        a = int(m.group(2), 16)
        insns[a] = dec.decode(a)
    return insns


A2_SITE = 0x000186          # reset: move #imm,SR (immediate word at +2), code-map.md 5.1
A2_CAT = "A2 interrupt mask immediate"
A3_CAT = "A3 sound pointer load"   # + " -> An"


def extend_patches_a(insns, snd, executed) -> dict:
    """Add the A2 site and the A3 pattern sites (code-map.md 5.1) to build/code/patches_A.tsv.

    code_disasm.py writes the A1 sprite-RAM constants and the direct sound-latch writes; this
    keeps those rows and (re)appends the A2/A3 rows, so running it twice gives the same file.
    Columns stay: category site insn ext_off ext_len exact executed. For A2, ext_off/ext_len
    locate the SR immediate. For A3 the whole 4-byte pointer load at `site` is replaced
    (ext_off 0, ext_len 4) and `exact` is empty.
    """
    path = B / "patches_A.tsv"
    lines = path.read_text().splitlines()
    head, rows = lines[0], [ln for ln in lines[1:] if ln and not ln.startswith(("A2 ", "A3 "))]
    i = insns.get(A2_SITE)
    if i is None or "sr_write" not in i.flags or i.size != 4:
        raise SystemExit(f"A2 site ${A2_SITE:06x} is not a 4-byte move #imm,SR")
    imm = i.ops[0][0].imm
    rows.append(f"{A2_CAT}\t{A2_SITE:06x}\tmove\t2\t2\t{imm:06x}\t{int(A2_SITE in executed)}")
    regs = collections.Counter()
    for a, _ in sorted(snd):
        reg = insns[a].ops[1][0].reg
        regs[f"A{reg}"] += 1
        rows.append(f"{A3_CAT} -> A{reg}\t{a:06x}\tmovea.l\t0\t{insns[a].size}\t\t{int(a in executed)}")
    rows.sort(key=lambda r: int(r.split("\t")[1], 16))
    path.write_text("\n".join([head] + rows) + "\n")
    return {"A2": 1, "A3_pattern_sites": len(snd), "A3_by_register": dict(regs), "rows_total": len(rows)}


def load_functions():
    ents = []
    for line in list(open(B / "functions.tsv"))[1:]:
        p = line.split("\t")
        ents.append(int(p[0], 16))
    ents.sort()
    return ents


def func_of(ents, a):
    i = bisect.bisect_right(ents, a) - 1
    return ents[i] if i >= 0 else None


def load_runs():
    runs = {}
    for d in sorted(RUNS.iterdir()):
        if not d.is_dir():
            continue
        r = {"name": d.name}
        if (d / "pcs.json").exists():
            j = json.loads((d / "pcs.json").read_text())
            r["pcs"] = {pc: ff for pc, ff, h in j["pcs"]}
            r["frames_counts"] = j["frames"]
            r["lines"] = j["lines"]
        if (d / "fetch.tsv").exists():
            fw = set()
            for line in list(open(d / "fetch.tsv"))[1:]:
                s, e = line.split()
                fw.update(range(int(s, 16), int(e, 16), 2))
            # the first words of a branch target are prefetched while CURPC is still
            # the branch, so the Lua filter files them under romdata: add back every
            # "data" read of the code region (real data reads there are negligible)
            if (d / "romdata.tsv").exists():
                for line in list(open(d / "romdata.tsv"))[1:]:
                    a = int(line.split()[0], 16)
                    if 0x100 <= a < CODE_END:
                        fw.add(a)
            r["fetch"] = fw
        if (d / "romdata.tsv").exists():
            rd = {}
            for line in list(open(d / "romdata.tsv"))[1:]:
                a, c, pc = line.split()
                rd[int(a, 16)] = (int(c), int(pc, 16))
            r["romdata"] = rd
        if (d / "taps.tsv").exists():
            t = []
            for line in list(open(d / "taps.tsv"))[1:]:
                reg, rw, pc, cnt, lo, hi, mask = line.rstrip("\n").split("\t")
                t.append((reg, rw, int(pc, 16), int(cnt), int(lo, 16), int(hi, 16)))
            r["taps"] = t
        if (d / "summary.txt").exists():
            r["summary"] = dict(l.split("\t", 1) for l in (d / "summary.txt").read_text().split("\n") if "\t" in l)
        if len(r) > 1:
            runs[d.name] = r
    return runs


def fetch_to_exec(insns, fetched):
    """Opcode-fetch words -> executed instructions.  An instruction counts as
    executed when every word of it was fetched (prefetch past a taken branch
    touches at most the first 1-2 words of the next instruction)."""
    out = set()
    for a, i in insns.items():
        if all((a + k) in fetched for k in range(0, i.size, 2)):
            out.add(a)
    return out


def main() -> int:
    rom = roms.load_regions()["maincpu"]
    insns = load_insns(rom)
    ents = load_functions()
    runs = load_runs()
    rep = {}

    # ------------------------------------------------------------ datasets
    ds = {}
    for n, r in runs.items():
        e = {}
        if "pcs" in r:
            e["unique_pcs"] = len(r["pcs"])
            fc = [x for x in r["frames_counts"] if x > 0]
            e["traced_frames"] = len(fc)
        if "summary" in r:
            e["last_frame"] = int(r["summary"].get("frames", "0"))
            e["minsp"] = r["summary"].get("minsp")
        if "fetch" in r:
            e["fetched_words"] = len(r["fetch"])
        if "romdata" in r:
            e["romdata_words"] = len(r["romdata"])
        ds[n] = e
    rep["datasets"] = ds

    # ------------------------------------------------------------ coverage
    allpcs = set(insns)
    code_bytes = sum(i.size for i in insns.values())
    exact = {n: set(r["pcs"]) for n, r in runs.items() if "pcs" in r}
    full1 = set().union(*[exact[n] for n in FULL1_WINDOWS if n in exact]) if any(n in exact for n in FULL1_WINDOWS) else set()
    attract = exact.get("cov_attract", set())
    cov = {"static_insns": len(allpcs), "static_code_bytes": code_bytes}
    outside = set().union(*exact.values()) - allpcs if exact else set()
    cov["exec_pcs_not_in_static"] = [hx(x) for x in sorted(outside)][:20]
    cov["full1_exec_insns"] = len(full1 & allpcs)
    cov["full1_exec_bytes"] = sum(insns[a].size for a in full1 & allpcs)
    # per window: new instructions vs. earlier windows
    seen = set()
    win = []
    for n in FULL1_WINDOWS:
        if n in exact:
            s = exact[n]
            win.append({"run": n, "insns": len(s), "new_vs_previous_windows": len(s - seen)})
            seen |= s
    cov["full1_windows"] = win
    cov["attract_exec_insns"] = len(attract)
    cov["attract_only_not_in_full1"] = len(attract - full1)
    # fetch coverage calibration against the exact trace of the same input
    # calibration: tap_full1_cal9k (Lua opcode-fetch bitmap, frames 0-9000 of the
    # recording) against cov_full1_w0 (exact trace of the same frames)
    if "tap_full1_cal9k" in runs and "cov_full1_w0" in exact:
        fx = fetch_to_exec(insns, runs["tap_full1_cal9k"]["fetch"])
        tr = exact["cov_full1_w0"]
        cov["fetch_calib_w0"] = {"fetch_exec": len(fx), "trace_exec": len(tr),
                                 "fetch_only(false_pos)": len(fx - tr),
                                 "trace_only(false_neg)": len(tr - fx)}
    fetch_sets = {}
    for n, r in runs.items():
        if "fetch" in r:
            fetch_sets[n] = fetch_to_exec(insns, r["fetch"])
    union_exact = set().union(*exact.values()) if exact else set()
    union_all = union_exact | set().union(*fetch_sets.values()) if fetch_sets else union_exact
    for n, fx in fetch_sets.items():
        cov[f"{n}_fetch_exec_insns"] = len(fx)
        cov[f"{n}_new_vs_full1_trace"] = len(fx - full1)
        cov[f"{n}_new_vs_all_traces"] = len(fx - union_exact)
    cov["union_exec_insns"] = len(union_all & allpcs)
    cov["union_exec_bytes"] = sum(insns[a].size for a in union_all & allpcs)
    cov["static_only_insns"] = len(allpcs - union_all)
    cov["static_only_bytes"] = code_bytes - cov["union_exec_bytes"]
    # by origin of the static discovery (listing flags column 2: 'J' = via pointer/jump table)
    # executed fraction per 8 KB block of the code region
    blk = collections.defaultdict(lambda: [0, 0])
    for a, i in insns.items():
        blk[a >> 13][0] += i.size
        if a in union_all:
            blk[a >> 13][1] += i.size
    cov["exec_bytes_per_8k"] = {hx(k << 13): [v[0], v[1]] for k, v in sorted(blk.items())}
    # functions never executed (by entry list) - sizes
    fx_exec = collections.Counter()
    fx_size = collections.Counter()
    for a, i in insns.items():
        f = func_of(ents, a)
        fx_size[f] += i.size
        if a in union_all:
            fx_exec[f] += i.size
    never = [(f, fx_size[f]) for f in fx_size if fx_exec[f] == 0]
    cov["functions_total"] = len(fx_size)
    cov["functions_never_executed"] = len(never)
    cov["functions_never_executed_bytes"] = sum(s for _, s in never)
    cov["largest_never_executed"] = [[hx(f), s] for f, s in sorted(never, key=lambda x: -x[1])[:15]]
    rep["coverage"] = cov

    # ------------------------------------------------------------ ROM data reads
    rd_all = {}
    for n, r in runs.items():
        for a, (c, pc) in r.get("romdata", {}).items():
            if a in rd_all:
                rd_all[a] = (rd_all[a][0] + c, rd_all[a][1])
            else:
                rd_all[a] = (c, pc)
    # remove opcode-prefetch noise: words inside code at/after an executed instruction
    noise = {a for a in rd_all if a < CODE_END and (a in union_all or (a - 2) in union_all or (a - 4) in union_all)}
    data_read = {a: v for a, v in rd_all.items() if a not in noise}
    dr = {"words_read_total": len(rd_all), "prefetch_noise_words": len(noise), "data_words_read": len(data_read)}
    blocks = [("vectors", 0, 0x100), ("code", 0x100, CODE_END), ("data1", CODE_END, 0x4AB00),
              ("data2", 0x50000, 0x57700), ("data3", 0x60000, DATA_END)]
    per_blk = {}
    for name, lo, hi in blocks:
        ws = [a for a in data_read if lo <= a < hi]
        readers = collections.Counter(func_of(ents, data_read[a][1]) for a in ws)
        per_blk[name] = {"range": [hx(lo), hx(hi)], "bytes": hi - lo, "words_read": len(ws),
                         "bytes_read": 2 * len(ws),
                         "top_reader_functions": [[hx(f) if f is not None else "?", c] for f, c in readers.most_common(12)]}
    dr["blocks"] = per_blk
    # 4 KB map of data bytes read
    m4 = collections.Counter(a >> 12 for a in data_read)
    dr["read_bytes_per_4k"] = {hx(k << 12): 2 * v for k, v in sorted(m4.items())}
    # reader instruction kinds
    rk = collections.Counter()
    for a, (c, pc) in data_read.items():
        i = insns.get(pc)
        rk[(i.name + "." + (i.sz or "")) if i else "?"] += 1
    dr["reader_kinds"] = dict(rk.most_common(20))
    rep["rom_data"] = dr

    # ------------------------------------------------------------ dynamic ROM pointer slots
    # A ROM data long is a pointer slot when a .l read of it yields a plausible
    # address (ROM code entry/ROM data/RAM/IO) and the reading instruction is a
    # movea.l / move.l whose destination is an address register or memory.
    def plaus(v):
        if 0x100 <= v < DATA_END and not (v & 1):
            return "rom_code" if v < CODE_END else "rom_data"
        if 0x080000 <= v < 0x204000:
            return "ram_io"
        return None
    slots = {}
    for a, (c, pc) in data_read.items():
        i = insns.get(pc)
        if i is None or i.sz != "l" or i.name not in ("movea", "move"):
            continue
        if a + 4 > len(rom):
            continue
        # only the first word of a long access
        if (a - 2) in data_read and data_read[a - 2][1] == pc and not (a & 2 == 0 and False):
            # a-2 read by same insn: a is the low word of a long starting at a-2
            if (a - 2) in slots or True:
                pass
        v = struct.unpack_from(">I", rom, a)[0]
        dst = i.ops[1][0].mode if len(i.ops) > 1 else "?"
        k = plaus(v)
        if v == 0:
            k = "null"
        if k is None:
            continue
        slots[a] = (k, dst, pc)
    # keep only long-aligned starts (drop a slot whose a-2 is also a slot from the same pc)
    slots = {a: s for a, s in slots.items() if not ((a - 2) in slots and slots[a - 2][2] == s[2])}
    sk = collections.Counter((s[0], "An" if s[1] == "an" else "mem/Dn") for s in slots.values())
    rep["rom_pointer_slots_dynamic"] = {
        "total": len(slots),
        "by_target_and_dest": {f"{k[0]}->{k[1]}": v for k, v in sk.items()},
        "by_block": dict(collections.Counter(next(n for n, lo, hi in blocks if lo <= a < hi) for a in slots)),
        "by_4k": {hx(k << 12): v for k, v in sorted(collections.Counter(a >> 12 for a in slots).items())},
        "reader_insns": len({s[2] for s in slots.values()}),
        "reader_functions": [[hx(f), c] for f, c in collections.Counter(func_of(ents, s[2]) for s in slots.values()).most_common(15)],
    }
    # group the dynamic slots into tables (stride 4) and extend each table over
    # neighbouring longs that hold plausible pointers of the same kind (entries
    # not reached by the recording, e.g. later stages)
    def kind_of(v):
        if v == 0:
            return "null"
        if v in insns:
            return "rom_code"
        k = plaus(v)
        return k if k in ("rom_data", "ram_io") and v >= 0x10000 else None
    sl = sorted(slots)
    tables = []
    for a in sl:
        if tables and a - tables[-1][-1] in (4,):
            tables[-1].append(a)
        else:
            tables.append([a])
    ext_total = 0
    ext_rows = []
    covered = set()
    for t in tables:
        kinds = {kind_of(struct.unpack_from(">I", rom, a)[0]) for a in t} - {"null", None}
        lo, hi = t[0], t[-1]
        while lo - 4 >= CODE_END and lo - 4 not in covered and kind_of(struct.unpack_from(">I", rom, lo - 4)[0]) in kinds | {"null"} and kinds:
            lo -= 4
        while hi + 8 <= DATA_END and kind_of(struct.unpack_from(">I", rom, hi + 4)[0]) in kinds | {"null"} and kinds:
            hi += 4
        n = (hi - lo) // 4 + 1
        nn = sum(1 for a in range(lo, hi + 4, 4) if struct.unpack_from(">I", rom, a)[0] != 0)
        covered.update(range(lo, hi + 4, 4))
        ext_rows.append([hx(lo), n, nn, len(t), sorted(k for k in kinds if k)])
        ext_total += nn
    ext_nonnull = {a for a in covered if struct.unpack_from(">I", rom, a)[0] != 0}
    ext_kinds = collections.Counter(kind_of(struct.unpack_from(">I", rom, a)[0]) for a in ext_nonnull)
    rep["rom_pointer_tables_dynamic"] = {"tables": len(tables), "slots_seen": len(sl),
                                         "extended_nonnull_entries": len(ext_nonnull),
                                         "extended_by_kind": dict(ext_kinds),
                                         "extended_not_seen": len(ext_nonnull - set(sl)),
                                         "extended_target_ranges": dict(collections.Counter(
                                             ("code" if v < CODE_END else "tables<22200" if v < 0x22200 else "defs<4ab00" if v < 0x4AB00
                                              else "data2" if v < 0x60000 else "levels" if v < DATA_END else "ram/io")
                                             for v in (struct.unpack_from(">I", rom, a)[0] for a in ext_nonnull))),
                                         "ram_io_values": sorted({hx(struct.unpack_from(">I", rom, a)[0]) for a in ext_nonnull
                                                                  if 0x80000 <= struct.unpack_from(">I", rom, a)[0] < 0x204000}),
                                         "extended_slot_ranges": dict(collections.Counter(
                                             ("tables<22200" if a < 0x22200 else "defs<4ab00" if a < 0x4AB00 else "levels") for a in ext_nonnull)),
                                         "slot_location_x_target_16k": {f"{hx(a_ << 14)}->{hx(v_ << 14)}": c_ for (a_, v_), c_ in sorted(collections.Counter(
                                             (a >> 14, struct.unpack_from(">I", rom, a)[0] >> 14) for a in ext_nonnull
                                             if kind_of(struct.unpack_from(">I", rom, a)[0]) == "rom_data").items())},
                                         "largest": sorted(ext_rows, key=lambda r: -r[1])[:25]}
    # level headers: 16-bit offsets (x2) from $060000 in the initialised data at A5+$1E2 and A5+$202
    img = rom[0x1E6BE + 8:0x1E6BE + 8 + 1000]
    hdrs = set()
    for base in (0x1E2, 0x202):
        for k in range(16):
            off = struct.unpack_from(">H", img, base + 2 * k)[0]
            hdrs.add(0x60000 + 2 * off)
    rep["level_headers"] = {"distinct": len(hdrs), "range": [hx(min(hdrs)), hx(max(hdrs))],
                            "ptr_targets": sorted({hx(struct.unpack_from(">I", rom, h + 4)[0]) for h in hdrs})[:40]}
    # per-slot dump of every known 32-bit ROM pointer held in ROM data (build output,
    # used for the relocation breakdown): extended dynamic tables + level-header pointers
    with open(B / "data_ptr_slots.tsv", "w") as f:
        f.write("slot\tvalue\tkind\tsource\tseen\n")
        for a in sorted(ext_nonnull | {h + 4 for h in hdrs}):
            v = struct.unpack_from(">I", rom, a)[0]
            src = "level_header" if (a - 4) in hdrs else "table"
            f.write(f"{hx(a)}\t{hx(v)}\t{kind_of(v) or ('rom_data' if v < DATA_END else '?')}\t{src}\t{int(a in slots)}\n")

    # static long-aligned candidate scan in the data blocks for comparison
    cand = collections.Counter()
    for lo, hi in [(CODE_END, 0x4AB00), (0x50000, 0x57700), (0x60000, DATA_END)]:
        for a in range(lo + (lo & 2), hi - 3, 2):
            v = struct.unpack_from(">I", rom, a)[0]
            k = plaus(v)
            if k is None:
                continue
            exactcode = k == "rom_code" and v in insns
            cand[k + ("(insn start)" if exactcode else "") + ("|hi=0" if v < 0x10000 else "|hi>0")] += 1
    rep["static_pointer_candidates_in_data"] = dict(cand)

    # ------------------------------------------------------------ IO accesses per region/direction (dynamic union)
    io = collections.defaultdict(set)
    iocnt = collections.Counter()
    for n, r in runs.items():
        for reg, rw, pc, cnt, lo, hi in r.get("taps", []):
            if reg in ("romdata", "workram"):
                continue
            io[(reg, rw)].add(pc)
            iocnt[(reg, rw)] += cnt
    rep["io_sites_dynamic"] = {f"{k[0]}:{k[1]}": {"sites": len(v), "functions": sorted({hx(func_of(ents, p)) for p in v})}
                               for k, v in sorted(io.items())}

    # ------------------------------------------------------------ scene timeline (D6 = scene, D5 = phase)
    def load_watch(name):
        f = RUNS / name / "watch.tsv"
        if not f.exists():
            return {}
        hdr = None
        out = {}
        prev = None
        for line in open(f):
            p = line.rstrip("\n").split("\t")
            if hdr is None:
                hdr = p
                continue
            if len(p) != len(hdr):
                continue
            row = dict(zip(hdr, p))
            try:
                sc, ph = int(row.get("D6", "0"), 16), int(row.get("D5", "0"), 16)
            except ValueError:
                continue
            # D6/D5 are sampled at frame end; they only hold main()'s scene/phase
            # when the CPU is in main() (normally the vblank wait loop)
            if sc in SCENES and ph in (0x10, 0x20, 0x30, 0x40, 0x50, 0x60):
                prev = (sc, ph)
            elif prev is None:
                continue
            out[int(row["frame"])] = prev
        return out
    tl_src = "tap_full1" if (RUNS / "tap_full1" / "watch.tsv").exists() else None
    if tl_src:
        w = load_watch(tl_src)
        segs = []
        for fr in sorted(w):
            sc = w[fr][0]
            if segs and segs[-1][0] == sc:
                segs[-1][2] = fr
            else:
                segs.append([sc, fr, fr])
        rep["full1_scene_timeline"] = [[f"{a:x}", b, c] for a, b, c in segs if c - b >= 30 or True][:80]
        # scene of first execution for every full1 PC (window traces carry their own watch)
        scene_new = collections.Counter()
        for n in FULL1_WINDOWS:
            if n not in exact:
                continue
            wn = load_watch(n)
            for pc, ff in runs[n]["pcs"].items():
                if pc in insns:
                    sc = wn.get(ff, wn.get(ff - 1, (None, None)))[0]
                    scene_new[(n, sc)] += 1
        first = {}
        for n in FULL1_WINDOWS:
            if n not in exact:
                continue
            wn = load_watch(n)
            for pc, ff in runs[n]["pcs"].items():
                if pc in insns and pc not in first:
                    first[pc] = wn.get(ff, wn.get(ff - 1, (None, None)))[0]
        rep["full1_first_exec_by_scene"] = {(f"{k:x}" if k is not None else "?"): v
                                            for k, v in collections.Counter(first.values()).most_common()}

    # ------------------------------------------------------------ work RAM usage / stack
    ru = {}
    for n, r in runs.items():
        f = RUNS / n / "ramuse.tsv"
        if f.exists():
            for line in list(open(f))[1:]:
                a, fl = line.split()
                ru[int(a, 16)] = ru.get(int(a, 16), 0) | int(fl)
    if ru:
        hi_glob = max(a for a in ru if a < 0x1C3000)
        rd_ = [a for a, v in ru.items() if v & 1]
        rep["workram_read"] = {"highest_read": hx(max(rd_)), "highest_read_below_1c3000": hx(max(a for a in rd_ if a < 0x1C3000)),
                               "read_bytes_per_1k": {hx(k << 10): 2 * v for k, v in sorted(collections.Counter(a >> 10 for a in rd_).items())}}
        rep["workram"] = {"words_touched": len(ru), "words_read": sum(1 for v in ru.values() if v & 1),
                          "highest_touched": hx(max(ru)), "highest_below_stack_area": hx(hi_glob),
                          "touched_per_4k": {hx(k << 12): 2 * v for k, v in sorted(collections.Counter(a >> 12 for a in ru).items())},
                          "minsp_per_run": {n: r["summary"].get("minsp") for n, r in runs.items() if "summary" in r}}

    # ------------------------------------------------------------ relocation / patch counts from refs.tsv
    refs = []
    for line in list(open(B / "refs.tsv"))[1:]:
        p = line.rstrip("\n").split("\t")
        refs.append({"site": int(p[0], 16), "insn": p[1], "mode": p[3], "acc": p[4], "region": p[5],
                     "exact": int(p[7], 16) if p[7] else None})
    def ex(site):
        return site in union_all
    pc = collections.Counter()
    pce = collections.Counter()
    for r in refs:
        if r["mode"] not in ("abs.L", "#imm address") or r["exact"] is None:
            continue
        v = r["exact"] & 0xFFFFFF
        rg = r["region"]
        if rg == "rom":
            if r["insn"] == "jsr":
                cat = "jsr abs.L -> code"
            elif v < CODE_END and v < 0x10000 and r["mode"] == "#imm address" and r["insn"].split(".")[0] in ("cmpi", "andi", "addi"):
                cat = "#imm small number (not a pointer)"
            elif v < CODE_END:
                cat = f"{r['mode']} -> code"
            else:
                cat = f"{r['mode']} -> ROM data"
        else:
            cat = f"{r['mode']} -> {rg}"
        pc[cat] += 1
        if ex(r["site"]):
            pce[cat] += 1
    rep["abs_imm_refs"] = {k: [v, pce[k]] for k, v in sorted(pc.items())}
    # sound emission pattern sites: movea.l $16c(a5),An ; move.w src,(An)
    snd = []
    for a, i in insns.items():
        if i.name == "movea" and i.sz == "l" and i.ops[0][0].mode == "d16an" and i.ops[0][0].reg == 5 and i.ops[0][0].disp == 0x16C:
            j = insns.get(a + i.size)
            if j is not None and j.name == "move" and j.sz == "w" and j.ops[1][0].mode == "ind" and j.ops[1][0].reg == i.ops[1][0].reg:
                snd.append((a, j.ops[0][0].mode))
    rep["sound_sites"] = {"pattern_sites": len(snd), "executed": sum(1 for a, _ in snd if a in union_all),
                          "src_modes": dict(collections.Counter(m for _, m in snd))}
    rep["patches_A_added"] = extend_patches_a(insns, snd, union_all)

    (B / "report.json").write_text(json.dumps(rep, indent=1))
    print(json.dumps({k: rep[k] for k in ("datasets",)}, indent=0)[:2000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
