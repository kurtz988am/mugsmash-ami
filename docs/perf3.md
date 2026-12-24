# Performance item 3: scheduling

Item 3 of the performance work ([STATUS.md](STATUS.md), "Before M3") is about when a render starts,
not about what it costs: triple buffering, the overlap mode, a fixed display cadence. This page
holds the premise check, step 0 (two small speed candidates), step 1 (early planning, switch
`R_EARLY`) with its follow-up fix, the measurements and the open items. As of 2026-11-22 all of it
is in the working tree, measured and accepted, and not committed.

All figures are emulated (PUAE A1200, chip RAM only, PAL) unless named; a 50 Hz frame is 71,051
colour clocks (CCK). Three figures in a row are 1P / late / 2P as in [perf2.md](perf2.md): the
timing windows of m1_stage1, m2_stage1_long and duo1_stage1. Terms ([hal.md](hal.md) section 10): a
render draws one snapshot of the game state into the back buffer; its chain is the copper program
that runs its blits; the swap shows that buffer, and the commit, in the vertical blank interrupt
(VERTB), records it as shown. A tick is one pass of the game's logic; the body is the game's part of
the VERTB handler. The blitter phase is the part of a frame, from the tick's end to the next line 0,
in which the blitter is enabled. RL_FECCK is the front end's CPU time per render (snapshot,
planning, chain writing).

## 1. Summary

| State, timing builds | Renders per second | RL_FECCK, mean (CCK) | Renders per second with overlap | Acceptance |
|---|---:|---:|---:|---|
| baseline of item 2 (`build/perf/base`) | 9.376 / 8.071 / 5.120 | 158,774 / 197,754 / 328,290 | | perf2.md section 7 |
| end of item 2 (step 5) | 11.581 / 10.509 / 6.987 | 105,254 / 123,710 / 197,677 | 12.316 / 11.119 / 7.491 | exit 0, `build/accept/step5` |
| step 0 (`build/perf/i3s0`) | 11.512 / 10.481 / 7.008 | 105,681 / 123,973 / 197,470 | | exit 0, `build/accept/i3s0` |
| step 1 before the fix (`build/perf/i3s1`) | 13.575 / 12.024 / 7.644 | 101,903 / 120,196 / 193,750 | 14.799 / 13.112 / 8.417 | exit 0, `build/accept/i3s1` |
| step 1 with the fix (`build/perf/i3s1b`) | 13.454 / 12.022 / 7.668 | 102,527 / 120,031 / 192,987 | 14.813 / 13.072 / 8.401 | exit 0, `build/accept/i3s1b` |

- The premise check (section 2) found about 27k CCK, 0.53-0.54 frames, of idle time per render
  between a chain's end and the next render's start. Step 0 (section 3) gave no measurable gain and
  is kept. Step 1, early planning (section 4), uses that time: +16.9 / +14.7 / +9.4 % renders per
  second against step 0. Section 5 has the follow-up fix in `r_vertb`.
- **Decisions of the author** (2026-11-22): keep step 0; build early planning; the docs pass after
  the border fix; triple buffering and the fixed display cadence are not built now and remain items
  that can be tried later (section 7).

## 2. The premise check (2026-11-22, plain scripts, no agent)

The premises were measured first, on the acceptance runs of item 2's step 5
(`build/accept/step5/runs`), with the scripts of `build/perf/i3w/premise` (`README.md`; `an1`, `an2`
and `an3`, each as `.py` and `.txt`; `hold.sh`).

### 2.1 What RL_BLTCCK counts, and the idle tail

RL_BLTCCK, the blitter figure of the per-render record, is not the chain's running time. `r_bltacct`
adds each frame's whole blitter phase to it until the chain's done tag (the render's id in `r_done`,
written when the chain ends) is seen at a VERTB. So it includes the idle rest of the chain's last
frame, from the chain's end to the next line 0: the idle tail.

The derivation: per render, RL_BLTCCK equals the sum of the frames' blitter-phase figures
(`ST_RBLT`) over the frames its chain ran in (true for 99.5-99.9 % of renders), so the chain's time
D lies between RL_BLTCCK minus the last phase and RL_BLTCCK. D was fitted to those intervals as a
weighted sum of the render's draw, restore, playfield, composition and other blit words and of its
blocks (a block is one blit's copper instructions). Three starting points gave the same weights, and
1.3 / 0.1 / 1.4 % of renders lie outside their interval by over 2 %.

Per render, RL_BLTCCK is 123.9k / 121.2k / 160.6k CCK and the fitted chain time D 96.1k / 93.9k /
133.9k (est.). The idle tail is 27.8k / 27.3k / 26.8k CCK, 0.54 / 0.53 / 0.53 frames, at a display
period (commit to commit) of 4.32 / 4.76 / 7.16 frames. A frame's blitter phase is 51.7k CCK on
average, so about half of one passes per render with the chain finished and the next render not
started: under item 2's schedule a new render started only at the first tick end after the previous
render's commit.

### 2.2 Demand against the display period (the hold runs)

A render's work grows with the time since the last render and with the age of the buffer it draws
into. In a scratch copy of the tree (not in the repository) a switch `R_HOLD` = 1 or 2 made a free
renderer wait that many more tick ends before it starts: the display period grew by a factor of 1.3
and 1.6, and the buffer's age with it. Log-log slopes of the work per render against the period (1 =
proportional): front end +0.29 / +0.39 / +0.44; chain +0.29 / +0.32 / +0.36; tile decode and cell
composition +0.75 / +0.77 / +0.68; playfield blit words about +1.0. The builds with and without
overlap, whose periods differ by 6 %, gave lower slopes: front end 0.22 / 0.17 / 0.15, chain 0.18 /
about 0 / 0.

### 2.3 The levers

- **Triple buffering** (the next render starts at the chain's end, into a third buffer that is three
  renders old instead of two): gross +14.2 / +12.5 / +8.0 % renders per second. Net of the dearer
  renders (est.): +5.0 / +2.2 / -5.7 % if the cache misses follow the period and the rest of the
  work follows the buffer's age; +1.6 / -4.4 / -13.8 % if all of it follows the age. It needs 104 KB
  of chip RAM and a display list; the chip-RAM map is full, and the playable build's store regions
  have 12, 42 and 3,998 bytes free (the last is S3, 172 KB, which goes to sound in M5).
- **Early planning** (found by this check): start the next render's snapshot and planning when the
  chain ends, on two buffers; its chain starts after the swap as before. It recovers the same tail
  without an older buffer: gross +14.2 / +12.5 / +8.0 %, and with the work falling as the period
  shortens +18.3 / +13.9 / +8.8 % (slopes of the overlap pair) to +20.9 / +20.2 / +13.9 % (slopes of
  the hold runs) (est.). A planning shorter than the tail before it gains nothing: 0.1-0.5 % of
  renders.
- **Overlap** (the blitter also runs during the logic tick, up to a deadline; built in M2, on in
  playable builds, measured by every acceptance): +6.4 / +5.9 / +7.1 % (12.31 / 11.13 / 7.48 renders
  per second), with 0 / 1 / 71 deadline hits and 0 / 1 / 0 overruns; RL_FECCK is 1.4 / 1.0 / 1.0 %
  lower with it.
- **Cadence**: 62 / 60 / 70 % of consecutive display periods differ (mean jump 0.8 / 0.8 / 1.3
  frames); a render's work takes 4.0 frames at the median and 6.4 at the 95th percentile in 1P.
  Holding the period at the highest of the last four costs about 26 % of the rate and still changes
  the period at 27-33 % of renders; the second highest costs about 15 % and changes it at 25-38 %
  (est., simulated on the triple-buffer model).

## 3. Step 0: two small speed candidates

Item 2's review batch had left two speed candidates (lists L1 and caches C2 in STATUS.md). Both are
in `src/hal/spr.s`: the partial restore (`.fl`) no longer calls `spr_rest_fl` when its list is
empty, and `spr_cmp_pl` lost its in-order loop, because both callers have just compared in order.
Measured against step 5 (`build/perf/i3s0_l1` = the first alone, `build/perf/i3s0` = both): RL_FECCK
+427 / +263 / -207 CCK and 11.512 / 10.481 / 7.008 renders per second (-0.6 / -0.3 / +0.3 %), the
noise of the timing runs. The resident code is 12 bytes smaller. Acceptance `build/accept/i3s0`:
exit 0; playable ADF SHA-1 d85ec7ce.... The scripted play's game over moved from frame 12,200 at
step 5 to 10,950, 50 frames before the end of the 11,000-frame play. The author kept step 0.

## 4. Step 1: early planning (`R_EARLY`)

As built by the implementing agent (`build/perf/i3w/impl1.md`, `step1.diff`); the header of
`src/hal/r_main.s` describes the schedule too. Until this step a new render started only when the
previous one was committed. Now the next render's snapshot and planning start as soon as the pending
render's chain has ended; the new render draws into the buffer that is still shown, so its chain
waits for the pending render's commit. There is no third buffer and no further snapshot set, and no
tool changed.

**States.** The scheduler's variables always describe the newest render: pending, or being planned.
`RV_WAIT` = 1 while the render before it, whose chain has ended, waits for its swap: the waiting
render, parked in `RV_WBUF` and the other `RV_W*` variables (the planning stack shrinks from 1,324
to 1,252 bytes). `r_estart`, called from `r_early`, parks the pending render, calls `pf_commit` and
`spr_commit` for the parked view and starts `r_render`; the planning is suspended at a tick release
like a tick-end planning (unchanged code). `r_wswap`, at the top of `r_vertb` and in `r_halt`,
commits the waiting render (`r_export`) when the shown-buffer bit shows its buffer, also while the
next planning runs or is suspended.

**The wake-up.** The main thread waits in a STOP between ticks, so something must wake it when a
chain ends. `bq_end` appends one copper instruction after the chain's COP1LC move,
`MOVE INTREQ,$8001`, which raises INTREQ bit 0 (`R_WAKE_BIT`, the serial transmit interrupt TBE;
nothing in `src/hal` writes SERDAT). The instruction is held in `R_WAKE_INS`: `bq_init` clears it
and `r_init` sets it in chain mode, so blittest's chain model, the stub modules and direct mode see
no change. Under `hal.s` the level-1 handler `hal_soft` tests INTREQR first and passes the bit to
`r_wake`, which notes the ended chain's id in `RV_CEID` (an id; consecutive renders never have the same one since the fix of F1, so a stale one never equals the next
render's `RV_PID`), and the interrupt ends the STOP. `hal_tick_end` calls `r_early` before every
STOP: after the tick end, and after each interrupt that did not release the tick.

**When a render starts early** (`r_echk`, `r_early`): the newest render is pending, so nothing is
being planned; no render is waiting; chain mode; the pending render's chain has ended (`RV_CEID` =
`RV_PID`); a tick has ended since the pending render's snapshot; that snapshot had both VRAM
shadows, so the next planning can be suspended; no software interrupt is pending (an owed body goes
first); no body has run since the tick end; and the pending render took at least a frame. This last
condition, **the "at least a frame" rule**, was not in the agent's brief. Without it, a render whose
planning and chain fit into one frame was snapshotted early, waited for the commit and showed a
state one tick older at the same vertical blank as before: 13.7 % of the early renders in the exact
build of m1_stage1 and 90 % in m2_attract_pics were planned before the commit. The rule asks that
RL_FECCK plus the chain's time in the current frame reach a frame, or that the chain ran in an
earlier frame too. With it the shares are 0.8 % and 2.9 %; in the 1P timing window 95.6 % of renders
are early and the rate is the same.

**Gates.** While `RV_WAIT` is set, `r_strobe` (the only caller of `bq_start` and `bq_arm`) does not
start the new chain, `r_blten` does not enable the blitter, `r_ovl_start` arms no overlap deadline,
and `r_vertb` skips the pending render's checks, so no false anomaly is counted (`RV_ANOM`). After
the commit the same VERTB (in overlap mode or in a long tick) or the next tick end starts the chain;
there is no blocking wait.

**Modes.** Early planning is built only with `R_YIELD` = 1, the suspended planning (so the trace
builds' phase column, `R_YIELD` = 0, is built without it), and only in chain mode. `r_tickend`
starts no early render: `r_early` before the first STOP does that for every HAL build (the timing
builds have `IRQPTS` = 1, and a start at the tick end there would allow a dump before the swap). In
replay builds a VERTB without a body calls neither `r_vertb` nor `r_halt`, so the waiting render's
commit and the gated chain wait for the next body. In a long tick a suspended early planning keeps
its older snapshot through that tick; the long-tick rule (6 busy bodies) bounds it. m2test.py's
`--nest 0` never calls `r_tickend` or `r_early` and has no early render; its tick-end mode has its
own level-1 handler, so `r_init` enables INTENA bit 0 only where `hal_soft` exists.

**`R_EARLY` = 0** gives the schedule of before: no wake-up instruction in the chain, no call from
the STOP wait, every new branch assembled out. Since the review's L1 fix (section 8) `R_YIELD` = 0
does the same: `R_EP` (`R_EARLY` and `R_YIELD`) is defined in `m2api.i` and is the one switch that
`r_main.s` and `hal.s` test (before, `hal.s` tested `R_EARLY`, so its STOP wait still called
`r_early` in `R_YIELD` = 0 builds). Single runs of the 1P window
(`build/perf/i3w/quick1.out`): 11.43 renders per second before the fix and 11.42 after it, against
11.50 for step 0. m2test.py has no `--define`, so the standalone tests did not run it. The step
costs 696 resident bytes, of which 72 remain with `R_EARLY` = 0 (impl1.md).

## 5. The `r_vertb` strobe fix, and m2test.py's verdict

Step 1's quick proofs passed (21 of 21), but `m2test --nest 0` showed one frame with a bad border
(step 0: none). The fixer's note is `build/perf/i3w/fix1.md`.

- **Verdict and cause.** A latent fragility in `r_vertb`, present at HEAD, which the step's timing
  shift exposed; with `R_EARLY` = 0 the fault stays and only moves to another frame. `r_vertb`
  called `r_strobe`, which starts a chain, unguarded. In `--nest 0` the planning runs inside the
  VERTB handler with interrupts enabled. When it ends in the last line before line 0, its masked
  tail runs past the vertical blank, and `r_strobe` then waits for `R_STROBE_LINE` (52 under
  `M2_STRIPE`) while the next VERTB is pending. The test fixture's handler then writes BPLCON3
  (border on) and COLOR00 (the frame stripe) at line 56, after the display header's restore at line
  50, and the border stays lit for that frame (f01701: 16,980 pixels; the window itself is exact).
- **The fix** (`src/hal/r_main.s`, 2 instructions, 8 bytes): before `r_vertb` calls `r_strobe` and
  `r_blten` it tests for a pending VERTB (`btst #5,INTREQR+1(a6)`) and returns if there is one. That
  VERTB is taken at once and its `r_vertb` starts the round. This is `r_go`'s existing rule, applied
  to the second caller of `r_strobe`. The review's r3 found a residual window between that test and
  `r_strobe`'s beam read (F1, medium); since its fix `r_strobe` also tests for a pending VERTB while
  it waits for its line and returns without starting (section 8).
- **Game builds** can hit it, by reading the code; it was not reproduced under `hal.s` (r3 forced it
  there: section 8). A
  VERTB-fallback render in a long tick is planned in the handler with interrupts enabled and reaches
  the same call, and in overlap mode `r_ovl_start` can ask for the start after a masked fallback
  planning. Under `hal.s` such a hold shows no lit border (the review's r3, F2): `hal_vertb` writes
  BPLCON3 (border on) and COLOR00 (the frame stripe) only when it starts by line 40, so a handler
  held to line 52 or later skips both. In exact builds (`M2_STRIPE` = 1) the frame keeps the
  header's black border and has no stripe, and m2check cannot see it; only the standalone m2test
  (its fixture writes unconditionally: `border_bad`) and counters show the hold. The other builds (`R_STROBE_LINE` 20) would run `hal_vertb` up to 20 lines (1.3 ms) late
  once, with nothing visible.
- **m2test.py's verdict rule** (`verdict()`, 3 lines): a run now fails when a frame has a lit border
  outside the stripe zone (`border_bad` > 0); before, the count was reported and the run passed.
  Proofs: 25 of 25 (fix1.md); the bad run is kept in `build/perf/i3w/diag/keep_b1_n0`.

## 6. Measurement and acceptance

The final tree (step 0, step 1 and the fix), timing builds of `build/perf/i3s1b`. The full tables
are in `report.md` and the three `compare*.md` there, the collected facts in
`build/perf/i3w/facts1.md`.

| Figure, step 0 -> now | 1P | late | 2P |
|---|---:|---:|---:|
| renders per second | 11.512 -> 13.454 (+16.9 %) | 10.481 -> 12.022 (+14.7 %) | 7.008 -> 7.668 (+9.4 %) |
| RL_FECCK, mean | 105,681 -> 102,527 (-3.0 %) | 123,973 -> 120,031 (-3.2 %) | 197,470 -> 192,987 (-2.3 %) |
| free resident bytes, timing build | 9,784 -> 9,084 | 28,012 -> 27,312 | 28,000 -> 27,300 |
| free resident bytes, trace build | 8,992 -> 8,860 | 27,196 -> 27,064 | 27,184 -> 27,052 |

Against item 2's baseline the rate is +43.5 / +49.0 / +49.8 % and RL_FECCK -35.4 / -39.3 / -41.2 %.
The gain of step 1 is above the premise check's gross estimate in all three windows; it is inside
the estimated range in late and 2P and 1.4 points under the range's lower end (+18.3 %) in 1P. The
fix alone moved the rate by -0.9 / -0.0 / +0.3 %; it cannot fire in the 1P window, which has no
fallback render, so the -0.9 % there is the shift of the code behind it by 8 bytes.

**Acceptance** (`build/accept/i3s1b`, seed 2): PASS, every check passes and every control fails (86
jobs, 20 controls, 328 conditions). Lockstep with MAME 205 of 205 dumps, pen-exact and MAME-exact
165 of 165 checked frames, no store miss (`summary.txt`). The playable ADF has SHA-1
439412f1791e4dc2125b92cd0dd7ca45f633652c and equals the set's `mugsmash-m2.adf`. The three m2test
jobs pass under the new border rule (`m2test_real_nest0`, `m2test_real_nest1`, `m2test_tickend`).

**Planted faults.** Every planted run fails, and the runs without a fault are exact in all compared
frames; the counts are in facts1.md. The thinnest margins, frames caught of frames compared:
`vref_eq_tag` in duo1_stage1 7 of 26 (step 0: 8), `list_from_v` in m2_attract_pics 8 of 28 (8),
`vref_eq_tag` in m2_stage1_long 10 of 31 (9).

**The playable test.** The game over is at frame 10,900 in both scripted plays (step 5: 12,200; step
0: 10,950; step 1 before the fix: 10,925): 100 frames before the end of the 11,000-frame play and
7,100 before the end of the 18,000-frame play. The every-frame probe covers frames 10,880-11,460:
581 probed, 581 exact under both slot rules.

**Scheduler counters of the six timing runs** (`status.json`, `r_stats`; 1P / late / 2P, then the
same for the overlap builds). Late swaps (a render whose done tag came after its frame's swap
deadline, so it is shown a frame later): 2 / 0 / 0 and 0 / 1 / 0; step 5 had 1 in the 1P run.
Deadline hits (an overlap frame in which the tick had not ended by the deadline, so the blitter was
stopped): 0 / 1 / 85 in the overlap builds, against 0 / 1 / 71 in the premise check's runs. Overlap
overruns: 0 in all six runs (0 / 1 / 0 in the premise check's runs). The other counters, and the
agents' cost, are in facts1.md.

## 7. Open items

- **Triple buffering and the fixed display cadence: the author's decision of 2026-11-22.** Neither
  is built now. Both remain items that can be tried later, and work done until then must not make
  them harder to implement. Background, as recommended before the decision: triple buffering not
  now, to be decided again (the author accepts loading between levels or level sections, which would
  free the chip RAM: about 100-230 KB per big level, about 300 KB per section, est. from
  [analysis/gfx-assets.md](analysis/gfx-assets.md) section 4); a fixed display cadence not now, to
  be judged on real hardware.
- **Next:** item 4, the fast-RAM version (STATUS.md). **Committed** as 21d1e1d. The independent
  review of step 1's scheduler change and of the strobe fix (STATUS.md's list of deferred
  verifications) is done: section 8.
- m2test.py's `verdict()` requires every frame of a state to be exact only for painter and tick-end
  runs. In the core suite with real modules a window mismatch outside the R(V) states (the states
  taken from the M2 MAME references) still passes.
- blittest's chain model has no wake-up instruction (`R_WAKE_INS` stays 0 there), so no blittest
  case ends a chain with the instruction `bq_end` gained. The acceptance's two blittest jobs pass on
  the final tree (`reg/blit.log` and `reg/blit_lists.log` in `build/accept/i3s1b`); the fixer's own
  proofs ran none.
- The instruction-cache layout was not looked at separately, as in item 2: an 8-byte shift moved the
  1P rate by 0.9 %.
- Nothing of item 3 has run on real hardware. The plan keeps one session after items 2-4 (perf2.md
  section 1).
- [hal.md](hal.md) section 12.8 (added by the review's docs pass) describes early planning and
  `r_strobe`'s contract in short; sections 12.1-12.3 describe the sequential scheduler, and section
  10.2 has a dated remark that points here.

## 8. Review of step 1 and the F1 fix (2026-11-22)

Reviewer r1 (the states with two renders at once, the gates, the wake-up, `r_target` and the held
cadence; `build/review3/r1_note.md`) found one high fault and four low ones, against commit 21d1e1d.
Reviewers r2 (the modes; `build/review3/r2.md`) and r3 (the strobe fix, the verdict rule, a forced
variant under `hal.s`; `build/review3/r3.md`) then ran against commit 80708de, which holds r1's
fixes; the fixes of their findings are described in `build/review3/fx/note.md`.

- **F1 (high, fixed): the r_done id repeated.** `r_render` took the id from the snapshot count's low
  word, with 1 where that is 0, so counts 65,536 and 65,537 both got id 1. The stale id in `RV_CEID`
  then equalled the next render's `RV_PID` before its chain had run: a false early start, and in 5 of
  r1's 6 forced runs the renderer stopped for the rest of the run (3 with a wrong picture). It needs
  65,536 renders: about 81 minutes of 1P play at 13.4 renders per second. The fix: that id is 127,
  which differs from its neighbours ($FFFF and 1) and comes back 127 renders later. With the wrap
  forced again (control plus 6 runs; renders logged 1,267, 1,267, 1,269, 1,265, 1,267, 1,267 against the control's
  1,268), every run goes through the wrap with no stop and all m2check frames exact.
- **F3 (low, fixed):** `hal_unexp` leaves the wake-up request (INTREQ bit 0) pending. **F4 (low, fixed,
  latent):** a level-1 interrupt with neither SOFTINT nor the wake-up pending returns from `hal_soft`
  instead of running a vblank body. **F5 (low):** comments corrected. **F2 (low, open):** the "at
  least a frame" rule counts planning and chain time but not the tick, so it may refuse early starts
  that would gain (model only, not measured).
- Same size: 3 bytes differ per payload (nine builds of m2phases.py), so the layout and the timing are
  unchanged. Rates and front-end times are identical to `build/perf/i3s1b` in all three timing windows
  (`build/perf/f1fix`), and the acceptance passes (exit 0, `build/accept/f1fix`: 86 jobs, 20 controls,
  328 conditions; game over at frame 10,900).
- **r2 (the modes): no high or medium findings, two low.** **L1 (low, fixed):** `hal.s` built its
  early-planning parts on `R_EARLY`, `r_main.s` on `R_EP` (`R_EARLY` and `R_YIELD`), so an
  `R_YIELD` = 0 build (m2phases' "noyield" trace build) still called `r_early`, a bare RTS, with
  two SR writes from the STOP wait, and `hal_soft` still tested INTREQR: the same rate (11.79
  renders per second), slightly different counters. Now `R_EP` is defined in `m2api.i` after
  `R_EARLY`, and `hal.s`'s STOP-wait call and `hal_soft`'s SOFTINT and wake-up tests are under it
  (default build: no byte changed; in the `R_YIELD` = 0 listing the three are assembled out).
  **L2 (low, open, reach unconfirmed):** in replay builds a VERTB without a body runs no
  `r_bltacct`, so an `r_early` after it measures the "at least a frame" rule from the frame
  before's `RV_BLTON` with an uncharged `RL_BLTCCK` and can start early where the rule refused at
  the chain's end: at most a render one tick older at the same vblank, no wrong picture (the chain
  still waits for the commit). Whether such a VERTB can land in the STOP wait was not checked.
  r2 also found r1's F1 fix harmless at the wrap in every build.
- **r3 (the strobe fix, the verdict rule, a forced variant): one medium finding, three low.**
  **F1 (medium, fixed): a residual window.** Section 5's fix tests for a pending VERTB before
  `r_vertb` calls `r_strobe`, but a VERTB that became pending between that test and `r_strobe`'s
  first beam read (about 10 instructions) was still held until `R_STROBE_LINE`; `r_go` had the
  same window, and the docs said that `r_strobe` never holds a pending VERTB. The fix
  (`src/hal/r_main.s`, 12 bytes): `r_strobe` tests INTREQR bit 5 at the top of its wait loop, so
  right after a beam read above `R_STROBE_LINE` and at every wait step, and returns NE with the
  round kept (`RV_STRB` stays set); NE also means that `RV_WAIT` holds the round (`R_EP`), EQ that
  there was no round or that it was started or armed late. Both callers, `r_vertb` (`.on`) and
  `r_go` (reached from `r_tickend` and `r_early`), skip `r_blten` on NE; their own test before the
  call stays, for the paths without a beam read. The VERTB is then taken at once and its `r_vertb`
  starts the round. Forced (S1: `patch_r3.py wforce`, standalone `m2test --modules all=real
  --nest 0`): HEAD 52 frames with a lit border outside the stripe zone (FAIL), the fixed tree 0
  (2,747 of 2,747 checked frames exact, PASS). In r3's forced game variant G3 the hold came in 118
  of 151 events before the fix.
  **F2 (low, docs, corrected in section 5):** under `hal.s` a held VERTB shows no lit border, so
  m2check cannot see it in game builds. **F3 (low, comment):** `r_blten`'s pending-VERTB branch
  (`RV_BLTONF` + 1) is kept; it is now reached only by a VERTB a few instructions before its test
  (no round ready, or the round started or armed late). **F4 (low, fixed):** m2run.py's ring sample
  read the slot that `r_render` clears for the next record before it counts it (`RT_LOGCOUNT`), so
  a sample in that gap stored zeros over the oldest record's good copy (renders.csv rows with zero
  leading fields); the window is now [cnt - rn + 1, cnt). Proved by reasoning; the nine runs of
  m2phases on the fixed tree have no zero rows.
- **Acceptance and rates of the fixed tree** (`build/review3/fx/accept_summary.txt`): the
  acceptance passes (exit 0, `build/accept/fx`: 86 jobs, 20 controls, 328 conditions). m2phases:
  13.450 / 11.996 / 7.639 renders per second (1P, late in stage 1, 2P) against 13.454 / 12.022 /
  7.668 at `build/perf/f1fix`: -0.03 / -0.2 / -0.4 %, less than layout shifts move them (section 7:
  8 bytes moved the 1P rate by 0.9 %), so the rates did not move measurably. RL_FECCK is 0.2-0.3 %
  higher (102,764 / 120,354 / 193,447 CCK).
- **Still open:** r2 L2 and r1 F2 (above; STATUS.md's small fixes); a forced variant through `r_go`
  (`r_tickend`, `r_early`) was not built (the same `r_strobe` test, only the caller's branch
  differs); r3's game variants (G2 / G3, judged by counters, without lockstep or m2check) were not
  rerun under the fix. r3's pointers: `hal_vertb` starts after line 40 (so the frame has no stripe)
  in 7-21 frames per exact_m2_attract_pics run with no strobe hold, cause not studied. r2's pointer:
  `RT_EARLY` and `RT_EWAIT` are not in m2run's `status.json`.
