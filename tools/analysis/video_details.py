#!/usr/bin/env python3
"""Video profile, detail aggregates over analysed runs (complements video_report.py).

  scroll    per run: horizontal scroll steps (both layers), raw-register independence of
            the layers, vertical scroll episodes, per-label scrolled distance; tilemap,
            palette and sprite-RAM write counts and beam position of the writes
            -> build/video/scroll_tilemap_detail.json
  colour    over action frames of the game runs: fraction of frames whose distinct
            12-bit (OCS) colours fit 8/16/32/64/128 per layer/band (from extra.npz),
            arcade palettes visible per frame, per-stage palette counts per layer
            -> build/video/colour_fit.json
Inputs: build/video/runs/<run>/{frames,blocks,extra}.npz (video_analyze.py, video_extra.py)
and build/video/summary.json (video_report.py). Outputs are build/ only.

Usage:
  tools/.venv/bin/python tools/analysis/video_details.py
"""
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from video_report import Run, signed9  # noqa: E402

RUNS = ROOT / "build" / "video" / "runs"
OUT = ROOT / "build" / "video"


def scroll():
    runs = [Run(RUNS/n) for n in ['full1','bot1p_s1','bot1p_s2','bot2p_s1','bot2p_s2','bot2p_s3','attract']]
    out = {}
    for r in runs:
        g = r.game
        c = r.col
        bx, fx, by, fy = c('bg_x'), c('fg_x'), c('bg_y'), c('fg_y')
        r0, r1, r2, r3 = c('r0'), c('r1'), c('r2'), c('r3')
        dx = signed9(np.diff(bx)); gg = g[1:] & g[:-1]
        lab = r.flabels
        d = {}
        d['game_frames'] = int(g.sum())
        d['frac_dx_nonzero'] = round(float(np.mean(dx[gg] != 0)), 4)
        d['dx_hist'] = dict(sorted(Counter(dx[gg].tolist()).items()))
        d['raw_x_indep_frames'] = int(((r0 - r2) & 511)[g].tolist().count(4) - g.sum())
        ny = (r1 != r3) & g
        d['raw_y_indep_frames'] = int(ny.sum())
        d['raw_y_indep_by_label'] = dict(Counter(lab[ny].tolist()))
        d['bg_y_values_when_indep'] = dict(Counter(by[ny].tolist()).most_common(8))
        d['fg_y_values_when_indep'] = dict(Counter(fy[ny].tolist()).most_common(4))
        # vertical: BG y movement episodes
        dy = signed9(np.diff(by))
        d['bg_dy_hist_game'] = dict(sorted(Counter(dy[gg].tolist()).items()))
        # per label horizontal motion
        pl = {}
        for L in sorted(set(lab[g].tolist())):
            m = gg & (lab[1:] == L)
            if m.sum() == 0: continue
            v = dx[m]
            pl[L] = {'frames': int(m.sum()), 'moving_frac': round(float(np.mean(v != 0)), 3),
                     'px_total_right': int(v[(v > 0) & (v < 32)].sum()), 'px_total_left': int(-v[(v < 0) & (v > -32)].sum()),
                     'max_step': int(np.abs(v[np.abs(v) < 64]).max()) if len(v) else 0}
        d['per_label'] = pl
        # tilemap write timing and counts
        for L, w, ch, va, vb in (('v0', 'w_v0', 'chg_v0', 'vp_v0_a', 'vp_v0_b'), ('v1', 'w_v1', 'chg_v1', 'vp_v1_a', 'vp_v1_b')):
            m = g & (c(w) > 0)
            d[f'{L}_frames_with_writes'] = int(m.sum())
            d[f'{L}_writes_hist'] = dict(Counter(c(w)[m].tolist()).most_common(8))
            a_, b_ = c(va)[m], c(vb)[m]
            d[f'{L}_write_vpos_first_hist'] = dict(Counter((a_ // 16 * 16).tolist()).most_common(6))
            d[f'{L}_frames_writes_in_visible'] = int(((b_ >= 8) & (a_ < 248)).sum())
        m = g & (c('w_pal') > 0)
        d['pal_frames_with_writes'] = int(m.sum())
        d['pal_writes_hist'] = dict(Counter(c('w_pal')[m].tolist()).most_common(8))
        d['pal_write_vpos_first'] = dict(Counter(c('vp_pal_a')[m].tolist()).most_common(6))
        d['pal_write_vpos_last_max'] = int(c('vp_pal_b')[m].max()) if m.any() else None
        m = g & (c('w_spr') > 0)
        d['spr_write_vpos_first'] = dict(Counter((c('vp_spr_a')[m] // 8 * 8).tolist()).most_common(5))
        d['spr_write_vpos_last'] = dict(Counter((c('vp_spr_b')[m] // 8 * 8).tolist()).most_common(5))
        d['spr_writes_hist_top'] = dict(Counter((c('w_spr')[m] // 100 * 100).tolist()).most_common(6))
        out[r.name] = d
    json.dump(out, open(OUT / 'scroll_tilemap_detail.json', 'w'), indent=1)
    print('wrote', OUT / 'scroll_tilemap_detail.json')


def colour():
    names = ['full1','bot1p_s1','bot1p_s2','bot2p_s1','bot2p_s2','bot2p_s3']
    runs = [Run(RUNS/n) for n in names]
    res = {}
    def pct(v):
        return {'p50': float(np.percentile(v,50)), 'p95': float(np.percentile(v,95)), 'p99': float(np.percentile(v,99)), 'max': int(v.max())}
    # extra (sampled) colour fits on action frames
    X = []; labs = []
    for r in runs:
        act = r.action[r.xrow]
        X.append(r.X[act]); labs.append(r.xlabels[act])
    X = np.concatenate(X); labs = np.concatenate(labs)
    xc = runs[0].xcols
    g = lambda c: X[:, xc.index(c)]
    fits = {}
    for c, lims in (('rgb12_all', (32, 64, 128)), ('rgb12_play', (32, 64)), ('rgb12_pf', (8, 16, 32)), ('rgb12_bg', (8, 16)), ('rgb12_fg', (8, 16)), ('rgb12_spr', (16, 32)), ('rgb12_top', (16, 32))):
        fits[c] = {f'<= {l}': round(float(np.mean(g(c) <= l)), 4) for l in lims}
    res['fit_fraction_action_sampled'] = fits
    res['n_action_sampled'] = int(len(X))
    # palettes visible per frame (sum over layers) on action frames
    P = []
    for r in runs:
        m = r.action
        P.append(np.stack([r.col('spr_pals')[m], r.col('pals_vis_fg')[m], r.col('pals_vis_bg')[m], r.col('idx')[m], r.col('rgb')[m]], 1))
    P = np.concatenate(P)
    tot = P[:, 0] + P[:, 1] + P[:, 2]
    res['palettes_per_frame_total_spr_fg_bg'] = pct(tot)
    res['frac_total_palettes_le_16'] = round(float(np.mean(tot <= 16)), 4)
    res['pf_palettes_fg_plus_bg'] = pct(P[:, 1] + P[:, 2])
    res['colour_ram_entries_per_frame'] = pct(P[:, 3])
    res['frac_idx_le_256'] = round(float(np.mean(P[:, 3] <= 256)), 4)
    # per-stage per-layer palette unions (shared ids 0-15 spr, 16-31 fg, 32-47 bg)
    d = json.load(open(OUT / 'summary.json'))
    for st, v in d['stages'].items():
        p = v['palettes']
        res[f'{st}_palettes_spr_fg_bg'] = [sum(1 for x in p if x < 16), sum(1 for x in p if 16 <= x < 32), sum(1 for x in p if x >= 32)]
    json.dump(res, open(OUT / 'colour_fit.json', 'w'), indent=1)
    print('wrote', OUT / 'colour_fit.json')

if __name__ == "__main__":
    scroll()
    colour()
