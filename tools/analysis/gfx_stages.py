#!/usr/bin/env python3
"""Per-stage graphics working sets from gfx_usage.lua runs + gfx_stagelog.lua logs.

Usage:
  tools/.venv/bin/python tools/analysis/gfx_stages.py [--runs full1 bot2_s5_long ...]

Inputs (build/gfx/):
  usage/<run>/windows.jsonl, pairs.json   tools/mame/lua/gfx_usage.lua (60-frame windows)
  stagelog/<run>/stagelog.csv             tools/mame/lua/gfx_stagelog.lua (frame, $1C0175, $1C0173, $1C0199)
Outputs (build/gfx/, never tracked):
  stages.json                       every per-stage number quoted in docs/analysis/gfx-assets.md
  used_gfx_<run>_<label>.json       shared "used tiles" format per stage (+ bg_l0 / bg_l1 / xflip lists)

Labels: frames before the first change of $1C0175 away from 0 are 'boot_attract'; after that
the label comes from $1C0173 (0-based stage index read from work RAM): 0 stage1 (street),
1 stage2 (factory), 2 stage3a (ninja/elevator), 3 stage3b (hotel).  A 60-frame window goes to the
label of its middle frame, so a stage's set includes the transition wipe into it (1-s
granularity).  Sprite tiles that are fully transparent are dropped.

Per stage:
  sprites / bg_l0 / bg_l1 / bgtiles   distinct tile numbers drawn on screen
  *_unique                            after merging exact duplicates (by pixel content)
  xflip_sprites                       sprite tiles drawn X-flipped anywhere in the run (pairs.json
                                      is per run, so this is an upper bound per stage)
  xflip_bg                            bg tiles drawn with X flip (same caveat)
  palettes                            distinct palette indices 0..47
  sliding_max_{1,10,30}s              max distinct tiles over any 1/10/30-s span inside the stage
  bytes_*                             memory for the planar copies (see budget section of the doc)
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gfx_common as gc  # noqa: E402
from gfx_common import gfx  # noqa: E402

# $1C0173 index -> label.  Index 2 (elevator with ninjas) and 3 (hotel) are both called "stage 3"
# by the project (video agent: stage3_ninja / stage3_hotel), although the RAM index counts them apart.
STAGE_LABELS = {0: "stage1", 1: "stage2", 2: "stage3a", 3: "stage3b"}
STAGE_NAMES = {"stage1": "street (incl. boss, 'STAGE CLEARED', POWER bonus, map)",
               "stage2": "factory", "stage3a": "ninja / elevator ($1C0173 = 2)", "stage3b": "hotel ($1C0173 = 3)"}


def read_stagelog(p: Path) -> list[tuple[int, int, int, int]]:
    with open(p) as fh:
        return [tuple(int(x) for x in r) for r in list(csv.reader(fh))[1:]]


def label_fn(log):
    first_game = next((f for f, g, s, i in log if g != 0), None)

    def lab(frame: int) -> str:
        if first_game is None or frame < first_game:
            return "boot_attract"
        st = 0
        for f, g, s, i in log:
            if f <= frame:
                st = s
        return STAGE_LABELS.get(st, f"stageidx{st}")
    return lab


def uniq(tiles: np.ndarray, idx) -> int:
    idx = sorted(idx)
    return len(set(gfx.tile_keys(tiles[idx]))) if idx else 0


def sliding(windows, secs: int, blank: set) -> dict:
    best = {"sprites": 0, "bgtiles": 0}
    for s in range(0, max(1, len(windows) - secs + 1)):
        spr, bg = set(), set()
        for w in windows[s: s + secs]:
            spr.update(w["spr"]); bg.update(w["l0"]); bg.update(w["l1"])
        best["sprites"] = max(best["sprites"], len(spr - blank))
        best["bgtiles"] = max(best["bgtiles"], len(bg))
    return best


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", nargs="*", default=None,
                    help="usage runs that also have a stage log (default: all such runs)")
    a = ap.parse_args()
    tiles = gfx.load_tiles()
    S, B = tiles["sprites"], tiles["bgtiles"]
    blank = set(np.nonzero(gc.blank_mask(S))[0].tolist())
    names = a.runs or sorted(d.name for d in (gc.BUILD / "stagelog").iterdir()
                             if (d / "stagelog.csv").exists() and (gc.USAGE / d.name / "pairs.json").exists())

    def metrics(spr, l0, l1, pals, xs, xb, wlists, f0=None, f1=None, secs=None):
        bg = l0 | l1
        r = {"f0": f0, "f1": f1, "secs": secs,
             "sprites": len(spr), "sprites_unique": uniq(S, spr),
             "bg_l0": len(l0), "bg_l1": len(l1), "bg_both_layers": len(l0 & l1),
             "bgtiles": len(bg), "bgtiles_unique": uniq(B, bg),
             "xflip_sprites": len(spr & xs), "xflip_bg": len(bg & xb),
             "palettes": len(pals), "palettes_spr": len([p for p in pals if p < 16]),
             "palettes_l0": len([p for p in pals if 16 <= p < 32]), "palettes_l1": len([p for p in pals if p >= 32]),
             "max_visible_sprite_entries": max(w["maxspr"] for ws in wlists for w in ws)}
        for T in (1, 10, 30):   # max over runs of the per-run sliding maximum
            sl = [sliding(ws, T, blank) for ws in wlists]
            r[f"sliding_max_{T}s"] = {k: max(x[k] for x in sl) for k in ("sprites", "bgtiles")}
        # memory (bytes) of the decoded planar copies
        r["bytes_planar_4bpp"] = 128 * (r["sprites_unique"] + r["bgtiles_unique"])
        r["bytes_bob_masked"] = 160 * r["sprites_unique"] + 128 * r["bgtiles_unique"]
        r["bytes_bob_masked_xflip_copies"] = r["bytes_bob_masked"] + 160 * r["xflip_sprites"] + 128 * r["xflip_bg"]
        return r

    def show(name, label, r):
        print(f"{name:12s} {label:13s} {r['secs'] or 0:6.1f}s  spr {r['sprites']:5d} "
              f"(uniq {r['sprites_unique']:5d}, xflip {r['xflip_sprites']:4d})  bg {r['bgtiles']:4d} "
              f"(l0 {r['bg_l0']}, l1 {r['bg_l1']}, uniq {r['bgtiles_unique']})  pals {r['palettes']}  "
              f"10s {r['sliding_max_10s']}  mem {r['bytes_bob_masked_xflip_copies'] // 1024} KB")

    res = {"runs": {}, "union": {}}
    acc: dict[str, dict] = {}
    for name in names:
        run = gc.UsageRun(gc.USAGE / name)
        log = read_stagelog(gc.BUILD / "stagelog" / name / "stagelog.csv")
        lab = label_fn(log)
        masks = run.pairs or {"spr": {}, "l0": {}, "l1": {}}
        xs = {int(k) for k, v in masks["spr"].items() if v >> 17 & 1}
        xb = {int(k) for d in (masks["l0"], masks["l1"]) for k, v in d.items() if v >> 17 & 1 or v >> 19 & 1}
        groups: dict[str, list] = {}
        for w in run.windows:
            groups.setdefault(lab((w["f0"] + w["f1"]) // 2), []).append(w)
        out = {}
        for label, ws in groups.items():
            spr, l0, l1, pals = set(), set(), set(), set()
            for w in ws:
                spr.update(w["spr"]); l0.update(w["l0"]); l1.update(w["l1"])
                pals.update(w["sprp"]); pals.update(16 + p for p in w["l0p"]); pals.update(32 + p for p in w["l1p"])
            spr -= blank
            r = metrics(spr, l0, l1, pals, xs, xb, [ws], ws[0]["f0"], ws[-1]["f1"],
                        round((ws[-1]["f1"] - ws[0]["f0"] + 1) / 60, 1))
            r["name"] = STAGE_NAMES.get(label, label)
            out[label] = r
            u = acc.setdefault(label, {"spr": set(), "l0": set(), "l1": set(), "pals": set(), "xs": set(),
                                       "xb": set(), "w": [], "secs": 0.0, "runs": []})
            u["spr"] |= spr; u["l0"] |= l0; u["l1"] |= l1; u["pals"] |= pals
            u["xs"] |= xs; u["xb"] |= xb; u["w"].append(ws); u["secs"] += r["secs"]; u["runs"].append(name)
            if name == "full1":
                gc.write_used_json(gc.BUILD / f"used_gfx_{name}_{label}.json",
                                   {"sprites": spr, "bgtiles": l0 | l1, "palettes": pals},
                                   {"bg_l0": sorted(l0), "bg_l1": sorted(l1), "source": f"{name}:{label}",
                                    "xflip_sprites": sorted(spr & xs), "xflip_bg": sorted((l0 | l1) & xb)})
            show(name, label, r)
        res["runs"][name] = {"stagelog": log, "stages": out}
    for label, u in acc.items():
        r = metrics(u["spr"], u["l0"], u["l1"], u["pals"], u["xs"], u["xb"], u["w"], secs=round(u["secs"], 1))
        r["runs"] = u["runs"]
        r["name"] = STAGE_NAMES.get(label, label)
        res["union"][label] = r
        bg = u["l0"] | u["l1"]
        gc.write_used_json(gc.BUILD / f"used_gfx_union_{label}.json",
                           {"sprites": u["spr"], "bgtiles": bg, "palettes": u["pals"]},
                           {"bg_l0": sorted(u["l0"]), "bg_l1": sorted(u["l1"]), "source": u["runs"],
                            "xflip_sprites": sorted(u["spr"] & u["xs"]), "xflip_bg": sorted(bg & u["xb"])})
        show("UNION", label, r)
    (gc.BUILD / "stages.json").write_text(json.dumps(res, indent=1))
    print("wrote", gc.BUILD / "stages.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
