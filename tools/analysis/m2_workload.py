#!/usr/bin/env python3
"""M2 renderer workload from MAME video captures (docs/m2-design.md sections 2.3, 4.1, 9, 10).

Turns a capture stream (tools/mame/lua/video_capture.lua -> capture.vfr.gz) into one compact
file per run with everything the M2 renderer would see at its tick-end snapshots:

  extract CAPTURE --out DIR/workload.npz [--timeline T.csv | --vbl V.csv | --ram-labels]
  regroup DIR/workload.npz --rule R        same pieces, HUD grouped into masked strips
                                            -> DIR/objects_<R>.npz (hudstrip: up to 128x128 px;
                                            hudstrip32: masked strips at most 32 px tall)
  info    DIR/workload.npz [--grouping G]   counts per area
  load    --run LABEL WORKLOAD CPUDIR ...   sprite and CPU load per area, runs side by side

Snapshot timing (design 2.3; capture frame f = state at the IRQ entry of vbl f, checked against
the m1 reference dumps): the snapshot of tick T takes VRAM and sprite entries 0-49 and 350-1023
from capture frame T+1, and the record list (entries 50-349) and the scroll registers from
capture frame T+2. Snapshot index i therefore uses capture frames c = c0 + i and c + 1.

Per snapshot (arrays indexed by snapshot i):
  frame (= c), d6, d5, pl (players $1C01A9), r0-r3 (raw scroll registers, written by body c+1),
  bgx/bgy/fgx/fgy (effective: BG X = r2 + 7, Y = r3 + 4; FG X = r0 + 3, Y = r1 + 4; one X for
  both layers is the M2 decision B, so the renderer uses bgx), wx (unwrapped BG X, i.e. the
  world x of screen column 0), cover (screen pixels under any piece box), pal15 (visible
  palette-15 pieces), np/p_off (pieces), no/o_off (objects).
Pieces (design 4.1): non-zero entries whose 16x16 box meets the 320x240 window and whose tile
  has opaque pixels, in sprite-RAM order; fields masked to 8 bits (video-profile 3.1).
  pc_x, pc_y (window coordinates: y = screen line - 8), pc_code, pc_attr (flip << 7 | palette),
  pc_ent (sprite-RAM index).
Objects (design 4.1 grouping): maximal runs of consecutive pieces with the same flip and
  palette, on a common 16-px grid, without two pieces on the same cell, and with a union box
  within 128x128 px. ob_x/ob_y (box origin, window coordinates), ob_w/ob_h (16-px units),
  ob_n, ob_p (first piece), ob_col (palette = bank in M2), ob_kind (0 list 50-349, 1 HUD
  550-867, 2 fixed 0-49, 3 other: wipes 350-533 and 868-1023), ob_sig (signature over the
  pieces' (tile, flip, dx, dy), palette excluded; CPython's integer-tuple hash, which does not
  depend on PYTHONHASHSEED).
VRAM change events (both layers, per 2-word entry, against the previous snapshot): ev_i, ev_layer
  (0 = FG $080000, 1 = BG $082000), ev_ent, ev_attr, ev_code; plus the full VRAM of snapshot 0.

Labels: --timeline (full2_timeline.lua's timeline.csv: d6/d5/players at every change),
--vbl (m1_scenario.lua's vbl.csv), or --ram-labels (Phase 0 captures without d6: scene index
$1C0171 and players from the work-RAM dumps every 60 frames; d5 is then 0x20 for play and 0x50
for the bonus scene, an approximation that also counts map, walk-in and wipe frames as play).

Everything written is ROM-derived (tile numbers, sprite lists) and must stay under build/.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from video_capture_io import read_capture  # noqa: E402

N_SPR = 24576
WIN_W, WIN_H, VIS_Y0 = 320, 240, 8
KIND_LIST, KIND_HUD, KIND_FIXED, KIND_OTHER = 0, 1, 2, 3
SIG_MASK = (1 << 63) - 1

# d6 per scene index $1C0171 for the Phase 0 captures (full2-coverage.md 2, video-profile.md 1)
SC_D6 = {0: 0x10, 1: 0x10, 2: 0x10, 3: 0x20, 4: 0x21, 5: 0x22}
SC_BONUS = {1, 2}

AREA_NAMES = {0x10: "stage 1 ($10)", 0x20: "stage 2a ($20)", 0x21: "stage 2b ($21)", 0x22: "stage 2c ($22)",
              0x30: "stage 3a ($30)", 0x31: "stage 3b ($31)", 0x40: "stage 4a ($40)", 0x41: "stage 4b ($41)",
              0x50: "stage 5a ($50)", 0x51: "stage 5b ($51)", 0x52: "stage 5c ($52)", 0x60: "stage 6a ($60)",
              0x61: "stage 6b ($61)", 0x70: "stage 7 ($70)", 0x100: "ending ($100)"}


def blank_flags() -> tuple[np.ndarray, np.ndarray]:
    """Opaque-pixel counts per sprite tile and per tilemap tile (from the decoded gfx cache)."""
    from video_gfx import load_gfx
    spr, bg = load_gfx()
    return (spr != 0).reshape(len(spr), -1).sum(1), (bg != 0).reshape(len(bg), -1).sum(1)


def group_pieces(x, y, attr):
    """Design 4.1 grouping of one snapshot's pieces (lists of ints, draw order).
    Returns a list of (first, count, x0, y0, w16, h16)."""
    out = []
    n = len(x)
    i = 0
    while i < n:
        a = attr[i]
        gx, gy = x[i], y[i]
        x0, x1, y0, y1 = gx, gx + 16, gy, gy + 16
        cells = {(gx, gy)}
        j = i + 1
        while j < n:
            xj, yj = x[j], y[j]
            if attr[j] != a or (xj - gx) & 15 or (yj - gy) & 15 or (xj, yj) in cells:
                break
            nx0, nx1 = min(x0, xj), max(x1, xj + 16)
            ny0, ny1 = min(y0, yj), max(y1, yj + 16)
            if nx1 - nx0 > 128 or ny1 - ny0 > 128:
                break
            x0, x1, y0, y1 = nx0, nx1, ny0, ny1
            cells.add((xj, yj))
            j += 1
        out.append((i, j - i, x0, y0, (x1 - x0) >> 4, (y1 - y0) >> 4))
        i = j
    return out


def group_strips(x, y, attr, ent, lo=550, hi=867, max_w=128, max_h=128, masked_h=128):
    """Variant "hudstrip": the design rule for entries outside [lo, hi]; inside (the HUD), any
    offsets and overlaps are allowed (the 8-px HUD font overlaps its 16x16 boxes), so a run of
    same-flip, same-palette HUD pieces becomes one strip within max_w x max_h px. Such strips are
    composed with masked blits in draw order (exact: "over" is associative).
    Returns (first, count, x0, y0, wpx, hpx, masked)."""
    out = []
    n = len(x)
    i = 0
    while i < n:
        if not (lo <= ent[i] <= hi):
            j0 = i
            while i < n and not (lo <= ent[i] <= hi):
                i += 1
            for (g0, gn, gx0, gy0, gw, gh) in group_pieces(x[j0:i], y[j0:i], attr[j0:i]):
                out.append((j0 + g0, gn, gx0, gy0, 16 * gw, 16 * gh, 0))
            continue
        a = attr[i]
        x0, x1, y0, y1 = x[i], x[i] + 16, y[i], y[i] + 16
        grid = True
        cells = {(x[i], y[i])}
        j = i + 1
        while j < n and lo <= ent[j] <= hi and attr[j] == a:
            nx0, nx1 = min(x0, x[j]), max(x1, x[j] + 16)
            ny0, ny1 = min(y0, y[j]), max(y1, y[j] + 16)
            if nx1 - nx0 > max_w or ny1 - ny0 > max_h:
                break
            g2 = grid and not ((x[j] - x[i]) & 15 or (y[j] - y[i]) & 15 or (x[j], y[j]) in cells)
            if not g2 and ny1 - ny0 > masked_h:
                break
            grid = g2
            cells.add((x[j], y[j]))
            x0, x1, y0, y1 = nx0, nx1, ny0, ny1
            j += 1
        out.append((i, j - i, x0, y0, x1 - x0, y1 - y0, 0 if grid else 1))
        i = j
    return out


def signature(codes, flips, xs, ys, x0, y0, ordered: bool = False) -> int:
    """Signature of a group over (dx, dy, tile, flip). Grid groups never overlap, so their
    signature ignores the order; masked strips (ordered=True) keep the draw order."""
    t = (((xs[k] - x0), (ys[k] - y0), codes[k], flips[k]) for k in range(len(xs)))
    return hash(tuple(t) if ordered else tuple(sorted(t))) & SIG_MASK


# ------------------------------------------------------------------------------------------------ labels
def labels_timeline(path: Path):
    rows = []
    with open(path) as f:
        for r in csv.DictReader(f):
            if not r["d6"]:
                continue
            rows.append((int(r["frame"]), int(r["d6"]), int(r["d5"]), int(r["pl"] or 0)))
    fr = np.array([r[0] for r in rows])
    tab = np.array([r[1:] for r in rows])

    def lab(frames):
        k = np.clip(np.searchsorted(fr, frames, side="right") - 1, 0, len(fr) - 1)
        return tab[k, 0], tab[k, 1], tab[k, 2]
    return lab


def labels_vbl(path: Path):
    d = {}
    with open(path) as f:
        for r in csv.DictReader(f):
            d[int(r["vbl"])] = (int(r["d6"], 16), int(r["d5"], 16), int(r["players_1a9"]))
    keys = np.array(sorted(d))
    tab = np.array([d[k] for k in keys])

    def lab(frames):
        k = np.clip(np.searchsorted(keys, frames, side="right") - 1, 0, len(keys) - 1)
        return tab[k, 0], tab[k, 1], tab[k, 2]
    return lab


# ------------------------------------------------------------------------------------------------ extract
def extract(cap: Path, out: Path, labeler, ram_labels: bool, max_frames: int | None) -> None:
    t0 = time.time()
    spr_npix, _ = blank_flags()
    F = {k: [] for k in ("frame", "r0", "r1", "r2", "r3", "abx", "aby", "afx", "afy", "cover", "pal15",
                         "np", "no", "sc", "plr")}
    P = {k: [] for k in ("pc_x", "pc_y", "pc_code", "pc_attr", "pc_ent")}
    O = {k: [] for k in ("ob_x", "ob_y", "ob_w", "ob_h", "ob_n", "ob_p", "ob_col", "ob_kind", "ob_sig",
                         "ob_wpx", "ob_hpx", "ob_masked")}
    E = {k: [] for k in ("ev_i", "ev_layer", "ev_ent", "ev_attr", "ev_code")}
    ent = np.arange(1024)
    list_rows = (ent >= 50) & (ent < 350)
    prev = None          # capture frame c (VRAM, fixed entries); the next one supplies list + scroll
    prev_v = None        # VRAM of the previous snapshot
    v_init = None
    npieces = 0
    sc_val, pl_val = 0, 0
    i = 0
    cover_buf = np.zeros((WIN_H, WIN_W), dtype=bool)
    for fr in read_capture(cap):
        if fr.ram is not None and ram_labels:
            sc_val, pl_val = fr.ram[0x171], fr.ram[0x1A9]
        if prev is None:
            prev = (fr, sc_val, pl_val)
            continue
        c, csc, cpl = prev
        prev = (fr, sc_val, pl_val)
        if max_frames and c.frame > max_frames:
            break
        spr = np.where(list_rows[:, None], fr.spr, c.spr)
        w = spr[:, :5].astype(np.int64)
        nz = w.any(1)
        attr = w[:, 1] & 0xFF
        x = (w[:, 0] & 0xFF) + ((attr >> 5) & 1) * 256 - 28
        y = (w[:, 4] & 0xFF) + ((attr >> 4) & 1) * 256 - 16 - VIS_Y0
        code = (((w[:, 2] & 0xFF) << 8) | (w[:, 3] & 0xFF)) % N_SPR
        vis = nz & (x > -16) & (x < WIN_W) & (y > -16) & (y < WIN_H) & (spr_npix[code] > 0)
        idx = np.nonzero(vis)[0]
        xs, ys = x[idx].tolist(), y[idx].tolist()
        at = ((attr[idx] & 0x80) | (attr[idx] & 15)).tolist()
        cs = code[idx].tolist()
        es = idx.tolist()
        # cover (pixels under any box) and palette-15 count, for the picture / wipe filters
        if len(idx) >= 100:
            cover_buf[:] = False
            for xx, yy in zip(xs, ys):
                cover_buf[max(yy, 0):max(yy + 16, 0), max(xx, 0):max(xx + 16, 0)] = True
            cover = int(cover_buf.sum())
        else:
            cover = 0
        pal15 = int(((attr[idx] & 15) == 15).sum())
        groups = group_pieces(xs, ys, at)
        for (g0, gn, gx0, gy0, gw, gh) in groups:
            sl = slice(g0, g0 + gn)
            sig = signature(cs[sl], [a >> 7 for a in at[sl]], xs[sl], ys[sl], gx0, gy0)
            e0 = es[g0]
            kind = KIND_LIST if 50 <= e0 < 350 else KIND_HUD if 550 <= e0 <= 867 else KIND_FIXED if e0 < 50 else KIND_OTHER
            for k, v in zip(O, (gx0, gy0, gw, gh, gn, npieces + g0, at[g0] & 15, kind, sig, 16 * gw, 16 * gh, 0)):
                O[k].append(v)
        for k, v in zip(P, (xs, ys, cs, at, es)):
            P[k].extend(v)
        npieces += len(idx)
        # VRAM events vs the previous snapshot (2-word entries; layer 0 = FG, 1 = BG)
        v = (c.vram0, c.vram1)
        if prev_v is None:
            v_init = (v[0].copy(), v[1].copy())
        else:
            for L in (0, 1):
                d = np.nonzero((v[L].reshape(1024, 2) != prev_v[L].reshape(1024, 2)).any(1))[0]
                if len(d):
                    vv = v[L].reshape(1024, 2)[d]
                    E["ev_i"].extend([i] * len(d))
                    E["ev_layer"].extend([L] * len(d))
                    E["ev_ent"].extend(d.tolist())
                    E["ev_attr"].extend(vv[:, 0].tolist())
                    E["ev_code"].extend(vv[:, 1].tolist())
        prev_v = (v[0].copy(), v[1].copy())
        r = fr.regs
        for k, val in zip(F, (c.frame, r[0], r[1], r[2], r[3], fr.scroll[2], fr.scroll[3], fr.scroll[0], fr.scroll[1],
                              cover, pal15, len(idx), len(groups), csc, cpl)):
            F[k].append(val)
        i += 1
        if i % 20000 == 0:
            print(f"  {cap.parent.name}: {i} snapshots, {time.time() - t0:.0f} s", file=sys.stderr, flush=True)
    n = i
    A = {k: np.array(v, dtype=np.int32) for k, v in F.items()}
    A["bgx"] = (A["r2"] + 7) & 511
    A["bgy"] = (A["r3"] + 4) & 511
    A["fgx"] = (A["r0"] + 3) & 511
    A["fgy"] = (A["r1"] + 4) & 511
    d = ((np.diff(A["bgx"]) + 256) % 512) - 256
    A["wx"] = np.r_[0, np.cumsum(d)].astype(np.int64) + int(A["bgx"][0])
    A["p_off"] = np.r_[0, np.cumsum(A["np"])[:-1]].astype(np.int64)
    A["o_off"] = np.r_[0, np.cumsum(A["no"])[:-1]].astype(np.int64)
    if ram_labels:
        sc, plr = A["sc"], A["plr"]
        A["d6"] = np.where(plr > 0, np.vectorize(lambda s: SC_D6.get(int(s), -1))(sc), 1).astype(np.int32)
        A["d5"] = np.where(plr > 0, np.where(np.isin(sc, list(SC_BONUS)), 0x50, 0x20), 0).astype(np.int32)
        A["pl"] = plr
    else:
        d6, d5, pl = labeler(A["frame"])
        A["d6"], A["d5"], A["pl"] = d6.astype(np.int32), d5.astype(np.int32), pl.astype(np.int32)
    del A["sc"], A["plr"]
    for k, v in P.items():
        A[k] = np.array(v, dtype=np.int32)
    for k, v in O.items():
        A[k] = np.array(v, dtype=np.uint64 if k == "ob_sig" else np.int32)
    for k, v in E.items():
        A[k] = np.array(v, dtype=np.int32)
    A["vram0_init"], A["vram1_init"] = v_init
    # effective vs MAME-applied BG scroll (applied = latched by the same body): agreement share
    A["meta"] = np.array(json.dumps({
        "capture": str(cap), "snapshots": n, "pieces": int(npieces), "objects": len(O["ob_x"]),
        "vram_events": len(E["ev_i"]), "bg_scroll_match": float(np.mean((A["bgx"] == (A["abx"] & 511)) & (A["bgy"] == (A["aby"] & 511)))),
        "labels": "ram" if ram_labels else "timeline/vbl", "seconds": round(time.time() - t0, 1)}))
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, **A)
    print(f"{out}: {n} snapshots, {npieces} pieces, {len(O['ob_x'])} objects, {len(E['ev_i'])} VRAM events, "
          f"{time.time() - t0:.0f} s; BG scroll regs vs applied match {json.loads(str(A['meta']))['bg_scroll_match']:.4f}")


def regroup(path: Path, rule: str) -> Path:
    """Write objects_<rule>.npz next to a workload: the same pieces grouped by another rule."""
    t0 = time.time()
    z = np.load(path)
    px, py, pc, pa, pe = (z[k] for k in ("pc_x", "pc_y", "pc_code", "pc_attr", "pc_ent"))
    npc, poff = z["np"], np.r_[0, np.cumsum(z["np"])[:-1]]
    O = {k: [] for k in ("ob_x", "ob_y", "ob_w", "ob_h", "ob_n", "ob_p", "ob_col", "ob_kind", "ob_sig",
                         "ob_wpx", "ob_hpx", "ob_masked")}
    no = []
    for i in range(len(npc)):
        a, b = int(poff[i]), int(poff[i] + npc[i])
        xs, ys, at, cs, es = (v[a:b].tolist() for v in (px, py, pa, pc, pe))
        if rule == "hudstrip":
            groups = group_strips(xs, ys, at, es)
        elif rule == "hudstrip32":
            groups = group_strips(xs, ys, at, es, masked_h=32)
        else:
            raise SystemExit(f"unknown grouping rule {rule}")
        for (g0, gn, gx0, gy0, wpx, hpx, masked) in groups:
            sl = slice(g0, g0 + gn)
            sig = signature(cs[sl], [q >> 7 for q in at[sl]], xs[sl], ys[sl], gx0, gy0, ordered=bool(masked))
            e0 = es[g0]
            kind = KIND_LIST if 50 <= e0 < 350 else KIND_HUD if 550 <= e0 <= 867 else KIND_FIXED if e0 < 50 else KIND_OTHER
            for k, v in zip(O, (gx0, gy0, (wpx + 15) >> 4, (hpx + 15) >> 4, gn, a + g0, at[g0] & 15, kind, sig,
                                wpx, hpx, masked)):
                O[k].append(v)
        no.append(len(groups))
    A = {k: np.array(v, dtype=np.uint64 if k == "ob_sig" else np.int32) for k, v in O.items()}
    A["no"] = np.array(no, dtype=np.int32)
    A["o_off"] = np.r_[0, np.cumsum(A["no"])[:-1]].astype(np.int64)
    out = Path(path).parent / f"objects_{rule}.npz"
    np.savez_compressed(out, **A)
    print(f"{out}: {len(A['ob_x'])} objects ({len(A['ob_x']) / max(len(no), 1):.1f} per snapshot), {time.time() - t0:.0f} s")
    return out


# ------------------------------------------------------------------------------------------------ loading
class Workload:
    """Loaded workload.npz with per-snapshot accessors (used by m2_cachesim.py and m2_budget.py)."""

    def __init__(self, path: Path, grouping: str = "grid") -> None:
        z = np.load(path)
        self.path = Path(path)
        self.grouping = grouping
        self.meta = json.loads(str(z["meta"]))
        for k in z.files:
            if k != "meta":
                setattr(self, k, z[k])
        if grouping != "grid":
            g = np.load(Path(path).parent / f"objects_{grouping}.npz")
            for k in g.files:
                setattr(self, k, g[k])
        elif not hasattr(self, "ob_wpx"):
            self.ob_wpx, self.ob_hpx = 16 * self.ob_w, 16 * self.ob_h
            self.ob_masked = np.zeros_like(self.ob_w)
        for k, dt in (("pc_x", np.int16), ("pc_y", np.int16), ("pc_code", np.uint16), ("pc_attr", np.uint8),
                      ("pc_ent", np.int16), ("ob_x", np.int16), ("ob_y", np.int16), ("ob_w", np.uint8),
                      ("ob_h", np.uint8), ("ob_n", np.int16), ("ob_col", np.uint8), ("ob_kind", np.uint8),
                      ("ob_wpx", np.int16), ("ob_hpx", np.int16), ("ob_masked", np.uint8)):
            setattr(self, k, getattr(self, k).astype(dt))     # compact in memory
        self.n = len(self.frame)
        # VRAM events grouped by snapshot index
        self.ev_start = np.searchsorted(self.ev_i, np.arange(self.n + 1)) if len(self.ev_i) else np.zeros(self.n + 1, int)

    def objects(self, i: int) -> range:
        o = int(self.o_off[i])
        return range(o, o + int(self.no[i]))

    def events(self, i: int) -> slice:
        return slice(int(self.ev_start[i]), int(self.ev_start[i + 1]))

    def gameplay(self) -> np.ndarray:
        """d5 = $20 play phase in a stage area ($10-$70), not a picture or a diamond wipe."""
        return ((self.d5 == 0x20) & (self.d6 >= 0x10) & (self.d6 <= 0x70)
                & (self.cover < WIN_W * WIN_H // 2) & (self.pal15 < 32))


def info(path: Path, grouping: str = "grid") -> None:
    w = Workload(path, grouping)
    print(json.dumps(w.meta, indent=1))
    g = w.gameplay()
    print(f"{'area':16s} {'snapshots':>9s} {'gameplay':>8s} {'2P':>6s} {'pieces p50':>10s} {'objects p50':>11s}")
    for d6 in sorted(set(w.d6.tolist())):
        m = w.d6 == d6
        mg = m & g
        if not mg.any():
            continue
        print(f"{AREA_NAMES.get(d6, hex(d6)):16s} {m.sum():9d} {mg.sum():8d} {(mg & (w.pl == 3)).sum():6d} "
              f"{np.median(w.np[mg]):10.0f} {np.median(w.no[mg]):11.0f}")


def inplay_mask(W: "Workload", path: Path) -> np.ndarray:
    """Per snapshot: both players in play (actor field $1C0588 = 1 in slots 0 and 1, recording-2p.md 4),
    from work-RAM samples every 60 frames (npz with frame, p1, p2), nearest sample."""
    z = np.load(path)
    both = (z["p1"] == 1) & (z["p2"] == 1)
    k = np.clip(np.searchsorted(z["frame"], W.frame), 1, len(z["frame"]) - 1)
    near = np.where(np.abs(z["frame"][k] - W.frame) < np.abs(z["frame"][k - 1] - W.frame), k, k - 1)
    return both[near]


def load_table(runs: list[tuple[str, Path, Path | None]], areas: list[int], json_out: Path | None = None,
               inplay: dict | None = None) -> str:
    """Sprite and CPU load per area for several runs side by side (gameplay snapshots; for a run
    labelled "... 2P" only snapshots with both players in the game, $1C01A9 = 3, and, if an in-play
    sample file is given for that label, both players in play). Ticks: cpu_frames.lua ticks.csv,
    d5 = $20, no scripted waits, cost = work + mean IRQ (as full2_cpu.py)."""
    import csv as _csv
    res = {}
    for label, wpath, cpudir in runs:
        W = Workload(wpath)
        g = W.gameplay()
        two = label.endswith("2P")
        if inplay and label in inplay:
            g = g & inplay_mask(W, inplay[label])
        world = (W.pc_ent < 550) | (W.pc_ent > 867)
        wcount = np.add.reduceat(world.astype(np.int64), W.p_off.astype(np.int64)) if len(W.p_off) else np.zeros(0)
        wcount = np.where(W.np > 0, wcount, 0)
        wobj = np.add.reduceat((W.ob_kind != KIND_HUD).astype(np.int64), W.o_off.astype(np.int64))
        wobj = np.where(W.no > 0, wobj, 0)
        T = None
        if cpudir:
            with open(Path(cpudir) / "ticks.csv") as f:
                rows = [r for r in _csv.DictReader(f)]
            T = {k: np.array([int(r[k]) for r in rows]) for k in ("start_frame", "work", "irq", "nirq", "idle_sec", "d6", "d5")}
            plf = np.zeros(int(W.frame.max()) + 2, dtype=np.int32)
            plf[W.frame] = W.pl
        for a in areas:
            m = g & (W.d6 == a)
            if two:
                m &= W.pl == 3
            if m.sum() < 100:
                continue
            r = {"snapshots": int(m.sum()),
                 "pieces": [float(np.percentile(W.np[m], q)) for q in (50, 99)] + [int(W.np[m].max())],
                 "world_pieces": [float(np.percentile(wcount[m], q)) for q in (50, 99)] + [int(wcount[m].max())],
                 "hud_pieces_p50": float(np.percentile((W.np - wcount)[m], 50)),
                 "world_objects": [float(np.percentile(wobj[m], q)) for q in (50, 99)]}
            if T is not None:
                tm = (T["d6"] == a) & (T["d5"] == 0x20) & (T["idle_sec"] == 0)
                if two:
                    tm &= plf[np.clip(T["start_frame"] + 1, 0, len(plf) - 1)] == 3
                if inplay and label in inplay:
                    okf = np.zeros(len(plf), dtype=bool)
                    okf[W.frame] = inplay_mask(W, inplay[label])
                    tm &= okf[np.clip(T["start_frame"] + 1, 0, len(plf) - 1)]
                tc = (T["work"][tm] + T["irq"][tm] / np.maximum(T["nirq"][tm], 1)).astype(float)
                if len(tc):
                    r["tick"] = [float(np.percentile(tc, 50)), float(np.percentile(tc, 99)), float(tc.max())]
                    r["ticks"] = int(len(tc))
            res.setdefault(AREA_NAMES.get(a, hex(a)), {})[label] = r
    L = ["| area | run | snapshots | pieces p50 / p99 / max | world pieces p50 / p99 / max | HUD pieces p50 | "
         "world objects p50 / p99 | tick k cycles p50 / p99 / max |", "|---|---|---:|---|---|---:|---|---|"]
    for area, by in res.items():
        for label, r in by.items():
            t = r.get("tick")
            L.append(f"| {area} | {label} | {r['snapshots']} | {r['pieces'][0]:.0f} / {r['pieces'][1]:.0f} / {r['pieces'][2]} | "
                     f"{r['world_pieces'][0]:.0f} / {r['world_pieces'][1]:.0f} / {r['world_pieces'][2]} | {r['hud_pieces_p50']:.0f} | "
                     f"{r['world_objects'][0]:.0f} / {r['world_objects'][1]:.0f} | "
                     + (f"{t[0] / 1e3:.1f} / {t[1] / 1e3:.1f} / {t[2] / 1e3:.1f}" if t else "-") + " |")
    if json_out:
        Path(json_out).write_text(json.dumps(res, indent=1) + "\n")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract")
    e.add_argument("capture", type=Path)
    e.add_argument("--out", type=Path, required=True)
    g = e.add_mutually_exclusive_group(required=True)
    g.add_argument("--timeline", type=Path, help="full2_timeline.lua timeline.csv")
    g.add_argument("--vbl", type=Path, help="m1_scenario.lua vbl.csv")
    g.add_argument("--ram-labels", action="store_true", help="labels from the work-RAM dumps (Phase 0 captures)")
    e.add_argument("--max-frames", type=int)
    s = sub.add_parser("info")
    s.add_argument("workload", type=Path)
    s.add_argument("--grouping", default="grid")
    r = sub.add_parser("regroup")
    r.add_argument("workload", type=Path)
    r.add_argument("--rule", default="hudstrip32", choices=("hudstrip", "hudstrip32"))
    ld = sub.add_parser("load", help="sprite and CPU load per area, runs side by side")
    ld.add_argument("--run", action="append", nargs=3, metavar=("LABEL", "WORKLOAD", "CPUDIR"), required=True,
                    help="label (ending in 2P = only snapshots with both players in), workload.npz, cpu_frames dir or -")
    ld.add_argument("--areas", default="10,20,22,31,40,41,50,51,52,60,61,70", help="hex d6 codes")
    ld.add_argument("--json")
    ld.add_argument("--inplay", action="append", nargs=2, metavar=("LABEL", "NPZ"), default=[],
                    help="work-RAM in-play samples (frame, p1, p2) for a run: keep only both-in-play snapshots")
    a = ap.parse_args()
    if a.cmd == "load":
        runs = [(l, Path(w), None if c == "-" else Path(c)) for l, w, c in a.run]
        print(load_table(runs, [int(x, 16) for x in a.areas.split(",")], a.json, {l: Path(p) for l, p in a.inplay}))
        return 0
    if a.cmd == "extract":
        lab = labels_timeline(a.timeline) if a.timeline else labels_vbl(a.vbl) if a.vbl else None
        extract(a.capture, a.out, lab, a.ram_labels, a.max_frames)
    elif a.cmd == "regroup":
        regroup(a.workload, a.rule)
    else:
        info(a.workload, a.grouping)
    return 0


if __name__ == "__main__":
    sys.exit(main())
