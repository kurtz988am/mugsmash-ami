#!/usr/bin/env python3
"""Check the Amiga BG (layer 1) display against the renderer's own exported state.

Given an emulator screenshot (tools/amiga/emu.py, 360x287 lores frame) and the chip-RAM dump
taken at the end of the same emulated frame, this tool
  1. reads the M1 status block ($1FF000: 'MUG1', +$10 address of bg_shadow = layer-1 VRAM as
     shown since the renderer's latest commit, +$14 address of bg_scroll = its export block:
     sx, sy words of that state, then the previous shown state (sx, sy, address of its shadow),
     see src/hal/bg.s);
  2. renders the expected layer-1 PEN image (320x240) with tools/assets/ref_render.py's
     tilemap model (layer 1 only, pens instead of colours, MAME's visible lines 8..247);
  3. maps the screenshot back to pens through the fixed M1 grey palette (pen k = 12-bit grey
     $kkk = RGB 17k), locates the display window in the emulator frame (DEFAULT_OFFSET,
     measured, or a search) and counts mismatching pixels;
  4. optionally writes a diff image (screenshot | expected, mismatches in magenta).
It works the same on the standalone test (src/test/bgtest.s) and on the integrated game, as
long as the M1 grey palette is in use.

Timing (measured, docs/bg-renderer.md): PUAE ends each retro_run() a few colour clocks into
the next Amiga frame, after the level-3 handler has started, so the screenshot shows the frame
before the one the dump was taken in. Depending on how far the handler got, the dump's
"current" state (bg_frame committed it already) or its "previous" state (not yet) is the one
on the screenshot. The renderer keeps both complete; this tool compares against both and
reports the better one ("slot"), so a one-frame latency error would not be caught here.

CLI:  bgcheck.py SHOT.png DUMP.chip [--offset X,Y | --search] [--status ADDR] [--diff OUT.png]
      exit code 0 = no mismatching pixel.
API:  check(img, ram, offset=None, ...) -> dict;  read_state(ram);  expected_pens(vram1, sx, sy);
      screen_pens(img);  find_offset(img, expected)
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "assets"))
import ref_render  # noqa: E402

STATUS = 0x1FF000
VIS_W, VIS_H = 320, 240
# Position of display pixel (0, 0) (DIWSTRT $3481) in emu.py's 360x287 lores frame; measured
# with tools/amiga/bgtest.py (search mode on the first frames), see docs/bg-renderer.md.
DEFAULT_OFFSET = (20, 26)
GREY = 17                      # 8-bit value per 12-bit nibble step


@lru_cache(maxsize=1)
def _bgtiles() -> np.ndarray:
    import gfx
    return gfx.load_tiles()["bgtiles"]


def read_state(ram: bytes, status: int = STATUS) -> dict:
    """Status block -> {'magic', 'frame', 'shadow_addr', 'scroll_addr', 'slots'}; slots maps
    'cur' (and 'prev' when exported) to {'vram1', 'sx', 'sy', 'tag'}."""
    magic = ram[status:status + 4]
    frame, = struct.unpack_from(">I", ram, status + 4)
    sh, sc = struct.unpack_from(">II", ram, status + 0x10)
    if not (0 < sh <= len(ram) - 4096 and 0 < sc <= len(ram) - 20):
        raise ValueError(f"status block at ${status:06X} has no valid BG addresses "
                         f"(magic {magic!r}, +$10 ${sh:X}, +$14 ${sc:X})")
    sx, sy, tag, psx, psy, ptag, psh = struct.unpack_from(">HHIHHII", ram, sc)
    slots = {"cur": {"vram1": bytes(ram[sh:sh + 4096]), "sx": sx & 511, "sy": sy & 511, "tag": tag}}
    if 0 < psh <= len(ram) - 4096:
        slots["prev"] = {"vram1": bytes(ram[psh:psh + 4096]), "sx": psx & 511, "sy": psy & 511,
                         "tag": ptag}
    return {"magic": magic.decode(errors="replace"), "frame": frame, "shadow_addr": sh,
            "scroll_addr": sc, "slots": slots}


def expected_pens(vram1: bytes, sx: int, sy: int, tiles: np.ndarray | None = None) -> np.ndarray:
    """uint8[240,320] layer-1 pens of MAME's visible area for this VRAM and effective scroll."""
    pen, _ = ref_render.tilemap_pixels(vram1, _bgtiles() if tiles is None else tiles)
    ys = np.arange(ref_render.VIS_Y0, ref_render.VIS_Y1 + 1)
    xs = np.arange(VIS_W)
    return pen[(ys[:, None] + sy) & 511, (xs[None, :] + sx) & 511].astype(np.uint8)


def screen_pens(img: np.ndarray) -> np.ndarray:
    """RGB screenshot -> int16 pens (0..15), -1 where the colour is not an M1 grey."""
    img = np.asarray(img)[..., :3].astype(np.int16)
    r, g, b = img[..., 0], img[..., 1], img[..., 2]
    ok = (r == g) & (g == b) & (r % GREY == 0)
    return np.where(ok, r // GREY, -1).astype(np.int16)


def find_offset(img: np.ndarray, exp: np.ndarray) -> tuple[int, int, int]:
    """Search the window position with the fewest mismatches -> (x, y, mismatches)."""
    sp = screen_pens(img)
    h, w = sp.shape
    best = (0, 0, VIS_W * VIS_H + 1)
    for oy in range(0, h - VIS_H + 1):
        for ox in range(0, w - VIS_W + 1):
            n = int((sp[oy:oy + VIS_H, ox:ox + VIS_W] != exp).sum())
            if n < best[2]:
                best = (ox, oy, n)
    return best


def check(img, ram: bytes, offset: tuple[int, int] | None = None, search: bool = False,
          status: int = STATUS, diff_png: Path | None = None, cache: dict | None = None) -> dict:
    """Compare one screenshot with one chip-RAM dump (the same emulated frame).
    img: path or RGB array. cache: optional dict reused across calls for expected images."""
    if not isinstance(img, np.ndarray):
        from PIL import Image
        img = np.asarray(Image.open(img).convert("RGB"))
    st = read_state(ram, status)
    cache = {} if cache is None else cache
    exps = {}
    for name, sl in st["slots"].items():
        key = (sl["vram1"], sl["sx"], sl["sy"])
        if key not in cache:
            if len(cache) > 8:
                cache.clear()
            cache[key] = expected_pens(*key)
        exps[name] = cache[key]
    if search:
        ox, oy, _ = find_offset(img, exps["cur"])
    else:
        ox, oy = offset or DEFAULT_OFFSET
    sp = screen_pens(img)[oy:oy + VIS_H, ox:ox + VIS_W]
    if sp.shape != (VIS_H, VIS_W):
        raise ValueError(f"window {VIS_W}x{VIS_H} at ({ox},{oy}) does not fit the {img.shape[1]}x{img.shape[0]} frame")
    counts = {name: int((sp != e).sum()) for name, e in exps.items()}
    slot = min(counts, key=lambda k: (counts[k], k != "cur"))
    exp = exps[slot]
    bad = sp != exp
    sl = st["slots"][slot]
    res = {"frame": st["frame"], "magic": st["magic"], "slot": slot, "tag": sl["tag"],
           "sx": sl["sx"], "sy": sl["sy"], "offset": [ox, oy], "mismatches": counts[slot],
           "mismatches_by_slot": counts, "non_grey": int((sp < 0).sum())}
    if bad.any():
        ys, xs = np.nonzero(bad)
        res["bbox"] = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
    if diff_png is not None:
        save_diff(Path(diff_png), img[oy:oy + VIS_H, ox:ox + VIS_W], exp, bad)
        res["diff_png"] = str(diff_png)
    return res


def save_diff(path: Path, shot: np.ndarray, exp: np.ndarray, bad: np.ndarray):
    """Left: screenshot window with mismatches in magenta. Right: expected pens as greys."""
    from PIL import Image
    left = np.asarray(shot)[..., :3].copy()
    left[bad] = (255, 0, 255)
    right = np.repeat((exp.astype(np.uint8) * GREY)[..., None], 3, axis=2)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.concatenate([left, right], axis=1)).save(path)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("shot", type=Path, help="emulator screenshot (PNG)")
    ap.add_argument("dump", type=Path, help="chip-RAM dump from the same frame")
    ap.add_argument("--offset", help=f"X,Y of display pixel (0,0) in the frame (default {DEFAULT_OFFSET})")
    ap.add_argument("--search", action="store_true", help="search the window position")
    ap.add_argument("--status", type=lambda s: int(s, 0), default=STATUS)
    ap.add_argument("--diff", type=Path, default=ROOT / "build/m1/bgcheck/diff.png")
    a = ap.parse_args()
    off = tuple(int(v) for v in a.offset.split(",")) if a.offset else None
    res = check(a.shot, a.dump.read_bytes(), off, a.search, a.status, a.diff)
    print(json.dumps(res))
    return 0 if res["mismatches"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
