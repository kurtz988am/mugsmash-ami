# Two players over the whole game: analysis of the duo1 recording

Date: 2026-11-21 (M2 step 2, task D; revised when M2 was resumed, with the unit costs measured on
target in step 2, and again for T5's corrected frame model, see below). This report analyses `rec/inp/duo1.inp`, the author's 2-player recording of
the whole game: the author plays P1, and the P2 helper bot plays P2
([../recording-2p.md](../recording-2p.md)). It closes the data gap of risk R7 (2-player load in the
busy stages) and restates the 2-player figures of [../m2-design.md](../m2-design.md) section 9.4.
It holds no ROM content: only addresses, counts, sizes and measurements.

**T6's final figures (2026-11-21).** After this report, T6 refitted the step-2 CPU costs with the
renderer's CPU clock `r_cpu` (decode and cell composition no longer count the ticks that ran while
a planning was suspended): front end 34.5k + 391 per piece + 5.8k per drawn object + 467 per
other block, 2.85k per tile miss, 6.4k per cell (the preset `step2`, m2-design 9.5). With them
and frame model 2, duo1's stages 1-6 with both players in play give 5.0 renders per second at
baseline (this report: 4.8), 6.4 with all levers (6.2) and 13.1 with everything in fast RAM
(13.0); 1P 8.3 / 10.8 / 19.8. The conclusions here are unchanged. T6 also ran duo1's stage 1 on
the emulated A1200 (the replay scenario `duo1_stage1`): **5.12 renders per second measured**,
against 5.14 in the model with the build's cache sizes. m2-design 9.4 and m2.md 4 have them.
This supersedes three statements below (final verification of M2): section 9's "no 2P scenario
has run on the Amiga" and section 8's "on-target 2P measurement" item (duo1_stage1 now exists);
"T6's fit over 2,363 renders, R² 0.83" (the final fit is over 2,410 renders, R² 0.895); and
section 8's remarks that design 9.5 uses frame model 1 and lacks build-cache rows (9.5 now uses
frame model 2 and has them).

**How to read the numbers.**
- **MAME** = counted in MAME 0.289, headless replay of the recording. CPU cycles, sprite counts and
  the timeline are MAME figures.
- **Offline model** = spike W's model of the M2 renderer ([../m2-step1.md](../m2-step1.md) section
  3.3, design 9.1): the recorded game replayed snapshot by snapshot through the planner and the
  caches, then frame by frame through the scheduler. Its counts are exact for the model. **Its
  display rates and every Amiga time are estimates (est.).** It runs with one of two sets of unit
  costs:
  - **measured costs** (the current figures): the CPU costs that T6 fitted to the integrated M2
    build on the emulated A1200 (PUAE), stage 1, 1P (design 9.5): a front end of 46.6k CCK per
    render + 298 per sprite piece + 5.3k per drawn object + 349 per other chain block, 3.7k per
    tile decode and 8.1k per composed cell; the blitter costs measured in step 1. With them the
    model gives 10.0 renders per second for m1_stage1, where the emulated target shows 9.1: the
    model is about 10 % optimistic there.
  - **step-1 costs**: design 9.1's estimates (front end 15k, 1k per tile decode, 2k per cell).
    Task D's first run used them. They stay here as the like-for-like comparison with step 1's
    figures (design 9.3 and the helper approximation).
- **Frame model**: how the schedule model shares each 50 Hz frame between the tick, a render's CPU
  work (its planning) and the blitter (`m2_budget.py`, `Budget.frame_model`). There are two:
  - **frame model 2** (T5's correction in step 2, the tool's default since then): only a blit
    chain that is already waiting at the VERTB runs beside the tick (overlap mode, and the "free"
    mode of the fast-RAM profile). A render that is still planning gets only the CPU time left in
    the frame after the tick. **All current figures in this report use frame model 2.**
  - **frame model 1** (step 1's; T6 used it for design 9.5, and so did this report's previous
    revision): it paid a render's planning out of the frame's blitter capacity. In overlap and
    free mode a render that was still planning therefore got the blitter's capacity beside the
    tick as CPU time, more than the frame has after the tick. With the CPU-bound renderer of step 2
    this makes overlap, all levers and the fast-RAM free mode optimistic. Figures that still use it
    are marked **fm1**.
  - Baseline, hooks, triple buffering and the ceiling give identical schedules under both (checked
    for duo1 and full2). The target sides with frame model 2: on m1_stage1 the emulated target
    gains 6.0 % from overlap (design 9.5); frame model 2 gives +4.0 %, frame model 1 +12.5 %.
- **Nothing in this task ran on an Amiga, emulated or real.** The measured costs come from T6's
  emulated runs.
- The 1P reference is `rec/inp/full2.inp` (the author's 1-player recording of the whole game,
  [full2-coverage.md](full2-coverage.md)). The **helper approximation** is step 1's 2P stand-in:
  full2's P1 inputs replayed with the P2 helper (design 9.4).

**Terms.**
- **Tick**: one pass of the game's main loop (one logic step). **Tick cost**: arcade cycles of the
  tick's work plus its mean vblank interrupt, at 12 MHz; one arcade frame is 200,000 cycles.
- **Gameplay**: the play phase of a stage (scene phase D5 = $20), as in full2-coverage.md.
- **In play**: a player's actor is active (actor field `$1C0588` = 1). **In the game**: the
  players byte `$1C01A9` has the player's bit, which also covers the continue countdown.
  "Both in play" is read from work-RAM samples every 60 frames (nearest sample), as in step 1.
- **Render**: drawing one snapshot of the game state into a back buffer. **Front end**: the CPU
  part of a render, from the snapshot to the submitted blit chain (parse, group, plan, cache
  decodes, chain writing). **Display rate**: renders shown per second on the 50 Hz Amiga display.
  Mean = shown renders per second; p50 / p10 = the rate held at least 50 % / 90 % of the time.
- **Baseline** = the M2 baseline: sequential scheduler, double buffering, no new game patches.
  **All levers** = overlap scheduler + upload and metasprite hooks + triple buffering.
  **Ceiling** = the blitter never waits for the CPU (a bound, not a machine).
- **Payload caches**: the cache sizes of the default M2 build, 768 tile entries and a composed
  ring of 357 units of 160 bytes (55.8 KB; spr-renderer.md 7). The model's default is 1,024
  entries and 88 KB, the sizes of the design.
- **CCK**: PAL colour clock, 1/3,546,895 s; one 50 Hz frame is 71,051 CCK.
- pN = N-th percentile.

---------------------------------------------------------------------------------------------------

## 0. Summary

- **The recording replays exactly**, checked twice (task D's first run and the resume):
  `play.py verify` matches the recorded P2 log at all 149,002 vbls and its 249 RAM checkpoints,
  and the two replays' P2 logs are byte-identical.
- **The whole game, with both players in play nearly all the time.** All 7 stages, the 4 bonus
  scenes and the ending, in 41.4 minutes (full2 1P: 55). P2 joins 10 s after P1 starts and stays
  in the game until the ending. **Both players are in play in 99.5 % of the gameplay samples**,
  and in at least 97 % in every area (the helper approximation had 63 % overall, 13-56 % in
  stages 5a, 5b and 6a, and nothing in 6b and 7).
- **Logic CPU (MAME):** 2P raises the tick p99 by 12 % in stages 1-6 (137.4k against 122.8k
  cycles) and the p50 by 19 %. The worst tick is **167.2k cycles (84 % of an arcade frame, stage
  6b)**. **No overrun** in 127,160 gameplay ticks. On the A1200 that is at most 63 % of a 50 Hz
  frame (est.).
- **Sprites (MAME, offline grouping):** world pieces p50 -1 to +45 % against 1P in stages 1-6
  (+91 % in 4b), p99 -4 to +29 %; HUD 63-78 pieces (12 strips) against 44-59 (8 strips).
- **Display rate with the measured costs (offline model, frame model 2, est.), both players in
  play, stages 1-6 without the elevators: baseline 4.8 renders per second (p50 4.2, p10 2.6), all
  levers 6.2 (5.6 / 3.6).** That is 41 % and 42 % below 1P (8.2 and 10.7). Every busy area is
  29-52 % below 1P; the worst are 6a (4.2), 4b and 5a (4.4; 5a p50 3.3). The baseline reproduces
  T6's run of design 9.5 exactly. Design 9.5's all-levers figures (6.9 in 2P, 11.6 in 1P) are
  frame model 1 values.
- **Why 2P is slower:** the front end. At 16.7 Hz the modelled renderer CPU per render rises
  from 168k to 231k CCK (mean, +38 %; p50 +46 %): more pieces to parse, more drawn objects and
  about twice the tile decodes (section 6.2). The blitter demand rises 33 % (p50), but the
  ceiling (26.0) is still 5.4 times the 2P baseline.
- **The helper approximation was optimistic:** with the measured costs it gives 6.1 renders per
  second (stages 1-6, both in play), 27 % above duo1.
- **Levers in 2P (measured costs, frame model 2, stages 1-6):** hooks +16 % (1P +12 %), overlap
  +6 % (+5 %), triple buffering +5 % (+11 %), all three +29 % (+30 %). A 2,048-entry tile cache:
  +11 % (+7 %). With frame model 1 the previous revision gave overlap +22 % and all levers +44 %;
  those values were optimistic (see "Frame model" above).
- **Fast RAM** (the emulated 68020 profiles of section 15, frame model 2): with work RAM, stack
  and sprite buffer in fast RAM (profile c), 6.6 renders per second at baseline and 8.3 with all
  levers (1P 10.6 / 13.8). With all game code and data in fast RAM, no time slicing and triple
  buffering: **13.0** (1P 19.8), or 13.5 over all gameplay (1P 20.7). The previous revision's
  13.9 / 14.4 (1P 20.7 / 21.5) were frame model 1 values.
- **The payload caches cost 5-6 % in 2P** (1P 4-5 %): 4.6 at baseline and 5.9 with all levers,
  with the default build's 768 tile entries and 357-unit ring. **That ring overflows in 31 % of
  the 2P baseline renders and 54 % with all levers** (1P 7.5 % and 18 %; with 88 KB 0.6 % and
  10 %). The model prices an overflow like a miss, so the 5-6 % is a lower bound: T3's request
  for an 83 KB CPU-only region (spr-renderer.md 7 and 10) matters most in 2P.
- **Latency** (snapshot to the frame that first shows it): at baseline p50 10 frames in 2P
  against 5 in 1P (the 1P model equals the 5 frames measured on target), p99 25 against 16; all
  levers 9 / 19 (1P 5 / 13).
- **For the design:** R7 stays closed as a data gap and confirmed as a rate risk. Design 9.4's
  baseline figures are confirmed. Its all-levers figure, and the overlap, all-levers and fast-RAM
  figures of design 9.5 and 15, are frame model 1 values that frame model 2 lowers. Section 8
  lists what to change and add: the 2P lever values under frame model 2, the per-area 2P table,
  the 2P fast-RAM rate, the cost of the payload caches, and the 2P latency.

---------------------------------------------------------------------------------------------------

## 1. Data and method

All MAME runs replay `rec/inp/duo1.inp` with `rec/cfg` through `tools/mame/run.py --p2`
(SDL dummy drivers, `-video none`, no window). `--p2` loads the recording's own helper and
parameters from the sidecar and checks the replayed P2 log against `rec/inp/duo1.p2log`.
Outputs are in `build/m2/d/` (gitignored).

| Run | Probe | Gives |
|---|---|---|
| `verify`, `s2/verify` | `tools/mame/play.py verify` | the replay check, P2 statistics (first run and resume) |
| `duo1/cpu` | `cpu_frames.lua` | busy cycles per frame and per tick |
| `duo1/timeline` | `full2_timeline.lua` with `FULL2_WATCH=1c01a4,1c1724,1c1726,1c01a8` | scene code and phase at every tick, players byte, credits and lives |
| `duo1/video` | `video_capture.lua` | VRAM, palette, sprite RAM and scroll per frame; work RAM every 60 frames |

Analysis, with the tools of full2-coverage.md and spike W, unchanged in their logic:
- `full2_timeline.py`, `full2_cpu.py` and `full2_video.py` hard-code `build/full2/`. Copies in
  `build/m2/d/tools/` change only the base directory (to `build/m2/d/duo1/`); `build/full2/` was
  not moved or changed. `video_analyze.py` ran unchanged.
- **Three frozen sets of the model tools** (`m2_workload.py`, `m2_cachesim.py`, `m2_budget.py`),
  each changed only in the repository root and the import path:
  - `build/m2/d/tools/`: the step-1 versions, taken at the start of task D, before T5's step-2
    edits. All step-1-cost figures (sections 6.1 and 7.5) use them.
  - `build/m2/d/tools_s2/`: T5's first step-2 versions, taken when M2 was resumed (the same files
    T6 ran for design 9.5). They add the cost presets and `--cost`, the corrected hooks factors
    (0.752 on the tick, 0.21 on the body) and the fast-RAM CPU profiles. They still have frame
    model 1. The fixed-rate simulations (sections 6.2, 6.3 and 7.4) and all fm1 reference values
    use them.
  - `build/m2/d/tools_s3/`: T5's current versions (frame model 2 by default, `--caches`,
    `--frame-model`), taken for this revision. Every event-driven schedule with the measured costs
    (sections 6.3, 7.1-7.3 and 8) uses them.
  - Both step-2 sets run with T6's fitted costs (`costs_t6.json`, frozen as
    `build/m2/d/s2/costs_t6.json`). The fixed-rate simulations and the closed form do not depend on
    the frame model: with `tools_s3`, the duo1 16.7 Hz simulation gives byte-identical renders
    and per-area summaries, and `m2_budget.py table` byte-identical tables (duo1 and full2).
- Planner: the recommended one (HUD strips at most 32 px tall, the minimal dirty planner of design
  4.5), 2 buffers unless stated. Schedule configurations as in design 9.1.
- Scratch scripts in `build/m2/d/scripts/` (first run), `build/m2/d/s2/` (resume) and
  `build/m2/d/s3/` (this revision) apply the "both in play" filter and assemble the tables.
  Checks:
  - on step 1's outputs they reproduce design 9.3 (1P) and 9.4 (helper) exactly, for example
    19.5 / 28.5 / 36.1 in stage 1 (1P) and 13.3 / 20.8 / 27.8 in stage 5a (helper);
  - the resume's duo1 schedules with the measured costs are identical to T6's (every
    configuration: the same renders, fallbacks and per-area rates), and the 1P figures equal
    design 9.5 (stage 1 8.6 / 12.0 / 36.2; all gameplay 8.7 / 12.1; fast RAM 21.5), all under
    frame model 1;
  - under frame model 2 (`tools_s3`), the baseline, hooks, triple and ceiling schedules are
    identical to the frame-model-1 ones, for duo1 and full2, and for the payload and 2,048-entry
    baselines and the profile-c baseline. The schedules with overlap (overlap, all levers, and
    their profile-c and payload variants) and the fast-RAM free mode differ. This
    revision's full2 schedules (chip RAM, profiles c and all) are identical to T5's own
    frame-model-2 runs, and its duo1 ones to the verifier's independent re-run;
  - `tools_s3` with `--frame-model 1` and the step-1 costs reproduces the first run's duo1
    overlap and all-levers schedules exactly;
  - the cache-size scripts, run at the model's default sizes, give schedules identical to
    `m2_budget.py sched` (duo1 and full2, both frame models), so they change only the cache
    sizes. The frame-model-2 payload schedules are also identical to those of T5's
    `--caches payload` (full2 in T5's run, duo1 in the verifier's).

---------------------------------------------------------------------------------------------------

## 2. Replay validation (MAME)

- **`play.py verify rec/inp/duo1.inp`:** "P2 log MATCHES the recording (149,002 of 149,002
  recorded vbls, 249 RAM checkpoints)", then "OK: the recording replays exactly". MAME plays
  149,004 input frames (41.4 minutes) and exits at the end of the input.
- **Repeated at the resume** (`build/m2/d/s2/verify`): the same result, and the replayed P2 log
  and the P2 statistics are byte-identical to the first run's.
- **The four analysis replays** (cpu, video, and the timeline twice) each match the recorded P2
  log at every vbl and checkpoint, so every probe saw the recorded game.
- **The capture is consistent:** `video_analyze.py` re-rendered the captured frames with 0
  mismatches against 83 MAME snapshots; `m2_workload.py extract` found the scroll registers and
  the applied scroll equal in 99.99 % of the snapshots, as for full2 and the helper run.
- **The planner stays exact on 2P data:** `m2_cachesim.py check` replayed 21,554 duo1 renders on
  real bitmaps against a full reference render, with 0 wrong pixels. The six windows cover stage
  1, 4b, 5a (50 Hz), 5c, 6a and 6b (3 buffers).
- The timeline was run twice: the command in recording-2p.md section 3 leaves `FULL2_WATCH` at its
  default (credits only), so the first run logged no lives. The second run used full2's four
  watched words. Both runs agree on every scene change.

---------------------------------------------------------------------------------------------------

## 3. How far the game got, and who played

**The whole game.** P1 starts at frame 3,693. P2 joins at frame 4,314 in stage 1 (the helper
presses start once the play phase is under way) and stays in the game to the ending. The ending
starts at frame 143,602; P1 leaves the game at 144,242, P2 at 145,204; the title returns at
148,454.

**Credits:** 33 of 99 used. P1: the start and 9 continues; it loses 18 lives. P2: the join and 22
continues; it loses 45 lives. Credits never fell near the helper's reserve of 30.

Per area (seconds = the whole area including loads and walk-ins, without its bonus scene (D5 =
$50), as in full2-coverage.md; gameplay samples = work-RAM samples on gameplay snapshots; the
helper column is step 1's approximation):

| Area (D6) | duo1 s | full2 s | P1 in play | P2 in play | both in play | lives lost P1 / P2 | helper: both in play |
|---|---:|---:|---:|---:|---:|---|---:|
| 1 street ($10) | 157 | 219 | 100 % | 100 % | 100 % | 1 / 1 | 98.5 % |
| 2a factory ($20) | 121 | 168 | 98.1 % | 100 % | 98.1 % | 1 / 2 | 61.6 % |
| 2b glass elevator ($21) | 20 | 19 | 100 % | 100 % | 100 % | 0 / 1 | 0 % |
| 2c hotel ($22) | 136 | 256 | 100 % | 100 % | 100 % | 1 / 1 | 95.1 % |
| 3a tube elevator ($30) | 20 | 34 | 100 % | 100 % | 100 % | 0 / 1 | 0 % |
| 3b tree-lined street ($31) | 277 | 352 | 99.6 % | 100 % | 99.6 % | 1 / 5 | 69.4 % |
| 4a harbour pier ($40) | 241 | 356 | 100 % | 100 % | 100 % | 1 / 2 | 64.8 % |
| 4b ship deck ($41) | 77 | 135 | 98.6 % | 98.6 % | 97.2 % | 1 / 3 | 46.8 % |
| 5a downtown street ($50) | 178 | 240 | 100 % | 100 % | 100 % | 1 / 5 | 33.3 % |
| 5b back alley ($51) | 148 | 191 | 99.3 % | 100 % | 99.3 % | 1 / 1 | 55.9 % |
| 5c Chinatown street ($52) | 157 | 215 | 99.1 % | 100 % | 99.1 % | 3 / 5 | 86.2 % |
| 6a shop street ($60) | 222 | 284 | 99.0 % | 99.5 % | 98.6 % | 1 / 4 | 12.8 % |
| 6b restaurant and warehouse ($61) | 189 | 218 | 100 % | 100 % | 100 % | 1 / 4 | not reached |
| 7 final room ($70) | 286 | 458 | 99.6 % | 100 % | 99.6 % | 5 / 10 | not reached |
| ending ($100) | 81 | 66 | - | - | - | - | - |
| **all gameplay** (122,315 snapshots, 2,029 samples) | | | **99.6 %** | **99.9 %** | **99.5 %** | 18 / 45 | 63.2 % |

- **P2's share in play, every vbl** (the helper's own count, all phases of each scene code):
  139,221 of 149,003 vbls (93 % of the recording, title and ending included); 94.4 % of stage 1
  (before the join) and 99.8-100 % of every other area.
- The game moved faster than in 1P: every busy area took 13-47 % less time (6b 13 %, 2c 47 %;
  the final room 38 %), most likely because two players clear the enemies faster. That also
  means more scrolling per second (section 6).
- **P2's behaviour** (helper statistics): 4,282 attacks, 111 per minute in play (step 1's run on
  full2's inputs: 76); fighting in 77 % of its play time; 1.85 enemies on screen on average; mean
  distance to P1 85 px; off screen 1,524 vbls (1.0 %). Of 424 hits P1 took, 29 came with P2 close
  and no enemy near, an upper bound for friendly fire.
- **Caveat:** P2 is the helper bot, not a person. A human P2 may move, scroll the camera and fight
  differently. P1 is the author playing a real 2-player game, which the helper approximation was
  not (it replayed full2's 1-player inputs).

---------------------------------------------------------------------------------------------------

## 4. CPU per tick (MAME; Amiga shares est.)

Gameplay ticks without scripted waits. 1P = full2 with the players byte at 1. duo1 = both in
play. Amiga share (est.) = the CPU time of the tick on the A1200 (HAL 300 CCK + body 0.213 CCK per
interrupt cycle + work x 0.29557 / 1.075) as a share of the 71,051-CCK 50 Hz frame; this is
`m2_budget.py`'s model, with S = 1.075 measured in M1 (emulated; T6 measured a median of
1.053-1.075 in the M2 build).

| Area | ticks (duo1) | 1P tick p50 / p99 / max (k cycles) | duo1 tick p50 / p99 / max | p99 vs 1P | duo1 Amiga share p99 / max (est.) |
|---|---:|---|---|---:|---|
| 1 ($10) | 8,445 | 63.2 / 99.8 / 110.7 | 76.5 / 114.6 / 124.9 | +15 % | 43 / 47 % |
| 2a ($20) | 6,304 | 60.0 / 107.9 / 119.8 | 81.7 / 126.0 / 140.7 | +17 % | 47 / 53 % |
| 2b ($21) | 649 | 66.3 / 83.8 / 88.3 | 73.7 / 94.8 / 98.1 | +13 % | 36 / 37 % |
| 2c ($22) | 7,805 | 64.3 / 107.0 / 124.0 | 82.9 / 113.0 / 134.2 | +6 % | 42 / 51 % |
| 3a ($30) | 801 | 78.9 / 89.5 / 133.7 | 80.6 / 102.1 / 138.2 | +14 % | 39 / 52 % |
| 3b ($31) | 15,608 | 71.6 / 105.9 / 116.4 | 82.5 / 121.9 / 138.7 | +15 % | 46 / 52 % |
| 4a ($40) | 13,874 | 71.1 / 95.8 / 116.9 | 85.9 / 109.0 / 123.3 | +14 % | 41 / 47 % |
| 4b ($41) | 4,317 | 36.5 / 102.6 / 116.8 | 76.5 / 118.0 / 128.3 | +15 % | 45 / 49 % |
| 5a ($50) | 10,230 | 73.9 / 121.8 / 141.8 | 92.4 / 136.2 / 153.9 | +12 % | 51 / 58 % |
| 5b ($51) | 8,565 | 73.2 / 119.9 / 138.4 | 83.5 / 126.9 / 140.9 | +6 % | 47 / 53 % |
| 5c ($52) | 9,146 | 73.4 / 129.6 / 141.7 | 81.7 / 149.9 / 166.9 | +16 % | 56 / 63 % |
| 6a ($60) | 12,808 | 80.4 / 125.7 / 140.3 | 95.4 / 142.0 / 163.0 | +13 % | 53 / 62 % |
| 6b ($61) | 11,132 | 77.1 / 126.4 / 160.8 | 80.5 / 141.5 / **167.2** | +12 % | 53 / 63 % |
| 7 ($70) | 16,816 | 34.5 / 42.6 / 77.1 | 43.4 / 53.5 / 68.1 | +26 % | 20 / 26 % |
| **stage 5** | 27,941 | 73.4 / 127.2 / 141.8 | 86.7 / 143.1 / 166.9 | +13 % | 54 / 63 % |
| **stage 6** | 23,940 | 79.3 / 126.1 / 160.8 | 90.6 / 141.7 / 167.2 | +12 % | 53 / 63 % |
| **stages 1-6** | 109,684 | 71.1 / 122.8 / 160.8 | 84.7 / 137.4 / 167.2 | +12 % | 51 / 63 % |

- **No overrun.** 0 of 127,160 duo1 gameplay ticks needed two vblanks and none cost more than
  200,000 cycles. The worst tick, 167.2k cycles at frame 122,475 (stage 6b), is 84 % of an arcade
  frame and 4 % above the 1P worst (160.8k, also 6b). The logic keeps its 60 Hz in 2P.
- **2P costs about 12-13 % at p99 and 19 % at p50** in stages 1-6. The helper approximation had
  the same stage-5 p99 (143.1k) but a lower p50 (83.0k).
- **On the A1200** (est.): the CPU takes at most 63 % of a 50 Hz frame, so no Amiga long tick at
  S = 1.075. The median tick share rises from 27 % (1P) to 32 %, which the sequential scheduler
  takes from the blitter. The renderer's planning cannot delay a tick: in the M2 build it is a
  second CPU context that the next tick suspends (m2.md 6).
- Busy per frame shows the same scripted loop at the start of stage 5a as full2 (111 frames at
  100 % busy, frames 72,912-73,022): a wait, not load (full2-coverage.md section 3).

---------------------------------------------------------------------------------------------------

## 5. Sprite pieces and objects per frame (MAME captures, offline grouping)

Gameplay snapshots (tick-end snapshots of design 2.3, as in spike W); duo1 = both in play;
1P = all of full2's gameplay snapshots, with no players filter. In stages 1-6 that is the same
as section 4's filter (players byte at 1). In stage 7 it also includes the frames after full2's
idle P2 joined in the final room: 27,205 snapshots against 18,996 with the players byte at 1.
With the players byte at 1, 1P stage 7 has 110 / 132 / 194 pieces and 50 / 68 / 135 world pieces
(p50 / p99 / max), so duo1's stage-7 world pieces are +38 % / +32 % at p50 / p99, not +30 % / +5 %.
Pieces = visible non-blank 16x16 sprite pieces; world = all but the HUD; objects = grid-rule
groups (design 4.1).

| Area | 1P pieces p50 / p99 / max | duo1 pieces | 1P world pieces | duo1 world pieces | world p50 / p99 vs 1P | HUD pieces p50 1P / duo1 | world objects p50 / p99 1P / duo1 |
|---|---|---|---|---|---|---|---|
| 1 ($10) | 127 / 174 / 188 | 166 / 230 / 251 | 76 / 121 / 140 | 97 / 156 / 172 | +28 / +29 % | 48 / 67 | 5 / 10, 7 / 12 |
| 2a ($20) | 117 / 207 / 238 | 167 / 221 / 269 | 71 / 154 / 170 | 103 / 153 / 190 | +45 / -1 % | 44 / 63 | 5 / 10, 7 / 12 |
| 2c ($22) | 127 / 207 / 270 | 169 / 225 / 303 | 77 / 161 / 222 | 104 / 155 / 236 | +35 / -4 % | 58 / 63 | 5 / 10, 7 / 10 |
| 3b ($31) | 129 / 208 / 228 | 166 / 234 / 269 | 81 / 158 / 184 | 98 / 170 / 198 | +21 / +8 % | 48 / 67 | 5 / 15, 6 / 16 |
| 4a ($40) | 129 / 177 / 204 | 171 / 218 / 242 | 82 / 128 / 139 | 107 / 151 / 162 | +30 / +18 % | 48 / 67 | 6 / 9, 7 / 11 |
| 4b ($41) | 114 / 173 / 194 | 172 / 216 / 231 | 55 / 128 / 143 | 105 / 152 / 168 | +91 / +19 % | 59 / 78 | 2 / 9, 6 / 10 |
| 5a ($50) | 135 / 212 / 242 | 181 / 240 / 280 | 88 / 166 / 198 | 116 / 176 / 217 | +32 / +6 % | 44 / 63 | 6 / 16, 7 / 19 |
| 5b ($51) | 133 / 211 / 231 | 165 / 248 / 289 | 87 / 166 / 180 | 100 / 177 / 200 | +15 / +7 % | 48 / 63 | 7 / 13, 7 / 14 |
| 5c ($52) | 147 / 217 / 230 | 167 / 252 / 273 | 99 / 172 / 186 | 98 / 187 / 205 | -1 / +9 % | 48 / 67 | 5 / 15, 6 / 17 |
| 6a ($60) | 143 / 207 / 252 | 186 / 240 / 259 | 96 / 162 / 190 | 120 / 174 / 194 | +25 / +7 % | 48 / 67 | 7 / 13, 8 / 13 |
| 6b ($61) | 143 / 216 / 277 | 168 / 240 / 283 | 92 / 167 / 233 | 95 / 176 / 214 | +3 / +5 % | 48 / 67 | 6 / 12, 7 / 13 |
| 7 ($70) | 114 / 164 / 194 | 146 / 168 / 181 | 53 / 86 / 135 | 69 / 90 / 103 | +30 / +5 % | 59 / 78 | 2 / 4, 3 / 5 |

- **The second player raises the typical load more than the peak.** World pieces p50 rise by up
  to 45 % (91 % in 4b, where the 1P median is low), the p99 by -4 to +29 %, and +5 to +9 % in
  stages 5b-6b. The helper approximation had +13-18 % at p99 in stage 5, against +6-9 % here.
- **HUD:** the P2 status block adds 15-19 pieces in most areas: 63-78 pieces, grouped into 12
  masked strips (p50; at most 18), against 8 (at most 14) in 1P.
- **Maximum:** 306 visible pieces in one action frame (stage 5c, `full2_video.py report`; 1P 277).
  That is 30 % of `MAP_PIECE_MAX` (1,024 pieces per list). The count differs from the table's:
  the report counts every drawn piece of every action frame, the table only tick-end gameplay
  snapshots with both players in play (its maximum is 303, in 2c; 5c has 273 there).
- **Palette** (`full2_video.py report`, action frames): up to 218 colour-RAM entries, 143 colours
  and 22 palettes in one frame (stage 6a; 1P 211 / 140 / 21). 8 planes (256 entries) still give
  exact colours; M3's bank merging must handle 22 palettes (more than 16 in 7.5 % of 2P action
  frames).

---------------------------------------------------------------------------------------------------

## 6. Render demand, caches and CPU per render (offline model, est.)

### 6.1 Blitter demand (step-1 costs; the blitter side still holds)

Fixed rate 16.7 Hz (one render every 3 frames), 2 buffers, model cache sizes, gameplay renders
(helper and duo1: both in play). Demand = blitter CCK per render, by part (means). The blitter
costs are the same in both cost sets, and T6 found the target's object, dirty-area and cache
counts equal to the model's (design 9.5), so these columns stand. The last column is the step-1
CPU estimate (front-end 15k + 1k per tile miss + 2k per cell miss); section 6.2 replaces it.

| Area | Run | demand p50 / p99 | world draw | world restore | HUD | compose | scroll renders | tile misses mean / p99 | step-1 CPU mean / p99 |
|---|---|---|---:|---:|---:|---:|---:|---|---|
| stage 1 | 1P | 84k / 152k | 52.3k | 14.9k | 9.6k | 4.4k | 13 % | 7.9 / 50 | 23.4k / 67k |
| | helper | 82k / 182k | 55.6k | 15.9k | 10.5k | 4.8k | 10 % | 10.5 / 59 | 25.9k / 76k |
| | duo1 | 116k / 199k | 69.3k | 19.6k | 16.1k | 6.7k | 19 % | 16.0 / 72 | 31.8k / 90k |
| stage 5 | 1P | 99k / 188k | 62.7k | 17.0k | 9.0k | 4.9k | 7 % | 8.9 / 54 | 24.1k / 70k |
| | helper | 110k / 214k | 71.8k | 19.6k | 11.9k | 6.5k | 7 % | 14.1 / 64 | 29.3k / 81k |
| | duo1 | 127k / 218k | 77.5k | 21.1k | 15.4k | 7.5k | 11 % | 17.0 / 71 | 32.3k / 86k |
| stage 6 | 1P | 102k / 184k | 65.9k | 17.1k | 9.3k | 4.7k | 9 % | 8.0 / 56 | 23.5k / 72k |
| | duo1 | 126k / 217k | 79.4k | 20.9k | 13.9k | 7.3k | 13 % | 15.6 / 67 | 31.3k / 85k |
| stages 1-6 without $21/$30 | 1P | 93k / 179k | 59.4k | 16.4k | 9.7k | 4.5k | 12 % | 7.9 / 53 | 23.3k / 69k |
| | helper | 111k / 207k | 70.1k | 19.5k | 11.3k | 6.1k | 9 % | 13.5 / 64 | 28.7k / 80k |
| | duo1 | 124k / 213k | 76.4k | 21.1k | 15.3k | 7.2k | 15 % | 16.4 / 69 | 31.8k / 85k |

(The playfield copies are 0.3-1.5k in every row. At 50 Hz, stages 1-6: demand p50 / p99 79k / 165k
in 1P and 107k / 194k in duo1.)

- **Demand per render +33 % at p50 and +19 % at p99** against 1P. World drawing (+29 %) is the
  largest part, as in 1P. The HUD costs +58 %: two status blocks change more often, and every
  scroll render redraws all 12 strips (48k CCK p50, 1P 34k).
- **Less reuse:** 15 % of renders scroll (1P 12 %, helper 9 %), and the dirty skip (world draw
  words unchanged since the buffer's previous render) halves: 5 % of the world draw words against
  10 % in 1P and the helper run (all gameplay, 16.7 Hz).
- **Tile cache:** 2P doubles the misses (16.4 against 7.9 per render). At the design's 1,024
  entries the 2P **median** render misses 15 tiles (1P: 0), so the 2P working set no longer fits.
  The model's cache-size sweep (all gameplay, 16.7 Hz) gives, for 2,048 entries, a 2P median of 0
  and a mean of 10.6 instead of 16.0 (1P: 4.5 instead of 7.9). Composed-object misses stay low
  (2.0 per render at 16.7 Hz; 1P 1.2).

### 6.2 CPU per render with the measured costs

The same renders (16.7 Hz, 2 buffers, model cache sizes), priced with T6's fitted CPU model. The
helper run's renders are re-priced from its step-1 records (the counts do not depend on the
costs: re-pricing duo1's step-1 records gives the measured-cost run's figure in every render).

| Area | pieces p50, 1P / duo1 | drawn objects | tile misses (mean) | CPU per render, mean | duo1 vs 1P | CPU p50 / p99, duo1 (1P) | CPU + blitter demand, mean |
|---|---|---|---|---|---:|---|---|
| 1 ($10) | 127 / 167 | 6.9 / 10.3 | 7.9 / 16.0 | 162k / 228k | +41 % | 213k / 506k (142k / 365k) | 245k / 341k |
| 2a ($20) | 116 / 167 | 7.0 / 10.7 | 7.5 / 16.6 | 158k / 230k | +45 % | 218k / 463k (141k / 362k) | 244k / 353k |
| 2c ($22) | 127 / 169 | 6.0 / 9.5 | 7.2 / 17.9 | 154k / 230k | +50 % | 218k / 490k (137k / 368k) | 233k / 347k |
| 3b ($31) | 129 / 166 | 7.2 / 9.5 | 7.9 / 16.6 | 165k / 225k | +36 % | 212k / 465k (143k / 391k) | 255k / 339k |
| 4a ($40) | 129 / 171 | 7.0 / 10.0 | 7.5 / 15.7 | 161k / 226k | +40 % | 214k / 474k (142k / 359k) | 250k / 347k |
| 4b ($41) | 114 / 172 | 10.5 / 15.9 | 6.0 / 15.6 | 171k / 256k | +49 % | 245k / 492k (154k / 351k) | 277k / 409k |
| 5a ($50) | 135 / 181 | 8.0 / 11.3 | 8.2 / 17.7 | 171k / 244k | +42 % | 234k / 509k (157k / 382k) | 266k / 374k |
| 5b ($51) | 133 / 165 | 8.3 / 11.2 | 9.3 / 16.6 | 178k / 235k | +32 % | 222k / 488k (162k / 392k) | 274k / 359k |
| 5c ($52) | 148 / 167 | 7.3 / 9.4 | 9.3 / 16.6 | 175k / 225k | +29 % | 209k / 495k (158k / 412k) | 273k / 340k |
| 6a ($60) | 143 / 186 | 8.7 / 11.2 | 7.1 / 16.5 | 175k / 241k | +38 % | 229k / 506k (156k / 388k) | 276k / 374k |
| 6b ($61) | 143 / 168 | 7.9 / 9.8 | 9.2 / 14.6 | 179k / 221k | +23 % | 203k / 480k (159k / 433k) | 276k / 335k |
| 7 ($70) | 114 / 146 | 4.7 / 8.6 | 7.3 / 13.8 | 142k / 198k | +39 % | 185k / 446k (122k / 345k) | 206k / 291k |
| **stage 5** | 138 / 172 | 7.8 / 10.8 | 8.9 / 17.0 | 175k / 236k | +35 % | 223k / 500k (159k / 397k) | 271k / 360k |
| **stage 6** | 143 / 176 | 8.4 / 10.6 | 8.0 / 15.6 | 177k / 232k | +31 % | 219k / 491k (157k / 408k) | 276k / 356k |
| **stages 1-6 without $21/$30** | 131 / 171 | 7.6 / 10.5 | 7.9 / 16.4 | **168k / 231k** | **+38 %** | 219k / 487k (150k / 386k) | 260k / 353k |
| helper, stages 1-6 (both in play) | 166 | 8.9 | 13.5 | 208k | +24 % | 194k / 456k | 317k |

(Drawn objects = world objects and HUD strips the render draws. One 50 Hz frame is 71k CCK, so
231k CCK is 3.3 frames of CPU before the blits of a render start.)

**The CPU per render split by term** (stages 1-6 without the elevators, mean CCK per render):

| Term (measured unit cost) | 1P | helper | duo1 | duo1 - 1P | share of the rise |
|---|---:|---:|---:|---:|---:|
| fixed (46.6k) | 46.6k | 46.6k | 46.6k | 0 | 0 % |
| pieces (298 each) | 39.9k | 49.8k | 50.8k | +10.9k | 17 % |
| drawn objects (5.3k each) | 40.0k | 46.8k | 55.4k | +15.4k | 24 % |
| other chain blocks (349 each) | 10.1k | 13.0k | 15.3k | +5.2k | 8 % |
| tile decodes (3.7k each) | 29.6k | 50.3k | 61.2k | +31.6k | 50 % |
| cell compositions (8.1k each) | 1.4k | 1.1k | 1.9k | +0.5k | 1 % |
| **total** | **167.6k** | **207.6k** | **231.3k** | **+63.7k** | |

- **2P adds 38 % of renderer CPU per render** (p50 +46 %, p99 +26 %), and 36 % to CPU plus
  blitter demand (the blitter demand alone +32 %). The 1P model's 168k is close to the 166k T6's
  first attempt measured on target in m1_stage1 gameplay (159k in the final integration, m2.md
  4.1) (a different window, at about 9 renders per second).
- **Half of the rise is tile decoding**: twice the misses (16.4 against 7.9 per render) at 3.7k
  each. It is the largest single term in 2P (26 % of the CPU; 1P 18 %). Drawn objects (+3 per
  render at 5.3k) give a quarter, the extra pieces (+40 at 298) a sixth.
- **The fixed part shrinks in share** (20 % of a 2P render, 28 % of a 1P one): the levers that
  scale with content (decode speed, a larger tile cache, a cheaper object writer, the parse)
  are worth more in 2P than a lever on the fixed cost.
- **The helper run sits between 1P and duo1** (208k): it has the pieces but fewer drawn objects
  and tile misses, because its P2 often fought while P1 stood still.

### 6.3 The payload's cache sizes

The default M2 build has 768 tile entries and a 357-unit composed ring (55.8 KB), because T3's
CPU data live inside the cache regions (spr-renderer.md 7). The design and section 6.2 use 1,024
entries and 88 KB. Same renders, measured costs:

| Area | tile misses per render, 1,024 / 768 entries: 1P; duo1 | renders with a ring overflow (357 units): 1P; duo1 | CPU + blitter demand per render, model / payload sizes: 1P; duo1 |
|---|---|---|---|
| 1 ($10) | 7.9 / 9.8; 16.0 / 18.1 | 3.2 %; 15.0 % | 245k / 255k (+4 %); 341k / 355k (+4 %) |
| 5a ($50) | 8.2 / 9.9; 17.7 / 20.7 | 6.6 %; 27.8 % | 266k / 276k (+4 %); 374k / 391k (+5 %) |
| 5c ($52) | 9.3 / 11.7; 16.6 / 19.6 | 12.5 %; 27.2 % | 273k / 286k (+5 %); 340k / 357k (+5 %) |
| 6a ($60) | 7.1 / 8.4; 16.5 / 18.9 | 7.0 %; 28.3 % | 276k / 285k (+3 %); 374k / 389k (+4 %) |
| 7 ($70) | 7.3 / 9.2; 13.8 / 16.1 | 3.0 %; 8.5 % | 206k / 215k (+4 %); 291k / 302k (+4 %) |
| **stages 1-6 without $21/$30** | 7.9 / 9.7; 16.4 / 18.9 | 5.7 %; **22.3 %** | 260k / 269k (+4 %); 353k / 368k (+4 %) |

At the rates the schedules actually reach (event-driven, frame model 2, stages 1-6, gameplay
renders; duo1 both in play), more changes between renders and the ring is pinned by the buffers'
objects:

| Schedule | renders with a ring overflow, payload sizes | overflows per render | with 88 KB |
|---|---:|---:|---:|
| 2P baseline (4.6 renders per second) | **30.9 %** | 0.48 | 0.6 % |
| 2P all levers (5.9; triple buffering pins a third buffer's objects) | **54.0 %** | 1.07 | 9.9 % (0.14 per render) |
| 1P baseline | 7.5 % | 0.10 | 0.0 % |
| 1P all levers | 18.3 % | 0.28 | 1.2 % |

(The baselines are the same under both frame models. Under frame model 1 the all-levers rows were
53.7 % / 1.06 and 18.0 % / 0.28. The model's ring is a 57,120-byte ring allocated byte by byte,
as in T5's `--caches payload`; the payload allocates whole 160-byte units, so these counts
approximate the payload's allocator, est.)

- **The smaller tile cache adds 2-3 misses per render** in both modes, and the CPU plus blitter
  work per render rises 4 % (2P and 1P alike, 16.7 Hz). In the schedules the display rate falls
  5-6 % in 2P and 4-5 % in 1P (section 7.2).
- **The composed ring is the 2P problem:** it overflows in a third of the 2P baseline renders and
  in more than half with all levers, against 0.6 % and 10 % with the design's 88 KB. On target an
  overflow costs a search of up to 4 x entries + 4 skips and draws the object piece by piece
  (spr-renderer.md 5.2 and 7), more than the model's price (a miss). T3 measured 13 % more front
  end in the helper run's busiest 2P stretch with the payload sizes. So the 5-6 % is a lower
  bound for 2P, and T3's request 2 (an 83 KB CPU-only region for its data, spr-renderer.md 10)
  restores the map's sizes.

---------------------------------------------------------------------------------------------------

## 7. Display rate (offline model, est.)

### 7.1 Per area, both players in play, measured costs

Event-driven schedule over the whole recording, recommended planner, model cache sizes, frame
model 2. Each cell: mean renders shown per second, with (p50 / p10) where given. 1P = full2
(its baseline is design 9.5's; design 9.5's all-levers column is frame model 1); helper = step
1's approximation re-run with the measured costs, both in play ("-" = fewer than 500 frames with
both in play). "duo1 all levers, fm1" is the previous revision's value (and T6's). The last
column is the same duo1 run with the step-1 costs (section 7.5).

| Area | 1P baseline | helper baseline | **duo1 baseline** | duo1 vs 1P | 1P all levers | helper all levers | **duo1 all levers** | duo1 vs 1P | duo1 all levers, fm1 | duo1 ceiling (1P) | duo1, step-1 costs (fm1): baseline / all levers |
|---|---|---:|---|---:|---:|---:|---|---:|---:|---|---|
| 1 ($10) | 8.6 (7.1 / 4.5) | 8.1 | **5.2** (4.5 / 2.8) | -39 % | 11.1 | 10.3 | **6.6** (5.6 / 3.6) | -40 % | 7.4 | 27.6 (36.2) | 13.3 / 20.4 |
| 2a ($20) | 9.2 (8.3 / 4.2) | 6.2 | **4.8** (4.5 / 2.9) | -48 % | 11.8 | 8.1 | **6.1** (5.6 / 3.9) | -48 % | 6.8 | 25.2 (35.5) | 11.8 / 18.3 |
| 2c ($22) | 9.7 (8.3 / 4.5) | 5.7 | **4.7** (4.2 / 2.9) | -52 % | 12.7 | 7.4 | **6.0** (5.6 / 3.9) | -53 % | 6.7 | 26.5 (36.7) | 12.2 / 19.0 |
| 3b ($31) | 8.4 (7.1 / 3.9) | 4.7 | **5.2** (4.5 / 2.8) | -39 % | 11.1 | 6.2 | **6.7** (5.6 / 3.6) | -39 % | 7.4 | 27.8 (34.5) | 12.9 / 20.4 |
| 4a ($40), as if C8 | 8.2 (7.1 / 4.5) | 7.0 | **4.8** (4.2 / 2.8) | -42 % | 10.6 | 8.9 | **6.2** (5.6 / 3.6) | -41 % | 7.0 | 25.6 (34.3) | 12.0 / 18.6 |
| 4b ($41), as if C8 | 7.7 (7.1 / 4.5) | 3.4 | **4.4** (4.2 / 2.8) | -43 % | 9.5 | 4.4 | **5.5** (5.0 / 3.6) | -43 % | 5.9 | 19.3 (30.5) | 10.1 / 14.6 |
| 5a ($50) | 8.3 (6.2 / 3.9) | 5.5 | **4.4** (3.3 / 2.4) | -47 % | 10.8 | 7.1 | **5.8** (4.5 / 3.3) | -47 % | 6.5 | 24.5 (33.0) | 11.1 / 17.7 |
| 5b ($51) | 7.6 (6.2 / 3.6) | 5.0 | **4.8** (3.9 / 2.5) | -38 % | 9.9 | 6.5 | **6.2** (5.0 / 3.3) | -38 % | 6.9 | 26.2 (32.8) | 12.0 / 19.0 |
| 5c ($52) | 8.2 (6.2 / 3.1) | 6.3 | **5.3** (5.0 / 2.5) | -35 % | 10.8 | 8.1 | **6.7** (6.2 / 3.3) | -38 % | 7.4 | 27.6 (32.3) | 13.5 / 20.3 |
| 6a ($60) | 7.0 (6.2 / 3.3) | - | **4.2** (3.6 / 2.3) | -40 % | 9.2 | - | **5.5** (4.5 / 3.1) | -40 % | 6.3 | 23.8 (30.7) | 10.6 / 17.2 |
| 6b ($61) | 7.3 (6.2 / 3.3) | - | **5.2** (4.5 / 2.3) | -29 % | 9.6 | - | **6.7** (5.6 / 3.1) | -30 % | 7.5 | 28.3 (32.4) | 13.1 / 20.7 |
| 7 ($70) | 12.0 (10 / 7.1) | - | **7.3** (6.2 / 4.5) | -39 % | 15.1 | - | **8.8** (8.3 / 5.0) | -42 % | 9.3 | 33.2 (42.3) | 18.4 / 25.8 |
| elevators $21 / $30 | 3.5 / 3.0 | - | **2.4 / 2.3** | -31 / -22 % | 4.3 / 3.8 | - | **3.2 / 2.9** | -25 / -23 % | 3.4 / 3.2 | 12.3 / 11.8 (12.8 / 11.4) | 8.1 / 9.4; 6.9 / 9.2 |
| **stage 5** | 8.1 (6.2 / 3.6) | 5.7 | **4.8** (3.9 / 2.5) | -41 % | 10.6 | 7.3 | **6.2** (5.0 / 3.3) | -42 % | 6.8 | 25.9 (32.7) | 12.0 / 18.9 |
| **stage 6** | 7.1 (6.2 / 3.3) | - | **4.7** (3.9 / 2.3) | -35 % | 9.4 | - | **6.1** (5.0 / 3.1) | -35 % | 6.8 | 25.9 (31.4) | 11.8 / 18.8 |
| **stages 1-6 without $21/$30** | 8.2 (7.1 / 3.9) | 6.1 | **4.8** (4.2 / 2.6) | **-41 %** | 10.7 | 7.9 | **6.2** (5.6 / 3.6) | **-42 %** | 6.9 | 26.0 (33.7) | 12.1 / 19.0 |
| all gameplay | 8.7 (7.1 / 3.9) | 6.1 | **5.1** (4.5 / 2.6) | -41 % | 11.2 | 7.9 | **6.5** (5.6 / 3.6) | -42 % | 7.2 | 26.8 (34.6) | 12.9 / 19.8 |

- **2P runs about 40 % slower than 1P** with the measured costs, at baseline and with all levers
  alike (-41 % and -42 %; step-1 costs: 34 % and 29 %). Every busy area is 29-52 % below 1P at
  baseline (30-53 % with all levers). The gap is largest in 2a and 2c (-48 to -53 %), where 1P is
  fastest, and smallest in 6b (-29 %).
- **The p50 rate is 3.3-5.0 renders per second in every busy 2P area** at baseline (1P 6.2-8.3),
  and the p10 rate is 2.3-2.9 (1P 3.1-4.5): one picture in 10-20 frames for a tenth of the time.
- **All levers** give 5.5 (4b, 6a) to 6.7 (3b, 5c, 6b) in the busy 2P areas and 8.8 in stage 7,
  with p10 3.1-3.9. Frame model 1 gave 0.4-0.8 more in each of these areas (0.2-0.3 in the
  elevators).
- **Against the helper approximation** (both with the measured costs): the helper run is 27 %
  faster than duo1 over stages 1-6, at baseline (6.1 against 4.8) and with all levers (7.9
  against 6.2), and 54 % faster at baseline in stage 1 (8.1 against 5.2), because it was really
  a 1-player game with a follower there. It is slower than duo1 in 3b and 4b, where the helper's
  P2 fought alone while P1 waited. With the step-1 costs the helper run was 21 % faster (14.6
  against 12.1).
- **The filter does not matter:** with "both players in the game" (players byte = 3) instead of
  "both in play", the means differ by at most 0.24 (stage 2a, where P1 sat out 2 % of the time)
  and by 0.02 over stages 1-6.
- **The elevators** stay at 2.3-3.2 renders per second in 2P (1P 3.0-4.3), baseline to all
  levers: they repaint the buffer on every vertical step (M7's vertical mode, design 3.6).

### 7.2 Configurations and levers, measured costs

Stages 1-6 without the elevators, mean (p50 / p10); duo1 both in play; frame model 2. The hooks
use the corrected factors (0.752 on the tick, 0.21 on the body). The last column gives the
frame-model-1 values (the previous revision's, and design 9.5's method) where they differ; "-"
means identical under both.

| Configuration | duo1 | vs duo1 baseline | 1P full2 | vs 1P baseline | duo1 vs 1P | fm1: duo1 / 1P (vs baseline) |
|---|---|---:|---|---:|---:|---|
| **baseline** | **4.8 (4.2 / 2.6)** |  | 8.2 (7.1 / 3.9) |  | -41 % | - |
| overlap | 5.1 (4.5 / 2.8) | +6 % | 8.6 (7.1 / 4.2) | +5 % | -41 % | 5.9 / 9.4 (+22 % / +15 %) |
| hooks | 5.6 (5.0 / 3.1) | +16 % | 9.2 (8.3 / 4.5) | +12 % | -39 % | - |
| triple buffering | 5.0 (4.2 / 2.6) | +5 % | 9.1 (7.1 / 3.9) | +11 % | -45 % | - |
| **all levers** | **6.2 (5.6 / 3.6)** | +29 % | 10.7 (8.3 / 5.0) | +30 % | -42 % | 6.9 / 11.6 (+44 % / +41 %) |
| ceiling (the blitter never waits) | 26.0 (25 / 16.7) | x5.4 | 33.7 (25 / 16.7) | x4.1 | -23 % | - |
| baseline, payload caches (768 / 357) | 4.6 (3.9 / 2.5) | -5 % | 7.8 (6.2 / 3.6) | -4 % | -42 % | - |
| all levers, payload caches | 5.9 (5.0 / 3.3) | -6 % (vs all levers) | 10.2 (8.3 / 4.5) | -5 % (vs all levers) | -42 % | 6.5 / 11.1 (-6 % / -4 %) |
| baseline, 2,048 tile entries | 5.3 (4.5 / 2.8) | +11 % | 8.8 (7.1 / 4.2) | +7 % | -39 % | - |
| all levers, 2,048 tile entries | 6.9 (6.2 / 3.9) | +11 % (vs all levers) | 11.4 (10 / 5.6) | +7 % (vs all levers) | -39 % | 7.7 / 12.3 (+11 % / +6 %) |
| fast RAM c (work RAM, stack, sprite buffer): baseline | 6.6 (5.6 / 3.9) | +36 % | 10.6 (10 / 5.6) | +30 % | -38 % | - |
| fast RAM c: overlap | 7.0 (6.2 / 4.2) | +45 % | 11.1 (10 / 5.6) | +35 % | -37 % | 7.8 / 11.8 (+61 % / +44 %) |
| fast RAM c: overlap + hooks | 7.5 (7.1 / 4.5) | +57 % | 11.7 (10 / 6.2) | +43 % | -36 % | 8.1 / 12.2 (+67 % / +49 %) |
| fast RAM c: all levers | 8.3 (7.1 / 4.5) | +73 % | 13.8 (12.5 / 7.1) | +68 % | -40 % | 9.1 / 14.7 (+89 % / +79 %) |
| fast RAM, all game code and data, no time slicing, 2 buffers | 11.2 (10 / 7.1) | x2.3 | 16.5 (12.5 / 10) | x2.0 | -32 % | 11.6 / 16.8 (x2.4 / x2.0) |
| same, 3 buffers | **13.0 (12.5 / 7.1)** | x2.7 | 19.8 (16.7 / 10) | x2.4 | -34 % | 13.9 / 20.7 (x2.9 / x2.5) |

- **The front end is the 2P bottleneck, as in 1P.** The ceiling is 5.4 times the 2P baseline
  (1P 4.1 times). With the CPU out of the blitter's path, 2P is 23 % below 1P; with it, 41 %.
- **The hooks are the best single lever** (+16 % in 2P, +12 % in 1P): they shorten the tick and
  the vblank body, which both the planning and the blitter wait for. **Overlap gives only +6 %**
  (1P +5 %): it lets the blitter run beside the tick only while a chain is waiting, and a
  CPU-bound renderer is often still planning at the VERTB. **Triple buffering gives +5 %** (1P
  +11 %), because a render that waits for the CPU gains little from a third buffer. All three
  together: **+29 %** (1P +30 %), so the levers no longer favour 2P.
- **Frame model 1 overstated overlap** (+22 % in 2P, +15 % in 1P) and with it all levers (+44 %
  and +41 %). Its 1P overlap gain is 2.5 times what the target measured: on m1_stage1 the
  emulated target gains 6.0 % (design 9.5), frame model 2 gives +4.0 % and frame model 1 +12.5 %.
  So frame model 2 is the closer one, and slightly pessimistic for overlap there. Overlap is the
  only lever measured on target so far.
- **The tile cache is a real lever in 2P now:** 2,048 entries give +11 % at baseline and with all
  levers (1P +7 %; with the step-1 decode cost of 1k it was +3.9 %), because a tile miss now costs
  3.7k CCK of CPU. In 2P that is more than overlap or triple buffering. It needs 160 KB more chip
  RAM than the design's 1,024 entries (200 KB more than the payload's 768), which only a fast-RAM
  profile frees (risk R4).
- **The payload's smaller caches cost 4-6 %** in both modes (section 6.3). The rates of design
  9.5 and of 7.1 use the model's sizes, so for the default build they are that much optimistic.
- **Fast RAM** (design section 15; the model's profiles are the emulated 68020 A1200 with
  32-bit fast RAM; the renderer's CPU is scaled like the tick, est.): profile c gives 2P 6.6 at
  baseline and 8.3 with all levers (1P 10.6 / 13.8); 7.9 with all levers and the payload caches.
  All game code and data in fast RAM, without time slicing and with triple buffering, gives
  **13.0 renders per second in stages 1-6 (13.5 over all gameplay), against 19.8 (20.7) in 1P**;
  with 2 buffers 11.2 (11.6; 1P 16.5 / 17.2). The 2P gain is larger than the 1P gain (x2.7
  against x2.4), because 2P is more CPU-bound. Frame model 1 gave 13.9 / 14.4 (1P 20.7 / 21.5).
  The author's 68060 board would be faster still; no model covers it.

### 7.3 Latency and fallback renders, measured costs

Stages 1-6 without the elevators, frames, frame model 2. **Snapshot to screen**: from the
tick-end snapshot to the frame that first shows it (m2.md's "snapshot to screen"). **Picture
age**: the same count in every frame, so it also covers how long a picture stays.

| Configuration | duo1 snapshot to screen p50 / p99 | 1P | duo1 picture age p50 / p99 | 1P |
|---|---|---|---|---|
| baseline | 10 / 25 | 5 / 16 | 17 / 45 | 10 / 30 |
| overlap | 9 / 23 | 5 / 15 | 16 / 41 | 9 / 28 |
| hooks | 9 / 20 | 5 / 14 | 14 / 34 | 9 / 24 |
| all levers | 9 / 19 | 5 / 13 | 14 / 32 | 8 / 23 |
| baseline, payload caches | 10 / 26 | 6 / 17 | 18 / 47 | 10 / 32 |
| all levers, payload caches | 9 / 20 | 5 / 14 | 15 / 34 | 9 / 24 |
| fast RAM c, all levers | 7 / 14 | 4 / 10 | 10 / 24 | 7 / 17 |
| fast RAM all, no slicing, 3 buffers | 5 / 9 | 3 / 7 | 7 / 15 | 5 / 11 |
| all levers, fm1 (previous revision) | 8 / 16 | 5 / 12 | 12 / 27 | 8 / 20 |

- The 1P model's 5 frames at baseline equal the 5 frames measured on target in both stage-1
  scenarios (design 9.5). The two counts are defined in slightly different ways (the model: the
  frame that first shows the snapshot minus the snapshot's capture frame; the target:
  `RL_FSHOWN - RL_FSNAP`), and nobody has shown them to be the same, so the match is est.
- **2P doubles it to 10 frames (200 ms) at p50, 25 at p99**; all levers give 9 / 19 (1P 5 / 13).
  This is not a correctness issue (the M2 checks test which snapshot is shown, design 11), but it
  is felt in play.
- **VERTB fallback renders** (renders started from the vblank snapshot because no tick end came):
  7.8 % of the 2P baseline's renders over the whole recording (1P 4.6 %), 6.0 % with all levers
  (1P 3.5 %; frame model 1: 5.6 % and 3.3 %).

### 7.4 Closed form: the pessimistic corners, measured costs

`m2_budget.py table` on fixed-rate runs with the measured costs: the display rate at the p50
tick with p50 demand and at the p99 tick with p99 demand (Hz, p50 / p99). duo1: ticks with both
players in the game; 1P: full2.

The closed form has no frame model. T5's correction changed only the event-driven schedule, and
the current tool (`tools_s3`) gives this table byte for byte. Its overlap term lets the blitter
run beside the render's planning as well as beside the tick (both at the contended rates), which
the M2 scheduler does not do. So the all-levers corners are not corrected the way 7.2 is, and are
only a rough guide. The baseline corners do not depend on it.

| Area | duo1 tick p50 / p99 (k cycles) | duo1 baseline | duo1 all levers | 1P baseline | 1P all levers |
|---|---|---|---|---|---|
| 1 ($10) | 76.5 / 114.6 | 5.0 / 1.9 | 6.2 / 2.7 | 8.3 / 2.9 | 11.6 / 4.0 |
| 2a ($20) | 81.2 / 126.0 | 4.5 / 1.9 | 5.9 / 2.8 | 8.3 / 2.6 | 11.9 / 3.8 |
| 2c ($22) | 82.9 / 113.0 | 4.5 / 2.1 | 5.9 / 2.9 | 8.3 / 2.6 | 12.3 / 3.7 |
| 3b ($31) | 82.6 / 121.9 | 4.5 / 1.9 | 6.2 / 2.7 | 7.1 / 2.5 | 11.1 / 3.5 |
| 4a ($40), as if C8 | 85.9 / 109.0 | 4.5 / 2.1 | 5.9 / 2.9 | 7.1 / 3.1 | 10.9 / 4.1 |
| 4b ($41), as if C8 | 76.5 / 118.0 | 4.2 / 1.9 | 5.5 / 2.8 | 8.3 / 2.9 | 11.7 / 4.1 |
| 5a ($50) | 92.4 / 136.2 | 3.8 / 1.6 | 5.2 / 2.4 | 6.2 / 2.3 | 9.2 / 3.2 |
| 5b ($51) | 83.8 / 126.8 | 4.2 / 1.7 | 5.7 / 2.5 | 6.2 / 2.2 | 9.1 / 3.1 |
| 5c ($52) | 81.5 / 149.9 | 5.0 / 1.4 | 6.3 / 2.2 | 6.2 / 1.9 | 9.3 / 2.9 |
| 6a ($60) | 95.2 / 141.9 | 3.8 / 1.5 | 5.3 / 2.3 | 6.2 / 2.2 | 9.1 / 3.2 |
| 6b ($61) | 80.5 / 141.5 | 5.0 / 1.5 | 6.4 / 2.3 | 6.2 / 2.0 | 8.9 / 3.0 |
| 7 ($70) | 43.4 / 53.5 | 6.2 / 3.6 | 10.3 / 4.3 | 12.5 / 4.5 | 16.6 / 5.6 |

- In stages 1-6 the 2P corners are **3.8-5.0 Hz at p50 and 1.4-2.1 Hz at p99 at baseline**, and
  5.2-6.4 / 2.2-2.9 Hz with all levers (closed-form overlap, see above; 1P: 6.2-8.3 / 1.9-3.1
  and 8.9-12.3 / 2.9-4.1). With the step-1 costs the 2P p99 corners were 3.1-4.5 Hz (section
  7.5).
- The p99 corner pairs a p99 tick with a p99 render, which rarely meet: the event-driven p10
  rates of 7.1 (2.3-2.9 Hz in 2P) are the better guide to how slow it gets.
- For duo1, all ticks and the ticks with both players in the game give the same corners in every
  area of the table (the table shows the latter). Only the elevators $21 and $30, which the table
  leaves out, differ.

### 7.5 Step-1 costs (task D's first run)

The same schedules with the step-1 CPU costs, the step-1 tools and frame model 1. They compare
directly with design 9.3 (1P) and step 1's helper approximation (design 9.4, step-1 row), which
use the same model.

| Area | 1P baseline | helper baseline | duo1 baseline | duo1 vs 1P | 1P all levers | helper all levers | duo1 all levers | duo1 ceiling (1P) |
|---|---|---:|---|---:|---:|---:|---|---|
| 1 ($10) | 19.5 (16.7 / 12.5) | 18.7 | 13.3 (12.5 / 7.1) | -32 % | 28.5 | 27.6 | 20.4 (16.7 / 12.5) | 27.4 (36.1) |
| 2a ($20) | 20.1 (16.7 / 10) | 14.3 | 11.8 (10 / 7.1) | -41 % | 28.7 | 21.7 | 18.3 (16.7 / 12.5) | 25.0 (35.3) |
| 2c ($22) | 21.7 (16.7 / 10) | 14.0 | 12.2 (10 / 8.3) | -44 % | 29.9 | 22.0 | 19.0 (16.7 / 12.5) | 26.3 (36.6) |
| 3b ($31) | 18.7 (16.7 / 10) | 11.2 | 12.9 (12.5 / 7.1) | -31 % | 27.5 | 18.1 | 20.4 (16.7 / 12.5) | 27.6 (34.4) |
| 4a ($40), as if C8 | 18.5 (16.7 / 10) | 16.4 | 12.0 (10 / 7.1) | -35 % | 26.9 | 24.2 | 18.6 (16.7 / 12.5) | 25.5 (34.1) |
| 4b ($41), as if C8 | 17.3 (16.7 / 10) | 7.4 | 10.1 (8.3 / 6.2) | -42 % | 24.2 | 12.1 | 14.6 (12.5 / 10) | 19.1 (30.2) |
| 5a ($50) | 18.3 (16.7 / 8.3) | 13.3 | 11.1 (8.3 / 6.2) | -39 % | 26.4 | 20.8 | 17.7 (16.7 / 10) | 24.3 (32.8) |
| 5b ($51) | 17.7 (16.7 / 8.3) | 12.4 | 12.0 (10 / 6.2) | -32 % | 25.8 | 19.7 | 19.0 (16.7 / 10) | 26.0 (32.6) |
| 5c ($52) | 18.4 (12.5 / 7.1) | 15.5 | 13.5 (12.5 / 6.2) | -27 % | 26.1 | 23.3 | 20.3 (16.7 / 10) | 27.4 (32.2) |
| 6a ($60) | 15.6 (12.5 / 8.3) | - | 10.6 (8.3 / 5.6) | -32 % | 23.8 | - | 17.2 (16.7 / 10) | 23.6 (30.5) |
| 6b ($61) | 17.2 (12.5 / 8.3) | - | 13.1 (12.5 / 6.2) | -24 % | 25.4 | - | 20.7 (16.7 / 10) | 28.1 (32.2) |
| 7 ($70) | 26.9 (25 / 16.7) | - | 18.4 (16.7 / 12.5) | -32 % | 35.7 | - | 25.8 (25 / 16.7) | 33.1 (42.1) |
| **stages 1-6 without $21/$30** | 18.4 (16.7 / 10) | 14.6 | **12.1** (10 / 6.2) | **-34 %** | 26.7 | 22.2 | **19.0** (16.7 / 10) | 25.8 (33.5) |
| all gameplay | 19.6 (16.7 / 10) | 14.6 | 12.9 (12.5 / 7.1) | -34 % | 27.8 | 22.2 | 19.8 (16.7 / 10) | 26.7 (34.5) |

With the step-1 costs (stages 1-6, against the baseline; 1P in brackets): overlap +15 % (+8 %);
hooks +17 % with step 1's factors 0.66 / 0.3 and +14 % with the corrected 0.752 / 0.21 (+11 / +10
%); triple buffering +16 % (+18 %); all levers +56 % (+45 %); a 2,048-entry tile cache +3.9 %
(+2.2 %). Picture age p50 / p99 6 / 16 frames at baseline (1P 4 / 12; task D's first report
called this the latency, but it is the age of the shown picture in every frame, as in 7.3, not the
snapshot-to-screen time). VERTB fallback renders
7.7 % (1P 4.8 %). Closed-form p99 corners: 3.1-4.5 Hz baseline and 6.2-8.4 Hz with all levers
in stages 1-6 (1P 4.2-6.2 and 8.3-11.9); the helper approximation gave 3.3-3.6 and 6.9-7.3 in
stage 5.

**Frame model 2 with the step-1 costs** (`tools_s3`, step-1 costs and step 1's hooks factors;
the frame-model-1 control reproduces the table above exactly): the levers change little, because
the step-1 renderer is far less CPU-bound. duo1: overlap +13 % (frame model 1 +15 %), all levers
18.4 (+52 %; frame model 1 19.0, +56 %). 1P: overlap +7.6 % (+7.8 %), all levers 26.2 (+42 %;
26.7, +45 %). Design 9.3's and 9.4's step-1 figures therefore stand.

**What the measured costs changed:** the 2P rates fall to 40 % of the step-1 figures (4.8
against 12.1; 1P: 45 %, 8.2 against 18.4). The gap to 1P grows from 34 % to 41 %, because the
costs that 2P raises most (pieces, drawn objects, tile decodes) are now large CPU costs on the
critical path. Triple buffering loses most of its value, and so does overlap (2P, frame model 2:
+13 % with the step-1 costs, +6 % with the measured ones); the tile cache gains (+3.9 % to
+11 %).

---------------------------------------------------------------------------------------------------

## 8. What changes for the design

**Risk R7 (2-player load in stages 5-6).**
- **Closed as a data gap.** The load is measured over the whole game, with both players in play
  in every area (MAME), and the offline model stays pixel-exact on it.
- **Confirmed as a rate risk.** With the measured costs the M2 baseline shows 4.8 renders per
  second in stages 1-6 with both players in play (p50 4.2, p10 2.6), 41 % below 1P, and 4.2-4.4
  in the worst areas (6a, 4b, 5a; p50 3.3-4.2). All levers give 6.2 (p50 5.6) under frame model
  2. The default build's smaller caches take about 5 % more. These are estimates: the model is
  about 10 % optimistic against the target in 1P at baseline (design 9.5), the CPU costs were
  fitted on 1P stage 1 only, no lever but overlap has been measured on target, and P2 is a bot.
- **No CPU risk for the logic:** no overrun in 2P (worst tick 84 % of an arcade frame), at most
  63 % of a 50 Hz frame on the A1200 (est.), and the planning cannot delay a tick (m2.md 6).
- **The 2P risk is R1's front end, larger:** the renderer's CPU per render grows 38 % in 2P
  (231k against 168k CCK at 16.7 Hz, section 6.2), half of it tile decoding, and the ceiling is
  5.4 times the baseline. The smaller default caches cost 2P at least 5 %.

**Section 9.4:** its baseline line (4.8 against 8.2) and area range (4.2 in 6a to 5.3 in 5c,
7.3 in stage 7) are reproduced exactly. Its all-levers values (6.9 against 11.6) are frame model
1 values; under T5's frame model 2 they are **6.2 (5.6 / 3.6) against 10.7 (8.3 / 5.0)**. It
could change or add:
- the all-levers values above, with a note on the frame model;
- the 2P lever values with the measured costs and frame model 2 (7.2): hooks +16 %, overlap
  +6 %, triple buffering +5 %, all levers +29 % (1P +12 / +5 / +11 / +30 %); the 2,048-entry tile
  cache +11 % (1P +7 %). 9.4's lever bullet still gives the step-1 values (+15 / +17 % and
  +3.9 %); those stand for the step-1 costs (7.5);
- the per-area table of 7.1 (or a reference to it), and that every busy area is 29-52 % below 1P;
- that the helper approximation, re-run with the measured costs, is 27 % above duo1 (at baseline
  and with all levers);
- the 2P latency (7.3): snapshot to screen p50 10 frames at baseline (1P 5), 9 with all levers;
- 9.4 cites "duo1-coverage.md 7.3" for the closed-form tick filter; that is section 7.4 here.

**Section 9.5** (T6's and T5's): its overlap, all-levers and fast-RAM columns are frame model 1
values, as the 1P column of 7.2 shows: under frame model 2, 1P overlap is 8.6 (+5 %) instead of
9.4 (+15 %), and all levers 10.7 (+30 %) instead of 11.6 (+41 %), in stages 1-6; over all
gameplay overlap 9.05 (+4 %) instead of 9.8 (+13 %), all levers 11.2 (+29 %) instead of 12.1
(+39 %), fast RAM all 17.2 / 20.7 instead of 17.4 / 21.5. On m1_stage1 frame model 2 gives 10.4
with overlap (+4.0 %; the target +6.0 %), where 9.5 quotes the frame-model-1 11.2. Baseline,
hooks, triple and ceiling do not change.

**Section 9.5 and section 0, caches:** the recalibrated rates use the model's cache sizes (1,024
tile entries, 88 KB). With the payload's 768 entries and 357-unit ring they are 4 % lower in 1P
(all gameplay 8.3 instead of 8.7) and 5 % lower in 2P (4.6 instead of 4.8 in stages 1-6). A note,
or a row "default build caches", would make the table match the build.

**Section 15 (fast RAM):** the 2P rate is now computed, with frame model 2: all game code and
data in fast RAM, no time slicing, triple buffering, **13.5 renders per second over all 2P
gameplay** (13.0 in stages 1-6; 1P 20.7 / 19.8); with 2 buffers 11.6 (11.2; 1P 17.2 / 16.5);
profile c with all levers 8.3 (1P 13.8). Fast RAM gains more in 2P (x2.7 against x2.4), because
2P is more CPU-bound. Frame model 1 gave 14.4 / 13.9 (1P 21.5 / 20.7) and 9.1 (14.7).

**Levers and later milestones** (no change to M2's baseline or its acceptance, which test
correctness, not rate):
- the front-end levers of design 9.5 matter most for 2P. Those that scale with what 2P adds are
  worth most: the cost per piece (parse; the upload hook), per drawn object, and per tile miss
  (decode speed or a larger tile cache);
- ranking in 2P under frame model 2: hooks +16 %, a 2,048-entry tile cache +11 %, overlap +6 %,
  triple buffering +5 %. The tile cache needs chip RAM that only a fast-RAM profile frees (the 2P
  working set exceeds 1,024 entries: median 15 misses per render at 16.7 Hz);
- overlap and triple buffering are worth little while the renderer is CPU-bound;
- on-target 2P measurement: T3's and T6's on-target figures are 1P only; a 2P replay scenario
  (for example from duo1's stage 5c or 6a) would check the fitted costs where pieces and misses
  are higher, and an on-target levers run would check frame model 2 beyond overlap (open items);
- M3: up to 22 palettes and 218 colour-RAM entries in one 2P frame (1P 21 / 211).

---------------------------------------------------------------------------------------------------

## 9. Open items

- **P2 is the helper bot.** A human P2 may scroll and fight differently; the rates could move
  either way. A recording with two people would settle it.
- **The measured costs come from 1P stage 1** (T6's first fit over 2,363 renders, R² 0.83; the final fit
  is over 2,410 renders of both stage-1 scenarios, R² 0.895). 2P renders
  have more pieces, drawn objects and misses than the fit saw; whether the linear model holds
  there is not measured. No 2P scenario has run on the Amiga (emulated or real): the replay
  scenarios in `tools/scenarios/` are all 1P. A duo1 scenario, converted from the recording's P1
  and P2 inputs as m2_stage1_long was from full2.inp, would measure it on the emulated A1200. Its
  first 2P stretch is short to reach: P2 joins at vbl 4,314 and stage 1 lasts to about vbl
  13,000; the model expects 5.2 renders per second there against 8.6 in 1P.
- **Ring overflows are counted, not priced:** the model treats a composed-ring overflow like a
  miss; on target an overflow costs more (the overflow search and piece-by-piece draws,
  spr-renderer.md 7). T3 measured the busiest 2P stretch of the helper run (1.3 overflows per
  render) at 13 % more front end with the payload sizes than with the map's. In duo1 the payload
  ring overflows 0.48 times per render at baseline and 1.07 times with all levers (stages 1-6,
  event-driven schedule, frame model 2), so the real cost of the payload caches in 2P is above the
  model's 5-6 %; by how much is not measured.
- **Frame model 2 is checked on target for overlap only:** on m1_stage1 it gives +4.0 % where
  the emulated target gains 6.0 % (frame model 1: +12.5 %). The hooks, triple buffering, all
  levers and the fast-RAM free mode have no on-target measurement yet, so their values stay
  model estimates. The closed form of 7.4 has no frame model at all; its all-levers corners are
  a rough guide only.
- **Not modelled**, as in design 9.3: stage 4 parallax (4a and 4b run "as if C8"), the vertical
  modes, palette changes and M3 bank merging, the M5 sound mixer. The fast-RAM profiles scale the
  renderer's CPU like the tick (est.), and cover the emulated 68020, not the author's 68060.
- **recording-2p.md section 3** moves `build/full2` aside for a 2P run, and its timeline command
  omits `FULL2_WATCH` (so only the credits are logged, no lives). This task used copies of the
  scripts with another base directory instead, and the watch list of full2.

---------------------------------------------------------------------------------------------------

## 10. Files and re-run

Tracked: this report only. Data, copies of the tools and scratch scripts are in `build/m2/d/`
(gitignored):
- `tools/` (the copied full2 scripts and the frozen step-1 m2 tools), `tools_orig/` (the
  unmodified originals); `tools_s2/` (the first frozen step-2 m2 tools, frame model 1),
  `tools_s2_orig/` (their originals, with `SHA1SUMS`); `tools_s3/` (T5's current m2 tools, frame
  model 2), `tools_s3_orig/` (their originals, with `SHA1SUMS`);
- `scripts/` (first run: batch and table scripts), `duo1/` (captures, workload, step-1
  simulations and schedules), `check/` (pixel checks), the first run's tables `*.md` / `*.json`;
- `s2/` (resume): `verify/`, the measured-cost schedules and simulations, `rates_s2.sh`,
  `rates2.py`, `sched_cache.py`, `sim_cache.py`, `analyze_s2.py`, `tables_s2.py` and their
  outputs (`*_meas_rates.md`, `tables_s2.md`, `analyze_s2.md`);
- `s3/` (frame model 2): `run_s3.sh` (every schedule that the frame model can change, with the
  unchanged ones as controls), `run_s3_step1.sh` (the step-1-cost schedules of 7.5),
  `sched_cache3.py` (cache sizes and ring overflows), `rates_s3.sh` (rates through
  `s2/rates2.py`, with the frame-model-1 schedules as `*_fm1` runs), `cmp_sched.py` (schedule
  comparison), `tables_s3.py` and `doc_tables.py` and their outputs (`*_rates.md`,
  `tables_s3.md`, `doc_tables.md`).

SHA-1 of the frozen originals: step 1 `m2_workload.py` 5265a872..., `m2_cachesim.py`
e013eb08..., `m2_budget.py` 3ac605b3...; step 2 `m2_workload.py` 5265a872... (unchanged),
`m2_cachesim.py` dd5b35e9..., `m2_budget.py` 6efa05e1...; current (frame model 2)
`m2_workload.py` 5265a872... (unchanged), `m2_cachesim.py` b2c056c6..., `m2_budget.py`
e6fd53ff....

```sh
PY=tools/.venv/bin/python
I=rec/inp/duo1.inp
D=build/m2/d/duo1
T=build/m2/d/tools
# replay check (about 5-40 minutes, depending on the load)
$PY tools/mame/play.py verify $I --out build/m2/d/s2/verify
# MAME captures (headless, about 3-6 minutes each, at most 4 at once)
FULL2_WATCH=1c01a4,1c1724,1c1726,1c01a8 FULL2_SNAP_EVERY=1200 $PY tools/mame/run.py --p2 --lua tools/mame/lua/full2_timeline.lua --frames 0 --seconds 4000 --playback $I --cfg-from rec/cfg --out $D/timeline -- -exit_after_playback
CPU_SNAP_EVERY=0      $PY tools/mame/run.py --p2 --lua tools/mame/lua/cpu_frames.lua    --frames 0 --seconds 4000 --playback $I --cfg-from rec/cfg --out $D/cpu -- -exit_after_playback
VIDEO_SNAP_EVERY=1800 $PY tools/mame/run.py --p2 --lua tools/mame/lua/video_capture.lua --frames 0 --seconds 4000 --playback $I --cfg-from rec/cfg --out $D/video -- -exit_after_playback
# full2-style analysis (copies with base directory build/m2/d/duo1)
$PY $T/full2_timeline.py --sheets
$PY tools/analysis/video_analyze.py $D/video
$PY $T/full2_video.py blit && $PY $T/full2_video.py report && $PY $T/full2_video.py scroll
# spike W's pipeline with the step-1 tools and costs: build/m2/d/scripts/run3.sh, then the tables
$PY build/m2/d/scripts/inplay.py $D/video/capture.vfr.gz $D/inplay.npz
$PY build/m2/d/scripts/coverage.py $D/workload.npz $D/inplay.npz build/m2/d/verify/p2stats.json
$PY build/m2/d/scripts/cpu.py --run "full2 1P" build/full2/cpu build/m2/d/full2_1p/inplay.npz 1p --run "duo1 both" $D/cpu $D/inplay.npz both
$PY build/m2/d/scripts/demand.py
$PY build/m2/d/scripts/rates.py $D/workload.npz $D/sched_recommended --inplay $D/inplay.npz
# the measured costs and the first step-2 tools (resume, frame model 1; about 15-30 minutes):
# schedules, cache sizes, fast-RAM profiles, fixed-rate runs and the closed form, then the tables
build/m2/d/s2/run_s2.sh
sh build/m2/d/s2/rates_s2.sh all
$PY build/m2/d/s2/tables_s2.py > build/m2/d/s2/tables_s2.md
$PY build/m2/d/s2/analyze_s2.py > build/m2/d/s2/analyze_s2.md
# frame model 2 (T5's current tools; about 10 minutes): schedules, then rates and tables
sh build/m2/d/s3/run_s3.sh all
sh build/m2/d/s3/run_s3_step1.sh
sh build/m2/d/s3/rates_s3.sh all
$PY build/m2/d/s3/tables_s3.py > build/m2/d/s3/tables_s3.md
$PY build/m2/d/s3/doc_tables.py > build/m2/d/s3/doc_tables.md
$PY build/m2/d/tools_s3/m2_budget.py table --sim build/m2/d/s2/duo1_sim_nb2 --sim build/m2/d/s2/duo1_sim_nb3 --cpu $D/cpu --label measured --json build/m2/d/s3/duo1_table.json
# planner pixel checks
build/m2/d/scripts/run_check.sh
```

`run_s2.sh` and `run_s3.sh` read T6's fitted costs from `build/m2/d/s2/costs_t6.json` (a copy
of `build/m2/t6/model/costs_t6.json`). `rates_s2.sh` and `rates_s3.sh` read the 1P
frame-model-1 schedules from `build/m2/t6/model/full2_t6*` (read only).
