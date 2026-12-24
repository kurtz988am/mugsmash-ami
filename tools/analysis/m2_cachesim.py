#!/usr/bin/env python3
"""M2 render-workload and cache simulator (docs/m2-design.md sections 4, 6, 9 and 10 items 5, 6, 8).

Replays the tick-end snapshots of a workload file (tools/analysis/m2_workload.py) through a model
of the M2 renderer's planner and caches, render by render, and reports per area:
  * composed-object (metasprite) cache, sprite tile cache and composite-cell cache: accesses and
    misses per render, with LRU replacement and with the design's ring allocator, for several
    sizes (section 4.2 and alternatives);
  * the dirty-skip share (object area unchanged in the target buffer since its previous render)
    and the isolated-object share (dirty area drawn with the combined restore and draw);
  * the HUD's redraw cost on scroll renders;
  * the blitter demand and the CPU work of each render, by part.

  run WORKLOAD.npz [--rates 1,2,3,4] [--nbuf 2] [--grouping grid|hudstrip|hudstrip32] [--out DIR]
                   [--jobs N] [--costs COSTS.json] [--start I --end J] [--save-renders]
                   [--caches design|payload|TILES,COMP_UNITS[,CELLS]]
  report DIR [DIR ...]     (Markdown tables from the summaries of earlier runs)
  sweep DIR [DIR ...] [--areas A,B] [--rates 1,3]   (cache-size sweep tables)
  check WORKLOAD.npz [--k K] [--nbuf N] [--start I --end J] [--grouping G] [--costs COSTS.json]
                           (pixel-exact replay of the plans against a reference render)

Rates are given as frames per render k: 1, 2, 3, 4 = 50, 25, 16.7, 12.5 Hz. Render n uses snapshot
n*k and draws into buffer n % nbuf, so a buffer's previous render is nbuf*k ticks older.
--costs takes a preset (design, minimal, step1, step2: COST_PRESETS) or a JSON object of Costs fields:
measured unit costs, and the planner choice ({"planner": "minimal"} or {"union_restore": true}); a value
may carry its provenance ({"value": 43.1, "status": "measured", "source": "..."}), and "preset": NAME
starts from a preset. --cost NAME=VALUE overrides one field (repeatable). Per-block idle (gap_draw,
gap_restore, gap_cell, gap_col, gap_comp) and the CPU of chain writing (chain_obj_cpu, chain_block_cpu)
and of the front-end per piece (fe_per_piece) default to the step-1 model (one gap, chain writing inside
the front-end), so the step-1 results reproduce. Preset step2 = step1 plus the CPU costs measured on
target in step 2 (m2-design 9.5; emulated A1200). --caches design|payload|TILES,COMP_UNITS[,CELLS] sets
the cache sizes of the main instance (CACHE_SIZES; default design = the map's 1,024 tiles, 88 KB, 512
cells; payload = the M2 payload's 768 tiles and 357 units of 160 bytes); an M2 build report
(tools/build/m2.py OUT.json) gives that build's own sizes (its renderer_caches).

Planner model (one render into buffer B). All coordinates are bitmap = world coordinates (screen x
+ the unwrapped BG X), so static world objects keep their position while the screen scrolls. The
buffer is kept exact over the whole 16-px word columns the window touches (blits work on words),
so draws, restores and the coverage raster are clipped to those columns, not to the visible pixels.
  1. Clean background (vs the previous render): every cell of a column that entered the window and
     every cell whose VRAM entry (either layer) changed is placed from the cell cache (miss: CPU
     compose). Cell key = (BG attr, BG tile, FG attr, FG tile); a fully transparent FG tile counts
     as no FG.
  2. Buffer B (vs B's previous render): one AD column copy per entered column, one cell copy per
     changed cell (a column copy instead when cheaper). These areas are restored.
  3. Objects are matched with B's old list by (signature, palette, bitmap position). New objects
     without a match are dirty, and so are matched objects whose order against an overlapping
     matched object changed. A change of the BG Y scroll repaints the buffer (vertical modes are
     M7 work). Each object has a pixel box and a blit rectangle (W + 1 words from its first word),
     which is what a combined restore and draw rewrites.
  4. planner "design" (section 4.5 as written): to a fixed point, any object whose pixels meet a
     dirty area (old rectangles of vanished objects in whole words, blit rectangles of dirty
     objects, the areas of step 2) becomes dirty. Dirty objects whose blit rectangles overlap form
     clusters; a cluster's union box is restored once (AD) and joins the dirty areas; with
     union_restore the exact word union of the members' blit rectangles is restored instead. A
     dirty object alone in its cluster is isolated: combined restore and draw (C reads the clean
     background). Old rectangles not covered by these restores or by step 2 are restored as the
     old-minus-new strips.
     planner "minimal": only stale areas are restored (vanished objects' old rectangles in whole
     words, and step 2). Dirty: objects whose pixels meet a restored area and, in draw order,
     every object above a dirty object that overlaps it. A dirty object whose blit rectangle meets
     no other object's blit rectangle is drawn with the combined restore and draw; all others are
     drawn with C = screen over the old picture. Exact by the same argument ("over" is idempotent
     when every object above a redrawn one is redrawn too).
     Both planners are checked pixel-exact by the check command.
  5. Draw: 8 per-plane blits of W+1 words x H lines per object (design 4.3).
  6. Caches: a drawn object of one piece reads the tile cache; a drawn object of several pieces
     reads the composed cache, and on a miss is composed from the tile cache (one AD blit per piece,
     or 5 masked row blits per piece for masked HUD strips; tile misses are decoded on the CPU).
     The composed cache uses the design's ring allocator (pins: objects of the current render and
     of the renders still shown or held in the other buffers); the sweep also runs LRU.
Costs (CCK, defaults from the design; the per-word rates are measured on the emulated A1200, the
rest are estimates until the M2 step-1 spikes measure them, see Costs): draw 4 x 4.05 + 4 x 3.0 =
28.2 per word column and line, restore 8 x 2 = 16, 50 of blitter idle per blit, a placed cell
256 + 50, a column copy 1,920 x 2 + 50, a composed piece 160 + 50 (masked strip piece 865), a tile
decode 1,000 CPU, a cell compose 2,000 CPU, a front-end 15,000 CPU and a fixed 2,000 blitter per
render (chain end and markers).

Outputs (under the --out directory, which must be in build/): summary_k<k>.json per rate and, with
--save-renders, renders_k<k>.npz (one row per render, columns REC_FIELDS).
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import sys
import time
from collections import OrderedDict
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from m2_workload import AREA_NAMES, KIND_HUD, WIN_H, WIN_W, Workload  # noqa: E402

ROOT = HERE.parents[1]


@dataclass
class Costs:
    """Cost constants in CCK. abcd/acd/ad measured (emulated A1200, design 1.1); the rest est. unless a
    preset or --costs file says otherwise (COST_PRESETS, load_costs). Fields left at None fall back
    to the field named in the comment, so the step-1 defaults reproduce exactly."""
    abcd: float = 4.05
    acd: float = 3.0
    ad: float = 2.0
    gap: float = 50.0            # blitter idle per chain block (est. from 78 CCK per 17-instruction block)
    gap_draw: float | None = None     # idle per object plane blit (8 per drawn object); None: gap
    gap_restore: float | None = None  # idle per restore block; None: gap
    gap_cell: float | None = None     # idle per cell block (clean background, buffer cell copies); None: gap
    gap_col: float | None = None      # idle per column copy block; None: gap
    gap_comp: float | None = None     # idle per composition block (one per composed piece); None: gap
    cell_words: int = 128        # 16 lines x 8 plane rows
    col_words: int = 1920        # 240 lines x 8 plane rows
    piece_words: int = 80        # composition: 16 lines x 5 rows (4 planes + mask)
    masked_piece: float = 4 * (32 * 4.05 + 50) + (32 * 3.0 + 50)   # strip composition: 5 masked row blits
    tile_decode_cpu: float = 1000.0
    cell_compose_cpu: float = 2000.0
    front_end_cpu: float = 15000.0    # per render: parse, group, plan (and, in step 1, chain writing)
    chain_obj_cpu: float = 0.0        # CPU writing one drawn object's 8 blocks (0: inside front_end_cpu)
    chain_block_cpu: float = 0.0      # CPU writing one other block: restore, cell, column, compose
    fe_per_piece: float = 0.0         # front-end CPU per piece of the snapshot (0: inside front_end_cpu)
    fixed: float = 2000.0
    draw_extra_word: bool = True  # W+1 words per draw blit (design 4.3), also at shift 0
    union_restore: bool = False   # clusters: restore the word-raster union of the blit rects, not the box
    planner: str = "design"       # "design" (section 4.5) or "minimal" (restore only stale areas)

    @property
    def draw_wl(self) -> float:
        return 4 * self.abcd + 4 * self.acd

    @property
    def rest_wl(self) -> float:
        return 8 * self.ad

    def g(self, kind: str) -> float:
        """Blitter idle of one block of a kind (draw, restore, cell, col, comp)."""
        v = getattr(self, f"gap_{kind}")
        return self.gap if v is None else v


# Unit-cost presets (--costs NAME). Each value is (value, status, source); status "measured" =
# emulated A1200 (PUAE), "est." = estimate. "design" = the defaults above (step 1 used them with
# planner "minimal" for the recommended configuration: preset "step1").
_STEP1_MEASURED = {
    "planner": ("minimal", "design", "m2-design 4.5: the minimal planner"),
    # blitter idle per block = 5.09 x copper instructions + 4.37 CCK (spike B, 20 points)
    "gap_draw": (43.1, "measured", "spike B: 340-350 CCK of idle per 8-plane object (60-62 instructions, low-word "
                                   "rule) / 8 blits"),
    "gap_restore": (40.0, "measured", "spike B: 7-instruction AD block, 5.09 x 7 + 4.37"),
    "gap_cell": (40.0, "measured", "spike B: 7-instruction AD block"),
    "gap_col": (40.0, "measured", "spike B: 7-instruction AD block"),
    "gap_comp": (40.0, "est.", "a 7-instruction AD block like the restore block (bq_compose: A, D pointers, size)"),
    # chain writing (spike B, template long writes, display window, blitter idle)
    "chain_obj_cpu": (469.0, "measured", "spike B: complete object writer 402-536 CCK per object (mid value)"),
    "chain_block_cpu": (22.6, "measured", "spike B: 7-instruction block 21.3 (restore) - 23.9 (later plane)"),
    # the step-1 front-end estimate (15k) included chain writing; chain writing is now counted per block, so
    # the rest (parse, group, plan) keeps the estimate's remainder at the model's p50 render (full2 gameplay,
    # minimal planner, 16.7 Hz: 7 drawn objects, 24 other blocks): 15,000 - 7 x 469 - 24 x 22.6
    "front_end_cpu": (11170.0, "est.", "15k step-1 estimate minus the measured chain writing of the p50 render "
                                       "(7 drawn objects, 24 other blocks)"),
}
# Step 2 (m2-design 9.5, m2.md 4.4): the CPU costs measured on target with the integrated M2 build
# (emulated A1200, chip RAM only, sequential mode, suspended planning on). A least-squares fit over
# 2,410 gameplay renders of m1_stage1 (vbl 760-4,360) and m2_stage1_long (549-11,100) of
# RL_FECCK - RL_DECCCK - RL_CELLCCK = front_end_cpu + fe_per_piece x pieces + chain_obj_cpu x drawn
# objects (world + HUD strips) + chain_block_cpu x other blocks (R^2 0.895); decode and compose = the
# sums of RL_DECCCK / RL_CELLCCK over the tile / cell misses. m2_budget.py fit re-derives these from
# m2run.py run directories. The blitter idle per block stays at step 1's values (T2 measured 24-40 CCK
# per block in blittest E5/E7, inside the step-1 range; the stage-1 rate moves by at most 2.1 % between
# 30 and 80, design 9.1).
_STEP2_T6 = ("T6 fit (m2.md 4.4; m2_budget.py fit): 2,410 on-target gameplay renders of m1_stage1 and "
             "m2_stage1_long, emulated A1200, with the render CPU clock r_cpu")
# T6 (integration, final): refitted on the integrated build. Decode and cell composition are now
# timed with r_cpu (m2api.i), which leaves out the ticks that ran while a planning was suspended;
# with r_now (the first fit: 46,617 + 298 / piece + 5,280 / object + 349 / block, decode 3,740,
# cell 8,117) they had counted those ticks, which the constant term then lost.
_STEP2_MEASURED = {
    **_STEP1_MEASURED,
    "front_end_cpu": (34460.0, "measured", _STEP2_T6 + ", constant term"),
    "fe_per_piece": (390.7, "measured", _STEP2_T6 + ", per snapshot piece"),
    "chain_obj_cpu": (5795.0, "measured", _STEP2_T6 + ", per drawn object: chain writing plus the planning "
                                          "work that scales with drawn objects"),
    "chain_block_cpu": (467.2, "measured", _STEP2_T6 + ", per other chain block (restore, compose, cell, column)"),
    "tile_decode_cpu": (2854.0, "measured", "T6: sum RL_DECCCK / sum RL_TMISS over the same renders"),
    "cell_compose_cpu": (6387.0, "measured", "T6: sum RL_CELLCCK / sum RL_CMISS over the same renders"),
}
COST_PRESETS = {
    "design": {},
    "minimal": {"planner": ("minimal", "design", "m2-design 4.5")},
    "step1": _STEP1_MEASURED,
    "step2": _STEP2_MEASURED,
}


def load_costs(spec: str | None = None, overrides: list[str] | None = None) -> tuple[dict, dict]:
    """--costs (a preset name or a JSON file) plus --cost K=V overrides -> (Costs fields, provenance).
    A JSON value is a number (or string/bool), or {"value": v, "status": "measured|est.", "source": "..."};
    a JSON file may name a base preset with "preset": NAME. Returns (fields for Costs(**fields),
    {field: {"value", "status", "source"}} for every field that differs from the defaults)."""
    fields: dict = {}
    prov: dict = {}

    def put(k, v, status="given", source=""):
        if k not in Costs.__dataclass_fields__:
            raise SystemExit(f"--costs: unknown cost field {k!r} (fields: {', '.join(Costs.__dataclass_fields__)})")
        fields[k] = v
        prov[k] = {"value": v, "status": status, "source": source}

    def apply(d: dict, label: str):
        if "preset" in d:
            apply({k: {"value": v[0], "status": v[1], "source": v[2]} for k, v in COST_PRESETS[d["preset"]].items()},
                  f"preset {d['preset']}")
        for k, v in d.items():
            if k == "preset" or k.startswith("_"):      # "_..." keys: metadata (m2_budget.py fit writes "_fit")
                continue
            if isinstance(v, dict):
                put(k, v["value"], v.get("status", "given"), v.get("source", label))
            else:
                put(k, v, "given", label)

    if spec:
        if spec in COST_PRESETS:
            apply({"preset": spec}, spec)
        else:
            apply(json.loads(Path(spec).read_text()), spec)
    for o in overrides or []:
        k, _, v = o.partition("=")
        k = k.strip()
        if not _:
            raise SystemExit(f"--cost {o}: expected NAME=VALUE")
        try:
            val = json.loads(v)
        except json.JSONDecodeError:
            val = v
        if isinstance(val, dict):
            put(k, val["value"], val.get("status", "given"), val.get("source", "--cost"))
        else:
            put(k, val, "given", "--cost")
    return fields, prov


DEFAULT_COMP_KB = 88
DEFAULT_TILES = 1024
DEFAULT_CELLS = 512
# Cache sizes (RenderSim tiles, comp_bytes, cells). "design": the map's sizes (m2-design 4.2, 4.4; the
# default). "payload": what the M2 payload actually has in its default placement (spr-renderer.md 7:
# T3's CPU-only data takes room from TCACHE/OCACHE, so 768 tile entries and a 357-unit composed ring of
# 160-byte units; pf.s keeps 512 cells).
CACHE_SIZES = {
    "design": {"tiles": DEFAULT_TILES, "comp_bytes": DEFAULT_COMP_KB * 1024, "cells": DEFAULT_CELLS},
    "payload": {"tiles": 768, "comp_bytes": 357 * 160, "cells": 512},
}


def cache_sizes(spec: str | None) -> dict:
    """--caches: a CACHE_SIZES name, TILES,COMP_UNITS[,CELLS] (composed units of 160 bytes), or an
    M2 build report (tools/build/m2.py OUT.json) whose renderer_caches holds the payload's sizes."""
    if not spec:
        return dict(CACHE_SIZES["design"])
    if spec in CACHE_SIZES:
        return dict(CACHE_SIZES[spec])
    if spec.endswith(".json") and Path(spec).exists():
        rc = json.loads(Path(spec).read_text()).get("renderer_caches")
        if not rc:
            raise SystemExit(f"--caches {spec}: no renderer_caches in this build report (stub sprite module?)")
        return {"tiles": int(rc["tiles"]), "comp_bytes": int(rc["comp_bytes"]), "cells": int(rc["cells"])}
    try:
        v = [int(x) for x in spec.split(",")]
    except ValueError:
        v = []
    if len(v) not in (2, 3) or min(v) <= 0:
        raise SystemExit(f"--caches {spec}: expected {' or '.join(CACHE_SIZES)} or TILES,COMP_UNITS[,CELLS]")
    return {"tiles": v[0], "comp_bytes": v[1] * 160, "cells": v[2] if len(v) == 3 else DEFAULT_CELLS}
COMP_SWEEP_KB = (32, 48, 64, 88, 128, 176, 256)
TILE_SWEEP = (256, 512, 768, 1024, 1536, 2048)
CELL_SWEEP = (128, 256, 512, 1024)
UNIT_BYTES = 160                 # 16x16 px x (4 planes + mask)


# ------------------------------------------------------------------------------------------------ caches
class LRU:
    """Byte- or entry-bounded LRU; keys used in the current render are pinned (no reuse inside a
    render, design 5). touch() refreshes a present key without inserting."""

    def __init__(self, capacity: int) -> None:
        self.cap = capacity
        self.d: OrderedDict = OrderedDict()
        self.used = 0
        self.pinned: set = set()
        self.access = self.miss = self.overflow = 0

    def begin(self, keep: set) -> None:
        self.pinned = set()

    def touch(self, key) -> None:
        if key in self.d:
            self.d.move_to_end(key)

    def get(self, key, size: int = 1) -> bool:
        """True on a hit. On a miss the key is inserted (evicting unpinned LRU entries)."""
        self.access += 1
        self.pinned.add(key)
        if key in self.d:
            self.d.move_to_end(key)
            return True
        self.miss += 1
        if size > self.cap:
            self.overflow += 1
            return False
        while self.used + size > self.cap:
            k0 = next(iter(self.d))
            if k0 in self.pinned:
                self.overflow += 1          # everything left is in use by this render
                return False
            self.used -= self.d.pop(k0)
        self.d[key] = size
        self.used += size
        return False


class Ring:
    """The design's composed-cache allocator: contiguous slots allocated at a moving head; entries
    in the way are evicted unless pinned (used by this render or still shown in a display buffer),
    in which case the head skips past them."""

    def __init__(self, capacity: int) -> None:
        self.cap = capacity
        self.items: dict = {}           # key -> (start, size)
        self.order: list = []           # (start, key) sorted by start
        self.head = 0
        self.pinned: set = set()
        self.keep: set = set()
        self.access = self.miss = self.overflow = 0

    def begin(self, keep: set) -> None:
        self.pinned = set()
        self.keep = keep

    def touch(self, key) -> None:
        pass

    def _evict_range(self, a: int, b: int):
        """Keys overlapping [a, b); None if a pinned one is in the way (returns its end)."""
        hit = []
        for s, k in self.order:
            if s >= b:
                break
            e = s + self.items[k][1]
            if e > a:
                if k in self.pinned or k in self.keep:
                    return None, e
                hit.append(k)
        return hit, 0

    def get(self, key, size: int = 1) -> bool:
        self.access += 1
        self.pinned.add(key)
        if key in self.items:
            return True
        self.miss += 1
        if size > self.cap:
            self.overflow += 1
            return False
        tries = 0
        while True:
            if self.head + size > self.cap:
                self.head = 0
            hit, skip_to = self._evict_range(self.head, self.head + size)
            if hit is not None:
                break
            self.head = skip_to
            tries += 1
            if tries > 4 * len(self.order) + 4:
                self.overflow += 1
                return False
        for k in hit:
            s, _ = self.items.pop(k)
            self.order.remove((s, k))
        self.items[key] = (self.head, size)
        self.order.append((self.head, key))
        self.order.sort()
        self.head += size
        return False


# ------------------------------------------------------------------------------------------------ geometry
def overlap(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def clip(r, x0, x1):
    return (max(r[0], x0), max(r[1], 0), min(r[2], x1), min(r[3], WIN_H))


def wl(r) -> int:
    """Word columns x lines of the bitmap rectangle r (bitmap x is world x; words at 16-px steps)."""
    if r[2] <= r[0] or r[3] <= r[1]:
        return 0
    return ((r[2] - 1) // 16 - r[0] // 16 + 1) * (r[3] - r[1])


REC_FIELDS = (
    "i", "d6", "d5", "pl", "gameplay", "scroll", "vrebuild",
    "w_obj", "w_dirty_obj", "w_full", "w_dirty", "w_iso", "w_unch_raw", "w_draw", "w_rest", "w_blits",
    "h_obj", "h_dirty_obj", "h_full", "h_dirty", "h_draw", "h_rest", "h_blits",
    "cb_cells", "cb_cck", "cols", "cells", "pf_cck",
    "comp_acc", "comp_miss", "comp_pieces", "comp_masked", "comp_cck", "tile_acc", "tile_miss", "cell_acc", "cell_miss",
    "blit_cck", "cpu_cck")


@dataclass
class BufState:
    i: int = -1
    wx: int = 0
    bgy: int = -1
    objs: list = field(default_factory=list)      # (key, rect, kind)


class RenderSim:
    """Planner + caches. render(i) plans one render of snapshot i into the next buffer and returns
    a record (dict over REC_FIELDS). Snapshots must be rendered in increasing order."""

    def __init__(self, W: Workload, nbuf: int = 2, costs: Costs | None = None, comp_kb: int = DEFAULT_COMP_KB,
                 tiles: int = DEFAULT_TILES, cells: int = DEFAULT_CELLS, policy: str = "ring",
                 sweep: bool = False, comp_bytes: int | None = None) -> None:
        self.W, self.nbuf, self.C = W, nbuf, costs or Costs()
        mk = Ring if policy == "ring" else LRU
        self.comp = mk(comp_bytes if comp_bytes else comp_kb * 1024)     # comp_bytes overrides comp_kb
        self.tile = LRU(tiles)
        self.cell = LRU(cells)
        self.bufs = [BufState() for _ in range(nbuf)]
        self.n = 0
        self.cb = BufState()              # clean background: window at the previous render
        self.v = [W.vram0_init.reshape(1024, 2).astype(np.int64).copy(), W.vram1_init.reshape(1024, 2).astype(np.int64).copy()]
        self.v_i = 0
        self.hist: list = []              # object key sets of the last nbuf renders (ring pins)
        self.sweep = sweep
        self.trace = None                 # list: per-render operations for the pixel checker
        self.l1 = False                   # spr.s SPR_L1: matched objects redrawn only over what changed
        if sweep:
            # extra instances: composed sizes (each with its own 1,024-tile cache), tile sizes fed
            # by the default composed cache's stream, cell sizes
            self.sw_comp = {(p, kb): ((Ring if p == "ring" else LRU)(kb * 1024), LRU(DEFAULT_TILES))
                            for p in ("ring", "lru") for kb in COMP_SWEEP_KB}
            self.sw_tile = {t: LRU(t) for t in TILE_SWEEP}
            self.sw_cell = {c: LRU(c) for c in CELL_SWEEP}
        from m2_workload import blank_flags
        _, self.bg_npix = blank_flags()

    # -------------------------------------------------------------------------------- VRAM
    def _advance(self, i: int) -> None:
        W = self.W
        for j in range(self.v_i + 1, i + 1):
            s = W.events(j)
            for L, e, a, c in zip(W.ev_layer[s], W.ev_ent[s], W.ev_attr[s], W.ev_code[s]):
                self.v[L][e, 0] = a
                self.v[L][e, 1] = c
        self.v_i = max(self.v_i, i)

    def _changed(self, i0: int, i1: int) -> set:
        """Map entries (row*32+col) changed in either layer in snapshots (i0, i1]."""
        W = self.W
        if i0 < 0:
            return set()
        a, b = int(W.ev_start[i0 + 1]), int(W.ev_start[i1 + 1])
        return set(W.ev_ent[a:b].tolist())

    def _cell_key(self, e: int) -> int:
        bga, bgc = self.v[1][e]
        fga, fgc = self.v[0][e]
        if self.bg_npix[int(fgc) % len(self.bg_npix)] == 0:
            fga = fgc = 0
        return (int(bga) << 48) | (int(bgc) << 32) | (int(fga) << 16) | int(fgc)

    # -------------------------------------------------------------------------------- render
    def render(self, i: int) -> dict:
        W, C = self.W, self.C
        self._advance(i)
        wx, bgy = int(W.wx[i]), int(W.bgy[i])
        c0, c1 = wx // 16, (wx + WIN_W - 1) // 16
        # the buffer is kept exact over whole word columns c0..c1 (blits work on words); draws,
        # restores and the raster are clipped to that range, not to the visible pixels
        x0, x1 = 16 * c0, 16 * (c1 + 1)
        ry = 8 + bgy
        r0, r1 = ry // 16, (ry + WIN_H - 1) // 16
        rows = range(r0, r1 + 1)
        cols_now = set(range(c0, c1 + 1))
        rec = dict.fromkeys(REC_FIELDS, 0)
        rec.update(i=i, d6=int(W.d6[i]), d5=int(W.d5[i]), pl=int(W.pl[i]))

        def cell_rect(Cc, R):
            return (16 * Cc, 16 * R - ry, 16 * Cc + 16, 16 * R - ry + 16)

        # ---- 1. clean background
        cb = self.cb
        if cb.i < 0 or cb.bgy != bgy:
            new_cols_cb = cols_now
            chg_cb = set()
        else:
            new_cols_cb = cols_now - set(range(cb.wx // 16, (cb.wx + WIN_W - 1) // 16 + 1))
            chg_cb = self._changed(cb.i, i)
        need = [(Cc, R) for Cc in new_cols_cb for R in rows]
        old_cols = cols_now - new_cols_cb
        for e in chg_cb:
            row, col = e >> 5, e & 31
            for Cc in old_cols:
                if Cc & 31 == col:
                    for R in rows:
                        if R & 31 == row:
                            need.append((Cc, R))
        self.cell.begin(set())
        if self.sweep:
            for c in self.sw_cell.values():
                c.begin(set())
        cm0 = self.cell.miss
        if self.trace is not None:
            self.trace.clear()
            self.trace.append(("buf", self.n % self.nbuf, i, wx, ry))
        for (Cc, R) in need:
            key = self._cell_key(((R & 31) << 5) | (Cc & 31))
            self.cell.get(key)
            if self.trace is not None:
                self.trace.append(("cb", Cc, R))
            if self.sweep:
                for c in self.sw_cell.values():
                    c.get(key)
        rec["cb_cells"] = len(need)
        rec["cell_acc"] = len(need)
        rec["cb_cck"] = len(need) * (C.cell_words * C.ad + C.g("cell"))
        self.cb = BufState(i=i, wx=wx, bgy=bgy)

        # ---- 2. buffer B: columns and cells
        b = self.n % self.nbuf
        B = self.bufs[b]
        full = B.i < 0 or B.bgy != bgy
        rec["vrebuild"] = int(B.i >= 0 and B.bgy != bgy)
        rec["scroll"] = int(B.i >= 0 and B.wx != wx)
        covered = []                               # rectangles restored by playfield copies
        if full:
            new_cols = cols_now
            chg = set()
        else:
            new_cols = cols_now - set(range(B.wx // 16, (B.wx + WIN_W - 1) // 16 + 1))
            chg = self._changed(B.i, i)
        pf = 0.0
        for Cc in new_cols:
            covered.append((16 * Cc, 0, 16 * Cc + 16, WIN_H))
        pf += len(new_cols) * (C.col_words * C.ad + C.g("col"))
        pf_ops = [("col", Cc) for Cc in new_cols]
        per_col: dict = {}
        for e in chg:
            row, col = e >> 5, e & 31
            for Cc in cols_now - new_cols:
                if Cc & 31 == col:
                    for R in rows:
                        if R & 31 == row:
                            per_col.setdefault(Cc, []).append(R)
        ncells = 0
        for Cc, Rs in per_col.items():
            cost_cells = len(Rs) * (C.cell_words * C.ad + C.g("cell"))
            cost_col = C.col_words * C.ad + C.g("col")
            if cost_cells < cost_col:
                pf += cost_cells
                ncells += len(Rs)
                covered.extend(cell_rect(Cc, R) for R in Rs)
                pf_ops.extend(("cell", Cc, R) for R in Rs)
            else:
                pf += cost_col
                covered.append((16 * Cc, 0, 16 * Cc + 16, WIN_H))
                pf_ops.append(("col", Cc))
        rec["cols"], rec["cells"], rec["pf_cck"] = len(new_cols), ncells, pf
        if self.trace is not None:
            self.trace.extend(pf_ops)

        # ---- 3. objects and matching
        wc0 = x0 // 16
        nwc = (x1 - 1) // 16 - wc0 + 1
        objs = []
        for o in W.objects(i):
            bx, by = wx + int(W.ob_x[o]), int(W.ob_y[o])
            pr = clip((bx, by, bx + int(W.ob_wpx[o]), by + int(W.ob_hpx[o])), x0, x1)
            # blit rectangle: W + 1 words from the box's first word (what a combined restore rewrites)
            nw = self._draw_words(pr, bx)
            w0 = pr[0] // 16
            br = (max(16 * w0, 16 * wc0), pr[1], min(16 * (w0 + nw), 16 * (wc0 + nwc)), pr[3]) if nw else pr
            key = (int(W.ob_sig[o]), int(W.ob_col[o]), bx, by)
            objs.append((key, pr, int(W.ob_kind[o]), o, br))
        n = len(objs)
        dirty = [False] * n
        old_by_key: dict = {}
        if not full:
            for j, (key, r, kind) in enumerate(B.objs):
                old_by_key.setdefault(key, []).append(j)
        match = [-1] * n
        for k, ob in enumerate(objs):
            lst = old_by_key.get(ob[0])
            if lst:
                match[k] = lst.pop(0)
            else:
                dirty[k] = True
        vanished = [B.objs[j] for lst in old_by_key.values() for j in lst] if not full else []
        # unchanged area before propagation (raw) for the world objects
        for k, ob in enumerate(objs):
            if match[k] >= 0 and ob[2] != KIND_HUD:
                rec["w_unch_raw"] += self._draw_wl(ob[1], ob[0][2])
        # order changes among overlapping matched objects
        mk = [k for k in range(n) if match[k] >= 0]
        for a_ in range(len(mk)):
            ka = mk[a_]
            for b_ in range(a_ + 1, len(mk)):
                kb = mk[b_]
                if match[ka] > match[kb] and overlap(objs[ka][1], objs[kb][1]):
                    dirty[ka] = dirty[kb] = True
        if full:
            dirty = [True] * n
        whole = list(dirty)
        regs = None
        valid = [ob[1][2] > ob[1][0] and ob[1][3] > ob[1][1] for ob in objs]
        if C.planner == "minimal":
            # restore only what is stale (vanished objects' old rectangles, whole words, and the
            # playfield copies); redraw objects whose pixels meet a restored area and, in draw
            # order, every object above a redrawn object that overlaps it; new rectangles are
            # never restored except by the combined restore and draw of an isolated object
            tr = self.trace
            cov = np.zeros((WIN_H, nwc), dtype=bool)

            def paint(arr, r):
                if r[2] <= r[0] or r[3] <= r[1]:
                    return
                a0 = max(r[0] // 16 - wc0, 0)
                a1 = min((r[2] - 1) // 16 - wc0 + 1, nwc)
                arr[max(r[1], 0):min(r[3], WIN_H), a0:a1] = True
            stale = [clip((r[0] // 16 * 16, r[1], ((r[2] - 1) // 16 + 1) * 16, r[3]), x0, x1)
                     for (_, r, _) in vanished if r[2] > r[0]]
            areas = stale + covered
            for k in range(n):
                if not dirty[k] and valid[k]:
                    r = objs[k][1]
                    for d in areas:
                        if overlap(r, d):
                            dirty[k] = True
                            break
            for k in range(n):
                if not dirty[k] and valid[k]:
                    r = objs[k][1]
                    for m_ in range(k):
                        if dirty[m_] and valid[m_] and overlap(objs[m_][1], r):
                            dirty[k] = True
                            break
            iso = set()
            for k in range(n):
                if dirty[k] and valid[k]:
                    bk = objs[k][4]
                    if not any(j != k and valid[j] and overlap(bk, objs[j][4]) for j in range(n)):
                        iso.add(k)
            if self.l1:
                # spr.s spr_l1 (SPR_L1): in draw order, a whole-dirty object, an iso object or a HUD strip is
                # drawn whole when dirty; any other object only over box & bbox(the areas meeting its box,
                # the earlier drawn regions meeting it), in whole words, or not at all
                regs = [None] * n
                for k in range(n):
                    if not valid[k]:
                        continue
                    if whole[k] or k in iso or objs[k][2] == KIND_HUD:
                        if dirty[k]:
                            regs[k] = objs[k][4]
                        continue
                    box = objs[k][1]
                    parts = [d for d in areas if overlap(box, d)] + [regs[m_] for m_ in range(k)
                                                                    if regs[m_] is not None and overlap(regs[m_], box)]
                    if not parts:
                        continue
                    u0 = max(min(p_[0] for p_ in parts), box[0])
                    u1 = min(max(p_[2] for p_ in parts), box[2])
                    v0 = max(min(p_[1] for p_ in parts), box[1])
                    v1 = min(max(p_[3] for p_ in parts), box[3])
                    br_ = objs[k][4]
                    regs[k] = (max(u0 // 16 * 16, br_[0]), v0, min(((u1 - 1) // 16 + 1) * 16, br_[2]), v1)
                dirty = [regs[k] is not None for k in range(n)]
            for r in covered:
                paint(cov, clip(r, x0, x1))
            for k in iso:
                paint(cov, objs[k][4])
            need = np.zeros_like(cov)
            kinds = np.zeros_like(cov)
            for (key, r, kind) in vanished:
                rr = clip(r, x0, x1)
                paint(need, rr)
                if kind == KIND_HUD:
                    paint(kinds, rr)
            m = need & ~cov
            nwm = int(m.sum())
            if nwm:
                rows_sig = [m[y].tobytes() for y in range(WIN_H)]
                nblit = sum(1 for y in range(WIN_H) if m[y].any() and (y == 0 or rows_sig[y] != rows_sig[y - 1]))
                nh = int((m & kinds).sum())
                rec["h_rest"] += nh * C.rest_wl
                rec["w_rest"] += (nwm - nh) * C.rest_wl + nblit * C.g("restore")
                rec["w_blits"] += nblit
                cov |= m
                if tr is not None:
                    tr.append(("restmask", wc0, m))
        else:
            # dirty areas are what the blits actually rewrite: whole words
            dz = ([(r[0] // 16 * 16, r[1], ((r[2] - 1) // 16 + 1) * 16, r[3]) for (_, r, _) in vanished if r[2] > r[0]]
                  + covered + [objs[k][4] for k in range(n) if dirty[k] and valid[k]])

            def propagate(areas):
                """Unchanged objects whose pixels meet a dirty area become dirty (their blit rect joins)."""
                grew = False
                changed = True
                while changed:
                    changed = False
                    for k in range(n):
                        if not dirty[k] and valid[k]:
                            r = objs[k][1]
                            for d in areas:
                                if overlap(r, d):
                                    dirty[k] = True
                                    areas.append(objs[k][4])
                                    changed = grew = True
                                    break
                return grew

            # ---- 4. clusters (by blit rectangles), union-box restores, to a fixed point
            propagate(dz)
            while True:
                dk = [k for k in range(n) if dirty[k] and valid[k]]
                parent = {k: k for k in dk}

                def find(a):
                    while parent[a] != a:
                        parent[a] = parent[parent[a]]
                        a = parent[a]
                    return a
                for a_ in range(len(dk)):
                    for b_ in range(a_ + 1, len(dk)):
                        if overlap(objs[dk[a_]][4], objs[dk[b_]][4]):
                            ra, rb = find(dk[a_]), find(dk[b_])
                            if ra != rb:
                                parent[ra] = rb
                comps: dict = {}
                for k in dk:
                    comps.setdefault(find(k), []).append(k)
                boxes = []
                for ks in comps.values():
                    if len(ks) > 1:
                        boxes.append((min(objs[k][4][0] for k in ks), min(objs[k][4][1] for k in ks),
                                      max(objs[k][4][2] for k in ks), max(objs[k][4][3] for k in ks)))
                if C.union_restore or not propagate(list(boxes)):
                    break
            cov = np.zeros((WIN_H, nwc), dtype=bool)

            def paint(arr, r):
                if r[2] <= r[0] or r[3] <= r[1]:
                    return
                a0 = max(r[0] // 16 - wc0, 0)
                a1 = min((r[2] - 1) // 16 - wc0 + 1, nwc)
                arr[max(r[1], 0):min(r[3], WIN_H), a0:a1] = True

            tr = self.trace
            for r in covered:
                paint(cov, clip(r, x0, x1))
            iso = set()
            for ks in comps.values():
                if len(ks) == 1:
                    iso.add(ks[0])
                    paint(cov, objs[ks[0]][4])
                elif C.union_restore:
                    # exact union of the members' blit rects, restored as row-run rectangles
                    um = np.zeros_like(cov)
                    for k in ks:
                        paint(um, objs[k][4])
                    um &= ~cov
                    nwu = int(um.sum())
                    if nwu:
                        rows_sig = [um[y].tobytes() for y in range(WIN_H)]
                        nblit = sum(1 for y in range(WIN_H) if um[y].any() and (y == 0 or rows_sig[y] != rows_sig[y - 1]))
                        hud = all(objs[k][2] == KIND_HUD for k in ks)
                        rec["h_rest" if hud else "w_rest"] += nwu * C.rest_wl + nblit * C.g("restore")
                        rec["h_blits" if hud else "w_blits"] += nblit
                        cov |= um
                        if tr is not None:
                            tr.append(("restmask", wc0, um))
                else:
                    u = (min(objs[k][4][0] for k in ks), min(objs[k][4][1] for k in ks),
                         max(objs[k][4][2] for k in ks), max(objs[k][4][3] for k in ks))
                    cost = wl(u) * C.rest_wl + C.g("restore")
                    hud = all(objs[k][2] == KIND_HUD for k in ks)
                    rec["h_rest" if hud else "w_rest"] += cost
                    rec["h_blits" if hud else "w_blits"] += 1
                    paint(cov, u)
                    if tr is not None:
                        tr.append(("rest", u))
            for (key, r, kind) in vanished:
                r = clip(r, x0, x1)
                if r[2] <= r[0] or r[3] <= r[1]:
                    continue
                need_r = np.zeros_like(cov)
                paint(need_r, r)
                m = need_r & ~cov
                nw = int(m.sum())
                if nw:
                    hud = kind == KIND_HUD
                    rec["h_rest" if hud else "w_rest"] += nw * C.rest_wl + C.g("restore")
                    rec["h_blits" if hud else "w_blits"] += 1
                    cov |= m
                    if tr is not None:
                        tr.append(("restmask", wc0, m))

        # ---- 5. draws and 6. caches
        present = set()
        self.comp.begin(self._keep())
        self.tile.begin(set())
        if self.sweep:
            for cc, tt in self.sw_comp.values():
                cc.begin(self._keep()); tt.begin(set())
            for t in self.sw_tile.values():
                t.begin(set())
        tm0, cmiss0 = self.tile.miss, self.comp.miss
        for k in range(n):
            key, r, kind, o, br = objs[k]
            npc = int(W.ob_n[o])
            hud = kind == KIND_HUD
            words = self._draw_wl(r, key[2])
            pre = "h_" if hud else "w_"
            rec[pre + "obj"] += 1
            rec[pre + "full"] += words
            if npc > 1:
                present.add(key[0])
            if not dirty[k] or words == 0:
                continue
            rg = regs[k] if regs is not None and regs[k] != br else None
            if rg is not None:
                # L1's clipped draw: the region's words (from one word before it when it starts inside)
                a_, b_ = rg[0] // 16, (rg[2] - 1) // 16
                wb0, wb1 = br[0] // 16, (br[2] - 1) // 16
                words = (min(b_, wb1) - (a_ - 1 if a_ > wb0 else wb0) + 1) * max(0, rg[3] - rg[1])
            rec[pre + "dirty_obj"] += 1
            rec[pre + "dirty"] += words
            if k in iso and not hud:
                rec["w_iso"] += words
            rec[pre + "draw"] += words * C.draw_wl + 8 * C.g("draw")
            rec[pre + "blits"] += 8
            self._cache_access(o, npc, rec)
            if tr is not None:
                tr.append(("draw", o, k in iso, br) if rg is None else ("draw", o, k in iso, br, rg))
        rec["comp_miss"] = self.comp.miss - cmiss0
        rec["tile_miss"] = self.tile.miss - tm0
        rec["cell_miss"] = self.cell.miss - cm0
        self.hist.append(present)
        self.hist = self.hist[-self.nbuf:]
        rec["comp_cck"] = ((rec["comp_pieces"] - rec["comp_masked"]) * (C.piece_words * C.ad + C.g("comp"))
                           + rec["comp_masked"] * C.masked_piece)
        rec["blit_cck"] = (rec["cb_cck"] + rec["pf_cck"] + rec["w_draw"] + rec["w_rest"] + rec["h_draw"] + rec["h_rest"]
                           + rec["comp_cck"] + C.fixed)
        # CPU: front-end (parse, group, plan), chain writing per block, tile decodes, cell compositions
        other_blocks = (rec["cb_cells"] + rec["cols"] + rec["cells"] + rec["w_blits"] + rec["h_blits"]
                        - 8 * (rec["w_dirty_obj"] + rec["h_dirty_obj"]) + rec["comp_pieces"] + 4 * rec["comp_masked"])
        rec["cpu_cck"] = (C.front_end_cpu + C.fe_per_piece * int(W.np[i])
                          + C.chain_obj_cpu * (rec["w_dirty_obj"] + rec["h_dirty_obj"])
                          + C.chain_block_cpu * max(0, other_blocks)
                          + rec["tile_miss"] * C.tile_decode_cpu + rec["cell_miss"] * C.cell_compose_cpu)
        B.i, B.wx, B.bgy = i, wx, bgy
        B.objs = [(ob[0], ob[1], ob[2]) for ob in objs]
        self.n += 1
        return rec

    def _keep(self) -> set:
        s = set()
        for h in self.hist[-(self.nbuf - 1):] if self.nbuf > 1 else []:
            s |= h
        return s

    def _draw_words(self, r, bx_orig) -> int:
        """Word columns of the draw blit of an object whose clipped box is r: W + 1 with
        W = ceil(width / 16) (design 4.3: the extra word carries the shift, also at shift 0)."""
        if r[2] <= r[0]:
            return 0
        if self.C.draw_extra_word:
            return (r[2] - r[0] + 15) // 16 + 1
        return (r[2] - 1) // 16 - r[0] // 16 + 1

    def _draw_wl(self, r, bx_orig) -> int:
        return self._draw_words(r, bx_orig) * max(0, r[3] - r[1])

    def _cache_access(self, o: int, npc: int, rec: dict) -> None:
        W = self.W
        p0 = int(W.ob_p[o])
        tiles = [(int(W.pc_code[p]), int(W.pc_attr[p]) >> 7) for p in range(p0, p0 + npc)]
        if npc == 1:
            rec["tile_acc"] += 1
            self.tile.get(tiles[0])
            if self.sweep:
                for t in self.sw_tile.values():
                    t.get(tiles[0])
                for cc, tt in self.sw_comp.values():
                    tt.get(tiles[0])
            return
        size = int(W.ob_w[o]) * int(W.ob_h[o]) * UNIT_BYTES
        sig = int(W.ob_sig[o])
        rec["comp_acc"] += 1
        if not self.comp.get(sig, size):
            rec["comp_pieces"] += npc
            if int(W.ob_masked[o]):
                rec["comp_masked"] += npc
            rec["tile_acc"] += npc
            for t in tiles:
                self.tile.get(t)
                if self.sweep:
                    for tc in self.sw_tile.values():
                        tc.get(t)
        if self.sweep:
            for cc, tt in self.sw_comp.values():
                if not cc.get(sig, size):
                    for t in tiles:
                        tt.get(t)


# ------------------------------------------------------------------------------------------------ fixed-rate runs
def run_rate(args) -> dict:
    wpath, k, nbuf, out, save, policy, costs, grouping, i0, i1 = args[:10]
    caches = args[10] if len(args) > 10 else cache_sizes(None)
    W = Workload(Path(wpath), grouping)
    sim = RenderSim(W, nbuf=nbuf, costs=Costs(**costs), policy=policy, sweep=True, **caches)
    t0 = time.time()
    gp = W.gameplay()
    recs = []
    sw_rows = []
    for n, i in enumerate(range(i0, min(i1, W.n), k)):
        snap = (sim.comp.miss, sim.tile.miss,
                {kk: c.miss for kk, (c, _) in sim.sw_comp.items()}, {kk: t.miss for kk, (_, t) in sim.sw_comp.items()},
                {t: c.miss for t, c in sim.sw_tile.items()}, {c: x.miss for c, x in sim.sw_cell.items()},
                {kk: c.access for kk, (c, _) in sim.sw_comp.items()}, {kk: t.access for kk, (_, t) in sim.sw_comp.items()},
                {t: c.access for t, c in sim.sw_tile.items()}, {c: x.access for c, x in sim.sw_cell.items()})
        r = sim.render(i)
        r["gameplay"] = int(gp[i])
        recs.append([r[f] for f in REC_FIELDS])
        row = []
        for kk, (c, t) in sim.sw_comp.items():
            row += [c.miss - snap[2][kk], c.access - snap[6][kk], t.miss - snap[3][kk], t.access - snap[7][kk]]
        for t, c in sim.sw_tile.items():
            row += [c.miss - snap[4][t], c.access - snap[8][t]]
        for c, x in sim.sw_cell.items():
            row += [x.miss - snap[5][c], x.access - snap[9][c]]
        sw_rows.append(row)
        if n % 20000 == 0 and n:
            print(f"  {W.path.parent.name} k={k}: {n} renders, {time.time() - t0:.0f} s", file=sys.stderr, flush=True)
    R = np.array(recs, dtype=np.float64)
    S = np.array(sw_rows, dtype=np.float64)
    sw_cols = ([f"comp_{p}_{kb}_{x}" for (p, kb) in sim.sw_comp for x in ("miss", "acc", "tmiss", "tacc")]
               + [f"tile_{t}_{x}" for t in sim.sw_tile for x in ("miss", "acc")]
               + [f"cell_{c}_{x}" for c in sim.sw_cell for x in ("miss", "acc")])
    if save:
        np.savez_compressed(Path(out) / f"renders_k{k}.npz", rec=R, rec_fields=np.array(REC_FIELDS), sw=S,
                            sw_fields=np.array(sw_cols))
    summ = summarize(R, S, sw_cols, W, k, nbuf, policy)
    summ["grouping"] = grouping
    summ["costs"] = costs
    summ["caches"] = caches
    summ["seconds"] = round(time.time() - t0, 1)
    (Path(out) / f"summary_k{k}.json").write_text(json.dumps(summ, indent=1) + "\n")
    print(f"{W.path.parent.name} k={k}: {len(R)} renders in {time.time() - t0:.0f} s", file=sys.stderr)
    return summ


def pct(v, qs=(50, 90, 99)):
    v = np.asarray(v, dtype=float)
    if not len(v):
        return None
    d = {f"p{q}": round(float(np.percentile(v, q)), 2) for q in qs}
    d["mean"] = round(float(v.mean()), 3)
    d["max"] = round(float(v.max()), 2)
    return d


def summarize(R, S, sw_cols, W, k, nbuf, policy) -> dict:
    F = {f: R[:, j] for j, f in enumerate(REC_FIELDS)}
    SW = {f: S[:, j] for j, f in enumerate(sw_cols)}
    gp = F["gameplay"] > 0
    groups = []
    for d6 in sorted(set(F["d6"][gp].astype(int).tolist())):
        for pl, nm in ((None, ""), (3, " 2P")):
            m = gp & (F["d6"] == d6)
            if pl:
                m = m & (F["pl"] == 3)
                if m.sum() < 200:
                    continue
            groups.append((AREA_NAMES.get(d6, hex(d6)) + nm, m))
    mall = gp
    groups.append(("all gameplay", mall))
    if (gp & (F["pl"] == 3)).sum() >= 200:
        groups.append(("all gameplay 2P", gp & (F["pl"] == 3)))
    out = {"workload": str(W.path), "k": k, "rate_hz": round(50 / k, 1), "nbuf": nbuf, "policy": policy,
           "renders": int(len(R)), "areas": {}}
    for name, m in groups:
        if m.sum() == 0:
            continue
        g = {f: F[f][m] for f in REC_FIELDS}
        sc = g["scroll"] > 0
        wfull, wd = g["w_full"].sum(), g["w_dirty"].sum()
        a = {"renders": int(m.sum()), "scroll_share": round(float(sc.mean()), 4),
             "vrebuild": int(g["vrebuild"].sum()),
             "world_obj": pct(g["w_obj"]), "world_dirty_obj": pct(g["w_dirty_obj"]),
             "hud_obj": pct(g["h_obj"]),
             # dirty skip: share of world draw words not redrawn; raw = matched before propagation
             "skip_share": round(float(1 - wd / max(wfull, 1)), 4),
             "unchanged_raw_share": round(float(g["w_unch_raw"].sum() / max(wfull, 1)), 4),
             "skip_share_per_render": pct(1 - g["w_dirty"] / np.maximum(g["w_full"], 1)),
             "iso_share": round(float(g["w_iso"].sum() / max(wd, 1)), 4),
             "world_full_words": pct(g["w_full"]), "world_dirty_words": pct(g["w_dirty"]),
             "world_cck": pct(g["w_draw"] + g["w_rest"]),
             "world_cck_per_full_word": round(float((g["w_draw"] + g["w_rest"]).sum() / max(wfull, 1)), 2),
             "world_blits": pct(g["w_blits"]),
             "hud_cck_scroll": pct((g["h_draw"] + g["h_rest"])[sc]) if sc.any() else None,
             "hud_cck_still": pct((g["h_draw"] + g["h_rest"])[~sc]) if (~sc).any() else None,
             "hud_words_scroll": pct(g["h_dirty"][sc]) if sc.any() else None,
             "hud_full_words": pct(g["h_full"]),
             "pf_cck": pct(g["pf_cck"] + g["cb_cck"]), "cols": pct(g["cols"]),
             "comp": {"acc": pct(g["comp_acc"]), "miss": pct(g["comp_miss"]), "pieces": pct(g["comp_pieces"]),
                      "cck": pct(g["comp_cck"]),
                      "miss_rate": round(float(g["comp_miss"].sum() / max(g["comp_acc"].sum(), 1)), 4)},
             "tile": {"acc": pct(g["tile_acc"]), "miss": pct(g["tile_miss"]),
                      "miss_rate": round(float(g["tile_miss"].sum() / max(g["tile_acc"].sum(), 1)), 4)},
             "cell": {"acc": pct(g["cell_acc"]), "miss": pct(g["cell_miss"]),
                      "miss_rate": round(float(g["cell_miss"].sum() / max(g["cell_acc"].sum(), 1)), 4)},
             "blit_cck": pct(g["blit_cck"]), "cpu_cck": pct(g["cpu_cck"]),
             "sweep": {}}
        for f in SW:
            if f.endswith("_miss") or f.endswith("_tmiss"):
                base = f.rsplit("_", 1)[0]
                acc = SW[base + ("_acc" if f.endswith("_miss") else "_tacc")][m].sum()
                a["sweep"][f] = {"per_render": pct(SW[f][m], (50, 99)), "rate": round(float(SW[f][m].sum() / max(acc, 1)), 4)}
        out["areas"][name] = a
    return out


# ------------------------------------------------------------------------------------------------ pixel check
L1 = False      # check(): the model with spr.s's SPR_L1


def check(wpath: Path, grouping: str, k: int, i0: int, i1: int, nbuf: int, verbose: bool = False,
          costs: dict | None = None) -> dict:
    """Replay the planner's operations on real (bank, pen) bitmaps in world coordinates and
    compare every render's window with a full reference render of its snapshot (BG + FG at the
    BG scroll, then every piece in sprite-RAM order). 0 mismatches = the dirty-rectangle plan is
    exact: no skipped object is stale, no restore wipes something that is not redrawn."""
    from video_gfx import N_BG, Renderer
    W = Workload(wpath, grouping)
    G = Renderer()
    sim = RenderSim(W, nbuf=nbuf, costs=Costs(**(costs or {})))
    sim.trace = []
    sim.l1 = bool(L1)
    i1 = min(i1, W.n)
    X0 = int(W.wx[i0:i1].min()) // 16 * 16 - 64
    X1 = int(W.wx[i0:i1].max()) + WIN_W + 80
    clean = np.full((WIN_H, X1 - X0), -1, np.int32)
    bufs = [np.full((WIN_H, X1 - X0), -1, np.int32) for _ in range(nbuf)]
    bad_renders, bad_px, bad_clean, nren = 0, 0, 0, 0
    first_bad = []

    def put(img, x, y, tile, base, transparent):
        xa, ya = max(x, X0), max(y, 0)
        xb, yb = min(x + 16, X1), min(y + 16, WIN_H)
        if xa >= xb or ya >= yb:
            return
        t = tile[ya - y:yb - y, xa - x:xb - x]
        dst = img[ya:yb, xa - X0:xb - X0]
        if transparent:
            np.copyto(dst, t.astype(np.int32) + base, where=t != 0)
        else:
            dst[:] = t.astype(np.int32) + base

    def draw_obj(img, o, wx, rg=None):
        p0 = int(W.ob_p[o])
        lo, hi = 16 * (wx // 16), 16 * ((wx + WIN_W - 1) // 16 + 1)
        if rg is not None:
            lo, hi = max(lo, rg[0] // 16 * 16), min(hi, ((rg[2] - 1) // 16 + 1) * 16)
            sav = img[:rg[1]].copy(), img[rg[3]:].copy()
        for q in range(p0, p0 + int(W.ob_n[o])):
            t = G.spr[int(W.pc_code[q])]
            a = int(W.pc_attr[q])
            if a >> 7:
                t = t[:, ::-1]
            x, y = wx + int(W.pc_x[q]), int(W.pc_y[q])
            xa, xb = max(x, lo), min(x + 16, hi)
            if xa < xb:
                sub = np.zeros((16, 16), np.uint8)
                sub[:, xa - x:xb - x] = t[:, xa - x:xb - x]
                put(img, x, y, sub, (a & 15) * 16, True)
        if rg is not None:
            img[:rg[1]] = sav[0]
            img[rg[3]:] = sav[1]

    def copy_rect(dst, r):
        xa, xb = max(r[0], X0), min(r[2], X1)
        ya, yb = max(r[1], 0), min(r[3], WIN_H)
        if xa < xb and ya < yb:
            dst[ya:yb, xa - X0:xb - X0] = clean[ya:yb, xa - X0:xb - X0]

    for i in range(i0, i1, k):
        rec = sim.render(i)
        nren += 1
        ops = list(sim.trace)
        _, b, _, wx, ry = ops[0]
        buf = bufs[b]
        for op in ops[1:]:
            t = op[0]
            if t == "cb":
                Cc, R = op[1], op[2]
                e = ((R & 31) << 5) | (Cc & 31)
                ba, bc = (int(v) for v in sim.v[1][e])
                fa, fc = (int(v) for v in sim.v[0][e])
                x, y = 16 * Cc, 16 * R - ry
                put(clean, x, y, G.bg4[(ba >> 6) & 3, bc % N_BG], 0x200 + (ba & 15) * 16, False)
                put(clean, x, y, G.bg4[(fa >> 6) & 3, fc % N_BG], 0x100 + (fa & 15) * 16, True)
            elif t == "col":
                copy_rect(buf, (16 * op[1], 0, 16 * op[1] + 16, WIN_H))
            elif t == "cell":
                copy_rect(buf, (16 * op[1], 16 * op[2] - ry, 16 * op[1] + 16, 16 * op[2] - ry + 16))
            elif t == "rest":
                u = op[1]
                copy_rect(buf, (u[0] // 16 * 16, u[1], ((u[2] - 1) // 16 + 1) * 16, u[3]))
            elif t == "restmask":
                wc0, m = op[1], op[2]
                ys, js = np.nonzero(m)
                for y, j in zip(ys.tolist(), js.tolist()):
                    copy_rect(buf, (16 * (wc0 + j), y, 16 * (wc0 + j) + 16, y + 1))
            elif t == "draw":
                o, iso, br = op[1], op[2], op[3]
                if iso:
                    copy_rect(buf, br)
                draw_obj(buf, o, wx, op[4] if len(op) > 4 else None)
        # reference
        v0 = sim.v[0].reshape(-1).astype(np.uint16)
        v1 = sim.v[1].reshape(-1).astype(np.uint16)
        bgx, bgy = wx & 511, ry - 8
        ref = G.window(G.layer_image(1, v1), bgx, bgy).astype(np.int32)
        fg = G.window(G.layer_image(0, v0), bgx, bgy).astype(np.int32)
        ref = np.where(fg != 0, fg, ref)
        cwin = clean[:, wx - X0:wx - X0 + WIN_W]
        nbc = int((cwin != ref).sum())
        img = np.full((WIN_H, X1 - X0), -1, np.int32)
        img[:, wx - X0:wx - X0 + WIN_W] = ref
        for o in W.objects(i):
            draw_obj(img, o, wx)
        got = buf[:, wx - X0:wx - X0 + WIN_W]
        exp = img[:, wx - X0:wx - X0 + WIN_W]
        nb = int((got != exp).sum())
        if nbc:
            bad_clean += 1
        if nb:
            bad_renders += 1
            bad_px += nb
            if len(first_bad) < 5:
                yy, xx = np.nonzero(got != exp)
                first_bad.append({"i": i, "frame": int(W.frame[i]), "px": nb, "clean_px": nbc,
                                  "bbox_window": [int(xx.min()), int(yy.min()), int(xx.max()) + 1, int(yy.max()) + 1],
                                  "sample": [[int(got[yy[q], xx[q]]), int(exp[yy[q], xx[q]])] for q in range(0, len(yy), max(1, len(yy) // 4))][:4]})
                if verbose:
                    print("mismatch", first_bad[-1], file=sys.stderr)
    res = {"workload": str(wpath), "grouping": grouping, "k": k, "nbuf": nbuf, "from": i0, "to": i1, "renders": nren,
           "bad_renders": bad_renders, "bad_pixels": bad_px, "bad_clean_renders": bad_clean, "first_bad": first_bad}
    return res


def cmd_check(a) -> int:
    costs, prov = load_costs(a.costs, a.cost)
    costs = costs or None
    res = check(a.workload, a.grouping, a.k, a.start, a.end, a.nbuf, verbose=True, costs=costs)
    res["costs"] = costs
    res["costs_provenance"] = prov
    print(json.dumps(res, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=1) + "\n")
    return 1 if res["bad_renders"] else 0


def cmd_run(a) -> int:
    out = Path(a.out or Path(a.workload).parent / f"sim_{a.grouping}_nb{a.nbuf}").resolve()
    if ROOT / "build" not in out.parents:
        raise SystemExit("--out must be under build/ (the outputs are ROM-derived)")
    out.mkdir(parents=True, exist_ok=True)
    costs = asdict(Costs())
    given, _ = load_costs(a.costs, a.cost)
    costs.update(given)
    rates = [int(x) for x in a.rates.split(",")]
    caches = cache_sizes(a.caches)
    jobs = [(str(a.workload), k, a.nbuf, str(out), a.save_renders, a.policy, costs, a.grouping, a.start, a.end, caches)
            for k in rates]
    if a.jobs > 1 and len(jobs) > 1:
        with mp.Pool(min(a.jobs, len(jobs))) as pool:
            res = pool.map(run_rate, jobs)
    else:
        res = [run_rate(j) for j in jobs]
    print(report(res))
    return 0


def report(res: list) -> str:
    """Markdown tables: caches, dirty/isolated shares, HUD, per area and rate."""
    L = []
    for s in res:
        L.append(f"\n### {Path(s['workload']).parent.name}, {s['rate_hz']} Hz (k = {s['k']}), {s['nbuf']} buffers, "
                 f"grouping {s.get('grouping', 'grid')}, composed cache policy {s['policy']}\n")
        L.append("| area | renders | scroll | world obj p50 | dirty skip | raw unchanged | isolated | composed miss/render p50/p99 (rate) | "
                 "pieces composed p50/p99 | tile miss p50/p99 (rate) | cell miss p50/p99 | HUD on scroll p50/p99 | blit demand p50/p99 |")
        L.append("|---|---:|---:|---:|---:|---:|---:|---|---|---|---|---|---|")
        for name, x in s["areas"].items():
            hs = x["hud_cck_scroll"]
            L.append(f"| {name} | {x['renders']} | {100 * x['scroll_share']:.0f} % | {x['world_obj']['p50']:.0f} | "
                     f"{100 * x['skip_share']:.0f} % | {100 * x['unchanged_raw_share']:.0f} % | {100 * x['iso_share']:.0f} % | "
                     f"{x['comp']['miss']['p50']:.0f} / {x['comp']['miss']['p99']:.0f} ({100 * x['comp']['miss_rate']:.1f} %) | "
                     f"{x['comp']['pieces']['p50']:.0f} / {x['comp']['pieces']['p99']:.0f} | "
                     f"{x['tile']['miss']['p50']:.0f} / {x['tile']['miss']['p99']:.0f} ({100 * x['tile']['miss_rate']:.1f} %) | "
                     f"{x['cell']['miss']['p50']:.0f} / {x['cell']['miss']['p99']:.0f} | "
                     + (f"{hs['p50'] / 1e3:.1f}k / {hs['p99'] / 1e3:.1f}k" if hs else "-") + " | "
                     f"{x['blit_cck']['p50'] / 1e3:.0f}k / {x['blit_cck']['p99'] / 1e3:.0f}k |")
    return "\n".join(L)


def sweep_table(dirs: list, areas: list | None, rates: list | None) -> str:
    """Cache-size sweep: misses per render (mean, p99) and miss rate per access, per area and rate."""
    L = []
    for d in dirs:
        for p in sorted(Path(d).glob("summary_k*.json"), key=lambda q: int(q.stem[9:])):
            s = json.loads(p.read_text())
            if rates and s["k"] not in rates:
                continue
            L.append(f"\n#### {Path(s['workload']).parent.name} ({Path(d).name}), {s['rate_hz']} Hz\n")
            L.append("| area | composed ring " + " / ".join(f"{kb}" for kb in COMP_SWEEP_KB) + " KB: misses per render mean (p99) |"
                     " composed LRU same sizes | tile cache " + " / ".join(str(t) for t in TILE_SWEEP) + " entries: misses mean (p99) |"
                     " cell cache " + " / ".join(str(c) for c in CELL_SWEEP) + ": misses mean (p99) |")
            L.append("|---|---|---|---|---|")
            for name, x in s["areas"].items():
                if areas and not any(name.startswith(a) for a in areas):
                    continue
                sw = x["sweep"]

                def cell(prefix, keys, suffix="_miss"):
                    out = []
                    for kk in keys:
                        v = sw.get(f"{prefix}_{kk}{suffix}")
                        out.append(f"{v['per_render']['mean']:.2f} ({v['per_render']['p99']:.0f})" if v else "-")
                    return " / ".join(out)
                L.append(f"| {name} | {cell('comp_ring', COMP_SWEEP_KB)} | {cell('comp_lru', COMP_SWEEP_KB)} | "
                         f"{cell('tile', TILE_SWEEP)} | {cell('cell', CELL_SWEEP)} |")
    return "\n".join(L)


def cmd_sweep(a) -> int:
    print(sweep_table(a.dirs, a.areas.split(",") if a.areas else None,
                      [int(x) for x in a.rates.split(",")] if a.rates else None))
    return 0


def cmd_report(a) -> int:
    res = []
    for d in a.dirs:
        for p in sorted(Path(d).glob("summary_k*.json")):
            res.append(json.loads(p.read_text()))
    print(report(res))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("workload", type=Path)
    r.add_argument("--rates", default="1,2,3,4", help="frames per render, comma list (1 = 50 Hz)")
    r.add_argument("--nbuf", type=int, default=2)
    r.add_argument("--policy", choices=("ring", "lru"), default="ring", help="composed-cache policy of the main instance")
    r.add_argument("--costs", help="Costs fields: a preset (" + ", ".join(COST_PRESETS) + ") or a JSON file")
    r.add_argument("--cost", action="append", default=[], metavar="NAME=VALUE", help="override one Costs field")
    r.add_argument("--grouping", default="grid", help="grid (design 4.1), hudstrip or hudstrip32 (m2_workload.py regroup)")
    r.add_argument("--start", type=int, default=0, help="first snapshot")
    r.add_argument("--end", type=int, default=10**9, help="end snapshot (exclusive)")
    r.add_argument("--out", help="output directory (default: <workload dir>/sim)")
    r.add_argument("--jobs", type=int, default=4)
    r.add_argument("--save-renders", action="store_true")
    r.add_argument("--caches", help="cache sizes of the main instance: " + ", ".join(CACHE_SIZES)
                   + ", TILES,COMP_UNITS[,CELLS] or an M2 build report OUT.json (default design)")
    p = sub.add_parser("report")
    p.add_argument("dirs", nargs="+")
    w = sub.add_parser("sweep", help="cache-size sweep tables from earlier runs")
    w.add_argument("dirs", nargs="+")
    w.add_argument("--areas", help="comma list of area name prefixes, e.g. 'stage 1,stage 5c,all'")
    w.add_argument("--rates", help="comma list of k")
    c = sub.add_parser("check", help="pixel-exact check of the planner on a snapshot range")
    c.add_argument("workload", type=Path)
    c.add_argument("--grouping", default="grid")
    c.add_argument("--k", type=int, default=1)
    c.add_argument("--nbuf", type=int, default=2)
    c.add_argument("--start", type=int, default=0)
    c.add_argument("--end", type=int, default=10**9)
    c.add_argument("--json")
    c.add_argument("--costs", help="Costs fields: a preset or a JSON file (e.g. {\"union_restore\": true})")
    c.add_argument("--cost", action="append", default=[], metavar="NAME=VALUE", help="override one Costs field")
    a = ap.parse_args()
    return {"run": cmd_run, "report": cmd_report, "check": cmd_check, "sweep": cmd_sweep}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
