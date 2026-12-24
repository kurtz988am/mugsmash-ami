"""Graphics decoding and a reference renderer for Mug Smashers video memory.

Decodes the two gfx ROM regions exactly as the MAME driver's gfx layouts do
(build/mugsmash.cpp: mugsmash_layout for sprites, mugsmash2_layout for the
tilemaps) and composes a frame from captured video memory the same way
mugsmash_state::screen_update does:
  layer1 (BG, $082000, opaque) -> layer0 (FG, $080000, pen 0 transparent)
  -> sprites 0..1023 in RAM order (pen 0 transparent, later entries on top).

The output of render() is a colour-RAM index image (0x000-0x0FF sprites,
0x100-0x1FF layer0, 0x200-0x2FF layer1) for the visible area 320x240
(screen lines 8..247), so per-layer statistics fall out directly.

Decoded graphics are cached in build/video/gfx_cache.npz (ROM-derived,
never tracked).
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

CACHE = ROOT / "build" / "video" / "gfx_cache.npz"
N_SPR = 0x300000 // 128      # 24576 sprite tiles
N_BG = 0x80000 // 32         # 16384 tilemap tiles
VIS_Y0, VIS_Y1 = 8, 248      # visible screen lines [8, 248)
W, H = 320, 240


def decode_sprites(region: bytes) -> np.ndarray:
    """mugsmash_layout: 4bpp packed, 8 bytes per row, pixel byte order 2,3,0,1,6,7,4,5."""
    a = np.frombuffer(region, dtype=np.uint8).reshape(N_SPR, 16, 8)
    a = a[:, :, [2, 3, 0, 1, 6, 7, 4, 5]]
    hi, lo = a >> 4, a & 15
    return np.stack([hi, lo], axis=-1).reshape(N_SPR, 16, 16).astype(np.uint8)


def decode_bgtiles(region: bytes) -> np.ndarray:
    """mugsmash2_layout: 4 bitplanes in the 4 region quarters (last quarter = MSB),
    32 bytes per tile per plane: bytes 0-15 left 8 px of rows 0-15, 16-31 right 8 px."""
    q = np.frombuffer(region, dtype=np.uint8).reshape(4, N_BG, 2, 16)
    bits = np.unpackbits(q, axis=-1, bitorder="big")       # (4, N, 2, 16*8)
    bits = bits.reshape(4, N_BG, 2, 16, 8).transpose(0, 1, 3, 2, 4).reshape(4, N_BG, 16, 16)
    out = bits[0] | (bits[1] << 1) | (bits[2] << 2) | (bits[3] << 3)
    return out.astype(np.uint8)


def load_gfx(rebuild: bool = False) -> tuple[np.ndarray, np.ndarray]:
    if CACHE.exists() and not rebuild:
        z = np.load(CACHE)
        return z["spr"], z["bg"]
    from roms import load_regions  # tools/roms.py (verifies SHA1s)
    r = load_regions()
    spr = decode_sprites(r["sprites"])
    bg = decode_bgtiles(r["bgtiles"])
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    np.savez(CACHE, spr=spr, bg=bg)
    return spr, bg


def pal_rgb(pal: np.ndarray) -> np.ndarray:
    """xRGB_555 words -> uint32 0xRRGGBB (MAME pal5bit expansion)."""
    p = pal.astype(np.uint32)
    r, g, b = (p >> 10) & 31, (p >> 5) & 31, p & 31
    e = lambda v: (v << 3) | (v >> 2)
    return (e(r) << 16) | (e(g) << 8) | e(b)


class Renderer:
    def __init__(self) -> None:
        self.spr, self.bg = load_gfx()
        # flip variants: index [flip][code]; flip bit0 = x, bit1 = y
        self.bg4 = np.stack([self.bg, self.bg[:, :, ::-1], self.bg[:, ::-1, :], self.bg[:, ::-1, ::-1]])
        self.spr_opaque = (self.spr != 0)
        self.spr_npix = self.spr_opaque.reshape(N_SPR, -1).sum(1)
        self.bg_npix = (self.bg != 0).reshape(N_BG, -1).sum(1)
        self._cache = [None, None]   # (vram bytes, layer image) per layer

    def layer_image(self, which: int, vram: np.ndarray) -> np.ndarray:
        """512x512 colour-index image of tilemap `which` (0 = layer0/FG, 1 = layer1/BG)."""
        key = vram.tobytes()
        c = self._cache[which]
        if c is not None and c[0] == key:
            return c[1]
        attr = vram[0::2]
        code = vram[1::2].astype(np.int64) % N_BG          # MAME: code % elements()
        flip = (attr >> 6) & 3                             # bit6 = flip x, bit7 = flip y
        col = (attr & 15).astype(np.uint16)
        tiles = self.bg4[flip, code]                       # (1024,16,16)
        base = (0x100 + (16 * which + col) * 16).astype(np.uint16)
        img = tiles.astype(np.uint16) + base[:, None, None]
        if which == 0:
            img = np.where(tiles == 0, 0, img)              # 0 marks transparent for layer0
        img = img.reshape(32, 32, 16, 16).transpose(0, 2, 1, 3).reshape(512, 512)
        self._cache[which] = (key, img)
        return img

    @staticmethod
    def window(img: np.ndarray, sx: int, sy: int) -> np.ndarray:
        rows = (np.arange(VIS_Y0, VIS_Y1) + sy) & 511
        cols = (np.arange(W) + sx) & 511
        return img[np.ix_(rows, cols)]

    @staticmethod
    def decode_sprites_ram(spr: np.ndarray) -> dict:
        """Decode sprite RAM (uint16[1024,8]) like draw_sprites(); screen coords (line 0 = top of bitmap)."""
        attr = spr[:, 1].astype(np.int32)
        x = (spr[:, 0] & 0xff).astype(np.int32) + ((attr >> 5) & 1) * 256 - 28
        y = (spr[:, 4] & 0xff).astype(np.int32) + ((attr >> 4) & 1) * 256 - 16
        num = ((spr[:, 3] & 0xff) | ((spr[:, 2] & 0xff) << 8)).astype(np.int64)
        return dict(x=x, y=y, num=num, code=num % N_SPR, attr=attr, col=attr & 15,
                    flipx=(attr >> 7) & 1, bit6=(attr >> 6) & 1)

    @staticmethod
    def visible_mask(s: dict) -> np.ndarray:
        x, y = s["x"], s["y"]
        return (x > -16) & (x < W) & (y + 15 >= VIS_Y0) & (y < VIS_Y1)

    def render(self, v0, v1, spr, scroll, layers=(True, True, True)):
        """Return (index image uint16[240,320], sprite-decode dict, visible mask).
        scroll = (fg_x, fg_y, bg_x, bg_y) as applied by MAME."""
        fx, fy, bx, by = scroll
        out = self.window(self.layer_image(1, v1), bx, by).copy() if layers[0] else np.zeros((H, W), np.uint16)
        if layers[1]:
            fg = self.window(self.layer_image(0, v0), fx, fy)
            out = np.where(fg != 0, fg, out)
        s = self.decode_sprites_ram(spr)
        vis = self.visible_mask(s)
        if layers[2]:
            for i in np.nonzero(vis)[0]:
                self.blit(out, s, i)
        return out, s, vis

    def blit(self, out, s, i):
        x, y = int(s["x"][i]), int(s["y"][i]) - VIS_Y0
        t = self.spr[s["code"][i]]
        if s["flipx"][i]:
            t = t[:, ::-1]
        x0, y0 = max(x, 0), max(y, 0)
        x1, y1 = min(x + 16, W), min(y + 16, H)
        if x0 >= x1 or y0 >= y1:
            return
        tt = t[y0 - y:y1 - y, x0 - x:x1 - x]
        dst = out[y0:y1, x0:x1]
        np.copyto(dst, (tt.astype(np.uint16) + np.uint16(int(s["col"][i]) * 16)), where=tt != 0)

    @staticmethod
    def to_rgb(idx: np.ndarray, pal: np.ndarray) -> np.ndarray:
        rgb = pal_rgb(pal)[idx]
        return np.stack([(rgb >> 16) & 255, (rgb >> 8) & 255, rgb & 255], axis=-1).astype(np.uint8)


if __name__ == "__main__":
    spr, bg = load_gfx(rebuild="--rebuild" in sys.argv)
    print("sprites", spr.shape, "bg", bg.shape, "cache", CACHE)
