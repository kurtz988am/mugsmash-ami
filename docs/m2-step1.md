# Milestone 2, step 1: the measure-first spikes

Status (2026-11-20): done. Five spikes measured what the M2 design ([m2-design.md](m2-design.md))
had only estimated. Each spike was checked by an independent verifier who re-measured it with
their own code. Where a verifier found a problem, the spike fixed it and a second verifier
checked the fix. No blocking problem remains. The design is updated with the verified figures;
step 2 (the implementation, m2-design.md section 12) builds on them. The author took decisions
A-G of m2-design.md 13.1 as recommended on the same day.

This report records the state at the end of step 1. Step 2 (2026-11-21) has since measured or
computed most of the open items of section 7, and the author ran the test disk of section 6 on
four machines. Those results are in m2-design.md (9.4, 9.5, 10, 13.3 and 15) and [m2.md](m2.md);
where they differ from the figures here, they supersede them.

This document holds no ROM content: only addresses, counts, sizes and measurements.

**How to read the numbers.**
- **Emulated** = PUAE (the libretro core behind `tools/amiga/emu.py`), cycle-exact A1200:
  68EC020 at 14.19 MHz, 2 MB chip RAM, the M2 display (8 planes, FMODE 3), no fast RAM unless
  stated. **Nothing in this step ran on real hardware.**
- **MAME** = counted in MAME 0.289, headless.
- **Offline model** = the recorded game replayed through a model of the renderer's planner and
  caches (spike W). Its counts are exact for the model; its display rates are estimates.
- **(est.)** = derived from measurements with a stated model.
- **CCK** = PAL colour clock, 1/3,546,895 s; one 50 Hz frame is 71,051 CCK.
- **S** = the speed of the game's logic on the Amiga relative to the arcade (1.0 = arcade
  speed).
- **Chain** = the copper program that runs a render's blits; **block** = the copper
  instructions for one blit.

---------------------------------------------------------------------------------------------------

## 1. Summary

| Spike | Question | Answer (verified) |
|---|---|---|
| **D** display | Does the 8-plane FMODE 3 shear-scrolled display show the right picture? | Yes, pen-exact in every checked frame. Exact registers and formulas found; one copper deadline (line 312, hpos $DC) mapped |
| **B** blit engine | Does pausing a blit through BLTEN work, and what does the copper chain cost? | Pause and resume is exact. Blitter idle 5.09 CCK per copper instruction + 4.37 per block (about 340-350 CCK per object). Writing a block costs the CPU about 39 CCK with "template long writes" |
| **W** workload and model | Cache misses, dirty skip, HUD cost, 2P load, and the display rate they give | Caches sized right. The design's HUD grouping and dirty rule were too costly; HUD strips and a tighter planner fix that. Recalibrated rate: 15.6-21.7 renders per second baseline, 23.8-29.9 with all levers (1P, stages 1-6 without the elevators $21/$30, mean) |
| **F** fast RAM | How much fast RAM, how to get the code there, what it buys | 1 MB is enough for the whole speed gain. With the game in fast RAM, S goes from 0.46 to 2.39 under blitter load and the game no longer slows the blitter (measured with a stand-in renderer). The display rate that gives was not computed with the recalibrated demand (section 4) |
| **H** hardware | A test disk the author can run on real machines; is the port ready for 68020-68060? | Disk built and run on 8 emulated models; its synthetic workload tracks the game within about 2 %. With `src/hal/cpu.s` the HAL keeps exact lockstep on the emulated 68020-68060. Verified on PUAE only, which models no 040/060 cache incoherency: real 040/060 caches are untested (section 7) |

**Verification rounds.** D, W: one round, no blocking problem. B: the verifier found that the
CPU cost of writing chain blocks was mismeasured (an instruction-cache conflict); fixed and
re-verified. F: the verifier found an overstated blitter factor for one profile and that replay
sync alone cannot validate a relocated build; both fixed and re-verified. H: the verifier found
a 32-bit overflow in the test disk's cache-ratio column and a probe that would crash a
68LC040; both fixed and re-verified. The fix rounds of F and H were interrupted by a usage
limit and resumed; each resumed round checked the state it found (H against a snapshot of its
files) and carried on from it. No work was lost.

---------------------------------------------------------------------------------------------------

## 2. What was measured, and how

| Spike | Method | Independent check |
|---|---|---|
| D | A test payload (`src/test/pftest.s`) shows 1,072 display states: every fine position, scroll steps of 1-383 px both ways, vertical offsets 0-16, both ends of the bitmap slack, rebases, buffer flips placed at many beam positions. `tools/amiga/pftest.py` predicts every pixel from a Python model of m2-design 3.2 and compares each emulated frame. A blitter bench measures the free DMA slots; a sweep of register variants maps the limits | Own schedule, own picture model, frames matched by the payload's commit log; a second model rebuilds the picture from chip RAM and the display list; planted faults in the emulated picture itself |
| B | A test payload (`src/test/blittest.s`, 26 jobs) pauses single blits at swept CPU- and copper-timed points, restarts a 17-block mixed chain at every possible point, runs a 300-block chain under the real frame schedule of that time (G_C4, through the test's own display list: the product's schedule until 2026-11-24, kept as a test of that OLD schedule, [deferred.md](deferred.md) 64), and times blocks, writers and throughput. Every result is compared with a Python blitter model | Own payload and checker sharing no code: own blitter model, copper interpreter and chain builder; a different pause method; planted errors; re-run of the spike's suite from source (byte-identical dumps) |
| W | MAME captures of the recordings (full2, full1, the M1 scenarios, and a 2P approximation with the P2 helper) are turned into tick-end snapshots and replayed through a planner and cache model (`tools/analysis/m2_cachesim.py`) and a frame-by-frame schedule (`m2_budget.py`). A pixel checker replays each plan on real bitmaps against a full reference render | Own extraction, grouping, planner, caches and pixel checker; all counts matched to 4 decimals; 157,815 more renders checked pixel-exact; planted planner bugs caught |
| F | A probe payload measures chip vs fast access costs; MAME counts the game's memory accesses per region; four timing builds of the M1 stage-1 replay put different parts of the game in PUAE's fast RAM, with relocation tables for the work RAM (128 fields) and the whole image (2,289 fields) | Rebuilt every build byte-identically; re-ran at 2 and 4 MB; a full state compare with MAME's dumps and a poison fill of the old locations; dropped relocation fields as negative controls |
| H | A bootable test disk (`src/hwtest/`, `tools/build/hwtest.py`) measures CPU/blitter contention with four workloads in every RAM type, 480 pause trials, the blitter state between blits, and an FMODE 3 scroll test by eye; it writes `RESULTS.TXT` back to the disk. Run on 8 emulated models (A500, A1200, A1200 with fast RAM, A500 with a 68020 accelerator, 68030/040/060) | Bit-identical rebuild; ratios recomputed from raw records in chip RAM; own arithmetic test with 6,500 vectors; own floppy file-system checker; dense scroll capture with planted faults; M1 lockstep with `cpu.s` on another scenario |

---------------------------------------------------------------------------------------------------

## 3. Results

### 3.1 Display (spike D) - verified, no blocking issue

- **Pen-exact:** 0 wrong pixels in 1,418 frames (spike) and 1,825 frames (verifier), inside the
  320x240 window and in the border.
- **Registers:** DDFSTRT $18, DDFSTOP $A0 (6 fetches = 48 bytes per plane and line), modulos
  336, FMODE 3, DIWSTRT $3481, DIWSTOP $24C1.
- **Formulas** (exact for all 64 fine positions): plane p pointer = base + 8 x ((x - 1) asr 6)
  + 384 x Y + 48 x p; d = (-x) & 63; BPLCON1 = (d & 15) x $11 + ((d >> 4) & 3) x $4400.
- **Slack:** x in [-32,767, +32,832] for Y from 0 to 16; rebase with origin = WX & -16.
- **Limits** (PUAE's model of AGA): DDFSTOP $A0-$B8 fetch 6 units; DDFSTRT must sit on the
  64-px grid from $18; pointers and modulos must be multiples of 8; FMODE 1 limits the fine
  delay to 0-31.
- **Double buffer by copper:** every flip on time except 3 deliberate deadline probes (1,068 of
  1,071; verifier's count). The WAIT before the chain's final display-list switch must be
  satisfied by line 312 hpos $DC; later, the switch is lost for that frame.
- **Shown-buffer bit** (INTREQ bit 11, set by the display list): read correctly at VERTB in
  every frame; margin about 8 CCK, with MOVE INTREQ as the display list's first instruction.
  The design's list has it second, after MOVE DMACON: about 3-4 CCK (est., unmeasured;
  m2-design.md 2.4).
- **DMA:** 48 bitplane slots per display line, 175 of 227 free; 223 free on the other 73
  lines; 58,279 free slots per frame (est.), within 1 % of the design's 57,850.
- **Corrections by the verifier:** flip count and sample of flip lines; "only sprite 0 keeps its
  sprite DMA with DDFSTRT $18" is from the emulator source, and the verifier's rough test saw
  no sprite at all (the hardware test disk's scroll test does show sprite 0). The FMODE 1
  fallback costs about 16.5 % of free capacity per frame (est.), within the design's 15-20 %.
- **Nonblocking:** `pftest.py`'s "pass except probes" exit ignores some global checks; step 2
  adds them before reusing it as T1's acceptance test.

### 3.2 Blit engine (spike B) - verified after one fix round

- **BLTEN pause and resume is exact** for every blit type of the design: 0 wrong results in
  about 66,000 paused or restarted runs (spike), 0 in 11,484 runs of the verifier's own test
  (half with the CPU in STOP), and a paused blit never progressed (5,122 copper-timed pauses).
  The copper-restart fallback of the design is not needed.
- **COPCON CDANG is required** on AGA for copper writes to blitter registers.
- **Blitter idle per block** = 5.09 x copper instructions + 4.37 CCK (fit over 20 points,
  largest residual 0.72; the 1-word D block and blocks without a checkpoint left out). An
  8-plane object: 60-62 instructions, about 340-350 CCK (the design assumed 450).
- **Low-word pointer rule** (write only BLTxPTL when the high word cannot change and no
  pointer crosses a 64 KB page): safe across restarts; breaking it sends a re-run blit one
  page off.
- **CPU cost of writing blocks** (fixed after verification): template long writes cost 38.7
  CCK for 13 instructions and 21-24 for 7; word writes about twice that. The first version
  claimed long writes were slower: an instruction-cache conflict. Object writers: 402-536 CCK
  per object, about 2.1x while a blit runs.
- **Throughput,** CPU in STOP: ABCD 4.86, ACD 3.65, AD 2.43, D 2.43 CCK per word (wall clock).
  A CPU loop in chip RAM slows the blitter to 0.80-0.81x; a loop that runs only from the
  instruction cache leaves it at 1.000x (verifier). So the contention comes from the CPU's
  chip-bus accesses.
- **Pitfalls found:** a BLTBDAT write is shifted at once with the previous B word (write
  BLTCON1 with B shift 0 first); a single read of the beam position can tear across lines
  255/256 and 312/0; a copper list without checkpoints started by COPJMP2 must finish before
  the next vblank; a running chain must not be extended by a COPJMP2 strobe.

### 3.3 Workload and model (spike W) - verified, no blocking issue

- **Planner exact:** 132,190 renders (spike) and 157,815 (verifier) checked pixel-exact
  against a full reference render, 0 bad pixels.
- **HUD:** the design's 16-px grid rule leaves the HUD as 35 (1P) / 47 (2P) single-piece
  objects, because the HUD font sits on an 8-px grid. Redraw on scroll renders: 60k CCK p50
  (1P) / 78k (2P). Masked strips: 34k / 48k.
- **Dirty planner:** the design's propagation rule is exact but wasteful. A minimal rule
  (restore only stale areas; redraw only what meets them or lies above a redrawn object) cuts
  render demand by about 25 % against box restores and 13-14 % against exact union restores
  (verifier). Dirty skip 8-22 % depending on the rate; isolated share 3-13 %, not 50 %.
- **Caches** at the design sizes: composed objects 0.44 / 1.16 misses per render at 50 /
  16.7 Hz; tiles 2.8 / 7.9 (p99 30-60); cells 0.05-0.3. About 95 % of tile misses are
  capacity misses (verifier's correction), so a 2,048-entry tile cache halves them.
- **2P** (helper approximation): stage-5 tick p99 +11-17 %, world pieces p99 +13-18 %, render
  demand p99 +11 %.
- **Display rate:** section 4 below.
- **Corrections by the verifier:** the hooks lever counts the upload saving twice (under 2 %
  on the rates); triple buffering raises demand per render by 4-10 %, not 4-6 %; the composed
  cache's size curve is not flat (256 KB saves 35-38 %); the recommended planner had 46,458
  checked renders in the spike, not "50,000+"; 2P is worse in 3b and 4b than in stage 5.

### 3.4 Fast RAM (spike F) - verified after one fix round

- **Answer:** 1 MB of 32-bit fast RAM without wait states is enough for the whole speed gain
  (program image, game RAM and HAL: about 0.7 MB). 2 MB also takes the packed tile stores;
  4 MB the graphics of the whole game. That kind of RAM is what trapdoor boards and
  accelerators carry (no real board measured). A 16-bit PCMCIA RAM card, with Gayle's wait
  states, does not meet the assumption and was not measured.
- **Measured S** (alone / with the blitter running all frame): chip only 1.075 / 0.463; work
  RAM, stack and sprite buffer in fast RAM (option c) 1.387 / 0.701; image only 1.649 / 0.896;
  both 2.452 / 2.394, with the blitter at 99.9 % of its free rate. The "both" build kept the
  HAL, the IO pages and a stand-in renderer in chip RAM.
- **Display rate:** spike F's rate tables use the demand model from before spike W's
  recalibration, so they compare profiles with each other only. T5 recomputes them in step 2.
- **Relocation:** the whole image needs 2,289 fields; option c needs 128. Both ran in exact
  replay sync and passed a full state compare against MAME at every dump of m1_stage1, with
  the old chip locations poisoned. Validated on that one scenario only.
- **Corrections by the verifier** (fixed): option c's blitter factor while the CPU works is
  0.82, not the frame average 0.939, which lowers its p99 rates; replay sync alone missed two
  dropped relocation fields, so the acceptance test is now replay sync plus a full state
  compare plus a poison write check; the game's access counts were corrected (2,243 per tick
  frame, not 2,428).
- Details: [analysis/fastram.md](analysis/fastram.md); design summary: m2-design.md section 15.

### 3.5 Hardware test disk and CPU readiness (spike H) - verified after one fix round

- **The disk** runs on all 8 emulated models in 36-69 s and writes `RESULTS.TXT` back to the
  disk (checked byte for byte on all 8).
- **Calibration:** its `mix` workload runs at 0.438-0.440x under ABCD blits on the emulated
  A1200, with the blitter at 0.79x; the game itself gives 0.431x and 0.79x. So a real run of
  the disk tests the design's central number without the game.
- **A500 (68000):** 0.39x for the CPU, 0.75x for the blitter; slow RAM behaves like chip RAM.
- **Fast RAM** removes the contention both ways (0.99-1.00x).
- **Pause test:** 480 of 480 on every model. **BST line** (blitter state between blits):
  the BLTBDAT write shift confirmed on all models.
- **Scroll test** (DDFSTRT $18 / DDFSTOP $A0 shear): pixel-exact at all 64 fine x 16 coarse
  positions on all 5 AGA models.
- **`src/hal/cpu.s`:** CPU detection and cache setup for 68020-68060. With it the M1 HAL stays
  in exact lockstep on the emulated 68020, 68030, 68040 and 68060 (m1_stage1 on the 040/060
  needs the replay timeout raised, which T2 does anyway). No 68060-unimplemented instruction
  in the game, HAL, bootblocks, test program or depackers. This readiness is verified on PUAE
  only: PUAE's 040/060 are not cycle-exact and model no cache incoherency, so `cpu_flush` is
  untested against a real 040/060 cache (section 7).
- **Corrections by the verifiers** (fixed): the cache-ratio column overflowed above about 6x;
  `cpu_detect` would have crashed a real 68LC040; the scroll capture missed steps 0 and 15; the
  results comparison skipped some lines. Details: [hwtest.md](hwtest.md) section 10.

---------------------------------------------------------------------------------------------------

## 4. Recalibrated display rate (est.)

Offline model, recommended planner (HUD strips + minimal planner), 1P full2, M2 display at 8
planes. Mean renders shown per second; (p50 / p10) = the rate held at least 50 % / 90 % of the
time. "Levers" = overlap scheduler + upload and metasprite hooks + triple buffering. The
hooks and levers columns are up to about 2 % optimistic (verifier's correction).

| Area | Baseline | All levers | Ceiling (blitter never waits) |
|---|---|---|---|
| stage 1 ($10) | 19.5 (16.7 / 12.5) | 28.5 (25 / 16.7) | 36.1 |
| stage 3b ($31) | 18.7 (16.7 / 10) | 27.5 (25 / 16.7) | 34.4 |
| stage 5c ($52) | 18.4 (12.5 / 7.1) | 26.1 (25 / 12.5) | 32.2 |
| stage 6a ($60) | 15.6 (12.5 / 8.3) | 23.8 (25 / 12.5) | 30.5 |
| stage 7 ($70) | 26.9 (25 / 16.7) | 35.7 (25 / 25) | 42.1 |
| all gameplay | 19.6 (16.7 / 10) | 27.8 (25 / 16.7); 27.6 corrected | 34.5 |
| 2P, stage 5 (both players in play) | 12.4-15.5 | 19.7-23.3 | 26.7-30.7 |

- The full table and the closed-form p99 corners (4.2-6.2 Hz baseline, 8.3-11.9 Hz with all
  levers in stages 1-6) are in m2-design.md 9.3. The 2P figures above come from step 1's helper
  approximation; m2-design.md 9.4 now holds duo1's figures instead (step 2, task D).
- The design as first written would have given 10.6-16.6 (baseline) and 15.5-22.4 (levers),
  about 25-35 % less.
- With the game in fast RAM the display is blitter-bound (measured S and blitter rates;
  m2-design.md section 15). The display rate that gives has **not been computed** with this
  recalibrated demand: the ceiling column is a bound, not a fast-RAM model, and spike F's rate
  tables use the demand model from before this recalibration. T5 recomputes it in step 2.

---------------------------------------------------------------------------------------------------

## 5. What changed in the design

All in [m2-design.md](m2-design.md):
- **0, 1.3, 9, 10:** the measured and recalibrated figures; section 10 now shows the status of
  each measurement.
- **2.1, 2.4:** free bus capacity 58,279 slots per frame (est.); rules for reading the
  shown-buffer bit, and the serial-port risk of the RBF bit.
- **3.2:** the tested registers, formulas, limits, slack range, rebase rule and column rule.
- **3.3:** debug palette $RGF with a blanked border.
- **3.5, 4.1:** the HUD grouped into masked strips; signature hits must be verified.
- **4.1:** the measured chain-writing cost and rules for CPU code on the 68020's 256-byte
  instruction cache; the 15k front-end estimate marked at risk.
- **4.2, 4.4:** cache sizes confirmed; tile misses are capacity misses; a 256-entry cell cache
  as a chip-RAM lever.
- **4.3:** the BLTBDAT rule; isolation tested on blit rectangles; the opaque-bounding-box lever.
- **4.5:** the minimal dirty planner and its correctness rules.
- **5:** BLTEN pause confirmed; CDANG required; the self-swap deadline; the low-word pointer
  rule; template long writes; measured block costs; double beam reads; rules for starting and
  extending chains.
- **7:** regions tagged chip-required or CPU-only for a later fast-RAM profile.
- **11, 12:** the spike tests reused as acceptance tests; `cpu.s` integrated by T2; T5 extends
  the existing model; a fast-RAM profile after the M2 baseline.
- **13:** decisions A-G recorded; R2 and R3 closed for the emulator; R6 has a test plan; new
  risks R9 (the shown-buffer bit) and R10 (68040/68060 machines).
- **14:** the A500 figures, B1 as an option, and the A500 + accelerator profile.
- **15 (new):** the fast-RAM profile and the author's accelerated machines.

**Consistency pass (2026-11-21, before step 2).** A completeness review of step 1 found
statements that were inconsistent or never computed. They are corrected in m2-design.md, this
document and [analysis/fastram.md](analysis/fastram.md); no measured figure changed:
- the fast-RAM display rate with the recalibrated demand ("30-37 renders per second") was never
  computed: marked so, and given to T5 for step 2 (m2-design 0, 9.1, 15.1);
- the elevators: means and p50 rates stated apart; the "worst area" figures exclude them (0, 9.3);
- 2P against 1P: 4 % lower in stage 1, about 25 % in stage 5, 40-57 % in 3b and 4b; the
  closed-form 2P corners use the wider "both players in the game" filter, which includes
  continue countdowns (9.4). Task D has since replaced these helper figures with duo1's, whose
  corners use the same filter;
- the HUD part of the chain-writing estimate: 3-6k CCK with the adopted strips, not 10-13k (4.1);
- the 728 KB of chip-required data excludes the sound buffers; moving the stores out of chip RAM
  as well needs 2 MB of fast RAM, not 1 MB (7);
- the shown-buffer margin of about 8 CCK was measured with MOVE INTREQ first; the design's order
  leaves about 3-4 CCK (est.) (1.3, 2.4, 5, R9);
- a fast-RAM sound mixer still writes its output to chip RAM (R5); the blitter-idle sensitivity
  is up to 2.1 %, not "under 2 %" (9.1);
- duo1, the author's 2-player recording of the whole game, exists and goes to task D (9.4, 10,
  12, R7);
- the open measure-first items have step-2 owners (10, 12); `cpu.s`'s readiness is PUAE-only
  (section 7 below); the section 8 file list gained the 2P tools.

---------------------------------------------------------------------------------------------------

## 6. What the author can test on real hardware

Everything is in [hwtest.md](hwtest.md): building and writing the disk (section 2), the four
runs and what to bring back (section 3), reading the report (section 4), and the emulated
baseline to compare with (section 5). In short:

| Run | Machine | Why |
|---|---|---|
| **1** | **A1200 without the TF1260** (removed or disabled; the author's call) | **The key run:** the stock 68EC020 contention figure the M2 design rests on (risk R6) |
| 2 | A1200 + TF1260 | the 68060 board on the A1200 chip bus; whether its 060 has an MMU; where its fast RAM is; the CPU state the port finds at boot |
| 3 | A500 with the Classic 520 disabled (68000, KS 1.2) | the emulator's 68000/OCS contention model (M8) |
| 4 | A500 + Classic 520 (68020, 8 MB fast) | a 68020 with fast RAM on real hardware |

- Bring back `RESULTS.TXT` (or photos of the result pages), and on AGA a photo of the scroll
  test. Note the TF1260's clock by hand.
- On the first run, check that Workbench shows the disk `MUGHWTEST` with `README.TXT` and
  `RESULTS.TXT`: no AmigaDOS has read the image yet.
- A cheaper second opinion: run the same ADF in the author's FS-UAE (WinUAE-based) as a
  cycle-exact A1200 and compare with PUAE's baseline.
- Read the results with `tools/.venv/bin/python tools/build/hwtest.py results <image or
  RESULTS.TXT> --ref a1200 --out build/m2s1/hw/out2` (the baseline of the step-1 disk, build id
  139396). *Since step 2 (H2) the disk to run is `build/hwtest/hwtest.adf` (build 385871, SHA-1
  b9e5b9c9...; `hwtest.py build`): the step-1 disk misreports the MMU of 68040/68060 parts
  (hwtest.md).*

---------------------------------------------------------------------------------------------------

## 7. Open items

- **Real hardware:** nothing has run on it. R6 (the contention figure), the BLTEN pause, the
  BLTBDAT and shifter behaviour, the FMODE 3 limits and the sprite DMA with DDFSTRT $18 all
  wait for the test disk.
- **Still to measure on target (step 2),** with owners (m2-design.md sections 10 and 12):
  - tile decode + c2p + mask (T3) and cell composition (T1), each with a standalone
    microbenchmark first;
  - the front-end CPU per render: the planner's own cost (T3; only chain writing is measured);
  - overlap mode with real chains and the CIA-B deadline (T2);
  - a display header with M3 palette loads, and the shown-buffer margin with the final
    display list (T1 and T2);
  - the on-target cache misses and HUD cost against the offline model (T3).
- **Fast-RAM display rate:** not computed with the recalibrated demand. Spike F's rates use the
  older demand model, and the offline model's ceiling is a bound, not a fast-RAM model. T5
  recomputes the fast-RAM profile in step 2.
- **2P:** the step-1 data is a helper approximation; stage 5 is only partly covered and stage 6
  barely. The real recording now exists: `rec/inp/duo1.inp`, recorded by the author on
  2026-11-20, the whole game, 149,002 frames, P2 played by the helper bot. It is analysed in
  step 2 by task D with the offline pipeline (m2-design.md section 12).
- **Not modelled:** the vertical modes (elevators until M7: a mean of 6.9-8.6 renders per
  second baseline and 9.3-10.7 with all levers, p50 6.2 and 8.3 Hz), stage 4 parallax,
  palette changes and M3 bank merging, the M5 sound mixer, the cost of an M2 display header
  with palette loads.
- **68020-68060 readiness** (risk R10, [hwtest.md](hwtest.md) section 9): verified on PUAE
  only, which models no 040/060 cache incoherency.
  - `cpu_flush` has never run against a real 040/060 cache.
  - The fix of the 68LC040/EC040 FPU probe was checked with synthetic exception frames only,
    because PUAE never stacks the format $4 frame a real 68LC040 would (hwtest.md 6.2).
  - The TF1260's boot state, MMU and fast-RAM base are unknown until run 2 of the test disk
    (since run: an LC060, fast RAM at $08000020; m2-design.md 15.4).
- **Sprite DMA with DDFSTRT $18:** emulated evidence conflicts (sprite 0 or none); M7 measures
  before relying on the hardware-sprite lever.
- **Fast RAM:** relocation validated on one scenario only; the measured all-in-fast build kept
  the HAL, the IO pages and a stand-in renderer in chip RAM; PCMCIA RAM and accelerator timing
  not measured; the TF1260's MMU, RAM base and boot state unknown.
- **Shown-buffer bit:** RBF can be set by a serial device; T2 decides between RBF and SOFT.
  The measured margin (about 8 CCK) had MOVE INTREQ first in the display list; the design's
  order (second) leaves about 3-4 CCK (est., unmeasured). T2 measures it.
- **Small unexplained effects:** the 1-word D block's idle depends on the beam line (32 vs
  41 CCK); the "done tag before swap" race was never reproduced (the rules cover it).
- **Code items handed to step 2:** the three single beam reads in `hal.s`; the 68040/68060
  CACR in `src/boot/boot.s`; `pftest.py`'s exit logic; the hooks factors in `m2_budget.py`.
- **Author's calls:** whether to remove the TF1260 for run 1; decision E (triple buffering)
  after M2's measurements; whether the fast-RAM probe payload (`build/m2s1/fastram/src/fbench.s`)
  moves into `src/test/`. It is not needed for real hardware: the hardware test disk already
  measures chip vs fast RAM contention on the author's machines (hwtest.md, runs 2 and 4).

---------------------------------------------------------------------------------------------------

## 8. Files and re-run

Tracked (new in step 1; nothing committed yet, the author commits):

| Spike | Files |
|---|---|
| D | `src/test/pftest.s`, `tools/amiga/pftest.py` |
| B | `src/test/blittest.s`, `tools/amiga/blittest.py` |
| W | `tools/analysis/m2_workload.py`, `tools/analysis/m2_cachesim.py`, `tools/analysis/m2_budget.py` |
| W (2P), F | `tools/mame/run.py` (changed: `--p2` replays a 2-player recording with the P2 helper and checks the replayed P2 log; `--pre-lua` loads extra Lua scripts before `--lua` in one session), `tools/mame/lua/chain.lua` (runs several Lua scripts in one MAME session; used by `--p2` and `--pre-lua`), `tools/mame/lua/p2_helper.lua` (the P2 helper, [recording-2p.md](recording-2p.md)) |
| F | `docs/analysis/fastram.md` |
| H | `src/hwtest/` (`boot.s`, `hwtest.s`, `measure.s`, `pause.s`, `scroll.s`, `text.s`), `src/hal/cpu.s`, `tools/build/hwtest.py`, `docs/hwtest.md`; five models added to `tools/amiga/emu.py` |
| all | `docs/m2-design.md` (updated), this document |

The 2-player recordings themselves (such as `rec/inp/duo1.inp`) are made with
`tools/mame/play.py record`, the author's interactive launcher
([recording-2p.md](recording-2p.md)). It opens a MAME window, so only the author runs it; the
analysis uses `run.py --p2`, which is headless.

Scratch output is under `build/m2s1/<spike>/` and the verifiers' under `build/verify/m2s1/`
(gitignored). All emulator runs are headless.

```sh
PY=tools/.venv/bin/python
# D: display test (about 30 s), checker self-test, register variants
$PY tools/amiga/pftest.py run
$PY tools/amiga/pftest.py selftest
$PY tools/amiga/pftest.py explore --jobs 4
# B: blit engine suite, 26 jobs (about 1 minute); --quick for a smoke test; --only trd for timings
$PY tools/amiga/blittest.py --jobs 12
# W: workload extraction, cache/planner simulation, pixel check, schedule model
#    (the batch scripts that produced the step-1 results: build/m2s1/data/*.sh; the 2P
#    approximation's MAME captures: build/m2s1/data/p2/run_p2.sh, i.e. full2.inp replayed with
#    tools/mame/run.py --p2 --p2-expect <helper behaviour log> --lua tools/mame/lua/<probe>.lua)
$PY tools/analysis/m2_workload.py extract CAPTURE --out DIR/workload.npz --timeline timeline.csv
$PY tools/analysis/m2_workload.py regroup DIR/workload.npz --rule hudstrip32
$PY tools/analysis/m2_cachesim.py run DIR/workload.npz --grouping hudstrip32 \
    --costs build/m2s1/data/costs_minimal.json --rates 1,2,3,4,6,8 --jobs 6 --save-renders --out OUT
$PY tools/analysis/m2_cachesim.py check DIR/workload.npz --grouping hudstrip32 --costs build/m2s1/data/costs_minimal.json
$PY tools/analysis/m2_budget.py sched DIR/workload.npz --cpu CPUDIR --grouping hudstrip32 \
    --costs build/m2s1/data/costs_minimal.json --config all --jobs 3 --out OUT
# F: see docs/analysis/fastram.md section 8 (scripts under build/m2s1/fastram/scripts/)
# H: build the disk, run it on the emulated models, tabulate, compare real results
$PY tools/build/hwtest.py build
$PY tools/build/hwtest.py run --write --jobs 4
$PY tools/build/hwtest.py table
$PY tools/build/hwtest.py results path/to/RESULTS.TXT --ref a1200
```
