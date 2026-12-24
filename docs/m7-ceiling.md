# M7 groundwork: the ceiling study's plan for the stock A1200

Status: built 2026-12-07; first hardware run 2026-12-07a (disk 1 read, the pages of disks 2 and 3 failed and are fixed); the rerun of disks 2 and 3 pending (build/m7/hw2/runsheet.md). Plan by agent c7p1, 2026-12-07. Decided (the author, 2026-12-07): the study comes first, before M6; the
oracles and the measuring disk are built (O9 not asked for). Sections 0-4 are the plan as written before the build; section 5 is the disk as built. Proposals are marked (proposal):
the author decides. Labels: MEASURED (a quoted run), READ (file:line), HRM (Amiga hardware knowledge, not
checked here), EST. (with its model).

## 0. The question

Can a stock A1200 (68EC020 at 14 MHz, 2 MB chip RAM, no fast RAM) reach the bar, 11 renders per second with two
players (STATUS.md "Target directions", line 120-124), at all? A CEILING study answers it before M7's full work.
It profiles the stock 2P frame, then measures "oracle" variants that each skip or idealise one cost. The runs are
on the REAL stock machine: PUAE overstates it (scripted 1P 16.7 / 2P 19.4 r/s in PUAE against 10.6 / 5.9-9.2 on
the real machine; build/perf/m5b/m6m7_options.md point 1). The TF1260 is out, so the stock runs cost no board swap.
The one AGA release adapts to the hardware, so the study also says what fast RAM buys (part 2, oracle O9).

Where it stands (REAL HARDWARE): 2P 5.89 / 5.88 r/s with the game's colours on the bench (bench.md 9.13), 6.47 /
6.41 with the debug palette (bench.md 9.11, disk C5); 8.3-9.2 hand-played (2026-12-06a, m6m7_options.md line 9);
1P 10.6-10.7.

## 1. The 2P profile: where a stock 2P render's time goes

### 1.1 The budget today and at the bar

One PAL frame is about 70,940 CCK (HRM: 227 CCK a line x 312.5 lines); 50 frames a second, so about 3.55M CCK a
second. The game's logic runs one tick per 50 Hz frame (READ: docs/feasibility.md:93). All figures are the stock
A1200's, REAL HARDWARE, debug palette, scenario duo1_stage1 (run 3 = sequential, run 4 = overlap).

| Item | Today (run 3) | Source | At 11 r/s (EST.) |
|---|---|---|---|
| Render period | 548k CCK (6.47 r/s) | MEASURED, bench.md 9.11 (C5, 1421) | 322k CCK |
| Front end (snap, group, plan, cache, decode...) | 270k CCK a render (49 %) | MEASURED, bench.md:1346 | must shrink, see below |
| Game logic | 19.9k CCK a tick (run 4: 25.4k); 28-36 % of the CPU | MEASURED, bench.md 9.3 table (build 282859) | same per tick: 90-116k a render |
| Sound (tick) | 2.8-2.9 % of the CPU (games), 2.3 % (demo) | MEASURED in PUAE a1200, m5-design 18.8 | about 9k a render |
| Blitter phase, waits, VERTB, rest | about 124k CCK a render (23 %) | EST.: 548k - 270k - 7.7 ticks x 19.9k | must shrink |

The model (EST.): logic and sound cost a fixed share of each second; the render gets the rest. At 11 r/s a render
has 322k CCK; logic (4.5 ticks) and sound take 99-125k; the front end and the blitter phase must fit in about
197-223k, against about 394k today: a cut of 43-50 % of the render's own cost. The colours (M3_DEBUGPAL = 0) cost
a further 6.7-8.3 % of r/s on the real machine (bench.md 9.13; m3-design 9.2), so the true gap is larger.

Also READ (bench.md 9.11, 1400-1424): PUAE under-counts the real front end by 1.40-1.42 in every phase (the 020's
cached register code and its chip-RAM data moves); the blitter phase and the tick match (0.97-1.02). So PUAE's
percent gains carry over, its absolute r/s do not.

### 1.2 What the plan must count on the real machine

| Cost | Counted today? | How (proposal where new) |
|---|---|---|
| Front end, by phase | yes, bench disks (R_PHASES, record 1: snap, group, plan, cache, dec, mcomp, em23, em5) | the playable build has no phase counters: add a whole-render counter pair like M5's snd_mt0 / snd_mt1 (proposal) |
| Blitter phase (queue run, waits on the blitter) | yes, bench (blitter phase CCK) | same counters around the blit queue's wait (proposal) |
| Game logic per tick | yes, bench (logic CCK per tick) | a tick counter pair in the playable build (proposal) |
| Sound | yes, M5's whole-tick counters (src/hal/sndmeas.s, SND_MEAS) | kept as is |
| Chip-bus contention (display DMA, blitter against CPU) | not split | inferred from the oracles' differences (part 2), not counted directly |
| Renders, frames, render histogram (1 / 2 / 3 / 4+ frames) | yes, SND_MEAS records DEMO / 1P / 2P | kept as is |

The method that removes run noise: scripted games diverge (deferred.md 156: sd 0.8-2.9 r/s over 10 input shifts,
2-6 % of r/s; a layout change alone moved 2P by 3.4 %). The attract's demo record repeats within 0.14 % between
passes (m5-design 18.8). So every oracle is compared on the DEMO record first, under the same pass; 1P / 2P
records are the second, noisier check (several games each, the mean reported with its spread). The demo is not a
2P scene: whether it loads the render like a 2P game is open (it must be checked against a 2P record's histogram).

## 2. The oracle variants

Each oracle removes or idealises ONE cost and is measured against the same build with the oracle off, on the
same record. An oracle's picture may be wrong (missing sprites, garbage): it bounds speed, it is not playable.
"Run-time" means a value on the measuring page (like M5's MEASURE row), read once per render, so that one disk
holds them all; the products stay byte-identical (every line under a build flag). All rows are (proposal) unless
marked existing.

| # | Oracle | What it removes or idealises | How it is built | What it bounds | Figure so far | Run-time? |
|---|---|---|---|---|---|---|
| O0 | baseline | nothing (game colours, R_OVERLAP = 1 as the playable build) | the measuring build | the reference | 2P 5.89 r/s bench (bench.md 9.13) | - |
| O1 | sound OFF / TICK | the sound tick (OFF: timer B stopped; TICK: the tick returns at once) | existing: SND_MEAS MODE word | sound's share | PUAE a1200 demo: SOUND -1.0 to -1.1 % r/s against OFF (MEASURED, m5-design 18.8) | yes, existing |
| O2 | CPU burn 5 / 10 / 20 % | adds a known CPU load (the slope test, the reverse oracle) | existing: SND_BURN, BR_PCT | how CPU-bound a render is: r/s lost per 1 % of the CPU | PUAE a1200 demo 0.5 % r/s per 1 % CPU up to 10 %; games 0.9-1.3 (MEASURED, m5-design 18.8) | yes, existing |
| O3 | logic alone | the render: no front end, no blits; the logic and sound run at 50 Hz | new word tested at the render loop's top: the loop idles to the next VERTB | the floor: the logic + sound share of the CPU, so the r/s left to the render | logic 28-36 % of the CPU (EST. from bench.md 9.3's CCK per tick) | yes |
| O4 | sprites off | the object path: sprite planning, drawing, its blits | new word: the sprite list taken as empty in the front end | the sprites' share (front end and blitter) | not found | yes |
| O5 | background off | the playfield path: tile cache, decode, background blits | new word: the playfield taken as unchanged (no tile misses) | the background's share | a tile miss = 0.46 % of the 2P render period; 32.3 misses a render = about 15 % (MEASURED ratio, bench.md 9.11); decode = 30.2 % of the 2P front end | yes |
| O6 | no blits | the blitter's work: the queue is built but never started; the CPU runs on alone | new word: the blit queue's start skipped, its waits pass | the blitter and chip-bus share; the CPU-only timing | not found | yes |
| O7 | perfect planner | the plan phase (and group, snap) at zero cost | arithmetic, not a build: subtract the plan phases measured by the render counters (part 1.2) | what a perfect planner could give | plan, group, snap: per-phase CCK in bench.md 9.11's record 1 (ratios only read here) | n/a |
| O8 | debug palette | the colours' cost | existing: M3_DEBUGPAL = 1 | the colours | -6.7 to -8.3 % r/s on the real machine (bench.md 9.13) | no: separate build |
| O9 | 6 planes | 2 bitplanes of display DMA and of every blit | m3-design S6a (held S5); a separate build: the bitmaps, the copper and the blits change | a planes cut | sure gain 2-3 % of a 2P render (m3-design 9.2, section 7) | no: separate build |
| O10 | fast RAM | chip-RAM data and code fetches of the HAL and work RAM | existing: the fast profile (fast.adf, FASTPROF); a1200f1 in PUAE (020 plus fast RAM) | what the adaptive release gains with fast RAM on an 020 | not measured on a real 020 with fast RAM (the author's fast machine is the TF1260, a 060) | no: the other path |

Notes.
- O3, O4, O5, O6 can share one new run-time word with values 0-4, beside SND_MEAS's MODE (proposal: a CEIL row).
  The test costs a few CCK a render; the build is the measuring build only.
- Bank sharing (m3-design 9.2, P2) is a colour fix, not a speed lever: it is not an oracle.
- O10 on the stock machine needs a trapdoor fast-RAM card the author may not have (not found): otherwise PUAE
  a1200 against a1200f1 gives the percent gain (PUAE's percent gains carry over, bench.md 9.11), labelled EST.
- The oracles do not add up exactly: O4 and O5 share the blitter and the bus. The sum of their gains is an upper
  bound; O6 and O3 bound the two sides (blitter, CPU) from outside.

## 3. The stock measuring disk and the gate

### 3.1 The disk (proposal)

| Item | Plan |
|---|---|
| Build | the PLAYABLE chip build (content s1, game colours) under one new flag, as M5's SND_MEAS; never a bench, scenario or timing ADF (BUILD RULE, m4-design 12.4); the products and scen_sha's ADFs stay byte-identical |
| Kept from M5 | SND_MEAS (MODE, the records DEMO / 1P / 2P, the render histogram, the FIGURES page) and SND_BURN |
| Added | the CEIL row (O3-O6: OFF / LOGIC / NOSPR / NOBG / NOBLIT); counter pairs around the front end, the blit wait and the tick, summed per record; the FIGURES page gains their means (% of the time, CCK a render) |
| Separate disks | O8 (debug palette) and O9 (6 planes), only if the author wants them measured beside the oracles: each one more floppy |
| Machine | the stock A1200 only (no board swap); one floppy; results leave by photograph of the FIGURES page (data leaves the A1200 only by floppy) |

### 3.2 The run sheet's outline (EST. times)

| Step | What | About |
|---|---|---|
| 1 | boot, check the page's title and the build id | 2 min |
| 2 | the demo record: CEIL OFF, then each of LOGIC / NOSPR / NOBG / NOBLIT; two passes each (a pass is about 71 s: 3,555-3,570 frames); photograph FIGURES after each pair | 15-20 min |
| 3 | the demo record under MEASURE OFF and BURN 10 (O1, O2's slope) with CEIL OFF | 5 min |
| 4 | 2P games, the author and the bot: three short games at CEIL OFF, three at the oracle the demo shows largest; photograph each | 20-30 min |
| 5 | 1P: one game at CEIL OFF (the reference to bench.md's 10.6) | 5 min |
| In all | | about 50-60 min, one session |

### 3.3 How the result decides the gate (proposal: the author fixes the numbers before the run)

- From the run: the 2P rate at CEIL OFF (R0), and each oracle's rate (Rk). An oracle's saving is the render time
  it frees: 1/R0 - 1/Rk seconds a render. O3 gives the floor: the share of the second the render never gets.
- The ceiling: R0 with the sum of the PLAUSIBLE savings applied. Plausible = each oracle's saving times a
  fraction the author fixes in advance (proposal: 1.0 for O8 / O9, real options that exist; 0.3-0.5 for O4-O6, what
  an optimisation of that path could realistically take; O7 from the counters).
- The gate: ceiling < 11 r/s in 2P: fast RAM is required (the size: m6-design 1.7's table). Ceiling >= 11 r/s:
  M7's full work goes ahead on the stock machine, in the order of the largest savings.
- From part 1.1 (EST.): the render's own cost must fall by 43-50 % (more with the colours). If O4 + O5 + O6
  together free less than that even at a fraction of 1.0, the answer is no without further measurement.

- **Decided (the author, 2026-12-07):** the fractions as proposed: 1.0 for O8 and O9; 0.3 and 0.5 for O4-O6 (the
  ceiling computed at both: a low and a high bound); O7 from the counters. O10: the author has no fast-RAM-only card
  for the 020, so O10 stays PUAE's (EST.). O9 (6 planes) is built and joins the run, O8 too ("we have to squeeze just
  about everything at this stage").

## 4. Cost (EST.) and what stays open

- Cost (EST., model: M5 B7's measuring build and its proofs, agents 40.8M, the lead about 21M, m5-design 18.8):
  the CEIL row and the counters reuse SND_MEAS's page and records, so about the same or less: 30-50M for the
  build and its PUAE proofs (the products byte-identical, the oracles' r/s against PUAE a1200), plus about 15-30M
  if O9 (6 planes) is built. The author's run: one session of about an hour.
- Open: whether the demo record loads the render like a 2P game (part 1.2); whether the author has a fast-RAM
  card for an 020 (O10); the fractions of 3.3 (the author's); whether O6's "no blits" keeps the CPU path
  unchanged (the blit waits may hide CPU work: to be checked when built); the plan's per-phase figures for 2P on
  hardware were read only as ratios here (bench.md 9.11 record 1): their CCK are in rec/hw/2026-11-25d, not read.

## 5. Built (2026-12-07)

### 5.1 The disk
- build/m7/hw/1_M7_ceil_chip.adf, SHA-1 f2d44ac3936bde149790f5f2acec45d6da991c51 (= build/m7/c7b4/chip_c.adf): the
  playable CHIP build, content s1, game colours, M5's SND_MEAS plus the new flag CEIL; resident free 9144 bytes.
  Stock A1200 only (no fast RAM needed); one floppy (READ build/perf/m7c/lead/facts.md).
- Every new line is inside `ifd CEIL` in src/hal/{sndmeas,hal,r_main,blit,spr,pf}.s (337 added, 1 changed under
  ifd/else). Without the flag the products (chip d016efc9, fast 9e8b5778, fast_diag 8b23ca3c) and M5's measuring
  builds (chip_m a655cd15, fast_m beaa14cd, fast_b cb95dfd1) rebuild byte-identical (MEASURED:
  build/perf/m7c/lead/prove.sh "prove: ok 6/6"); scen_sha ok (26 ADFs), m2map 25 regions, playable free chip 16304 /
  fast 14464.
- Disk 2 = O8: build/m7/hw/2_M7_ceil_o8_debugpal.adf, SHA-1 8165fc627534f6cc94416eb1ad9f32ebb779c424: disk 1's
  build with M3_DEBUGPAL=1 (the debug palette, an existing flag).
- Disk 3 = O9: build/m7/hw/3_M7_ceil_o9_6planes.adf, SHA-1 d9bbbc77454803387a1ce6c89f154e9171844f7d: disk 1's build
  plus `--define CEIL_P6`. Without CEIL_P6 every other build is unchanged (prove.sh 6/6; disk 1 rebuilt identical).

### 5.2 The CEIL row and the pages
- SOUND page (attract -> fire -> OPTIONS -> SOUND): a 6th value line CEIL after MEASURE and BURN: OFF / LOGIC /
  NOSPR / NOBG / NOBLIT (0-4), left / right. It applies at once, but the oracles act only OUTSIDE the menu (the pages
  always draw normally; entering or leaving the menu redraws once).
- SOUND -> FIGURES (M5's page, plus C = the CEIL digit, "+" when it changed inside the record) -> fire -> CEILING
  (new: per record CEIL, R/S, RNDS, FE K / BL K (front end and blitter phase, thousand CCK a render), LG K (logic,
  thousand CCK a tick), FE T / BL T / LG T (% of the record's time)) -> fire -> SOUND.
- The records are M5's (DEMO, 1P, 2P). A record's sums wrap after 20 minutes of one window: keep each game shorter.

### 5.3 The oracles as built, against section 2's table
- O3 = LOGIC (1): r_render returns at once; the picture freezes; logic and sound at 50 Hz. Games are blind under it:
  DEMO only (a 2P record under it shows 0-1 renders).
- O4 = NOSPR (2): the object list is emptied after the snapshot (no fighters, no effects); the background draws.
- O5 = NOBG (3): no tile-cache misses (no new cells; the backdrop may go black / stale); objects draw.
- O6 = NOBLIT (4): not "the start skipped" as planned: each blit round starts at its tail (the done tag and the copper
  swap still run), so no blits; the CPU still builds every blit. No hang possible (READ, c7v1 claims 2, 5).
- O1, O2: M5's existing rows, unchanged. O7: arithmetic, as planned.
- O8 = disk 2: the debug palette (already measured on hardware: -6.7 to -8.3 %, bench.md 9.13).
- O9 = disk 3: the 8-plane interleaved bitmaps kept, BPLCON0 6 planes, the copy / cell / object blits cut to 6/8
  (`ifd CEIL_P6`: m2api.i 2, blit.s 16, pf.s 1). In the OPTIONS menu 8 planes and whole cells (pages readable); the
  main menu shows stripes; in play wrong colours, trails, stale stripes: expected. A PUAE hang (stale blitter-pointer
  span) fixed; c9v1 found no hang, crash or corruption path (claims 1-5 CONFIRMED). The CEIL oracles work on it too.
- Not built: O10 on the real machine (the author has no fast-RAM-only card: O10 stays PUAE's, EST.). The fast ceiling build does not fit (payload 780 bytes past $1C0000; relocation
  table 650 > 640 bytes), so O10 was measured in PUAE on M5's fast_m.adf instead.

### 5.4 The PUAE campaign (MEASURED in PUAE a1200; ratios only)
build/perf/m7c/lead/camp2.sh; chip_c.adf on a1200; summary build/m7/c7b3/camp/summary.tsv; 36 runs, all ok. 2P =
three input shifts (0, 37, 91).

| CEIL (2P) | r/s | x OFF | saving ms a render | FE k CCK/r | BL k CCK/r | LG k CCK/tick | FE % | BL % | LG % |
|---|---|---|---|---|---|---|---|---|---|
| OFF | 23.41 (sd 0.08) | 1.00 | 0.0 | 75.1 | 45.5 | 22.1 | 49.5 | 30.0 | 28.2 |
| LOGIC | 0.00 | - | - | 0 | 0 | 17.0 | 0 | 0 | 22.3 |
| NOSPR | 45.40 (sd 0.01) | 1.94 | 20.7 | 42.8 | 13.5 | 18.2 | 54.6 | 17.2 | 23.2 |
| NOBG | 24.00 (sd 0.02) | 1.03 | 1.0 | 72.9 | 44.6 | 21.7 | 49.3 | 30.1 | 27.8 |
| NOBLIT | 33.87 (sd 0.21) | 1.45 | 13.2 | 72.8 | 19.9 | 18.8 | 69.5 | 19.1 | 23.7 |
| O10 fast_m a1200f1 | 30.59 | 1.31 | 10.0 | (no counters) | | | | | |

DEMO (two identical passes each): OFF 37.18 r/s; NOSPR 47.98 (x1.29); NOBG 37.96 (x1.02); NOBLIT 43.37 (x1.17);
O10 40.70 (x1.09); LOGIC: logic 8.4 % of the time.

Disks 2 and 3 against disk 1 (PUAE a1200): O8 DEMO 37.98 (+2.2 %), 2P 24.94 (+6.5 %). O9 DEMO 39.36 (+5.9 %); 2P
27.79 / 27.88 / 27.88 at shifts 0 / 37 / 91 (+18 to +20 % on 23.51 / 23.41 / 23.32); 2P NOSPR 47.03 (disk 1 45.39),
NOBLIT 36.50 (34.16). O9 is far above m3-design's 2-3 % estimate: less display DMA also speeds the front end and the
logic; the real machine decides.

Caveats: PUAE overstates the stock machine 3-4x (2P 23.4 r/s here; real 5.9 bench, 8.3-9.2 hand-played): EST.
transfer of the ratios. NOSPR hits PUAE's 50 r/s cap in the DEMO (understated there). O10's fast_m plays the fast
sound set (music + effects) where chip_c plays effects only (music ~1 % r/s, m5-design 18.8).

### 5.5 Findings that change the plan
- The DEMO is NOT a 2P-like load (NOSPR x1.29 there against x1.94 in 2P; fewer objects): this answers 1.2's open
  question, in PUAE. The run sheet's 2P games carry the weight; the DEMO is a cross-check.
- 2's "decode = 30.2 % of the 2P front end" is spr_decode (objects): it belongs to NOSPR (O4), not to NOBG (O5)
  (c7f1).
- NOBG moves little because stage 1's records change little background; a scroll-heavy later stage may differ.
- 4's open point on O6: the CPU still builds every blit under NOBLIT, so its CPU path is unchanged by construction.

### 5.6 The run and what stays open
- The run sheet: build/m7/hw/runsheet.md (stock A1200, TF1260 OUT; three floppies: disk 1 steps 1-5, disk 3 (O9)
  step 6: DEMO + two 2P games, disk 2 (O8) step 7: DEMO + one 2P game; about 80 min, EST.).
- The gate's fractions, decided by the author 2026-12-07: 1.0 for O8 / O9, 0.3 and 0.5 for O4-O6 (two bounds), O7
  from the counters (3.3; deferred 171 closed). Other open items: docs/deferred.md 167-172.

### 5.7 The first hardware run and the page fixes (2026-12-07)
- The run (rec/hw/2026-12-07a; stock A1200, TF1260 out; build/m7/hw/runsheet.md): every check ok, no hang. Disk 1
  (28 photos) readable; R/S = 50 x (1F+2F+3F+4F+) / FRAMES checks each record (READ, the two checked so far: 2_off_fig
  DEMO 31.86, 4_off_fig 2P 9.28); analysed in section 6. Disk 2 (O8): the pages unreadable even in full-resolution crops. Disk 3
  (O9): the pages corrupted (stripes through every text row, stale attract text, the 2P pages destroyed); the
  author saw disk 3 run faster in play (by eye; no figure survived).
- Why (e1, MEASURED in PUAE a1200, both buffers): disk 2's page text is colours 16-31 (bank 1), the wall bank 0
  with the same pens; the debug palette ($RGF, R = bank) makes them differ by 1/15 red. Disk 3: in OPTIONS three
  cuts stayed active: (a) bq_copy8 / bq_copy8n drew the first 75 % of the lines; (b) the objects (the page text)
  drew planes 0-5 only; (c) the wall's cells kept the rows the cut never drew. PUAE shows never-drawn rows black,
  the A1200 old chip RAM; c9b1's PUAE page check had passed a white, striped page.
- The fixes (c9b2): O9, inside `ifd CEIL_P6`: while FL_MS = 2 (OPTIONS) no cut in the copies and the objects;
  entering OPTIONS redraws everything (PFV_INVAL, spr_oc_reset). O8, inside `ifd CEIL` and `ifne M3_DEBUGPAL`:
  while FL_MS = 2 the CPU writes COLOR16-31 yellow (pen 3 black), the debug values back on leaving.
- Proofs (MEASURED): prove.sh ok 6/6; scen_sha.sh ok (26 ADFs), 25 regions, chip 16304 / fast 14464 b free; disk
  1 rebuilds identical (f2d44ac3); O8's change left disk 3 identical, O9's left disk 2 identical.
- PUAE (MEASURED, c9b2 / c9v2): pages clean in 4 consecutive frames; disk 3's text yellow as disk 1's; disk 2's
  digits yellow. r/s new against old: O9 DEMO 0.00 %, 2P +0.14 %, a DEMO after three OPTIONS visits -0.23 %; O8
  DEMO -0.53 to +1.69 % by flow (noise from moved code; the old disk itself moves 37.26-37.98), 2P +/-0.12 %.
- c9v2 (independent, READ + PUAE): claims confirmed, no hang / crash / corruption path. EST. costs outside OPTIONS:
  O9 about 3.5k cycles a render (about 0.2 % of a stock 2P render: O9's gain reads that much low), O8 about 25
  cycles. Open, cosmetic: the redefine screen (FL_MS 5) on disk 3 still cut (deferred 174).
- Lesson: a phone photo exposes about 1/30 s and blends both buffers; page checks now take 4 consecutive frames
  and compare them with disk 1's page.
- The new disks (build/m7/hw2/sha1.txt): disk 1 the same (f2d44ac3), 2_M7_ceil_o8_pages.adf (96caeb2a),
  3_M7_ceil_o9_pages.adf (aee22b15). The rerun (build/m7/hw2/runsheet.md, about 40 min, EST.): R1 disk 1 one 2P
  game (the same-day reference), R2 disk 3 DEMO + two 2P games, R3 disk 2 DEMO + one 2P game.

## 6. The hardware results and the gate (2026-12-07, session 7)

### 6.1 The runs and the transcription
- The runs: rec/hw/2026-12-07a (run 1: disk 1, steps C4-C17) and rec/hw/2026-12-07b (run 2, the rerun of 5.7: D1 disk
  1, D3-D5 disk 3 (O9), D7-D8 disk 2 (O8)); 20 steps, 40 photos (READ build/perf/m7c2/recon.md).
- Two independent transcriptions (m7t1, m7t2; m7t2 did not see m7t1's work): MEASURED `check.py diff`: 140 rows each,
  0 differences. The four checks: A (R/S = 50 x histogram / FRAMES), B (R/S = 50 x RNDS / FRAMES within 2 renders;
  FIGURES R/S = CEILING R/S), C (C = CEIL = the step's value), and the D flag; all pass on the 20 steps.
- The D flag: a new, shorter DEMO record (32.78 r/s, FRAMES 3221) was made between C11 and C12 (after BURN back to
  0); it stays the same C12-C17 and is not used (a partial pass).
- Deferred 175: D3 measured O9 (36.19 r/s, FE K 64.8, BL K 20.1, against disk 1's DEMO 31.86 / 32.37), not page mode.
- The data: build/perf/m7c2/hw.tsv; the figures: build/perf/m7c2/m7a/gate.py (output m7a/gate_out.txt); the analysis:
  build/perf/m7c2/analysis.md.

### 6.2 The oracles on the stock A1200 (MEASURED)
R0 is the mean of each OFF bracket (DEMO C4 / C9 32.12; 2P C12 / C16 9.75); ranges against each end in brackets.

| DEMO | r/s | x OFF | save ms | FE K | BL K | LG K |
|---|---|---|---|---|---|---|
| OFF (mean) | 32.12 | 1.00 | 0.0 | 73.0 | 25.2 | 7.8 |
| LOGIC O3 | 0.00 | - | - | 0.0 | 0.0 | 6.4 |
| NOSPR O4 | 47.24 | 1.47 (1.46-1.48) | 10.0 | 52.2 | 8.7 | 6.5 |
| NOBG O5 | 32.49 | 1.01 (1.00-1.02) | 0.4 | 70.9 | 25.6 | 7.9 |
| NOBLIT O6 | 37.19 | 1.16 (1.15-1.17) | 4.2 | 73.7 | 18.4 | 7.0 |

| 2P | r/s | x OFF | save ms | FE K | BL K | LG K |
|---|---|---|---|---|---|---|
| OFF (mean) | 9.75 | 1.00 | 0.0 | 181.4 | 84.3 | 27.8 |
| NOSPR O4 | 28.54 | 2.93 (2.79-3.08) | 67.5 | 66.3 | 26.5 | 23.5 |
| NOBLIT O6 | 13.49 | 1.38 (1.32-1.45) | 28.4 | 182.1 | 22.3 | 26.0 |
| NOBG O5 | 9.56 | 0.98 (0.94-1.03) | -2.0 (taken as 0) | 179.2 | 89.2 | 28.0 |

- Drift: DEMO C4 -> C9 +1.60 % (PUAE 0.14 %); 2P C12 -> C16 +10.1 %, following FE K (each game's load), not time
  (D1 9.28 = C12). The 3 OFF games: mean 9.593, sd 5.7 %.
- Sound: C10 (MEASURE OFF) 32.70: the sound tick costs 1.8 % r/s. Burn: C11 (BURN 10) 27.26 = -15.1 % (before -15.5 %,
  m5-design.md:1757): the DEMO render is fully CPU-bound.
- The O3 floor: under LOGIC the tick takes 9.0 % of the DEMO's time (LG K 6.4 against 7.8 with the render); in 2P OFF
  LG T = 35.7 % (no LOGIC run in 2P).

### 6.3 O8 and O9 (MEASURED, against the same-day D1, 9.28)

| Disk | rec | r/s | ref | gain | save ms | FE K | BL K |
|---|---|---|---|---|---|---|---|
| O9 (disk 3) | 2P | 10.02 / 9.76 -> 9.91 | D1 9.28 | +6.8 % | 6.8 | 184.9 / 189.6 | 72.6 / 77.1 |
| O8 (disk 2) | 2P | 10.84 | D1 9.28 | +16.8 % | 15.5 | 159.2 | 77.3 |
| O9 (disk 3) | DEMO | 36.19 -> 36.26 | C4/C9 32.12 | +12.9 % | 3.6 | 64.8 | 20.1 |
| O8 (disk 2) | DEMO | 34.53 | C4/C9 32.12 | +7.5 % | 2.2 | 62.2 | 25.7 |

- O9 cuts BL K (DEMO -20 %, 2P -15 %) and FE K (DEMO -11 %); O8 cuts FE K only. Both behave as built.
- O8's 2P +16.8 % (one game) is above the bench's +7.2 / +7.6 % (READ bench.md:1678) and its own DEMO +7.5 %; EST.
  one game's scene load explains part (D8's FE K 159.2 is the lowest of the 2P games). The DEMO references are
  cross-day (run a).

### 6.4 Why 9.28 against 5.89
| | bench 2P (BC0) | hand 2P C12 / C16 / D1 | bench 1P | hand 1P C17 |
|---|---|---|---|---|
| r/s | 5.88 (run 3: 5.89) | 9.28 / 10.22 / 9.28 (9.59) | 10.65 | 10.61 |
| FE k CCK a render | 297 | 191.2 / 171.7 / 190.3 | 159 | 171.0 |
| window | P2's join to the end of stage 1, 170 s | the first 80-84 s of stage 1 | 72 s | 64 s |

- The front end carries the gap (render-period ratio 1.63, FE ratio 1.61); the build is not the cause (hand 1P 10.61
  against the bench's 10.65). The window is: the bench counts 32.3 tile misses a render (bench.md:1406), about 15 % of
  its period; EST. tile misses make about 80k of the 113k FE gap, more objects later in the stage the rest.
- Two baselines: (a) hand-played 9.59, what a player sees in stage 1's first 80 s; (b) the bench's 5.89, the whole of
  stage 1 with both players, the figure the bar quotes (STATUS.md:120-124). (b) is the safe reading.

### 6.5 The gate (3.3; EST. model on MEASURED rates)
- Savings on the 2P R0 9.75: s4 67.5 ms, s5 0, s6 28.4 ms; against D1: s8 15.5, s9 6.8 ms. f 1.0 for O8 / O9,
  0.3 / 0.5 for O4-O6. Additive in ms and multiplicative; the ceiling is the lower.
- Overlap: NOSPR's BL K drop is 93 % of NOBLIT's, so NOBLIT's saving 28.4 -> 1.9 ms (conservative).
- O7: not found (FE K is one sum; bench 9.11 gives ratios, not shares); EST. mostly inside O4's saving; not added.

| Baseline | f | additive | multiplicative | ceiling | 11 reached |
|---|---|---|---|---|---|
| hand 9.59 (3 games) | 0.3 | 16.38 | 15.02 | 15.02 | yes |
| hand 9.59 | 0.5 | 21.21 | 18.09 | 18.09 | yes |
| hand 9.28 (C12 / D1) | 0.3 | 15.49 | 14.53 | 14.53 | yes |
| hand 9.28 | 0.5 | 19.73 | 17.50 | 17.50 | yes |
| bench 5.89 | 0.3 | 7.90 | 9.22 | 7.90 | no |
| bench 5.89 | 0.5 | 8.87 | 11.11 | 8.87 | no |

- Variants (f 0.3 / 0.5): overlap not corrected hand 16.64 / 22.49, bench 8.43 / 10.06; O8 / O9 against the 3-game
  mean hand 14.05 / 16.93, bench 7.48 / 8.35; O4-O6 alone hand 11.99 / 14.39, bench 6.71 / 7.40. On the bench
  baseline f = 0.81 reaches 11. Savings likely grow with the heavier scene, which favours the multiplicative 9.22 /
  11.11 there (EST.).
- Caveat (lead, EST.): the bench-baseline multiplicative 11.11 at 0.5 rests on O8's one game (+16.8 %); with the
  bench's hardware O8 (+7.2 / +7.6 %, bench.md:1678) it is about 10.2.

### 6.6 Real against PUAE (real MEASURED; PUAE READ 5.x above)
| Oracle | 2P real / PUAE x | DEMO real / PUAE x |
|---|---|---|
| NOSPR O4 | 2.93 / 1.94 | 1.47 / 1.29 (50 r/s cap) |
| NOBLIT O6 | 1.38 / 1.45 | 1.16 / 1.17 |
| NOBG O5 | 0.98 / 1.03 | 1.01 / 1.02 |
| O9 | 1.07 / 1.19 | 1.13 / 1.06 |
| O8 | 1.17 / 1.065 | 1.08 / 1.02 |

- NOBLIT and NOBG carry over; NOSPR does not (the real object path takes 66 % of the 2P period, PUAE 48 %), nor O8
  (2.6-3.4x PUAE's gain). O9 open (within one game's noise). Real 2P OFF 9.75 = 0.42 of PUAE's 23.41.

### 6.7 What the gate says and what stays open
- On the run's hand-played R0 (9.59 r/s, 3 games) the gate passes at both bounds: ceiling 15.02 / 18.09 r/s at f 0.3 /
  0.5. On the bench's 5.89 it does not: 7.90 / 8.87 (multiplicative 9.22 / 11.11). No D3 blocker.
- Open: the baseline. (proposal) one hand-played 2P game through all of stage 1 on disk 1 at OFF (twice), NOSPR and
  NOBLIT. The baseline and what follows, M6 or more M7, are the author's decision (docs/deferred.md 176-180).

## 7. The P2 bot disks (2026-12-07, session 8)

### 7.1 Why
- The author plays alone, one player at a time, so a hand-played 2P game is a light scene (6.4-6.7). Decided by the
  author: port the P2 helper bot that recorded duo1 (tools/mame/lua/p2_helper.lua) into the CEIL disks under a new
  flag CEIL_BOT; the author plays P1 through all of stage 1, the bot P2 (deferred 176's full-stage run).

### 7.2 The bot as built (READ / MEASURED sizes)
- src/hal/bot.s (new, 2140 bytes: 1704 code and tables, 424 the counter block bot_cnt); src/hal/hal.s 3 hunks (about
  10 lines), all inside `ifd CEIL_BOT`: the D5 / D6 stores in hal_tick_end, `bsr bot_vbl` in hal_vb_game right after
  hal_inputs, the include. CEIL_BOT without CEIL fails the build (bot.s:9).
- A 68k port of the Lua's mode bot with duo1's parameters and seed (seed 1, join_delay 90, follow 56, leash 190,
  reach 34, ytol 6, think 4, jump 5, special 8; delay and attack_every are shadow-mode only): one decision per game
  vblank, a seeded xorshift PRNG, work RAM read only (GAME_WRAM), writes only P2's input byte (ARC_INPUTS+3 and
  STATUS+ST_IN01+3). Silent while paused and outside a game (attract, menus).
- The lead's choices (proposals the author may correct): (1) credits: duo1 ran under Free Play (99, reserve 30), the
  port's CREDITS are 1-6, so the bot joins when credits > 0 and continues only while credits > 1 (one kept for P1);
  the run sheet sets CREDITS 6. (2) always on in a CEIL_BOT build, no switch: P2's keys and the port-1 joystick do
  nothing in games on these disks. (3) the hook after hal_inputs.
- Cost (EST., not measured): about 1,000 cycles a vblank typical, 2,800 worst (at most about 1 % of a frame), in
  interrupt time, so in none of FE / BL / LG.

### 7.3 The disks and the proofs (MEASURED)
| Disk (build/m7/hw3/) | sha1 | resident free (without the bot) |
|---|---|---|
| 1_M7_bot_ceil.adf | cb1333727563b1f9ba11bf86a1665ec87cd62ab4 | 7016 (9144) |
| 2_M7_bot_o8.adf (O8) | a25a8705aa8fc57402d7b962e832825148cddaec | 9260 (11400) |
| 3_M7_bot_o9.adf (O9) | 90a38f74101fc89fa330c8ace6c39269ddacbe98 | 6788 (8916) |

- Session 7's disks 1 / 2 / 3 plus --define CEIL_BOT (recipes in sha1.txt). Without the flag they rebuild to f2d44ac3
  / 96caeb2a / aee22b15 (disk 1 unchanged). prove.sh "prove: ok 6/6"; scen_sha ok (26 ADFs), 25 regions, playable
  free chip 16304 / fast 14464.
- Independent check b8v: disk 1 without the flag and 1_M7_bot_ceil rebuilt identical; READ: the only stores outside
  the bot's block are P2's input byte, registers saved, loops bounded, stack about 84 bytes; 5 points of the Lua
  faithful (differences: the credits rule; B_JUMPS counts only random walking jumps); control: 60 s on the disk
  without the flag, P2 never joined.

### 7.4 The PUAE a1200 full-stage proof (MEASURED; build/m7/b8/botstage.sh, botrun.py, stage2/, botstage2.out)
| Disk | P2 joined | stage 1 ended | bot attacks | hang |
|---|---|---|---|---|
| 1 | 9.1 s | 186.9 s | 182 (8 escapes, 1 continue) | no |
| 2 (O8) | 8.8 s | 192.3 s | 232 | no |
| 3 (O9) | 9.1 s | 205.3 s | 235 | no |

- In the pause the bot and the game stand still, P2's input released.
- The first pass (build/m7/b8/stage/) did not end stage 1 on disk 3 within 1200 s: the harness's scripted P1 never
  broke a plank barrier (botrun.py counted "stuck" only while x was exactly unchanged; the barrier pushes P1 back 4
  px); fixed with an 8 px window (the original kept as botrun_b8b.py). Not the bot, not O9 (b8v: without the pause
  test disk 3 ends stage 1 at 192.7 s). The bot's 172 escapes there: pressing against a second barrier with its
  target behind it, as the Lua would.
- The MAME per-vblank comparison (a bonus) is not done: possible only through a scenario build of duo1.inp's P1
  inputs with the bot logging to RAM, against rec/inp/duo1.p2log.

### 7.5 The run sheet and what stays open
- build/m7/hw3/runsheet.md (84 lines), m7h.txt (17 lines): B1; G1-G5 disk 1 at OFF, NOSPR, NOBLIT, NOBG, OFF again;
  B2, G6 disk 3 O9 OFF; B3, G7 disk 2 O8 OFF; X1. Stock A1200, the TF1260 out; full stage-1 2P games with the bot,
  each under the 20-min wrap; FIGURES and CEILING photographed twice (consecutive frames) after each; CREDITS 6 after
  every power-on (OPTIONS' first line, not saved); Esc twice to the main menu, never wait in a menu page (deferred
  175). EST. about 75 min (60-90) plus writing the floppies. The hardware run is the author's.
- Open (docs/deferred.md 181-185): the bot's cost EST. only (the bot disks compare with each other, not with runs
  1-2); under NOSPR / NOBLIT the end of stage 1 may not be visible; the MAME comparison; nits; deferred 175 not fixed
  in these disks.

## 8. The full-stage bot run and the gate again (2026-12-08, session 9)

### 8.1 The run and the transcription
- The run: rec/hw/2026-12-08a (2026-12-08, stock A1200, TF1260 out). 28 photos (7 games x FIGURES and CEILING, two
  shots each) and m7h.txt (all ok; each game about 2.5 min by the author; P2 joined, did not continue where noted).
- Disks: disk 1 (1_M7_bot_ceil.adf, cb133372): G1 OFF, G2 NOSPR, G3 NOBLIT, G4 NOBG, G5 OFF again; disk 3 (O9,
  90a38f74): G6 OFF; disk 2 (O8, a25a8705): G7 OFF.
- Two independent transcribers (m9t1 / m9t2), every row from the first shot: 49 rows each, 0 differences
  (build/m7/hw3r/check.py diff); build/m7/hw3r/hw.tsv is the reconciled table. Checks A / B / C pass on all 7 games
  (check B's limit now scales with FRAMES); 4 D flags = the attract demo ran between G2 / G3 and G3 / G4.
- The 2P records (MEASURED; s = frames / 50, EST. PAL):

| game | disk / CEIL | r/s | frames | s |
|---|---|---|---|---|
| G1 | 1 / OFF | 17.80 | 629 | 12.6 |
| G2 | 1 / NOSPR | 27.72 | 9,696 | 193.9 |
| G3 | 1 / NOBLIT | 9.64 | 10,272 | 205.4 |
| G4 | 1 / NOBG | 6.22 | 10,203 | 204.1 |
| G5 | 1 / OFF | 5.64 | 10,480 | 209.6 |
| G6 | 3 (O9) / OFF | 7.83 | 9,146 | 182.9 |
| G7 | 2 (O8) / OFF | 6.38 | 9,757 | 195.1 |

### 8.2 R0 on the full stage
- The record rules (READ src/hal/sndmeas.s:215-219, 268-309): a game window opens when the players byte leaves 0 or
  $FF and closes when it returns or at P; after P it does not reopen until the byte returns. The record is 2P if P2
  was seen in the window. P2 losing without a continue does not close it.
- G1 (12.6 s): EST. a P press about 12.6 s in, with P2 in play; any other end would have started a later window. Why
  P was pressed: not found.
- So G5 = 5.64 r/s is the only full-stage OFF game (R0). No full-stage drift; the noise EST. from session 7 (+10.1 %
  drift, 3-game sd 5.7 %: about ±0.57 / ±0.32 r/s).
- G5's counters match the bench, not the light scene (MEASURED): FE K 1.06 of the bench's (1.70 of s7's), BL K 1.00
  (1.44), 87 % of renders 4+ frames (s7 58-65 %). 5.64 is 0.96 of the bench's 5.89 (7.5 ms more a render); EST.
  5.80 without the sound tick and the bot. **The bench's 5.89 is confirmed as the heavy-scene baseline** (6.4's b).
- The 73.1 ms a render over s7's 9.59 (EST.): FE +36.5, BL +10.5, logic +28.3 (logic runs about 45 ticks/s at any
  render rate).
- P2 not continuing: the record stays 2P after P2 is gone (a 2P part, then a P1-alone part). EST. it only lightens R0;
  within the noise (G5 still sits at the bench).

| record | r/s | s | renders | frames per render | 4+ % | FE K | BL K |
|---|---|---|---|---|---|---|---|
| G1 OFF | 17.80 | 12.6 | 225 | 2.80 | 27 | 108.0 | 49.3 |
| **G5 OFF (R0)** | **5.64** | 209.6 | 1185 | 8.84 | 87 | 314.0 | 122.6 |
| s7 C12 / C16 / D1 | 9.28 / 10.22 / 9.28 | 83 | 745-857 | 4.88-5.38 | 58-65 | 184.4 | 85.4 |
| bench 2P | 5.89 | 170 | 995 | 8.5 | - | 297 | 123 |

### 8.3 The oracles on the full stage (MEASURED, against G5; s7 against its C12 / C16 mean 9.75)

| oracle | r/s | x OFF | save ms | s7 x / save ms | FE K (vs OFF) | BL K |
|---|---|---|---|---|---|---|
| NOSPR O4 (G2) | 27.72 | 4.91 | 141.2 | 2.93 / 67.5 | 69.0 (-78 %) | 22.3 (-82 %) |
| NOBLIT O6 (G3) | 9.64 | 1.71 | 73.6 | 1.38 / 28.4 | 256.5 (-18 %) | 20.9 (-83 %) |
| NOBG O5 (G4) | 6.22 | 1.10 | 16.5 | 0.98 / -2.0 | 282.1 (-10 %) | 110.3 (-10 %) |

- All three gains grow on the full stage. NOSPR's FE K (69.0) is about s7's (66.3): the extra work is the object path.
- Each saving exceeds the render work freed (EST.): logic holds about 36 % of the second, so X ms lighter shortens
  the period by about X / 0.64.
- NOBLIT also frees 57.5k FE (s7: none); EST. CPU work tied to the blits, or scene. NOBG's x1.10 is the later
  stage's tile misses; one game, inside the noise (EST.).

### 8.4 O9 and O8 (MEASURED, against G5; G1 is no reference)

| disk | r/s | gain | save ms | FE K | BL K | s | s7 (vs D1 9.28) |
|---|---|---|---|---|---|---|---|
| O9 (G6) | 7.83 (7.85 corr.) | +39.1 % | 49.8 | 240.8 (-23 %) | 80.3 (-35 %) | 183 | +6.8 % |
| O8 (G7) | 6.38 | +13.1 % | 20.6 | 276.0 (-12 %) | 105.3 (-14 %) | 195 | +16.8 % |

- O9's +39 % is 5.7 x its light-scene gain, from one game on the shortest stage (183 s); EST. part of it is scene.
  Its FE cut (-23 %) is new (s7 -2 %).
- O8 sits below its s7 one game and above the bench's +7.2-7.6 %.

### 8.5 The gate again (3.3 with 6.5's method; EST. model on MEASURED rates)
- R0 = 5.64 (177.3 ms); 11 r/s needs 86.4 ms freed. Savings s4 141.2, s5 16.5, s6 73.6 ms; NOSPR's BL drop is
  98.6 % of NOBLIT's, so s6 corrected = 1.0 ms. O7 not added. "Lower" = each of O8 / O9's lower gain (this run, s7).

| baseline | f 0.3 | f 0.5 |
|---|---|---|
| hand 9.59 (6.5) | 15.02 yes | 18.09 yes |
| bench 5.89 (6.5) | 7.90 no | 8.87 no |
| full stage 5.64, this run's O8 / O9 | 12.14 yes | 16.07 yes |
| full stage 5.64, lower O8 / O9 | 9.32 no | 12.34 yes |

| O8 / O9 used | f 0.3 / 0.5 (corrected) | uncorrected | f needed for 11 |
|---|---|---|---|
| this run (+13.1 / +39.1 %) | 12.14 / 16.07 | 14.58 / 25.53 | 0.216 |
| lower (+13.1 / +6.8 %) | 9.32 / 12.34 | 11.20 / 19.60 | 0.425 |
| s7's (+16.8 / +6.8 %) | 9.62 / 12.74 | 11.56 / 20.24 | 0.403 |
| none (O4-O6 alone) | 7.71 / 10.21 | 9.27 / 16.22 | 0.545 |

- R0 falls to the bench's, yet the ceiling lands between 6.5's answers: the heavy scene's savings grew more than R0
  fell (6.5 had applied light-scene savings to 5.89).
- At 0.5 the gate passes in every variant with O8 and O9; at 0.3 it depends on O9 being confirmed.
- Without NOBG: this run 11.69 / 14.82, lower 8.97 / 11.38. Noise (EST.): this run f 0.3 12.14 -> 11.44 (R0 one sd
  low) / 10.91 (at the drift); lower f 0.5 12.34 -> 11.64 / 11.09.

### 8.6 What stays open
- Deferred 176: closed. R0 and the O4-O9 savings are now MEASURED on the whole of stage 1 with both players; the
  bench's 5.89 reading is confirmed. Its leftovers (one full-stage OFF game only, no full-stage drift; the 0.3 bound
  on one O9 game) are deferred 187: (proposal) one more full-stage OFF and one more O9 game with the bot. Done in
  session 10: closed (8.7).
- Deferred 182: closed. G2-G7 ran 183-210 s (PUAE 187-205 s), full stages; G2 / G3 ended at the bonus. Only G1 is
  short, by a P press (EST.), not by the oracles.
- Deferred 181: unchanged; the bot's cost EST. at most 1 % (R0 without the bot about 5.70), only for the s7 comparisons.
- Not found: how long P2 was gone in each game; why G1 was paused; scene against oracle in O9's +39 %.
- Deferred 186 (the 1P tester at the 2P bonus start): diagnosed in session 9 (a VERTB fallback snapshot inside the
  long stage -> bonus tick); the cause and the fix proposal are in docs/deferred.md 186. Fixed in session 9 (PUAE),
  closed on the stock A1200 in session 10 (8.7).
- The next step (M6, more M7 = 187, or 186's fix) is the author's.

### 8.7 The second full-stage run: 186's check and 187 (2026-12-08, session 10)
- The run (READ rec/hw/2026-12-08b/m7h.txt, all lines ok): stock A1200, the TF1260 out. Disk F
  (build/m7/hw4/1_M7_bot_ceil.adf 5134421d, deferred 186's fix): two full stage-1 games A1 / A2, filmed over the bonus
  start and the bonus end (fa1_ / fa2_ start / end .mp4). Then H1 on disk 1 (build/m7/hw3/, cb133372, no fix), H2 on
  disk 3 = O9 (90a38f74), H3 on disk 2 = O8 (a25a8705): each its own power-on, CEIL OFF, a full stage-1 game of about
  3 min, P2 (the bot) joined and did not continue, no P press before the bonus. The test disks have no level 2: the
  bonus end returns to the attract mode.
- The pages read twice: two independent transcribers (m10t1, m10t2), 0 differences, check.py 0 FLAGs; every cell
  from shot a; build/m7/hw4r/hw.tsv and recon.md. DEMO and 1P empty on every page (only the 2P record was made).

| record (2P, MEASURED) | r/s | frames (s) | renders | LAST 1F / 2F / 3F / 4F+ | FE K | BL K | LG K a tick |
|---|---|---|---|---|---|---|---|
| H1 OFF (disk 1) | 6.19 | 11381 (227.6) | 1410 | 182 / 42 / 106 / 1079 | 285.5 | 109.3 | 29.0 |
| H2 O9 (disk 3) | 7.04 | 8899 (178.0) | 1255 | 109 / 44 / 147 / 954 | 268.4 | 88.9 | 26.5 |
| H3 O8 (disk 2) | 6.26 | 9564 (191.3) | 1200 | 73 / 44 / 131 / 951 | 280.3 | 107.3 | 29.2 |

- **186 on the stock A1200: closed** (m10v, build/m7/hw4r/m10v_note.md). Every frame of the four clips scored (phone
  29.5-30.0 fps; 188 / 512 / 232 / 216 frames), 302 viewed one by one around the switches and 24 flagged ones: no
  tester picture or band in any frame (a green-meter score: the PUAE tester reference 0.20, every video frame at most
  0.10). The author saw none by eye. Bonus start: the static STAGE 1 CLEARED screen holds 27 video frames (fa1,
  936 ms +- 33 from its last change to the arena) and 30 (fa2, 1000 ms +- 33); the arena's first frame blends a faint
  ghost of the CLEARED text, nothing else. The fix's extra 8 display frames (EST. 160 ms) cannot be told apart: the
  CLEARED screen is static anyway and no pre-fix A1200 video exists. Bonus end -> attract: no tester (fa1_end 843 ms:
  the frozen wipe diamond 13 frames, plain red 9, black 3; fa2_end 815 ms: the diamond 12, red with a black diamond
  12, then black with PRESS 1P OR 2P FIRE); the two ends differ: deferred 191. Limits: one video frame every 33-34 ms
  against 20 ms display frames, the exposure unknown: a one-display-frame tester misses every exposure with
  probability max(0, T - e - 20) / T (0 for exposures of 13.3 ms or more, up to 40 % for very short ones); three of
  the four start switches blend two pictures in one frame, so a tester would most likely leave a ghost; 2 starts and
  2 ends only.
- **R0 on the full stage (m10a, build/m7/hw4r/analysis.md; build/m7/hw4r/m10a/gate.py all):** G5 5.64 and H1 6.19,
  drift +9.8 % (session 7's C12 -> C16 +10.1 %, 3-game sd 5.7 %; these two games' sd 6.6 %). R0 taken = the mean,
  5.92 r/s (169.1 ms a render; x1.004 the bench's 5.89; EST. without the sound tick and the bot 6.08); 11 r/s needs
  x1.86, 78.2 ms freed a render. The drift is the share of light renders (one-frame renders: G5 3 %, H1 13 %); the
  2+ part (EST., 50 (n2 + n3 + n4) / (FRAMES - n1)) agrees: G5 5.51, H1 5.48 (-0.5 %).
- **O9 and O8 (each against its same-day OFF; O9 with deferred 174's +0.2 %):** O9 G6 +39.1 %, H2 +14.0 %; pooled
  +25.9 %; EST. 2+ part +16.9 %, 4+ part +14.2 %. O8 G7 +13.1 %, H3 +1.1 %; pooled +6.8 %; 2+ part +6.8 %. Most of
  G6's +39 % is its scene (22 % one-frame renders against G5's 3 %).
- **NOSPR / NOBLIT / NOBG** (G2-G4, session 9 only, against G5): x4.91 / 1.71 / 1.10, saving 141.2 / 73.6 / 16.5 ms a
  render; on R0 5.92 with the ratios holding 134.7 / 70.2 / 15.8 ms. NOBG reads x0.98 on the 2+ part: its x1.10 is
  the scene (EST.), so the gate without NOBG is the safer reading.
- **The gate again** (3.3, 6.5's method, corrected; R0 5.92; EST. model on MEASURED rates):

| O8 / O9 gains | f 0.3 | f 0.5 | f needed for 11 | without NOBG 0.3 / 0.5 |
|---|---|---|---|---|
| session 9 (+13.1 / +39.1 %) | 12.73 | 16.85 | 0.172 | 12.26 / 15.54 |
| session 10 (+1.1 / +14.0 %) | 9.32 | 12.34 | 0.425 | 8.98 / 11.38 |
| pooled (+6.8 / +25.9 %) | 10.88 | 14.41 | 0.309 | 10.48 / 13.29 |
| 2+ part, EST. (+6.8 / +16.9 %) | 10.09 | 13.36 | 0.368 | 9.72 / 12.32 |
| lower (+1.1 / +6.8 %) | 8.74 | 11.57 | 0.469 | 8.41 / 10.67 |
| none (O4-O6 alone) | 8.09 | 10.71 | 0.517 | 7.79 / 9.88 |

- The answer: **f 0.3 settled at NO** (it now rests on two O9 games and holds with G6's gain only); **f 0.5 YES on
  every O8 / O9 set** under every R0 assumption (11.57-16.85 r/s), thin only on the lower set (11.57; one sd low
  11.03 / 10.81) and NO without O8 / O9 (10.71) or on the lower set without NOBG (10.67).
- **187: closed.** Its runs are done (a second full-stage OFF, O9 and O8 game) and its questions answered (the drift
  +9.8 %, -0.5 % on the 2+ part; the 0.3 bound NO). Left: single-game gains carry the light-render share ((proposal)
  judge them on the 2+ part); NOBG is the scene ((proposal) the gate without NOBG); not found: why G4 / G6 had more
  light renders, how long P2 was gone. 176 closed (session 9), 181 unchanged (the bot EST. at most 1 %).
- **The object path** (EST., each game's counters minus NOSPR G2's FE 69.0k, BL 22.3k, LG 24.9k a tick): FE + BL
  object work 97.4 ms a render on G5, 85.6 on H1 (77-79 % of FE + BL, 53-55 % of the period); logic's object share
  about 14 % of a tick (8.5-9.1 ms a render). On R0 5.92 (91.5 ms a render of object work): removing 10 / 30 / 50 %
  of it gives 6.42 / 7.74 / 9.74 r/s (x1.09 / 1.31 / 1.65); 11 r/s needs O8 and O9 on top.
- Next: the M7 speed work, the object path first (the author's plan for session 10, step 5).

## 9. The speed work: profile, plan, first steps (2026-12-08, sessions 10-11)

Every r/s figure of this section is PUAE's unless "real" is written. Nothing of this section was measured on the
real A1200 yet: the stock A1200 run of build/m7/hw5 (9.12) is NOT DONE. Labels: MEASURED PUAE / EST. / READ.

### 9.1 The profile (session 10; MEASURED PUAE)

Sources: build/m7/opt/profile.md, build/m7/opt/profile_b.md, build/m7/opt/codemap.md.

- The load **ph1c**: the m2phases duo1_stage1 replay in game colours, R_OVERLAP=1, window vbl 4400-12900; PUAE
  7.770 r/s; rerun with build/m7/opt/m10p/p1b.sh.
- MEASURED PUAE: objects are 76 % of the front end.
- MEASURED PUAE: tile decode 57.6k CCK a render (34.6 misses x 1,689); 80 % of the decoded tiles are evicted and
  decoded again. The cache-size curve, misses a render:

| tile entries | misses a render |
|---|---|
| 768 (today) | 34.6 |
| 1,536 | 25.3 |
| 3,072 | 15.4 |

- MEASURED PUAE: the blitter is busy 32 % of the period, with no overlap with planning; the CPU STOP-waits 43k CCK
  a render beside the chain (real: EST. 73-82k).
- MEASURED PUAE: spr_stats 8.9k CCK a render, statistics only.
- Logic = the game's own code, time-bound: X CCK saved in the front end shortens the period by X / 0.63.

### 9.2 The plan (EST.)

Sources: build/m7/opt/plan.md; the model build/m7/opt/m10q/model.py. EST. on the real stock A1200 from R0 5.92
r/s, stage 1 only (one section).

| candidate | what | EST. real r/s (from 5.92) |
|---|---|---|
| C1 | planning beside the running blit chain | 6.55-7.24 alone (the only candidate above +10 %) |
| C4 + C15 | larger caches from freed bank bytes | 6.15-6.50 |
| C3 | measuring code out of the product | 6.07-6.16 |
| C5 | x flip from the cached twin | about +0.1 |
| C8 | bq_e_object | about +0.1 |
| C6a | the decode job loop | about +0.1 |
| C10 | pf_snap | (no figure in the brief) |

- EST. all together: 7.3 (low) to 9.5 (high) without O9; with O9 8.2-11.1. The bar is 11.
- Item G: on stock the attract's tiles (174 KB + 22 KB directory) are resident in stage 1; later stages' areas
  nearly fill the 590 KB bank (3b is 3.6 KB short).

### 9.3 The author's decisions (2026-12-08)

1. BUILD RULE option b: ONE flag M7OPT, the old path kept; off in scen_sha's 26 reference ADFs (byte-identical:
   the tripwire), on in the playable build and in flagged copies of the bench / timing / scenario builds; one
   re-baseline at the end.
2. C3 with C6a first.
3. C1: a premise check, then a real-machine A / B.
4. The caches' offline joint replay before any size change.
5. The stock attract not resident during play (cached with fast RAM).
6. Section loads on stock allowed at an area change in stages 2-6.
7. O9 waits until C1 is measured on the A1200.
8. A multi-section measuring load (3b or 5c) before any cache size is fixed.
9. duo1's bot-P2 pass is accepted as the 2P load for 3b / 5c.
10. A flagged start path (a MAME start state; off by default, scenario builds only, the 26 ADFs unchanged) may
    enter hal.s.
11. 3b first, then 5c.

### 9.4 The flag (m11i1; READ build/m7/opt/m11i1_note.md)

- src/hal/hal.s's top block: M7OPT turns each step's sub-switch on unless its M7O_NO_<step> is defined
  (M7O_STATS, M7O_STAMPS, M7O_DECJ, M7O_FLIP, M7O_BQE).
- tools/build/m2.py adds M7OPT=1 to every build without --scenario unless `--define M7O_OFF=1` (then the product
  has HEAD's bytes: the chip disk's SHA-1 59f6a0b2a868 = hw4's playable disk), and passes the environment variable
  M2_DEFINES (space-separated NAME=VALUE) to every build (m2accept.py has no --define).
- Flagged copies: m2phases `--define M7OPT=1`; bench `bench.py build --define M7OPT=1`; m2accept
  `M2_DEFINES="M7OPT=1"`.
- In flagged builds the statistics read 0 (RL_NOBJ / WREST / HREST, status +$60..+$78, +$98): a budget or
  blit-model run adds M7O_NO_STATS=1 M7O_NO_STAMPS=1.

### 9.5 The steps, each proved alone on ph1c (MEASURED PUAE, one run each)

Off of a step = its M7O_NO_ define, which reproduces the step before and gives byte-identical playable ADFs.

| step | change | r/s | FE CCK a render | free chip / fast | reloc used of 640 (bytes) |
|---|---|---|---|---|---|
| HEAD | - | 7.770 | 207,094 | 16,248 / 14,408 | 632 |
| C3a + C3b (m11i1) | spr_stats out of the product (spr.s); three of the VERTB handler's FIVE stamps out, entry and exit kept: hal_last_busy feeds r_main's tick prediction (hal.s) | 8.159 | 193,452 | 16,668 / 14,828 | 628 |
| C6a (m11i2) | gfx_decjobs: one render's sprite tile misses decoded as a batch, register frame and store checks once (gfx.s +122 lines, spr.s +6); decode 1,690 -> 1,496 CCK a miss (trace build) | 8.387 | 185,851 | 16,216 / 14,376 | 628 |
| C5 (m11i3) | at a miss the x-flipped twin is looked up; if cached, the entry is built by gfx_fliprows (gfx.s +101, spr.s +39); 4.24 flips of 27.75 misses a render (15.3 %); a flip saves 1,083 CCK, 885 net; the lookup costs 31 CCK on every miss | 8.515 | 181,607 | 15,900 / 14,060 | 628 |
| C8 (m11i4) | a new block writer in blit.s (+284 lines, 942 bytes against 1,068; the old one kept under else, also for CEIL_P6): descriptor by two movem, checkpoint template in each plane's movem.l, one compare for the C/D page test, long templates for `.full`; spr_emit 30,384 -> 27,080 | 8.537 | 179,926 | 16,028 / 14,188 | 610 |

- Alone: C3a 8.067, C3b 7.846.
- In all +9.9 % r/s, FE -27.2k CCK a render. The 9+ frame class of shown frames 23.2 % -> 17.5 %.
- The plan's two ideas for C8 (the page test once per cache entry, a block template) were not taken: the slot
  address and H are clipped per draw.
- C8's front end kept only half of the draw blocks' saving (-3,382 CCK) in its one pair of runs: not explained
  (deferred 196).

### 9.6 The proofs (MEASURED PUAE / emulator-side)

- After every step: `bash build/perf/m4b/scen_sha.sh` ok (26 ADFs); a listing check (the new code in the flagged
  playable only); the flagged exact job on duo1_stage1: lockstep 24 of 24, m2check 20 checked / 20 renderer_exact /
  20 mame_exact.
- C5: 860 flip-built entries in the 24 dumps, 851 byte-equal to their twin's bit reverse (9 in a dump that caught a
  batch half done).
- C8: a probe copy ran the old and the new writer on every call and compared blocks, bq_st, bq_okey, a0, d3:
  23,684 calls (5,294 `.full`), 0 mismatches.
- The lead's background checks after C3, C6a, C5 (build/m7/opt/lead/{c3,c6a,c5}/result.txt; script
  build/m7/opt/lead/chk.sh): scen_sha ok; s11acc s11 "proofs: ok" on the flagged playable builds; m2phases every
  scenario flagged, chip and fast, rc 0; m2accept flagged fast: 86 jobs, no unexpected exit code; chip: only
  build_play rc 1 (deferred 189); in each 205 of 205 dumps equal, 165 of 165 frames renderer-exact and MAME-exact,
  the planted faults caught. After C5 also m2accept fast with M7O_NO_DECJ=1 (the fallback loop's flip path): the
  same.
- C8's background checks (READ build/m7/opt/lead/c8/result.txt): the working tree unchanged; scen_sha ok (26
  ADFs); m2map.py --check ok (25 regions); playable free bytes at M3_DEBUGPAL=0 chip 16,028 / fast 14,188; s11
  "proofs: ok"; m2phases flagged chip and fast rc 0; m2accept flagged fast: 86 jobs, no unexpected exit code; chip:
  only build_play rc 1 (deferred 189); in each 205 of 205 dumps equal, 165 of 165 frames renderer-exact and
  MAME-exact; the planted faults caught (rc 1) on duo1_stage1.

### 9.7 The bench in PUAE (MEASURED PUAE, a1200)

Off = scen_sha's reference ADF. The bench keeps its stamps: C3b is not in it. The runs as the tool names them
(tools/build/bench.py DEFAULT_RUNS): run 1 = m1:seq:760-4360, run 2 = m1:ovl:760-4360, run 3 =
duo1:seq:4400-12900, run 4 = duo1:ovl:4400-12900 (scenario m1 in runs 1-2, the 2P scenario duo1 in runs 3-4; seq /
ovl = the render mode).
In short, here and in 9.12: run 1 = m1:seq, 2 = m1:ovl, 3 = duo1:seq, 4 = duo1:ovl (m1 = the one-player scenario,
duo1 = the two-player one; seq / ovl = R_OVERLAP off / on).

| build | run 1 (m1 seq) | run 2 (m1 ovl) | run 3 (duo1 seq) | run 4 (duo1 ovl) | FE run 3 / 4 |
|---|---|---|---|---|---|
| off | 14.607 | 14.579 | 8.305 | 8.240 | 196,056 / 197,336 |
| C3a | 15.593 | 15.510 | 8.743 | 8.591 | 180,917 / 184,229 |
| + C6a | 15.787 | 15.690 | 8.896 | 8.775 | 175,210 / 177,971 |
| + C5 | 15.760 | 15.718 | 8.975 | 8.971 | 172,567 / 172,214 |
| + C8 | 15.912 | 15.871 | 9.119 | 9.049 | 168,408 / 169,873 |

- With all steps +8.9 to +9.8 % over off on every run.
- These are the DEFAULT bench builds (debug palette). The real stock figure 5.89 is disk BC0's (M3_DEBUGPAL=0,
  BN_NOIK=1, BN_DATA2=1; rec/hw/2026-12-01d, build 791448): a ratio carried over to it is an EST. (about 6.5 real
  on the duo1 runs).
- A full 2P bot stage on the chip product (m11i1): 7.579 -> 8.259 r/s, not the same game (the stage ended at
  186.8 s against 198.3 s): not a clean A / B.

### 9.8 C1's premise (m11c1, read-only; READ build/m7/opt/c1_premise.md)

(W has since been MEASURED on the stock A1200: about 40k CCK a render, not the 73-82k estimated below; see 9.15.)

FEASIBLE WITH FIVE CHANGES, no redesign; not as is:

1. r_list and the palette conversion after chain N's end;
2. the cell cache's release at the chain's end;
3. the chain-buffer rule: one buffer, one round, N+1's link waits;
4. r_wswap's compare and the accounting;
5. waits on the rare paths (a big render, .terr, pf_alloc's second pass).

- C1 adds no DMACON write.
- The gain holds only if the real STOP wait W beside the chain is 73-82k CCK a render (PUAE sampled 43.2k). EST.
  r/s = 3,546.9k / (599.8k - W / 0.63): W 60k -> 7.0, 35k -> 6.5. W is NOT measured on the stock A1200.
- To measure it first (proposal; built since, 9.12): flag CEIL_WT in the CEIL build, r_main.s only, EST. 70-90
  bytes, 0 relocation entries; the CEILING page's rows BL K / BL T become WT K / WT T; one CEIL_BOT full-stage
  game.
- The rule: W >= 60k: C1 first; 35-60k: after C3 and the caches; under 35k: drop C1.
- The fallback C2 (spr_prefetch beside the chain) needs change (4), the r_pal split and the start test only.

### 9.9 The caches' joint replay (m11r1, offline; EST. on MEASURED PUAE traces)

Sources: build/m7/opt/replay.md, build/m7/opt/m11r1/grid.tsv, sim.py, cost.py. STAGE 1's MIX ONLY, one section;
no size is fixed by it.

- Validated at today's sizes (ring 335 units, 768 tile entries): tile requests and composed classes equal in 4,700
  of 4,700 renders, tile misses 39,083 against 39,077.
- The two caches are independent on the tile misses (-0.7 to +2.2 %).
- The ring first, but only to about 470-535 units (27-40 KB with the index): its gain is the end of the overflows
  (pieces drawn one by one: 8.3 a render today, 0.7 at 470, 0 at 670); after that every byte to the tile cache
  (0.28-0.33 r/s per 100 KB at its first step, 0.18-0.26 after).
- Bytes: a tile entry 160 chip + 10 index, a ring unit 160 + 40.
- EST. real r/s (R0 5.91):

| added | ring units | tile entries | low | high |
|---|---|---|---|---|
| +50 KB | 410-500 | 973-868 | 6.12-6.14 | 6.21 |
| +105 KB | 470-535 | 1,226-1,150 | 6.26-6.27 | 6.38 |
| +200 KB | 500-585 | 1,750-1,650 | 6.44-6.45 | 6.60-6.61 |
| the plan's pair, 121.4 KB with the index (not 105) | 670 | 1,088 | 6.26 | 6.39 |

- Limits: the ring's case rests on one EST. unit cost (a piece drawn one by one 1,035-1,235 CCK); the real
  machine's longer renders pin and keep more units, so the overflows may end at a larger ring.

### 9.10 The multi-section load (m11s1, a plan; READ build/m7/opt/multisection.md)

- No new recording is needed: rec/inp/duo1.inp is the whole game (149,002 frames, P2 the helper bot); 3b at MAME
  frames 34,420-50,167 (play 15,669 vbl), 5c at 92,340-101,581 (9,206 vbl); both players in play 99.6 % / 99.1 %.
- From power-on the build is over the 590 KB bank (3b 56 KB, 5c 141 KB over); from a MAME start state 3b fits with
  a 256-record trace ring (540 KB) and 5c with the full ring (515 KB).
- Missing (EST. lines): a flagged start path in hal.s (40-80), m2.py --start-state (60-100), a frame window on the
  scenario source in stores.py (5-10), an m2phases.py entry (15). EST. 3 agents, about 7M tokens.
- It would be the port's first run of a later stage. Decided: 9.3 (9)-(11).

### 9.11 Cost of session 11 so far (MEASURED)

Agents 29.4M tokens: m11c1 3.31, m11i1 7.72, m11r1 3.61, m11s1 3.68, m11i2 3.06, m11i3 4.15, m11i4 3.83. m11i1
and m11i4 were ended by the 200k context cap, both with their steps done.

### 9.12 The stock measuring disks (m11h1; RUN 2026-12-08, read in 9.15)

Sources: build/m7/opt/m11h1_note.md; build/m7/hw5/ with runsheet.md, m7h.txt, sha1.txt.

- The counter W under CEIL_WT (a flag of the CEIL measuring build): src/hal/r_main.s +49 -1 lines (r_wtop /
  r_wtcl / r_wt0; calls in r_early and r_vertb; r_bltacct's MS_BLS add under ifnd CEIL_WT), src/hal/sndmeas.s +4
  (the CEILING page's rows BL K / BL T become WT K / WT T: under CEIL_WT the page no longer shows the blitter
  rows); 88 bytes with the flag.
- r_vertb closes the interval at hal_irq_t0 (the handler's entry stamp: no over-count); the interval also needs
  ST_TICKS != SN_TICK.
- Bytes: scen_sha ok (26 ADFs); the CEIL bot disk without CEIL_WT and with M7O_OFF=1 = hw4's disk F
  (5134421d...).
- MEASURED PUAE a1200, full-stage bot games: W = 38.9k CCK a render (9.7 % of the time, 8.83 r/s) with M7OPT,
  38.7k (8.9 %, 8.15 r/s) with M7O_OFF=1, against the profile's 39.6k / 8.8 %.
- The counter's cost: MEASURED PUAE -0.36 % / -0.26 % on the attract DEMO record; EST. under 0.1 % on the stage.
- The disks (B1 / B2 = BC0's options + M7OPT=1; B2 also M7O_NO_FLIP=1):

| disk | file | SHA-1 | PUAE runs 1 / 2 / 3 / 4 (MEASURED PUAE) |
|---|---|---|---|
| W1 | 1_M7_wt_m7opt.adf | 20a95098... | - |
| W2 | 2_M7_wt_off.adf | 201cfecb... | - |
| B1 (build 405339) | 3_M7_bench_m7opt.adf | 44857334... | 14.87 / 14.84 / 8.27 / 8.26 |
| B2 (build 817422) | 4_M7_bench_noflip.adf | 7fbb78a5... | 14.83 / 14.79 / 8.17 / 8.17 |

- C5 by B1 against B2 in PUAE: +1.2 / +1.1 % on the duo1 runs (3 / 4), +0.3 / +0.4 % on the m1 runs (1 / 2).
- The run: about 50 min, 28 of them unattended, no board swap; games first (disk 1 two games, disk 2 one), then
  the two benches (about 14 min each); files to rec/hw/2026-12-09a/.
- It decides: W >= 60k C1 first, 35-60k C1 after the caches, under 35k C1 dropped; B1 against 5.89 = M7OPT's real
  gain; B2 against B1 = C5 (keep it above +0.5 %).
- Open: deferred 199.

### 9.13 The 3b measuring load (m11s2, m11s3, m11s4, m11s5; MEASURED PUAE, a1200)

READ build/m7/opt/m11s2_note.md, m11s3_note.md, m11s4_note.md, m11s5_note.md. The load's files are under
build/m7/opt/s3b/ (ROM-derived, gitignored). It is the port's first run of a later stage.

- The scenario: duo1 carried on to vbl 50,200 (a new MAME playback with the P2 helper; 10,944 events). PROVED: the
  scripted MAME run's work RAM equals the playback's at 194 of 194 dumps.
- The start: vbl N = 34,420, the only frame-wait vbl before 3b's load tick (34,421-34,497). The start state is a
  MAME reference dump at N; sprite RAM moves to $1D0000 and ONE long (A5+$0C76) is relocated.
- tools/build/stores.py: the scenario key "store_frames" (a frame window; 5 insertions, 2 deletions).
- The fit (room S1+S2+S3 = 569,344 bytes; the tables from N 51.3 KB): 3b whole does not fit with a trace ring (25
  KB over with 256 records, 124 KB over with 1,024); it fits whole without a ring (7.5 KB spare); a 256-record
  ring fits to vbl 47,098, a 1,024-record ring to vbl 44,449. 5c's store is 428,910 bytes (its load is not made:
  deferred 203).
- The start path (m11s3): src/hal/hal.s, one `ifd SCEN_START` block of 32 lines in hal_boot; tools/build/m2.py
  `--start-state STATE.json` and `--end-vbl V` (about 95 lines, inert without them). For measuring loads only
  (deferred 201).
- PROVED on the exact build of the window N..44,449, old path: lockstep 111 of 111 dumps equal in all strict
  regions; m2check 100 of 100 pictures MAME-exact, no missing tile. One divergence and one fix on the way (the
  counters are set after the boot halt); the start tick count is 32,187. scen_sha ok (26 ADFs); the playable chip
  and fast ADFs keep their bytes (cmp).
- PROVED on the M7OPT path too (m11s5): the exact build with M7OPT=1 on the same window, all four sub-steps on:
  lockstep 111 of 111 dumps equal, 100 of 100 pictures renderer-exact and MAME-exact, no missing tile.
- tools/build/m2phases.py `run --load FILE.json` (m11s4; +18 lines, inert without it). The trace store was remade
  with the S3 reserve (e44443_r131584: the window ends at vbl 44,443).

The first runs, window vbl 34,500..44,300 (9,800 vbl), MEASURED PUAE a1200, the timing and trace builds in sync;
ph1c = stage 1 (9.5):

| | 3b M7OPT on | 3b off | ph1c on | ph1c off |
|---|---|---|---|---|
| renders per second | 7.520 | 6.735 | 8.537 | 7.770 |
| FE mean a render (CCK) | 198,441 | 234,645 | 179,926 | 207,094 |
| shown frames, 9+ class | 23.3 % | 34.3 % | 17.5 % | 23.2 % |
| tile misses a render / CCK a miss (trace build) | 38.4 / 1,343 | 39.4 / 1,685 | 32.6 / 1,369 | 34.1 / 1,689 |
| blitter phase a render; logic a tick | 141,065; 28,836 | 141,339; 28,068 | 133,993; 25,478 | 135,777; 25,027 |

- 3b against stage 1 (off / on): r/s -13 % / -12 %, FE +13 % / +10 %, tile misses x1.16 / x1.18 at the same CCK a
  miss, spr_emit +24 % / +33 %, the cache pass +15 % / +20 %, logic a tick +12 % / +13 %, the blitter +4 % / +5 %.
  Lighter on 3b: the playfield (pf_prepare -21 % / -27 %).
- The flag on 3b: r/s +11.7 %, FE -15.4 % (stage 1: +9.9 % r/s).
- Open: the object counters read 0 in M7OPT builds (deferred 193). An "off" build is one WITHOUT M7OPT=1: with
  M7OPT=1 and M7O_OFF=1 both defined the new path is assembled (src/hal/hal.s 33, tools/build/m2.py 973; deferred
  202).

### 9.14 The caches' replay on 3b (m11s5, offline; EST. on MEASURED PUAE traces)

READ build/m7/opt/replay_3b.md, m11s5_note.md, m11s5/grid.json. ONE window of ONE section (3b, vbl 34,500..44,300,
the timing build's old-path render sequence, PUAE): no size is fixed by it.

- The object lists were dumped by m10p5's probe in a scratch copy (46,336 records, none lost, all 1,295 window
  renders; the probe costs +2.1 % front end).
- The replay is exact at today's sizes (ring 335 units, 768 tile entries): tile requests, tile misses (46,194),
  composed accesses and misses equal in 1,314 of 1,314 renders.
- RESULT: the same order as stage 1 (9.9): the ring first, to 470-535 units (+27 to +40 KB with the index), then
  the tile cache; the two caches are independent on the tile misses (-0.3 to +2.2 %). 3b gains more from each step:

| a render | 3b | stage 1 |
|---|---|---|
| share of renders of 9+ frames | 36.1 % | 25.5 % |
| tile misses today (335 : 768) | 35.08 | 30.14 |
| pieces drawn one by one today, mean / 9+ | 13.0 / 28.9 | 8.3 / 24.3 |
| the same at ring 470 / 535 / 670 (mean) | 1.43 / 0.25 / 0.02 | 0.68 / 0.11 / 0 |
| saved at ring 470, PUAE CCK | 10.0-12.9k | 6.8-9.0k |
| tiles 1,088: misses; saved | 29.99; 9.0-9.1k | 25.93; 7.4-7.5k |
| pair 535 : 1,088 (94 KB): saved; EST. r/s low / high | 20.7-24.2k; 6.35 / 6.50 | 15.5-18.0k; 6.24 / 6.35 |
| units pinned + kept over two renders, mean / p90 / max | 262 / 369 / 475 | 241 / 335 / 489 |
| renders with more than 335 units pinned + kept | 18.5 % | 10.0 % |

Best pairs on 3b's mix, r/s low / high (an EST. of an EST.: the unit costs, the model's R0 5.91 and the phase
factors are stage 1's):

| added memory | ring (units) + tiles (entries) | EST. r/s low | EST. r/s high |
|---|---|---|---|
| +50 KB | 470 + 903 | 6.20 | 6.31 |
| +105 KB | 470-585 + 1,226-1,091 | 6.36-6.37 | 6.51-6.52 |
| +200 KB | 500-585 + 1,750-1,650 | 6.59-6.60 | 6.79-6.81 |

- THE BANK: on stock, area 3b is 3.6 KB short of the bank even alone at today's sizes (plan.md item G): no room
  for a larger cache there without a smaller section load or fast RAM.
- Not measured: a section change inside the window; the lists at M7OPT's faster pace or at the real machine's
  slower one.
- Open: deferred 204 (the order settled on two loads; the sizes wait for the memory map, decisions 5 and 6, and
  for room in 3b's bank).

### 9.15 The stock run of the hw5 disks: W, M7OPT's real gain, C5 (MEASURED stock A1200; rec/hw/2026-12-09a, run 2026-12-08 evening; session 11)

- The run (READ rec/hw/2026-12-09a/m7h.txt, all lines ok): stock A1200, the TF1260 out (the result files' SYS lines:
  cpu 68020, chip 2048K, fast 0K). Disk 1 (CEIL_WT, M7OPT on): G1 and G2, two full stage-1 games with the bot as P2,
  no power-off between them; disk 2 (the same, M7OPT off): G3; each about 3 min, P2 joined and did not continue, no P
  press before the bonus. Disk 3 (bench, build 405339, M7OPT) = C1; disk 4 (bench, build 817422, M7OPT without C5) =
  D1: four runs each, saved. The two table photos were not taken: the saved files are the result
  (c1_RESULT01.TXT, d1_RESULT01.TXT, written after run 4 of 4).
- The pages: 12 photos, read by the lead; shot a and shot b of every page equal in every cell; the author's own
  WT K readings in m7h.txt equal too. No second transcriber. Facts file build/m7/opt/lead/hw5/hw.tsv.

| 2P record (MEASURED) | G1 disk 1 M7OPT | G2 disk 1 M7OPT | G3 disk 2 off |
|---|---|---|---|
| r/s | 6.45 | 5.76 | 5.52 |
| renders; frames | 1277; 9894 | 1172; 10158 | 1112; 10053 |
| LAST 1F / 2F / 3F / 4F+ | 66 / 45 / 137 / 1029 | 37 / 45 / 120 / 969 | 33 / 40 / 128 / 910 |
| FE K a render | 266.4 | 290.8 | 317.9 |
| **WT K a render (W)** | **39.8** | **41.1** | **38.9** |
| LG K a tick | 29.0 | 31.0 | 29.6 |
| FE T / WT T / LG T (% of time) | 48.3 / 7.2 / 37.0 | 47.2 / 6.6 / 38.9 | 49.4 / 6.0 / 37.6 |
| MEAN / WORST | 2.92 / 20.74 | 2.92 / 20.03 | 2.88 / 25.62 |

  CEIL reads 0 and M / C / B read S / 0 / 0 on every page. G3's pages also hold a DEMO record (the attract ran before
  the game): r/s 32.12, 788 renders, 1228 frames, FE K 75.4, WT K 8.3, LG K 6.9, FE T 68.1, WT T 7.5, LG T 9.6,
  MEAN 2.38, WORST 7.53.
- **W is about 40k CCK a render on the stock A1200** (39.8 / 41.1 with M7OPT, 38.9 off), the same within 6 % in
  three games whose r/s differ by 17 %. PUAE's counter said 38.9k (M7OPT) and 38.7k (off) (9.12): PUAE is right
  about W. The premise's "real W EST. 73-82k (0.63 x B)" (9.8) is refuted: the real wait is half of it.
- **The gate (9.8; runsheet.md): 35 to 60k: C1 comes AFTER the caches.** The model at W = 40k: EST. 6.61 r/s from
  R0 5.92 (+11.7 %) if all of the wait is hidden, about half of that if half is: the road table's LOW column for C1
  (9.2), not the high one. A cross-check from the page itself: WT T / FE T = 14.9 % / 14.0 % / 12.1 %: the most
  the front end can gain from the wait. C1's first stage (measure W on stock) is done by this run.
- The full-stage games do not measure the flag: OFF games 5.52 (G3), 5.64 (G5, 8.2), 6.19 (H1, 8.7); M7OPT games
  6.45 and 5.76: the spread between games is as large as the gain. The bench is the measure:

| bench run (MEASURED stock A1200, one run each) | BC0 (rec/hw/2026-12-01d, build 791448) | disk 3 M7OPT | gain | disk 4 no C5 | C5 = disk 3 / disk 4 |
|---|---|---|---|---|---|
| 1 m1:seq | 10.69 | 11.91 | +11.4 % | 11.88 | +0.25 % |
| 2 m1:ovl | 10.64 | 11.98 | +12.6 % | 11.81 | +1.44 % |
| 3 duo1:seq | 5.89 | 6.50 | +10.4 % | 6.44 | +0.93 % |
| 4 duo1:ovl | 5.87 | 6.46 | +10.1 % | 6.40 | +0.94 % |

  The same build options as BC0 (M3_DEBUGPAL=0, BN_NOIK=1, BN_DATA2=1). Front end, mean a render: 159k -> 136k
  (run 1), 159k -> 134k (run 2), 298k -> 259k (run 3), 297k -> 259k (run 4): -13 to -16 %. The blitter (51-56k
  sequential) and the logic (22-23k a tick m1, 25-26k duo1) unchanged. Latency, mean: 9.39 -> 8.60 frames (run 3),
  5.66 -> 5.18 (run 1).
- **M7OPT's real gain: +10.1 to +10.4 % in 2P (5.89 -> 6.50, 5.87 -> 6.46), +11.4 to +12.6 % in 1P.** PUAE had said
  +8.9 to +9.8 % (9.7): the real gain is a little larger. The EST. "about 6.5 r/s" is met.
- **C5 is kept:** +0.9 % on both duo1 runs (the bar set before the run: drop under about +0.5 %), +0.25 / +1.44 %
  on m1. PUAE had said +1.1 to +1.2 % on duo1 and +0.3 % on m1 (9.12's B1 / B2): the fear that the real gain would
  be a third of PUAE's did not come true.
- Limits: one run a disk (the bench's run-to-run spread on the real machine is not measured by this run); one
  reader for the pages (two shots each).
- What is open after it (the author's words wait): the memory map and the cache sizes (C4 + C15; item G of the
  plan, 9.14: on stock the bytes come from the bank only: the attract out of stage 1's set frees EST. 196 KB there,
  a per-section load EST. 36 KB in 3b less the 3.6 KB it is short); then C1's build (EST. 16-26M tokens for its
  stages S1-S5 and one hardware round); 5c's load.

### 9.16 The cache block's map and the sizes that fit (m12p1 read-only, m12i1 the defines; READ / MEASURED emulator-side; session 12, 2026-12-08)

- The size defines existed: SPR_TC_N (tile entries) and SPR_OC_CAP (ring units), src/hal/spr.s. Bytes with the
  index: 170 a tile entry (160 + 10), 200 a ring unit (160 + 40). Today 768 : 335 = 197,560 bytes.
- **The tiles and the ring sit in ONE contiguous block**, TCACHE + OCACHE = 249,600 bytes = 1,560 slots of 160,
  boxed in by game addresses (SCROLL $0C0000 below, TFLAGS $0FF000 / PALETTE $100000 above): it cannot grow in
  place. Today the block also holds the renderer's CPU data (SPR_DATA, 73,120 bytes): 1,103 slots (176,480 bytes)
  plus SPR_DATA fill it exactly.
- Larger sizes: SPR_DATA (one block, 78.5-84 KB at the larger sizes) moves out into the bank's free tail in S3
  (`--define SPR_DATA=`, SPR_DATA_SIZE, SPR_IN_STORE=1). No define reaches tools/build/m2map.py: the map is static.
- Limits: ring <= 1,351 units; tiles + ring <= 32,767 and >= 1,024 (MAP_PIECE_MAX); the hash buckets are fixed.

| size | ring : tiles | bank bytes more | fits the block? |
|---|---|---|---|
| today | 335 : 768 | - | - |
| A | 470 : 768 | +27.0 KB (78,520 in one piece: SPR_DATA moves out whole) | yes |
| B | 535 : 1,088 | +94.4 KB | no: 1,623 slots |
| B' | 536 : 1,024 | +83.7 KB (86,016 reserved) | yes: the block's maximum |
| C | 585 : 1,700 | +208.4 KB (116,000 of slots beyond the block, SPR_DATA 92,440) | no: its tiles alone are 272,000 bytes |

  The other split of B''s bytes, 472 : 1,088, replays to the same r/s (stage 1 6.22-6.32, 3b 6.31-6.44 against
  6.21-6.32 and 6.31-6.45). The author (decision 16): "Ok, build [A] and B' first, then we'll see about C".
- The measuring sets: ph1c and the 3b load already run on the replay's own tiles (no attract set): S3 free 134,812 /
  131,780 bytes in the time builds. The bench had the set m2 hard-coded (the whole attract; 4,052 bytes free).
- For the product (EST., arithmetic on the equates): even A needs about 78 KB of contiguous bank bytes, because
  SPR_DATA moves out whole; area 3b's bank has about 32 KB (deferred 208).
- m12i1's changes: src/hal/spr.s (+8 -5: with SPR_DATA given the ring starts right after the tiles for any tile
  count, equal to before at 1,024; a `fail` when SPR_DATA overlaps the trace ring; `ifnd SPR_TRACE_N` around the
  ring's size); tools/build/m2.py (+24: refuses a build whose store reaches into SPR_DATA..SPR_DATA +
  SPR_DATA_SIZE); tools/build/m2phases.py (+19 -7: `run --ring-n N`, default 1024; drops a doubled SPR_IN_STORE=1);
  tools/build/bench.py (+3 -1: `build --store X`, default m2; the store does not enter the build id).
- The size strings: A = `SPR_TC_N=768 SPR_OC_CAP=470 SPR_DATA=1966080 SPR_DATA_SIZE=86016 SPR_IN_STORE=1`;
  B' = `SPR_TC_N=1024 SPR_OC_CAP=536` with the same three SPR_DATA defines (SPR_DATA = $1E0000).
- Proofs (MEASURED, emulator-side): scen_sha ok (26 ADFs) and the playable chip / fast ADFs byte-equal after every
  step; planted overlaps refused; the flagged duo1_stage1 exact job against MAME at B' and at A: lockstep 24 of 24,
  m2check renderer_exact 20 / mame_exact 20 of 20 each. The lead's chk.sh (default sizes, M7OPT=1;
  build/m7/opt/lead/m12i1/result.txt): scen_sha ok; the s11 proofs ok; m2accept fast 86 jobs, no unexpected exit
  code, 205 of 205 dumps equal, 165 of 165 renderer-exact and MAME-exact; m2accept chip the same but build_play
  rc 1 (known: deferred 189); the planted faults detected; the working tree unchanged by the run.

### 9.17 PUAE at each size (MEASURED PUAE a1200; M7OPT=1 M3_DEBUGPAL=0 R_OVERLAP=1; trace ring 256 at A and B')

| load | ring : tiles | replay's gain (EST., 9.9 / 9.14) | PUAE r/s | PUAE gain | FE CCK a render | FE p95 | tile misses a render: replay / PUAE | object misses a render |
|---|---|---|---|---|---|---|---|---|
| ph1c | today 335 : 768 | - | 8.537 | - | 179,926 | 374,241 | 30.14 / 27.88 | 3.62 |
| ph1c | A 470 : 768 | +2.4 to +3.4 % | 8.883 | +4.1 % | 170,024 | 342,061 | 30.30 / 27.55 | 3.19 |
| ph1c | B' 536 : 1,024 | +5.1 to +6.9 % | 9.172 | +7.4 % | 160,909 | 319,932 | 26.68 / 23.61 | 2.96 |
| 3b | today 335 : 768 | - | 7.520 | - | 198,441 | 368,835 | 35.08 / 32.92 | 4.40 |
| 3b | A 470 : 768 | +3.4 to +4.7 % | 7.929 | +5.4 % | 183,235 | 332,667 | 35.13 / 32.12 | 3.80 |
| 3b | B' 536 : 1,024 | +6.8 to +9.1 % | 8.261 | +9.9 % | 171,586 | 301,639 | 30.78 / 27.69 | 3.51 |

- Runs (report.json each): ph1c today build/m7/opt/m11i4/on, A build/m7/opt/m12i1/ph_A, B' build/m7/opt/m12i1/ph_B;
  3b today build/m7/opt/m11s4/on, A build/m7/opt/m12/3b_A, B' build/m7/opt/m12/3b_B.
- The replay ran on the old path's render sequence (before M7OPT) with R0 = 5.91 r/s; PUAE's gains are above its
  upper end at every point.
- Not measured (deferred 207): the pieces drawn one by one (no counter in the build; the replay said stage 1 8.33 ->
  0.68 -> 0.11 a render, 3b 13.02 -> 1.43 -> 0.31; the trace's object misses a render are the nearest measured
  figure) and the 9+ class (FE's 95th percentile is given instead).

### 9.18 The cache-size bench disks (m12h1; MEASURED PUAE; build/m7/hw6)

- The bench's own set, build/m7/opt/m12h1/store/: the union of m1_stage1's and duo1_stage1's tiles from frame 0:
  5,863 sprite + 1,469 tilemap tiles; S1 free 8, S2 free 68, S3 used 8,930 (the used end $1D62E2 is 40,222 bytes
  below SPR_DATA at $1E0000). The set's proof: the missing-tile counters e_decmiss = 0 and w_decmiss = 0 on all four
  runs of U, A and B' in PUAE (not a frame compare).
- The disks: 1_M7_bench_szA.adf = A, id 100862; 2_M7_bench_szB.adf = B', id 782651; 3_M7_bench_m7opt.adf = hw5's
  disk 3 copied, id 405339; 4_M7_bench_ctl.adf = U, the control (the new set at today's sizes 335 : 768), id 970248.
  The ids: bench.py's rule plus a hash term of the store's files, passed as --build-id. Today's tree rebuilt at disk
  3's recipe with id 405339 is byte-equal to hw5's disk 3.

| run (MEASURED PUAE, bench.py emu --model a1200; r/s) | disk 3 | U | A | B' | U vs disk 3 | A vs U | B' vs U |
|---|---|---|---|---|---|---|---|
| 1 m1:seq | 14.871 | 14.913 | 15.149 | 15.523 | +0.28 % | +1.58 % | +4.09 % |
| 2 m1:ovl | 14.843 | 14.774 | 15.135 | 15.496 | -0.46 % | +2.44 % | +4.89 % |
| 3 duo1:seq | 8.271 | 8.271 | 8.638 | 8.929 | 0.00 % | +4.44 % | +7.96 % |
| 4 duo1:ovl | 8.258 | 8.215 | 8.603 | 8.907 | -0.52 % | +4.72 % | +8.42 % |

- The control disk is needed: U is -0.52 % from disk 3 on run 4, past the 0.5 % line, so A and B' are read against
  U. On run 3 U equals disk 3 in every counter (1,397 renders, 39,624 tile misses). PUAE repeats a disk exactly
  (disk 3's RESULT01.TXT cmp-equal to session 11's).
- Not looked into (deferred 206): why the overlap runs part by a few renders between U and disk 3; m12i1's step-6
  control against the older build/accept/proof/adf differs at byte 5 (the recipe itself was proved byte-equal to
  `m2.py --all`'s ADF).

### 9.19 The stock run of the hw6 disks: the caches' real gain (MEASURED stock A1200; rec/hw/2026-12-09b, run in the night of 2026-12-08/09; session 12)

- The run (READ m7h.txt: A1, B1, C1, D1 ok, "All runs done", X1 ok; the minutes and file names left empty): every
  result file says "Written after run 4 of 4", 68020, chip 2048K, fast 0K. Read by the lead from the four saved
  files with build/m7/opt/m12/hw6read.py: one reader, no photos.

| run (r/s; changes in the window) | disk 3, 09a | disk 3, 09b | U control | A 470 : 768 | B' 536 : 1,024 | A vs U | B' vs U | B' vs A | U vs disk 3 | PUAE A / B' vs U |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 m1:seq | 11.91 (858) | 11.91 (858) | 11.91 (858) | 12.19 (878) | 12.53 (903) | +2.35 % | +5.21 % | +2.79 % | 0.00 % | +1.58 / +4.09 % |
| 2 m1:ovl | 11.98 (863) | 11.98 (863) | 11.98 (863) | 12.13 (874) | 12.44 (896) | +1.25 % | +3.84 % | +2.56 % | 0.00 % | +2.44 / +4.89 % |
| 3 duo1:seq | 6.50 (1,102) | 6.50 (1,102) | 6.50 (1,102) | 6.81 (1,154) | 7.06 (1,196) | +4.77 % | +8.62 % | +3.67 % | 0.00 % | +4.44 / +7.96 % |
| 4 duo1:ovl | 6.46 (1,094) | 6.46 (1,094) | 6.51 (1,104) | 6.74 (1,142) | 7.01 (1,188) | +3.53 % | +7.68 % | +4.01 % | +0.77 % | +4.72 / +8.42 % |

- **The caches' real gain in 2P: A +4.8 / +3.5 %, B' +8.6 / +7.7 % (6.50 -> 6.81 -> 7.06 r/s on run 3); in 1P
  A +2.4 / +1.3 %, B' +5.2 / +3.8 %.** PUAE's gain was within 1.2 points of the real one on every run (largest: A
  on run 2, +2.44 against +1.25; A on run 4, +4.72 against +3.53).
- Front end, mean k CCK a render (p95), U / A / B': run 1 136 (236) / 132 (231) / 127 (203); run 2 134 (231) /
  132 (227) / 127 (203); run 3 259 (539) / 243 (481) / 231 (461); run 4 257 (518) / 246 (485) / 232 (457). Blitter,
  mean a render: run 3 56 / 53 / 53k, run 4 124 / 121 / 119k. Latency, mean frames: run 3 8.60 / 8.26 / 8.00, run 4
  8.59 / 8.33 / 8.04. The 5th percentile of r/s in 2P: 2.94 -> 3.33 (run 3), 3.12 -> 3.33 (run 4).
- Real / PUAE r/s: U 0.799 / 0.811 / 0.786 / 0.792; A 0.805 / 0.801 / 0.788 / 0.783; B' 0.807 / 0.803 / 0.791 /
  0.787: 0.78 to 0.81 on every run of every disk.
- **The bench's run-to-run spread on the real machine is 0 changes here** (deferred 205's first limit answered):
  disk 3's four r/s and change counts equal rec/hw/2026-12-09a's; the two files differ (first at line 102), so it
  is a second run.
- The control: U equals disk 3 on runs 1-3 (the same change counts); run 4 +0.77 % (1,104 against 1,094; PUAE had
  said -0.52 %). The set / layout change alone moves a run by up to 0.8 % either way: A and B' are read against U.
- Counters: decmiss 0, renderer 0, late swaps 0, unexpected irq 0 on all 16 runs of the four disks; "sync lost
  never" and "image unchanged" on all. Tile and object misses a render are not on the bench disks (trace builds
  only).
- Bank bytes against what stage 1 can free: with the attract out, stage 1 frees EST. 200 KB (196 KB attract-only +
  4 KB free): B' fits with room, C (+208,440) is short by about 8-12 KB on that estimate.

### 9.20 The author's decisions of 2026-12-09, session 12's cost, what is open

- Decision 16 (2026-12-08): the measuring sizes are A and B'; C only on the author's word after the run.
- Decision 17: **B' (ring 536 : tiles 1,024) is the product's target wherever a level's bank has the room, built
  with the loader work (M6); C is dropped** (confirmed by the author after the lead's bank figure for C was
  corrected from 235-240 KB to about 208 KB: "C stays dropped"). Nothing about the caches is built now; a size
  between B' and C for stage 1 is M6's question (deferred 209).
- Decision 18: C1's stages S1-S4 (9.8; build/m7/opt/c1_premise.md Q5) are built next, then the author's A1200
  (bench disks with S4 on and off); S5 is decided on the real gain.
- Decision 19: session 13 is run by the lead alone (no agents), tokens before speed.
- Cost of session 12 (MEASURED: guard logs, me.py): m12p1 5.68M (47 requests, cut at both caps), m12i1 4.15M (50),
  m12h1 3.90M (43): agents 13.73M; the lead about 9.5M. The estimate was 26-36M.
- Open: deferred 198 and 204 (the sizes: decided as a target, built at M6), 206-209.

### 9.21 C1's stages S1-S4 behind one define (session 13, 2026-12-09, the lead alone; READ the code, MEASURED the sizes)

C1 (9.8) is built up to stage S4 of the premise's plan (build/m7/opt/c1_premise.md Q5), behind ONE define that is
OFF by default and is not part of M7OPT: `--define M7O_C1=n` builds the stages S1..Sn. The note is in
src/hal/hal.s; src/hal/m2api.i turns the define into the switches C1_S1..C1_S4, only where early planning is built
(R_EP = 1: the no-yield trace build has none of it and assembles as before).

- **Off = no byte changes** (MEASURED, and again after the last edit): scen_sha ok on the 26 reference ADFs; the
  playable chip / fast ADFs byte-equal to before (2bbfc8139ad2 / d357e3bc9710); the bench at hw6 disk 3's recipe
  with `--build-id 405339` byte-equal to build/m7/hw6/3_M7_bench_m7opt.adf. So disk 3's real figures (9.19) are
  the control of the next stock run and no control disk is needed.
- **S1** (r_main.s: r_wswap, r_blten, r_estart): the waiting render's done bookkeeping is made only once ITS
  chain has ended (its id is kept in r_c1w and compared with RV_CEID), and the blitter accounting counts a
  waiting render's running chain. Before S4 the compare is always true: no change of behaviour.
- **S2** (r_main.s: r_pal, r_pal2, r_plan): the palette conversion and the links leave r_pal for a late step
  (r_pal2) that r_plan calls before r_list. Game colours only (M3_DEBUGPAL = 0).
- **S3** (pf.s: pf_cflag, pf_crel; r_estart): pf_commit in two parts, the view's flag and the release of the
  cell cache.
- **S4** (r_main.s: r_echk, r_c1y, r_c1b, r_early; spr.s: spr_prefetch): the early start says yes at the chain's
  START (one round started, none waiting, a tick ended) instead of at its end. The snapshot is taken at once.
  spr_prefetch then decodes up to 32 of the tiles the snapshot's objects will miss into the staging area, and
  stops when the chain ends (the staging area was in the renderer's block already; the routine was built only
  without the sound set until now). The planning then waits for the chain's end: it is PARKED (r_yield, as a
  planning that yields to a tick) and resumed by r_early when the chain's wake-up interrupt ends the main loop's
  STOP, by the next tick end, or by a long tick's VERTB; each time it tests again. After the chain's end come the
  cell cache's release (pf_crel) and r_plan, as today. With S1-S3 alone the schedule is today's.
- **Sizes** (MEASURED): +328 bytes of code at S4 (the playable's free bytes: chip 16,028 -> 15,700, fast 14,188
  -> 13,856), no new buffer; the fast profile's relocation table stays at 610 of 640 bytes at every stage (0 new
  entries: PC-relative data, RV_CEID read through a pointer, pf_crel a wrapper of pf_commit, r_pal's head
  shared).
- **C1's own state is four variables in the code**: r_c1f (the render in hand was started at a chain's start),
  r_c1k (its planning is parked), r_c1w (the waiting render's id), r_c1p (RV_CEID's address, for spr.s). They are
  not in the block r_init clears, so r_init clears the two flags itself (9.22, the fault found).
- **Limits** (READ; deferred 212, 213): C1 is not for CEIL, BN_FORCE or BN_WTEST builds (r_render can return
  there before r_c1b and leave r_c1f set). Beside a parked planning the blitter-phase accounting under-counts
  (the bench's blt figures), FE counts the snapshot and the prefetch made beside the chain, and RV_YIELDS /
  RV_RESVB count the parks too. C6a's batch decode is skipped for a render with staged tiles. There is no counter
  of its own for the renders started at a chain's start.

### 9.22 The proofs, and the fault the long check found (MEASURED emulator-side: PUAE a1200 against MAME)

- **The exact job** (the duo1_stage1 scenario: every shown frame against the model of its own exported snapshot
  and against MAME; build/m7/opt/m13/x, x2) at each stage 1, 2, 3, 4, in pen mode and in game colours: lockstep
  24 of 24, 20 of 20 frames renderer-exact, 20 of 20 MAME-exact, 0 colour-error pixels. At S4 again on the final
  tree, in both modes: the same.
- One flagged frame, a matter of the checker (deferred 210): S4's first build in game colours had frame vbl
  11100 flagged "mismatch border" with the picture and both display lists whole. That frame's stripe value was
  $00F (the frame counter 12303 and $FFF), the one value tools/amiga/m2check.py reserves for "not a stripe" (pen
  0's colour): 1 frame in 4,096 collides. The final build shows other ticks and has no such frame.
- **Pictures of two builds are not comparable**: 10 to 14 of the 24 dump pictures of S1-S3 differ from the off
  run's, because a few bytes of code shift which tick a render shows (the checks' tags differ). The proof is the
  exact job, not a picture compare.
- **m2accept with S4** (the lead's chk.sh with the define added: build/m7/opt/m13/chk4.sh; fast in pen mode,
  chip in pen mode, fast in game colours): each 205 of 205 dumps equal, 165 of 165 frames renderer-exact and
  MAME-exact, 0 store misses; the controls keep their margin (duo1_stage1: the true run 26 of 26, the five
  mutants 0 to 19 of 26); scen_sha ok; s11acc as in every earlier run (15 ok lines, the 7 expected fail lines).
  The chip run's build_play step fails as before (deferred 189). Run twice with the same totals: on the tree
  before the r_init fix (build/m7/opt/lead/m13c1) and on the final tree (lead/m13c1b; src/ and tools/ unchanged
  across the run by their diff's hash).
- **The fault found (S4's first failed proof)**: in that check's default bench (pen mode) both 2P runs ended
  with 0 renders. Cause: the bench restarts the HAL between its runs (hal_restart, r_init); r_init cleared the
  renderer's variables but not C1's flags in the code; a planning parked at the restart left r_c1f set, and the
  next run's first render waited in r_c1b for a chain end that never comes. The game-colour bench (the one for
  the disk) had passed its four runs in PUAE by the luck of its timing: on the real machine it could have hung
  at a run boundary. Fix: r_init clears r_c1f and r_c1k (4 instructions, define-on builds only). After it
  (build/m7/opt/m13/fx): the same default bench renders in all four runs (2P: 1,615 and 1,625 renders; late
  swaps, decmiss and unexpected irq 0); the off builds are byte-equal again; the S1-S3 bench is byte-equal (the
  fix touches S4 only). The playable build has no restart (hal_restart is the bench's).
- A second thing that check showed (deferred 214): the default bench's ONE report buffer cannot hold a report
  with S4 (the result file is cut without its end mark and bench.py refuses it); the bench disks use two buffers
  (BN_DATA2=1) and are whole.
- **The playable with S4** (hw7's disk 3) in PUAE, a smoke test beside the off playable (no input: the title and
  the attract's screens, no characters on them; 12,000 frames each; build/m7/opt/m13/smoke): both run to the end,
  no crash, 0 missed renders, 0 unexpected interrupts; 6,972 renders off, 6,988 with S4; mean latency 1.64 ->
  1.87 frames. **But with S4 the game loses a frame 10 times in 9,250** (the frame counter and the game's
  vertical-blank count end 10 short; off: 0), each time at a scene set-up, and the tick overruns rise from 18 to
  50 (ticks 9,234 -> 9,192). Read from the frame log: a scene's first picture has a chain of about 14 frames; S4
  takes the next snapshot beside it, and the snapshot (made with the vertical-blank interrupt held off, as
  always) then lasts more than a frame in PUAE, which slows the processor beside the blitter; one interrupt is
  lost and the next tick starts two frames late. With the define off an early snapshot is only taken once the
  chain has ended. The bench loses no frame (3,601-3,602 and 8,444-8,447 frames a run, as the control). Whether
  the real machine does it is open: by c1_premise.md the real processor is not slowed beside a blit as PUAE's
  is. NOT FIXED (deferred 217); it is on the run sheet as a thing to watch.
- In the bench the Amiga-only overruns (vertical blanks that find the main loop busy where the arcade's waited)
  rise with S4: 0 / 0 / 95 / 115 -> 823 / 811 / 2,036 / 2,036 of 3,601 and 8,360 ticks. The main loop is then not
  idle: it runs the snapshot and the prefetch beside the chain. The bench's ticks and frames are whole.
- The session's rule: a stage that fails its proof twice stays out. S4 failed one listed proof (the restart,
  fixed) and passes all of them on the final tree. The smoke test is the lead's extra check, not a listed proof,
  and what it shows is not fixed: whether S4's disks are run as they are is the author's decision.

### 9.23 PUAE: the premise said / PUAE says (MEASURED PUAE a1200; the bench at hw6 disk 3's options)

Renders per second, the bench's four runs (1-2 one player, 3-4 two players; build/m7/opt/m13/bench and fx):

| | run 1 | run 2 | run 3 | run 4 |
|---|---|---|---|---|
| the control (hw6 disk 3, id 405339) | 14.871 | 14.843 | 8.271 | 8.258 |
| S1-S3 (id 92431) | 14.843 | 14.829 | 8.256 | 8.155 |
| S4, the first build (id 529764) | 16.412 | 16.245 | 8.858 | 8.844 |
| **S4, the final build (id 838313)** | **16.283** | **16.204** | **8.873** | **8.805** |
| S4 against the control | +9.5 % | +9.2 % | +7.3 % | +6.6 % |
| mean latency in frames, control -> S4 | 4.33 -> 5.49 | 4.34 -> 5.43 | 6.98 -> 8.30 | 6.99 -> 8.34 |

The two S4 builds differ by 12 bytes in r_init; the 0.2 to 0.8 % between them is the method's spread. On the two
loads of m2phases: ph1c 8.537 -> 9.114 r/s (+6.8 %; the first build 9.140), the 3b load 7.520 -> 7.971 (+6.0 %;
the first build 7.869).

| | the premise said (C1 whole, on stock; 9.8, 9.15) | PUAE says (S4) |
|---|---|---|
| r/s | EST. +6 to +12 % at W = 39-41k | bench +9.5 / +9.2 % (1P), +7.3 / +6.6 % (2P); ph1c +6.8 %; 3b +6.0 % |
| FE | not named | up 35 to 43k CCK a render; not comparable (note 1) |
| the STOP wait | W 39-41k, half to all of it hidden | NOT MEASURED; EST. 26-29k of it gone (note 2) |
| late swaps | only the A1200 can prove them | 0 on every run (note 3) |
| latency | not named | +1.1 to +1.35 frames (note 4) |
| code bytes, relocation entries | +0.6 to 0.9 KB, 0-2 | +328 bytes, 0 |

1. FE (the CPU time of a render) rises: the bench's 2P 186.8k -> 227.9k CCK, 1P 98.3k -> 133.4k, ph1c 179.9k ->
   222.5k, 3b 198.4k -> 238.3k. It now counts the snapshot and the prefetch made beside the chain, where PUAE
   slows the processor; the parked time is not in it. The premise's own word: "PUAE under-states the gain".
2. The wait counter (CEIL_WT) does not see a parked planning, and C1 is not built for CEIL builds (deferred
   212). EST. from the period of a render: 428.8k -> 399.7k CCK in the bench's run 3 (-29.1k), ph1c 415.5k ->
   389.2k (-26.3k), 3b 471.7k -> 445.0k (-26.7k): about two thirds of the 40k, if nothing else changed.
3. 12 bench runs, the exact jobs, m2accept; decmiss 0, unexpected irq 0, renderer-delayed ticks 0.
4. The picture shown is older: the snapshot is taken at the chain's start and the planning still starts at its
   end. This is S4's price. S5 (the planning beside the chain) is the stage that would shorten the render again
   (EST.; not built). To judge on the real machine: the bench's latency figure, and the feel of the controls on
   the playable disk (deferred 211).

- The session's line (a 2P gain under +2 %: find out why before any disk) is passed: +7.3 / +6.6 %.
- S1-S3 alone: within 0.2 % on runs 1-3, -1.2 % on run 4 (8.258 -> 8.155). Not looked into (deferred 215); the
  optional disk 2 shows it on the real machine.

### 9.24 The hw7 disks, session 13's cost, what is open

- build/m7/hw7 (sha1.txt; the run sheet runsheet.md and the short list m7h.txt; results to rec/hw/<date><letter>/,
  2026-12-09c if run on the 9th):
  1. 1_M7_bench_c1s4.adf: the bench with S1-S4 on (id 838313), byte-equal to the build PUAE ran;
  2. 2_M7_bench_c1s3.adf: optional, the bench with S1-S3 only (id 92431);
  3. 3_M7_play_c1s4_chip.adf: the playable stage-1 chip disk with S4 on, to play for five minutes and WATCH for
     flicker, wrong colours, lasting background damage, a hang, and the feel of the controls.
  No control disk: define off is byte-equal to hw6's disk 3 (stock: 11.91 / 11.98 / 6.50 / 6.46 r/s, 9.19).
- After the run, the author's decisions: S4 into M7OPT (only by the author's word); S5; then O9 (decision 7).
- Not done, as agreed: S5, the cache sizes in the product, C, 5c's load, O9, the loader work.
- Cost of session 13 (MEASURED, me.py at the docs' last edit): 89 req, read 17.73M, ctx 226k; the closing requests add
  about 0.5M. The go covered EST. 12-19M; no agents.
- Open: deferred 200 (updated), 210-217; first of all 217 (the playable's lost frames at scene set-ups).

### 9.25 The hw7 run on the stock A1200 (rec/hw/2026-12-09c; MEASURED on the real machine, one reader)

- The run: the author, 2026-12-09, stock A1200 (68020, chip 2048K, fast 0K), build/m7/hw7's run sheet as built
  (decision 20). The form (m7h.txt): A1 ok (disk 1, the bench with S4: four runs, 14 min, a1_RESULT01.TXT), A2 ok
  (none of the faults 1-5), B1 ok (disk 2, the bench with S1-S3: b1_RESULT01.TXT), P1 ok (disk 3, the playable with
  S4: one player, five minutes, to the end of the 1P bonus stage), P2-P5 ok (no flicker, no wrong colours, no
  lasting damage, no hang), P6 NO and X1 NO (the fault below), P7: scene changes "just as smooth (or rather, as
  choppy, compared to MAME) as they've always been"; no music and no sound on the stock machine, as known.
- Read by build/m7/opt/m13/hw7read.py: the two saved files against disk 3's real figures (rec/hw/2026-12-09b, id
  405339 = define off, 9.22). Both files are whole ("Written after run 4 of 4", the end mark present). All facts:
  build/m7/opt/m13/hw7_facts.md.

| run | disk 3 (off) | S1-S3 (id 92431) | S4 (id 838313) | S4 against disk 3 | S1-S3 against disk 3 | PUAE had said (S4) | real / PUAE (S4) |
|---|---|---|---|---|---|---|---|
| 1 m1:seq | 11.91 (858) | 11.95 (861) | 13.44 (968) | +12.85 % | +0.34 % | +9.49 % | 0.825 |
| 2 m1:ovl | 11.98 (863) | 11.81 (851) | 13.26 (955) | +10.68 % | -1.42 % | +9.17 % | 0.818 |
| 3 duo1:seq | 6.50 (1,102) | 6.55 (1,111) | 7.13 (1,208) | +9.69 % | +0.77 % | +7.28 % | 0.804 |
| 4 duo1:ovl | 6.46 (1,094) | 6.49 (1,100) | 7.13 (1,208) | +10.37 % | +0.46 % | +6.62 % | 0.810 |

  (r/s; the changes in the window in brackets.)
- S4's gain on the real machine is larger than PUAE's on every run: +9.7 to +12.9 % against +6.6 to +9.5 %. S1-S3
  alone are within noise (+0.3 / -1.4 / +0.8 / +0.5 %: deferred 215 answered, nothing to look into).
- Mean latency in frames, disk 3 -> S1-S3 -> S4: 5.18 -> 5.17 -> 6.02; 5.16 -> 5.21 -> 6.02; 8.60 -> 8.54 -> 9.52;
  8.65 -> 8.62 -> 9.48. S4's price is +0.83 to +0.92 frame (PUAE had said +1.09 to +1.35); the median 5 -> 6 in
  1P, 8 -> 9 in 2P (deferred 211).
- Front end, mean k CCK a render (p95), disk 3 / S4: 136 (236) / 161 (260); 134 (231) / 162 (256); 259 (539) / 286
  (559); 259 (539) / 282 (547). Blitter mean a render 51 / 26k, 88 / 35k, 56 / 25k, 125 / 46k: not comparable (the
  accounting changed with S1; deferred 213). Logic a tick 23k (1P) and 26k (2P) on all three disks; 3,601 / 8,360
  ticks on all; the logic total +2.5 % (1P) and +1.0 % (2P) with S4.
- Counters on all eight new runs: renderer 0, late swaps 0, decmiss 0, unexpected irq 0, sync never lost, the
  image unchanged. The overlap mode's deadline counter (runs 2 / 4): disk 3 1 / 478; S1-S3 10 / 500; S4 89 / 207.
  Overruns that the arcade has too: 0 / 0 / 141-151 on all.
- **Amiga-only overruns** (a vertical blank that finds a game tick still running where the arcade's had ended):

| run | disk 3 | S1-S3 | S4 | PUAE: control | PUAE: S4 |
|---|---|---|---|---|---|
| 1 m1:seq | 1 | 7 | 954 | 0 | 823 |
| 2 m1:ovl | 1 | 9 | 942 | 0 | 811 |
| 3 duo1:seq | 398 | 360 | 1,925 | 95 | 2,036 |
| 4 duo1:ovl | 426 | 391 | 1,979 | 115 | 2,036 |

  (of 3,601 frames in 1P, about 8,465 in 2P.)
- **The fault (the author, P6 / X1):** playing disk 3 in 1P, "the game was noticeably slower on single-player, but
  not the way it usually is that it skips frames; this time the action was just slower, especially when sprites
  were in the air (jumping or falling)"; the feel of the controls could not be judged because of it.
- What is established. READ (src/hal/hal.s, hal_vertb and hal_tick_end): at such a vertical blank the bench's
  replay delivers the missed body by SOFTINT at the tick's end, in the same frame, so its ticks and frames stay
  whole and the r/s figures above hold (one slip can count twice). The PLAYABLE has no such catch-up: the tick's
  end waits for the NEXT vertical blank = one game frame lost. S4's 954 of 3,601 in 1P is therefore the slow
  motion the author saw (an upper bound). MEASURED in PUAE (the playable's smoke logs, build/m7/opt/m13/smoke/
  {off,c4}/ticks.csv, the attract, no input): game frames lost 15 -> 47 in 9,250 with S4; the extra ones are the
  game's own 56-60k CCK ticks, present with S4 off too, that cross the vertical blank with S4 because they START
  late (the tick's own time is unchanged). The counter rose the same way in PUAE's bench (9.23's runs: 0 / 0 / 95 /
  115 -> 823 / 811 / 2,036 / 2,036); session 13 read that as harmless ("the loop is busy beside the chain"): WRONG
  for the playable.
- What is NOT established: which step delays the tick's start. The ticks are not longer and the renderer-delayed
  counter is 0, so the body is delivered late. The suspect, not proved: the vertical-blank interrupt held off for a
  large part of a frame by S4's snapshot path, which runs at the chain's START with the interrupt masked (deferred
  217's frames lost outright would be the same thing past one frame). No blitter wait was found in that path (by
  grep). The fault reproduces in PUAE's bench, so the cause can be found in the emulator: session 14 (9.26 on).
- The lesson, two NEW gates for any change to the schedule (deferred 218): the bench's amiga-only overruns must
  equal the control's, and a run of the playable must lose no more game frames (ticks.csv) than the control.
- What follows: S4 does NOT go into M7OPT as built (decision 21). The real gain is the case for fixing it; the fix
  may cost some of it. HEAD 0afc178 holds session 13's sources (under session 12's title). Session 13's cost at
  the read: me.py 114 requests, 20.75M (the go covered 12-19M; the stop line was passed while looking for the
  cause).

### 9.26 The cause: S4's snapshot holds the vertical blank off (session 14, 2026-12-09; MEASURED PUAE a1200)

- The instrument: a measuring build, `--define C1M=1` (src/hal/hal.s `c1m_*`, off by default, chip profile only;
  the bench has 4,180 bytes free and needs `C1M_NS=5 C1M_K=6 C1M_K2=6`). It records, per run (a slot per r_init
  call): the beam line at which each VERTB handler is entered; the line at which each released tick starts
  (hal_tick_end's exit); for every vertical blank that finds a tick still running (the bench's amiga-only
  overrun, the playable's ST_OVERRUN) what had released that tick (a VERTB on time, a VERTB taken late, a SOFTINT
  body) with the main thread's state and the interrupted PC; and the length of every snapshot (r_render's entry
  to `.tp`, the stretch with VERTB masked), apart for those taken at a chain's START. Builds and runs:
  build/m7/opt/m14/c2.sh; reader c1m.py (it finds the block by its tag in the chip dump); result c2_result.txt.
  With the define off the playable is byte-equal (2bbfc8139ad2).
- The bench at disk 3's options, S4 as run on the A1200 against the control (a slot holds the frames before the
  window too: run 1 has 4,409 vertical blanks against the window's 3,601, so 910 here is the report's 823):

| run | VERTB taken at line >= 16: control | S4 | ticks found running: control | S4 | S4's were released by: a late VERTB | a SOFTINT body | on time |
|---|---|---|---|---|---|---|---|
| 1 m1:seq | 345 | 1,052 | 17 | 910 | 442 | 430 | 38 |
| 2 m1:ovl | 369 | 1,033 | 18 | 857 | 381 | 449 | 27 |
| 3 duo1:seq | 626 | 1,568 | 102 | 2,067 | 668 | 1,238 | 161 |
| 4 duo1:ovl | 632 | 1,588 | 157 | 2,100 | 659 | 1,289 | 152 |

- The path (READ the code, then MEASURED): hal_tick_end's wait loop calls r_early at SR $2300; with S4 r_echk
  says yes at the chain's START; r_estart and r_render's snapshot (spr_snap, r_alloc, r_pal, pf_snap: each reads
  the live game state) keep VERTB masked up to r_render's `.tp`. The first late vertical blanks of every S4 run
  are let in exactly there (the interrupted PC is `.tp`'s unmask, r_render+$1F6 in the playable; state: main loop
  waiting, in the renderer's step, planning marked, C1's start flag set, a render waiting).
- How long: a snapshot ALONE takes 12-24k CCK (mean 20-22k, the longest 51-60k) in the control and in S4's
  others. Beside the running chain it takes 41-49k CCK = 0.58-0.69 frame (run 1: 632 of the 780 that could be
  timed; 262 more ran past line 156 of the next frame, where the clock reads a frame early, so they are the
  longest; the longest timed 66-72k). The processor shares the chip bus with the blitter: 2.2 times slower.
- How often: run 1 has 1,042 chain-START snapshots for about 1,170 renders. One starts when the planning before
  it has ended and its chain is strobed, anywhere in the frame; lasting 0.6 frame it crosses line 0 more often
  than not. The late vertical blanks are spread evenly from line 16 to line 224 (51k CCK), 57-126 in each band of
  16 lines. In the control the ticks start within lines 16-63 (the handler and the body); with S4 only 1,645 of
  4,409 do and the rest start anywhere in the frame.
- What it does to the tick: the body is delivered late, the tick it releases starts late and is still running
  at the next vertical blank (442 in run 1). The bench's replay then delivers the missed body by SOFTINT at the
  tick's end, so the NEXT tick starts late too and crosses again (430): the bench catches up and its r/s holds.
  The playable has no catch-up: every such crossing is a lost game frame = the slow motion of the hw7 run,
  heaviest where the game's own ticks are long (the author: "when sprites were in the air").
- The playable itself (the attract, 12,000 frames, no input): VERTB taken late 937 of 9,241 with S4 against 609
  of 9,254 off; ticks found running 53 against 19.
- So the suspect of 9.25 is confirmed, and the session-13 reading is corrected: not "the loop is busy beside the
  chain" but the vertical blank masked for most of a frame. S4's gain and its fault are one thing: the gain is
  the snapshot (20k CCK alone) moved off the critical path to the chain's side, where it takes more than twice
  as long with VERTB masked. Deferred 217 (frames lost outright at scene set-ups) is the same snapshot beside a
  scene's long first chain, past one frame.
- A second finding, NOT S4's: the control also takes the vertical blank late (345 / 369 / 626 / 632 times a
  bench run, to about line 110; the off playable's attract 609 times), from the early start at the chain's END
  (R_EP, since M2), whose snapshot is masked the same way and can start late in a frame. With the stage's 23k
  CCK ticks it loses almost nothing (17 / 18 in 1P); in the attract, whose own ticks take 56-60k, it accounts
  for 6 of the off build's 19 lost frames. Not touched (off = no byte changes): deferred 219.

### 9.27 The fix: a deadline for the start at the chain's START (session 14, 2026-12-09; MEASURED PUAE a1200)

- The rule stays as it was: the renderer never delays a tick. The fix is all under C1_S4 in src/hal/r_main.s
  (+192 bytes with M7O_C1=4: the playable's chip profile has 15,508 bytes free, 15,700 before). `r_c1d`, called
  at r_echk's yes, allows a start at the chain's START only when the chain still runs AND no VERTB is pending
  AND (312 - the beam line) x 227 CCK >= the predicted snapshot x 1.125 + C1_DMARG (4,096). The prediction
  `r_c1q` is the decaying maximum of the measured chain-START snapshots (`r_c1u` at r_render's `.tp`: the larger
  of the new one and the old less a sixteenth; it starts at C1_Q1, its ceiling is C1_QMAX = 56,000; r_init
  resets it). A start at the chain's END is not tested: that is the schedule without S4.
- The first proof FAILED (build/m7/opt/m14/f2_result.txt; the fix without the pending test): amiga-only overruns
  66 / 79 / 238 / 314 against the control's 0 / 0 / 95 / 115. The measuring twin showed why: r_early can run
  masked across line 0; r_c1d then read the beam at the frame's top, the whole frame looked free, and the
  snapshot held the VERTB that was already pending to lines 208-239 (33 of run 1's 37 chain-START snapshots).
  Correction: no while INTREQR's VERTB bit is set (the beam is read first). The second run of the proofs (f3)
  passed.
- PUAE's figures with C1_Q1 = 48,000 (the bench at disk 3's options + M7OPT; runs 1 m1:seq, 2 m1:ovl,
  3 duo1:seq, 4 duo1:ovl; late swaps, decmiss, unexpected irq and renderer-delayed ticks 0 in all four):

| build | r/s | against the control | mean latency (frames) | amiga-only overruns |
|---|---|---|---|---|
| control (id 405339) | 14.871 / 14.843 / 8.271 / 8.258 | - | 4.33 / 4.34 / 6.98 / 6.99 | 0 / 0 / 95 / 115 |
| S4 as run on the A1200 (id 838313) | 16.283 / 16.204 / 8.873 / 8.805 | +9.5 / +9.2 / +7.3 / +6.6 % | 5.49 / 5.43 / 8.30 / 8.34 | 823 / 811 / 2,036 / 2,036 |
| S4 fixed (id 165549) | 14.899 / 14.788 / 8.207 / 8.202 | +0.2 / -0.4 / -0.8 / -0.7 % | 4.32 / 4.35 / 7.03 / 7.02 | 0 / 0 / 69 / 134 |
| S4 fixed + C1_SLACK (id 561318) | 15.315 / 15.274 / 8.428 / 8.397 | +3.0 / +2.9 / +1.9 / +1.7 % | 4.70 / 4.72 / 7.35 / 7.34 | 4 / 16 / 144 / 182 |

- The loads: 3b 7.520 r/s in the control, 7.971 as run, 7.464 fixed (-0.7 %), 7.634 with C1_SLACK (+1.5 %);
  ph1c 8.537 in the control, 9.114 as run, 8.438 fixed, 8.672 with C1_SLACK. The overlap deadline counter
  (runs 2 / 4): control 0 / 443, as run 131 / 193, fixed 0 / 460, C1_SLACK 181 / 646.
- The measuring twins: chain-START snapshots a run 1,042 / 985 / 1,184 / 1,154 as run, 3 / 4 / 4 / 3 fixed,
  413 / 296 / 391 / 391 with C1_SLACK; VERTB taken at line >= 16: control 345 / 369 / 626 / 632, as run 1,052 /
  1,033 / 1,568 / 1,588, fixed 375 / 348 / 621 / 644, C1_SLACK 584 / 528 / 822 / 859.
- THE PRICE: in PUAE the fix refuses nearly every start at the chain's START. A snapshot there takes 41-49k
  CCK and a 1P tick ends near line 120 with 43.6k CCK left, so nothing fits. The fixed S4 is then the schedule
  without S4: the rule is kept, the overruns are the control's, and the gain is gone (2P: -0.8 / -0.7 %).
- The proofs of that tree (build/m7/opt/m14/f3_result.txt). Off: the playable pair 2bbfc8139ad2 / d357e3bc9710
  (byte-equal), the bench at id 405339 byte-equal to build/m7/hw6/3_M7_bench_m7opt.adf, scen_sha ok. On
  (M7O_C1=4; pair 802e8739b6d3 / 71aaed08c9a6): the exact job against MAME in pen mode lockstep 24 of 24 and
  20 of 20 renderer-exact and MAME-exact; in game colours 24 of 24 and 19 of 20, with vbl 11100 flagged by the
  checker's $00F collision (deferred 210, the same frame as in session 13). The playable's attract (12,000
  frames, no input; status overruns / frames lost by ticks.csv): off 18 / 15, S4 as run 50 / 58, fixed 19 / 16,
  C1_SLACK 21 / 18; two off builds with C1M gave 22 and 19, so one more is inside the build-to-build spread.
  The lead's check (chk4 m14c2: m2accept in three modes with M7O_C1=4): 205 of 205 dumps equal, 165 of 165
  renderer-exact and MAME-exact in each mode, every planted fault caught; its one unexpected exit code is the
  chip profile's build_play (deferred 189, known).
- The other fixes. C1_SLACK (`--define C1_SLACK=1`, a sub-switch, off by default, NOT the rule): the snapshot
  may end past line 0 by the frame less the longest recent tick (hal_last_busy, decaying a thirty-second a tick)
  less C1_SMARG (16,000). It keeps 30-40 % of the gain in 1P and under +2 % in 2P, with overruns above the
  control's. A shorter masked stretch (NOT built; EST. only): the snapshot split into a short masked raw copy
  and a conversion that can be suspended, a redesign of spr_snap / r_alloc / r_pal / pf_snap with its own
  proofs.
- What PUAE cannot say: on the real A1200 the front end grew by 25k CCK a render with S4 against PUAE's 41k
  (9.25), so its snapshot beside the chain is probably shorter (EST. about 30k CCK, NOT measured) and would fit
  after a 1P tick's end. With 48,000 as the first prediction the fix would hardly ever try there and never
  learn it. That question went to the author: 9.28.

### 9.28 Decision 22: the prediction starts at 30,000 CCK; the proofs again; the hw8 disks (session 15, 2026-12-09; MEASURED PUAE a1200)

- The decision (the author, 2026-12-09, on 9.27's table: "Option 1, fresh session"): lower the prediction's
  start C1_Q1 from 48,000 to 30,000 CCK, prove again, then a stock bench and playable. The reason is 9.27's last
  bullet, an ESTIMATE: if the real snapshot beside the chain is about 30k CCK it fits after a tick's end and the
  fix keeps hw7's gain with the rule intact; if not, the run costs no game speed. The change is one constant
  and its comment in src/hal/r_main.s. With 30,000 the test passes up to line 145 (30,000 x 1.125 + 4,096 =
  37,846 CCK), with 48,000 only up to line 56.
- The proofs again (build/m7/opt/m15/f4.sh, result f4_result_q.txt), all passed at the first try; the gates'
  limits were set before the run (amiga-only overruns at most 10 in runs 1 / 2 and 160 in runs 3 / 4; at most
  22 overruns in the attract's 12,000 frames, the off builds' spread being 18-22). Off: the pair 2bbfc8139ad2 /
  d357e3bc9710, the bench at id 405339 byte-equal to hw6's disk 3, scen_sha ok. On (pair a30c685e140d /
  cc13d10d3975; 15,508 bytes free in the chip profile, 13,668 in the fast one): the exact job in pen mode
  lockstep 24 of 24 and 20 of 20; in game colours 24 of 24 and 19 of 20 with vbl 11100's known flag (deferred
  210): as on the 48,000 tree.

| build | r/s | against the control | mean latency (frames) | amiga-only overruns |
|---|---|---|---|---|
| control (id 405339) | 14.871 / 14.843 / 8.271 / 8.258 | - | 4.33 / 4.34 / 6.98 / 6.99 | 0 / 0 / 95 / 115 |
| S4 fixed, C1_Q1 = 48,000 (id 165549) | 14.899 / 14.788 / 8.207 / 8.202 | +0.2 / -0.4 / -0.8 / -0.7 % | 4.32 / 4.35 / 7.03 / 7.02 | 0 / 0 / 69 / 134 |
| S4 fixed, C1_Q1 = 30,000 (id 992759) | 14.899 / 14.788 / 8.204 / 8.206 | +0.2 / -0.4 / -0.8 / -0.6 % | 4.32 / 4.35 / 7.03 / 7.03 | 0 / 0 / 114 / 114 |

- Late swaps, decmiss, unexpected irq and renderer-delayed ticks 0; the overlap deadline counter 0 / 459. The
  attract: 19 overruns and 16 frames lost (off 18 / 15; the 48,000 tree 19 / 16). The loads: ph1c 8.438 r/s, 3b
  7.464 r/s, both the 48,000 tree's figures. The measuring twin: chain-START snapshots a run 3 / 4 / 4 / 3
  (means 43-53k CCK, the longest 50-83k); VERTB taken at line >= 16: 375 / 348 / 621 / 644, the 48,000 tree's
  very figures.
- READING: in PUAE nothing changes, as expected. The first tries of a run measure 43-53k CCK, the prediction
  rises above what fits and the rest is refused. PUAE's gain stays under +2 % BY DESIGN; the constant only
  matters on a machine whose snapshot is shorter.
- A 1P gameplay run of the playable (new; build/m7/opt/m15/p1.sh, result p1_result.txt): the playable's build
  options with `--scenario tools/scenarios/m2_stage1_long.json` (the scripted input of the author's 1P
  recording, free running), 16,200 frames, with the define off, with the fixed S4 and with its measuring twin.
  Its LIMIT: the script runs by the vbl count, and the level's load (376 / 382 / 386 frames without a tick)
  shifts it against the game, so each build plays its own game (in-level play, checked by a screenshot): the
  same kind of play, not a like-for-like count. Frames lost outside the two loads: off 4, fixed 5, twin 5, in
  12,268 / 12,345 / 13,293 ticks; two of them are common to all three. The twin: 12 chain-START snapshots in
  the whole run (nine of 20-32k CCK, three of 44-56k), 2 ticks found running after a late VERTB.
- THE KNOWN LIMIT, seen in that twin and NOT decided: the playable calls r_init once for the whole game, and
  the prediction falls only when a snapshot is measured. After one long snapshot it can stay above what fits at
  a tick's end, and S4 is then quiet for the rest of the session. A fall with each refusal would probe again,
  but a probe can make one VERTB late by its excess, which is NOT the rule: not built. If the stock run shows
  the gain fading during a run, that is the first suspect.
- The stock disks, build/m7/hw8 (build/m7/opt/m15/h8.sh; sha1.txt; run sheet runsheet.md with m7h.txt):
  1_M7_bench_c1s4fix.adf (the bench with the fixed S4, id 992759), 2_M7_play_c1s4fix_chip.adf (the playable
  with it), 3_M7_play_off_chip.adf (the playable with the define off, byte-equal to hw7's control build). The
  sheet asks first whether the game on disk 2 is as fast as on disk 3, then for flicker, wrong colours, lasting
  damage, a hang, the feel of the controls and a change during play.
- How the bench will read on the stock A1200: near 13.44 / 13.26 / 7.13 / 7.13 r/s with amiga-only overruns
  near the control's 1 / 1 / 398 / 426 = the fix keeps the gain on the real machine; near 11.91 / 11.98 / 6.50 /
  6.46 = the real snapshot does not fit either, and S4's gain needs the snapshot's redesign (9.27). Results go
  to rec/hw/<date><letter>/ (2026-12-09d if run on the 9th).
- Not now: S5, O9, C1_SLACK on a disk, the snapshot's redesign, deferred 219's fix, the cache sizes in the
  product, the loader work. S4 becomes part of M7OPT only by the author's word after the A1200 run.
- Cost. Session 14 (the cause, the fix, its proofs; the lead alone): 7.4M against a go of 3.5-5M, the line
  raised to 8M by the author during it; its context reached 300k after long reads of hal.s / r_main.s and of
  two result files. Session 15 (this section's work; the lead alone, unattended): about 4.2M against a go of
  1.5-2.5M and a stop line of 3.5M, which was passed while the last step (chk4's verdict) was finished; 3.83M
  at request 33 (build/m7/opt/m15/state.md). Its context went from 49k to 183k, so a request cost 0.10-0.19M,
  twice what the estimate assumed.
- The lead's check of the 30,000 tree (chk4 m15c1: m2accept in three modes with M7O_C1=4; build/m7/opt/lead/m15c1/result.txt):
  passed (205 of 205 dumps equal, 165 of 165 pictures renderer-exact and MAME-exact in each of the three modes, every planted fault caught;
  its one unexpected exit code is the chip profile's build_play, deferred 189, known); src and tools unchanged across it (chk4's own whole-tree line reads CHANGED: the docs were edited while it ran).

### 9.29 The hw8 run on the stock A1200; the measuring define C1R and the hw9 disks (session 15, 2026-12-09)

- The hw8 run (rec/hw/2026-12-09d; MEASURED on the real machine; the facts: build/m7/opt/m15/hw8_facts.md). The
  author's sheet is ok on every line: the game on disk 2 as fast as on disk 3 everywhere, no flicker, wrong
  colours, damage or hang, the controls as on disk 3, no change during play (no stopwatch: not needed, the
  bench's amiga-only overruns count the same fault).

| stock A1200 | r/s | against the control | amiga-only overruns | mean latency (frames) |
|---|---|---|---|---|
| control (hw6 disk 3, id 405339) | 11.91 / 11.98 / 6.51 / 6.46 | - | 1 / 1 / 398 / 426 | 5.18 / 5.16 / 8.60 / 8.66 |
| S1-S3 alone (hw7 disk 2) | 11.96 / 11.82 / 6.56 / 6.50 | +0.4 / -1.3 / +0.8 / +0.6 % | 7 / 9 / 360 / 391 | - |
| S4 before the fix (hw7 disk 1, id 838313) | 13.44 / 13.26 / 7.13 / 7.14 | +12.8 / +10.7 / +9.5 / +10.4 % | 954 / 942 / 1,925 / 1,979 | 6.02 / 6.02 / 9.52 / 9.48 |
| S4 fixed (hw8 disk 1, id 992759) | 11.89 / 11.79 / 6.50 / 6.47 | -0.2 / -1.6 / -0.1 / +0.1 % | 2 / 8 / 359 / 385 | 5.20 / 5.23 / 8.61 / 8.65 |

- READING. Deferred 218's fix HOLDS on the real machine: no slow motion, the overruns at the control's level.
  S4's gain is GONE there too: rate, latency and front-end time (136k CCK a render against the control's 136k,
  161k before the fix) are the control's, and in every run the fixed S4 equals S1-S3 alone (run 2's -1.6 % is
  the new code's cost in overlap mode, seen on hw7's disk 2). Late swaps, decmiss, unexpected irq and
  renderer-delayed ticks 0. The feel with S4's added frame of age (deferred 211) stays unjudged.
- Why, as far as the file tells: the real ticks are as long as PUAE's (mean 22.6k CCK, median 19.5k), so a 1P
  tick ends near line 120 there too and the 30,000 test passes at a run's first chances. The fix tried,
  measured and went quiet: the measured snapshot(s) put the prediction above about 35k CCK. NOT known: whether
  the real snapshot beside the chain is long as a rule, or only the first of each run was (9.28's known limit).
  Session 14's ESTIMATE of about 30k is not supported; the unfixed real run already had more overruns than
  PUAE's (954 / 942 against 823 / 811), which pointed the other way.
- Decision 23 (the author, 2026-12-09, offered: a measuring disk first, stop S4, or C1_SLACK on a disk: "Option
  1, let's give it another chance. In this session"): measure the real snapshot before S4's fate is decided.
- The measuring define `--define C1R=1` (chip profile only, off by default; the bench keeps 2,632 bytes free).
  src/hal/r_main.s: wrappers of r_c1d and r_c1u, r_init's slot count, the block r_c1r (6 slots of 168 bytes, one
  per r_init call: slot k = run k + 1). src/bench/bench.s: bn_c1r prints the block at the report's end. Per run:
  the chances of a start at a chain's START (how many with a VERTB pending, the strict test's yes, and "fit":
  the snapshot's length plus C1_DMARG was within the room left at its start), and for the snapshots beside the
  chain and alone: n, total CCK, the longest, a histogram in bins of 2,048 CCK. `--define C1R_ALL=1` then takes
  every start (hw7's schedule: NOT the rule, a measuring disk only), so that every snapshot beside the chain is
  timed. Reader: build/m7/opt/m15/r/c1r.py.
- Proofs (build/m7/opt/m15/r/r1.sh, r1_result.txt): with the define off no byte changes: the playable pairs
  off (2bbfc8139ad2 / d357e3bc9710) and with M7O_C1=4 (a30c685e140d / cc13d10d3975), the bench at id 405339
  byte-equal to hw6's disk 3 and at id 992759 with M7O_C1=4 byte-equal to hw8's disk 1, scen_sha ok. So 9.28's
  proofs carry over; no new chk4 was run.
- PUAE, every start taken (C1R + C1R_ALL, id 902654): 16.20 / 16.14 / 8.79 / 8.78 r/s and amiga-only overruns
  855 / 816 / 1,973 / 2,080, the unfixed S4's figures within 1 % (16.28 / 16.20 / 8.87 / 8.81; 823 / 811 / 2,036 /
  2,036):

| run | beside the chain: n | mean | median in | longest | under 34.8k | under 38.9k | alone: n | mean |
|---|---|---|---|---|---|---|---|---|
| 1 | 1,092 | 43.6k | 43-45k | 82k | 10 % | 14 % | 353 | 20.0k |
| 2 | 1,023 | 43.4k | 43-45k | 66k | 10 % | 13 % | 424 | 20.5k |
| 3 | 1,252 | 46.3k | 45-47k | 71k | 10 % | 13 % | 3,415 | 19.4k |
| 4 | 1,203 | 46.5k | 45-47k | 71k | 10 % | 13 % | 3,683 | 19.7k |

- PUAE, the strict rule with the counters (C1R alone, id 550480): about 2,000 chances a run in 1P and 3,800 in
  2P, of which the rule took 4 / 3 / 4 / 3; snapshots alone 1,336 at a mean of 21.7k in run 1. The instrument
  agrees with session 14's C1M twin (beside the chain 1,042 / 985 / 1,184 / 1,154 at 41-49k as run, 3 / 4 / 4 / 3
  fixed; alone 1,329 at 21.5k). The counters cost 0.2-1.1 % of the rate (14.74 / 14.74 / 8.19 / 8.13 against
  14.90 / 14.79 / 8.20 / 8.21).
- The stock disks, build/m7/hw9 (sha1.txt, runsheet.md, m7h.txt), NOT RUN yet: 1_M7_bench_c1r_all.adf (every
  start taken and timed, id 902654), 2_M7_bench_c1r_strict.adf (optional: the fixed S4 with the counters, id
  550480). About 14 minutes each, unattended, nothing to judge by eye. Results to rec/hw/<date><letter>/
  (2026-12-09e if run on the 9th).
- How the run reads. After a 1P tick's end about 43,600 CCK are left: a snapshot beside the chain fits by the
  rule as built under about 35,000 CCK (bins 0-16), at the very best under 39,000. Mostly under 35,000 on the
  real machine = the prediction is what fails, and a better one is a small change with the rule intact. Mostly
  40,000 and more, as in PUAE = no start that keeps the rule fits: the snapshot's redesign (9.27), or S4 stops.
- Cost: session 15 in all about 7.8M. Its first part (9.28) took 4.2M against a go of 1.5-2.5M; the hw8 read
  0.8M; the measuring step about 2.8M against my estimate of 1.5-2M, at a context of 200-250k (0.2-0.25M a
  request): the author had chosen to stay in the session.

### 9.30 The hw9 measuring run; S4 stops as built (decision 24, 2026-12-10; MEASURED on the real machine)

- The run (rec/hw/2026-12-09e; the facts: build/m7/opt/m15/hw9_facts.md; reader build/m7/opt/m15/r/c1r.py): both
  disks ran their four runs and saved. Late swaps, decmiss, unexpected irq and renderer-delayed ticks 0 on both.
- Disk 1 (C1R + C1R_ALL, id 902654: every start at a chain's START taken, hw7's schedule): 13.28 / 13.27 / 7.14 /
  7.13 r/s (hw7's S4: 13.44 / 13.26 / 7.13 / 7.14), amiga-only overruns 911 / 967 / 1,893 / 1,959.

| run | beside the chain: n | mean | median in | longest | under 34.8k | under 38.9k | alone: n | mean | median in |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 853 | 48.7k | 51-53k | 73k | 11 % | 16 % | 309 | 28.2k | 27-29k |
| 2 | 789 | 48.3k | 51-53k | 71k | 12 % | 15 % | 370 | 28.2k | 27-29k |
| 3 | 1,865 | 37.7k | 31-33k | 81k | 60 % | 62 % | 2,479 | 26.6k | 25-27k |
| 4 | 1,848 | 37.2k | 31-33k | 75k | 61 % | 63 % | 2,486 | 26.7k | 25-27k |

- In 1P 67 % of the snapshots beside the chain take 49-55k CCK and 9.5 % take 26.6-34.8k. In 2P there are two
  groups: 49 % in 26.6-32.8k and 27 % in 51-59k. PUAE on the same disk (9.29): 43-47k beside the chain in all
  four runs, 10 % under 34.8k, 19-21k alone. So the real snapshot is LONGER than PUAE's, alone (1.4 times) and
  beside a busy chain (52k against 44k); beside the blitter it is 1.85 times slower than alone (PUAE: 2.2).
- Disk 2 (C1R alone, id 550480: the strict rule with its counters): 11.80 / 11.74 / 6.49 / 6.41 r/s (hw8's fixed
  S4 11.89 / 11.79 / 6.50 / 6.47, the control 11.91 / 11.98 / 6.51 / 6.46), amiga-only overruns 3 / 3 / 402 / 432.

| run | chances | with a VERTB pending | starts the rule took | their mean | under 34.8k | fit | alone: n | mean |
|---|---|---|---|---|---|---|---|---|
| 1 | 1,843 | 36 | 9 | 40.1k | 33 % | 8 | 1,039 | 28.7k |
| 2 | 1,782 | 38 | 4 | 38.5k | 50 % | 4 | 1,039 | 28.7k |
| 3 | 3,832 | 121 | 396 | 30.9k | 99 % | 394 | 3,816 | 27.7k |
| 4 | 3,720 | 138 | 336 | 31.0k | 99 % | 335 | 3,855 | 27.7k |

- READING. The question of 9.29 is answered: the real snapshot beside a BUSY blitter is too long as a rule. A
  1P tick (mean 22.6k CCK) plus 49-55k is about 75k, more than a frame (70.9k): no prediction can place it. In
  1P the rule took 9 and 4 starts, met long ones and went quiet, as in PUAE.
- The short snapshots (27-33k, near the alone length) are short because the blitter hardly competes during
  them, and a start with little overlap gains little: in 2P the rule took 336-396 of them a run, a third of the
  renders, and the rate did not move (6.49 / 6.41 = hw8's fixed figures less the counters' cost). The overlap
  itself is NOT measured: this is the reading of the two groups, and disk 2's 2P runs agree with it. Length and
  gain are one thing seen twice, so a better predictor would not rescue S4 as built.
- Decision 24 (the author, 2026-12-10, on the lead's recommendation: "Alright, let's go by your
  recommendation."): S4 STOPS AS BUILT. M7O_C1 stays off by default and outside M7OPT (off is byte-equal);
  deferred 218 is closed as fixed; the snapshot's redesign, the masked stretch made short (a quick masked raw
  copy, the conversion unmasked beside the chain), is weighed against the other M7 items in a fresh session,
  with a cost estimate first (deferred 220). The real gain at stake stays +9.5 to +12.8 % (hw7).
- What stays in the tree, all off by default: M7O_C1's stages S1-S4 with the deadline fix, the sub-switch
  C1_SLACK, the measuring defines C1M and C1R / C1R_ALL.
- Cost: session 15 in all about 9.2M (9.28's part 4.2M, the hw8 read 0.8M, the measuring step 2.8M, the hw9 read
  and these docs 1.4M), most of it at a context of 200-290k: the later steps belonged in a fresh session.

### 9.31 Session 16's plan, decisions 25-30; R0: the snapshot's parts beside the chain (sessions 16-17, 2026-12-10; MEASURED PUAE a1200)

**Session 16 (planning only, nothing built; build/m7/opt/m16/plan.md).** The snapshot's redesign (deferred 220: a
short masked raw copy, everything else unmasked) was weighed against the other open items: EST. 25-40M tokens, 4-5
sessions and 1-2 hardware rounds for EST. +6 to +12 %, after C1's 45M with no kept gain. Three variants: A (page
copies + sprite records + palette compare masked), B (A with the VRAM copy cut down), C (the copies unmasked,
repeated when a vertical blank fell inside). The line: masked beside a busy chain 20k CCK or less in PUAE, better
14k (the real machine reads 1.2-1.4x PUAE; the control's own hold-off is 27-28k real). The plan's lengths were
estimates by proportion; R0 replaces them by measurements.

**Decisions (the author, 2026-12-10).** 25: the order R0, M6 with B', O9's looks study, the redesign only on R0's
result. 26: R0 gets 1-2M tokens. 27: O9 "maybe": the looks study is on. 28: O9's result decides whether an
unexpanded stock A1200 is stated as the minimum requirement. 29: S5 and deferred 219 only with the redesign. 30:
O9's looks study and a stock bench disk with O9 on M7OPT and B' go BEFORE M6, so the order is R0 -> the O9 pair ->
M6's loader work with B'.

**R0's method (session 17; all facts build/m7/opt/m17/facts.md).**
- A new measuring define `--define C1RP=1` (with C1R; chip bench only, off by default): r_main.s r_c1x0 / r_c1xs /
  r_c1xu stamp the snapshot's parts into a block per run and kind (beside the chain and 34.8k or longer = "beside a
  busy chain"; beside and shorter; alone), with the blocks spr_snap parsed and SM_UPMAX; r_c1xa / r_c1xb time
  r_pal2; pf.s stamps the end of the VRAM copies; bench.s bn_c1x prints the block (reader
  build/m7/opt/m17/parts.py). No product change.
- Off = byte-equal, proved (m17/r2.sh, r2_result.txt): the playable pairs 2bbfc8139ad2 / d357e3bc9710 (off) and
  a30c685e140d / cc13d10d3975 (M7O_C1=4); the bench at ids 405339, 992759 and 902654 == hw6 disk 3, hw8 disk 1 and
  hw9 disk 1; scen_sha rc 0.
- Two PUAE a1200 benches, every start at a chain's START taken (C1R_ALL): PA (id 646126) and PB = PA + PF_SHADOW=2
  (id 945459). Of the snapshots beside the chain 90 % (1P) and 82 % (2P) are 34.8k or longer. The stamps add about
  1.4k to a snapshot alone (21.2k against 9.29's 20.0k), so each part reads 0.2-0.4k high.

| part (k CCK, means) | alone, 1P | alone, 2P | beside a busy chain, 1P | beside a busy chain, 2P | beside / alone |
|---|---|---|---|---|---|
| head (r_render's entry to spr_snap) | 0.71 | 0.65 | 1.56 | 1.53 | x2.4 |
| spr_snap | 4.30 | 3.58 | 9.49 | 11.35 | x2.9 |
| r_alloc | 3.25 | 3.25 | 7.39 | 9.73 | x2.7 |
| r_pal (the compare) | 2.22 | 2.16 | 5.12 | 5.07 | x2.4 |
| pf_snap's two page copies | 10.53 | 10.83 | 23.04 | 22.96 | x2.1 |
| pf_snap's rest | 0.41 | 0.42 | 0.84 | 0.85 | x2.0 |
| tail (to .tp) | 0.23 | 0.23 | 0.36 | 0.15 | |
| **the whole snapshot** | **21.6** | **21.1** | **47.8** | **51.6** | x2.4 |
| snapshots (two runs) | 809 | 7,096 | 1,845 | 2,179 | |
| PB: the page copies as rows (PF_SHADOW=2) | 5.99 | 6.18 | 13.30 | 13.24 | |
| PB: the whole snapshot | 17.0 | 16.2 | 38.4 | 42.8 | |
- The sprite records beside a busy chain: spr_snap parsed 12.1 blocks a snapshot in 1P and 16.1 in 2P (= 1,543 and
  2,063 bytes; the most 128 = a full snapshot, at least once a run); the uploads' reach SM_UPMAX was 121 and 147
  records on average (= 1,933 and 2,349 bytes), 229 at most (= 3,664 bytes). The page copies' rate: 2.81 CCK a byte
  beside a busy chain, 1.29 alone (rows: 3.06). The conversion r_pal2 (unmasked, in the planning): mean 1.2-1.6k,
  least 0.71k.

**By grep.**
- The sprite buffer: MAP_SPRBUF, $4000 = 16,384 bytes = 1,024 records of 16 bytes. The marks take it in 128 blocks
  of 8 records = 128 bytes a block (m2api.i SM_MAP: 16 bytes of bits; hal.s MK_NENT). spr_snap_inc (spr.s:721)
  parses a block that is marked or that the list part hid, and every block on a first, SM_ALL or VERTB snapshot. The
  high-water mark is the game's own pointer (hal.s MKG_HW, in its work RAM); the marks keep the uploads' reach as
  SM_UPMAX (records 50 to SM_UPMAX - 1).
- A VRAM page: 4,096 bytes = 32 rows of 128 bytes. A render can read 18 FG + 16 BG rows = 34 of the 64 rows = 4,352
  of 8,192 bytes = 53 %. That row copy EXISTS: pf.s PF_SHADOW = 2 (pf_copyrows); the default is 1 (pf_copy4k).
- VRAM writes are tracked NOWHERE (no hit for vram with mark / dirty / track / written in src/hal): the game's own
  code writes MAP_ARC_FGVRAM / BGVRAM; only its sprite RAM writers are hooked (patch kind mark). Plan C10's "changed
  rows" needs new hooks in the game's VRAM writers (their number NOT read) or a compare, which reads as much as it
  copies.
- The palette: with C1_S2 (every S4 build) r_pal IS the compare (1,536 bytes, cmpm.l) and the conversion is r_pal2
  in the planning, unmasked. C1R's 43-47k (9.29) was measured without the conversion.

**The variants beside a busy chain.**
| variant | masked beside a busy chain, PUAE | x 1.2-1.4 = the real machine | verdict (line: 20k, better 14k) |
|---|---|---|---|
| today (S4 as built) | 47.8k 1P, 51.6k 2P MEASURED | 49-55k MEASURED (hw9) | OVER the line |
| A: page copies + sprite records + palette compare | 34.4-36.3k | 41-51k EST. | OVER the line |
| B with the rows a render can read (exists: PF_SHADOW=2) | 24.9-27.0k | 30-38k EST. | OVER the line |
| B with changed rows only (needs VRAM write hooks: none exist) | 11.4-13.3k + 0.39k a changed row (EST.) | 14-19k + rows | AT the line: 20k at 17 rows, 14k at 2 rows; NOT measured |
| C: the copies unmasked, repeated when a vertical blank fell inside | 0 (the marks' take only) | 0 | UNDER the line, at a price: 48.4-51.1 % of the starts copy twice (+16.7-18.5k CCK a render); with the row copies 35.0-37.9 % (+8.7-10.2k) |
- A = head + the two page copies + the palette compare + tail, MEASURED, + the sprite records' bytes (by the marks
  to the uploads' reach) at the page copies' rate: 4.3-6.6k. spr_snap's parse, r_alloc and pf_snap's rest leave the
  masked stretch. A full snapshot (16,384 bytes of records = 46k) is not in the range: it would have to stay off the
  chain's START.
- C's repeat: the share is the copy's length / 71.05k (CCK_FRAME); the copy is about half a frame or less, so it repeats
  once as a rule. The repeat's cost is 4.4-8.0 % of a render's period (1P 222k, 2P 405k CCK) = 80.2-85.5 % of S4's
  PUAE gain in 1P and 62.9-65.8 % in 2P; with the row copies 41.9-45.7 % and 33.9-36.3 %. My reading (EST.): the
  snapshot beside the chain is already longer than the wait it fills (W 38.9k in PUAE, 9.15), so the repeat is paid
  in full, before the raw copies' own new work.

**By-products.**
- Deferred 221: PF_SHADOW=2 cuts a snapshot ALONE from 21.2k to 16.3k CCK (in any build: the product's too) and
  beside a busy chain from 49.9k to 40.8k; PB's bench reads +3.1 / +2.9 / +1.7 / +2.4 % r/s over PA (the every-start
  schedule, NOT the product's). Its picture is NOT proved (no exact job was run with it; pf.s names its limit: the
  other rows of the shadow are stale). A candidate for M7OPT: my EST. +1 to +2 % on the stock product, 1.5-3M tokens
  with the proofs and a bench disk.
- Deferred 222: C1R's length under-reads by one frame (71,051 CCK) a snapshot that lasts longer than a frame and
  ends past line 156 (r_now cannot count the masked vertical blank there). By the parts' sum, 10 / 9 / 60 / 49
  snapshots a run (0.9 / 0.9 / 4.0 / 4.1 % of those beside the chain) sit in the "under 34.8k" bins though they
  lasted 75k or more. It bears on hw9's reading (9.30: the real 2P group of 27-33k may hold such snapshots; NOT
  re-read); it can only make S4's case worse, so decision 24 stands.

**Verdict.** No variant that can be built from what the tree has gets under the line. The two page copies alone are
23.0k beside a busy chain, more than the line, so A is 34.4-36.3k. B with the existing row copy is 24.9-27.0k: over
the line, and 30-38k on the real machine would sit at or above the control's own 28k hold-off (deferred 219). Only B
with VRAM write tracking, which does not exist, could be at the line, and C has no hold-off but gives back a large
part of the gain it is built for. **Recommendation: drop the redesign** (deferred 220, and with it S5 and 219 by
decision 29); S4 stays off; take deferred 221 (PF_SHADOW=2) as a small M7OPT item if the author wants it. The
author's answer: decisions 31-32, below.

**Decisions 31-32 (the author, 2026-12-10, after R0).** 31: the snapshot's redesign is DROPPED: deferred 220 is
closed, S5 and deferred 219 with it (decision 29), S4 stays off. 32: deferred 221 (PF_SHADOW=2) is proved with the
exact job and rides on the O9 round as one more bench disk; it enters M7OPT only by the author's word after that
run. Session 18 (the O9 pair and 221) runs unattended, the lead alone, in a fresh session (go 7-12M, my estimate;
prompt build/m7/opt/next_prompt_s18.md).

- Cost: session 16 about 1.3M; session 17 by me.py 1.53M at the verdict (request 13), then the author's two
  questions and these decisions' records: lead c6726d07: 16 req, read 2.15M, ctx 210k, one request more to close.
  Past the 1-2M go by the closing work the author asked for.

### 9.32 Deferred 221 proved; O9 on the bench: the hw10 disks and PUAE's predictions; O9's looks study (session 18, 2026-12-10; MEASURED PUAE a1200 and on MAME's pictures)

Session 18 ran unattended, the lead alone, on decisions 30-32 (facts build/m7/opt/m18/facts.md; the defaults taken
in the author's absence build/m7/opt/m18/state.md). No product change. One source edit: src/hal/m2api.i skips its
guard "CEIL_P6 needs CEIL" when the new define P6_NOCEIL is given (off by default; off = byte-equal, proved: the
playable pair 2bbfc8139ad2 / d357e3bc9710, the bench at ids 405339 / 992759 / 902654 / 782651 == hw6 disk 3, hw8
disk 1, hw9 disk 1 and hw6 disk 2, scen_sha rc 0).

**Deferred 221, PF_SHADOW=2: proved, as a define of its own** (not part of M7OPT). The exact job duo1_stage1
against MAME: in pen mode lockstep 24 of 24, renderer-exact and MAME-exact 20 of 20; in game colours 20 of 20 too.
The attract (12,000 frames): the same vbl and tick counts as without it. The loads: ph1c 8.537 -> 8.839 r/s (+3.5
%), 3b 7.520 -> 7.676 r/s (+2.1 %). The long check (chk5 m18c1, on the final tree): PASSED but for the one known failure (accept chip's build_play rc 1 = deferred 189): scen_sha ok (26 ADFs), the s11 proofs ok, m2accept fast, chip and fast in game colours each 86 jobs, 205 of 205 dumps equal and 165 of 165 renderer-exact and MAME-exact, the planted faults detected, the working tree unchanged across the run (build/m7/opt/lead/m18c1/result.txt). With `--define M7OPT=1`
the playable pair equals the pair without: M7OPT is the default today.

**O9 on M7OPT + B'.** By grep and one build: only the guard stood in the way. Two limits of the O9 builds: hal.s
switches C8 off under CEIL_P6 (never written for 6 planes: disk 4 measures what that costs), and the bank
allocator is untouched, so the picture is the oracle's (banks 4-15 drawn in the colours of bank & 3), not a look.

| disk (build/m7/hw10) | build id | PUAE r/s, runs 1 / 2 / 3 / 4 | against the control | predicted on the stock A1200 (the real control x PUAE's gain) |
|---|---|---|---|---|
| 5 = the control M7OPT + B' (the bytes of hw6's disk 2) | 782651 | 15.523 / 15.496 / 8.929 / 8.907 | - | MEASURED 2026-12-09b: 12.53 / 12.44 / 7.06 / 7.01 |
| 1 = + O9 (6 planes; C8 off) | 556090 | 19.453 / 19.370 / 11.329 / 11.238 | +25.3 / +25.0 / +26.9 / +26.2 % | 15.70 / 15.55 / 8.96 / 8.84 |
| 2 = + PF_SHADOW=2 (deferred 221) | 808597 | 16.148 / 16.023 / 9.290 / 9.212 | +4.0 / +3.4 / +4.0 / +3.4 % | 13.03 / 12.86 / 7.35 / 7.25 |
| 3 = + both | 401671 | 20.272 / 20.300 / 11.589 / 11.547 | +30.6 / +31.0 / +29.8 / +29.6 % | 16.36 / 16.30 / 9.16 / 9.09 |
| 4 = the control without C8 | 722648 | 15.399 / 15.301 / 8.827 / 8.837 | -0.8 / -1.3 / -1.1 / -0.8 % | - |

Late swaps, decmiss and unexpected irq are 0 on all 20 runs. O9's own gain, C8 off on both sides (disk 1 against
disk 4): +26.3 to +28.3 %. The two gains add (disk 3 against disk 1: +2.3 to +4.8 %). By PUAE x 0.78-0.81 the
stock machine would give 8.8-9.2 r/s in 2P with O9 and 9.0-9.4 with both: PREDICTED short of the bar of 11 by
1.6-2.2 r/s. The 6-plane gain is mostly blitter time, which PUAE may weigh differently: the stock run decides
(build/m7/hw10/runsheet.md: disks 1-3, 4 and 5 optional; READY, NOT RUN; deferred 223).

**O9's looks study** (build/m7/opt/m18/looks/index.md and its 18 pictures; 23,697 frames of the MAME captures,
drawn with ref_render.py's model, exact on 47 of 47 checked dumps). 6 planes are 4 banks of 16 pens against the
arcade's 48 palettes. Outside the levels the picture fits as it is (start, title, story, profiles: 1-3 palettes)
or in 64 free colours (high scores, street, the bonus scene: 27-58 colours). In a level it never does: 12-13
palettes a frame (22 at most) and 87-102 colours (143 at most); 4 banks hold a frame without loss in 0-1 % of the
in-level frames. The share of a frame's pixels that change by more than 16 of 255 in a channel, mean / worst frame:

| scene (frames) | R1: banks merged | R2: + pens remapped | R3: a free palette of 64 |
|---|---|---|---|
| stage 1, two players (1,083) | 30.2 / 57.8 % | 6.7 / 15.5 % | 0.7 / 1.8 % |
| stage 1, one player (1,319) | 26.0 / 59.0 % | 5.1 / 12.3 % | 0.5 / 1.5 % |
| area 3b, two players (1,958) | 22.2 / 45.5 % | 4.9 / 14.8 % | 0.3 / 1.8 % |
| the bonus scene, one player (85) | 9.3 / 14.6 % | 1.2 / 2.1 % | 0 / 0 % |

R1 (the allocator alone, EST. 3-5M tokens) gives players and enemies wrong clothes and skin: my reading is that
it is not a look to ship. R2 (a pen table per palette group applied at decode, a grouping fixed per level section;
keeps O9's speed; EST. 10-18M) looked close in the first pictures. R3 (6 pen planes a tile;
EST. 20-30M) showed no difference at a glance but costs cache bytes x 1.5 and, by the blitter's channel count,
about a third of O9's blit saving (EST.). **These figures and the first pictures choose a table per frame: a
best case that cannot ship (the follow-up below).**

**Open for the author.** Is a 64-colour look acceptable, and which; is PF_SHADOW=2 wanted in M7OPT if disk 2 shows
the gain; the hw10 run. Decision 28 (is an unexpanded stock A1200 stated as the minimum) waits for the run's
reading (session 19, prompt build/m7/opt/next_prompt_s19.md). M6 has not started.

- Cost: lead 99dac9df: 31 req, read 4.94M, ctx 268k when the docs were written, about 0.5M more to close (go 7-12M; my estimate at the start 5-8M).

**Follow-up, the same day (the author's question; build/m7/opt/m18/looks/index.md's last section).** The author looked at picture 11 (P1's shirt one flat blue under R2, shaded in other pictures) and asked
whether the colours would change during play ("if it weren't for that, R2 would be just fine"). As drawn: YES.
Pictures 01-18 choose every reduction's table afresh on each frame, which is a best case and cannot ship: under
that R2 a player's palette keeps 9.4 of its 14.7 visible shades on average and loses at least one in 96 % of the
frames, and which ones depends on what else is on screen. A look that does not change during play holds ONE table
for a level section. MEASURED the same way (fixed.py; the table for the whole of each section; "reserved" = the
sprite palettes that are on screen in every frame, the two players and the HUD, keep their own colours):

| ONE table for the whole section; pixels changing by more than 16 of 255, mean (worst frame) | stage 1, two players | stage 1, one player | area 3b, two players |
|---|---|---|---|
| for comparison: 4 banks of 15, a table per frame (pictures 01-18's R2) | 6.7 % (15.5) | 5.1 % (12.3) | 4.9 % (14.8) |
| F0: 4 banks of 15 (6 planes, O9's speed), nothing reserved | 17.7 % | 14.9 % (24.2) | 12.3 % (21.5) |
| F2: 4 banks of 15, the players and the HUD reserved | 21.9 % (31.8) | 18.6 % (32.3) | 16.8 % (26.3) |
| H2: 2 banks of 31 (5 pen planes), reserved | 17.1 % (28.6) | 15.9 % (30.0) | 26.8 % (43.6) |
| Q2: one free palette of 63 (6 pen planes), reserved | 8.9 % (17.1) | 8.0 % (14.2) | 9.8 % (17.7) |
| E2: 7 PLANES = 8 banks of 15, reserved | 10.4 % | 7.5 % (14.4) | 6.9 % (16.9) |

- With the players reserved their pixels are exact in every frame (0.0 %) and never change; the whole loss falls on
  the enemies, the scenery and the street: 25 % of THEIR pixels under F2 (stage 1, two players), 10 % under Q2, 12 %
  under E2. More than 48 of 255: F2 3.7 %, Q2 2.0 %, E2 2.3 % of all pixels.
- Why 4 banks cannot do it: a player's palette has 15 colours, so each player fills a bank and the HUD a third;
  one bank of 15 is left for every enemy and all the scenery (they may also borrow the reserved colours).
  Stage 1 uses 32 palettes and 275 colours from end to end.
- The worst frames lie at 14-32 %, but for one frame of stage 1 with two players where nearly the whole picture
  differs in F0, E2 and Q0 (92 %; not looked into).
- NOT measured: tables changed inside a level (shorter sections: better figures, but everything on screen at the
  change would change colour unless reserved); banks handed out per object when it appears and kept for its stay;
  the speed of 7 planes (by the blitter's channel count about half of O9's saving: 28 / 25 / 22 slots; EST.).
- So no 64-colour mode with a picture that stays put comes under about 9 % of the pixels in stage 1, and the
  one that keeps O9's full speed (4 banks) is at 17-22 %. Deferred 224 carries it; decision 28 weighs it with
  the stock run's result.

### 9.33 The hw10 run read: O9 and PF_SHADOW=2 on the stock A1200, the distance to the bar, the recommendation on decision 28 (session 19, 2026-12-10; MEASURED on the real machine)

- The run (rec/hw/2026-12-10a; the author, 2026-12-10; m7h.txt A1 to E1 and X1 ok; reader
  build/m7/opt/m19/hw10check.py, its output hw10check.txt: one reader, the saved files, no photos). All five disks
  ran, each file "Written after run 4 of 4", the builds as built (556090, 808597, 401671, 722648, 782651), the
  machine a 68020 with 2048K of chip RAM and no fast RAM. Every figure is taken twice, from the file's text and
  through bench.py parse, and the two agree. r/s is changes / frames x 50 to three decimals; the disk's text cuts
  it to two, hence the control's 12.53 / 7.01 in earlier notes against 12.538 / 7.018 here. The controls' mean is
  12.538 / 12.462 / 7.063 / 6.994.

| disk | r/s: 1P sequential / 1P overlap / 2P sequential / 2P overlap | changes | against the controls' mean | PUAE's gain | real / PUAE |
|---|---|---|---|---|---|
| control, 2026-12-09b (b1) | 12.538 / 12.441 / 7.063 / 7.018 | 903 / 896 / 1196 / 1188 |  |  | 0.808 / 0.803 / 0.791 / 0.788 |
| 5 control (e1, the same bytes) | 12.538 / 12.483 / 7.063 / 6.971 | 903 / 899 / 1196 / 1180 |  |  | 0.808 / 0.806 / 0.791 / 0.783 |
| 4 control without C8 | 12.385 / 12.358 / 7.010 / 6.988 | 892 / 890 / 1187 / 1183 | -1.2 / -0.8 / -0.7 / -0.1 % | -0.8 / -1.3 / -1.2 / -0.8 % | 0.804 / 0.808 / 0.794 / 0.791 |
| 2 PF_SHADOW=2 | 12.913 / 12.802 / 7.233 / 7.229 | 930 / 922 / 1225 / 1224 | +3.0 / +2.7 / +2.4 / +3.4 % | +4.0 / +3.4 / +4.0 / +3.4 % | 0.800 / 0.799 / 0.779 / 0.785 |
| 1 O9 (6 planes) | 15.607 / 15.537 / 8.761 / 8.673 | 1124 / 1119 / 1482 / 1467 | +24.5 / +24.7 / +24.0 / +24.0 % | +25.3 / +25.0 / +26.9 / +26.2 % | 0.802 / 0.802 / 0.773 / 0.772 |
| 3 O9 + PF_SHADOW=2 | 16.315 / 16.204 / 8.881 / 8.848 | 1175 / 1167 / 1502 / 1496 | +30.1 / +30.0 / +25.7 / +26.5 % | +30.6 / +31.0 / +29.8 / +29.6 % | 0.805 / 0.798 / 0.766 / 0.766 |

- The two controls (the same bytes, a day apart): the sequential runs repeat to the change (903 and 1196 changes on
  both days; the front end, the latency and the counters equal); the overlap runs differ by +0.3 and -0.7 %. So a
  sequential difference is the build's, and an overlap difference under 1 % is noise.
- O9 (6 planes) on M7OPT + B': +24.5 / +24.7 / +24.0 / +24.0 % against the controls' mean; against disk 4, its like
  for like (C8 is off under CEIL_P6), +26.0 / +25.7 / +25.0 / +24.1 %. PUAE had said +25.3 / +25.0 / +26.9 / +26.2
  % (and +26.3 / +26.6 / +28.4 / +27.2 %): right within 1 % with one player, 2 to 3 % too high with two (measured
  against the predicted r/s: -0.6 / -0.1 / -2.2 / -1.9 %). The game's logic falls from 23 / 23 / 26 / 26k to 20 /
  20 / 23 / 23k CCK a tick, p50 from 12.50 / 12.50 / 8.33 / 8.33 to 16.66 / 16.66 / 10.00 / 10.00 r/s.
- PF_SHADOW=2 (deferred 221): +3.0 / +2.7 / +2.4 / +3.4 % (PUAE +4.0 / +3.4 / +4.0 / +3.4 %; measured against
  predicted -0.9 / -0.5 / -1.6 / -0.3 %). On top of O9 (disk 3 against disk 1): +4.5 / +4.3 / +1.4 / +2.0 % (PUAE
  +4.2 / +4.8 / +2.3 / +2.7 %). Both together: +30.1 / +30.0 / +25.7 / +26.5 % (PUAE +30.6 / +31.0 / +29.8 / +29.6
  %; measured against predicted -0.3 / -0.6 / -3.0 / -2.7 %). Do the gains add: disk 3 against the product of the
  two single gains is +1.5 / +1.5 / -1.0 / -1.3 % (PUAE +0.2 / +1.4 / -1.7 / -0.7 %): they multiply within 1.5 %, a
  little over the product with one player and a little under it with two.
- C8 (the controls' mean against disk 4): worth +1.2 / +0.8 / +0.7 / +0.1 % on the real machine (PUAE +0.8 / +1.3 /
  +1.2 / +0.8 %): about 1 % with one player, +0.7 % in the 2P sequential run, inside the noise in the 2P overlap
  run.
- real / PUAE r/s: 0.798 to 0.808 with one player on every disk; with two players 0.779 to 0.794 on the 8-plane
  builds and 0.766 to 0.773 on the two 6-plane builds: PUAE flatters 6 planes with two players by 2 to 3 %.
- Counters: decmiss, renderer, late swaps and unexpected irq are 0 in all 24 runs, sync lost never, the image
  unchanged in every run. Overruns occur only with two players and alike on every disk; the amiga-only overruns and
  the hits of 9.27's deadline (overlap runs) fall with the faster builds:

| disk | front end, k CCK a render | blitter, k CCK a render | latency, frames | p5 r/s | overruns | amiga-only overruns | deadline hits |
|---|---|---|---|---|---|---|---|
| control, 2026-12-09b (b1) | 127 / 127 / 231 / 232 | 50 / 86 / 53 / 119 | 4.97 / 5.00 / 8.00 / 8.04 | 8.33 / 8.33 / 3.33 / 3.33 | 0 / 0 / 144 / 141 | 2 / 3 / 457 / 471 | 0 / 5 / 0 / 538 |
| 5 control (e1, the same bytes) | 127 / 127 / 231 / 233 | 50 / 85 / 53 / 120 | 4.97 / 4.98 / 8.00 / 8.09 | 8.33 / 8.33 / 3.33 / 3.33 | 0 / 0 / 144 / 148 | 2 / 0 / 457 / 480 | 0 / 0 / 0 / 569 |
| 4 control without C8 | 128 / 129 / 234 / 234 | 50 / 86 / 53 / 119 | 5.02 / 5.03 / 8.05 / 8.07 | 8.33 / 8.33 / 3.33 / 3.33 | 0 / 0 / 149 / 150 | 7 / 5 / 386 / 424 | 0 / 7 / 0 / 587 |
| 2 PF_SHADOW=2 | 120 / 121 / 223 / 222 | 48 / 86 / 53 / 122 | 4.84 / 4.88 / 7.84 / 7.83 | 8.33 / 8.33 / 3.33 / 3.57 | 0 / 0 / 141 / 152 | 4 / 5 / 301 / 308 | 0 / 4 / 0 / 616 |
| 1 O9 (6 planes) | 112 / 112 / 202 / 204 | 43 / 63 / 48 / 91 | 4.17 / 4.18 / 6.65 / 6.71 | 10.00 / 10.00 / 4.16 / 4.16 | 0 / 0 / 152 / 143 | 4 / 5 / 236 / 185 | 0 / 3 / 0 / 327 |
| 3 O9 + PF_SHADOW=2 | 105 / 105 / 197 / 197 | 43 / 64 / 48 / 92 | 4.02 / 4.04 / 6.56 / 6.58 | 10.00 / 10.00 / 4.54 / 4.54 | 0 / 0 / 143 / 143 | 2 / 0 / 121 / 144 | 0 / 0 / 0 / 312 |

- The bar, 11 r/s with two players (runs 3 / 4): the control 7.06 / 6.99 (short by 3.94 / 4.01 r/s; +55.7 / +57.3 %
  still needed); O9 8.76 / 8.67 (short by 2.24 / 2.33; +25.6 / +26.8 %); O9 + PF_SHADOW=2 8.88 / 8.85 (short by
  2.12 / 2.15; +23.9 / +24.3 %). Open and measured on that path: only C8 for 6 planes; at its 8-plane worth, EST.
  8.95 / 8.86 r/s. 9.32's predictions for 2P (8.8-9.2 and 9.0-9.4) were a little high. Nothing measured closes the
  remaining 2.1 r/s, a fifth of the bar.
- What the 64-colour mode costs (9.32; not re-measured): with one table held for a stage and the players exact,
  17-22 % of the pixels change with 4 banks of 15 (the only form that keeps the speed measured here) and 8-10 %
  with a free palette of 63 (EST. a third of the blit saving given back, so slower than disk 1); EST. 10-18M and
  20-30M tokens as R2 and R3 were costed, the table held for a stage not costed; and M6's stock memory work with
  it.
- The other side, as far as it is measured: the TF1260 (a 68060 with fast RAM) ran the bench in game colours at
  24.91 / 24.84 / 16.28 / 16.34 r/s (bench.md 9.13, 2026-12-01, M3's build): 5.3 r/s over the bar. A 68020 with
  fast RAM has never been measured on a real machine (the author has no RAM-only card). PUAE's one ratio is x 1.31
  with two players (5.4, O10: M5's builds, before M7OPT and B'), which on today's 7.0 would be about 9 r/s (EST.;
  not re-measured on today's build).
- **The recommendation on decision 28 (the lead's; the author decides):** fast RAM is stated as the minimum
  requirement and the 64-colour mode is not built; an accelerator is named as the recommended machine. Both ways in
  figures. An unexpanded A1200 as the stated minimum plays two players at 7.0 r/s with 8 planes (64 % of the bar)
  or at 8.7-8.9 r/s with 64 colours (79-81 %), the second at 17-22 % of the pixels changed, EST. 10-30M tokens and
  M6's stock memory work (per-level cache sizes, section loads, the 4th disk); neither reaches 11 and no measured
  lever is left that would. Fast RAM as the stated minimum costs no build work (the fast path exists, and
  m6-design's 3-disk layout wants it), keeps every colour, and by PUAE's one ratio gives a 68020 about what 64
  colours give the unexpanded machine (EST. 9 r/s); only the accelerator is MEASURED over the bar (16.3 r/s). It
  follows the author's words of 2026-12-01 (the bar not reached on the stock machine: fast RAM likely a
  requirement) and 2026-12-07 (one adaptive release; if not feasible, fast RAM).
- Open with the author: the decision; whether the one release still starts on an unexpanded machine (below the
  stated minimum: 12.5 r/s with one player, 7.0 with two) or stops with a message, which decides whether M6 does
  any stock memory work; PF_SHADOW=2 into M7OPT (a build session's work; the lead: yes); a PUAE run of the fast
  bench on a1200f1 at today's build before M6's plan (EST. 0.3-0.6M tokens). NOT measured: 64 colours on top of
  fast RAM on a 68020 (the two ratios multiplied give 11.4 r/s: EST. on EST.).
- The reader given at the session's start (build/m7/opt/m19/hw10read.py) had its r/s, front end, latency, gains and
  ratios right; its "changes" column printed the renders, its blitter column 0 (a percentage divided by 1000), its
  "p5" the p50, and it summed three of the seven counters. hw10check.py replaces it.
- Cost: the lead alone; me.py at the docs' writing: lead ee3baf3a: 16 req, read 1.44M, ctx 155k; two requests more
  to close (my estimate 0.6-1.2M, the go 1-2M: the context for the recommendation took six requests the estimate
  had not counted).
- **PUAE on five machines (the author's request, the same evening; MEASURED PUAE;
  build/m7/opt/m19/pu/result.txt).** It supersedes two statements above: the "about 9 r/s" for a 68020 with fast
  RAM, and the PUAE run listed as open. The fast bench at today's tree (`bench.py build --profile fast --define
  M3_DEBUGPAL=0 --define M7OPT=1`, build 208482, fast cache 2) ran on four machines side by side (pu/run.sh); the
  plain A1200 is 9.32's control run (the chip build at B', build 782651). The cycle-exact setting is on for every
  machine and no JIT is in use. The three models that emu.py lacks are added by pu/x.py without touching it: 2 MB
  of fast RAM; a 68030 at 7 x 3.55 = 24.8 MHz with 1 MB; a 68040 at 11 x 3.55 = 39.0 MHz with 2 MB (the core takes
  the clock in whole multiples). PUAE's 68030 and 68040 timing is approximate (emu.py's note): only the three
  68EC020 rows are cycle-exact. The real plain A1200 beside the first row: 12.54 / 12.46 / 7.06 / 6.99 r/s.

| machine (PUAE) | r/s: 1P sequential / 1P overlap / 2P sequential / 2P overlap | x the plain A1200 | 2P against the bar of 11 | front end, k CCK a render | blitter, k CCK a render | logic, k CCK a tick | latency, frames | p5 r/s |
|---|---|---|---|---|---|---|---|---|
| A1200, 68EC020, no fast RAM (the chip build at B') | 15.52 / 15.50 / 8.93 / 8.91 | 1.00 / 1.00 / 1.00 / 1.00 | -2.07 / -2.09 | 92 / 92 / 166 / 166 | 49 / 84 / 56 / 125 | 23 / 23 / 26 / 26 | 4.18 / 4.19 / 6.53 / 6.55 | 10.00 / 10.00 / 4.54 / 4.16 |
| A1200 + 1 MB of fast RAM | 20.91 / 20.98 / 12.35 / 12.34 | 1.35 / 1.35 / 1.38 / 1.39 | +1.35 / +1.34 | 62 / 62 / 111 / 112 | 75 / 96 / 103 / 146 | 16 / 17 / 19 / 19 | 3.30 / 3.29 / 4.98 / 4.99 | 12.50 / 12.50 / 6.25 / 6.25 |
| A1200 + 2 MB of fast RAM | 20.91 / 20.98 / 12.35 / 12.34 | 1.35 / 1.35 / 1.38 / 1.39 | +1.35 / +1.34 | 62 / 62 / 111 / 112 | 75 / 96 / 103 / 146 | 16 / 17 / 19 / 19 | 3.30 / 3.29 / 4.98 / 4.99 | 12.50 / 12.50 / 6.25 / 6.25 |
| 68030 at 24.8 MHz + 1 MB of fast RAM (timing approximate) | 24.37 / 24.58 / 16.09 / 16.16 | 1.57 / 1.59 / 1.80 / 1.81 | +5.09 / +5.16 | 41 / 41 / 65 / 64 | 84 / 99 / 115 / 149 | 13 / 14 / 16 / 16 | 2.92 / 2.90 / 4.04 / 4.02 | 16.66 / 16.66 / 8.33 / 8.33 |
| 68040 at 39.0 MHz + 2 MB of fast RAM (timing approximate) | 24.10 / 24.20 / 15.24 / 15.24 | 1.55 / 1.56 / 1.71 / 1.71 | +4.24 / +4.24 | 47 / 47 / 79 / 79 | 90 / 102 / 123 / 153 | 10 / 11 / 13 / 13 | 2.95 / 2.94 / 4.22 / 4.22 | 16.66 / 16.66 / 8.33 / 8.33 |

- Fast RAM on the 68EC020: x 1.35, 1.35, 1.38, 1.39 of the plain machine (5.4's x 1.31 was M5's build): 20.91 /
  20.98 / 12.35 / 12.34 r/s, with two players +1.35 / +1.34 over the bar in PUAE, where the plain machine is -2.07
  / -2.09 and O9 on the plain machine +0.33 / +0.24 (9.32). The second megabyte changes nothing (the same changes
  to the count: the build takes a fixed allocation), so the speed asks for 1 MB and the amount is M6's question.
- What it says about a real 68020 with fast RAM: PUAE flatters the real plain A1200 with two players by a fifth
  (real / PUAE 0.783 to 0.791, above). If it flatters the fast-RAM machine as much, two players run at 9.7-9.8 r/s;
  if it is as close as on the TF1260 (bench.md 9.13: within 2 %), at 12.3. EST. 9.7-12.3 r/s: the bar lies inside
  the range and only a real RAM-only card can say. Either end is above the 8.7-8.9 r/s MEASURED for 64 colours on
  the unexpanded machine.
- The 68030 and the 68040 land where the real TF1260 did (24.9 / 16.3 r/s, bench.md 9.13): 24.37 / 24.58 / 16.09 /
  16.16 and 24.10 / 24.20 / 15.24 / 15.24 r/s, a render every second frame with one player and every third with two
  (p50 25.00 and 16.66). The front end is down to 41 / 41 / 65 / 64k CCK a render and the blitter's time a render
  up to 84 / 99 / 115 / 149k: the blitter and the chip bus set the pace there (my reading), so the 68040's place
  just under the 68030 is inside PUAE's approximation for both, not a finding. The 68040 run took the fast build's
  MMU path (its SYS mmu line).
- Counters: decmiss, renderer, late swaps and unexpected irq 0 on every machine, sync lost never; no amiga-only
  overruns and no deadline hits on the fast builds. The recommendation on decision 28 stands and is firmer: in PUAE
  fast RAM gives the 68EC020 more than 64 colours give it (x 1.38 against x 1.26 with two players), with every
  colour kept.
- Cost of the follow-up: me.py at its writing: lead ee3baf3a: 28 req, read 3.58M, ctx 200k (my estimate for it
  0.8-1.4M on top of the read).

### 9.34 Decisions 33-36 (decision 28 answered); what sets the pace on a fast CPU (session 19, 2026-12-10; MEASURED PUAE)

- **Decisions (the author, 2026-12-10, after 9.33).** 33 (decision 28 answered): fast RAM is the stated minimum and
  no 64-colour mode is built. 34: the release stops gracefully on a machine without fast RAM, as on an A500 or a
  non-AGA machine; there is one audio set, the full one, and no reduced one. 35: PF_SHADOW=2 enters M7OPT, "no
  matter what the minimum hardware" (a build session's work). 36: the stated minimum is 1 MB of fast RAM and the
  disk layout adapts to it. The author on 33: "this isn't a flight sim where you can disable graphics to make the
  game run decently on minimum hardware: it's a brawler that doesn't forgive slowdowns easily"; on 34: the full
  audio set "in my understanding wouldn't have fit the 2 MB chip anyway" (not re-checked here). Consequences (the
  lead's reading): the chip-only path with its cache sizes B', M6's stock memory work and the 4th disk leave the
  plan; deferred 224 is closed and 221 decided.
- **Do the optimisations carry over to fast RAM (the author's question; MEASURED PUAE,
  build/m7/opt/m19/pu/result2.txt).** On the 68EC020 with 1 MB: M7OPT gives +6.3 / +6.0 / +6.2 / +7.0 % and
  PF_SHADOW=2 +2.7 / +3.6 / +3.6 / +3.4 % on top (21.48 / 21.74 / 12.79 / 12.76 r/s). B' is the chip build's cache
  sizing and has no fast-RAM counterpart. On the 68030 and above the CPU is no longer the bound (below), so they
  will show little in r/s there (EST.; not measured).
- **The author's question: can a faster CPU bring one and two players to the same speed?** Not as the renderer
  stands: beyond a 68030 the blitter sets the pace. MEASURED in PUAE (the fast bench at today's tree; pu/run2.sh;
  the cycle-exact setting, no JIT; the 68030's and 68060's CPU timing is approximate in PUAE, its blitter phase was
  within 3 % of the real machine's in bench.md 9.11, and its 68060 within 2 % of the real TF1260 in bench.md 9.13):

| machine and build (PUAE, the fast bench) | r/s: 1P sequential / 1P overlap / 2P sequential / 2P overlap | p50 r/s | front end, k CCK a render | blitter phase, k CCK a render | chain blocks a render | blitter busy, % of the time |
|---|---|---|---|---|---|---|
| 68EC020 + 1 MB, without M7OPT | 19.68 / 19.79 / 11.63 / 11.53 | 16.66 / 16.66 / 12.50 / 12.50 | 71 / 71 / 125 / 127 | 76 / 96 / 103 / 149 | 73 / 72 / 181 / 190 | 57 / 74 / 55 / 81 |
| 68EC020 + 1 MB, M7OPT | 20.91 / 20.98 / 12.35 / 12.34 | 25.00 / 25.00 / 12.50 / 12.50 | 62 / 62 / 111 / 112 | 75 / 96 / 103 / 146 | 71 / 70 / 184 / 183 | 57 / 74 / 55 / 81 |
| 68EC020 + 1 MB, M7OPT + PF_SHADOW=2 | 21.48 / 21.74 / 12.79 / 12.76 | 25.00 / 25.00 / 12.50 / 12.50 | 57 / 57 / 104 / 105 | 76 / 95 / 101 / 145 | 69 / 70 / 172 / 180 | 59 / 76 / 55 / 80 |
| 68030 at 24.8 MHz, M7OPT | 24.37 / 24.58 / 16.09 / 16.16 | 25.00 / 25.00 / 16.66 / 16.66 | 41 / 41 / 65 / 64 | 84 / 99 / 115 / 149 | 65 / 66 / 166 / 164 | 68 / 82 / 63 / 82 |
| 68030 at 24.8 MHz, M7OPT, 6 planes (oracle) | 29.46 / 29.84 / 20.40 / 20.49 | 25.00 / 25.00 / 25.00 / 25.00 | 36 / 36 / 56 / 56 | 69 / 75 / 92 / 113 | 49 / 49 / 123 / 122 | 71 / 82 / 64 / 80 |
| 68060 at 57 MHz, M7OPT | 25.73 / 25.65 / 16.64 / 16.66 | 25.00 / 25.00 / 16.66 / 16.66 | 46 / 46 / 76 / 76 | 111 / 111 / 159 / 161 | 63 / 64 / 164 / 162 | 82 / 83 / 82 / 84 |
| 68060 at 57 MHz, M7OPT, 6 planes (oracle) | 30.66 / 30.53 / 20.97 / 20.99 | 25.00 / 25.00 / 25.00 / 25.00 | 42 / 42 / 66 / 66 | 93 / 94 / 125 / 128 | 48 / 49 / 121 / 119 | 83 / 84 / 80 / 82 |
| 68060 at 85 MHz, M7OPT | 25.55 / 25.65 / 16.56 / 16.59 | 25.00 / 25.00 / 16.66 / 16.66 | 46 / 46 / 76 / 76 | 111 / 111 / 159 / 162 | 64 / 64 / 163 / 164 | 82 / 83 / 82 / 84 |

- A 68060 at 85 MHz against one at 57 MHz: -0.7 / +0.0 / -0.5 / -0.4 %: half as much CPU again changes nothing. The
  blitter is busy 82-84 % of the time there, with one player and with two.
- The step: with two buffers a render ends on a whole frame (70.9k CCK). On the 68060 one player needs 111k CCK of
  blitter phase a render (1.56 frames: every second frame, 25 r/s) for 64 chain blocks; two players 161k (2.27
  frames: every third frame, 16.7 r/s) for 162.
- 6 planes as an oracle (a quarter of the blitter's planes gone; not a look to ship): 29.46 / 29.84 / 20.40 / 20.49
  r/s on the 68030 (+20.9 / +21.4 / +26.8 / +26.8 %), 30.66 / 30.53 / 20.97 / 20.99 on the 68060 (+19.2 / +19.1 /
  +26.1 / +26.0 %). Two players move to a p50 of 25.00 r/s, but so does one player move up: both rise and they do
  not meet.
- The lead's reading of the two points (one player, two players), NOT measured apart: the blitter phase is
  0.25-0.51k CCK a chain block plus 57-81k CCK a render that does not depend on the blocks, about a frame. If the
  study confirms it, that part is what holds even one player at 25 r/s.
- What could bring the two together (all EST., nothing built). (1) Drawing taken off the blitter where the CPU is
  fast: the 68060 spends 1-2k CCK a tick on the game and 76k a render on the front end and waits for the blitter
  the rest of the time; a CPU draw path for a share of the chain, the share growing with the CPU, is the one lever
  by which a faster CPU makes two players faster. Its bound is the chip bus (the picture is in chip RAM); a large
  piece of work (the routine, the order between CPU-drawn and blitter-drawn objects, the proofs against MAME). (2)
  The part of the blitter phase that does not depend on the blocks, if it is confirmed: less of it lifts both and
  decides the whole-frame step each lands on. (3) A third buffer on fast-RAM machines (the direction of 2026-11-22
  kept it possible): no whole-frame wait, so by the phase's length two players would show at about 22 r/s and one
  at about 32.
- Proposed (the lead's; the author decides): a study on the fast bench in PUAE before any of it is built: what the
  block-independent part is, oracles on the 68030 and 68060 (no background, no sprites, a share of the chain drawn
  by nobody), the bus arithmetic of a CPU draw path; EST. 2-4M tokens, no hardware (one TF1260 run when the board
  next goes in). It does not block M6. Deferred 225 carries it.
- Cost: me.py at this writing: lead ee3baf3a: 34 req, read 4.97M, ctx 242k.
- Decision 37 (the author, 2026-12-10): the study first, in a fresh session (session 20;
  build/m7/opt/next_prompt_s20.md); M6's plan after it (session 21; build/m7/opt/next_prompt_s21.md).

### 9.35 What sets the pace on a fast CPU: the study (session 20, 2026-12-10; MEASURED PUAE, EST. where marked)

Facts: build/m7/opt/m20/facts.md (the full table); runs and tools build/m7/opt/m20/pu. No source change: hooks and
oracles in a scratch copy only (pu/patch.py), nothing kept. The fast bench at M7OPT on the 68EC020 + 1 MB, the
68030 at 24.8 MHz and the 68060 at 57 MHz; PUAE's 68030 / 68060 timing is approximate; no real-machine run.

- **The anatomy of a render** (sequential runs; hooks at the chain's start, its end and the commit; the three parts
  add up to the window on every run; a frame = 71.05k CCK):

  | machine | players | r/s | period k CCK (frames) | chain run | swap wait | start gap | front end | blocks |
  |---|---|---|---|---|---|---|---|---|
  | 68EC020 + 1 MB | one | 20.88 | 170 (2.39) | 88 (52 %) | 40 (23 %) | 42 (25 %) | 62 | 70 |
  | 68EC020 + 1 MB | two | 12.36 | 288 (4.05) | 143 (50 %) | 41 (14 %) | 103 (36 %) | 112 | 182 |
  | 68030 24.8 MHz | one | 24.48 | 145 (2.04) | 84 (58 %) | 38 (26 %) | 23 (16 %) | 41 | 65 |
  | 68030 24.8 MHz | two | 16.11 | 221 (3.11) | 139 (63 %) | 39 (17 %) | 43 (20 %) | 65 | 167 |
  | 68060 57 MHz | one | 25.66 | 139 (1.95) | 80 (58 %) | 38 (28 %) | 20 (14 %) | 46 | 65 |
  | 68060 57 MHz | two | 16.62 | 214 (3.01) | 132 (62 %) | 40 (18 %) | 42 (20 %) | 76 | 164 |

  Session 19's "blitter phase" (111k / 160k) was r_bltacct's per-frame accounting from the chain's start to line 0:
  the run and a part of the wait. Its "block-independent part" is two waits: the swap wait (38-41k: half a frame on
  every machine, one player and two) and the start gap (68060 20k / 42k, 68030 23k / 43k: the front end still running after
  the commit, then the wait for line 20; 68EC020 42k / 103k). Inside the run, object draws are 75-78 %; an object-draw block
  costs 1.21k / 0.73k on the 68060 (one player / two); the rest of the run is 18k for 13 blocks / 32k for 27.
- **The oracles** (r/s one player / two; in brackets two players as a share of one):

  | oracle | 68EC020 + 1 MB | 68030 24.8 MHz | 68060 57 MHz |
  |---|---|---|---|
  | today (M7OPT) | 20.88 / 12.36 (59 %) | 24.48 / 16.11 (66 %) | 25.66 / 16.62 (65 %) |
  | no background cells | 21.13 / 12.67 (60 %) | 24.63 / 16.34 (66 %) | 25.87 / 16.87 (65 %) |
  | object draws: half dropped | 26.92 / 16.23 (60 %) | 31.53 / 22.00 (70 %) | 33.13 / 22.69 (69 %) |
  | object draws: three quarters dropped | 30.82 / 19.12 (62 %) | 36.27 / 26.54 (73 %) | 38.13 / 27.45 (72 %) |
  | object draws: all dropped (a CPU draw path that costs nothing) | 35.59 / 23.26 (65 %) | 41.57 / 32.85 (79 %) | 42.93 / 33.72 (79 %) |
  | no blits at all (the front end alone) | 38.89 / 28.23 (73 %) | 49.25 / 40.92 (83 %) | 49.10 / 41.48 (84 %) |
  | no sprites (nothing to draw) | 49.31 / 48.80 (99 %) | 49.90 / 49.80 (100 %) | 49.90 / 49.87 (100 %) |
  | 6 planes (9.34; ruled out by decision 33) | - | 29.46 / 20.40 (69 %) | 30.66 / 20.97 (68 %) |
  | a third buffer alone, EST. at most (period = chain run + front end) | 23.7 / 13.9 (+13 / +13 %) | 28.3 / 17.4 (+16 / +8 %) | 28.1 / 17.1 (+9 / +3 %) |

  No oracle makes the two equal while anything is drawn. With every object draw off the blitter two players pass
  today's one player; with no blits at all the front end sets the pace. Two players' renders ending within two
  frames on the 68060 (today / half / three quarters / all object draws dropped): 40 / 70 / 85 / 95 %; for two players to average
  25 r/s the share that must leave the blitter at no cost is 62 % on the 68060, 67 % on the 68030, and on the
  68EC020 it is not reached (23.3 r/s with all of them off).
- **The chip bus and the front end.** A CPU long read from chip RAM costs 5.5 / 5.4 / 7.0 CCK (68EC020 / 68030 / 68060) with
  the blitter working and 2.5 / 2.5 / 3.7 with it idle (probe: 4,096 reads at every 16th chain start). The front end is
  46k / 76k on the 68060 and 41k / 65k on the 68030 (68EC020 62k / 112k): the faster CPU gains nothing, and with no sprites it is
  still 21k. What it consists of on a fast CPU is NOT found (a profile's work). Masks and sources are all in chip
  RAM today (READ: tile cache 160 KB, composed cache 88 KB; 728 KB of chip in all).
- **The levers, at most.** (1) A CPU object draw path on a 68030 and up: the ceiling is the "all dropped" row;
  EST. between the half and the three-quarter rows: 32-38 r/s for one player and 22-27 for two (a masked object blit
  takes 3-4 bus cycles a word, the CPU one chip access a word with masks and sources in fast RAM and nothing for
  transparent longs; the words an object holds, the CPU's own time and the blitter's loss are NOT measured). It
  wants 248 KB of fast RAM (352 KB if the restores move too), the exact job against MAME and dumps equal to the
  blitter path; EST. 33-45M tokens after a measuring prototype of 3-5M. (2) A third buffer alone: the swap wait is
  where the front end runs today, so EST. at most +3 to +16 % (the table's last row; +5 / +2 / -6 % was measured
  on the stock machine on 2026-11-22); 107 KB of chip RAM; EST. 12-18M. (3) The front end itself: NOT studied.
- **The answer.** A faster CPU cannot bring two players to one player's speed with today's renderer, and no single
  lever measured here does: both are bound by the chip bus, and two players' front end is 1.5-1.7 times one
  player's. A CPU object draw path can bring two players on a 68030 / 68060 to about today's one-player speed
  (EST.), while one player rises too (two players stay near 70 % of one). Equal rates need a cap (the fixed
  cadence of 2026-11-22) on top. The 68EC020 + 1 MB takes none of it: its front end already leaves the blitter
  idle (start gap 42k / 103k); the path is chosen by CPU at boot and the blitter path stays byte-equal there.
- **Recommendation (one; the author decides).** No lever is built now: M6's plan goes next and keeps 248 KB of fast
  RAM (352 KB with the restores) assignable on 68030-and-up machines, and the third buffer stays "not made harder"
  with no chip RAM held. The CPU object draw path is the lever to pursue, starting with a one-session measuring
  prototype (build/m7/opt/next_prompt_s21_proto.md) before any build session. Deferred 225 carries it.
- Cost: lead e5f64000: 31 req, read 4.62M, ctx 255k at this writing, two requests more to close (estimate 2.6-3.8M; the author's 2-4M).
- Decisions 38-39 (the author, 2026-12-10, after the study). 38: two players at about today's one-player speed is an acceptable close match ("Yeah I can take that. Maybe a cap at 25 r/s would even things out": the cap is a maybe, not decided).
  39: "measuring prototype first": the CPU object draw's measuring prototype goes before M6's plan (build/m7/opt/next_prompt_s21_proto.md; M6's plan after it, next_prompt_s21.md).
  Still open: whether the fast-CPU path may want fast RAM beyond the 1 MB minimum (the prototype measures sources read from chip RAM against a fast-RAM copy: it answers first); the third buffer stays as decided on 2026-11-22.
- Decision 40 (the author, 2026-12-10): "let M6 use up the Chip RAM until we decide to implement the third buffer": M6's
  layout holds no chip RAM for a third buffer; r_target and the RV_W* states stay general. The fast-RAM question (may
  the fast-CPU path want more than the 1 MB minimum) waits for the prototype's result ("let's wait then").

### 9.36 The CPU object draw's measuring prototype and the front end's profile (session 21, 2026-12-11; MEASURED PUAE, EST. where marked)

Decision 39's prototype (deferred 225), in scratch copies only: no source change. Facts build/m7/opt/m21/facts.md;
five agents (P the prototype, F the front end, V the fast-RAM copy, C and C2 the checks). r/s one player seq / ovl,
two players seq / ovl; k CCK a render.

- The prototype: bq_object / bq_objects record each object draw; a copper park before the chain's done blit wakes
  the CPU, which draws the same rectangles in 8 planes with long access (mask read once a position, transparent
  longs skipped) and then releases the done blit: the draw after every restore, composition and cell, the commit
  only after the chain and the CPU draw. C confirmed the rectangles, the bus count, the objects, the order and the
  commit rule, and every figure.
- Sources and masks read from chip RAM (XA): 68060 26.24 / 26.12 / 17.18 / 17.11 (+2 to +3 %), 68030 two players
  17.63 / 17.57 (one player void), 68EC020 + 1 MB 18.43 / 18.27 / 10.94 (-12 %).
- Read from a 172 KB fast-RAM copy (XF; C2 confirmed): 68060 28.63 / 28.64 / 18.75 / 18.74 (+12 to +13 %), 68030
  28.12 / 28.10 / 18.47 / 18.54 (+14 to +15 %), 68EC020 + 1 MB 18.68 / 18.56 / 10.93 / 10.86 (-10 to -12 %). Renders
  within two frames (one player / two): 68060 84 / 40 % -> 94 / 51 %, 68030 78 / 38 % -> 94 / 52 %. The copy's 200 KB
  block fits beside today's build in 1 MB (68.8 KB left); upkeep 3.0 / 7.8k a render. The draw (42-65k on the
  68060) still runs with the blitter idle; the interrupt draw holds back the game bodies (Amiga-only overruns, base
  0; the same game ticks done).
- Against session 20 (9.35): its EST. for the path (two players 22-27, one 32-38) was too high; the prototype lies
  below the D4 oracle. Two players reach 73-75 % of today's one player, not the close match of decision 38.
- The front end (F): every part is chip-bus work; no part gains from the 68030 to the 68060 but spr_emit. 68060 two
  players: spr_prepare 46.0k (SPR_DATA tables, piece lists, cache entries, tile decodes), pf_snap 10.2k (an 8 KB
  chip-to-chip copy of the VRAM shadows), pf_prepare 4.4k, spr_emit 5.4k, r_alloc 4.0k, spr_snap 3.3k, r_pal 1.6k.
  With no sprites 21.7-22.9k (pf_snap 10k, pf_prepare 3.7k, r_alloc 2k, spr_snap 2k, r_pal 1.5k). Much of it is
  data only the CPU uses, kept in chip RAM by the fast profile.
- EST.: a real path +8 to +15 % on 68030-and-up (33-45M tokens plus the tick timing), off on the 68EC020; a cap at
  25 r/s brings one player to about 23-24 and leaves two players as they are; the front end's CPU-only data in fast
  RAM about +10 to +15 % with two players on every machine, the minimum included (NOT measured).
- MY RECOMMENDATION (the author decides): the CPU object draw path is not built now (an option for 68030-and-up later,
  no RAM held); M6's plan next, holding fast RAM for the front end's CPU-only data, that move measured by an oracle
  (EST. 2-4M) before it is built, as M6's first speed step.
- Questions for the author: (1) the CPU path not built now: agreed? (2) the front end's move: inside M6 with an
  oracle first (my word), or measured before M6's plan? (3) a cap at 25 r/s still wanted?
- DECIDED, decisions 41-43 (the author, 2026-12-11, after the prototype): 41 the CPU object draw path is not built now (an option for 68030-and-up later, no RAM held); 42 the front end's move of its CPU-only data into fast RAM goes inside M6 (an oracle first, as M6's first speed step; M6's plan holds fast RAM for that data); 43 no cap at 25 r/s for now: it matters only once one player runs well above 25 r/s after a 68030-and-up speedup (today it would slow one player to about 23 r/s, EST., and leave two players as they are; on the 68EC020 it changes almost nothing).

### 9.37 The front end's fast-RAM oracle; PF_SHADOW=2 built into M7OPT (session 22, 2026-12-11; MEASURED PUAE, EST. where marked)

MEASURED (PUAE, the fast bench with M3_DEBUGPAL=0 M7OPT=1 PF_SHADOW=2, session 20's hooks; r/s runs 1P seq / ovl, 2P seq / ovl):
- 68EC020 + 1 MB: base 21.52/21.63/12.74/12.75, ALL 22.88/23.29/13.88/13.96: +7.0 % 1P, +9.2 % 2P; 2P front end 104.7 -> 86.4 k CCK, start gap 96.6 -> 76.1 k; within two frames 1P 62 -> 70 %, 2P 27 -> 33 %.
- 68030: base 25.06/25.24/16.46/16.48, ALL 26.77/27.09/18.10/18.26: +7.1 % 1P, +10.4 % 2P; 2P front end 59.6 -> 34.6 k CCK, start gap 39.2 -> 19.9 k; within two frames 1P 82 -> 91 %, 2P 40 -> 48 %.
- 68060: base 26.21/26.17/17.04/16.98, ALL 28.39/28.38/19.26/19.24: +8.4 % 1P, +13.2 % 2P; 2P front end 70.7 -> 38.0 k CCK, start gap 39.2 -> 15.7 k; within two frames 1P 87 -> 96 %, 2P 43 -> 53 %.
- Each group alone (020 / 030 / 060): SPR_DATA's tables (71.2 KB) +6.1 / +7.4 / +10.0 % 2P (+4.7 / +4.4 / +6.1 % 1P); the VRAM shadows (24 KB) +2.0 / +2.2 / +1.8 % 2P (+2.2 / +1.5 / +2.4 % 1P); the piece lists (24 KB) +0.9 / +1.6 / +1.7 % 2P (+0.8 / +0.9 / +1.8 % 1P).
- The front end's parts, 2P, k CCK a render, base -> ALL (F's marks): 68060 spr_prepare 45.6 -> 21.2, pf_snap 5.7 -> 2.9, pf_prepare 4.4 -> 2.2, spr_snap 3.3 -> 2.1, r_alloc 4.0 -> 3.4, spr_emit 5.5 -> 4.2, all 71.1 -> 38.6; 68EC020 + 1 MB spr_prepare 64.4 -> 51.0, pf_snap 5.7 -> 4.1, pf_prepare 9.8 -> 8.1, spr_snap 5.5 -> 5.0, r_alloc 4.4 -> 4.2, spr_emit 11.9 -> 10.8, all 107.1 -> 88.6.
- The chain run and the swap wait do not change (2P 060 131.4 -> 129.4 / 38.4 -> 39.6 k): the gain is the front end and the start gap.
- Sync: every run done, renders at or above the base's in every pair (no desync). Moved: 119.2 KB (SPR_DATA's tables 71.2 KB used of a 73,120-byte region, the VRAM shadows 24 KB, the piece lists 24 KB); the fast block $2A000 -> $49000 (+124 KB); on the 1 MB models 268.8 KB free after today's block -> 144.8 KB: it fits beside today's build.
- Against session 21's EST. (F: -24 to -29k CCK a 2P render on the 68060, +10 to +15 % 2P on every machine): the front end lost more than estimated on the 68060; the minimum gained a little less (+9.2 % 2P).
- Left in chip, with the reason: the arcade VRAM and palette pages (the game's own code writes them at fixed addresses: moving them needs a table of the image's fields, as fast_wram.tsv for the work RAM; EST. about 3k CCK a 2P render), STATUS, R_SNAP, R_STATS, R_LOG (the harness and bench.py read them from chip dumps; tens of accesses a render). The tile decode and the composed cache stay in chip (blitter sources).
- How: scratch copies (build/m7/opt/m22/o/patch.py on m20's hooks, F's marks for the parts): three new fast classes (SPRD = spr.s's SPR_DATA at its own map symbol, same chip address; VSHADOW; PIECES), chosen per build by XFR; every build's payload equal to the base's but the relocation table (SPRD 15 fields, VSHADOW 1, PIECES 1). 7 builds, 21 runs.

PF_SHADOW=2 INTO M7OPT (deferred 221, decision 35): src/hal/hal.s's M7OPT block sets PF_SHADOW = 2 unless PF_SHADOW is defined (3 lines); --define PF_SHADOW=2 still accepted, --define PF_SHADOW=1 keeps the old copy.
- (a) byte-equal (p/cmp.txt): 15 of 15 pairs: the playable chip / fast at M7OPT now = M7OPT + PF_SHADOW=2 before (and = session 18's proved ps2 ADFs); PF_SHADOW=1 now = M7OPT before; M7O_OFF unchanged; the fast and chip bench (fixed --build-id 22022) the same; the control (M7OPT vs + PF_SHADOW=2 before) differs.
- (b) the exact job against MAME with the product's flags (M2_DEFINES=M7OPT=1, PF_SHADOW=2 implied): pen 20 of 20 renderer-exact and MAME-exact, game colours 20 of 20, lockstep 24 of 24 both; the playable's attract (12,000 frames) as session 18's (only emu.log / run.json differ)
- (c) the long check m22c1 PASSED but for the one known failure (accept chip's build_play rc 1, deferred 189), as session 18: scenario SHA-1s ok (26 ADFs), s11 proofs ok, accept fast and chip 86 jobs each, 205 of 205 dumps equal, 165 of 165 renderer-exact and MAME-exact, the planted faults detected, the working tree unchanged; the chip bench a1200 16.54 / 16.52 / 9.28 / 9.30 r/s

- M6's plan (m6-design.md 1.8): the move is M6's first speed step (M6-1, EST. 3-5M); the minimum's fast RAM holds it (824 KB of 1 MB with today's allocation, 144.8 KB left); no RAM for the CPU path (decision 41).

### 9.38 M6-1 built: the front end's CPU-only data in fast RAM (session 23, 2026-12-11; MEASURED PUAE / MAME)

The front end's move (decision 42, 9.37's oracle) is in the product's fast profile: spr.s's SPR_DATA as map region
SPRD, and the VRAM shadows, the piece lists and SPRD as fast classes (m6-design 1.10 has the build, the proofs and
the 68EC020 answer). PUAE with m20's hooks: 68EC020 + 1 MB 22.81 / 23.31 / 13.75 / 13.96 r/s (1P seq / ovl, 2P seq / ovl), 0.99 % at most from the oracle's ALL; against session 22's base +6.9 % 1P, +8.7 % 2P; 68030 26.80 / 27.09 / 18.10 / 18.21 r/s (1P seq / ovl, 2P seq / ovl), 0.26 % at most from the oracle's ALL; against session 22's base +7.1 % 1P, +10.2 % 2P; 68060 28.39 / 28.38 / 19.26 / 19.24 r/s (1P seq / ovl, 2P seq / ovl), 0.03 % at most from the oracle's ALL; against session 22's base +8.4 % 1P, +13.2 % 2P. The VRAM / palette oracle (decision 49, EST. about 3k CCK a
render) and the transitions measured again with F1's oracle (decision 50, deferred 124 / 128) were not run (cost);
they are on session 24's list.

### 9.39 The VRAM / palette oracle; the transitions measured again with F1's oracle (session 24, 2026-12-11; MEASURED unless EST.)

The VRAM / palette ORACLE (decision 49; scratch, not kept): VRAM ($080000, 16 KB) and PALETTE (2 KB) as fast classes at block offsets $49000 / $4D000 (FAST_BLOCK $4E000); the image's fields from the code analysis (build/code/patches_B.tsv at build time: 8 VRAM, 9 palette, start / end pairs included; never tracked); hal.s copies both pages chip -> fast once after fast_image. MEASURED, the fast M7OPT bench, base -> oracle (r/s, 1P seq / ovl, 2P seq / ovl): 68EC020 (a1200f1) 22.90 / 23.30 / 13.80 / 14.00 -> 23.24 / 23.79 / 13.54 / 13.53 (+1.5 / +2.1 / -1.9 / -3.3 %); 68030 (x_030_25) 26.80 / 27.09 / 18.10 / 18.24 -> 27.53 / 27.70 / 18.65 / 19.05 (+2.7 / +2.3 / +3.0 / +4.5 %); 68060 28.42 / 28.42 / 19.24 / 19.20 -> 29.31 / 29.26 / 21.00 / 21.04 (+3.1 / +2.9 / +9.2 / +9.6 %). Front-end CCK a render -7.8 / -3.8 % (020 1P / 2P), -24 / -21 % (030), -32 / -26 % (060). The 020's 2P loss is not explained (deferred). The exact job duo1_stage1 on the oracle (a check, not a proof): pen 20 of 20 renderer-exact, MAME-exact only 4 of 20: the field table misses some of the game's VRAM / palette accesses (addresses the code analysis did not list), so the oracle's figures are indicative, not the measure of a correct move; a product step needs the complete field list first.

The transitions (decision 50; deferred 124 / 128), s9e's method on today's fast M7OPT playable (M6-1), PUAE a1200f1 / a1200_030 / a1200_060, MEASURED (renders in the scene; MAME: picture changes): the logo onto the wall 5 / 8 / 8 (MAME 51 in 53 frames; s9e: fast 6, 060 9); the sheets rolling in 5 / 7 / 7 (MAME 14 in 34; s9e 4 / - / 6); the diamond close 3 / 4 / 4 (MAME 18 in 22); scene f 13 / 15 / 16 (MAME 20 in 45); the sheets b-d render at 41-43 r/s but the picture changes 6-8 times in 233 frames (MAME 30): those renders do not carry the change. F1's ORACLE (upper bound: pf_emit skips group 4 on a full-scene render with no pieces; the picture is stale, so no disk to look at): sheets 5 -> 6 / 7 -> 10 / 7 -> 11 renders (+20 / +43 / +57 %), logo 5 -> 5 / 8 -> 9 / 8 -> 10, the diamond unchanged (objects on screen). 128's probe (SNF_SCENE's cause, a1200f1): in the logo and the sheets every scene flag comes from the FG-BG Y offset (5-6 a scene); X offset, R0 and pal2bank never (pal2bank once at scene 1). Reading: F1 alone does not close the gap; the cause is F2's (the FG Y-offset overlay by blitter, s9e EST. ~1 KB, medium risk); the diamond is F3's. The in-game wipe: not measured (no m2play script).

Facts: build/m7/opt/m24/facts.md; tables build/m7/opt/m24/chain3.log, build/m7/opt/m24/t/table.txt.
