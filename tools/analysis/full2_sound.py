#!/usr/bin/env python3
"""Sound commands of the full2 recording per stage (docs/analysis/full2-coverage.md).

Run first (outputs under build/full2/, never tracked):
  tools/.venv/bin/python tools/analysis/sound_inventory.py build/full2/sound --out build/full2/sound_inv
      (needs build/full2/sound_inv/commands.json = a copy of build/sound/commands.json)
  tools/.venv/bin/python tools/analysis/sound_latch.py build/full2/sound --out build/full2/sound_inv
Then:
  tools/.venv/bin/python tools/analysis/full2_sound.py
Reads build/full2/sound/{latch,oki}.tsv, build/full2/sound_inv/inventory.json,
build/full2/segments.json and the Phase 0 union (build/sound/inventory.json, oki_used.json).
Prints: music timeline with segment names, commands and OKI phrases first seen in full2,
per-segment command counts, and the latch-writer instruction addresses (MAME logs the PC
6 bytes past the start of the store, sound.md 4.3) that Phase 0 never saw.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "build" / "full2"
P0 = ROOT / "build" / "sound"


def read_tsv(p: Path):
    lines = p.read_text().splitlines()
    head = lines[0].split("\t")
    return [dict(zip(head, ln.split("\t"))) for ln in lines[1:] if ln.strip()]


def main() -> int:
    segs = json.loads((OUT / "segments.json").read_text())["segments"]
    starts = np.array([s["f0"] for s in segs])

    def seg_of(f):
        return segs[int(np.searchsorted(starts, f, side="right")) - 1]

    inv = json.loads((OUT / "sound_inv" / "inventory.json").read_text())
    run = inv["runs"]["sound"]
    p0 = json.loads((P0 / "inventory.json").read_text())
    p0cmds = {int(c, 16) for c in p0["union_commands"]}
    p0oki = set(json.loads((P0 / "oki_used.json").read_text()))
    print("music timeline (frame, command, segment):")
    for f, c in run["music_timeline"]:
        s = seg_of(f)
        print(f"  {f:7d} ${int(c, 16):02X}  {s['label']} (d6 ${s['d6']:02X}, phases {s['d5s']})")
    cmds = {int(c, 16) for c in run["command_counts"]}
    print("\ncommands in full2:", len(cmds), "new vs Phase 0:", [f"${c:02X} ({inv['union_commands'][f'{c:02x}']['what']})"
                                                          for c in sorted(cmds - p0cmds)])
    print("Phase 0 commands not in full2:", [f"${c:02X}" for c in sorted(p0cmds - cmds)])
    ok = {int(k) for k in run["oki_phrases_started"]}
    print("OKI phrases started:", len(ok), "new vs Phase 0:", sorted(ok - p0oki), "Phase 0 not here:", sorted(p0oki - ok))
    print("OKI concurrency:", json.dumps(run["oki_concurrency"]))
    # per segment
    lat = read_tsv(OUT / "sound" / "latch.tsv")
    per = defaultdict(Counter)
    pcs = Counter()
    pcs_by_cmd = defaultdict(set)
    for r in lat:
        if r["offset"] != "140002":
            continue
        f, c = int(r["frame"]), int(r["data"], 16) & 0xFF
        s = seg_of(f)
        per[(s["f0"], s["label"])][c] += 1
        pc = int(r["pc"], 16) - 6
        pcs[pc] += 1
        pcs_by_cmd[pc].add(c)
    print("\nper segment: writes, distinct commands, SFX writes per minute")
    for (f0, lab), cnt in sorted(per.items()):
        s = seg_of(f0)
        mins = max(1e-9, s["secs"] / 60)
        sfx = sum(n for c, n in cnt.items() if c >= 0x20)
        print(f"  {f0:7d} {lab:24s} {sum(cnt.values()):6d} {len(cnt):3d} {sfx / mins:7.1f}")
    # writer sites vs Phase 0 (latch_delivery.json lists the Phase 0 writer PCs, runtime PC)
    p0pcs = set()
    ld = P0 / "latch_delivery.json"
    if ld.exists():
        d = json.loads(ld.read_text())
        for name, rn in d.items():
            if name.startswith("_") or not isinstance(rn, dict):
                continue
            for pc in rn.get("writer_pcs", {}):
                p0pcs.add(int(pc, 16) - 6)
    print(f"\nlatch writer sites in full2: {len(pcs)}; Phase 0 writer sites known: {len(p0pcs)}")
    new = sorted(set(pcs) - p0pcs) if p0pcs else sorted(pcs)
    print("writer sites not seen in Phase 0:", [f"${p:06X}:{'/'.join(f'${c:02X}' for c in sorted(pcs_by_cmd[p]))}"
                                               for p in new])
    # map every writer to a patch-list site (build/code/patches_A.tsv): an A3 pattern site is the
    # pointer load "movea.l $16C(a5),An" shortly before the store; direct sites are the store itself
    a3, direct = {}, set()
    for ln in (ROOT / "build/code/patches_A.tsv").read_text().splitlines()[1:]:
        f = ln.split("\t")
        if f[0].startswith("A3"):
            a3[int(f[1], 16)] = f[6] == "1"
        elif f[0].startswith("sound latch write"):
            direct.add(int(f[1], 16))
    sites = sorted(a3)
    unexplained, newly_exec = [], set()
    for p in sorted(pcs):
        if p in direct:
            continue
        cand = [x for x in sites if 0 < p - x <= 0x10]
        if not cand:
            unexplained.append(p)
        elif not a3[cand[-1]]:
            newly_exec.add(cand[-1])
    print(f"A3 pattern sites executed in Phase 0: {sum(a3.values())} of {len(a3)}; executed now for the first time: "
          f"{len(newly_exec)} {[f'${x:06X}' for x in sorted(newly_exec)]}")
    print("latch writers not explained by an A3 or direct site:", [f"${x:06X}" for x in unexplained])
    # delivery per writer site (rule of sound_latch.py: a write is received if the Z80 reads the
    # latch before the next write); sites always / sometimes overwritten (sound.md 4.3, 8.5)
    import bisect
    zl = [float(r["time"]) for r in read_tsv(OUT / "sound" / "zlatch.tsv")]
    w = [(float(r["time"]), int(r["pc"], 16) - 6) for r in lat if r["offset"] == "140002"]
    tot, lostc = Counter(), Counter()
    for i, (t, pc) in enumerate(w):
        tn = w[i + 1][0] if i + 1 < len(w) else 1e18
        j = bisect.bisect_right(zl, t)
        tot[pc] += 1
        if not (j < len(zl) and zl[j] < tn):
            lostc[pc] += 1
    always = sorted(p for p in tot if lostc[p] == tot[p])
    some = sorted(p for p in tot if 0 < lostc[p] < tot[p])
    print("writer sites always overwritten:", [f"${p:06X}" for p in always])
    print("writer sites sometimes overwritten:", [f"${p:06X} ({lostc[p]}/{tot[p]})" for p in some])
    perf = Counter(int(r["frame"]) for r in lat if r["offset"] == "140002")
    print("max latch writes in one frame:", max(perf.values()), "frames with >= 8:", sum(1 for v in perf.values() if v >= 8))
    (OUT / "sound_full2.json").write_text(json.dumps({
        "always_lost_sites": [f"{p:06x}" for p in always], "sometimes_lost_sites": [f"{p:06x}" for p in some],
        "a3_sites_first_executed": [f"{x:06x}" for x in sorted(newly_exec)],
        "writers_unexplained": [f"{x:06x}" for x in unexplained],
        "music_timeline": [[f, c, seg_of(f)["label"]] for f, c in run["music_timeline"]],
        "commands_new": sorted(cmds - p0cmds), "oki_new": sorted(ok - p0oki), "oki_used": sorted(ok),
        "writer_sites": {f"{p:06x}": n for p, n in sorted(pcs.items())},
        "writer_sites_new_vs_phase0": [f"{p:06x}" for p in new]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
