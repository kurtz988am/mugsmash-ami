# Milestone 2 design: sprites and the FG layer on the A1200

Status (2026-11-21): **implemented (step 2) and integrated (T6)**; the integration report with
every acceptance result is [m2.md](m2.md). **Step 1 (the measure-first spikes) is done and
verified**; its report is [m2-step1.md](m2-step1.md). The author took decisions A-G of section
13.1 as recommended (2026-11-20). A consistency pass on 2026-11-21, before step 2 started,
corrected statements a review found unverified or inconsistent and assigned the open
measurements to owners (section 10). **Step 2 recalibrated section 9** with the costs measured on
target (9.5): the renderer's CPU work per render is about ten times the design's estimate, so
the display rates of this document are about half of what step 1 expected (section 0).
It builds on Milestone 1 ([m1.md](m1.md), [hal.md](hal.md), [bg-renderer.md](bg-renderer.md))
and the Phase 0 and full2 analyses ([feasibility.md](feasibility.md), [analysis/video-profile.md](analysis/video-profile.md),
[analysis/gfx-assets.md](analysis/gfx-assets.md),
[analysis/full2-coverage.md](analysis/full2-coverage.md)). The step-1 spikes on fast RAM and
real hardware have their own documents: [analysis/fastram.md](analysis/fastram.md) and
[hwtest.md](hwtest.md). This document holds no ROM content: only addresses, sizes, counts and
measurements.

**How to read the numbers.**
- **Measured** = counted in MAME 0.289 or measured on the emulated A1200: PUAE, cycle-exact,
  68EC020 at 14.19 MHz, 2 MB chip RAM, no fast RAM unless a line says so. **Nothing here ran
  on real hardware.**
- **Offline model** = step 1's replay of the recorded game (MAME captures) through a model of
  the renderer's planner and caches (section 9). Its counts are exact for the model; its
  display rates are estimates.
- **(est.)** = derived from measurements with a stated model.
- Where a step-1 verifier corrected a spike's figure, this document uses the corrected figure
  and says so.
- Time unit on the Amiga: the PAL colour clock, **CCK** (1/3,546,895 s, 4 CPU clocks). One
  50 Hz frame is 71,051 CCK.

**Terms used throughout.**
- **S**: the speed factor, arcade busy time / Amiga busy time of the same logic tick (m1.md 4.1).
- **Tick**: one pass of the game's main loop, normally one per 50 Hz frame.
- **Body**: the game's vblank routine ($000102), which the HAL runs once per Amiga frame.
- **BOB**: an object drawn into the bitmap with the blitter (blitter object).
- **Cookie-cut**: a masked blit, D = mask ? data : background. It uses channels A (mask),
  B (data), C (background) and D (destination).
- **Plane-word**: one 16-bit word of one bitplane. Blit cost is counted in plane-words.
- **FMODE 3**: the AGA 64-bit bitplane fetch mode.
- **Render**: drawing one snapshot of the game state into a back buffer.
- **Snapshot**: the game state a render draws.
- **Chain**: a copper program that runs a render's blits one after another.

---------------------------------------------------------------------------------------------------

## 0. Summary

**The measurement that drives the design.** Section 1 has the numbers.
- On the stock A1200, CPU and blitter share the chip bus very badly.
- While the blitter runs, the game code runs at **0.43x** its normal speed (S falls from 1.075
  to 0.46).
- The blitter loses about 21 % of its speed while the CPU runs.
- So the frame is **time-sliced**: the logic tick runs with the blitter stopped, and the
  blitter then works while the CPU sleeps (STOP).
- The renderer's CPU work and the game logic therefore come out of the same frame as the
  blitter work.
- Step 1 sharpened the cause: the blitter slows down only when the CPU **accesses the chip
  bus**. A CPU loop that runs from its instruction cache leaves the blitter at full speed
  (section 1.3). Code and data in fast RAM therefore remove the contention completely
  (section 15).

**Key decisions**, one line each, with the number that drives them:

| # | Decision | Driving number |
|---|---|---|
| 1 | One composited 8-plane playfield, PAL lores, 320x240 window, FMODE 3 | 8 planes are needed for exact colours (up to 211 colour-RAM entries, 140 colours, 21 palettes per frame); FMODE 3 doubles the 8-plane BOB rate over FMODE 0 |
| 2 | Window-sized bitmaps scrolled by **pointer shear** (section 3.2), not M1's full 512x512 mirror | 104 KB per bitmap instead of 434 KB at 8 planes. Step 1: pen-exact at all 64 fine positions, both directions, both ends of the slack (DDFSTRT $18, DDFSTOP $A0, measured) |
| 3 | Two display buffers plus one **clean background** bitmap (BG+FG, no objects) | 3 x 104 KB; restore from the clean background is the cheapest restore (AD copy: 2 CCK per word, measured) |
| 4 | BG and FG are composed into **8-plane composite cells** (16x16, 256 B) in a cell cache; one blit per cell | One AD blit per cell instead of 8 per-plane blits |
| 5 | HUD = playfield objects, grouped into **masked strips**, drawn once and redrawn on change or scroll. **No hardware sprites** | HUD lines need up to 5 windows of 64 px (2P), up to 9 colours per window and 3 palettes per line (measured); AGA attached sprites give 4 x 64 px from one 16-colour bank. Strips halve the HUD redraw on scroll renders: 34k instead of 60k CCK in 1P (offline model) |
| 6 | Sprites drawn as **composed objects** (metasprites) from a two-level cache (decoded tiles, then composed objects), **8 per-plane blits** per object | Cache memory 160 B per 16x16 (4 planes + 1 mask) against 512 B for one-blit 8-plane BOBs |
| 7 | Blits are run by a **copper chain**: copper blits with CDANG, each block resumable | Blitter idle 5.09 CCK per copper instruction + 4.37 per block, about 340-350 CCK per 8-plane object; no interrupt per blit. Pausing a blit through BLTEN is exact (measured, step 1) |
| 8 | **Time-slicing scheduler**: blitter off during the tick, on (CPU in STOP) afterwards. Optional overlap mode with a deadline | S 0.46 with overlap vs 1.06 without (measured); keeping the CPU off the chip bus gives +24-25 % blitter throughput (step 1; the prototype gave +12-26 %) |
| 9 | **Snapshot at the tick end**, from the game's record list and globals; fallback at VERTB | Shows sprites and BG scroll in the same interval as MAME, one frame earlier than a VERTB snapshot |
| 10 | Adaptive display rate: a finished render is shown at the next vblank, logic always 50 Hz | Render cost 1-4 frames typical (est., section 9) |
| 11 | One X scroll for FG and BG (no MAME FG lag) | MAME's FG lag is a register cross-wiring artefact (video-profile 4.1). Reproducing it would mean recomposing on every scroll step |
| 12 | **Minimal dirty planner** (section 4.5): restore only stale areas, redraw only objects that meet them or lie above a redrawn object | Pixel-exact in the offline model; 25 % less render demand than section 4.5's first rule with box restores, 13-14 % less than with exact union restores (offline model) |

**Display rate on the A1200, step 2** (9.5; m2.md). Measured = the integrated M2 build on the
emulated A1200, sequential mode (the M2 baseline). Est. = the offline model with the unit costs
measured on target in step 2 (frame model 2, the design's cache sizes). "Mean" = renders shown
per second; "p50 / p10" = the rate held at least 50 % / 90 % of the time (p5 for the measured
rows).

| Area | Measured: mean (p50 / p5) | Est., baseline: mean (p50 / p10) | Est., all levers | Step-1 estimate (baseline / all levers) |
|---|---|---|---|---|
| stage 1, m1_stage1 gameplay (vbl 760-4,360) | **9.4 (10 / 6.2)**; overlap mode 9.8 | 9.9 (10 / 7.1); 9.4 with the build's cache sizes | 12.8 | 21.9 / 30.9 |
| stage 1, m2_stage1_long play (vbl 549-11,100) | **8.1 (8.3 / 4.5)**; overlap mode 8.4 | - | - | - |
| stage 1, 2P (duo1_stage1, both players in play, vbl 4,400-12,900) | **5.1 (5.6 / 2.6)**; overlap mode 5.5 | 5.4 (4.5 / 2.9); 5.1 with the build's cache sizes | 6.9 | - |
| stage 1 ($10), full2 | - | 8.7 (8.3 / 5.0) | 11.3 (10 / 6.2) | 19.5 / 28.5 |
| stages 1-6 without the elevators, range of the area means | - | 7.0-9.9 (6.2-8.3 / 3.1-5.0) | 9.3-12.9 | 15.6-21.7 / 23.8-29.9 |
| elevators $21 / $30 | - | 3.5 / 3.0 | 4.1 / 3.7 | 8.6 / 6.9; 10.7 / 9.3 |
| stage 7 ($70) | - | 12.2 (10 / 7.1) | 15.5 | 26.9 / 35.7 |
| all gameplay, full2 | - | 8.8 (7.1 / 4.2) | 11.4 (10 / 5.6) | 19.6 / 27.6 |
| 2P (duo1), stages 1-6, both players in play | - | 5.0 (4.2 / 2.6) | 6.4 | 12.1 / 19.0 |
| start screen (m1_attract) | **24.6 (25 / 25)** | - | - | up to 50 |

- **Why it is half of step 1's estimate.** The renderer's CPU work per render, the front end,
  measures 159k CCK (mean) in m1_stage1 gameplay, 2.2 frames, against the 15k the design assumed
  (section 4.1); the sprite planner alone takes about 99k (9.5). In 2P it is 328k. The blitter
  side matches the model: the on-target object, dirty-area and cache counts equal the model's in
  nearly every render (9.5). The ceiling (a blitter that never waits for the CPU) stays at 34.6
  renders per second: the gap to it is now CPU.
- **The model now matches the target:** with the build's cache sizes it gives 9.44 renders per
  second for m1_stage1 (measured 9.36) and 5.14 for 2P stage 1 (measured 5.12), within 2 %.
- **So the lever that matters is the front-end CPU** (M7, 13.3 R1), more than the levers of
  13.1: overlap measured +4.6 % (m1_stage1, T7's re-run; T6: +4.2 %), +4.6 % (m2_stage1_long)
  and +6.6 % (2P) on target,
  all levers +29 % in the recalibrated model (step 1: +42 %).
- **Correctness is unaffected:** lockstep unchanged, every checked frame pen-exact and
  MAME-exact with the defined latency, 1P and 2P (section 11; m2.md).
- **With fast RAM** (section 15), recomputed with the same costs: all game code and data in fast
  RAM, no time slicing, triple buffering: 20.7 renders per second over all 1P gameplay and 13.6
  in 2P (est.; T5's 31.6 used the step-1 CPU costs).
- The **M2 baseline** is sequential scheduling, double buffering, and no new logic patches.
  **All levers** adds the overlap scheduler, the upload and metasprite hooks, and triple
  buffering.

**Measure first in M2** (section 10 has the status of all nine items):
- **Done in step 1** (emulated or offline): FMODE 3 shear picture; BLTEN pause and resume
  (remark of 2026-11-25: the product no longer pauses the blitter, perf4.md 11.9);
  per-blit chain overhead and the CPU cost of writing chains; cache miss rates; dirty-skip and
  isolated shares; HUD redraw cost.
- **Measured in step 2** (on target, emulated): the front-end CPU per render; tile decode + c2p
  (chunky-to-planar conversion) and cell composition; overlap mode; the display header with M3
  palette loads; the fast-RAM recompute; the 2P recording duo1 and its stage 1 on target.
  Section 10 has every item with its number.

S under blitter load is measured (section 1). Whether a real A1200 agrees is risk R6; the
hardware test disk of step 1 measures it ([hwtest.md](hwtest.md)). **The author's runs on real
machines** (m2.md 5): on a stock A1200 the test workload runs at 0.49x under ABCD blits
(emulated 0.44x), the blitter at 0.80x (0.79x); BLTEN pause and resume is exact on all four
machines (480 of 480 trials each), and the blitter-state line equals the emulator's. The
time-sliced design stands; overlap mode is worth slightly more on real hardware. (Remark of
2026-11-25: the product's time slicing through BLTEN nevertheless displaced blits on real
hardware and was replaced by "blitter DMA never off": [perf4.md](perf4.md) 11.9.)

**Work breakdown** (section 12):
- T1 playfield;
- T2 blit engine and scheduler;
- T3 sprites and caches;
- T4 verification tools;
- T5 build, stores and the offline model;
- then an integration step (T6);
- then, after the M2 baseline, a fast-RAM profile (section 15).

**Decisions for the author:** taken on 2026-11-20 as recommended (section 13.1).

---------------------------------------------------------------------------------------------------

## 1. Measurements made for this design (emulated A1200)

### 1.1 S and blitter throughput under load (prototype `build/m2-proto/`)

**Method.**
- The M1 stage-1 replay timing build, with M1's renderer replaced by a stand-in. The stand-in
  sets up the M2 display:
  - 8 planes, FMODE 3, 48-byte fetch per plane and line;
  - interleaved bitplanes;
  - a copper chain of blits restarted every frame.
- **Blits.** Two sizes:
  - big: 5 words x 32 lines x 8 planes (1,280 words);
  - small: 2 words x 16 lines x 8 planes.
- Each blit is started by the copper (COPCON CDANG) after a copper wait for blitter-finished.
  A 1-word "progress" blit after it counts the blits that finished.
- **Data.** Gameplay vbl 760-4,360, 3,601 ticks per run. Every run stayed in replay sync, with
  no crash.
- To keep the slowed builds in sync, the copy of `hal.s` needed IRQ_TIMEOUT raised from 100 to
  20,000 (section 12, T2).

**Results.**

| Configuration | S median / p95 | Worst frame (tick + handler) | Blitter words per frame, mean |
|---|---|---|---|
| 8-plane FMODE 3 display only, no blits | **1.075** / 1.148 | 33.1 % | - |
| ABCD blits all frame, BLTPRI off (blitter not "nasty") | **0.463** / 0.482 | 75.9 % | 10,163 |
| ACD blits all frame | 0.465 / 0.484 | 75.1 % | 13,919 |
| AD copies all frame | 0.468 / 0.488 | 74.9 % | 21,320 |
| ABCD all frame, CPU sleeps (STOP) in the frame wait | 0.462 / 0.482 | 75.8 % | **11,363** (+12 %); start screen 12,787 (+26 %) |
| ABCD only in the first 55 % of the frame (covers the tick) | 0.489 / 0.525 | 65.0 % | 6,400 |
| same, BLTPRI on | 0.942 / 0.975 | 64.6 % | 6,400 |
| ABCD only from line 180 to the vblank (after the tick) | **1.057** / 1.129 | 34.5 % | 3,840 |
| ABCD all frame, BLTPRI on | CPU starved: 8 ticks in about 5,000 frames | - | - |

For comparison, M1 measured S 1.16 without a display and 1.09-1.10 with the 4-plane BG
renderer.

**Findings.**
- **Overlap.** While the blitter runs with BLTPRI off, the 68EC020 runs game code at about
  0.43x its unloaded speed.
  - What matters is overlap with the tick, not the share of the frame.
  - Stage-1 tick busy time goes from 21 / 29 % of a frame (median / max) to 49 / 65 %.
  - The full game's worst tick, 160.8k arcade cycles, would need about 146 % of a frame
    (est.).
  - S = 0.46 is far below Phase 0's pessimistic corner of S = 0.84.
- **BLTPRI on** freezes the CPU while the blitter runs.
- **No overlap.** Blits that do not overlap the tick leave S at 1.05-1.06.
- **Cost per word.** ABCD : ACD : AD = 1 : 0.73 : 0.48, the Hardware Reference Manual's 4 / 3
  / 2 CCK per word.
  - With the CPU asleep, ABCD measures about 4.05 CCK per word **of free bus capacity** (the
    57,850 CCK the prototype counted per frame). Step 1 gives the wall-clock figures: 4.86 CCK
    per ABCD word over a whole frame, 5.19 inside the display window (section 1.3).
  - With the CPU running game code or spinning in the game's own frame wait, it measures about
    5.1 (blitter at 0.79x).
- **Copper chain.** 78 CCK per 17-instruction block, about 4.6 CCK per copper instruction.
  *Superseded by step 1:* the blitter idle per block is 5.09 CCK per copper instruction
  + 4.37 CCK, so a 13-instruction ABCD plane block leaves it idle 70 CCK, not 46-50
  (section 1.3).
- **Display alone.** The 8-plane FMODE 3 display costs S 1.16 -> 1.075.
- **Not checked by the prototype:** the picture of the FMODE 3 setup. Step 1 checked it
  (section 1.3): pen-exact.

**Consequences.**
1. **CPU and blitter work add up within a frame.** Running them together gives at best 1.22x
   the throughput of running them one after the other: 0.43 + 0.79.
2. **The logic tick must not overlap the blitter**, unless a deadline guarantees the tick
   still ends in its frame (section 2).
3. **Background CPU work is better run while the blitter runs**, e.g. tile decoding or the
   VRAM diff. Its unloaded time X stretches to 2.33 X, but costs the blitter only 0.49 X,
   against 1.0 X when run alone.
4. **The CPU must sleep (STOP)**, not spin, while it waits for the vblank. Step 1 refined this:
   what slows the blitter is the CPU's chip-bus accesses, not the CPU running. A loop that
   runs from the instruction cache with no bus access leaves the blitter at 1.000x (section
   1.3). STOP is the simple way to stay off the bus.
5. **The 60 Hz logic option (CIA tick) is dead on the stock A1200.** It would take 20 % more
   CPU time out of the same frame as the blitter.

### 1.2 HUD coverage (`build/m2-proto/hud_measure.py`)

**Sample.** HUD = sprite RAM entries 550-867. The samples are frames with at least 15 drawn
HUD pieces:
- every 97th frame of the 1P recording full1: 344 frames;
- every 151st frame of the 2P bot run bot2p_s2: 357 frames.

A "window" is a run of opaque HUD pixels on one line that fits into 64 px.

| | 1P (full1) | 2P (bot2p_s2) |
|---|---|---|
| HUD pieces p50 / max | 48 / 166 | 63 / 77 |
| Opaque HUD pixels p50 / max | 3.5k / 36.5k | 4.8k / 6.2k |
| Lines with HUD pixels | 8-207 and 220-247 (prompts and texts below the top band) | 8-198 and 220-246 |
| 64-px windows needed on the worst line | 3 in 89 % of frames, 4 in 10 % | 5 in 96 % of frames |
| Colours on one line, max | 12 | 16 |
| Colours in one window, max | 9 | 9 |
| Palettes on one line, max | 2 | 3 |

AGA hardware sprites on a line give either:
- 4 attached 64-px sprites with 15 colours, all from one 16-colour bank; or
- 8 plain 64-px sprites with 3 colours each.

**Neither covers the HUD with exact colours.** The 2P HUD needs 5 windows, and several
palettes share each line. **Decision: the HUD stays in the playfield** (section 3.5).

### 1.3 Step 1: the measure-first spikes (2026-11-20)

Five spikes measured what section 10 asked for, each checked by an independent verifier, and
re-checked after fixes where the verifier found a problem. The report, with methods and
verification status, is [m2-step1.md](m2-step1.md). All Amiga figures are emulated (PUAE);
nothing ran on real hardware. The figures the design uses:

**Display (spike D; `src/test/pftest.s`, `tools/amiga/pftest.py`).**
- The 8-plane FMODE 3 shear display of section 3.2 is **pen-exact** in every checked frame:
  1,418 frames of the spike and 1,825 frames of the verifier's own schedule, 0 wrong pixels in
  the window and in the border. Covered: all 64 fine positions in both buffers and both
  directions, scroll steps from 1 to 383 px, fixed vertical offsets 0-16, both exact ends of
  the 4 KB slack, rebases and large jumps. The registers and formulas are in section 3.2.
- **Copper double buffer:** a flip shows exactly one frame after a COPJMP2 strobe, or two
  frames after a COP2LC write that the next display list enters; no frame was torn. 1,068 of
  1,071 flips were on time; the other 3 were deliberate probes of the deadline below
  (verifier's corrected count).
- **Deadline:** the WAIT before the chain end's MOVE COP1LCL must be satisfied by line 312
  hpos $DC. At $DE or later the swap is lost for that frame. The limit holds only at the frame
  end: WAITs at hpos $E2 on lines 200 and 311 work (verifier).
- **Shown-buffer bit** (INTREQ bit 11, section 2.4): read correctly at VERTB in every frame
  (1,418 + 1,825 + 151 frames, plus 256 of 256 runs of spike B). The copper's write lands by
  about hpos 30 of line 0, and the VERTB handler starts at hpos 38-56: a margin of about 8 CCK.
  Spike D measured that margin with MOVE INTREQ as the display list's **first** instruction.
  The design's list (section 5) has it second, after MOVE DMACON, which leaves about 3-4 CCK
  (est., unmeasured; one copper move takes 4 CCK). Spike B's lists already use the design's
  order and read the bit right in 256 of 256 runs, a few instructions into the handler; they
  did not measure the margin.
- **DMA slots:** the display takes 48 bitplane slots per display line, leaving 175 of 227 free;
  the 73 lines without bitplane DMA have 223 free. That is 58,279 free slots per frame (est.
  from the per-line rates), within 1 % of the 57,850 used so far.

**Blit engine (spike B; `src/test/blittest.s`, `tools/amiga/blittest.py`).**
- **BLTEN pause and resume is exact** (in these tests; the product's BLTEN schedule
  nevertheless displaced blits on real hardware, perf4.md 11.9) for every blit type of the
  design: 0 wrong results in
  about 66,000 paused or restarted runs of the spike (CPU- and copper-timed pauses, copper
  restarts at every instruction gap, a 300-block chain under the frame schedule of that time:
  blittest's G_C4, which sets the product's schedule until 2026-11-24 through its own display
  list and is kept as a test of that OLD schedule, [deferred.md](deferred.md) 64), 0 in 11,484
  runs of the verifier's own test (half with the CPU in STOP during the pause), and 480 of 480
  trials on each of 8 machine models of the hardware test disk. A paused blit never
  progressed (checked in 5,122 copper-timed pauses).
- **COPCON CDANG is required** on AGA: without it the copper stops at its first move to a
  blitter register ($040-$07E).
- **Blitter idle per chain block** = 5.09 CCK x copper instructions + 4.37 CCK (20 points,
  largest residual 0.72 CCK; the 1-word D block and blocks without a checkpoint are left out).
  An 8-plane object takes 60-62 instructions with the rules of section 5, so about 340-350 CCK
  of idle (the model assumed 9 x 50 = 450).
- **CPU cost of writing chains** (corrected after verification): about 39 CCK for a
  13-instruction block and 21-24 CCK for a 7-instruction block, written as ready-made long
  words ("template long writes"; inside the display window, blitter idle). Word writes cost
  about twice as much. A complete object writer measured 402-536 CCK per object, about 2.1x
  that while a blit runs.
- **Blitter throughput, wall clock,** CPU in STOP: ABCD 4.86, ACD 3.65, AD 2.43, D 2.43 CCK per
  word over a frame (4.0 / 3.0 / 2.0 / 2.0 per free slot). A CPU loop in chip RAM slows the
  blitter to 0.80-0.81x (D-only 0.98x). A loop that runs only from the instruction cache leaves
  it at 1.000x (verifier).
- **CPU chip-bus access** (verifier): 2.6 CCK per bare access inside the display window, 2.1
  above it; 6.2 / 5.2 CCK while an ABCD blit runs.
- **Rejected alternatives, measured:** polling BBUSY leaves the blitter idle 63 CCK per blit and
  runs every blit at 0.78x; the blitter-finished interrupt costs 106 CCK per blit.

**Workload and model (spike W; `tools/analysis/m2_workload.py`, `m2_cachesim.py`,
`m2_budget.py`).** The offline model of section 9 replays every tick-end snapshot of the
recordings (full2: 199,088 snapshots) through the planner and the three caches. Its planner
was checked pixel-exact against a full reference render in 132,190 renders by the spike and in
157,815 renders by the verifier's own checker. Results in sections 3.5, 4.2, 4.5 and 9.

**Fast RAM (spike F)** and **real-hardware test disk (spike H):** sections 15 and 13.3 (R6),
[analysis/fastram.md](analysis/fastram.md) and [hwtest.md](hwtest.md). Two figures matter
here:
- the hardware test disk's synthetic `mix` workload runs at 0.438-0.440x under ABCD blits on
  the emulated A1200, with the blitter at 0.79x; the game itself gives 0.431x and 0.79x. So a
  real A1200 run of the disk tests R6 without the game;
- the emulated 68000 A500 gives 0.39x for the CPU and 0.75x for the blitter (section 14).

---------------------------------------------------------------------------------------------------

## 2. Frame scheduling and the frame-rate policy

### 2.1 The frame

*Remark of 2026-11-25:* this section gives the frame as designed, with blitter DMA switched off and on again
within the frame (BLTEN). The product no longer does that: since the fix applied on 2026-11-25 blitter DMA is
never switched off while a chain can run ([hal.md](hal.md) 12.1, [perf4.md](perf4.md) 11.9). The BLTEN steps
below are the design, not the product.

All figures are per 50 Hz frame. The blitter can use about 58,279 of the 71,051 CCK (step 1,
est. from the measured per-line rates: 175 free slots on each of the 240 display lines, 223 on
the other 73); the rest is the display fetch and refresh. The prototype's 57,850 is within 1 %,
and the offline model keeps it.
- The blitter phase falls mostly into display lines, where only 175 of 227 slots are free. So
  the capacity of a blitter phase is about 2-3 % below "free slots x share of the frame"
  (est., display verifier). For example, a tick ending at line 150 leaves about 29,500 slots,
  not 30,100.

1. **VERTB handler, CPU only.** The HAL, the game body, and the renderer's commit
   (section 2.4). The copper's display list has already cleared BLTEN, so a blit in flight is
   frozen.
2. **The logic tick, CPU only.** It runs as on the arcade.
3. **Tick end** (`hal_tick_end`, patch H1, unchanged address $10080C), in this order:
   1. timestamp and tick record (as in M1);
   2. the renderer's tick-end step (section 2.3): a snapshot and render planning if the
      renderer is free.
      - It runs with interrupts enabled, so a VERTB is never delayed.
      - The next tick starts only when the step returns. Late in the frame (beam past about
        line 200), the step therefore only captures the snapshot inputs: records, fixed
        entries, scroll and the window diff, about 5k CCK (est.).
      - It plans the render later, while the blitter runs;
   3. set BLTEN;
   4. STOP until the next VERTB clears the main-loop flag.
4. **Blitter phase.** The copper chain runs the current render's blits at 4 free slots per
   ABCD word (5.19 CCK of beam time per word inside the display window, measured), while the
   CPU sleeps.
5. **VERTB.** The copper restarts its display list, which clears BLTEN as its first act. The
   chain pauses after (or inside) the current blit and resumes exactly where it stopped
   (section 5; exact in every step-1 test).

**Cost of this policy.** The blitter gets the part of the frame the CPU does not use:
- stage-1 median about 64 % of the frame;
- the worst later-stage ticks only 30-40 %.

**Overlap mode** (optional, a scheduler flag; measured in M2):
- **Start.** The HAL sets BLTEN right after the VERTB handler, so the blitter also runs during
  the tick.
- **Deadline.** A CIA-B timer interrupt (level 6) at a deadline line clears BLTEN if the tick
  has not ended.
- **Choosing the deadline.** It is set so that the rest of the tick, run alone, still ends by
  about 95 % of the frame.
- **Predicting the tick.** The HAL predicts the tick from the largest unloaded busy time of the
  last 8 ticks, plus 15 %. Unloaded time = overlapped time x 0.43 + time alone.
- **Gain (est., section 9):** +25-35 % blitter capacity per frame, more in heavy frames. The
  step-1 offline model turns that into +7 % mean display rate on its own (section 9.3);
  measured on target in step 2 (section 10, item 9).
- **Profile values.** The two overlap factors (CPU 0.43x, blitter 0.79x while both run) are
  per-profile values, not constants: with fast RAM they are different (section 15).
- **Risk.** A mispredicted tick can overrun on the Amiga where the arcade does not. Such an
  overrun:
  - is harmless in the playable build (one tick late);
  - breaks determinism against MAME in paced builds.
- **Policy: off in lockstep test builds, on in the playable build** (author decision 13.1-D).
- Replay builds are not affected, because they deliver bodies at the arcade's interrupt points.

**Scripted waits and long ticks.**
- Some ticks do not reach the tick end for many frames: the walk-in, screen builds, the
  waits at $01C5B8/$01C5E2/$01B4D2.
- If the main loop is still busy at the `R_LONGTICK`-th VERTB in a row (default 6), `r_vertb`
  sets BLTEN after the handler. (Step 1 planned the second VERTB. T2 raised it in step 2: the
  arcade's own CPU-bound overruns span at most 5 bodies, scripted waits at least 33 (MAME,
  full2), so 6 acts in every scripted wait and in no overrun; hal.md 12.3 and 13.8.)
- The spinning game loop then only slows the blitter to 0.79x. A truly CPU-bound long tick (an
  arcade overrun) also slows down, but those are rare: boot, loads, screen builds.

### 2.2 Display rate and overruns

- **Logic** stays at one tick per 50 Hz frame, always.
  - The renderer never delays a tick: sequential mode by design, overlap mode through its
    deadline. *Step 2:* planning now takes several frames, so T2 made it a second CPU context
    that a releasing body suspends (suspended planning, [hal.md](hal.md) 12.2). With it, 0
    Amiga-only overruns in stage-1 gameplay; 13-21 remain in the attract and demo sequences,
    and 4-14 in each other scenario at boot and at the start, map and wipe scene builds (m2.md 2.4,
    8).
  - *Remark of 2026-11-25:* "by design" and "through its deadline" describe the schedule that
    paused the chain through BLTEN (section 5). The product no longer does that: blitter DMA is
    never switched off, a chain in progress runs beside the VERTB handler and the tick in both
    modes, and the overlap deadline no longer stops it ([perf4.md](perf4.md) 11.9, "The blinking
    cells: the cause and the fix"; [hal.md](hal.md) 12.1). The tick's busy time now includes
    blitter DMA contention whenever a chain is in progress: large in the chip profile, small in
    the fast profile. The overrun counts above were measured with the old schedule. Emulated,
    chip profile, with the fix: the tick of sequential runs grew from 15,267 to 22,247 CCK and
    the 2P Amiga-only overruns rose (0 -> 39 and 5 -> 62), while the renders per second rose in
    every measurement (perf4.md 11.9; figures from a session handover, not re-checked).
  - When the arcade logic itself overruns, the game slows exactly as on the arcade. The next
    body runs inside the tick (unchanged from M1).
- **Display** is adaptive.
  - A render that finishes is shown from the next vblank. The copper chain swaps the display
    list itself (section 5).
  - A render that does not finish in the frame continues in the next frame's blitter phase
    (the design; in the product, since the fix applied on 2026-11-25, it runs on without a
    pause, across line 0 and beside the tick: perf4.md 11.9).
  - The screen keeps the last complete picture, so there is **no tearing and no partial
    frame**.
  - Rates are 50 / 25 / 16.7 / 12.5 Hz, depending on how many frames a render takes.
- **New renders** start from the newest snapshot. Intermediate ticks are skipped.
- **Pacing.** M2 shows renders as soon as they finish (pure adaptive). A steadier "rate
  governor" is an option to judge by eye (13.1-C). It would hold the display period at the
  slowest of the last few renders, e.g. a steady 16.7 Hz instead of alternating 25 and
  12.5 Hz.
- **Buffering.**
  - **Double buffering** in M2.
  - With two buffers, a render that finishes mid-frame cannot start the next one before the
    swap. The blitter then idles for the rest of that frame's blitter phase, about 10-20 % of
    blitter time (est.).
  - Two kinds of work fill that idle time: clean-background columns and cache composition,
    neither of which touches the display buffers.
  - **Triple buffering** (+104 KB of chip RAM) would recover the rest (13.1-E). In the step-1
    offline model it is the largest single lever: +18 % mean display rate, although each
    render then costs 4-10 % more, because a buffer is re-rendered less often and fewer
    objects are unchanged since its last render (verifier's corrected range).
    (Remark of 2026-11-22, performance item 3, perf3.md sections 2 and 4: measured in the three
    stage-1 timing windows, the idle rest is 26.8k-27.8k CCK per render, 0.53-0.54 frames.
    Triple buffering would gain +14.2 / +12.5 / +8.0 % renders gross and +5.0 / +2.2 / -5.7 % net
    of the dearer renders (est., central case). Early planning, built with the switch `R_EARLY`,
    recovers the same idle time with two buffers: the next render's snapshot and planning start
    when the chain ends, and only its chain waits for the swap. Measured: +16.9 / +14.7 /
    +9.4 % renders per second.)

### 2.3 Snapshot points and latency (task item 2)

**Notation.** In this section "tick T" is the tick that body T released. In normal play,
bodies and ticks are 1:1. The tick counter of m1-reference differs from T by the scripted
waits.

**Arcade timing (MAME model).** MAME renders the frame shown in [N-1, N), the interval
between bodies N-1 and N, from the state at IRQ N:
- VRAM written by tick N-1;
- the sprite list of tick N-2, uploaded by body N-1;
- the HUD and fixed entries written directly by tick N-1;
- the BG scroll latched by body N-1, from tick N-2's globals;
- the FG scroll of body N-2: MAME's register cross-wiring makes FG lag one frame.

So, for a given tick T, MAME shows:
- its VRAM and directly written sprites in [T, T+1);
- its sprite list and BG scroll in [T+1, T+2);
- its FG scroll in [T+2, T+3).

**M2 snapshot at the tick end of tick T** (the renderer's tick-end step). Everything comes
from tick T:
- the 5-byte sprite records the tick just built, at A5+$C7A up to the end pointer at A5+$168
  (valid when A5+$19E bit 0 is set; otherwise the previous list is kept, as the next body would
  keep it);
- entries 0-49 and 350-1023 from the sprite buffer at $1D0000, written directly by tick T;
- VRAM;
- the scroll computed from the globals at A5+$192-$199, with the body's formula ($004BDE)
  and MAME's latch offsets (BG X = reg2 + 7, Y = reg3 + 4; FG X = reg0 + 3, Y = reg1 + 4).

**Where it is shown.** If the render finishes in frame T's blitter phase, the Amiga shows
tick T in [T+1, T+2). Compared with MAME's picture in the same interval:

| Element | Amiga in [T+1, T+2) | MAME in [T+1, T+2) | Amiga timing vs MAME |
|---|---|---|---|
| Sprite list (entries 50-349) | tick T | tick T | **same** |
| BG scroll | tick T | tick T | **same** |
| FG scroll | tick T | tick T-1 (cross-wired lag) | 1 frame earlier (no lag) |
| VRAM, both layers | tick T | tick T+1 | 1 frame later |
| HUD and fixed entries 0-49, 350-1023 | tick T | tick T+1 | 1 frame later |

M1 took its snapshot at VERTB, after the body, so its BG was one frame later than this. At
lower display rates the whole picture is k frames older, but always one consistent tick.

**Why VRAM and HUD changes cannot be earlier.** They are written during the tick, while the
beam scans the frame. Showing them in the same interval would need drawing into the displayed
buffer during the scan, i.e. tearing.

**Fallback snapshot at VERTB.** If no tick end happened since the renderer became free
(scripted waits, long ticks), `r_vertb` snapshots after the body (when the main loop is busy,
only from the `R_LONGTICK`-th busy body in a row on, never inside the arcade's own short
overruns; T2, hal.md 12.3):
- the sprite buffer;
- the scroll registers $0C0000-$0C0007, with MAME's latch semantics but one X;
- VRAM.

That picture is one frame later than the tick-end snapshot.

**Decisions.**
- Tick-end snapshot with the VERTB fallback.
- No FG lag (13.1-B).
- Verification compares with this exact mapping (section 11).
- **Consequence.** The renderer reads 3 game-internal addresses: the record list, its end
  pointer and the list-ready flag, plus the 4 scroll globals. T3 confirms the record layout
  against the uploaded entries in lockstep dumps before relying on it.

### 2.4 Commit and export

- **Which buffer is shown.** The display list of buffer B sets a spare interrupt-request bit
  with its INTENA bit off (e.g. RBF, bit 11, no serial use); list A clears it. At each VERTB
  the HAL reads INTREQR and knows which buffer the copper shows this frame. The CPU cannot
  read COP1LC.
  - **Measured (step 1):** correct in every frame of every test. The margin is small: the
    copper's write lands by about hpos 30 of line 0, and the VERTB handler starts at hpos
    38-56, about 8 CCK. That was measured with MOVE INTREQ as the list's first instruction.
    In the design's list it is second, after MOVE DMACON (section 5), which leaves about
    3-4 CCK (est., unmeasured; a copper move takes 4 CCK). T2 measures the margin with the
    final display list (section 10).
  - **Rules:** keep MOVE INTREQ among the first two instructions of each display list, ahead
    of the rest of the header (and of M3's palette loads). Read INTREQR late in the VERTB path
    (after the body, as designed), never as the handler's first instruction: a faster CPU (a
    68060 board) could read the old value there.
  - **Hardware risk:** the serial port sets RBF when it receives data, so a connected serial
    device could set the bit at random. INTREQ bit 2 (SOFT) has no hardware source and would
    avoid this; it is untested. T2 picks one and re-runs the step-1 checks with it.
  - **Step 2:** SOFT is taken (the HAL's SOFTINT). T2 measured RBF, COPER (bit 4) and SOFT with
    the final display list (MOVE INTREQ second): the bit read right in 128 of 128 frames even as
    the VERTB handler's first instruction, with a margin of at least 18 CCK (CPU in STOP) or 20
    CCK (CPU busy), (T2 reported 2 CCK less with a 256-colour palette load, [hal.md](hal.md) 13.4; T1's bench,
    reproduced by its verifier, shows the same landing times with and without the loads). **T6
    switched the bit to COPER** (`R_SHOWN_BIT = 4`), which no hardware sets; the commit also
    requires the render's done id.
- **Commit.** When the shown buffer changes, `r_vertb` commits that render's export slot as
  "cur" and the previous one as "prev". This is M1's two-slot scheme, so a screenshot always
  matches one of them (section 11). The commit must key on the shown-buffer bit, not on
  `r_done`: a swap that misses its deadline lands one frame after `r_done` (section 5).

---------------------------------------------------------------------------------------------------

## 3. Display architecture (task item 1)

### 3.1 Mode per stage type

| Stage type | Areas | M2 mode | Notes |
|---|---|---|---|
| Normal: one X for both layers, Y fixed | title, attract, start screen, map, stage 1, $20, $22, $31, $50-$52 (outside pans), $60, $61, bonus scenes 1, 2, 4 | **C8: single composited 8-plane playfield**, horizontal shear scroll | implemented in M2 (title, attract, stage 1, bonus 1) |
| Two-way horizontal | $70 final room, $100 ending (pans) | C8: shear handles both directions | M2 design; M7 tests |
| FG offset in Y only, or in X by multiples of 16 | 2P bonus scene (FG Y = 247), scene inits | C8: composite cells take BG and FG from different VRAM rows or columns | the 2P bonus scene has a 1-px vertical offset, i.e. FG cells shifted by 1 line: handled by per-cell FG overlay in the clean background (T1); M2 checks 1P only |
| Continuous vertical scroll | $21 glass and $30 tube elevators (BG only, FG cabin fixed), stage 5 pans (both layers, 37-79 frames) | **C8V**: C8 plus a vertical ring with a copper split, row streaming | M7; section 3.6 |
| Parallax: different X per layer | $40, $41, car bonus scene | **P**: see section 3.6 and decision 13.1-F | M7, after a content measurement |
| Full-screen sprite pictures and wipes | attract (entries 0-259), wipes (350-533, palette 15) | C8: static pictures are drawn once (dirty skip); wipes as objects (slow, about 10 Hz while they run) | M7: wipes with blitter fills or copper |

### 3.2 Bitmaps and scrolling

**Display.** PAL lores, 8 bitplanes (BPLCON0 BPU = 8), FMODE 3.
- Window 320x240 at display lines $34-$123, as in M1.
- Bitplane pointers and modulos must be multiples of 8 bytes in FMODE 3. So:
  - coarse scroll moves in 64-px steps (8 bytes);
  - fine scroll is 0-63 px through BPLCON1's AGA extended bits;
  - every line fetches 384 px (6 units of 64 px) per plane.

**Registers, as tested pen-exact in step 1** (emulated; section 1.3):
- BPLCON0 $0211 (8 planes, COLOR, ECSENA), BPLCON2 0, BPLCON4 $0011, FMODE 3;
- DIWSTRT $3481, DIWSTOP $24C1, **DDFSTRT $18, DDFSTOP $A0** (6 fetches = 48 bytes per plane
  and line);
- BPL1MOD = BPL2MOD = 336.

**Formulas** (T1 uses them verbatim). x = the bitmap pixel shown at window pixel 0, relative to
the bitmap base; Y = the fixed vertical offset in lines; p = plane.
- plane p pointer = base + 8 x ((x - 1) asr 6) + 384 x Y + 48 x p;
- d = (-x) & 63;
- BPLCON1 = (d & 15) x $11 + ((d >> 4) & 3) x $4400 (both playfields' low bits 0-3 / 4-7,
  their high bits 10-11 / 14-15);
- window pixel i shows fetched pixel 64 - d + i.
The "- 1" in the pointer formula is required: without it the d = 0 positions are wrong
(verifier's planted fault).

**Constraints found** (PUAE's model of AGA; real hardware unconfirmed):
- DDFSTOP $A0-$B8 gives the needed 6 fetches; $98 gives 5 and $C0-$D8 give 7.
- DDFSTRT must lie on the 64-px fetch grid that starts at $18. Values below $18 act as $18;
  $20, $28 or $30 make the picture jump 64 px at d = 16, 32 or 48.
- In FMODE 3 every bitplane pointer and both modulos must be multiples of 8; +2, +4 or a
  modulo of 340 give garbage. The modulo is a signed 16-bit register.
- The 0-63 px delay needs FMODE 3. FMODE 1 limits it to 0-31 (risk R2's fallback, 13.3).

**Bitmap layout.**
- **Interleaved:** per line, 8 rows of 48 bytes (planes 0-7) = 384 bytes per line.
- **256 lines:** 240 visible plus one 16-px cell row of margin for fixed vertical offsets
  other than a multiple of 16.
- **Size:** 98,304 bytes, plus 4 KB of slack at each end = **104 KB** per bitmap.
- **Three bitmaps:** display A, display B and the clean background.
- **Modulos:** BPL1MOD = BPL2MOD = 7 x 48 = 336.

**Pointer shear.** Horizontal scrolling uses no copy and no wrap logic.
- Treat each 48-byte plane row as one segment of a long linear strip.
  - Virtual column c (16 px) of plane row k (k = 8 x line + plane) lives at
    base + 48 k + 2 c, for any c.
  - Column c + 24 of row k is therefore column c of row k + 1.
- **Scrolling right** by 64 px adds 8 bytes to the display start.
  - The 24-column window shifts.
  - The new columns on the right occupy the memory of the columns that left on the left, one
    plane row lower.
- **Blits use the same linear addresses**, and the blitter's modulo arithmetic follows the
  shear automatically. A BOB or a column that crosses the 48-byte row boundary needs no
  special case.
- **Columns:** 24 per row, against 21 visible at most, so 2-3 spare columns hold the
  incoming column.
  - Writing column c invalidates every column congruent to c mod 24. T1's per-buffer column
    bookkeeping follows this rule.
  - The spare columns are enough when drawing into the back buffer (tested). They are not
    for in-place updates of the shown buffer at steps near 64 px: column cL + 24 then
    overwrites the visible leftmost column one plane row down (analysis, not run). M2 never
    draws into the shown buffer.
- **Drift:** the whole picture moves down by one plane row (48 bytes) per 384 px scrolled.
  With the base at bitmap start + 4,096, **x must stay in [-32,767, +32,832] for any Y from 0
  to 16** (measured: at the ends the fetch and the column writes reach the bitmap's first and
  last byte).
- **Rebase:** when x leaves that range, origin = WX & -16 (WX = the world scroll). Verified
  exact and visually continuous, also for jumps of +100,003 and -250,011 px.
- **Scene changes** and big scroll jumps reset the base: the stage-start reset of about
  -176 px is a normal leftward scroll.
- **The largest scroll per area**, final room, ending and the full streets, is a few thousand
  px.
- **If the slack ever runs out**, the renderer rebuilds the screen at a fresh base, like a
  scene change.
- **Exact columns** (offline model): keep each display buffer exact over the whole 16-px word
  columns the window touches, and clip draws and restores to those columns, not to the
  visible pixels. Otherwise a 2-px scroll inside the same column reveals pixels of static
  objects that were never drawn.

**Vertical.** Applied Y is fixed (504) almost everywhere.
- Any fixed vertical offset is a pointer offset of whole lines into the 256-line bitmap.
- Continuous vertical scroll needs the ring mode of section 3.6.

**Rejected:**
- **M1's full-tilemap mirror at 8 planes:** 434 KB per buffer.
- **A doubled 688-px window ring** (M1's duplication trick at window size): 176 KB per
  buffer.
- **Non-interleaved planes:** these make the shear work per plane, but need 8 blits per BOB
  even for restores.

### 3.3 Pixel format, colours and the M2 debug palette

**Pixel format.** Pixel value = colour register index = **bank x 16 + pen**.
- pen = the arcade pen, 4 bits;
- bank = a 4-bit number from the table `pal2bank[layer][palette]`.
- M3 owns the table (bank sharing and merging, full2 6). In M2 it is the identity:
  bank = arcade palette & 15.
- Since M3 S1: one table per snapshot set (`SN_P2B`, 3 x 48 b), written by the allocator
  `r_alloc` before `pf_snap` reads it, on FAST builds only (`M3_ALLOC` = 1 with `FASTPROF`; chip
  builds 0: each table is a copy of `RV_P2BG`, M2's table; `m2.py --define M3_ALLOC=0|1` forces
  either; m2test builds set 1). [m3-design.md](m3-design.md) 1 and 8,
  [pf-renderer.md](pf-renderer.md) 2.6 and 7.
- Since M3 S3: "FAST builds only" holds for `M3_DEBUGPAL` = 1 builds (the default, the debug
  palette). At `M3_DEBUGPAL` = 0 (real colours) `M3_ALLOC` defaults to 1 on chip builds too: the
  allocator runs on both profiles (= 0 with `M3_ALLOC` = 0 fails to assemble; decision 10, the
  user 2026-12-01). [m3-design.md](m3-design.md) 6 and 8.

**Where the bank comes from:**
- BG/FG cells carry their banks baked into the composite cell (section 4.4).
- Objects get theirs at draw time, through per-plane constant fills (section 4.3).

**M2 debug palette** (changed in step 1).
- Register v holds the 12-bit colour **$RGF**, with R = v >> 4 (bank), G = v & 15 (pen) and
  blue = 15. The CPU writes it through BPLCON3's bank select (LOCT = 0).
- BPLCON3 sets BRDRBLNK (bit 5, which needs ECSENA, BPLCON0 bit 0), so the border is black.
- No pen is black then, so the checker can also verify the pixels outside the window. It
  decodes R = bank and G = pen and requires blue = 255.
- A screenshot therefore decodes to (bank, pen) exactly, under both RGB888 and RGB565 output.
- This extends M1's grey palette and also checks the palette nibble of the layer that won each
  pixel.

### 3.4 The FG layer

FG (layer 0) is composited with BG into the clean background, cell by cell (section 4.4).
- A composite cell = BG tile (any flip) + FG tile (any flip, pen 0 transparent) + both banks.
- The cell cache stores it as an opaque 8-plane 16x16 image.
- This needs the FG and BG cell grids to coincide: equal X and Y scroll modulo 16. That holds
  in every area except stage 4, the car bonus scene, the elevators and the 2P bonus scene
  (section 3.1).

**Mismatch handling.** When the snapshot's FG and BG offsets differ by a non-multiple of 16:
- **Y only:** the renderer overlays FG per FG cell on top of the BG cells in the clean
  background.
- **X:** it flags the frame (status counter `r_mode_miss`) and draws FG at the BG offset until
  the P mode exists.

### 3.5 The HUD

**The HUD is a set of objects** like the world sprites (entries 550-867, plus the continue
prompts lower down), drawn last.
- **Not scrolling, no change:** HUD objects whose content did not change are skipped by the
  dirty-object rule (section 4.5).
- **Scrolling:** the HUD stays fixed on screen while the bitmap moves under it. So every HUD
  object must be restored and redrawn at its new bitmap position in renders where the scroll
  changed.
- **Grouping into masked strips** (step 1). The HUD font sits on an 8-px grid, so its 16x16
  pieces overlap, and section 4.1's grid rule leaves the HUD as 35 single-piece objects in 1P
  and 47 in 2P. The HUD is therefore grouped into **strips**:
  - a strip is a run of HUD pieces (entries 550-867) with the same flip and palette, at any
    offsets and with overlaps allowed;
  - at most 128 px wide; a strip that is off the 16-px grid is at most 32 px tall (without
    that limit, a strip joined the top text rows with digits far below, and characters
    touching it forced redraws);
  - a miss composes the strip with masked blits (about 5 row blits, about 865 CCK per piece,
    est.) or on the CPU.
  - This gives 8 strips in 1P and 12 in 2P.
- **Cost on scroll renders** (offline model, p50 / p99 CCK per render):

| HUD grouping | 1P (full2 stage 1) | 2P (stage 5c, helper run) |
|---|---|---|
| 16-px grid rule (section 4.1) | 59.7k / 78.0k | 78.4k / 108k |
| masked strips, with the planner of 4.5 | 33.7k / 40.6k | 48.1k / 52.7k |

  - On renders without a scroll change the HUD costs 3-4k CCK at p50.
  - The share of renders whose buffer view moved since that buffer's previous render is
    4-16 % (5c lowest, stage 7 highest; up to 25 % in m1_stage1 at 16.7 Hz).
  - So the estimate of 30-45k CCK made before step 1 holds in 1P only with strips.

**Rejected:**
- **AGA hardware sprites:** measured in 1.2; not exact.
- **A copper-split HUD band:** the BG shows through 62 % of the band and scrolls (video-profile
  4.5). The band would have to be recomposed on every scroll step anyway.
- **A one-frame lag of the band's scroll:** a visible seam during scrolling.
- **The HUD baked into the clean background:** objects would then cover the HUD, and the HUD
  must be on top.

### 3.6 Modes designed here, implemented in M7

**C8V (vertical ring).**
- The bitmap becomes a ring of 256 lines. A copper split reloads the 8 pointers at the line
  where the display crosses the ring end. With shear, the crossing can fall inside a 48-byte
  fetch, so:
  - the ring is followed by a 48-byte guard that mirrors its first plane row;
  - blits touching that row are doubled.
- Blits crossing the ring end are split in two.
- The split must not wait behind the blit chain, so it lives in the display list before the
  chain jump. The display list then jumps into the chain only after the split line.
- **The elevators** (BG scrolls under a fixed cabin that covers 75 % of the screen) need more
  than a ring. Two sub-options, to be decided with data:
  - if the BG shows only through full-width line bands, a copper source switch per band from
    a separate vertically scrolled BG bitmap (exact, cheap);
  - otherwise, recompose the BG-visible cells per step at a reduced rate.

**P (parallax, $40/$41/car bonus).**
- **Recompose on scroll.** The two layers move relative to each other on every scroll step.
  Recomposing all BG-visible cells per step costs about 270k CCK (est.): too much.
- **Content.** Rendering the FG alone on five sample frames of $40/$41 shows it opaque in the
  lowest 80-96 lines in four of them (full2 4.2). There, a plain C8 band at the FG scroll is
  exact.
- **Above that band:**
  - **(a)** if the FG cells there are sparse, keep BG in the clean background and draw those FG
    cells as objects (exact, redrawn on scroll changes);
  - **(b)** otherwise, dual playfield 4+4: BG in 4 planes is exact (1 palette in $40 and $41),
    but FG and the sprites would be limited to 15 colours;
  - **(c)** both layers at the FG speed (exact colours, no parallax).
- The M7 measurement: FG opacity and non-empty FG cells per 16-line band, in $40, $41 and the
  car bonus scene, from the full2 capture. Decision 13.1-F.

### 3.7 Alternatives rejected for the whole display

| Alternative | Why rejected |
|---|---|
| AGA dual playfield 4+4 everywhere (BG, FG + sprites) | 15 + 16 colours; the BG alone needs 23-56 colours and sprites 48-71 (12-bit) per frame |
| "Split planes": BG in planes 0-3, sprites in 4-7, priority through the colour table (no restore needed) | About 2x cheaper blits, but only 16 BG + 15 sprite colours; not exact |
| 6 or 7 planes | 22 % or 11 % cheaper blits (est.); 7 planes fail 190 frames of $60 (140 colours), and the 16-bank scheme needs 8 planes |
| Hardware sprites for the player character(s) | Attached sprites share one 16-colour bank per line, and BOBs in front of the player need holes cut into the sprite data. Saves about 10 % of 1P blit load (est.). Kept as an M7 lever, now weaker: with the 8-plane FMODE 3 fetch from DDFSTRT $18, bitplane DMA takes the sprite DMA slots. The hardware test disk's scroll test shows sprite 0 working there (emulated); the display verifier's rough test showed no sprite at all, sprite 0 included. So at most sprite 0 keeps its DMA, and M7 must measure before relying on it |
| Single buffer, beam-chasing per-object updates | Mixed-tick frames cannot be verified against MAME, and the HUD would tear on scroll |

---------------------------------------------------------------------------------------------------

## 4. Sprite pipeline (task item 4)

### 4.1 Front-end: parse and group (CPU, at the snapshot)

**Input** (tick-end snapshot):
- the 5-byte records of tick T, in order, as entries 50, 51, ...;
- buffer entries 0-49 and 350-1023;
- (VERTB fallback: buffer entries 0-1023.)

Each field is masked to 8 bits (video-profile 3.1).

**Skipped pieces:**
- zero entries;
- pieces whose 16x16 box misses the 320x240 window;
- blank tiles, through a 1-bit-per-tile flag table (24,576 bits, 3 KB, built from the ROMs at
  build time).

**Draw order** is sprite-RAM order, later on top. A piece's position in the order is kept.

**Grouping.** A maximal run of consecutive drawn pieces becomes one **object** when:
- the pieces have the same attribute byte (flip, palette);
- they lie on a common 16-px grid (same x mod 16 and y mod 16);
- no piece overlaps an earlier piece of the same group;
- the union box stays within 128x128 px.

Any partition into consecutive runs draws exactly, because masked "over" is associative. So the
grouping rule only affects cost, never correctness. Measured shapes: characters are 2-4 x 6-7
pieces; the HUD has 1x1 and 4/5/8x1 strips (video-profile 3.6).

**HUD pieces** (entries 550-867) use the masked-strip rule of section 3.5 instead of the grid
rule (step 1). World objects keep the grid rule.

**Signature.** A hash over the pieces' (tile, flip, dx, dy) relative to the group origin. The
palette is not part of the signature: the bank is applied at draw time. The signature keys the
composed-object cache.
- **A hit must be verified** (data verifier): the offline model's exactness rests on a 63-bit
  hash. A collision in the real renderer would draw a wrong image, not just cost time. T3
  either compares the cached piece list on a hit or uses a key long enough to rule
  collisions out.

**Snapshot export.** The normalised piece list goes into the render's export slot: 8 bytes per
piece (x, y, tile, attr), in draw order (section 11).

**Cost (est.):** about 15k CCK per render for parse, group, plan and chain build together.
- That is about 20 % of a frame, paid per render, not per frame.
- **Still to be measured on target** (section 10, item 3; T3 measures the planner's own CPU
  cost, T2 its real chain writer). The offline model's sensitivity: with 7k or 25k instead of
  15k the mean display rate moves by about +/-8 % (section 9). **Step 2 measured it:** 159k CCK
  mean per render in m1_stage1 gameplay, split by call in 9.5.
- **Step 1 measured one part of it, the chain writing** (spike B, emulated, chip RAM only,
  inside the display window, blitter idle): 402-480 CCK per object with the compact object
  writer (`tw2_obj`, 338 bytes of code per object) and 498-536 with the plain one (`tw_obj`,
  452 bytes); about 2.1x that while a blit runs. Per render that is 3.2-6.4k CCK at the p50
  object count (8-12 objects) and 5.6-11.8k at p99 (14-22), plus about 3-6k on renders that
  redraw the HUD (est.: the adopted HUD strips give 8 objects in 1P and 12 in 2P, section 3.5;
  the 10-13k given here before assumed about 25 HUD objects). These count draw blocks only;
  restore, cell and compose blocks add to them. The object draw blocks alone, without the HUD,
  can take 20-80 % of the 15k, so the 15k is at risk.
- **Rules for the CPU-side code** on the stock A1200 (68020: a 256-byte direct-mapped
  instruction cache; code and data in chip RAM):
  - a CPU chip-bus access costs about 2.6 CCK inside the display window, 2.1 above it, and
    6.2 / 5.2 CCK while an ABCD blit runs (measured);
  - keep every per-object hot loop under 256 contiguous bytes, with rare cases out of line. A
    loop that collides with its routine in the cache cost 114 instead of 76 CCK per block;
  - keep per-object values in registers; avoid memory counters and stack traffic in the loop;
  - prefer passes over the object list (parse, plan, write) so that each pass's loop fits the
    cache;
  - write chain blocks with template long writes (section 5).
  A writer that fits the cache should cost about 250-300 CCK per object (est.).
- The **upload hook** ($004602, M7 or late M2) would remove the body's 16-byte upload, about
  14 % of logic time, and let the front-end read only records.
  (Remark of 2026-11-22, performance item 2 step 3: the hook alone gives the snapshot nothing,
  because other game routines write visible entries into sprite entries 50-349 and the snapshot
  must still read every entry. It needs dirty flags on the game's fixed-entry writers as well,
  planned with step 4: perf2.md 7.3.)
  (Remark of 2026-11-22, performance item 2 step 4: the upload hook is adopted as a mark. The
  upload is not replaced: a patch of the kind `mark` at $00460A calls a HAL hook that performs
  the patched instruction and notes the highest entry touched, and the game's other sprite-RAM
  writers mark the 8-entry blocks they write, so the snapshot parses the marked blocks and the
  records only. The body's upload stays. The metasprite hook was not built: measured first,
  the record list changes too much between snapshots for a reuse of its groups to pay, and the
  grouping takes over the unchanged fixed/HUD groups without a game patch instead. The mark
  and group state is 292 bytes in `MAP_TINDEX`: perf2.md 7.4.)

### 4.2 Caches and formats

**Tile store.** Per content set, chunky 4 bpp, ZX0 blocks (section 6.3). Since performance item
2 step 1 the block's byte holds a pixel pair's four planes as bit pairs instead of two chunky
nibbles, and the decoder has its own unpack loop ([perf2.md](perf2.md) 7.1).

**Sprite tile cache.**
- Decoded 16x16 sprite tiles, keyed by (tile, flip).
- Each line holds 5 word rows: planes 0-3, then the mask. **160 B per entry.**
- Mirroring is folded into the chunky-to-planar table, and the mask is the OR of the planes
  (gfx-assets 7.3).
- **M2: 1,024 entries = 160 KB.**
- A miss means: ZX0-decode the tile's block, c2p with flip, build the mask. About 1k CCK per
  tile on the 68EC020 (est., to be measured; section 10, item 4). Step 2 measured 2.2k
  standalone and 2.85k per tile miss in the game (9.5).
- **Misses (offline model, recommended planner, 1P stages 1-7):** 2.5-3.3 per render at 50 Hz
  and 6-9 at 16.7 Hz, p99 30-60 per render (2P up to 63).
  - About 95 % of them are capacity misses, not first sightings of a tile (verifier's
    correction: only 0.15 per render at 50 Hz are tiles never seen before). So the size
    matters: 2,048 entries halve the misses at +160 KB of chip RAM; 512 entries add about
    60 %.
  - **The decode burst** at render start (p99 about 50-60 tiles, i.e. 50-60k CCK at 1k per
    tile, est.) sits on the critical path in sequential mode. Plan the decodes to run while
    the blitter executes the previous render's chain (consequence 3 of 1.1), or spread them.

**Composed-object cache.**
- Composed objects keyed by signature, in the same 5-row-per-line format: W words x H lines
  x 5 rows, 160 B per 16x16 of area.
- Variable sizes, ring allocation with LRU-style reuse, and pinning while an object is used by
  either display buffer.
- **M2: 88 KB**, about 550 16x16 units, about 40 character-sized objects. Confirmed by the
  offline model:
  - 0.44 misses per render at 50 Hz and 1.16 at 16.7 Hz (full2, all gameplay), p99 3-5;
  - 48 KB costs about 35 % more misses; 256 KB saves 35-38 % (verifier's correction: the curve
    is not flat), at 168 KB more chip RAM;
  - the ring allocator is within about 10 % of true LRU from 48 KB up.
- **A miss** = compose the group: one AD blit per piece from the tile cache into the slot.
  - The pieces are grid-aligned and never overlap within a group, so the copies need no shift
    and no mask.
  - About 210 CCK per piece, about 2.7k CCK for a 13-piece character (est.).
  - Cost is in blitter time, not CPU.
- **Objects too large for the cache** (wipes, full-screen pictures) are drawn piece by piece,
  with 8 per-plane blits per piece.

**Rejected:**
- **One-blit 8-plane BOBs:** these need 8 planes of data plus an 8x repeated mask, 512 B per
  16x16. The working set of about 1,000-1,500 16x16 units per second would need 0.5-0.75 MB.
- **4-plane data with a 4x mask and a two-block screen layout (5 blits per object):** 256 B
  per 16x16, two blits per cell, and more composition blits.
- **Composition at build time:** frames share tiles, so the store would grow about 2-3x
  (est.) on disk and in RAM.
- **Per-piece BOBs from a 160-B cache:** 8 blits per piece, about 800-1,000 blits per render.

### 4.3 Drawing an object

**Restore of old rectangles** (section 4.5): one AD blit over all 8 planes, from the clean
background. The rectangle is uniform in the interleaved layout. Cost: 2 CCK per word x 8
planes = 16 CCK per word column and line.

**Draw:** 8 per-plane blits, each W + 1 words wide. The extra word carries the shift: ALWM = 0,
and the source modulo backs up one word (the "- 2" below).

| Planes | Blit | A | B | C | D | Rate |
|---|---|---|---|---|---|---|
| 0-3 | ABCD, minterm $CA | mask row | plane-k row | screen plane k | screen plane k | 4.05 CCK/word (4 free slots) |
| 4-7 | ACD | mask row | BLTBDAT = bank bit k ($0000/$FFFF), B DMA off | screen plane k | screen plane k | about 3.0 CCK/word (3 free slots) |

- Source modulo 8 W - 2 bytes: the line stride of 10 W bytes minus the blit width of 2 W + 2.
- Destination modulo 384 - 2 (W + 1).
- Draw cost: 4 x 4.05 + 4 x 3.0 = **28.2 CCK per word column and line** (in free-slot terms),
  plus the blitter idle of the 8 chain blocks: about 340-350 CCK per object (section 5,
  measured).
- **BLTBDAT rule (step 1, measured twice).** A write to BLTBDAT is shifted at once by the
  current B shift, together with the B word left from the previous blit. So in the plane 4-7
  blocks, **write BLTCON1 with B shift 0 before BLTBDAT** (the fixed register order of
  section 5 does this). With the object's shift there instead, the test drew 79 wrong pixels in
  one bank plane. The hardware test disk's BST line checks this on real machines.
- **Shifter carry (hardware risk).** PUAE clears both shifters' previous words at the start of
  every blit; the first row of a shifted plane blit relies on that. The test disk's BST line
  checks it too.
- **Lever (est., offline model):** store each composed object's opaque bounding box and blit
  only that. It keeps 84-86 % of the world draw words, i.e. about -14 % of the largest part of
  every render (52-66k CCK at 16.7 Hz). A T3 option.

**Combined restore and draw.** For an object whose **blit rectangle** (W + 1 words wide) meets
no other object's blit rectangle in the same render, C reads the clean background instead of
the screen. One pass then restores the new rectangle and draws the object. Only the
old-minus-new strips need an extra AD blit.
- Test isolation on blit rectangles, not on pixel boxes: the combined pass rewrites the whole
  blit area (a correctness rule found by the offline model's pixel checker).
- Step 1 measured the isolated share at only 3-13 % of world draw words (stage 7: 24 %), not
  the 50 % assumed. So this is a minor saving.

**Other objects** are drawn with C = D = screen. Section 4.5 decides which areas are restored
first.

### 4.4 Composite cells (BG + FG)

- **Cell cache:** 512 entries of 8 planes x 16 lines, opaque, **256 B each, 128 KB.**
  - Key: (BG tile, BG attr, FG tile, FG attr), with the banks applied from `pal2bank`
    (since M3 S1 the snapshot's own table, `SN_P2B`).
  - Offline model: 0.05-0.3 misses per render with 512 entries. 256 entries give 0.54 at
    16.7 Hz (full2, all gameplay) and would save 64 KB; 128 entries are too small at scene
    builds. M2 keeps 512; 256 is a chip-RAM lever (section 7).
- **A miss:** decode the BG tile and the FG tile from the store, c2p, overlay, fill the bank
  bits. Done on the CPU, about 2k CCK per cell (est.; measured in step 2 by T1, section 10,
  item 4: the merge alone 424 CCK standalone (first run 440), 6.4k per composed cell in the game, with two
  decodes; 9.5).
  - Tilemap misses are rare outside scene builds: mean 1.5-4 per second, p99 33-65
    (gfx-assets 7.3).
- **A placed cell:** one AD blit (16 lines x 8 rows, uniform), 256 CCK plus about 50 CCK of
  idle.
- When M3 changes `pal2bank`, it must invalidate the cells that use the changed banks. Since
  M3 S1: `pf_snap` flags an FG/BG change (`PFV_INVAL`, `SNF_SCENE`) and `pf_prepare` redraws;
  `spr.s` keeps per buffer the sprite row it last drew with (2 x 16 b) and redraws on a change
  (`SV_FULL` / `SV_FREST`). [pf-renderer.md](pf-renderer.md) 2.3.

### 4.5 Dirty rectangles, per display buffer

Each display buffer keeps the list of objects it holds: (signature or piece id, bitmap
position, bank, rectangle, order). For a new render into buffer B, the **minimal planner**
(adopted in step 1; `planner = "minimal"` in `tools/analysis/m2_cachesim.py`):

1. **Stale areas** = the old rectangles of objects that are not in the new list (by identity
   and position), in whole words, + the cells and columns changed since B's last render (new
   columns, VRAM changes; section 6) + the HUD's old rectangles if the scroll changed.
2. **Restore only the stale areas** from the clean background. Never restore the new
   rectangle of an object that is drawn with C = screen.
3. **Redraw** every object whose pixels meet a restored area, every new or changed object,
   and, in draw order, every object above a redrawn object that overlaps it.
4. **Draw** in order. An object whose blit rectangle meets no other object's blit rectangle
   may use the combined restore and draw of 4.3; all others are drawn with C = D = screen.

**Correctness rules** (found by the pixel checker; they hold for any planner):
- every restore area and dirty area is word-aligned, because a restore rewrites whole words
  and can wipe a neighbour in the same word;
- each buffer is exact over the whole word columns the window touches (3.2);
- isolation is tested on blit rectangles (4.3);
- if union-box restores are used instead, the union box itself must take part in
  propagation.

**Why it replaced the first rule** (restore every dirty region merged into clusters, then
propagate to a fixed point): the first rule is exact but restores more than needed, and
propagation then turns most unchanged objects dirty. Offline (full2, HUD strips):
- before propagation, 45-58 % of world draw area is unchanged since the buffer's last render;
  after the first rule's propagation only 11-23 % is skipped at 50 Hz and 6-14 % at 16.7 Hz;
- with the minimal planner the skip is 15-22 % at 50 Hz, 12-13 % at 25 Hz, 8-11 % at
  16.7 Hz (stages 1-6), against the 20 % assumed;
- render demand drops by about 25 % against the first rule with box restores (stage 1 at
  50 Hz: p50 97k -> 73k CCK) and by 13-14 % against the first rule with exact union restores
  (verifier's comparison).

The minimal planner was checked pixel-exact in 46,458 renders by spike W and 130,827 renders by
its verifier (offline, against a full reference render). Two of its rules are rarely
exercised in the recordings (the order-change rule fired 3 times in full2 at 50 Hz), so T4's
on-target tests include targeted cases for them.

Bitmap coordinates (world-relative) make **static world objects free while scrolling**. Only
the HUD, which is screen-fixed, moves in bitmap terms.

`m2_cachesim.RenderSim` can emit each render's plan as an operation list (copies, restores,
draws). It is the reference that T3's planner and T4's checks compare the on-target chain
with (section 11).

---------------------------------------------------------------------------------------------------

## 5. Blit engine: the resumable copper chain (T2)

**Display list**, one per buffer, rebuilt when its render is planned:
1. MOVE DMACON = BLTEN clear (the CPU phase starts). In the product since 2026-11-25 the move
   keeps its place but carries data 0 and clears nothing (the rule "Pause and resume = BLTEN",
   below).
2. MOVE INTREQ: set (list B) or clear (list A) the spare "shown buffer" bit (2.4). It must
   stay among the first two instructions. In this second place the margin at VERTB is about
   3-4 CCK (est., unmeasured; spike D's 8 CCK had it first). T2 measures it. *Step 2:* at
   least 18 / 20 CCK with the final list (2.4).
3. The display header:
   - BPLCON0-4, FMODE 3, DIW/DDF, modulos (values in 3.2);
   - BPLCON1 fine scroll;
   - 8 bitplane pointers (shear start + fine offset);
   - M3: colour loads when the palette changes (about 4.5 lines for 256 colours, est., not
     measured). T1 and T2 measure a header with these loads in step 2 (section 10). *Step 2:*
     256 colours take 1,067 CCK, 4.70 lines (first run 1,065), and the list then needs 1,184 bytes, more than
     the 1 KB of the map (section 10; open for M3).
4. MOVE COPJMP2: the copper continues in the chain at COP2LC.

**Chain block**, one per blit:

```
WAIT  $0001,$0000          wait for blitter-finished, no beam condition
MOVE  ... changed blitter registers, in a fixed order with BLTCON1 before BLTBDAT ...
MOVE  BLTSIZE              (or BLTSIZH with BLTSIZV preset)
MOVE  COP2LCL, <next block>    checkpoint: the next restart resumes after this blit
```

**Chain end:**
- wait for the blitter;
- a 1-word D-only "done" blit that writes the render tag to `r_done` in RAM;
- MOVE COP1LCL = the new buffer's display list (the self-swap at the next vblank);
- MOVE COP2LCL = the end block;
- WAIT $FFFF,$FFFE.

**Deadline of the self-swap** (measured, step 1): the copper WAIT before the MOVE COP1LCL must
be satisfied by line 312 hpos $DC. At hpos $DE or later the swap is lost for that frame: the
copper restarts at line 0 before the move. The chain end's checkpoint then re-runs the end
block at the next header jump, so the swap lands one frame later, and `r_done` was set a frame
before the swap. That is why a new render waits for the shown-buffer bit (below), and why the
commit keys on the bit (2.4).

**Rules.**
- **COPCON CDANG = 1**, set once by the CPU. **Required** on AGA (measured): without it the
  copper stops at its first move to a blitter register ($040-$07E). Display-list moves at $080
  and above (DMACON, INTREQ, COP1LC/COP2LC, COPJMP2, bitplane registers, FMODE) work without
  it. With CDANG = 1 the copper may write every register from $000 up, so it must never run
  stale chain memory: keep the idle end block, and keep chains only in the copper page.
- **All display lists live in one 64 KB page, and so do all chain buffers.** The copper then
  only rewrites the low words of COP1LC and COP2LC. A vblank restart between a high and a low
  word could otherwise jump to a garbage address.
- **Pause and resume = BLTEN.** The design, and the product's schedule until 2026-11-24; the
  product no longer does it (last point of this rule).
  - In the design the display list clears BLTEN at line 0. A blit in flight freezes, the copper
    stalls in its blitter wait, and the CPU phase runs at full speed.
  - The HAL sets BLTEN at the tick end (or at the overlap start), and the frozen blit
    continues.
  - **Verified in step 1** (emulated): exact for every blit type of the design, in every test
    (section 1.3). BBUSY stays set while a blit is paused, also when BLTSIZE is written with
    BLTEN already off; nothing is written until BLTEN is set. The copper-restart fallback is
    dropped, pending real hardware (risk R3).
  - Any CPU-fed (direct-mode) helper must set BLTEN itself, because the display lists clear it
    at every vblank (the design; the product's lists no longer clear it).
  - **The product since 2026-11-25: no pause, blitter DMA never off.** The step-1 result above
    is an emulated one; the test disk's 480 of 480 trials on each of four real machines (m2.md
    5) are a real-hardware one. Both stand as measured. The product's schedule nevertheless
    failed on real hardware: with BLTEN cleared at line 0 and set again by the CPU, a blit
    running or ending at that moment is displaced or dropped (the "blinking cells"). Measured
    on the A1200 with the TF1260 by the
    race disks RT and RT2: events (missing and stray blocks) only in the configurations that
    switch BLTEN as the display list did, 0 events in 2,346,208 blocks (RT) with blitter DMA
    never off. PUAE does not model the fault (a BLTEN switch during a blit is a clean pause
    there), so no emulated run finds it. How the fault squares with the test disk's result on
    real hardware (480 of 480 pause trials on each machine, m2.md 5), 11.9 does not say, and no
    other doc or session note explains it (grep of 2026-11-25): it is not explained. The exact
    hardware behaviour is not determined. The
    fix: `r_init` switches blitter DMA on and nothing switches it off while a chain can run,
    the list's first move carries data 0, and the overlap deadline no longer clears BLTEN. A
    chain in progress runs across line 0 and beside the tick; only the start of a ready round
    is held back (`r_strobe`). Source: [perf4.md](perf4.md) 11.9, "The blinking cells: the
    cause and the fix"; the schedule as built: [hal.md](hal.md) 12.1.
- **Idempotence.** A restart between a block's BLTSIZE and its checkpoint move re-runs one
  blit.
  - Re-running any suffix of a render's blit sequence gives the same final picture, because
    restores precede draws and "over" composition repeats cleanly.
  - Builders must keep that property: within one render, no block may overwrite a cache slot or
    a clean-background area that an earlier block of the same render reads. So there is no slot
    reuse inside a render.
  - Screen areas are exempt, because the restores and draws re-run in their original order.
- **Starting a new chain.**
  - A render into a buffer may start only when `r_done` holds the previous render's tag and
    the shown-buffer bit (2.4) confirms the swap. A vblank restart can fall between the done
    blit and the COP1LC move, or the swap can miss its deadline, and the target buffer must no
    longer be on screen. **Both conditions are required**, not optional.
  - Compare `r_done` with the expected tag; do not just test it for non-zero. After a restart
    the done block can re-run, so one more copy of an old tag can land after the swap.
  - When the copper is idle at the previous chain's end wait, the HAL writes COP2LC.
  - It strobes COPJMP2 only at beam line >= 20, outside the display header. Otherwise the
    next frame's header jumps there by itself.
  - **Never extend a running chain** by writing COP2LC and strobing: every checkpoint move
    overwrites COP2LC, and the strobe would skip the rest of the chain. Do it only while the
    copper is parked at the end block.
  - Any list the CPU starts with COPJMP2 that has no checkpoints (one-off jobs, test lists)
    must finish before the next vblank, because the display list's COPJMP2 re-enters COP2LC
    wherever it points. This caused the only failures spike B saw.
- **Beam reads.** Every beam-line check (the line >= 20 rule above, the overlap deadline,
  tick-end checks) reads VPOSR/VHPOSR twice until both reads agree on the line, as `bg.s`
  `bg_beam` already does. A single read tears: across lines 255 -> 256 it can return line 0,
  across 312 -> 0 line 256 (measured, about 1 burst in 3). `hal.s` still reads once at three
  places (lines 382, 627 and 641 today), harmless in M1; T2 fixes them.
- **Chain capacity.** Two chain buffers of 20 KB (about 450 blocks each).
  - A render that needs more is split into segments.
  - The HAL starts the next segment when it sees the segment's done marker at the tick end or
    at VERTB.
- **Low-word pointer rule** (new in step 1, verified across restarts). A block writes only the
  low word of a blitter pointer (BLTxPTL) when the register's current high word (the previous
  blit's end pointer, or the last value written) equals the new start's high word **and** no
  pointer of the object leaves its 64 KB page. Otherwise it writes the full pointer. Breaking
  the page condition sends a re-run blit one page off (negative control). Place cache slots
  and bitmaps so that objects rarely straddle a 64 KB page.
- **Cost** (measured, step 1; emulated, 8-plane display on).
  - **Blitter idle** per block = 5.09 CCK x copper instructions + 4.37 CCK. A 13-instruction
    ABCD plane block (WAIT, BLTCON0, BLTCON1, 4 pointers, BLTSIZE, checkpoint) costs 70 CCK; a
    7-instruction later-plane block with low-word pointers 40 CCK. An 8-plane object takes
    60-62 instructions on mixed object lists, about **340-350 CCK**; with every pointer in
    full 90 instructions, about 495 CCK. A width change adds the 4 modulo moves, about
    +20 CCK; the first object of a chain has 70 instructions.
  - **CPU to write a block**, with **template long writes** (each copper instruction kept as a
    ready-made long word in a register, one `move.l` per instruction, pointer low words
    advanced with `add.w`): 38.7 CCK for 13 instructions, 23.9 for a 7-instruction later-plane
    block, 21.3 for a 7-instruction restore block (inside the display window, blitter idle;
    about 2x while a blit runs). Word writes cost 75.6 / 43.8 / 44.1. The 30-40 CCK assumed
    before step 1 holds. A first measurement that made long writes look slower was an
    instruction-cache conflict (corrected after verification).
  - **CPU per object** with a complete writer: 402-536 CCK (section 4.1).
- **Rejected** (measured in step 1):
  - **A blitter-interrupt queue:** 106 CCK of blitter idle per blit with the CPU in STOP
    between blits. It also needs level-3 dispatch in the VERTB path.
  - **CPU polling of BBUSY:** 63 CCK of blitter idle per blit, and every blit runs at 0.78x
    because of the polling reads of DMACONR.

---------------------------------------------------------------------------------------------------

## 6. BG/FG renderer evolution from M1 (task item 5)

| M1 | M2 |
|---|---|
| Full 512x512 mirror, 2 x 217 KB, 4 planes | Window bitmaps with shear, 3 x 104 KB, 8 planes |
| Pre-decoded store of all levels 0-3 (423 KB) | Packed per-content-set store (ZX0 blocks) + 128 KB composite cell cache |
| Full VRAM diff every frame (6.9 % of a frame) | Window-only diff, once per render at the snapshot (about 768 cells, about 1.7k CCK est.). When the blitter is still busy with the previous render, the diff overlaps it (consequence 3 of 1.1). Dirty-VRAM hooks are an M7 option |
| One blit per changed cell into each buffer | Changed cells and new columns go once into the clean background, then by AD copy into each display buffer at that buffer's next render |
| Budget-limited scene builds keep the old picture 7-10 frames | Same behaviour: a scene build is a large render. It shows when it is complete (about 4-7 frames est.) |

### 6.1 Column streaming

- **New columns.** When the snapshot's scroll brings columns into the 24-column window, the
  render first blits their 15-16 cells from the cell cache into the clean background. Columns
  can enter on either side ($70).
- **Per buffer.** Each display buffer then receives every column that entered since its own
  last render, as one AD blit per column: 1 word x 240 lines x 8 rows = 1,920 words, about
  3.8k CCK.
- **Cost:** about 20k CCK per 16 px of scroll, clean background plus two buffers (est.).

### 6.2 VRAM changes

- **Diff.** The window's cells (both layers) are compared with the clean background's shadow.
- **Changed cells** are re-blitted into the clean background and marked dirty in both buffers'
  dirty-cell bitmaps.
- **Objects** over them are redrawn (section 4.5).
- **Animated FG tiles** ($51: 12 entries in 15 % of frames) go the same way.

### 6.3 Tile store format, built for interrupt-driven loading (M6)

**What M2 needs.**
- **Unit:** one ZX0 block = 1 tile (M2) or 16 tiles (option: -12 % size, gfx-assets 5).
  - Chunky 4 bpp, position-independent, 2-byte aligned. (Since performance item 2 step 1 the
    block holds a plane-pair byte per pixel pair, store format version 2, of the same packed
    size: [perf2.md](perf2.md) 7.1.)
  - Sprite and BG/FG tiles are kept in separate block lists.
- **Directory per content set (area):**
  - a two-level table from arcade tile number to block index (pages of 64 tile numbers;
    absent pages are null);
  - a block table from block index to address.
  - The renderer never stores block addresses elsewhere.
- **Blocks** are laid out in first-use order. They may span several chip RAM regions, because
  the directory gives each address.
- **Blank-tile flags:** global, 3 KB.

**Why this suits M6's loader during play** (the author's direction):
- the next area's blocks can be appended into free store space chunk by chunk, from track
  reads;
- the directory entries are filled as blocks arrive, and "not loaded" entries are never used
  before the area switch;
- shared tiles (players, common enemies, HUD) stay resident across areas;
- decoded caches never point into the store, so evicting or reloading store blocks needs no
  cache fix-up;
- the renderer only needs a per-area directory switch at the area change.

**M2 content sets.** The playable build holds the title, attract and stage 1 together, because
M2 has no loader:
- about 10,000 unique tiles, about 450 KB packed (est.);
- this uses the M5 sound reserve until M6 brings per-area loading.

Test builds may use a per-scenario set.

**Step-2 result (T5, T7).** The m2 set is the union of the tiles that a list of MAME captures
shows (`tools/build/stores.py`), plus the static level maps and screens, plus (T7) sprite pages
0-3 whole: the two fonts, the HUD's labels, digits, bars and icons, the banners and the player
portraits. What the text and HUD routines draw depends on play (scores, counters, the name
entry's letters), so recordings cannot be relied on to show all of it: the final M2
verification found the playable build's name entry drawing three letters that no capture had,
and the renderer left them out without a trace. Pages 0-3 add 38 tiles (about 1.2 KB). Since T7
the decoder also counts every tile it asks for and the store lacks (`r_stats` `RT_DECMISS`), the
checker fails a run with a nonzero count, and `tools/amiga/m2play.py` plays the playable build
through the game over and the name entry (m2.md 2.6). The set covers the areas M2 shows (title
to bonus scene 1); stage 2's own graphics are not in it (by design, until M6 loads per area), so
a playable game that gets there draws them transparent and counts them.

---------------------------------------------------------------------------------------------------

## 7. A1200 chip-RAM map for M2 (task item 6)

Kept from M1:
- program image at $000000;
- the arcade pages at their addresses;
- payload entry and `hal_tick_end` at $100808 / $10080C;
- work RAM $1C0000-$1CFFFF;
- sprite buffer $1D0000;
- status block $1FF000.

Everything else is re-planned. The ranges are build-time constants in a generated include
(`m2map.i`) and in `tools/build/m2.py`.

| Range | Size | Content | Owner |
|---|---|---|---|
| $000000-$07FFFF | 512 KB | patched program image | game |
| $080000-$083FFF | 16 KB | FG VRAM, BG VRAM, stray page | game |
| $084000-$0BFFFF | 240 KB | **store region S1**: ZX0 blocks, directories, block tables | T5 / T3 |
| $0C0000-$0C0FFF | 4 KB | scroll page | game |
| $0C1000-$0E8FFF | 160 KB | sprite tile cache, 1,024 x 160 B | T3 |
| $0E9000-$0FEFFF | 88 KB | composed-object cache | T3 |
| $0FF000-$0FFFFF | 4 KB | blank-tile flags (3 KB), cache index tables. Remark of 2026-11-22 (performance item 2 step 4, perf2.md 7.4): the last 1 KB, `MAP_TINDEX` at $0FFC00, was unused as built and now holds the mark and group state of the sprite snapshot and grouping, 292 bytes | T3 |
| $100000-$1007FF | 2 KB | palette page | game |
| $100800-$10FFFF | 62 KB | HAL and renderer code and data (resident). M1's resident part ends at $101B48. Remark of 2026-11-22 (performance item 2 step 4): the mark vector `MAP_MARK_VEC`, 7 slots that the `mark` patches call, lies at $100814 (LOADADDR+20; hal.md 3) | T2 |
| $110000-$13FFFF | 192 KB | **store region S2**. The build places this blob in the payload so that it loads directly at its final address; the other blobs follow it and are dead after boot. Remark of 2026-11-22 (performance item 2, preparation for step 5, perf2.md 7.4): behind the store image S2 also holds a replay build's tables when they do not all fit in the HAL region (or with `--tables s2`): the scenario's scripted-input table `scen_table`, then the replay tables. `--tables hal` of `tools/build/m2.py` keeps the old layout, with the scripted-input table in the HAL region; the benchmark disk's builds use it | T5 |
| $140000-$140FFF | 4 KB | latch page | game |
| $141000-$15AFFF | 104 KB | display bitmap A | T1 |
| $15B000-$174FFF | 104 KB | display bitmap B | T1 |
| $175000-$17EFFF | 40 KB | copper: 2 display lists (1 KB each), 2 chain buffers (20 KB each); one 64 KB page | T2 |
| $17F000-$17FFFF | 4 KB | renderer state, export block, snapshot | T2 |
| $180000-$180FFF | 4 KB | input page | HAL |
| $181000-$19AFFF | 104 KB | clean background | T1 |
| $19B000-$1BAFFF | 128 KB | composite cell cache, 512 x 256 B | T1 |
| $1BB000-$1BFFFF | 20 KB | cell hash, VRAM shadows (incl. export cur/prev), dirty-cell bitmaps | T1 |
| $1C0000-$1CFFFF | 64 KB | game work RAM ($1C4602-$1CFFFF, 46.5 KB, never read after reset: usable only once a write watch confirms it) | game |
| $1D0000-$1D3FFF | 16 KB | sprite buffer (patch A1) | game |
| $1D4000-$1FEFFF | 172 KB | **reserved for sound (M5)**; in M2, **store region S3** | M5 / T5 |
| $1FF000-$1FFFFF | 4 KB | status block | HAL |

**Region tags for a later fast-RAM profile** (step 1, section 15). `m2map.i` and `m2.py` tag
each region:
- **chip-required:** everything the blitter, copper, display or Paula touch: bitmaps A, B and
  the clean background, the copper page, the three caches, sound output buffers. 728 KB
  without the sound output buffers, whose size M5 sets (+104 KB with triple buffering).
- **CPU-only:** the program image and the arcade pages, work RAM, sprite buffer, HAL and
  renderer CPU data (VRAM shadows, cell hash, dirty bitmaps, state, blank-tile flags), the
  packed tile stores. About 1.3 MB.
The renderer reaches CPU-only data through symbols only, never assuming chip RAM, so a fast-RAM
profile can move it without code changes. M2's own build keeps everything in chip RAM.

**Tested in step 1:** the copper page layout of this map (display lists at $175000 and $175400,
chains from $175800, an idle chain; all in page $17xxxx) and the bitmaps at $141000 and
$15B000 (spike D).

**Changes from M1, and why.**
- M1's two 217 KB mirrors at $140008/$180008 and its 423 KB decoded store are gone. They cannot
  scale to 8 planes or to all stages (m1.md 6, issue 2).
- **M1 contract the build must re-check.** The payload may extend to $1BFFFF at load time; the
  bitmaps and caches are initialised only after unpacking.
- **Store blobs.** These are copied to S1-S3, not unpacked: they are already in their RAM
  format. Only the program image stays Shrinkler-packed, so the boot gets faster
  (m1.md 6, issue 5).
- **Payload size.** Until M6 brings the trackloader, the payload grows with the stores. For the
  playable content set it is about 600 KB (est.): the image at 127 KB plus about 450 KB of
  stores.
  - T5 must check the bootblock's single-read limit on the A1200 for that size. The payload
    range $100800-$1BFFFF allows 766 KB.
  - If the limit is lower: two reads, or per-scenario content sets.

**Budget with sound (M5, 300 KB).**

| Item | KB |
|---|---|
| Free chip RAM | 1,430 |
| Bitmaps | -312 |
| Copper | -40 |
| HAL | -62 |
| Sound | -300 |
| **Left for stores and caches** | **716** |

- **Sound placement.** The map above reserves only 172 KB for sound. M5's other 128 KB come
  out of S2, once M6's per-area loading shrinks the resident store.
- **Caches:** 160 + 88 + 128 + 4 + 20 = 400 KB, leaving **316 KB for the packed store** of one
  area.
- **What fits:** stage 1 (269 KB) and most areas (gfx table, full2 5).
- **The largest areas do not:** $31 (403 KB), $40 (351 KB), $60 (349 KB), $61 (344 KB).
- **Levers, in M6/M7**, in this order:
  1. 16-tile store blocks (-12 %);
  2. a cell cache of 256 entries (-64 KB, at about 0.5 misses per render; section 4.4, step 1);
  3. a smaller tile cache (768 entries, -40 KB; about +25 % tile misses in the offline model);
  4. using the work-RAM tail (46.5 KB);
  5. dropping the clean background and restoring from cells (+104 KB, at about +35 % restore
     blit cost).
- **With fast RAM** (section 15) the shortage disappears.
  - With 1 MB, the image, the game's RAM and the HAL leave chip RAM: about 0.6-0.9 MB freed,
    more than the largest area's shortfall (est.).
  - With 2 MB or more, the packed stores and all other CPU-only data (about 1.3 MB) leave too.
    Chip RAM then holds only the DMA data, 728 KB plus the sound output buffers, with room for
    triple buffering and a larger tile cache.
- **Stage 4 parallax** needs its own bitmap budget (section 3.6).

**As built at M4 S9 (2026-12-04): the whole 2 MB by use.** From the records of the playable chip
build (build/perf/m4b/s9/M4_chip.json and its m2map.json; KB = 1,024 bytes). Every byte is
assigned; there is no gap.

| Use | KB | Contents |
|---|---:|---|
| The arcade's pages at their own addresses | 622 | program image 512 (its $FF fill hole $057700-$05FFFF, 34 KB, holds store region S4); work RAM 64; sprite buffer 16; VRAM 16; scroll, latch, input and palette pages 14 |
| Packed tile store | 556 (+20 in the image) | S1 192, S2 192, S3 172 (the M5 sound reserve, borrowed), S4 20 of 34: 572 KB in use, content set "m2p" (stages 1-2 up to bonus scene 1, plus the player frames: 7,519 sprite and 3,624 tilemap tiles) |
| Renderer | 764 | display bitmaps A and B 2 x 104; clean background 104; cell cache 128; sprite tile cache 160; composed-object cache 88 (with the two reserved palette lists); VRAM shadows 24; piece lists 24; playfield data 20; blank-tile flags and index 4; renderer state 4 |
| Copper | 40 | 2 display lists, 2 chain buffers |
| HAL region and status block | 62 + 4 | HAL and renderer code and tables: 44.0 KB used in the chip build, 45.8 KB in the fast build |
| **Total** | **2,048** | chip-required 728, CPU-only 1,320 |

- **Against the table above:** S1 is 192 KB, not 240: the VRAM shadows and the piece lists
  (48 KB, $0B4000-$0BFFFF) took its end. S4 is new (M4 S9, playable builds only).
- **"Free bytes" in the step reports** are the HAL region's unused part, $110000 minus
  `hal_resident_end`: 18,416 (chip build) and 16,540 (fast build) at M4 S9. At load time the
  packed head of S3 lies there; it is dead after the boot. This is the room for new resident
  code (M5's sound driver, M6's loader); beyond it the region must grow into a cache or a store.
- **The fast build** moves 168 KB to its fast block (HAL code, playfield data, renderer
  variables, the index page, work RAM, sprite buffer: `FAST_CLASSES` in `tools/build/m2.py`),
  plus, with `--fast-mmu` on the 68060, a 512 KB copy of the image mapped by the MMU. The chip
  map stays as above; the ranges it vacates are not reused yet.
- **The whole game against this map (est.).** The arcade's graphics are 28,823 unique tiles,
  1,140-1,383 KB as random-access ZX0 blocks (analysis/gfx-assets.md 0), 2-2.4 times what is
  resident now: a stock A1200 build cannot hold them, so M6's per-area loading is required. The
  memory falls in three layers: fixed (the arcade's pages, 622 KB, at the code's own
  addresses); the resident engine (renderer, copper, HAL: about 870 KB, its caches adjustable
  by the levers above); and a per-area bank for graphics and sound, 590 KB with S4's hole. With
  M5's 300 KB (the budget above) 290 KB remain for one area's graphics, against 269 KB for stage
  1 and up to 403 KB for the largest areas: the levers above decide it. How the assets are
  spread across the floppies: docs/m6-design.md (planning, collected before M6).

---------------------------------------------------------------------------------------------------

## 8. Interfaces between the parts

### 8.1 Calls

- **`r_init`** (boot, interrupts off): replaces `bg_init`.
- **`r_vertb`** (every VERTB, after the body): replaces `bg_frame`. It does:
  - the commit;
  - the fallback snapshot;
  - the overlap start;
  - long-tick handling.
- **`r_tickend`** (in `hal_tick_end`, after the tick record and the flag store, before the
  STOP wait): the snapshot and planning, then BLTEN on.
- All preserve every register.
- Label prefixes:
  - `r_` (render loop) and `bq_` (blit queue): T2;
  - `pf_` (playfield): T1;
  - `spr_` and `gfx_` (sprites, decode, caches): T3.

### 8.2 Snapshot (`r_snap`, built at the snapshot point)

| Field | Content |
|---|---|
| tag.l | ST_VBL at the snapshot (tick end of tick T: T + 1). MAME dump "vbl V" = state at IRQ V |
| tick.l | ST_TICKS at the snapshot |
| src.w | 0 = tick end, 1 = VERTB fallback |
| bgx.w, bgy.w, fgx.w, fgy.w | effective scroll, 9 bits |
| n_pieces.w, pieces.l | normalised piece list in draw order (8 bytes each: x.w, y.w, tile.w, attr.b, flags.b) |
| flags.w | list kept from the previous snapshot; mode miss (FG offset); scene-build hint |

VRAM is read in place: both layers are stable from the tick end until the next tick starts.

### 8.3 Blit queue API (T2, used by T1 and T3)

- `bq_begin(chain)` and `bq_end(swap_list, tag)`.
- `bq_copy8(src, dst, w_words, lines)`: AD over 8 interleaved plane rows.
- `bq_cell(cell_ptr, dst)`.
- `bq_object(slot, w, h, dst, shift, bank, c_src)`: the 8 per-plane blits of 4.3; c_src is
  the screen or the clean background.
- `bq_compose(tile_entry, slot_dst, slot_w)`.
- `bq_fill(...)` for the 1-word markers.
- **Direct mode.** Every call has a direct-mode implementation (CPU-driven blits, executed at
  once). The standalone test (T4) and early T1/T3 work can use it before the chain exists.

**Block order within a render:**
1. clean-background cells (T1);
2. composition into the composed cache (T3);
3. restores (T3);
4. column and cell copies into the buffer (T1);
5. object draws, HUD last (T3);
6. end and swap (T2).

### 8.4 Export (for the checkers)

**Status block layout version 3** (+$9C = 3):
- **+$10** = address of `r_export`; **+$14** = 0.
- **New fields at +$E0-+$FC:**
  - renders started and completed;
  - chain blocks executed;
  - blitter-phase CCK (last, max);
  - front-end CCK (last, max);
  - displayed tag;
  - the scheduler mode;
  - `r_mode_miss`.

**`r_export`:**
- version (3 since M3 S1);
- slots "cur" (shown) and "prev". Each slot holds:
  - tag and tick;
  - the 4 scroll words;
  - pointers to its FG and BG VRAM shadows (4 KB each);
  - its piece list (count + 8-byte entries);
  - its display list address and buffer id.
- the `pal2bank` table (`EX_PAL2BANK`). Since M3 S1 (version 3) it is cur's table and
  `EX_P2BPREV` is prev's (`r_export` copies it; the stub `r_main.s` writes the identity there too);
  before version 3 one table served both slots;
- since M3 S1 (version 2 on): `EX_ALLOC`, the allocator records (`m2check.py` `read_alloc`);
- a pointer to the stats.

**Commit** updates "prev" before "cur", as in M1, so one complete slot always matches the
screen.

---------------------------------------------------------------------------------------------------

## 9. Budget per frame and expected display rate (task item 7)

Recalibrated in step 1 (spike W, verified). The first revision of this section used a closed-form
model with assumed shares (`build/m2-proto/budget_model.py`). It is replaced by an offline model
that replays the recorded game through the renderer's planner and caches. All rates are
estimates; the counts the model rests on are exact for the model.

### 9.1 Model (`tools/analysis/m2_workload.py`, `m2_cachesim.py`, `m2_budget.py`)

**Workload** (from headless MAME captures):
- full2 (1P, all 7 stages: 199,088 tick-end snapshots), full1 (1P), the three M1 scenarios,
  and a 2P approximation: full2's P1 inputs plus the P2 helper of
  [recording-2p.md](recording-2p.md), 199,088 snapshots.
- Each capture frame becomes a tick-end snapshot with the timing of section 2.3, and the
  pieces are grouped into objects (grid rule, HUD strips; section 4.1).
- Verified: an independent extraction gives the same pieces, scroll and VRAM changes for every
  snapshot of full2, the 2P run and m1_stage1, and the M1 scenario captures equal the M1
  reference dumps at every dump point.

**Planner and caches** (`m2_cachesim.py`): every render is planned as in section 4.5 (either
planner), with column and cell copies, matching in bitmap coordinates, restores, draws, and
the three caches. It runs at fixed rates (50 to 6.25 Hz) and inside the schedule below. It is
pixel-exact (section 4.5).

**Unit costs** (the `Costs` fields; `--costs` overrides them):
- blit words: ABCD 4.05, ACD 3.0, AD 2.0 CCK of free bus capacity (step 1 measured 4.0 / 3.0 /
  2.0 per free slot);
- blitter idle 50 CCK per blit. Step 1 measured about 43 per blit for 8-plane objects with the
  low-word rule, 62 with full pointers and 40 for a 7-instruction restore or cell block
  (section 5). Between 30 and 80 the stage-1 mean rate moves by +1.0 to +1.4 % at 30 and
  -2.05 to -2.1 % at 80 (baseline and all levers; the sensitivity lines of 9.3), so by at most
  2.1 %;
- a masked HUD-strip piece 865 CCK (est.);
- CPU: front-end 15k per render (est.; chain writing alone measured 3-12k, section 4.1), tile
  decode 1k (est.), cell composition 2k (est.), fixed 2k. **Step 2 measured them on target
  (9.5; preset `--costs step2`, re-derived by `m2_budget.py fit`):** a front end of 34.5k + 391
  per piece + 5.8k per drawn object + 467 per other block (159k per render in m1_stage1
  gameplay), 2.9k per tile miss, 6.4k per composed cell.

**Schedule** (`m2_budget.py sched`; frame model 2 since T5's step-2 pass: a render's planning
gets only the CPU time the tick leaves, and only a chain already pending at the VERTB overlaps
the tick): frame by frame over a whole recording, with each frame's
measured logic tick (S = 1.075; body 0.213 CCK per arcade interrupt cycle, from M1), and a
blitter capacity of 57,850 CCK x the share of the frame the CPU leaves. Configurations:
- **baseline:** sequential, double buffering, no new logic patches;
- **overlap:** CPU 0.43x and blitter 0.79x while both run, deadline at 95 %;
- **hooks:** the upload and metasprite hooks (decision G);
- **triple:** triple buffering;
- **levers:** all three;
- **ceiling:** the blitter never waits for the CPU, with triple buffering. A bound, not a
  model of any machine, and not a model of the "all game code in fast RAM" profile of
  section 15 either. How close that profile comes to it has not been computed; T5 recomputes
  the fast-RAM profile with this model's demand in step 2 (section 10).
The model charges each render's CPU work before its blits start, so it does not overlap tile
decoding with the previous chain: conservative.

**Closed form** (`m2_budget.py table`): the p50 / p99 corner table of the first revision,
recomputed with the measured inputs.

**Correction after verification.** The hooks configuration counts the upload saving twice
(factor 0.66 on the tick plus 0.3 on the body). The consistent factors are 0.752 and 0.21.
With them the all-gameplay mean rate is 21.2 instead of 21.5 (hooks) and 27.6 instead of 27.8
(all levers). So the hooks and levers columns below are up to about 2 % optimistic; T5 fixes
the factors.

### 9.2 Model inputs: assumed before step 1, measured offline in step 1

| Input | Assumed | Step 1 (offline model, 1P unless stated) |
|---|---|---|
| Dirty skip (share of world draw words unchanged and skipped) | 20 % | 15-22 % at 50 Hz, 12-13 % at 25 Hz, 8-11 % at 16.7 Hz (minimal planner, stages 1-6) |
| Isolated share (combined restore and draw) | 50 % | 3-13 % (stage 7: 24 %) |
| HUD on scroll renders, p50 | 35k CCK | 34k (1P) / 48k (2P), with strips |
| HUD on other renders, p50 | - | 3-4k CCK |
| Renders whose buffer view moved | from the scroll share of frames | 4-16 % |
| Composed-object misses per render, 50 / 16.7 Hz | - | 0.44 / 1.16 (p99 3 / 5) |
| Tile misses per render, 50 / 16.7 Hz | - | 2.8 / 7.9 (p99 30-60) |
| Cell misses per render | 1.5-4 per second | 0.05-0.3 |
| Render demand, stages 1-6, p50 / p99 | - | 72-91k / 139-175k CCK at 50 Hz; 84-104k / 152-190k at 16.7 Hz |
| CPU per render | 15k + misses | 18-25k mean, p99 49-85k |

Demand by part, 16.7 Hz means, stage 1 / stage 5c: world draw 52.3k / 65.6k; world restore
14.9k / 17.6k; HUD 9.6k / 7.7k; playfield copies 0.6k / 0.6k; composition 4.4k / 5.1k; fixed
2k. The world draw is the largest part, which is why the opaque-bounding-box lever of 4.3
(about -14 % of it) matters. The design as first written spent about 34k on restores and
26-35k on the HUD.

### 9.3 Results, 1P (est.)

*These are step 1's rates, with the step-1 CPU costs of 9.1. Step 2 measured the CPU costs on
target and recalibrated the rates: 9.5 (about half of these). The blitter-side figures and the
ceiling column still hold.*

**Event-driven model, recommended planner** (section 4.5 planner, HUD strips), full2, 1P. Each
cell is the mean number of renders shown per second; where given, (p50 / p10) is the rate
held at least 50 % / 90 % of the time.

| Area | Baseline | Overlap | Hooks | Triple | All levers | Ceiling |
|---|---|---|---|---|---|---|
| stage 1 ($10) | 19.5 (16.7 / 12.5) | 20.8 | 21.4 | 23.3 | 28.5 (25 / 16.7) | 36.1 |
| stage 2a ($20) | 20.1 (16.7 / 10) | 21.4 | 22.0 | 24.1 | 28.7 (25 / 16.7) | 35.3 |
| stage 2c ($22) | 21.7 (16.7 / 10) | 23.0 | 23.5 | 25.3 | 29.9 (25 / 16.7) | 36.6 |
| stage 3b ($31) | 18.7 (16.7 / 10) | 20.0 | 20.9 | 22.3 | 27.5 (25 / 16.7) | 34.4 |
| stage 4a ($40), as if C8 | 18.5 (16.7 / 10) | 20.0 | 20.6 | 21.6 | 26.9 (25 / 16.7) | 34.1 |
| stage 4b ($41), as if C8 | 17.3 (16.7 / 10) | 18.4 | 18.9 | 20.4 | 24.2 (25 / 12.5) | 30.2 |
| stage 5a ($50) | 18.3 (16.7 / 8.3) | 19.8 | 20.4 | 21.6 | 26.4 (25 / 12.5) | 32.8 |
| stage 5b ($51) | 17.7 (16.7 / 8.3) | 19.2 | 19.8 | 20.7 | 25.8 (25 / 12.5) | 32.6 |
| stage 5c ($52) | 18.4 (12.5 / 7.1) | 19.9 | 20.6 | 21.3 | 26.1 (25 / 12.5) | 32.2 |
| stage 6a ($60) | 15.6 (12.5 / 8.3) | 17.4 | 17.9 | 18.1 | 23.8 (25 / 12.5) | 30.5 |
| stage 6b ($61) | 17.2 (12.5 / 8.3) | 18.8 | 19.5 | 20.0 | 25.4 (25 / 12.5) | 32.2 |
| stage 7 ($70) | 26.9 (25 / 16.7) | 27.4 | 28.2 | 32.8 | 35.7 (25 / 25) | 42.1 |
| all gameplay | 19.6 (16.7 / 10) | 20.9 | 21.5 (21.2 corrected) | 23.1 | 27.8 (25 / 16.7) (27.6 corrected) | 34.5 |
| elevators $21 / $30 (repaint per Y step) | 8.6 / 6.9 | | | | 10.7 / 9.3 | 12.7 / 11.2 |

- **Lever values** (all gameplay, against the baseline): overlap +7 %, hooks +10 % (+8 % with
  the corrected factors), triple buffering +18 %, all three +42 % (+41 %), ceiling +76 %.
- **The design as first written** (grid HUD, the first dirty rule): 10.6-16.6 renders per
  second baseline and 15.5-22.4 with all levers in stages 1-6; 14.9 and 20.4 over all
  gameplay. That is about 25-35 % below the first revision's table, which the HUD strips and
  the minimal planner recover.
- **Other recordings:** m1_stage1 21.9 baseline / 30.9 all levers / 38.1 ceiling; full1
  stage 1 20.9 / 28.9; full1 stage 2a 22.9 / 30.6.
- **Elevators:** every vertical scroll step repaints the buffer, so $21 and $30 stay slow
  even with all levers: a mean of 8.6 / 6.9 renders per second baseline (p50 6.2 / 6.2) and
  10.7 / 9.3 with all levers (p50 8.3 / 8.3); the ceiling is 12.7 / 11.2 (p50 10). The
  earlier "6-9 Hz even with all levers" holds only for the p50 rates. M7's vertical mode
  (section 3.6) is needed.
- About 4 % of renders start from the VERTB fallback snapshot.

**Closed form, recommended planner** (Hz, p50 / p99; the p99 column is the pessimistic corner
of a p99 tick with p99 demand):

| Area | Tick, k arcade cycles, p50 / p99 | Baseline | All levers |
|---|---|---|---|
| stage 1 | 63.2 / 99.8 | 16.7 / 6.2 | 34.1 / 11.9 |
| stage 3b | 71.6 / 105.9 | 16.7 / 5.6 | 28.9 / 10.3 |
| stage 4a, as if C8 | 71.1 / 95.8 | 16.7 / 6.2 | 28.4 / 11.8 |
| stage 5c | 73.4 / 129.6 | 16.7 / 4.2 | 26.0 / 8.3 |
| stage 6b | 77.1 / 126.4 | 16.7 / 4.5 | 26.2 / 8.3 |
| stage 7 | 35.8 / 50.8 | 25 / 10 | 45.0 / 16.2 |

**Sensitivity** to the estimated unit costs (mean rate, baseline / all levers, stage 1):
front-end 7k: 20.8 / 30.4; 25k: 18.0 / 26.2. Tile decode 0.5k: 20.0 / 29.1; 2k: 18.4 / 27.2.
Blitter idle 30: 19.7 / 28.9; 80: 19.1 / 27.9. Over these ranges the rate moves by at most
about 8 %.

**Other costs not in the model:** the C8V vertical modes and stage 4 parallax (simulated as if
C8), palette changes and M3 bank merging, and the M5 sound mixer (15-30 % CPU, est.; it will
cost about half of that in blitter time if it runs while the blitter runs, consequence 3 of
1.1).

### 9.4 Results, 2P (est., and measured on target in step 2)

**Data: duo1** (task D, [analysis/duo1-coverage.md](analysis/duo1-coverage.md)). The author's
2-player recording of the whole game, `rec/inp/duo1.inp` (149,002 frames; the author plays P1,
the helper bot of [recording-2p.md](recording-2p.md) plays P2). It replays exactly in MAME. Both
players are in play in 99.5 % of gameplay and in at least 97 % of every area. It replaces step
1's helper approximation (full2's P1 inputs plus the helper), which covered both players in play
in only 63 % of gameplay, 13-56 % of stages 5a, 5b and 6a, and not 6b or 7.

**Load against 1P** (full2) in stages 1-6 with both players in play (MAME counts; render figures
from the offline model at 16.7 Hz, est.):
- logic tick p50 / p99 / max 84.7k / 137.4k / 167.2k arcade cycles against 71.1k / 122.8k /
  160.8k: p99 +12 % (+16 % in 5c). No overrun in 127,160 gameplay ticks; the worst tick is 84 % of
  an arcade frame, at most 63 % of a 50 Hz frame on the A1200 (est.);
- world pieces p50 -1 to +45 % (+91 % in 4b), p99 -4 to +29 %; HUD 12 strips against 8;
- blitter demand per render +33 % at p50 (124k against 93k CCK), +19 % at p99; tile misses 16.4
  against 7.9 per render: the 2P working set does not fit the 1,024-entry tile cache.

**Measured on target (T6): `duo1_stage1`**, a replay scenario made from duo1's inputs (P1 and the
helper's P2 as the game read them, `tools/scenarios/duo1_stage1.json`; a scripted MAME run
reproduces the playback, work RAM identical at all 27 checkpoints). Stage 1 with both players
in play, vbl 4,400-12,900, emulated A1200, sequential mode (m2.md 4.1):
- **5.12 renders per second** (p50 5.6, p5 2.6), snapshot to screen p50 9 frames (p95 19);
  overlap mode 5.46 (+6.6 %, 43 deadline hits, 0 Amiga-only overruns);
- front end 328k CCK per render (p50 308k), of which tile decode 105k: 36.7 tile misses in 61.5
  accesses per render with the build's 768-entry tile cache (1P, m2_stage1_long's stage 1: 16.1
  in 34.8); blitter phase 169k; 160 pieces, 5.5 world objects and 5.8 HUD strips drawn per
  render (1P: 118, 4.1 and 3.2);
- the logic is not disturbed: lockstep 113 of 113 dumps, S median 1.077 (p05 1.016), 0 Amiga-only
  overruns; every checked frame pen-exact and MAME-exact (108 of 108; section 11).
- The model, with the build's cache sizes, gives 5.14 for the same stage (both players in play):
  0.4 % above the target.

**Display rate, stages 1-6 without the elevators, both players in play** (the offline model with
the costs measured in step 2, frame model 2, design cache sizes; mean, with p50 / p10):

| Unit costs | 2P baseline | 2P all levers | 1P baseline | 1P all levers |
|---|---|---|---|---|
| step 1 (task D's first run) | 12.1 (10 / 6.2) | 19.0 (16.7 / 10) | 18.4 | 26.7 |
| measured in step 2 (9.5; T6's final fit) | **5.0 (4.2 / 2.6)** | **6.4 (5.6 / 3.6)** | 8.3 (7.1 / 3.9) | 10.8 (10 / 5.6) |
| the same, with the build's cache sizes (768 tiles, 357 composed units) | 4.8 (4.2 / 2.6) | 6.1 (5.0 / 3.6) | 8.0 (7.1 / 3.9) | 10.4 (8.3 / 5.0) |

- 2P is 40 % below 1P at baseline (step-1 costs: 34 %): 2P renders have more pieces and more
  than twice the tile misses (on target 36.7 against 16.1 per render in stage 1), and both cost
  CPU time on the critical path (9.5). On target 2P stage 1 runs at 5.1 against 8.1 (37 % below). Task D's
  per-area means (its revision with T6's first fit, within 4 % of these): 4.2 (6a) to 5.3 (5c),
  stage 7 7.3 at baseline; all levers 5.5 (4b, 6a) to 6.7 (3b, 5c, 6b).
- **Levers in 2P** (step-2 costs, frame model 2): overlap +6 %, hooks +16 %, triple buffering
  +5 %, all three +29 % (1P: +4 %, +11 %, +11 %, +30 %); on target overlap gave +6.6 % in 2P
  and +4.6 % in 1P. A 2,048-entry tile cache +11 % (1P +7 %; task D), at +160 KB of chip
  RAM; the build's cache sizes (768 tile entries, a 357-unit composed cache) cost 4-5 %
  against the design's (1,024 entries, 88 KB), 1P and 2P (the CPU-only region for T3's data
  that would restore them is open, m2.md 8).
- With fast RAM (all game code and data, no time slicing, triple buffering) the model gives
  13.1 in 2P and 19.8 in 1P (stages 1-6; over all gameplay 13.6 and 20.7).
- Closed-form corners (step-1 costs): 3.1-4.5 Hz baseline and 6.2-8.4 Hz with all levers in
  stages 1-6 (1P 4.2-6.2 and 8.3-11.9). Their tick filter is wider than the rate table's: ticks
  with both players **in the game**, which includes a player's continue countdown, not only
  both **in play** (duo1-coverage.md 7.3).
- The helper approximation was close in stage 5 but too optimistic in stage 1 (4 % below 1P;
  duo1 32 %): the helper run replayed full2's 1-player inputs.
- These figures feed risk R7 (13.3). P2 is the helper bot, not a person.

### 9.5 Step 2: measured on target, and the model recalibrated (T6)

All Amiga figures are emulated (PUAE, cycle-exact A1200, chip RAM only), with the integrated M2
build in sequential mode (the baseline) unless a row says overlap; m2.md has the method and every
run. The renderer modules time their parts with the render's CPU clock `r_cpu` (m2api.i, T6), so
a planning that a tick suspended does not count that tick.

**Measured display rate and cost per render** (timing replay builds, gameplay windows):

| Scenario (window) | Renders per s, mean (p50 / p5) | Snapshot to screen, p50 (p95) | Front-end CPU per render, mean (p50) | Blitter phase per render, mean | Chain blocks per render | S median (p05) |
|---|---|---|---|---|---|---|
| m1_stage1 (vbl 760-4,360) | 9.36 (10 / 6.2) | 5 (8) frames | 159k (139k) CCK | 129k CCK | 98 | 1.054 (1.007) |
| m2_stage1_long stage-1 play (549-11,100) | 8.07 (8.3 / 4.5) | 6 (11) | 198k (185k) | 126k | 107 | 1.076 (1.009) |
| duo1_stage1, 2P, both players in play (4,400-12,900) | 5.12 (5.6 / 2.6) | 9 (19) | 328k (308k) | 169k | 197 | 1.077 (1.016) |
| m1_attract, start screen (10-1,800) | 24.6 (25 / 25) | 2 (2) | 97k (101k) | 42k | 6 | - |
| m1_stage1, overlap mode | 9.79 (+4.6 %) | 5 (8) | | | | 1.026 (0.462) |
| m2_stage1_long, overlap mode | 8.44 (+4.6 %) | 6 (11) | | | | 1.048 (0.474) |
| duo1_stage1, overlap mode | 5.46 (+6.6 %) | 9 (17) | | | | 1.051 (0.486) |

T7's re-run (m2.md 7.1) reproduced every row bit for bit except m1_stage1's overlap row (T6:
9.75, +4.2 %, p05 0.463): its tile store grew, so the replay build starts the game 4 frames later
at another beam position, which moves the overlapped ticks; its sequential rows did not change.

The front end is the planning of a render, from the snapshot to `bq_submit` (`RL_FECCK`,
every segment of a suspended planning, nested interrupts included). In sequential mode it runs
while the blitter is idle, so a render costs its front end plus its blits: about (159k + 129k) /
(0.74 x 71,051) = 5.5 frames, 9.2 renders per second (est.; measured 9.4).

**Where the front-end time goes**, mean per render (a diagnostic build that times each call
with `r_cpu`, suspension on; `build/m2/t6/r3/diag/`; m2.md 4.3):

| Call | m1_stage1 | m2_stage1_long | Owner |
|---|---|---|---|
| `spr_snap`: the record list and the sprite buffer (111 / 118 pieces) | 14.9k | 16.1k | T3 |
| `pf_snap`: VRAM shadows | 11.2k | 11.2k | T1 |
| `pf_prepare`: window diff, clean-background cells (cell compose 4.1k / 4.7k) | 15.1k | 16.1k | T1 |
| `spr_prepare`: group, match, plan, caches, tile decode (19.1k / 46.4k), composition and restore blocks | 98.6k | 135.8k | T3, T2 (blocks) |
| `pf_emit`: column and cell copies | 0.5k | 0.5k | T1 |
| `spr_emit`: draw blocks of 7.7 / 7.3 objects (world and HUD) | 17.2k | 17.7k | T3, T2 (blocks) |
| display list, end, submit | 1.5k | 1.5k | T1, T2 |
| **total** | **159.1k** (`RL_FECCK` 160.8k) | **198.8k** (200.6k) | |

The design assumed 15k for all of it, plus 1k per decoded tile and 2k per composed cell. The
standalone measurements of step 2 had already found the parts larger (T3: sprite front end 43k
at p50 without chain writing, decode 2.2k per tile; T1: playfield 17k; T2: 950-1,040 CCK per
object written). T3 explained why `spr_prepare` is about twice its standalone figure in the game
(spr-renderer.md 8.5): it is the planner (group, plan, caches: about 44k) plus the decode, the
CPU composition (3k) and the writing of the composition and restore blocks (21k: about 520 CCK
per `bq_compose` call, 1,190 per restore), which the standalone figure left out; and at the
game's cadence more objects change between two renders into the same buffer, so the cache pass
costs about three times as much as at 50 Hz.

**Unit costs for the model** (the preset `--costs step2`, `m2_budget.py fit` over 2,410 shown
gameplay renders of both stage-1 scenarios, `build/m2/t6/r3/model/costs_r3.json`; R² 0.895, 90 %
of the residuals within 22k): `RL_FECCK` minus decode and cell compose = front_end_cpu 34,460 +
fe_per_piece 391 per piece + chain_obj_cpu 5,795 per drawn object (world or HUD strip) +
chain_block_cpu 467 per other block; tile_decode_cpu 2,854 per tile miss and cell_compose_cpu
6,387 per cell miss (sums of `RL_DECCCK` and `RL_CELLCCK` over the misses). The blitter costs of
9.1 stay. T6's first fit (46,617 + 298 + 5,280 + 349; decode 3,740, cell 8,117) timed decode and
compose with `r_now`, which counted the ticks that ran while a planning was suspended (T3's
finding); the per-render totals of the two fits agree.

**The model against the target**, m1_stage1 gameplay, the same 675 renders (`m2run.py plan`:
RenderSim planning the same snapshots in the same order, with the payload's cache sizes: 768
tile entries, a 357-unit composed cache, 512 cells; spr-renderer.md 7). Means per render:

| | Model | Target |
|---|---|---|
| world objects / drawn | 4.27 / 3.68 | 4.27 / 3.68 (equal in 675 of 675 renders) |
| HUD strips drawn | 3.97 | 3.97 (675 of 675) |
| world draw, word columns x lines | 1,634 | 1,605 |
| HUD draw, word columns x lines | 389 | 382 |
| composed-cache accesses / misses | 6.58 / 1.72 | 6.58 / 1.69 (misses equal in 549) |
| tile-cache accesses / misses | 29.1 / 6.77 | 28.5 / 6.79 (misses equal in 665) |
| cell accesses / misses | 1.38 / 0.61 | 1.46 / 0.64 |
| columns / cell copies into the buffer | 0.16 / 0.39 | 0.16 / 0.39 (675 of 675) |
| blitter demand (free-slot CCK) | 84.7k | 79.0k (est., the target's blit words at the model's costs) |
| blitter phase, wall clock | - | 128.6k |
| front-end CPU | 163.9k (fitted costs) | 158.8k |

- The planner and the caches behave as modelled. The blitter's wall-clock phase is about 1.5x
  the free-slot demand: the display takes about 19 % of the bus slots (57,850 of 71,051 CCK free,
  1.1), and a chain that ends mid-frame leaves the rest of that frame's blitter phase idle,
  because the next render cannot start before the swap (2.2; est.).
- **The schedule model now matches the target.** With the build's cache sizes it gives 9.44
  renders per second for m1_stage1 (measured 9.36, +0.9 %), 9.91 with overlap (9.79, +1.2 %), and
  5.14 for duo1's stage 1 with both players in play (measured 5.12, +0.4 %). With the design's
  cache sizes: 9.93 and 10.36 (m1_stage1), 5.38 (duo1 stage 1).

**Recalibrated rates** (est.; full2 1P and duo1 2P, recommended planner, the costs above, frame
model 2, the design's cache sizes; mean, p50 / p10):

| Area | Baseline | Overlap | Hooks | Triple | All levers | Ceiling |
|---|---|---|---|---|---|---|
| stage 1 ($10) | 8.7 (8.3 / 5.0) | 9.1 | 9.7 | 9.7 | 11.3 (10 / 6.2) | 36.2 |
| stage 2a ($20) | 9.3 (8.3 / 4.2) | 9.7 | 10.2 | 10.5 | 12.1 | 35.5 |
| stage 2c ($22) | 9.9 (8.3 / 4.5) | 10.3 | 10.8 | 11.4 | 12.9 | 36.7 |
| stage 3b ($31) | 8.6 (7.1 / 3.9) | 9.0 | 9.5 | 9.5 | 11.2 | 34.5 |
| stage 4a ($40), as if C8 | 8.3 (7.1 / 4.5) | 8.7 | 9.3 | 9.1 | 10.7 | 34.3 |
| stage 4b ($41), as if C8 | 7.7 (8.3 / 4.5) | 8.0 | 8.3 | 8.5 | 9.5 | 30.5 |
| stage 5a ($50) | 8.5 (6.2 / 3.9) | 8.8 | 9.4 | 9.5 | 11.1 | 33.0 |
| stage 5b ($51) | 7.7 (6.2 / 3.6) | 8.1 | 8.7 | 8.6 | 10.1 | 32.8 |
| stage 5c ($52) | 8.3 (6.2 / 3.1) | 8.7 | 9.3 | 9.4 | 11.0 | 32.3 |
| stage 6a ($60) | 7.0 (6.2 / 3.6) | 7.5 | 8.1 | 7.6 | 9.3 (8.3 / 5.0) | 30.7 |
| stage 6b ($61) | 7.4 (6.2 / 3.6) | 7.8 | 8.4 | 8.1 | 9.7 | 32.4 |
| stage 7 ($70) | 12.2 (10 / 7.1) | 12.4 | 12.9 | 14.2 | 15.5 (12.5 / 8.3) | 42.3 |
| elevators $21 / $30 | 3.5 / 3.0 | 3.6 / 3.2 | 3.8 / 3.4 | 3.5 / 3.1 | 4.1 / 3.7 | 12.8 / 11.4 |
| all gameplay | **8.8 (7.1 / 4.2)** | 9.2 | 9.7 | 9.9 | **11.4 (10 / 5.6)** | 34.6 |
| all gameplay, the build's cache sizes | 8.5 (7.1 / 3.9) | | | | 10.9 (10 / 5.0) | |
| 2P duo1, stages 1-6, both in play | **5.0 (4.2 / 2.6)** | 5.3 | 5.8 | 5.2 | **6.4 (5.6 / 3.6)** | 26.0 |
| 2P, the build's cache sizes | 4.8 (4.2 / 2.6) | | | | 6.1 (5.0 / 3.6) | |
| fast RAM, all in fast, no slicing (section 15) | 1P all gameplay: double buffering 17.3, triple 20.7; 2P: 11.7 / 13.6 | | | | | |

- Lever values (all gameplay): overlap +3.8 %, hooks +9.9 %, triple +12 %, all three +29 %; the
  ceiling is unchanged because the blitter demand model held. Overlap is worth less than in step
  1 (+7 %), and on target it measured +4.6 % to +6.6 %, because a CPU-bound render gains little
  from blitter time beside the tick; triple buffering likewise (step 1: +18 %).
- The previous revision of this table (T6's first fit under frame model 1) gave 8.7 / 9.8 / 9.6
  / 9.7 / 12.1 for all gameplay: frame model 1 made overlap and the levers optimistic (T5).
- **What would raise the rate most** is the front-end CPU (13.3 R1): the measured split above
  shows the sprite planner as the largest part, and in 2P the tile decode (105k per render with
  the build's 768 tile entries). Levers, est.: the upload hook (no 1,024-entry parse; remark of
  2026-11-22: not by the hook alone, because other game routines write sprite entries 50-349,
  so it needs dirty flags on the fixed-entry writers; both were built in step 4 of performance
  item 2, as marks: perf2.md 7.3 and 7.4), skipping
  the planning when the snapshot equals the previous one (the start screen costs 101k per render
  for an unchanged picture), reusing the grouping of unchanged runs, a leaner match and cache
  pass, the CPU-only region that restores 1,024 tile entries and the 88 KB composed cache (T3's
  request; +4-5 % in the model), `bq_objects` and a per-object compose call (one
  call per object, so the writer loop fits the 68020's 256-byte instruction cache; T2),
  `PF_SHADOW = 2` (-3.8k), and fast RAM.

-----

## 10. What must be measured early in M2

Status after step 1 (2026-11-20) and step 2 (2026-11-21, last column). "Measured" = emulated
(PUAE) or offline model; step 1's figures were verified independently. Only the rows that name
the author's test-disk runs come from real hardware. Details: section 1.3,
[m2-step1.md](m2-step1.md) and [m2.md](m2.md).

| # | Measurement | Was assumed | Status after step 1 | Step 2 (on target, emulated unless stated) |
|---|---|---|---|---|
| 1 | FMODE 3 display with shear, all 64 fine positions, pen-exact; both scroll directions; slack reset | unverified picture | **Measured:** pen-exact in 1,418 + 1,825 frames; registers and formulas in 3.2; slack range [-32,767, +32,832] | **Measured:** T1's pf.s pen-exact in pftest (3,114 + 922 frames, all 64 positions, both slack ends, 3 rebases); the integrated build pen-exact in 641 of 641 checked game frames (1P and 2P) and 2,821 + 2,828 standalone frames (m2.md 2). Real hardware: not yet looked at by eye |
| 2 | BLTEN pause and resume of a blit in flight, on PUAE | to verify | **Measured:** exact in every test (about 66,000 + 11,484 runs, 480 trials on each of 8 models) | **Measured on real hardware** (the author's test-disk runs): 480 of 480 trials on a stock A1200, an A1200 + TF1260, an A500 and an A500 + Classic 520 (m2.md 5). 2026-11-25: the product's BLTEN schedule nevertheless displaced blits on the A1200 + TF1260 and was replaced (perf4.md 11.9) |
| 3 | Front-end CPU per render on m1_stage1 (parse, group, plan, chain build) | 15k CCK | **Partly:** chain writing measured, 402-536 CCK per object (3.2-6.4k per render at p50, est.); the rest is open. The 15k is at risk | **Measured: 159k mean, 139k p50** in m1_stage1 gameplay (198k / 185k in m2_stage1_long; 328k / 308k in 2P stage 1); split by call in 9.5: the sprite planner (`spr_prepare`) 99k, the snapshots 26k, the playfield planning 15k, the object draw blocks 17k |
| 4 | Tile decode + c2p + mask per tile; cell compose per cell | 1k / 2k CCK | **Open.** The offline model shows a decode burst of 50-60 tiles at p99 render starts | **Measured:** standalone 2.2k per tile (4.2k while an ABCD blit runs; T3), cell merge 424 CCK (T1; first run 440); **in the game 2.85k per tile miss and 6.4k per composed cell** (two decodes each), timed with the render's CPU clock `r_cpu` (9.5) |
| 5 | Composed-object and tile cache misses per render | sizing 88 KB / 1,024 entries | **Measured offline:** composed 0.44 / 1.16, tiles 2.8 / 7.9 per render at 50 / 16.7 Hz; cells 0.05-0.3. Sizes confirmed (4.2, 4.4) | **Measured:** equal to the model on the same snapshots with the payload's cache sizes (768 tile entries and a 357-unit composed cache since T3's placement): tile misses 6.79 against 6.77 per render, composed 1.69 / 1.72, cells 0.64 / 0.61 (m1_stage1, about 9 Hz). In 2P stage 1: 36.7 tile misses in 61.5 accesses per render (the 768 entries are too few there) |
| 6 | Dirty-skip share and isolated-object share, offline | 20 % / 50 % | **Measured offline:** skip 8-22 % depending on rate, isolated 3-13 %; the planner of 4.5 changed as a result | **Measured:** the dirty set equals the model's: drawn objects equal in 675 of 675 renders, world draw 1,605 against 1,634 word columns x lines per render. The isolated share is not exported per render on target (T3's standalone test checks it against the model) |
| 7 | Per-blit idle of the real block format; chain CPU write cost | 50 / 30-40 CCK | **Measured:** idle 5.09 x instructions + 4.37 CCK (about 340-350 per object); writing 39 CCK per 13-instruction block with template long writes | **Measured** (T2, blittest E5/E7): idle 24-40 CCK per block, 2,003-2,083 CCK per object on the copper blits included; the real writer 950-1,040 CCK per object (1,950-2,030 while a blit runs); in the game the draw blocks cost 2.2k per drawn object (`spr_emit`) |
| 8 | HUD redraw cost on scroll renders | 35k CCK | **Measured offline:** 60k (1P, grid rule) -> 34k with masked strips; 48k in 2P | **Measured** (T3): 8 strips, 6,208 + 3,744 plane-words on stage-1 scroll renders, priced 33.5k by the model; in the game (all renders) 4.0 strips drawn per render, HUD draw + restore about 14k CCK per render (est. from the words); 5.8 strips in 2P |
| 9 | Overlap mode: gain, deadline misses, S | +25-35 % capacity | **Open.** Modelled only: +7 % mean display rate (9.3); with fast RAM the factors change (section 15) | **Measured with the real renderer:** +4.6 % renders in m1_stage1 (T7's re-run; T6: +4.2 %), +4.6 % in m2_stage1_long, +6.6 % in 2P stage 1; deadline hits in the gameplay windows 0 / 0 / 43, 0 Amiga-only overruns; S median 1.026 / 1.048 / 1.051 (overlapped ticks p05 0.46-0.49). T2's synthetic chains: +6-13 %. The recalibrated model: +3.8 % (9.5) |

**Open items of step 1: step-2 results.**

| Item | Step-2 result | Owner |
|---|---|---|
| Tile decode + c2p + mask; cell compose (item 4) | Done: standalone microbenchmarks, then in place (item 4); plugged into the model (9.5) | T3, T1, T6 |
| The planner's own CPU cost (item 3) | Done: T3 43k p50 standalone; the whole front end 159k in the game (9.5) | T3, T6 |
| Overlap mode (item 9) | Done: item 9 | T2, T6 |
| The display header with M3 palette loads | Done: 256 colours take 1,067 CCK = 4.70 lines of copper time (T1; first run 1,065); the display list with them is 1,184 bytes, more than the 1 KB lists of the map (open for M3); the shown-buffer margin with the final list is at least 18 / 20 CCK, unchanged by the loads in T1's bench (T2 had reported 2 CCK less) | T1, T2 |
| The fast-RAM display rate | Done: 31.6 renders per second with the step-1 CPU costs (T5, frame model 2); 20.7 with the costs measured in step 2 (9.5) | T5, T6 |
| 2P on a real recording: duo1 | Done: 9.4 and R7 (task D); and on target, 2P stage 1 at 5.12 renders per second (9.4) | task D, T6 |

**S under blitter load** (section 1.1) is the number the design hinges on. Step 1 built the
real-hardware check: the hardware test disk measures the same CPU/blitter interplay with a
synthetic workload that tracks the game within about 2 % on the emulator
([hwtest.md](hwtest.md); risk R6). The author's runs (m2.md 5) confirm it: a stock A1200's CPU
runs at 0.49x under blits (emulated 0.44x).

-----

## 11. Verification plan (task item 9)

**Tools (T4).**
- **`tools/build/m2run.py`:** the successor of `m1run.py`, with `run`, `lockstep`, `speed`,
  `budget` and `irqpts` unchanged in behaviour, plus:
  - **`m2check`:** checks each dumped screenshot (as M1 bgcheck) two ways:
    - **(a) renderer self-check:** the screenshot against `ref_render` of the export slot
      "cur" or "prev". The comparison is in (bank, pen), through the debug palette.
    - **(b) MAME check:** for a displayed tag V, the reference is
      `R(V)` = `ref_render` of:
      - VRAM from MAME dump V;
      - sprite RAM from dump V with entries 50-349 taken from dump V+1;
      - scroll from dump V+1's register shadow, with BG = (reg2 + 7, reg3 + 4) and FG =
        (reg0 + 3, reg1 + 4), i.e. no FG lag.
      It compares (palette & 15, pen) of the winning layer. Dumps V and V+1 must both exist,
      so scenarios dump in pairs or in dense windows.
  - **`rate`:** display rate, displayed-tag lag, and CPU and blitter phase per frame, from the
    frame log.
- **`tools/amiga/m2check.py`:** the checker library and CLI (successor of `bgcheck.py`).
- **Standalone renderer test:** `src/test/m2test.s` and `tools/amiga/m2test.py`, like M1's
  bgtest.
  - It replays captured states (MAME `video_capture` streams and m1 reference dumps, data
    under build/ only) into the renderer, without the game.
  - It covers synthetic sweeps:
    - an object at all 16 shifts and at the window edges;
    - flips;
    - overlaps and clusters;
    - HUD changes while scrolling;
    - columns on both sides;
    - the slack reset;
    - a scene build.
  - It checks every frame.
- **Scenarios:** `tools/scenarios/m2_*.json`.
  - The three M1 scenarios.
  - `m2_stage1_long`: stage 1 to the boss and the 1P bonus scene.
  - `m2_attract_pics`: title and profile pictures, wipes.
  - `duo1_stage1` (T6): the inputs of the 2P recording duo1 to the end of stage 1, both
    players in play from vbl 4,313 (9.4).
- **Reused from step 1:**
  - **Screenshot geometry** (measured, emu.py frames of 360 x 287): window pixel (0,0) with
    DIWSTRT $3481 is at frame pixel (20,26); frame column c = DIW horizontal position $6D + c;
    frame row r = beam line r + 26; from about column 345 on, a row shows the first colour
    clocks of the next line.
  - **Frame-number stripe:** a test build writes COLOR00 = VERTB count & $FFF in the top
    border, so every screenshot identifies its frame exactly, which turns "first shown in
    frame N" into an exact check (`pftest.py`).
  - **Reference plan:** `m2_cachesim.RenderSim` with a trace gives each render's operations
    (buffer, cell and column copies, restores, draws) for the same snapshots, to compare with
    the on-target chain and miss counts. `m2run budget` reports the per-render parts in the
    model's fields so section 9 can be re-fitted directly.
  - **Blitter model:** `blittest.py`'s Python `Blitter` (minterms, shifts, masks, modulos,
    the BLTBDAT write-time shift) and `assign_masks`, for chain-level checks.
  - **Regression tests:** `pftest.py run` (display), `blittest.py` (chain engine), and the
    hardware test disk's emulated baseline (`hwtest.py run`) after any change to the HAL's
    CPU or cache code.
- **Fast-RAM builds** (after M2, section 15) are accepted only by replay sync plus a full state
  compare plus a poison write check, never by replay sync alone.

**Acceptance criteria.**
1. **Lockstep unchanged:** every dump of m1_attract, m1_demo, m1_stage1 and the M2 scenarios
   equals MAME. The renderer does not disturb the game.
2. **Renderer pen-exact:** 0 mismatching pixels against the export slot in every checked frame.
   - At least 300 frames covering the start screen, attract pictures and the demo fight, the
     map, a wipe, stage-1 scrolling with the HUD, and the 1P bonus scene.
   - Plus every frame of the standalone test.
3. **MAME-exact with the defined latency:** for every checked frame whose displayed tag V has
   dumps V and V+1, the screenshot equals R(V) (0 mismatches).
   - In frames where the render finishes in its own frame, the displayed tag of the interval
     [V, V+1) is V. The lag histogram is reported.
4. **No disturbance of the logic:**
   - **sequential mode:** gameplay S >= 1.05 (display only: 1.075), and no Amiga-only
     overrun (status +$7C counts only replay bodies);
   - **overlap mode:** S, deadline misses and overruns are reported.
   - *M2 result:* met in the gameplay windows. Outside them every scenario has Amiga-only
     overruns (4-21 per run, at boot, scene builds and scripted waits; [m2.md](m2.md) 2.4), so
     the overrun clause holds for gameplay only.
5. **Budgets reported** per scenario: display rate p50/p5; render cost by part (cells,
   columns, restores, objects, HUD, composition); front-end CPU; cache misses. They are
   compared with the offline model's figures for the same scenario (m1_stage1 has both), and
   section 9 is recalibrated with them.
6. **Build and map checks pass;** the playable build boots and runs stage 1 in the emulator.

**R(V) as refined in step 2** (T4, m2-reference.md 2.3; the checker's defaults): entries 50-349
are body V's upload applied to dump V's sprite RAM, from dump V's record list (the `records`
rule, the default since T6), or dump V as it is where the list-ready flag (work RAM $1C019E bit
0) is clear in dump V (the tick wrote them directly); the BG scroll is MAME's latch of dump
V + 1, and where the tick wrote the scroll registers the FG comes from dump V's shadow. Vref =
tag for a tick-end snapshot and tag - 1 for a VERTB fallback. Until T6 the default list rule was
`flag` (dump V + 1 where the flag is set in dumps V and V + 1); against MAME's write log it is
wrong in 22 of 31,928 capture frames, `records` in none (T4). The optional scroll rule `log`
(body V's registers from the write log) is exact where two ticks in a row wrote the scroll
registers.

**R(V) checked on MAME data alone** (`m2check.py rvcheck`, T4): its truth is MAME's write log
(`m2run.py ref --capture`: body and tick writes told apart by the CPU's interrupt mask), its
frame classes come from MAME data only, and `--plant all` checks that 13 planted mapping faults
fail while the clean run passes.

**Step-2 results (T6, re-run by T7 with the same outcome; all emulated; m2.md 2):**
1. Lockstep: m1_attract 20/20, m1_demo 34/34, m1_stage1 29/29, m2_attract_pics 269/269,
   m2_stage1_long 206/206, and the 2P scenario duo1_stage1 113/113 dumps equal (671 of 671);
   m1_stage1 also 29/29 on the emulated 68030, 68040, 68060 and EC060 models.
2. Pen-exact: 641 of 641 checked game frames (start screen, attract pictures, demo fight, map,
   wipes, stage-1 scrolling with the HUD, boss, 1P bonus scene, 2P stage 1) and 2,821 + 2,828
   checked frames of the standalone test with the real modules (tick nested and not); 0 frames
   showing a render that is in no export slot after the first commit.
3. MAME-exact with the defined latency: 641 of 641 (dump pairs for 374, the scenarios' capture
   streams for 267). Snapshot to screen p50 2 frames where the render keeps up (start screen), 5-6
   in 1P stage-1 play, 9 in 2P. rvcheck: the clean run passes on all six references (1,033 dump
   pairs; 44,927 capture frames with `records` and `log`), and 73 of 73 planted faults that change
   R(V) fail.
4. Sequential mode: gameplay S median 1.054 (m1_stage1), 1.076 (m2_stage1_long) and 1.077 (2P),
   0 Amiga-only overruns in all three; overlap mode: 0 / 0 / 43 deadline hits in the windows
   (whole runs 1 / 0 / 43), 0 Amiga-only overruns, S medians 1.026 / 1.048 / 1.051. Outside gameplay 21 and 13 Amiga-only overruns
   in the attract and demo sequences, and 4-14 in each other scenario at boot and at the start,
   map and wipe scene builds; all at scene builds and scripted waits (m2.md 2.4, 8).
5. Reported in 9.5; section 9 is recalibrated; the model is within 2 % of the target.
6. Map checks and selftest pass; all 13 ADFs (playable, exact and timing for six scenarios)
   build with the store verified; the playable build boots and runs stage 1 with a scripted
   joystick (emulated). Since T7, `tools/amiga/m2play.py` plays the playable build through stage
   1 to the game over and the name entry: 0 tiles missing from the store (`RT_DECMISS` 0, 1,856
   scanned frames), every checked frame after the start pen-exact; the build before T7 fails it
   (32 frames with 3 missing letters, as the final verification found).

-----

## 12. Work breakdown (task item 10)

Five tasks can start in parallel. The interfaces are the ones in sections 7 and 8; T2 owns
`hal.s`. Each task writes its own short component doc, as M1 did with bg-renderer.md.

**What step 1 changed in this breakdown:**
- the spike test programs become acceptance and regression tests: `pftest` for T1, `blittest`
  for T2, and the hardware test disk for the real-hardware checks (R6);
- T2 integrates `src/hal/cpu.s` (the CPU detection and cache setup for 68020-68060);
- `tools/analysis/m2_workload.py`, `m2_cachesim.py` and `m2_budget.py` already exist; T5
  extends them instead of writing them;
- the design changes of sections 3-5 (registers and formulas, debug palette, HUD strips, the
  minimal planner, the chain rules) are part of the tasks below;
- a fast-RAM profile follows the M2 baseline (section 15), so T2 and T5 keep the game's
  addresses and the CPU-only data relocatable;
- the measure-first items still open have owners (section 10): tile decode + c2p (T3) and
  cell compose (T1), each with a standalone microbenchmark first; the planner's own CPU cost
  (T3); the overlap mode with real chains and the CIA-B deadline (T2); the display header with
  M3 palette loads and its effect on the shown-buffer margin (T1 and T2); the fast-RAM
  recompute (T5); the duo1 recording (task D, below).

**T1 Playfield.**
- **Owns:** `src/hal/pf.s`, `docs/pf-renderer.md`.
- **Builds:**
  - the display header contents, with the registers and formulas of 3.2 (tested in step 1);
  - the shear bitmaps, their slack range and the rebase rule (origin = WX & -16);
  - the clean background;
  - the cell cache and composite cells;
  - the window diff and the dirty-cell bitmaps;
  - column streaming in both directions, with the mod-24 column bookkeeping of 3.2 and buffers
    kept exact over whole word columns;
  - the FG offset handling of 3.4;
  - VRAM shadows and the export of them;
  - the $RGF debug palette with BRDRBLNK (3.3).
- **Uses:** `gfx_decode` (T3) and `bq_*` (T2). Stub both with direct mode.
- **Reuses:** `src/test/pftest.s` and `tools/amiga/pftest.py` (spike D): the schedule and
  state model, the frame-number stripe, the screenshot geometry and `fit_model`, which
  diagnoses a wrong fetch from a screenshot. Before relying on its exit code, add the global
  checks the verifier found missing (shown bit, never-shown states, run completion, states
  outside the captured frames) and one planted fault in the payload itself.
- **Accept:**
  - measurement 1 of section 10 re-run with T1's own display code (`pftest`-style, all 64
    fine positions, both directions, both slack ends);
  - standalone-test frames without sprites pen-exact (scroll sweeps and scene builds,
    including M1's bgtest snapshots, re-run at 8 planes);
  - cell compose cost measured (section 10, item 4): a standalone microbenchmark first, then
    in place;
  - with T2: a display header with M3 palette loads built and measured, and the shown-buffer
    margin checked with it (section 10).

**T2 Blit engine, scheduler, HAL.**
- **Owns:** `src/hal/blit.s`, `src/hal/r_main.s`, `src/hal/hal.s` (changes), `src/hal/cpu.s`,
  `src/boot/boot.s` (the 68040/68060 change below), `docs/hal.md` (update).
- **Builds:**
  - the chain format and builder API, with direct mode. **Port from `src/test/blittest.s`:**
    `build_chain` (block order with BLTCON1 before BLTBDAT), the template block writers
    (`tb_plane`, `tb_lo`, `tb_restore`), an object writer in the style of `tw2_obj`, and the
    display-list form;
  - the low-word pointer rule (section 5);
  - display lists, the self-swap with its line-312 deadline, and the shown-buffer bit (2.4:
    RBF or SOFT, re-checked);
  - BLTEN pause and resume (remark of 2026-11-25: the product's display list no longer clears
    BLTEN, its first move carries data 0, perf4.md 11.9); direct-mode helpers that set BLTEN
    themselves;
  - STOP in `hal_tick_end`;
  - `r_vertb` and `r_tickend`: commit keyed on the shown-buffer bit, `r_done` compared with
    the expected tag, fallback snapshot, long ticks;
  - double beam reads everywhere, including the three single reads left in `hal.s`;
  - the overlap mode with the CIA-B deadline, its two factors taken from a profile value;
  - status block v3;
  - IRQ_TIMEOUT raised for slowed replay builds (100 -> 20,000, as in the prototype). This also
    covers the emulated 68040/68060, where `cpu_flush` pushed a breakpoint-heavy stretch of
    m1_stage1 just past 100 frames (hwtest.md 6.2);
  - **`cpu.s` integration** (hwtest.md 6.3): `cpu_detect` and `cpu_setup(CPUF_SUPER)` before
    the unpacking (so it runs with the instruction cache on; T2's step-2 resume), `cpu_flush`
    after it; `hal_icflush` = `cpu_flush`; 68040 format 7 and 68060
    format 4 fault addresses in `hal_exc`. Any new probe in `cpu.s` is preceded by
    `bsr cpu_arm`;
  - **`boot.s`:** on a 68040/68060 (AttnFlags bit 3), CPUSHA BC and then CACR = 0 instead of
    $0809 (today $0809 turns every cache off there, without a push);
  - **fast-RAM readiness** (section 15): GAME_WRAM, SPRBUF, GAME_RESET, GAME_VBLANK and the
    image base become build symbols from `m2map.i`; the boot code walks exec's memory list and
    records the fast-RAM ranges in the status block (M2 does not use them).
- **Reuses:** `blittest.py` as the regression test of the chain engine (26 jobs, about a
  minute). Its Python `Blitter` model, `assign_masks`, `tw_chain` and `csum` serve T4 too.
- **Accept:**
  - measurements 7 (T2's real writer, with the spike's T5/T6 harness pattern: write, compare
    with a mirror, run on the copper, compare with the model) and 9 (the overlap mode with
    real chains and the CIA-B deadline: gain, deadline misses, S), after the baseline;
  - the shown-buffer margin measured with the final display list (MOVE INTREQ second, 2.4)
    and, with T1, with a header that carries M3 palette loads;
  - `blittest.py` passes against the ported engine (mixed chains with pauses and restarts at
    every gap);
  - lockstep unchanged with a dummy renderer, on m1_attract, m1_demo and m1_stage1; with
    `cpu.s` also on the emulated 68030/68040/68060 models (function only).

**T3 Sprites and caches.**
- **Owns:** `src/hal/spr.s`, `src/hal/gfx.s`, `docs/spr-renderer.md`.
- **Builds:**
  - the record and buffer front-end, normalisation and grouping, with the HUD-strip rule
    (3.5, 4.1);
  - signatures, with hit verification (4.1);
  - the ZX0 decoder and c2p with flip and mask (`gfx_decode`, shared with T1), with the
    decodes planned to overlap the previous chain (4.2);
  - the tile cache and composed cache;
  - the minimal planner of 4.5 with its correctness rules; it tracks the blitter register
    state across all block types (restore, cell, compose and draw blocks), not only between
    draws;
  - the HUD rules;
  - the piece-list export;
  - optional: the opaque-bounding-box lever (4.3).
- **Code rules** for the CPU side: section 4.1 (hot loops under 256 bytes, values in
  registers, passes over the object list).
- **First:** confirm the record layout and timing against lockstep dumps (records of tick T =
  entries 50+ of dump T+2).
- **Accept:**
  - standalone-test frames with sprites pen-exact (all synthetic sweeps, attract pictures,
    stage-1 captures);
  - the on-target plans and misses match `m2_cachesim.RenderSim`'s plan for the same
    snapshots;
  - measurements 3 (the planner's own CPU cost: parse, group, plan), 4 (tile decode + c2p +
    mask, with a standalone microbenchmark before the in-place measurement) and 8, on target.

**T4 Verification tools.**
- **Owns:** `tools/build/m2run.py`, `tools/amiga/m2check.py`, `tools/amiga/m2test.py`,
  `src/test/m2test.s`, `tools/scenarios/m2_*.json`, `docs/m2-reference.md`.
- **Builds:** everything in section 11, including the R(V) reference and the $RGF
  debug-palette decoder. The m2test payload uses the renderer modules through their API, so it
  runs as soon as stubs exist.
- **Reuses:** the screenshot geometry and frame stripe of `pftest.py`, the blitter model of
  `blittest.py`, and `m2_cachesim.RenderSim`'s operation trace as the reference plan.
- **Accept:**
  - `m2check` self-test with planted faults (a wrong pen, bank, scroll, piece order, or tag)
    catches each one, with at least one fault planted in the emulated picture itself, not only
    in the expected image;
  - targeted cases for the two rarely exercised planner rules (the order-change rule and the
    word-column rule, 4.5);
  - the R(V) mapping is checked on MAME data alone: render(V) from the dumps equals MAME's own
    snapshot for the sprite and BG timing, with the expected FG difference only in scroll
    frames.

**T5 Build, stores and offline data.**
- **Owns:** `tools/build/m2.py`, `tools/build/stores.py`, `tools/build/m2_patches.tsv` (=
  M1's list unless an M2 hook is adopted), `tools/analysis/m2_workload.py`,
  `tools/analysis/m2_cachesim.py`, `tools/analysis/m2_budget.py` (all three from step 1).
- **Builds:**
  - the content-set stores (blocks, directories, blank flags; replaces `bgtiles.py` for M2);
  - the payload layout for the section 7 map, with overlap checks;
  - the generated `m2map.i`, with each region tagged chip-required or CPU-only (section 7);
  - offline: extends the step-1 model rather than writing one:
    - fix the hooks factors (0.752 / 0.21, section 9.1);
    - plug in each unit cost as it gets measured on target (`--costs`), and re-run
      `m2_budget.py sched`;
    - recompute the fast-RAM profile (section 15.1) with the recalibrated demand. Spike F's
      rates use the first revision's demand model, so the fast-RAM display rate was not
      computed in step 1 (done in step 2: 15.1);
    - the 2P re-run on duo1 is task D's (below), with these tools.
- **Accept:**
  - a clean build of all M2 ADFs from the ROMs;
  - `--verify` of every scenario's tile use against the store;
  - section 9 re-run with the measured unit costs;
  - the fast-RAM rates of section 15.1 recomputed with the same demand as section 9.

**Task D, the duo1 analysis** (a step-2 analysis task beside T1-T5):
- **Input:** `rec/inp/duo1.inp`, the author's 2-player recording of the whole game (149,002
  frames, P1 by the author, P2 by the helper bot; [recording-2p.md](recording-2p.md)).
- **Work:** headless MAME captures of it, then the offline pipeline of 9.1 (spike W's tools)
  on them.
- **Result:** section 9.4 and risk R7 restated with 2-player data over the whole game.

**T6 Integration and verification** (after T1-T5; **done**, report [m2.md](m2.md)):
- build the playable, exact (replay) and timing ADFs;
- run the acceptance recipe of section 11, plus `pftest`, `blittest` and the M1 lockstep
  scenarios as regressions;
- report the per-render parts in the same fields as the offline model (`REC_FIELDS` of
  `m2_cachesim.py`) and recalibrate section 9 from them;
- if real-hardware results of the test disk exist by then, compare them (R6);
- write `docs/m2.md` (results, deviations, open issues for M3 and M7).

**Order inside M2.**
1. Sequential scheduler with double buffering and no new game patches: the baseline.
2. Then overlap mode.
3. The upload hook is optional late in M2; it relaxes lockstep's sprite region to the record
   comparison.

**After the M2 baseline: the fast-RAM profile** (section 15), in this order:
1. option c (work RAM, stack and sprite buffer in fast RAM; 128 fields);
2. B1 (the whole program image; 2,289 fields) with load-time relocation;
3. ~~an MMU HAL, if the author's TF1260 has an MMU~~: dropped by the author's decision of
   2026-11-21: **no MMU is assumed**. The port must run on any supported Amiga, so fast RAM is
   used through relocation (option c, then B1, applied at load time to whatever fast RAM exec
   reports). On CPUs with an MMU it may serve only as an optional validation aid (guard pages
   over the original image addresses catch a missed relocation).
Each is accepted by replay sync, a full state compare and a poison write check (section 15).

---------------------------------------------------------------------------------------------------

## 13. Risks and decisions (task item 11)

### 13.1 Decisions of the author (taken on 2026-11-20)

The author took all seven decisions as recommended. The last column adds what step 1 found
for each; none of it reopens a decision. Step 2 superseded the column's rates (9.5) and its
fast-RAM conclusion: with the measured front end, the fast-RAM profile is limited by the
renderer's CPU work, not by the blitter (15.1).

| # | Decision | Options | Decided | Step 1 |
|---|---|---|---|---|
| A | **Display rate for exact colours** | (1) 8 planes, exact colours, adaptive rate. (2) Fewer colours: 6 planes saves only about 22 % of blit time. (3) An optional "A1200 + fast RAM" profile later: CPU and blitter would no longer share a bus, the biggest possible gain, but it needs code relocation | **(1).** Pursue the levers in M2/M7. Keep (3) for a later target. Do not cut colours | Recalibrated rates (section 9): baseline about 15.6-21.7 renders per second in stages 1-6 without the elevators (mean), 23.8-29.9 with all levers. (3) is now designed and measured (section 15): 1 MB of fast RAM makes the game blitter-bound. It follows the M2 baseline; it is not part of M2's acceptance |
| B | **FG scroll timing** | One X (no MAME lag) vs reproducing MAME's one-frame FG lag | **One X** | - |
| C | **Display pacing** | Pure adaptive (25 / 16.7 / 12.5 Hz mixed) vs a rate governor (steady rate at the slowest recent period) | **Adaptive in M2.** Judge a governor by eye in M7. A fixed display cadence, i.e. such a governor, was decided on again on 2026-11-22 (performance item 3): not built now, to be judged on real hardware; 60-70 % of consecutive display periods differ, and holding the period costs about 15-26 % of the rate (est.; [perf3.md](perf3.md) 2.3 and 7) | - |
| D | **Overlap scheduler in the playable build** | On (+25-35 % blitter time, rare Amiga-only logic overruns if a tick is mispredicted) vs off | **On in the playable build** with a conservative deadline. **Always off** in lockstep test builds | Offline model: +7 % mean display rate on its own. Its factors become profile values (fast RAM changes them). A real A1200 figure clearly above 0.44 would make it worth more (hwtest.md 5.1) |
| E | **Triple buffering** | +104 KB chip RAM for about +10-30 % display rate (est. before step 1) vs keeping the memory for caches and sound | **Decide after M2's measurements.** Double buffering in M2 | It is the largest single lever in the offline model (+18 % mean rate). A fast-RAM profile frees the chip RAM it needs. Remark of 2026-11-22 (performance item 3, perf3.md sections 2 and 7): measured in the three stage-1 timing windows, triple buffering would gain +14.2 / +12.5 / +8.0 % gross and +5.0 / +2.2 / -5.7 % net of the dearer renders (est.), and the chip-RAM map is full, so its 104 KB have no place. Early planning (`R_EARLY`, built, two buffers) recovers the same idle time: +16.9 / +14.7 / +9.4 % measured. Author's decision of 2026-11-22: triple buffering is not built now and remains an item that can be tried later; work done until then must not make it harder to implement. Loading between levels or level sections, which the author accepts, would free the chip RAM it needs (est.) |
| F | **Stage 4 parallax** ($40, $41, car bonus) | (a) exact: FG cells above the opaque band drawn as objects (if sparse); (b) dual playfield, FG and sprites at 15 colours; (c) both layers at one speed | **Measure in M7 first.** Prefer (a); if it is too heavy, (c) over (b), since colours are the A1200 goal | - |
| G | **More game patches for speed** | Upload hook ($004602), metasprite hook ($004550), dirty-VRAM hooks ($004ABC/$004C4A/$004118) vs only A1/A2/H1 | **Yes, in M7** (the upload hook possibly late in M2) | Offline model: +10 % mean rate (+8 % with corrected factors). With the game in fast RAM they stop raising the display rate, because the blitter is then the only limit (section 15). Remark of 2026-11-22 (performance item 2 step 3, perf2.md 7.3): the upload hook alone gives the snapshot nothing, because other game routines write sprite entries 50-349; it needs dirty flags on the fixed-entry writers, planned with step 4. Remark of 2026-11-22 (performance item 2 step 4, perf2.md 7.4): the upload hook is adopted as a mark (the upload is marked at $00460A, not replaced), together with marks on the game's other sprite-RAM writers: 8 patches of the kind `mark`, the first game patches since M1 (hal.md 3). The metasprite hook was not built: the premise checks showed that the record list changes too much between snapshots, and the grouping takes over the unchanged fixed/HUD groups without a game patch instead. The dirty-VRAM hooks are untouched |

### 13.2 Decided here (no input needed)

Everything in the section 0 table, plus:
- the cache formats and sizes for M2;
- the debug palette ($RGF since step 1);
- the R(V) verification mapping;
- grouping by runs with a signature cache, without the $4550 hook in M2; HUD strips;
- the minimal dirty planner (4.5);
- wipes drawn as objects in M2;
- the tile store as ZX0 per-tile blocks with directories;
- the 60 Hz CIA logic option dropped for the stock A1200;
- template long writes and the low-word pointer rule for chain blocks.

### 13.3 Risks

- **R1 Estimates in the budget.** Step 1 replaced the miss rates, the dirty and isolated
  shares, the HUD cost and the per-blit overhead with measured or offline figures. Still
  estimated: the front-end cost (only its chain-writing part is measured, and it already takes
  20-80 % of the 15k), tile decode and cell composition. Mitigation: section 10 items 3 and 4
  on target first; the model then re-runs with them (T5). Its sensitivity to these is at most
  about 8 %. **Step 2: the risk materialised.** The front end measures 159k CCK per render in
  stage-1 gameplay (not 15k; 328k in 2P), decode 2.85k per tile miss, cell compose 6.4k per
  cell (9.5); the display rate is about half of step 1's estimate (9.4 measured in m1_stage1,
  5.1 in 2P stage 1). Correctness is not affected, and the recalibrated model matches the target
  within 2 %. Mitigation now: the front-end levers of 9.5 (M7) and fast RAM (section 15).
- **R2 FMODE 3 with shear and fine scroll.** **Closed for the emulator** (pen-exact, step 1).
  Still open on real hardware: the DDFSTOP window and the 64-px DDFSTRT grid are PUAE's model
  of AGA. The hardware test disk's scroll test checks it visually. Fallback if real AGA
  differs: FMODE 1. That fallback is costlier than first thought: its fine delay is only
  0-31 px, which forces a 352-px fetch, about 16.5 % less free blitter capacity per frame
  (est., verifier's per-frame figure) and new address formulas.
- **R3 Copper chain edge cases.** **Closed for the emulator:** the BLTEN freeze is exact,
  vblank restarts at every instruction gap re-run cleanly, the low-word rule is safe across
  restarts, and the line-312 deadline of the self-swap is mapped. Still open: real hardware,
  and chain overflow into segments (not built yet). **Step 2:** segments and the overflow queue
  are built and exact (T2's random engine test and forced-segment game runs); BLTEN pause and
  resume is exact on four real machines (480 of 480 trials each, m2.md 5). Open: the copper
  chain itself has not run on real hardware (the test disk has no game).
- **R4 Chip RAM** in the largest areas with sound. Mitigation: the levers in section 7, now
  including a 256-entry cell cache. A fast-RAM machine removes the risk (section 15).
- **R5 Sound (M5) CPU load** competes with the blitter in a time-sliced frame. Mitigation: a
  frame-based mixer that runs during the blitter phase, and a Paula-friendly design. Step 1
  adds: the mixer slows the blitter only through its chip-bus accesses. On a fast-RAM machine
  a mixer whose code and samples are in fast RAM therefore costs blitter time only for its
  writes of the mixed output, which must go to chip RAM for Paula to play it. That cost is
  unmeasured.
- **R6 Emulator-only evidence.** S = 0.46 under blitter load, the CPU/blitter interplay, the
  BLTEN pause (remark of 2026-11-25: the product's BLTEN schedule displaced blits on real
  hardware, a fault that PUAE does not model and that the test disk's 480 trials did not show;
  the product no longer pauses, perf4.md 11.9), the shifter behaviour and the FMODE 3 picture
  all come from PUAE, and the
  scheduling decision rests on the first two. **Mitigation, built in step 1: the hardware test
  disk** ([hwtest.md](hwtest.md)).
  - Its `mix` workload tracks the game on the emulated A1200 (CPU 0.438-0.440x against the
    game's 0.431x; blitter 0.79x both), so a real run needs no game build.
  - It also tests BLTEN pause and resume (480 trials), the blitter state between blits (the
    BST line: the BLTBDAT shift and the shifter clearing that T2/T3 rely on), and the FMODE 3
    shear scroll by eye on AGA.
  - **Plan:** run 1 on a stock A1200 (the TF1260 removed or disabled; the author's call)
    settles R6. Run 2 (A1200 + TF1260), run 3 (A500 with the Classic 520 disabled) and run 4
    (A500 + Classic 520) cover the other profiles (hwtest.md section 3). `hwtest.py results`
    compares the report with the emulated baseline of the same build.
  - **Reading it:** a stock-A1200 `mix` figure near 0.44 confirms the time-sliced design; a
    clearly higher one makes overlap mode worth more. A different BST line changes the T2/T3
    block rules before they are relied on.
  - A second, cheaper check is the author's FS-UAE (a WinUAE-based emulator) in cycle-exact
    A1200 mode, run on the same disk.
  - **Results (the author's runs, rec/hw; m2.md 5):** stock A1200: `mix` 0.494x under ABCD
    blits (emulated 0.438x), blitter 0.799x (0.794x), the blitter alone 4.96 CCK per ABCD word
    (4.97), BLTEN pause 480 of 480, BST line identical. A500: identical to the emulator in every
    figure. A1200 + TF1260: code and data in fast RAM run at 0.996x under blits and leave the
    blitter at 0.999x, as emulated. So the time-sliced design holds on real hardware; a stock
    A1200's CPU suffers a little less than emulated (+13 %), which makes overlap mode worth
    slightly more. Still open: a run of the M2 game itself on real hardware.
- **R7 2-player load in stages 5-6.** **Closed as a data gap, confirmed as a rate risk** (task D,
  9.4). duo1 (the whole game, both players in play in 99.5 % of gameplay) gives a logic tick p99
  +12 % (max 167.2k cycles, no overrun, at most 63 % of a 50 Hz frame, est.) and a display rate
  34 % below 1P in stages 1-6 with the step-1 costs (24-44 % in every busy area), 40 % below with
  the costs measured in step 2: 5.0 renders per second baseline, 6.4 with all levers, 13.1 with
  everything in fast RAM (est.). **Measured on target** (T6, the 2P replay scenario
  duo1_stage1): stage 1 with both players in play runs at 5.12 renders per second (p50 5.6, p5
  2.6; 1P stage 1: 8.07), snapshot to screen p50 9 frames, with the logic undisturbed (S median
  1.077, 0 Amiga-only overruns, lockstep and every checked frame exact). No CPU risk for the
  logic; the 2P rate is the front-end risk of R1 doubled: more pieces, and 36.7 tile misses per
  render in the build's 768-entry tile cache (105k CCK of decode per render). P2 is the helper
  bot, not a person.
- **R8 Game internals at the tick end** (record layout, list flag, scroll formula).
  Mitigation: T3 verifies them against lockstep dumps. The VERTB fallback path always works.
- **R9 The shown-buffer bit** (new). RBF can be set by a serial device, and the read margin at
  VERTB is small: about 8 CCK on the emulated 68020 as measured, with MOVE INTREQ as the
  display list's first instruction. The design puts it second (section 5), which leaves about
  3-4 CCK (est., unmeasured), and a faster CPU reaches the handler sooner. Mitigation: read it
  late in the VERTB path (2.4); consider the SOFT bit instead; T2 measures the margin with the
  final display list, and with M3's palette loads in the header (section 10). **Step 2:** margin
  at least 18 / 20 CCK with the final list (16 / 18 with a palette load), the bit is now COPER,
  which no hardware sets, and the commit also needs the done id (2.4). Open: real hardware, and a
  68060 reaching the handler sooner (the bit is read after the body there).
- **R10 68040/68060 machines** (new). PUAE runs them only approximately and does not model
  their cache incoherency, so `cpu.s`'s cache handling is untested on real 040/060 caches:
  `cpu_flush` has never run against a real 040/060 cache. The fix for the 68LC040/EC040 FPU
  probe was checked with synthetic exception frames only, because PUAE never stacks the
  format $4 frame a real 68LC040 would (hwtest.md 6.2, 9 and 10). The TF1260's boot state
  (MMU, TTRs, where its fast RAM is) is unknown. Mitigation: the CPC and MEM lines of the test
  disk's run 2. **Run 2 is done** (rec/hw/a1200-tf1260-v3.txt, disk build 385871): a 68060 with
  MMU (`CPC mmutest translated`: an LC060), fast RAM at $08000020-$10000000 (128 MB), the disk's
  `cpu_detect` and `cpu_setup` ran on the real CPU. Still untested: the M2 game on it, i.e. the
  HAL's `cpu_flush` against a real 060 cache (m2.md 9).

---------------------------------------------------------------------------------------------------

## 14. Forward compatibility with the A500 profiles (task item 8)

**Carries over:**
- the time-slicing scheduler (the A500 is blitter-bound before CPU-bound; feasibility 2.3);
- the copper blit chain (OCS copper blits need CDANG too; on OCS it opens $040 and up, which
  covers the blitter registers);
- the shear-scrolled window bitmaps. OCS has no FMODE alignment, so the scroll is word-step
  coarse plus 0-15 px fine, which is simpler;
- clean-background restores, the minimal dirty planner, grouping, signatures and the
  composed-object cache;
- the tile store format, directory switching and the interrupt-driven loader path (M6);
- the snapshot, export and verification tools.

**Measured in step 1 for the A500** (emulated, cycle-exact 68000 and OCS; hardware test disk,
[hwtest.md](hwtest.md) 5 and 7.3):
- under ABCD, ACD or AD blits the 68000 runs code and data in chip **or slow** RAM at 0.39x
  (`mix` workload), and the blitter runs at 0.75x while the CPU works. Slow RAM sits on the
  chip bus and gives no relief. Time slicing matters even more than on the A1200;
- the blitter alone with a 4-plane OCS display: 5.79 CCK per ABCD word (wall clock);
- BLTEN pause and resume is exact on the 68000 models too (480 of 480 trials; remark of
  2026-11-25: in this test, the product's BLTEN schedule nevertheless displaced blits on real
  hardware, measured on the A1200 with the TF1260 only, perf4.md 11.9);
- a 68000 needs a 3-word fake interrupt frame for the body's RTE (the 68020+ HAL builds a
  format-0 frame).
- The author's machine for these runs: run 3 of the test disk (A500 with the Classic 520
  disabled) checks the emulator's 68000/OCS contention model.

**Changes per target:**
- **A500 512K + 512K** (the author's A500 with the accelerator disabled):
  - 4-5 planes with per-scene 32-colour palettes, so no bank planes: cells and composed objects
    are stored with remapped pens, 4-5 per-plane blits per object;
  - a scripted reduced asset set (10-24x fewer tiles per stage; full2 5) instead of the full
    store;
  - smaller caches;
  - the relocator and its memory map. Step 1 relocated the whole image (B1) in exact replay
    on the A1200 (section 15), which makes **B1 a realistic alternative to B2** here: it frees
    about 136 KB more chip RAM, at the cost of the 2,289-field table and its validation;
  - a display at about 10-17 Hz (est.);
  - the logic patches (upload and metasprite hooks) become mandatory;
  - hardware sprites (16 px, 3 colours) only for small items.
- **A500 + accelerator with fast RAM** (new profile; the author's Classic 520: 68020 at about
  25 MHz, 8 MB fast RAM, Kickstart 3.1, no MMU):
  - B1 into fast RAM, plus the A500's 47 mandatory IO patches (code-map 5.3);
  - code and data in fast RAM are immune to the blitter (0.99-1.00x both ways, emulated
    68020 at 24.8 MHz, where the `mix` workload ran 7.1x faster than from chip RAM);
  - all packed graphics of the game (1.1-1.4 MB) fit in fast RAM; chip RAM holds only the
    bitmaps and decoded caches (about 350-450 KB at 4-5 planes, est.). So the reduced asset
    set is **probably not needed** on this machine (est.);
  - CPU about S 4 (est.); the OCS blitter stays the limit;
  - run 4 of the test disk measures this machine.
- **A500 512K chip only:** a rewrite with per-stage overlays (re-assessed in M8). Of this
  design, it reuses the renderer structure and the store and loader format, not the wrapper
  HAL.

---------------------------------------------------------------------------------------------------

## 15. The fast-RAM profile and the author's accelerated machines

Step 1 answered the author's question "how much fast RAM, and what does it buy?" with a spike
(F) and built a test disk for real machines (H). Details, methods and all figures:
[analysis/fastram.md](analysis/fastram.md) and [hwtest.md](hwtest.md). This section is the
design summary. All figures are emulated (PUAE, 68EC020 at 14 MHz with 32-bit fast RAM without
wait states) unless marked (est.).

### 15.1 Answer

**1 MB of fast RAM is enough for the whole speed gain.** The program image, the game's RAM and
the HAL need about 0.7 MB. Once the game stops touching chip RAM, it no longer slows the blitter
(measured with a stand-in renderer), so more fast RAM adds no speed; it frees chip RAM: with 2 MB
the packed tile stores leave chip RAM too, with 4 MB the graphics of the whole game stay
resident. Step 1's model took the display rate to be blitter-bound then. With the renderer's CPU
cost measured in step 2, the renderer's own CPU work is the limit instead (below). This holds
for 32-bit fast RAM without wait states, as PUAE emulates it. The real products of that kind
are the 32-bit RAM of trapdoor boards and of accelerators; no real board was measured (the
hardware test disk's runs 2 and 4 measure the author's boards, [hwtest.md](hwtest.md)). A
16-bit PCMCIA RAM card does not meet the assumption: half the bus width, and Gayle (the
A1200's PCMCIA controller) adds wait states. It was not measured and would give less (est.).

| In fast RAM (emulated A1200, M2 display, M1 stage-1 replay) | S alone | S while the blitter runs all frame | Blitter words per frame |
|---|---|---|---|
| nothing (the M2 design) | 1.075 | 0.463 | 10,164 |
| option c: work RAM, stack, sprite buffer (80 KB, 128 fields) | 1.387 | 0.701 | 12,163 |
| option a, B1: the program image (2,289 fields) | 1.649 | 0.896 | 10,310 |
| both (the HAL, the IO pages and the stand-in renderer still in chip RAM) | **2.452** | **2.394** | **12,951** (99.9 % of the blitter's free rate) |

- Instruction fetches cause about 56 % of the slowdown under blitter load, data about 44 %
  (stack 23 %, work-RAM globals 19 %; verifier's corrected access counts).
- **In spike F's model every fast-RAM profile is blitter-bound** (its front end is the 15k CCK
  per render of the first revision). Blitter capacity per frame: 55-57k CCK with all game code
  and data in fast RAM, 50-53k with option c, against 32-39k in the M2 baseline and 48-51k with
  overlap and hooks.
- **"All in fast" needs no time slicing:** CPU work no longer slows the blitter. In spike F's
  model the CPU work is 15-33 % of a frame, so the logic hooks (decision G) add nothing and only
  the demand-side levers remain (dirty skip, combined restore, triple buffering, which the freed
  chip RAM pays for). With the front end measured in step 2 the CPU work is larger, so the
  front-end levers of 9.5, the upload hook among them, may matter there too (not computed).

**Display rate (est.).** Spike F's model (`build/m2s1/fastram/scripts/fbudget.py`) uses the
first revision's demand model, before the HUD strips and the minimal planner, so its figures
compare profiles with each other, not with section 9.3. Hz, p50 / p99:

| Case | stage 1 | stage 5c | stage 7 |
|---|---|---|---|
| chip only, sequential (M2 baseline) | 16.7 / 7.1 | 12.5 / 4.2 | 25 / 12.5 |
| chip only, overlap + hooks, triple | 31 / 16.4 | 25 / 11.3 | 40 / 24 |
| option c, overlap | 25 / 16.7 | 25 / 10 | 25 / 25 |
| option c, overlap + hooks, triple | 34 / 19.7 | 28 / 14.8 | 44 / 26 |
| all game code and data in fast, no slicing, double | 25 / 16.7 | 25 / 16.7 | 25 / 25 |
| same, triple | 37 / 22 | 30 / 17.1 | 48 / 29 |

- **Computed in step 2** with the recalibrated demand of section 9 (est.): all game code and
  data in fast RAM, no time slicing, triple buffering: 31.6 renders per second over all gameplay
  with the step-1 CPU costs (T5, frame model 2; 91 % of the 34.6 ceiling), **20.7 with the CPU
  costs measured on target** (9.5; 17.3 with double buffering; 2P 13.6 / 11.7). The renderer's
  own CPU work is then the limit, as on the stock machine; the profile charges it at the tick's
  fast-RAM factor (est.).
- The measured "both" build kept the HAL, the IO pages and a stand-in renderer in chip RAM,
  so the real renderer's own chip-RAM accesses (chain writes, decode output) are not in these
  figures; spike F's "free" scheduler charges them as 2 % of blitter capacity (est.).
- Option c's blitter factor while the CPU works is 0.82 (measured from the per-frame logs;
  verifier's correction of a first value of 0.939, which was the frame average).

### 15.2 How the code gets there

Cheapest first:
1. **Option c**: work RAM, stack and sprite buffer (128 fields). Removes 43 % of the slowdown
   under blitter load; works on any machine with fast RAM, including the stock 68EC020.
2. **Option a, B1**: relocate the whole image (2,289 fields) plus option c. Needed on CPUs
   without an MMU: the stock 68EC020 with a trapdoor board, the Classic 520's 68020, any
   EC030/EC040/EC060.
3. **Option b, MMU remapping**: no game patches; about 300-500 lines of HAL (est.). Needs an
   MMU (68030, LC040/LC060, full 040/060). PUAE's 68030 MMU remapped a page correctly in a
   probe. *Not pursued (author's decision, 2026-11-21: no MMU assumed; 12, "After the M2
   baseline").* Superseded on 2026-11-23 (the author's choice for item 4 step 3): option b is built for
   the 040/060 (8 KB pages; not the 030), emulated, not yet run on hardware ([perf4.md](perf4.md) section 11).

**Acceptance test for a fast-RAM build** (verifier's finding: replay sync alone missed two
dropped relocation fields): replay sync **and** a full state compare with MAME's reference dumps
(a debug-halt build mirrors the fast work RAM and sprite buffer to chip RAM at each halt, and a
differing long is accepted only where it is exactly a relocated pointer) **and** a poison fill
of the old chip locations with a write check. Option c and B1 (on the 68EC020, and at
$40100000 on the 68030) passed all three at every dump of m1_stage1; planted errors and
dropped fields were caught. Limits: validated on one scenario only (a minority of the game's
code), and an unrelocated pointer that the scenario never uses stays invisible.

**As built (performance item 4 steps 1 and 2, [perf4.md](perf4.md); emulated).** The profile `m2.py --profile
fast` relocates at boot the resident HAL and renderer code and three CPU-only renderer regions (step 1,
f2fa250, 2026-11-22), and the game's work RAM with its stack and its sprite buffer (step 2, a7be0db,
2026-11-23: option c's regions; 132 fields of the image, that is 128 from spike F's list and 4 `sprbuf`
patches). B1 is not built; the game's image stays in chip RAM, except since step 3 (2026-11-23, option b) on a 68040 or
68060 whose MMU translates, where it runs from a fast copy through the MMU ([perf4.md](perf4.md) section 11). The figures of 15.1 stay as spike F's; the
steps do not test them. Superseded: 15.5's statements that no fast-RAM build of the M2 renderer exists.
The acceptance test above is in use (mirror, poison, write check), with a rule added for a missed init
pointer that equals MAME's value; its limits are in perf4.md 8.5. Measured, 1P / late in stage 1 / 2P,
renders per second: step 1 16.953 / 15.016 / 9.884 against 13.450 / 11.996 / 7.639 of the chip build `fx`
(+26.0 / +25.2 / +29.4 %); step 2 18.880 / 16.512 / 11.186, that is +11.4 / +10.0 / +13.2 % over step 1 (`ph9`)
and +40.4 / +37.6 / +46.4 % over `fx`. An earlier spike's gain for the HAL alone (+19.1 / +22.2 / +32.7 %) is
withdrawn: it drew other content. The HAL alone gives +14.9 % in 1P and +17.7 % in 2P (perf4.md section 2).

### 15.3 What M2 does now for it

M2's own builds stay chip-only. They keep the door open (section 12, T2 and T5):
- `m2map.i` tags each region chip-required or CPU-only (section 7); the renderer reaches
  CPU-only data through symbols;
- the HAL's game constants (GAME_WRAM, SPRBUF, GAME_RESET, GAME_VBLANK, the image base) become
  build symbols;
- the replay register hash becomes relocation-aware on both sides (about 10 lines each; done
  in spike F's copies);
- the boot code records exec's fast-RAM ranges in the status block;
- the overlap mode's two factors are profile values: CPU 0.43x and blitter 0.79x on chip
  only, 0.505x and 0.82x with option c, 0.98x and 0.99x with everything in fast RAM, where a
  "free" mode without the BLTEN pause replaces time slicing.

### 15.4 The author's machines

- **A1200 + TerribleFire TF1260** (68060 without FPU, 128 MB fast RAM).
  - Size is no issue. "Without FPU" means an LC060 (with MMU) or an EC060 (no MMU). The test
    disk's run 2 answered: **an LC060** (`CPC mmutest translated`), fast RAM at $08000020-
    $10000000 (rec/hw/a1200-tf1260-v3.txt). Fast RAM is still used by relocation (option a),
    since no MMU is assumed (12).
  - **The chip-only M2 build** runs on it, but is bounded by the chip bus: on the
    function-level emulated 68060, chip-RAM workloads lose about as much under blits as on
    the 68EC020. `src/hal/cpu.s` gives it its caches (instruction and branch caches, data
    cache off for chip RAM, superscalar dispatch on); the M1 HAL with `cpu.s` stays in exact
    lockstep on the emulated 68030/68040/68060 (m1_stage1 needs IRQ_TIMEOUT raised, T2). The
    bootblock's CACR value turns every cache off on a 040/060 today; T2 fixes it.
  - **With the game in fast RAM** its logic takes about 1-5 % of a frame (est.; PUAE's 68060
    is not cycle-exact). Spike F's model then gave the blitter-bound "all in fast" row of 15.1,
    the same as a 68EC020 with fast RAM. Step 2 changes that comparison: on a 68EC020 the
    renderer's CPU work limits the fast-RAM profile (20.7 renders per second, est.), and a 68060
    should run that work much faster. Its display rate is not computed: PUAE's 68060 timing is
    not usable for it. More than the blitter allows would need the CPU to draw into chip RAM
    beside the blitter (an M7 idea, est.).
- **A1200 without the TF1260**: the stock target. Run 1 of the test disk on it settles R6.
- **A500 + Classic 520** and **A500 stock**: section 14.

### 15.5 Open

- Real-hardware timing exists only for the test disk's workloads, not for the game: in the
  author's runs 2 and 4 (m2.md 5), code and data in the fast RAM of the TF1260 and of the
  Classic 520 run at 0.995-0.996x under ABCD blits and leave the blitter at full speed, as
  emulated. Not measured: a trapdoor board on a stock 68EC020 and 16-bit PCMCIA RAM.
- The fast-RAM display rate with the recalibrated demand: computed in step 2 (15.1), 20.7
  renders per second (est.) with the measured CPU costs; a real fast-RAM build of the M2
  renderer is not built yet.
- The measured all-in-fast build kept the HAL, the IO pages and a stand-in renderer in chip
  RAM; a build with the real renderer comes after the M2 baseline.
- B1 and option c are validated on m1_stage1 only; a wider validation (for example a MAME
  mirror test over full2, est. about a day of tooling) is needed before B1 is trusted for the
  whole game.
- No emulated accelerator timing exists: PUAE's 68030-68060 are not cycle-exact.
- The TF1260: run 2 found an LC060 and its fast RAM at $08000020-$10000000 (15.4); the M2 game
  has not run on it.

---------------------------------------------------------------------------------------------------

## 16. Files and re-run (measurements of this design)

**First revision** (prototype), all under `build/m2-proto/` (gitignored, emulated A1200 only):
- `build.py`: generates the HAL copies and the stand-in configurations (`hal/<config>/`)
  and builds them through `tools/build/m1.py`, redirected to `out/`, `adf/` and `cache/`.
- `run_all.sh`: timing runs, then `speed` and `budget`.
- `analyze.py` -> `summary.json`.
- `hud_measure.py` -> `hud_full1.json`, `hud_bot2p.json`.
- `budget_model.py`: the first revision's section 9 model (superseded by
  `tools/analysis/m2_budget.py`).

```sh
PY=tools/.venv/bin/python
$PY build/m2-proto/build.py                       # all stand-in configs (or name some)
build/m2-proto/run_all.sh disp8 abcd acd ad abcd_small abcd_stop   # then the others, about 6 at a time
$PY build/m2-proto/analyze.py
$PY build/m2-proto/hud_measure.py build/video/runs/full1/capture.vfr.gz 97
$PY build/m2-proto/hud_measure.py build/video/runs/bot2p_s2/capture.vfr.gz 151
$PY build/m2-proto/budget_model.py
```

**Step 1** (tracked tools and tests; their scratch output is under `build/m2s1/`, the
verifiers' under `build/verify/m2s1/`, both gitignored). Commands and options: m2-step1.md
section 8.

| Spike | Tracked files | Output |
|---|---|---|
| D display | `src/test/pftest.s`, `tools/amiga/pftest.py` | `build/m2s1/display/` |
| B blit engine | `src/test/blittest.s`, `tools/amiga/blittest.py` | `build/m2s1/blit/` |
| W workload and model | `tools/analysis/m2_workload.py`, `m2_cachesim.py`, `m2_budget.py`; for the 2P runs `tools/mame/run.py --p2` with `tools/mame/lua/chain.lua` and `tools/mame/lua/p2_helper.lua` | `build/m2s1/data/` |
| F fast RAM | `docs/analysis/fastram.md` (scripts in scratch); `tools/mame/run.py --pre-lua` for the MAME access count | `build/m2s1/fastram/` |
| H hardware test disk | `src/hwtest/*.s`, `src/hal/cpu.s`, `tools/build/hwtest.py`, `docs/hwtest.md`; models added to `tools/amiga/emu.py` | `build/m2s1/hw/` (step-1 disk `build/m2s1/hw/final/hwtest.adf`, build 139396, misreports the MMU of 040/060 parts); the disk to run since step 2 is `build/hwtest/hwtest.adf` (build 385871, SHA-1 b9e5b9c9..., `hwtest.py build`) |

**Step 2** (tracked: the modules and tools of section 12; scratch under `build/m2/<task>/`,
verifiers' under `build/verify/m2/`). The integration (T6) and its re-run recipe are in
[m2.md](m2.md) sections 10-11; its outputs are under `build/m2/t6/r3/` (the ADF set `final/`,
the runs `runs/`, the model `model/`, the regressions `reg/`). T7's fix and re-run (m2.md 7.1):
`build/m2/t7/` (the ADF set `final/`, the runs `runs/`, the playable tests `play_*/`).
