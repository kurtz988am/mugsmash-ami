#!/usr/bin/env python3
"""Calibrated M2 frame-budget model (docs/m2-design.md section 9), with measured workload inputs.

Two models, both per area and for 1P and 2P recordings:

  table  Closed form, like design 9.2: per area the tick p50 / p99 (MAME cpu_frames.lua, gameplay
         ticks) and the render demand p50 / p99 measured by m2_cachesim.py at each render rate;
         the display period F solves F = ceil(demand(F) / capacity) (double buffering) or
         demand(F) / capacity (triple). The p99 column pairs the p99 tick with the p99 demand: a
         pessimistic corner, as in the design.
  sched  Event-driven: frame by frame over a whole recording, the logic tick of every frame (its
         measured arcade cycles), the M2 scheduler (sequential or overlap mode, double or triple
         buffering) and m2_cachesim.RenderSim planning each render from the newest snapshot. The
         display rate per area is then measured, not assumed (time-weighted p50 / p10 / p1 and
         the mean of renders shown per second).

  m2_budget.py table  --sim DIR [--sim DIR2 ...] --cpu CPUDIR [--json OUT]
  m2_budget.py sched  WORKLOAD.npz --cpu CPUDIR [--grouping G] [--config NAME,...|all|fast] [--jobs N]
                      [--costs PRESET|FILE] [--cost NAME=VALUE ...] [--budget FILE] [--profile P] [--out DIR]
                      [--caches design|payload|TILES,COMP_UNITS[,CELLS]] [--frame-model 1|2] [--tag SUFFIX]
  m2_budget.py report DIR [DIR ...]       (tables from earlier sched runs)
  m2_budget.py profiles                   (the CPU profiles and their measured inputs)
  m2_budget.py fit    RUN[:V0:V1] [RUN[:V0:V1] ...] [--base step1] [--out COSTS.json]
                      (the CPU unit costs from on-target renders: m2run.py run directories)

CPUDIR holds frames.csv and ticks.csv of tools/mame/lua/cpu_frames.lua for the same replay as the
workload (capture frame c = cpu frame index c). Configurations (--config):
  baseline   sequential scheduler, double buffering, no new game patches (the M2 baseline)
  overlap    + overlap mode (blitter during the tick, CPU 0.43x / blitter 0.79x, deadline 95 %)
  hooks      + upload and metasprite hooks (tick x 0.752, body x 0.21: design 9.1's corrected factors;
             step 1 used 0.66 and 0.3, which count the upload saving twice)
  triple     + triple buffering
  levers     overlap + hooks + triple ("all levers" of design 9.2)
  ceiling    upper bound: the blitter never waits for the CPU, triple buffering (what a profile
             without chip-bus contention, e.g. code in fast RAM, could approach; not a model of it)
  overlap_hooks  overlap + hooks, double buffering (spike F's "ovl + hooks")
  free       no BLTEN pause: the blitter runs all frame beside the CPU at the profile's rate while
             the CPU works (only meaningful for a profile without chip-bus contention: --profile all)
  free_triple  free + triple buffering
  --config fast = the cases of spike F's fbudget table that the profile supports.

CPU profiles (--profile; m2-design 15, docs/analysis/fastram.md 2.3 and 4; measured on the emulated
A1200, m1_stage1, except where marked est.): what is in fast RAM changes S (alone and while the
blitter runs), the blitter's rate while the CPU works, the vblank body's cost and the renderer's CPU
cost (est. = the tick's factor). chip (the M2 design, default), c (work RAM, stack and sprite buffer
in fast RAM), image (the program image only, B1), all (all game code and data). The profile sets
S, ov_cpu = S under blitter / S alone, ov_blit = spin_blit = the blitter factor while the CPU works,
body_f and rend_f; "all" also takes 2 % off the blitter for the renderer's own chip-RAM writes
(est., spike F). A --budget file still overrides single fields.

Frame model (--frame-model; Budget.frame_model). Each frame: the VERTB, the HAL and the body, the
tick, then the time to the next VERTB.
  2 (default since T5's step-2 pass): only a chain that is already pending at the VERTB runs beside
    the tick (overlap mode, or free mode), at the overlap rates, and stretches the tick; after the
    tick end a render's CPU work (its planning) gets the CPU time left in the frame, then its chain
    gets the blitter for the rest. A render that is still planning gets no overlap.
  1 (step 1, and T6's recalibration in m2-design 9.5): the frame's blitter capacity is computed
    first (blit_share) and a render's CPU work is paid out of it, converted to time. In sequential
    mode that is the same; in overlap and free mode it gives a render that is still planning more
    CPU time than the frame has after the tick. With the CPU-bound renderer of step 2 this made
    the overlap, levers and fast-RAM ("free") rates optimistic. Baseline, hooks, triple and
    ceiling are the same under both models.
  Long ticks (no tick end in the frame) use model 1's handling under both.

Model constants (Budget; measured on the emulated A1200 unless marked est.):
  frame 71,051 CCK; blitter-usable 57,850 CCK per frame at 8 planes FMODE 3 (measured);
  S = 1.075 for the tick with the 8-plane display and no blitter overlap (measured);
  body = 0.213 CCK per arcade IRQ cycle (M1: body mean 2,061 CCK for 9,691 IRQ cycles in
  m1_stage1 gameplay, measured); HAL 300 CCK (M1: 264-325 incl. the measurement clock reads);
  overlap: CPU 0.43x, blitter 0.79x (measured), deadline 95 % (design);
  long ticks (no tick end in a frame, e.g. scripted waits): from the second such frame the
  blitter runs at 0.79x beside the spinning CPU (design 2.1), and a free renderer starts a render
  from the VERTB fallback snapshot (design 2.3);
  render costs and CPU work per render: m2_cachesim.Costs (front-end 15,000 CCK est., decode
  1,000 per tile est., cell compose 2,000 est., 50 CCK idle per blit est.); --costs step1 plugs in
  the step-1 measured block idle (43 per object plane blit, 40 per other block) and chain-writing
  CPU (469 per drawn object, 22.6 per other block), with the front-end's unmeasured rest at 11,170
  (est.); --costs step2 adds the CPU costs measured on target in step 2 (m2-design 9.5: front end
  34,460 + 391 per piece + 5,795 per drawn object + 467 per other block, decode 2,854 per tile miss,
  cell compose 6,387 per cell miss; T6's final fit with the render CPU clock r_cpu); --cost NAME=VALUE adds each unit cost as it is measured on
  target (m2_cachesim.load_costs), and `fit` derives the CPU costs from on-target render logs.
  --caches: the cache sizes RenderSim plans with (m2_cachesim.CACHE_SIZES): design (default; the
  map's 1,024 tile entries, 88 KB composed cache, 512 cells), payload (the M2 payload's default
  placement: 768 tile entries, 357 composed units of 160 bytes, 512 cells; spr-renderer.md 7),
  TILES,COMP_UNITS[,CELLS], or an M2 build report (m2.py OUT.json: its renderer_caches). A
  non-default size adds "_<caches>" to the output file names.

fit: for each RUN (an m2run.py run directory with renders.csv, e.g. a timing build's run), the
renders whose tag lies in [V0, V1] and that were shown (fshown > 0) are pooled. The CPU of a render
without its tile decoding and cell composition, RL_FECCK - RL_DECCCK - RL_CELLCCK, is fitted by least
squares as front_end_cpu + fe_per_piece x pieces + chain_obj_cpu x drawn objects (world + HUD strips)
+ chain_block_cpu x other blocks (blocks - 8 x drawn objects); tile_decode_cpu = sum RL_DECCCK / sum
of tile misses and cell_compose_cpu = sum RL_CELLCCK / sum of cell misses. The output is a --costs
file (the --base preset plus the six fields, each marked measured with its source; fit statistics
under "_fit"). This is T6's fit of m2.md 4.4, which gave the step2 preset.
All results are estimates built on emulated measurements (PUAE); nothing ran on real hardware.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import multiprocessing as mp
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from m2_cachesim import CACHE_SIZES, COST_PRESETS, Costs, RenderSim, cache_sizes, load_costs  # noqa: E402
from m2_workload import AREA_NAMES, Workload  # noqa: E402

ROOT = HERE.parents[1]


@dataclass
class Budget:
    frame: float = 71051.0
    blit_usable: float = 57850.0
    S: float = 1.075
    cyc2cck: float = 3546895 / 12e6
    body_per_irq_cycle: float = 0.213
    hal: float = 300.0
    ov_cpu: float = 0.43
    ov_blit: float = 0.79
    deadline: float = 0.95
    spin_blit: float = 0.79
    hook_tick: float = 0.752     # corrected (design 9.1); step 1 used 0.66
    hook_body: float = 0.21      # corrected (design 9.1); step 1 used 0.3
    body_f: float = 1.0          # vblank body cost relative to the chip-only build (profile)
    rend_f: float = 1.0          # renderer CPU cost relative to the chip-only build (profile, est.)
    free_blit: float = 1.0       # "free" scheduler: blitter rate beside the working CPU (profile)
    frame_model: int = 2         # 2: the corrected frame model (T5, step 2); 1: step 1's (reproduces T6's 9.5)


# CPU profiles (fastram.md 2.3, 4; spike F's fbudget.py PROFILES): s_alone, s_blit, b_cpu, body, rend
FAST_PROFILES = {
    "chip": dict(s_alone=1.075, s_blit=0.463, b_cpu=0.79, body=1.0, rend=1.0,
                 note="the M2 design: everything in chip RAM (b_cpu measured 0.784-0.787)"),
    "c": dict(s_alone=1.387, s_blit=0.701, b_cpu=0.82, body=1308 / 2372, rend=1.075 / 1.387,
              note="work RAM, stack and sprite buffer in fast RAM (b_cpu measured 0.821-0.828 while the CPU "
                   "works; the frame average 0.939 is not it)"),
    "image": dict(s_alone=1.649, s_blit=0.896, b_cpu=10310 / 12960, body=2240 / 2372, rend=1.075 / 1.649,
                  note="the program image in fast RAM (B1 only; b_cpu = frame average 0.796)"),
    "all": dict(s_alone=2.452, s_blit=2.394, b_cpu=12951 / 12960, body=1152 / 2372, rend=1.075 / 2.452,
                chip_share=0.02,
                note="all game code and data in fast RAM (b_cpu 0.999 measured with the HAL, IO pages and a "
                     "stand-in renderer in chip RAM; minus 2 % for the real renderer's chip writes, est.)"),
}


def profile_budget(name: str) -> dict:
    """Budget fields of a CPU profile."""
    p = FAST_PROFILES[name]
    b = p["b_cpu"] * (1.0 - p.get("chip_share", 0.0))
    return dict(S=p["s_alone"], ov_cpu=p["s_blit"] / p["s_alone"], ov_blit=b, spin_blit=b, body_f=p["body"],
                rend_f=p["rend"], free_blit=b)


CONFIGS = {
    "baseline": dict(overlap=False, hooks=False, nbuf=2),
    "overlap": dict(overlap=True, hooks=False, nbuf=2),
    "hooks": dict(overlap=False, hooks=True, nbuf=2),
    "triple": dict(overlap=False, hooks=False, nbuf=3),
    "levers": dict(overlap=True, hooks=True, nbuf=3),
    # upper bound, not a model of any machine: the blitter never waits for the CPU (no bus
    # contention, CPU work fully hidden), triple buffering. A fast-RAM profile can approach it.
    "ceiling": dict(overlap=True, hooks=True, nbuf=3, cpu_free=True),
    "overlap_hooks": dict(overlap=True, hooks=True, nbuf=2),
    "free": dict(overlap=False, hooks=False, nbuf=2, free=True),
    "free_triple": dict(overlap=False, hooks=False, nbuf=3, free=True),
}
# --config fast: spike F's cases per profile (fastram.md 4)
FAST_CASES = {"chip": ["baseline", "overlap_hooks", "levers"], "c": ["baseline", "overlap", "overlap_hooks", "levers"],
              "image": ["overlap"], "all": ["free", "free_triple"]}


# ------------------------------------------------------------------------------------------------ CPU
def read_csv(path: Path) -> dict:
    with open(path) as f:
        r = csv.reader(f)
        head = next(r)
        rows = [x for x in r if len(x) == len(head)]
    out = {}
    for j, h in enumerate(head):
        col = [x[j] for x in rows]
        try:
            out[h] = np.array([int(v) if v not in ("", "-1") else -1 for v in col], dtype=np.int64)
        except ValueError:
            out[h] = np.array(col)
    return out


class Cpu:
    """Per-frame arcade CPU of a replay (cpu_frames.lua): frame j = vblank interval [IRQ j, IRQ j+1)."""

    def __init__(self, d: Path) -> None:
        F = read_csv(d / "frames.csv")
        n = int(F["frame"].max()) + 1
        self.n = n
        self.work = np.zeros(n)
        self.irq = np.zeros(n)
        self.idle_main = np.zeros(n)
        self.idle_sec = np.zeros(n)
        f = F["frame"]
        self.work[f] = F["busy"] - F["irq"]
        self.irq[f] = F["irq"]
        self.idle_main[f] = F["idle_main"]
        self.idle_sec[f] = F["idle_sec"]
        self.T = read_csv(d / "ticks.csv")

    def frame_cpu(self, j: int, B: Budget, hooks: bool) -> tuple[float, bool]:
        """(CPU CCK of frame j at unloaded speed, tick ended in the frame)."""
        if j >= self.n:
            return B.hal, True
        body = self.irq[j] * B.body_per_irq_cycle * B.body_f * (B.hook_body if hooks else 1.0)
        tick = self.work[j] * B.cyc2cck / B.S * (B.hook_tick if hooks else 1.0)
        cpu = B.hal + body + tick
        ended = self.idle_sec[j] == 0 and cpu < B.frame
        return min(cpu, B.frame), ended

    def tick_costs(self, d6: int, players: np.ndarray | None = None) -> np.ndarray:
        """Gameplay (d5 = $20) tick costs of an area: work + mean IRQ, ticks without scripted waits."""
        T = self.T
        m = (T["d6"] == d6) & (T["d5"] == 0x20) & (T["idle_sec"] == 0)
        if players is not None:
            m &= players[np.clip(T["start_frame"], 0, len(players) - 1)]
        return (T["work"][m] + T["irq"][m] / np.maximum(T["nirq"][m], 1)).astype(float)


def blit_share(x: float, B: Budget, overlap: bool, free: bool = False) -> float:
    """Share of a frame's blitter-usable time left when CPU work x (fraction of a frame at unloaded
    speed) runs (prototype model, design 9.1). free: no BLTEN pause, the blitter runs all frame at
    the profile's rate beside the CPU (as spike F's "free" scheduler, if the CPU work still fits)."""
    if free:
        if x / B.ov_cpu <= B.deadline:
            return B.free_blit
        return blit_share(x, B, True)
    if not overlap:
        return max(0.0, 1.0 - x)
    if x / B.ov_cpu <= B.deadline:
        return 1.0 - (1.0 - B.ov_blit) * x / B.ov_cpu
    c = max(0.0, (B.deadline - x) / (1.0 - B.ov_cpu))
    return B.ov_blit * c + (1.0 - B.deadline)


# ------------------------------------------------------------------------------------------------ sched
def schedule(wpath: str, cpudir: str, grouping: str, cfgname: str, costs: dict, budget: dict, out: str,
             profile: str = "chip", provenance: dict | None = None, tag: str = "",
             caches: dict | None = None) -> dict:
    cfg = CONFIGS[cfgname]
    B = Budget(**budget)
    W = Workload(Path(wpath), grouping)
    cpu = Cpu(Path(cpudir))
    caches = caches or cache_sizes(None)
    sim = RenderSim(W, nbuf=cfg["nbuf"], costs=Costs(**costs), policy="ring", sweep=False, **caches)
    t0 = time.time()
    # snapshot index of the tick end of frame j: capture frame j + 1
    snap_of = np.full(int(W.frame.max()) + 2, -1, dtype=np.int64)
    snap_of[W.frame] = np.arange(W.n)
    nframes = min(cpu.n, int(W.frame.max()))
    cur = None                  # [blit_rem, cpu_rem, n, snap, start_frame]
    last_snap = -1
    renders = []                # (n, snap, start_frame, complete_frame)
    shown = np.full(nframes + 2, -1, dtype=np.int64)    # snapshot shown in frame f
    shown_snap = -1
    pend = []                   # completed renders waiting for the next vblank
    cpu_share = np.zeros(nframes)
    blit_used = np.zeros(nframes)
    spin_prev = False
    rsnap = []                  # snapshot of render n (1-based: rsnap[n - 1])
    fallback = 0                # renders started from the VERTB fallback snapshot
    nb = cfg["nbuf"]

    def buffer_free() -> bool:
        """Render N+1 goes into the buffer of render N+2-nbuf, which must no longer be shown."""
        N = len(rsnap)
        return N < nb - 1 or shown_snap >= rsnap[N - nb + 1]

    def start(j: int):
        nonlocal last_snap
        i = int(snap_of[j + 1]) if j + 1 < len(snap_of) else -1
        if i < 0 or i <= last_snap or not buffer_free():
            return None
        rec = sim.render(i)
        rsnap.append(i)
        last_snap = i
        return [rec["blit_cck"], 0.0 if cfg.get("cpu_free") else rec["cpu_cck"] * B.rend_f, len(rsnap), i, j]

    def complete(j: int) -> None:
        nonlocal cur
        renders.append((cur[2], cur[3], cur[4], j))
        pend.append((j, cur[3]))
        cur = None

    def frame_v1(j: int, c_cck: float, x: float, ended: bool) -> None:
        """Step 1's frame model (frame_model 1; kept for long ticks in model 2): the frame's blitter
        capacity is computed first, and a render's CPU work is paid out of it, converted to time.
        In overlap and free mode that gives a render that is still planning the blitter-during-tick
        capacity as CPU time, more than the frame has after the tick (fixed by frame model 2)."""
        nonlocal cur, fallback
        avail = 0.0                             # blitter CCK available to renders in this frame
        if cur is not None:
            # a render in progress: overlap mode lets the blitter run during the tick, sequential
            # mode after it; in a long tick (no tick end) the HAL sets BLTEN from the second frame
            if not ended:
                avail = B.blit_usable * B.spin_blit if (spin_prev or cfg.get("free")) else 0.0
            else:
                avail = B.blit_usable * blit_share(x, B, cfg["overlap"], cfg.get("free", False))
        elif ended:
            cur = start(j)
            if cur is not None:
                # from the tick end on (free mode: at the profile's rate, the CPU may still run beside it)
                avail = (B.blit_usable * max(0.0, B.frame - c_cck) / B.frame
                         * (B.free_blit if cfg.get("free") else 1.0))
        elif spin_prev:
            # VERTB fallback snapshot (design 2.3): no tick end since the renderer became free, and
            # the main loop is busy at a second consecutive VERTB, so the HAL starts a render from
            # the state after the body and sets BLTEN; the blitter runs beside the spinning CPU
            cur = start(j)
            if cur is not None:
                fallback += 1
                avail = B.blit_usable * B.spin_blit
        while cur is not None:
            # the render's CPU work (front-end, decode) runs first, with the blitter idle
            if cur[1] > 0:
                take = min(cur[1], avail * B.frame / B.blit_usable)
                cur[1] -= take
                avail -= take * B.blit_usable / B.frame
            if cur[1] > 1e-6:
                break
            use = min(cur[0], avail)
            cur[0] -= use
            avail -= use
            blit_used[j] += use
            if cur[0] > 1e-6:
                break
            complete(j)
            if nb >= 3 and ended and avail > 0:
                cur = start(j)          # triple buffering: the next render starts at once

    def frame_v2(j: int, c_cck: float) -> None:
        """Frame model 2, for a frame whose tick ends (T5, step 2). Time runs from the VERTB:
        1. only a chain that is pending at the VERTB (its render's CPU work is done) can run beside
           the tick: overlap mode sets BLTEN after the handler, free mode never pauses. It runs at
           the overlap rate (ov_blit; free: free_blit) while the CPU runs the tick at ov_cpu, for
           at most the tick (stretched) or up to the deadline. The tick then ends at
           c_cck + d x (1 - ov_cpu), d = the time the two overlapped;
        2. after the tick end the CPU and the blitter take turns, as the M2 scheduler does: a
           render's CPU work (planning; the planning is suspended during the tick) gets the time
           to the frame end, then its chain gets the blitter at the post-tick rate (free mode:
           free_blit) for the rest of the frame. With triple buffering the next render starts as
           soon as one completes.
        If the chain spans the whole frame this equals model 1's capacity (blit_share); it differs
        where a render plans in the frame, or where a chain ends inside the overlapped tick."""
        nonlocal cur
        free = bool(cfg.get("free"))
        post_rate = B.blit_usable / B.frame * (B.free_blit if free else 1.0)
        if cur is None:
            cur = start(j)
        R = max(0.0, B.frame - c_cck)           # CPU CCK after the (unstretched) tick end
        if cur is not None and cur[1] <= 1e-6 and (cfg["overlap"] or free) and c_cck > 0:
            ov_rate = B.blit_usable / B.frame * (B.free_blit if free else B.ov_blit)
            d_max = c_cck / B.ov_cpu
            if d_max > B.deadline * B.frame:
                d_max = max(0.0, (B.deadline * B.frame - c_cck) / (1.0 - B.ov_cpu))
            use = min(cur[0], d_max * ov_rate)
            cur[0] -= use
            blit_used[j] += use
            d = use / ov_rate if ov_rate > 0 else 0.0
            R = max(0.0, B.frame - c_cck - d * (1.0 - B.ov_cpu))
            if cur[0] <= 1e-6:
                complete(j)
                if nb >= 3:
                    cur = start(j)
        while cur is not None and R > 1e-9:
            if cur[1] > 1e-6:
                take = min(cur[1], R)
                cur[1] -= take
                R -= take
                if cur[1] > 1e-6:
                    break
            use = min(cur[0], R * post_rate)
            cur[0] -= use
            R = max(0.0, R - use / post_rate)
            blit_used[j] += use
            if cur[0] > 1e-6:
                break
            complete(j)
            if nb >= 3:
                cur = start(j)          # triple buffering: the next render starts at once

    for j in range(nframes):
        # vblank of frame j: the newest completed render is shown from here on
        if pend:
            shown_snap = pend[-1][1]
            pend = []
        shown[j] = shown_snap
        c_cck, ended = cpu.frame_cpu(j, B, cfg["hooks"])
        x = c_cck / B.frame
        cpu_share[j] = x
        if cfg.get("cpu_free"):
            c_cck, x, ended = 0.0, 0.0, True
        if B.frame_model == 1 or not ended:
            frame_v1(j, c_cck, x, ended)
        else:
            frame_v2(j, c_cck)
        spin_prev = not ended
    res = summarize_sched(W, renders, shown, cpu_share, nframes, cfgname, grouping)
    res["vertb_fallback_renders"] = fallback
    res["seconds"] = round(time.time() - t0, 1)
    res["config"] = dict(cfg, name=cfgname, grouping=grouping, profile=profile, caches=caches)
    res["budget"] = asdict(B)
    res["costs"] = costs
    res["costs_provenance"] = provenance or {}
    res["workload"] = wpath
    res["cpu"] = cpudir
    if out:
        Path(out).mkdir(parents=True, exist_ok=True)
        stem = f"sched_{grouping}_{cfgname}" + (f"_{profile}" if profile != "chip" else "") + tag
        (Path(out) / f"{stem}.json").write_text(json.dumps(res, indent=1) + "\n")
        np.savez_compressed(Path(out) / f"{stem}.npz", renders=np.array(renders), shown=shown)
    print(f"{Path(wpath).parent.name} {grouping} {cfgname} ({profile}): {len(renders)} renders, {time.time() - t0:.0f} s",
          file=sys.stderr)
    return res


def summarize_sched(W, renders, shown, cpu_share, nframes, cfgname, grouping) -> dict:
    # frame j's labels come from snapshot j + 1 (its tick)
    snap_of = np.full(int(W.frame.max()) + 2, -1, dtype=np.int64)
    snap_of[W.frame] = np.arange(W.n)
    idx = snap_of[np.clip(np.arange(nframes) + 1, 0, len(snap_of) - 1)]
    ok = idx >= 0
    gp = np.zeros(nframes, bool)
    d6 = np.full(nframes, -1)
    pl = np.zeros(nframes, int)
    g = W.gameplay()
    gp[ok] = g[idx[ok]]
    d6[ok] = W.d6[idx[ok]]
    pl[ok] = W.pl[idx[ok]]
    # display periods: frames between changes of the shown snapshot (time-weighted)
    sh = shown[:nframes]
    change = np.r_[True, sh[1:] != sh[:-1]]
    starts = np.nonzero(change)[0]
    lens = np.diff(np.r_[starts, nframes])
    period = np.repeat(lens, lens).astype(float)
    lag = np.where(sh >= 0, np.arange(nframes) + 1 - np.where(sh >= 0, W.frame[np.clip(sh, 0, W.n - 1)], 0), -1)
    out = {"frames": int(nframes), "renders": len(renders), "areas": {}}
    groups = []
    for a in sorted(set(d6[gp].tolist())):
        m = gp & (d6 == a)
        groups.append((AREA_NAMES.get(a, hex(a)), m))
        m2 = m & (pl == 3)
        if m2.sum() >= 500:
            groups.append((AREA_NAMES.get(a, hex(a)) + " 2P", m2))
    groups.append(("all gameplay", gp))
    for name, m in groups:
        if m.sum() < 50:
            continue
        rate = 50.0 / period[m]
        nsw = int((change & m).sum())
        out["areas"][name] = {
            "frames": int(m.sum()),
            "rate_mean": round(50.0 * nsw / m.sum(), 2),
            "rate_p50": round(float(np.percentile(rate, 50)), 2),
            "rate_p10": round(float(np.percentile(rate, 10)), 2),
            "rate_p1": round(float(np.percentile(rate, 1)), 2),
            "period_p50": float(np.percentile(period[m], 50)),
            "period_p90": float(np.percentile(period[m], 90)),
            "period_p99": float(np.percentile(period[m], 99)),
            "lag_p50": float(np.percentile(lag[m][lag[m] >= 0], 50)) if (lag[m] >= 0).any() else None,
            "lag_p99": float(np.percentile(lag[m][lag[m] >= 0], 99)) if (lag[m] >= 0).any() else None,
            "cpu_share_p50": round(float(np.percentile(cpu_share[m], 50)), 3),
            "cpu_share_p99": round(float(np.percentile(cpu_share[m], 99)), 3),
        }
    return out


# ------------------------------------------------------------------------------------------------ table
def closed_form(sims: list[Path], cpudir: Path, budget: Budget, grouping_label: str) -> list[dict]:
    """Design 9.2's closed form with measured demand(k) per area (m2_cachesim summaries)."""
    cpu = Cpu(cpudir)
    S = {}
    for d in sims:
        for p in sorted(Path(d).glob("summary_k*.json")):
            s = json.loads(p.read_text())
            S[s["k"]] = s
    ks = sorted(S)
    rows = []
    # players per frame from the workload (for the 2P rows: ticks with both players in the game)
    try:
        Wl = Workload(Path(S[ks[0]]["workload"]))
        plf = np.zeros(int(Wl.frame.max()) + 2, dtype=np.int32)
        plf[Wl.frame] = Wl.pl
    except Exception:          # noqa: BLE001 - the table still works without the player filter
        plf = None
    areas = [a for a in S[ks[0]]["areas"] if a != "all gameplay" and not a.endswith("2P") and a != "all gameplay 2P"]
    for area in areas + [a for a in S[ks[0]]["areas"] if a.endswith(" 2P") and a != "all gameplay 2P"]:
        two = area.endswith(" 2P")
        base = area[:-3] if two else area
        d6 = [k for k, v in AREA_NAMES.items() if v == base]
        if not d6:
            continue
        players = None
        if plf is not None:
            players = (plf == 3) if two else np.ones_like(plf, dtype=bool)
            players = np.r_[players[1:], False]       # tick T's snapshot is capture frame T + 1
        tc = cpu.tick_costs(d6[0], players)
        if len(tc) < 100:
            continue
        row = {"area": area, "grouping": grouping_label, "tick_p50": float(np.percentile(tc, 50)),
               "tick_p99": float(np.percentile(tc, 99))}
        for cfgname, cfg in CONFIGS.items():
            if cfg.get("cpu_free"):
                continue
            for q, qn in ((50, "p50"), (99, "p99")):
                tick = row[f"tick_{qn}"] * budget.cyc2cck / budget.S * (budget.hook_tick if cfg["hooks"] else 1.0)
                body = (2061 if q == 50 else 3320) * (budget.hook_body if cfg["hooks"] else 1.0)

                kav = [kk for kk in ks if area in S[kk]["areas"]]

                def dem(F):
                    if not kav:
                        return None, None
                    k = min(kav, key=lambda kk: (abs(kk - F), -kk))
                    a_ = S[k]["areas"].get(area)
                    if a_ is None:
                        return None, None
                    return a_["blit_cck"][qn], a_["cpu_cck"][qn]

                def fits(F):
                    D, Cr = dem(F)
                    x = (budget.hal + body + tick + Cr / F) / budget.frame
                    return D <= F * budget.blit_usable * blit_share(x, budget, cfg["overlap"]), x
                if dem(1)[0] is None:
                    continue
                if cfg["nbuf"] >= 3:
                    lo, hi = 1.0, 64.0
                    if fits(lo)[0]:
                        hi = lo
                    for _ in range(40):
                        mid = (lo + hi) / 2
                        if fits(mid)[0]:
                            hi = mid
                        else:
                            lo = mid
                    F = hi
                else:
                    F = 1
                    while F < 64 and not fits(F)[0]:
                        F += 1
                x = fits(F)[1]
                row[f"{cfgname}_{qn}_F"] = round(F, 2)
                row[f"{cfgname}_{qn}_hz"] = round(50.0 / F, 1)
                row[f"{cfgname}_{qn}_cpu"] = round(x, 3)
        rows.append(row)
    return rows


def cmd_table(a) -> int:
    B = Budget()
    rows = closed_form([Path(s) for s in a.sim], Path(a.cpu), B, a.label)
    hdr = "| area | tick p50 / p99 (k cycles) | baseline p50 / p99 Hz | overlap | hooks | triple | all levers |"
    L = [hdr, "|---|---|---|---|---|---|---|"]
    for r in rows:
        cells = [f"{r[c + '_p50_hz']} / {r[c + '_p99_hz']}" for c in ("baseline", "overlap", "hooks", "triple", "levers")]
        L.append(f"| {r['area']} | {r['tick_p50'] / 1e3:.1f} / {r['tick_p99'] / 1e3:.1f} | " + " | ".join(cells) + " |")
    print("\n".join(L))
    if a.json:
        Path(a.json).write_text(json.dumps(rows, indent=1) + "\n")
    return 0


def cmd_sched(a) -> int:
    out = str(Path(a.out or Path(a.workload).parent / "sched").resolve())
    costs = asdict(Costs())
    given, prov = load_costs(a.costs, a.cost)
    costs.update(given)
    budget = asdict(Budget())
    if a.profile != "chip" or a.profile_explicit:
        budget.update(profile_budget(a.profile))
    if a.budget:
        budget.update(json.loads(Path(a.budget).read_text()))
    if a.frame_model is not None:
        budget["frame_model"] = a.frame_model
    if a.config == "all":
        names = [n for n in CONFIGS if not CONFIGS[n].get("free") and n != "overlap_hooks"]
    elif a.config == "fast":
        names = FAST_CASES[a.profile]
    else:
        names = a.config.split(",")
    caches = cache_sizes(a.caches)
    tag = a.tag
    if a.caches and caches != CACHE_SIZES["design"]:
        name = next((n for n, v in CACHE_SIZES.items() if v == caches), None)
        tag = "_" + (name or f"{caches['tiles']}-{caches['comp_bytes'] // 160}-{caches['cells']}") + tag
    if budget.get("frame_model", 2) != 2:
        tag = f"_fm{budget['frame_model']}" + tag
    jobs = [(str(a.workload), str(a.cpu), a.grouping, n, costs, budget, out, a.profile, prov, tag, caches)
            for n in names]
    if a.jobs > 1 and len(jobs) > 1:
        with mp.Pool(min(a.jobs, len(jobs))) as pool:
            res = pool.starmap(schedule, jobs)
    else:
        res = [schedule(*j) for j in jobs]
    print(report_sched(res))
    return 0


def cmd_profiles(a) -> int:
    print("| profile | S alone | S under blitter | ov_cpu | blitter while the CPU works | body vs chip | renderer CPU vs chip (est.) |")
    print("|---|---|---|---|---|---|---|")
    for n, p in FAST_PROFILES.items():
        b = profile_budget(n)
        print(f"| {n} | {p['s_alone']} | {p['s_blit']} | {b['ov_cpu']:.3f} | {b['ov_blit']:.3f} | {p['body']:.3f} | "
              f"{p['rend']:.3f} |")
    for n, p in FAST_PROFILES.items():
        print(f"- {n}: {p['note']}; spike F cases: {', '.join(FAST_CASES[n])}")
    return 0


def fit_costs(specs: list[str], base: str | None = "step1") -> dict:
    """T6's fit (m2.md 4.4) as a --costs file: see the module docstring, "fit"."""
    rows, used = [], []
    for spec in specs:
        parts = spec.rsplit(":", 2)
        run, w0, w1 = (parts[0], int(parts[1]), int(parts[2])) if len(parts) == 3 else (spec, 0, 10**9)
        p = Path(run) / "renders.csv"
        n0 = len(rows)
        with open(p) as f:
            for r in csv.DictReader(f):
                if w0 <= int(r["tag"]) <= w1 and int(r["fshown"]) > 0:
                    rows.append({k: int(v) for k, v in r.items()})
        used.append({"run": run, "from_vbl": w0, "to_vbl": w1, "renders": len(rows) - n0})
    if len(rows) < 8:
        raise SystemExit(f"fit: only {len(rows)} shown renders in the given windows")

    def g(k):
        return np.array([r[k] for r in rows], dtype=float)
    fe, dec, cell = g("fecck"), g("deccck"), g("cellcck")
    pieces, obj = g("npieces"), g("nobjdrawn") + g("nhuddrawn")
    other = np.maximum(0.0, g("blocks") - 8 * obj)
    y = fe - dec - cell
    X = np.stack([np.ones_like(y), pieces, obj, other], 1)
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    pred = X @ coef
    src = "m2_budget.py fit over " + ", ".join(f"{Path(u['run']).name} {u['from_vbl']}-{u['to_vbl']} ({u['renders']})"
                                               for u in used) + f": {len(rows)} shown on-target renders (emulated)"
    out: dict = {"preset": base} if base else {}

    def put(k, v, what):
        out[k] = {"value": v, "status": "measured", "source": f"{src}; {what}"}
    put("front_end_cpu", round(float(coef[0])), "least-squares constant of RL_FECCK - RL_DECCCK - RL_CELLCCK")
    put("fe_per_piece", round(float(coef[1]), 1), "per snapshot piece (same fit)")
    put("chain_obj_cpu", round(float(coef[2])), "per drawn object, world or HUD strip (same fit)")
    put("chain_block_cpu", round(float(coef[3]), 1), "per other chain block (same fit)")
    put("tile_decode_cpu", round(float(dec.sum() / max(1.0, g("tmiss").sum()))), "sum RL_DECCCK / sum RL_TMISS")
    put("cell_compose_cpu", round(float(cell.sum() / max(1.0, g("cmiss").sum()))), "sum RL_CELLCCK / sum RL_CMISS")
    ss = float(((y - y.mean()) ** 2).sum())
    out["_fit"] = {"runs": used, "renders": len(rows),
                   "r2": round(1 - float(((y - pred) ** 2).sum()) / ss, 3) if ss > 0 else None,
                   "residual_p90_abs": round(float(np.percentile(abs(y - pred), 90))),
                   "means": {"fecck": round(float(fe.mean())), "deccck": round(float(dec.mean())),
                             "cellcck": round(float(cell.mean())), "pieces": round(float(pieces.mean()), 1),
                             "objects_drawn": round(float(obj.mean()), 2), "other_blocks": round(float(other.mean()), 1),
                             "tile_misses": round(float(g("tmiss").mean()), 2),
                             "cell_misses": round(float(g("cmiss").mean()), 2)},
                   "note": "emulated A1200 (PUAE); RL_FECCK includes every segment of a suspended planning"}
    return out


def cmd_fit(a) -> int:
    res = fit_costs(a.runs, None if a.base == "none" else a.base)
    text = json.dumps(res, indent=1) + "\n"
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(text)
    print(text, end="")
    return 0


def report_sched(res: list) -> str:
    areas = []
    for r in res:
        for a in r["areas"]:
            if a not in areas:
                areas.append(a)
    names = [r["config"]["name"] + (f" [{r['config'].get('profile')}]" if r["config"].get("profile", "chip") != "chip" else "")
             for r in res]
    L = ["| area | " + " | ".join(f"{n}: p50 / p10 / p1 (mean) Hz" for n in names) + " |",
         "|---|" + "---|" * len(names)]
    for a in areas:
        cells = []
        for r in res:
            x = r["areas"].get(a)
            cells.append(f"{x['rate_p50']:.1f} / {x['rate_p10']:.1f} / {x['rate_p1']:.1f} ({x['rate_mean']:.1f})" if x else "-")
        L.append(f"| {a} | " + " | ".join(cells) + " |")
    return "\n".join(L)


def cmd_report(a) -> int:
    order = list(CONFIGS)
    for d in a.dirs:
        files = sorted(Path(d).glob("sched_*.json"))
        for g in sorted({p.stem.split("_")[1] for p in files}):
            rs = [json.loads(p.read_text()) for p in files if p.stem.split("_")[1] == g]
            rs.sort(key=lambda r: (list(FAST_PROFILES).index(r["config"].get("profile", "chip")),
                                   order.index(r["config"]["name"])))
            print(f"\n### {d}, grouping {g}\n")
            print(report_sched(rs))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("table")
    t.add_argument("--sim", action="append", required=True, help="m2_cachesim.py output dir (summary_k*.json)")
    t.add_argument("--cpu", required=True)
    t.add_argument("--label", default="")
    t.add_argument("--json")
    s = sub.add_parser("sched")
    s.add_argument("workload")
    s.add_argument("--cpu", required=True)
    s.add_argument("--grouping", default="grid")
    s.add_argument("--config", default="all")
    s.add_argument("--costs", help="Costs fields: a preset (" + ", ".join(COST_PRESETS) + ") or a JSON file")
    s.add_argument("--cost", action="append", default=[], metavar="NAME=VALUE",
                   help="override one Costs field, e.g. front_end_cpu=12000 or tile_decode_cpu=850 (repeatable)")
    s.add_argument("--budget", help="JSON overriding Budget fields")
    s.add_argument("--profile", choices=list(FAST_PROFILES), default=None,
                   help="CPU profile (default chip, the M2 design): sets S, overlap factors, body and renderer CPU")
    s.add_argument("--tag", default="", help="suffix of the output file names")
    s.add_argument("--caches", help="cache sizes RenderSim plans with: " + ", ".join(CACHE_SIZES)
                   + ", TILES,COMP_UNITS[,CELLS] or an M2 build report OUT.json (default design)")
    s.add_argument("--frame-model", type=int, choices=(1, 2), default=None,
                   help="2 (default): the corrected frame model; 1: step 1's (reproduces the step-1 and T6 "
                        "tables; adds _fm1 to the file names)")
    s.add_argument("--jobs", type=int, default=5)
    s.add_argument("--out")
    r = sub.add_parser("report")
    r.add_argument("dirs", nargs="+")
    sub.add_parser("profiles", help="the CPU profiles of --profile")
    f = sub.add_parser("fit", help="CPU unit costs from on-target renders (a --costs file)")
    f.add_argument("runs", nargs="+", metavar="RUN[:V0:V1]", help="m2run.py run directory with renders.csv, "
                   "optionally with the tag window")
    f.add_argument("--base", default="step1", help="preset the file starts from (" + ", ".join(COST_PRESETS)
                   + ", or none)")
    f.add_argument("--out", help="write the costs JSON here (under build/)")
    a = ap.parse_args()
    if a.cmd == "sched":
        a.profile_explicit = a.profile is not None
        a.profile = a.profile or "chip"
    return {"table": cmd_table, "sched": cmd_sched, "report": cmd_report, "profiles": cmd_profiles,
            "fit": cmd_fit}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
