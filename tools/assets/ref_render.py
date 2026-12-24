"""Reference renderer for Mug Smashers video (model of MAME's mugsmash.cpp).

This is the executable specification the Amiga HAL has to match. Given dumps of
videoram (both layers), palette RAM, sprite RAM and the effective tilemap
scroll values, it produces the same 320x240 RGB image as MAME's screen update.

Rules (from src/mame/edevices/mugsmash.cpp, MAME 0.289):
  * Screen bitmap 320x256, visible area x 0..319, y 8..247 (MAME snapshots are
    the visible area, so snapshot row r = bitmap line r+8).
  * Two 32x32 tilemaps of 16x16 tiles (512x512 px), TILEMAP_SCAN_ROWS.
    Cell i: word 2i   = attr  'fF-- cccc' (bit7 flip-Y, bit6 flip-X, c palette)
            word 2i+1 = tile number (bgtiles, wrapped modulo 16384).
    Layer 1 ($082000) drawn first, opaque, palette 0x200+16c.
    Layer 0 ($080000) drawn on top, pen 0 transparent, palette 0x100+16c.
  * Scrolling: screen pixel (x, y) shows tilemap pixel ((x+sx) & 511, (y+sy) & 511)
    where sx/sy are the effective scroll values.  MAME latches them in reg_w:
        write reg0 -> layer1 scrollx = reg2 + 7     write reg1 -> layer1 scrolly = reg3 + 4
        write reg2 -> layer0 scrollx = reg0 + 3     write reg3 -> layer0 scrolly = reg1 + 4
    (tools/mame/lua/gfx_capture.lua tracks this and stores the effective values.)
  * Sprites: all 1024 entries of 16 bytes at $200000, drawn in RAM order (later
    entries on top), pen 0 transparent, no priority vs. tilemaps (always on top).
        x    = (w0 & 0xff) + 256*((w1>>5)&1) - 28
        y    = (w4 & 0xff) + 256*((w1>>4)&1) - 16          (bitmap coordinates)
        tile = ((w2 & 0xff) << 8) | (w3 & 0xff)            (wrapped modulo 24576)
        attr = w1: bit7 flip-X, bits 0-3 palette (0x000+16c); no flip-Y in MAME
    Sprites are clipped to the visible area; no wraparound.
  * Colours: xRGB555, 5->8 bit as (v<<3)|(v>>2).

CLI:  ref_render.py DUMPDIR [--frames F ...] [--save]   compares every fNNNNNN dump in
      DUMPDIR (made by gfx_capture.lua) against MAME's snapshot and prints the result.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gfx  # noqa: E402

VIS_Y0, VIS_Y1 = 8, 247
BITMAP_W, BITMAP_H = 320, 256


@dataclass
class VideoState:
    vram0: bytes        # 0x1000 bytes, big endian words
    vram1: bytes
    palram: bytes       # 0x600 bytes
    spriteram: bytes    # 0x4000 bytes
    fg_scrollx: int
    fg_scrolly: int
    bg_scrollx: int
    bg_scrolly: int

    @classmethod
    def load(cls, base: Path) -> "VideoState":
        regs = json.loads(Path(str(base) + ".regs.json").read_text())
        rd = lambda s: Path(str(base) + s).read_bytes()
        return cls(rd(".vram0.bin"), rd(".vram1.bin"), rd(".pal.bin"), rd(".spr.bin"),
                   regs["fg_scrollx"], regs["fg_scrolly"], regs["bg_scrollx"], regs["bg_scrolly"])


def tilemap_cells(vram: bytes) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """-> (tile[32,32], colour[32,32], flipx[32,32], flipy[32,32])."""
    w = np.frombuffer(vram, dtype=">u2").astype(np.int64).reshape(32, 32, 2)
    attr, tile = w[..., 0], w[..., 1]
    return tile % gfx.N_BGTILES, attr & 15, (attr >> 6) & 1, (attr >> 7) & 1


def tilemap_pixels(vram: bytes, bgtiles: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Whole 512x512 tilemap -> (pen[512,512], palette[512,512])."""
    tile, col, fx, fy = tilemap_cells(vram)
    t = bgtiles[tile.ravel()].copy()                       # [1024,16,16]
    fxr, fyr = fx.ravel().astype(bool), fy.ravel().astype(bool)
    t[fxr] = t[fxr][:, :, ::-1]
    t[fyr] = t[fyr][:, ::-1, :]
    pen = t.reshape(32, 32, 16, 16).transpose(0, 2, 1, 3).reshape(512, 512)
    pal = np.repeat(np.repeat(col, 16, axis=0), 16, axis=1)
    return pen, pal


def sprite_list(spriteram: bytes) -> np.ndarray:
    """-> int array [1024, 6]: x, y (bitmap coords), tile, palette, flipx, index."""
    w = np.frombuffer(spriteram, dtype=">u2").astype(np.int64).reshape(1024, 8)
    attr = w[:, 1]
    x = (w[:, 0] & 0xFF) + ((attr >> 5) & 1) * 256 - 28
    y = (w[:, 4] & 0xFF) + ((attr >> 4) & 1) * 256 - 16
    tile = (((w[:, 2] & 0xFF) << 8) | (w[:, 3] & 0xFF)) % gfx.N_SPRITES
    return np.stack([x, y, tile, attr & 15, (attr >> 7) & 1, np.arange(1024)], axis=1)


def visible_sprites(spr: np.ndarray) -> np.ndarray:
    """Rows of sprite_list() whose 16x16 box intersects the visible area."""
    x, y = spr[:, 0], spr[:, 1]
    m = (x > -16) & (x < BITMAP_W) & (y > VIS_Y0 - 16) & (y <= VIS_Y1)
    return spr[m]


def render_indexed(st: VideoState, tiles: dict[str, np.ndarray]) -> np.ndarray:
    """-> uint16[240,320] colour-RAM index (0..0x2FF) of each visible pixel."""
    ys = np.arange(VIS_Y0, VIS_Y1 + 1)
    xs = np.arange(BITMAP_W)
    out = np.zeros((len(ys), len(xs)), dtype=np.uint16)
    # layer 1 (opaque)
    pen, pal = tilemap_pixels(st.vram1, tiles["bgtiles"])
    yy = (ys[:, None] + st.bg_scrolly) & 511
    xx = (xs[None, :] + st.bg_scrollx) & 511
    out[:] = gfx.BG_PAL_BASE + pal[yy, xx] * 16 + pen[yy, xx]
    # layer 0 (pen 0 transparent)
    pen, pal = tilemap_pixels(st.vram0, tiles["bgtiles"])
    yy = (ys[:, None] + st.fg_scrolly) & 511
    xx = (xs[None, :] + st.fg_scrollx) & 511
    p0, c0 = pen[yy, xx], pal[yy, xx]
    m = p0 != 0
    out[m] = gfx.FG_PAL_BASE + c0[m] * 16 + p0[m]
    # sprites in RAM order, later on top
    spr = tiles["sprites"]
    for x, y, t, c, fx, _ in visible_sprites(sprite_list(st.spriteram)):
        img = spr[t][:, ::-1] if fx else spr[t]
        # clip to visible area
        y0, y1 = max(y, VIS_Y0), min(y + 16, VIS_Y1 + 1)
        x0, x1 = max(x, 0), min(x + 16, BITMAP_W)
        if y0 >= y1 or x0 >= x1:
            continue
        sub = img[y0 - y: y1 - y, x0 - x: x1 - x]
        dst = out[y0 - VIS_Y0: y1 - VIS_Y0, x0:x1]
        m = sub != 0
        dst[m] = gfx.SPRITE_PAL_BASE + c * 16 + sub[m]
    return out


def render_rgb(st: VideoState, tiles: dict[str, np.ndarray]) -> np.ndarray:
    idx = render_indexed(st, tiles)
    lut = gfx.xrgb555_to_rgb(gfx.palram_words(st.palram))
    return lut[idx]


def compare(base: Path, tiles, save: bool = False) -> dict:
    from PIL import Image
    st = VideoState.load(base)
    mine = render_rgb(st, tiles)
    ref = np.asarray(Image.open(str(base) + ".png").convert("RGB"))
    res = {"frame": base.name, "shape_ref": list(ref.shape), "shape_mine": list(mine.shape)}
    if ref.shape != mine.shape:
        res["status"] = "shape mismatch"
        return res
    diff = (ref != mine).any(axis=2)
    res["diff_pixels"] = int(diff.sum())
    res["status"] = "exact" if not diff.any() else "differs"
    if save or diff.any():
        Image.fromarray(mine).save(str(base) + ".ref.png")
        if diff.any():
            d = ref.copy()
            d[diff] = (255, 0, 255)
            Image.fromarray(d).save(str(base) + ".diff.png")
            ys, xs = np.nonzero(diff)
            res["diff_bbox"] = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
    return res


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dumpdir", type=Path)
    ap.add_argument("--save", action="store_true", help="always write fN.ref.png")
    a = ap.parse_args()
    tiles = gfx.load_tiles()
    bases = sorted({p.with_name(p.name.split(".")[0]) for p in a.dumpdir.glob("f*.regs.json")})
    n_exact = 0
    for b in bases:
        r = compare(b, tiles, a.save)
        n_exact += r["status"] == "exact"
        print(json.dumps(r))
    print(f"{n_exact}/{len(bases)} frames pixel-exact")
    return 0 if n_exact == len(bases) else 1


if __name__ == "__main__":
    sys.exit(main())
