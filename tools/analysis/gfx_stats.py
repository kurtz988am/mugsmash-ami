#!/usr/bin/env python3
"""Static statistics of the Mug Smashers gfx ROMs + contact sheets.

Usage:
  tools/.venv/bin/python tools/analysis/gfx_stats.py [--usage-dir build/gfx/usage] [--used X.json ...]

Writes (all under build/gfx/, never tracked):
  stats.json                      every number quoted in docs/analysis/gfx-assets.md
  blank_sprites.txt               fully transparent sprite tiles (read by gfx_usage.lua)
  sheet_<kind>_pNN.png            contact sheets, 64x64 tiles per page, 17 px cells; the 1-px
                                  border is grey for tiles seen in play, red for never seen,
                                  dark blue for filler (solid pen 15 = erased EPROM)
  usagemap_<kind>.png             one 4x4 block per tile, 128 tiles per row: green = seen in play,
                                  grey = never seen, blue = filler, black = blank
Colours: each tile seen in play is drawn with the palette it was seen with (palette RAM
captured by gfx_usage.lua in the window where it first appeared); unseen tiles borrow the
palette of the nearest seen tile (neighbouring tiles usually belong to the same object).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gfx_common as gc  # noqa: E402
from gfx_common import gfx  # noqa: E402


def dedupe_counts(t: np.ndarray) -> dict:
    out = {"exact": len(set(gfx.tile_keys(t)))}
    for name, fl in (("mod_x", ("x",)), ("mod_y", ("y",)), ("mod_xy", ("xy",)), ("mod_all_flips", ("x", "y", "xy"))):
        out[name] = len(set(gfx.canonical_keys(t, fl)))
    return out


def pen_stats(t: np.ndarray) -> dict:
    used = gfx.pen_counts(t)
    npen = used.sum(axis=1)
    nz = used[:, 1:].sum(axis=1)                 # opaque pens (pen 0 = transparent)
    hist = np.bincount(npen, minlength=17)[1:].tolist()
    trans = (t.reshape(len(t), -1) == 0).mean(axis=1)
    return {
        "distinct_pens_hist_1_to_16": hist,
        "mean_distinct_pens": round(float(npen.mean()), 2),
        "opaque_pens_le3": int((nz <= 3).sum()),
        "opaque_pens_le7": int((nz <= 7).sum()),
        "opaque_pens_le15": int((nz <= 15).sum()),
        "all_pens_le4": int((npen <= 4).sum()),
        "all_pens_le8": int((npen <= 8).sum()),
        "all_pens_le16": int((npen <= 16).sum()),
        "pen_usage_tiles": used.sum(axis=0).tolist(),  # number of tiles using pen k
        "mean_transparent_fraction": round(float(trans.mean()), 3),
    }


def kind_stats(name: str, t: np.ndarray) -> dict:
    n = len(t)
    blank = gc.blank_mask(t)
    filler = gc.filler_mask(t)
    flat = t.reshape(n, -1)
    uniform = (flat == flat[:, :1]).all(axis=1)
    content = ~(blank | filler)
    s = {
        "tiles": n,
        "blank_pen0": int(blank.sum()),
        "filler_pen15": int(filler.sum()),
        "uniform_any_pen": int(uniform.sum()),
        "content_tiles": int(content.sum()),
        "filler_runs_ge16": [(a, b) for a, b in gc.ranges(np.nonzero(filler)[0]) if b - a + 1 >= 16],
        "dedupe_all": dedupe_counts(t),
        "dedupe_content": dedupe_counts(t[content]),
        "pens_all": pen_stats(t),
        "pens_content": pen_stats(t[content]),
    }
    # per 1024-tile block profile
    blocks = []
    for b0 in range(0, n, 1024):
        sl = slice(b0, min(n, b0 + 1024))
        tb = t[sl]
        blocks.append({
            "first": b0, "filler": int(filler[sl].sum()), "blank": int(blank[sl].sum()),
            "unique_exact": len(set(gfx.tile_keys(tb))),
            "mean_pens": round(float(gfx.pen_counts(tb).sum(1).mean()), 2),
        })
    s["blocks_1024"] = blocks
    return s


# ------------------------------------------------------------------ colouring from usage runs
def tile_palettes(kind: str, n: int, runs: list[gc.UsageRun]) -> tuple[np.ndarray, np.ndarray, dict]:
    """-> (rgb palettes [n,16,3], seen bool[n], per-layer counts). Uses first window each tile appears in."""
    pal = np.zeros((n, 16, 3), dtype=np.uint8)
    seen = np.zeros(n, dtype=bool)
    keys = ["spr"] if kind == "sprites" else ["l1", "l0"]
    bases = {"spr": 0x000, "l0": 0x100, "l1": 0x200}
    for r in runs:
        masks = {k: {int(a): b for a, b in (r.pairs or {}).get(k, {}).items()} for k in keys}
        for w in r.windows:
            ram = None
            for k in keys:
                for tl in w[k]:
                    if seen[tl] or tl >= n:
                        continue
                    m = masks[k].get(tl)
                    p = (m & 0xFFFF & -(m & 0xFFFF)).bit_length() - 1 if m and (m & 0xFFFF) else 0
                    if ram is None:
                        ram = r.palram(w["w"])
                    if ram is None:
                        continue
                    base = bases[k] + 16 * p
                    pal[tl] = gfx.xrgb555_to_rgb(ram[base: base + 16])
                    seen[tl] = True
    if seen.any():
        idx = np.nonzero(seen)[0]
        nearest = idx[np.clip(np.searchsorted(idx, np.arange(n)), 0, len(idx) - 1)]
        prev = idx[np.clip(np.searchsorted(idx, np.arange(n)) - 1, 0, len(idx) - 1)]
        use_prev = np.abs(prev - np.arange(n)) < np.abs(nearest - np.arange(n))
        src = np.where(use_prev, prev, nearest)
        pal[~seen] = pal[src[~seen]]
    else:
        pal[:] = gfx.grey_palette()
    return pal, seen, {}


def sheets(kind: str, t: np.ndarray, pal: np.ndarray, seen: np.ndarray, have_usage: bool, out: Path) -> list[str]:
    n = len(t)
    filler = gc.filler_mask(t)
    rgb = np.take_along_axis(pal[:, None, :, :], t.reshape(n, 1, 256, 1).astype(np.intp), axis=2).reshape(n, 16, 16, 3)
    cols, rows, cell = 64, 64, 17
    files = []
    for page, p0 in enumerate(range(0, n, cols * rows)):
        cnt = min(cols * rows, n - p0)
        img = np.zeros((rows * cell, cols * cell, 3), dtype=np.uint8)
        for i in range(cnt):
            tl = p0 + i
            r, c = divmod(i, cols)
            y, x = r * cell, c * cell
            border = (70, 70, 70)
            if filler[tl]:
                border = (0, 0, 120)
            elif have_usage and not seen[tl]:
                border = (200, 0, 0)
            img[y + 16, x: x + cell] = border
            img[y: y + cell, x + 16] = border
            img[y: y + 16, x: x + 16] = rgb[tl]
        f = out / f"sheet_{kind}_p{page:02d}.png"
        Image.fromarray(img).save(f)
        files.append(f.name)
    return files


def usage_map(kind: str, t: np.ndarray, seen: np.ndarray, out: Path) -> str:
    n = len(t)
    filler, blank = gc.filler_mask(t), gc.blank_mask(t)
    col = np.zeros((n, 3), dtype=np.uint8)
    col[:] = (90, 90, 90)
    col[seen] = (40, 200, 40)
    col[filler] = (30, 60, 200)
    col[blank] = (0, 0, 0)
    w = 128
    img = col.reshape(n // w, w, 3).repeat(4, axis=0).repeat(4, axis=1)
    f = out / f"usagemap_{kind}.png"
    Image.fromarray(img).save(f)
    return f.name


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--usage-dir", type=Path, default=gc.USAGE)
    ap.add_argument("--out", type=Path, default=gc.BUILD)
    ap.add_argument("--no-sheets", action="store_true")
    ap.add_argument("--used", type=Path, nargs="*", default=None,
                    help="shared-format used-tile JSON files (default: build/gfx/used_gfx_all.json if present)")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    tiles = gfx.load_tiles()
    (a.out / "blank_sprites.txt").write_text(
        "\n".join(str(i) for i in np.nonzero(gc.blank_mask(tiles["sprites"]))[0]) + "\n")
    runs = gc.load_runs(base=a.usage_dir) if a.usage_dir.exists() else []
    stats = {"usage_runs": [r.name for r in runs]}
    for kind in ("sprites", "bgtiles"):
        t = tiles[kind]
        s = kind_stats(kind, t)
        if not a.no_sheets:
            pal, seen, _ = tile_palettes(kind, len(t), runs)
            s["sheets"] = sheets(kind, t, pal, seen, bool(runs), a.out)
            s["usagemap"] = usage_map(kind, t, seen, a.out)
            s["seen_in_usage_runs"] = int(seen.sum())
        used_files = a.used if a.used is not None else [p for p in [a.out / "used_gfx_all.json"] if p.exists()]
        if used_files:
            u = gc.read_used_json(used_files)
            idx = np.array(sorted(i for i in u[kind] if i < len(t)), dtype=np.int64)
            s["used_subset"] = {"files": [str(p) for p in used_files], "tiles": int(len(idx)),
                                "dedupe": dedupe_counts(t[idx]), "pens": pen_stats(t[idx])}
        stats[kind] = s
        print(f"{kind}: {s['tiles']} tiles, blank {s['blank_pen0']}, filler {s['filler_pen15']}, "
              f"unique exact {s['dedupe_all']['exact']}, mod all flips {s['dedupe_all']['mod_all_flips']}")
    (a.out / "stats.json").write_text(json.dumps(stats, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
