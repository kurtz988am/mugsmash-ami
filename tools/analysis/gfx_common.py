"""Shared helpers for the gfx_* analysis scripts (usage-run loading, used sets, ROM mapping)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "assets"))
import gfx  # noqa: E402,F401

BUILD = ROOT / "build" / "gfx"
USAGE = BUILD / "usage"


def filler_mask(tiles: np.ndarray) -> np.ndarray:
    """Tiles that are a single pen-15 colour = decoded 0xFF bytes = erased EPROM space."""
    flat = tiles.reshape(len(tiles), -1)
    return (flat == 15).all(axis=1)


def blank_mask(tiles: np.ndarray) -> np.ndarray:
    return (tiles.reshape(len(tiles), -1) == 0).all(axis=1)


def sprite_rom(tile: int) -> str:
    """ROM pair holding a sprite tile (region offset tile*128, LOAD16_BYTE pairs of 1 MB)."""
    pair = ["mugs_11/10", "mugs_09/08", "mugs_07/06"][tile * 128 // 0x100000]
    return f"{pair} @0x{(tile * 128 % 0x100000) // 2:05x}"


def bg_rom(tile: int) -> str:
    return f"mugs_12..15 @0x{tile * 32:05x}"


def ranges(idx) -> list[tuple[int, int]]:
    """Sorted ints -> list of inclusive (start, end) runs."""
    idx = sorted(int(i) for i in idx)
    out: list[list[int]] = []
    for i in idx:
        if out and i == out[-1][1] + 1:
            out[-1][1] = i
        else:
            out.append([i, i])
    return [(a, b) for a, b in out]


# ------------------------------------------------------------------ usage runs
class UsageRun:
    """One output directory of tools/mame/lua/gfx_usage.lua."""

    def __init__(self, d: Path):
        self.dir = Path(d)
        self.name = self.dir.name
        self.windows = [json.loads(l) for l in (self.dir / "windows.jsonl").read_text().splitlines() if l.strip()]
        p = self.dir / "pairs.json"
        self.pairs = json.loads(p.read_text()) if p.exists() else None
        self.complete = self.pairs is not None

    def union(self, key: str) -> set[int]:
        s: set[int] = set()
        for w in self.windows:
            s.update(w[key])
        return s

    def palram(self, w: int) -> np.ndarray | None:
        p = self.dir / "palram" / f"w{w:05d}.bin"
        return gfx.palram_words(p.read_bytes()) if p.exists() else None

    def frames(self) -> np.ndarray:
        """frames.csv as a structured array."""
        return np.genfromtxt(self.dir / "frames.csv", delimiter=",", names=True, dtype=np.int64)


def load_runs(names: list[str] | None = None, base: Path = USAGE) -> list[UsageRun]:
    runs = []
    for d in sorted(base.glob("*")):
        if (d / "windows.jsonl").exists() and (names is None or d.name in names):
            runs.append(UsageRun(d))
    return runs


def used_sets(runs: list[UsageRun], sprites: np.ndarray, bgtiles: np.ndarray, vram_all: bool = False) -> dict:
    """Union of tiles seen on screen. Blank (fully transparent) sprite tiles are dropped.

    vram_all=True also counts tilemap cells present in VRAM but not visible.
    Returns dict with 'sprites', 'bg_l0', 'bg_l1', 'bgtiles', 'palettes' (sets).
    """
    blank = set(np.nonzero(blank_mask(sprites))[0].tolist())
    spr, l0, l1, pals = set(), set(), set(), set()
    for r in runs:
        for w in r.windows:
            spr.update(w["spr"])
            l0.update(w["l0"])
            l1.update(w["l1"])
            if vram_all:
                l0.update(w["l0a"])
                l1.update(w["l1a"])
            pals.update(w["sprp"])
            pals.update(16 + p for p in w["l0p"])
            pals.update(32 + p for p in w["l1p"])
    spr -= blank
    return {"sprites": spr, "bg_l0": l0, "bg_l1": l1, "bgtiles": l0 | l1, "palettes": pals}


def write_used_json(path: Path, sets: dict, extra: dict | None = None) -> None:
    obj = {"sprites": sorted(sets["sprites"]), "bgtiles": sorted(sets["bgtiles"]),
           "palettes": sorted(sets["palettes"])}
    if extra:
        obj.update(extra)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj))


def read_used_json(paths: list[Path]) -> dict:
    """Merge shared-format used-tile files {"sprites": [...], "bgtiles": [...], "palettes": [...]}."""
    out = {"sprites": set(), "bgtiles": set(), "palettes": set()}
    for p in paths:
        o = json.loads(Path(p).read_text())
        for k in out:
            out[k].update(int(x) for x in o.get(k, []))
    return out
