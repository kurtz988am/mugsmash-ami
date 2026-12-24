"""Reader for the capture stream written by tools/mame/lua/video_capture.lua.

Record layout (big-endian), one per emulated frame:
  header (struct HDR): magic 'VFR1', frame, write counts (vram0, vram1, palette,
  scroll, sprite), first/last beam line of those writes (-1 = none), raw scroll
  regs 0..3, MAME-effective scroll (fg_x, fg_y, bg_x, bg_y), has_ram flag
  then vram0 (0x1000), vram1 (0x1000), palette (0x600), sprite RAM (0x4000)
  and, if has_ram, work RAM $1C0000-$1CFFFF (0x10000).
The stream is ROM-derived output and lives only under build/.
"""
from __future__ import annotations

import gzip
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import numpy as np

HDR = struct.Struct(">4sIIIIIIhhhhhhhhhhHHHHHHHHB")
SZ_VRAM = 0x1000
SZ_PAL = 0x600
SZ_SPR = 0x4000
SZ_RAM = 0x10000
REGIONS = ("vram0", "vram1", "pal", "scroll", "spr")


@dataclass
class Frame:
    frame: int
    writes: dict          # region -> write count this frame
    vpos: dict            # region -> (first, last) beam line, -1 if none
    regs: tuple           # raw scroll registers 0..3 (last written value)
    scroll: tuple         # (fg_x, fg_y, bg_x, bg_y) as applied by MAME
    vram0: np.ndarray     # uint16[2048] big-endian decoded words (layer0 = FG)
    vram1: np.ndarray     # uint16[2048] (layer1 = BG)
    pal: np.ndarray       # uint16[0x300]
    spr: np.ndarray       # uint16[1024, 8]
    ram: bytes | None     # work RAM $1C0000-$1CFFFF when dumped


def read_capture(path: Path) -> Iterator[Frame]:
    """Yield frames; a truncated stream (run still in progress or killed) just ends."""
    try:
        yield from _read(path)
    except (EOFError, gzip.BadGzipFile, OSError):
        return


def _read(path: Path) -> Iterator[Frame]:
    with gzip.open(path, "rb") as f:
        while True:
            h = f.read(HDR.size)
            if len(h) < HDR.size:
                return
            t = HDR.unpack(h)
            if t[0] != b"VFR1":
                raise ValueError(f"bad record magic at frame after {t[1]}")
            body = f.read(2 * SZ_VRAM + SZ_PAL + SZ_SPR)
            if len(body) < 2 * SZ_VRAM + SZ_PAL + SZ_SPR:
                return  # truncated final record
            ram = None
            if t[25]:
                ram = f.read(SZ_RAM)
                if len(ram) < SZ_RAM:
                    return
            w = np.frombuffer(body, dtype=">u2").astype(np.uint16)
            o = 0
            v0 = w[o:o + 2048]; o += 2048
            v1 = w[o:o + 2048]; o += 2048
            pal = w[o:o + 0x300]; o += 0x300
            spr = w[o:o + 0x2000].reshape(1024, 8)
            yield Frame(
                frame=t[1],
                writes=dict(zip(REGIONS, t[2:7])),
                vpos={r: (t[7 + 2 * i], t[8 + 2 * i]) for i, r in enumerate(REGIONS)},
                regs=tuple(t[17:21]),
                scroll=tuple(t[21:25]),
                vram0=v0, vram1=v1, pal=pal, spr=spr, ram=ram,
            )
