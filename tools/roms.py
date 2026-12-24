"""Mug Smashers ROM set: verification and region loading.

The build refuses to proceed unless every ROM image matches the SHA1 recorded
by MAME (src/mame/edevices/mugsmash.cpp). Nothing derived from these images is
ever stored in the repository; everything goes to build/.

ROMs may be supplied either as a directory of loose files or as a MAME-style
mugsmash.zip.
"""
from __future__ import annotations

import hashlib
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RomFile:
    name: str
    size: int
    sha1: str
    region: str
    offset: int
    interleave: bool  # ROM_LOAD16_BYTE: every other byte starting at offset


ROMSET = [
    RomFile("mugs_04.bin", 0x40000, "7b746efe8aaf346e4489118ac2a3fc9929a55b83", "maincpu", 0x00000, True),
    RomFile("mugs_05.bin", 0x40000, "878c0a3754aa728f58044c6a7f243724b718fe1b", "maincpu", 0x00001, True),
    RomFile("mugs_03.bin", 0x10000, "35e1efa4a11c0f9d9db5ee057926e5de29c3a4c1", "audiocpu", 0x00000, False),
    RomFile("mugs_02.bin", 0x20000, "3717ef64876be9ada378b449749918ce9072073a", "oki", 0x00000, False),
    RomFile("mugs_01.bin", 0x20000, "8847530027cf4be03ffbc6d78dee97b459d03a04", "oki", 0x20000, False),
    RomFile("mugs_11.bin", 0x80000, "dd8329ed05a3467844c26d3f89ffb6213aba2034", "sprites", 0x000000, True),
    RomFile("mugs_10.bin", 0x80000, "7ba6d754c08ed5b2be282ffd6a674c3a4aa0e9b2", "sprites", 0x000001, True),
    RomFile("mugs_09.bin", 0x80000, "e5f195c9bee3b92c559d1100c1019473a30ba28e", "sprites", 0x100000, True),
    RomFile("mugs_08.bin", 0x80000, "d1b84a25985acfb7ccb1582ef9ac8267250888c0", "sprites", 0x100001, True),
    RomFile("mugs_07.bin", 0x80000, "8c73c26e8e50e8f2ee3307f5aef23caba90c22eb", "sprites", 0x200000, True),
    RomFile("mugs_06.bin", 0x80000, "d0add24ac974da4636d2631f5590516de0f8df4a", "sprites", 0x200001, True),
    RomFile("mugs_12.bin", 0x80000, "13850c6bcca65bdc782040c470c4966aee19551d", "bgtiles", 0x000000, False),
    RomFile("mugs_13.bin", 0x80000, "077b1a262c54acf74e6ec37702bcfed41bc31000", "bgtiles", 0x080000, False),
    RomFile("mugs_14.bin", 0x80000, "1e33aa7d2b873dd13d5823880c46d3d3e867d6b6", "bgtiles", 0x100000, False),
    RomFile("mugs_15.bin", 0x80000, "c7a0e1b3d90dbbe2588886a27a07a9c336447ae3", "bgtiles", 0x180000, False),
]

REGION_SIZES = {
    "maincpu": 0x80000,
    "audiocpu": 0x10000,
    "oki": 0x40000,
    "sprites": 0x300000,
    "bgtiles": 0x200000,
}

DEFAULT_ROMDIR = Path(__file__).resolve().parent.parent / "arc" / "mugsmash"


class RomError(Exception):
    pass


def _read_all(src: Path) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    if src.is_file() and src.suffix.lower() == ".zip":
        with zipfile.ZipFile(src) as z:
            for info in z.infolist():
                files[Path(info.filename).name.lower()] = z.read(info)
    elif src.is_dir():
        for p in src.iterdir():
            if p.is_file():
                files[p.name.lower()] = p.read_bytes()
    else:
        raise RomError(f"ROM source not found: {src}")
    return files


def verify(src: Path = DEFAULT_ROMDIR) -> dict[str, bytes]:
    """Return {rom name: bytes} for the whole set, or raise RomError."""
    have = _read_all(Path(src))
    by_sha1 = {hashlib.sha1(b).hexdigest(): b for b in have.values()}
    out: dict[str, bytes] = {}
    problems = []
    for rf in ROMSET:
        data = have.get(rf.name)
        if data is None or hashlib.sha1(data).hexdigest() != rf.sha1:
            data = by_sha1.get(rf.sha1)  # accept renamed files with the right content
        if data is None:
            problems.append(f"{rf.name}: missing or bad dump (need SHA1 {rf.sha1})")
        elif len(data) != rf.size:
            problems.append(f"{rf.name}: wrong size {len(data)}")
        else:
            out[rf.name] = data
    if problems:
        raise RomError("ROM verification failed:\n  " + "\n  ".join(problems))
    return out


def load_regions(src: Path = DEFAULT_ROMDIR) -> dict[str, bytes]:
    """Return the MAME memory regions (maincpu, audiocpu, oki, sprites, bgtiles)."""
    roms = verify(src)
    regions = {name: bytearray(size) for name, size in REGION_SIZES.items()}
    for rf in ROMSET:
        data = roms[rf.name]
        reg = regions[rf.region]
        if rf.interleave:
            reg[rf.offset : rf.offset + 2 * len(data) : 2] = data
        else:
            reg[rf.offset : rf.offset + len(data)] = data
    return {k: bytes(v) for k, v in regions.items()}


if __name__ == "__main__":
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_ROMDIR
    try:
        regions = load_regions(src)
    except RomError as e:
        print(e, file=sys.stderr)
        sys.exit(1)
    print(f"OK: all {len(ROMSET)} ROM images verified from {src}")
    for k, v in regions.items():
        print(f"  {k:9s} {len(v):#09x} bytes")
