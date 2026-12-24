#!/usr/bin/env python3
"""Per-stage graphics working sets and A1200 chip-RAM budget for the full2 recording.

Inputs:
  build/full2/gfxusage/{windows.jsonl,pairs.json}  tools/mame/lua/gfx_usage.lua on rec/inp/full2.inp
  build/full2/segments.json                        tools/analysis/full2_timeline.py
  build/gfx/used_gfx_all.json, build/video/used_all.json   Phase 0 "seen" sets (stages 1-3, attract)
Outputs (build/full2/, never tracked):
  gfx_stages.json, used_gfx_<group>.json, and Markdown tables on stdout.

Method as tools/analysis/gfx_stages.py: a 60-frame window goes to the segment of its middle
frame; fully transparent sprite tiles are dropped; "unique" merges exact pixel duplicates;
sliding max = most distinct tiles in any 1/10/30-s span. Groups:
  * area: one d6 scene code (bonus scenes separate);
  * stage: all d6 codes with the same high nibble, plus the bonus scene that follows (the game's
    own numbering: a map screen and a bonus scene come after each nibble change);
  * p0: Phase 0's labels for d6 $10/$20/$21/$22 (stage1, stage2, stage3a, stage3b).
A1200 budget (gfx-assets.md 7.1, verifier model): per-tile ZX0 store of the group's unique
tiles (measured here, one block per 128-byte chunky tile) + sprite cache N x 160 B + 80 KB
tilemap-tile cache + 32 KB tables, against 616 KB left with both layers as bitmaps and sound
at 300 KB (216 / 544 / 872 KB for the worst / middle / best ends of the ASSUMED ranges).
"""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gfx_common as gc  # noqa: E402
from gfx_common import gfx  # noqa: E402
from gfx_pack import unique_in_order, zx0  # noqa: E402

ROOT = gc.ROOT
OUT = ROOT / "build" / "full2"
KB = 1024
A1200_LEFT = {"verifier model (both layers as bitmaps, sound 300 KB)": 616, "worst": 216, "middle": 544, "best": 872}
P0 = {0x10: "p0 stage1", 0x20: "p0 stage2", 0x21: "p0 stage3a", 0x22: "p0 stage3b"}


def seg_groups(seg):
    d6, label = seg["d6"], seg["label"]
    if d6 < 0x10 or d6 == 0x100:
        g = [f"area {label}" if d6 != 0x100 else "area $100 ending"]
        return g + (["stage ending"] if d6 == 0x100 else ["stage title/attract"])
    g = [f"area {label}" if label.startswith("bonus") else f"area ${d6:02X}", f"stage {d6 >> 4}"]
    if d6 in P0 and not label.startswith("bonus"):
        g.append(P0[d6])
    return g


def sliding(windows, secs, blank):
    best = {"sprites": 0, "bgtiles": 0}
    for s in range(0, max(1, len(windows) - secs + 1)):
        spr, bg = set(), set()
        for w in windows[s:s + secs]:
            spr.update(w["spr"]); bg.update(w["l0"]); bg.update(w["l1"])
        best["sprites"] = max(best["sprites"], len(spr - blank))
        best["bgtiles"] = max(best["bgtiles"], len(bg))
    return best


ZX0_CACHE = OUT / "zx0_tile_cache.json"   # "kind:tile" -> ZX0 size of that 128-byte chunky tile


def store_bytes(kind, tiles, idx, pool, cache):
    """Per-tile ZX0 store (one independently decodable block per 128-byte chunky tile)."""
    todo = [int(i) for i in idx if f"{kind}:{int(i)}" not in cache]
    if todo:
        blob = gfx.amiga_blob(tiles[np.array(todo)], 4, False, "chunky")
        for i, n in zip(todo, pool.map(zx0, [blob[k:k + 128] for k in range(0, len(blob), 128)])):
            cache[f"{kind}:{i}"] = n
    return sum(cache[f"{kind}:{int(i)}"] for i in idx)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-store", action="store_true", help="skip the per-tile ZX0 measurement")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--usage", type=Path, default=OUT / "gfxusage", help="gfx_usage.lua output directory")
    a = ap.parse_args()
    tiles = gfx.load_tiles()
    S, B = tiles["sprites"], tiles["bgtiles"]
    blank = set(np.nonzero(gc.blank_mask(S))[0].tolist())
    run = gc.UsageRun(a.usage)
    segs = json.loads((OUT / "segments.json").read_text())["segments"]
    starts = np.array([s["f0"] for s in segs])
    pairs = run.pairs or {"spr": {}, "l0": {}, "l1": {}}
    xs = {int(k) for k, v in pairs["spr"].items() if v >> 17 & 1}
    xb = {int(k) for d in (pairs["l0"], pairs["l1"]) for k, v in d.items() if v >> 17 & 1 or v >> 19 & 1}
    groups: dict[str, list] = {}
    order: list[str] = []
    for w in run.windows:
        seg = segs[int(np.searchsorted(starts, (w["f0"] + w["f1"]) // 2, side="right")) - 1]
        for g in seg_groups(seg):
            if g not in groups:
                order.append(g)
            groups.setdefault(g, []).append(w)
    p0 = gc.read_used_json([gc.BUILD / "used_gfx_all.json", ROOT / "build/video/used_all.json"])
    p0spr, p0bg = p0["sprites"] - blank, p0["bgtiles"]
    content_spr = set(np.nonzero(~(gc.filler_mask(S) | gc.blank_mask(S)))[0].tolist())
    content_bg = set(np.nonzero(~(gc.filler_mask(B) | gc.blank_mask(B)))[0].tolist())
    pool = ThreadPoolExecutor(max_workers=a.jobs)
    cache = json.loads(ZX0_CACHE.read_text()) if ZX0_CACHE.exists() else {}
    res = {}
    all_spr, all_bg = set(), set()
    for g in order:
        ws = groups[g]
        spr, l0, l1, pals = set(), set(), set(), set()
        for w in ws:
            spr.update(w["spr"]); l0.update(w["l0"]); l1.update(w["l1"])
            pals.update(w["sprp"]); pals.update(16 + p for p in w["l0p"]); pals.update(32 + p for p in w["l1p"])
        spr -= blank
        bg = l0 | l1
        all_spr |= spr; all_bg |= bg
        us, ub = unique_in_order(S, spr), unique_in_order(B, bg)
        r = {"f0": ws[0]["f0"], "f1": ws[-1]["f1"], "secs": round(len(ws) * 60 / 60, 0),
             "sprites": len(spr), "sprites_unique": len(us), "xflip_sprites": len(spr & xs),
             "bg_l0": len(l0), "bg_l1": len(l1), "bgtiles": len(bg), "bgtiles_unique": len(ub),
             "xflip_bg": len(bg & xb), "palettes": len(pals), "palettes_spr": len([p for p in pals if p < 16]),
             "palettes_l0": len([p for p in pals if 16 <= p < 32]), "palettes_l1": len([p for p in pals if p >= 32]),
             "max_visible_sprite_entries": max(w["maxspr"] for w in ws),
             "sprites_not_in_phase0": len(spr - p0spr), "bg_not_in_phase0": len(bg - p0bg)}
        for T in (1, 10, 30):
            r[f"sliding_max_{T}s"] = sliding(ws, T, blank)
        r["bytes_masked"] = 160 * (r["sprites_unique"] + r["bgtiles_unique"])
        xf = r["xflip_sprites"] / max(1, r["sprites"])
        r["bytes_masked_flipcopies"] = r["bytes_masked"] + int(160 * r["sprites_unique"] * xf)
        if not a.no_store:
            r["store_zx0_per_tile"] = store_bytes("spr", S, us, pool, cache) + store_bytes("bg", B, ub, pool, cache)
            ZX0_CACHE.write_text(json.dumps(cache))
            st = r["store_zx0_per_tile"] / KB
            r["a1200_need_kb"] = {f"N={n}": round(st + n * 160 / KB + 80 + 32) for n in (1024, 2048)}
            r["a1200_margin_kb"] = {k: {n: v - need for n, need in r["a1200_need_kb"].items()}
                                    for k, v in A1200_LEFT.items()}
        res[g] = r
        gc.write_used_json(OUT / f"used_gfx_{g.replace(' ', '_').replace('$', '').replace('/', '_')}.json",
                           {"sprites": spr, "bgtiles": bg, "palettes": pals},
                           {"bg_l0": sorted(l0), "bg_l1": sorted(l1), "source": f"full2:{g}"})
    pool.shutdown()
    summary = {
        "seen_full2_sprites": len(all_spr), "seen_full2_bg": len(all_bg),
        "seen_phase0_sprites": len(p0spr), "seen_phase0_bg": len(p0bg),
        "seen_union_sprites": len(all_spr | p0spr), "seen_union_bg": len(all_bg | p0bg),
        "content_sprites": len(content_spr), "content_bg": len(content_bg),
        "seen_union_sprites_unique": len(unique_in_order(S, all_spr | p0spr)),
        "seen_union_bg_unique": len(unique_in_order(B, all_bg | p0bg)),
        "content_never_seen_sprites": len(content_spr - all_spr - p0spr),
        "content_never_seen_bg": len(content_bg - all_bg - p0bg),
    }
    (OUT / "gfx_stages.json").write_text(json.dumps({"groups": res, "summary": summary}, indent=1))
    print("| group | frames | s | sprite tiles (unique) | X-flipped | not in Phase 0 | bg l0 / l1 / total (unique) | bg not in Phase 0 "
          "| palettes spr/l0/l1 | max entries | sliding spr 1/10/30 s | sliding bg 1/10/30 s | masked KB | store KB |")
    print("|---|---|---:|---:|---:|---:|---:|---:|---|---:|---|---|---:|---:|")
    for g in order:
        r = res[g]
        sl = lambda k: "/".join(str(r[f"sliding_max_{T}s"][k]) for T in (1, 10, 30))  # noqa: E731
        st = f"{r['store_zx0_per_tile'] / KB:.0f}" if "store_zx0_per_tile" in r else "-"
        print(f"| {g} | {r['f0']}-{r['f1']} | {r['secs']:.0f} | {r['sprites']} ({r['sprites_unique']}) | {r['xflip_sprites']} | "
              f"{r['sprites_not_in_phase0']} | {r['bg_l0']} / {r['bg_l1']} / {r['bgtiles']} ({r['bgtiles_unique']}) | "
              f"{r['bg_not_in_phase0']} | {r['palettes_spr']}/{r['palettes_l0']}/{r['palettes_l1']} | "
              f"{r['max_visible_sprite_entries']} | {sl('sprites')} | {sl('bgtiles')} | {r['bytes_masked'] // KB} | {st} |")
    print("\nA1200 need (store + N x 160 B + 80 + 32 KB) and margin against the space left for graphics:")
    for g in order:
        r = res[g]
        if "a1200_need_kb" in r:
            print(f"  {g:12s} need {r['a1200_need_kb']}  margin(verifier 616 KB) {r['a1200_margin_kb'][next(iter(A1200_LEFT))]}"
                  f"  margin(best 872) {r['a1200_margin_kb']['best']}")
    print("\nsummary:", json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
