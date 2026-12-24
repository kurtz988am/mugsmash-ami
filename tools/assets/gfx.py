"""Mug Smashers graphics decoder (sprites + background tiles) and Amiga format helpers.

Decodes the two MAME gfx regions into numpy arrays of pen indices, shape
[ntiles, 16, 16], dtype uint8, values 0..15, exactly as MAME's gfx_element
does for the layouts in src/mame/edevices/mugsmash.cpp:

  sprites  (mugsmash_layout):  16x16, 4bpp packed, 128 bytes/tile, 24576 tiles.
           Per row 8 bytes; pixel x reads nibble (high first) of byte
           [2,3,0,1,6,7,4,5][x // 2]  (MAME xoffsets 16,20,24,28,0,4,8,12,48,...).
           MAME plane 0 = MSB of the pen, so the nibble is the pen directly.
  bgtiles  (mugsmash2_layout): 16x16, 4 planes, one plane per 0x80000 ROM
           (mugs_12 = bit 0 ... mugs_15 = bit 3), 32 bytes/tile/plane,
           bytes 0..15 = left 8 pixels of rows 0..15, bytes 16..31 = right 8.
           16384 tiles.

Nothing here stores ROM data; everything is computed from the user's ROMs
(tools/roms.py verifies them) and written under build/ only.

Palette: colour RAM is 0x300 xRGB555 words. Index = 16*palette + pen with
palette 0..15 sprites, 16..31 layer 0 (front, pen 0 transparent),
32..47 layer 1 (back, opaque).  MAME expands 5-bit -> 8-bit as (v<<3)|(v>>2).
"""
from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import roms  # noqa: E402

N_SPRITES = 0x300000 // 128   # 24576
N_BGTILES = 0x200000 // 128   # 16384 (4 planes x 32 bytes)
SPRITE_PAL_BASE = 0x000       # colour RAM entry of sprite palette 0
FG_PAL_BASE = 0x100           # layer 0 (videoram $080000, transparent pen 0)
BG_PAL_BASE = 0x200           # layer 1 (videoram $082000, opaque)

_SPR_BYTE_ORDER = np.array([2, 3, 0, 1, 6, 7, 4, 5])


def decode_sprites(region: bytes) -> np.ndarray:
    """'sprites' region (0x300000 bytes) -> uint8[N_SPRITES,16,16] pens."""
    a = np.frombuffer(region, dtype=np.uint8)
    n = len(a) // 128
    rows = a[: n * 128].reshape(n, 16, 8)[:, :, _SPR_BYTE_ORDER]
    out = np.empty((n, 16, 16), dtype=np.uint8)
    out[:, :, 0::2] = rows >> 4
    out[:, :, 1::2] = rows & 15
    return out


def decode_bgtiles(region: bytes) -> np.ndarray:
    """'bgtiles' region (0x200000 bytes) -> uint8[N_BGTILES,16,16] pens."""
    a = np.frombuffer(region, dtype=np.uint8)
    plane_size = len(a) // 4
    n = plane_size // 32
    p = a.reshape(4, n, 2, 16)                       # plane(rom), tile, half, row
    bits = np.unpackbits(p[..., None], axis=-1)      # [4,n,2,16,8] MSB first
    bits = bits.transpose(0, 1, 3, 2, 4).reshape(4, n, 16, 16)
    out = np.zeros((n, 16, 16), dtype=np.uint8)
    for k in range(4):                               # ROM k (mugs_12+k) = pen bit k
        out |= bits[k] << k
    return out


@lru_cache(maxsize=2)
def load_tiles(romdir: str | None = None) -> dict[str, np.ndarray]:
    """Verify ROMs and decode both gfx regions. Returns {'sprites':..., 'bgtiles':...}."""
    regs = roms.load_regions(Path(romdir)) if romdir else roms.load_regions()
    return {"sprites": decode_sprites(regs["sprites"]), "bgtiles": decode_bgtiles(regs["bgtiles"])}


# ---------------------------------------------------------------- palettes
def xrgb555_to_rgb(words: np.ndarray) -> np.ndarray:
    """uint16 xRGB555 words -> uint8[...,3] RGB with MAME's 5->8 bit expansion."""
    w = np.asarray(words, dtype=np.uint16)
    r, g, b = (w >> 10) & 31, (w >> 5) & 31, w & 31
    rgb = np.stack([r, g, b], axis=-1).astype(np.uint8)
    return (rgb << 3) | (rgb >> 2)


def palram_words(raw: bytes) -> np.ndarray:
    """Big-endian palette RAM dump ($100000-$1005FF) -> uint16[0x300]."""
    return np.frombuffer(raw, dtype=">u2").astype(np.uint16)


def grey_palette() -> np.ndarray:
    """Fallback 16-entry palette (pen 0 shown as dark magenta)."""
    p = np.array([[i * 17] * 3 for i in range(16)], dtype=np.uint8)
    p[0] = (64, 0, 64)
    return p


# ---------------------------------------------------------------- tile analysis
def flip_variants(t: np.ndarray) -> dict[str, np.ndarray]:
    """Return the 4 flip variants of tiles [...,16,16]."""
    return {"n": t, "x": t[..., :, ::-1], "y": t[..., ::-1, :], "xy": t[..., ::-1, ::-1]}


def tile_keys(tiles: np.ndarray) -> np.ndarray:
    """Hashable byte keys (one bytes object per tile) for exact-duplicate detection."""
    flat = np.ascontiguousarray(tiles.reshape(len(tiles), -1))
    return np.array([r.tobytes() for r in flat], dtype=object)


def canonical_keys(tiles: np.ndarray, flips: tuple[str, ...]) -> np.ndarray:
    """Key = lexicographically smallest of the allowed flip variants."""
    v = flip_variants(tiles)
    keys = [tile_keys(v[f]) for f in ("n",) + tuple(f for f in flips if f != "n")]
    out = keys[0].copy()
    for k in keys[1:]:
        m = k < out
        out[m] = k[m]
    return out


def pen_counts(tiles: np.ndarray) -> np.ndarray:
    """bool[n,16] - which pens each tile uses."""
    n = len(tiles)
    used = np.zeros((n, 16), dtype=bool)
    flat = tiles.reshape(n, -1)
    for p in range(16):
        used[:, p] = (flat == p).any(axis=1)
    return used


# ---------------------------------------------------------------- Amiga formats
def to_planes(tiles: np.ndarray, nplanes: int = 4) -> np.ndarray:
    """Pens -> bitplanes: uint8[n, nplanes, 16 rows, 2 bytes] (plane k = pen bit k)."""
    out = np.empty((len(tiles), nplanes, 16, 2), dtype=np.uint8)
    for k in range(nplanes):
        bits = ((tiles >> k) & 1).astype(np.uint8)          # [n,16,16]
        out[:, k] = np.packbits(bits, axis=-1)                # MSB = leftmost pixel
    return out


def mask_plane(tiles: np.ndarray) -> np.ndarray:
    """Cookie-cut mask (1 = opaque pixel, pen != 0): uint8[n,16,2]."""
    return np.packbits((tiles != 0).astype(np.uint8), axis=-1)


def amiga_blob(tiles: np.ndarray, nplanes: int = 4, mask: bool = False,
               layout: str = "interleaved") -> bytes:
    """Serialise tiles for the Amiga blitter.

    layout 'interleaved': per tile, per row: plane0 word, plane1 word, ... [mask word]
                          (blitter 'interleaved bitmap' BOB format, one blit per tile)
    layout 'sequential' : per tile: plane0 (32 bytes), plane1, ... [mask]
    layout 'chunky'     : per tile 128 bytes, 2 pixels per byte (for comparison only)
    """
    if layout == "chunky":
        t = tiles.reshape(len(tiles), -1)
        return ((t[:, 0::2] << 4) | t[:, 1::2]).astype(np.uint8).tobytes()
    planes = to_planes(tiles, nplanes)
    if mask:
        planes = np.concatenate([planes, mask_plane(tiles)[:, None]], axis=1)
    if layout == "interleaved":
        planes = planes.transpose(0, 2, 1, 3)  # n, row, plane, 2
    elif layout != "sequential":
        raise ValueError(layout)
    return np.ascontiguousarray(planes).tobytes()


# ---------------------------------------------------------------- contact sheets
def contact_sheet(tiles: np.ndarray, palettes: np.ndarray, cols: int = 64,
                  gap: int = 0, mark: np.ndarray | None = None) -> np.ndarray:
    """Render tiles into an RGB grid.

    palettes: uint8[16,3] (one palette for all) or uint8[n,16,3] (per tile).
    mark: optional bool[n]; True tiles get dimmed (e.g. 'never seen in play').
    """
    n = len(tiles)
    rows = (n + cols - 1) // cols
    pal = palettes if palettes.ndim == 3 else np.broadcast_to(palettes, (n, 16, 3))
    rgb = np.take_along_axis(pal[:, None, :, :], tiles.reshape(n, 1, 256, 1).astype(np.intp), axis=2)
    rgb = rgb.reshape(n, 16, 16, 3)
    if mark is not None:
        rgb = rgb.copy()
        rgb[mark] = (rgb[mark].astype(np.uint16) * 2 // 5).astype(np.uint8)
    cell = 16 + gap
    img = np.zeros((rows * cell, cols * cell, 3), dtype=np.uint8)
    img[:] = (40, 40, 40)
    for i in range(n):
        r, c = divmod(i, cols)
        img[r * cell: r * cell + 16, c * cell: c * cell + 16] = rgb[i]
    return img


if __name__ == "__main__":
    t = load_tiles()
    for k, v in t.items():
        print(f"{k:8s} {v.shape} pens max {v.max()}")
