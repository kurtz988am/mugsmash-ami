"""M3 palette-bank census (p3c): measure what a palette-to-bank allocator would face.

Subcommands (outputs in build/perf/i4s3/p3c/, JSON + short text table):
  scan DS     per-frame pass over a stored capture (tools/mame/lua/video_capture.lua stream):
              renders each sampled frame (video_gfx.Renderer, the MAME-verified renderer) and
              stores the final image's colour-RAM entry histogram (entry = layer*256 + palette*16
              + pen; layer 0 sprites, 1 FG, 2 BG), on-screen objects per (layer, palette),
              palette RAM (deduplicated, every frame) and work-RAM bytes $1C0170-$1C017F.
  q1 .. q7    analyses on the scan files (see each function).
  rule DS..   m3s1c bank rule (build/perf/i4s3/m3s1c_note.md item 1); --fg-all (m3s1c2): FG uses = every
              window cell (the port has no FG blank table), needs `fgcells DS` first.
  fgcells DS  m3s1c2: FG cells per palette over every window cell -> build/perf/i4s3/m3s1c2/fgall_DS.npz.
  census NAME CAP  m3s1c2: scan another stored capture into m3s1c2/ and run q3's P1 census on it.
  q7g DS..    m3s1c2: q7's fits, worst frame with fade states and area edges excluded (+ PNG pairs).
  q7s DS..    m3s1c2: q7 per screen section (area x camera x // W, BG scroll x unwrapped).
Datasets: a = bot1p_s1 (1P stage 1, Phase 0), b = duo1 stage 1 (m2 reference capture),
          c = full2 stages 3-7.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from video_capture_io import read_capture  # noqa: E402
from video_gfx import VIS_Y0, VIS_Y1, W, Renderer, pal_rgb  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "build/perf/i4s3/p3c"
DATA = {
    "a": ROOT / "build/video/runs/bot1p_s1/capture.vfr.gz",
    "b": ROOT / "build/m2/ref/duo1_stage1/capture/capture.vfr.gz",
    "c": ROOT / "build/full2/video/capture.vfr.gz",
}


def objs_per_palette(r: Renderer, f, s, vis) -> np.ndarray:
    """uint16[48]: visible sprite pieces (non-blank) per palette, then FG tiles (non-empty), BG tiles."""
    out = np.zeros(48, np.uint16)
    ok = vis & (r.spr_npix[s["code"]] > 0)
    out[0:16] = np.bincount(s["col"][ok], minlength=16)
    fx, fy, bx, by = f.scroll
    for li, (v, sx, sy) in enumerate(((f.vram0, fx, fy), (f.vram1, bx, by))):
        rows = np.unique(((np.arange(VIS_Y0, VIS_Y1) + sy) & 511) >> 4)
        cols = np.unique(((np.arange(W) + sx) & 511) >> 4)
        attr = v[0::2].reshape(32, 32)[np.ix_(rows, cols)]
        code = (v[1::2].astype(np.int64) % len(r.bg_npix)).reshape(32, 32)[np.ix_(rows, cols)]
        col = (attr & 15).astype(np.int64)
        keep = (r.bg_npix[code] > 0) if li == 0 else np.ones_like(col, bool)
        out[16 + 16 * li:32 + 16 * li] = np.bincount(col[keep], minlength=16)
    return out


def scan(ds: str, stride: int, f0: int, f1: int, max_frames: int | None) -> None:
    r = Renderer()
    fr, ptr, ent, cnt, objs, ram, palid_s = [], [0], [], [], [], [], []
    pal_u, pal_key, all_fr, all_pid = [], {}, [], []
    last_ram = np.full(16, 255, np.uint8)
    t0, n = time.time(), 0
    for f in read_capture(DATA[ds]):
        if f.ram is not None:
            last_ram = np.frombuffer(f.ram[0x170:0x180], np.uint8).copy()
        if f.frame < f0:
            continue
        if f1 and f.frame >= f1:
            break
        k = f.pal.tobytes()
        pid = pal_key.get(k)
        if pid is None:
            pid = pal_key[k] = len(pal_u)
            pal_u.append(f.pal.copy())
        all_fr.append(f.frame)
        all_pid.append(pid)
        if (f.frame - f0) % stride:
            continue
        idx, s, vis = r.render(f.vram0, f.vram1, f.spr, f.scroll)
        h = np.bincount(idx.ravel(), minlength=768)
        nz = np.nonzero(h)[0]
        ent.append(nz.astype(np.uint16))
        cnt.append(h[nz].astype(np.int32))
        ptr.append(ptr[-1] + len(nz))
        fr.append(f.frame)
        palid_s.append(pid)
        objs.append(objs_per_palette(r, f, s, vis))
        ram.append(last_ram)
        n += 1
        if max_frames and n >= max_frames:
            break
    OUT.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        OUT / f"scan_{ds}.npz", fr=np.array(fr, np.int32), ptr=np.array(ptr, np.int64),
        ent=np.concatenate(ent), cnt=np.concatenate(cnt), objs=np.array(objs),
        ram=np.array(ram), palid=np.array(palid_s, np.int32), pal_u=np.array(pal_u),
        all_fr=np.array(all_fr, np.int32), all_pid=np.array(all_pid, np.int32),
        stride=stride)
    print(f"scan {ds}: {n} frames rendered, {len(all_fr)} read, {len(pal_u)} distinct palettes,"
          f" {time.time() - t0:.0f} s")


SEG = ROOT / "build/full2/segments.json"
TL_B = ROOT / "build/m2/ref/duo1_stage1/timeline.json"
FPS = 60.0


def rgb2lab(rgb: np.ndarray) -> np.ndarray:
    c = np.stack([(rgb >> 16) & 255, (rgb >> 8) & 255, rgb & 255], -1) / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    m = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750],
                  [0.0193339, 0.1191920, 0.9503041]])
    xyz = c @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > (6 / 29) ** 3, np.cbrt(xyz), xyz / (3 * (6 / 29) ** 2) + 4 / 29)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def area_labels(ds: str, fr: np.ndarray, ram: np.ndarray) -> np.ndarray:
    """Area per frame; labels starting with '-' are excluded (title, attract)."""
    if ds == "c":
        seg = json.loads(SEG.read_text())["segments"]
        f0 = np.array([s["f0"] for s in seg])
        lab = np.array([s["label"] for s in seg], dtype=object)
        return lab[np.searchsorted(f0, fr, side="right") - 1]
    if ds == "b":
        ev = json.loads(TL_B.read_text())["d6_d5"]
        v = np.array([e["vbl"] for e in ev])
        lab = np.array([("-title" if e["d6"] in ("0", "1") else f"d6={e['d6']}"
                         + (" bonus" if e["d5"] == "80" else "")) for e in ev], dtype=object)
        j = np.searchsorted(v, fr, side="right") - 1
        return np.where(j < 0, "-title", lab[np.maximum(j, 0)])
    # a: no scene code in the capture; work-RAM byte $1C0171 (scene index), sampled every 60 frames
    # stage 1 only: sc 0 street, 1 bonus; sc >= 3 is stage 2 (dropped); first 120 frames = boot/title
    return np.array([("-boot" if (r[1] == 255 or f < 120) else "-stage2" if r[1] >= 3 else f"sc={r[1]}")
                     for f, r in zip(fr, ram)], dtype=object)


class Scan:
    def __init__(self, ds: str):
        z = np.load(OUT / f"scan_{ds}.npz")
        for k in z.files:
            setattr(self, k, z[k])
        self.ds, self.n = ds, len(self.fr)
        self.rgb_u = np.array([pal_rgb(p) for p in self.pal_u])
        self.lab_u = rgb2lab(self.rgb_u)
        self.area = area_labels(ds, self.fr, self.ram)
        self.play = np.array([not str(a).startswith("-") for a in self.area])
        self.fi = np.repeat(np.arange(self.n), np.diff(self.ptr))   # frame index per entry
        self.col = self.rgb_u[self.palid[self.fi], self.ent]           # colour per entry

    def frame(self, i: int):
        a, b = self.ptr[i], self.ptr[i + 1]
        return self.ent[a:b].astype(np.int64), self.cnt[a:b]


def pq(v, qs=(50, 99, 100)):
    v = np.asarray(v, float)
    return [round(float(np.percentile(v, q)), 2) for q in qs] if len(v) else None


def q1(S: Scan) -> dict:
    m = S.play[S.fi]
    e, c = S.ent[m].astype(np.int64), S.cnt[m]
    lay = e >> 8
    bg0 = (lay == 2) & ((e & 15) == 0)
    fr_bg0 = np.zeros(S.n, bool)
    fr_bg0[S.fi[m][bg0]] = True
    return dict(px_share_layer=[round(float(x), 4) for x in np.bincount(lay, c, 3) / c.sum()],
                bg_pen0_px_share=round(float(c[bg0].sum() / c.sum()), 4),
                frames_with_bg_pen0=round(float(fr_bg0[S.play].mean()), 4),
                bg_pen0_distinct_colours=sorted({f"{x:06X}" for x in S.col[m][bg0]})[:12],
                spr_fg_pen0_px=int(c[(lay < 2) & ((e & 15) == 0)].sum()))


def q2(S: Scan) -> dict:
    """P0 identity: register = (palette & 15)*16 + pen for all layers."""
    m = S.play[S.fi]
    e, c, fi, col = S.ent[m].astype(np.int64), S.cnt[m].astype(np.int64), S.fi[m], S.col[m].astype(np.int64)
    key = fi * 256 + (e & 255)
    u, inv = np.unique(key * (1 << 24) + col, return_inverse=True)
    px = np.bincount(inv, c)
    k = u >> 24
    st = np.r_[0, np.nonzero(np.diff(k))[0] + 1]
    tot, mx = np.add.reduceat(px, st), np.maximum.reduceat(px, st)
    wrong_f = np.bincount(k[st] // 256, tot - mx, S.n)
    allpx = np.bincount(fi, c, S.n)
    pl = S.play
    # palette-level clash: same palette number on screen in two layers
    pk = np.unique(fi * 64 + ((e >> 8) * 16 + ((e >> 4) & 15)))
    pn = np.unique((pk // 64) * 16 + (pk % 16))
    clash = np.bincount(pn // 16, minlength=S.n) < np.bincount(pk // 64, minlength=S.n)
    return dict(frames_wrong=round(float((wrong_f[pl] > 0).mean()), 4),
                frames_palette_clash=round(float(clash[pl].mean()), 4),
                wrong_px_share_mean=round(float(wrong_f[pl].sum() / allpx[pl].sum()), 4),
                wrong_px_share_p99_max=pq(wrong_f[pl] / np.maximum(allpx[pl], 1), (99, 100)))


def sim(S: Scan, nb: int = 16, merge: bool = False) -> dict:
    """Sticky banks. P1 (merge=False): one palette per bank. P2 (merge=True): palettes share a bank
    when every pen both use this frame has the same colour. A palette returns to its home bank when
    that bank can take it, else (P2) a compatible shared bank, else the LRU free bank (a move);
    overflow: shown through the bank with the least pixel-weighted error (counted)."""
    banks, ftime, home = [set() for _ in range(nb)], [0] * nb, {}
    moves, first, over, npal, nbank, bad = [], [], [], [], [], []
    unpl, prev = 0, -1
    idx = np.nonzero(S.play)[0]
    for t, i in enumerate(idx):
        e, c = S.frame(i)
        P = np.bincount(e, c, 768).reshape(48, 16)
        C = S.rgb_u[S.palid[i]].reshape(48, 16)
        L = S.lab_u[S.palid[i]].reshape(48, 16, 3)
        U, px = P > 0, P.sum(1)
        on = np.nonzero(px)[0]
        npal.append(len(on))
        colchg = S.palid[i] != prev
        prev = S.palid[i]

        def comp(p, q):
            m = U[p] & U[q]
            return bool((C[p][m] == C[q][m]).all())
        evict = set()
        for b in range(nb):
            occ = [p for p in banks[b] if px[p] > 0]
            if banks[b] and not occ:
                ftime[b] = t
            if len(occ) > 1:
                occ.sort(key=lambda p: -px[p])
                keep = [occ[0]]
                for p in occ[1:]:
                    (keep.append(p) if all(comp(p, q) for q in keep) else evict.add(p))
                occ = keep
            banks[b] = set(occ)
        placed = set().union(*banks)
        ok = lambda p, b: not banks[b] or (merge and all(comp(p, q) for q in banks[b]))
        wrong, mde, o = 0, 0.0, False
        for p in sorted((p for p in on if p not in placed), key=lambda p: -px[p]):
            h = home.get(p)
            b = h if (h is not None and ok(p, h)) else None
            if b is None and merge:
                sh = [x for x in range(nb) if banks[x] and ok(p, x)]
                b = sh[0] if sh else None
            if b is None:
                free = [x for x in range(nb) if not banks[x]]
                b = min(free, key=lambda x: ftime[x]) if free else None
            if b is None:
                o, unpl = True, unpl + px[p]
                best = None
                for x in range(nb):
                    d = np.zeros(16)
                    for q in banks[x]:
                        m = U[p] & U[q]
                        d[m] = np.maximum(d[m], np.linalg.norm(L[p][m] - L[q][m], axis=1))
                    w = float((P[p] * d).sum())
                    if best is None or w < best[0]:
                        best = (w, d)
                d = best[1]
                wrong += int(P[p][d > 0].sum())
                mde = max(mde, float(d[U[p]].max()))
                continue
            banks[b].add(p)
            if h is None:
                first.append((i, p, int(S.objs[i, p])))
            elif b != h:
                moves.append((i, p, int(S.objs[i, p]), p in evict, bool(colchg)))
            home[p] = b
        over.append(o)
        nbank.append(sum(1 for x in banks if x))
        if o:
            bad.append((i, wrong, mde))
    return dict(idx=idx, moves=moves, first=first, over=np.array(over), unpl=unpl,
                npal=np.array(npal), nbank=np.array(nbank), bad=bad)


def q3(S: Scan) -> dict:
    r = sim(S)
    idx, mv = r["idx"], r["moves"]
    mins = len(idx) / FPS / 60
    ar = S.area[idx]
    bnd = idx[np.r_[False, ar[1:] != ar[:-1]]]
    near = lambda i: bool(len(bnd)) and bool(((i - bnd >= 0) & (i - bnd < 120)).any())
    mv_b = [m for m in mv if near(m[0])]
    fi_b = [m for m in r["first"] if near(m[0])]
    tiles = [m[2] for m in mv if m[1] >= 16]
    spr = [m[2] for m in mv if m[1] < 16]
    return dict(frames=len(idx), minutes=round(mins, 1),
                pal_per_frame_p50_p99_max=pq(r["npal"]),
                frames_over16=int(r["over"].sum()), frames_over16_share=round(float(r["over"].mean()), 5),
                unplaced_px_share=round(r["unpl"] / float(S.cnt[S.play[S.fi]].sum()), 6),
                moves=len(mv), moves_per_min=round(len(mv) / mins, 2), first_loads=len(r["first"]),
                area_changes=len(bnd), moves_within_2s_of_area_change=len(mv_b),
                first_loads_within_2s_of_area_change=len(fi_b),
                moves_tile_palettes=len(tiles), tiles_per_move_mean_p99_max=[round(float(np.mean(tiles)), 1)] + pq(tiles, (99, 100)) if tiles else None,
                moves_sprite_palettes=len(spr), pieces_per_move_mean_p99_max=[round(float(np.mean(spr)), 1)] + pq(spr, (99, 100)) if spr else None)


def q6(S: Scan) -> dict:
    ch = np.nonzero(np.diff(S.all_pid))[0] + 1
    nent = np.array([(S.pal_u[S.all_pid[j]] != S.pal_u[S.all_pid[j - 1]]).sum() for j in ch])
    pos = {f: i for i, f in enumerate(S.fr)}
    vis, play_ch = [], []
    for j in ch:
        i = pos.get(int(S.all_fr[j]))
        if i is None or not S.play[i]:
            continue
        d = S.pal_u[S.all_pid[j]] != S.pal_u[S.all_pid[j - 1]]
        e, _ = S.frame(i)
        vis.append(int(d[e].sum()))
        play_ch.append(j)
    vis = np.array(vis)
    big = int((nent >= 256).sum())
    return dict(change_frames=len(ch), change_frames_play=len(play_ch),
                per_min_play=round(len(play_ch) / (S.play.sum() / FPS / 60), 2),
                entries_per_change_p50_p99_max=pq(nent), changes_ge256_entries=big,
                visible_entries_changed_p50_p99_max=pq(vis),
                changes_touching_screen=int((vis > 0).sum()))


def q4(S: Scan) -> dict:
    r1, r = sim(S, merge=False), sim(S, merge=True)
    allpx = np.bincount(S.fi, S.cnt, S.n)
    out = {}
    for nm, x in (("p1", r1), ("p2", r)):
        bad, mv = x["bad"], x["moves"]
        de = [b[2] for b in bad]
        out[nm] = dict(
            banks_per_frame_p50_p99_max=pq(x["nbank"]), frames_not_exact=len(bad),
            frames_not_exact_share=round(len(bad) / len(x["idx"]), 5),
            wrong_px_share_in_those_p50_max=pq([b[1] / allpx[b[0]] for b in bad], (50, 100)),
            worst_dE76_p50_p99_max=pq(de),
            worst_frame=int(S.fr[bad[int(np.argmax(de))][0]]) if bad else None,
            moves=len(mv), moves_per_min=round(len(mv) / (len(x["idx"]) / FPS / 60), 2),
            moves_forced_by_merge_break=sum(m[3] for m in mv),
            forced_moves_at_palette_change=sum(m[3] and m[4] for m in mv),
            palette_change_frames_forcing_a_move=len({m[0] for m in mv if m[3] and m[4]}))
    return out


def q5(S: Scan) -> dict:
    """P3: one fixed allocation per area: union of the area's palettes, exact merges valid in every
    palette-RAM state of the area (greedy first fit by pixel weight)."""
    res = {}
    for a in sorted({str(x) for x in S.area[S.play]}):
        fs = np.nonzero((S.area == a) & S.play)[0]
        m = np.isin(S.fi, fs)
        P = np.bincount(S.ent[m].astype(np.int64), S.cnt[m], 768).reshape(48, 16)
        U, px = P > 0, P.sum(1)
        C = S.rgb_u[np.unique(S.palid[fs])].reshape(-1, 48, 16)
        pals = [int(p) for p in np.argsort(-px) if px[p] > 0]
        banks = []
        for p in pals:
            for B in banks:
                if all((C[:, p][:, U[p] & U[q]] == C[:, q][:, U[p] & U[q]]).all() for q in B):
                    B.append(p)
                    break
            else:
                banks.append([p])
        res[a] = dict(frames=len(fs), states=len(C), palettes=len(pals), banks=len(banks),
                      fits16=len(banks) <= 16,
                      overflow_px_share=round(float(sum(px[p] for B in banks[16:] for p in B) / px.sum()), 5))
    return res


def lab2rgb(lab: np.ndarray) -> np.ndarray:
    m = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750],
                  [0.0193339, 0.1191920, 0.9503041]])
    fy = (lab[..., 0] + 16) / 116
    f = np.stack([fy + lab[..., 1] / 500, fy, fy - lab[..., 2] / 200], -1)
    d = 6 / 29
    xyz = np.where(f > d, f ** 3, 3 * d * d * (f - 4 / 29)) * np.array([0.95047, 1.0, 1.08883])
    lin = np.clip(xyz @ np.linalg.inv(m).T, 0, 1)
    s = np.where(lin > 0.0031308, 1.055 * lin ** (1 / 2.4) - 0.055, 12.92 * lin)
    return np.round(s * 255).astype(np.uint8)


def kmeans(X: np.ndarray, w: np.ndarray, k: int, it: int = 30) -> np.ndarray:
    """Weighted k-means (Lab); deterministic farthest-point init from the heaviest point."""
    if len(X) <= k:
        return np.arange(len(X))
    cen = [X[np.argmax(w)]]
    for _ in range(k - 1):
        d = np.min([((X - c) ** 2).sum(1) for c in cen], 0)
        cen.append(X[np.argmax(w * d)])
    cen = np.array(cen)
    for _ in range(it):
        lab = ((X[:, None] - cen[None]) ** 2).sum(2).argmin(1)
        for j in range(k):
            mm = lab == j
            if mm.any():
                cen[j] = (X[mm] * w[mm, None]).sum(0) / w[mm].sum()
    return lab


def ward(Lab: np.ndarray, W: np.ndarray, nb: int) -> np.ndarray:
    """Palettes (Lab (np,16,3), pixel weights (np,16)) -> nb banks, pen structure kept: greedy merge
    of the pair with the least increase of pixel-weighted squared Lab error (per pen)."""
    G = [[i] for i in range(len(W))]
    mu, Wg = Lab.astype(float).copy(), W.astype(float).copy()
    while len(G) > nb:
        WA, WB = Wg[:, None], Wg[None]
        cst = ((WA * WB / np.maximum(WA + WB, 1e-12))[..., None] * (mu[:, None] - mu[None]) ** 2).sum((2, 3))
        np.fill_diagonal(cst, np.inf)
        i, j = np.unravel_index(np.argmin(cst), cst.shape)
        tot = Wg[i] + Wg[j]
        mu[i] = (mu[i] * Wg[i][:, None] + mu[j] * Wg[j][:, None]) / np.maximum(tot, 1e-12)[:, None]
        Wg[i] = tot
        G[i] += G[j]
        mu, Wg = np.delete(mu, j, 0), np.delete(Wg, j, 0)
        del G[j]
    asg = np.empty(len(W), int)
    for b, g in enumerate(G):
        asg[g] = b
    return asg


def wpct(v: np.ndarray, w: np.ndarray, q: float) -> float:
    o = np.argsort(v)
    cw = np.cumsum(w[o])
    return float(v[o][min(int(np.searchsorted(cw, q / 100 * cw[-1])), len(v) - 1)])


def png(S: Scan, recs: dict, worst: dict) -> None:
    from PIL import Image
    r = Renderer()
    targets: dict = {}
    for sch, frn in worst.items():
        targets.setdefault(frn, []).append(sch)
    pos = {int(f): i for i, f in enumerate(S.fr)}
    for f in read_capture(DATA[S.ds]):
        if f.frame not in targets:
            continue
        i = pos[f.frame]
        idx, _, _ = r.render(f.vram0, f.vram1, f.spr, f.scroll)
        rgb = S.rgb_u[S.palid[i]][idx]
        orig = np.stack([(rgb >> 16) & 255, (rgb >> 8) & 255, rgb & 255], -1).astype(np.uint8)
        for sch in targets.pop(f.frame):
            reg, states, R = recs[(sch, str(S.area[i]))]
            red = lab2rgb(R[np.searchsorted(states, S.palid[i])][reg[idx]])
            for nm, im in (("orig", orig), ("reduced", red)):
                Image.fromarray(np.repeat(np.repeat(im, 2, 0), 2, 1)).save(
                    OUT / f"worst_{sch}_{S.ds}_f{f.frame}_{nm}.png")
        if not targets:
            break


def q7(S: Scan) -> dict:
    """Fewer planes. S6a: 4 banks of 16 (palettes merged by greedy Ward, pixel-weighted Lab); S7a: 8
    banks, same; S6b: 64 free registers per area (pixel-weighted k-means in Lab over the area's
    (palette, pen) entries). Fitted on the area's most-pixel palette-RAM state; in other states
    (fades) each register is reloaded to the weighted Lab mean of its members. Error: CIELAB dE76."""
    schemes = {"S6a": 4, "S6b": 64, "S7a": 8}
    acc = {s: ([], [], []) for s in schemes}
    recs = {}
    for a in sorted({str(x) for x in S.area[S.play]}):
        fs = np.nonzero((S.area == a) & S.play)[0]
        m = np.isin(S.fi, fs)
        e, c, fi = S.ent[m].astype(np.int64), S.cnt[m].astype(float), S.fi[m]
        sid = S.palid[fi]
        w = np.bincount(e, c, 768)
        L0 = S.lab_u[np.argmax(np.bincount(sid, c))]
        used = np.nonzero(w)[0]
        states = np.unique(sid)
        si = np.searchsorted(states, sid)
        lab_e = S.lab_u[sid, e]
        for sch, k in schemes.items():
            reg = np.full(768, -1)
            if sch == "S6b":
                reg[used] = kmeans(L0[used], w[used], k)
            else:
                pals = np.unique(used >> 4)
                bank = np.full(48, -1)
                bank[pals] = ward(L0.reshape(48, 16, 3)[pals], w.reshape(48, 16)[pals], k)
                reg[used] = bank[used >> 4] * 16 + (used & 15)
            K = int(reg.max()) + 1
            ru, wu = reg[used], w[used]
            den = np.maximum(np.bincount(ru, wu, K), 1e-12)
            R = np.stack([np.stack([np.bincount(ru, wu * S.lab_u[s, used, ch], K) / den for ch in range(3)], -1)
                          for s in states])
            dE = np.linalg.norm(lab_e - R[si, reg[e]], axis=1)
            for lst, v in zip(acc[sch], (dE, c, fi)):
                lst.append(v)
            recs[(sch, a)] = (reg, states, R)
    res, worst = {}, {}
    for sch, (d, c, fi) in acc.items():
        d, c, fi = np.concatenate(d), np.concatenate(c), np.concatenate(fi)
        fm = np.bincount(fi, c * d, S.n) / np.maximum(np.bincount(fi, c, S.n), 1)
        wi = int(np.argmax(fm))
        worst[sch] = int(S.fr[wi])
        res[sch] = dict(exact_px_share=round(float(c[d < 1e-6].sum() / c.sum()), 4),
                        mean_dE76=round(float((c * d).sum() / c.sum()), 2),
                        p99_dE76=round(wpct(d, c, 99), 2), max_dE76=round(float(d.max()), 2),
                        worst_frame=worst[sch], worst_frame_mean_dE76=round(float(fm[wi]), 2),
                        worst_frame_area=str(S.area[wi]))
    if S.ds == "b":
        png(S, recs, worst)
    return res


LAYERS = ("FG", "BG", "SPR")
SLOT2C = (np.arange(48) + 16) % 48   # port slot (FG 0, BG 1, SPR 2; m2api.i:284) -> colour-RAM block (SPR, FG, BG)
RULE_OUT = ROOT / "build/perf/i4s3/m3s1c"
C2_OUT = ROOT / "build/perf/i4s3/m3s1c2"


def rule_sim(S: Scan, idx: np.ndarray, out: Path, nb: int = 16) -> dict:
    """m3s1c rule (spec: build/perf/i4s3/m3s1c_note.md item 1): P1 (home = the slot's last bank, initially
    palette & 15; LRU free bank) + overflow: fewest uses give way, drawn in the nearest same-layer bank.
    Replays the frames idx (indices into S); JSON line per frame with an event; returns totals."""
    home, seen, held = [s & 15 for s in range(48)], [False] * 48, [None] * 48
    owner, ft, p2b_prev = [None] * nb, [0] * nb, [s & 15 for s in range(48)]
    t = dict(moves=0, first_loads=0, over_frames=0, left_out_slot_frames=0, left_out_zero_px=0,
             opx=0, wpx=0, unmod_px=0, px=0, p2b_fgbg_changes=0)
    non, ovr, nmv = [], [], []
    with out.open("w") as fh:
        for n, i in enumerate(idx, 1):
            e, c = S.frame(i)
            P = np.bincount(e, c, 768).reshape(48, 16)[SLOT2C]
            px, uses = P.sum(1), S.objs[i].astype(np.int64)[SLOT2C]
            W = S.pal_u[S.palid[i]].reshape(48, 16)[SLOT2C].astype(np.int64) & 0x7FFF
            t["px"] += int(px.sum())
            t["unmod_px"] += int(px[uses == 0].sum())
            for s in range(48):                                    # A: leavers free at once
                if held[s] is not None and uses[s] == 0:
                    owner[held[s]], ft[held[s]], held[s] = None, n, None
            on = sorted((s for s in range(48) if uses[s] > 0), key=lambda s: (-uses[s], held[s] is None, s))
            keep, gone = on[:nb], on[nb:]                          # B: rank
            for s in gone:                                         # C: give way
                if held[s] is not None:
                    owner[held[s]], ft[held[s]], held[s] = None, n, None
            mv, fl, lo, p2b = [], [], [], list(home)
            for s in keep:                                         # D: place
                if held[s] is None:
                    b = home[s] if owner[home[s]] is None else min(
                        (x for x in range(nb) if owner[x] is None), key=lambda x: (ft[x], x))
                    rec = [LAYERS[s >> 4], s & 15, home[s], b]
                    if not seen[s]:
                        fl.append(rec)
                    elif b != home[s]:
                        mv.append(rec)
                    seen[s], home[s], held[s], owner[b] = True, b, b, s
                p2b[s] = held[s]
            opx = wpx = 0
            if gone:                                               # E: nearest same-layer bank
                hold = [x for x in range(48) if held[x] is not None]
                R = np.stack([W >> 10, (W >> 5) & 31, W & 31], -1)
                for s in gone:
                    cand = [x for x in hold if x >> 4 == s >> 4] or hold
                    k0 = 0 if s >> 4 == 1 else 1
                    d = [int(np.abs(R[s, k0:] - R[x, k0:]).sum()) for x in cand]
                    x = cand[int(np.argmin(d))]                    # first minimum = lower slot
                    opx += int(px[s])
                    wpx += int(P[s][W[s] != W[x]].sum())
                    t["left_out_zero_px"] += int(px[s] == 0)
                    lo.append([LAYERS[s >> 4], s & 15, int(uses[s]), held[x]])
                    p2b[s] = held[x]
            nchg = sum(1 for s in range(32) if p2b[s] != p2b_prev[s])
            p2b_prev = p2b
            t["moves"] += len(mv)
            t["first_loads"] += len(fl)
            t["over_frames"] += bool(gone)
            t["left_out_slot_frames"] += len(gone)
            t["opx"] += opx
            t["wpx"] += wpx
            t["p2b_fgbg_changes"] += nchg
            non.append(len(on))
            ovr.append(bool(gone))
            nmv.append(len(mv))
            if mv or fl or lo or nchg:
                fh.write(json.dumps(dict(frame=int(S.fr[i]), moves=mv, first=fl, out=lo, opx=opx, wpx=wpx,
                                         p2b=nchg)) + "\n")
    return dict(t, non=np.array(non), ovr=np.array(ovr), nmv=np.array(nmv))


def window(fr: np.ndarray, area: np.ndarray, ovr: np.ndarray, nmv: np.ndarray, span: int = 5000):
    """The window of at most span frames holding an area change with the most overflow frames."""
    co, cm = np.r_[0, np.cumsum(ovr)], np.r_[0, np.cumsum(nmv)]
    chg = np.nonzero(area[1:] != area[:-1])[0] + 1
    end = np.searchsorted(fr, fr + span)
    best = None
    for j in range(len(fr)):
        k = np.searchsorted(chg, j, side="right")
        if k < len(chg) and chg[k] < end[j] and (best is None or co[end[j]] - co[j] > best[0]):
            best = (int(co[end[j]] - co[j]), j)
    if best is None:
        return None
    j = best[1]
    e = end[j]
    return dict(f0=int(fr[j]), f1=int(fr[e - 1]), overflow_frames=best[0], moves=int(cm[e] - cm[j]),
                area_changes=[[int(fr[k]), str(area[k - 1]), str(area[k])] for k in chg if j < k < e])


def fgcells(ds: str) -> None:
    """m3s1c2: FG uses over EVERY window cell (the port: no FG blank table), per scanned frame ->
    m3s1c2/fgall_DS.npz (fr, fg uint16[n,16]); the window of objs_per_palette's BG count."""
    want = np.load(OUT / f"scan_{ds}.npz")["fr"]
    fg, j, t0 = np.zeros((len(want), 16), np.uint16), 0, time.time()
    for f in read_capture(DATA[ds]):
        if j == len(want):
            break
        if f.frame != want[j]:
            continue
        fx, fy = f.scroll[0], f.scroll[1]
        rows = np.unique(((np.arange(VIS_Y0, VIS_Y1) + fy) & 511) >> 4)
        cols = np.unique(((np.arange(W) + fx) & 511) >> 4)
        fg[j] = np.bincount((f.vram0[0::2].reshape(32, 32)[np.ix_(rows, cols)] & 15).ravel(), minlength=16)
        j += 1
    assert j == len(want), (j, len(want))
    C2_OUT.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(C2_OUT / f"fgall_{ds}.npz", fr=want, fg=fg)
    print(f"fgcells {ds}: {j} frames, {time.time() - t0:.0f} s")


def census(name: str, cap: str, f0: int, f1: int, stride: int, sc: str | None = None) -> None:
    """m3s1c2 item (a): scan CAP (frames f0..f1-1) into m3s1c2/scan_NAME.npz (once), then q3's P1 census
    on every scanned frame (one area, no labels); work-RAM byte $1C0171 value counts for the reader."""
    global OUT
    OUT = C2_OUT
    DATA[name] = ROOT / cap
    if not (OUT / f"scan_{name}.npz").exists():
        scan(name, stride, f0, f1, None)
    S = Scan(name)
    S.area, S.play = np.full(S.n, name, dtype=object), np.ones(S.n, bool)
    if sc:                               # frames whose $1C0171 (sampled every 60 frames) is in sc
        S.play = np.isin(S.ram[:, 1], [int(x) for x in sc.split(",")])
        name = f"{name}_sc{sc.replace(',', '-')}"
    res = q3(S)
    v, k = np.unique(S.ram[:, 1], return_counts=True)
    res.update(f0=int(S.fr[S.play][0]), f1=int(S.fr[S.play][-1]), ram171_counts={int(a): int(b) for a, b in zip(v, k)})
    (OUT / f"census_{name}.json").write_text(json.dumps(res, indent=1))
    print("census", name, json.dumps(res))


def q7g(S: Scan) -> dict:
    """m3s1c2 item (b): q7's own fits (captured), worst frame per scheme among gameplay frames: not a fade
    state (on-screen colours differ from the area's fitted state on >= 25 % of the pixels, or >= 256 palette
    entries differ, p3c 6's fade size), not within 120 frames of an area edge or the first/last play frame.
    PNG pairs -> m3s1c2/worst_SCH_DS_fN_{orig,reduced}.png."""
    global OUT, png
    real_png, got, ds0 = png, {}, S.ds
    png, S.ds = (lambda _s, recs, _w: got.update(recs=recs)), "b"     # q7 hands its fits to png on "b"
    try:
        r7 = q7(S)
    finally:
        png, S.ds = real_png, ds0
    recs, n = got["recs"], S.n
    dom, fm = np.full(n, -1), {sch: np.zeros(n) for sch in r7}
    for a in sorted({str(x) for x in S.area[S.play]}):
        fs = np.nonzero((S.area == a) & S.play)[0]
        m = np.isin(S.fi, fs)
        e, c, fi = S.ent[m].astype(np.int64), S.cnt[m].astype(float), S.fi[m]
        sid = S.palid[fi]
        dom[fs] = np.argmax(np.bincount(sid, c))
        for sch in r7:
            reg, states, R = recs[(sch, a)]
            fm[sch] += np.bincount(fi, c * np.linalg.norm(S.lab_u[sid, e] - R[np.searchsorted(states, sid), reg[e]],
                                                          axis=1), n)
    pxf = np.maximum(np.bincount(S.fi, S.cnt.astype(float), n), 1)
    share = np.bincount(S.fi, S.cnt * (S.col != S.rgb_u[dom[S.fi], S.ent]), n) / pxf
    cache: dict = {}
    nd = np.array([cache.setdefault((S.palid[i], dom[i]), int((S.pal_u[S.palid[i]] != S.pal_u[dom[i]]).sum()))
                   for i in range(n)])
    ip = np.nonzero(S.play)[0]
    ar = S.area[ip]
    bnd = np.r_[S.fr[ip][np.r_[True, ar[1:] != ar[:-1]]], S.fr[ip[-1]]].astype(np.int64)
    dist = np.abs(S.fr.astype(np.int64)[:, None] - bnd[None, :]).min(1)
    fade = (share >= 0.25) | (nd >= 256)
    ok = S.play & ~fade & (dist > 120)
    res, worst = {}, {}
    for sch in r7:
        f = fm[sch] / pxf
        wa, wi = int(np.argmax(np.where(S.play, f, -1))), int(np.argmax(np.where(ok, f, -1)))
        e, c = S.frame(wi)
        a, sid = str(S.area[wi]), S.palid[wi]
        reg, states, R = recs[(sch, a)]
        dE = np.linalg.norm(S.lab_u[sid, e] - R[np.searchsorted(states, sid), reg[e]], axis=1)
        sl = np.bincount(e >> 4, c * dE, 48)
        worst[sch] = int(S.fr[wi])
        res[sch] = dict(
            check_q7_worst=[int(S.fr[wa]), r7[sch]["worst_frame"]], worst_gameplay_frame=worst[sch], area=a,
            mean_dE76=round(float(f[wi]), 2), px_over_dE10=round(float(c[dE > 10].sum() / c.sum()), 4),
            fade_px_share=round(float(share[wi]), 3), pal_entries_off_fit=int(nd[wi]),
            top_slots_err_px=[[("SPR", "FG", "BG")[x >> 4], int(x & 15), round(float(sl[x] / sl.sum()), 3),
                               round(float(c[(e >> 4) == x].sum() / c.sum()), 3)] for x in np.argsort(-sl)[:3]],
            gameplay_frames=int(ok.sum()), excluded_fade=int((S.play & fade).sum()),
            excluded_edge=int((S.play & ~fade & (dist <= 120)).sum()),
            gameplay_frame_mean_dE76_p50_p99=pq(f[ok], (50, 99)))
    out0, OUT = OUT, C2_OUT
    try:
        png(S, recs, worst)
    finally:
        OUT = out0
    return res


def q7s(S: Scan) -> dict:
    """m3s1c2 item (c): p3c 7's model (q7's fits) per screen section = area x floor(camera x / W), camera x =
    the BG scroll x read from the capture and unwrapped over the scanned frames (steps over 256 px wrap)."""
    global png
    bx, j = np.zeros(S.n, np.int64), 0
    for f in read_capture(DATA[S.ds]):
        if j == S.n:
            break
        if f.frame == S.fr[j]:
            bx[j], j = int(f.scroll[2]), j + 1
    assert j == S.n, (j, S.n)
    cam = np.r_[0, np.cumsum((np.diff(bx) + 256) % 512 - 256)]
    sec = S.area.copy()
    for a in {str(x) for x in S.area[S.play]}:
        m = (S.area == a) & S.play
        sec[m] = [f"{a}|{k}" for k in (cam[m] - cam[m].min()) // W]
    S.area = sec
    real_png, png = png, (lambda *_: None)
    try:
        r = q7(S)
    finally:
        png = real_png
    lab = S.area[S.play]
    r.update(sections=len(set(lab)), section_changes=int((lab[1:] != lab[:-1]).sum()))
    return r


def rule(dss, strides, frames_file, fg_all: bool = False) -> None:
    out_dir, sfx = (C2_OUT, "_fgall") if fg_all else (RULE_OUT, "")
    out_dir.mkdir(parents=True, exist_ok=True)
    for ds in dss:
        S = Scan(ds)
        if fg_all:                       # m3s1c2 item 0: FG uses = every window cell of the palette
            z = np.load(C2_OUT / f"fgall_{ds}.npz")
            assert (z["fr"] == S.fr).all() and (z["fg"] >= S.objs[:, 16:32]).all()
            S.objs = S.objs.copy()
            S.objs[:, 16:32] = z["fg"]
        ia = np.nonzero(S.play)[0]
        runs = [(f"s{k}", ia[::k]) for k in strides]
        if frames_file:
            fl = np.array(Path(frames_file).read_text().split(), np.int64)
            runs = [("list", ia[np.isin(S.fr[ia], fl)])]
        for tag, idx in runs:
            r = rule_sim(S, idx, out_dir / f"rule_{ds}_{tag}{sfx}.jsonl")
            mins = len(ia) / FPS / 60
            res = {k: v for k, v in r.items() if k not in ("non", "ovr", "nmv", "opx", "wpx", "unmod_px", "px")}
            res.update(frames=len(idx), minutes=round(mins, 1), moves_per_min=round(r["moves"] / mins, 2),
                       on_per_frame_p50_p99_max=pq(r["non"]),
                       left_out_px_share=round(r["opx"] / r["px"], 6), wrong_px_share=round(r["wpx"] / r["px"], 6),
                       unmodelled_px_share=round(r["unmod_px"] / r["px"], 6),
                       window5000=window(S.fr[idx], S.area[idx], r["ovr"], r["nmv"]))
            (out_dir / f"rule_{ds}_{tag}{sfx}.json").write_text(json.dumps(res, indent=1))
            print("rule", ds, tag + sfx, json.dumps({k: v for k, v in res.items() if k != "window5000"}))


def run_q(name: str, fn, dss) -> None:
    res = {}
    for ds in dss:
        S = Scan(ds)
        res[ds] = fn(S)
        print(name, ds, json.dumps(res[ds]))
    (OUT / f"{name}.json").write_text(json.dumps(res, indent=1, default=str))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("scan")
    p.add_argument("ds", choices=sorted(DATA))
    p.add_argument("--stride", type=int, default=1)
    p.add_argument("--f0", type=int, default=0)
    p.add_argument("--f1", type=int, default=0)
    p.add_argument("--max", type=int, default=None)
    for q in ("q1", "q2", "q3", "q4", "q5", "q6", "q7"):
        p = sub.add_parser(q)
        p.add_argument("ds", nargs="*", default=["a", "b", "c"])
    p = sub.add_parser("areas")
    p.add_argument("ds")
    p = sub.add_parser("rule")
    p.add_argument("ds", nargs="*", default=["a", "b", "c"])
    p.add_argument("--strides", default="1,2")
    p.add_argument("--frames", default=None, help="file of MAME frame numbers to replay (the port's snapshots)")
    p.add_argument("--fg-all", action="store_true", help="m3s1c2: FG uses = every window cell (needs fgcells)")
    p = sub.add_parser("fgcells")
    p.add_argument("ds", choices=sorted(DATA))
    p = sub.add_parser("census")
    p.add_argument("name")
    p.add_argument("cap", help="capture path relative to the repository root")
    p.add_argument("--f0", type=int, default=0)
    p.add_argument("--f1", type=int, default=0)
    p.add_argument("--stride", type=int, default=1)
    p.add_argument("--sc", default=None, help="keep frames whose work-RAM byte $1C0171 is in this list")
    p = sub.add_parser("q7s")
    p.add_argument("ds", nargs="*", default=["a", "b", "c"])
    p = sub.add_parser("q7g")
    p.add_argument("ds", nargs="*", default=["a", "b", "c"])
    a = ap.parse_args()
    if a.cmd == "rule":
        rule(a.ds, [int(k) for k in a.strides.split(",")], a.frames, a.fg_all)
    elif a.cmd == "fgcells":
        fgcells(a.ds)
    elif a.cmd == "census":
        census(a.name, a.cap, a.f0, a.f1, a.stride, a.sc)
    elif a.cmd == "q7s":
        res = {ds: q7s(Scan(ds)) for ds in a.ds}
        (C2_OUT / f"q7s_{'_'.join(a.ds)}.json").write_text(json.dumps(res, indent=1, default=str))
        print("q7s", json.dumps(res))
    elif a.cmd == "q7g":
        res = {ds: q7g(Scan(ds)) for ds in a.ds}
        (C2_OUT / f"q7g_{'_'.join(a.ds)}.json").write_text(json.dumps(res, indent=1, default=str))
        print("q7g", json.dumps(res))
    elif a.cmd == "scan":
        scan(a.ds, a.stride, a.f0, a.f1, a.max)
    elif a.cmd == "areas":
        S = Scan(a.ds)
        ar = S.area
        st = np.r_[0, np.nonzero(ar[1:] != ar[:-1])[0] + 1, len(ar)]
        for x, y in zip(st[:-1], st[1:]):
            print(S.fr[x], S.fr[y - 1], ar[x])
    else:
        run_q(a.cmd, globals()[a.cmd], a.ds)
    return 0


if __name__ == "__main__":
    sys.exit(main())
