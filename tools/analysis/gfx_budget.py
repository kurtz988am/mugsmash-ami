#!/usr/bin/env python3
"""Disk and memory budget for the graphics, from measured sizes + explicit assumptions.

Usage:
  tools/.venv/bin/python tools/analysis/gfx_budget.py

Inputs (all under build/gfx/, never tracked):
  pack.json             gfx_pack.py   measured packed sizes of the tile sets and code/sound regions
  stages.json           gfx_stages.py per-stage X-flip counts (union of all usage runs)
  cache_usage_fx.json   gfx_cache.py --base usage_fx (falls back to cache.json): tile-cache misses
  blocks_content_sprites_bgtiles.json  gfx_blocks.py --set content --kinds sprites bgtiles --tiles-per-block 1 16
Every number that is not measured is a constant in ASSUMED below, printed with the tables.
Writes build/gfx/budget.json and prints the markdown tables used in docs/analysis/gfx-assets.md.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gfx_common as gc  # noqa: E402

KB = 1024
DISK = 901_120
ASSUMED = {
    "disk_overhead_per_disk": 4 * KB,        # bootblock (disk 1) + file table + sector rounding
    "loader_hal_packed": 40 * KB,            # trackloader, depacker, HAL, copper/blit code
    "sound_disk_a1200": (400 * KB, 600 * KB),  # sound.md 8.6 (estimate)
    "sound_disk_a500": (300 * KB, 400 * KB),   # sound.md 8.6 (estimate)
    "sound_chip_a1200": (300 * KB, 700 * KB),  # sound.md 8.6 chip RAM peak
    "sound_chip_a500": (130 * KB, 180 * KB),   # sound.md 8.6 chip RAM peak
    "display_a1200": (192 * KB, 448 * KB),     # 2 x 8-plane 352x272 buffers (191,488) .. + 2 x 128 KB layer caches
    "display_a500": (150 * KB, 190 * KB),      # 2 x 5-plane 336x256 buffers (107,520) + 40-80 KB restore/layer
    "hal_ram_a1200": 64 * KB,                  # code, copper lists, tables, MFM track buffer, stacks
    "hal_ram_a500": 48 * KB,
}
# A1200 plan A: arcade map kept at its native addresses in the 2 MB of chip RAM (code-map.md).
A1200_FIXED = {
    "ROM image $000000-$07FFFF": 524_288,
    "videoram $080000-$082FFF (incl. 4 KB gap)": 12_288,
    "work RAM $1C0000-$1CFFFF": 65_536,
    "sprite list stand-in for $200000 (patched)": 16_384,
    "4 KB pages: scroll $0C0000, palette $100000, latch $140000, inputs $180000": 16_384,
}
# A500 plan B: ROM image relocated; it does not fit in the 512 KB of $C00000 together with work RAM.
A500_FIXED = {
    "ROM image without $FF filler (last data byte $7BD95; 17 x 4 KB all-$FF blocks)": 524_288 - 17 * 4096,
    "work RAM": 65_536,
    "videoram + palette + sprite-list shadows": 12_288 + 4_096 + 16_384,
}
STAGES = ["boot_attract", "stage1", "stage2", "stage3a", "stage3b"]
TILE_MASKED, TILE_PLAIN = 160, 128


def rng(t, f=lambda x: x):
    return f"{f(t[0])}-{f(t[1])}" if isinstance(t, tuple) else f(t)


def kb(x) -> str:
    return f"{x / KB:,.0f}"


def main() -> int:
    B = gc.BUILD
    pack = json.loads((B / "pack.json").read_text())
    st = json.loads((B / "stages.json").read_text())["union"]
    cpath = B / "cache_usage_fx.json"
    cache = json.loads((cpath if cpath.exists() else B / "cache.json").read_text())
    S = pack["sets"]
    out: dict = {"assumed": {k: v for k, v in ASSUMED.items()}, "cache_file": cpath.name}

    # ------------------------------------------------------------------ disk
    cap = 3 * DISK
    gfx_all = {c: S["content/sprites"][c] + S["content/bgtiles"][c] for c in ("zlib", "zx0_16k", "shr3_64k")}
    per_stage = {c: sum(S[f"{s}/{k}"][c] for s in STAGES for k in ("sprites", "bgtiles")) for c in ("zx0_16k", "shr3_64k")}
    unused = {c: S["unused_content/sprites"][c] + S["unused_content/bgtiles"][c] for c in ("zx0_16k", "shr3_64k")}
    code = pack["regions"]["maincpu"]
    bpath = B / "blocks_content_sprites_bgtiles.json"
    if bpath.exists():   # random-access encodings of all content (one ZX0 block per tile / per 16 tiles)
        bl = json.loads(bpath.read_text())["blocks"]
        out["gfx_global_random_access"] = {
            "zx0_per_tile": bl["sprites_chunky_1tiles"]["zx0"] + bl["bgtiles_chunky_1tiles"]["zx0"],
            "zx0_per_16_tiles": bl["sprites_chunky_16tiles"]["zx0"] + bl["bgtiles_chunky_16tiles"]["zx0"]}
        print("random-access global stores:", {k: kb(v) for k, v in out["gfx_global_random_access"].items()}, "KB")
    rows = []
    for tgt in ("a1200", "a500"):
        snd = ASSUMED[f"sound_disk_{tgt}"]
        for comp, codec in (("zx0_16k", "zx0_16k"), ("shr3_64k", "shr3_whole")):
            fixed = 3 * ASSUMED["disk_overhead_per_disk"] + ASSUMED["loader_hal_packed"] + code[codec]
            free = (cap - fixed - snd[1], cap - fixed - snd[0])
            g = gfx_all[comp]
            gs = per_stage[comp] + unused[comp]
            rows.append({"target": tgt, "compressor": comp, "capacity": cap, "fixed_code_loader": fixed,
                         "sound": snd, "free_for_gfx": free, "gfx_global": g, "gfx_per_stage_files": gs,
                         "margin_global": (free[0] - g, free[1] - g), "margin_per_stage": (free[0] - gs, free[1] - gs)})
    out["disk"] = rows
    print("### disk\n| target | packer | maincpu image | sound (ASSUMED) | free for gfx | gfx global pack | margin | gfx per-stage files | margin |")
    print("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for r in rows:
        print(f"| {r['target']} | {r['compressor']} | {kb(code['zx0_16k' if r['compressor']=='zx0_16k' else 'shr3_whole'])} | "
              f"{rng(r['sound'], kb)} | {rng(r['free_for_gfx'], kb)} | {kb(r['gfx_global'])} | {rng(r['margin_global'], kb)} | "
              f"{kb(r['gfx_per_stage_files'])} | {rng(r['margin_per_stage'], kb)} |")
    print("(KB = 1024 bytes; capacity", cap, "bytes)")

    # ------------------------------------------------------------------ per-stage needs
    need = {}
    print("\n### per-stage sets (union of all runs)\n| set | sprite tiles (unique) | X-flipped share | bg tiles (unique) | "
          "4bpp, no mask | 4bpp+mask | +flipped copies | ZX0 packed | Shrinkler packed |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for s in STAGES + ["used", "content"]:
        sp, bg = S[f"{s}/sprites"], S[f"{s}/bgtiles"]
        u = st.get(s)
        xf = (u["xflip_sprites"] / u["sprites"]) if u and u["sprites"] and s != "boot_attract" else 1.0
        nspr, nbg = sp["tiles_unique"], bg["tiles_unique"]
        plain = (nspr + nbg) * TILE_PLAIN
        masked = (nspr + nbg) * TILE_MASKED
        flipped = masked + int(nspr * xf) * TILE_MASKED
        z = sp["zx0_16k"] + bg["zx0_16k"]
        sh = sp.get("shr3_whole", sp["shr3_64k"]) + bg.get("shr3_whole", bg["shr3_64k"])
        need[s] = {"sprites_unique": nspr, "sprites_ref": sp["tiles_referenced"], "bg_unique": nbg,
                   "bg_ref": bg["tiles_referenced"], "xflip_share": round(xf, 3), "plain": plain,
                   "masked": masked, "masked_flipcopies": flipped, "zx0": z, "shr3": sh}
        xft = f"{xf:.0%}" if u and s != "boot_attract" else "n/a (100 % assumed)"
        print(f"| {s} | {nspr:,} ({sp['tiles_referenced']:,} numbers) | {xft} | {nbg:,} | {kb(plain)} | {kb(masked)} | "
              f"{kb(flipped)} | {kb(z)} | {kb(sh)} |")
    out["stage_needs"] = need

    # ------------------------------------------------------------------ memory
    fixed1200 = sum(A1200_FIXED.values())
    free1200 = 2 * 1024 * KB - fixed1200
    fixed500 = sum(A500_FIXED.values())
    free500 = 1024 * KB - fixed500
    mem = {"a1200": {"fixed": A1200_FIXED, "fixed_total": fixed1200, "free_after_arcade_map": free1200},
           "a500": {"fixed": A500_FIXED, "fixed_total": fixed500, "free_after_program": free500}}
    for tgt, free in (("a1200", free1200), ("a500", free500)):
        d, snd, hal = ASSUMED[f"display_{tgt}"], ASSUMED[f"sound_chip_{tgt}"], ASSUMED[f"hal_ram_{tgt}"]
        mem[tgt]["gfx_free_best"] = free - d[0] - snd[0] - hal
        mem[tgt]["gfx_free_worst"] = free - d[1] - snd[1] - hal
        mem[tgt]["gfx_free_mid"] = free - (d[0] + d[1]) // 2 - (snd[0] + snd[1]) // 2 - hal
    out["memory"] = mem
    print("\n### memory")
    for tgt in ("a1200", "a500"):
        m = mem[tgt]
        print(f"{tgt}: fixed {m['fixed_total']:,} B; gfx free best/mid/worst "
              f"{kb(m['gfx_free_best'])}/{kb(m['gfx_free_mid'])}/{kb(m['gfx_free_worst'])} KB")

    # ------------------------------------------------------------------ cache schemes
    print("\n### cache schemes (decoded tiles 160 B each, keyed by tile+orientation)")
    sch = {}
    for run, r in cache["runs"].items():
        kind = "sprites_xf" if "sprites_xf" in r else "sprites"
        sch[run] = {}
        for n in (512, 1024, 1536, 2048, 3072):
            s, b = r[kind][str(n)], r["bgtiles"]["512"]
            sch[run][n] = {"cache_bytes": n * TILE_MASKED + 512 * TILE_MASKED, "spr_miss_mean": s["per_s_mean"],
                           "spr_miss_p99": s["per_s_p99"], "spr_miss_max": s["per_s_max"],
                           "overfull": s["overfull_windows"], "bg_miss_p99": b["per_s_p99"], "bg_miss_max": b["per_s_max"]}
            print(f"{run:13s} {kind} N={n:5d} cache {kb(n * TILE_MASKED)} KB (+80 KB bg) miss/s mean {s['per_s_mean']} "
                  f"p99 {s['per_s_p99']} max {s['per_s_max']} overfull {s['overfull_windows']}")
    out["cache_schemes"] = sch
    (B / "budget.json").write_text(json.dumps(out, indent=1))
    print("\nwrote", B / "budget.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
