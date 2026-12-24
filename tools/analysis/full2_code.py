#!/usr/bin/env python3
"""Code coverage and patch-site check of the full2 recording (docs/analysis/full2-coverage.md).

Inputs:
  build/full2/newcode*/     tools/mame/lua/full2_newcode.lua on rec/inp/full2.inp: newfetch.tsv
                            (opcode fetches inside the code Phase 0 never executed) plus code_cov.lua's
                            taps.tsv, romdata.tsv (data region) and events.tsv (sound-latch writes
                            with the instruction address); build/full2/cov_w*/ (full code_cov.lua
                            windows) are read too if present
  build/code/runs/*         the Phase 0 runs (exact traces and fetch bitmaps, via code_report.py)
  build/code/{listing.asm,functions.tsv,io_sites.tsv,patches_A.tsv}
  build/full2/segments.json for the scene of the first execution
Output: Markdown/text on stdout and build/full2/code_full2.json (addresses and counts only).

Executed instructions come from the opcode-fetch bitmap exactly as in code_report.py
(fetch_to_exec; calibrated there with 0 false positives against a trace). "New" = executed in
full2 and in no Phase 0 run. full2_newcode.lua taps only code no Phase 0 run executed, so the
"full2" sets below contain new code only; the "union" keys combine both datasets.

--ranges writes build/full2/unexec_ranges.txt for full2_newcode.lua: the parts of the code
region [$000100, CODE_END) outside every instruction a Phase 0 run executed (exact ranges:
tapping any executed code, e.g. the main-loop wait, would slow MAME down).
"""
from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import code_report as cr  # noqa: E402

ROOT = cr.ROOT
OUT = ROOT / "build" / "full2"
B = cr.B
GAP = 2   # merge unexecuted ranges only across gaps of less than GAP bytes (never across hot code)


def load_full2():
    fetched, taps, romdata, events, frames = set(), [], {}, [], {}
    for d in sorted(list(OUT.glob("cov_w*")) + list(OUT.glob("newcode*")) + list(OUT.glob("romdata_*"))):
        if not (d / "summary.txt").exists():
            print("incomplete", d, file=sys.stderr)
            continue
        summ = dict(l.split("\t", 1) for l in (d / "summary.txt").read_text().splitlines() if "\t" in l)
        frames[d.name] = int(summ["frames"])
        for fn in ("fetch.tsv", "newfetch.tsv"):
            if (d / fn).exists():
                for line in list(open(d / fn))[1:]:
                    s, e = line.split()
                    fetched.update(range(int(s, 16), int(e, 16), 2))
        for line in (list(open(d / "romdata.tsv"))[1:] if (d / "romdata.tsv").exists() else []):
            a, c, pc = line.split()
            a = int(a, 16)
            if 0x100 <= a < cr.CODE_END:
                fetched.add(a)       # branch-target prefetch filed as data (see code_report.load_runs)
            else:
                romdata[a] = romdata.get(a, 0) + int(c)
        for line in list(open(d / "taps.tsv"))[1:]:
            reg, rw, pc, cnt, lo, hi, mask = line.rstrip("\n").split("\t")
            taps.append((reg, rw, int(pc, 16), int(cnt), int(lo, 16), int(hi, 16)))
        if (d / "events.tsv").exists():
            for line in list(open(d / "events.tsv"))[1:]:
                f, pc, addr, data, mask = line.split()
                events.append((int(f), int(pc, 16), int(data, 16)))
    return fetched, taps, romdata, events, frames


def main() -> int:
    rom = cr.roms.load_regions()["maincpu"]
    insns = cr.load_insns(rom)
    ents = cr.load_functions()
    runs = cr.load_runs()
    p0 = set()
    for r in runs.values():
        if "pcs" in r:
            p0 |= set(r["pcs"])
        if "fetch" in r:
            p0 |= cr.fetch_to_exec(insns, r["fetch"])
    p0 &= set(insns)
    if "--ranges" in sys.argv:
        done = set()
        for a in p0:
            done.update(range(a, a + insns[a].size))
        rng, cur = [], None
        for a in range(0x100, cr.CODE_END):
            if a in done:
                continue
            if cur and a - cur[1] < GAP:
                cur[1] = a + 1
            else:
                cur = [a, a + 1]
                rng.append(cur)
        (OUT / "unexec_ranges.txt").write_text("".join(f"{a:06x} {b + (b & 1):06x}\n" for a, b in rng))
        print(len(rng), "ranges,", sum(b - a for a, b in rng), "bytes")
        return 0
    fetched, taps, romdata, events, frames = load_full2()
    f2 = cr.fetch_to_exec(insns, fetched)
    new = f2 - p0
    res = {"windows_last_frame": frames}
    size = lambda s: sum(insns[a].size for a in s)  # noqa: E731
    res["listing_insns"] = len(insns)
    res["phase0_exec_insns"] = len(p0); res["phase0_exec_bytes"] = size(p0)
    res["full2_exec_insns"] = len(f2); res["full2_exec_bytes"] = size(f2)
    res["new_insns"] = len(new); res["new_bytes"] = size(new)
    res["union_exec_insns"] = len(p0 | f2); res["union_exec_bytes"] = size(p0 | f2)
    res["phase0_only_not_in_full2"] = len(p0 - f2)
    # fetched code words that no listing instruction covers (code the static pass never decoded)
    covered = set()
    for a, i in insns.items():
        covered.update(range(a, a + i.size, 2))
    stray = sorted(w for w in fetched if w < cr.CODE_END and w not in covered)
    res["fetched_words_outside_listing"] = len(stray)
    res["fetched_words_outside_listing_ranges"] = [[cr.hx(a), cr.hx(b)] for a, b in _ranges(stray)][:20]
    # functions
    fsize, fp0, ff2 = collections.Counter(), collections.Counter(), collections.Counter()
    for a, i in insns.items():
        f = cr.func_of(ents, a)
        fsize[f] += i.size
        if a in p0:
            fp0[f] += i.size
        if a in f2:
            ff2[f] += i.size
    never_p0 = {f for f in fsize if fp0[f] == 0}
    now = {f for f in never_p0 if ff2[f] > 0}
    still = never_p0 - now
    res["functions_total"] = len(fsize)
    res["functions_never_in_phase0"] = len(never_p0)
    res["functions_never_in_phase0_bytes"] = sum(fsize[f] for f in never_p0)
    res["functions_first_executed_in_full2"] = sorted([[cr.hx(f), fsize[f], ff2[f]] for f in now], key=lambda x: -x[1])
    res["functions_still_never_executed"] = sorted([[cr.hx(f), fsize[f]] for f in still], key=lambda x: -x[1])
    res["functions_still_never_executed_bytes"] = sum(fsize[f] for f in still)
    newf = collections.Counter(cr.func_of(ents, a) for a in new)
    res["new_insns_by_function_top"] = [[cr.hx(f), n] for f, n in newf.most_common(25)]
    # remaining unexecuted code after both datasets, per 8 KB
    blk = collections.defaultdict(lambda: [0, 0, 0])
    for a, i in insns.items():
        blk[a >> 13][0] += i.size
        if a in p0:
            blk[a >> 13][1] += i.size
        if a in p0 or a in f2:
            blk[a >> 13][2] += i.size
    res["exec_bytes_per_8k_static_p0_union"] = {cr.hx(k << 13): v for k, v in sorted(blk.items())}
    # IO sites
    io_p0 = collections.defaultdict(set)
    for line in (B / "io_sites.tsv").read_text().splitlines():
        if line.startswith("#") or line.startswith("site"):
            continue
        p = line.split("\t")
        if len(p) > 3 and p[3] in ("r", "w"):
            io_p0[p[3]].add(int(p[0], 16))
    io_new = []
    for reg, rw, pc, cnt, lo, hi in taps:
        if reg in ("vram0", "vram1", "scroll", "palette", "regs2", "inputs", "sprram") or reg.startswith("unm_") or reg == "rom":
            if pc not in io_p0[rw]:
                io_new.append({"region": reg, "rw": rw, "site": cr.hx(pc), "function": cr.hx(cr.func_of(ents, pc) or 0),
                               "count": cnt, "lo": cr.hx(lo), "hi": cr.hx(hi)})
    res["io_sites_full2"] = collections.Counter(f"{reg}:{rw}" for reg, rw, *_ in taps)
    res["io_sites_new_vs_phase0"] = io_new
    spr = [t for t in taps if t[0] == "sprram" and t[1] == "w"]
    res["sprram_write_sites_full2"] = len(spr)
    res["sprram_entries_max"] = (max(t[5] for t in spr) - 0x200000) // 16 if spr else None
    # A1 sprite-RAM base constants / A3 sound sites from patches_A.tsv
    pa = [ln.split("\t") for ln in (B / "patches_A.tsv").read_text().splitlines()[1:]]
    res["A1_sites_executed_full2"] = {r[1]: (int(r[1], 16) in f2) for r in pa if r[0].startswith("sprram")}
    res["A1_sites_executed_union"] = {r[1]: (int(r[1], 16) in f2 or int(r[1], 16) in p0) for r in pa
                                      if r[0].startswith("sprram")}
    a3 = {int(r[1], 16): r[6] == "1" for r in pa if r[0].startswith("A3")}
    direct = {int(r[1], 16) for r in pa if r[0].startswith("sound latch write")}
    res["A3_sites_executed_full2"] = sum(1 for s in a3 if s in f2)
    res["A3_sites_executed_union"] = sum(1 for s, e in a3.items() if e or s in f2)
    res["A3_sites_never_executed"] = [cr.hx(s) for s, e in sorted(a3.items()) if not e and s not in f2]
    res["direct_latch_sites_executed_full2"] = {cr.hx(s): s in f2 for s in sorted(direct)}
    res["direct_latch_sites_executed_union"] = {cr.hx(s): s in f2 or s in p0 for s in sorted(direct)}
    wr = collections.Counter(pc for f, pc, d in events)
    sites = sorted(a3)
    unexpl = []
    for pc in sorted(wr):
        if pc in direct:
            continue
        cand = [x for x in sites if 0 < pc - x <= 0x10]
        if not cand:
            unexpl.append(cr.hx(pc))
    res["latch_writer_insns_full2"] = len(wr)
    res["latch_writers_not_covered_by_A3_or_direct"] = unexpl
    # ROM data read in full2 that no Phase 0 run read
    rd0 = set()
    for r in runs.values():
        rd0 |= set(r.get("romdata", {}))
    newdata = sorted(a for a in romdata if a >= cr.CODE_END and a not in rd0)
    res["romdata_words_full2"] = len([a for a in romdata if a >= cr.CODE_END])
    res["romdata_words_new"] = len(newdata)
    per64k = collections.Counter((a >> 16) << 16 for a in newdata)
    res["romdata_new_bytes_per_64k"] = {cr.hx(k): 2 * v for k, v in sorted(per64k.items())}
    for name, lo, hi in (("D2 $050000-$0576FF", 0x50000, 0x576FF), ("L tail $066100-$079FFF", 0x66100, 0x79FFF),
                         ("$022200-$02FFFF", 0x22200, 0x2FFFF), ("$038000-$03FFFF", 0x38000, 0x3FFFF),
                         ("$042000-$046FFF", 0x42000, 0x46FFF)):
        n0 = sum(1 for a in rd0 if lo <= a <= hi)
        n2 = sum(1 for a in romdata if lo <= a <= hi)
        res.setdefault("unexplored_data_regions", {})[name] = {"words_read_phase0": n0, "words_read_full2": n2}
    # data blocks after both datasets: bytes read, and unread stretches of 4 KB or more
    union = rd0 | {a for a in romdata if a >= cr.CODE_END}
    for name, lo, hi in (("D $022200-$04AAFF", 0x22200, 0x4AAFF), ("D2 $050000-$0576FF", 0x50000, 0x576FF),
                         ("L $066100-$079FFF", 0x66100, 0x79FFF)):
        rd = sorted(a for a in union if lo <= a <= hi)
        gaps, prev = [], lo - 2
        for a in rd + [hi + 1]:
            if a - prev - 2 >= 0x1000:
                gaps.append([cr.hx(prev + 2), cr.hx(a - 1), a - prev - 2])
            prev = a
        res.setdefault("data_blocks_union", {})[name] = {
            "bytes": hi + 1 - lo, "bytes_read_phase0": 2 * sum(1 for a in rd0 if lo <= a <= hi),
            "bytes_read_union": 2 * len(rd), "unread_runs_ge_4k": gaps,
            "unread_runs_ge_4k_bytes": sum(g[2] for g in gaps)}
    (OUT / "code_full2.json").write_text(json.dumps(res, indent=1, default=lambda o: dict(o)))
    for k, v in res.items():
        if k in ("exec_bytes_per_8k_static_p0_union",):
            continue
        s = json.dumps(v, default=lambda o: dict(o))
        print(f"{k}: {s[:1500]}")
    return 0


def _ranges(ws):
    out = []
    for w in ws:
        if out and w == out[-1][1] + 2:
            out[-1][1] = w
        else:
            out.append([w, w])
    return out


if __name__ == "__main__":
    raise SystemExit(main())
