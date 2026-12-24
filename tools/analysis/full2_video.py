#!/usr/bin/env python3
"""Video load of the full2 recording per stage area: sprites, scroll, tilemaps, palette, blits.

Two passes (outputs under build/full2/, never tracked):
  blit    reads build/full2/video/capture.vfr.gz (tools/mame/lua/video_capture.lua) and, for
          every --step'th frame, counts HUD and world sprite pieces and the blitter words per
          bitplane of the world pieces under the three strategies of video_blitcost.py
          (piece, trimmed rows, grouped metasprite boxes); HUD = sprite RAM 550-867.
          -> build/full2/video_blit.npz
  report  combines video_blit.npz with build/full2/video/frames.npz (video_analyze.py) and
          build/full2/segments.json (full2_timeline.py) and prints Markdown tables per area
          and per stage -> build/full2/video_stats.json
  scroll  per area from frames.npz: raw X registers of the two layers (r0 - r2 differs from the
          constant 4 when the layers scroll independently), scrolled pixels per layer and
          direction, runs of frames with a Y other than the fixed 504, tile entries changed per
          frame, and the ending -> stdout

Frame classes as in video-profile.md: "action" = gameplay areas (d6 $10-$70, not the bonus
phases d5 = $50) minus frames whose sprites cover half the screen (pictures, wipes) and frames
with >= 32 visible palette-15 pieces (diamond wipes).
BOB demand = world words per plane / 32 (16x16-BOB equivalents); capacity = measured emulated
BOBs per 50 Hz frame (toolchain.md section 5, blitter-nasty on: A1200 8 planes 35.8, A500 4 planes
52.5) x 60 % of the frame, as in video-profile.md section 8.0. All capacity numbers are emulated.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from video_analyze import COLS, group_sprites  # noqa: E402
from video_capture_io import read_capture  # noqa: E402
from video_gfx import H, VIS_Y0, W, Renderer  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "build" / "full2"
HUD_LO, HUD_HI = 550, 867
CAP = {"A1200 8 planes": 35.8 * 0.6, "A500 4 planes": 52.5 * 0.6}
BLIT_KEYS = ("frame", "hud_pieces", "world_pieces", "world_groups", "w_piece", "w_trim", "w_group")


def blit_pass(step: int) -> None:
    R = Renderer()
    rows_opq = R.spr_opaque.any(2)
    rec = {k: [] for k in BLIT_KEYS}
    slot = np.arange(1024)
    for fr in read_capture(OUT / "video" / "capture.vfr.gz"):
        if fr.frame % step:
            continue
        s = R.decode_sprites_ram(fr.spr)
        act = R.visible_mask(s) & (R.spr_npix[s["code"]] > 0)
        hud = act & (slot >= HUD_LO) & (slot <= HUD_HI)
        wi = np.nonzero(act & ~hud)[0]
        y = s["y"][wi] - VIS_Y0
        vis_rows = np.clip(np.minimum(y + 16, H) - np.maximum(y, 0), 0, 16)
        trim = 0
        for i, yy in zip(wi, y):
            lo, hi = max(0, -yy), min(16, H - yy)
            trim += 2 * int(rows_opq[s["code"][i]][lo:hi].sum()) if hi > lo else 0
        gw = 0
        groups = group_sprites(s, wi) if len(wi) else []
        for g in groups:
            xs, ys = s["x"][g], s["y"][g] - VIS_Y0
            x0, x1 = max(int(xs.min()), 0), min(int(xs.max()) + 16, W)
            y0, y1 = max(int(ys.min()), 0), min(int(ys.max()) + 16, H)
            if x1 > x0 and y1 > y0:
                gw += ((x1 - x0 + 15) // 16 + 1) * (y1 - y0)
        for k, v in zip(BLIT_KEYS, (fr.frame, int(hud.sum()), len(wi), len(groups), int((2 * vis_rows).sum()), trim, gw)):
            rec[k].append(v)
        if fr.frame % 20000 == 0:
            print("blit", fr.frame, file=sys.stderr, flush=True)
    np.savez_compressed(OUT / "video_blit.npz", **{k: np.array(v) for k, v in rec.items()})


def pct(v):
    v = np.asarray(v, dtype=float)
    if len(v) == 0:
        return None
    return {"p50": float(np.percentile(v, 50)), "p99": float(np.percentile(v, 99)), "max": float(v.max()),
            "mean": float(v.mean())}


def report() -> None:
    z = np.load(OUT / "video" / "frames.npz")
    assert list(z["cols"]) == COLS
    M, lines = z["m"], z["lines"]
    col = lambda c: M[:, COLS.index(c)]  # noqa: E731
    seg = json.loads((OUT / "segments.json").read_text())
    segs, ev = seg["segments"], seg["events"]
    starts = np.array([s["f0"] for s in segs])
    fr = col("frame")
    si = np.searchsorted(starts, fr, side="right") - 1
    d6 = np.array([segs[i]["d6"] for i in si])
    bonus = np.array([segs[i]["label"].startswith("bonus") for i in si])
    ch = [(e["frame"], int(e["what"].split("->")[1])) for e in ev if e["what"].startswith("players")]
    pf = np.array([0] + [f for f, _ in ch]); pv = np.array([0] + [p for _, p in ch])
    players = pv[np.searchsorted(pf, fr, side="right") - 1]
    fullscreen = col("spr_cover_px") >= W * H // 2
    wipe = col("spr_pal15") >= 32
    gameplay = (d6 >= 0x10) & (d6 <= 0x70) & ~bonus
    action = gameplay & ~fullscreen & ~wipe
    B = dict(np.load(OUT / "video_blit.npz"))
    brow = np.clip(np.searchsorted(fr, B["frame"]), 0, len(fr) - 1)
    bact = action[brow]
    bsi = si[brow]
    # sprites per scanline below the top HUD band (screen lines >= 48 -> rows 40.. of the 240)
    line_max = lines.max(1)
    line_play = lines[:, 40:].max(1)
    bx, fx = col("bg_x"), col("fg_x")
    dbx = np.r_[0, ((np.diff(bx) + 256) % 512) - 256]
    groups = []
    for i, s in enumerate(segs):
        groups.append((f"{s['label']} (${s['d6']:02X})", si == i, bsi == i))
    for st in sorted({s["stage"] for s in segs if 1 <= s["stage"] <= 7}):
        idx = [i for i, s in enumerate(segs) if s["stage"] == st]
        groups.append((f"stage {st} (all areas)", np.isin(si, idx), np.isin(bsi, idx)))
    groups.append(("ACTION stages 1-2 (d6 $10-$22)", d6 <= 0x22, d6[brow] <= 0x22))
    groups.append(("ACTION later stages (d6 $30-$70)", d6 >= 0x30, d6[brow] >= 0x30))
    groups.append(("ACTION 2 players", players == 3, players[brow] == 3))
    res = {}
    print("| area | action frames | drawn pieces p50/p99/max | distinct tiles p50/p99 | opaque px p50/p99 | "
          "max per line p50/p99 (below HUD) | sprite pals p50/max | colours p50/max | colour-RAM entries p50/max | "
          "X-flipped share |")
    print("|---|---:|---|---|---|---|---|---|---|---:|")
    for name, fm, bm in groups:
        m = fm & action
        if m.sum() < 30:
            continue
        r = {"frames": int(fm.sum()), "action_frames": int(m.sum())}
        for c in ("spr_vis_nb", "spr_tiles", "spr_opaque_px", "spr_pals", "rgb", "idx", "chg_spr", "spr_flipx",
                  "fg_tiles_vis", "bg_tiles_vis"):
            r[c] = pct(col(c)[m])
        r["line_max"] = pct(line_max[m]); r["line_play"] = pct(line_play[m])
        pt = col("pals_vis_spr") + col("pals_vis_fg") + col("pals_vis_bg")
        r["pals_total"] = pct(pt[m]); r["pals_fg_bg"] = pct((col("pals_vis_fg") + col("pals_vis_bg"))[m])
        rgb = col("rgb")[m]
        r["rgb_le32"] = float((rgb <= 32).mean()); r["rgb_le64"] = float((rgb <= 64).mean())
        r["rgb_over128"] = int((rgb > 128).sum()); r["pals_over16"] = int((pt[m] > 16).sum())
        r["flip_share"] = float(col("spr_flipx")[m].sum() / max(1, col("spr_vis_nb")[m].sum()))
        g = fm & gameplay
        r["scroll_frames_share"] = float((dbx[g] != 0).mean()) if g.any() else None
        r["scroll_dx_hist"] = {int(k): int(v) for k, v in zip(*np.unique(dbx[g], return_counts=True))} if g.any() else {}
        r["bg_y_values"] = {int(k): int(v) for k, v in zip(*np.unique(col("bg_y")[g], return_counts=True))} if g.any() else {}
        r["fg_y_values"] = {int(k): int(v) for k, v in zip(*np.unique(col("fg_y")[g], return_counts=True))} if g.any() else {}
        r["same_scroll_share"] = float(col("same_scroll")[g].mean()) if g.any() else None
        r["frames_v0_changes"] = int((col("chg_v0")[g] > 0).sum()); r["frames_v1_changes"] = int((col("chg_v1")[g] > 0).sum())
        r["frames_full_rewrite"] = int(((col("chg_v0")[g] >= 512) | (col("chg_v1")[g] >= 512)).sum())
        r["frames_palette_changes"] = int((col("chg_pal")[g] > 0).sum())
        r["chg_pal_max"] = int(col("chg_pal")[g].max()) if g.any() else 0
        bb = bm & bact
        if bb.sum() >= 10:
            for k in ("hud_pieces", "world_pieces", "world_groups", "w_piece", "w_trim", "w_group"):
                r[k] = pct(B[k][bb])
            r["bob_frames_needed"] = {cap: {"piece_p50": round(r["w_piece"]["p50"] / 32 / v, 2),
                                            "piece_p99": round(r["w_piece"]["p99"] / 32 / v, 2),
                                            "group_p50": round(r["w_group"]["p50"] / 32 / v, 2),
                                            "group_p99": round(r["w_group"]["p99"] / 32 / v, 2)}
                                      for cap, v in CAP.items()}
        res[name] = r
        f = lambda d, k="p99": f"{d['p50']:.0f}/{d[k]:.0f}"  # noqa: E731
        print(f"| {name} | {r['action_frames']} | {f(r['spr_vis_nb'])}/{r['spr_vis_nb']['max']:.0f} | {f(r['spr_tiles'])} | "
              f"{r['spr_opaque_px']['p50'] / 1000:.1f}k/{r['spr_opaque_px']['p99'] / 1000:.1f}k | "
              f"{f(r['line_max'])} ({f(r['line_play'])}) | {f(r['spr_pals'], 'max')} | {f(r['rgb'], 'max')} | "
              f"{f(r['idx'], 'max')} | {100 * r['flip_share']:.0f}% |")
    print("\n| area | world pieces p50/p99/max | HUD pieces p50 | words/plane piece p50/p99 | grouped p50/p99 | "
          "50 Hz frames per displayed frame, grouped p50/p99: A1200 8 pl | A500 4 pl |")
    print("|---|---|---:|---|---|---|---|")
    for name, r in res.items():
        if "w_piece" not in r:
            continue
        nb = r["bob_frames_needed"]
        print(f"| {name} | {r['world_pieces']['p50']:.0f}/{r['world_pieces']['p99']:.0f}/{r['world_pieces']['max']:.0f} | "
              f"{r['hud_pieces']['p50']:.0f} | {r['w_piece']['p50']:.0f}/{r['w_piece']['p99']:.0f} | "
              f"{r['w_group']['p50']:.0f}/{r['w_group']['p99']:.0f} | "
              f"{nb['A1200 8 planes']['group_p50']}/{nb['A1200 8 planes']['group_p99']} | "
              f"{nb['A500 4 planes']['group_p50']}/{nb['A500 4 planes']['group_p99']} |")
    print("\n| area | colours p50/p99/max | frames <= 32 / <= 64 colours | frames > 128 colours | colour-RAM entries p50/p99/max | "
          "palettes on screen p50/p99/max (of them BG+FG) | frames > 16 palettes |")
    print("|---|---|---|---:|---|---|---:|")
    for name, r in res.items():
        t = lambda d: f"{d['p50']:.0f}/{d['p99']:.0f}/{d['max']:.0f}"  # noqa: E731
        print(f"| {name} | {t(r['rgb'])} | {100 * r['rgb_le32']:.1f}% / {100 * r['rgb_le64']:.1f}% | {r['rgb_over128']} | "
              f"{t(r['idx'])} | {t(r['pals_total'])} ({t(r['pals_fg_bg'])}) | {r['pals_over16']} |")
    print("\n| area | scrolling frames | dx values (count) | bg y values | fg y values | same scroll | frames with "
          "VRAM0/VRAM1 changes | full rewrites | palette-change frames (max entries) |")
    print("|---|---:|---|---|---|---:|---|---:|---|")
    for name, r in res.items():
        top = lambda d: ", ".join(f"{k}:{v}" for k, v in sorted(d.items(), key=lambda kv: -kv[1])[:5])  # noqa: E731
        print(f"| {name} | {100 * (r['scroll_frames_share'] or 0):.1f}% | {top(r['scroll_dx_hist'])} | {top(r['bg_y_values'])} | "
              f"{top(r['fg_y_values'])} | {100 * (r['same_scroll_share'] or 0):.0f}% | {r['frames_v0_changes']}/{r['frames_v1_changes']} | "
              f"{r['frames_full_rewrite']} | {r['frames_palette_changes']} ({r['chg_pal_max']}) |")
    (OUT / "video_stats.json").write_text(json.dumps(res, indent=1))


def scroll() -> None:
    z = np.load(OUT / "video" / "frames.npz")
    M = z["m"]
    col = lambda c: M[:, COLS.index(c)]  # noqa: E731
    segs = json.loads((OUT / "segments.json").read_text())["segments"]
    fr = col("frame")
    si = np.searchsorted(np.array([s["f0"] for s in segs]), fr, side="right") - 1
    step = lambda a: np.r_[0, ((np.diff(a.astype(int)) + 256) % 512) - 256]  # noqa: E731
    dbx, dfx = step(col("bg_x")), step(col("fg_x"))
    r02 = (col("r0").astype(int) - col("r2").astype(int)) % 1024
    print("| area | frames | frames r0-r2 != 4 | BG px right/left (moving frames) | FG px right/left (moving frames) | "
          "runs with Y != 504 (frames) | tile entries changed per frame p50/p99/max (frames): FG / BG |")
    print("|---|---:|---:|---|---|---|---|")
    for i, s in enumerate(segs):
        m = si == i
        if m.sum() < 30 or s["d6"] < 0x10:
            continue
        odd = fr[m & ((col("bg_y") != 504) | (col("fg_y") != 504))]
        runs = []
        for x in odd:
            if runs and x - runs[-1][1] <= 2:
                runs[-1][1] = x
            else:
                runs.append([x, x])
        mv = lambda d: f"{int(d[m][d[m] > 0].sum())}/{int(-d[m][d[m] < 0].sum())} ({int((d[m] != 0).sum())})"  # noqa: E731

        def chg(c):
            v = col(c)[m]
            v = v[v > 0]
            return f"{np.percentile(v, 50):.0f}/{np.percentile(v, 99):.0f}/{v.max():.0f} ({len(v)})" if len(v) else "-"
        print(f"| {s['label']} (${s['d6']:02X}) | {int(m.sum())} | {int((r02[m] != 4).sum())} | {mv(dbx)} | {mv(dfx)} | "
              f"{', '.join(f'{a}-{b}' for a, b in runs[:4])}{' ...' if len(runs) > 4 else ''} ({len(odd)}) | "
              f"{chg('chg_v0')} / {chg('chg_v1')} |")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["blit", "report", "scroll"])
    ap.add_argument("--step", type=int, default=4)
    a = ap.parse_args()
    if a.what == "blit":
        blit_pass(a.step)
    elif a.what == "scroll":
        scroll()
    else:
        report()
    return 0


if __name__ == "__main__":
    sys.exit(main())
