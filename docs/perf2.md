# Performance item 2: cheaper planning per render

Item 2 of the performance work ([STATUS.md](STATUS.md), M2 follow-up) makes the CPU's planning of
a render cheaper: the metasprite and upload hooks (decision G), loops that fit the 68020's
256-byte instruction cache, cheaper tile decoding. This page holds the plan, the tools that judge
each step, the baseline and the results per step.

All figures are emulated (PUAE A1200: 68EC020, AGA, 2 MB chip RAM, no fast RAM, PAL) unless
named. CCK = colour clocks, 3,546,895 per second. 1P = m1_stage1 (gameplay vbl 760-4360), late =
m2_stage1_long (549-11100), 2P = duo1_stage1 (4400-12900).

## 1. Plan (agreed on 2026-11-21)

Savings per render in CCK, 1P / 2P, emulated, est.; today 159k / 328k, and 1.36x that on the real
stock A1200.

| Step | Change | Estimate 1P / 2P |
|---|---|---:|
| 0 | the acceptance command in `tools/`, a per-phase timing report, the baseline, the measurements m2.md section 8 lists as missing | - |
| 1 | tiles stored in bitplane form, an unpack loop within 256 bytes (done; stored as a plane-pair byte per pixel pair, not as bitplane rows: section 7.1) | 8k / 45k |
| 2 | block writers with one call per object, a faster restore search, loops within 256 bytes (done; as list calls of the blit queue, and the object writer's own loop still exceeds 256 bytes: section 7.2) | 14k / 25k |
| 3 | the upload hook (done as a cheaper snapshot parse; the upload hook was examined and not adopted: section 7.3) | 10k / 10k |
| 4 | the metasprite hook and reuse of unchanged groups; moved here from step 3 on 2026-11-22: dirty flags on the game's fixed-entry writers, with the upload hook (done; as marks on the game's sprite-RAM writers with a snapshot by blocks, and as the take-over of unchanged groups in the grouping; the metasprite hook was not built; the estimate was revised on 2026-11-22, after the premise checks, to 4.5k / 5k plus 6k / 8k: section 7.4) | 11k / 20k |
| 5 | leaner cache and match passes (done; a tile miss handled inline in the tile run, the composed-cache lookup and insert without calls or register saves on their common path, a leaner match; the kept lookups of taken-over groups were not built; the estimate was revised on 2026-11-22, after the premise check, to 6k / 15k: section 7.5) | 8k / 15k |

Expected in all: planning down by about a third, 9.4 -> about 11.5 renders per second in 1P and
5.1 -> about 6.6 in 2P (emulated, est.), about 7.3 -> 9 and 3.9 -> 5 on the real stock A1200;
measured at the end of item 2 (section 7.5): RL_FECCK 33.7 % / 39.8 % below the baseline and
9.376 -> 11.581 and 5.120 -> 6.987 renders per second (1P / 2P, emulated).
After each step: the three stage-1 timing runs before and after (section 3), then the acceptance
command (section 2). A step whose measured gain is under half its estimate stops the series for a
decision. No real-hardware run per step: one session after items 2-4, with a single removal of
the TF1260 for the stock run.

## 2. The acceptance command

`tools/verify/m2accept.py` rebuilds everything from the ROMs, runs every check and every negative
control, and judges the lot with one exit code. Its docstring is the reference.

```sh
tools/verify/m2accept.py --out build/accept/NAME --seed 2 --ref-cache build/accept/refcache
tools/verify/m2accept.py --out DIR --points-only [--seed N | --points DIR]   # points and overlap only
tools/verify/m2accept.py --out DIR --summary-only                            # judge DIR again
```

- **What it runs:** fresh dump points for the six scenarios; MAME's interrupt points and
  references at those points; the builds with an empty packer cache (the 13-ADF set, the playable
  ADF, three overlap builds, a control ADF); exact runs of the six scenarios (lockstep with MAME,
  pen-exact, MAME-exact, no store miss) and their timing runs; the overlap timing runs; m1_stage1
  on the 68030, 68040, 68060 and EC060 models; the playable tests (`m2play.py` over 11,000 and
  18,000 frames, a tile scan, an every-frame probe from 20 frames before to 560 after the game
  over; the long play ran 14,000 frames until 2026-11-22); the negative controls (lockstep
  against another reference, another scenario's tile
  store, 15 planted faults in the MAME check, the playable build with a short store, the
  tick-end test with a planted fault); the regressions (m2test in four variants, pftest,
  blittest, blittest with `--lists`, twelve sprtest runs). The `--lists` run is new in step 2
  (job `reg_blittest_lists` = `blittest.py --groups m2 --lists`, log `reg/blit_lists.log`): the
  engine group's calls go through the blit queue's list entry points, forced page crossings
  and the no-room path included. 88 jobs and 22 controls with `--unfixed-adf`, 86 and 20
  without (87 / 22 and 85 / 20 before step 2).
- **Exit code:** 0 only when every check passes and every control fails, each control for its
  stated reason. Everything else is 1 and is named under "== result" in `OUT/summary.txt` (also
  `OUT/result.json`): a failing check, a passing control, a job without a done marker, a missing
  or unreadable output, a count below the one requested. 2 = wrong usage, or a resume on another
  tree.
- **Run time:** 11.4-12.6 min on a 16-core host, about 630 MB per run plus 290 MB of reference
  cache per point set. Running again with the same `--out` resumes; a key of src/, tools/ and
  the ROMs is written at the start and the end, and a run whose tree changed fails. Do not edit
  src/ or tools/ while it runs.
- **Reference cache** (`--ref-cache DIR`): keeps the MAME outputs, keyed by the scenario file or
  copy, the ROMs and the MAME-side tools. The MAME binary is not in the key: empty the cache when
  MAME changes. The same points then skip MAME.
- **Freshness of the dump points:** `--seed N` moves each point of the earlier verification by a
  seeded offset, never before vbl 40. Picked points must not coincide with the scenario file's
  own dump lists (`amiga_dumps`, `ref_dumps`, ranges included), the default dump list of
  `tools/analysis/m1_ref.py`, or the two earlier verifications' points; the overlap with each set
  is printed and must be zero. With `--points DIR` the counts are printed, not judged (the
  earlier verification's points: 38 of 97 coincide with the scenario files or the m1_ref lists).
- **Control points** (changed in step 2, decided by the author): the planted fault
  `list_from_v` on m2_attract_pics is only visible at a dump point where the snapshot on screen
  has sprite entries 50-349 in use and changing (about a third of the demo scene), and a seed
  may pick no such point. Every picked set therefore also holds eight fixed points of
  m2_attract_pics (`CONTROL_PTS`): vbl 2174, 2206, 2558, 2670, 2782, 3582, 3742 and 4046.
  Eight, because the control's visibility moves with the build's speed: which snapshot is on
  screen at a given vbl depends on how fast the build renders, so a speed step can make a
  single point blind. Of the two points used until then, vbl 3177 never showed the fault and
  vbl 2300 went blind with step 2's faster build (section 7.2). Each of the eight lies inside a
  stretch of three to eight consecutive points of a scan of every 16th vbl (32 to 112 frames)
  at which the builds of step 1 and of step 2 both show the fault, with 2,800 to 6,800
  differing pixels. The control's pass/fail rule did not change. A later speed step may move
  the snapshots again: the summary's `list_from_v rc=1 N/28` line shows the margin (N frames
  not caught of 28 checked; 20 of 28 at step 2, so the fault is caught at 8). The control
  points are not fresh, so the freshness test and the point count leave them out; the positive
  checks run on them too.
  The planted fault `vref_eq_tag` had the same weakness in the two long stage-1 scenarios: it
  shows only on snapshots that take the late-snapshot rule, which there are the few hundred
  frames before and after the stage's gameplay, and at step 2 the picked sets caught it at 2 of
  25 frames (m2_stage1_long) and 2 of 20 (duo1_stage1). Each has six fixed points too
  (m2_stage1_long: vbl 300, 324, 444, 532, 13092 and 13220; duo1_stage1: vbl 4052, 4084, 4292,
  12818, 12946 and 12962), inside stretches of four to eleven consecutive points of a scan of
  every 8th vbl at which the builds of step 1 and of step 2 both show the fault (1,900 to 7,300
  differing pixels; `build/perf/step2w/scan2.sh`). With them the fault is caught at 7 of 31 and
  8 of 26 frames. No other control was thin at step 2.
- **The probe's range** (changed in step 1 and on 2026-11-22, agreed by the author): the
  game-over frame is the one the 11,000-frame play reports or, when that play reports none,
  the one the long play reports (the same ADF and inputs; `play_long`, 18,000 frames, constant
  `PLAY_LONG` of `tools/verify/m2accept.py`; 14,000 frames until the preparation for step 5,
  section 7.4). The frame moves with the build's speed: step 1's faster build moved it from
  10,400 to 11,550, past the shorter play. The probe's checks did not change; when neither
  play reports a game over the probe has no range and the run fails. The scripted play never
  ends by itself and nothing bounds when the game over comes: over the kept acceptance runs it
  came at frames 10,400-11,800, and the largest move between two builds was 1,150 frames. With
  18,000 frames the margin from the latest game over seen (frame 11,800) to the long play's
  end is 6,175 frames instead of 2,175, and the long play judges 358 checks instead of 278;
  the counts of jobs, controls and conditions did not change. The dependence on a game over
  remains. The acceptance of step 5 saw the game over at frame 12,200 (section 7.5), 5,800
  frames before the long play's end of 18,000; the 11,000-frame play reported none.
- `--expect-playable SHA1` compares the playable ADF; it applies only while the default build is
  meant to stay unchanged, which is step 0 only (eb26b5503fa191da7f6e2ae64fb41a5228eb248e).
  Steps 1-5 change the playable build and run without the option; section 7 gives the new
  SHA-1 of each step.

Step 0 results: on the earlier verification's points with all baseline comparisons, exit 0
(lockstep 185 of 185, pen-exact and MAME-exact 145 of 145, store misses 0, playable ADF equal).
At fresh points (`--seed 2`, 97 points with no overlap, plus the two control points), with
every change of step 0: exit 0, 85 jobs and 20 controls in 12 minutes; lockstep 187 of 187,
pen-exact and MAME-exact 147 of 147, store misses 0, playable ADF equal, the tick-end test
passing and its control failing.

## 3. The per-phase timing report

`tools/build/m2phases.py` (docstring is the reference) builds and runs, from the current
sources, three builds per scenario for 1P, late and 2P, all in parallel (2.5 min, 110 MB):

- `time_NAME`: the timing replay build as `tools/build/m2.py --all` makes it;
- `trace_NAME`: the same replay with the scenario's own tile store and four switches, all off by
  default: `SPR_TRACE=2` (a 128-byte record per render in a ring of 1,024 at the end of store
  region S3, read out every frame), `SPR_EXCL=1` (the clock leaves out VERTB handlers that nest
  inside a phase; a phase in which a logic tick ended is flagged), `R_PHASES=1` (`r_main.s`: the
  time of each call of the render in the record's spare fields) and `R_YIELD=0` (the planning is
  not suspended, so no tick runs inside a phase);
- `tracey_NAME`: the trace build with `R_YIELD=1`, the check of the method.

```sh
PY=tools/.venv/bin/python
$PY tools/build/m2phases.py run --out build/perf/stepN       # exit 0 = every trace run in sync
$PY tools/build/m2phases.py compare build/perf/base build/perf/stepN --out build/perf/stepN/compare.md
```

A trace run is in sync when its replay did not fail, it reached the window's end with the timing
run's tick count, and the game's memory at both window ends equals the timing run's. The
interrupt points and MAME references default to `build/accept/proof/` (`--irqpts-dir`,
`--ref-dir`). The emulator is deterministic: a second run gives the same ADFs and figures.

**Judging a step:** by the timing build's RL_FECCK and display rate; the trace build shows where
a change landed. **Limits:** the trace build's RL_FECCK is 4.0 / 5.5 / 3.0 % below the timing
build's (`R_YIELD=0`: fewer nested handlers, no suspensions); the `R_YIELD=1` build is 3.3 / 2.1 /
1.3 % above (the measurement's own cost) and drops phases in which a tick ended (171 of 660 decode
passes), so compare only its per-call costs. Since step 5 (2026-11-22, section 7.5) the trace
builds leave 8,980 / 27,184 / 27,172 bytes of the resident region (1P / late / 2P; 16 bytes
less with `R_YIELD=1`) and the timing builds 9,772 / 28,000 / 27,988, 60 bytes less in every
build than after the preparation for step 5 (9,040 / 27,244 / 27,232 and 9,832 / 28,060 /
28,048; section 7.4). After step 4 they left 9,040 / 2,488 / 820 and 9,832 / 3,304 / 1,636; the trace builds had
11,252 / 4,700 / 3,032 at the
baseline, 11,284 / 4,732 / 3,064 after step 1, 10,168 / 3,616 / 1,948 after step 2 and 10,104 /
3,552 / 1,884 after step 3 (step 2 added 1,116 bytes of resident code, step 3 64, step 4 1,060,
and 1,064 in the trace builds; step 5 removed 60). The report prints these
figures since the end of step 2 (the rows "free resident bytes (HAL region)", taken from
`resident_bytes_free` in `build/perf/stepN/adf/*.json`; `build/perf/prep3` is the first report
with them). What filled the 62 KB HAL region in the late and 2P builds until that preparation
was the scenario's scripted-input table (`scen_table`, 12 bytes per input change): 26,424 bytes
in the duo1_stage1 builds, 24,768 in m2_stage1_long, 14,460 in m1_stage1 and 24 in the playable
build. (Correction of 2026-11-22: this paragraph named the tile store's tables as the cause,
26,568 bytes of block tables and 2,560 of page tables for the duo1 scenario's store. Those
tables lie at the start of store region S1 and take no resident room.) `tools/build/m2.py` now
places the table in S2 with the replay tables, which already lay there in these builds,
whenever the tables do not all fit in the HAL region; `--tables hal` keeps the old layout. The
m1_stage1 builds keep their table in the HAL region, so the tightest measurement build is
m1_stage1's trace build with 8,980 bytes since step 5 (8,964 with `R_YIELD=1`; 9,040 and 9,024
before it). The playable build has 28,060 bytes free (28,120 before step 5). A step that adds resident code needs room there. A second, smaller limit is
new: in the 2P trace build the tile store now ends 3,484 bytes below the trace ring at the end
of S3 (`m2phases.py` checks it), so a step that grows the store's data in that build could
reach it; code growth does not (section 7.4, "Preparation for step 5").

## 4. Baseline (`build/perf/base`, CCK per render, emulated)

| | 1P | late | 2P |
|---|---:|---:|---:|
| timing build: renders/s; S; renders; blitter phase | 9.376; 1.0535; 675; 128,599 | 8.071; 1.0764; 1,735; 126,341 | 5.120; 1.0771; 865; 168,930 |
| RL_FECCK mean / p50 / p95 | 158,774 / 139,169 / 287,671 | 197,754 / 184,519 / 380,810 | 328,290 / 308,037 / 619,663 |
| trace build: renders; RL_FECCK; pieces; objects | 712; 152,382; 112; 11.8 | 1,882; 186,878; 119; 13.2 | 963; 318,413; 164; 18.8 |
| spr_snap / pf_snap | 15,077 / 11,222 | 16,214 / 11,172 | 18,182 / 10,887 |
| pf_prepare (cell compose) | 14,423 (3,705) | 14,830 (4,029) | 19,338 (7,398) |
| spr_prepare | 89,193 | 121,136 | 227,332 |
| - group / match / dirty / iso / raster | 14,367 / 4,077 / 2,132 / 983 / 5,903 | 15,563 / 5,123 / 2,549 / 1,028 / 5,604 | 21,097 / 7,075 / 4,027 / 1,607 / 7,899 |
| - cache pass (tile, composed accesses) | 10,335 (27.9, 6.5) | 14,470 (34.5, 6.6) | 28,722 (67, 9.8) |
| - tile decode (misses; per miss) | 17,308 (6.8; 2,560) | 40,468 (15.6; 2,586) | 100,035 (39.1; 2,560) |
| - CPU composition; composition blocks (calls; per call) | 3,048; 13,903 (26.7; 521) | 3,600; 16,596 (32.7; 508) | 6,433; 27,740 (56; 494) |
| - restore blocks (calls; per call) | 7,091 (6.3; 1,118) | 7,106 (6.8; 1,042) | 10,296 (10.8; 955) |
| pf_emit / spr_emit / list, end, submit | 560 / 15,638 / 1,474 | 550 / 16,568 / 1,494 | 602 / 35,114 / 1,496 |
| - draw blocks (calls; per call; HUD part) | 14,487 (7.7; 1,885; 6,427) | 15,422 (8.4; 1,839; 5,390) | 33,971 (20.1; 1,687; 9,755) |
| the 7 calls / sprite renderer / nested VERTB handlers | 147,586 / 108,012 / 2,923 | 181,964 / 143,049 / 3,125 | 312,952 / 266,391 / 3,638 |

The timing figures agree with m2.md 4.1 within 0.5 % and the phases with spr-renderer.md 8.5
within 3 %, but for the HUD part (-4 %, another render set) and the cost per restore call (sums
divided here, per-render ratios averaged there).

## 5. Steps against phases

The baseline each step can act on (trace build, 1P / late / 2P) next to its estimate (1P / 2P):

| Step | Phases | Baseline | Estimate |
|---|---|---:|---:|
| 1 | tile decode + cell compose | 21.0k / 44.5k / 107.4k | 8k / 45k |
| 2 | composition + restore + draw blocks (the restore search inside) | 35.5k / 39.1k / 72.0k | 14k / 25k |
| 3 | spr_snap (the sprite-list parse) | 15.1k / 16.2k / 18.2k | 10k / 10k |
| 4 | group | 14.4k / 15.6k / 21.1k | 11k / 20k |
| 5 | cache pass + match | 14.4k / 19.6k / 35.8k | 8k / 15k |

Not in a step (1P): pf_snap 11.2k, pf_prepare without cells 10.7k, raster 5.9k, dirty 2.1k, iso
1.0k, CPU composition 3.0k, pf_emit 0.6k, tail 1.5k, set-up 1.9k. Step 4's 2P estimate is 95 % of
the grouping it acts on, step 3's 55-66 % of spr_snap.

Step 3 as built (section 7.3) found that the upload hook alone cannot shorten the parse: other
game routines write visible entries into sprite entries 50-349, so the snapshot must read every
entry. The step made the parse loops cheaper instead: spr_snap is now 10.9k / 11.7k / 13.3k
(15.0k / 16.2k / 18.2k after step 2). What is left of it is one read per empty entry, two reads
per written entry outside the window, and the records. Step 4 therefore also acts on spr_snap,
with the part moved to it from step 3 (section 1).

Step 4 as built (section 7.4) acts on both phases, with estimates revised to 4.5k / 5k for
spr_snap and 6k / 8k for group (1P / 2P):

- **spr_snap** is now 6.2k / 6.5k / 8.2k (10.9k / 11.7k / 13.3k after step 3). The game's
  sprite-RAM writers mark the 8-entry blocks they write, and a tick-end snapshot parses the
  marked blocks, the records and a few boundary entries and copies the pieces of the other
  blocks from the previous list. What is left: the records, the copy of the kept pieces, the
  2.3-2.8 marked blocks per snapshot interval (mean), and the snapshots that keep nothing and
  parse every block (3 % of the snapshots in m1_stage1, 16 % in m2_attract_pics);
- **group** is now 9.7k / 10.8k / 14.5k (14.6k / 15.8k / 20.9k after step 3). The grouping takes
  an old group over when its pieces are the same as in the previous piece list, which holds for
  the groups of the fixed entries (HUD and fixed slots) and for few groups of the record list.
  What is left: the comparison and copy of the groups taken over, and the fresh grouping of the
  others. The record side of the grouping is untouched: the premise check's regression put it
  at 5.8k / 6.6k / 9.4k of the grouping (rough; 8.6k / 7.3k / 11.4k on the fixed side), and the
  record list changes too much between snapshots for a take-over (17-25 % of the records are
  identical at the same index). The metasprite hook, which would have acted on it, was not built.

Step 5 as built (section 7.5) acts on both its phases, with the estimate revised to 6k / 15k
(1P / 2P):

- **cache pass** is now 5.1k / 6.5k / 11.9k (9.1k / 12.9k / 25.4k after step 4). A tile miss is
  handled inside the tile run, from the failed lookup and without a call; the composed-cache
  lookup and insert make no call and save no registers on their common path. What is left: per
  tile access the hash lookup, the move in the LRU list and the stamp; per tile miss the victim
  search, the hash and list updates and the queued decode; per composed lookup the head and
  piece compare; per composed miss the ring walk; and the present-stamp loop, which is
  unchanged. The groups taken over by the grouping still look their entries up (2.6 / 1.9 / 2.8
  composed lookups per render before the step). Of the 2P drop, about 0.9k came from fewer tile
  misses per render, not from the code (section 7.5);
- **match** is now 2.3k / 2.4k / 3.0k (4.7k / 5.5k / 7.1k after step 4). The key is computed
  inline, the buckets are cleared by `movem`, the old list goes into them with a running pointer
  and the in-order piece compare is inline. What is left: the bucket clear and the old list's
  insertion once per render, the tests per candidate, and the order check, which is unchanged.

Together the two phases are 7.3k / 8.9k / 14.9k, against 14.4k / 19.6k / 35.8k at the baseline.

## 6. Measurements made in step 0

These are the measurements m2.md section 8 listed as missing.

### 6.1 Lag

`tools/.venv/bin/python tools/build/m2run.py lag --run DIR[@W0-W1] ... [--json FILE]` reads a
run's renders.csv. Render latency = snapshot to screen per shown render (m2.md 2.3); shown lag =
(vbl - 1) minus the displayed tag, per frame of the window: how old the picture on screen is.
Columns <=2 .. >=25: % of the renders with that latency in frames (acceptance timing runs).

| run | renders | latency p50 / p95 / max | <=2 | 3-4 | 5-6 | 7-8 | 9-12 | 13-16 | 17-24 | >=25 | shown lag p50 / p95 / max |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1P | 675 | 5 / 8 / 12 | 2 | 29 | 47 | 18 | 4 | - | - | - | 8 / 13 / 20 |
| late | 1,735 | 6 / 11 / 18 | 11 | 19 | 31 | 21 | 16 | 2 | 0 | - | 10 / 19 / 32 |
| 2P | 865 | 9 / 19 / 28 | 3 | 9 | 15 | 19 | 28 | 16 | 9 | 1 | 16 / 33 / 49 |
| 1P, overlap | 706 | 5 / 8 / 11 | 1 | 37 | 46 | 13 | 3 | - | - | - | 7 / 13 / 18 |
| late, overlap | 1,814 | 6 / 11 / 194 | 10 | 22 | 32 | 20 | 13 | 1 | 0 | 0 | 9 / 18 / 30 |
| 2P, overlap | 921 | 9 / 17 / 25 | 3 | 11 | 17 | 18 | 29 | 14 | 7 | 0 | 15 / 30 / 46 |

The start screen: 2 / 2 frames (m1_attract), 1 / 4 in m1_demo and m2_attract_pics. Single
outliers leave p50 and p95 unchanged: one render that spans a long logic tick (hal.md 13.8) takes
about 1,940 frames in m1_demo and m2_attract_pics, and the late window starts on a render across
the stage's long tick in the overlap runs (192-194 frames).

### 6.2 Dirty skip and isolated objects (design section 10, row 6)

World objects not redrawn: 13.7 / 21.0 / 15.5 % (1P / late / 2P, timing build); 36 / 44 / 37 %
with the HUD strips. Isolated objects: 15.4 / 12.8 / 7.1 % of the drawn, 9.8 / 7.2 / 4.5 % of all.

### 6.3 HUD redraw on scroll renders (design section 10, row 8)

Scroll renders are 35.7 / 16.7 / 24.0 % of the renders. HUD on scroll renders against the others,
1P (2P): strips 8.0 / 1.5 (12.0 / 3.8); draw CPU 13.5k / 2.5k (20.0k / 6.5k); draw + restore
plane-words 9,841 / 1,408 (14,572 / 3,643; the design counted 9,952). At the timing build's
average 4.72 CCK per plane-word of all blits that is about 46k / 6.6k CCK of blits (crude; the
design's model prices the same words at 33.5k).

### 6.4 Boot time at floppy speed

`tools/.venv/bin/python tools/amiga/m2play.py --boot-time --adf X.adf [--out DIR]` (17 s; needs the
build report X.json beside the ADF) at the drive's own speed (`puae_floppy_speed=100`, exact CPU,
no immediate blits). The playable ADF (eb26b550), seconds = frames / 50:

| phase | frames | seconds |
|---|---:|---:|
| Kickstart, to the bootblock in memory | 79 | 1.58 |
| loading 637,952 bytes (23.3 KB/s) | 1,370 | 27.40 |
| the bootblock's copy to the load address; the HAL starts | 9 | 0.18 |
| unpacking (Shrinkler, in the HAL): the image 515, the store 999 frames | 1,512 | 30.24 |
| the game's start to the first render shown | 33 | 0.66 |
| **power-on to the game's first picture** | **3,003** | **60.06** |

The first attract picture follows 23 frames later. The store unpacks 280,843 bytes to 371,798 in
19.98 s (18.2 KiB/s); stored raw it would load 90,955 bytes more (+3.9 s), about 16 s net. There
is no calibration phase before the game's entry: the unpacking ends in the entry's frame.

### 6.5 The tick-end render path

`tools/amiga/m2test.py run --modules all=real --suite tickend --out D` (switch `M2T_TE` in
`m2test.s`, off by default) plays the HAL's main loop: each tick applies a state, spins for the
state's tick length, then calls `r_tickend`. Five cases on m1 reference dumps (scroll, new
screens with blits running, long plannings, VERTB fallbacks, scroll with moving sprites): 800
frames, 770 checked, 770 exact, 662 ticks; tick ends with a suspended planning, with blits
running and with the renderer free all occur, 488 resumes and 5 plannings completed inside a
VERTB. With `--plant` (`M2T_TEFAULT`: a tick writes its VRAM into a suspended planning's shadows)
the snapshot check fails in 464 frames. Both runs are part of the acceptance command. Not seen:
a tick end with the blits done and the swap pending.

## 7. Results per step

Measured = the step's own saving in the timing builds' RL_FECCK per render (CCK, 1P / 2P), in
brackets the total against the baseline (the baseline's row holds its RL_FECCK); acceptance =
the exit code of the acceptance command.

| Step | Estimate 1P / 2P | Measured 1P / 2P | Renders/s 1P / 2P | Acceptance |
|---|---:|---:|---:|---|
| baseline | - | 158,774 / 328,290 | 9.376 / 5.120 | exit 0 with seed 2 (section 2) |
| 1 | 8k / 45k | 8,589 / 43,477 | 9.670 / 5.604 | exit 0 with seed 2 (7.1) |
| 2 | 14k / 25k | 20,152 / 38,614 (total 28,740 / 82,091) | 10.388 / 6.114 | exit 0 with seed 2 (7.2) |
| 3 | 10k / 10k | 4,725 / 5,511 (total 33,465 / 87,602) | 10.596 / 6.214 | exit 0 with seed 2 (7.3) |
| 4 | 11k / 20k; revised to 10.5k / 13k (7.4) | 12,281 / 19,375 (total 45,746 / 106,978) | 11.151 / 6.504 | exit 0 with seed 2, for part a and for the final tree (7.4) |
| 5 | 8k / 15k; revised to 6k / 15k (7.5) | 7,774 / 23,635 (total 53,520 / 130,613) | 11.581 / 6.987 | exit 0 with seed 2 (7.5) |

### 7.1 Step 1: plane-pair blocks and the decoder's own unpack loop (2026-11-22)

**Built.** Store format MST1 version 2. A block still unpacks (ZX0) to 128 bytes, a byte per
pair of pixels, but the byte now holds the pair's four planes as bit pairs (bits 7-6 plane 2,
5-4 plane 0, 3-2 plane 3, 1-0 plane 1, the left pixel in the higher bit) instead of two chunky
nibbles. `gfx_decode` converts a row with 4 delta swaps instead of 7 and has its own ZX0 unpack
loop (`gfx_unzx0`, derived from the upstream depacker); each of its loops (unpack, lines,
flipped lines) is under 256 bytes. A directory of another format version counts as "no store".
The reference is the header of `src/hal/gfx.s` and the format docstring of
`tools/build/stores.py`; spr-renderer.md 6 describes the steps.

**Why not plain bitplane rows** (the plan's wording): they were measured first and pack 16-24 %
worse over the m2 set, which does not fit the store regions. The plane-pair byte is a
byte-for-byte renaming of the chunky byte, so every block packs to exactly its old size and the
regions are unchanged (S1 / S2 / S3 free 12 / 42 / 3,998 bytes in the playable build, as
before).

**Measured** (`build/perf/step1` against `build/perf/base`: the full table is `compare.md`
there, the report `report.md`; CCK per render, emulated), baseline -> step 1:

| | 1P | late | 2P |
|---|---:|---:|---:|
| timing build: RL_FECCK mean | 158,774 -> 150,186 (-8,589) | 197,754 -> 179,375 (-18,379) | 328,290 -> 284,812 (-43,477) |
| RL_FECCK p50 | 139,169 -> 136,525 | 184,519 -> 169,206 | 308,037 -> 266,375 |
| RL_FECCK p95 | 287,671 -> 247,470 | 380,810 -> 322,470 | 619,663 -> 530,811 |
| renders/s | 9.376 -> 9.670 | 8.071 -> 8.521 | 5.120 -> 5.604 |
| trace build: tile decode | 17,308 -> 11,568 (-33 %) | 40,468 -> 26,880 (-34 %) | 100,035 -> 61,986 (-38 %) |
| - per tile miss; misses per render | 2,560 -> 1,746; 6.8 -> 6.6 | 2,586 -> 1,734; 15.6 -> 15.5 | 2,560 -> 1,706; 39.1 -> 36.3 |
| cell compose | 3,705 -> 2,609 | 4,029 -> 2,854 | 7,398 -> 4,924 |
| spr_prepare | 89,193 -> 82,553 | 121,136 -> 106,601 | 227,332 -> 184,567 |

The saving is 107 % of the estimate in 1P and 97 % in 2P. It landed where the step acts: a tile
miss costs a third less (the microbenchmark gives 2,217 -> 1,605 CCK per tile, spr-renderer.md
8.2), and cell composition, which decodes its tiles with the same routine, fell by 29-33 %. In
2P the trace build also has fewer misses per render (another render set: 1,052 renders against
the baseline's 963). All six trace runs are in sync; the trace builds' RL_FECCK is 3.6 / 4.7 /
4.8 % below the timing builds', the `R_YIELD=1` builds' 3.6 / 3.2 / 2.3 % above.

**Acceptance** (`--out build/accept/step1b --seed 2 --ref-cache build/accept/refcache`, without
`--expect-playable`): exit 0; 85 jobs, 20 controls, 326 conditions; lockstep 187 of 187;
pen-exact and MAME-exact 147 of 147; store misses 0; the every-frame probe exact on 581 of 581
frames (11,530-12,110). The first run (`build/accept/step1`) failed on the probe only (exit 1,
323 conditions held): the game over had moved past the 11,000-frame play. The probe's range
rule was changed for it (section 2), its checks were not. A re-run after a comment-only change
(the original depacker's licence notice in `gfx.s`; `build/accept/step1c`, with
`--expect-playable` set to the SHA-1 below) also exits 0, with the hashes of all its builds equal
to those of `build/accept/step1b`.

**Playable ADF:** SHA-1 b526408ea9440775bb59de851abadb39ba54f92b (step 0: eb26b550...); loaded
bytes 637,952 -> 639,488; free resident bytes 30,332 -> 30,364.

**Not done:** an independent review of the new unpack code and the version-2 store format (they
have the acceptance only), and a rebuild of the benchmark disk: the disk that ran on real
hardware predates this step. Both are in STATUS.md's list of deferred verifications.

### 7.2 Step 2: list calls for the block writers and a `bfffo` restore search (2026-11-22)

**Built.** The blit queue (`src/hal/blit.s`, interfaces in `src/hal/m2api.i`) has three new
entry points that take a list instead of one element: `bq_composen` (pairs of tile entry and
slot destination for one slot width), `bq_copy8n` (rectangles: source, destination, words,
lines) and `bq_objects` (`BO_*` descriptors). Each saves the registers, tests the gate and
counts once per list and keeps the pointer state in registers over its loop (macro `QPTRF`);
the composition loop is 112 bytes and the copy loop about 240. `bq_objects` loops over the
unchanged `bq_e_object`. The room test is still made per element: an element that finds no
room, and every element in direct mode or while calls are queued, goes through the plain entry
point (`bq_compose`, `bq_copy8`, `bq_object`) with all elements after it, so linking, parking,
the overflow queue and its replay are the old code. No block format, chain content or queue
format changed. In `src/hal/spr.s`:

- `spr_emit_comp` puts a composed object's pieces into a 16-pair list on the stack (128 bytes)
  and calls `bq_composen` once per 16 pieces;
- `spr_emit_rest` finds the word runs with `bfffo` (lowest set bit, carry through the run)
  instead of testing bit by bit, and puts the rectangles into an 8-entry list on the stack (96
  bytes) that `bq_copy8n` writes: the same rectangles in the same order;
- `spr_draw` fills the next descriptor of a 6-entry list on the stack (192 bytes), and
  `spr_bo_flush` hands the list to `bq_objects` when it is full, at the draw loop's end, and
  before the iso restore (`bq_copy8`) of an object drawn piece by piece, so the block order is
  kept.

The stub blit module has the three calls as loops over its plain entry points. In the
diagnostic builds the counts keep their meaning per element (pieces, rectangles, descriptors),
and the HUD time (`SV_T_HUD`) is one interval per stretch of HUD strips, with the list flushed
at both ends, instead of one per strip. The references are hal.md 11 and spr-renderer.md
4.3-4.5 and 5.3.

**Measured** (`build/perf/step2`: `compare_step1.md` is against `build/perf/step1`, `compare.md`
against `build/perf/base`, the report is `report.md`; CCK per render, emulated), step 1 ->
step 2:

| | 1P | late | 2P |
|---|---:|---:|---:|
| timing build: RL_FECCK mean | 150,186 -> 130,034 (-20,152) | 179,375 -> 156,048 (-23,327) | 284,812 -> 246,199 (-38,614) |
| RL_FECCK p50 | 136,525 -> 116,416 | 169,206 -> 145,187 | 266,375 -> 230,082 |
| RL_FECCK p95 | 247,470 -> 209,097 | 322,470 -> 287,088 | 530,811 -> 467,034 |
| renders/s | 9.670 -> 10.388 | 8.521 -> 9.232 | 5.604 -> 6.114 |
| trace build: composition blocks | 13,398 -> 3,265 (-76 %) | 16,037 -> 4,017 (-75 %) | 26,341 -> 6,378 (-76 %) |
| - per piece; pieces per render | 515 -> 132; 24.7 | 504 -> 130; 31.0 | 495 -> 124; 51.5 |
| restore blocks | 6,960 -> 3,400 (-51 %) | 7,055 -> 3,308 (-53 %) | 9,872 -> 4,134 (-58 %) |
| - per rectangle; rectangles per render | 1,114 -> 544; 6.3 | 1,039 -> 488; 6.8 | 962 -> 414; 10.0 |
| draw blocks | 14,724 -> 12,441 (-16 %) | 15,294 -> 13,204 (-14 %) | 31,967 -> 25,730 (-20 %) |
| - per object; objects per render | 1,883 -> 1,629; 7.6 | 1,843 -> 1,595; 8.3 | 1,687 -> 1,421; 18.1 |
| - of it HUD strips | 6,360 -> 5,513 | 5,288 -> 4,592 | 9,237 -> 7,612 |
| spr_prepare | 82,553 -> 68,671 | 106,601 -> 89,378 | 184,567 -> 153,627 |
| spr_emit | 15,879 -> 13,679 | 16,442 -> 14,417 | 33,108 -> 26,936 |
| trace build: RL_FECCK mean | 144,833 -> 128,424 | 170,992 -> 151,456 | 271,088 -> 233,371 |

The saving is 144 % of the estimate in 1P and 154 % in 2P (20,152 and 38,614 CCK against 14k
and 25k), 13.4 / 13.0 / 13.6 % of step 1's RL_FECCK. Against the baseline the timing builds
stand at 158,774 -> 130,034 (-28,740, 18 %) in 1P, 197,754 -> 156,048 (-41,706, 21 %) late and
328,290 -> 246,199 (-82,091, 25 %) in 2P, and at 9.376 -> 10.388, 8.071 -> 9.232 and 5.120 ->
6.114 renders per second. The saving landed where the step acts: the three block phases
together fell by 16.0k / 17.9k / 31.9k in the trace builds (the counts per render in the table
are step 2's). The phases the step does not touch hardly moved: group +15 / -13 / -133, cache
pass -127 / -236 / -922, tile decode +25 / -1,120 / -3,593; in 1P every other phase moved by
under 2 %, so no hot loop went into a cache conflict. The late and 2P builds rendered another
set of snapshots with fewer tile misses (2P trace build: 1,031 renders against 947, 4.8 %
fewer tile misses per render), so part of their saving is the render mix, not the code: about
5k in 2P (est.). In 1P the timing build's saving is 3.7k above the trace build's; that
difference was not isolated. All six trace runs are in sync; the trace builds' RL_FECCK is 1.2
/ 2.9 / 5.2 % below the timing builds'. A run of the tree before the step
(`build/perf/step2_before`) equalled `build/perf/step1` exactly (the report and all nine ADF
hashes).

**What is left in the draw blocks.** They gained least, about 250-270 CCK per object (1,883 ->
1,629 in 1P, 1,687 -> 1,421 in 2P): the list call saves the per-call overhead, but
`bq_e_object`, which writes an object's blocks, is unchanged, and its common path (about 530
bytes) does not fit the 68020's 256-byte instruction cache. That is what is left of this
lever.

**Acceptance** (`--out build/accept/step2b --seed 2 --ref-cache build/accept/refcache`, without
`--expect-playable`): exit 0; 86 jobs, 20 controls, 328 conditions; lockstep 193 of 193;
pen-exact and MAME-exact 153 of 153; store misses 0; the every-frame probe exact on 581 of 581
frames (11,205-11,785). m2_attract_pics has 28 checked points now (20 fresh and the 8 control
points): exact at 28 of 28 without a planted fault, and `list_from_v` is caught at 8 of 28.

The step's last run came after two additions that leave `src/` unchanged: the fixed points for
the `vref_eq_tag` control (section 2) and the free resident bytes in the per-phase report
(section 3). With the same options and `--out build/accept/prep3`: exit 0; 86 jobs, 20
controls, 328 conditions; lockstep 205 of 205; pen-exact and MAME-exact 165 of 165; store
misses 0; the playable ADF unchanged. `vref_eq_tag` is caught at 7 of 31 frames in
m2_stage1_long and 8 of 26 in duo1_stage1 (2 of 25 and 2 of 20 before). `build/perf/prep3`
repeats the measurement with the new rows: every figure equals `build/perf/step2`.

The first run (`build/accept/step2`, still with the control points vbl 2300 and 3177) failed on
one item (exit 1, 326 conditions held): the negative control
`plant_m2_attract_pics_list_from_v` passed, with 22 of 22 frames MAME-exact although the fault
was planted. The check without the fault was exact too (22 of 22): a blind control, not a
rendering fault. The cause: the fault shows only where the snapshot on screen has sprite
entries 50-349 in use and changing. At step 1 it showed at one frame of the 22 (vbl 2300,
snapshot tag 2290, 2,979 differing pixels; vbl 3177 never showed it). Step 2's faster build
has another snapshot on screen at vbl 2300 (tag 2283), where the fault changes nothing. A scan
of every 16th vbl of the demo scene (vbl 2030-5094, 193 points; `build/perf/step2w/scan.sh`
and `scan_report.py`, logs in `build/accept/step2scan`) on the exact builds of step 2 and of
step 1 (`build/accept/step1c`) found the check without the fault exact at 193 of 193 points on
both builds, and the fault visible at 67 points on step 2's build, at 60 on step 1's and at 53
on both: about a third of the demo scene. The repair, decided by the author: `CONTROL_PTS`
holds eight points now, each inside a stretch where both builds show the fault (section 2).
The control's pass/fail rule did not change.

Two checks changed with the step:

- `tools/verify/m2accept.py` has one more regression job, `reg_blittest_lists` (section 2). The
  list writers' page-crossing branches and their no-room exit are covered by this run only.
- `tools/amiga/blittest.py`, the G_M check (the shown-buffer margin, hal.md 13.4). With the
  larger `blit.s`, G_M variant 0 reported the bit changing outside line 0, at (312, 1), in all
  three of its jobs; with the previous `blit.s` in the same tree it passes. The emulated V
  counter steps after hpos 1, so the first colour clocks of line 0 still read as the line
  before; at step 1 the earliest sighting was hpos 2, now it is hpos 1 with raw line 312,
  after a read at (312, 220). The check now counts a read that first shows the INTREQ bit as
  line 0 when its raw line is 312 (the last line: the test's frames have 313), the read before
  it has the same raw line, and its hpos is lower. The same pattern on line 311 still fails.
  The job's JSON lists such reads as `reads_at_frame_wrap`. The cause is the test's sampling
  phase, which moves with the code layout; G_M does not call the block writers.

**Playable ADF:** SHA-1 28bc0809fc550011514e766133042339aef44bae (step 1: b526408e...); loaded
bytes 639,488 -> 640,512 (`boot_read_bytes` of the build's JSON; the payload before rounding
to sectors 639,176 -> 640,104); free resident bytes 30,364 -> 29,244.

**Resident room.** The step adds 1,116 bytes of resident code to every timing and trace build
(1,120 to the playable build). Free resident bytes, step 1 -> step 2, 1P / late / 2P
(`resident_bytes_free` in `build/perf/stepN/adf/*.json`):

| Build | Step 1 | Step 2 |
|---|---:|---:|
| timing | 12,072 / 5,544 / 3,876 | 10,956 / 4,428 / 2,760 |
| trace (`R_YIELD=0`) | 11,284 / 4,732 / 3,064 | 10,168 / 3,616 / 1,948 |
| trace (`R_YIELD=1`) | 11,268 / 4,716 / 3,048 | 10,152 / 3,600 / 1,932 |

The 2P builds are the tight ones: about 1.9 KB is left for steps 3-5.

**The planning stack.** The lists live on the planning stack: `spr_emit` holds 192 bytes more
and `spr_prepare` 128 or 96 bytes more while the list calls run. The stack is 1,324 bytes
(`MAP_R_VARS+RV_SIZE` to `MAP_R_VARS_END`, $17F2D4-$17F800). A narrow check
(`build/perf/step2w/stackprobe.py`) read its low-water mark from the chip RAM dumps at the
window ends of the nine `m2phases.py` runs (the first byte ever written, counted from the
stack's top): 450-454 bytes in every run with step 1's code, 471-677 bytes with step 2's
(deepest in the 2P timing and `R_YIELD=1` builds, 677), so at least 647 bytes were never
written. The method misses zero bytes pushed at the very bottom (a few bytes at most).
The same reading over the 205 dumps of an acceptance run of this code (`build/accept/step2`: the
six scenarios' exact and timing runs, the overlap builds and the four other CPU models) gives
449-677 bytes, against 392-454 for step 1 (`build/accept/step1c`).

**Not done:** an independent review of the three list writers, the `bfffo` run search and the
stack lists (they have the acceptance and the `blittest --lists` run only; in STATUS.md's list
of deferred verifications), and an object writer whose loop fits the instruction cache. The
benchmark disk still predates steps 1 and 2.

### 7.3 Step 3: a cheaper snapshot parse, without the upload hook (2026-11-22)

**Built.** The step was planned as the upload hook. The hook was examined and not adopted (the
next paragraph); the snapshot's parse was made cheaper instead. Only `src/hal/spr.s` changed: no
game patch, no entry in the patch list, no interface, no check and no test tool. The three paths
of `spr_snap` and what they read are unchanged (spr-renderer.md 2). The two parse loops are new:

- `spr_parse_buf` parses a run of entries of the sprite buffer (count 0..1,024, any start;
  rewritten, the former `spr_parse_more` is part of it):
  - never-written entries are skipped eight at a time: the X and attribute longs of eight
    entries are ORed and tested with one branch. The test is the one the parse had before (an
    entry whose X and attribute words are both zero is not parsed), so it needs no
    precondition and no table;
  - a block with a written entry is parsed entry by entry from its start, and so is the run of
    written entries that follows it, up to its first empty entry; then blocks again. The
    written entries lie in long runs, so testing every block of a run again would waste reads;
  - a written entry takes the Y window test first (the attribute comes from the long already
    read; one biased compare), then X, then the tile and the blank flag;
  - a piece is written as two longs instead of three words and two bytes, and the HUD flag
    comes from the entry's address;
- `spr_parse_rec` parses the records: X, attribute and tile come from one long read of the
  record and Y from a byte read, 2 reads instead of 5; the piece is written as two longs. The
  long read is at any alignment, which the 68020 allows (a note for the A500 profiles);
- `spr_snap` lost two dead instructions, reloads one register after its first `spr_parse_buf`
  call and calls the check of `SPR_SNAPCHK` at its end (below).

The loops were made in two rounds, each measured: the first, with the block skip, brought
spr_snap to 12,521 / 13,378 / 15,210 (1P / late / 2P, trace builds); the second added the runs
of written entries and the record's long read. The new loops are about 215 bytes. Nothing in
them depends on HAL state, on the boot order or on a state a test harness loads: the entries are
visited in sprite-RAM order, an entry is skipped unparsed only by the old test, Y before X
changes which test rejects an entry and not which entries are accepted, and the tile, its
modulo, the blank flag and the output fields are the old arithmetic.

**Why the upload hook was not adopted.** The hook's premise was that after the upload the HAL
knows what sprite entries 50-349 hold, so that the snapshot can take the records and skip those
entries. The Amiga chip RAM dumps of the exact runs of the acceptance before the step
(`build/accept/prep3/runs/exact_*`, counted by `build/perf/step3w/stats2.py`) refute it. Counted
are the entries above the high-water entry whose tile words are non-zero and whose high bytes
are not the residue the upload leaves, that is, visible entries that another game routine wrote:

| Scenario, dumps | Such entries | Of them in the window |
|---|---:|---:|
| m1_stage1, every gameplay dump (vbl 579-4363; high water at entry 67-142) | 50 | 0 |
| m1_stage1, vbl 426 | 197 | 82 |
| duo1_stage1, vbl 4052 / 4084 | 200 / 198 | 102 / 45 |
| duo1_stage1, vbl 12946 and 12962 (high water at entry 115) | 200 | 168 |
| m2_attract_pics, 20 of 32 dumps | 200 | not reported |

duo1_stage1 also has entries below the high water that other routines rewrote (2.2 per dump on
average). The code map agrees ([code-map.md](code-map.md) 5.1): the game's text writer and its
fixed-slot writers take the entry number as an argument. So "nothing but the upload writes a
visible entry into 50-349" is false, and it cannot be checked at snapshot time without reading
the entries, which is the cost the hook was meant to remove. A snapshot that trusted the upload
and skipped the entries above the list would have dropped the 168 pieces of the duo1_stage1
case. The hook alone gives the snapshot nothing. A renderer that read a copy of the records
while the upload no longer wrote entries 50-349 would save the upload's writes in the vblank
body, but nothing in the snapshot, because those entries must still be read.

For a later hook, the upload was read again: the vblank body calls it right after clearing the
list bit (call site at image $004D9A) and uses no flags after the call. It behaves as
spr-renderer.md 2 describes: each record goes into five words of the entries from 50 on, with
no upper limit; the new end becomes the high-water pointer, and when the old pointer lies above
it the tile words of the entries from the new end through the old pointer's entry are cleared.
It restores all registers and uses 24 bytes of stack under the return address.

**Measured** (`build/perf/step3`: `compare_step2.md` is against `build/perf/prep3`, which is
step 2, `compare.md` against `build/perf/base`, the report is `report.md`; CCK per render,
emulated), step 2 -> step 3:

| | 1P | late | 2P |
|---|---:|---:|---:|
| timing build: RL_FECCK mean | 130,034 -> 125,309 (-4,725, -3.6 %) | 156,048 -> 149,859 (-6,189, -4.0 %) | 246,199 -> 240,687 (-5,511, -2.2 %) |
| RL_FECCK p50 | 116,416 -> 112,066 | 145,187 -> 138,155 | 230,082 -> 226,161 |
| RL_FECCK p95 | 209,097 -> 208,438 | 287,088 -> 278,297 | 467,034 -> 453,097 |
| renders/s | 10.388 -> 10.596 | 9.232 -> 9.507 | 6.114 -> 6.214 |
| trace build: spr_snap | 15,042 -> 10,857 (-27.8 %) | 16,177 -> 11,655 (-28.0 %) | 18,174 -> 13,310 (-26.8 %) |
| group (untouched) | 14,421 -> 14,592 | 15,575 -> 15,822 | 20,804 -> 20,926 |
| spr_prepare | 68,671 -> 68,775 | 89,378 -> 88,121 | 153,627 -> 152,696 |
| spr_emit | 13,679 -> 13,678 | 14,417 -> 14,507 | 26,936 -> 26,822 |
| trace build: RL_FECCK mean | 128,424 -> 124,321 | 151,456 -> 145,692 | 233,371 -> 227,493 |

Against the baseline the timing builds stand at 158,774 -> 125,309 (-33,465, 21.1 %) in 1P,
197,754 -> 149,859 (-47,895, 24.2 %) late and 328,290 -> 240,687 (-87,602, 26.7 %) in 2P, and at
9.376 -> 10.596, 8.071 -> 9.507 and 5.120 -> 6.214 renders per second. The saving landed where
the step acts: spr_snap fell by 4,185 / 4,522 / 4,864 in the trace builds. The phases the step
does not touch hardly moved: group +171 / +247 / +122 (0.6-1.6 %), and pf_snap, pf_prepare and
spr_emit by 1.0 % at most. The timing builds' saving is 0.5k / 1.7k / 0.6k above spr_snap's in
the trace builds; that difference was not isolated (the timing builds rendered 15 / 60 / 18
more snapshots in the window than at step 2). All six trace runs are in sync; the trace builds'
RL_FECCK is 0.8 / 2.8 / 5.5 % below the timing builds'. The report equals, byte for byte, that
of the last run made while the step was built (`build/perf/step3w/ph2`). A run of the tree
before the step (`build/perf/step3_before`) equalled `build/perf/prep3` exactly (the report and
all nine ADF hashes).

**The saving against the estimate.** 4,725 and 5,511 CCK against 10k and 10k: 47 % of the
estimate in 1P and 55 % in 2P (6,189 late). That is under half the estimate in 1P, so by the
plan's rule (section 1) the series stopped for a decision. The author decided on 2026-11-22:
the result is kept as step 3, and dirty flags on the game's fixed-entry writers, together with
the upload hook, move to step 4, which patches the metasprite code anyway. Step 4's agreed
estimate (11k / 20k) is for the metasprite hook and the reuse of groups and is unchanged. The
moved part is expected to save most of the 5-6k CCK that the entries outside the record list
still cost (est.; not yet an agreed figure, to be agreed when step 4 starts).

**What is left of spr_snap** (10.9k / 11.7k / 13.3k): one read per empty entry, which is the
floor as long as the HAL does not know who writes; two reads per written entry outside the
window; and the records. The same dumps give the split per snapshot. Of the 724 fixed entries
(0-49 and 350-1023), 540-590 were never written, 110-126 are written but outside the window in
Y (parked; none is outside in X) and 7-70 are in the window. Of entries 50-349 above the high
water, 185-212 were never written, 10-27 are retired (tile cleared) and 35-140 come from other
routines. So a snapshot has about 750 empty entries, not the 900 assumed, and 160-200 written
but invisible ones, which were the second cost. An empty entry was also cheaper than the 10-11
CCK assumed: the block skip, about 560 entries at one read each, saved 2.5k in all. The parse
alone cannot reach the 10k estimate under this step's rules. The levers left:

- dirty flags on the fixed-entry writers (moved to step 4): the game's clear, its fill, its
  text writer and the two metasprite writers each mark the 8-entry blocks they touch in a
  128-bit map; the snapshot then parses the marked blocks only and keeps the previous pieces of
  the others. The upload hook makes sense only together with this: entries 50-349 are then
  covered by the same map;
- smaller, in the HAL only, not tried: rejecting a parked entry by Y alone where Y decides (one
  read instead of two; the parked entries' Y values have to be known first), a few hundred CCK
  (est.).

**Acceptance** (`--out build/accept/step3 --seed 2 --ref-cache build/accept/refcache`, without
`--expect-playable`): exit 0 at the first run; 86 jobs, 20 controls, 328 conditions; lockstep
205 of 205; pen-exact and MAME-exact 165 of 165; store misses 0; the every-frame probe exact on
581 of 581 frames (11,205-11,785; the play's game over at frame 11,225, as at step 2). No
check, control point or test tool changed in this step. The planted faults' margins, as the
number of compared frames at which the fault is caught:

| Planted fault | m2_stage1_long (of 31) | duo1_stage1 (of 26) | m2_attract_pics (of 28) |
|---|---:|---:|---:|
| `fgy_plus1` | 28 | 23 | 20 |
| `bgx_plus1` | 31 | 26 | 26 |
| `list_from_v` | 14 | 16 | 7 |
| `vref_eq_tag` | 9 | 8 | 11 |
| `vref_minus1` | 22 | 22 | 13 |

The thinnest is `list_from_v` on m2_attract_pics, 7 of 28 (8 of 28 at step 2). No control is
caught at fewer than 3 frames.

Before the acceptance, the standalone tests passed after each round
(`build/perf/step3w/quick.sh`): sprtest in twelve runs, `m2test.py` with the real modules (2,721
of 2,721 exact; 2,726 of 2,726 with `--nest 0`; the tick-end suite 666 of 666), and the exact
runs of m1_stage1 and m2_attract_pics.

**`SPR_SNAPCHK`** is a new build switch of `src/hal/spr.s` (default 0: no code). With 1, every
snapshot's piece list is made a second time behind the first by the parse routines of step 2,
which the build keeps as `spr_ref_buf`, `spr_ref_more` and `spr_ref_rec`, and the two lists are
compared (the length, then every long). A difference writes 'CRSH' into the status block and
stops the machine. With 2 the reference loses its last piece: a planted difference. Lists over
512 pieces are not compared (no room behind them). Two runs with 1, on timing replay builds:
m1_stage1 over 9,000 frames (about 1,500 renders) and duo1_stage1 over 17,000 frames (about
3,000 renders, to vbl 13,001, past the 168-piece case at vbl 12946): no difference. With 2,
m1_stage1 stops with 'CRSH' at the first render, as it must. The switch was not run on the
other four scenarios or on the exact builds, and it is not part of the acceptance command.
(Since step 4 the switch compares with the full parse of this step, kept as `spr_snap_full`,
and the `spr_ref_*` copies are gone: 7.4.)

**Playable ADF:** SHA-1 1407b84950e7cd3bee5c403aa732801c751dc29d (step 2: 28bc0809...); loaded
bytes 640,512 and the payload before rounding to sectors 640,104, both as at step 2; free
resident bytes 29,244 -> 29,180.

**Resident room.** The step adds 64 bytes of resident code to every build. Free resident bytes,
step 2 -> step 3, 1P / late / 2P (`resident_bytes_free` in `build/perf/stepN/adf/*.json`):

| Build | Step 2 | Step 3 |
|---|---:|---:|
| timing | 10,956 / 4,428 / 2,760 | 10,892 / 4,364 / 2,696 |
| trace (`R_YIELD=0`) | 10,168 / 3,616 / 1,948 | 10,104 / 3,552 / 1,884 |
| trace (`R_YIELD=1`) | 10,152 / 3,600 / 1,932 | 10,088 / 3,536 / 1,868 |

The 2P builds have about 1.9 KB (1,884 bytes in the trace build) left for steps 4-5. The 64
bytes shift all code behind `spr.s`; the effect on the other phases is what the table of
measurements shows.

**The planning stack.** The step adds no stack use (the snapshot uses 4 bytes less), so the
probe of 7.2 was not repeated.

**Not done:** an independent review of the new parse loops (`spr_parse_buf` and
`spr_parse_rec`), which have the acceptance and the two `SPR_SNAPCHK` runs only (in STATUS.md's
list of deferred verifications); the upload hook and the dirty flags on the fixed-entry writers
(step 4). `spr_parse_rec` relies on the 68020's unaligned long read (a note for the A500
profiles). The benchmark disk still predates steps 1-3.

### 7.4 Step 4: marks on the sprite-RAM writers and the take-over of unchanged groups (2026-11-22)

**Planned, and checked first.** The step was planned as the metasprite hook and the reuse of
unchanged groups (11k / 20k, acting on the grouping), plus the part moved from step 3: dirty
flags on the game's fixed-entry writers, with the upload hook (no agreed estimate, acting on
spr_snap). Both parts rest on a premise about what changes between two snapshots, and both
premises were measured before anything was built, with plain scripts in
`build/perf/step4w/premise`:

- `pt_tap.lua` with `run.sh`: a MAME capture of every sprite-RAM write, by writing routine, and
  of sprite RAM and the record list at every vblank, over the three gameplay windows;
- `analyse.py` replays the snapshot cadence of step 3's timing runs over the capture;
- `regress.py` splits the phase costs over step 3's trace renders.

The capture equals all 509 reference dumps in its range, and the script's piece count equals
the Amiga's in 95-98 % of the snapshots. Snapshots are 4.7 / 5.2 / 8.1 vblanks apart (mean; 1P /
late / 2P).

*The dirty flags: the premise holds, but only per 8-entry block.* A routine other than the
upload writes fixed entries in practically every snapshot interval: the clear routine in
70-80 % of all vblanks (entries 700-879), one fixed-slot metasprite writer in 43-63 % (entries
602-867; 150-867 in the 2P run), the text writer in 1.3-2.4 % and the other fixed-slot writer
in 0.3 %. But they touch few of the 92 blocks of the fixed entries:

| Per snapshot interval | 1P | late | 2P |
|---|---:|---:|---:|
| intervals without a write to a fixed entry by a routine other than the upload | 0.0 % | 0.0 % | 0.6 % |
| blocks of the fixed entries written (of 92), mean | 2.3 | 2.3 | 2.8 |
| - p95 / max | 4 / 6 | 4 / 8 | 6 / 9 |
| written fixed entries in these blocks, of all written fixed entries | 6.8 of 230 | 8.1 of 232 | 9.4 of 252 |
| intervals whose fixed entries are identical to the previous snapshot's | 74.7 % | 65.6 % | 52.1 % |
| blocks that really change, mean | 0.4 | 0.6 | 0.9 |

So one "something was written" flag would save nothing; a map of blocks does. No routine other
than the upload wrote entries 50-349 inside the three gameplay windows (they do outside them:
7.3).

*The reuse of unchanged groups: the premise fails for the record list and holds for the fixed
entries.*

| Between consecutive snapshots | 1P | late | 2P |
|---|---:|---:|---:|
| records byte-identical at the same index | 23 % | 25 % | 17 % |
| intervals in which the whole record list is identical | 5.5 % | 9.0 % | 5.2 % |
| record pieces in a group whose shape existed in the previous snapshot | 48 % | 46 % | 35 % |
| - with the same position as well | 33 % | 32 % | 24 % |
| - with a cache of the last 64-256 shapes | 87-93 % | 76-86 % | 60-77 % |
| pieces from fixed entries, of the pieces per snapshot | 46 of 112 | 48 of 118 | 68 of 160 |
| groups they lie in, of the groups per snapshot | 7.5 of 11.8 | 7.9 of 13.1 | 12.0 of 18.5 |
| pieces from fixed entries in a group with the same shape and position | 97 % | 95 % | 94 % |
| grouping cost on the fixed side (regression) | 8.6k | 7.3k | 11.4k |
| grouping cost on the record side (regression) | 5.8k | 6.6k | 9.4k |

The regression is rough (residual standard deviation 200-540 CCK); it gives 430-810 CCK per
fixed group and 20-120 per fixed piece. So the sentence "most of the list is unchanged"
(spr-renderer.md 8.4) is true for the fixed/HUD groups only.

**The author's decisions (2026-11-22)**, taken on these results before anything was built:

- part a, the marks and the snapshot by blocks: the estimate is 4.5k / 5k (1P / 2P);
- part b is rescoped to the reuse of the unchanged fixed/HUD groups, estimate 6k / 8k, without
  a game patch. The metasprite hook is not built. For a later decision: with a shape cache it
  was put at 3.5k / 4.5k gross (est.), less the hook's time in every game tick, and with the
  largest need of code and data;
- step 4's estimate is therefore 10.5k / 13k in all, in place of 11k / 20k plus the moved part;
- the two parts are built one after the other, each measured and accepted on its own.

**Part a as built: marks and a snapshot by blocks.** Changed: `src/hal/hal.s`, `src/hal/spr.s`,
`src/hal/m2api.i`, `tools/build/m2_patches.tsv`, `tools/build/m2.py` and `tools/build/m2map.py`.

- *The patch kind `mark`* (hal.md 3): 8 lines in `tools/build/m2_patches.tsv`, 7 of which
  replace `sprbuf` lines. A mark replaces one 6-byte instruction of a routine that writes sprite
  RAM by a call to a slot of the mark vector (7 slots at LOADADDR+20 = `MAP_MARK_VEC`,
  $100814); the slot's hook in `hal.s` performs the instruction and sets the mark. These are
  the first game patches since M1. The upload hook of decision G is adopted in this form: the
  upload is marked, not replaced. Sprite RAM stays byte-identical to MAME and the lockstep
  holds unchanged (acceptance below). Every hook leaves the registers and the condition codes
  as the replaced instruction does (the fill's, slot 6, ends with the codes of the replaced
  `move.l`, not those it was entered with) and uses up to 22 bytes below the game's stack pointer (the lockstep ignores the stack
  window).
- *Build-time checks* (`apply_marks` in `tools/build/m2.py`): a line's value is a slot; the
  instruction at the site is the one the slot's hook performs; a slot whose hook reads its
  routine's frame or registers (slots 0-3) is used once; every slot is used, or none (M1's
  list); after assembly each slot of the payload jumps to its hook's symbol; with `--irqpts`,
  no recorded interrupt point lies strictly inside a replaced instruction.
- *The writers and what each mark covers:*

  | Site | Routine | The mark covers |
  |---|---|---|
  | $0040E8 | the clear routine | the blocks of its range of entries (first entry and count, from its arguments) |
  | $0044C2 | the metasprite writer | the blocks of the entries its rows write (the hook walks the rows as the routine does) |
  | $00460A | the upload | the highest entry the uploads touched since the marks were last taken (`SM_UPMAX`) |
  | $0041E6 | the text writer, per entry | the block of the entry just written |
  | $0043FC | the other fixed-slot writer | everything (`SM_ALL`) |
  | $0058D4, $005982 | two sites that never ran in the recordings (code-map.md 5.1) | everything |
  | $0027A2 | the fill of the buffer's first half | everything |

  A range that leaves the buffer, more than 64 rows, a row without entries or more than 32
  blocks marks everything. The other four A1 sites have no mark: $0001DC and $0028A6 only set
  the high-water pointer to the buffer's base (no write; the upload's hook reads the pointer),
  $00279C is the end address of the fill that $0027A2 marks, and $004182 is the text writer's
  base, whose writes are marked at $0041E6. A scan of the image found no other user of the
  high-water pointer than these two sites and the upload, and one caller of the upload (the
  vblank body).
- *The snapshot by blocks* (`spr_snap_inc`): sprite RAM is 128 blocks of 8 entries. A tick-end
  snapshot takes the marks, parses the marked blocks, the records and the boundary entries
  (entries 48-49 and those from the list's end to the next block boundary) and copies the
  pieces of every other block from the list of the previous snapshot. The piece list is the
  one the full parse gives, in the same order. The invariant: for a block that is kept, the
  previous list holds exactly the pieces a parse of the block gives now, in block order. It
  rests on a premise that no mark covers: the store directory's magic and blank flags
  (`SD_MAGIC`, `SD_BLANK`), which the parse reads to drop blank pieces, stay fixed from the
  first snapshot on (the game builds set them up at boot); code that changes them later must
  set `SM_ALL` (review batch, 2026-11-22, finding S1). The
  blocks under the list part are never kept, and the blocks the uploads touched (`SM_UPMAX`)
  are not valid for a later snapshot of the buffer. The marks (`SM_*`) and the snapshot's
  state (`SK_*`: the pieces per block, the maps of valid and filled blocks, the last list)
  take 256 bytes of `MAP_TINDEX` ($0FFC00, 1 KB, unused before).
- *The safe paths.* The first snapshot keeps nothing (the HAL's boot clears the buffer before
  `spr_init`, which clears the state). A mark for everything gives a parse of every block. The
  kept pieces come from the list of the previous `spr_snap` call, whatever its path (`r_main`
  rotates three lists); a snapshot into the same list as the previous one falls back to a full
  parse. In the exact runs m1_stage1 made 1,020 snapshots, 30 of which kept nothing, and
  parsed 5.8 blocks per snapshot (about 2.1 on those that kept something); m2_attract_pics
  1,920 snapshots, 303 and 20.2 blocks.
- *The three paths and the rule for VERTB snapshots.* Tick end with the list, tick end without
  it (the whole buffer by blocks) and the VERTB fallback read what they read before
  (spr-renderer.md 2). A tick-end snapshot runs in the main thread between two ticks with
  level-3 interrupts masked, so no writer is half-way through a write and its mark, and no
  vblank body can run: the marks are read and cleared there, once. A VERTB snapshot can
  interrupt a writer, so it parses everything and leaves the marks for the next tick-end
  snapshot.
- *Switches.* `MARK_HOOKS` is set by the build when the patch list has marks (the M1 build and
  a build with M1's list are unchanged); `SPR_MARKS` (default = `MARK_HOOKS`) selects the
  snapshot by blocks, and `--define SPR_MARKS=0` gives a game build with the hooks and the full
  parse, for comparison. The test builds (sprtest, m2test) assemble with `SPR_MARKS` = 0 and
  keep the full parse of step 3, now the routine `spr_snap_full`: no check and no harness
  changed.

**Part b as built: the take-over of unchanged groups.** No game patch and no hook: only
`src/hal/spr.s` and `src/hal/m2api.i` changed (and a note text in `m2map.py`). `spr_group_only`
keeps three values from one grouping to the next: the object list it wrote, the piece list it
was made from and the snapshot count at that time (`SG_*`, 36 bytes behind part a's state:
292 bytes of `MAP_TINDEX` in all).

- *When groups may be taken over at all:* the old object list is not the one being written and
  is not over `OBJ_MAX`, and since the old grouping `spr_snap` ran not at all, or once and into
  another piece list than the old one. The old pieces and the old object records are then as
  the old grouping left them. Otherwise every group is made afresh.
- *The rule.* At a group start the candidate is the old group whose first piece lies at the
  same distance from the end of its list. It is taken over if and only if its N pieces equal
  the next N new pieces in all 8 bytes, and the piece behind them equals the old one in x, y,
  attribute and flags, or both lists end there. A group taken over gets the old record's
  grouping fields and piece longs; its piece count and its place in the new list are computed.
- *Why it is exact.* The plain grouping of a group reads only the pieces from the group's start
  up to and including the piece that ends it, and the object record is made from the group's
  pieces alone: equal input, equal record. The grouping does not read the tile of the ending
  piece, so the rule does not compare it. A group that runs from record pieces into fixed ones
  is a group like any other. Any test that fails leads into the plain grouping of that group.
  The fixed pieces lie at the end of the list, which is why the distance from the end aligns
  them when the number of record pieces changes; a changed piece count further back costs the
  groups before it one fresh grouping, never a wrong one.
- *The deviation: comparison instead of marks.* Part b was planned on part a's `SK_PARSED` bits
  (the blocks the last snapshot did not copy from the list before). As built, the take-over is
  driven by the comparison of the pieces. The premise figures say that the marks alone would
  leave two thirds of the unchanged pieces unused; the comparison is exact by construction,
  needs no accumulation of bits over snapshots that are not grouped and no knowledge of the
  list's layout, and part a's parse stays as it is. Of part a's state the grouping reads only
  `SK_NSNAP` and `SK_LIST`, for the guard above. `SK_PARSED` is still maintained by the
  snapshot and has no reader at present.
- *Switches.* `SPR_GRPKEEP` (default = `SPR_MARKS`; with 0 the grouping assembles to the code
  of before the step) and the check `SPR_GRPCHK` (below).
- *Groups taken over* in the `SPR_GRPCHK` runs, of all groups, records included: 68 % in
  m1_stage1 (9,000 frames), 88 % in duo1_stage1 (17,000) and 93 % in m2_attract_pics (12,000).

**Measured** (`build/perf/step4`: `report.md`; `compare_step4a.md` is against part a,
`build/perf/step4a`; `compare_step3.md` against step 3, which is `build/perf/step4_before`;
`compare.md` against `build/perf/base`; CCK per render, emulated), step 3 -> part a -> step 4:

| | 1P | late | 2P |
|---|---:|---:|---:|
| timing build: RL_FECCK mean, step 3 | 125,309 | 149,859 | 240,687 |
| after part a | 120,175 (-5,134) | 142,492 (-7,367) | 232,055 (-8,632) |
| after part b = step 4 | 113,028 (-7,147) | 135,319 (-7,174) | 221,312 (-10,743) |
| step 4 in all | -12,281 (-9.8 %) | -14,540 (-9.7 %) | -19,375 (-8.1 %) |
| RL_FECCK p50, step 3 -> step 4 | 112,066 -> 98,968 | 138,155 -> 124,651 | 226,161 -> 200,130 |
| RL_FECCK p95, step 3 -> step 4 | 208,438 -> 200,563 | 278,297 -> 260,978 | 453,097 -> 439,039 |
| renders/s | 10.596 -> 10.818 -> 11.151 | 9.507 -> 9.777 -> 10.073 | 6.214 -> 6.294 -> 6.504 |
| S (median) | 1.0557 -> 1.0410 -> 1.0411 | 1.0784 -> 1.0625 -> 1.0631 | 1.0788 -> 1.0650 -> 1.0651 |
| trace build: spr_snap | 10,857 -> 6,207 -> 6,167 | 11,655 -> 6,499 -> 6,478 | 13,310 -> 8,280 -> 8,164 |
| group | 14,592 -> 14,832 -> 9,718 | 15,822 -> 15,971 -> 10,766 | 20,926 -> 21,186 -> 14,502 |
| spr_prepare | 68,775 -> 68,491 -> 62,458 | 88,121 -> 86,701 -> 80,699 | 152,696 -> 151,946 -> 143,202 |
| spr_emit | 13,678 -> 13,432 -> 13,291 | 14,507 -> 14,073 -> 13,915 | 26,822 -> 26,345 -> 25,947 |
| trace build: RL_FECCK mean | 124,321 -> 119,182 -> 112,781 | 145,692 -> 138,466 -> 132,156 | 227,493 -> 221,277 -> 211,894 |

Against the baseline the timing builds stand at 158,774 -> 113,028 (-45,746, 28.8 %) in 1P,
197,754 -> 135,319 (-62,435, 31.6 %) late and 328,290 -> 221,312 (-106,978, 32.6 %) in 2P, and at
9.376 -> 11.151, 8.071 -> 10.073 and 5.120 -> 6.504 renders per second. Each part landed where it
acts: part a took 4,650 / 5,156 / 5,030 off spr_snap and part b 5,114 / 5,204 / 6,683 off group
(trace builds). Only these two drops are the changes themselves. The timing builds' saving is
larger than them, by 0.5k / 2.2k / 3.6k in part a and by 2.0k / 2.0k / 4.1k in part b; that rest
is spread over other phases and was not isolated (over the step, in the trace builds: the cache
pass -803 / -925 / -812, spr_emit -387 / -591 / -875, match +342 / +348 / +253; pf_snap and
pf_prepare within 2 %), so it is not to be counted on. The timing builds rendered 39 / 118 / 49
more snapshots in the window than at step 3. The trace builds' RL_FECCK is 0.2 / 2.3 / 4.3 %
below the timing builds'. Both reports equal, byte for byte, those of the last runs made while
the step was built (`build/perf/step4w/pha1` for part a, `build/perf/step4w/phb1` for the
step), in which every trace run was in sync. A run of the tree before the step
(`build/perf/step4_before`) equalled `build/perf/step3` byte for byte.

**The saving against the estimates.**

| | Estimate 1P / 2P | Measured 1P / late / 2P | Of the estimate, 1P / 2P |
|---|---:|---:|---:|
| part a | 4.5k / 5k | 5,134 / 7,367 / 8,632 | 114 % / 173 % |
| part b | 6k / 8k | 7,147 / 7,174 / 10,743 | 119 % / 134 % |
| step 4 | 10.5k / 13k | 12,281 / 14,540 / 19,375 | 117 % / 149 % |

No part is under half its estimate, so the series did not stop. Against the plan's original
figure for step 4 (11k / 20k, for another scope) the step reaches 112 % and 97 %.

**The hooks' time in the game's ticks.** The mark hooks run inside the game's writers, in
game-logic time, in every tick and outside RL_FECCK. Their cost is estimated, not measured:
0.6k (1P) to 1k (2P) CCK per render interval, from instruction counts at 2.7 CCK each: 65 CCK
per call of the clear routine's hook, 90 plus 15 per row for the metasprite writer's, 90 for
the upload's, 40 per character for the text writer's and 18-22 for the three that mark
everything. The report has no row for it. S (median, timing builds) went from 1.0557 to 1.0410
in 1P, from 1.0784 to 1.0625 late and from 1.0788 to 1.0650 in 2P with part a, and stayed there
with part b, which has no hook (1.0411 / 1.0631 / 1.0651); the renders per second above include
it.

**Acceptance.** Part a (`--out build/accept/step4a --seed 2 --ref-cache build/accept/refcache`):
exit 0 at the first run; 86 jobs, 20 controls, 328 conditions; lockstep 205 of 205; pen-exact
and MAME-exact 165 of 165; store misses 0; the every-frame probe exact on 581 of 581 frames
(10,955-11,535; the play's game over at frame 10,975, against 11,225 at step 3). The final tree
(`--out build/accept/step4 --seed 2 --ref-cache build/accept/refcache`, without
`--expect-playable`): exit 0 at the first run, with the same counts; the every-frame probe
exact on 581 of 581 frames (11,780-12,360). The 11,000-frame play has no game over any more;
the 14,000-frame play has it at frame 11,800, which the probe used, 2,200 frames before that
play's end. The probe's dependence on the game-over frame (section 2, "The probe's range")
stands as an open point: when neither play reports a game over the probe has no range. No
check, control point or test tool changed in the step. The planted faults' margins, as the
number of compared frames at which the fault is caught, part a / final tree:

| Planted fault | m2_stage1_long (of 31) | duo1_stage1 (of 26) | m2_attract_pics (of 28) |
|---|---:|---:|---:|
| `fgy_plus1` | 29 / 29 | 22 / 22 | 20 / 20 |
| `bgx_plus1` | 31 / 31 | 25 / 25 | 26 / 24 |
| `list_from_v` | 13 / 14 | 16 / 16 | 9 / 8 |
| `vref_eq_tag` | 9 / 10 | 8 / 8 | 11 / 9 |
| `vref_minus1` | 19 / 22 | 21 / 21 | 12 / 13 |

The thinnest of the final tree are `vref_eq_tag` on duo1_stage1, 8 of 26, and `list_from_v` on
m2_attract_pics, 8 of 28 (7 of 28 at step 3). No control is caught at fewer than 3 frames.

Before each acceptance the quick proofs passed (`build/perf/step4w/quick_a.sh` and
`quick_b.sh`): sprtest in twelve runs and m2test in three (both with `SPR_MARKS` = 0, that is,
with the full parse and the plain grouping), `m2.py --all --verify --capture`, and the exact
runs of m1_stage1 (lockstep 16 of 16, renderer check 12 of 12) and m2_attract_pics (32 of 32,
28 of 28).

**The check switches and their runs.** Both are build switches of `src/hal/spr.s` (default 0:
no code), run on timing replay builds, and neither is part of the acceptance command.

- `SPR_SNAPCHK` = 1 now compares every snapshot with the full parse (`spr_snap_full`); the
  `spr_ref_*` copies of step 3 are gone. After part a: m1_stage1 over 9,000 frames,
  duo1_stage1 over 17,000 (to vbl 13,001) and m2_attract_pics over 12,000: no difference. With
  2 (a planted difference) the run stops with 'CRSH' at vbl 4.
- `SPR_GRPCHK` = 1 makes every grouping a second time by the plain grouping, into a second
  list behind the snapshot's pieces, and compares the header counts and, for every record, the
  piece longs and the grouping's fields; a difference writes 'CRSH' and stops. After part b,
  the same three runs: no difference in 1,616 / 3,038 / 2,580 groupings compared; 2 / 31 / 8
  were not compared because the snapshot had over 210 pieces (no room behind it). With 2 the
  run stops at vbl 7, at the first grouping with an object.
- Both switches together on duo1_stage1 over 9,000 frames: no difference.
- Not run with either switch: m1_attract, m1_demo, m2_stage1_long, and the exact builds.
  (Remark of 2026-11-22: the three scenarios have since run with both switches, see the
  preparation for step 5 below; the exact builds remain.)

**Playable ADF** (`build/accept/step4/adf_play`): SHA-1
ebb1e26274723e3808a6c462e41a54517ad47adb (step 3: 1407b849...); loaded bytes 640,512 -> 641,536
and the payload before rounding to sectors 640,104 -> 641,480; free resident bytes 29,180 ->
28,120.

**Resident room.** The step adds 1,060 bytes of resident code to every build (780 in part a,
280 in part b; 1,064 in the trace builds). Free resident bytes, 1P / late / 2P
(`resident_bytes_free` in `build/perf/stepN/adf/*.json`), the table of 7.3 continued:

| Build | Step 3 | Part a | Step 4 |
|---|---:|---:|---:|
| timing | 10,892 / 4,364 / 2,696 | 10,112 / 3,584 / 1,916 | 9,832 / 3,304 / 1,636 |
| trace (`R_YIELD=0`) | 10,104 / 3,552 / 1,884 | 9,320 / 2,768 / 1,100 | 9,040 / 2,488 / 820 |
| trace (`R_YIELD=1`) | 10,088 / 3,536 / 1,868 | 9,304 / 2,752 / 1,084 | 9,024 / 2,472 / 804 |

The 2P trace build has 820 bytes left for step 5 (the 2P timing build 1,636; remark of
2026-11-22: 27,232 and 28,048 bytes since the preparation for step 5, below). Part a's 780
bytes are 80 over the 700 aimed at (about 380 in `hal.s`, 400 in `spr.s`). In the 2P timing
build `SPR_GRPCHK` takes 252 bytes more (1,384 free; 1,212 with `SPR_SNAPCHK` as well),
`SPR_GRPKEEP=0` leaves 1,916 and `SPR_MARKS=0` 2,328. Data outside the region: 292 bytes of
`MAP_TINDEX` (1 KB), no new map region.

**The planning stack** (`build/perf/step2w/stackprobe.py 0xD4` over the window-end dumps of the
nine runs; the stack is 1,324 bytes): the deepest use was 677 bytes before the step (the 2P
trace build with `R_YIELD=1`), 691 after part a (the same build) and 639 after part b (the 2P
timing build and the 2P trace build with `R_YIELD=1`; the deepest path moves with the build).
Part a's snapshot uses 40 bytes more than the old one; part b adds none.

**Not done and not measured.**

- Coverage: the test builds assemble with `SPR_MARKS` = 0, so the standalone tests and their
  model check run the full parse and the plain grouping. The new paths are covered by the
  exact runs, the acceptance's game builds and the two check switches.
- Deferred (STATUS.md's list of deferred verifications): an independent review of the mark
  hooks (`hal.s`), of `apply_marks` (`m2.py`), of `spr_snap_inc` with its helpers and of the
  take-over in `spr_group_only`; both check switches on the scenarios not run with them.
- Not measured: the hooks' time in the game's ticks (estimated above); the cost of a snapshot
  that keeps nothing, which parses every block with one call each (est. 4-5k CCK more than
  the old full parse; 3 % of the snapshots in m1_stage1, 16 % in m2_attract_pics); the number
  of VERTB snapshots in the runs (the rule that such a snapshot leaves the marks is reasoned,
  not counted).
- The metasprite hook was not built (the decisions above). `SK_PARSED` is maintained by part a
  and has no reader. The take-over's guard assumes that `spr_snap` is the only writer of piece
  lists and counts every call; a new writer of piece lists would have to count too.
- The benchmark disk still predates steps 1-4.

#### Preparation for step 5 (2026-11-22)

Not a step: three items deferred at step 4 were done after its commit and before step 5, on
the author's request. `tools/build/m2.py` (27 lines added, 22 removed) and
`tools/verify/m2accept.py` (the one constant of item 3) changed; no HAL source changed. The
working files are in `build/perf/prep5w/`.

1. **The check switches on the scenarios not run in step 4.** Timing replay builds with
   `SPR_SNAPCHK` = 1 and `SPR_GRPCHK` = 1 together ran m1_attract (to vbl 1,800), m1_demo (to
   vbl 6,000) and m2_stage1_long (to vbl 14,131) to their scenario ends: no difference (no
   'CRSH'), `irq_fail` 0. Groupings compared 882 / 2,123 / 2,599; not compared, because the
   snapshot had over 210 pieces, 0 / 7 / 4; snapshots 882 / 2,130 / 2,603, of them 2 / 331 /
   243 by the full parse; groups taken over 98.3 / 93.0 / 61.0 %. With the runs above, both
   switches have now run on all six scenarios in timing replay builds. Still not run: the
   exact builds. The switches are still not part of the acceptance command.
2. **Resident room.** The cause given until now was wrong (section 3, corrected): what filled
   the HAL region in the measurement builds was not the store's block tables, which lie at the
   start of S1, but the scenario's scripted-input table (`scen_table`, 12 bytes per input
   change): 26,424 bytes in the duo1_stage1 builds, 24,768 in m2_stage1_long, 14,460 in
   m1_stage1, 24 in the playable build. The byte counts of free room given in 7.2-7.4 are
   right. Among the options sized (`build/perf/prep5w/room.md`) the author chose this one: the
   table goes into S2 with the replay tables, behind the store image, by the same path of
   `tools/build/m2.py` (when the tables do not all fit in the HAL region, or with
   `--tables s2`). `--tables hal` keeps the old layout and `tools/build/bench.py` uses it, so
   the benchmark disk's builds are as before. Free resident bytes, step 4 -> now:

   | Build | Late | 2P |
   |---|---:|---:|
   | timing | 3,304 -> 28,060 | 1,636 -> 28,048 |
   | trace (`R_YIELD=0`) | 2,488 -> 27,244 | 820 -> 27,232 |
   | trace (`R_YIELD=1`) | 2,472 -> 27,228 | 804 -> 27,216 |

   Unchanged: the m1_stage1 builds (9,832 timing, 9,040 / 9,024 trace; their table stays in
   the HAL region) and the playable build (28,120). The tightest measurement build is now
   m1_stage1's trace build with 9,040 bytes. The HAL's code did not move: in the 16 builds
   that changed, the payload below the old table differs only inside the 3-5 long references
   to the moved tables, and every symbol there keeps its address; the other 9 builds
   (m1_stage1, m1_attract, playable) are byte-identical to step 4's. Not exercised: a build
   without replay tables whose scripted-input table does not fit, which now places the table
   in S2 instead of stopping.

   **A new, smaller limit in S3.** The table takes the room of store blocks in S2, and in the
   2P builds these now lie in S3 (the store's use of S3 14,860 -> 41,316 bytes). In the 2P
   trace build the store now ends 3,484 bytes below the trace ring (`tools/build/m2phases.py`
   checks it). A step that grows the store's data in that build could reach it; code growth
   does not.
3. **The every-frame probe's margin.** The scripted play never ends by itself and nothing
   bounds when the game over comes (frames 10,400-11,800 over the kept acceptance runs; the
   largest move between two builds 1,150 frames). The author agreed to one change of the test
   tool `tools/verify/m2accept.py`: the long play (`play_long`) runs 18,000 frames instead of
   14,000 (constant `PLAY_LONG`). The counts stay 86 jobs, 20 controls and 328 conditions; the
   long play now judges 358 checks instead of 278. The margin to the play's end is 6,175
   frames instead of 2,175. The dependence on a game over remains (section 2, "The probe's
   range").

**Figures** (`build/perf/prep5`, with `compare_step4.md` and `compare.md`; emulated): the
timing builds' figures equal step 4's exactly (RL_FECCK 113,028 / 135,319 / 221,312 CCK;
11.151 / 10.073 / 6.504 renders per second), and so does the phase column of the trace builds.
Only the check column (the trace build with `R_YIELD=1`) of the late and 2P runs moved, by a
few CCK, and the free resident bytes. The planning stack is unchanged (deepest use 639 of
1,324 bytes).

**Acceptance** (`--out build/accept/prep5 --seed 2 --ref-cache build/accept/refcache`): exit 0
at the first run; 86 jobs, 20 controls, 328 conditions; lockstep 205 of 205; pen-exact and
MAME-exact 165 of 165; the every-frame probe exact on 581 of 581 frames (the game over at
frame 11,800, as at step 4); the planted faults' margins are those of step 4, line for line;
the playable ADF is unchanged (SHA-1 ebb1e262...).

### 7.5 Step 5: leaner cache and match passes (2026-11-22)

**Planned, and checked first.** The step was planned as leaner cache and match passes (8k /
15k): fewer calls and register saves per cache access and per match candidate
([spr-renderer.md](spr-renderer.md) 8.4). Before anything was built, the premise that these
costs are large enough was measured with plain scripts (`build/perf/step5w/premise`:
`README.md`, `an.txt`):

- a regression that splits the cache pass and the match over the trace renders of
  `build/perf/prep5`, by kind of access;
- a scratch copy of the tree with counters (`counters.diff`, not in the repo), run through
  `m2phases.py` with `--variants noyield`, for the counts per render.

The cache pass, 1P / late / 2P (R2 0.988-0.989):

| Part of the cache pass | CCK each | CCK per render |
|---|---:|---:|
| tile hit | 42 / 72 / 111 | 0.8k / 1.2k / 2.8k |
| tile miss, the cache pass's side (decode excluded) | 412 / 434 / 476 | 2.6k / 6.0k / 15.9k |
| composed hit | about 590 | 2.9k / 2.6k / 3.2k |
| composed miss | 1.4k / 1.1k / 0.7k | 2.1k / 2.1k / 2.5k |
| per object and constant | - | about 0.8k / 0.9k / 1.0k |

The match (R2 0.92-0.96): about 2k fixed per render (the bucket clear, the old list's insertion
into the buckets, the order check) plus about 350 CCK per candidate (2.2k / 3.0k / 4.0k per
render), at 0.54 / 0.65 / 0.63 candidates per object.

The groups taken over by step 4's grouping are 63 / 58 / 58 % of the objects and 3.5 / 2.5 / 4.2
of the objects drawn per render (48 / 35 / 39 % of the drawn). Their accesses: 2.6 / 1.9 / 2.8
composed lookups per render (42 / 30 / 30 % of all composed lookups, all hits) and 0.8 / 0.6 /
1.7 tile accesses (2-3 %). Keeping their lookups with the groups would be worth at most about
1.5k / 1.1k / 1.6k, and that overlaps with a cheaper composed lookup.

The check's rough ceiling for leaner paths was 6.5-7k in 1P and 15-16k in 2P, so the plan's 8k
in 1P lay at or above it. On these results the author revised the estimate on 2026-11-22 from
8k / 15k to 6k / 15k (1P / 2P) and made the kept lookups of taken-over groups optional; they
were not built.

**As built.** Only `src/hal/spr.s` changed: no new switch, no change of layout (`TC_N`,
`OC_CAP`, the entry, object and state offsets are as before), and two new assembler checks hold
`OE_SIZE` = 24 and `OB_SIZE` = 44, which the new address arithmetic assumes. No check, control
point or test tool changed.

- **The tile run** (`spr_tile_run`) now handles a miss inline. It continues from the failed
  lookup (key and bucket are in registers; `spr_tc_get` repeated the lookup), walks the LRU
  list from its least-recently-used end for the victim, unlinks the victim from its hash chain
  by indices, inserts the key, queues the decode job and joins the hit path (the move to the
  most recently used end and the render stamp). Misses are counted in a register and added to
  the counters once per call, as the accesses are. The spill entries of a big render and the
  case without a victim (`SV_C_TERR`) stay out of line, behind the routine's return. The
  routine saves one register instead of 13 and returns the entry of the last piece, which
  `spr_cache`'s single-piece path uses instead of reading it again. `spr_tc_get` and
  `spr_tc_mru` are gone (`spr_pf_tile` has its own probe).
- **The composed lookup** (`spr_oc_find`) is one routine with no call and no stack use on its
  common path: the bucket, the entry's address (by additions and a scaled index instead of a
  multiplication), the head compare and the in-order piece compare are inline. Only the set
  compare of grid objects is out of line, in the new `spr_oc_vset`, which calls the unchanged
  `spr_cmp_pl`.
- **The composed insert** (`spr_oc_insert`) saves no registers, multiplies nothing per entry,
  keeps the kept stamp in a register and has the removal of an evicted entry inlined in its
  eviction loop (`spr_oc_remove` is gone). Lookup and insert return the entry's address, which
  `spr_cache` uses directly (no multiplication, no slot subroutine); its present-stamp loop is
  unchanged.
- **The match** (`spr_match`) clears its buckets by `movem` (16 times 8 longs instead of 128
  moves), computes the key inline (`spr_okey` is gone), builds the bucket chains of the old list
  with a running pointer (one multiplication per render instead of one per old object), finds a
  candidate's address by shifts, keeps two counters in registers and compares pieces in order
  inline; `spr_same_pieces` remains for the set compare of objects that are not masked. The
  order check is unchanged.

Each path keeps the model's semantics. A tile miss takes its victim by the same rule (from the
least-recently-used end, skipping entries stamped by this render and, under protection, by the
previous one, each skip counted in `SV_C_TSKIP`; at the end of the list the big render's spill
or `SV_C_TERR` with the least-recently-used entry; free entries skip the unlink), with the same
list operations in the same order, the same decode job and the same miss count; nothing can
change the lookup's state between the failed probe and the old routine's repeated lookup, so
dropping that lookup changes nothing. A composed hit uses the same bucket, chain order, head
fields and in-order-then-set compare, counts `SV_C_VFAIL` on every verified mismatch and pins as
before. A composed miss walks the ring line for line as before (wrap, scan, pinned and kept
skips, the budget of 4 x entries + 4 skips, head and cursor on overflow), with the same eviction
order, the same free-list order (entry indices are allocated as before), the same insertion at
the head of the hash chain and the same verification copy. The match uses the same key, the same
bucket chains (built last to first), the same candidate order and tests, the same rule for
pieces in order or as a set (masked strips in order only) and the same `SV_C_VFAIL` count.
Before the acceptance the quick proofs passed: sprtest's plans and misses against
`m2_cachesim.RenderSim`, m2test, and lockstep and the renderer check of two exact scenarios. The
snapshot and the grouping are untouched, so the check switches were not run.

**Measured** (`build/perf/step5`: `report.md`; `compare_prep5.md` against the state before,
`build/perf/prep5`, which equals step 4's figures; `compare.md` against `build/perf/base`; CCK
per render, emulated), step 4 -> step 5:

| | 1P | late | 2P |
|---|---:|---:|---:|
| timing build: RL_FECCK mean | 113,028 -> 105,254 (-7,774, -6.9 %) | 135,319 -> 123,710 (-11,608, -8.6 %) | 221,312 -> 197,677 (-23,635, -10.7 %) |
| RL_FECCK p50 | 98,968 -> 93,924 | 124,651 -> 111,678 | 200,130 -> 180,260 |
| RL_FECCK p95 | 200,563 -> 189,020 | 260,978 -> 240,638 | 439,039 -> 396,918 |
| renders/s | 11.151 -> 11.581 | 10.073 -> 10.509 | 6.504 -> 6.987 |
| S (median) | 1.0411 -> 1.0413 | 1.0631 -> 1.0640 | 1.0651 -> 1.0654 |
| blitter phase | 125,381 -> 123,916 | 120,800 -> 121,214 | 164,474 -> 160,594 |
| trace build: cache pass | 9,091 -> 5,073 (-4,018) | 12,853 -> 6,473 (-6,380) | 25,391 -> 11,913 (-13,478) |
| match | 4,723 -> 2,250 (-2,473) | 5,533 -> 2,446 (-3,088) | 7,145 -> 2,980 (-4,165) |
| tile decode | 10,894 -> 10,726 | 24,007 -> 23,617 | 56,419 -> 53,311 |
| tile misses per render | 6.3 -> 6.2 | 13.9 -> 13.7 | 33.3 -> 31.4 |
| spr_prepare | 62,458 -> 55,647 | 80,699 -> 70,783 | 143,202 -> 121,146 |
| spr_emit | 13,291 -> 13,366 | 13,915 -> 14,074 | 25,947 -> 25,330 |
| trace build: RL_FECCK mean | 112,781 -> 106,013 | 132,156 -> 122,224 | 211,894 -> 188,568 |

Against the baseline the timing builds stand at 158,774 -> 105,254 (-53,520, 33.7 %) in 1P,
197,754 -> 123,710 (-74,044, 37.4 %) late and 328,290 -> 197,677 (-130,613, 39.8 %) in 2P, and at
9.376 -> 11.581, 8.071 -> 10.509 and 5.120 -> 6.987 renders per second, above the 11.5 and 6.6
the plan expected for item 2 (section 1). The cache pass and the match together are 7.3k / 8.9k
/ 14.9k (14.4k / 19.6k / 35.8k at the baseline).

In the trace builds the two rows the step acts on fell by 6,491 / 9,468 / 17,643 together, 96 /
95 / 76 % of the drop of the trace builds' RL_FECCK (6,768 / 9,932 / 23,326). The rest, 277 /
464 / 5,683, is small in 1P and late (the tile decode -168 / -390, with 1.3 / 1.7 % fewer misses
per render). In 2P most of it follows the mix of renders: the builds render more snapshots in
the window (the timing builds 32 / 95 / 81 more than at step 4, 4.0 / 4.4 / 7.4 %), so each
render follows the previous one more closely. The tile misses per render went from 33.3 to 31.4
(-5.7 %) at an unchanged cost per miss (1,693 -> 1,697 CCK), which is the tile decode's -3,108
(-5.5 %); the objects drawn per render went from 10.9 to 10.5 (-3.6 %), which shows in the
composition blocks (-306), the raster (-267), spr_emit (-616), pf_prepare (-467, of it cell
compose -318) and the HUD rows. The fewer misses also account for about 0.9k of the 2P cache
pass's own drop (1.9 misses at the premise check's 476 CCK each). The timing builds' saving is
larger than the trace builds' by 1,006 / 1,676 / 309; the rows do not settle where that lies,
and it is not to be counted on. (`spr_prefetch`, the other caller of the composed lookup, is not
a source: no game build calls it, only sprtest.) A run of the tree before the step
(`build/perf/step5_before`) equalled `build/perf/prep5`, every row +0.

**The saving against the estimate.**

| | Estimate 1P / 2P | Measured 1P / late / 2P | Of the estimate, 1P / 2P |
|---|---:|---:|---:|
| step 5, revised estimate | 6k / 15k | 7,774 / 11,608 / 23,635 | 130 % / 158 % |
| step 5, planned estimate | 8k / 15k | 7,774 / 11,608 / 23,635 | 97 % / 158 % |
| cache pass + match alone (trace builds) | 6k / 15k | 6,491 / 9,468 / 17,643 | 108 % / 118 % |

The step is not under half its estimate. With it item 2 is complete: steps 1-5 saved 53,520 /
74,044 / 130,613 CCK per render in the timing builds, against 51k / 115k (1P / 2P) for the five
steps as planned.

**Acceptance** (`--out build/accept/step5 --seed 2 --ref-cache build/accept/refcache`, without
`--expect-playable`): exit 0 at the first run; 86 jobs, 20 controls, 328 conditions; lockstep
205 of 205; pen-exact and MAME-exact 165 of 165; store misses 0; the playable ADF equals the
set's `mugsmash-m2.adf`. The 11,000-frame play has no game over; the 18,000-frame play has it at
frame 12,200 (11,800 at step 4 and in the preparation), 5,800 frames before its end, and judges
358 checks; the every-frame probe was exact on 581 of 581 frames (12,180-12,760). No check,
control point or test tool changed. The planted faults' margins, as the number of compared
frames at which the fault is caught, step 4 / step 5:

| Planted fault | m2_stage1_long (of 31) | duo1_stage1 (of 26) | m2_attract_pics (of 28) |
|---|---:|---:|---:|
| `fgy_plus1` | 29 / 29 | 22 / 22 | 20 / 20 |
| `bgx_plus1` | 31 / 31 | 25 / 26 | 24 / 26 |
| `list_from_v` | 14 / 14 | 16 / 16 | 8 / 6 |
| `vref_eq_tag` | 10 / 10 | 8 / 8 | 9 / 10 |
| `vref_minus1` | 22 / 20 | 21 / 21 | 13 / 11 |

Three margins are two frames thinner than at step 4 (`list_from_v` and `vref_minus1` on
m2_attract_pics, `vref_minus1` on m2_stage1_long) and three are wider by one or two. The
thinnest is now `list_from_v` on m2_attract_pics, 6 of 28 (8 at step 4, 7 at step 3), then
`vref_eq_tag` on duo1_stage1, 8 of 26, as at step 4.

**Playable ADF** (`build/accept/step5/adf_play`): SHA-1
7401fc0f7b341dfe9fa07951bc485452d98a6c66 (step 4 and the preparation: ebb1e262...); free
resident bytes 28,120 -> 28,060.

**Resident room.** The step removes 60 bytes of resident code from every build (all build kinds
shift by the same 60). Free resident bytes, 1P / late / 2P (`resident_bytes_free` in
`build/perf/stepN/adf/*.json`):

| Build | Preparation for step 5 | Step 5 |
|---|---|---|
| timing | 9,832 / 28,060 / 28,048 | 9,772 / 28,000 / 27,988 |
| trace (`R_YIELD=0`) | 9,040 / 27,244 / 27,232 | 8,980 / 27,184 / 27,172 |
| trace (`R_YIELD=1`) | 9,024 / 27,228 / 27,216 | 8,964 / 27,168 / 27,156 |

**The planning stack.** No new stack use below `spr_prepare`, and less on every changed path:
the tile run 4 bytes and its return instead of 52 plus 36 or 20 in the nested calls; the
composed lookup 4 + 8 bytes, plus `spr_cmp_pl`'s 40 on the rare set path, instead of 24 + 12 +
40; the insert none instead of 44 + 28. `stackprobe.py` was not run again for that reason (the
deepest use before the step: 639 of 1,324 bytes).

**Not done and not measured.**

- The instruction-cache layout: routine sizes and addresses changed. The three stage-1 runs are
  faster, but the start screen and the other phases were not looked at separately (the lesson
  of [spr-renderer.md](spr-renderer.md) 8.6, where a larger routine made the start screen's
  cache pass 62 % slower).
- The kept lookups of taken-over groups (the optional item above) were not built.
- The eviction's hash unlink in `spr_oc_insert` runs only on ring evictions; the sprtest cases
  `cache`, `big` and `collide` and the long runs cover it, nothing separately.
- Deferred (STATUS.md's list of deferred verifications): an independent review of the inlined
  tile-miss path in `spr_tile_run`, of the composed lookup and insert and of the match.
- The benchmark disk still predates steps 1-5.
