# Project status / handoff

Last updated: 2026-12-01. **Milestone 3 (the game's colours) is done and closed** (2026-12-01: emulated, and run
on the author's real A1200 with and without the TF1260; "Next milestones", item 3). **Phase 0 (feasibility) and
Milestone 1 are complete; Milestone 2 is
implemented and verified on the emulated A1200** (its timing builds have also run on the author's
real A1200 from the benchmark disk, with and without the TF1260 and in the fast-RAM profile; the playable
ADF has not). The Phase 0
synthesis is in [feasibility.md](feasibility.md), the M1 report in [m1.md](m1.md), the M2 report
in [m2.md](m2.md), and the analysis of stages 3-7 in
[analysis/full2-coverage.md](analysis/full2-coverage.md).

## Milestone 1 results (emulated A1200; details in m1.md)

- The original code boots from ADF on the emulated A1200 (PUAE, cycle-exact 68EC020, chip RAM
  only). Our renderer draws the BG layer, in pens only. The patched image differs from the ROM in
  17 bytes: A1 (11 sprite-RAM operands), A2 (interrupt mask) and H1 (the tick hook at $001A02).
- **Lockstep with MAME 0.289:** the game state is identical at every compared dump. Free Play
  attract: 20/20 to vbl 1,800. Default-DIP attract with the demo fight: 34/34 to vbl 6,000.
  Scripted stage-1 play: 29/29 to vbl 4,400. An independent re-check with other dump points
  also matched. Exact lockstep uses test builds that replay MAME's interrupt points; the
  playable build runs normally.
- **BG:** the screen matches the renderer's own state in every checked frame (two exceptions in
  replay builds only). It matches MAME's layer 1 except during scene builds (7-10 frames) and
  with one vblank of display latency.
- **Speed factor S (stage-1 gameplay):** 1.16 without the renderer and 1.09-1.10 with it. Phase
  0 estimated 0.98-1.78, central about 1.3. The worst gameplay frame uses 42 % of a 50 Hz frame
  (logic + vblank body + BG renderer), which leaves 58 % for M2.
- **Boot:** 19.2 s (Shrinkler, emulated).
- Open issues for M2 are in m1.md section 6: one display latency for all layers; the BG design
  doesn't scale to 8 planes or all stages; S under blitter load; the idle VRAM diff costs 6.9 %
  of a frame; boot time.
- Recipes: m1.md section 2. The HAL is described in [hal.md](hal.md), the renderer in
  [bg-renderer.md](bg-renderer.md), the MAME reference and scenarios in
  [m1-reference.md](m1-reference.md).

## Stages 3-7 (full2 recording; details in analysis/full2-coverage.md)

- 199,089 frames of `rec/inp/full2.inp` replay without desync: all 7 stages, every boss, the
  bonus scenes and the ending. Measured in MAME; the Amiga figures are estimates.
- The Phase 0 verdicts stand, with smaller A1200 margins: the worst arcade tick is 160.8k cycles
  (80 % of an arcade frame). Over Phase 0's S range the A1200 worst case is 42-77 % of a
  50 Hz frame (est.); at M1's measured gameplay S of 1.09 that tick takes about 61 %.
  Stages 5-6 need up to 6.5 frames of blitter time per displayed frame at 8 planes (p99,
  grouped blits, est.). Chip RAM fits only with a single combined playfield.
- Stage 4 scrolls its two layers at different speeds (parallax), so it needs two playfields.
- Up to 140 colours and 21 palettes in one frame: AGA at 8 planes stays exact, but the
  16-banks-of-16 scheme needs palette merging.
- Code coverage is now 93.8 %. No new patch sites; the patch lists stay A1 11, A2 1, A3 97.
- 2-player data: the author recorded `rec/inp/duo1.inp` (2026-11-20, the whole game, P2 played by
  the helper bot, 149,002 frames); its analysis is part of M2 step 2.

## Phase 0 deliverables

| Area | Report | State |
|---|---|---|
| **Synthesis / verdict** | [feasibility.md](feasibility.md) | Complete; addendum for stages 3-7 |
| CPU budget | [analysis/cpu-budget.md](analysis/cpu-budget.md) | Verified, corrections applied (A500 blitter assumption) |
| Sound | [analysis/sound.md](analysis/sound.md) | Verified, corrections applied (prefetch PCs, Z80-emulation cost, banner no longer quoted) |
| Toolchain and emulator harness | [toolchain.md](toolchain.md) | Verified, corrections applied (minor) |
| Code map / relocation | [analysis/code-map.md](analysis/code-map.md) | Verified, corrections applied (init-image constants, dead code, A500 aliasing confirmed) |
| Video profile | [analysis/video-profile.md](analysis/video-profile.md) | Verified, corrections applied (bonus-scene sprites 0-7, per-run figures) |
| Graphics assets | [analysis/gfx-assets.md](analysis/gfx-assets.md) | Verified, corrections applied (A1200 margin about zero, A500 needs 8-18x fewer tiles) |

Each of these reports now ends with an addendum for stages 3-7 from the full2 recording.

The verifiers' scratch work is in `build/verify/<area>/` (gitignored). Legal audit: no ROM content
in tools/, src/ or docs/ (short factual names are paraphrased, not quoted). Commits, commit messages
and pushes are checked by `tools/romguard.py` (install the hooks once per clone with
`tools/hooks/install.sh`; `tools/romguard.py --selftest` re-measures detection and false alarms
after any change to its filters).

## Verdict (details in feasibility.md)

- **A1200 (AGA, 2 MB chip): yes.**
  - The original 68000 code runs natively, with the ROM image at $000000 (shown in M1). It needs
    11 sprite-RAM patches, 1 interrupt-mask patch, and 97 sound-capture patches (recommended).
  - CPU: logic worst case 42-77 % of a 50 Hz frame over the whole game (est., full2 recording
    with Phase 0's S range); about 61 % at the S measured in M1. 60 Hz logic is conditional on
    the blitter load.
  - The bottleneck is the blitter: drawing every piece as a BOB is 2.4-7.9x over budget. The
    renderer needs metasprite blits, dirty rectangles, a static HUD, and probably 25 Hz in busy
    scenes.
  - Chip RAM is tight but fits with a single combined playfield (est.); stage 4 needs two
    layers and has about zero margin.
  - Colours can be exact. Sound uses a new 68k sequencer for the original song format, with sampled FM, mixed. 3 DD disks.
- **A500 (512K chip + 512K slow): only with compromises.**
  - The A500 runs out of blitter time before it runs out of CPU time.
  - The original graphics don't fit: 66-156 KB of RAM is left for 357-552 KB of need. The A500
    needs a scripted reduced asset set (10-24x fewer tiles per stage) or more RAM.
  - Also: 32 colours, a 25 Hz display, 2-3-voice music, and a B2 relocator (about 87 + 47
    patches).
- **A500 512K chip-only: no, as a wrapper of the original code.** The program image and work RAM
  alone fill it. A reduced rewrite is still open (see below).

## Target directions (author's decisions, 2026-11-20)

- Loading between levels is acceptable on every target.
- Per-target compromises and coding tricks are welcome, in the spirit of period ports.
- **A500 with 512K chip RAM only:** a code rewrite and per-stage overlays of all ROM data are
  acceptable if the result is still a game, even a reduced one. Re-assess this in M8; the Phase 0
  "no" applies only to the wrapper approach.
- **RAM-constrained targets:** try interrupt-driven loading, i.e. load the next area's background
  during play without stopping the game, as some period games did (M6). M2's tile-store layout
  should not rule this out.
- **No MMU is assumed (2026-11-21).** The port must run on any supported Amiga. The fast-RAM
  profile therefore moves the game by relocation at load time (fast-RAM option c, then B1),
  into whatever fast RAM the system reports; it works on the 68EC020 through the 68060 alike. On
  CPUs that have an MMU, it may serve only as an optional test aid (guard pages over the original
  addresses catch missed relocations). The author's TF1260 is an LC060 (with MMU).
- **It must look like a computer game, not a wrapped arcade game (M4, 2026-11-21):**
  - keyboard controls for both players, possibly fully remappable;
  - a 2-button layout, and a 1-button alternative that uses directional moves, as in the home
    conversions of the time;
  - an options screen for the DIP settings that make sense on a computer, including the input
    settings; it may look like the arcade's own settings screen;
  - no coins: any fire button in attract mode opens a menu (start or options), then the
    player-join screen (the arcade has no character select: m4-design 4.2, 9.5); a fixed number of credits, shared between the
    players, set in the options.
- **The stock A1200's bar (2026-12-01, after M3's hardware sessions):** "reasonably playable" means at least
  11 renders per second with two players. Unless M7's performance work reaches that on the stock A1200, 1 MB
  of fast RAM is likely to become a requirement. Where it stands, REAL HARDWARE, game colours (bench.md
  9.13): two players 5.89 / 5.88 renders per second, one player 10.69 / 10.65. m3-design.md's held S5
  options (bank sharing; 6 planes on the stock version) may be taken up as part of M7.
- **The minimum machine (the author, 2026-12-10, after the hw10 stock run; m7-ceiling.md 9.33-9.34):** an A1200
  with 1 MB of fast RAM. The release stops gracefully on a machine without fast RAM, as on an A500 or a non-AGA
  machine. No 64-colour mode, no chip-only path, one audio set (the full one); the disk layout adapts to 1 MB.
  PF_SHADOW=2 enters M7OPT.
- **One AGA release, <= 4 disks (2026-12-07):** one adaptive AGA release (no separate stock and
  fast-RAM products); at most 4 disks, ideally 2 or 3; multi-load between scenes (attract, each
  level, each bonus stage, also after a level's intro); no loading inside a level on AGA
  (interrupt-driven loading is A500 matter). Document what the game needs and what more it uses
  per fast-RAM size (0 / 1 / 2 / 4 MB) and per CPU above the 020 (a 040 gain = the optimisation
  falls short). The table: m6-design.md 1.7.

## Data

- **User recordings** (replay with `tools/mame/run.py --playback <file> --cfg-from rec/cfg`):
  - `rec/inp/full1.inp`: about 34,000 frames covering stages 1-2. Phase 0 called the end of it
    "stage 3"; the game's own counter puts it at the end of stage 2. MAME keeps running after
    the input ends, so stop at about 34,500.
  - `rec/inp/full2.inp`: a full 1-player playthrough, 199,089 frames. An idle second player
    joins in the final room.
- **2-player recordings:** `tools/mame/play.py record NAME` lets one person play P1 while a
  deterministic Lua bot plays P2 ([recording-2p.md](recording-2p.md)). `play.py verify` checks
  that a recording replays exactly; `run.py --p2` replays it with the bot for the analysis probes.
- **MAME runs:** every run must go through `tools/mame/run.py`, which sets SDL dummy drivers.
  MAME ignores SIGTERM in dummy mode, so use `kill -9`.
- **Amiga runs:** use the headless `tools/amiga/emu.py` (M1 builds: `tools/build/m1run.py`).

## Deferred independent verifications (to run later, in batches)

The author decided on 2026-11-21 that independent verifications may be deferred and run later in
batches, to control cost. Each entry names what to verify and against which state. A batch should
work from the committed tree and rebuild from the ROMs.
- **M2, after the last fix** (commit 387d284): **done on 2026-11-21**, on the tree of commit
  a14c4bc. The full re-verification of the fixed build found nothing wrong, and the completeness
  review found documentation issues only, now corrected ([m2.md](m2.md) 7.2; results in
  `build/m2/step2/reverify_result.json` and `review_result.json`). Left over, and not
  verifications: the playable test's thin coverage before the game starts (M4; closed
  2026-12-05, covered by M4's menu suite: flow, opts, redef, keymap, inmap, s11acc). The
  measurements the review found missing are made ([perf2.md](perf2.md) section 6).
- **Benchmark disk** ([bench.md](bench.md)): everything except the floppy-writing code, which
  gets a narrow review now: rebuild and hash, the figures against the m2run harness, an
  independent AmigaOS-in-the-emulator sequence (delete, rename, fragmenting files, repeated
  sessions), the refusal cases, the 68060 function check. **Run by script on 2026-11-23 for
  build 282859, chip and fast disks** (bench.md 7.1; `build/bench/i1/verify.sh`, results in
  `build/bench/i1/verify2/summary.md`; emulated, and the implementer's own runner, so not
  independent): reproducible rebuilds, the full sessions of both disks (the fast one also on the
  A1200 without fast RAM, in place, and its short variant on the 060 model), the figures against
  the m2run harness, the refusal cases, AmigaOS 3.1 steps b, d and v with a second session: all as
  expected. Ran on real hardware on 2026-11-23 ([bench.md](bench.md) 9.3; `build/bench/hw/2026-11-23/` and
  `2026-11-23b/`): the chip disk on the stock A1200, the fast disk on the TF1260, and the three fast disks of
  build 965734 (`FAST_CACHE` 0-2) on the TF1260; every TF1260 run correct (4 of 4 runs, replay sync kept, image
  unchanged, checksum OK, saved). Not run: the floppy writer's planted faults (`mfm.s` unchanged); the
  full-length fast session on the 060 model; the independent AmigaOS sequence this entry asks for
  (the script ran `bench.py`'s own steps b, d and v).
- **Performance item 2, steps 1-5** ([perf2.md](perf2.md) 7.1-7.5, and the preparation for
  step 5): **done on 2026-11-22**, against commit e70700e, in five short reviews (unpack, lists,
  snapshot, marks, caches), each finding checked by code or by a script that was rerun.
  No high or medium findings; 10 low. Results in `build/review/NAME.md` with the check
  scripts in `build/review/NAME/`. Before the reviews, `SPR_SNAPCHK` = 1 and `SPR_GRPCHK` = 1
  ran on the exact builds of the six scenarios: no difference, lockstep and m2check clean
  (`build/review/chk/chk.out`); the groupings of snapshots over 210 pieces stay unchecked (35
  in duo1_stage1). The three documentation findings are corrected (S1: the blank flags'
  premise in perf2.md 7.4; marks L3: the hooks' condition codes; caches C1: the names of
  routines step 5 removed); the others are under "Small fixes still open". Not looked at
  separately, as before: the instruction-cache layout on the start screen and in the other
  phases. Still to do from the step-1 entry: a rebuild of the benchmark disk from the current
  tree (deferred item 2). Done on 2026-11-23 (item 1 of D, build 282859; bench.md 0).
- **Performance item 3, step 1 and the strobe fix** ([perf3.md](perf3.md) sections 4 and 5):
  the scheduler change of early planning (`R_EARLY`; `src/hal/r_main.s`, `hal.s`, `blit.s`,
  `m2api.i`) and the two-instruction fix in `r_vertb`, against the commit that will hold them
  (committed as 21d1e1d; accepted in `build/accept/i3s1b`). A review should cover, from the risks the two agents named
  (`build/perf/i3w/impl1.md`, `fix1.md`): (1) the bookkeeping of two renders at once:
  `r_estart`, `r_wswap` against what `r_chkdone` does at the same VERTB, `r_export`, and that
  nothing of the newer render is shown before the waiting render's commit (a planning must
  write no display buffer by CPU; the implementing agent checked that by reading); (2) the
  gates on `RV_WAIT` in `r_strobe`, `r_blten`, `r_ovl_start` and `r_vertb`, in sequential
  mode, overlap mode, long ticks and replay builds, where the waiting render's commit waits
  for the next body, with the anomaly count (`RV_ANOM`), late swaps (0-2 per timing run) and
  tearing; (3) the wake-up: INTREQ bit 0 (TBE) as a new interrupt source, `hal_soft` testing
  INTREQR first, `r_cend`'s poll, the clear in `r_strobe`, a stale `RV_CEID`; (4) the
  conditions of `r_echk` and `r_early`, with the "at least a frame" rule, which was not in
  the agent's brief, and an early planning that a tick release suspends and that keeps its
  older snapshot through that tick; (5) the planning stack, 72 bytes smaller (1,252 bytes),
  and `R_EARLY` = 0, which no standalone test ran; (6) the strobe fix and the two ways into
  the same call in game builds (a VERTB-fallback render in a long tick, `r_ovl_start` after
  a masked fallback planning), which were read and not reproduced under `hal.s`.
  **Status 2026-11-22: done** ([perf3.md](perf3.md) section 8). r1 ((1), (3), (4), and (2) in
  sequential mode; `build/review3/r1_note.md`), r2 (the other modes, (5); `build/review3/r2.md`)
  and r3 ((6), the verdict rule, a forced variant under `hal.s`; `build/review3/r3.md`) have run.
  The fixes are applied and accepted: F1 (r1, high: the repeated done id), F3 and F4 (r1;
  `build/accept/f1fix`), F1 (r3, medium: the strobe's residual window), F3 and F4 (r3) and L1
  (r2) (`build/accept/fx`; the rates within 0.4 %). Not verified: r2 L2 (reach unconfirmed) and
  r1 F2 (a model), both under "Small fixes still open"; a forced variant through `r_go`; r3's
  forced game variants (G2 / G3) under the fix, and lockstep and m2check on them.
- **Performance item 4, step 1, the fast-RAM profile** ([perf4.md](perf4.md) section 7; committed as
  f2fa250; accepted in `build/accept/i4s1fast`, which ran the exact build of m1_stage1 on the 030, 040,
  060 and EC060 models): poisoned runs of m2_stage1_long, the attract and demo scenes and the yield
  variants; a 32-bit fast-RAM case on the 030 model (its fast RAM is in the 24-bit range); the tightest
  1P trace build in the fast profile; the cost of the PC-relative forms a fast build loses; which of
  the six PC-relative references made the withdrawn spike draw other content; the harness's reads of
  moved regions beyond grep.
- **Performance item 4, step 2, work RAM, stack and sprite buffer** ([perf4.md](perf4.md) section 8.5;
  committed as a7be0db; accepted in `build/accept/i4s2fast2` and `i4s2chip2`): the 132-drop
  sweep is done (2026-11-23, `build/perf/i4s2/sweep/summary.md`): 70 of 132 caught, 62 not (perf4.md 8.5;
  code coverage, 2026-11-23: 53 of the 62 never ran in the two recordings, 9 ran without a visible effect);
  lockstep at another block base (item 24's acceptance ran at $20E000 and $4000E000, below); the
  implementer's own proofs on the final tree (they predate `ST_FPEEK`; both acceptances ran on it); a
  separate test of `ST_FPEEK`.
- **Performance item 24, the fast block from exec's `AllocMem`** ([perf4.md](perf4.md) section 9; done
  2026-11-23, accepted in `build/accept/i24fast` and `i24chip`, emulated): **run on hardware on 2026-11-23** (the TF1260: block $08017000, `ST_FBASE` $08017800 in
  every fast run, every run correct; [bench.md](bench.md) 9.3, [perf4.md](perf4.md) 9.4). Not run: an
  `AllocMem` that fails on a machine with fast RAM; slow RAM and several fast headers.
- **Fast-profile cache variants, `FAST_CACHE`** (item 35 **done 2026-11-23**, emulated; [perf4.md](perf4.md) 10.5;
  commit 475f2e5 built the variants): `FAST_CACHE` 2 is the fast profile's default; `emu.py` has the data-cache
  models a1200_040dc and a1200_060dc, which `m2accept --profile fast` uses; accepted in `build/accept/i35fast`
  (PASS). Still deferred: that the dc models' data cache takes effect with the MMU off (not shown: identical runs
  with and without it; a copyback store / `CINVA DC` / load probe would show it). Real hardware: the TF1260 runs
  of 2026-11-23 (c2; the benchmark's own checks passed, no screen corruption reported).
- **Performance item 4 step 3, option (b), the image through the 040/060 MMU** ([perf4.md](perf4.md) section 11;
  done 2026-11-23, emulated; accepted in `build/accept/i4s3fast`, PASS, `ST_FIMG` $4003C000 in the a1200_060dc and
  a1200_040dc runs' dumps; **run on the TF1260 on 2026-11-23**, REAL HARDWARE: disk E +24 to +52 % renders per
  second over c2, every run correct by the benchmark's checks; perf4.md 11.9, [bench.md](bench.md) 9.5): the
  branch-cache stall's mechanism (not found; the branch cache was off in `FAST_MMU` builds on the 060,
  [hal.md](hal.md) 10.5, but REAL HARDWARE disk K3's run 4 stopped starting renders with it off, 2026-11-24; on
  again since 2026-11-26, item 39, disk F6 clean on the TF1260); the
  blinking cells (real hardware only, not from the MMU; **solved in the tree 2026-11-25**: the display list
  cleared BLTEN at line 0 of every frame and the CPU set it again, and on the real machine a blit running or
  ending at that moment is displaced or dropped; found by disk K4's capture and measured by the race disks, REAL
  HARDWARE; the fix `build/perf/i4s3/c7/min2.diff`, blitter DMA never switched off, is applied to the working
  tree and accepted in PUAE on both profiles, emulated; confirmed on hardware, REAL HARDWARE: disk F3 with `min.diff`
  alone (2026-11-24), then disks F4 and F5 on the TF1260 and C4 on the stock A1200, built from the applied tree
  (2026-11-25), no blink seen in any of them; perf4.md 11.9,
  [bench.md](bench.md) 9.8 to 9.10; "Next steps", item 4, "Open after the blink fix"); the benchmark's
  `SYS mmu hal cacr` line (fixed 2026-11-26, item 40: read again after `fast_mmu`, it shows the running CACR,
  $A0808000 on disk F6); the 2-3 s
  map-to-game pause (every disk, not examined); G's copper NOOP (`build/perf/i4s3/g.diff`: no cure, not ported);
  the PUAE write-path artefact (perf4.md 11.6: read from PUAE's source, not traced; `FM_DIMG` write-through works
  around it); the 040 PTESTR test on real 68LC040/EC040 parts, the MC68EC060 beyond PUAE's ec model, `FAST_CACHE`
  0/1 with the MMU on; option (a), the image relocated at load time, for 020 configurations (only if they
  benefit, the author's condition); the acceptance margins (perf4.md 11.7: thinnest 7 frames of 28 in i24fast
  and i4s3fast, 8 in i35fast; they move between builds without an explanation).
- **M4's two PUAE checks** (deferred.md 116 and 136; carried to the next batch by the author, 2026-12-05; about 4
  requests), against the tree as committed after S13 (M4 closed): 116, a PUAE grab of a P2-only game's continue
  countdown (the no-credits line; about 2); 136, hold.py's frames (hd_*) against s10i2's (n_*), and keymap.py /
  kd.py rerun on HEAD's ADF (about 1 each; S13 changed keymap.py's model entries).
- **M5, B8** (HEAD 09d9ace): **done on 2026-12-07**, on a scratch copy of the committed tree, the sets and the
  products rebuilt from the ROMs (byte-identical to build/m5/s1/sets and build/m5/s5h). Verified: A1, A2 (four
  models); A3-A11 and B2's claims K1-K13 re-run from each note's own command (inventory build/perf/m5b/b8i1/inv.tsv,
  about 100 PUAE-minutes) and judged against the recorded figures (b8j1_note.md): A3, A4, A7b, K1, K8's ranges EQUAL;
  A5, A6, A8a hold every rule; A5b, A7c, A6's channel order differ by intended changes. Static, by fresh verifiers
  from the code (b8v1, b8v2): A6 (qualified: m5-design 13.2 corrected), A7, A8, L7's fix, K2, K5, K6, K13 confirmed.
  NOT SHOWN (they rest on the earlier proofs; deferred.md 165): A7a e4, A6's one-tick tie, A5's and A8b's WAV
  clauses, A9 2P, A11's 2-frame share, K10 / K13's latch watch; K8's fast-RAM evidence (emu.py dumps chip RAM only,
  164). m2phases / m2accept not re-run (scenario builds unchanged). Report: [m5.md](m5.md) 2.

## Small fixes still open

The Phase 0 list (emu.py, code_report.py, video_blitcost.py, video_report.py, stats.json) was
done during M1. Still open:
- `docs/analysis/video-profile.md` section 3.3 shows the old HUD/world blit-cost split (HUD
  550-749). The corrected numbers are in `build/video/blitcost_*.json`, summarised in
  m1-reference.md section 6.
- `tools/mame/lua/cpu_frames.lua`: add the scripted waits $1C5B8, $1C5E2 and $1B4D2 to
  `WAIT_TST`; without them 191 frames of full2 look 100 % busy.
- `tools/mame/lua/m1_scenario.lua`: count only the tick store at PC $001A02 (m1.md open
  issue 7). S is not affected.
- `bgcheck` in replay builds: accept the scheduled scroll state (m1.md open issue 11).
- `tools/analysis/full2_*.py` hard-code `build/full2`; give them a `--base` directory option so
  a 2-player recording can be analysed side by side with full2.
- Some docs use a `REC="..."` / `$REC` shell idiom that doesn't word-split in zsh; spell the
  options out instead.
- From the review batch of performance item 2 (2026-11-22, `build/review/`): three of its lows
  are fixed (`build/review/fixes.md`): `apply_marks` refuses a mark whose slot does not match
  its site (`MARK_SITES` in `tools/build/m2.py`; marks L1); `--tables auto` counts the
  `blob_table` entry of a gap split in its first-pass decision, so it moves the tables to S2
  when that pass ends within 12 bytes of `HAL_END` (marks L2); `blittest`'s list tests now
  also make an empty call before every list and reach the game's maxima, 8 rectangles, 16
  pieces and 6 objects (lists L2; `e_list`'s `bra.s .did` is within 8 bytes of its range).
  The two speed candidates were built as step 0 of performance item 3 (2026-11-22): the
  partial restore no longer calls `spr_rest_fl` with an empty list (lists L1), and
  `spr_cmp_pl` no longer repeats the in-order compare its two callers have just made
  (caches C2). Accepted (`build/accept/i3s0`); no measurable gain (RL_FECCK within 0.4 %,
  tens of CCK in the phases concerned).
- From performance item 3 (2026-11-22, [perf3.md](perf3.md) sections 5 and 7):
  `tools/amiga/m2test.py`'s `verdict()` requires every frame of a state to be exact only for
  painter and tick-end runs, so in the core suite with real modules a window mismatch outside
  the R(V) states (the states taken from the M2 MAME references) still passes. The game-build
  case of the strobe fault (a chain strobe in `r_vertb` that holds a pending VERTB) was read
  from the code; the review's r3 forced it under `hal.s` (counters) and found that it shows no lit
  border there, so m2check cannot see it (perf3.md sections 5 and 8). blittest's chain model has no wake-up
  instruction (`R_WAKE_INS` stays 0 there), so no blittest case ends a chain with the
  instruction `bq_end` gained; the acceptance's two blittest jobs pass on the final tree
  (`build/accept/i3s1b/reg/blit.log`, `blit_lists.log`), and the fixer's own proofs ran none.
- From the review of performance item 3 step 1 (2026-11-22, [perf3.md](perf3.md) section 8):
  - r2 L2 (low, reach unconfirmed): in replay builds a VERTB without a body runs no `r_bltacct`,
    so an `r_early` after it applies the "at least a frame" rule with the frame before's
    `RV_BLTON` and an uncharged `RL_BLTCCK` and can start early where the rule refused at the
    chain's end (`src/hal/r_main.s`: `r_echk`, `r_bltacct`). Fix as r2 suggests: `r_early`
    refuses when ST_FRAMES moved past the frame of `RV_BLTONF` without `r_bltacct`; first check
    whether such a VERTB can land in the STOP wait (`hal_vertb`'s replay test, or a counter run).
  - r1 F2 (low): the "at least a frame" rule counts planning and chain time but not the tick, so
    it may refuse early starts that would gain (model only, not measured).
  - r3's pointers: `hal_vertb` starts after line 40 (no stripe in that frame) in 7-21 frames per
    exact_m2_attract_pics run with no strobe hold, cause not studied (replay bodies, debug halts,
    a long masked section?).
  - r2's pointer: `RT_EARLY` and `RT_EWAIT` are not in m2run's `status.json`.
- From performance item 4 step 1 (2026-11-22, [perf4.md](perf4.md) sections 5 to 7):
  `FAST_POISON_CTL` writes above the block without a room check (diagnostic builds only). The bottom of
  fast RAM taken as dead (an accelerator's MMU table there would be overwritten): closed by item 24
  (2026-11-23, perf4.md section 9), the block is now exec's allocation.
- From performance item 4 step 2 (2026-11-23, [perf4.md](perf4.md) section 8.5):
  - dropped fields: the sweep of all 132 (`build/perf/i4s2/sweep`; exact builds, m1_stage1 and, for those
    it missed, duo1_stage1) catches 70; 62 are not caught (61 of 128 work-RAM fields and the `sprbuf` field
    $279E). Code coverage in MAME (2026-11-23, `build/perf/i4s2/cov`, perf4.md 8.5): 53 of the 62 never ran in
    either recording (48 ambiguous `#imm`, 5 abs.L), so the sweep could not catch them; 9 ran, and their drop
    showed no effect at the dumps: $27FE, $2816, $4A50, $4A8C, $1B6B0, $1B6C4, $1B744 (`#imm` addresses),
    $1E82E (`init:ptr`) and $279E (`sprbuf`); why: not determined. Not covered: other scenarios (attract, demo,
    m2_stage1_long, later stages), whether the 53 run elsewhere in the game, and why 6 caught fields'
    breakpoints did not hit;
  - other block bases: lockstep-tested at $201000 and, since item 24, $20E000 and $4000E000 only;
  - the mirror is in every fast build that moves a game region (needed: m2phases' builds halt without a
    debug halt). Halted frames count in the m2phases window, so its rates read at most about 0.1 % low;
  - `m1run.py` and `pftest.py` read `ST_HALTED` (2 while mirroring counts as halted there too); they never
    run fast builds. `m2test.py`, `pftest.py` and `sprtest.py` read the old chip addresses (chip profile);
  - the game over of the playable fast build (frame 10,000; step 1 11,375, chip 10,575) is not explained;
    that build was played by the harness only.
- From item 24 (2026-11-23, [perf4.md](perf4.md) section 9.4): emulated (KS 3.1 models) and, since
  2026-11-23, on the TF1260 (bench.md 9.3); duo1_stage1 and
  the other scenarios through the acceptance only; not run: slow RAM, several fast headers, an `AllocMem` that
  fails on a machine with fast RAM. A failing `AllocMem` or an unusable block runs in place with no message,
  even when another range would fit. The a500acc and a500c models could not be run in the premise check
  (`build/perf/i4s2/b0/facts0b.md`; exit 1, cause not determined; not fast-profile targets); the premise runs stopped at 1,500 frames, before 4 models
  reached game ticks. Renders per second 0.2 to 0.4 % lower at the new base: not explained.
- Item 13, `SPR_GRPCHK`'s gap (`build/perf/i4w/facts1.md` section 4): the check compares no
  grouping of a snapshot over 210 pieces (its list behind the piece list has 2,528 bytes of room).
  Such snapshots: 36 / 2 / 2 in the timing runs of duo1_stage1, m1_stage1 and m2_stage1_long, up
  to 50 in the trace runs, at most 493 pieces; in the exact builds 0-35 of 882-3,067 groupings
  per scenario are not compared (`build/review/chk/chk.out`). Closing it needs 12 x 493 = 5,916
  bytes for the largest snapshot seen, or a separate check-only list of `LIST_SIZE` = 9,760 bytes
  for any snapshot: a new map region in check builds (`tools/build/m2.py`) and `spr_group_chk`'s
  list base. Not narrow: recorded, not closed.
- `tools/analysis/cpu_amiga.py`: re-run it with display-aware blit costs (0.31 ms at 4 planes,
  0.43 ms at 5 planes per 16x16 object) once the A500 graphics scheme is chosen.

## Before the repository goes public

The repository is meant to become the public release; the remote stays private until then.
- Add LICENSE (choice pending), README (no ROMs or Kickstarts included, users supply their own
  and they are SHA1-checked, built disks are personal and not distributable, no affiliation with
  the rights holders, reference MAME version 0.289) and a NOTICE crediting MAME's mugsmash.cpp
  driver (hardware reference) and okiadpcm.cpp (OKI decoder), plus the downloaded tools and their
  licences.
- NOTICE must also credit the ZX0 68000 depacker (Emmanuel Marty; ZX0 by Einar Saukas; zlib
  licence): `gfx_unzx0` in `src/hal/gfx.s` is an altered version of it and carries the original's
  notice in its header (performance item 2, step 1).
- Replace the internal workflow jargon in docs and tool comments ("main session", "agent",
  "verifier", "attempt 3") with neutral wording.
- Make the reference recording a parameter in `tools/mame/gfx_runs.sh` and `cpu_stats.py`
  (it is the author's private `rec/inp/full1.inp`, not distributed).
- Optional: find Kickstarts by SHA1 in the configured folder instead of by file name.
- Optional hygiene: `tools/build/bgtiles.py` hard-codes 12 screen offsets taken from the
  game's calls of its screen routine; they could be derived from the code at build time.

## Next steps (Phase 1, see feasibility.md section 5)

1. **M1:** done (see above).
2. **M2 (implemented and verified, emulated; 2026-11-21):** sprites and the FG layer. Design:
   [m2-design.md](m2-design.md) (the author agreed to decisions A-G on 2026-11-20); report:
   [m2.md](m2.md).
   - **Correct:** the acceptance criteria of design section 11 hold, in 1P and in a new
     2-player scenario built from duo1; criterion 4 (no disturbance of the logic) holds in the
     gameplay windows
     only (outside them 4-21 Amiga-only overruns per run, at boot and scene builds). Lockstep
     with MAME 671 of 671 dumps (also on the emulated
     68030, 68040, 68060 and EC060); 641 of 641 checked frames are pen-exact and MAME-exact; no
     new game patches.
   - **Slow:** the picture updates 9.4 times per second in 1P stage 1 (m1_stage1), 8.1 in the
     longer stage-1 scenario and 5.1 in 2P stage 1 (emulated, stock A1200, chip RAM only). The
     game logic keeps full speed (S about 1.05-1.08). The limit is the CPU's work per render
     (159k CCK in 1P, 328k in 2P, where the design had assumed 15k), so the display rate is
     about half of step 1's estimate. Recalibrated estimates over all gameplay, with the design's
     cache sizes (the build's smaller caches give a little less, m2.md 4.4): 1P 8.8 baseline and
     11.4 with all levers; 2P 5.0 and 6.4. With fast RAM and triple buffering, which is not
     built: 20.7 (1P) and 13.6 (2P); 17.3 and 11.7 with double buffering. The levers are listed
     in m2.md section 8 (M7).
     Remark of 2026-11-22: after performance items 2 and 3 (below; [perf2.md](perf2.md),
     [perf3.md](perf3.md)) the same three timing windows give 13.45, 12.02 and 7.67 renders per
     second (14.81, 13.07 and 8.40 with overlap), with RL_FECCK at 103k, 120k and 193k CCK.
   - **Playable ADF:** `build/m2/mugsmash-m2.adf` (joystick in port 2, Free Play, debug palette,
     no sound; graphics up to stage 1 and bonus 1). Controls as built: directions, fire =
     attack, second fire button = 1 Player Start; jump, back attack and player 2 are not mapped
     yet (M4). How to try it: m2.md section 9.
   - **Verification:** the step-2 build tasks (T1-T5, the duo1 analysis, the hardware test disk)
     were each independently verified, with one fix round where needed; the foundation and doc
     tasks had no verifier of their own, and the fix to T4's checker was re-checked by the
     integration and the final verification. The final end-to-end verification reproduced the
     builds bit for bit and the figures to rounding, and found one blocking bug (letters missing
     from the playable build's tile store at the name entry, dropped silently); it was fixed,
     with a miss counter and a playable test (`tools/amiga/m2play.py`). The fixed build was then
     re-verified independently and the documents reviewed for completeness (2026-11-21, m2.md
     7.2): rebuild byte-identical, lockstep 185 of 185 dumps, 145 of 145 frames pen-exact and
     MAME-exact at new dump points, no missing tile, every negative control caught; the review's
     findings were documentation issues, now corrected.
   - **Real hardware** (the author's test-disk runs, rec/hw; hwtest.md, m2.md 5 and bench.md): the
     A500 matches the emulator exactly. On the stock A1200 the CPU suffers less from the blitter
     than emulated, but the real 68EC020 is 13-31 % slower on its own. On the TF1260 (LC060),
     code in chip RAM is not cached and runs slower than on a stock A1200, while fast RAM is
     4-17x faster with no blitter contention, so that board needs the fast-RAM profile. Blitter
     pause/resume works on all four machines.
   - Open issues for M3 and later: m2.md section 8 (tile store nearly full, 2P tile-cache
     misses, 1 KB display lists too small for 256-colour loads, 60 s boot at floppy speed,
     Amiga-only overruns outside gameplay, the unreadable frame stripe in some halting dumps).
   Step-1 notes:
   - Key measurement (emulated A1200, chip RAM only): while the blitter runs, the game code runs
     at 0.43x speed (S 0.46), so the logic tick and the blits are time-sliced.
   - **Step 1 (measure-first spikes) is done and verified** ([m2-step1.md](m2-step1.md)):
     - the 8-plane FMODE 3 shear-scrolled display is pen-exact at all 64 fine positions, and the
       copper-switched double buffer flips in the intended frame;
     - blitter pause/resume by toggling blitter DMA is exact, and the resumable copper blit
       chain works;
     - recalibrated display rate (est.): about 20 renders/s mean in gameplay at baseline, about
       28 with the overlap scheduler, two game hooks and triple buffering;
     - fast RAM: 1 MB is enough for the whole speed gain
       ([analysis/fastram.md](analysis/fastram.md)); a fast-RAM profile follows M2;
     - a real-hardware test disk for OCS/AGA, 68000-68060, Kickstart 1.2-3.1
       ([hwtest.md](hwtest.md)); the author's results are in (see above).
   The questions the design answers (m1.md section 6):
   - one display latency for BG, FG and sprites;
   - a window-sized composited playfield and a per-stage or cached tile store instead of
     M1's full-tilemap mirror, with two playfields for stage 4;
   - measure S under blitter load with the first BOB renderer.
   **Before M3: performance work (author's decision, 2026-11-21).** The order is:
   1. a real-hardware benchmark disk ([bench.md](bench.md)): `build/bench/mugbench.adf` runs 1P
      and 2P stage 1, each in sequential and overlap mode, and writes `RESULTnn.TXT` to a normal
      Fast File System disk that AmigaOS can read, delete from and write to. Built and tested in
      emulation (including AmigaOS 3.1 itself reading, deleting and validating the disk); not
      independently verified. **Run on the author's two machines (2026-11-21; bench.md 9.1, the
      files are in rec/hw):**
      - stock A1200: 7.3 renders per second in 1P stage 1 and 3.9 in 2P (7.7 and 4.1 with
        overlap), about 0.8x the emulated figures. The planning takes 1.36x the emulated CPU
        time, the blitter phase is within 5 %, and the game logic keeps full speed (S about 1.0,
        est.; no Amiga-only overruns);
      - A1200 + TF1260, everything in chip RAM: 1.9-2.0 in 1P and 0.7 in 2P, and the game logic
        itself at about half speed. That board needs the fast-RAM version (item 4);
      - both sessions saved their results at the first write;
      - **rebuilt from the current tree on 2026-11-23** (item 1 of D; bench.md 0): two disks of
        build 282859, chip (`build/bench/i1/mugbench.adf`) and fast (`mugbench_fast.adf`,
        `--profile fast`); verified by script in emulation (bench.md 7.1); **run on hardware on
        2026-11-23** (bench.md 9.3), renders per second in runs 1-4 (1P and 2P, sequential and overlap):
        stock A1200, chip disk 10.4 / 11.4 / 5.8 / 6.3 (0.76-0.79x emulated, +42 to +52 % over build
        340715); TF1260, fast disk 12.7 / 14.9 / 6.8 / 7.8, and with the data cache over the fast block
        (`FAST_CACHE` 2, build 965734) 18.6 / 20.7 / 11.1 / 12.7;
   2. cheaper planning per render: the metasprite and upload hooks (decision G), loops that fit
      the 68020's 256-byte instruction cache, cheaper tile decoding. **Complete on 2026-11-22
      (steps 0-5).** **Plan agreed on 2026-11-21** (savings per render in 1P / 2P, emulated, est.; today 159k / 328k CCK, and
      1.36x that on the real stock A1200):
      - step 0, **done on 2026-11-21** ([perf2.md](perf2.md)): the acceptance command
        `tools/verify/m2accept.py`, the per-phase timing report `tools/build/m2phases.py`, the
        baseline and the measurements of m2.md section 8. Baseline (emulated): 9.38 renders
        per second and RL_FECCK 159k CCK in 1P, 8.07 and 198k late in stage 1, 5.12 and 328k
        in 2P. The acceptance passes at fresh dump points (lockstep 187 of 187, pen-exact and
        MAME-exact 147 of 147);
      - step 1, **done on 2026-11-22** ([perf2.md](perf2.md) 7.1; estimate 8k / 45k): the
        store's blocks hold a plane-pair byte per pixel pair (store format version 2; plain
        bitplane rows pack 16-24 % worse and do not fit the store regions), `gfx_decode`
        converts a row in 4 swaps instead of 7 and has its own unpack loop, each loop within
        256 bytes. Measured (emulated): RL_FECCK down by 8.6k CCK in 1P, 18.4k late in stage
        1 and 43.5k in 2P, to 150k, 179k and 285k; 9.67, 8.52 and 5.60 renders per second.
        The acceptance passes at the fresh dump points (lockstep 187 of 187, pen-exact and
        MAME-exact 147 of 147); its every-frame probe now takes the game-over frame from the
        longer play when the shorter one has none. New playable ADF: SHA-1 b526408e...;
      - step 2, **done on 2026-11-22** ([perf2.md](perf2.md) 7.2; estimate 14k / 25k): the
        blit queue has list calls (`bq_composen`, `bq_copy8n`, `bq_objects`: several pieces,
        rectangles or objects per call, falling back to the plain calls where a chain buffer
        has no room), the restore search finds word runs with `bfffo`, and the composition
        and copy loops are within 256 bytes (the object writer's is not). Measured
        (emulated): RL_FECCK down by 20.2k CCK in 1P, 23.3k late in stage 1 and 38.6k in 2P,
        to 130k, 156k and 246k, which is 144 % and 154 % of the estimate in 1P and 2P; 10.39,
        9.23 and 6.11 renders per second. Against the baseline that is 28.7k, 41.7k and
        82.1k less. The acceptance passes at the fresh dump points (lockstep 193 of 193,
        pen-exact and MAME-exact 153 of 153). Its first run failed on a blind negative
        control: where the planted fault shows moves with the build's speed, so the control
        now has eight points instead of two, and the `vref_eq_tag` control of the two long
        stage-1 scenarios has six fixed points each (the last run with them: exit 0, lockstep
        205 of 205, pen-exact and MAME-exact 165 of 165). It also runs blittest with `--lists`, and
        blittest's G_M check counts a read at the frame wrap (raw line 312) as line 0. The
        step adds 1,116 bytes of resident code: the 2P builds have about 1.9 KB of resident
        room left for steps 3-5. New playable ADF: SHA-1 28bc0809...;
      - step 3, **done on 2026-11-22** ([perf2.md](perf2.md) 7.3; estimate 10k / 10k), as a
        cheaper snapshot parse and not as the upload hook it was planned as: `spr_parse_buf`
        skips never-written sprite entries eight at a time, parses a run of written entries
        entry by entry and tests Y before X; `spr_parse_rec` takes a record with two reads
        instead of five; a piece is written as two longs. Only `src/hal/spr.s` changed (no
        game patch, no interface, no check). The upload hook was examined and not adopted:
        the Amiga dumps show that other game routines write visible entries into sprite
        entries 50-349 above the uploaded list (50 in every m1_stage1 gameplay dump; 200 in
        duo1_stage1 at vbl 12946, 168 of them in the window; 200 in 20 of 32 m2_attract_pics
        dumps), so the snapshot must read every entry and the hook alone gives it nothing.
        Measured (emulated): RL_FECCK down by 4.7k CCK in 1P, 6.2k late in stage 1 and 5.5k
        in 2P, to 125k, 150k and 241k, which is 47 % and 55 % of the estimate in 1P and 2P;
        10.60, 9.51 and 6.21 renders per second. Against the baseline that is 33.5k, 47.9k
        and 87.6k less. The saving is under half the estimate in 1P, so the series stopped
        for a decision: the author decided on 2026-11-22 to keep the result as step 3 and to
        move the rest to step 4. The acceptance passes at its first run (exit 0; lockstep
        205 of 205, pen-exact and MAME-exact 165 of 165); no check, control point or test
        tool changed. The new build switch `SPR_SNAPCHK` parses every snapshot a second time
        with the previous parse and compares: no difference in m1_stage1 (about 1,500
        renders) and duo1_stage1 (about 3,000). The step adds 64 bytes of resident code: the
        2P builds had about 1.9 KB of resident room left after it (1,884 bytes in the
        trace build). New playable ADF: SHA-1 1407b849...;
      - step 4, **done on 2026-11-22** ([perf2.md](perf2.md) 7.4; planned at 11k / 20k as
        the metasprite hook and reuse of unchanged groups, plus the dirty flags and the
        upload hook moved from step 3), in two parts, each measured and accepted on its
        own. Both premises were measured on MAME before anything was built. The game's
        routines write fixed sprite entries in practically every snapshot interval, but
        only 2.3-2.8 of the 92 blocks of 8 fixed entries, so dirty flags pay per block and
        not as one flag; and between snapshots only 17-25 % of the records are identical,
        while 94-97 % of the pieces from fixed entries lie in an unchanged group, so reuse
        pays for the fixed/HUD groups only. On these results the author set part a at
        4.5k / 5k, rescoped part b to the unchanged fixed/HUD groups (6k / 8k, no game
        patch) and dropped the metasprite hook: 10.5k / 13k in all. Part a: the new patch
        kind `mark` (8 lines in `tools/build/m2_patches.tsv`, the first game patches since
        M1; the upload hook of decision G is adopted in this form) makes the game's
        sprite-RAM writers mark the 8-entry blocks they write, and the snapshot parses the
        marked blocks and the records and keeps the previous pieces of the other blocks;
        sprite RAM stays byte-identical to MAME. Part b: the grouping takes an old group
        over when its pieces, and the piece that ended it, are the same in the previous
        piece list (68-93 % of all groups in the check runs). Measured (emulated): RL_FECCK
        down by 12.3k CCK in 1P, 14.5k late in stage 1 and 19.4k in 2P (part a 5.1k / 7.4k /
        8.6k, part b 7.1k / 7.2k / 10.7k), to 113k, 135k and 221k, which is 117 % and 149 %
        of the revised estimate in 1P and 2P; 11.15, 10.07 and 6.50 renders per second.
        Against the baseline that is 45.7k, 62.4k and 107.0k less (28.8 %, 31.6 % and
        32.6 %). The hooks' time in the game's ticks is outside these figures (est. 0.6k-1k
        CCK per render interval, not measured). The acceptance passes at its first run for
        part a and for the final tree (exit 0; lockstep 205 of 205, pen-exact and
        MAME-exact 165 of 165); no check, control point or test tool changed. The build
        switches `SPR_SNAPCHK` (now against the full parse) and the new `SPR_GRPCHK` (every
        grouping made a second time by the plain grouping) show no difference in m1_stage1,
        duo1_stage1 and m2_attract_pics. The step adds 1,060 bytes of resident code: the 2P
        builds had 820 bytes (trace build) and 1,636 bytes (timing build) of resident
        room left after it. New playable ADF: SHA-1 ebb1e262...;
      - preparation for step 5, **done on 2026-11-22** ([perf2.md](perf2.md) 7.4, at its
        end; not a step, no HAL source changed): three items deferred at step 4. Both check
        switches ran on m1_attract, m1_demo and m2_stage1_long without a difference, so they
        have now run on all six scenarios in timing replay builds (the exact builds remain).
        The resident room is solved and its cause corrected: what filled the HAL region of
        the long replay builds was the scenario's scripted-input table (26,424 bytes in
        duo1_stage1), not the store's block tables; `tools/build/m2.py` now places it in S2
        with the replay tables (`--tables hal` keeps the old layout, which the benchmark
        disk's builds use), and the 2P builds have about 27 KB free (27,232 bytes in the
        trace build, 28,048 in the timing build). The tightest measurement build is now
        m1_stage1's trace build with 9,040 bytes. A new, smaller limit: in the 2P trace
        build the store ends 3,484 bytes below the trace ring in S3, which growth of the
        store's data in that build could reach. The acceptance's long scripted play runs
        18,000 frames instead of 14,000 (margin to its end 6,175 frames instead of 2,175;
        the probe's dependence on a game over remains). Measured (emulated): the timing
        builds' figures equal step 4's exactly. The acceptance passes at its first run
        (exit 0, `build/accept/prep5`; lockstep 205 of 205, pen-exact and MAME-exact 165 of
        165); the playable ADF is unchanged;
      - step 5, **done on 2026-11-22** ([perf2.md](perf2.md) 7.5; estimate 8k / 15k, revised
        to 6k / 15k): leaner cache and match passes. A premise check before anything was
        built split the cache pass and the match by kind of access (a regression over the
        trace renders and a counting copy of the tree): a tile miss cost 412-476 CCK in the
        cache pass besides its decode, a composed hit about 590 and a match candidate about
        350, and leaner paths could save at most 6.5-7k in 1P and 15-16k in 2P; the author
        revised the estimate to 6k / 15k and made the kept lookups of taken-over groups
        optional (not built). The tile run handles a miss inline without repeating the lookup
        (`spr_tc_get` and `spr_tc_mru` are gone), the composed-cache lookup and insert make no
        call and save no registers on their common path, and the match clears its buckets by
        `movem`, computes its keys inline and builds its chains with a running pointer. The
        rules are unchanged; only `src/hal/spr.s` changed, with 60 bytes less resident code.
        Measured (emulated): RL_FECCK down by 7.8k CCK in 1P, 11.6k late in stage 1 and 23.6k
        in 2P, to 105k, 124k and 198k, which is 130 % and 158 % of the revised estimate in 1P
        and 2P; 11.58, 10.51 and 6.99 renders per second. The cache pass went from 9.1k /
        12.9k / 25.4k to 5.1k / 6.5k / 11.9k and the match from 4.7k / 5.5k / 7.1k to 2.3k /
        2.4k / 3.0k (trace builds). Against the baseline that is 53.5k, 74.0k and 130.6k less
        (33.7 %, 37.4 % and 39.8 %). The acceptance passes at its first run (exit 0,
        `build/accept/step5`; lockstep 205 of 205, pen-exact and MAME-exact 165 of 165; the
        game over at frame 12,200 of the 18,000-frame play); no check, control point or test
        tool changed. New playable ADF: SHA-1 7401fc0f....

      **Item 2 is complete (steps 0-5, 2026-11-22).** Item 3 (scheduling) followed on the
      same day (below); item 4 (the fast-RAM version) step 1 too, and step 2 ([perf4.md](perf4.md)).

      Expected in all: planning down by about a third, 9.4 -> about 11.5 renders per second in
      1P and 5.1 -> about 6.6 in 2P (emulated, est.), about 7.3 -> 9 and 3.9 -> 5 on the real
      stock A1200. After each step: the three stage-1 timing runs before and after, then the
      acceptance script (lockstep with MAME, pen-exact, MAME-exact, negative controls, the
      playable test). A step whose measured gain is under half its estimate stops the series
      for a decision. No real-hardware run per step: one session after items 2-4, with a
      single removal of the TF1260 for the stock run;
   3. scheduling: triple buffering, the overlap mode, a fixed display cadence
      ([perf3.md](perf3.md)). **A premise check, step 0 and step 1 are done (2026-11-22); all of
      it is committed (21d1e1d), measured and accepted:**
      - premise check (plain scripts, `build/perf/i3w/premise`): the record's blitter figure
        RL_BLTCCK includes the idle rest of the chain's last frame. Per render about 27k CCK
        (0.53-0.54 frames) pass between the end of the chain and the start of the next
        render. Triple buffering would recover that time for 104 KB of chip RAM, which the
        full map does not have: +14.2 %, +12.5 % and +8.0 % renders gross in 1P, late in
        stage 1 and 2P, but +5.0 %, +2.2 % and -5.7 % net, because a render into an older
        buffer costs more (est.). Starting the next render's planning at the chain's end
        recovers the same time with two buffers;
      - step 0: the two speed candidates of item 2's review batch (lists L1, caches C2). No
        measurable gain (RL_FECCK within 0.4 %); the author decided to keep it. Accepted
        (`build/accept/i3s0`);
      - step 1, early planning (switch `R_EARLY`, default 1): the end of a render's chain
        raises a level-1 interrupt that wakes the main thread, and the next render's snapshot
        and planning start then, if a tick has ended since the pending render's snapshot. The
        pending render is committed at its vblank meanwhile, and the new chain starts only
        after that commit. A follow-up fix: `r_vertb` no longer starts a chain while a VERTB
        is pending (a fault that was latent at HEAD and showed as one frame with a lit border
        in `m2test --nest 0`), and m2test.py now fails a run with such a frame. Measured
        (emulated, the final tree, `build/perf/i3s1b`): 13.45, 12.02 and 7.67 renders per
        second in 1P, late in stage 1 and 2P, which is +16.9 %, +14.7 % and +9.4 % against
        step 0 and +43.5 %, +49.0 % and +49.8 % against item 2's baseline; 14.81, 13.07 and
        8.40 with overlap. RL_FECCK is 103k, 120k and 193k CCK. The timing builds have 700
        bytes less resident room than at step 0 and the trace builds 132 (m1_stage1's trace build has 8,860 bytes free; its trace build with suspended
        planning, the only one of the two that contains early planning, has 8,272 and is now
        the tightest build). The acceptance passes (exit 0, `build/accept/i3s1b`: 86
        jobs, 20 controls, 328 conditions; lockstep 205 of 205, pen-exact and MAME-exact 165
        of 165; the game over at frame 10,900, 100 frames before the end of the 11,000-frame
        play). New playable ADF: SHA-1 439412f1...;
      - **author's decision (2026-11-22):** triple buffering and the fixed display cadence
        are not built now and remain items that can be tried later; work done until then
        must not make them harder to implement. Background, as recommended before the
        decision: triple buffering not now, to be decided again (the author accepts loading
        between levels or level sections, which would free the chip RAM: about 100-230 KB
        per big level, about 300 KB per section, est. from
        [analysis/gfx-assets.md](analysis/gfx-assets.md) section 4); a fixed display cadence
        not now, to be judged on real hardware. The overlap mode is built and on in playable
        builds;
      - open: the review's lows and unverified points (r1, r2 and r3 done, their fixes accepted:
        perf3.md section 8) and the small fixes from item 3 (both lists are above);
   4. the fast-RAM version by load-time relocation ([perf4.md](perf4.md)). **Step 1 is committed
      (f2fa250) and accepted (2026-11-22, emulated):** `m2.py --profile fast` moves the resident HAL
      and renderer code and three CPU-only renderer regions (PFDATA, R_VARS, TINDEX) to fast RAM at
      boot, when the machine has some; without fast RAM the same build runs in place, and chip builds
      are byte-identical. Measured (timing builds, 1P, late in stage 1 and 2P): 16.953, 15.016 and
      9.884 renders per second against 13.450, 11.996 and 7.639 (+26.0 %, +25.2 % and +29.4 %);
      RL_FECCK 68k, 80k and 125k CCK against 103k, 120k and 193k. Both acceptances pass (exit 0,
      86 jobs, 20 controls, 328 conditions: `build/accept/i4s1fast` and `i4s1chip`). The spike's gain
      for the HAL alone (+19.1 / +22.2 / +32.7 %) is withdrawn: it drew other content. Measured:
      +14.9 % (1P) and +17.7 % (2P); the gap is closed (perf4.md section 2).
      **Step 2 is committed (a7be0db) and accepted (2026-11-23, emulated):** the game's work RAM with
      its stack and its sprite buffer are in the block too (132 image fields relocated at boot; perf4.md
      section 8). Measured the same way: 18.880, 16.512 and 11.186 renders per second, that is +11.4 %,
      +10.0 % and +13.2 % over step 1 (ph9) and +40.4 %, +37.6 % and +46.4 % over the chip build (fx);
      RL_FECCK 65k, 77k and 118k CCK. Both acceptances pass (86 jobs, 20 controls, 328 conditions:
      `build/accept/i4s2fast2` and `i4s2chip2`; all 70 chip ADFs byte-identical to `i4s1chip` and fx).
      Leftovers: perf4.md sections 7 and 8.5. The status block's new fields are in
      [hal.md](hal.md) section 10.5.
      **D: item 24 is done (2026-11-23, committed as 7d5d4b1; emulated, then run on the TF1260; perf4.md section 9):** the bootblock of a fast build
      allocates the block's room from exec (`AllocMem`) and the HAL puts the block inside it (block $20E000
      on a1200f, was $201000), or runs in place; both acceptances pass (`build/accept/i24fast`, `i24chip`);
      renders per second 0.2 to 0.4 % lower (not explained). The sweep's 62 missed fields: 53 never ran in
      the two recordings, 9 ran without a visible effect (perf4.md 8.5). **Item 1 of D is done (2026-11-23,
      emulated, committed as 7195eda; bench.md 0, 6.1, 7.1, 8):** the benchmark disk rebuilt from
      the current tree as two disks of build 282859, chip and fast (`bench.py build --profile fast`,
      with the bootblock's `AllocMem` of item 24). The fast profile's restart needed two changes in
      `bench.s` (`ST_FBASE` kept; the fast `R_VARS` cleared, without which runs 2-4 rendered nothing
      with fast RAM). Renders per second, 1P / 2P sequential: 13.14 / 7.46 (chip disk, a1200),
      18.60 / 11.04 (fast disk, a1200f). **The real-hardware session ran on 2026-11-23**
      (bench.md 9.3; `build/bench/hw/2026-11-23/`, `2026-11-23b/`): the chip disk on the stock A1200 and the fast
      disk on the TF1260; every TF1260 run correct. **Cache variants (commit 475f2e5, 2026-11-23; perf4.md
      section 10):** `FAST_CACHE` 0/1/2 (`m2.py` and `bench.py --fast-cache`; default 0 then, 2 since item 35; 0 is
      byte-identical to before) and a CPU/MMU register report on the benchmark disk. On the TF1260, 2 (the data cache over the
      fast block) gives +39 to +64 % renders per second over 0; 1 changes nothing; why is not proven (perf4.md
      10.3). The TF1260 is in the A1200. **Deferred item 36 is done (2026-11-23):** the docs of 475f2e5 and of
      the hardware results (bench.md 0, 1.2, 9.2, 9.3, 10; perf4.md 9.4 and section 10; hal.md 10.5; this
      file). **Item 35 is done (2026-11-23):** `FAST_CACHE` 2 is the fast default, with data-cache models in the
      acceptance (perf4.md 10.5). **Item 4 step 3, option (b), is done (2026-11-23, emulated, then run on the TF1260):**
      on a 68040 or 68060 the game's program image runs from a fast copy through the MMU (perf4.md section 11;
      accepted in `build/accept/i4s3fast`). **REAL HARDWARE (perf4.md 11.9, bench.md 9.5):** disk E
      (`build/bench/i3/E_fix.adf`, the working tree) gives +36 / +24 / +52 / +35 % renders per second over c2 in
      runs 1-4 and the logic 16k -> 2k CCK per tick (run 1); the premise (est. +21 % 1P, +29 % 2P) is exceeded;
      every run correct by the benchmark's checks. The first disk stopped starting renders in run 1: the 060's
      branch cache with the MMU (mechanism not found); the branch cache was off in `FAST_MMU` builds on the 060
      (hal.md 10.5; on again since 2026-11-26, item 39, disk F6 clean), which was not a cure: on disk K3 (REAL
      HARDWARE, 2026-11-24) run 4 stopped starting renders for about a minute with it off.
      **The blinking cells** (real hardware only, timing-dependent, not from the
      MMU, older than step 3: disk C has them) **are solved in the tree (2026-11-25)**: the cause, the fix and
      "Open after the blink fix" follow the history. The investigation up to disk K3 (perf4.md 11.9, "The
      blinking cells: the investigation up to disk K3 (history)"): REAL HARDWARE, disk H (`build/bench/i3/H_diag.adf`, build 935410, bench.md 9.6;
      `rec/hw/2026-11-23g/`): records differ in run 1 (7 of 498, buffer B) and run 3 (32 of 807, B and once A),
      0 in PUAE; in 2 of the 3 first faults only MAME's sprite list changed, so the sprite pass or a chain blit,
      not pf's dirty tracking. Ruled out by reading: a double commit (`w_rdone` > `w_rstart` is not one), `SV_OLD`
      under early planning, the 68060 errata for revision 4 (no integer or branch-cache item; S1a/S1b/S2 not
      triggered). Emulated: the forced-schedule mode (`bench.py build --force`, bench.md 9.7) cannot keep the
      TF1260's schedule on PUAE's a1200_060 (cycle-exact chipset setting; its 68060 is NOT cycle-exact, timing
      approximate: `tools/amiga/emu.py`), and without a cycle-exact chipset its differing records read as an
      emulation artefact: not a test of the schedule. REAL HARDWARE, the dump disks K2 (`rec/hw/2026-11-23h/`)
      and K3 (`rec/hw/2026-11-24a/`; `build/bench/i3/K3_dump.adf`; `bench.py build --dump`, `bench.py dump`,
      bench.md 9.7): every dumped buffer 0 differing pixels (K2 a press at tag 2175; K3 the automatic pair at tags
      2181 and 2183, no blink at TIME 94 in that run); the blitter never busy at the chain-end wake or at the
      planning start (0 of 1,600-6,800 checks per run at each point). The user saw blinks in K3 run 3 (about TIME
      98) and run 4 (about TIME 81, the TIME display), and sees them when something genuinely blinks on screen
      (pick-ups on the floor, dying enemies, re-appearing players). Left after K3: the sprite bookkeeping for objects that
      vanish and reappear between renders of the same buffer (schedule-dependent; the stall a possible second
      symptom), a blit race inside the chain, the copper/blitter-wait race (disk G argues against it).
      **The cause and the fix (2026-11-24 and 2026-11-25; perf4.md 11.9, "The blinking cells: the cause and the
      fix"; bench.md 9.8 to 9.10).** Disk K4 was built and run (REAL HARDWARE, the TF1260, 2026-11-24,
      `rec/hw/2026-11-24b/`, build 56406): its capture caught the blink. The cause: the display list cleared BLTEN
      at line 0 of every frame and the CPU set it again (`r_blten`); on the real machine a blit running or ending
      at that moment is displaced or dropped. MEASURED by the race disks on the TF1260 (REAL HARDWARE): RT
      (`rec/hw/2026-11-24c/`, build 442308) 55 events in the rows with the game's display list and 0 events in
      2,346,208 blocks with blitter DMA never off; RT2 (`rec/hw/2026-11-24d/`, build 603051) 37 events, 0 in the
      rows with blitter DMA never off. PUAE does not model the fault (a BLTEN switch during a blit is a clean pause
      there): no emulated run finds it. A first fix, the hold design (`build/perf/i4s3/c4/fix.diff`), passed every
      PUAE proof, but its disk F1 rendered nothing on the TF1260 (REAL HARDWARE, `rec/hw/2026-11-24e/`); the
      failure is not reproduced and not explained; the design is set aside and its patch is not to be applied.
      The minimal fix (`build/perf/i4s3/c6/min.diff`, 3 hunks): blitter DMA on in `r_init` and never switched off;
      `r_list`'s first move has data 0; `r_lev6`'s clear is removed. Disk F3 (`min.diff` alone; REAL HARDWARE, the
      TF1260, 2026-11-24, `rec/hw/2026-11-24f/`, build 68771): 25.64 / 25.56 / 17.25 / 17.19 renders per second
      (K4, without a fix: 25.22 / 25.42 / 16.79 / 17.11), sync lost never, no stall, the automatic dump pair 0
      differing pixels; **the user saw not one blinking artifact**. ONE session; more on 2026-11-25, below. The applied
      patch is `build/perf/i4s3/c7/min2.diff` = `min.diff` + one hunk: `r_export` writes `ES_FRAME` first, so a
      reader that cuts the update anywhere takes a whole slot (with `min.diff` alone `reg_m2test_tickend` failed
      on both profiles: 3 of 570 frames showed the previous slot exactly, a torn read of the export by the test's
      RAM dump, MEASURED; from the code no picture fault). `min2.diff` is applied to the working tree for BOTH
      profiles (the user's decision, 2026-11-25) and not committed. Acceptance, emulated (`build/accept/min8fast`,
      `min8chip`): m2accept fast and chip exit 0, 86 jobs each, 205 of 205 dumps equal, 165 of 165 frames
      renderer- and MAME-exact, the tick-end suite passes. **On hardware from the applied tree**
      (REAL HARDWARE, 2026-11-25, the author's machines; bench.md 9.10): disk F4 (`build/bench/i3/F4_min2.adf`,
      fast profile with the dump as F3, the export hunk in, build 39434) on the TF1260, after its PUAE run: 4 of
      4 runs, 25.52 / 25.65 / 17.14 / 17.16 renders per second, sync lost never, no stall, the dump pair 0
      differing pixels (`rec/hw/2026-11-25a`). F5 on the TF1260 and C4 on the stock A1200: 39 and 67 below. The
      author: "I haven't seen blinking glitches on any of these runs." The fix is confirmed on hardware; nothing
      is committed (the user commits).
      **The diagnostic code (`--diag`) is committed (51f6994); the forced mode, the dump (the K2-K4 debug code)
      and the blink fix are not:** `src/bench/bench.s`, `src/hal/r_main.s`, `tools/amiga/emu.py`, `tools/build/bench.py`,
      `tools/build/benchdiag.py`, new `tools/build/benchdump.py`; without the switches the disks are
      byte-identical to those of HEAD + `min2.diff` (65 below). Also open: the branch-cache mechanism; the
      `SYS mmu hal cacr` line (fixed 2026-11-26, item 40); the 2-3 s map-to-game pause (every disk,
      not examined); G's copper NOOP (no cure, not ported).
      **Open after the blink fix** (the numbers are those of [deferred.md](deferred.md), where an item's state
      lives, not this document's):
      **62, done (2026-11-25 23:30)**, the late-swap counter (now `RT_LATESEEN`) over-counted with blitter DMA always on: 20 / 12 / 36 / 32 per
      run on the TF1260 (F3; F4: 26 / 22 / 32 / 31; K4, without the fix: 1 / 0 / 0 / 1), 105 / 106 / 173 / 162
      on the stock A1200 (C4; how many of these are truly late is not determined), 15-49 in PUAE (0 there before the
      fix). Accounting only (from the code). The
      hunks 0-3 and 5 of c7's edits for an exact rule (`build/perf/i4s3/c7/all.diff`) were ported and are in
      the tree since 2026-11-25, and the over-count is gone in PUAE and on the stock A1200 (the paragraph on C5
      below). Residual by design: in builds without the header WAIT (game, bench) a truly late swap first read
      in the frame of its COP1LC move is not counted, so that rule under-counts. The user's decision (2026-11-25,
      21:20): count that residual too, so that the counter means every late swap. A design exists (agent h1;
      INFERRED from the code: no rule in CPU code alone is exact, so the chain end's copper code gets a late
      path that leaves a mark, and `r_main` counts by it); nothing of it is built or measured, and it changes
      the chain end, so it needs a hardware run. DEFERRED by the user (2026-11-25, 22:00); then decided
      (2026-11-25, 23:10), replacing the decision of 21:20: the fallback, no code change, the counter renamed
      `RT_LATESEEN` (what it counts and the INFERRED bound of what it misses: [hal.md](hal.md), point "Late
      swap"); h1's design is not built.
      **63**, the export's tear is closed in the HAL (`r_export`'s write order); the alternative, closing it in
      the reader (m2check), was not built. With the hunk the dump still lands inside the export in 5 frames of
      the tick-end suite, all 5 exact.
      **64**, blittest's G_C4 and E4 test the OLD frame schedule (BLTEN cleared at line 0) through the test's own
      display list; they do not include `r_main.s` and still pass. They no longer mirror the product. DECIDED
      2026-11-25 (closed, deferred.md section A): both are kept as tests of the old schedule, and no test of the
      new one is added, because it is "blitter DMA never off" and PUAE cannot show the fault; the guards are the
      static check `tools/verify/blten.py` (57) and the race disk on real hardware.
      **65, done (2026-11-25)**, the debug code's off proof with the fix in: HEAD + `min2.diff` and the working
      tree build the same disks without `--dump`, byte for byte (fast 64cbe473..., chip caa0e44d..., fast `--diag`
      2df58971..., with a fixed `--build-id`; `build/perf/i4s3/d1/off65c.sh`). The debug code, off, changes
      nothing.
      **66**, the race test's future: saved files for now, not wired into the build (the user's decision,
      2026-11-25): `tools/hwtest/race/`, with a README; in the tree as a diagnostic with an off = byte-identical
      proof it does not exist. It is the only regression test for the fault and runs on real hardware only.
      **67, run (2026-11-25)**, the chip profile with min2 on the stock A1200: disk C4
      (`build/bench/i3/C4_chip.adf`, the applied tree, chip profile, build 39434), after its PUAE run, REAL
      HARDWARE (`rec/hw/2026-11-25c`): 4 of 4 runs, 11.76 / 11.76 / 6.51 / 6.39 renders per second, sync lost
      never, no blink seen; Amiga-only overruns 0 / 0 / 96 / 122, deadline hits 0 / 0 / 0 / 523. In PUAE the tick is slower in sequential runs (15,267 -> 22,247 CCK) and 2P
      has more Amiga-only overruns (0 -> 39 and 5 -> 62) and deadline hits (99 -> 429)
      (`build/perf/i4s3/c6/log/sum6.txt`); renders/s rise in every measurement.
      **69**, two-player mode on the stock A1200 is too slow: C4's duo1_stage1 runs at 6.51 (sequential) and 6.39
      (overlap) renders per second against 11.76 in m1_stage1. The author (2026-11-25): "2P mode on a stock A1200
      is still too slow, but that might be matter for later work." Where the chip profile's time goes is
      measured since (disks C5 and C6, the paragraph below): the real machine's excess over PUAE is in the front
      end, and its cause is PUAE's 68020 model, not something the port could switch off. Next (the user,
      2026-11-25, 21:35): a FIND only, in a fresh session: a cost model per hot loop of the front end, priced
      with the clocks measured on the A1200 (bench.md 9.12). A rewrite is proposed only if the model predicts at
      least 8 % more renders per second in 2P on the stock A1200, and the user decides then. Not started
      (deferred.md, item 69).
      **C5, the stock bundle on the stock A1200** (2026-11-25, evening; REAL HARDWARE, `rec/hw/2026-11-25d`;
      [bench.md](bench.md) 9.11; the state of 62 and 69 is in their entries above). The exact late-swap rule of 62 is in
      the tree and on disk C5 (`build/bench/i3/C5_chip.adf`, build 589798): late swaps 0 in all four runs on
      the real machine (C4: 105 / 106 / 173 / 162), as in PUAE. The control, run since in PUAE
      (deferred.md item 62), shows that the rule under-counts by design: of 83 + 83 swaps planted one frame late
      it counted 32 + 48 and no unplanted one, so the 0 says that the over-count is gone, not that no swap is
      late. For 69, the disk's two diagnostic records were MEASURED on the real machine against
      the same disk in PUAE: the stock A1200's front end takes 1.40-1.42 times PUAE's CCK, and the cause is
      PUAE's 68020 model. Register code from the instruction cache takes 1.504 times PUAE's count, chip-RAM
      data moves 1.69 times, code fetched from chip RAM 1.01-1.06 times; displayed / blank is as PUAE's, so
      it is not display DMA. No fix in the port's code follows from these two records, and 2P stays at 6.4-6.5
      renders per second. The detail: deferred.md, item 69.
      Record 3 (23 instruction kinds timed one by one, bench.md 9.12) is in the tree and on disk C6
      (`build/bench/i3/C6_chip.adf`), run on the stock A1200 on 2026-11-25: the real 68EC020 takes 4 clocks
      for a shift by a constant, a swap or a branch not taken and 6 for a rotate, a shift by a register or a
      branch taken, where PUAE counts 2.125 for each; a chip-RAM read takes 3 CCK against PUAE's 2. Adds,
      moves, exclusive-ors and chip-RAM writes are as modelled. PUAE cannot measure a change that trades
      slow kinds for fast ones; no such pass is made yet (what is decided for it: entry 69 above).
      **70, done (2026-11-25)**, C4 against the stock A1200's chip run of 2026-11-23 (build 282859, bench.md 9.3;
      the table in bench.md 9.10): the applied tree is faster on the real chip machine, +13.0 / +3.2 / +13.2 /
      +2.1 % renders per second in runs 1-4 (10.41 / 11.39 / 5.75 / 6.26 -> 11.76 / 11.76 / 6.51 / 6.39), but the
      two builds differ by more than min2 (the register report of build 965734, item 4 step 3, the benchmark's
      debug code), so this is not a measurement of min2 alone.
      **77, fixed (2026-11-25)**, the status word `ST_FLAGS` read $FFFFFFFA on the playable disks: the assembler gives
      -1 for a true comparison, so the term for `FORCE_VBL > 0` set bits 3 to 31. One reader, `tools/build/m1run.py
      speed`, takes bit 5 (interrupt points) to choose how ticks are paired with MAME's; builds without `--irqpts`
      showed it set. Fixed in `src/hal/hal.s`: the word is $0000000A on the playable disks, and the benchmark disks are
      unchanged byte for byte (agent h1's claim, deferred.md 77; no comparison output kept). Accepted in both profiles with the same verdicts, control counts and renders per second
      as before (`build/accept/i77fast`, `i77chip`; deferred.md, item 77).
      **68**, not determined: why the hold design fails on the real TF1260 (`build/perf/i4s3/c5_note.md`'s
      untested leads); whether a torn export read can occur at m2accept's other dump points with other timing
      changes (the hunk makes any cut safe).
      **39**, the 68060 branch cache was off in `FAST_MMU` builds: a workaround for the run-1 render stall of
      disks A and B; the mechanism is not found, and K3 run 4 stalled about a minute with the branch cache off.
      A displaced blit landing on chain memory would explain both stalls (not established). Disk F5
      (`build/bench/i3/F5_ebc.adf`: F4's build with the branch cache left on, build 954813) ran on the TF1260
      after its PUAE run (REAL HARDWARE, 2026-11-25, `rec/hw/2026-11-25b`): 4 of 4 runs, no stall, sync lost
      never, the running CACR $A0808000, 25.77 / 25.81 / 17.48 / 17.45 renders per second (F4: 25.52 / 25.65 /
      17.14 / 17.16), the dump pair 0 differing pixels. **Done 2026-11-26:** the workaround is removed from the
      working tree; disk F6 (build 27258, without it; `rec/hw/2026-11-25f`) ran clean on the TF1260 (REAL
      HARDWARE): 4 of 4 runs, checksum ok, no stall, CACR $A0808000, 25.82 / 25.86 / 17.47 / 17.46 renders per
      second.
      **57**, PUAE does not model the fault: no emulated test can catch its return. The race disk on real
      hardware is the only regression test. The cheap guard, a static check that no code switches blitter DMA
      off while a chain can run, is written: `tools/verify/blten.py`, 0 violations (20 DMACON writes in
      enforced code, 6 of them gate the blitter or are unresolved, 6 allowed). It is run by hand or from a
      session's acceptance script and is not a job of m2accept.py (deferred.md, item 74). Its limit: it does
      not see a BLTEN clear made through a copper-list word that code stores (item 74). With min2, `grep -n
      DMAF_BLTEN src/hal/r_main.s` shows SETCLR writes only; the other writers c4
      listed were checked with blten.py (deferred.md 57): bench.s `bn_quiesce` (line 1113) and bg.s:120 set
      BLTEN ($8240); blit.s has no DMACON write.
      **61** (written up on 2026-11-25 in perf4.md 11.9, "Not explained", and closed as a docs item: deferred.md
      section A; the questions stay unanswered), the K4 capture's unexplained details (the surplus in the "9" cell, the
      full row 40) and the exact
      hardware behaviour (offsets 340-394, missing pairs, stray zeros at offset 0): not needed for the fix; a
      short write-up for the docs only.
   Every step brief: code that changes the store directory must set `SM_ALL` ([perf2.md](perf2.md) 7.4).
   Colours may be traded for speed on the stock A1200 (for example 6 bitplanes there), while the
   fast-RAM version keeps 8 bitplanes and exact colours: the plane count is set per version.
3. **M3 (done and closed, 2026-12-01):** palette and colours. Design and steps: [m3-design.md](m3-design.md)
   (section 8: S1-S4; S5 held, 9.2).
   - **S1 done (2026-11-29, acceptance m3s1a4 PASS; commit b8a46c1):** the
     allocator, the per-slot `pal2bank` and its invalidation (m3-design.md section 8, S1 outcome). Option 3, the
     user's choice: the allocator runs on fast builds only (m2api.i: `M3_ALLOC` = 1 with `FASTPROF`; chip keeps
     HEAD's colours); export version 3 (`EX_P2BPREV`); `m2accept` and `m2plant` pass `--mame-banks export`.
     MEASURED (build/perf/i4s3/m3s1a4/summary.txt, build/perf/i4s3/m3s1p_note.md): m2accept fast 221/221, chip
     205/205 (165/165 MAME exact); (bank, pen) 0 errors outside overflow frames on both profiles; m2phases
     renders/s vs HEAD (m1 / m2_long / duo1) chip +0.1 / -0.2 / +0.2 %, fast -3.5 / -3.7 / -5.4 % (the 1 % line
     missed; accepted by the user as [deferred.md](deferred.md) item 79); plants F3 and F1 (weakly, 1 of 5
     placements) caught, F4 not exercised (item 86). Deferred: items 79-82 and 84-86 (deferred.md section B).
     Next: S2 (the RGB checker; the palette-list placement moved there, item 82).
   - **S2 done (2026-11-29, acceptance: m3s2a PASS (build/perf/i4s3/m3s2a/summary2.txt: fast with a1200f1 221/221 dumps, 177/177 MAME exact; chip 205/205, 165/165; the planted controls fail as they must; the first run's 18 FAILs per profile were TS2 setup gaps, m3s2d_note.md); not committed: the commit checkpoint is the user's):**
     the `m2check` RGB mode and `m2accept --rgb`, tools only (m3-design.md section 8, S2 outcome;
     build/perf/i4s3/m3s2/s2.diff: m2check, m2run, m2accept, m2plant, bench.py). The reference is MAME's
     (palette, pen) through state V+1's palette RAM (`pal_next`), both sides RGB565; classes error (must be 0)
     and overflow (no bank in the checked table); `m2check.py check --mode rgb`, `m2run m2check --mode rgb`,
     `m2accept --rgb` (default off; for `M3_DEBUGPAL` = 0 builds). MEASURED (build/perf/i4s3/m3s2p_note.md
     Verdict, build/perf/i4s3/m3s2x_note.md A): 30 MAME frames (a, b, c 10 each) vs MAME's screenshots at
     RGB565, 26 at 0 px, 4 off by M2's R(V) geometry (pre-existing, item 87); the colour path on MAME's exact
     geometry 30/30 at 0 px; synthetic wrong bank / stale reload / left out in the right class; CLI 8/8. The
     placement (item 82) DECIDED by the user (build/perf/i4s3/m3s2l_note.md, Decisions): COPPER +4 KB by
     moving RSTATE (chip-required 728 -> 732 KB), separate per-slot palette lists; offsets and the move are
     S3's. bench.py:62 `BENCH_RELOC_WORDS` 512 -> 576 (`bench.py build --profile fast` failed since S1; chip
     ADF byte-identical). Deferred: items 87-89 (deferred.md section B). Next: S3 (colour timing: item 88).
   - **S3 done (2026-12-01, acceptance m3s3a3 PASS, its `--rgb` half re-judged from the saved outputs (below);
     commit c8a6cae):** real colours behind
     `M3_DEBUGPAL` = 0 (m2api.i). The default stays 1 = the debug palette; those builds are byte-identical to
     the baseline B1 (m3s3i1's disks: HEAD + the placement). At = 0 the port reads `ARC_PALETTE` at the snapshot
     (item 88 = A, the user's rule), converts the changed banks (`r_pal`, r_main.s) and loads them through
     per-buffer copper palette lists `COP_PAL_A` / `COP_PAL_B`, carved from the end of OCACHE (decision 8, the
     user; S2's RSTATE move is VOID, chip-required stays 728 KB); the allocator runs on chip too at = 0
     (decision 10, the user). Design and outcome: m3-design.md section 8, S3 outcome; decisions:
     build/perf/i4s3/m3s3_decisions.md. Acceptance (build/accept/m3s3{fast,chip}3{,r}/summary.txt): pen at = 1
     fast PASS 87 jobs, 20 controls, 341 conditions, chip PASS 86 / 20 / 328; `m2accept --rgb` at = 0 as run
     FAIL 3 (the judge of the control vref_minus1), re-judged with the patched judge (`m2accept
     --summary-only`): fast PASS 87 / 341, chip PASS 86 / 328. The first run (m3s3a2) failed at = 0 and led to
     three tool changes: `--rgb-pal tag` (the reference's palette is the state of the slot's tag), `check_frame`
     mode `rgbself` for the playable disk (m2-reference.md), and the judge. Proofs, MEASURED (PUAE, duo1_stage1,
     = 0; build/perf/i4s3/m3s3p_note.md, m3s3p2_note.md): 743 dumps per profile, chip 738 / 738 exact, fast 738
     of 739 (the one a checker artifact, item 93), 0 px wrong on both; the full 8-group list ends on beam line
     10 on chip and fast (the limit is 12); forced late swaps (`BQ_LATE`=1) stay exact; the plants are caught,
     some on few dumps only (items 100, 103). Cost, m2phases renders/s vs HEAD (m1 / m2_long / duo1), MEASURED:
     at = 0 chip -6.0 / -7.1 / -8.8 %, fast -2.1 / -2.4 / -1.6 %; at = 1 the placement alone, fast -0.3 / -0.6 /
     -0.6 %, chip -0.3 / -0.7 / -1.9 % (accepted by the user, item 90). Open ([deferred.md](deferred.md) section
     B): the full2 fade sample NOT run (item 80: the build is blocked; decision 13 is the lead's, the user may
     overrule); the allocator's cost on chip at = 0 (item 79); items 90-103: costs, the checks' limits, direct
     mode's swap not checked for the lists (99), three findings on test switches (101-103). Closed: items 88 and
     89; item 82's placement is voided. No hardware run in S3. Next: S4 (the measurements, m3-design.md section
     8).
   - **S4 done (2026-12-01: the measurements in PUAE; on the real machine the TF1260 session and the stock A1200
     session):** no change to the game. S4's patch is the bench's only (src/bench/bench.s,
     tools/build/bench.py: `bench.py build --define`, `BN_NOIK`, `BN_DATA2`; bench.md 6.1), on top of S3's
     commit c8a6cae; S4 is commit 96bc7d7. Outcome: m3-design.md section 8, S4 outcome and "Hardware
     runs"; build/perf/i4s3/m3s4m_note.md, m3s4b_note.md. MEASURED (PUAE, `M3_DEBUGPAL` = 0): the full palette
     list ends on beam line 10 against the first displayed line 52 (41 lines, 9,488 CCK, MODELLED): acceptance
     line 1 PASS; the typical shown list has no jump in 81.6 % (chip) / 87.6 % (fast) of the frames, a full list
     was never shown; the shown-buffer margin was never 2 frames or more, `RT_LATESEEN` chip 2 in 4,729 renders,
     fast 0 in 5,895; a render with `SV_FULL` costs +81k to +106k front-end CCK on chip, +35k to +64k on fast; the
     bench at = 1 -> = 0, runs 1-4: fast (a1200_060) -0.8 / -0.8 / -0.6 / -0.8 %, chip -6.2 / -6.2 / -9.7 /
     -9.3 %. TF1260, REAL HARDWARE (rec/hw/2026-12-01a, b; bench.md 9.13): bench disks BF1 (= 1) 25.05 / 25.03 /
     16.46 / 16.44 renders/s, BF0 (= 0) 24.91 / 24.84 / 16.28 / 16.34 (-0.6 / -0.8 / -1.1 / -0.6 %), late swaps 0
     in all 8 runs; BF1 against the M2 record F6 -3.0 / -3.2 / -5.8 / -5.9 % (S1's allocator cost on fast, item
     79: the lead's attribution, not measured apart); the playable PF0 and PF1, played by the author: "no
     colour-related issues". Stock A1200 (board out), DONE, REAL HARDWARE (rec/hw/2026-12-01c, d; bench.md 9.13):
     BC1 (= 1) 11.66 / 11.57 / 6.31 / 6.32 renders/s, BC0 (= 0) 10.69 / 10.65 / 5.89 / 5.88 (-8.3 / -7.9 / -6.7 /
     -7.1 %; PUAE -6.2 / -6.2 / -9.7 / -9.3 %), late swaps 0 in all 8 runs; BC1 against the M2 record C6 -0.4 /
     -0.7 / -2.5 / -1.4 % (S3's placement, item 90: the lead's attribution, not measured apart); the playable
     PC0 and PC1, played by the author: "no issues to report". Open ([deferred.md](deferred.md) section
     B): costs that were in no estimate (item 108); items 105-107, 109, 110. Acceptance line 2's two splits were
     MEASURED after the closing (m3s4c, 2026-12-01; items 91, 104; m3-design.md section 8, S4 outcome): a tile
     move costs +351k to +405k front-end CCK on chip and +139k to +184k on fast; fast's excess in the compare and
     convert step is the compare loop (+449 CCK) and the holder loop (+307).
   - **M3 closed by the author (2026-12-01):** S5 is held, not built in M3 (m3-design.md 9.2; deferred.md item
     111); the real colours stay behind `M3_DEBUGPAL` = 0 with the default at 1 (the debug palette), as S3 left
     it. Next: M4.
4. **M4:** input, menus and options (see "Target directions"); also extend
   `tools/amiga/m2play.py` to the title screen and the unpack phase (M2 review, m2.md section 8).
   - **Phase A (analysis and design) done, 2026-12-02; nothing is implemented.** The design, a proposal for
     the author's review: [m4-design.md](m4-design.md) (the game's inputs, credits and flow; the Amiga side;
     the proposed decisions D1-D12; the steps S1-S9). The author decided its nine questions on 2026-12-02 (its
     section 19, which holds where it differs from the rest: a menu and a join screen with a countdown, 1-6
     credits, the button schemes, player 2's keys, the CD32 pad in M4, no saving, the options screen in the
     arcade test screen's layout). Phase B, the implementation, is next. The document was checked narrowly
     only (deferred.md item 112).
   - **Phase B: S1 closed, 2026-12-02** (claims.py ok; C7 refuted: a fourth move, Buttons 2 + 3: S3; m4-design 15).
   - **Phase B: S2 closed, 2026-12-02** (build/perf/m4b/s2acc.sh: "S2 acceptance: ok"; deferred items 8 and 106 met).
   - **Phase B: S3 closed, 2026-12-02** (build/perf/m4b/s3acc.sh: "S3 acceptance: ok"; two joysticks, 3 schemes, default 1).
   - **Phase B: the CD32 step closed, 2026-12-02** (build/perf/m4b/c32acc.sh: "CD32 acceptance: ok"; pad on either port, 19 Q7).
   - **Phase B: S4 closed, 2026-12-02** (build/perf/m4b/s4acc.sh: "S4 acceptance: ok"; 16 keys, P pause, Esc quit).
   - **Phase B: S5 closed, 2026-12-02** (build/perf/m4b/s5acc.sh: "S5 acceptance: ok"; credits, the menu, the join screen, the continue taps; tools/amiga/flow.py).
   - **Phase B: S6 closed, 2026-12-02** (build/perf/m4b/s6acc.sh: "S6 acceptance: ok"; the options screen, option 1's look; tools/amiga/opts.py).
   - **Phase B: S7 closed, 2026-12-02** (build/perf/m4b/s7acc.sh: "S7 acceptance: ok"; the redefine screen, both sets; tools/amiga/redef.py).
   - **Phase B: S8 run on the stock A1200 2026-12-02, fixes 2026-12-03** (rec/hw/2026-12-02a/s8.txt: 23 ok, 5 no; fixes: demo pacing, Esc only while paused, mapping A, coin / countdown texts, how-to captions, key sets A, start-screen markers, a P2 diagnostic disk; S8b disks in build/perf/m4b/s8b/; m2accept m4s8c: fast PASS, chip FAIL play_long only = deferred.md 123; m2phases +0.0 %; open: deferred.md 113-123; m4-design 15).
   - **Phase B: S9 fixes 2026-12-03/04** (S8b's findings: the 2P bonus freeze (hal.s late-body rule in timer spins), the blink (a store gap: set m2p in region S4), port 1 JOYSTICK, markers after START GAME, the countdown ends once both joined, the how-to run hint, key sets P1 keypad / P2 W X A D, clashing keys refused (relaxed after S9: deferred.md 129; Esc at START fixed); N2 = deferred.md 124; S9 disks (rebuilt with 129) + run sheet in build/perf/m4b/s9/ wait for the A1200; s7acc: redef, opts, inmap, CD32 ok; keymap / pause / quit timing fixed by s9m (s7acc ok; see build/perf/m4b/s9m_note.md); open: deferred.md 113, 125-128; m4-design 15).
   - **Phase B: S10 fixes 2026-12-04** (the S9 A1200 run, rec/hw/2026-12-04a/s9.txt: 23 ok, 2 no = G1 / G2; and the author's three requests): the bonus-round quit at once (a HAL helper at $0004CA; deferred.md 130), the start screen held 50 frames with only the joined markers, steady (its PUAE harness shift fixed in m2play.py, hal.s unchanged: deferred.md 136), the cursor on START GAME after OPTIONS, player 1's default keys the cursor keys (rows shared with player 2 accepted); free chip 18300 / fast 16424; S10 disks in build/perf/m4b/s10/: M4_chip.adf e036dcee15ed47253a7a12cbdbdcfd0349b4e840 (part 1, stock A1200), M4_fast.adf 5789a6be1d1b3e5ffbda5b3053af704d0f0c66c4 (part 2, TF1260 IN), PUAE boot check as S9's; run sheet s10/runsheet.md (20 lines, s10/count.py); m2accept m4s10b: fast and --rgb PASS (86 jobs, 20 controls, 328 conditions), chip and --rgb FAIL only play_long = deferred 123 (RT_DECMISS 690, as m4s9n; game start +50 frames = the hold), m2phases +0.0 %; the A1200 run (rec/hw/2026-12-04a/s10.txt, s10/count.py): 18 ok, 2 no (M1 the pad at the 2P bonus round's end: deferred.md 132; O1 a request: button 2 = back, done in S11); deferred.md 130 closed on hardware (G1-G4 ok), 135 PUAE-only (R3 ok on the A1200); open: deferred.md 131-134, 136 (the 060 runs the fast build: 131).
   - **Phase B: S11 2026-12-04** (the S10 A1200 run's M1 and O1, and its S4 remark): M1 searched (s11f-s11f5): the pad = the 1P round's strength-meter pad (sprite entries $0-$7), not reproduced in PUAE nor MAME, verdict (c) (deferred.md 132); button 2 = back in OPTIONS and the redefine screen (any player's stick, pad or button-2 key; a fresh press only; a key prompt captures the button-2 key; the test line shows its name), still selecting on the top menu (deferred.md 137); the in-game join needs a fresh press (an unjoined player's in-game latch expires after 50 vblanks; presses in the start screen's hold are dropped); free chip 18220 / fast 16344; S11 disks in build/perf/m4b/s11/: M4_fast.adf 660531a2218956ca2858f281baf4ad58ea47d4f6 (part 1, TF1260 IN), M4_chip.adf b55e3b827578264e920b38eea8b139da374e8fb8 (not run this round: the author runs S11 with the TF1260 only, a fix proved there assumed on the stock A1200), PUAE boot check as S10's; run sheet s11/runsheet.md (15 lines, s11/count.py); s11acc: "S11 acceptance: ok" (after tools/amiga/cd32.py's P2 join moved to the join screen: an in-intro press now expires); m2accept m4s11: fast and fast --rgb PASS (86 jobs, 20 controls, 328 conditions), chip and chip --rgb FAIL only play_long = deferred 123, m2phases +0.0 %; the A1200 run (TF1260 only, rec/hw/2026-12-05a/s11.txt): 10 ok / 2 no: M1 / M2 = one frame of the 1P round's tester (the green column, the red POWER signs) at the results -> map switch (the author's video M2_bonus_end.mp4, 5.555 s), not the pad (deferred.md 132); R1, B1-B6, J1-J3 ok; open: deferred.md 131-134, 136-138.
   - **Phase B: S12 2026-12-05** (the S11 A1200 run's M1 / M2): first try, the SNS_VERTB gate (fallback snapshots only while main sits in a wait loop; s12x-s12x4), run on the A1200 (TF1260 only, rec/hw/2026-12-05b/s12.txt): M1 / M2 no (the tester for FOUR video frames, S11 one; the countdown smooth), R1 ok; reverted (s12x4/gate.diff). The real path (s12f3): the TICK-END snapshot (r_tickend / r_estart, scroll from the game's globals) of the scene cut: the tick that zeroes the FG Y global ($198(a5), $0004F2) and sets $170 := 3 ($000508) one tick before the VRAM / sprite clear = the results' VRAM and sprites with the map's scroll (the arcade latches the scroll a frame later; chip renders are too slow to take it). The rule (s12x5): r_scut (src/hal/r_main.s, playable build only): a tick-end / early-start snapshot is not committed while a scroll global differs from MAP_ARC_SCROLL by more than 64 px (normal play max 18; 1P / 2P 7600 frames: 0 skips; one skip per bonus switch), committed anyway after 4 cut ticks in a row; the diagnostic record R_SCUTREC = 0 (off). PUAE A/B fast (s12x/r.py GRAB=4700-4830): HEAD shows the tester at k2880 (f4756-4757) and k2900 (f4775-4776), the final build at none of k2880 / k2900 / k2920 (results -> map); chip a1 / k2880 no tester, the map unchanged. Free chip 18,072 / fast 16,196 (-148 / -148 vs S11); scen_sha ok (26); S12b disks in build/perf/m4b/s12b/ (s12/'s superseded): M4_fast.adf ba29daf63f2136ada6d3ee840f72ff6ccb350068 (TF1260 IN), M4_chip.adf 3ac01fac4c1d59bb5ea62bb4b0db1a784c30f090 (not run this round), PUAE boot check as S12's; run sheet s12b/runsheet.md (M1 / M2 as S12, M3 = a 1P bonus round played to its end, all three filmed; R1; s12b/count.py); s11acc: "S11 acceptance: ok" (S5-S7 chain ok, flow idle-menu 1516 frames as HEAD); m2accept m4s12b: fast / --rgb PASS (86 jobs, 20 controls, 328 conditions), chip / --rgb FAIL only play_long = deferred 123 (RT_DECMISS 690, 15 / 10 frames; controls' margins as S11); m2phases +0.0 %; the hardware run pending; open: deferred.md 131-134, 136-139, 142-143 (132: S12b M1-M3). **S12b on the A1200 (TF1260, rec/hw/2026-12-05c): M1, M2, R1 ok (no tester frame, the countdown smooth), M3 ok (not filmed): fixed on hardware.**
   - **Phase B: S13 2026-12-05 (closing)**: the triage (s13t, 27 items: CLOSE 6, ACCEPT 8, CARRY M6 4, CARRY M7 4, CHECK 2 = deferred.md 116 / 136, DECIDE 3); the author's decisions: the start-screen markers kept as built (the P1 / P2 labels, the 0.32 s blink; deferred.md 120 / 121), the 2P bonus hit bars kept as the arcade's (144), free bytes chip 18,072 / fast 16,196 accepted (the step's floor 19,000 / 17,000), the M4 report docs/m4.md; build/perf/m4b/s13acc/run.sh: the menu suite (flow, keymap, opts, redef, inmap) ok on a1200, a1200f1 and a1200f; on a1200_060 ok (redef a1200_060 after a harness fix: redef a1200_060 first failed 2 of 175 checkpoints, a harness artifact (s13f: PUAE sends one Caps Lock press as down + up in one frame and the 060's menu pass missed the first; the judge fixed in tools/amiga/redef.py), then ok on all four models (s13acc/redef_all2)); scen_sha ok (26 ADFs), m2map ok (25 regions); m2accept m4s13: fast and fast --rgb PASS (86 jobs, 20 controls, 328 conditions), chip and chip --rgb FAIL only play_long = deferred.md 123 (RT_DECMISS 690, 15 / 10 frames), the controls' margins as m4s12b; m2phases +0.0 %.
   - **The M4 report:** [m4.md](m4.md) (what was built and proved: the acceptance, the A1200 runs, the deviations, the open items, the cost).
   - **M4 CLOSED (2026-12-05); its stock-A1200 checks wait for deferred.md 145.**
5. **M5:** sound.
   - **Phase A 2026-12-05 (analysis and design; no code):** [m5-design.md](m5-design.md), a proposal, nothing
     implemented. The facts: no sound code in the port; the stock A1200 renders 5.89 r/s in 2P before any sound;
     no song fits four channels; mixing 8 voices costs an estimated 14-32 % of the stock CPU; the chip build has
     no sample room until M6. The proposal: songs compiled at build time from the user's ROMs into ranked lines,
     one player, a level per target (L2 = two lines and a shared third, no mixer, on every A1200); effects on two
     channels; the tick on CIA-B timer B; a gate first (the author hears a PC render before any player is
     written). The author's questions: its section 15 (Q1-Q12). Phase B: steps B1-B8 and one hardware round
     (deferred.md 146, with 145), estimated at 100-230M tokens (section 14).
   - **The author's answers 2026-12-05** (m5-design.md 15, the block after Q12): the channel split by ear at
     the gate; the stage-1 disk (stage 1, its bonus round in 1P and 2P, the short attract) becomes the stock
     build until M6; ymfm for the user's build; the board removal at the very end, with 145. Phase B: go given,
     cap about 250M tokens. Next: phase B session 1 = B1 (the gate) and B2
     (build/perf/m5a/next_prompt_m5b.md).
   - **Phase B session 1 2026-12-05/06 (tools/ only):** B1's gate PASSED by the author's ear on the packing
     route (m5-design.md 18): the full arrangement packed per note, the lead (AUD0) and the bass (AUD1) pinned,
     effects on AUD2 / AUD3 never dropped, percussion a3; it replaces 7.3's ranked lines, which dropped whole
     instruments. B2's claims decided; T1 (emu.py --wav); the ROM guard learns sound. The fast build's set s1:
     318,622 b of 342,016; the stock build plays effects alone until M6. About 133M tokens (22-46M estimated).
   - **Phase B session 2 2026-12-06:** B1 recorded (m5-design.md 18); $01, $07, $15 cannot be sent by the game (2.4);
     the stream and set formats v2 (s1_fast 320,796 b of 342,016); B3: the CIA-B timer-B tick (99.88 Hz), the capture
     A3', the command log and the effects on AUD2 / AUD3 in the fast build, the playable build only (scenario, timing
     and bench ADFs byte-identical), proved in PUAE (build/perf/m5b/p3a_note.md, p3e_note.md). Open: inmap a1200's
     hold judge (the tick moves the chip build's logic ticks: re-anchor), a click at phrase ends, a DC level after a
     stop, the effect cut rule (least time left or the older one). About 71M tokens (16-32M estimated).
   - **Phase B session 3 2026-12-06:** session 2's fixes (the effect cut = least time left, in pack / refplay /
     18.1; phrase ends faded; a stop writes VOL 0 at once and turns DMA off a tick later; inmap a1200's hold judge
     reads the player's state: M4's menu suite 22 / 22 on four models); the stage-1 build (`m2.py --content s1`, the
     stock default until M6: stage 1, its bonus round in 1P and 2P, the title, a short attract; the bonus end
     returns to the attract by the diamond wipe); the fast build's set fitted music-first (instruments untouched,
     effects at 5,500 / 4,250 Hz); B4, the player (src/hal/sndplay.s), proved in PUAE against pack.py with
     tools/sound/cmpplay.py ("cmpplay: ok" on $17 plain and under an effect storm, $04, $14, $0D, $16); phrase 15
     ($2E) plays (design 8 corrected); setbuild's instrument map past octave 7 fixed. All in m5-design.md 18.5.
     Open: the author's A / B choice of the fast set's rates (build/m5/wav/s3_rates2); the player's cost in PUAE
     (mean 1.8-3.2 % of the CPU, worst 22-29 % of a tick: 2-5 x the design's estimate). About 139M tokens (35-57M
     estimated); phase B about 344M of its ~250M cap.
   - **Phase B session 3, after the author's answers 2026-12-06:** the fast set refitted to B (the design order:
     instruments 8,363p, effects 20 at 7,000 Hz and 1 at 5,500; the author's choice); the player optimised (s3d6's
     diagnosis, s3o7a-d): mean 227 -> 110 E per tick on $0D (3.2 -> 1.55 % of the CPU), worst 2,035 -> 1,217 (1.7 ms,
     bursts of new notes), the behaviour unchanged ("cmpplay: ok" after every step); its state past the HAL's end
     (m2.py guards the room); the songs' restarts proved past the first pass (cmpplay --window: $0D, $17 loop; $04,
     $14, $16 stop as the arcade's one-shots); the chip build's 21 effects sound. The silence at the start of the run
     WAVs = the loading time (72.7 s at floppy speed). The render-rate cost, at most about 1.5 % (EST.), past the 1 %
     line: accepted by the author until B7 measures it (2026-12-06; deferred.md item 147). All in m5-design.md 18.6. About 72M tokens (20-30M estimated).
   - **Phase B session 4 2026-12-06:** B5 done: the capture A3 in full (a long call patched at run time over 84
     send sites, $001CDC's `$00` left unpatched; a counting hook), proved against MAME's full attract: 213 / 213
     commands, equal to the Z80's received sequence, 0 diffs, on a1200 and a1200f1. B6 done: a SOUND page under
     OPTIONS (MUSIC and EFFECTS OFF/1-4, DEMO SOUND, FILTER, SOUND TEST), pause / quit / restart, the sound test
     ($00-$5F), the menu sounds (table `opt_mt`); proved in PUAE (A7 levels, A8 pause, quit, restart; chip build:
     pause and the sound test). The fast payload's overflow of $1C0000 fixed without touching the set (1,344 b
     below). A2 complete on four models; inmap.py's workers never got --model since M4 (every "fast model" inmap
     run ran on a plain a1200): fixed, the three schemes rerun ok on the three fast models. scen_sha ok (26 ADFs).
     The author's answers: the pause's cut effect accepted (148); a `$00` when the menu leaves for the attract,
     done (149: DEMO OFF silent from the exit frame); the menus silent (153; a catalogue of every effect phrase in
     build/m5/s4l/catalog/); $0D's beeps were lines 2-4's short returns after line 5's hits: e0 (a note a hit
     suspends never resumes, every song) done and proved (154: cmpplay ok on $0D and $17 in PUAE). Open: the
     player's missing effect resume for LEADSET-all songs (155, $08 / $09); the 16-23 us loss class in the game;
     s4p2b's harness oddity (deferred.md 150-155). All in m5-design.md 18.7. Agents 66.9M tokens, the lead
     48.1M: about 115M (70-95M estimated).
   - **Phase B session 5 2026-12-06:** B7 done: the burn flag (SND_BURN), the measuring flag (SND_MEAS: the modes
     SOUND / TICK / OFF / STORM, the whole-tick counters, the DEMO / 1P / 2P records, the render histogram, the SOUND
     page's MEASURE / BURN / FIGURES rows; the measuring build has no SOUND TEST page), tools/sound/t4.py; every line
     under a flag (the products byte-identical, scen_sha ok). T4 in PUAE: the sound tick takes 2.8-2.9 % of the CPU
     on a1200 (chip build; 2.27 % in the demo), 1.7 % on a1200f1, 0.7-0.8 % on a1200_060; the demo's r/s falls 1.0 %
     on a1200 with sound on; the scripted games cannot resolve 1.5 % (deferred 156). Item 147 against Q3's 1.5 % of
     the CPU: over on the chip build and a1200f1, within on the 68060: accepted by the author until the hardware
     round. A11 on a1200_060: no fall resolved. A2 green on four models. The hardware round's five disks and run
     sheet (build/m5/hw/; 13.4 steps 1-5, about 2 h, one board removal; the board then stays out until the stock
     A1200's optimisations are done: the author) ready, not run; its measuring procedure
     proved by key presses in PUAE. All in m5-design.md 18.8. Agents 40.8M, the lead about 21M: about 62M (40-70M
     estimated).
   - **Phase B session 5h 2026-12-07:** the hardware round 2026-12-06a run (rec/hw/2026-12-06a): 41 ok, 6 no (L2,
     L4, L7, S1-S3). Item 147 on the stock A1200: the tick 2.34-2.83 % of the CPU (as PUAE), the demo's r/s -3.1 %:
     accepted by the author (147 closed; the decisive round after the stock optimisations settles the stock A1200 as
     the basic requirement). L7 fixed (the pause froze the music: snd_pause, 6 b; proved in PUAE); L2 done (the SOUND
     TEST's Button 2 keeps the song); L4 no gap (equal to the arcade in game frames); S1-S3 to redo by ear (the run
     sheet's error: the stock build has no music by design; deferred 160-162). A2 green (20 ok on four models; opts
     ok on the old and the s5h set builds). build/accept cleaned (about 26.8 GB freed). All in m5-design.md 18.9.
   - **Session 6 2026-12-07, B8: M5 closed.** The report: [m5.md](m5.md); the record: m5-design.md 18.10. The sets
     and the products rebuilt from the ROMs byte-identical (chip d016efc9, fast 9e8b5778, fast_diag 8b23ca3c); A1,
     A2 green; the batched verification done (see "Deferred independent verifications"); the triage in deferred.md
     148-162 (8 closed, 4 to M6; 162 accepted by the author on 2026-12-07) and new items 163-166. The fast build plays stage 1's music and
     effects; the stock build its effects alone until M6. Open on hardware: 160 (TF1260: L7, L2 by ear; batched
     until the stock optimisations are done) and 161 (stock: S1-S3 by ear; any time).
6. **M6:** trackloader and the 3-disk ADF set, including interrupt-driven loading during play
   (superseded for AGA, 2026-12-07: no loading inside a level, <= 4 disks with multi-load; interrupt-driven
   loading is A500 matter; m6-design.md 1.7).
   Planning collected 2026-12-04 in docs/m6-design.md section 1 (assets across floppies, fewer swaps): on a
   stock A1200 a 3-disk set holds only with >= 2 MB of fast RAM; the disk count is the author's decision 1 there.
7. **M7:** performance work, plus the later stages (3-7 in the game's numbering). The stock A1200's bar is in
   "Target directions" (11 renders per second with two players, else 1 MB of fast RAM is required);
   m3-design.md's held S5 options belong here. **Order (the author, 2026-12-07): the stock ceiling study
   (m7-ceiling.md) comes first, before M6; its oracles and its stock measuring disk are built now.**
   - Ceiling disk BUILT and proved (2026-12-07): build/m7/hw/1_M7_ceil_chip.adf (f2d44ac3), new code only under
     `ifd CEIL`; products and M5's measuring builds byte-identical (prove ok 6/6), scen_sha ok (26 ADFs). PUAE a1200
     2P (ratios only): OFF 23.41 r/s, NOSPR x1.94, NOBLIT x1.45, NOBG x1.03, O10 fast_m x1.31; the DEMO is not a
     2P-like load. Hardware run pending (build/m7/hw/runsheet.md, ~80 min, three disks; fractions decided): m7-ceiling.md 5.
     Disks 2 (O8, debug palette, 8165fc62) and 3 (O9, 6 planes, d9bbbc77) built; O9's PUAE 2P +18-20 % on disk 1.
   - First hardware run 2026-12-07a: disk 1 read (28 photos, analysed in session 7); the pages of disks 2 and 3 failed
     (O8: page text and wall 1/15 red apart; O9: the cuts stayed active in OPTIONS). Fixed by c9b2 under the flags,
     proved (prove ok 6/6, scen_sha ok 26 ADFs; PUAE pages clean in 4 frames; c9v2 confirmed). Rerun 2026-12-07b
     done: the pages read (deferred 173 closed); m7-ceiling.md 5.7.
   - Session 8 (2026-12-07): the P2 bot (CEIL_BOT, src/hal/bot.s, a 68k port of p2_helper.lua with duo1's seed) built
     into the CEIL disks build/m7/hw3/ (1 cb133372, 2 O8 a25a8705, 3 O9 90a38f74); without the flag unchanged (prove ok
     6/6, scen_sha ok 26 ADFs); PUAE a1200: P2 joins at 9 s, stage 1 ends at 187-205 s on all three, no hang.
     Run sheet build/m7/hw3/runsheet.md (~75 min). The run: 2026-12-08a (session 9); m7-ceiling.md 7.
   - The hardware results read and the gate applied (session 7; m7-ceiling.md 6): two transcriptions, 0 differences;
     stock 2P hand-played OFF 9.59 r/s (3 games), NOSPR x2.93, NOBLIT x1.38, NOBG x0.98, O9 +6.8 %, O8 +16.8 % (one
     game each, against D1), 1P 10.61; the gate YES on the run's hand-played baseline (ceiling 15.02 / 18.09 r/s at
     0.3 / 0.5), NO on the bench's 5.89 (whole stage 1: 7.90 / 8.87; multiplicative 9.22 / 11.11); the baseline and
     the next step (M6, or the full-stage run of deferred 176) are the author's decision.
   - Session 9 (2026-12-08): the bot run read (rec/hw/2026-12-08a; m7-ceiling.md 8): two transcriptions, 0 differences;
     full-stage 2P R0 5.64 r/s (G5; the bench's 5.89 confirmed; G1 cut at 12.6 s); NOSPR x4.91, NOBLIT x1.71, NOBG
     x1.10, O9 +39.1 %, O8 +13.1 % (one game each, against G5); the gate YES at both bounds on this run's O8 / O9
     (12.14 / 16.07), NO at 0.3 (9.32) and YES at 0.5 (12.34) on the lower O8 / O9 gains, O4-O6 alone NO (7.71 /
     10.21); deferred 176 and 182 closed, 186 diagnosed (fix waits), 187 new; next (the author's): M6, more M7 (187)
     or 186's fix.
   - Session 9 (2026-12-08): deferred 186 fixed in the playable build (src/hal/r_main.s, 56 bytes), proved in PUAE
     (positive / negative controls, normal play 0 skips, s11 ok; m2accept fast ok; two pre-existing failures: 189,
     190); the stock A1200 check with 187's games: build/m7/hw4/runsheet.md.
   - Session 10 (2026-12-08): the second stock run read (rec/hw/2026-12-08b; m7-ceiling.md 8.7): two transcriptions,
     0 differences; deferred 186 closed on the stock A1200 (four videos, no tester; 191 new: the bonus end's red
     screen differs between games); full-stage R0 5.92 (G5 5.64, H1 6.19, drift +9.8 %); O9 +14.0 % / O8 +1.1 % on
     this run (pooled +25.9 / +6.8 %); the gate NO at f 0.3 (settled), YES at f 0.5 on every O8 / O9 set
     (11.57-16.85); 187 closed; next: the M7 speed work, the object path first.
   - The speed work started (2026-12-08, sessions 10-11; m7-ceiling.md 9): the flag M7OPT with C3, C6a, C5, C8 in the
     working tree, uncommitted (src/hal/{hal,spr,gfx,blit,r_main,sndmeas}.s, tools/build/{m2,stores,m2phases}.py);
     ph1c 7.770 -> 8.537 r/s in PUAE (+9.9 %), +8.9 to +9.8 % on the bench's four runs with all four steps (default
     bench build, PUAE); the 26
     reference ADFs identical; C1's premise feasible with five changes, W measured on stock (CEIL_WT; below);
     the 3b load runs on the port from a MAME start state (SCEN_START; lockstep 111 of 111): 3b is 12-13 % slower
     than stage 1 (6.735 r/s off, 7.520 with M7OPT, PUAE; m7-ceiling.md 9.13); the caches' replay on two loads,
     stage 1 and 3b (the order settled: ring to 470-535 units first, then tiles; the sizes open, no room in 3b's
     bank on stock; 9.14); the stock disks build/m7/hw5 RUN and read (rec/hw/2026-12-09a; m7-ceiling.md 9.15):
     MEASURED on the stock A1200, the bench's 2P runs 5.89 -> 6.50 and 5.87 -> 6.46 r/s (+10.4 / +10.1 %), 1P
     +11.4 / +12.6 %; W = 39-41k CCK a render (PUAE's 38.9k was right): C1 after the caches; C5 kept (+0.9 % in
     2P); deferred 192-205.
   - The caches measured (2026-12-08/09, session 12; m7-ceiling.md 9.16-9.20): the tile cache and the composed ring
     share ONE block of 1,560 slots with the renderer's CPU data (SPR_DATA); with SPR_DATA moved into the bank's
     free tail the sizes A (ring 470 : tiles 768, +27.0 KB) and B' (536 : 1,024, +83.7 KB, the block's maximum)
     fit, B and C do not. The sizes are defines now (src/hal/spr.s, tools/build/{m2,m2phases,bench}.py; the
     products' bytes unchanged, scen_sha ok). PUAE: ph1c 8.537 -> 8.883 -> 9.172 r/s (+4.1 / +7.4 %), the 3b load
     7.520 -> 7.929 -> 8.261 (+5.4 / +9.9 %). MEASURED on the stock A1200 (the bench disks build/m7/hw6,
     rec/hw/2026-12-09b), against the control disk: A +2.4 / +1.3 % in 1P and +4.8 / +3.5 % in 2P; B' +5.2 /
     +3.8 % in 1P and +8.6 / +7.7 % in 2P (2P 6.50 -> 6.81 -> 7.06 r/s); PUAE's gains within 1.2 points; the
     bench's run-to-run spread 0 on a repeated disk. The author's decisions 17-19: B' is the product's target
     where a level's bank has the room, built with the loader work (M6); C is dropped; C1's stages S1-S4 next,
     then the A1200. Deferred 198, 204, 205 updated; 206-209 new.
   - C1's stages S1-S4 built behind one define (2026-12-09, session 13, the lead alone; m7-ceiling.md 9.21-9.24):
     `--define M7O_C1=n`, OFF by default and not part of M7OPT (off = no byte changes: scen_sha ok, the playable
     ADFs and the bench at hw6 disk 3's recipe byte-equal). S1-S3 keep today's schedule (r_wswap's compare and the
     accounting, the palette's late step, pf_commit in two parts); with S4 the next render's snapshot is taken at
     the chain's START, spr_prefetch decodes ahead beside the chain, and the planning waits for the chain's end.
     +328 bytes, 0 relocation entries. Proved against MAME at every stage (the exact job in pen mode and game
     colours; m2accept with S4 in three modes, 165 of 165 frames exact). One fault found by the long check and
     fixed (the bench's restart left C1's flags set: r_init clears them). PUAE with S4: the bench +9.5 / +9.2 % in
     1P and +7.3 / +6.6 % in 2P (8.27 -> 8.87 r/s), ph1c +6.8 %, the 3b load +6.0 %, late swaps 0; the price is
     +1.1 to +1.35 frames of latency. A PUAE smoke run of the playable with S4: no crash, but a frame lost at scene
     set-ups (10 in 9,250 frames; off 0), NOT fixed (deferred 217). The stock disks are ready, NOT RUN yet:
     build/m7/hw7 (the bench with S4, an optional bench with S1-S3, a playable chip disk with S4; runsheet.md).
     After the run, by the author's word:
     S4 into M7OPT, S5, then O9. Deferred 200 updated; 210-217 new.
   - The hw7 disks RUN on the stock A1200 (2026-12-09, rec/hw/2026-12-09c; m7-ceiling.md 9.25): the bench with
     S4 13.44 / 13.26 / 7.13 / 7.13 r/s against the control's 11.91 / 11.98 / 6.50 / 6.46 = +12.9 / +10.7 / +9.7 /
     +10.4 % (PUAE had said +9.5 / +9.2 / +7.3 / +6.6); S1-S3 alone within noise; latency +0.83 to +0.92 frame;
     late swaps, decmiss, renderer and unexpected irq 0; no flicker, wrong colours, damage or hang. BUT the
     playable with S4 ran in SLOW MOTION in 1P (the author: "the action was just slower"): the bench's amiga-only
     overruns 1 / 1 / 398 / 426 -> 954 / 942 / 1,925 / 1,979, each a lost game frame in the playable (the bench's
     replay catches them up, so its figures hold). The same rise was in PUAE's bench and had been read as
     harmless: wrong. The tick starts late; the cause was not established at the read. S4 stays OUT of M7OPT
     (decision 21). Two new gates for every schedule change (deferred 218): the bench's amiga-only overruns equal
     the control's; the playable loses no more game frames than the off build. Deferred 211, 215 (closed), 216
     (closed), 217 updated; 218 new.
   - Deferred 218's cause and its fix (sessions 14-15, 2026-12-09; m7-ceiling.md 9.26-9.28). The cause, MEASURED
     in PUAE with a new measuring define (C1M): S4's snapshot at the chain's START runs with VERTB masked for
     41-49k CCK beside the chain; the vertical blank comes late and the tick it releases crosses the next one.
     S4's gain IS that snapshot moved beside the chain. The fix (r_c1d, under C1_S4): a start there only when no
     VERTB is pending and the predicted snapshot fits before line 312; the prediction starts at 30,000 CCK
     (decision 22). Proved in PUAE: off byte-equal; the exact job as before; the bench's amiga-only overruns
     0 / 0 / 114 / 114 against the control's 0 / 0 / 95 / 115; the attract 16 frames lost against 15; a 1P
     gameplay run by scripted input 5 against 4. The lead's check (chk4 m15c1): passed (205 of 205 dumps equal, 165 of 165 pictures renderer-exact and MAME-exact in each of the three modes, every planted fault caught; its one unexpected exit code is the chip profile's build_play, deferred 189, known). The price in PUAE:
     no gain left (+0.2 / -0.4 / -0.8 / -0.6 %), since PUAE's snapshot never fits after a tick's end; the real
     machine's is probably shorter (EST.). The stock disks are ready, NOT RUN yet: build/m7/hw8 (the bench and
     the playable with the fixed S4, the playable with the define off; runsheet.md). After the run, by the
     author's word: S4 into M7OPT, or the snapshot's redesign. Deferred 211, 217, 218 updated; 219 new (the
     control's own hold-off of the vertical blank).
   - The hw8 disks RUN on the stock A1200 (2026-12-09, rec/hw/2026-12-09d; m7-ceiling.md 9.29): the fix holds
     (no slow motion; amiga-only overruns 2 / 8 / 359 / 385 against the control's 1 / 1 / 398 / 426) and S4's
     gain is gone there too (11.89 / 11.79 / 6.50 / 6.47 r/s = -0.2 / -1.6 / -0.1 / +0.1 %: the fixed S4 runs as
     S1-S3 alone). The saved file cannot say whether the real snapshot beside the chain is too long as a rule or
     only the prediction fails. Decision 23: measure it first. A measuring define `--define C1R=1` (+ C1R_ALL:
     every start taken, hw7's schedule) adds per-run counters and histograms of the snapshot's length to the
     bench's report; off changes no byte; in PUAE it agrees with session 14's C1M twin. The measuring disks are
     ready, NOT RUN yet: build/m7/hw9 (runsheet.md). S4's fate (a better prediction, the snapshot's redesign, or
     stop) is decided after their read.
   - The hw9 disks RUN on the stock A1200 (rec/hw/2026-12-09e; m7-ceiling.md 9.30): beside a busy blitter the
     real snapshot takes 49-55k CCK (PUAE 43-45k; alone 27-28k against 20k). A 1P tick plus that is more than a
     frame: no prediction fits it. The short starts the rule takes (2P: 336-396 a run) gain nothing. Decision 24
     (2026-12-10): S4 STOPS AS BUILT. M7O_C1 stays off by default and outside M7OPT (off is byte-equal); deferred
     218 is closed as fixed; the snapshot's redesign (deferred 220) is weighed against the other M7 items in a
     fresh session, with a cost estimate first.
   - R0, the measurement that decides the snapshot's redesign (sessions 16-17, 2026-12-10; m7-ceiling.md 9.31; facts
     build/m7/opt/m17/facts.md). Session 16 planned only (build/m7/opt/m16/plan.md); the author's decisions 25-30
     set the order R0 -> the O9 pair (looks study + a stock O9 bench disk) -> M6 with B'. Session 17, PUAE only,
     with a new measuring define C1RP (off = byte-equal, proved): beside a busy chain the snapshot's 47.8k (1P) /
     51.6k (2P) CCK are the two page copies 23.0k, spr_snap 9.5 / 11.4k, r_alloc 7.4 / 9.7k, the palette compare
     5.1k (alone 21.2k in all). Variant A 34.4-36.3k and B with the existing row copy (PF_SHADOW=2) 24.9-27.0k: both
     over the 20k line; C has no hold-off but 48.4-51.1 % of its starts copy twice. Recommendation: drop the
     redesign (deferred 220, with S5 and 219); DECIDED (the author, 2026-12-10): the redesign is dropped (decision
     31; 220 closed), 221 is proved and rides on the O9 round (decision 32). New: deferred 221 (PF_SHADOW=2 as an
     M7OPT candidate, -4.5k CCK a render alone), 222 (C1R under-reads snapshots longer than a frame). NEXT: session
     18, unattended: the O9 pair and 221 (build/m7/opt/next_prompt_s18.md), up to the disks' stock run.
   - Deferred 221's proof, O9 on the bench and O9's looks study (session 18, 2026-12-10, unattended; m7-ceiling.md
     9.32; facts build/m7/opt/m18/facts.md). PF_SHADOW=2 is proved against MAME (pen and game colours 20 of 20;
     ph1c +3.5 %, 3b +2.1 %) and stays a define of its own. O9 builds on M7OPT + B' with the new define P6_NOCEIL
     (m2api.i; off = byte-equal). PUAE at B': O9 +25.0 to +26.9 %, PF_SHADOW=2 +3.4 to +4.0 %, both +29.6 to +31.0
     %; predicted on the stock A1200 in 2P 8.8-9.2 r/s (O9) and 9.0-9.4 (both) against the bar of 11. The disks
     build/m7/hw10 are READY, NOT RUN (deferred 223). The looks study (build/m7/opt/m18/looks/): in a level 64
     colours always need a reduction. With ONE table held for a whole stage (the only kind that does not change
     during play) and the players kept exact, 17-22 % of the pixels change with 4 banks of 15 (O9's speed), 8-10 %
     with a free palette of 63, 7-10 % with 7 planes; the per-frame figures (26-30 %, 5-7 %, under 1 %) are best
     cases that cannot ship (deferred 224). Open: the author's word on the look and on 221 in M7OPT; decision 28
     after the run's reading.
   - The hw10 stock run read; the recommendation on decision 28 (session 19, 2026-12-10; m7-ceiling.md 9.33; facts
     build/m7/opt/m19/hw10check.txt). MEASURED on the stock A1200 at M7OPT + B' (r/s, one player sequential /
     overlap, two players sequential / overlap): the controls 12.54 / 12.46 / 7.06 / 6.99; O9 15.61 / 15.54 / 8.76
     / 8.67 (+24.5 / +24.7 / +24.0 / +24.0 %); PF_SHADOW=2 12.91 / 12.80 / 7.23 / 7.23 (+3.0 / +2.7 / +2.4 / +3.4
     %); both 16.31 / 16.20 / 8.88 / 8.85 (+30.1 / +30.0 / +25.7 / +26.5 %); C8 worth +1.2 / +0.8 / +0.7 / +0.1 %.
     PUAE's gains held within 1 % with one player and were 2-3 % too high with two players at 6 planes. All
     counters clean. The bar of 11 r/s with two players is missed in both modes: by 3.94 / 4.01 r/s with 8 planes,
     by 2.12 / 2.15 with 64 colours and PF_SHADOW=2 (EST. 8.95 / 8.86 r/s with C8 for 6 planes). The lead's
     recommendation: fast RAM is stated as the minimum requirement and the 64-colour mode is not built; an
     accelerator is named as the recommended machine (the TF1260 16.3 r/s MEASURED; a 68020 with fast RAM NOT
     measured on a real machine, EST. about 9 r/s by PUAE's one ratio). Deferred 223 closed; 221 and 224 wait for
     the author's word. NEXT: the author's answers, then M6's plan (build/m7/opt/next_prompt_s20.md).
     PUAE on five machines the same evening (the author's request; 9.33's last part; build/m7/opt/m19/pu/): the
     plain A1200 15.52 / 15.50 / 8.93 / 8.91 r/s (the real one 12.54 / 12.46 / 7.06 / 6.99); with 1 MB of fast RAM
     20.91 / 20.98 / 12.35 / 12.34 (x 1.35, 1.35, 1.38, 1.39; 2 MB the same to the change); a 68030 at 24.8 MHz
     with 1 MB 24.37 / 24.58 / 16.09 / 16.16 and a 68040 at 39.0 MHz with 2 MB 24.10 / 24.20 / 15.24 / 15.24
     (PUAE's timing approximate for both; the plateau the real TF1260 showed). EST. for a real 68020 with fast RAM
     with two players: 9.7-12.3 r/s (PUAE flatters the plain machine by a fifth; unknown with fast RAM).
     DECIDED the same evening (the author; decisions 33-36; 9.34): 33 (decision 28 answered): fast RAM is the
     stated minimum and no 64-colour mode is built. 34: the release stops gracefully on a machine without fast RAM,
     as on an A500 or a non-AGA machine; there is one audio set, the full one, and no reduced one. 35: PF_SHADOW=2
     enters M7OPT, "no matter what the minimum hardware" (a build session's work). 36: the stated minimum is 1 MB
     of fast RAM and the disk layout adapts to it. Then the author's question whether a faster CPU can bring one
     and two players to match: MEASURED in PUAE, beyond a 68030 the blitter sets the pace (a 68060 at 57 and at 85
     MHz alike 25.73 / 25.65 / 16.64 / 16.66 r/s; one player every second frame, two every third); on the 68EC020
     with 1 MB M7OPT gives +6.3 / +6.0 / +6.2 / +7.0 % and PF_SHADOW=2 +2.7 / +3.6 / +3.6 / +3.4 % on top. Deferred
     224 closed, 221 decided, 225 new (the study proposed). NEXT: the author's choice between that study and M6's
     plan (build/m7/opt/next_prompt_s20.md carries the decisions).
     Decision 37 (the author, 2026-12-10): the study first, in a fresh session (session 20;
     build/m7/opt/next_prompt_s20.md is now the study's prompt); M6's plan after it (session 21;
     next_prompt_s21.md).
   - The fast-CPU study (session 20, 2026-12-10; m7-ceiling.md 9.35; facts build/m7/opt/m20/facts.md; PUAE, no source
     change): a render on the 68060 is the chain's run (80k / 132k CCK, one player / two) + the swap wait (38-41k) + the start gap (20k / 42k); object draws are 75-78 % of the run; ceilings on the 68060 (r/s one player / two): all object draws off the blitter 42.9 / 33.7, no blits 49.1 / 41.5, today 25.7 / 16.6; EST. a CPU object draw path on a 68030 and up 32-38 / 22-27; a third buffer alone EST. at most +3 to +16 %; no lever makes one and two players equal. Recommendation: M6's plan next, 248-352 KB of fast RAM kept assignable on
     68030-and-up machines, a measuring prototype of the CPU object draw before any build. NEXT: the author's answers
     (9.35's end), then build/m7/opt/next_prompt_s21.md (M6's plan) or next_prompt_s21_proto.md (the prototype).
     Decisions 38-39 (the author, 2026-12-10): the close match is accepted (a cap at 25 r/s a maybe); the measuring
     prototype goes first (next_prompt_s21_proto.md), M6's plan after it. Decision 40: M6 may use all the chip RAM
     until a third buffer is decided; the fast-RAM question waits for the prototype.
   - The prototype (session 21, 2026-12-11; m7-ceiling.md 9.36; facts build/m7/opt/m21/facts.md; PUAE, no source
     change): a CPU object draw reading a 172 KB fast-RAM copy gives +12 to +15 % on the 68030 / 68060 (two players
     18.5-18.75 r/s), -10 to -12 % on the 68EC020 + 1 MB; its 200 KB fits beside today's build in 1 MB. The front end
     is chip-bus work on data the CPU alone uses (the next lever, EST.). MY RECOMMENDATION: the path not built now;
     M6's plan next, with the front end's move into fast RAM measured first. NEXT: the author's answers (9.36's end),
     then build/m7/opt/next_prompt_s21.md (M6's plan, session 22).
     DECIDED (the author, 2026-12-11, decisions 41-43): the path not built now; the front end's move inside M6
     (an oracle first); no cap at 25 r/s for now.
   - Session 22 (2026-12-11, unattended; m7-ceiling.md 9.37; facts build/m7/opt/m22/facts.md): the front end's fast-RAM oracle
     MEASURED +9.2 / +10.4 / +13.2 % with two players (68EC020 + 1 MB / 68030 / 68060; one player +7.0 / +7.1 / +8.4 %), 119 KB moved, it fits
     in 1 MB; M6's plan written (m6-design.md 1.8: M6-1 the move built, then the boot gate, the trackloader, the disk set, the load
     points, the real machine; EST. 25-39M); PF_SHADOW=2 built into M7OPT (deferred 221 closed; passed).
     NEXT: M6-1 (build/m7/opt/next_prompt_s23.md).
8. **M8:** the A500 shrink, including a re-assessment of a reduced 512K chip-only version. (Decision 132, 2026-12-22: parked until the repository is public and a first release is made; its sprite / tile engine developed on its own, for other games too.)

**Session 23 (2026-12-11, unattended, the lead alone): M6-1 BUILT; open fact 1 MEASURED** (facts build/m7/opt/m23/facts.md;
m6-design 1.10, m7-ceiling 9.38). The front end's CPU-only data (VSHADOW, PIECES, spr.s's SPR_DATA as map region SPRD)
moves to fast RAM in the fast profile (FAST_BLOCK $49000); the harness mirrors it at the halt and m2check maps its
pointers. Builds without the fast profile byte-equal (6 of 6); the fast exact job pen and rgb 20 of 20 exact; PUAE
68EC020 + 1 MB 22.81 / 23.31 / 13.75 / 13.96 r/s (1P seq / ovl, 2P seq / ovl), 0.99 % at most from the oracle's ALL; against session 22's base +6.9 % 1P, +8.7 % 2P; 68030 26.80 / 27.09 / 18.10 / 18.21 r/s (1P seq / ovl, 2P seq / ovl), 0.26 % at most from the oracle's ALL; against session 22's base +7.1 % 1P, +10.2 % 2P; 68060 28.39 / 28.38 / 19.26 / 19.24 r/s (1P seq / ovl, 2P seq / ovl), 0.03 % at most from the oracle's ALL; against session 22's base +8.4 % 1P, +13.2 % 2P; long check m23c2: NOT CLEAN: accept fast 205 of 205 dumps equal and 165 of 165 renderer-exact and MAME-exact, but 4 jobs FAIL (play_new, play_long, scan_new, probe_new: the live playable's scan reads tiles 0 / 32767 in every frame, its probe 0 of 581 frames exact; my reading, NOT proved: these readers take the piece lists and VRAM shadows at their chip addresses in a running game, as inmap.py had to learn for GAME_WRAM, so they must read the fast block; a render fault is not ruled out until they do); accept chip as session 22 (build_play rc 1, deferred 189); s11 proofs ok; working tree unchanged; scen_sha: the fast ADFs' SHA-1s differ by design. The 2P sets from duo1: +6.1 / +12.1 / +6.7 % on the three Shrinkler disks' graphics,
fills 95.6 / 88.7 / 96.7 % (97.3 / 90.4 / 98.4 % with the file system's blocks, EST.): 3 disks hold 2P. The 68EC020
and the 68030 never use the 512 KB image copy (a bootblock CPU test in M6-2 frees it: about 673 KB free on the
minimum, EST.). Not run (cost): the VRAM / palette oracle, the transitions (124 / 128). The WHDLoad reading session
(M6-4w) is in M6's plan before M6-5. NEXT: session 24 (build/m7/opt/next_prompt_s24.md).

**Session 24 (2026-12-11, the lead alone): step 0 CLEARED; M6-2 BUILT (the boot gate); the VRAM / palette oracle and the transitions MEASURED** (facts build/m7/opt/m24/facts.md; m6-design 1.11, m7-ceiling 9.39). The live play checks read the fast block (m2check.live_ram); long checks m24c1 and m24c2 clean but for deferred 189; the fast ADFs' SHA-1s refreshed (decision 55). M6-2: boot.s GATE (--gate 1), PUAE-proved; the stock A1200 floppy and run sheet in build/m7/opt/m24/hw/. Oracle: +3-10 % 2P on 030 / 060, -2 to -3 % 2P on the 020. Transitions: F1's upper bound +20-57 % in the sheets; the cause is the FG-BG Y offset (F2). NEXT: session 25 = M6-3, the trackloader (build/m7/opt/next_prompt_s25.md); M6-4w before M6-5.

**Session 25 (2026-12-11, the lead alone): step 0 CLEARED; M6-3 BUILT (the trackloader)** (facts build/m7/opt/m25/facts.md; m6-design 1.12). PUAE's fast sizes are right (a1200f1 1,024 KB; deferred 226 closed). src/hal/tl.s (DF0-DF3, MFM decode, retries, a track cache, a file table at block 2) with tools/amiga/tltest.py's three DOS\1 test disks: every sector byte-exact on DF0, DF1 and a swap, a planted fault retried, 23.2-23.75 KB/s on the 68EC020 (trackdisk 23). A first-sector skip of mfm.s's decoder found and fixed in tl.s (deferred 229). Then (decisions 62-63, same session): the stock A1200's loader floppies (build/m7/opt/m25/hw/, PUAE PASS) and M6-4w, the WHDLoad reading (m6-design 1.13): a WHDLoad install does not run on 2 MB chip + 1 MB fast (EST.: it saves the 2 MB BaseMem's chip content), so decision 51 needs the author (deferred 233); the MMU path is out under WHDLoad (234). NEXT: session 26 (build/m7/opt/next_prompt_s26.md).

**Session 25 continued (2026-12-11, the lead alone): the floppies proved on real drives; the WHDLoad probe; M6-4 part 1** (facts build/m7/opt/m26/facts.md; m6-design 1.14; deferred 230 / 232 / 233 / 235 closed, 236 new). Refreshed floppies read clean in DF0 and DF1 (22.85-22.89 KB/s, no retries); tlhw.s's verdict fixed (DF1). WHDLoad 20.1 starts a $200000 BaseMem slave with 296 KB ExpMem on 2 MB chip + 1 MB fast (PUAE): about 344 KB of room for the OS. The 3 disks' graphics packed for real: the by-signature layout fits (97.3 / 89.3 / 97.0 % at Shrinkler -1) and a stage start reads only its own tiles.

**Session 26's first round (2026-12-11, in session 25's conversation; the lead alone)**: decisions 66-68 (layout gm8: each tile once on a hard drive; the hard-drive install in the bank's form); Shrinkler's unpack speed on six PUAE models (out 45-55 KB/s stock, 60-73 on the 68EC020 with fast RAM); the bank's form cannot ride the floppies without +12 % or more (deferred 237, open); WHDLoad's loads without a switch only from memory; **the trackloader's file table version 2 built and proved** (deferred 232 closed). m6-design 1.15-1.16; facts build/m7/opt/m26/facts.md.

**Session 26 STEP A (2026-12-11, late; the lead alone)**: deferred 237 option (c) studied (m6-design 1.17; facts build/m7/opt/m26/c/facts.md). The bank in a quick ZX0 form spills into fast RAM on the minimum (R2: S6 69 KB); every ZX0 form decodes alike; the 68k packer (build/m7/opt/m26/c/zqt.s) is byte-exact with its Python twin and packs 1.28 ms a block (R2) / 0.97 ms (A8) on PUAE a1200f1 with its code in fast RAM. Recommended: R2. NEXT: the author's word on the form; M6-4 part 2 in a fresh session (build/m7/opt/next_prompt_s27.md).

**Session 26, M6-4 part 2 (decisions 71-72; the lead alone)**: PASS. tools/build/diskset.py builds the product set on layout gm8 (m6-design 1.18; facts build/m7/opt/m26/c/facts_m64.md): fills 98.5 % / 91.7 % / 98.6 %; every unit byte-equal through its directory (host); every file read by tl.s and unpacked by the 68k Shrinkler exact on PUAE a1200f1. Program and sound reserved (deferred 238). NEXT: M6-5.

**Session 27 (2026-12-11, late; the lead alone): M6-5's plan; part 1, the bank fill's host model** (m6-design 1.19; facts build/m7/opt/m27/facts.md). tools/build/bankfill.py (new) builds every unit's bank in the form A8 from M6-4's set: PASS (25,622 blocks exact by gfx_unzx0's model; every directory whole). The fast spill S6 84 KB plus 83 KB of tables. Keeping the shared files at a unit change cuts a stage change to 9-16 s (a fresh fill 11-36 s, EST.). Load points, swaps, prompts, the overlap (a reader coroutine in tl.s's waits) planned; the sound per unit is deferred 239. M6-5 now EST. 17-22M in three sessions. Decisions 73-75 (keep; three sessions; the frozen frame at unit changes, a loading screen only at boot). NEXT: M6-5 part 2 (build/m7/opt/next_prompt_s28.md).

**Session 30, parts 9-10 (2026-12-12/13; agents, guarded, at most two at once from 19:55 on the 13th): the author's hw12 findings; the lifts' three rounds (hw14, hw15, hw16); hw17 delivered (items a-d, the colour rule R3c, a hang fix)** (log build/m7/opt/m30/plan_p10.md for part 10; m6-design 1.29-1.31; deferred 252-259). Part 9: the author's hw12 1P game to the last level (TF1260; loads acceptable) gave ten items: the missing letters, digits and a weapon's swing were decode misses (both fonts and every touched object's frames in every stage, the fast bank 160 -> 192 KB; 253), the bar's end chips fixed (259); opened 254 (the lead line per song), 255 (the lifts slow on the 68060), 256 (the harbour drift), 257 (the dark knife), 258 (a freeze after grabs; needs a reproduction). Run 22 clean; hw13 delivered (all 3 disks new). Part 9b: hw12 booted every time (252 closed); the author's lead idents for 0B 0C 0E and pack.py LEADMIN approved by ear (254); the lifts: lift1 (the lift mode (b)) and lift2 (its pftest proof, a 256-entry decoded-tile cache in fast RAM); diskset.py's bootblock FAST_ALLOC fixed (989,184; m6-design 1.29 had 788,480). In the game $21 9.4 / 5.5 r/s, $30 10.9 / 7.3 (060 / 1 MB); 42-44 % of recomposed cells pixel-unchanged. Run 23 clean; hw14 delivered (mug_s30_lift_d1-3). Part 9c: lift3 built (c), the cell skip (PFV_SAME / PFS_SKIP; run D +2-12 %); lift4 stopped (d) at its gate (EST. +1 %). Run 24 clean; hw15 delivered (mug_s30_skip_d1-3). Run E: the blit chain is 1/3 (060) / 1/4 (1 MB) of a lift render, so a planning / chain overlap is capped at +50 % / +29 %; runs F and G: the per-cell work around the merge is the lever, no hotspot. Long check m30c8 clean (its bench build ~96 B over: pf.s ifd BENCH leaves (c) out). Part 9d: lift5-lift8 built A, B and C; C's lift path lost the glass lift's hits, so the lift path and its memo are opt-in (patch20.py). Run 25 clean; hw16 delivered (06:00); long check m30c9 clean (205 of 205 dumps, 165 of 165 MAME-exact). Part 10: the author's hw16 read (rec/hw/2026-12-13a/hw16.txt): the game finished in 1P, L1 / L2 'much better', D wanted. The s30b songs had not reached the disks (build/m5/streams 0b 0c 0e.bin kept the old role bytes): roles.py fixed them (254). The author's go: a b c d as hw17, then D as hw18 (r/s per level and section on the minimum, the 030 at 25 MHz, 040, 060), then f, g, h. Built: a, 0C's least-loss lead in sndplay.s (+272 B); b, the stage select on the test disks (sel1 / sel2: STAGESEL 14 of 14; m2.py --tables auto hangs a bank build when it moves scen_table into S2, so every set build passes --tables hal); c, the loading band's texts and a whole-load bar (bar1, bar2); d, the colour rule R3c (PAL_R3C, 257): pal10's RGB 'fail' was hal.s fast_mirror wiping R3c's mask cache at every harness halt (save / restore in DEBUG_HALT builds only); same renders duo1 -72 %, m2long -71 % wrong px (model -78 %). Run 26's first pass found a line-F crash in gm6p (the 68060, ending -> attract -> stage 1): a PRE-EXISTING race, a unit change entered while the renderer's planning was suspended, resumed inside gfx_unzx0 on the new unit's bytes (a 494-B gfx_tbuf overrun); fx1 found it, fx2 proved and fixed it (load.s ld_change completes a suspended planning first; 30 B, reloc 702 of 704; diagnostics GFX_OVRLOG, LD_SUSPLOG, LD_SKI0 under defines). run26.sh tightened (a crash record fails a game job); second pass on h17/s17b clean (15 jobs); chk.sh m31h17 as m30c9 (205 of 205, 165 of 165; chip build_play pre-existing); bench 16.47 / 9.29 r/s. hw17 delivered 23:45 (build/m7/hw17: mug_s31_d1-3 product, mug_s31t_d1 test, d2 / d3 shared; FS-UAE DF0 d1, DF1 d2; the author: DF1 support is enough). hw17 ~205M against an EST. of 160M (told). D's plan d1 done (EST. $21 on the 060 12.2 -> 18-19.5 r/s, the minimum 5.8 -> 7.6-7.9); D0 started 23:45. Uncommitted after f3709f9. NEXT: session 31.

**Session 31 (2026-12-14; agents, one at a time from 11:55): hw17b delivered; song 09's new mix; the harbour deck fix and the load over the frozen map ON; D and the kept units built, both OFF by default** (log build/m7/opt/m30/plan_p10.md, the 2026-12-14 lines; m6-design 1.32, decisions 83-86; deferred 244, 254-257, 260-264). hw17b (build/m7/hw17b, mug_s32_*) = hw17 without the colour rule R3c (PAL_R3C), taken out after the author's 68060 report (slowdowns on most street levels when pick-ups land, 1P from level 1), with song 09 in the author's pick all5mid (mix_author.json: lead L1 L4 L5 L3 L6; host model 17.1 % lost plain, 40.1 % storm). 09's stored stream still had the old ident's role bytes: snd31/roles.py rewrote them (01022141000008 -> 01026121418108, check_v2 none); the 68k player then equals pack.py (game_s33 WAVs: cmpplay ok music-only and with effects). The harbour deck's 16-px FG sawtooth (deferred 256) fixed in pf.s, PF_XFIX ON by default (--define PF_XOFF = before; pftest PASS, the lifts unchanged). The load over the frozen map ON by default (load.s, hal.s; --define LD_MAPOFF = before): 184 VERTB = 3.68 s saved per map end, the chain and four game jobs clean on a1200f1 and a1200_060. D (M7O_C1=4 / =5: the planning beside the blit chain) built and measured, OFF by default (the author decides): the lifts +18-29 % on the 030 (25 MHz), 040 and 060, +5 / +16 % on the minimum; streets and bonuses within the play noise (D/d3/cmp_od.md). Kept units (KEEP_UNITS: load.s + hal.s, KA_SNDT for the sound test; ON only with --define KEEP_UNITS, off builds = the default): whole units kept in the fast RAM beyond the minimum, a revisit restored in 0.11-0.22 s against 10-34 s fills (lk.py on 128 / 8 / 1 MB; a two-round game on the 060: 8 fills, 23 restores, no crash); room p 84 B left. Disk clean-ups (build/clean/clean1.sh, clean2.sh): build/accept 60 -> 6.2 GB. hw18 delivered (build/m7/hw18: KEEP_UNITS on, D off; mug_s33_d1 35665e54, d2 772f6198, d3 a29577eb = hw17b's; test d1 ddb424d1): run 26 on the set gated by build/m7/opt/m30/D/d3/mkhw18.sh, its NOTOKs judge faults re-judged (deferred 267, D/d3/r26_rejudged.txt). Long check m31h18 on the default tree (D/d3/fast.sh lane A): scen_sha ok, renderer 205/205 dumps equal, 165/165 MAME-exact, s11acc 15 ok / 7 fail and accept chip's build_play rc 1 as before; the bench disk did not build (deferred 268; chk.sh's bench now passes LD_MAPOFF + PF_XOFF). Pre-commit review (4 single-agent reviews): load.s / hal.s no findings; deferred 265 (PF_XFIX's allocator window, minor) and 266 (the sound blobs' cache key, fixed: a rebuild with the new key and fresh blobs gave hw18's four disks byte for byte, D/d3/s18k). The freeze of deferred 258 (a large non-boss enemy in stage 6, the author's correction) not reproduced yet (build/m7/opt/m30/gb/). Committed by the author as e0cc435. After it: the D long check c1d3 (build/m7/opt/lead/c1d3, M7O_C1=5): renderer 205/205 dumps equal, 165/165 MAME-exact on both profiles, the old fails unchanged, the bench builds with D (r/s 16.47 / 16.43 / 9.31 / 9.21 against c3's on 15.59 / 15.51 / 8.74 / 8.59: +5-7 %); kd gk6 on s18d (KEEP_UNITS + D, a1200_060, two rounds): 135,880 frames, no crash; run 26 on s18d (D/d3/r26d): all 13 jobs rc 0, the five NOTOK the judge faults of deferred 267 (ok by D/d3/rejudge_sel.py / rejudge_plain.py, D/d3/r26d_rejudged.txt), the same pattern as hw18's set. On the author's word, the D variant's disk 1 added to hw18 (build/m7/hw18/mug_s33d_d1.adf, sha1 1ad7fece; its disks 2 and 3 = the product's). The 2P speed table per level and CPU (build/m7/opt/m30/D/d4: lpb2.py drives P2 from the host on Amiga port 1, no build change; 28 runs each D off / on): 2P costs 22-28 % against 1P (seconds-weighted, likely-stuck cells out: minimum 20.5 -> 14.7 r/s, 030 22.4 -> 17.4, 040 24.4 -> 19.1, 060 25.7 -> 19.2); the lifts about the same as 1P (minimum 7.2 / 6.2, the others 10-13); on the minimum below the 11 r/s 2P bar in both lifts, Chinatown ($052, 8.9) and the shop street ($060, 9.2); D in 2P +1-4 % weighted, the lifts +19-25 % on the 030 / 040 / 060, nothing on the minimum (d4/cmp_1p2p_off.md, cmp_2p_od.md, table_2p_off.md / _on.md). Deferred 258 (six agents: not reproduced, one lead open) and 264 (PASS, the restore case not exercised) updated.

**Session 33 continued, after hw27 (2026-12-19; lead alone): the lift ring fixed and on a 68020 / 68030 only; the loading band's border; hw28.** hw27's L2 / X2 (the ring over the HUD and still figures; the deck's HUD blinking): spr now redraws the objects over the ring's windows and draws none iso there, the deck is kept out (deferred 255, decisions 113, 114). The band keeps the border black (281). The cable car's pavement: the arcade draws a copy of the pavement in front of the car one line too high; the game's set-up now places it one line lower (282; MAME-proved). The colour rule's C2 open (280). Proof (2026-12-19): pftest in the tree PASS with the ring and without; the sets m35/s6 (product, ring on 020/030) and s6rf (the colour rule, R3C_FAST) built, disk 1 changed, disks 2 and 3 equal to s5's; run 26 on s6 END clean, 15 of 15 jobs ok; rf on s6rf 4 of 4 jobs ok; long check m35c3 (05:10) equal to m35c2 line for line: 205 of 205 dumps equal and 165 of 165 MAME-exact in both profiles, the working tree unchanged, accept chip's known build_play rc 1 only, the bench 16.33 / 16.40 / 9.24 / 9.16 r/s (no lift in the bench). Then the cable car's fix and a ring test disk 1 (PF_RINGALL): Proof (2026-12-19, cc/proof6.txt): the sets m35/s7 (product), s7rf (the colour rule, R3C_FAST) and s7ra (PF_RINGALL) built, disk 1 changed, disks 2 and 3 equal to s6's; run 26 on s7 END clean, 15 of 15 jobs ok; rf on s7rf 4 of 4 jobs ok; long check m35c4 (10:46) equal to m35c3 but for the playable's free bytes (chip -4, fast -8: the patch) and the bench's runs 2 and 4 (16.40 -> 16.32, 9.16 -> 9.22 r/s; runs 1 and 3 equal; the code's layout, EST.): 205 of 205 dumps equal and 165 of 165 MAME-exact in both profiles, the working tree unchanged. hw28: build/m7/hw28 (the mug_s44 files; m6-design 1.42). hw28's answers (2026-12-19): all ok (B1, L1, L2, L3 the ring test disk on the 68060, X2, B2, K1).

**Session 33 continued (2026-12-18; lead alone): hw26's answers built.** hw26 (the author, the A1200 with the TF1260, rec/hw/2026-12-18b/hw26.txt): ok B1, G1 (a gun in the section after the glass lift), C2 (the colour rule's colours), Q4 (no hitch seen); no A1 (the title's tune does not replay after a game over: the run sheet's 'as measured' came from a run whose script pressed fire; without a press the attract never commands it, as the arcade without credits), C1 (the colour rule slower: level 1's bomb carrier until the bomb has gone), Q3 (song 10: longer previews wanted), X1 (P then Esc in the bonus round after level 2 stopped the music and removed the players while the round ran on, then the attract); Q1 the hybrid (decision 107), Q2 0A's lead L1 + L3 reinforced by L4 (decision 108). Built: the bonus quit in stages 2-4 (deferred 279), the attract's kept songs (251, decision 107), 0A's lead (254, decision 108), the jet r66 in S2 / S4 (275), R3C_FAST for the colour-rule disk (257). Run 26 on the final sets (build/m7/opt/m35/s5: hw26's answers, song 10, the lifts' ring on): END clean, 15 of 15 jobs ok (it plays no stage 3, so no lift: the ring's proof in the game is lpa's, 1.41's end). Long check m35c2 (23:11, the final tree with the ring): 205 of 205 dumps equal and 165 of 165 MAME-exact in both profiles, the working tree unchanged, accept chip's known build_play rc 1 only, the bench 16.33 / 16.40 / 9.24 / 9.16 r/s (as m34c1 and m35c1: the bench has no lift; m35c2's result line for line m35c1's), playable free bytes chip 21,888 / fast 20,604. (m6-design 1.41). Then song 10 rebuilt: the lead L3 then L4, L1 and L5 through their release (254, decision 109); the lifts' ring built and on by default (deferred 255, decision 110: the shaft's tiles in a 16-row wrapping strip in the cell cache's room, blitted through each window cell's mask; $21 on 1 MB 5.77 -> 11.20 r/s, on the 68060 model 14.74 -> 15.67; $30 on 1 MB 7.64 -> 11.95; the resident room -2,568 B; --define PF_RINGOFF: off); hw27 (decision 111): build/m7/hw27 (mug_s42, mug_s42t, mug_s42c_d1, from the final sets) replaces hw26.

**Session 33 (2026-12-18; lead alone, unattended): the blitter queue out of the resident part, the gun in stage 2, hw26.** hw25 all ok. Built: blit.s's queue in the work RAM's tail (deferred 276 (a); 7.1 KB of resident room back), S2 keeps r73 (275). Measured: the attract's silence after a game over is its stage-2 demo (251, options to the author), the warm-up's lever is a first-appearance hitch only (269, not built), the colour rule's stage runs (257). Studies: the ROMs' provenance (250; private, decision 143); 258's read found no new cause. Run 26 (build/m7/opt/m33/r26 on the sets m33/s1): END clean, 15 of 15 jobs ok (the chains, the games and the plain jobs on the 68060 and 1 MB models, OPTIONS, stages 2 4 5 7 on both). Long check m33c1 (2026-12-18 02:06-02:53, the tree as hw26): 205 of 205 dumps equal and 165 of 165 MAME-exact in both profiles, the planted faults caught, accept fast with no unexpected exit code, accept chip's known build_play only, playable free bytes chip 22,004 / fast 20,716, the bench 16.33 / 16.40 / 9.24 / 9.16 r/s, m2map --check ok, the working tree unchanged; the scenario / bench SHA-1s differ (blit.s changed: expected). hw26: build/m7/hw26 (m6-design 1.40).

**Session 32 (2026-12-15; lead alone): hw18's results; the map plays out before the load.** hw18 on the A1200 (TF1260): ok boot, kept stage 1, the sound test's kept songs, song 09, the lifts with D; no: the load cut the map's jingle (deferred 270), level 4's water moves only now and then (271: one composite playfield, the parallax mode of m2-design 3.6 never built), a player scrambled in level 4's hole (272: by the code not missing tiles; cause open). The author's decisions 87-90 (m6-design 1.33): 87 the map plays out or is cut by a held button, then the load over the frozen map, then the wipe, at a game's start too: BUILT (load.s; the old flow under LD_MAPEARLY), proved by the map chain on a1200f1 and a1200_060 and two game jobs (build/m7/opt/m32/m1_result.txt); 88 the hole by a PUAE reproduction; 89 the water's content measurement first; 90 D on by default in the product. The nine-hour run (the author's go 08:54, decisions 91-92; m6-design 1.34; build/m7/opt/m32/plan9h.md, p1.txt): decision 90 BUILT (m2.py: M7O_C1=5 in every playable build, --define M7O_C1OFF off; three byte proofs; run 26 15 of 15; long check m32d as c1d3, chk.sh in D's form, deferred 268 closed); decision 91's case (264) did not occur in five PUAE runs, so KEEP_UNITS stays a define; hw19 made (build/m7/hw19: mug_s34 / mug_s34t = KEEP_UNITS + D + decision 87; only the two disk 1s differ from hw18's); 269 MEASURED: the rats and the jet slow the stage-1 replays from 22-25 to 17-20 r/s on the minimum machine, explained by pieces and cache misses to +7 % / +2 % (no cost of their own; the miss cost is the lever: the tile cache decodes each tile 2.5-5.4 times over a replay, the decode 8-24 % of the front end); 271's content MEASURED: the autoscroll is in $41, the pier has camera parallax, a split at line 80 in $41 is the form to cost. NOT done: 272's PUAE reproduction, stage 4's recompose count, a forced test of 264's case. The continuation (the same evening): the caches' sizes are a small lever (269: both doubled about 3-6 % more renders a second); the hole (272) REPRODUCED in PUAE and its cause found (the fall frame's tiles $0CBB-$0CD0 are not in S4); the fix is APPLIED (tools/build/diskset.py: the fall frame in all seven stage units) and proved on the kept and the default set (the fall drawn whole in PUAE, run 26, the kept chain, the two-round game: build/m7/opt/m32/p4/fix4.txt); the first builds' failures were not a space problem but two side-by-side builds colliding in build/diskset_cache, and shrink() is now safe against that (own temporary files, atomic rename). hw20 made (build/m7/hw20: hw19 + the fix). The forced test of 264's case (a test-only planning delay, in a scratch copy): the case PASSES (11 suspended changes into a kept unit's restore in five runs), and one run found a separate defect (deferred 273): a unit change's exit clears the renderer's chain-end wake-up with the other requests (load.s:348); with D the picture then freezes and the next change hangs; the fix is APPLIED on the author's word (load.s: the exit keeps INTREQ bit 0) and proved (two bytes differ from the proven sets; run 26 on both sets, the forced runs 6 of 6, the kept chain, the two-round game, the long check m32w: build/m7/opt/m32/p6/fixw.txt); hw21 made (build/m7/hw21) in place of hw19 and hw20. The defect is not only the forced test's: hw20's own two-round game had hung at its first round's end with the same signature (m32/p6/gk22h.txt) and had been read as a pass (lp8k.py's verdict did not ask for the rounds' ends; it does now). KEEP_UNITS is ON by default (decision 91 BUILT, 2026-12-16, on the author's word: tools/build/m2.py's product profile adds it; --define KEEP_UNITSOFF: off): the default build is byte for byte hw21's set and the off build byte for byte the old default, run 26 whole (15 jobs, the judges now take kept sets: deferred 263, 267) is clean, long check m32x equals m32w (build/m7/opt/m32/p8/kdef.txt). Stage 4's redraws MEASURED on the pier (deferred 271): the minimum machine falls from 17-18 to 7 r/s while the camera moves (54 of 84 moving renders are full redraws), the 060 from 21-22 to 15; stage 1's plain scroll costs a third (24 to 15.5 r/s). A step of the two layers' offset costs about 11 frames more than two still renders on the minimum machine (4.4 on the 060): two whole copies, 333 cell blits and about 90 new FG / BG pairs composed on the CPU. The lift mode's form for X (the grid on the FG) would save an estimated third of it (the 060: over half) and put the planks exact under the fighters; the deck's split at line 80 is costed on paper (EST. 15-17 r/s 1P on the minimum instead of 20, the sea smooth, the hitch gone). Neither was built at that point (deferred 271; build/m7/opt/m32/p7/deck_cost.md). The unattended window after it (2026-12-16; the author: 'switch kept stages on by default, then set up the deck replay', then 'continue unattended for the next six hours: implement what you can'; m6-design 1.35): the deck replay exists (build/m7/opt/m32/p9/deck.py: a per-render sampler around the 1P live bot on a stage set). Level 4's two layers are BUILT as two switches in src/hal/pf.s, both OFF by default, default builds byte for byte unchanged: PF_XFG puts the playfield on the FG's grid for X (the lift mode's form): the deck's full redraws are gone (62 -> 0 in 133 s on the minimum machine, a sea step +7.2 frames instead of +14.2, 20.8 against 20.1 r/s; the 060 +2.3 instead of +5.5, 24.1 against 22.7 r/s), the pier's fall from 140 to 34 (a step +7.0 instead of +10.4 frames) and the planks stay exact under the fighters while the far layer steps; the lifts are unchanged. PF_XSUB=n gives the sea a finer step (the BG to the nearest n px on the FG's grid): the deck at 8 px 19.1 r/s on the minimum machine and 23.3 on the 060, at 4 px 16.6 and 20.9, at 2 px 10.4 and 18.6; every step recomposes about 127 cells, so the arcade's 1 px every 8 frames is out of reach this way. Room: 172 + 212 bytes of resident code (with both the product has 76 bytes free, the test set 8, the BANK_SKIP sets none). Proofs: run 26 whole clean on the PF_XFG set and on the 8-px set, five jobs good on the 4-px set, a seam check of the shifted sea (build/m7/opt/m32/p11/integ.txt, p15/integ2.txt, p12/seam_y4.txt). hw22 made (build/m7/hw22: the product set with PF_XFG, three test sets with the sea's step 16 / 8 / 4 px; only disk 1 of each differs from hw21's). A sighting put to the author (deferred 274): stages 5 and 6 redraw the whole playfield at a standstill whenever the colour allocator moves a tilemap palette to another bank (213 times in stage 6's first area in 20,587 frames on the minimum machine: 14.9 % of its time). 272's second character measured: player 2 falls with a frame of its own ($05DE-$05F1) that every unit holds: no change needed (build/m7/opt/m32/p13/res3.txt). A second sighting put to the author (deferred 275): enemies vanish during attacks whose frames the stage's unit lacks (the hooded soldier's punch on the pier, the hammer man's swing in stage 6: seen in two-player runs, the hammer man's also in one-player runs); a trial that closes the seven suspect gaps (185 tiles in S4, S6, S7) builds, fits and draws both figures, in the scratch copy only (build/m7/opt/m32/p13: mk_s4y.txt, res7.txt, gaps275.diff); all three disks' bytes would change. The closing long check (build/m7/opt/lead/m32y, the tree as it stands with both switches off) equals m32x line for line; the bench stays at 16.468 / 16.426 / 9.311 / 9.210 r/s. The author's answers (2026-12-16; decisions 93-97, m6-design 1.36) are BUILT and proved: 93 PF_XFG on in the product profile; 94 the sea's step 4 px (PF_XSUB=4 by default) and, on the test disks, switchable at any time with F1 / F2 / F3 = 4 / 8 / 16 px (a settings byte read at run time; no OPTIONS line: no room); 95 the seven tile gaps of deferred 275 in tools/build/diskset.py (the hooded soldier's punch and the hammer man's swing are drawn; ten sweep runs without a missing tile; every disk's bytes change); 96 deferred 274: a palette's bank move recomposes only the cells that use it (stage 6's first area on the minimum machine: 281 full redraws = 16 % of the time before, none now; an outside oracle reads about 500,000 cells a run without a stale bank, a control build is caught 56 times); 97 the wait inside a unit change (r_c1z) is bounded at 50 vertical blanks (forced proof: the limit fires and the run goes on through all six unit changes). Room: cpu_mmutest left the sound-set builds (deferred 276); free now: product 436, test 336, chain 384, game 360 bytes. Speed per stage with it all (1P bot, r/s, minimum machine / 68060; m6-design 1.36): stage 1 16.2 / 22.5; 2: 22.6 / 24.9, the glass lift 8.2 / 15.7; 3: the tube lift 8.1 / 15.5; 4: the pier 16.9 / 22.5, the deck at 4 px 17.4 / 22.6; 5: 18.1 / 22.6; 6: 15.2 / 19.4; 7: 31.2 / 33.6 (the bot idle there). Proofs: run 26 whole clean on s3_z2 and on s3_z3 (the final sets); The long check on the final tree (build/m7/opt/lead/m32z) equals m32y but for one item: reg_pftest_run failed in both configurations, because the playfield test's host model (tools/amiga/pftest.py) still predicted a full redraw at every pal2bank change; every frame of that test is pixel-exact (4,219 frames, none bad). The model now mirrors 274's rule (the moved palettes' cells composed again, kept columns outside the window dropped, the full redraw in lift mode) and the test passes with the HAL's and the model's counters equal (build/m7/opt/m32/p17/pft_run.log: RESULT PASS; PFS_INVAL 25, PFS_CELLS 112,885, PFS_MISS 11,108): a second, independent agreement on 274's cell set; the test's planted-fault mode was not rerun. Else as m32y: 205 of 205 dumps equal twice, accept-chip's build_play 1 as in every long check since m30c9, the working tree unchanged, bench 16.468 / 16.398 / 9.243 / 9.212 r/s (m32y: 16.468 / 16.426 / 9.311 / 9.210: within 0.8 %), playable free bytes chip 15,088 / fast 13,816. The long check again with the updated model (build/m7/opt/lead/m32z2): clean: no unexpected exit code in accept fast, accept-chip's known build_play 1, 205 of 205 dumps equal twice, the working tree unchanged; against m32y it differs in the playable free bytes (140 less: 274 and the bound), in three counts of the mutation controls (frames that still match a deliberately shifted reference; the right reference matches 26 of 26) and in the bench: 16.468 / 16.398 / 9.243 / 9.212 r/s against 16.468 / 16.426 / 9.311 / 9.210 (the 2P bench 3 is 0.7 % lower, bench 2 0.2 %; the byte-wise pal2bank compare accounts for about 0.1 % by count, the rest was not investigated). Two findings about the tools, not the game: the key probes lost presses because the emulator core wipes keyboard input in frames with the pad's fire button down (re-stated key-downs register 60 of 60); a forced run stalled because the capture tool read through a garbage pointer and the core answered with a bus error (the guarded copy p17/gwx2k_g.py completes it). hw23 MADE (build/m7/hw23: mug_s38 / mug_s38t; RUN_SHEET.md, hw23.txt): it replaces hw21 and hw22. HW23 RUN (2026-12-16, rec/hw/2026-12-16a/hw23.txt): ok except M1 (the load still cut the jingle's end) and X1 (the wipe under the character plates; the title logo's slide); S2: the sea's step by machine. BUILT AND PROVED after it (2026-12-17, decisions 98-101 and the logo; m6-design 1.37): the frozen picture's limit (r_wswap notes a chain's end itself when its done id is written and no wake-up came at 8 vertical blanks; a planted-fault run froze for good without it and recovered 460 of 460 drops with it); the sea's step by CPU (8 px on a 68020, 4 px above); an untouched map holds 60 frames more, so the jingle ends 13 frames before the load; the start screen's plates cleared when the attract takes over (the wipe closes over the wall). THE TITLE LOGO (hw23's X1 b, item 124): the arcade itself shows the whole logo below and above its place in alternate frames (READ at $001EC8, seen in MAME's single frames); the port's few pictures each caught one view; pf_bands (pf.s) now gives every picture both, in alternate 16-px columns, until they join. Run 26 whole on the final sets (m32/s3_z5): END clean (15 jobs); the long check: m32s2 (the tree before the bench guard; deferred 278): the fast acceptance passes whole (165 of 165 pictures MAME-exact); the chip acceptance has, beside its known build_play, the attract picture at VERTB 498, which lies in the logo's slide and shows the bands (164 of 165; with PF_BANDSOFF 165 of 165); the bench build was 72 bytes over, so PF_BANDS is left out of BENCH builds (the product's bytes unchanged) and the bench ran after it: 16.537 / 16.370 / 9.252 / 9.231 r/s (m32z2: 16.468 / 16.398 / 9.243 / 9.212). hw24 MADE (build/m7/hw24: mug_s39 / mug_s39t; only disk 1 differs from hw23's): it replaces hw23. Open, the author: the go for the animation-table study (decision 102: estimate 3 to 5M tokens, then 1.5 to 2.5M for the build); the logo's look after hw24's L1 (with it the acceptance's picture inside the slide, deferred 278: the chip acceptance reads 164 of 165 MAME-exact by design while the bands are on); the 68020's step if 8 px is not wanted. THE ANIMATION-TABLE STUDY (decision 102, 2026-12-17; m6-design 1.38, build/m7/opt/m32/p19/STUDY.md): the ROM's 116 metasprite records give every figure's whole frame set; no figure is missing whole; 93 to 507 tiles of frames a unit are still missing (the hammer man's spin, the soldier's rope slide, the final boss's walk without his gun, a player's dive, the jeep); a trial of the exact closure builds and fits every stage but stage 6 (2,528 bytes over the bank). Not built yet: the author's choice for stage 6. Decision 103: the logo's whole views in alternate frames as on MAME, to be looked at (the slide may stay out of the MAME comparison). LATER THE SAME DAY, BUILT (the author: 'leave the ninja's rope-slide frames out of stage 6 only - I'll see what happens on the other stages (is the ninja the character wearing a gi? of which colours?) go ahead in this session'; decision 104; m6-design 1.39): the closure by record in tools/build/diskset.py (every stage holds every frame of every figure its logs show; stage 6 without the hooded soldier's rope slide, 85 tiles; every stage fits its bank, stage 6 with 2,120 bytes left). THE LOGO, CORRECTED: the arcade has no bands (the author: 'no sorry, cancel that: the arcade game does not have striped pictures for the logo: they are slightly faded out, but they don't even slide in properly: checkMAME yourself or [a video link]. Can you reproduce an effect like that? If not let's just slide in one whole picture, say from above.'); MAME's frames hold the whole logo below and above its place in alternate frames, which the eye gets as two faded logos drifting together (build/m7/opt/m32/p19/mame_eye.png). The column form above is dropped; decision 106 is built: both whole views in each picture (pf.s pf_bands) in faded colours while they move (r_main.s r_fdq / r_fdb), 10 pictures on the 68060 model and 6 on the 68020 model, then the joined logo in full colour. Resident bytes free: product 120, test 32, chain 64, game 40. The long check's acceptances are built with PF_BANDSOFF (build/m7/opt/lead/chk2.sh; deferred 278). Run 26 whole on the final sets m32/s3_zb: END clean (15 jobs: the chain, the game and the plain run on the 68060 and 68020 models, the opt run, stages 2 / 4 / 5 / 7 on both models; every rc 0). The long check m32s3: rc 0; the fast acceptance PASS (86 jobs, 20 controls, 328 conditions); the chip acceptance with the known build_play alone (and the set's-ADF line that follows from it; 324 conditions hold); 165 of 165 pictures MAME-exact in both, 205 of 205 dumps equal; bench 16.537 / 16.370 / 9.252 / 9.231 r/s (unchanged); the tree the same before and after (13 files modified, diff sha 6bea92d4c6c2). hw25 (build/m7/hw25: mug_s40 / mug_s40t; all three disks new) replaces hw24. hw25's RESULTS (2026-12-18; rec/hw/2026-12-18a/hw25.txt; session 32 is committed, 8f2f7b9): B1 M2 M1 M3 A1 L1 S3 E3 X1 ok; N1 na (the author: 'never seen - can you show me the frame(s) and a stage where he appears like that on MAME?'). The logo's form is settled (L1 ok). Open from it: N1's question (where the rope slide plays is not known: deferred 275); the author's word that deferred 269's rats and hydrant jet were examples of every environment object, the chickens among them (only those two are measured: deferred 269); the tracked form of the logo-off acceptance (deferred 278). Next: the author's choice among the steps put to them on 2026-12-18; build/m7/opt/next_prompt_s33.md's list is the base.

**Session 34 (2026-12-19, lead alone; hw28 all ok, 0897def committed)**: decisions 115 (258 in PUAE only) and 116 (the 68060 ring study included) written (m6-design 1.43). Item 1, deferred 258: not reproduced on today's tree (build/m7/opt/m36: the weapon and freed-while-grabbable exits, 213 unplanted frees, 0 stale flags, links and item slots valid, no freeze; the bots stalled at $061's dining-room crate before the warehouse); P1's held-item slot $1728 found as the one game-data path into the port's SPRBUF / VSHADOW (no producer; watched). Next: the author's choice among 254, 257 / 280, 269, the 060 ring study.

Session 34, continued (the author: 'do them all', up to two agents at once): 254's last songs picked and built (decision 117); 257 and 280 found to be the arcade's own (closed); 269 measured per stage and per render (the chickens' and rats' dips: part cache misses, part the blitter phase; the author's question asked); 258 re-run to the warehouse (not reproduced); the 68060 ring study (r60), P1a (gate failed), P2 built and applied (decision 118); hw29 packaged (build/m7/hw29). proof7.txt: pftest ring rc 0: RESULT PASS; pftest rpt rc 0: RESULT PASS; pftest off rc 0: RESULT PASS; s35 20:15 END ok p t c g; run26 rc 0 20:47 END clean (15 jobs): chain 060 rc 0 ok, chain f1 rc 0 ok, game 060 rc 0 ok, game f1 rc 0 ok, plain 060 rc 0 ok, plain f1 rc 0 ok, opt rc 0 ok, stage 2 060 rc 0 ok, stage 4 060 rc 0 ok, stage 5 060 rc 0 ok, stage 7 060 rc 0 ok, stage 2 f1 rc 0 ok, stage 4 f1 rc 0 ok, stage 5 f1 rc 0 ok, stage 7 f1 rc 0 ok; chk rc 0 21:51 scen_sharc=0;s11acc_src=0;bench_buildrc=0;bench_emurc=0;ph_chip_onrc=0;ph_fast_onrc=0;accept_fastrc=0;accept_chiprc=1; working tree unchanged scenario/timing/bench SHA-1s: DIFFER: bench/mugbench.adf bench/mugbench_fast.adf chip/exac m2map.py --check: ok, 25 regions ({"checks": "ok", "regions": 25, "subregions": 25, "chip_ 

Session 34, later (the author: up to 3 hours unattended, one agent at a time): 241 PASS (two whole bot games on the product set to the ending); 245's ending held as MAME's, the wipe after a button press, matching the arcade's (MAME replayed to the recording's end); a new gap found: background tiles the recordings never showed (deferred 283, the author's word asked); 269's counters (the dips: part tile misses, part the blitter phase; the author's question asked); 234 (the WHDLoad path) stopped at its envelope before the slave: a WHDLoad install does not fit the minimum's fast RAM (964 against 640 KB; decision 51 to the author); the rest EST. 6M, the author decides.

Session 34, after midnight (2026-12-20; the author: decisions 119-123, up to three agents): 245 closed (123); WHDLoad on 2 MB of fast measured (wm1: 968 KB ExpMem starts with 723 KB free; 1 MB does not: 119); 234 continued (w234c: the WHDLoad version runs on the 060 from a hard drive, -4.5 % uncached / equal write-through; a copper fault after an OS switch on the 020, its fix written, not made: the author's word asked for the rest); 283 fixed by the ROM's level maps (121; sets s36).

Session 34, unattended night (2026-12-20; the author: decision 124, six hours unattended, one agent at a time): 234 done (w234d: the WHDLoad version in the tree, the install floppy with an LhA archive; the hard-drive install's minimum is an A1200 with 2 MB of fast RAM); the colour rule from fast RAM in the product (124; deferred 284: 9 of the 13 hw29 photos were the product without the rule, 3 the arcade's own, the coffee open); hw30 packaged (build/m7/hw30: mug_s46, mug_s46t, mug_s46w_inst; run 26 clean on s36rf, the WHDLoad smoke runs ok, chk m36c2 on the tree as usual). The still crate's speed drop studied (op1): a still object is redrawn whole whenever a figure overlaps its box; 'clipped redraws' (L1) built (op2) and proved exact on the Amiga (op2b); faster in every stage on both machines in PUAE, the vans +8-23 %, one stage 4 crate scene -8 % on the 060, +2.7 % frame time with the scene's crowding held equal (open); on by default in the tree (decision 125; --define SPR_L1OFF: off; deferred 269, docs/spr-renderer.md 4.3a). hw31 packaged (build/m7/hw31: mug_s47, mug_s47t, mug_s47w_inst = hw30 + L1; proof10.txt: run 26 clean on s37rf, the WHDLoad smoke runs, chk m37c1).

hw31 (the author, 2026-12-20): ok B1, C1 (the colour photos fixed), L1-L3 (clipped redraws: crates, vans, stage 4's crate, smaller dips), W1-W4, W6, W7, X1; NO C2 (level 6 slower with the colour rule when pick-ups land) and W5 (the WHDLoad loads: no caching, seconds of bars). The author's new points: m6-design 1.43's hw31 bullet.

Session 35 (2026-12-20, lead + one agent at a time; decisions 126-127, m6-design 1.44): four measurements, no fix built (decision 127): the colour rule at level 6's pick-ups costs only above 16 palettes on screen (-13 % on the 060, -17 % on the minimum there; 284), the bomb carrier's slowdown is a full sprite repaint at every palette-bank row change (285), level 5's vertical scroll redraws the whole playfield every render (about 12 r/s; 286), the stacked dwarves follow the arcade's rule (287, closed). Decision 126 built: the WHDLoad install converts the game's files once (MugConv) and a WHD load only copies (stage 1: 14.1 -> 1.2 s on the 060 with PRELOAD, 33.5 -> 2.3 s on a 68020 with 2 MB), the band only after half a second, the disks' files renamed '~' -> '.', the install worded and iconed like whdload.de's (234). Run 26 clean on the renamed sets, the long check m38c1 as m37c1. hw32 packaged (build/m7/hw32: mug_s48, mug_s48t, mug_s48w_inst). Pending: the boot picture with Layer (its connection), the levers (the author).

Session 36 (2026-12-21, lead + one agent; decisions 128-130, m6-design 1.45): lever 5 built and in (the colour rule's give-way result and FG / BG masks held while the on-screen set stands: on the A1200 + 1 MB about +21 % r/s above 16 palettes on screen, the 060 about the same; colour error unchanged, one rider pixel in one frame of the look run; --define R3G_EVERY: off; deferred 284); the docs of session 35's later work (the loading picture at boot, the WHDLoad icon, levers 2 and 3, lever 4 skipped, r3cf = deferred 288, the WHDLoad blink on the 2 MB minimum accepted); the cumulative checks on the final tree (the sets verify PASS, lever 5's accept PASS, run 26 15 of 15 clean, the long check m39c1 as m38c1 (its accept fast's one FAIL: the tree key, the Finder's arc/.DS_Store); the WHD build fitted again (src/hal/tl.s: the trackloader's floppy routines left out under WHD)); hw32 rebuilt under new names (mug_s49*: the picture, the icon, the hold, the levers). After hw32 (rec/hw/2026-12-21a): the WHDLoad game icon at 76 x 44 in 64 colours (W3: the 152 x 87 one did not show on Workbench 3.2.2.1) and the Install's copies checked; the install floppy rebuilt (mug_s50w_inst); B1 (the picture about 18 s after power-on with the TF1260): the Shrinkler unpack with Kickstart's caches, measured; then MUG.PIC packed with ZX0 on the author's go (deferred 289: the unpack 3.7 -> 0.1 s, the picture 4.4 s after power-on on the a1200f1 in PUAE, was 7.7); hw32b = mug_s50*. After hw32b (rec/hw/2026-12-21b: the picture 3 s after power-on, then 17 s to the bar): the boot's image unpack with Shrinkler's contexts on the loader's fast stack (deferred 290; PUAE, the program's start to the bar: 11.9 -> 3.6 s on the 060, 12.7 -> 8.7 s on the a1200f1, 12.2 -> 3.6 s under WHDLoad on the 060); the Install's choice Delete / Over / Cancel (W7); hw32c = mug_s51*. After hw32c: the WHDLoad picture hold removed (decision 131; the install floppy mug_s52w_inst); the A500 version parked until the repository is public and a first release is made, its sprite / tile engine developed on its own (decision 132).

Session 37 (2026-12-22, lead + one agent at a time; decisions 133-134, m6-design 1.46): the stage 6 knife measured (the colour rule's own give-way; pick-ups kept from giving way modelled and not built, decision 133); level 5's vertical scroll: the cheaper full redraw built and in (src/hal/pf.s; the descent on an A1200 + 1 MB 11.5 -> 14.9 r/s, the climb 7.6 -> 9.5; the look equal; --define PF_SCN1OFF: off; deferred 286); a unit's sound read in the bank fill's pipeline (src/hal/bank.s, hal.s, load.s; a floppy stage change 7-8 s shorter on an A1200 + 1 MB, 3.8-3.9 s on a 68060; --define LD_SNDSEROFF: off; deferred 240 (a)); the rats' and chickens' pinned tiles measured, not built (269 (c)); deferred.md regrouped into Part 1 To do and Part 2 Done. Checks: accept s37vs2 and s37ovl PASS, the long check m40c1 as m39c1, romguard OK. Not on hardware yet: the next run (hw33) after session 38's loose ends.

Session 38 (2026-12-22 / 23, lead + one agent at a time; decisions 135-137, m6-design 1.47): the loose ends: the bench's MFM decoder fixed (src/bench/mfm.s, deferred 229), the trackloader's failure paths proved in PUAE (230; the disk pull left for hw33), 231 closed unbuilt with LD_AUTO's three retries kept (decision 135), 265 measured and left open (decision 136), 228 / 262 / 278 settled; 163, 78, 190 and 189 (the chip acceptance passes again for the first time since 2026-12-05: m2.py's s1 store check, a lock on stores.py's scenario captures, m2accept's chip comparison); deferred.md's 'to check' items settled by a checking agent. The WHDLoad install's drawer and program renamed MugSmashers (decision 137; the Install and the start from the new drawer proved in PUAE). Run 26's chain check fitted to 240 (a)'s order (lt9t5.py: the next change replaces the sound area with Paula off; 15 of 15). Checks: romguard OK; the product payloads byte-equal to 2faf92c's; the long check m41c1 (bench as m40c1, s11acc 0 FAIL lines, accept fast PASS) and its chip acceptance again (s11m41c2chip PASS). After the author's answers (2026-12-23): 271 closed on PUAE's proof (decision 138); a missing disk now gets the insert prompt at once, at power-on and at a stage change (t230's sightings (b) / (c), decision 139: src/hal/load.s, --define LD_INSOFF the old code, byte-equal; PUAE-proved on both machines; run 26 15 of 15); s4acc's baseline refreshed (the S7 chain ok); the WHDLoad README states the memory for PRELOAD (+3 MB of fast RAM, EST.; the install floppy rebuilt as mug_s56w_inst). hw33 packed (build/m7/hw33: mug_s55, mug_s55t (disks 2-3 = mug_s53's), mug_s54w_inst): 286, 240 (a), the disk pull (E1, E2), 160, 191, the new WHDLoad names. hw33's results (rec/hw/2026-12-23a): all ok but P1 (the pause stops the music on the A1200; the author accepts it); 160, 191, 240 (a) and 286 closed; decision 139's prompt waits for the next run (hw33 ran the earlier disk 1s). Next: the release's preparation in its own session.

Session 39 (2026-12-23, lead + two agents, one at a time; decisions 140-149, m6-design 1.48): the release's preparation. The author's decisions: GPL-3.0-or-later (140); "Mug Smashers AGA" 0.9 (beta), the source only, a fresh public repository (141); NOTICE on disk 2 (142); no provenance claim in the public texts, the study moved to the gitignored private/ (143, 250 closed); the build from a fresh clone and the user's ROMs through a prepare step with ROM-free lists tracked and no MAME (144, deferred 291, session 40); the release disks and hw34 now, the prepare step after (145). Written: README.md, NOTICE, LICENSE, docs/README.md (deferred 3; 72 DONE). An open() trace of the product build and agent map40's map of its gitignored inputs (build/m7/opt/m40). The public checks: romguard over the whole tree OK, no ROM file in the history, no personal data. The release set build/m7/opt/m40/s57 and the install floppy w57; hw34's disks mug_s57* / mug_s57w_inst. docs/arcade-hardware.md (agent hwdoc): the arcade board in one page. Checks: the four sets verify PASS, disks 1 and 3 byte-equal to hw33's, disk 2 only NOTICE new; the install floppy's Install in PUAE checked ALL PASS; run 26 15 of 15; the long check m42c1 as m41c1 (every rc 0, the bench equal); romguard OK. After hw34 (rec/hw/2026-12-24a, the last hardware run: all ok but C1): 230 and 285 DONE; stage 1's second carrier's brief wrong colours accepted, with a README line (146); no year for the arcade game in the texts (147); hw34 W3's punch at a stage's start to PUAE in session 40 (148, deferred 292); the texts changed and the release set rebuilt as s58 / w58 (149). Checks (build/m7/opt/m40/lead/go39b.txt): the four sets verify PASS with bfit 9 fits and the same payloads as s57's (p 9f0c07fe...); every disk but disk 2 byte-equal to s57's; disk 2 differs only in NOTICE's content (no file moved, the FFS check clean, NOTICE = the tree's), the manifests only in disk 2's SHA-1; the install floppy w58 1,394 blocks free, its archive differing from w57's only in MugInst/README (= src/whd/README); romguard OK on every changed file.

Session 40 (2026-12-24, lead + one agent; decisions 150-152, m6-design 1.49): 292, the prepare step, version 0.9.1. 292 (hw34 W3) reproduced in PUAE: the author's right Alt key, released while WHDLoad had switched to the system for a read, stayed down into the stage (its key-up lost): src/hal/tl.s clears the keys' bitmap after each WHD call (WHD only; --define WHDKEYOFF the old code, byte-equal; decision 150: the joystick's fourth move at the moment of control left as designed). The version 0.9.1 (beta) (decision 151). The prepare step (291): tools/build/usage.txt (the tile lists), tools/sound/measured (the measured sound figures), tools/sound/s10port.py, tools/sound/roles.py, tools/prepare.sh, tools/build/release.sh; the sound manifest leaves out the tracked lists' copies (decision 152). Proof: a fresh tree with tools/setup.sh, the venv, the ROMs linked, prepare.sh and release.sh built the disks and the install floppy byte-equal to the release set build/m7/opt/m41/s59 / w59 (the payloads byte-equal to s58's, disk 2 only NOTICE; the Install in PUAE ALL PASS); romguard --all OK (the manifest takes the port's own disk images and memory dumps by SHA-1 only); the long check m43c1 as m42c1. README.md's build section final (deferred 3). The itch.io builder (293): feasibility analysed.

Session 41 (2026-12-24, lead alone; decisions 153-154, m6-design 1.50): the web builder's measuring step (deferred 293). Decision 153: no hardware check for 292's fix; the builder GO in its own repository, as a web page that builds in the visitor's browser. Measured (build/m7/opt/m42/measure41.md): vasm 2.0g (compilers.de's snapshot) builds the release byte-equal to s59 / w59; prepare.sh's Python under Pyodide 314.0.8 gives every file the release reads byte-equal (only songm's analysis cache differs, in a timestamp and the last digit of a few centroids); Shrinkler, ZX0 and ymrender compiled to WebAssembly with YoWASP's clang are byte-equal to the native tools; a browser build EST. about 10 min with 6 Web Workers (about 30 min serially), about 1 min the second time. The shell's draft outline: build/m7/opt/m42/web-builder-draft.md. Decision 154: tools/setup.sh builds vasm 2.0g from Volker Barthelmann's snapshot (proved from a fresh tree: the release byte-equal); the install icon to be rendered from the ROM, without MAME; the shell's repository under GPL-3.0-or-later.

Session 42 (2026-12-24, lead alone; m6-design 1.51): deferred 293's driver and icon. tools/bin on vasm 2.0g (`tools/setup.sh asm`; decision 154); the long check m44c1 as session 40's m43c1 (the 26 ADFs' SHA-1s, s11acc's log byte-equal, accept fast and chip 205 of 205 dumps, the bench figures). tools/build/driver.py: the release build's steps in Python, each a Python command with its own log (the ROM check, the sound chain, the manifest; m2.py, diskset build and verify, the install floppy, sha1.txt), the shell's work (mkdir, cp, md5, sha1, a JSON read, a grep, ymrender's compile, two vasm calls) as its own helpers; `driver.py steps` prints the list as JSON for the web builder's recipe; tools/prepare.sh, tools/build/release.sh and tools/build/mkwhd.sh its thin callers, README.md's commands unchanged. The install icon from the ROM: the attract's still title frame is two screen records of the program ROM (the wall 20 x 15 cells, the logo 19 x 11, column by column) and two of its palettes, found by a scripted search over the capture's frame; tools/build/whdicons.py renders it from the ROM by that map (numbers only), the four icons byte-equal to the capture's; `whdicons.py check` compares the two. Prepare's MAME capture step is gone: the build needs no MAME (README.md's build section, docs/toolchain.md). Proof: a fresh tree with a stand-in mame that fails, prepare 131 s and release 434 s through the driver: disks 1-3 and the install floppy byte-equal to s59 / w59, no MAME call. Next (293): the WebAssembly tools' pinned build script, then the shell in its own repository.

Session 42 continued (2026-12-24, lead alone; decision 155, m6-design 1.52): `tools/setup.sh wasm` builds Shrinkler, ZX0 and ymrender as WebAssembly with YoWASP's clang pinned by tools/wasm/package-lock.json (Shrinkler's banner date pinned to the epoch so its bytes do not depend on the day), checked against tools/wasm/SHA256SUMS; the working tree and a fresh tree build them identical, ZX0 and ymrender identical to session 41's proven binaries, and tools/wasm/check.py finds every output equal to the native tools' (Shrinkler and ZX0 on two release blobs, ymrender on 8 schedules). Decision 155: the shell's repository is rom-disk-builder, beside this one, its first part built in this session: the engine (core.mjs, the shim, WASI, vasm compiled in the worker), the site maker, the recipe's format and a Node test whose sample project builds byte-equal natively and through its site. Next (293): the page and its worker, then Mug Smashers' recipe.

Session 42 part 3 (2026-12-24, lead alone; m6-design 1.53): rom-disk-builder's page. index.html, app.js and worker.js are generic, filled from the recipe. The visitor's files are checked in the page by SHA-1, zip archives opened (inputs.mjs). Progress follows the steps' weights, and the outputs are downloads with their SHA-1s. vasm is compiled in its own worker and kept in the Cache API. The site carries its licence list (licenses/THIRD_PARTY.txt and the texts). A headless browser test ran the sample's site in Chrome 159 (two visits, the second with vasm from the browser's storage) and Firefox 162 (offline after Ready). Every output equalled the recipe's SHA-1, the lock's probe was refused, and no request went anywhere but the site. Next (293): Mug Smashers' recipe.

Session 43 (2026-12-24, lead alone; m6-design 1.54): Mug Smashers' recipe (deferred 293). tools/web/site.py writes the recipe from the tree (the set's 15 files from tools/roms.py, driver.py's prepare and release steps without ymrender's native compile, the three WebAssembly tools, stubs at the native tools' paths, numpy and Pillow, the outputs with README.md's SHA-1s, the tracked files but docs/ with the 68000 unpackers' sources) and builds rom-disk-builder's site from it. rom-disk-builder gained serial pools, /tmp for the tools, tree.files, --wheels, the page's progress (bytes loaded, vasm's compile, each step's tool calls, the time left), tests/run_site.mjs and test_browser.mjs --watch. The first Node run found the install floppy's game icon machine-dependent (tools/build/whdicons.py's median cut used numpy's unstable default sort): a stable sort now, the install floppy 591762de..., the game disks unchanged. The install is also written as a plain LhA archive, OUT/MugSmashers_inst.lha (19688881...), by the release and the site (the author). Proof: a native release (disks 1-3 = s59, the archive = the floppy's), the site in Node (1,705 s) and in headless Chrome 159 (Ready 22.8 s, the build 1,447 s): all five outputs identical, no request but to the site.

Session 44 (2026-12-24, lead alone; decision 156, m6-design 1.55): version 0.9.2 (beta), after session 43's fix of the install icon's sort (NOTICE, README.md, src/whd/README, the WHDLoad splash). The release set build/m7/opt/m46/r61: disks 1 and 3 unchanged, disk 2 1a34b27e... (NOTICE), the install floppy 908d01f4..., its LhA archive f79cf185...; README.md's SHA-1s.

The web builder's worker pool (m6-design 1.56): rom-disk-builder runs a pool's calls to the tools a recipe marks
`pool` in parallel workers (the step in passes; no SharedArrayBuffer); tools/web/site.py marks Shrinkler and ZX0,
diskset.py's shrink() removes its temporary input in a `finally`. Mug Smashers' release through the site with 5
workers, every output identical to 0.9.2's: Node 1,078 s (was 1,705 s), headless Chrome 705 s (was 1,447 s), on a
machine loaded by other work.

The build's work kept between visits and Firefox on the site (m6-design 1.57): rom-disk-builder's recipe field
`persist`; tools/web/site.py keeps diskset's and m2's caches. Every output identical to 0.9.2's on every run; a
second build with the kept work: Node 264 s (the first 949 s), headless Chrome 368 s (908 s), Firefox 162 478 s
(896 s). Short of the 1-2 min EST.: the sound chain and the loading picture's ZX0 run again, and the sound
layout's blobs are rebuilt (their cache key changes with every build in the browser: the open question).
Session 45 (2026-12-25, lead + two agents; m6-design 1.58): a second build's own work kept by content (deferred
293). songm's channel renders (its key now by the events' content, not their mtime: the sound layout's key no longer
changes between builds), instr's samples (tools/build/stepcache.py, new) and the loading picture's ZX0 pack are kept,
also in the web builder's browser storage. Native release: README.md's SHA-1s. Through the site: a second build 62 s
in Node (264 s before) and 38 s in headless Chrome (368 s), every output identical, the kept work the same on the
third visit. The publication next: GitHub Pages from a site-only repository (the author's choice).
Session 46 (2026-12-25, lead alone; m6-design 1.59): the web disk builder's publication prepared (deferred 293).
The author approved the drafts: the site's repository kurtz988am/mugsmash-ami-builder on GitHub Pages, the page's
text with links under it (rom-disk-builder's new about.links), README.md's link to the page. rom-disk-builder's
browser test now also checks a published site (--url). The site from this tree, on a loaded machine: Node 1,060 s
then 85 s, headless Chrome 645 s then 51 s, Firefox 879 s then 36 s, every output identical. Next: the author's
commits and pushes (build/m7/opt/m48/publish46.md), then the live check. Published the same day (deferred 293
DONE): https://kurtz988am.github.io/mugsmash-ami-builder/ (kurtz988am/mugsmash-ami-builder), with the public
repository's catch-up commit; the live site checked in headless Chrome (583 s, then 36 s) and Firefox (1,158 s on a
loaded machine, then 53 s), its files identical to the folder's, every output identical.
Session 47 (2026-12-25, lead alone; m6-design 1.60): decision 157 (the A500 version stays parked: the AGA version's
feedback first) and decision 158 (262, then 265's fix). The g measuring set's miss log keeps its entries in the game
work RAM's tail (g's room 56 -> 408 bytes; the other sets byte-identical). The palette allocator counts the columns
pf_prepare will show (session 38's patch, first built here): on stage 4 no shown column is left uncounted (before:
up to 616 renders an area); +132 resident bytes; long check m49c1 (205 of 205 dumps equal, 165 of 165 MAME-exact in both profiles; the bench within 1 % of m44c1).
Session 47 continued (2026-12-25, lead alone; m6-design 1.61): decision 159 (265's probe on the 68060 and in 2P,
then 0.9.3). On the 68060 the new window leaves no shown column uncounted (the old one: up to 303 renders an
area); 2P not probed (the in-game P2 bot needs the CEIL build). 0.9.3 (beta) = 0.9.2 + 265's fix: d1 and d2 new
(d2 only its NOTICE's version), d3 0.9.2's; README.md's SHA-1s; the site from the tree in Node, Chrome (529 s,
then 28 s) and Firefox (618 s, then 41 s), every output identical. Next: the author's commit and publication
(build/m7/opt/m49/publish47.md), then the live check.
