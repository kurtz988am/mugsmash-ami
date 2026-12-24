#!/usr/bin/env python3
"""Pass 2 of the video usage profile: aggregate analysed runs.

Reads <run>/frames.npz, blocks.npz, linehist.npy, groups.json, validate.json and
scroll_writes.txt (produced by video_capture.lua + video_analyze.py) for every
run given and writes, under --out (default build/video):

  summary.json            all aggregate numbers (per run and per scene label)
  tables.md               the same as markdown tables (pasted/condensed into
                          docs/analysis/video-profile.md)
  used_all.json           shared "used tiles" format, union over all runs
  used_<label>.json       ... per scene label (stage1, stage2, attract, ...)
  used_details.json       per label: FG/BG tile split, counts, colours, composite cells
  worst_<metric>.png      annotated renders of worst-case frames
  lineprofile.png         sprites-per-scanline profile

Scene labels come from work RAM sampled every 60 frames (see LABEL RULES below).

Usage:
  tools/.venv/bin/python tools/analysis/video_report.py build/video/runs/* [--out build/video] [--no-worst]
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from video_analyze import BLOCK, COLS  # noqa: E402
from video_gfx import N_BG, N_SPR  # noqa: E402

# ---------------------------------------------------------------------------
# LABEL RULES (work RAM, offsets from $1C0000). Found by correlating the 60-frame
# RAM dumps with what the screen shows in the recorded playthrough (full1) and
# checked on the attract and bot runs (see docs/analysis/video-profile.md):
#   $1C01A9  bitmask of players in the game (1 = P1, 3 = P1+P2); 0 in attract,
#            title, high-score table and character select
#   $1C0171  scene index of the current game: 0 stage 1 street, 1 POWER bonus
#            scene (1 player), 2 bonus scene (2 players), 3 stage 2 factory,
#            4 stage 3 part 1 (glass elevator; label "stage3_ninja" kept for
#            compatibility of the output names), 5 stage 3 part 2 (hotel);
#            later values not observed (no dataset reaches stage 4)
#   $1C0173  area / tileset index (0 street, 1 factory, 2 glass elevator, 3 hotel);
#            in attract it selects the background behind the title screens
#   $1C0199  0xFF during the 2-player bonus scene (scene 2); not used here
# Earlier hypotheses ($1C0175 = stage number, $1C0199 = "between stages") were
# wrong: $1C0175 drops to 0 in stage 3.
# ---------------------------------------------------------------------------
RAM_PLAYERS, RAM_SCENE, RAM_AREA = 0x1A9, 0x171, 0x173
SCENE_NAMES = {0: "stage1_street", 1: "stage1_bonus", 2: "stage1_bonus", 3: "stage2_factory",
               4: "stage3_ninja", 5: "stage3_hotel"}
BONUS_SCENES = {1, 2}
WIPE_PAL15_MIN = 32   # frames with >= this many visible palette-15 sprites are wipe transitions


def block_label(ram: np.ndarray) -> str:
    if ram[RAM_PLAYERS] == 0:
        return "attract"
    sc = int(ram[RAM_SCENE])
    return SCENE_NAMES.get(sc, f"scene{sc}")


def stage_of(label: str) -> str | None:
    """'stage2_factory' -> 'stage2' (per-stage used-tiles files); None for attract/unknown."""
    return label.split("_")[0] if label.startswith("stage") else None


def pct(v: np.ndarray, qs=(50, 95, 99)) -> dict:
    if len(v) == 0:
        return {}
    d = {f"p{q}": float(np.percentile(v, q)) for q in qs}
    d["max"] = int(v.max())
    d["mean"] = round(float(v.mean()), 2)
    return d


def signed9(d: np.ndarray) -> np.ndarray:
    d = d & 511
    return np.where(d >= 256, d - 512, d)


class Run:
    def __init__(self, path: Path):
        self.path = path
        self.name = path.name
        z = np.load(path / "frames.npz")
        assert list(z["cols"]) == COLS, f"{path}: frames.npz columns differ, re-run video_analyze.py"
        self.M = z["m"]
        self.lines = z["lines"]
        self.b = dict(np.load(path / "blocks.npz"))
        self.linehist = np.load(path / "linehist.npy")
        self.groups = json.loads((path / "groups.json").read_text())
        self.validate = json.loads((path / "validate.json").read_text())
        meta = (path / "meta.txt").read_text().strip() if (path / "meta.txt").exists() else ""
        self.meta = dict(kv.split("=") for kv in meta.split()) if meta else {}
        # labels per block (blocks without a RAM dump inherit the previous label)
        labels, last = [], "attract"
        for k in range(len(self.b["block"])):
            if self.b["has_ram"][k]:
                last = block_label(self.b["ram"][k])
            labels.append(last)
        self.blabels = labels
        bidx = {int(b): k for k, b in enumerate(self.b["block"])}
        self.flabels = np.array([labels[bidx[int(f) // BLOCK]] for f in self.col("frame")])
        # frames where sprites cover >= half the screen: wipes, title/portrait pictures
        self.fullscreen = self.col("spr_cover_px") >= 320 * 240 // 2
        # stage-start/end diamond wipes are drawn with many palette-15 sprites
        self.wipe = self.col("spr_pal15") >= WIPE_PAL15_MIN
        self.game = np.array([l != "attract" for l in self.flabels])
        self.action = np.array([l != "attract" and not l.endswith("_bonus") for l in self.flabels]) & ~self.fullscreen & ~self.wipe
        # optional supplemental pass (tools/analysis/video_extra.py)
        self.X = None
        if (path / "extra.npz").exists():
            zx = np.load(path / "extra.npz")
            self.xcols = list(zx["cols"])
            self.X = zx["m"]
            rows = np.clip(np.searchsorted(self.col("frame"), self.X[:, 0]), 0, len(self.M) - 1)
            self.xrow = rows                      # row of M for each extra sample
            self.xlabels = self.flabels[rows]
            self.extra = json.loads((path / "extra.json").read_text())
            zr = np.load(path / "extra_ref.npz")
            blab = {int(b): labels[k] for k, b in enumerate(self.b["block"])}
            self.ref = {}      # label -> [sprite, fg, bg] referenced bitsets (unpacked bool)
            for k, blk in enumerate(zr["block"]):
                lab = blab.get(int(blk), "attract")
                cur = self.ref.setdefault(lab, [np.zeros(N_SPR, bool), np.zeros(N_BG, bool), np.zeros(N_BG, bool)])
                cur[0] |= np.unpackbits(zr["spr"][k])[:N_SPR].astype(bool)
                cur[1] |= np.unpackbits(zr["fg"][k])[:N_BG].astype(bool)
                cur[2] |= np.unpackbits(zr["bg"][k])[:N_BG].astype(bool)

    def col(self, c):
        return self.M[:, COLS.index(c)]

    def bits(self, key, k, n):
        return np.unpackbits(self.b[key][k])[:n].astype(bool)


def scroll_writes(run: Path):
    p = run / "scroll_writes.txt"
    per_frame = Counter()
    vpos = Counter()
    order = Counter()
    seq = defaultdict(list)
    if not p.exists():
        return {}
    with p.open() as f:
        for line in f:
            parts = line.split()
            if len(parts) < 4:
                continue
            fr, off, v = int(parts[0]), int(parts[1]), int(parts[3])
            per_frame[fr] += 1
            vpos[v] += 1
            seq[fr].append(off)
    for fr, s in seq.items():
        order[",".join(map(str, s))] += 1
    hist = Counter(per_frame.values())
    in_vis = sum(c for v, c in vpos.items() if 8 <= v < 248)
    return {
        "writes_total": sum(per_frame.values()),
        "frames_with_writes": len(per_frame),
        "writes_per_frame_hist": dict(sorted(hist.items())),
        "write_order_top": dict(order.most_common(5)),
        "vpos_hist_top": dict(vpos.most_common(12)),
        "writes_during_visible_lines_8_247": in_vis,
    }


def episodes(mask: np.ndarray, gap: int = 4):
    """Runs of True allowing gaps of <= gap frames; returns list of (start, end) indices."""
    idx = np.nonzero(mask)[0]
    out = []
    if len(idx) == 0:
        return out
    s = p = idx[0]
    for i in idx[1:]:
        if i - p > gap:
            out.append((s, p))
            s = i
        p = i
    out.append((s, p))
    return out


def analyse_label_frames(runs, sel_fn):
    """Concatenate per-frame metrics of all frames selected by sel_fn(run) -> bool mask."""
    parts = [r.M[sel_fn(r)] for r in runs]
    return np.concatenate(parts) if parts else np.zeros((0, len(COLS)), np.int64)


def metric_table(M):
    g = lambda c: M[:, COLS.index(c)]
    keys = ["spr_nonzero", "spr_vis", "spr_vis_nb", "spr_offscreen_nz", "spr_blank_vis", "spr_opaque_px",
            "spr_cover_px", "spr_line_bbox", "spr_line_opq", "spr_line_bbox_play", "spr_pals", "spr_tiles",
            "spr_flipx", "spr_bit6", "spr_num_hi", "w_spr", "chg_spr",
            "w_v0", "w_v1", "chg_v0", "chg_v1", "fg_tiles_vis", "bg_tiles_vis", "fg_opaque_px", "fg_final_px",
            "fg_flip_vis", "bg_flip_vis", "fg_attr_x", "bg_attr_x", "fg_code_hi", "bg_code_hi",
            "w_pal", "chg_pal", "w_scr",
            "rgb", "idx", "idx_spr", "idx_fg", "idx_bg", "rgb_spr", "rgb_fg", "rgb_bg",
            "pals_vis_spr", "pals_vis_fg", "pals_vis_bg", "rgb_pal_used", "combo_vis"]
    out = {}
    for k in keys:
        v = g(k)
        if k == "combo_vis":
            v = v[g("same_scroll") == 1]
        if k.startswith("chg_"):
            v = v[v >= 0]
        out[k] = pct(v)
    return out


def union_label(runs, label):
    spr = np.zeros(N_SPR, bool)
    fg = np.zeros(N_BG, bool)
    bg = np.zeros(N_BG, bool)
    idx = np.zeros(0x300, bool)
    pal = np.zeros(48, bool)
    palchg = np.zeros(0x300, np.int64)
    rgb = {k: set() for k in ("all", "spr", "fg", "bg", "spr_mid")}
    combo = set()
    nfr = 0
    for r in runs:
        b = r.b
        for k, lab in enumerate(r.blabels):
            if label != "*" and (lab not in label if isinstance(label, (set, tuple, list)) else lab != label):
                continue
            spr |= r.bits("spr", k, N_SPR)
            fg |= r.bits("fg", k, N_BG)
            bg |= r.bits("bg", k, N_BG)
            idx |= b["idx"][k]
            pal |= b["pal"][k]
            palchg += b["palchg"][k]
            for key in rgb:
                arr, off = b[f"rgb_{key}"], b[f"rgb_{key}_off"]
                rgb[key].update(arr[off[k]:off[k + 1]].tolist())
            combo.update(b["combo"][b["combo_off"][k]:b["combo_off"][k + 1]].tolist())
            nfr += int(b["nfr"][k])
    return dict(spr=spr, fg=fg, bg=bg, idx=idx, pal=pal, palchg=palchg, rgb=rgb, combo=combo, nfr=nfr)


def line_bands(L: np.ndarray) -> dict:
    """L: frames x 240 sprites-per-line counts -> per 40-line band max and p99/p50 of the band max."""
    out = {}
    if len(L) == 0:
        return out
    for y0 in range(0, 240, 40):
        bm = L[:, y0:y0 + 40].max(1)
        out[f"{y0 + 8}-{y0 + 47}"] = {"max": int(bm.max()), "p99": float(np.percentile(bm, 99)),
                                      "p50": float(np.percentile(bm, 50))}
    allm = L.max(1)
    out["all"] = {"max": int(allm.max()), "p99": float(np.percentile(allm, 99)), "p50": float(np.percentile(allm, 50))}
    return out


def worst_frames(runs, out: Path, metrics, sel, prefix, per_metric=1):
    """Render annotated worst-case frames (sprite boxes, per-line counts, layer stats)."""
    from PIL import Image, ImageDraw
    from video_capture_io import read_capture
    from video_gfx import Renderer, VIS_Y0, W, H
    from video_analyze import group_sprites
    want = defaultdict(dict)   # run -> frame -> [metric names]
    picks = []
    for m in metrics:
        best = []
        for r in runs:
            msk = sel(r)
            if not msk.any():
                continue
            v = np.where(msk, r.col(m), -1)
            k = int(np.argmax(v))
            best.append((int(v[k]), r, int(r.col("frame")[k])))
        best.sort(key=lambda t: -t[0])
        for val, r, f in best[:per_metric]:
            want[r.name].setdefault(f, []).append(m)
            picks.append({"metric": m, "value": val, "run": r.name, "frame": f,
                          "label": str(r.flabels[np.searchsorted(r.col("frame"), f)])})
    R = Renderer()
    pal_cols = [(230, 25, 75), (60, 180, 75), (255, 225, 25), (0, 130, 200), (245, 130, 48), (145, 30, 180),
                (70, 240, 240), (240, 50, 230), (210, 245, 60), (250, 190, 212), (0, 128, 128), (220, 190, 255),
                (170, 110, 40), (255, 250, 200), (128, 0, 0), (170, 255, 195)]
    for r in runs:
        if r.name not in want:
            continue
        frames = want[r.name]
        for fr in read_capture(r.path / "capture.vfr.gz"):
            if fr.frame not in frames:
                continue
            sc = tuple(v & 511 for v in fr.scroll)
            idx, s, vis = R.render(fr.vram0, fr.vram1, fr.spr, sc)
            rgb = R.to_rgb(idx, fr.pal)
            S = 3
            img = Image.fromarray(rgb).resize((W * S, H * S), Image.NEAREST)
            canvas = Image.new("RGB", (W * S + 260, H * S + 40), (24, 24, 24))
            canvas.paste(img, (0, 40))
            d = ImageDraw.Draw(canvas)
            vi = [i for i in np.nonzero(vis)[0] if R.spr_npix[s["code"][i]] > 0]
            groups = group_sprites(s, vi)
            line = np.zeros(H, int)
            for gi, g in enumerate(groups):
                c = pal_cols[gi % len(pal_cols)]
                for i in g:
                    x, y = int(s["x"][i]), int(s["y"][i]) - VIS_Y0
                    d.rectangle([x * S, 40 + y * S, (x + 16) * S - 1, 40 + (y + 16) * S - 1], outline=c)
                    line[max(y, 0):max(min(y + 16, H), 0)] += 1
            for y in range(H):
                if line[y]:
                    d.line([W * S + 4, 40 + y * S + 1, W * S + 4 + line[y] * 6, 40 + y * S + 1], fill=(255, 255, 0), width=S)
            for xx in (8, 16, 24, 32):
                d.line([W * S + 4 + xx * 6, 40, W * S + 4 + xx * 6, 40 + H * S], fill=(90, 90, 90))
                d.text((W * S + 4 + xx * 6 - 6, 26), str(xx), fill=(200, 200, 200))
            cnt = np.bincount(idx.ravel(), minlength=0x300)
            pres = np.nonzero(cnt)[0]
            from video_gfx import pal_rgb
            lut = pal_rgb(fr.pal)
            txt = (f"{r.name} frame {fr.frame} [{r.flabels[np.searchsorted(r.col('frame'), fr.frame)]}]  "
                   f"worst: {','.join(frames[fr.frame])}   sprites visible non-blank {len(vi)} in {len(groups)} groups, "
                   f"max {line.max()}/line   distinct RGB {len(np.unique(lut[pres]))}  colour-RAM entries {len(pres)}")
            d.text((6, 6), txt, fill=(255, 255, 255))
            d.text((W * S + 6, 6), "sprites per scanline", fill=(255, 255, 0))
            for m in frames[fr.frame]:
                canvas.save(out / f"{prefix}{m}.png")
    return picks


def line_profile_png(lineprof_max, lineprof_p99, out: Path):
    from PIL import Image, ImageDraw
    H = len(lineprof_max)
    S = 6
    img = Image.new("RGB", (40 * S + 60, H * 2 + 30), (20, 20, 20))
    d = ImageDraw.Draw(img)
    for y in range(H):
        d.line([50, 20 + 2 * y, 50 + lineprof_max[y] * S, 20 + 2 * y], fill=(220, 80, 80), width=2)
        d.line([50, 20 + 2 * y, 50 + lineprof_p99[y] * S, 20 + 2 * y], fill=(240, 200, 60), width=2)
    for x in (4, 8, 16, 24, 32):
        d.line([50 + x * S, 20, 50 + x * S, 20 + 2 * H], fill=(90, 90, 90))
        d.text((50 + x * S - 4, 6), str(x), fill=(200, 200, 200))
    for y in range(0, H, 40):
        d.text((4, 20 + 2 * y - 4), str(y + 8), fill=(200, 200, 200))
    d.text((52, 20 + 2 * H + 2), "red=max, yellow=p99 sprites on line (visible non-blank 16x16 pieces)", fill=(220, 220, 220))
    img.save(out / "lineprofile.png")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, default=Path("build/video"))
    ap.add_argument("--no-worst", action="store_true")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    runs = [Run(p) for p in a.runs if (p / "frames.npz").exists()]
    summary = {"runs": {}, "labels": {}, "overall": {}}

    # ---------------- per run ----------------
    for r in runs:
        g = r.col
        lab_counts = Counter(r.flabels.tolist())
        fx, bx, fy, by = g("fg_x"), g("bg_x"), g("fg_y"), g("bg_y")
        r0, r1, r2, r3 = g("r0"), g("r1"), g("r2"), g("r3")
        game = np.array([l != "attract" for l in r.flabels])
        dxb = signed9(np.diff(bx))
        dxf = signed9(np.diff(fx))
        g_ = game[1:]
        summary["runs"][r.name] = {
            "meta": r.meta,
            "frames": int(len(r.M)),
            "labels_frames": dict(sorted(lab_counts.items())),
            "scenes_reached": sorted({l for l in lab_counts if l != "attract"}),
            "validation_snapshots": len(r.validate),
            "validation_mismatching_snapshots": sum(1 for v in r.validate.values() if v != 0),
            "scroll": {
                "game_frames": int(game.sum()),
                "raw_r0_minus_r2_hist": dict(Counter(((r0 - r2) & 511)[game].tolist()).most_common(5)),
                "raw_r1_eq_r3_frac": float(np.mean((r1 == r3)[game])) if game.any() else None,
                "applied_same_scroll_frac": float(np.mean(g("same_scroll")[game])) if game.any() else None,
                "applied_fgx_minus_bgx_hist": dict(Counter(signed9(fx - bx)[game].tolist()).most_common(6)),
                "bg_dx_per_frame_hist_game": dict(sorted(Counter(dxb[g_].tolist()).items())),
                "fg_dx_per_frame_hist_game": dict(sorted(Counter(dxf[g_].tolist()).items())),
                "bg_y_values_game": dict(Counter(by[game].tolist()).most_common(6)),
                "fg_y_values_game": dict(Counter(fy[game].tolist()).most_common(6)),
                "bg_y_values_all": dict(Counter(by.tolist()).most_common(8)),
                "fg_y_values_all": dict(Counter(fy.tolist()).most_common(8)),
                "writes": scroll_writes(r.path),
            },
            "groups": r.groups,
        }

    # ---------------- per label ----------------
    labels = sorted({l for r in runs for l in r.blabels})
    for lab in labels + ["*game*", "*action*"]:
        if lab == "*game*":
            sel = lambda r: r.game
        elif lab == "*action*":
            sel = lambda r: r.action
        else:
            sel = lambda r, lab=lab: r.flabels == lab
        M = analyse_label_frames(runs, sel)
        if len(M) == 0:
            continue
        ent = {"frames": int(len(M)), "runs": sorted({r.name for r in runs if sel(r).any()}),
               "metrics": metric_table(M)}
        # palette activity
        g = lambda c: M[:, COLS.index(c)]
        chg = g("chg_pal")
        ent["palette_frames_with_changes"] = int((chg > 0).sum())
        ent["palette_frames_with_writes"] = int((g("w_pal") > 0).sum())
        ent["frames_tilemap_full_rewrite_v1"] = int((g("chg_v1") >= 512).sum())
        ent["frames_tilemap_full_rewrite_v0"] = int((g("chg_v0") >= 512).sum())
        ent["frames_v1_changes"] = int((g("chg_v1") > 0).sum())
        ent["frames_v0_changes"] = int((g("chg_v0") > 0).sum())
        ent["chg_v1_hist_top"] = dict(Counter(g("chg_v1")[g("chg_v1") > 0].tolist()).most_common(8))
        ent["chg_v0_hist_top"] = dict(Counter(g("chg_v0")[g("chg_v0") > 0].tolist()).most_common(8))
        if not lab.startswith("*"):
            U = union_label(runs, lab)
            ent["union"] = {
                "sprite_tiles": int(U["spr"].sum()),
                "fg_tiles": int(U["fg"].sum()),
                "bg_tiles": int(U["bg"].sum()),
                "fg_or_bg_tiles": int((U["fg"] | U["bg"]).sum()),
                "fg_and_bg_tiles": int((U["fg"] & U["bg"]).sum()),
                "palettes": np.nonzero(U["pal"])[0].tolist(),
                "colour_ram_entries_visible": int(U["idx"].sum()),
                "colour_ram_entries_visible_spr": int(U["idx"][:0x100].sum()),
                "colour_ram_entries_visible_fg": int(U["idx"][0x100:0x200].sum()),
                "colour_ram_entries_visible_bg": int(U["idx"][0x200:].sum()),
                "distinct_rgb_visible": len(U["rgb"]["all"]),
                "distinct_rgb_visible_spr": len(U["rgb"]["spr"]),
                "distinct_rgb_visible_spr_lines_48_231": len(U["rgb"]["spr_mid"]),
                "distinct_rgb_visible_fg": len(U["rgb"]["fg"]),
                "distinct_rgb_visible_bg": len(U["rgb"]["bg"]),
                "distinct_rgb_visible_fg_or_bg": len(U["rgb"]["fg"] | U["rgb"]["bg"]),
                "composite_cells_bg_fg": len(U["combo"]),
                "palette_entries_changed": int((U["palchg"] > 0).sum()),
                "palette_entries_changed_spr_fg_bg": [int((U["palchg"][a:a + 0x100] > 0).sum()) for a in (0, 0x100, 0x200)],
                "palette_changes_top_entries": {hex(int(i)): int(U["palchg"][i]) for i in np.argsort(-U["palchg"])[:8] if U["palchg"][i] > 0},
            }
            ent["union_frames"] = U["nfr"]
            # used tiles json (shared format)
            name = lab
            used = {"sprites": np.nonzero(U["spr"])[0].tolist(),
                    "bgtiles": np.nonzero(U["fg"] | U["bg"])[0].tolist(),
                    "palettes": np.nonzero(U["pal"])[0].tolist()}
            (a.out / f"used_{name}.json").write_text(json.dumps(used))
        ent["sprites_per_line_bands"] = line_bands(np.concatenate([r.lines[sel(r)] for r in runs]))
        ent["fullscreen_sprite_frames"] = int(sum(int((r.fullscreen & sel(r)).sum()) for r in runs))
        ent["wipe_frames"] = int(sum(int((r.wipe & sel(r)).sum()) for r in runs))
        ent["sprites_per_palette_mean"] = [round(float(g(f"spr_pal{i}").mean()), 2) for i in range(16)]
        ent["sprites_per_palette_max"] = [int(g(f"spr_pal{i}").max()) for i in range(16)]
        xs = [(r, sel(r)[r.xrow]) for r in runs if r.X is not None]
        if xs and any(m.any() for _, m in xs):
            XC = xs[0][0].xcols
            XM = np.concatenate([r.X[m] for r, m in xs])
            ent["extra_frames_sampled"] = int(len(XM))
            ent["extra_metrics"] = {c: pct(XM[:, i]) for i, c in enumerate(XC) if c != "frame"}
        summary["labels"][lab] = ent

    # per-stage unions (stage1 = street + bonus scenes, stage3 = glass elevator + hotel)
    summary["stages"] = {}
    for st in sorted({stage_of(l) for l in labels if stage_of(l)}):
        labs = {l for l in labels if stage_of(l) == st}
        U = union_label(runs, labs)
        used = {"sprites": np.nonzero(U["spr"])[0].tolist(),
                "bgtiles": np.nonzero(U["fg"] | U["bg"])[0].tolist(),
                "palettes": np.nonzero(U["pal"])[0].tolist()}
        (a.out / f"used_{st}.json").write_text(json.dumps(used))
        summary["stages"][st] = {"labels": sorted(labs), "frames": U["nfr"], "sprite_tiles": int(U["spr"].sum()),
                                 "fg_tiles": int(U["fg"].sum()), "bg_tiles": int(U["bg"].sum()),
                                 "bgtiles_total": int((U["fg"] | U["bg"]).sum()),
                                 "fg_and_bg_tiles": int((U["fg"] & U["bg"]).sum()),
                                 "palettes": used["palettes"], "n_palettes": len(used["palettes"]),
                                 "colour_ram_entries_visible": int(U["idx"].sum()),
                                 "distinct_rgb_visible": len(U["rgb"]["all"]),
                                 "distinct_rgb_visible_fg_or_bg": len(U["rgb"]["fg"] | U["rgb"]["bg"]),
                                 "distinct_rgb_visible_spr": len(U["rgb"]["spr"]),
                                 "composite_cells_bg_fg": len(U["combo"])}

    # palette fade episodes per run (game + attract)
    for r in runs:
        chg = r.col("chg_pal")
        eps = episodes(chg > 0, gap=4)
        fades = []
        for s, e in eps:
            tot = int(chg[s:e + 1].sum())
            fades.append({"start": int(r.col("frame")[s]), "end": int(r.col("frame")[e]), "frames": int(e - s + 1),
                          "entries_changed_sum": tot, "max_per_frame": int(chg[s:e + 1].max()),
                          "label": str(r.flabels[s])})
        big = [f for f in fades if f["entries_changed_sum"] >= 256]
        summary["runs"][r.name]["palette_episodes"] = {
            "count": len(fades), "count_ge256_entries": len(big),
            "examples_ge256": big[:12],
            "small_examples": [f for f in fades if f["entries_changed_sum"] < 256][:12]}

    # sprites per scanline profile over action frames (stage gameplay, no full-screen sprite scenes)
    LA = np.concatenate([r.lines[r.action] for r in runs]) if any(r.action.any() for r in runs) else np.zeros((1, 240), np.uint8)
    lmax = LA.max(0).astype(int)
    lp99 = np.percentile(LA, 99, axis=0).astype(int)
    summary["overall"]["sprites_per_line_action"] = {
        "frames": int(len(LA)), "per_line_max": lmax.tolist(), "per_line_p99": lp99.tolist()}
    line_profile_png(lmax, lp99, a.out)

    # overall union over everything
    U = union_label(runs, "*")
    used = {"sprites": np.nonzero(U["spr"])[0].tolist(),
            "bgtiles": np.nonzero(U["fg"] | U["bg"])[0].tolist(),
            "palettes": np.nonzero(U["pal"])[0].tolist()}
    (a.out / "used_all.json").write_text(json.dumps(used))
    summary["overall"]["union_all"] = {"sprite_tiles": int(U["spr"].sum()), "fg_tiles": int(U["fg"].sum()),
                                       "bg_tiles": int(U["bg"].sum()),
                                       "bgtiles_total": int((U["fg"] | U["bg"]).sum()),
                                       "palettes": len(used["palettes"]),
                                       "distinct_rgb": len(U["rgb"]["all"]), "composite_cells": len(U["combo"]),
                                       "sprite_tiles_of_rom": N_SPR, "bg_tiles_of_rom": N_BG}
    # groups merged
    sz = Counter()
    dims = Counter()
    gmax = 0
    for r in runs:
        if r.name.startswith("attract"):
            continue
        sz.update({int(k): v for k, v in r.groups["size_hist"].items()})
        dims.update(r.groups["dims_hist"])
        gmax = max(gmax, r.groups["groups_per_frame_max"])
    summary["overall"]["metasprites_bot_runs"] = {"size_hist": dict(sorted(sz.items())),
                                                  "dims_top": dict(dims.most_common(15)),
                                                  "groups_per_frame_max": gmax}
    details = {lab: summary["labels"][lab].get("union") for lab in summary["labels"] if not lab.startswith("*")}
    # supplemental pass: sprite-RAM bit usage, unused-entry marking, referenced (superset) tile sets
    xr = [r for r in runs if r.X is not None]
    if xr:
        orw = lambda key: [f"{v:04x}" for v in np.bitwise_or.reduce(
            np.array([[int(w, 16) for w in r.extra[key]] for r in xr]), axis=0)]
        summary["overall"]["sprite_ram"] = {
            "word_or_all_entries": orw("sprite_word_or_all_entries"),
            "word_or_active_entries": orw("sprite_word_or_active_entries"),
            "unused_entries_total": sum(r.extra["unused_entries_total"] for r in xr),
            "unused_entries_all_zero": sum(r.extra["unused_entries_all_zero"] for r in xr),
            "frames": sum(r.extra["frames"] for r in xr),
            "frames_active_entries_packed_from_0": sum(r.extra["frames_active_entries_packed_from_0"] for r in xr),
            "vram0_attr_or": f"{np.bitwise_or.reduce([int(r.extra['vram0_attr_or'], 16) for r in xr]):04x}",
            "vram1_attr_or": f"{np.bitwise_or.reduce([int(r.extra['vram1_attr_or'], 16) for r in xr]):04x}",
            "per_run": {r.name: {k: r.extra[k] for k in ("sprite_word_or_all_entries", "sprite_word_or_active_entries",
                                                          "vram0_attr_or", "vram1_attr_or",
                                                          "unused_nonzero_patterns_top")} for r in xr},
        }
        reflabs = sorted({l for r in xr for l in r.ref})
        stages = sorted({stage_of(l) for l in reflabs if stage_of(l)})
        refsum = {}
        for st in stages:
            sp, tb = np.zeros(N_SPR, bool), np.zeros(N_BG, bool)
            for r in xr:
                for l, (r_sp, r_fg, r_bg) in r.ref.items():
                    if stage_of(l) == st:
                        sp |= r_sp; tb |= r_fg | r_bg
            pals = (summary["stages"].get(st) or {}).get("palettes", [])
            (a.out / f"referenced_{st}.json").write_text(json.dumps(
                {"sprites": np.nonzero(sp)[0].tolist(), "bgtiles": np.nonzero(tb)[0].tolist(), "palettes": pals}))
            refsum[st] = {"sprite_tiles": int(sp.sum()), "bgtiles_total": int(tb.sum())}
        tot = [np.zeros(N_SPR, bool), np.zeros(N_BG, bool)]
        for lab in reflabs:
            sp, tb = np.zeros(N_SPR, bool), np.zeros(N_BG, bool)
            fgc, bgc = np.zeros(N_BG, bool), np.zeros(N_BG, bool)
            for r in xr:
                if lab in r.ref:
                    r_sp, r_fg, r_bg = r.ref[lab]
                    sp |= r_sp; fgc |= r_fg; bgc |= r_bg
            tb = fgc | bgc
            tot[0] |= sp; tot[1] |= tb
            pals = (summary["labels"].get(lab, {}).get("union") or {}).get("palettes", [])
            (a.out / f"referenced_{lab}.json").write_text(json.dumps(
                {"sprites": np.nonzero(sp)[0].tolist(), "bgtiles": np.nonzero(tb)[0].tolist(), "palettes": pals}))
            refsum[lab] = {"sprite_tiles": int(sp.sum()), "fg_tiles": int(fgc.sum()), "bg_tiles": int(bgc.sum()),
                           "bgtiles_total": int(tb.sum())}
        (a.out / "referenced_all.json").write_text(json.dumps(
            {"sprites": np.nonzero(tot[0])[0].tolist(), "bgtiles": np.nonzero(tot[1])[0].tolist(),
             "palettes": summary["overall"]["union_all"] and used["palettes"]}))
        refsum["all"] = {"sprite_tiles": int(tot[0].sum()), "bgtiles_total": int(tot[1].sum())}
        summary["overall"]["referenced"] = refsum
    (a.out / "used_details.json").write_text(json.dumps(details, indent=1))

    if not a.no_worst:
        summary["worst_action"] = worst_frames(runs, a.out, ["spr_vis_nb", "spr_opaque_px", "spr_line_bbox_play",
                                                             "rgb", "idx", "rgb_pf", "rgb_spr_mid", "fg_opaque_px"],
                                               sel=lambda r: r.action, prefix="worst_action_")
        summary["worst_any"] = worst_frames(runs, a.out, ["spr_vis_nb", "spr_opaque_px", "spr_line_bbox", "rgb", "idx"],
                                            sel=lambda r: np.ones(len(r.M), bool), prefix="worst_any_")
    (a.out / "summary.json").write_text(json.dumps(summary, indent=1, default=int))
    write_tables(summary, a.out / "tables.md")
    print(f"wrote {a.out}/summary.json, tables.md, used_*.json", file=sys.stderr)
    return 0


def write_tables(S, path: Path):
    L = []
    L.append("# Video profile tables (generated by tools/analysis/video_report.py)\n")
    L.append("## Runs\n")
    L.append("| run | frames | labels (frames) | snapshots validated (mismatching) |")
    L.append("|---|---|---|---|")
    for n, r in S["runs"].items():
        L.append(f"| {n} | {r['frames']} | {', '.join(f'{k}:{v}' for k, v in r['labels_frames'].items())} | "
                 f"{r['validation_snapshots']} ({r['validation_mismatching_snapshots']}) |")
    keys = ["spr_vis_nb", "spr_opaque_px", "spr_cover_px", "spr_line_bbox", "spr_line_bbox_play", "spr_pals", "spr_tiles",
            "spr_flipx", "w_spr", "chg_spr", "chg_v0", "chg_v1", "w_v0", "w_v1", "fg_tiles_vis", "bg_tiles_vis",
            "fg_opaque_px", "w_pal", "chg_pal", "rgb", "idx", "rgb_spr", "rgb_fg", "rgb_bg", "idx_spr", "idx_fg",
            "idx_bg", "pals_vis_spr", "pals_vis_fg", "pals_vis_bg", "rgb_pal_used", "combo_vis"]
    for lab, e in S["labels"].items():
        L.append(f"\n## {lab}  ({e['frames']} frames; runs: {', '.join(e['runs'])})\n")
        L.append("| metric | p50 | p95 | p99 | max | mean |")
        L.append("|---|---|---|---|---|---|")
        for k in keys:
            m = e["metrics"].get(k)
            if m:
                L.append(f"| {k} | {m['p50']:g} | {m['p95']:g} | {m['p99']:g} | {m['max']} | {m['mean']} |")
        for k, m in (e.get("extra_metrics") or {}).items():
            if m:
                L.append(f"| x:{k} | {m['p50']:g} | {m['p95']:g} | {m['p99']:g} | {m['max']} | {m['mean']} |")
        if "union" in e:
            u = e["union"]
            L.append("")
            L.append("| union over label | value |")
            L.append("|---|---|")
            for k, v in u.items():
                L.append(f"| {k} | {v} |")
    path.write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    sys.exit(main())
