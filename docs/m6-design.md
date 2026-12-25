# M6 design: trackloader and the multi-disk set

Status (2026-12-04): **planning collected before M6; nothing is decided.** The decisions are the
author's (1.5 lists them). Section 1 is built from build/perf/m4b/d6a/facts.md and the tables
beside it (tiles_k.md, sound_k.md), corrected by d6v's check (build/perf/m4b/d6v_note.md), all
untracked. No ROM content: counts, sizes, tile numbers.

**How to read the numbers.** KB = 1,024 bytes. MEASURED = from facts.md, which names the source
of each figure (MAME runs of the arcade game, build reports, the emulated A1200); EST. = an
estimate, with its basis; ASSUMED = an earlier design figure, unchecked; HRM = hardware knowledge
from memory, not checked against the manual. "f2" = section 2 of facts.md. Graphics are the
store's random-access ZX0 blocks (one per 128-byte tile) seen in the 1-player MAME run full2;
"on disk" adds the store's directory, x 1.13 (MEASURED on the m2p set: 68,282 B over 517,344 B).
A disk-side list of about 3 B per block, the directory rebuilt at load, would make it about x 1.06
(EST.: about 7 % less per disk; d6v F13).

## 1. Assets across floppies: fewer disk swaps

### 1.1 The goal

The author, 2026-12-04: "This is admittedly M6 business, but one thing we should carefully plan
is how to distribute tiles, sprites, sounds and music across floppies on a multi-floppy
deployment of the game. The goal is to minimise disk swaps: whether this means replicating
recurring assets across multiple disks, or prioritising those for in-memory caching, will be
among the factors to take into account."

- **A swap** is a prompt to insert another disk (not a read from a disk in a drive, nor disk 1
  at power-on); with two drives a change in either counts. 1.4 counts four scenarios: (a) boot to
  the ending in one 1-player game; (b) a game over in stage k (k = 2, 4, 6), then the attract and
  a new game; (c) the attract left running; (d) a 2-player game.

### 1.2 The facts (condensed from facts.md)

**The sequence (f1, MAME).** Attract (cycle 91 s; one demo per cycle, of stages 1, 2a, 2b, 2c,
3b/6b, 4/7, 5a, each with its stage's song; also ranking, how to play, bios, FBI screen) -> start
screen (waits for ever) -> stages 1-7 -> ending -> attract. A route map before stages 2-6, a wipe
before 7, a title card (~3.3 s) before each; bonus scenes after stages 1-4. Continues are
in-stage (15 s, no scene change). After a game over: the attract, or the start screen with a
credit left; every new game starts at stage 1. The 1P play-through takes 55 min 18 s.

**Per stage** (f2, f3; sets MEASURED; a stage includes its bonus scene; "read s" = on disk at
25 KB/s, EST.; songs with their instrument banks, KB @ 11 kHz, summed without sharing):

| stage | set KB | own (k=1) | new vs all earlier | new vs previous | largest area | on disk | read s | OKI KB @ 8.5 kHz | songs (banks KB) |
|---|---:|---:|---:|---:|---|---:|---:|---:|---|
| attract | 244 | - | 244 | - | - | 276 | 11.0 | 0 | $14 (110) + 7 demo songs |
| 1 | 270 | 38 | 200 | 200 | 1: 269 | 305 | 12.2 | 161 | $17 $0D, jingles (281) |
| 2 | 404 | 19 | 202 | 234 | 2a: 271 | 457 | 18.3 | 150 | $10 $08 $09 $0D (469) |
| 3 | 439 | 39 | 157 | 170 | 3b: 403 | 496 | 19.8 | 213 | $08 $0A $0D (362) |
| 4 | 413 | 73 | 145 | 168 | 4a: 351 | 467 | 18.7 | 118 | $0E $0D (282) |
| 5 | 496 | 44 | 108 | 229 | 5c: 313 | 560 | 22.4 | 102 | $0C $0B $11 (275) |
| 6 | 464 | 47 | 110 | 127 | 6a: 349 | 524 | 21.0 | 86 | $0F $0A (288) |
| 7 | 319 | 25 | 28 | 227 | 7: 319 | 360 | 14.4 | 64 | $0E (139) |
| ending | 136 | 9 | 9 | 117 | 136 | 154 | 6.2 | 0 | $0D (92) |

- Stage 7 + ending: 319 + 117 = 436 KB (493 on disk). "New vs all earlier" sums to the whole
  game: 1,205 KB (with the tiles never displayed: 1,383).

**Recurring sets (f2 a, b).** Tiles by the number k of stages 1-7 that use them:

| k | 0 (attract, ending) | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| KB | 148 | 398 | 284 | 94 | 51 | 79 | 104 | 48 |
| of it also in the attract | 138 | 20 | 7 | 4 | 3 | 3 | 40 | 30 |

- Sprites recur, tilemap tiles do not: 83 of 771 sprite KB are single-stage, 315 of 433 tilemap
  KB are. In 2+ stages: 659 KB; 4+: 282; all 7: 48. The only labelled category is sprite pages
  0-3 (fonts, HUD, portraits), 9 KB, already static in the store.
- The attract is a cross-section of the game: 138 of its 244 KB are in no stage, 70 in 6-7
  stages; its 8 songs are $14 and songs of stages 1-7.
- Sound: 28 OKI phrases, 292 KB @ 8.5 kHz (x 0.82 at 7 kHz); 41 KB in all 7 stages, 104 in 4+;
  own phrases only in stages 1 (47 KB) and 3 (73). Jingles $04 $16 $06 and songs $08 $0A $0E $0D
  recur. All 18 songs' instruments: 524 KB @ 11 kHz (397 @ 8.4), 37 FM voices shared (per-stage
  overlap not computed). All sound packed: 0.4-0.6 MB (EST.). M5's resident budget: 300 KB.

**Fixed items, disk, reading (f4).**
- Disk: 160 x 5,632 B = 901,120 B = 880 KB. Disk 1: bootblock 1 KB, program image packed to
  145,422 B (142 KB), HAL region 62 KB (18,416 B free for M5's driver and M6's loader); every
  disk 4 KB for its bootblock and table (ASSUMED). Today's boot: one read of 668,516 B.
- Read: 23.3 KB/s MEASURED (emulated), 25 EST. with steps; unmeasured on the real drive and in
  play. Shrinkler packs blocks to 68-85 % but unpacks at ~18 KB/s on the stock A1200, slower than
  the drive: only for data read once. Raw ZX0 blocks can stream into the store during play.

**Memory for a resident set (f4).**
- Stock A1200: fixed arcade pages 622 KB, resident engine ~870 KB, per-area bank 590 KB (with
  S4's 34-KB hole); with M5's 300 KB of sound, **290 KB for one area's graphics**. Areas above
  it: 3b 403, 4a 351, 6a 349, 6b 344, 7 319, 5c 313, 5a 301 KB. Filling the bank: ~24 s (EST.).
- Fast RAM: 1 MB gives the whole speed gain; 2 MB lets the packed stores leave chip RAM; 4 MB
  keeps the whole game's graphics resident. EST.: 2 MB less the 168 KB moved leaves 1,880 KB
  (1,368 with --fast-mmu's 512-KB image copy) against 1,362 KB for all seen graphics on disk:
  2 MB may already hold them without the image copy.

### 1.3 The factors and the options

1. **Replicate or keep resident.** On a stock A1200 the 290-KB bank is smaller than every stage
   set but stage 1's: a stage streams its areas from the disk in the drive and nothing of another
   stage stays resident, so a stage's disk must hold its **whole** set. Replication is forced;
   only the grouping is a choice. One stage per disk replicates 3,166 (the attract, stages 1-6,
   stage 7 + ending, summed) - 1,205 = 1,961 KB; two per disk do not fit from stage 2 on (pairs
   (2,3) to (6,7): 573-692 KB, 649-781 on disk, plus 300 of sound). With enough fast RAM the
   opposite holds: store each tile once, keep all that was read. The bank holds a whole area only
   after M2's levers (m2-design.md:1393-1395): 7 areas exceed 290 KB, and with one of them in the
   590 KB stage 3 keeps <= 187 KB of sound (4: 239, 6: 241, 7: 271, 5: 277), so 300 KB of sound
   per stage disk is an upper bound.
2. **Resident recurring sets (+R).** The all-7-stage tiles (48 KB) and pages 0-3 (9 KB) are in
   every area anyway: keeping them resident costs the bank ~0 and saves no swap (each stage still
   needs its own tiles, 19-73 KB; 315 KB of single-stage tilemap tiles in all), but frees 49 KB of
   blocks (55 on disk) on every stage disk; the common sound (10 phrases, 41 KB, + jingles $04 $16,
   banks ~71 KB @ 8.4 kHz; stages 1-6) frees up to ~112 KB more (EST., open fact 5). Both are on
   the stage 1 disk anyway: ~167 KB per later stage disk, enough for the 2P margin (1.4).
3. **Stage order.** Play order is fixed and every game restarts at stage 1, so stage 1 on the
   attract's disk saves a swap per game. Stage 7 reuses earlier stages' bosses (28 of 319 KB
   new): nearly free when resident, a whole set when replicated.
4. **The attract after a game over** needs 276 KB on disk and its 8 songs (EST. 250 KB at 11 kHz, 193 KB
   at 8.4 kHz, which takes 57 KB off B1: 8 of the 18 songs' instruments, sharing voices). Options: resident (stock: no, the bank holds the
   stage); replicated on every stage disk (no room, 1.4); **fewer demos**, a short attract
   (title, ranking, how to play, bios, the stage 1 demo, whose tiles and song come with stage 1;
   its own tiles are unknown, open fact 8); or **a swap** to the attract's disk. The arcade's
   other exit, the start screen while a credit is left, skips the attract.
5. **Continues** are in-stage, with no scene change: no load, no swap.
6. **Two players.** 2P sets are EST. +35 % sprite tiles per stage (Phase 0 bots; sprites are 64 %
   of the graphics, so about +22 % per stage), and 2,888 sprite + 1,051 BG tiles were never
   displayed (the M4 blink was such tiles). A disk must carry the 2P set, or a 2P game needs a
   tile that is not on it. 1.4 shows +15 % (EST.: all content 1,383 KB / seen 1,205) and +22 %.
7. **One drive or two.** With DF1 the next disk goes into the idle drive while a stage plays.
   Disk 1 pinned in DF0 keeps the attract and stage 1 online, but each later swap waits at the
   route map; alternating the drives never waits, but takes disk 1 out after stage 2. A set made
   for two drives (E, 1.4) pins boot and all sound in DF0 and puts graphics-only disks in DF1.
8. **Fast RAM: load once.** What has been read stays; swaps happen only on the first visit to a
   disk. Sound still plays from chip RAM only (HRM): cached sound is copied to chip at a stage
   start, without the drive.
9. **A hard-disk install** removes swaps. The trackloader reads tracks, so an install needs a file
   loader (an M6 choice); each disk's data kept in a few large blocks keeps that cheap.
10. **Where swaps can be asked; load times.** The route map (before stages 2-6), the wipe before
    7, the title card, a game over, the start screen; never inside a stage, whose areas stream raw
    from the disk in the drive. Graphics stay ZX0 per tile (a copy: read time only on the stock
    68020). A stage start reads its first area, 12-16 s (305-397 KB on disk), and its sound, 12 s
    raw (17 s Shrinkler-packed): ~24-28 s (EST.) against a ~3.3-s title card and the route map
    (open fact 7). Inside a stage an area load reads up to 323 KB (3a -> 3b: 13 s, in 3a's 34 s).
11. **Disk identity.** An ID and set version in each disk's table, checked after DSKCHANGE; a
    wrong-disk prompt (text from the resident pages 0-3); with two drives, a scan order.
12. **Saving.** Nothing is saved before M6 (m4-design.md:28): settings and key sets need disk 1
    write-enabled (an MFM write, a write-protect check and message) or a save disk.

### 1.4 Candidate layouts

Superseded by 1.7 (the author, 2026-12-07): <= 4 disks with multi-load; these 6-8-disk layouts
(self-contained stage disks, zero swaps in a stage) stay as the record.

Common accounting: a disk holds 880 KB; disk 1's fixed items 205 KB (bootblock 1 + image 142 +
HAL region 62), other disks 4 (ASSUMED); graphics on disk = blocks x 1.13, raw ZX0; Shrinkler
(x 0.68-0.85) only for data read once; sound 300 KB per stage disk (EST.: M5's budget; stages
1-6 measure 305-506 KB before sharing, OKI @ 8.5 kHz + banks x 0.76 for 8.4 kHz; stage 7 169 (240 with the ending's song $0D);
an upper bound, 1.3 item 1) and 250 KB for the full attract's songs (EST., 1.3 item 4). 2P
margins (1.3 item 6): +15 % = all content / seen; +22 % = the 2P estimate, at which B4, B6, B7
and B8 (= C3, C5, C6, C7) overflow by 29, 107, 63 and 25 KB; with +R (1.3 item 2) none does.

**A. Store once, 3 disks (>= 2 MB fast RAM).** The roadmap's "3-disk ADF set" (STATUS.md:936),
gfx-assets.md 6's store-once plan. Each tile and sound on the disk of its first use in play
order, all packed (everything is read once). Nothing replicated; everything read stays
resident: 1,362 KB of graphics plus the sound, 4 MB of fast RAM (EST. 2 MB, 1.2). 1 MB of fast
RAM (required if the stock A1200 misses its 2P bar, STATUS.md:937) cannot hold that: it takes
the stock set with stock swaps (a partial cache is not analysed, open fact 11).

| disk | contents | blocks KB | on disk, packed | sound | fixed | total |
|---|---|---:|---:|---:|---:|---:|
| A1 | boot, full attract | 244 | 188-234 | 250 | 205 | 643-689 |
| A2 | stages 1-3, first uses | 200 + 202 + 157 = 559 | 430-537 | 150 | 4 | 584-691 |
| A3 | stages 4-7 and ending, first uses | 145 + 108 + 110 + 28 + 9 = 400 | 307-384 | 100 | 4 | 411-488 |

- Total 1,638-1,868 of 2,640 KB; sound split 250 + 150 + 100 of the whole 400-600 (EST.). The
  +15 % margin adds at most 81 KB to A2: fits. On a stock A1200, A does not work: stage k's
  shared tiles lie on earlier disks, so its area loads would ask for them inside the stage.

**B. One stage per disk, full attract (8 disks, stock).** Each disk holds the whole set of its
stage (bonus scene included) and the stage's sound.

| disk | contents | blocks KB | on disk | sound | fixed | total | +15 % | +22 % | +22 %, +R |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| B1 | boot, full attract | 244 | 276 | 250 | 205 | 731 | 772 | 791 | 791 |
| B2 | stage 1 | 270 | 305 | 300 | 4 | 609 | 655 | 676 | 676 |
| B3 | stage 2 | 404 | 457 | 300 | 4 | 761 | 830 | 862 | 682 |
| B4 | stage 3 | 439 | 496 | 300 | 4 | 800 | 875 | **909** | 729 |
| B5 | stage 4 | 413 | 467 | 300 | 4 | 771 | 841 | 874 | 694 |
| B6 | stage 5 | 496 | 560 | 300 | 4 | 864 | **949** | **987** | 807 |
| B7 | stage 6 | 464 | 524 | 300 | 4 | 828 | **907** | **943** | 763 |
| B8 | stage 7, ending | 436 | 493 | 300 | 4 | 797 | 871 | **905** | 725-796 |

- Total 6,161 of 7,040 KB. Replicated: 1,961 KB of blocks (1.3 item 1), the recurring sound on
  every disk. Resident: nothing beyond the area in the bank. At +15 % B6 and B7 overflow by 69
  and 27 KB, at +22 % B4 and B6-B8; with +R none (B2 keeps the residents for stage 1; B8: stage
  7's share of the common sound is open). Else lower sound rates, or a measured margin (open
  facts 1, 3).

**C. One stage per disk, short attract with stage 1 (7 disks, stock).** C1 holds the boot, a
short attract (1.3 item 4) and stage 1; C2-C7 are B3-B8. The short attract adds x KB of blocks
to stage 1's set: 0 < x <= 174 (the full attract adds 444 - 270 = 174).

- C1 raw: 205 + 305 (stage 1) + 300 (its sound; $17 serves the demo) + 84 ($14, EST.: 110 KB
  x 0.76) + 1.13 x = 894 + 1.13 x: over by 14 + 1.13 x.
- C1 with stage 1's graphics packed (207-259 KB; EST. 17 s of unpacking at each new game):
  796-848 + 1.13 x, which fits for x up to 28-74 KB; with $14 dropped, for x up to 102-148.
- Total 5,617-5,669 + 1.13 x of 6,160 KB; the rest as B.
- **C+R:** C with the resident sets read from C1 at each game start: C2-C7 shed ~167 KB each
  (EST.) and hold the 2P sets at +22 % (table B's last column).

**D. Fewer disks, one drive (1P sets only, +R; d6v).** 7 disks is the minimum for zero in-stage
swaps with any 2P margin (a search over the 19 areas' cut points). With 1P sets: D6 = C1 |
stages 2 + 3 (862 KB) | 4 | 5 | 6 | 7 + ending; D7 = boot, full attract, residents (864) | 1 + 2
(843) | 3 | 4 | 5 | 6 | 7 + ending. Both overflow at +15 % (951, 920). Per-area loading saves no
disk (a stage's disk still holds its set), nor does one swap inside a stage at 300 KB of sound.

**E. Two drives (EST., d6v).** Disk 1 stays in DF0: boot and all sound, packed (0.4-0.6 MB);
graphics-only disks go into DF1 in play order: 4 disks with 1P sets, 5 at +15 %, 6 at +22 %.
Costs a second set and ~17 s of sound unpacking per stage start.

**Swaps** (first figures: to reach stage k + at the game over + for the new game):

| scenario | A, 1 drive | A, 2 drives | B, 1 drive | B, 2 drives | C, 1 drive | C, 2 drives | D6, 1 drive | D7, 1 drive | E, 2 drives |
|---|---|---|---|---|---|---|---|---|---|
| (a) boot to the ending | 1 + 1 = 2 | 1 | 1 + 6 = 7 | 6 | 6 | 5 | 5 | 1 + 5 = 6 | 2 / 3 / 4 |
| (b) game over, k = 2 | 1 + 0 + 0 = 1 | 0 | 2 + 1 + 1 = 4 | 1 + 0 + 1 = 2 | 1 + 1 + 0 = 2 | 0 | 1 + 1 + 0 = 2 | 1 + 1 + 1 = 3 | 0 |
| (b) game over, k = 4 | 2 + 0 + 0 = 2 | 1 | 4 + 1 + 1 = 6 | 3 + 0 + 1 = 4 | 3 + 1 + 0 = 4 | 2 | 2 + 1 + 0 = 3 | 3 + 1 + 1 = 5 | 1 + 1 + 0 = 2 |
| (b) game over, k = 6 | 2 + 0 + 0 = 2 | 1 | 6 + 1 + 1 = 8 | 5 + 0 + 1 = 6 | 5 + 1 + 0 = 6 | 4 | 4 + 1 + 0 = 5 | 5 + 1 + 1 = 7 | 2 + 1 + 0 = 3 |
| (c) attract left running | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| (d) 2-player game | 2 | 1 | 7 | 6 | 6 | 5 | - (1P sets) | - (1P sets) | 3 / 4 |

- A: A2 at the game start, A3 before stage 4; later games 0. Reading A2 and A3 at boot instead:
  2 swaps (one drive) or 1 (two), then none.
- B: B2 at the game start, B3-B8 at stages 2-7; a game over asks for B1, then B2. C: C2-C7 at
  stages 2-7; a game over asks for C1, which holds stage 1 too.
- Two drives: disk 1 pinned in DF0, the second disk in DF1 from boot; later DF1 swaps wait at the
  route map (B2's during the attract does not). In C the next game needs C2 back (+1 if k >= 3).
  Alternating the drives: no waits, but disk 1 is out after stage 2 (+1 per game over).
- With fast RAM (whole game cached, >= 2 MB EST.) B-E swap only on the first visit to each disk.
  After the ending: +1 in B and C (disk 1), 0 in A. (d) assumes the 2P sets, with +R in B and C.
  E: 1P / +15 % / +22 % sets; its (b) is EST. for 1P sets grouped attract + 1 + 2 | 3 + 4 | 5-7 +
  ending. On one drive the swaps to the ending are the disks - 1 for any play-order layout.

### 1.5 Recommendation and the author's decisions

Superseded by 1.7 (the author, 2026-12-07): the 6-8-disk recommendation and decisions 1, 2,
5 and 6 give way to the <= 4-disk table and its open questions.

**Recommended: C+R** (C with the resident sets), with B+R as the fallback if C1 does not fit
once x and stage 1's sound are measured (open facts 5, 8); the fast build caches every disk it
reads, from the same set (with >= 2 MB fast RAM, EST., each disk is read once per session).
- The bank forces self-contained stage disks (1.3 item 1) filling 69-98 % of a disk (B2-B8): 7
  disks is the minimum for zero in-stage swaps on one drive with any 2P margin; 6 (D6) or 7 with
  the full attract (D7) only with 1P sets and +R. +R frees ~167 KB per stage disk (EST.) at ~0
  bank cost: the 2P sets fit even at +22 % (largest C5, 807 KB).
- With 2P sets on one drive C swaps least: 0 to start a game, 1 per game over, 6 to the ending
  (B: 1, 2 and 7); the attract left running and continues never swap. Two drives: a game over in
  stages 1-2 costs nothing in C; E needs 2-4 swaps to the ending. A (2 swaps per session) is
  better for fast RAM only, at the price of a second set.

Decisions for the author:
1. The stock floppy release: 7 disks (C+R), 8 (B), or 6 with 1P sets (D6); or >= 2 MB fast RAM
   required (EST.; 4 MB safe), with A alone: STATUS.md's 3-disk M6 line holds only then.
2. The attract on floppy: short (C: no demos of stages 2-7; $14 kept or dropped), or full on its
   own disk (B, D7: +1 swap per game start and +1 per game over).
3. After a game over: the attract (arcade), or the start screen while a credit is left.
4. 2P sets on every disk with a margin (+15 %, or 1.3 item 6's +22 %: with +R, else lower sound
   rates on stages 3, 5, 6 and 7), or 1P sets plus a measured margin.
5. Fast RAM: cache the stock set (6 swaps on the first pass), or also ship A (2 swaps); with 1 MB,
   stock swaps or a partial cache (open fact 11).
   The chip build is not an 060 option (deferred.md 131): a 68040 / 68060 with fast RAM boots the fast build.
6. Two drives: disk 1 pinned in DF0, alternating drives (no waits; +1 at a game over), or also
   ship E (4-6 disks, 2-4 swaps to the ending; ~17 s of sound unpacking per stage start).
7. Disk 1: stage 1's graphics Shrinkler-packed to fit C1 (EST. 17 s at each new game), or not.
8. A hard-disk install in M6, or later.
9. M5's sound per stage disk: up to 300 KB (187-277 KB in stages 3-7 while a whole area is in
   the bank), at which rates (OKI 8.5 or 7 kHz; instruments 11 or 8.4).
10. Disk prompts (1.3 item 11): text on the resident font or a picture; the two-drive scan order.
11. Saving (1.3 item 12): the settings and key sets (and the ranking?) on disk 1 write-enabled,
    on a save disk, or not at all.

### 1.6 To measure before M6 decides

**Open fact 1 (the 2P sets) CLOSED in session 23 (2026-12-11): MEASURED from duo1, see 1.10.**

| # | open fact (facts.md f5) | how | cost (EST.) | decides |
|---|---|---|---|---|
| 1 | 2P sets: stages 3-7 never measured with 2 players (the recording exists: duo1, 1.9 decision 45) | a 2P recording, or bot2p runs of stages 3-7 (MAME) | MAME hours, one agent session | the margin (+15 or +22 %); (d); D6, D7 |
| 2 | static level maps missing from the tilemap sets | stores.content() per area with static_l1 | offline, minutes | every disk's figure |
| 3 | 2,888 sprite + 1,051 BG tiles never displayed | attribute them to ranges, player frames first | offline, one agent session | the margin; resident player ranges |
| 4 | no category split (players, enemies, items, bosses) | log the owning object per sprite entry in gfx_usage.lua, or use the ROM's frame tables | a MAME rerun of full2 (55 min of play) | resident recurring sets |
| 5 | per-stage sound with shared voices | (patch, octave) sets per song from build/sound/patchrender + events | offline script, minutes | 300 KB per disk; C1; +R's ~112 KB |
| 6 | one 1P run per stage (Phase 0: +3 % to +82 % between runs) | more runs per stage (MAME) | MAME hours | the margin |
| 7 | read speed on the real drive and during play; route map and title card durations | an hwtest disk on the A1200; a MAME timer | one floppy and the author's time; minutes | stage-start loads (~24-28 s EST.), waits |
| 8 | attract sets per demo cycle | label the gfx_usage windows by cycle (A5+$1B0) | a MAME run of 36,000 frames + offline | x in C1; the short attract |
| 9 | (new) packed sizes and unpack speeds per disk | Shrinkler and bulk ZX0 over each disk's data; a timing on the emulated A1200 | offline, minutes; one emulator run | packing on C1; A's totals; E's DF0 disk |
| 10 | (new) the bank after M2's levers: 7 areas above 290 KB | bank sizes per area with the levers of m2-design.md:1393-1395 | offline, one agent session | sound per stage disk (1.3 item 1) |
| 11 | (new) 1 MB of fast RAM: a partial cache | a design pass; a run on the emulated A1200 | one agent session | decision 5 |
| 12 | (new) where the start, options, redefine and how-to screens' assets live (image, resident or a disk; in B the start screen with a credit left is on disk 1: a swap unless replicated) | the content sets per screen | offline, minutes | B's swaps; C1 |

Answered on 2026-12-07 (notes in build/perf/m5b/):
- 2: settled. The static maps add < 1 KB per stage set (area 41 +5.8 KB) under a "> 50 % of the
  map's tiles" rule; the store's "shown" rule would add other stages' maps (m6f1_note.md 2).
- 3: partly. 2,888 + 1,051 tiles, 184 KB ZX0; 294 are player frames already resident; the rest
  placed by their neighbours' stages; the largest run ($25B5-$293E, 50 KB) not identified
  (m6f3_note.md 3).
- 5: measured. Sound per stage + bonus: FAST 126-259 K bytes, STOCK-fx 43-128 K; FAST items
  508 K in all, 253 K of them used by >= 2 groups (b8s1_note.md 3-4).
- 9: measured. Shrinkler = 0.63-0.66 of the stored bytes, bulk ZX0 0.77-0.82; Shrinkler unpacks
  12.4 KB/s of packed input on the stock A1200 (1.9x its read time); everything once 2.3 MB
  (m6f2_note.md 1-3).
- 10: with M5's real stock sets every area fits the 590-KB bank except 3b (stage 3): 3.6 KB
  short with its directory; lever L1 (16-tile blocks) alone gives it 85 KB spare (m6f3_note.md 10).
- 12: the start screen needs 7.6 KB beyond the stage sets (all in the attract's set); menus,
  options and redefine are HAL code + pages 0-3. Proposal: the start set on every disk; title
  and how-to on the attract's disk (m6f1_note.md 12).

### 1.7 The author's directions of 2026-12-07 and the <= 4-disk table

**The directions** (build/perf/m5b/m6m7_options.md, last section). They replace 1.4-1.5's
6-8-disk layouts and STATUS's "interrupt-driven loading during play".
- One release, adaptive, for AGA. No separate stock and fast-RAM products.
- At most 4 disks; ideally 2 or 3.
- Multi-load is fine: for the attract, each level, each bonus stage, and even after a level's
  intro animation has run.
- No loading inside a level on AGA. Interrupt-driven loading in play is A500 matter.
- Fast RAM: no "common size" argument. Document what the game NEEDS and what more it can USE,
  per size (0 / 1 / 2 / 4 MB): what runs, what each size adds.
- CPUs above the 020 (030 / 040 / 060): the same, per CPU. A 060 is overkill; a gain on a 040
  means the optimisation falls short. Today's 060 figures (21-28 r/s in games, 43 in the demo,
  hardware 2026-12-06a) point at unoptimised CPU work or a chip-bus limit: M7's profile tells.

**The table** (EST. from MEASURED sizes; build/perf/m5b/m6d1/disks.py, m6d1_note.md 1). Units in
play order: A (attract + title), S1-S7 (stage + its bonus), E (ending). Each disk holds a
contiguous run of units; each tile and sound item is stored once per disk (the union of its
units). Graphics: per-tile ZX0 bytes (MEASURED) x the units' MEASURED Shrinkler ratio (0.63-0.66).
Sound: b8s1's items x the s1 sets' Shrinkler ratio. Disk 1 adds the image and HAL region (222 KB);
the other disks the start screen's set (5 KB). Room 879 KB (disk 1) / 876 KB. "both" = the FAST
and STOCK-fx sound sets shipped; "fast" = FAST only, the stock set derived at load (proposal).
Fill per disk:

| packer | sound | 2 disks | 3 disks | 4 disks |
|---|---|---|---|---|
| Shrinkler | both | no (123 / 123 %) | no: A+S1 102 %, S2-4 93, S5-E 98 | yes: A 69, S1-3 96, S4-5 80, S6-E 82 |
| Shrinkler | fast | no (112 / 111 %) | **yes: A+S1 94, S2-4 82, S5-E 92** | yes: A+S1 94, S2 50, S3-4 70, S5-E 92 |
| bulk ZX0 8K | both | no | no | no (S1-3 111 %) |
| bulk ZX0 8K | fast | no | no (104 / 96 / 110 %) | yes: A 73, S1-3 95, S4-5 85, S6-E 91 |

Not in these figures: the 2P margin (+15-22 % on graphics, open fact 1; MEASURED in session 23: +6-12 % a disk, 1.10), the sound tables
(~0.5-4 KB a set), Shrinkler's higher levels (the product's -9: about -4 %).

Swaps, one drive (the 3-disk "fast" layout; 4 disks in brackets): (a) boot to stage 1: 0;
(b) a 1P game to the ending: 2 (3), +1 back to the attract; (c) a game over in stage N, then
a new game: 0 in stage 1, else 1; a continue: 0 (the start screen's set is on every disk).
Two drives, disk 1 pinned in DF0: (a) 0, (b) 1 (2), (c) 0.
Fast RAM, caching the packed data it read (budget = size less the game's ~168 KB, 1.2):
| fast RAM | 0 | 1 MB | 2 MB | 4 MB |
|---|---|---|---|---|
| cached (3 disks / 4 disks) | none | disk 1 / disk 1 | 2 of 3 / 3 of 4 | all (2.1 MB / 2.4 MB) |
| a second game's swaps | as stock | 2 / 3 | 1 / 1 | 0 |

Stage start, read + unpack, seconds (EST.: read 23 KB/s and Shrinkler 12 KB/s packed MEASURED
emulated on the stock A1200; "fast" = the emulated 030's x1.58; ZX0 unpack EST.):
| packer | stock | fast RAM | fast RAM, cached |
|---|---|---|---|
| Shrinkler | 31-48 (stage 7 - stage 3) | 30-47 | 16-26 (the unpack stays) |
| bulk ZX0 8K | 17-27 | 19-30 | 3-5 |
Shrinkler buys the 4th disk away at about +15-20 s per stage start. The stock bank (open fact
10) does not depend on the layout: stage 3 (3b) is 3.6 KB short unless M2's lever L1 is built.

**What each disk count needs.**
- 4 disks: fits today with Shrinkler and both sound sets, or with bulk ZX0 and one sound set
  (fills up to 96 %: the 2P margin does not fit in S1-3; a 4-way split other than contiguous
  runs is not tried).
- 3 disks: Shrinkler on everything, and one sound set (the stock set made from the FAST set at
  load, or the FAST set's rates cut). Fills 82-94 %. A +15 % 2P margin on graphics (45 / 72 /
  89 KB) overflows disk 3 by ~20 KB (102 %); +22 % overflows disks 1 and 3 (EST.). So 3 disks
  with 2P sets needs a little less sound or Shrinkler -9. Stage starts of 30-48 s.
- 2 disks: 11-23 % over (about 100-200 KB per disk). It needs cuts on top of the 3-disk case:
  less sound (lower rates, fewer attract songs), a shorter attract, or Shrinkler -9 (-4 %).

**Decided (the author, 2026-12-07):** the stock ceiling study (m7-ceiling.md) comes before M6; its oracles and
its measuring disk are built first. The questions below stay open.

**Open questions for the author.**
1. 3 disks with long stage starts (Shrinkler, 30-48 s) or 4 disks with short ones (ZX0, 17-27 s)?
2. The stock sound set derived from the FAST set at load (one set on disk), or both sets shipped?
3. The 2P margin: measure the 2P sets first (open fact 1), or plan for +15 %?
4. Two drives: pin disk 1 in DF0 (as above)?
5. Fast RAM: is a second game's swap count (table above) enough of a gain to document, or
   should 1-2 MB also keep the unpacked stage set (no unpack on a revisit)?

### 1.8 M6's plan for the minimum machine (session 22, 2026-12-11; EST. unless MEASURED)

Basis: decisions 33-36 (the minimum is an A1200 + 1 MB of fast RAM, a graceful stop without it, no 64-colour mode, the
full audio set only), 40 (M6 may use all the chip RAM), 41 (no CPU object draw path, no RAM held), 42 (the front end's
CPU-only data into fast RAM inside M6, an oracle first), 43 (no cap). MEASURED = PUAE in session 22 or earlier; the rest EST.

#### 1. What the decisions change in 1.1-1.7
- Out of M6: the chip-only (stock) build and its cache sizes (B'), per-level cache sizes for stock, section loads for
  chip RAM, the attract reloaded on stock, the stock sound set. 1.5's decisions 1 and 5 are void; 1.7's open question 2
  is settled by decision 36 (the FAST set only: the "Shrinkler / fast" and "bulk ZX0 / fast" rows of 1.7's table).
- Still open (1.7): 3 disks with long stage starts (Shrinkler: A+S1 94 %, S2-4 82 %, S5-E 92 %) or 4 with short ones
  (bulk ZX0: A 73, S1-3 95, S4-5 85, S6-E 91 %); the 2P margin (+15 % overflows disk 3 of the 3-disk set by ~20 KB);
  two drives. MY RECOMMENDATION: 3 disks (Shrinkler), the 2P sets measured before the disk builder (open fact 1). Open fact 1
  CLOSED in session 23 (1.10): the three disks hold the 2P sets.
- The 1 MB "disk 1 cached" line of 1.7's fast-RAM table assumed 168 KB for the game: void (see 2).

#### 2. The minimum's memory (A1200: 2 MB chip, 1 MB fast)
- Fast RAM, 1 MB (PUAE a1200f1: 968.8 KB free to the bootblock, MEASURED session 21): today's allocation 700 KB =
  the fast block 168 KB (HAL code and data, PFDATA, R_VARS, TINDEX, the game's work RAM and stack, the sprite buffer)
  + 532 KB (the MMU tables and the 512 KB image copy, m2.py FAST_ALLOC_MMU); M6's first speed step adds the front
  end's CPU-only data, 124 KB of block (SPR_DATA's tables 71.2 KB used, the VRAM shadows 24 KB, the piece lists
  24 KB; MEASURED in the oracle's build): 824 KB, 144.8 KB left. That rest holds the loader's CPU-side buffers; no
  packed disk is cached on 1 MB. 2 MB of fast RAM: about 1.17 MB free, one disk cached; 4 MB: all three (2.1 MB).
- No fast RAM is held for the CPU object draw path (41): its 200 KB block would not fit beside 824 KB in 1 MB; it
  would need 2 MB (state it in the docs' "what each size adds").
- ANSWERED in M6-1 (session 23, from the code; 1.10): the 68EC020 and the 68030 never use the 512 KB image copy
  (hal.s fast_mmu returns at once below a 68040), but the bootblock asks for FAST_ALLOC_MMU first on every CPU, so the
  minimum holds 824 KB of which 532 KB unused. A CPU test before that AllocMem (AttnFlags bit 3; M6-2, EST. about
  10 bytes) leaves the block alone there: FAST_ALLOC $4A000 (296 KB), about 673 KB free on the minimum (EST. from
  968.8 KB MEASURED free; a cache of disk 1's attract and stage 1 then becomes possible: EST.).
- Chip RAM (2 MB): the game's image and pages at their fixed addresses, the renderer's 728 KB (m2map.json), the stores
  S1-S3 (the bank, 590 KB) loaded per level, M5's sound, the MFM track buffer (12.7 KB, disk DMA). Decision 40: no
  third buffer held; the chip the fast build vacates (PFDATA, WRAM, SPRBUF, the HAL region) is M6's to use.

#### 3. The graceful stop
- Where: the bootblock (src/boot/boot.s), before the payload's read, with the OS still up: 68020 or better
  (AttnFlags), AGA (GfxBase ChipRevBits0 / the Lisa id at $DFF07C), the fast allocation (AvailMem(MEMF_FAST |
  MEMF_LARGEST) >= FAST_ALLOC, the largest block, as boot.s asks for it today).
- What it shows: one recoverable alert (intuition DisplayAlert, every Kickstart from 1.2 on, OCS included): "Mug
  Smashers needs an A1200 (AGA) with 1 MB of fast RAM"; a click returns to the boot (the user can boot another disk).
  No chip-only path is loaded, so an A500 reads 1 KB, not the payload. EST. under 200 bytes of the bootblock.

#### 4. The trackloader and the loading
- A hardware trackloader in the HAL (the OS is gone after the boot): disk DMA into the chip track buffer, MFM decode by
  the CPU (src/bench/mfm.s holds the coder used by the bench's result writer), sector checksums and retries, motor,
  step and side, DF0-DF3, a disk id per disk (a signature in its directory); the data unpacked (Shrinkler) into the bank.
- Loading points: boot -> attract and title (disk 1); a game start -> stage 1 (disk 1, no swap); after a stage's bonus
  -> the next stage's set into the bank (read + unpack 30-48 s EST., Shrinkler, during the route map and title card);
  a game over -> the attract (a swap back to disk 1) or a continue (the start screen's set on every disk). No loading
  inside a level: each stage's area set fits the chip bank (3b with lever L1, 1.6 item 10); 1 MB needs none in play.
- Disk prompts on the resident font; two drives: disk 1 pinned in DF0 (1.7's swap counts) if the author agrees.

#### 5. Build sessions in order
EST. tokens from measured costs: a lead-alone session 3.8-4.9M (sessions 15-20); an implementing step about 6M; the
long check 40 min, no tokens; a hardware read 0.6-1.2M.
| # | session | gate | EST. |
|---|---|---|---|
| M6-1 | DONE in session 23 (1.10): the front end's move built (M6's first speed step): SPRD as a map region of its own, VSHADOW and PIECES as fast classes in m2.py's product rows, FAST_BLOCK $49000, the relocation room; the 68EC020 image-copy check | builds without the fast profile byte-equal; the exact job on the fast profile; the long check; the fast bench on 3 models within 1 % of the oracle (2P +9 / +10 / +13 %) | 3-5M |
| M6-2 | DONE in session 24 (1.11): the boot gate (graceful stop) | PUAE: A500, A1200 without fast RAM, 68000 + fast: the alert; a1200f1 boots; the stock A1200 (board OUT, as today) shows the alert on a test floppy | 2-3M |
| M6-3 | DONE in session 25 (1.12): the trackloader (src/hal/tl.s) + the loader test disks (tools/amiga/tltest.py) | every sector of 3 test ADFs byte-exact in PUAE (DF0, DF1), a damaged sector retried, read speed near the drive's (23 KB/s emulated, MEASURED 1.7) | 6-9M |
| M6-4 | the disk set builder (units, per-disk directories, Shrinkler, disk ids, the start set per disk) after the 2P sets are measured (open fact 1) | 3 ADFs; fills within 1.7's EST. + the margin; every unit unpacks byte-equal to the store's input | 5-8M |
| M6-4w | DONE in session 25 (1.13; the memory question open: question 1): the WHDLoad reading session (decision 51; added by the author, 2026-12-11): tools/src-ext/whdload/ (developer and user packages, five installers with their slaves, four installs; untracked, nothing copied into tracked files). Can WHDLoad switch back to the OS for loading when the game holds all 2 MB of chip RAM and most of 1 MB of fast RAM (824 KB after M6-1; about 296 KB once the bootblock stops asking 020 / 030 machines for the image copy, 1.10)? Preload's behaviour; what the slave must provide (our MMU path is out under WHDLoad); what it changes in the memory plan and the file layout (L4) | before M6-5 (M6-5 fixes the load points and the memory layout; the answer may change them) | 1-2M, the lead alone, no emulators |
| M6-5 | load points, swaps, prompts, two drives (two sessions) | a scripted 1P game boot -> ending across the 3 disks in PUAE with swaps; the MAME exactness proofs per stage | 8-12M |
| M6-6 | the real machine: the TF1260 IN (one swap) | the floppy set and a run sheet: boot, a game across the disks, stage-start times | 1-2M |
M6 in all: 25-39M (EST.). The board stays OUT until M6-6; M6-2's alert is tried on the stock A1200 first (no swap).
A real 68EC020 with fast RAM cannot be tested (no RAM-only card): PUAE's a1200f1 stands in; the TF1260 run checks the
loader and the swaps on the real drive.

#### 6. M6's first speed step: the front end's move (decision 42), MEASURED by the oracle (step 1)
See m7-ceiling.md 9.37 and build/m7/opt/m22/o/result.txt: two players +9.2 % (68EC020 + 1 MB), +10.4 % (68030),
+13.2 % (68060); one player +7.0 / +7.1 / +8.4 %. It goes into M6-1.

### 1.9 The author's answers and loading principles (2026-12-11, after session 22; EST. unless MEASURED)

Decisions (numbered after 43):
- 44: **3 disks, Shrinkler** (1.7's "Shrinkler / fast" row), under the loading principles L1-L6 below.
- 45: **the 2P margin measured first**, before the disk set builder (M6-4): open fact 1. Correction (2026-12-11):
  the 2P recording exists: rec/inp/duo1.inp, the author's whole game to the ending with the P2 helper (both players
  in 99.5 % of the play; docs/analysis/duo1-coverage.md). Only the tile sets were never measured from it: replays of
  duo1 with gfx_usage.lua (tools/mame/gfx_runs.sh's method for full1 / full2), no new recording.
- 46: **two drives supported**, disk 1 pinned in DF0.
- 47: **the graceful stop alerts the user whichever way the game starts**: in the bootblock (a floppy boot) and in the
  program's own start code (a start from a hard drive or from Workbench, where the bootblock does not run).
- 48: M6-2's alert test disk runs on the stock A1200 (the board OUT) before M6-6's single board swap.
- 49: **an oracle for the arcade VRAM and palette pages in fast RAM** (session 22: EST. ~3k CCK a render; the game's
  code writes them at fixed addresses, so the oracle needs a table of the image's address fields, generated at
  build time from the ROM and never tracked). Oracle, as this project uses the word: a measuring-only build in a
  scratch copy, made the quickest way that still runs the bench correctly; not proved, not kept; it measures what a
  change would gain before the product build is paid for (session 22's front-end oracle is one).
- 50: **the transitions are active work** (deferred 124, 128): the author finds them wrong on every configuration
  seen so far: the Mug Smashers logo coming onto the wall (two halves meeting in MAME), the attract's character
  sheets rolling in and out, the diamond wipe.
- 51: **the hard-drive install is WHDLoad's** (the author, 2026-12-11): it must work on the minimum, and WHDLoad
  provides both the preload (all files read at the start where the memory allows) and the switch back to the OS
  for loading where it does not. No hard-drive start of our own; the Installer script installs the WHDLoad version.

Loading principles (the author's a-f):
- L1 Unpacking spread over the units loaded in turn: the program; the attract (the player sprites, which then stay
  cached, and some tiles); level 1; each later level.
- L2 At most one disk swap per level progression or per return to the attract.
- L3 No waiting on a black screen: at least a well-drawn "loading, please wait" with a message while unpacking;
  better over a game screen (the route map, a frozen game screen) or a custom loading screen made with the author;
  best with a progress indicator. On a hard drive too (the unpacking time holds there).
- L4 AmigaDOS-compatible disks with files: a data item repeated on several disks has the same file name and content
  on each, so a copy of every disk into one hard-drive directory holds one set; with no repeats, larger files. A
  hard-drive install by an AmigaOS Installer script, later a WHDLoad install.
- L5 The transitions (decision 50).
- L6 Test disk sets for FS-UAE as well as for the A1200 with the board in. The FS-UAE Launcher caches floppy
  images: every ADF given to the author gets a new file name.

What L1-L4 change in 1.8 (EST.):
- **Disk format**: Fast File System (DOS\1) disks with files and our own bootblock, as the bench disk is today
  (boot.s SPLIT_READ). The builder lays each file's blocks out in order so the HAL's trackloader reads them without
  the OS (a file table written by the builder). Cost: the file system's own blocks, about 15 KB a disk, on top of
  1.7's fills (disk 3 is already tight with a 2P margin).
- **The hard-drive start**: the bootblock does not run; the program's start code makes the checks (47). Loading
  between levels needs the OS, but the game takes the machine over and fills the chip RAM at the arcade's fixed
  addresses, so "copy and launch" does not work by itself. Decision 51: WHDLoad (a slave; its preload where the
  memory allows, its OS switch on the minimum). To learn from its developer package: whether its OS switch works when
  the game holds all the chip RAM and most of 1 MB of fast RAM; the slave cannot use our MMU path (WHDLoad's).
- **Unpacking during the read** (L1, L3): Shrinkler reads its input in order, so the unpacker can follow the
  trackloader and wait when it reaches the last track read: a stage start then costs about the longer of the read
  and the unpack, not their sum (1.8's 30-48 s are the sum).
- **The loading display** (L3): the last screen stays displayed (the route map, the title card, the bonus end) with
  a message on the resident font and a progress bar in hardware sprites (bytes unpacked / the unit's size). The
  first load (the program and the attract) shows the custom loading screen, stored so that it shows first.
- **Swaps** (L2): disk 1 (the attract, stage 1), disk 2 (stages 2-4), disk 3 (stage 5 to the ending): one swap
  after stage 1, one after stage 4, one back to disk 1 at a game over or the ending; a continue needs none (the start
  screen's set on every disk, under one file name). Two drives: disk 1 stays in DF0, no swap back.
- **Order**: session 23 = M6-1 + the VRAM / palette oracle + the transitions measured again with F1's oracle
  (deferred 124 / 128); then M6-2 (the boot gate); the author's 2P recording before M6-4; M6-3 reads file-laid
  disks; M6-4 builds the units (L1) as files (L4); the WHDLoad reading
  session (M6-4w, decision 51) before M6-5; M6-5 the loading display (L3) and the swaps (L2); M6-6 the real
  machine; M6-7 the WHDLoad slave and an Installer script (decision 51). The 2P sets (45) are measured from duo1. Session 23 (1.10):
  M6-1 built and the 2P sets measured; the VRAM / palette oracle and the transitions not run (cost), carried to
  session 24's prompt.

### 1.10 Session 23 (2026-12-11): M6-1 built; open fact 1 measured; the WHDLoad reading session (EST. unless MEASURED)

**M6-1, the front end's CPU-only data into fast RAM: BUILT** (src/hal/spr.s, src/hal/hal.s, tools/build/m2map.py,
m2.py, bench.py, tools/amiga/m2check.py; facts build/m7/opt/m23/facts.md):
- Map region SPRD (m2map.py: OCACHE's tail $0EC160-$0FDF00, P["SPR_DATA_AT"]): spr.s's SPR_DATA in its default layout.
  spr.s takes SPR_DATA = MAP_SPRD when the composed ring ends there (checked against FASTC_SPRD in the fast
  assemblies); with SPR_TC_N / SPR_OC_CAP measuring sizes it stays where the ring ends, in chip RAM, as before.
- m2.py: fast classes VSHADOW (block offset $2A000), PIECES ($30000), SPRD ($37160) in FAST_DEFAULT; FAST_BITS 128 /
  256 / 512; FAST_BLOCK $49000 (FAST_ALLOC $4A000, FAST_ALLOC_MMU $CE000 = 824 KB). The relocation room MEASURED
  (tables: playable 642 B, bench 1,096 B, exact-job build 586 B): FAST_RELOC_WORDS 320 -> 352, bench.py
  BENCH_RELOC_WORDS 576 -> 608.
- The harness: hal.s fast_mirror copies the three classes to their chip addresses at the harness halt (debug-halt
  builds also scan them for missed-pointer writes; fast_mpoison poisons them, as for WRAM / SPRBUF); m2check's
  read_slot maps a slot's shadow and piece-list pointers from the fast block to that copy. Without both, the pen
  check found "no-shadow" on every frame (the first long check m23c1: accept fast "checked 0", exact jobs rc 1).
- Proofs: (a) 6 of 6 builds without the fast profile byte-equal at --build-id 23023 (playable chip default /
  M7O_OFF=1 / PF_SHADOW=1; chip bench M7OPT / off / PF_SHADOW=1), after each tree edit; m2map.i gains only SPRD's
  lines. (b) the exact job duo1_stage1 on the fast profile (model a1200f): pen 20 of 20 renderer-exact and
  MAME-exact, 20 piece lists compared; game colours (rgb) 20 of 20, 0 error pixels; the fast playable's attract
  12,000 frames ran. (c) the long check m23c2: NOT CLEAN: accept fast 205 of 205 dumps equal and 165 of 165 renderer-exact and MAME-exact, but 4 jobs FAIL (play_new, play_long, scan_new, probe_new: the live playable's scan reads tiles 0 / 32767 in every frame, its probe 0 of 581 frames exact; my reading, NOT proved: these readers take the piece lists and VRAM shadows at their chip addresses in a running game, as inmap.py had to learn for GAME_WRAM, so they must read the fast block; a render fault is not ruled out until they do); accept chip as session 22 (build_play rc 1, deferred 189); s11 proofs ok; working tree unchanged; scen_sha: the fast ADFs' SHA-1s differ by design. (d) PUAE, m20's hooks, the oracle's flags: 68EC020 + 1 MB 22.81 / 23.31 / 13.75 / 13.96 r/s (1P seq / ovl, 2P seq / ovl), 0.99 % at most from the oracle's ALL; against session 22's base +6.9 % 1P, +8.7 % 2P; 68030 26.80 / 27.09 / 18.10 / 18.21 r/s (1P seq / ovl, 2P seq / ovl), 0.26 % at most from the oracle's ALL; against session 22's base +7.1 % 1P, +10.2 % 2P; 68060 28.39 / 28.38 / 19.26 / 19.24 r/s (1P seq / ovl, 2P seq / ovl), 0.03 % at most from the oracle's ALL; against session 22's base +8.4 % 1P, +13.2 % 2P.
- **The 68EC020 and the image copy** (from the code): hal.s fast_mmu returns at once below a 68040, so the 020 and the
  030 never use the 512 KB copy; the bootblock still asks for FAST_ALLOC_MMU first on every CPU (824 KB held on the
  minimum, 532 KB unused). A CPU test before that AllocMem (AttnFlags bit 3) belongs in M6-2 (the bootblock): the
  minimum then holds 296 KB and keeps about 673 KB free (EST. from 968.8 KB MEASURED free).

**Open fact 1, the 2P sets (decision 45): MEASURED.** rec/inp/duo1.inp replayed in MAME with its helper (run.py --p2:
the P2 log matches, 149,002 of 149,002 vbls, 249 RAM checkpoints) and gfx_usage.lua; full2_gfx.py's method on duo1's
segments; m6d1's disks.py (Shrinkler, FAST sound) with each stage's and area's set = full2's UNION duo1's (a control
copy reproduces m6d1's tables byte-equal). Unique sprite tiles per stage, 1P (full2) -> 2P (duo1): 4,115 -> 5,335
(+29.6 %), 6,831 -> 7,675 (+12.4 %), 7,383 -> 8,091 (+9.6 %), 6,155 -> 7,173 (+16.5 %), 8,248 -> 9,209 (+11.7 %),
7,019 -> 8,795 (+25.3 %), 5,836 -> 6,283 (+7.7 %), ending 453 -> 506; background tiles change little (either way: a
2P game misses some 1P tiles; the union is what ships).

| disk (3, Shrinkler, FAST sound) | graphics 1P B | 1P + 2P B | margin | total B | room B | fill | free B | with the FS blocks (EST. 15 KB) |
|---|---|---|---|---|---|---|---|---|
| 1: A+S1 | 299,502 | 317,911 | +6.1 % | 860,840 | 900,096 | 95.6 % | 39,256 | 97.3 % (about 23.9 KB free) |
| 2: S2-4 | 481,997 | 540,470 | +12.1 % | 795,327 | 897,024 | 88.7 % | 101,697 | 90.4 % (about 86.3 KB free) |
| 3: S5-E | 596,483 | 636,509 | +6.7 % | 867,503 | 897,024 | 96.7 % | 29,521 | 98.4 % (about 14.2 KB free) |

The three disks hold the 2P sets (1.7 planned +15 %, which overflowed disk 3). Two recordings are a sample, not every
play (EST.): M6-4 should build from the union of every recording and bot run, with Shrinkler -9 (about -4 %, 1.7)
or a sound trim as disk 3's reserve.

**The WHDLoad reading session** (the author, 2026-12-11, through session 22's conversation): M6-4w in 1.8's table,
before M6-5; its material is in tools/src-ext/whdload/ (untracked).

**Not run in session 23** (the cost: 9.5M by the end of step 1's proofs): the VRAM / palette oracle (decision 49) and
the transitions measured again with F1's oracle (decision 50; deferred 124 / 128). Both are carried to session 24's prompt.

**The author's answers to session 23's questions (2026-12-11):** 52: session 24 runs session 23's steps 3-4 as well (the VRAM / palette oracle, decision 49; the transitions with F1's oracle, decision 50), after step 0 and M6-2. 53: M6-2's bootblock takes the CPU test: 68020 / 68030 machines ask for the fast block alone, not the 512 KB image copy (about 673 KB free on the minimum, EST.). 54: disk 3's reserve (about 14 KB free with the 2P sets and the file system's blocks, EST.) waits for M6-4's measured sizes. 55: the long check's recorded SHA-1s of the fast ADFs are refreshed in session 24, after step 0 has cleared the four fast play jobs. The author holds session 23's commit until step 0 has cleared them.

### 1.11 Session 24 (2026-12-11): step 0 cleared; M6-2 built, the boot gate (EST. unless MEASURED)

**Step 0.** Step 0 (session 23's NOT CLEAN long check): the cause was the readers, not the render. In a running game hal.s fast_mirror never runs (it runs at the harness halt only), so m2check.fast_chip sent the live play checks to stale chip copies of the piece lists and VRAM shadows. Fix: m2check.live_ram(e) copies the fast classes the export's slots point into from fast RAM (PUAE memory_get_real_address) to their chip addresses; m2play.py and m2playx.py read through it. MEASURED on m23c2's own ADF: play_new PASS (0 missing tiles), play_long PASS (28,204 frames scanned, 0 missing, game over 23,625 as before), scan_new 0 of 2,044 frames with missing tiles (was 2,044), probe_new 581 of 581 exact. Decision 55's refresh: exactly the 13 fast ADFs differed; baseline_sha1.txt now holds today's 26 (backup baseline_sha1_pre_s24.txt). Long check m24c1: accept fast PASS (86 jobs, 328 conditions, no unexpected exit code), 205 of 205 dumps equal, 165 of 165 renderer-exact and MAME-exact; accept chip only build_play rc 1 (deferred 189); SHA-1s ok (26 ADFs); s11 proofs ok; working tree unchanged; chip bench a1200 16.54 / 16.52 / 9.28 / 9.30 r/s (as session 22).

**M6-2.** M6-2, the boot gate (decisions 47-48, 53): boot.s under GATE (m2.py / bench.py --gate 1, the fast profile only; default 0): before the payload's read, with the OS up: AttnFlags 68020, AGA by the Lisa id ($DFF07C reads $F8, 32 reads alike), AvailMem(MEMF_FAST | MEMF_LARGEST) >= FAST_ALLOC; else one recoverable DisplayAlert ("Mug Smashers needs an A1200 (AGA) with 1 MB of fast RAM" / "Click a mouse button to continue.") and D0 = -1 back to the strap, nothing read. 020 / 030 (AttnFlags bits 3 and 7 clear) skip FAST_ALLOC_MMU. 781 of 1,024 bytes (+228; 1.8 said under 200). A first version tested graphics.library's ChipRevBits0 AA bits: at bootblock time KS 3.1 has not set them (PUAE: $13), so it refused every machine; found by the boots, fixed the same day. MEASURED (PUAE): the alert and no read on A500 KS 1.2 (the CPU check; red alert, line 1 runs past the right edge: deferred), A500 + 68020 + fast OCS (the AGA check: id $FFFF), A1200 without fast RAM (the fast check: AvailMem 0; id $F8); after a click KS 3.1 shows its insert-disk screen, KS 1.2 boots the disk again (the alert again). The gated disk boots on a1200f1 and a1200_030 with the block alone (BOOT_FSIZE $4A000) and on a1200_060 with the MMU block ($CE000). The gated bench against the ungated within 0.2 % on a1200f1 / x_030_25 / a1200_060. Builds without the gate: 6 of 6 bootblock variants byte-equal; long check m24c2 (the first gate in the tree; the fix changes GATE code only): accept fast PASS (328 conditions), chip only build_play, SHA-1s ok (26), working tree unchanged. The test floppy for the stock A1200: build/m7/opt/m24/hw/mug_m62_gate_a.adf with RUN_SHEET.md and two .fs-uae configs. Decision 47's start-code check: no hard-drive start exists (the game boots from the bootblock only); the author confirmed (2026-12-11, decision 56) that WHDLoad's slave flags (68020, AGA) and its ExpMem take it: M6-4w confirms, M6-7 builds. PUAE finding: AvailMem(FAST | LARGEST) reads 16,259,336 on a1200f1, a1200_060 and a500acc alike: the "1 MB" model may not be 1 MB (deferred).

**Decision 56** (the author, 2026-12-11): decision 47's check in the program's start code is WHDLoad's (the slave's flags and ExpMem); M6-4w confirms it, M6-7 builds it.

The VRAM / palette oracle and the transitions: m7-ceiling.md 9.39.

**The author's answers to session 24's questions (2026-12-11):** 57: the VRAM / palette move: a probe of the 68EC020's 2P loss and the complete field list come before any product step. 58: the transitions: an F2 oracle next (the FG-BG Y offset is the cause), not F1 alone. 59: the boot gate stays off for test, bench and scenario builds and is on for the product disks from M6-4's disk builder. 60: KS 1.2's alert overflow is left as it is. 61: PUAE's models' fast-RAM sizes are checked before more minimum-machine figures.

### 1.12 Session 25 (2026-12-11): step 0; M6-3 built, the trackloader (EST. unless MEASURED)
- Step 0 (decision 61, deferred 226) MEASURED: exec's memory list at boot (the bootblock's BOOT_MEML as hal.s records it at STATUS+ST_FMEM), an ungated fast build on each model: a1200f1 one fast range $00200020-$00300000 (1,024 KB); a1200f and a1200_030 $00200020-$00A00000 (8 MB); a1200_060 $40000020-$48000000 (128 MB, Zorro III). emu.py's models are right; no minimum-machine figure of sessions 21-24 needs a rerun. Session 24's 16,259,336 was $00F81908: its diagnosis patch stored the Lisa id read ($F8 in the top byte), not AvailMem's result. a500acc not read (512 KB chip: no status block at $1FF000); its option "8" gives 8 MB on the others (EST.).
- **M6-3 BUILT**: src/hal/tl.s, the trackloader (68000 code, about 1.9 KB with its state, plus 2 KB of file tables; included
  by nothing but the test yet; derived from src/bench/mfm.s, which is unchanged): DF0-DF3 select and motor (one motor at a
  time), each drive's cylinder and step direction, seek / home / side as mfm.s, the disk-change latch (a mounted disk that
  leaves gives TE_CHANGED; an unmounted drive steps to release it, else TE_NODISK), disk DMA with WORDSYNC into a chip
  buffer, MFM decode with header and data checksums, 5 tries per track (the last after finding track 0 again), a cache of
  the last decoded track (files that share a track read it once). The first try reads a revolution + 3.6 % (6,560 words),
  the later ones a revolution + a sector (7,040, as mfm.s); a disk whose short read misses a sector's header is read long
  until it is mounted again. The file table (TOC) at block 2: 'MUGT', set id, disk number, up to 20 files (12-character
  name, first block, bytes, sum); tl_mount, tl_file (the sum checked: TE_SUM), tl_read (bytes from any block on). A failure
  log: the first 8 failed tries of a read (track, words read, headers seen, sectors decoded).
- The test: tools/amiga/tltest.py (build / run) and src/test/tlt.s: three DOS\1 disks made with ffs.py (the TOC at block 2,
  each file's data blocks contiguous, files on both sides of the root, ffs check clean): tl1 the boot disk (boot.s
  SPLIT_READ, the payload at block 3), tl2 in DF1, tl3 swapped into DF0 by the libretro disk control after phase 2.
  Phases: every block of DF0; every block of DF1; tl_mount DF0 until disk 3 is in, then every block; disk 3's 12 files
  (1 byte to 300,001; files share tracks) by tl_file, then tl_mount DF1 and its file 0. Planted fault (test builds only,
  TL_FAULT): the first read of track 41 gets sector 5's data damaged.
- MEASURED (PUAE with puae_floppy_multidrive, real drive speed; builds build/m7/opt/m25/tl/t1-t4, t4 final) on a1200,
  a1200f1 (the minimum) and a1200_060: every sector of the three ADFs byte-exact (3 x 1,760), disk 3's 12 files and DF1's file 0 exact, the swap mounted disk 3 on the first mount; the planted fault: one failed try (track 41: 11 headers seen, sector 5 not decoded), the retry decoded it. Read speed, a whole disk (CIA-A TOD): 68EC020 (a1200, a1200f1) 23.18 (phase 1, with the retry) / 23.32 / 23.73-23.75 KB/s (trackdisk.device 23 KB/s, 1.7); 68060 20.81 / 20.97 / 21.32 KB/s (caches off in the test: the bootblock turns them off; the decode then ends just past a sector's sync and the next read waits most of a sector, EST.). Every try long (build t1): 21.79-22.18 KB/s on the 020: the short first read gains about 6 %. Disk 3's files (776 KB in 12 files) and DF1's 20 KB: 36.7 s on the 020.
- Found on the way: when DSKLEN is written between a sector's two sync words the DMA starts at its info long, and mfm.s's decoder (and tl.s's first version) skips that sector; the long read hides it (the sector comes again at the buffer's end); the short read missed it once on the 020 (track 4, the failure log). Fix in tl.s: the CPU writes a sync word in front of the buffer (DSKPTH = TL_RAW + 2). mfm.s fixed the same way in session 38 (deferred 229).
- Not proved: TE_READ after 5 failed tries (a sector bad on every read), TE_CHANGED (a disk pulled during a read), DF2 /
  DF3, a missing drive, a real drive (deferred 230). The fast ADF built with the new files present is byte-equal to the one
  built before them.
- Memory (1.8 section 2): the loader's chip RAM is 14,082 bytes (2 + the MFM buffer; 1.8 said 12.7 KB), plus 5,632 bytes
  anywhere (the decoded track) and 2,048 (four file tables).
- Questions for the author: 1. The loader on a real drive now: a self-checking loader floppy (the file sums, a green / red
  screen, DF1 only if present) for the stock A1200 beside M6-2's gate floppy (board OUT, no swap), EST. 0.5-1M; or the real
  drive waits for M6-6 (TF1260 IN)? My recommendation: now: the short first read is the loader's one timing bet on a real
  drive. 2. The next session: M6-4w (the WHDLoad reading, 1-2M), M6-4 (the disk set builder, 5-8M), or the queued
  measuring work (57's probe of the 020's 2P loss and the field list; 58's F2 oracle)? My recommendation: M6-4w first:
  it is cheap and may change the memory plan and the file layout that M6-4 builds.

### 1.13 M6-4w, the WHDLoad reading (session 25, 2026-12-11; from the docs and the installs, nothing run: EST. unless MEASURED)
The author's answers to 1.12's questions (2026-12-11): **62**: the loader floppy for the stock A1200 now, as long as it needs no
TF1260 and is useful without it. **63**: M6-4w next, in session 25 itself. The stock A1200's loader floppies (decision 62): src/test/tlhw.s on tools/amiga/tltest.py's three disks (hwbuild / hwrun; build/m7/opt/m25/hw/: mug_m63_tl1_a / tl2_a / tl3_a.adf, RUN_SHEET.md, an FS-UAE config): disks 1-3 in DF0 (the screen asks for each), then DF1 if a drive answers; per disk every block read (failed tries, the long-read flag, KB/s) and every file's sum; a text screen to photograph, green when disks 1-3 are good. MEASURED (PUAE a1200, one drive, no fast RAM): PASS, disks 1-3 RC 0, TRIES 0, LONG 0, 23.73-23.74 KB/s, files 3/3, 3/3, 12/12, DF1 RC 4 (no drive), green.

Sources: WHDLoad_dev.lha and WHDLoad_usr.lha (Docs/en, Autodoc/whdload.doc, Include/whdload.i), the five installers and the
installs (tools/src-ext/whdload/, unpacked into build/m6w/, untracked; nothing copied into tracked files).
- **The slave** (whdload.doc, the Slave structure): ws_BaseMemSize is chip memory from $0, $2000-$200000; ws_ExpMem (v8+) a
  block WHDLoad allocates ($1000-aligned; negative = optional, v10.2+; else WHDLoad stops with a requester); ws_MemConfig
  (v20+) alternative (BaseMem, ExpMem) pairs the user picks with option MemConfig; flags WHDLF_Req68020 and WHDLF_ReqAGA
  (WHDLoad refuses with a requester: decision 56's check), ClearMem, Examine, NoError. At ws_GameLoader: SR $2000, SSP at
  the end of BaseMem, BaseMem filled with $CCCCCCCC, $4 odd; VBR, CACR and every MMU register (TC, CRP, SRP, URP, TTx,
  DTTx, ITTx, PCR) are WHDLoad's and must not be changed: **our MMU path (hal.s fast_mmu, the 040 / 060 image copy) is out
  under WHDLoad**; caches by resload_SetCPU. Our vectors at $64-$7C and the HAL's VBR = 0 must be checked against
  WHDLoad's moved VBR (deferred 234).
- **Loading** (howto): the program calls the slave, the slave calls resload_LoadFile and similar, and WHDLoad "partially enables
  the OS to load the data (only if the data is not Preload'ed)". **Preload** (opt): at start as many files as free memory
  holds; then file loads cost an OS switch. PreloadSmart: only the files a previous run used, in their order. L4's layout
  holds as it is: the disks' files copied into one directory are WHDLoad's data directory, read by name; Shrinkler stays ours.
- **The memory question** (decision 51's open question): WHDLoad saves and restores "the chip memory area which is set as
  ws_BaseMemSize" (opt, FullChip: that option widens it to the whole chip RAM). With our BaseMem of $200000 that is up to
  2 MB of other memory besides ExpMem (the fast block, 296 KB on the 020 / 030) and WHDLoad's own, which 1 MB of fast RAM
  cannot hold (EST.; the docs do not say whether chip RAM the OS does not use is skipped). The AGA installs here: James
  Pond 2 AGA $1FF000 + 1.5 MB ExpMem (its ReadMe says 2 MB chip and 1 MB fast, which the slave's 1.5 MB ExpMem
  contradicts: stale, EST.), UFO AGA $180000 + 1.5 MB ("1.5 MB ChipMem and 1.5 MB OtherMem"), Prince of Persia 2 AGA
  $200000 + 6.5 MB ("WHDLoad and PRELOAD require memory in addition to the game's memory"), OutRun AGA $200000 + 8.5 MB
  ("2.0 MB ChipMem and 8.0 MB OtherMem"), Roguecraft DX $1F0000 + 2.9 MB ("2 MB chip, 4 MB fast"). None runs a 2 MB
  BaseMem on 1 MB of fast RAM. **Reading: a WHDLoad install of the game does not run on the minimum (EST.)**; decision 51
  ("must work on the minimum") cannot hold as stated unless a probe shows otherwise.
- What it changes, EST.: M6-4 (the disk set builder) does not change: the files serve the floppies and WHDLoad alike. M6-5's
  load points stay; under WHDLoad tl.s is replaced by resload_LoadFile (a build switch), and an OS switch's display during a
  load is not documented (L3's loading screen under WHDLoad without Preload: to check in M6-7). M6-7: the slave declares
  BaseMem $200000, ExpMem = the fast block, Req68020 | ReqAGA; no MMU image copy on the 040 / 060 under WHDLoad.
- Questions for the author: 1. The HD install on the minimum: (a) a probe first: an emulator run of WHDLoad with a dummy slave
  (BaseMem $200000, ExpMem 296 KB) on 2 MB chip + 1 MB fast: does it start, and with how much free (PUAE's own WHDLoad launch
  mode, puae_use_whdload, may serve; else a KS 3.1 Workbench HD image), EST. 1-2M; or (b) state now that the HD install needs
  more fast RAM (4 MB, as Roguecraft DX) while the floppies keep the 1 MB minimum. My recommendation: (a), the docs leave the
  unused-chip question open. 2. The next session: M6-4 (EST. 5-8M; WHDLoad does not change it), with the probe before or after
  it. My recommendation: the probe first (cheap, and it decides what M6-7 promises), then M6-4.

### 1.14 Session 25 continued (2026-12-11): the floppies on real drives, the WHDLoad probe, M6-4 part 1 (EST. unless MEASURED)
Facts: build/m7/opt/m26/facts.md. Decisions 64-65 (the author, after session 25): the WHDLoad probe first; the probe,
then M6-4.

**The loader floppies on the real stock A1200 (MEASURED, rec/hw/2026-12-11a/b/c).** The first floppies failed on disk 1
(track 155 sector 8, data checksum, all 5 tries, the same on every floppy); after the author refreshed the floppies
(a PC format, rewritten) DF0 read disks 1-3 clean, and a freshly written disk 1 read clean in DF1 (external): RC 0,
TRIES 0, LONG 0 (the short first read held on both drives), 22.85-22.89 KB/s (PUAE 23.73), every file's sum right.
The author: aged floppies. tlhw.s's verdict ignored DF1 (an "ALL GOOD" over a DF1 RC 2): fixed (DF1 counts unless
RC 3 / 4 / 5; KB/S only for a whole read), the fixed set build/m7/opt/m25/hw_b/ (PUAE PASS) for the next round.

**The WHDLoad probe (MEASURED, PUAE; deferred 233).** WHDLoad 20.1, KS 3.1, 68EC020, 2 MB chip, a bare FFS floppy boot
(startup-sequence `WHDLoad probe.slave SplashDelay=0`), a slave with ws_BaseMemSize $200000, Req68020 | ReqAGA:
- ExpMem 296 KB (our fast block) starts on 1, 2, 4 and 8 MB of fast RAM: the HD install CAN run on the minimum.
- The largest ExpMem that starts on 1 MB of fast: 640 KB (672 not); with 256 KB of chip held by the OS before
  WHDLoad: 384 KB (416 not). WHDLoad copies only the chip the OS holds, into other memory, one for one (1.13's
  reading, a copy of the whole BaseMem, was too pessimistic).
- So on the minimum the OS may hold about 344 KB more (chip + fast) than a bare floppy boot. Not measured: a real
  Workbench's footprint (no Workbench image here; `Avail` on the author's Workbench gives it), file loads under
  WHDLoad without preload room (each load through the OS).

**M6-4 part 1: the 3 disks' graphics MEASURED with the real packer (build/m7/opt/m26/units/).** The tile bytes (128 B
chunky, the store's input) of each unit's set (1P full2 UNION 2P duo1, session 23's pk_u2), four file structures per
disk: a = a file per unit (its whole set), c = a shared file per disk + a file per unit, u = one file per disk,
s = a file per signature (the set of the disk's units that use a tile). Sound and the program: 1.10's EST.
Shrinkler -1, fills (blocks with FFS headers, sound one file per unit, boot / root / bitmap / table):
- a: 106.3 / 145.5 / 154.0 %: no. u: 97.5 / 92.6 / 100.5 %: no (disk 3). c: 97.3 / 88.9 / 97.8 %, but a stage
  start reads its disk's whole shared file (S7 514 KB packed against its own 255 KB).
- **s: 97.3 / 89.3 / 97.0 % (24 / 94 / 26 KB free), and a stage start reads exactly its own tiles** (S5 385 KB,
  S7 255 KB, E 88 KB packed): each tile once per disk. Packing per signature beats one file per disk (disk 3:
  618 KB against 656 KB; 1.10's EST. 637 KB). Files: disk 1: 3, disk 2: 7, disk 3: 14 graphics files.
- Shrinkler verified every file (its own check). Shrinkler -9: still running at the closing (build/m7/opt/m26/units/units_9.md when done).

Proposed for M6-4 part 2 (the author's word asked): layout s for graphics and the same split for sound; file names
unique across the disks (L4: one hard-drive directory holds every disk's files); the file table's version 2 (two
blocks: disk 3 holds 14 graphics files + its sound + the start set, past 20; deferred 232); the real program file
and sound bytes; the gate's unpack proof by the 68k Shrinkler unpacker in PUAE over tl_file.

### 1.15 After the author's answers to 1.14 (2026-12-11, evening; MEASURED unless EST.)
- **Decision 66** (the author): M6-4 part 2 builds the disks on layout s (deferred 236). The author then asked whether
  the file structure avoids repeated tiles or other assets in the hard-drive install. MEASURED (build/m7/opt/m26/units/
  hd.py, hd.txt): **no**. The game holds 3,288,320 B of unique tiles (25,690; 5,046 on all three disks, 9,163 on two);
  a copy of layout s's three disks into one directory holds 5,752,960 B raw, about 1.41 MB packed with about 0.60 MB of
  repeats, against L4 (1.14 had read L4 as "names unique across the disks": the weaker reading).
- **Layout g** (signatures over the whole game: a file holds the tiles of exactly its set of units and has the same
  name and content on every disk that carries it): each tile once on a hard drive, but 76 / 108 / 120 files per disk
  (57-78 under 8 KB). **Layout gm8** (g with every file under 8 KB raw merged into one file per disk set; hdm.py,
  hdm.txt): 58 files in the game, 22 / 39 / 46 per disk; a stage start reads 14-28 files and 12-98 KB raw of other
  stages' tiles. At Shrinkler -9 (units/gfill.py, gfill.txt; Shrinkler verified every file) the disks fill
  97.8 / 90.1 / 96.7 % (19 / 87.5 / 29 KB free; layout s 95.9 / 87.0 / 94.3 %); the three disks copied into one
  directory hold 770,678 B packed, each tile once. Sound and the program are still 1.10's EST.: disk 1's 19 KB is thin.
- **Shrinkler's unpack speed** (the author's request; build/m7/opt/m26/upk/upk.py, upk.md): the 68k
  ShrinklerDecompress over real M6-4 files (s_D2_S3 at -1 and -9, s_D1_S1 at -1), a bare KS 3.1 floppy boot (the CLI
  screen on), Disable() and CIA-B TOD around each unpack, every output exact (longword sums). The time follows the
  output, not the level (-1 and -9 both 6.97 s on the stock model). Out / in KB/s: a1200 (stock, chip) 45-55 / 12-13
  (1.8's 12.4 in confirmed); a1200f1 and a1200f (68EC020 + fast, data in fast) 60-73 / 16-17, data in chip 58-70; the
  030 model 363-435 out (fast), 258-295 (chip); the 040 and 060 models identical, 186-225 (fast), 146-169 (chip).
  Past the 020 PUAE's timing is approximate (its 030 beats its 040 / 060 here): not real-board figures; the TF1260
  needs a real timing. Enabling every cache changed nothing (the EC020 has no data cache; PUAE does not time the
  others' data caches).
- **Consequence (EST.)**: on the minimum a stage start unpacks 0.87-1.5 MB raw of graphics at 60-73 KB/s, 12-24 s,
  overlapped with the read of its packed bytes (11-17 s at 22.9 KB/s) when the unpacker follows the trackloader: about
  13-25 s plus the sound (unmeasured). On a hard drive the read nearly vanishes and the unpack stays: files unpacked once
  at install time (by the game's own unpacker, run by the Installer script) would make a stage start a raw read of
  about 1.5 MB, each tile still once.
- **Seamless transitions** (the author's question): every area change is inside a stage (2a-2b-2c, 3a-3b, 4a-4b,
  5a-5b-5c, 6a-6b) and reads nothing: a stage's unit holds all its areas and its bonus. Loads happen only where the
  arcade itself breaks: the route map before stages 2-6, the wipe before 7, the title card before each. Not measured: an
  area change's cost in the renderer on later stages (all speed figures are stage 1's). An M6-5 option (EST., not
  decided): read the next stage's files during the bonus round where no swap is due (2 -> 3, 3 -> 4).
- **Decision 67** (the author): M6-4 part 2 uses layout gm8. The hard-drive install's unpacking "depends on the
  unpacked size of the game". MEASURED (units/store.py, store.txt; upk2.md): graphics, each tile once, 3,288,320 B as
  128-B tiles, 1,258,310 B in the bank's form (the stores: ZX0 per tile; + about 51 KB of indexes, EST.); per unit in
  the bank's form A 250 KB, S1 363, S2 495, S3 538, S4 523, S5 589, S6 592, S7 383, E 142 (1P UNION 2P; S5 and S6 with
  their indexes pass the 590-KB bank: EST.). Sound about 0.50 MB raw (1.8 fact 5, EST.), the program about 0.59 MB
  unpacked (the image 524,288 + the HAL region). A hard drive in the bank's form: about 2.4 MB; as 128-B tiles about
  4.4 MB; packed about 1.3 MB (EST.).
- **The store form packs badly**: Shrinkler -9 over a store-form proxy of s_D2_S3 (the per-tile zx0 -f outputs,
  146,053 B) gives 119,285 B (0.817) against 85,226 B over its 128-B tiles: +40 % on the disk, and its unpack is no
  quicker (a1200f1 6.54 s against 5.22 s; out 21.8 KB/s). So the floppy files hold 128-B tiles (as M6-4 part 1
  measured), and a floppy stage start must also turn them into the bank's form: nothing in 1.8-1.14 costs that
  (1.8's 3-disk table took Shrinkler's ratio over the tiles against the ZX0 store bytes): deferred 237.
- **Recommendation (EST.)**: the hard-drive install holds the bank's form (about 2.4 MB), made once at install time;
  a stage start from a hard drive is then a plain read of 0.4-0.6 MB plus its sound, about a second on the A1200's IDE,
  within the ~3.3-s title card; with WHDLoad's preload (fast RAM for about 2.4 MB) a copy from memory. A progress bar
  is then of no use on a hard drive (during WHDLoad's OS switch the game cannot draw; what the screen shows then is
  M6-7's to see); a plain message only if a load outlasts the title card. L3's "on a hard drive too" assumed packed
  files.
- **Questions to the author**: 1. layout s or gm8 for M6-4 part 2? 2. the hard-drive install: the files as on the
  disks (packed) or unpacked at install time?

### 1.16 Decision 68, WHDLoad's loads, the bank's form on floppies, the file table's version 2 (2026-12-11, late; MEASURED unless EST.)
- **Decision 68** (the author): the hard-drive install holds the bank's form, made at install time. The author asked
  what WHDLoad offers for loading without a visible OS switch. WHDLoad 20.1's docs (build/m6w, read): a file in
  memory (Preload/S, PreloadSmart/S: the files in their first-use order, for low memory; WHDLoad's file cache) loads
  with no switch, and interrupts stay on during resload calls (NoResInt/S off), so the game keeps drawing and
  playing. A file not in memory needs a switch: all interrupts and DMA off, and since 20.0 the display off by
  WHDLoad's own copper list (the colour-cycling screen only with Expert/S); WHDLTAG_CBSWITCH_SET only restores
  registers when the game resumes (cop2lc, bltafwm / bltalwm). Nothing keeps the game's picture through a switch.
  So (EST.): about 3 MB of fast RAM beyond the game (the bank's form, 2.4 MB) means no switch after the start; on the
  minimum (about 0.3 MB beyond the game: 1.14's probe) each stage start goes through switches, best placed where the
  arcade's transition is black or still; each resload call for a file not in memory is a switch of its own (layout
  gm8: 14-28 files a stage). The switch's cost and look: M6-7 (PUAE with a hard drive, then the A1200).
- **Deferred 237, the bank's form on floppies** (build/m7/opt/m26/split/: split.py, tok.py; the fast build's store,
  build/m7/opt/m25/s0/f.work/store: 10,146 blocks, 512,261 B of ZX0, 1,298,688 B decoded): Shrinkler -9 packs the
  decoded 128-B blocks to 337,914 B; the ZX0 blocks as they are 433,277 (+28 %); split into control and literal streams
  394,273 (+17 %); sent as their parse (K: a byte a token, O: a byte a new offset, L: the literals; zx0 v2.2's writer
  rebuilds every block byte-exact, a linear pass) 379,758 (+12 %; K 145,766, O 52,295, L 181,697). Only plain tiles
  fit three disks; then the Amiga must ZX0-pack every tile at a floppy stage start and once at install. Options:
  (a) 3 disks, plain tiles, a 68k ZX0 packer (its speed and its bank growth unmeasured: a quick packer packs worse
  than zx0's optimal and S5 / S6 already pass the bank); (b) 4 disks carrying the token streams (+12 % graphics: disks
  1 and 3 of gm8 overflow by about 18 and 42 KB, EST.), no packing on the Amiga, the install a plain unpack; (c)
  another bank form, quick to build (a renderer change; not costed).
- **The file table's version 2 BUILT** (deferred 232; src/hal/tl.s, src/test/tlt.s, src/test/tlhw.s,
  tools/amiga/tltest.py): 1-4 blocks from block 2 (all on track 0, read in one go), entries of 16 bytes (id, first
  block, bytes, sum), up to 126 files; the id is the builder's (tltest: the name's CRC-32), the same on every disk that
  holds the file; tl_find (drive, id) -> index, TE_NOFILE (10) when absent. Proved in PUAE (build/m7/opt/m26/tl2.sh,
  tl2/summary.txt): a1200 / a1200f1 / a1200_060 PASS (disk 3: 70 files, its table 3 blocks; every file byte-exact and
  found again by its id; id 0 refused with TE_NOFILE; the planted fault retried; DF1's file exact); the hardware
  set's build (tlhw.s) and its PUAE run PASS. The real-drive floppies of 1.14 are version 1: a new set before the next
  hardware round.
- **Decision 69** (the author): a host model of the packer first, then the choice. MEASURED (build/m7/opt/m26/split/
  pk.py, pk.txt; the same store): a greedy ZX0 packer for 128-B blocks writes 536,505 B (+4.7 % on zx0's 512,261;
  +24,222 B even-padded), a lazy one 531,948 B (+3.8 %); every block decoded back exact. EST. 68EC020 time (a cycle
  model of the work counted: per block 2,410 offsets probed, 274 hits, 1,036 bytes compared, 29.9 tokens for the
  greedy one): greedy 2.2-3.1 ms a block, 22-31 s for the store's 10,146 blocks; lazy 4.2-5.3 ms, 43-54 s. So option
  (a) adds about 20-35 s to every floppy stage start on the minimum (on top of 1.15's 13-25 s) and grows the bank by
  about 4-5 % (S5 / S6 already pass it); option (b) adds no packing (the parse streams' unpack EST. about the plain
  tiles' time, plus a linear re-encode of 1-2 s) for a fourth disk. My recommendation: (b).
- **Decision 70** (the author): option (c), another bank form; if everything fails, (a). A first host look (build/
  m7/opt/m26/split/pkc.py, pkc.txt; the same store, against zx0's 512,261 B; every block decoded back exact): ZX0 by a
  greedy packer that tries only a few offsets (the renderer's decoder unchanged): offsets 1 2 4 8 16 32 64 571,757 B
  (+11.6 %), 1 2 8 16 24 32 48 64 567,193 B (+10.7 %), EST. about 1 ms a block (about 10 s for 10,146 blocks on the
  68EC020); offsets 8 16 only 597,040 B (+16.5 %), EST. 0.6 ms. Line forms are out: "line = the line above" 934,460 B
  (+82 %), a dictionary of 8-byte lines 956,440 B (+87 %; 78,971 unique lines of 162,336). The bank is the binding
  limit: a quick form costs about 11 % of it. Open for the study: the bank's place on the minimum (the renderer's CPU
  reads the store, so it may live in fast RAM beside the 590-KB chip bank: 1.10's ~673 KB free, EST.), the
  renderer's decode time per form, a 68k packer's real speed in PUAE.

### 1.17 Deferred 237 option (c): the quick bank form (session 26 STEP A, 2026-12-11, late; MEASURED unless EST.)
Facts: build/m7/opt/m26/c/facts.md. A twin packer (zq.py) and its 68k code (zqt.s zq_pack) byte-exact against each
other; PUAE a1200f1 (the minimum), interrupts and DMA off, a sample of 2,030 store blocks.
- **The bank's place on the minimum.** Whole game in the bank's quick forms (25,690 tiles): R2 (offsets 1 2 8 16
  24 32 48 64) +12.2 % on zx0's 1,258,310 B, A8 (8 16) +19.8 %, 14 offsets +11.9 %. The largest set S6: zx0 602 KB,
  R2 659, A8 691 (index EST.). S3-S6 pass the 590-KB chip bank in every quick form (S5 / S6 already in zx0's), so
  the bank goes on in fast RAM: R2 69 KB at S6, A8 101 KB, of about 367 KB left on 1 MB after the front end and
  the loader's buffers (EST.). The block table holds 32-bit addresses: the renderer needs no change.
- **Decode time per form.** Alike: zx0 652.6 CCK a block from chip, R2 660.6, A8 633.2; from fast RAM 623.7 /
  624.0 / 590.4. No ZX0 form decodes faster enough to pay for a larger bank; plain tiles and line forms do not
  fit the minimum.
- **The 68k packer.** 1.283 ms a block for R2 and 0.972 ms for A8, with its code and data in fast RAM (from chip
  RAM: 1.74 / 1.43; the first version 2.05 / 1.55). A set packed whole at a floppy stage start: S6 15.2 s (R2) or
  11.5 s (A8), S1 8.7 / 6.6 s (EST.). The disk DMA leaves the CPU waiting for each track, so M6-5 can overlap the
  packing with the reads. The HD install packs the whole game once: 33 s (EST.).
- **Recommendation:** R2: the smallest quick bank, the same decode, about 1.3 ms a block; A8 if the stage start
  matters more than 32 KB of fast RAM. Option (a) is not needed. The packer moves into src/ with M6-5's stage-start
  fill; M6-4 part 2 (layout gm8, plain-tile files) does not depend on the choice.

### 1.18 Decisions 71-72; M6-4 part 2: the product disk set (session 26, 2026-12-11, late; MEASURED unless EST.)
- **Decision 71** (the author): the bank form is A8 (ZX0 with offsets 8 and 16): +19.8 % bank over the game, S6
  691 KB (chip 590 + 101 KB of fast RAM on the minimum), 0.97 ms a block for the 68k packer with its code in fast
  RAM (1.17). **Decision 72**: M6-4 part 2 in session 26 itself.
- **M6-4 part 2 BUILT** (PASS; facts build/m7/opt/m26/c/facts_m64.md): tools/build/diskset.py builds the three
  disks on layout gm8: 58 graphics files of 128-B tiles (the store's input), the same name and bytes on every
  disk that holds them; per unit a directory file (U_<u>.DIR: its files in the bank's order, a bitmap for each merged
  file, the store's directory pages) for M6-5's bank fill; Shrinkler -9; the file table v2 (set 'M641'); disk 1's
  bootblock gated (decision 59). The program and the sound are RESERVED files at 1.10's EST. sizes (deferred 238):
  the game cannot boot from the set before M6-5.
- **Fill**: 98.5 % / 91.7 % / 98.6 % (1.15's EST. 97.8 / 90.1 / 96.7 %), 13.0 / 73.0 / 12.0 KB free. The directories cost 29,170 B packed,
  which 1.15 did not count.
- **Proofs**: the host reads every file back from the tables and rebuilds every unit's bank through its directory,
  byte-equal to its tiles; PUAE a1200f1 reads every file of the three disks by tl_file through the disk swaps and
  unpacks every packed one with the 68k ShrinklerDecompress, its length and CRC-32 exact (5,958,786 B; read
  21.03 KB/s, unpack 50.8 KB/s out).
- **Next (M6-5)**: the program without the stores (the bank filled from the files: A8's packer into src/), the sound
  per unit, the load points and swaps.

### 1.19 M6-5's plan; part 1: the bank fill's host model (session 27, 2026-12-11, late; EST. unless MEASURED)
Facts: build/m7/opt/m27/facts.md; the model tools/build/bankfill.py (its output build/m7/opt/m27/bank/bankfill.txt);
the load points' figures build/m7/opt/m27/lp.txt (lp.py, from M6-4's manifest).
- **The fill** (decision 71; deferred 237): per file of the unit, in its directory's order (U_<u>.DIR): tl_file into
  a packed buffer, Shrinkler into a raw buffer, A8's packer (zq_pack) over each tile the unit takes, each block at
  an even address, its address into the block table (a long a block); then each set's page table and pages from the
  directory's bitmaps and word deltas (MST1 v2: gfx.s unchanged); the game-wide blank flags (3 KB) stay resident in
  the program; SM_ALL set and the tile caches flushed after every fill (the SM_ALL rule). The bank fills the chip
  store regions segment by segment (S1, S2, S3, S4: a block never straddles a segment's end), then fast RAM.
- **The host model, MEASURED (PASS)**: tools/build/bankfill.py builds every unit's bank as above from M6-4's set:
  25,622 distinct blocks, each decoding exact by gfx_unzx0's model (stores.unzx0_68k); every directory parsed whole,
  its tile numbers equal to the manifest's. A8 bank per unit (B): A 297,806, S1 418,328, S2 571,734, S3 621,326,
  S4 616,472, S5 682,334, S6 690,226, S7 439,888, E 185,774: the fast spill S3 16.8 KB, S4 12.0, S5 76.3, S6 84.0
  (chip 590 KB, EST.). The block table and the directory: S6 47,260 + 35,644 B (83 KB, in fast RAM: CPU-only),
  more than 1.15's EST. of 51 KB.
- **Keep (recommended; the author decides)**: at a unit change the files both units hold whole (not SMALL_*)
  keep their blocks: each kept file's run moves down in the old memory order, then the new files are read,
  unpacked and packed. MEASURED by the model on the game's chain A-S1-...-S7-E-A-S1 and every game over S1-S7 -> A:
  the bank equals a fresh fill's block for block. A stage change then reads 85-175 KB packed and packs 2,678-5,234
  blocks (a fresh fill: 102-389 KB, 3,239-11,815 blocks). Times EST. (read 21.03 KB/s with the seeks, 1.18;
  Shrinkler 65 KB/s out, 1.15; A8 0.97 ms a block, 1.17), overlapped: A -> S1 13.7 s (fresh 20.2), S1 -> S2 16.3
  (28.9), S2 -> S3 12.2 (31.5), S3 -> S4 11.6 (29.9), S4 -> S5 15.1 (34.4), S5 -> S6 10.1 (35.6), S6 -> S7 13.4
  (22.6), S7 -> E 9.2 (10.8), E -> A 14.8 (15.9), a game over -> A 8.3-11.2 (15.9). The boot: A 15.9 s plus
  MUG.PRG's read by the bootblock. The CPU (unpack + pack) is the bound, not the read; the MFM decode adds to it.
- **The overlap (1.17)**: every wait in tl.s polls the beam (tl_lines, tl_ms, the DSKBLK wait). The reader runs as a
  coroutine on its own stack (a switch saves the registers and swaps the stack pointer, EST. 10 us). Its waits yield to
  the worker (Shrinkler, then the packer), and the worker yields back every quantum: an A8 block (~1 ms), or a count of
  Shrinkler's output bytes (~1 KB). The reader reads the unit's new files in order into two packed buffers (fast RAM, the
  largest packed file 51,303 B), so the worker takes file k while file k+1 is read. A wait is then late by at most one
  quantum; the beam-timed step and settle delays allow it.
- **Memory on the minimum (EST.)**: fast RAM 673 KB free after FAST_ALLOC (1.10) - the bank's spill (0-84 KB) -
  its tables (13-83 KB) - the raw buffer (the largest file 262,272 B raw, A) - two packed buffers (2 x 51 KB) - the
  reader's stack: about 140 KB left at S6. Sound pieces beyond the chip the fast build vacates (the HAL region, PFDATA,
  WRAM, SPRBUF: about 162 KB) take chip from the bank, KB for KB into fast RAM: an S1-size set (241,718 B) leaves
  about 60 KB of fast free at S6. Fallback: gm8 files capped at 192 KB raw, the raw buffer in the renderer's chip
  caches (TCACHE + OCACHE, 248 KB, dead and flushed during a load).
- **Load points** (m4-design 4: scene 0 attract, 1 start screen, $10 the stages, $100 the ending):

| point | where in the game | hook | unit, disk | one drive | two drives (DF0 = disk 1) |
|---|---|---|---|---|---|
| boot | the bootblock reads MUG.PRG | the HAL's start | A, 1 | - | - |
| game start | the start screen -> stage 1 | to read (m4f2 6a) | S1, 1 | none | none |
| stages 1-4 end | the bonus round over (scene d0, phase 0) | hal_bq (exists) | S2-S5; S2 on 2, S5 on 3 | a swap at S1 -> S2, S4 -> S5 | DF1: disk 2, then 3 |
| stages 5, 6 end | the stage clear -> the route map / the wipe | to read | S6, S7, 3 | none | none |
| stage 7 end | scene $100 | to read | E, 3 | none | none |
| game over, the ending's end | A5+$1A8 = 0 -> scene 0 (16 sites; $0019F8) | to read (m4f2 6d) | A, 1 | a swap back to 1 | none |
| a credit left | the start screen 4 frames later | to read | START.DAT on disks 2-3 (1.8) | none | none |

  At most one swap per progression or return (L2). The loader looks for the disk on every present drive by its
  table's set id and number, so any drive serves; two drives save the swaps back to disk 1.
- **Prompts (L3)**: over the frozen last frame, on the resident font: LOADING and a bar (the load's bytes read and
  blocks packed); PLEASE INSERT DISK n when no drive holds it; DISK n READ ERROR (after tl.s's retries), retried
  at the next disk change. Paula stopped during a load (the unit's sound is replaced).
- **The program without the stores (deferred 238)**: a product profile in m2.py (no store; the fill, tl.s,
  Shrinkler, zq_pack and the load screen resident); diskset.py takes the real MUG.PRG and the real sound files.
- **The sound per unit (deferred 239)**: tools/sound/setbuild.py holds only stage 1's set; the phrase windows
  exist for stage 1 only (build/sound/log). Needed: a MAME sound log over a whole game (full2 1P, duo1 2P), cut per
  unit; the songs per stage (m5-design 2.3); a set per unit against the chip the bank leaves.
- **Gates (1.8)**: the 68k fill's bank and tables CRC-equal to the model's per unit and per change (PUAE
  a1200f1); a scripted 1P game boot -> ending across the 3 disks with the swaps, RT_DECMISS 0 on every frame; the
  MAME exactness per stage (one m2check summary read before the long check: the dump readers must see the fast bank).
- **Sessions and cost (EST.)**: part 1, session 27: this plan and the model (about 5M). Part 2: src/hal/zq.s (from
  zqt.s), Shrinkler's unpacker into src/hal (from dsp.s), src/hal/bank.s (the model's fill, segments, keep), the
  coroutine yield in tl.s's waits, the product profile (MUG.PRG); PUAE: every unit and the keep chain equal to the
  model, the times per change MEASURED: 6-8M. Part 3: the hooks, prompts and two drives, the sound per unit, the
  PUAE game across the disks, the exactness per stage: 6-9M. **M6-5 in all 17-22M, against 1.8's 8-12M**: the
  sound's logs per stage and the fill's 68k code were not counted there.
- **Decisions 73-75** (the author, 2026-12-11, session 27): 73. keep: the files two units share stay in the bank
  at a unit change; 74. M6-5 in three sessions (EST. 17-22M in all); 75. the frozen last frame with LOADING, a bar
  and the disk prompts at every unit change; a loading screen only at boot (its look with the author, part 3).

### 1.20 M6-5 part 2: the 68k bank fill and the overlap (session 28, 2026-12-12; MEASURED unless EST.)
Facts: build/m7/opt/m28/facts.md (the runs' table: runs.txt; the model: build/m7/opt/m28/bank/bankfill.txt).
- **The model in segment form** (tools/build/bankfill.py, PASS): the bank fills the store regions in ADDRESS order, S4
  ($057700, 35,072 B), S1 past the store directory's header and extension (64 B), S2, S3, then a 96-KB fast bank;
  next fit (a block never straddles a segment's end). A length table (a byte per block: its even length / 2) gives
  keep's moves their sizes; keep moves each kept block down in its old address order (address order is memory
  order). The CRC form: the segments' bytes; the block table, a fast address written $80000000 + its offset; the
  canonical directory (the header's counts, then the pages' bytes in page-table order). Every unit and every unit
  change: the bank equals the fresh fill block for block; keep's flag rule (no bitmap) equals the name rule (not
  SMALL_*). Fast spill: S3 16.7 KB, S4 11.9, S5 76.3, S6 84.0.
- **The 68k fill BUILT** (PASS): src/hal/zq.s (A8's packer from zqt.s, its offset table pc-relative), src/hal/shr.s
  (ShrinklerDecompress unchanged, its licence kept), src/hal/bank.s (bk_fill: the directory, keep, the new files, the
  pages, MST1 v2's header; the caller sets SM_ALL and flushes the caches). Proof: build/m7/opt/m28/bkt.s in place of
  MUG.PRG (a gated bootblock with FAST_ALLOC 608 KB), 25 steps in 4 PUAE a1200f1 runs (every unit fresh; the chain
  A-S1-...-S7-E-A-S1 with keep; every game over S1-S7 -> A): each step's bank, block table and directory CRC-equal
  to the model; its segment fills, kept files, bytes moved and blocks packed equal.
- **The overlap BUILT** (bank.s BK_OVERLAP, tl.s TL_YIELD; PASS: the 25 steps CRC-equal again): tl_lines times its
  waits by CIA-B's TOD and yields; the worker (its own 8-KB stack) unpacks (a yield every 128 bytes out, through
  Shrinkler's callback) and packs (a yield after each block); two packed buffers. Without the symbols nothing
  changes: dsp.s assembles byte-equal against the old tl.s; the game's build does not include tl.s.
- **Times per unit change MEASURED** (the fill's code in chip RAM), sequential / overlapped s: A -> S1 29.6 / 24.1,
  S1 -> S2 33.5 / 26.9, S2 -> S3 24.5 / 19.2, S3 -> S4 23.2 / 19.7, S4 -> S5 30.6 / 22.8, S5 -> S6 18.7 / 14.8,
  S6 -> S7 28.3 / 22.3, S7 -> E 17.5 / 12.6, E -> A 28.8 / 24.2, a game over -> A 15.1-20.8 / 13.6-17.9; fresh
  fills A 31.2 / 26.4, S1 43.8 / 34.6, S2-S4 60.6-64.4 / 49.6-52.4, S5 / S6 about 72 / 57.5, E 21.9 / 15.5.
  1.19's EST (overlapped 9.2-16.3 s) is passed 1.4-1.8x: the packer 1.33-1.54 ms a block (its code in chip RAM;
  1.17: 0.97 from fast RAM), Shrinkler about 53 KB/s out (EST. 65), and the MFM decode's CPU share of every read
  (only the DMA wait overlaps). Deferred 240.
- **Not done**: step 4, the product profile (MUG.PRG without the stores, the fill's code resident in fast RAM) and
  diskset.py taking it: part 3, with the hooks, prompts, two drives and the sound (deferred 238, 239).

### 1.21 M6-5 part 3: the product profile, the load points and the prompts (session 28, 2026-12-12; MEASURED unless EST.)
Facts: build/m7/opt/m28/facts.md (part 3's runs in p/, pt/, pt2/, pg/; their scripts prod.sh, prodt.sh, prodt2.sh,
prodg.sh; the harnesses boot.py, lt.py, lt2.py, lp3.py).
- **The product profile BUILT** (deferred 238): m2.py --bank 1 (with --profile fast --store none --fast-mmu 0 --gate 1,
  no scenario) builds MUG.PRG without the stores: BANK, BK_OVERLAP, TL_YIELD, BK_SET and the units' file ids defined;
  tl.s, zq.s, shr.s, bank.s and load.s resident, their code in fast RAM with the HAL (8,508 B of its resident room
  left); the blank flags' blob at BLANK; tl.s's buffers in the tile cache (TL_RAW, TL_TRK, TL_TOCS at MAP_TCACHE, +$3800,
  +$5000: dead and flushed during a load); the bank area after the fast block, BANK_FAST = $9C000 (the control block,
  tables, directory, buffers, the 96-KB fast bank, the worker's and the loader's 8-KB stacks), so FAST_ALLOC = $E6000
  (942,080 B, inside the 1-MB minimum). The payload 175,920 B; diskset.py --prg takes it in place of the filler.
- **The boot fills A** (PUAE a1200f1): 22.3 s (read 11.6, unpack 10.9, pack 5.0; the packer 0.96 ms a block); the bank
  CRC-equal to the model (B68C3FFD); the attract runs on it.
- **The unit changes with the code in fast RAM** (BANK_TEST: from the boot, the chain with keep; every fill's chip
  CRC-equal to the model, block counts equal), s: A -> S1 20.1, S1 -> S2 26.1 (a swap), S2 -> S3 15.9, S3 -> S4 16.5,
  S4 -> S5 22.3 (a swap), S5 -> S6 12.7, S6 -> S7 18.3, S7 -> E 11.1, E -> A 24.6 (a swap; the swap times hold the
  harness's 2-s answer). 1.20's chip-RAM times less 15-25 %; 1.19's EST (9.2-16.3 s) still passed, by up to 1.6x
  (deferred 240).
- **load.s** (new): bank_boot (the boot's fill of A; 'LDE!' and red on a failure); ld_change (d0 = the unit):
  interrupts and Paula off, the band and LOADING, ld_find, bk_fill with keep, tl_stop, the band off, 'LDC'+unit and
  the times posted at MAP_STORE_DIR+44, SM_ALL set, CIA-B's ICR and INTREQ cleared, INTENA and SR back. It runs on its
  own 8-KB stack (BA_LSTK): BANK_TEST2 found a caller's stack too small (inside VERTB the planning's 1-KB stack in
  R_VARS, and Shrinkler alone takes 3 KB): the overflow wrote RV_MSP, and the planning's return loaded a garbage SP (a
  Line-F crash after the load). ld_find: DF0, then DF1, by the table's set id and disk number; neither: 'LDW '+disk and
  PLEASE INSERT DISK n, a try every 0.5 s. A read error: 'LDR ' and DISK n READ ERROR, again at the next disk change.
- **The load points in one hook** (ld_scene): main's loop top $000200 (tst.w $17B6(a5) / bne.w $00021A) becomes jsr
  ld_scene / bne.s $00021A (hal_menupatch; ld_scene ends with the same tst.w, and rts keeps the flags). The scene word
  D6 (the listing: $10 stage 1, $20-$22, $30-$31, $40-$41, $50-$52, $60-$61, $70, $100 the ending; 0 the attract, 1 the
  start screen) gives the unit: A, S1-S7 (D6 >> 4), E; any other scene ($300, the test mode) no change. One site for
  the game's start, the stage ends (hal_bq's d0; its ld_next dropped), stage 7's end, the 16 game-over sites and the
  ending's end.
- **The prompts** (decision 75): a band of 60 lines from line $E8 to the window's foot (1 plane, colours $124 / $FFF)
  over the frozen frame. Every frame's copper ends in the idle block (the display list ends with COPJMP2: into a chain,
  whose end jumps there, or into the idle block itself), so the band is written into the idle block after its COP2LCL
  move (52 of COP_MISC's 128 B), from its end back, its first word last; one COP_END removes it. Its bitmap LD_BUF in
  the tile cache (+$7000, 2,880 B); the window shows bytes 0-39 of the 48-byte line (PUAE). The text (an 8x8 font of
  the letters needed) centred; the bar: blocks packed / blocks to pack (the new files' tiles), 22 bytes wide.
- **PUAE runs**: BANK_TEST2 (A -> S2 -> A in the attract, both prompts answered after 2 s; screenshots pt2/lt2): the
  band, LOADING, the bar and both prompts shown, the attract runs on after. The product with a 1P game (pset_g;
  m2play.py's joystick script, P1 then idle; pg/lp3): the game's start loads S1 in 20.1 s over the frozen start screen,
  stage 1 plays; the game over loads A in 13.4 s, the attract runs on.
- **Not done** (part 4, deferred 239, 241, 242): the sound per unit (the playable sound's piece at $1E56C6 lies in S3,
  the bank's; the product builds are silent); a game across the three disks to the ending (the chain proves the fills,
  not the game's use of them: RT_DECMISS after each change, the old unit's sprites until the new scene draws; stage 1's
  frames show a speckled column near the HUD, not yet compared with the playable build); a credit left (START.DAT, no
  swap back); the boot's loading screen; the MAME exactness per stage.

### 1.22 M6-5 part 4: a game across the disks, the tile cache emptied after a load (session 28 continued, 2026-12-12; MEASURED unless marked)

Facts: build/m7/opt/m28/facts.md, part 4.

- **Every unit inside a game** (deferred 241): a measuring option, BANK_SKIP (load.s ld_skip), sends each new game's
  first pass to the first area of the next stage ($20 ... $70) and then to the ending ($100); P1 idle, the game over
  loads A, the next game starts. On the product set (one drive, the prompts answered by a swap): S2 A S3 A S4 A S5 A
  S6 A S7 A E A S1, 15 changes, every prompt answered, twice. A forced end of a play phase is no way through a stage:
  the clear routine (L003076) waits on vblanks for the walk-off that the clear test (L019692: the last wave done, no
  enemy left) sets up, and the game hangs.
- **The garbage tiles after a load**: the sprite tile cache kept its keys while the loader's buffers (tl.s's track
  buffers and file tables, the band's bitmap: MAP_TCACHE's first $7B40 bytes) overwrote its first entries; stage 1's
  speckled column, S2's HUD and the credit line showed their bytes. spr.s's spr_tc_reset (spr_init's tile-cache part)
  now empties the cache at the end of ld_change; the frames are clean. The playable build passes m2play.py's
  self-check after the split.
- **Decode misses** (RT_DECMISS): one in A's start screen at every visit, 46-323 in the S2-S5 games, none in S6 and
  S7's games, 271 and 421 around the S7 and E loads; their tiles and their frames are not known yet (deferred 243).
- **Sound per unit** (deferred 239): stage 1's set fits the vacated chip for A, S1, S7 and E as built (its third
  piece in S3's free tail); S2-S6 fill S3, and an s1-size set there costs the fast bank about 64 KB more:
  FAST_ALLOC 1,007,616 B against about 990 KB free at boot on a1200f1 (EST. from the fast block's address $20E800).
  It does not fit the minimum without one of: the raw buffer (257 KB) in the renderer's chip caches with the largest
  file split (1.19's fallback), smaller per-stage sets, or less sound in S2-S6. The author decides.
- **Not done** (the next session): deferred 243 (the misses), 239's choice and sets, START.DAT; 242 is the author's.

### 1.23 M6-5 part 4, round 2: the raw buffer in chip (decision 76), the decode misses read (session 28 continued, 2026-12-12; MEASURED unless marked)

- **Decision 76 (the author, 2026-12-12)**: the sound's room comes from the raw buffer. A file is unpacked into the
  renderer's chip caches (MAP_TCACHE+$8000 on, dead during a load) instead of 257 KB of fast RAM; diskset.py caps a
  file at 196,608 B raw (only A's group splits: A, A~2). FAST_ALLOC 679,936 B (was 942,080): about 300 KB of the
  minimum's ~990 KB free at boot stays for the fast bank's growth when S2-S6 carry their sound (1.22). ld_change
  now empties both renderer caches after a fill. The chain test: all 10 fills CRC-equal to the model, 11.6-27.4 s
  (about 5 % slower than with the buffer in fast RAM); the game across the disks: every unit, clean frames.
- **The decode misses (deferred 243)**: one real gap (sprite tile $2C on A's start screen is in no unit's set);
  the bulk in the redirected games is stage 1's enemy waves spawned in later stages (the redirect skips the area
  index's reset; EST.); and a few frames after each load draw the frozen frame's old sprites from the new bank as
  transparent tiles. Next: $2C into A's set, a fair stage test (the area index set by the redirect, or a player
  through a stage), and the frozen frame's sprites held or blanked until the new scene draws.

### 1.24 Deferred 243: the players' frames in every stage, decision 77, the 160-KB fast bank (session 29, 2026-12-12; MEASURED unless EST.)
- **Cause** (corrects 1.23's EST.): the redirect sets up each stage right (every area's phase 0 sets $172(a5)); the
  S2-S5 misses are the players' rarer frames (an idle P1 knocked down), which the content logs (one 1P and one 2P
  recording) hold only for the stages where the recorded player was knocked down. A unit set built from recordings
  misses any frame the recordings did not show.
- **Fix**: the six player objects whole in S1-S7 (diskset.py PLAYER_OBJS: frame lists in the program ROM, (code,
  first tile) word pairs; P1 $7F8 / $CD1 / $10FA, P2 $D2 / $2F1 / $5F2; 3,987 tiles) and $2C in A. Closing every
  object a unit touches would add 1,400-2,000 tiles a unit: not done; enemies keep their recorded frames (EST.: a
  rare enemy frame can still miss).
- **Decision 77** (the author): disk 3's sound reserve 12 KB smaller (diskset.py SOUND[3]); fills 94.9 / 94.3 /
  99.6 %; moving S5 to disk 2 overflows disk 2 by 147 blocks. 239's real sets settle whether the room holds.
- **The bank**: S5 and S6 passed the bank (31 / 47 KB over 702,656 B): the fast bank 96 -> 160 KB and BA_NBMAX
  $3000 -> $3800 (load.s's fast block re-laid; m2.py BANK_FAST $6E800; bankfill.py FBANK): FAST_ALLOC 755,712 B,
  about 234 KB of decision 76's room left for the sound (EST.). diskset checks the disks, not the bank:
  build/m7/opt/m29/bfit.py measures each unit's need against the segments.
- **Proof**: chain ok on the new layout (10 of 10 CRC-equal, 11.0-26.9 s); games: S2, S3 0 misses (were 178, 46);
  facts build/m7/opt/m29/facts.md for p10 (S4-S7, E on the 160-KB bank).
- **Left**: misses during a load (S4 -> A, 47, p8: the frozen frame drawn while the bank refills); the frozen
  frame's one frame after a load (23 tiles, +18 vbls; shots whole); the wipe's green fill not checked.

### 1.25 The long check, decision 78, START.DAT as the start-set units (session 29 continued, 2026-12-12; MEASURED unless EST.)
- **Long check** (m29c1, 44 min): accept fast and chip 205 of 205 dumps equal (165 exact against the renderer and
  MAME); the chip build_play failure as before; the scenario / timing / bench SHA-1s differ from the baseline (session
  28's unconditional spr.s split; the author rewrites the baseline or not); bench (PUAE stock a1200, no fast RAM) M7OPT
  15.6 / 15.5 / 8.7 / 8.6 r/s against the stored off 14.6 / 14.6 / 8.3 / 8.2.
- **Decision 78** (the author): the frozen frame after a load is left as it is: the old scene shows whole in shots
  1-48 frames after the A and E loads although misses are counted; the ending's transition (grey from +4 frames, two
  black frames between the wipe's) is compared with MAME later (deferred 245).
- **START.DAT** (1.7's load point "a credit left"): two units, T2 on disk 2 and T3 on disk 3, each the start screen's
  set (full2 frames 34-117) + $2C; a game over or the ending's end with a credit left (A5+$1A4) and the bank's unit
  on disk 2 or 3 loads its disk's start set (2.5-2.7 s, no swap) instead of A (16-24 s with a swap); the swap to
  disk 1 moves to the next game's start (S1). Disk cost 4 blocks (the start screen's tiles are on disks 2-3 with
  the player objects); the 5,145-B filler gone. Chain: 12 of 12 CRC-equal; the game: T3 after the ending (no swap,
  0 misses). Not seen: the start screen drawn from a start set (the next game started 134 frames after scene 0, from
  the ending's redirected path); T2 in a game; the start screen's timeout with a credit left (EST.: the start screen
  waits; if it returned to the attract, the attract would draw from the start set).

### 1.26 Deferred 246 fixed (the bank's tile bytes), a crash after S7's load, the sound per unit costed (session 30, 2026-12-12; MEASURED unless EST.)
- **246**: diskset.py wrote 128-B chunky tiles (store format 1); gfx_decode reads format 2 (BLOCK_TAB's plane bit pairs).
  tile_bytes now returns stores.block_bytes. Shots: odd-even column difference 6-17 (session 29: 36-69; MAME 8.0). The chain
  12 of 12 CRC-equal. Disk 3 overflows by 4 blocks with the new bytes (Shrinkler packs them worse): the measuring sets cut
  disk 3's sound filler by 4,096 B (build/m7/opt/m30/ds30.py); the real cut is the author's (deferred 248).
- **New (deferred 247)**: on the fixed set the game stops 1 frame after S7's load (a solid red screen, main's loop dead),
  with 3 or 6 credits; session 29's set went on to E. S7's unpack 21.6 s against 15.9 s. Not diagnosed.
- **START.DAT's checks**: not reached (the games stop at S7); no game over in S2-S6 loaded T2 with --credits 6;
  the trace's credit read was wrong (facts: build/m7/opt/m30/facts.md); the 134-frame start after the ending: not read.
- **239 (EST.)**: per-unit sets at the playable's quality need at most +41 KB of chip over s1_fast (S2): inside the fast
  room. The disks: each sound item once per disk, Shrinkler 0.751: about 216 / 262 / 225 KB packed against the reserves
  321 / 250 / 209 KB: disks 2 and 3 about 12 and 16 KB short; one blob per unit does not fit. Needs a shared sound file
  layout (as gm8) and the author's choice for disks 2-3 (lower phrase rates, fewer phrases, or more room).
- **247 (session 30 continued)**: the crash was an illegal instruction in garbage after S7's load; the two packed
  buffers held 52 KB while the largest packed file is 60,200 B (the overrun existed in session 29 too). The buffers are
  60 KB, the fast block 16 KB larger (BANK_FAST $72800; about 218 KB of the sound's room left, EST.), diskset.py
  PKMAX checks every file. MEASURED: the game ran on to E (units [2, 0, 3, 0, 4, 0, 5, 0, 6, 0, 7, 0, 8, 10]), the chain CRC-equal.
- **The scenario SHA-1 baseline** rewritten (the author, session 30; old file kept beside it).
- **Decision 79** (the author, 2026-12-12): disk 3's sound reserve 4 KB smaller (diskset.py SOUND[3]) for the
  block-form tiles (deferred 248). No sound is cut by it: the reserve is filler until 239's files; 239's room on disk 3 is
  about 20 KB short (EST.): delta-packed samples, trimmed tails or graphics bytes first; rates or phrases only by the author.
- **START.DAT's checks (session 30 part 3)**: with A5 read right (ST_FBASE + $15800), every game over is back in the
  attract with 0 credits before scene 0 (hal.s 9.4 clears them when the game ends): T2 never loads, T3 only after the
  ending, where the menu holds N credits and state 3 ('starting') and a new game starts by itself (EST.). Deferred 249.
- **Decision 80** (the author, 2026-12-12, after session 30): every game end (the ending, a game over with credits left after no continue, the quit key) goes back to the attract; the next game starts with the credits set by the options. Game overs and quits already do (hal.s 9.4 clears, 9.2 writes N at the start); the ending does not (the menu in state 3 starts a new game by itself: to fix). START.DAT (T2, T3) loses its use: drop it (ld_scene's credit branch, diskset's units, the chain's records); the ending then loads A from disk 1 (one swap, L2).
- **Decision 80 built** (session 30 part 4): START.DAT (T2, T3) dropped (load.s ld_scene: scenes 0-1 load A; the
  unit lists of load.s, m2.py, diskset.py). The HAL needs no change: a real ending clears the credits when the players
  leave ($1A9 falls during the ending in MAME's full2) and goes to the attract (EST.: no PUAE game reaches a real ending);
  the redirect's new game after the ending is the measuring build's. chain 10 of 10 CRC-equal; game units [2, 0, 3, 0, 4, 0, 5, 0, 6, 0, 7, 0, 8, 0, 1], crash none, after E: ['LDW1', 'LDC\x00', 'LDC\x01']; free KB per disk ['43.0', '53.5', '8.5']; long check m30c2: 9 steps, non-zero: accept_chip rc 1; 86 jobs finished; unexpected exit codes: none; total: 205 of 205 dumps equal; 86 jobs finished; unexpected exit codes: {'build_play': '1'}; total: 205 of 205 dumps equal
- **Decision 81** (the author, 2026-12-12): disk 3's sound reserve +6.5 KB, the room T3 left (diskset.py SOUND[3]:
  216,120 B; disk 3 2.5 KB free; the chain 10 of 10 CRC-equal).
- **239 stage 1** (MEASURED, build/m7/opt/m30/snd32.py: real setbuild blobs per unit at s1_fast's quality, Shrinkler): one file per unit is over on every disk (393 / 417 / 300 KB against 321 / 250 / 216 KB); the units' sets packed as one stream per disk (EST. of a shared-item layout) 225 / 238 / 217 KB plain, 207 / 221 / 204 KB with byte deltas (-6 to -8 %): margins +114 / +29 / +12 KB, but S4 and S7 are not in them: their sets cannot be built (song $0E needs instrument 47 at octaves 9 and 10; the set's instrument map holds one octave each). Next: the map for two octaves, then a shared sound-file layout with delta coding, disk 3 measured with S7.
- **245**: the grey after the E load matches MAME; the wipe and the black frames are the redirect's (build/m7/opt/m30/e245.png).
- **Long check** after 247's fix and decision 79: long check m30c1: 9 steps, accept_chip rc 1 only (the chip build_play failure as in session 29; accept fast and chip 205 of 205 dumps equal; scen_sha ok on the new baseline).
- **245**: MAME's frames of full2's stage 7 -> ending taken (build/m7/opt/m30/mame_end); the compare waits.
- **239 stage 1b** (MEASURED, build/m7/opt/m30/snd33.py): setbuild.py gives an instrument used at an octave >= OCT
  beside other octaves an alias id per extra octave (realias() rewrites the streams' NOTE bytes; byte-equal for sets
  without one): S4 and S7 build. Packed per unit: A 185,255; S1 207,773; S2 211,586; S3 205,487; S4 176,089; S5 180,506;
  S6 94,395; S7 71,440; E 25,105 B. One stream per disk, delta-coded (EST. of sharing): disk 3 18.5 KB over its reserve.
- **Decision 82** (the author, 2026-12-12): the ending (E) moves to disk 1: no sound cut; the swap count unchanged (on one
  drive 'insert disk 1' comes before the ending, none after it).
- **239 stage 2 built** (tools/sound/sndlay.py, units.json; diskset.py): the real sound files replace the reserves. Per
  disk the units' set items (streams, samples, phrases) are kept once, grouped by the units using them, the PCM
  byte-delta coded, cut at 64 KB raw (SI_<units>_<n>); per unit SND_<u>.DAT holds its tables (entries carry item
  numbers) and its item list (file id, offset, bytes, delta flag). sndlay.join(), the loader's model, rebuilds every
  unit's blob byte for byte in every build. MEASURED (pset_c15): sound packed 207,673 / 245,268 / 206,623 B, 9 / 11 / 10
  files (largest 48 KB); disks 1598 / 1654 / 1654 blocks: free 81 / 53 / 53 KB; diskset verify ok; bfit fits. Left:
  the runtime (the loader joins a unit's set into the sound area, the player restarts per unit; m2's product sound).
- **244 stage 1 built** (the file cache): the bootblock (diskset -DFAST_CACHE) takes the largest fast block left less
  64 KB (BOOT_CBASE $170 / CSIZE $174); hal.s fast_boot keeps them in ca_bt (the image unpacks over $170: run 6's cache
  never started); load.s ca_init takes the block inside one exec fast range; ca_file serves bank reads from it and
  keeps each file that fits; ca_mark flags a unit whole when no file was refused; ld_change skips the disk for a whole
  unit. MEASURED (run 7, pset_c13): a1200f (8 MB): the chain 10 of 10 CRC-equal, the final A read 0.02 s (10.04 s
  before); the game 3 prompts (14 before), each A after a stage 0.01 s read. a1200f1 (1 MB): a 154 KB block, 13 files,
  one refused (no unit whole): 14 prompts as before, the A reads about 1.0 s (5-10 s before). One S4 read counted
  1,081 s on a1200f (a negative TOD difference wrapped; its s_all 15.3 s; not seen in run 8): cause not found.
  Run 8 (with 239 stage 2 and decision 82, pset_c15): the chain 10 of 10 CRC-equal on both models; swaps: disk 2 at S2,
  disk 3 at S5, disk 1 at E, none after it; a1200f the final A 0.02 s. The working tree's payloads and ADFs byte-equal
  to the tested ones (run 9).
- **Long check** m30c3 (before 244's fix): accept_chip rc 1 only (build_play), 205 of 205 dumps equal, scen_sha ok.

### 1.27 Deferred 239's runtime: the sound per unit plays; 244 on the 68060 (session 30 part 7, 2026-12-12; MEASURED unless EST.)

- **The sound area** (bank builds; tools/build/bankfill.py snd_pieces()): three chip pieces the bank leaves: P0 $100840
  63,424 B (SND_SET, the tables first), P1 $1BB000 84,992 B (to 1 KB under the boot stack $1D0000), P2 S3's top
  SND_TOP = $22000 B (S3's bank segment 36,864 B now; $21000 is the smallest top that holds every unit's set, MEASURED
  with sndlay.place()). The fast bank grows by SND_TOP (BA_FBSZ = $28000 + SND_TOP); m2.py --bank checks BANK_FAST
  ($95400) = $72800 + SND_TOP + $C00 and defines SND_SET, SND_TOP and SN_U_<u> (the SND_<u>.DAT file ids).
- **sn_load** (src/hal/load.s): after a unit's bank fill, SND_<u>.DAT is read (bk_get, so the file cache serves it) to
  LD_RAW, its tables copied to SND_SET, then per item file (bk_get to LD_RAW + $4000) each item copied or summed back from
  its byte deltas to its destination. bank_boot loads A's set on ld_change's stack (BA_LSTK); ld_change calls it after
  bk_fill and snd_reset after the load (Paula was stopped at the load's start; the player restarts on the unit's set).
  hal.s's snd_load (M5's one set) is not built in bank builds. The loader's model is sndlay.join(): lt9.py compares the
  whole sound area with it after every load.
- **The player's state** (SND_PSZ $BB4 B) moved into the bank area (BA_PST, after ld_change's stack; BA_END = BA_PST +
  $C00): at the resident HAL's end only $2B8 bytes are free before PFDATA (fast block + $10000); run 10's games hung
  after S2's load with the state written over the playfield data (p239s).
- **244 on the 68060**: PUAE a1200_060 (128 MB Zorro III at $40000000, like the TF1260) gave the cache a block above
  16 MB, which ca_init refused (a 24-bit check); the check is removed (p244b): exec's fast ranges decide alone. MEASURED:
  every A after a game over read in 0.02 s on the 060.
- **Run 13** (pset_c22 / g23 / p24; build/m7/opt/m30): the chain (lt9.py, BANK_TEST) 10 of 10 CRC-equal and the sound area
  equal to the model at every load and after the chain, on a1200f1 and a1200_060. The game (BANK_SKIP, P1 idle: S2 ... S7,
  E, an A after each) without a crash on a1200f1 (1 MB), a1200f (8 MB) and a1200_060. Load times (s_all, s; the f1
  before = run 8, sound files on the disks but not loaded):

| load | a1200f1 before | a1200f1 now | a1200f now | a1200_060 now |
|---|---|---|---|---|
| chain: boot A / S1 / S2 | 21.8 / 22.7 / 26.6 | 41.0 / 43.8 / 49.0 | - | 27.6 / 21.7 / 32.3 |
| chain: S3-S7 | 12.1-23.2 | 22.2-41.5 | - | 9.9-25.7 |
| chain: E / the last A | 13.9 / 16.7 | 17.1 / 39.0 | - | 10.4 / 11.3 |
| game: a stage | 35.7-47.1 | 43.9-66.4 | 31.5-63.0 | 16.5-43.8 |
| game: E | 11.6 | 14.9 | 18.7 | 13.7 |
| game: the A after a game over | 14.0-17.0 | 36.3-39.6 | 17.7-27.0 | 7.5-12.0 |

  On the minimum the A after a game over reads 14.2-19.1 s (1.5 s before: the 154 KB cache no longer keeps A's files
  whole beside the sound files, EST.) and unpacks 14.8-21.1 s (10.4 before). The sound costs about 9 s of reading and
  about 10 s of unpacking and copying a unit, not overlapped with the bank's work (deferred 240: the author's call).
- **WAVs** (lp8w.py, a1200f1, 30 s after each load; build/m7/opt/m30/gw1f/lp, the game's output): peaks boot A 6,070,
  the stages 11,560-12,636, E 2,962. Every A after a game over is one constant level for 30 s (no sound). EST. cause:
  A's set is stage 1's (as in M5's playable); setbuild maps the attract's demo songs of stages 2-7 to silence, and the
  boot's window holds the title and stage 1's demo only. Deferred 251.
- **Run 14**: the working tree (p239r, p239s, p244b applied) builds payloads and sets byte-equal to run 13's (payload.bin
  and the three ADFs of each of the chain, game and plain product sets).
- **The real TF1260** (corrected in 1.28): the delivered payload holds $00xxxxxx addresses; the $20xxxxxx of
  payload.lst are m2.py's assembly A (fast_link moves every field back), so no 24-bit mirroring is involved.

### 1.28 The loader after the author's hw11 run: the TOD reads, retries, the error and crash screens (session 30 part 8, 2026-12-12; MEASURED unless EST.)

- **The report** (the author, hw11 on the A1200 with the TF1260): red screens at boot only, at the same 2-3 places (for
  example after the first unpack), on five floppies that Greaseweazle and Amiga Test Kit read clean on that machine.
  hw11's red sources: bank_boot's .fail (a read error, no retry), hal_exc (an exception), the bootblock's bootfail
  (boot.s: its chip AllocMem or its DoIO; no text).
- **The cause** (MEASURED in PUAE; on the board EST., the author's hw12 run decides): the bank build's waits (tl.s
  tl_lines with TL_YIELD, since M6-5's overlap) count CIA-B's TOD lines as (now - start) & $FFFFFF. A TOD read at a
  carry can come out low: in PUAE at the low byte's carry the middle byte reads not yet incremented (256 lines low;
  TL_TODLOG's log of the 060 chain: 1,374 rejected read pairs, every logged one at low byte $FF / $00); the real
  8520's TODMED counter reads $1000 low for a couple of cycles at a carry out of its low nibble (PUAE cia.c
  emulates it for the alarm only: '.. 2E 2F 20 30 ..'). One such read makes the count huge and the wait ends at
  once when it spans such a carry and a read meets it: in PUAE the low byte's carry, every 256 lines (a step's 3 ms,
  the head's 15 ms settle, a direction change, the DSKBLK polls; a longer wait only in its first 256 lines); on the
  8520 the TODMED carry, every 4,096 lines (the motor's 500 ms DSKRDY wait, 7,812 lines, always meets one in its
  first 4,096 lines, where a read 4,096 lines low ends it). The head is then
  stepped too fast or read before it settles: failed tries, then TE_READ, then hw11's red. A 68060 polls the TOD fast enough to meet the window often.
  The bench loader (src/bench/mfm.s), clean on this TF1260, counts beam lines (VHPOSR). Seen in PUAE's a1200_060
  model as ld_test's 1 s after E's load ending in the frame it began (lt9t.py traces ct6t, ct6u: E's 'LDC' and A's
  fill start in one frame; the pre-fix set c22, ct6v: 51 frames apart): the chain's E record was missed (ct6g, ct6h,
  ct6i).
- **The fix, pldr3.py** (tl.s, bank.s; bank builds only, the playable's beam waits unchanged): tl_tod reads the TOD
  twice until the second read is 0 .. TL_TODJ-1 (16) lines after the first; tl_lines takes a count before its start
  as not elapsed; bk_tod is tl_tod. TL_TODLOG (a test build) logs each rejected pair at chip $083DFC (lt9t.py writes
  todl.json).
- **Retries, pldr.py + pldr2.py** (load.s, tl.s, hal.s, m2.py): TL_TRIES 5 -> 12, track 0 found again before every
  4th try (was: before the last); ca_file reads a failed file again twice with its decoded track dropped (not on no
  disk, a changed disk, not mounted); bank_boot and ld_change try a failed load again at once LD_AUTO = 3 times, 1 s
  apart with the motor off, then wait for a disk change (bank_boot: ld_wchg, the disk out and in; another disk in
  DF0: PLEASE INSERT DISK 1). Session 38 (decision 139): a missing disk's codes (3, 8, 9: ld_out) skip the read-error
  text and the tries: the boot takes the wrong disk's path, a unit change shows PLEASE INSERT DISK n at once.
- **The screens**: the boot's own (er_on: the band's buffer alone by its own copper list LD_COP = LD_BUF + 2,880,
  COLOR00 $0124, LOADING and the bar; er_off before r_init); a retry shows LOADING again with the bar emptied, the
  code line kept. A failure: DISK n READ ERROR and the code line `E<4> F<8> T<2> N<2> S<3> D<3>` (er_load, hex): E the
  code (TE_*: 1 no DSKBLK, 2 a sector bad after all tries, 3 no disk, 4 no track 0, 5 the file table, 6 a range, 7 a
  file's sum, 8 the disk changed, 9 not mounted, 10 no such file; BKE_* 32-34 the bank), F the file id, T the last
  failed track, N the failed tries of the last read, S / D the sectors seen / decoded in the last logged try
  (tl_flog). hal_exc in a bank build: the crash screen on red (er_crash: TRAP vv PC pppppppp, SR ssss A aaaaaaaa Ff,
  SP ssssssss A0 aaaaaaaa). A plain red without text: the bootblock, or bank_boot's no fast block.
- **Proved** (PUAE a1200f1, the boot shots build/m7/opt/m30/bs28-bs36): LD_EFAULT=2: E0002 F00000000 TFF N00, the
  retry, the boot completes; ER_TEST: TRAP 04 PC 002142CE ...; LOADING with the bar; LOADING again after a retry.
- **The game build's overflow**: BANK_SKIP + GFX_MISSLOG passed the HAL region by 416 B after pldr (vasm error 46 at
  m2_gap_end); the run scripts checked only that payload.bin existed, so a stale payload booted and stopped at frame
  0 (CHK, PC $4A; runs 17-18's g32, g39). gfx.s GFX_MLN 340 -> 240 (measuring only; lp8.py LP_MLN); from run 19 the
  scripts check m2's exit code.
- **Limits now**: the HAL region 1,716 B free in the product (136 B in the game build); the relocation table 698 of
  704 B (new HAL data pc-relative); ld_change's bra.s .try 4 bytes of reach; disk 1 74.5 KB free.
- **The hazard study** (four read-only lenses over hw11's boot path, about 30M tokens read): the memory map, the
  trackloader and the overlap, the 68060's caches and instructions: nothing that acts differently on the TF1260 than
  in PUAE; the boot-sequence lens, stopped at 12.6M, was reading PUAE's TOD code and the bench loader's waits (the
  same lead). The bootblock's bootfail is a third plain red (boot.s 259-264).
- **Runs** (build/m7/opt/m30; chains lt9.py / lt9t.py, games lp8.py, the plain product lp8x.py):

| run | set | model | result |
|---|---|---|---|
| 17 | c31 chain (pldr) | a1200f1 | 10 of 10 CRC- and sound-equal (ct1g) |
| 17, 18 | c31, c38 chains (pldr, pldr2) | a1200_060 | 9 records, E missed, the last A's CRC false, deterministic (ct6g, ct6h, ct6i): the early wait |
| 18 | c38 chain | a1200f1 | 10 of 10 (ct1i) |
| 17, 18 | g32, g39 games | a1200f1 | not built (the HAL region's overflow): a stale payload (gm1g; gm1i stopped) |
| 18 | p37 plain | a1200_060 | units [1, 0, 1, 0], 16 decode misses, no crash: as before (sm6i) |
| 19 | g40 game (GFX_MLN 240) | a1200f1 | ok: S2 ... S7, E with an A after each, 1,024 misses (gm1f 1,028), no crash (gm1j) |
| 20 | c42 chain (pldr3, TL_TODLOG) | a1200_060 | ok, 10 of 10, E at frame 9,920, the wait after E 51 frames; 1,374 rejected TOD pairs (ct6k) |
| 20 | c42 chain | a1200f1 | ok, 10 of 10, every load within 0.7 s of ct1i; 2,070 rejected pairs (ct1k) |
| 20 | g43 game | a1200f1 | ok: the same units, 1,011 misses, no crash (gm1k) |
| 20 | p41 plain (hw12's disks) | a1200f1, a1200_060 | as runs 15 and 18: the same units and misses, no crash, the same sound (sm1k, sm6k) |

- **Long check m30c6** (build/m7/opt/lead/chk.sh on the final tree): every step rc 0 but accept_chip's known rc 1
  (build_play); 205 of 205 dumps equal in both profiles, 165 of 165 exact against MAME; the scenario SHA-1s ok; the
  working tree unchanged during the check.
- **The attract after a game over** (deferred 251; run 15, lp8x.py with 9,000-frame WAVs, pset_p27): silent for its
  first 30 s, then the attract's sound as at the boot (peak-to-peak 21,252 at 30-40 s, about 4,800 after; the boot's
  A 8,720-12,099 in its first 30 s); on the 060 the same 30 s, then 21,251, then 1,183 to the window's end. Left
  alone the attract never loads a unit nor prompts (att1: its cycle about 110 s: the ranking, the title, the intro
  comics, the bios, the how-to, the FBI screen; 91 s in MAME).

### 1.29 The author's hw12 game: ten findings, the fonts and whole objects in every stage, the bar (session 30 part 9, 2026-12-12; MEASURED unless EST.)

- **The report** (the author, 2026-12-12, a 1P game on the A1200 with the TF1260 to the last level; photos in
  rec/hw/2026-12-12a): loading times acceptable on the TF1260 (252); OPTIONS' heading without letters and a bonus
  tally without digits, a held steel bar gone while it swung (253); the lifts awfully slow (255); the bar's end chips
  never filled (259); tunes without most of their lead (254); level 4's harbour drifting sideways (256); a dropped
  knife in dark colours (257); a freeze after 3-4 grabs on the restaurant's hammer enemy (258, game-breaking). The
  author's wider point: level 1 was the wrong benchmark, later levels are more crowded and slower.
- **Decode misses** (what they are): a unit holds only the tiles one recorded MAME game showed (build/full2 1P, duo1
  2P); a tile outside the set is drawn empty and counted (RT_DECMISS). The game's text routine $4170 draws sprite tile
  base - $20 + the character (ROM word $3000A + the font id: base $0E small, $4E large; 'A' large = $6F), so a letter
  the recording never printed in that unit was a miss.
- **253's fix** (diskset.py): both fonts' 128 tiles ($0E-$8D) in every unit; S1-S7 closed over the sprite objects
  they touch (objects(): the ROM's frame lists as tile runs, m29/objs.py's scan; one frame seen = the whole object).
  Blocks: A 5223, S1 8429, S2 11163, S3 12477, S4 12008, S5 13096, S6 13468, S7 9472, E 3279 (BA_NBMAX 14,336).
  S5 / S6 passed the 160-KB fast bank by 12.7 / 25.6 KB (bfit, run 21): the fast bank 192 KB (load.s BA_FBSZ
  $30000 + SND_TOP, bankfill.py FBANK, m2.py BANK_FAST $9D400; FAST_ALLOC 947,200 B on the minimum's ~990 KB free: 788,480 here first was wrong, corrected in 1.30).
  Disks 54.5 / 30.5 / 32.0 KB free.
- **259's fix** (load.s ld_bclr): the frame around the fill's bytes 1 .. LD_BW-2, its sides one pixel outside.
- **Run 22** (PUAE; p45 plain, c46 BANK_TEST + TL_TODLOG, g47 BANK_SKIP + GFX_MISSLOG; bfit passes on all three;
  HAL 1,716 / 1,608 / 136 B free): the chains 10 of 10 on a1200_060 (ct6m) and a1200f1 (ct1m), CRC-equal, load times
  within 3 s of run 20's (S1 +1.1 s / +2.8 s); OPTIONS whole and the bar full from end to end (op1m, a1200f1); the
  game through S2-S7 and E with an A after each, no crash, 1,028 misses (gm1k 1,011, gm1j 1,024: this redirected game
  cannot show the fix, its misses are stage 1's waves spawned in later stages, 1.23); the plain product as before
  (sm6m / sm1m: 16 / 8 misses, no crash; S1 23.4 s / 48.1 s).
- **NOT proven**: the steel bar (fixed only if its swing frames share an object with frames the recording showed in
  that stage; fallback: the weapon objects whole in every stage, sized first); a fair stage test still needs a player
  through a stage (241).
- **Found, open**: 254 (the engine pins the automatic ident's LEAD; songs 06 0A 0E 0B 0C 0F 10 11 never picked by
  ear; 0E's LEAD L4 at 398 Hz while L3 at 1,142 Hz has no role; build/m5/wav/ident2 for the author's ear); 255 (no
  vertical scroll mode: every vertical step of the lifts redraws the buffer, blitter-bound, so the 68060 does not
  help; M2's model 8.6 / 6.9 r/s; C8V never built; a per-stage measuring run first); 256-258 need MAME comparisons or
  a reproduction.
- Delivered: build/m7/hw13 (mug_s30_fix_d1-d3.adf, all three changed; RUN_SHEET.md, hw13.txt, sha1.txt, two FS-UAE
  configs).

### 1.30 The lifts' lift mode, tile cache and cell skip; the lead idents on disk; hw14, hw15 (session 30 part 9, 2026-12-13; MEASURED unless EST.)

- **The lifts (deferred 255)**, per area in the game (lpa.py, LD_AREAS): $21 4.4 r/s on the 68060 model and 2.4 on
  1 MB, $30 6.9 / 4.8, against 25-49 elsewhere. Every cell compose decoded 3 tiles, and in a lift every cell's key
  changes on every BG step. Built and proven in pftest (0 bad frames): a lift mode in pf.s (FG scroll and BG X
  unchanged, only BG Y moved: the clean background on the FG's grid, only the cells the BG shows through
  recomposed, 208 of 336) and a decoded-tile cache (pf_decode: 256 TEs, direct-mapped, 41,984 B in fast RAM after the
  bank area; a TE is a pure function of tile and flips, absent tiles are not cached). In the game: $21 9.4 / 5.5 r/s,
  $30 10.9 / 7.3; other areas unchanged. The rest is the chip side (about 0.31 ms a cell on the 68060); 42-44 % of the
  recomposed cells keep their pixels on a step (MAME's capture). Options (c) / (d) with EST. in deferred 255.
- **Fast RAM**: FAST_ALLOC 947,200 -> 989,184 B (966 KB; m2.py PF_TEC with --bank 1; diskset.py's bootblock reads
  it: a first build had the bootblock without the cache, found in review and fixed). PUAE's 1 MB model boots and
  plays; about 24 KB of its ~990 KB free stay unused (EST.). The file cache on 1 MB had no room before either (the
  chain's load times as run 22).
- **The lead idents (deferred 254)**: 0b, 0c, 0e by the author's ear, pack.py LEADMIN; S4, S5, S7's sound changed.
- **Run 23 / hw14**: p48 / c49 / g50 (HAL 1,148 / 1,040 / 168 B free; gfx.s GFX_MLN 140), bfit ok, chains 10 of 10
  on both models (chip and sound equal), the game through every stage on 1 MB, OPTIONS whole. Delivered build/m7/hw14.
- **(c), the unchanged-cell skip (the author: "do (c) and (d) now")**: a recomposed cell is compared long by long with
  the entry its clean cell shows as it is written; all equal: no cell blit, no copy (PFS_SKIP). pftest PASS with and
  without the tile cache (0 bad frames). In the game $21 9.9 / 5.7 r/s, $30 12.2 / 7.4 (+2-12 %, not the EST. +20 %: a
  lift render takes 5 frames, the BG moves about 15 px between renders and fewer cells keep their pixels).
- **(d), the CPU write path: designed, not built.** The 68060's chip RAM is cache-inhibited and precise, a CPU chip word
  write costs 2-4 CCK against the blitter's 2 a copied word, and a render's planning and its blit chain do not overlap
  (R_EARLY), so moving chip work to the CPU cannot shorten the period (EST. +1 % at best). Further gains need the two
  to overlap (a scheduler change): the author's word on hw15's lifts decides it.
- **Run 24 / hw15**: p51 / c52 / g53 (868 / 760 / 128 B free; GFX_MLN 100), the checks as run 23, all clean.
  Delivered build/m7/hw15 (disk 1 changed only).
- **Run E (a timing oracle: lift steps without their blits)**: $21 14.8 r/s on the 68060 model, 7.3 on 1 MB; $30 14.6 /
  8.4. The blit chain is about a third of a lift render on the 68060 (a quarter on 1 MB), the CPU side two thirds:
  overlapping planning with the chain is capped at about +50 % / +29 %; the CPU compose is the larger lever.
- **Long check m30c8** (the tree as hw15): 205 of 205 dumps equal, 165 of 165 MAME-exact in both profiles. The bench
  build (BENCH=1) overflowed by about 96 B: pf.s now leaves (c) out of BENCH builds (level 1 has no lifts); every
  non-BENCH build byte-equal before and after, the bench's r/s as m30c7.
- **Run F (the CPU side of a lift step)**, ms per $21 render on the 68060 | 1 MB: the blits 33 | 40, the chip writes
  and (c)'s compare 8 | 8, the merge 5 | 15, the per-cell work around the merge (key and hash lookups, TE cache misses
  and their decodes, the records) 25 | 83, the rest of the render 28.5 | 30.8. The per-cell work is the lever (not yet
  split: deferred 255's run G).
- **Run G**: of that per-cell work, the TE cache's misses cost 10 | 11 ms, (c)'s shown-entry lookup 1.5 | 10 ms,
  the rest 14 | 59 ms spread over the cache bookkeeping (no single hotspot). Options A-D with EST. in deferred 255.

### 1.31 The lifts' second round: A, B, C; hw16 (session 30 part 9, 2026-12-13; MEASURED unless EST.)

- **A** (the shown entry per clean cell, PFD_SHI, checked by the entry's serial; the cell cache's hash 512 buckets):
  $21 on 1 MB 176.7 -> 173.0 ms a render. **B** (the TE cache's size per machine: 2,048 / 1,024 / 512 sets from the
  FAST_CACHE block when the rest still holds the disk set (CA_SET 2,400 KB), else 256 in the fixed area; the flips in
  the set index's top bits above 512 sets): $21 on the 68060 model 100.6 -> 83.1 ms; the 1 MB minimum unchanged by
  design (FAST_ALLOC 989,184 as before). **C**: b0 / b1 (pf_decode without movem; an unchanged FG cell skips the
  opacity loop) kept; the lift path (no cell-cache bookkeeping in a lift step) made $21 slower (82 -> 93.5 ms on the
  68060: the glass lift's building repeats, the cache hits) and the memo gained nothing: both opt-in (L7LP, L7MEMO).
- pftest PASS (0 bad frames) with 256 and 1,024 TE sets, without the cache and with the lift path forced; the bench
  symbol PF_NOC (pftest's own BENCH = 1 had switched (c) off in pftest after the hw15 bench fix).
- **hw16** (run 25 clean, the game on the 68060 model too): $21 12.2 r/s on the 68060 model (hw12 4.4), 5.8 on 1 MB
  (2.4); $30 12.8 (6.9), 7.7 (4.8). Outside the lifts lpa.py's per-area means vary +-20-30 % with the bot's play.
- Left: D (planning overlapping the blit chain, the scheduler; up to -33 / -40 ms a lift render, EST. 10-20M); the
  1 MB minimum's lifts stay near 6-8 r/s without it (its per-cell work is spread over the cache bookkeeping).

### 1.32 The author's decisions after hw17: R3c out, song 09, the map load, kept units (session 31, 2026-12-14; MEASURED unless EST.)

- **Decision 83** (the author, 2026-12-14, after hw17): the colour rule R3c (PAL_R3C, deferred 257) OUT of the product:
  on the 68060 most street levels slowed when pick-ups landed ("If that's the price of right outline colours, I'm not
  paying it"). hw17b (build/m7/hw17b) = hw17 without PAL_R3C; deferred 257 open again.
- **Decision 84** (the author, 2026-12-14): song 09's lead is all5mid: L1 L4 L5 L3 L6 as one lead in that order, bass
  L2, percussion L7 (tools/sound/mix_author.json "ident"; host model 17.1 % of the lead lost plain, 40.1 % storm,
  against 22.3 / 40.7 % before). Built: 09's stream roles rewritten (build/m7/opt/m30/snd31/roles.py); the 68k player
  equals pack.py (game_s33: cmpplay ok music-only and with effects).
- **Decision 85** (the author, 2026-12-14): the load over the frozen map at a map end ("exactly what I was asking
  for"). Built ON by default (load.s, hal.s; --define LD_MAPOFF = the old flow): 184 VERTB = 3.68 s saved per map end
  (18.4 s a game), loads no slower; the chain on a1200f1 and a1200_060 and four game jobs clean.
- **Decision 86** (the author, 2026-12-14): kept units in the fast RAM beyond the minimum: WHOLE units (the bank and
  the sound); no preload at boot: the sound test's songs appear as their stages are reached. Built under KEEP_UNITS
  (load.s + hal.s KA_SNDT; deferred 244's stage 2), OFF by default until the author's hw18 test (deferred 260).

### 1.33 hw18's results: the map plays out before the load, the author's decisions 87-90 (session 32, 2026-12-15; MEASURED unless EST.)

- **hw18** (the author, the A1200 with the TF1260, rec/hw/2026-12-15a/hw18.txt): ok B1 (boot), K1 (kept stage 1 at
  once; the seconds left blank), K4 (the sound test's kept songs), S9 (song 09), D1 (the lifts faster with D); no M1
  (the load cuts the map's jingle), H1 (level 4's water moves only now and then), X1 (a player scrambled in level
  4's hole): deferred 270, 271, 272.
- **Decision 87** (the author, 2026-12-15): the map sequence plays out, or the player cuts it (the arcade's held
  button), THEN the load and unpack over the frozen map, THEN the diamond wipe; the same at a game's start. It
  replaces decision 85's early load (3.68 s a map end given back).
- **Decision 88**: level 4's hole (272): a PUAE reproduction. **Decision 89**: level 4's water and parallax (271):
  the content measurement first (m2-design 3.6, 13.1-F), the mode's build decided after it. **Decision 90**: D
  (M7O_C1=5, deferred 261) ON by default in the product.
- **Cause of M1** (READ): ld_map changed the unit at the map's 4th marker pass (LD_MPK) and cleared the map timer
  $1D4(a5), so the map's rest and its jingle (song 04) were skipped, kept unit or not. The map needs no load: every
  stage's set holds the route map (g1) and unit A too (build/m7/opt/m32/amap.py: 266 tilemap tiles = 253 canonical,
  9 sprite tiles, 0 not in A); song 04 is in A's and S1-S6's sound sets.
- **Built** (load.s; build/m7/opt/m32/patch_m1.py, the file before: m32/load.s.pre_m1): ld_map changes the unit only
  when the timer reaches 0 (its 50 passes, or the arcade's own skip: a held button halves it each pass, $002DAE);
  ld_mdef also defers A -> S1. --define LD_MAPEARLY = decision 85's flow; --define LD_MAPOFF unchanged (the four
  payload md5s equal before and after the edit). No disk, bank or sound room; resident free p 528, t 464, c 420,
  g 28 B (m32/s3_on).
- **Proof** (m32/m1.sh, mapch32.py, rd1.py -> m1_result.txt, m1_shots.png; sets s3_mc = LD_MAPCH, s3_on = the
  default): the map chain on a1200f1 and a1200_060, twice each: units 1-7, no crash record, no load error. VERTBs
  per map end 495 249 582 434 317 (f1) and 479 248 579 429 316 (060): the old flow's whole map (gmap mc2_t1: 494
  249 583 433 317; decision 85's: 310 65 399 251 133). The load starts 184-204 frames after a stage's end (before:
  about 10); 6 -> 7 unchanged (114, no map). A game's start: with the start script's button held, the S1 load starts
  492 / 502 frames after the first start press (the map cut after about 45 frames, the arcade's 12 halving passes;
  before: 452, at the join screen); with the button released before the start 652 / 648 (the map's 200 frames). No
  decode miss before S7's load (48 there: the frozen frame's known ones, deferred 243). Shots: the map whole from
  A's bank, LOADING and PLEASE INSERT DISK 2 over the frozen map. Game jobs (s3_on's g, lp8s.py prod): a1200f1
  109,100 frames (run26c gm1p 109,100), a1200_060 87,800 (gm6p 87,810), every unit through E, no crash record.
- **Not run**: the long check (chk.sh), left for session 33 with D's default (one check for both); hw19 (M1 + D)
  after it. H1's and X1's figures and options: deferred 271, 272.

### 1.34 Session 32's nine-hour run: D on by default, hw19, the rats and the jet, stage 4's layers (2026-12-15; MEASURED unless EST.)

- **Decisions 91-92 (the author, 2026-12-15).** 91: kept stages (KEEP_UNITS) on by default if deferred 264's case passes. 92: the hole's fix (272) goes in if small and proven.
- **Decision 90 built (deferred 261).** m2.py adds M7O_C1=5 to every playable build (--define M7O_C1OFF: off; scenario builds by --define only). The three byte proofs, run 26 (15 of 15 on the default set), the long check m32d (as c1d3: bench 16.468 / 16.426 / 9.311 / 9.210 r/s, accept_chip's known rc 1) are in deferred 261 and build/m7/opt/m32/p1.txt, p1_chk.txt. chk.sh is in D's form (deferred 268 closed).
- **Decision 91's case not exercised (deferred 260, 264).** Five PUAE runs on two diagnostic sets: no suspended change occurred, no crash. KEEP_UNITS stays a define.
- **hw19** (build/m7/hw19, RUN_SHEET.md): product disks mug_s34_d1-3 and test disks mug_s34t_d1-3 = KEEP_UNITS + D + decision 87 (the map plays out before the load). Disks 2 and 3 are byte for byte hw18's: only the two disk 1s are new.
- **The rats and the hydrant's jet (deferred 269).** In PUAE the stage-1 replays drop from 22-25 to 17-20 r/s (once to 9.2) while the rats show and by up to 12 r/s under the jet on the minimum machine. A fit of the front end on pieces and cache misses explains them to +7 % and +2 %: no cost of their own; the general miss cost is the lever (object misses and tile misses: 17 % of the front end each in these runs). The tile cache re-decodes: 2.5-5.4 misses per distinct tile over a replay, 22-47 % of the tile accesses miss, the decode is 8-24 % of the front end (1P short to 2P; build/m7/opt/m32/p2/thrash269.md). The cache holds 768 or 1,024 tiles (spr.s:29-41) against a working set of 1,300-5,000 distinct tiles in any 1,000 frames.
- **Stage 4's layers (deferred 271).** The autoscroll is in $41 (the deck), the pier ($40) has camera parallax (141 FDX values). In $41 the FG is fully opaque from line 160 down and nearly empty above line 64: a split at line 80 with 48 FG cells as objects is the form to cost (EST.); a split at the opaque band means 119-151 cells as objects (too dear, EST.).
- **Not done:** the hole's PUAE reproduction (272), the recompose count in stage 4, a forced test of 264's case.
- **Ranking of the open speed items (the lead's, EST.; the author decides).** (1) The front end's miss cost (new, from 269): first an eviction counter for the tile cache (EST. 0.5-1M), then the cure; it reaches every stage on the minimum machine and the slowdowns the author reported. (2) 255, the lifts ($21 2.4 r/s, $30 4.8 on a1200f1; with D +5..29 %): the largest reported slowdown, C8V never built (EST. 6-12M). (3) 271, the deck's split at line 80 (to cost). (4) 240, the unit change times (a stage 43.9-66.4 s with sound on a1200f1): the sound read while the bank unpacks. (5) 231, the 060's loader read speed (20.8-21.3 against 23.2-23.75 KB/s; a second MFM buffer, 14 KB chip): the 060 only. (6) 257, colour rule R3c: out of the product (decision 83), no speed gain.
- **The continuation (the same day, the author: 'the tile cache eviction counter and the other fixes').** The caches' sizes are a small lever (deferred 269: both doubled, +252 KB chip RAM, about 3-6 % more renders a second, the bursts stay), so the ranking's item (1) falls behind the lifts (255); what is left there is the unit cost of a first decode and composition. The hole (deferred 272) is reproduced in PUAE and its cause found: the player's fall frame (tiles $0CBB-$0CD0) is not in S4. The fix is APPLIED (tools/build/diskset.py: the fall frame in all seven stage units) and proved on the kept and the default set (the fall drawn whole in PUAE, run 26, the kept chain, the two-round game: build/m7/opt/m32/p4/fix4.txt); the first builds' failures were not a space problem but two side-by-side builds colliding in build/diskset_cache, and shrink() is now safe against that (own temporary files, atomic rename). hw20 made (build/m7/hw20: hw19 + the fix). The forced test of 264's case (a test-only planning delay, in a scratch copy): the case PASSES (11 suspended changes into a kept unit's restore in five runs), and one run found a separate defect (deferred 273): a unit change's exit clears the renderer's chain-end wake-up with the other requests (load.s:348); with D the picture then freezes and the next change hangs; the fix is APPLIED on the author's word (load.s: the exit keeps INTREQ bit 0) and proved (two bytes differ from the proven sets; run 26 on both sets, the forced runs 6 of 6, the kept chain, the two-round game, the long check m32w: build/m7/opt/m32/p6/fixw.txt); hw21 made (build/m7/hw21) in place of hw19 and hw20. The defect is not only the forced test's: hw20's own two-round game had hung at its first round's end with the same signature (m32/p6/gk22h.txt) and had been read as a pass (lp8k.py's verdict did not ask for the rounds' ends; it does now). KEEP_UNITS is ON by default (decision 91 BUILT, 2026-12-16, on the author's word: tools/build/m2.py's product profile adds it; --define KEEP_UNITSOFF: off): the default build is byte for byte hw21's set and the off build byte for byte the old default, run 26 whole (15 jobs, the judges now take kept sets: deferred 263, 267) is clean, long check m32x equals m32w (build/m7/opt/m32/p8/kdef.txt). Stage 4's redraws MEASURED on the pier (deferred 271): the minimum machine falls from 17-18 to 7 r/s while the camera moves (54 of 84 moving renders are full redraws), the 060 from 21-22 to 15; stage 1's plain scroll costs a third (24 to 15.5 r/s). A step of the two layers' offset costs about 11 frames more than two still renders on the minimum machine (4.4 on the 060): two whole copies, 333 cell blits and about 90 new FG / BG pairs composed on the CPU. The lift mode's form for X (the grid on the FG) would save an estimated third of it (the 060: over half) and put the planks exact under the fighters; the deck's split at line 80 is costed on paper (EST. 15-17 r/s 1P on the minimum instead of 20, the sea smooth, the hitch gone). Neither is built: the author decides (deferred 271; build/m7/opt/m32/p7/deck_cost.md).

### 1.35 Session 32's unattended window: kept stages by default, the deck replay, level 4 on the FG's grid (2026-12-16; MEASURED unless EST.)

The author: 'switch kept stages on by default, then set up the deck replay', then 'continue unattended for the next six hours: implement what you can'. Details and every figure: docs/deferred.md 260, 271, 272, 274.

- **KEEP_UNITS on by default (decision 91 built).** tools/build/m2.py's product profile adds it (--define KEEP_UNITSOFF: off). The default build is byte for byte hw21's set; run 26 whole with the kept judges; long check m32x equals m32w (build/m7/opt/m32/p8/kdef.txt).
- **The deck replay** (build/m7/opt/m32/p9/deck.py): a per-render sampler from outside around the 1P live bot on a stage set (BANK_SKIP + LD_SKI0): one row a render with the playfield's counters, the full-redraw flags, the mode and the layers' X; p11/sum.py gives a line an area. A 'step' = a redrawing render plus the render after it, its cost = their frames minus two plain renders. The runs are deterministic; a different build plays a different game, so rates are compared with care and steps by their own cost.
- **Today's cost in level 4.** The deck (4b) on the minimum machine: 62 full redraws in 133 s (the sea's 16-px step every 2.56 s), each +14.2 frames = 13.6 % of the deck's time (20.1 r/s); the 060 +5.5 frames, 5.4 % (22.7 r/s). The pier (4a): 140 full redraws of +10.4 frames = 6.7 % (18.7 r/s); the 060 149 of +4.3 = 2.9 % (21.3 r/s).
- **PF_XFG: the playfield on the FG's grid for X (built, off by default).** pf.s keeps one composite clean background on a grid; until now always the BG's in X, the FG placed on it in 16-px steps (FDX) and every step a full redraw. Under PF_XFG the lift mode's form (deferred 255) also serves X: the grid is the FG's, the window follows the FG's scroll, the BG sits on that grid to the nearest cell, and a step of the BG changes cell keys, so only the non-opaque cells whose BG tile differs are recomposed: no full redraw, no full copies. Entry: the Y lift's rule, two BG X steps under a still FG (4b's autoscroll), or an FDX step after two renders of relative X motion (4a's parallax). Exit: only where a full redraw comes anyway (a pal2bank change) with the layers quiet for 16 renders and aligned. Measured: the deck 0 full redraws, a step +7.2 frames on the minimum machine (6.2 % of the time, 20.8 r/s), +2.3 on the 060 (2.2 %, 24.1 r/s); the pier 34 full redraws + 106 part redraws of +7.0 frames (060: 29 + 109 of +2.8), the planks exact under the fighters while the camera moves, the far layer stepping. The mode runs only in level 4 and in the two lifts (unchanged there: the tube lift 7.74 / 15.46 r/s without, 7.77 / 15.49 with). +172 bytes of resident code.
- **PF_XSUB=n: the sea's finer step (built, off by default, needs PF_XFG).** While the BG scrolls by itself under a still FG, the BG sits on the FG's grid to the nearest n px: a cell shows two BG cells side by side (K2 = the right cell with the offset in its key; pf_compose shifts the two tile entries into one and mixes their bank planes; then the usual merge). Every step recomposes every open cell (about 127 on the deck: sky and sea are not flat, measured from full2), so the cost follows the step rate. The deck, r/s: minimum machine 20.8 (16 px) / 19.1 (8 px) / 16.6 (4 px) / 10.4 (2 px), today 20.1; the 060 24.1 / 23.3 / 20.9 / 18.6, today 22.7. The picture is exact (shots after each step equal the shot before shifted by the step in 99.1 % of the sky band's moving pixels, the rest the score's digits). +212 bytes more: with both switches the product has 76 bytes free, the test set 8, the BANK_SKIP sets 0. The arcade's 1 px every 8 frames is out of reach with a composite playfield.
- **Proofs.** Default builds byte-equal with both patches in the tree (s3_xd27 = s3_kd25, payloads and disks); run 26 whole clean on the PF_XFG set and on the PF_XFG + 8-px set; five jobs good on the 4-px set (build/m7/opt/m32/p11/integ.txt, p15/integ2.txt).
- **hw22** (build/m7/hw22): the product set with PF_XFG and three test sets (the sea's step 16 / 8 / 4 px); only each set's disk 1 differs from hw21's.
- **A sighting, put to the author (deferred 274).** Stages 5 and 6 redraw the whole playfield while the camera stands still: the colour allocator moves tilemap palettes between banks and every move is a full redraw (213 in stage 6's first area in 20,587 frames on the minimum machine, 14.9 % of its time). Nothing built.
- **272's second character: no change needed.** In four two-player runs both players fall into the pier's first hole; player 2 uses a frame of its own ($05DE-$05F1) that every stage unit already holds; both figures are drawn whole (build/m7/opt/m32/p13/res3.txt).
- **A second sighting, put to the author (deferred 275).** The same runs and a two-player sweep of the other stages show enemies vanishing during attacks whose frames the stage's unit lacks: the hooded soldier's long punch on the pier (54 tiles not in S4; gone for 7 and 17 frames), the hammer man's swing in stage 6 (73 tiles not in S6; also in one-player runs: a boot is all that shows while he hits the player). The units hold what each stage's logged playthrough showed, closed per frame, not per figure. A bound from the tile sets gives seven such gaps (185 tiles, S4 / S6 / S7). A trial in the scratch copy closes all seven: it builds, verifies and fits (S6's bank is left with 1,358 bytes), both figures are drawn on the trial disks; all three disks' bytes change. Nothing built in the tree.
- **Open decisions (the author).** PF_XFG on or off in the product; the sea's step (16 / 8 / 4 px, or by machine: needs a run-time step and room); 274; 275 (apply the trial's gaps, a closure by figure, or a wider sweep first); whether r_c1z is bounded (273).

### 1.36 The author's decisions 93-97 after the unattended window: level 4's mode on, the sea at 4 px, the enemy frames, the bank redraws, the bounded wait; hw23 (session 32, 2026-12-16; MEASURED unless EST.)

The author's answers to 1.35's open decisions: '1. on; 2. I'd try 4px but can it be set as an option on a test disk?; 3. apply the trial's seven gaps; 4. yes please; 5. remind me ...', then 'build item 5 for this disk set'. Details and every figure: docs/deferred.md 271, 273, 274, 275, 276.

- **Decision 93: PF_XFG on in the product.** tools/build/m2.py's product profile (--bank 1) adds it (--define PF_XFGOFF: off).
- **Decision 94: the sea's step 4 px; the test disks switch it.** The profile adds PF_XSUB=4 with PF_XFG (--define PF_XSUBOFF: 16 px). In the STAGESEL builds the step is read at run time from a settings byte (SET_CHECK's high byte: 0-2 = 4 / 8 / 16 px) that F1 / F2 / F3 set at any time (hal.s key_scan; pf.s). No OPTIONS line: the test set has no room for a menu entry. The product has the constant step and no key code. The step for the release (4 / 8 / 16 px, or by machine) is decided after the author's look.
- **Decision 95: the seven tile gaps (deferred 275).** tools/build/diskset.py GAPS275 adds them to S4, S6 and S7 (185 tiles). The bank fits in all nine units (S6 is left with 1,358 bytes). On the new test set ten sweep runs show no tile on the game's list that the stage's unit lacks; the hooded soldier's punch and the hammer man's swing are drawn (pictures viewed). The later sections of the stages stay uncovered by any sweep.
- **Decision 96: the palette-bank redraws (deferred 274).** pf_prepare compares pal2bank by palette and builds a mask of the palettes whose bank moved; before pf_clean a pass over the 24 kept columns complements the BG key of every cell that uses one of them (so the same render recomposes exactly those cells) and drops kept columns outside the window. Lift / FG-grid mode keeps the full redraw. +112 bytes. An oracle from outside (p16/chk274.py: every shown cell's bank planes against pal2bank, every render) reads 495,696 cells in stage 6's first area with 219 bank moves: no full redraw, no cell with a stale bank; a control build without the complement is caught 56 times; the path before gives 281 full redraws and no alarm.
- **Room (deferred 276).** cpu_mmutest (504 bytes, called only under FAST_MMU and by hwtest) left the sound-set builds without FAST_MMU.
- **Speed per stage, the tree with 93-96** (build/m7/opt/m32/p17/xs3.txt: p9/deck.py around the 1P live bot on stage sets 1-7; one game a figure, a different game on each model; r/s; `*` = the bot in an empty spot):

| area | a1200f1 | a1200_060 |
|---|---|---|
| $010 | 16.2 | 22.5 |
| $020 / $021 (glass lift) / $022 | 22.6 / 8.2 / 21.0 | 24.9 / 15.7 / 25.6 |
| $030 (tube lift) / $031 | 8.1 / 33.3 `*` | 15.5 / 22.3 |
| $040 (pier) / $041 (deck, 4 px) | 16.9 / 17.4 | 22.5 / 22.6 |
| $050 / $051 / $052 | 18.1 / 18.1 / 18.6 | 22.6 / 20.5 / - |
| $060 / $061 | 15.2 / 26.5 `*` | 19.4 / 40.4 `*` |
| $070 | 31.2 `*` | 33.6 `*` |

  The deck at 4 px: 263 sea steps of +8.7 frames in 164 s on the minimum machine (28.1 % of the deck's time), 193 of +2.4 on the 060 (7.8 %); no full redraw. The pier: 16 full redraws + 105 part redraws of +8.7 frames (060: 11 + 109 of +2.8). Decision 96 like for like (the same sampler on PF_P2BFULL stage sets = the path before): $060 on the minimum machine 281 full redraws of +11.0 frames = 16.0 % of the time (14.5 r/s) against none (15.2 r/s); the 060 203 of +4.9 = 6.0 % against none; $050 on the 060 68 against 7 (its own row changes).
- **Decision 97: the wait inside a unit change is bounded (deferred 273's open point).** r_c1z waits, with interrupts masked, for the end of the chain a parked planning waits for; a wake-up lost on the way left it waiting for ever. Now it counts 50 vertical blanks (C1Z_LIM; the VERTB request polled and cleared), then takes the chain as ended (RV_CEID = its id) and counts the event in STATUS + ST_UNEXP. +30 bytes. Forced proof: a scratch build whose poll drops the wake-up runs into the limit once in each a1200_060 run and goes on through all six unit changes; the build with 273's fix reverted did not produce the lost-signal state in three runs. The bound ends the hang at the change; a picture frozen BEFORE the change by a lost wake-up (the planning parked in r_c1e) would still stay frozen until that change: a limit on the park is not built (a question to the author).
- **The probes' lost key presses were the emulator core's.** With the pad's fire button down the libretro core wipes its keyboard state for that frame (its RetroPad rule), and the probes stated each key-down once: 22-26 of 180 presses never reached the Amiga side, at every hold length alike, with no stuck key and the latch right for every press that did. Stated again in every held frame, 60 of 60 presses held 8 frames register on both models. Future key probes re-state the key-down while it is held.
- **A test tool's fault found.** The forced runs' capture tool (gwx2k.py) read host memory through a garbage register value of a suspended planning; the core answers a read of an unmapped address with a bus error in the emulated CPU, and the run stalled in the loader. The guarded copy (build/m7/opt/m32/p17/gwx2k_g.py: chip RAM and the HAL's fast block only) completes the same run. Rule: host-side reads through emulated pointers are range-checked.
- **Proofs.** Run 26 whole clean on the sets with 93-96 (s3_z2) and again with 97 (s3_z3: only disk 1 differs); 274's oracle and the key probe repeated on the rebuilt code; The long check on the final tree (build/m7/opt/lead/m32z) equals m32y but for one item: reg_pftest_run failed in both configurations, because the playfield test's host model (tools/amiga/pftest.py) still predicted a full redraw at every pal2bank change; every frame of that test is pixel-exact (4,219 frames, none bad). The model now mirrors 274's rule (the moved palettes' cells composed again, kept columns outside the window dropped, the full redraw in lift mode) and the test passes with the HAL's and the model's counters equal (build/m7/opt/m32/p17/pft_run.log: RESULT PASS; PFS_INVAL 25, PFS_CELLS 112,885, PFS_MISS 11,108): a second, independent agreement on 274's cell set; the test's planted-fault mode was not rerun. Else as m32y: 205 of 205 dumps equal twice, accept-chip's build_play 1 as in every long check since m30c9, the working tree unchanged, bench 16.468 / 16.398 / 9.243 / 9.212 r/s (m32y: 16.468 / 16.426 / 9.311 / 9.210: within 0.8 %), playable free bytes chip 15,088 / fast 13,816. The long check again with the updated model (build/m7/opt/lead/m32z2): clean: no unexpected exit code in accept fast, accept-chip's known build_play 1, 205 of 205 dumps equal twice, the working tree unchanged; against m32y it differs in the playable free bytes (140 less: 274 and the bound), in three counts of the mutation controls (frames that still match a deliberately shifted reference; the right reference matches 26 of 26) and in the bench: 16.468 / 16.398 / 9.243 / 9.212 r/s against 16.468 / 16.426 / 9.311 / 9.210 (the 2P bench 3 is 0.7 % lower, bench 2 0.2 %; the byte-wise pal2bank compare accounts for about 0.1 % by count, the rest was not investigated). Files: build/m7/opt/m32/p16/res1.txt, p17/res2.txt, xs3.txt, res4.txt.
- **Room.** Free in the resident HAL (s3_z3): product 436, test 336, chain 384, game 360 bytes.
- **hw23** (build/m7/hw23): the product set mug_s38 and the test set mug_s38t (its disks 2 and 3 are the product's); all three product disks differ from hw21's and hw22's (the enemy frames). It replaces hw21 and hw22: its form carries hw21's open lines.
- **Open decisions (the author).** The release's sea step (4 / 8 / 16 px, or by machine) after hw23's S1 / S2; a limit on the planning's park (see decision 97); a closure of the units by figure from the game's animation tables or a wider sweep (275's later sections).

### 1.37 hw23's results; decisions 98-102: the frozen picture's limit, the sea's step by machine, the map's hold, the plates at the attract's return; the title logo's two views (session 32, 2026-12-17; MEASURED unless EST.)

**Corrected in 1.39:** the arcade's logo has no bands. This section's column form was dropped the same day and never ran on the A1200.

- **hw23 on the A1200 (TF1260 in; rec/hw/2026-12-16a/hw23.txt).** ok: B1, M2, M3, K1 (18 s / 0 s), D1, P1, E1,
  E2. X2 'whole'. P2 'visible but tolerable'. S1 'tolerable'. C1 'maybe fewer'. **M1 no**: the load still cuts the
  jingle's end ("could it be kept waiting a little longer ... One more second could suffice"). **S2**: "by machine
  (4 on 060, maybe 030-040 too, 8 o 16 on 020)". **X1**: (a) the diamond wipe under the character plates when the
  join screen times out; (b) the title logo slides in erratically (on MAME two groups of vertical bands, one from
  above, one from below).
- **Decision 98** (the author: "build the time limit for the frozen-picture case too"): r_wswap notes a chain's end
  itself when its done id is written and no wake-up came at 8 vertical blanks in a row (deferred 273). **Decision
  99** (S2): the sea's step by CPU: 4 px on a 68030 and above, 8 px on a 68020 (the lead's pick between the
  author's 8 and 16); F1 / F2 / F3 on the test disks as before (271). **Decision 100** (M1): an untouched map holds
  60 frames more (270). **Decision 101** (X1 a): the plates cleared when the attract takes over (277). **Decision
  102**: 275's later sections: a study of the game's animation tables, estimate first (below); not started.
- **The jingle** (p18/res5a.txt): its last sound 240 to 249 frames after the map's timer starts, on both models;
  the timer ends at 200. With the hold the load starts at 258 to 259: 13 silent frames after the last sound.
- **Proofs of decisions 98-101** (p18; sets m32/s3_z4, the tree before pf_bands):

  | what | a1200f1 (68020) | a1200_060 |
  |---|---|---|
  | untouched map, frames (5 maps) | 258-259 | 259 |
  | last loud frame / silent before the change | 244-245 / 13 | 245 / 13 |
  | the start map under the script's held button | 45 | 46 |
  | a button held from frame 40 / a 6-frame press at 40 | 54 / 78 | not run |
  | the sea-step byte | 1 (8 px) | 0 (4 px); a1200_030: 0 |
  | the deck, r/s; steps' share of the time | 20.01; 16.1 % (8 px) | 21.91; 7.3 % (4 px) |
  | planted fault, no limit: renders in the run | 160 of ~6,500 (frozen from the 2nd drop) | 64 (the same) |
  | planted fault, the limit: drops / limit events | 2 / 2 | 460 / 460 (stage 2), 459 / 459 (stage 6) |
  | VERTBs from a drop to its event | 8, 7 | 7 to 8 |

  X1 a: the sprite list at the attract's return: the plates gone, the wipe's 384 entries from 12 frames on
  (x1d_060; pictures p18/x1a_fix.png). ST_UNEXP 0 in the plain bot runs. Run 26 whole on s3_z4: END clean (15
  jobs).
- **The final sets (m32/s3_z5 = s3_z4's tree + pf_bands).** The map chain (mc5), the attract's return (x1e_060) and
  the logo (z5_*) run again on them (p18/res6b.txt). Run 26 whole on s3_z5: END clean (15 jobs). The long check: m32s2 (the tree before the bench guard; deferred 278): the fast acceptance passes whole (165 of 165 pictures MAME-exact); the chip acceptance has, beside its known build_play, the attract picture at VERTB 498, which lies in the logo's slide and shows the bands (164 of 165; with PF_BANDSOFF 165 of 165); the bench build was 72 bytes over, so PF_BANDS is left out of BENCH builds (the product's bytes unchanged) and the bench ran after it: 16.537 / 16.370 / 9.252 / 9.231 r/s (m32z2: 16.468 / 16.398 / 9.243 / 9.212).
- **The long check's two findings (deferred 278).** (1) The chip acceptance's attract picture at VERTB 498 lies in
  the logo's slide and shows the bands: MAME-exact 27 of 28 there (164 of 165 in all), pen-exact 28 of 28; the
  unplanted control fails with it. The fast acceptance shows the joined logo at that VERTB: 165 of 165. With --define PF_BANDSOFF the same chip acceptance (build/accept/s11m32s2chipoff; p18/res6c.txt) gives the attract job 28 of 28, 165 of 165 in all, the unplanted control passing and build_play as the only unexpected exit code: the result of the check before (m32z2).
  Nothing built for it: the acceptance's handling of the bands waits for the author's verdict on the look. (2) The
  bench build was 72 bytes over with pf_bands (the +132 bytes crossed a 256-byte alignment). hal.s now leaves
  PF_BANDS out of BENCH builds; the product sets are the same bytes with the guard (s3_z6 = s3_z5, every payload
  and disk); the bench ran again: 16.537 / 16.370 / 9.252 / 9.231 r/s (p18/bn_on; m32z2's 16.468 / 16.398 / 9.243 / 9.212: within 0.5 %). The long check's other steps build without BENCH: their builds are the
  same bytes and their results stand; the check was not run whole again.
- **The first proof round of decision 98 was void.** The planted drop counter sat where r_estart now clears r_c1v,
  so nothing was dropped and neither the limit nor the freeze showed (go5a2); counters in ST_UNEXP found it (go5c:
  5,044 wake-ups, 0 drops). The proof above is the corrected plant's (go5d). Lesson: a planted fault needs its own
  count read back before its runs are trusted.
- **Room.** Decisions 98-101: payloads +100 (product), +88, +104, +104 bytes against s3_z3. pf_bands: payloads +132 bytes each
  on top. Resident bytes free on the final sets: product 204, test 116, chain 148, game 124. Disks: only disk 1 of each set differs from hw23's.
- **hw24** (build/m7/hw24: mug_s39 product, mug_s39t test; RUN_SHEET.md, hw24.txt; logo_mame.png,
  logo_port.png and logo_port_020.png beside them): replaces hw23. Disks 2 and 3 are hw23's byte for byte under new names. Asks: M1, M2,
  M3, A1 (the wipe after the start screen left alone), L1 (the logo), S3.
- **X1 b, the title logo (item 124): the cause is the arcade's own, and both views now share a picture.** The
  attract's step 6 ($001EC8) puts the logo's layer at -d in one frame and at +d in the next (d = 208 down to 8 by
  8): the whole logo below and above its place in alternate frames. MAME's single frames show exactly that
  (p18/logo_mame.png); the bands the author sees are the two views fused at 30 Hz each (INFERRED). The port's
  pictures each caught one view: alternating on hw23 (the 'erratic' slide), one view only on older builds (the
  slide from one side; INFERRED). **Built**: pf_bands (pf.s; +132 bytes): during the slide the snapshot's FG
  tilemap copy takes its even columns from the -d view and its odd columns from the +d view; the two are d/8 tile
  rows apart, so it is a copy of 18 x 16 cells from other rows and the composer is untouched. Result: on the final sets (m32/s3_z5: the attract from its return to the logo, a picture a frame, p18/z5_a1200_060 and z5_a1200f1; contact sheets p18/logo_port.png and logo_port_020.png, viewed) the 68060 model shows 12 pictures of the slide (a new one every 4 frames), the 68020 model 7 (one every 6 to 7 frames), then the joined logo; every one holds both groups of columns (the odd columns from above, 'SMASHERS' first; the even ones from below, 'MUG' first), nearer to each other in each picture until they join; no picture with one view alone, no torn cell. MAME's 2 frames of the whole logo at its place before the slide (426-427) are caught by neither model.
  Not built: more of the 26 positions (the 68060 model shows about half, the 68020 model about a quarter: 124's F2), and both views whole in one picture
  (the composer would lay the FG twice: EST. 4 to 6M tokens, and resident room).
- **Decision 102's estimate: the animation-table study (EST., from this session's costs of 0.1 to 0.25M a
  request).** (1) The study, no emulator time: find how the figures' code picks its frames (the object routine
  $004492 takes a metasprite number; the listing and its pointer tables in build/code), then a script that lists,
  per stage, every frame of each figure that stage's unit shows at least one frame of, the missing tiles, and the
  bank and disk cost per unit: 15 to 25 requests, **3 to 5M tokens**. Where a figure computes its frame numbers
  instead of reading a table, a PUAE trace of that figure is needed: +1 to 2M. (2) The build of what fits
  (diskset.py's table, the sets, run 26, a sweep; no program change): 1.5 to 2.5M. Known limit: stage 6's bank has
  1,358 bytes left of 800,960, so a whole-figure closure may not fit there; the study's table says what does.
- **Open decisions (the author).** The go for the study (decision 102's estimate); the logo's look on the A1200
  (hw24's L1: the bands as built, one view only (PF_BANDSOFF and a fixed view), or both views whole); with the bands kept, how
  the acceptance's MAME comparison treats a picture inside the slide (278); the 68020's sea step if 8 px is not
  wanted (one constant).

### 1.38 Decision 102: the animation-table study; decision 103: the logo (session 32, 2026-12-17; MEASURED / READ unless EST.)

**Continued in 1.39:** the closure was built the same day (decision 104); the logo took decisions 105 and 106.

- **Decisions.** 102: "go for the animation-table study". 103: "see if the logo views can slide in like on MAME,
  though it you want to leave the comparison to the eye and out of MAME itself, I could accept that": a look at
  whole views in alternate frames first (not started); the slide out of the acceptance's MAME comparison is
  accepted if it comes to that (deferred 278 (a)).
- **The ROM's figure data (build/m7/opt/m32/p19/STUDY.md).** 116 metasprite records at $30000-$36EB4: (3, frames,
  largest frame), an entry a frame (offset, strips), strips (code, first tile). They cut the sprite tiles
  $0001-$5278 into 116 runs: a record is one figure's whole frame set, and an actor draws from one record
  (A5+$5C8+2*slot; 30 types -> 20 records at $208F2). Spawn lists per area at $211D2 / $2120A / $21242; animation
  sequences ($7F / $80-ended frame strings) behind $20718 for types 0-13 and in the bosses' code.
- **No figure is missing whole**: every type on a stage's spawn lists is in that stage's log.
- **Frames still missing** (a record the log touched, the unit short of tiles):

| unit | frames of figures its log shows that the unit lacks (record: frames, tiles) | tiles |
|---|---|---|
| S1 | player record r10: frames 24-25 (39); the helicopter r100: frame 1 (52); the tied girl r98: frame 4 (1); the wipe r53: frame 0 (1) | 93 |
| S2 | r10 (39); the hammer man r20: frames 20, 29-31 = the stun and the spin (126); the hooded soldier r39: frames 20-22 = the slide down a rope (85); the karate fighter r44: frames 6, 21 (74); r98: 4 frames (56); the column r90 (45, clipped in the log); a spark r81 (1); r53 (1) | 427 |
| S3 | r10 (39); the white-suited man r34: frames 24-25 (17); r39 (85); r90 (45); r53 (1) | 187 |
| S4 | r10 (39); r39 (85); the jeep r97: 6 of 7 frames (378); the cargo net r93 (3); r98 (1); r53 (1) | 507 |
| S5 | r10 (39); r20 (126); r39 (85); r97: parts of all 7 frames, clipped in the log (159); r98 (56); r81 (1); r53 (1) | 467 |
| S6 | r10 (39); r20 (126); r39 (85); r53 (1) | 251 |
| S7 | r10 (39); the final boss r40: frames 0-5, 8, 18-22 = his walk without the gun (348); r44 (74); r53 (1) | 462 |

  The soldier's rope frames are an animation of its own (sequence 17) that no log of any stage shows; the hammer
  man's 29-31 complete his spin (sequence 16), 20 is a stun in no sequence; r10's dive is not in r10's sequence
  table (possibly unused art); the final boss's missing frames are his walk without the gun.
- **The old closure overshoots too**: 194 to 644 tiles a unit belong to records the stage never uses.
- **Trial of the exact closure** (p19/trial.py; the tree untouched): builds, verifies. Bank need: S1 519,610 -> 498,306; S2 673,786 -> 677,468; S3 741,346 -> 718,368; S4 749,774 -> 737,636; S5 780,922 -> 787,924 (13,036 left); S6 799,602 -> 803,488 = 2,528 bytes OVER the bank's 800,960; S7 591,264 -> 583,842; A and E unchanged.
  Stage 6 does not fit by 2,528 bytes. Its ways: the soldier's rope frames left out of S6 (85 tiles) [the lead's
  recommendation]; or the fast bank + 4 KB (a program change with the long check).
- **Cost.** The study read about 13.5M tokens against the estimate of 3 to 5M: it ran at the end of a long
  session (context 150k at its start, 307k at its end: 0.2 to 0.3M a request, 58 requests with the progress
  notices). The build is NOT started for that reason: EST. 1.5 to 2.5M in a fresh session.
- **Open decisions (the author).** Stage 6's way; the build's go in a fresh session; then the logo's look (103).

### 1.39 Decision 104: the closure by record, built; decisions 103-106: the logo as two faded whole views (session 32, 2026-12-17; MEASURED unless EST.)

The author, after 1.38: 'leave the ninja's rope-slide frames out of stage 6 only - I'll see what happens on the other stages (is the ninja the character wearing a gi? of which colours?) go ahead in this session'.

- **Decision 104.** Stage 6's unit leaves out the hooded soldier's slide down a rope (record 39's frames 20-22, tiles
  $3198-$31EC, 85 tiles); every other stage gets it. The "ninja" is the hooded soldier (enemy type 11: a black hood,
  olive-green fatigues, black boots), not the fighter in the gi (types 16 / 22, record 44).
- **The closure (tools/build/diskset.py).** objects() parses the ROM's 116 records (asserts: the count, each size
  word, no overlap). A unit holds every whole record its log touches. KEEP275: the records a unit held whole before
  though its log never drew them (the UI's two runs in every stage, six weapon / object records) stay. LESS275: S6's
  exception. The four programs' payloads are unchanged by it; all three disks of every set change.
- **Fit.** S1 504,170; S2 686,918; S3 728,934; S4 744,254; S5 790,180 (10,780 left); S6 798,840 (2,120 left); S7 583,842 of the bank's 800,960 bytes. The disks' free room: 59.5 / 32.5 / 26.0 KB.
- **Proof.** p19/study2.py on the new sets: 0 tiles of a log-touched record missing in S1-S5 and S7; S6 short of the
  85 tiles alone. Run 26 whole on the final sets m32/s3_zb: END clean (15 jobs: the chain, the game and the plain run on the 68060 and 68020 models, the opt run, stages 2 / 4 / 5 / 7 on both models; every rc 0). The added frames were NOT seen in play in the
  emulator (they come up by chance): hw25's E3, N1.
- **The arcade's logo, verified (this corrects 1.37).** MAME's single frames (build/m7/opt/m32/p18/mame_logo, 57 frames; the sheet p19/mame_eye.png, viewed: pairs of consecutive frames and their 50% blend) hold the WHOLE logo below its place in one frame and above it in the next, 8 px nearer every two frames (frames 426-427: the logo at its place, then 26 positions): at 60 frames a second the eye gets two faded whole logos that drift together, cross and merge into the solid logo. No stripes, no bands, in any frame. The "two groups of vertical bands" of hw23's note
  and the column form built on it in 1.37 are not the arcade's look; the author: 'no sorry, cancel that: the arcade game does not have striped pictures for the logo: they are slightly faded out, but they don't even slide in properly: checkMAME yourself or [a video link]. Can you reproduce an effect like that? If not let's just slide in one whole picture, say from above.' 'Apologies for insisting on that; please correct any notes and plans once you have verified how the logo appearance actually plays out.'
- **The course of the day.** 103: a trial with both whole views in each picture (reported); 105: the author asked
  for stripes ('Logo: so, can you make it like the arcade game, where the logo pictures are vertically striped so they join together as one?'); 106: cancelled, the faded look wanted, or else one whole logo from above.
- **Decision 106, built.** pf.s pf_bands gives each picture both WHOLE views (every empty cell of the snapshot's own view takes the other view's cell from the live tilemap, d/8 rows away; the own view on top where they cross; the slide's test is its own routine pf_slq now); r_main.s r_fdq / r_fdb (under PF_BANDS) fade the logo's colours while pf_slq says it slides: r_pal's copy of the logo's palette (FG palette 0) is spoilt before the compare, so the compare takes the game's colours again and marks the bank in every picture, then the copy's 16 colours are mixed half and half with the wall's main colour (BG palette 0, pen 11); at the slide's end the compare restores the game's colours. No composer change, no change to the game's own palette RAM.
- **Measured.** PUAE, a picture a frame (sets m32/s3_za = s3_zb's bytes; p19/za_a1200_060, za_a1200f1; sheets p19/logo_fade_060.png, logo_fade_020.png, viewed): the 68060 model shows 10 pictures of the slide (4 to 9 frames apart), the 68020 model 6 (6 to 10 apart), each with two faded whole logos, one from the top edge and one from the bottom, nearer in each picture, crossing and merging; then the joined logo in full colour. Counted on the pictures: none of the joined logo's 14 full colours occurs in any slide picture, on both models. The wall does not show through the logos (a colour mix, not a transparency), and the port steps where the arcade flickers.
- **Not built.** A true flicker (the two views in alternate frames at the display's rate): the port has two screen
  buffers and draws a picture every 4 to 10 frames in the slide. The fallback (one whole logo from above) is a
  few instructions in pf_bands' place if hw25's L1 says so.
- **The long check with the slide left out of the MAME comparison.** build/m7/opt/lead/chk2.sh = chk.sh with
  PF_BANDSOFF on both acceptance builds (deferred 278). m32s3: rc 0; the fast acceptance PASS (86 jobs, 20 controls, 328 conditions); the chip acceptance with the known build_play alone (and the set's-ADF line that follows from it; 324 conditions hold); 165 of 165 pictures MAME-exact in both, 205 of 205 dumps equal; bench 16.537 / 16.370 / 9.252 / 9.231 r/s (unchanged); the tree the same before and after (13 files modified, diff sha 6bea92d4c6c2).
- **Resident room** (deferred 276): product 120, test 32, chain 64, game 40 bytes free. The test set's 32 bytes are the limit for the next change.
- **A sighting, not chased.** On the 68060 model the slide shows 10 changed pictures on the new data where hw24's
  sets showed 13 (column form); the render counter shows no long render and decision 98's limit does not fire
  (p19/res7d.txt): some renders in the slide repeat the picture before. The 68020 model is unchanged.
  The author (2026-12-17): 'leave the sighting for now'.
- **hw25** (build/m7/hw25: mug_s40 / mug_s40t) replaces hw24, which was not run: all three disks are new.
- **Open.** The logo's look on the A1200 (L1). Stage 6's rope slide (the bank + 4 KB if the author wants it). The
  karate fighter's gi colours were not looked up. The sighting above.

### 1.40 Session 33: the blitter queue in the work RAM's tail, the gun in stage 2, the attract's silence measured (2026-12-18; MEASURED unless EST.)

Unattended, lead alone (the queue of 2026-12-18; hw25 all ok).
- **The blitter queue (deferred 276 (a)).** blit.s's overflow queue (7,168 bytes) left the resident part: it lives at
  MAP_WRAM+$8000, in the work RAM's tail that the game clears at its reset and never reads or writes again (MAME write /
  read watch over four recordings, 442,000 frames). The WRAM class relocates it in the fast profile; the lockstep ignores
  its window like the stack's. The resident part has 7.1 KB free again (product 7,296 bytes).
- **Stage 2 holds the gun r73** (deferred 275: the ROM's per-area weapon list names it).
- **The attract after a game over (deferred 251)**: the silence is the attract's next demo (stage 2's song, not in A's
  set), not a lost title tune; options for the author.
- **Not built, measured**: the warm-up (deferred 269: a 3-6 ms first-appearance hitch at most); the colour rule's
  figures (257) with its disk-1 variant in hw26.
- **Studies**: the ROMs' provenance (250; kept in the author's private notes, decision 143); 258's blind read: no
  new cause.
- **Proof**: Run 26 (build/m7/opt/m33/r26 on the sets m33/s1): END clean, 15 of 15 jobs ok (the chains, the games and the plain jobs on the 68060 and 1 MB models, OPTIONS, stages 2 4 5 7 on both). Long check m33c1 (2026-12-18 02:06-02:53, the tree as hw26): 205 of 205 dumps equal and 165 of 165 MAME-exact in both profiles, the planted faults caught, accept fast with no unexpected exit code, accept chip's known build_play only, playable free bytes chip 22,004 / fast 20,716, the bench 16.33 / 16.40 / 9.24 / 9.16 r/s, m2map --check ok, the working tree unchanged; the scenario / bench SHA-1s differ (blit.s changed: expected).
- **hw26** (build/m7/hw26: mug_s41, mug_s41t, mug_s41c_d1) replaces hw25.

### 1.41 Session 33 continued: hw26's answers built; the bonus quit, the attract's kept songs, 0A, the colour rule from fast RAM, the jet (2026-12-18; MEASURED unless EST.)

- **hw26 (the author, the A1200 with the TF1260, rec/hw/2026-12-18b/hw26.txt)**: ok B1, G1 (a gun in the section after the glass lift), C2 (the colour rule's colours), Q4 (no hitch seen); no A1 (the title's tune does not replay after a game over: the run sheet's 'as measured' came from a run whose script pressed fire; without a press the attract never commands it, as the arcade without credits), C1 (the colour rule slower: level 1's bomb carrier until the bomb has gone), Q3 (song 10: longer previews wanted), X1 (P then Esc in the bonus round after level 2 stopped the music and removed the players while the round ran on, then the attract); Q1 the hybrid (decision 107), Q2 0A's lead L1 + L3 reinforced by L4 (decision 108).
- **Decision 107** (the author, hw26 Q1): the attract plays a demo's stage song when that stage is kept, else silence; preloading only with WHDLoad's preload (later).
- **Decision 108** (the author, hw26 Q2): song 0A's lead L1 + L3, reinforced by L4.
- **The bonus quit (deferred 279)**: the bonus-round quit: hal.s hal_menupatch now patches the phase-$50 steps of stages 2, 3 and 4 ($000894, $000B6C, $000E3E: $1BB92 with 0, $1BFB2, $1BB92 with 1) as $0004CA's (s10i1) through hal_bq (XBQ_OLD: a measuring control without them). PUAE (build/m7/opt/m34/x1: a scratch copy whose BANK_SKIP redirect jumps into each round, xbq.py, a1200_060): the attract 3 frames after Esc in all three rounds; the control ran stage 2's round to its end, then stage 3 (the author's X1). Rerun (x1/b22/run2): the attract 3 frames after Esc, then a new game started and reached play (BANK_SKIP's redirect: $31 at frame 10,323).
- **The attract's kept songs (deferred 251)**: the author's hybrid (decision 107): KA_ATT (with KA_SNDT; --define KA_ATTOFF the old flow): snd.s snd_cap holds a song command ($01-$1E) in unit A that A's live set lacks and a kept unit holds (load.s ka_atq by ka_kind); main's loop top (ld_scene -> ka_atl) puts that unit's sound set in (ka_s1 as the SOUND TEST; unit 0: ka_sb) and queues the song; ld_change resets ka_snd and drops a held song. PUAE (m34/a1, lp8s.py, BANK_SKIP's game in stage 2, a1200_060): after the game over the stage-2 demo played its song (rms 712-716 against 742 in play) where the old build held a flat level (rms 1,312, every sample above 300); stages not kept stay silent; the copy runs with interrupts off (a short pause at that demo's start, EST.). Resident cost 236 B.
- **Sound (deferred 254)**: 0A's lead L1 + L3 reinforced by L4, the bass L2 (the author, hw26 Q2, decision 108): tools/sound/mix_author.json '0a' and build/m5/streams/0a.bin's role bytes 0102000008 -> 0102214108 (m34/roles34.py, from m30/snd31/roles.py; check_v2 clean on all 18 songs); S3 and S6's sound changed (disks 2 and 3). Song 10 (hw26 Q3): build/m5/wav/m10b (the arcade's lines over the whole 83.7-s log: all, L1-L6, L4+L5, L2+L3; the packing route with the lead sets L4 L5, L5 L4, L5; plain and storm; every file NOT the game: reference only): the author's pick.
- **The colour rule (deferred 257)**: R3C_FAST (r_main.s, m2.py; the colour-rule disk only): READ: R3c's routines ran from a copy at PMC in CHIP RAM (pal7), which the 68060 never caches: every instruction fetch a chip-bus access; PUAE's 68060 model does not charge it (its stage runs showed no loss, task 1). With R3C_FAST the routines run in place in the resident part (fast RAM; about 1.5 KB of the room: 5,584 B free in that build), PM's state and mask cache stay in chip; r_init clears PM_MAGIC instead of PMC; a unit change clears the cache's magic (load.s) as R3C_TAIL's. Off builds byte-identical. PUAE (the colour-rule set m35/s5rf, R3C_FAST, the ring on): 4 of 4 jobs ok (plain 060 and 1 MB, OPTIONS, stage 5 on the 68060 model); the A1200's speed is the author's to judge (hw27 C1).
- **The jet (deferred 275)**: tools/build/diskset.py KEEP275 S2 and S4 + record 66 (the hydrant's water jet, $4617-$4688): area 2's and area 7's environment lists name it (kind 0; build/m7/opt/m32/p20/lists.txt) though no S2 / S4 log drew it. Left for the author: area 13's (S7) lists name a chicken (r104), five containers (r54 r55 r56 r59 r61) and four weapons (r71 r75 r78 r84) that no S7 log drew (full2 played stage 7 through: EST. a table the game does not use there).
- **Difficulty (the author's question)**: READ in the ROM: A5+$17E4 (the DIP + 3: 3-6) is read at $0061F4 (P1) and $007A80 (P2) only, a player's energy loss per hit = it << the hit's strength (a hit with flag $40: 3 whatever the setting); A5+$17DA otherwise only at boot and in the test screen: enemies, their AI and the items' places do not change.
- **The lifts' direction (the author's question)**: MAME's capture (session 30): $21 BG Y -1..-4 px a frame (up), $30 +1..+3 (down: the background scrolls up); the lift mode recomposes on any vertical step. The levers measured before (L7LP slower, L7MEMO nothing, (d) EST. +1 %, D on) gave nothing; the ring (deferred 255, below) is the one built.
- **Proof**: Run 26 on the final sets (build/m7/opt/m35/s5: hw26's answers, song 10, the lifts' ring on): END clean, 15 of 15 jobs ok (it plays no stage 3, so no lift: the ring's proof in the game is lpa's, 1.41's end). Long check m35c2 (23:11, the final tree with the ring): 205 of 205 dumps equal and 165 of 165 MAME-exact in both profiles, the working tree unchanged, accept chip's known build_play rc 1 only, the bench 16.33 / 16.40 / 9.24 / 9.16 r/s (as m34c1 and m35c1: the bench has no lift; m35c2's result line for line m35c1's), playable free bytes chip 21,888 / fast 20,604.
- **hw27**: held until the lift measure was decided (the author, 2026-12-18), then built after the lifts' ring from the final sets (below: the ring).
- **Song 10 (deferred 254)**: After hw26 (the author: L5's samples cut too short in the port; hw26's L4 L5 mixes sacrifice too much of L3; can L1's instruments come closer): MEASURED (build/m7/opt/m35: rel.py, s10c.py, l1.py, l1b.py): the port ends every note at its key-off (the player, pack.py and refplay: a note lasts the stream's gate), while the YM keeps sounding through its release. L5 (instrument 63) is keyed 1-4 ticks and rings about 0.75 s on the arcade (-30 dB at 0.55 s, the YM log's key-off at 1 tick): in 84 s the port sounds L5 for 1.7 s, with the release 21 s. L1 (instrument 54, notes 8-75 ticks) fades at 23-44 dB/s after its key-off on the arcade (instr.py's YM model gives 6-15 dB/s); its timbre is brightest near 8 kHz, above what 8,363-Hz samples hold (4.2 kHz): at 16,726 Hz the band-spectrum distance to the arcade's L1 goes 10.3 -> 9.9 dB rms and its three samples 6.7 -> 12.0 KB. Under the stage-1 storm the hw26 proposal (lead L4 L5) kept 18.5 % of L3's note time; lead sets with L3 keep 78-95 % (L3 L4: L1 63.0, L3 95.4, L4 91.6, L5 71.9; L4 L3: 61.7 / 86.4 / 100 / 71.9); without effects every set keeps all but 0.3 %. Previews build/m5/wav/m10c (INDEX.txt; every file NOT the game: reference only): L5 alone cut / with its release, L1 alone cut / release kept / release + 16.7-kHz samples, a plain mix and five storm mixes (L4 L3, L3 L4, L4 L5 L3, L3 L4 L5, L4 L5). DECIDED (the author: the lead 'L3 then L4' as 10_rel_L3L4_storm.wav, the release on L1 and L5): BUILT (build/m7/opt/m35/s10port.py; the old inputs in m35/keep): instrument variants 115 (63's 0.77-s release one-shot, 6,440 B, L5) and 116-119 (54's three samples SHARED, each with an envelope: held 9 / 16 / 33 / 75 ticks, then the arcade's release slope, 23.4 / 44.4 / 25 dB/s by octave; L1); L1 / L5 gates through the release (to the line's next note or the loop end), aud = the -20 dB tick; chanrend's aud the same; mix_author.json '10' and the role bytes; tools/sound/setbuild.py places a sample file shared by rows once. check_v2 clean on all 18 songs; only disk 2 changed (S2's set). The game's render (build/m5/wav/m10c/10_game_plain / _storm, plays in the game: yes (target)), kept % with the storm: L1 36.0 (of a longer audible time), L2 100, L3 95.4, L4 91.6, L5 75.0, L6 53.5 (no effects: L6 91.4, the rest 100). APPROVED by the author (decision 109, 2026-12-18: 'tune $10 is approved'); hw27 S2 on the A1200. Proposed (EST.; the author decides): a release in the player for every song (after key-off the voice keeps sounding at its sample's release slope, a tail the packer may cut): the general fix, a player, pack.py and refplay change with M5's proofs.
- **The lifts' ring (deferred 255)**: The ring lever (the author, 2026-12-18: 'run the study of streaming new background rows into a scrolling buffer'; build/m7/opt/m35/lift_ring.md, ring.py, lr/): MEASURED unless EST. The lever: the BG alone in a chip-RAM ring of 256 lines that follows the BG's Y (each render decodes only the BG cells of the newly exposed rows: EST. 10-19 cells, against the 208 cells a lift step recomposes now), and each render one blitter pass per run of see-through cells writes the cabin's windows into the screen buffer: D = mask ? ring : clean (the clean background keeps the cabin; the one-plane mask = the cabin's transparent pixels, made once per cabin state). Unlike M2's C8V (a displayed ring with a copper split) the display is unchanged: the ring is only a blit source. Size (MAME's masks, lift/mask_21.png and mask_30.png: both lifts the same cabin): the BG shows through 24.6 % of the screen, x 17-302, rows 15-217; 176 16x16 cells hold a see-through pixel (2,816 words a plane). The BG uses 26 colours from 2 palettes over the whole ride, so the ring needs 5 planes (4 pen planes + 1 palette-select plane; the screen's upper planes come from the blitter's minterms with the two palettes' banks, so a bank move mid-lift changes only the minterms): 5 x 9,728 B + the mask 9,600 B = 58,240 B of chip RAM. Room: the graphics bank's unused space in the lift units, S2 104,620 B and S3 72,026 B (bfit on today's product), if the bank fill keeps it in a chip segment for those units (EST. a bfit / diskset change). MEASURED (m35/lr: today's tree in a scratch copy with run F's oracle X_LNOBLIT + X_NOCELL: a lift step recomposes no cell and queues no cell blit or copy; lpa.py, LD_AREAS=1, $21 for 617-618 s on each machine): $21 today 14.7 r/s on the 68060 model (68 ms a render), 5.8 on 1 MB (173 ms); the floor 35.1 (28.5 ms) and 32.4 (30.9 ms), as run F3's 28.5 / 30.8 ms in session 30; $30 on 1 MB 8.5 -> 27.7. MEASURED, the compose's cost (the author: 'oracle first, this session'; m35/rco/runo.sh: the floor again (f2) and the floor + X_RCOMP, one bq_copy8 of 22 words x 256 lines x 8 planes on each lift step = 45,056 AD words, the blitter time of the ring's 22,528-word A+B+C->D compose (176 cells x 16 lines x 8 planes; EST. 25.4 ms by the HRM's cycles), queued in the render's own chain; lpa.py, $21 617 s on each machine; song 10 as built): the floor 35.2 / 32.3 r/s (as before), the floor + the compose 17.3 r/s on the 68060 model (57.7 ms a render) and 15.5 on 1 MB (64.5 ms); $30 on 1 MB 27.6 -> 16.2. So the compose adds its whole time (about 29 ms on the 68060, 34 ms on 1 MB): D's overlap does not hide it. With the row stream (EST. 1-3 ms on the 68060, 4-8 ms on 1 MB) the ring gives EST. $21 16.5-17 r/s on the 68060 model (+13-17 % on today's 14.7) and 14-15 r/s on 1 MB (2.4-2.6x today's 5.8); $30 on 1 MB about 15 (today 8.5). Trims (EST.): the three upper planes need no ring source (A+C->D: about -10 % of the compose). Open (EST.): the ring's first fill at the lift's start (about 288 cells: 35 ms on the 68060, 115 ms on 1 MB, once); a third BG palette would need a 6th plane (+9.7 KB); pftest's model must learn the ring (pf.s changes need pftest.py's model); the resident room (EST. 1.5-2.5 KB of code; 7,060 B free). Build cost EST. 8-14M (a fresh session: the bank's chip room for S2 / S3, the ring and its row stream in pf.s with pftest's model, the compose in the blit queue, then pftest, the long check's dumps and lpa on both machines). Decides: the author. BUILT and ON in the product (the author, 2026-12-18: 'Build it in this session': decision 110; build/m7/opt/m35/ring: patch.py, design.md; the old files in ring/keep): PF_RING in m2.py's product profile (--define PF_RINGOFF: off; PF_NOC and CEIL_P6 exclude it). No new chip RAM: the ring lives in the cell cache's entries 32-511 (120 KB, fenced while the ring is up): 16 tile rows plus row 0 again (272 lines), 8 planes interleaved, one window-width line each; each window cell's mask (deduplicated by content, 256 B); a blit D = A.B + ~A.C per window cell (BLTCON0 $0FCA, 128 rows x 1 word; the blit queue's BQO_RING, chain and direct, and pftest's stub) at pf_emit's end. Entered at a lift step when the see-through cells span at most 14 rows (after the previous chain); left on a full redraw, the lift's end, a sideways move or a window cell's FG change (the clean background's window cells redrawn then). One bug found by pftest and fixed: without PF_XFG the offset layer's column is w, not w + FC (the game builds have PF_XFG). pftest (ring_schedule: a cabin of 6 window tiles over 20 x 26 cells; steps both ways, holds, BG and FG pokes, a window opened, palette, exits and re-entries): every frame exact (1,665 states; 7 entries, 2 refused, 159 ring renders, 6,940 ring tiles), its cell counters unchecked from the lift states on; the base pftest PASS, its payload byte-identical without PF_RING. lpa (617 s each, build/m7/opt/m35/ring/ltable.txt): $21 on the 68060 model 14.74 -> 15.67 r/s, on 1 MB 5.77 -> 11.20; $30 on 1 MB 7.64 -> 11.95; the other phases unchanged; below the study's EST. (17 / 14-15 / 15; the cause not measured); the shots inside both lifts right. The resident room -2,568 B in every variant (the product 7,060 -> 4,492 B free; the colour-rule disk's g 2,516). Run 26 on m35/s5 15 of 15 ok (no lift in it), rf 4 of 4, the long check m35c2 passed (its result line for line m35c1's). The A1200: hw27 L1 / L2 (the board IN: PUAE's 68060 model gains 6 % only).
- **hw27** (decision 111): build/m7/hw27 (mug_s42, mug_s42t, mug_s42c_d1; from m35/s5 and s5rf, M5's sound set) replaces hw26: hw26's answers (X1, A1, S1, C1, C2, J1), song 10 (S2), the lifts (L1, L2). Held until the lift measure was decided, then packaged after the long check m35c2 passed (the author, 2026-12-18: 'package hw27 from s5 once the long check passes').

### 1.42 Session 33 continued: hw27's answers: the lift ring fixed and on a 68020 / 68030 only, the loading band's border, the cable car studied; hw28 (2026-12-19; MEASURED unless EST.)

- **hw27's answers** (rec/hw/2026-12-19a): ok B1, X1, A1, S1, C1, S2, J1 (not seen), L1 ('maybe faster'); no C2 (deferred 280), L2 and X2 (255).
- **Decisions** (the author, 2026-12-19): 112: the ring's fix, the band's border and the cable car's study in this session ('no committing'); 113: the planner-side fix over fix 1; 114: the ring on a 68020 / 68030 only.
- **The lift ring (deferred 255)**: hw27 (rec/hw/2026-12-19a): L2 no (the windows over the HUD's lifebars and portrait and over figures, both lifts), X2 no (level 4's deck: the HUD gone for a few frames at a steady pace; new in hw27). READ, then reproduced in PUAE (the hw27 ring's lift shots: the portrait and lifebar under the shaft): the compose at pf_emit's end rewrote the window cells but they were not on the dirty list, so spr did not redraw the objects over them (an object that did not change is left as drawn), and an iso object's combined restore and draw read the clean background, stale under the windows; the deck (lift mode by its autoscroll under PF_XFG) entered the ring at each sea step and left it at the next sideways step. Fix 1 (fix1/fix1.py, not kept): the compose into the clean background in group 1, the window cells dirty in both buffers: right, but the copies made the 68060 model's glass lift 10.35 r/s (no ring 14.74, hw27's ring 15.67); 1 MB 8.02 / 9.75. Kept (the author: decision 113; fix1/fix3d.py, the files before it in fix1/keep): the compose where it was; spr_areas makes the window cells areas itself (per window column the rows from its first to its last window cell, equal neighbours merged, from PFV_RLST): objects over them dirty, the cells not covered (restores stay); spr_iso keeps an object meeting a ring area from iso (AREA_RA); PFV_RYL: the ring only in a lift mode entered by the Y lift's rule (the deck out); m2.py FAST_RELOC_WORDS 352 -> 360 (the fast profile relocates PFDATA: spr's two references). lpa (617 s): the 68060 model's glass lift 12.55 r/s (no ring 14.74), 1 MB 9.31 (5.77), the tube lift 1 MB 13.10 (7.64); the deck 19.22 -> 21.06 (no ring there). So the ring on a 68020 / 68030 only (the author: decision 114; pf_rmode: cpu_type < 40; pftest always). The tree's own build (BANK_SKIP GFX_MISSLOG, fix1/r6rt, r1rt): the glass lift 14.71 r/s on the 68060 model (no ring there, as 14.74), 9.34 on 1 MB, the tube lift 1 MB 13.12. Proof (2026-12-19): pftest in the tree PASS with the ring and without; the sets m35/s6 (product, ring on 020/030) and s6rf (the colour rule, R3C_FAST) built, disk 1 changed, disks 2 and 3 equal to s5's; run 26 on s6 END clean, 15 of 15 jobs ok; rf on s6rf 4 of 4 jobs ok; long check m35c3 (05:10) equal to m35c2 line for line: 205 of 205 dumps equal and 165 of 165 MAME-exact in both profiles, the working tree unchanged, accept chip's known build_play rc 1 only, the bench 16.33 / 16.40 / 9.24 / 9.16 r/s (no lift in the bench). The A1200 with the board IN runs no ring: hw28 L1 / L2 check the lifts as hw26, X2 the deck.
- **The loading band (281)**: (FIXED and PUAE-proved, 2026-12-19, decision 112; the A1200: hw28 B2 ok; the author's question, 2026-12-19: the loading band's background reaches past the play area's left, right and bottom edges, as if the game were shown in a reduced viewport) READ: load.s's band copper set BPLCON3 = $0C00 (bank 0) without BRDRBLNK, which every game list sets (m2api.i DISP_BPLCON3 = $0C20), so from line LD_Y the border showed the band's COLOR00. Fixed: $0C20 (build/m7/opt/m35/fix1/fix2.py; ECSENA was already in the band's BPLCON0). PUAE shots before / after (fix1/brg, fix1/bbd1, band_5220.png): the band ends at the play area's edges, the border black.
- **The cable car (282)**: (FIXED, 2026-12-19, MAME-proved; the port: the patch read back in PUAE, the scene not reached there; the A1200: hw28 K1 ok; the author, 2026-12-19: on MAME and the A1200, after level 3's boss and before the players board the cable car, the ground rises one line for the whole animation and comes back at its end (https://youtu.be/9F9nCGoMpfo?t=873); the author's pointer: the pavement, only in the car's vertical band, about one line) READ and MEASURED on MAME's full2 playthrough (build/m7/opt/m35/cc): the cable car scene's set-up ($0032B2, from stage 3's step at $000B4E) fills two draw slots: slot 2 the car (record $6CE6, palette 7, moved by $003436) and slot 3 a block of 8 x 7 sprite tiles (record $6818, palette 8, tiles 19649-19704, x 91, y $F7 set once at $00331C: move.w #$f7,$50e(a5)) drawn in front of the car: a copy of the pavement and the street, so that the car stands behind the kerb. In the car's columns (x 63-190) the block equals the background one line up in every pixel of its 112 rows (x 125-190, no figure there: 100 %): the arcade's own fault. Fixed: hal.s hal_menupatch writes $00F8 at $00331E (XCC_OLD: a control without it). MAME with the word patched (cc_fix.lua): the playback stays in step (frame 64,820 and the fade equal to the unpatched run); under the car the rows 128-239 equal the background in every pixel; row 127 shows the car's own lower edge where the car stands (the block no longer covers it). The port: PUAE (the 68060 model, s7's product disks, cc/cc_word.py): after the boot $00331C reads 3B7C 00F8 050E (s6: 00F7), the control $000894 holds the bonus quit's patch; the scene itself is not reached in PUAE (no run plays to level 3's end). The first look (cc_scroll.lua) missed it: it compared the pixels outside the car's box, and the block lies inside it.
- **Colour rule (280)**: (OPEN, the author, 2026-12-19, hw27 C2) The colour rule's disk 1 (PAL_R3C + R3C_FAST, deferred 257): 'generally better, but not always': the shotgun flashing yellow beside a boomerang (rec/hw/2026-12-19a/yellow.jpg). Not read yet; the product has no colour rule.
- **After hw28's first packaging** (the author: 'the pavement rises, only the part in the cable car's vertical band; if you address this in hw28, I'll test'; and the board out leaves no fast RAM): the cable car fixed (282 above), PF_RINGALL for a ring test disk (255). Proof (2026-12-19, cc/proof6.txt): the sets m35/s7 (product), s7rf (the colour rule, R3C_FAST) and s7ra (PF_RINGALL) built, disk 1 changed, disks 2 and 3 equal to s6's; run 26 on s7 END clean, 15 of 15 jobs ok; rf on s7rf 4 of 4 jobs ok; long check m35c4 (10:46) equal to m35c3 but for the playable's free bytes (chip -4, fast -8: the patch) and the bench's runs 2 and 4 (16.40 -> 16.32, 9.16 -> 9.22 r/s; runs 1 and 3 equal; the code's layout, EST.): 205 of 205 dumps equal and 165 of 165 MAME-exact in both profiles, the working tree unchanged.
- **hw28** (build/m7/hw28: mug_s44, mug_s44t, mug_s44c_d1, mug_s44r_d1 (the ring test), from m35/s7, s7rf, s7ra; the first packaging, mug_s43 from s6, kept in build/m7/opt/m35/hw28_s43) replaces hw27. The author's answers (2026-12-19, build/m7/hw28/hw28.txt): all ok: B1, L1, L2, L3 (the ring test disk on the 68060: the HUD, the figures and the shaft whole; speed not given), X2, B2, K1; X3 nothing. The author then commits session 33's tree.

### 1.43 Session 34: decisions 115-125 (2026-12-19 / 20)

- **Decision 115** (the author, 2026-12-19, after hw28): deferred 258 (the freeze after grabs on a hammer man, stage 6's area $061) is chased in PUAE only: no MAME input recording and no film will come (the author has finished the game twice more since without the freeze).
- **Decision 116** (the author, 2026-12-19, after hw28: 'please do include the study on the 060 ring slowdown'): the 68060 ring study (deferred 255) is on session 34's list, after 258, 254, 257 / 280 and 269: why the fixed ring is slower than no ring on PUAE's 68060 model (the glass lift $21: 12.55 r/s with the ring, build/m7/opt/m35/cc/rta, PF_RINGALL, against 14.71 without), measured first (the frame's phases with and without the ring on the 060), then a fix with an estimate; the goal is the ring on every CPU if it is never slower than no ring (decision 114 then revised by the author).
- **Deferred 258 in PUAE (decision 115)**: not reproduced. The weapon exit and the freed-while-grabbable exit covered on today's tree (a1200_060, five runs, 213 unplanted frees, 0 stale flags, every link and item slot valid); the 2P exit dropped (the author's hw12 game was 1P); P1's held-item slot ($1728, the flag array's slot 0) found to be the one game-data path into the port's sprite buffer and display registers, no producer found, now watched (W4: 0). The bots stalled at the dining room's crate, so the warehouse was not reached. Details: deferred 258.
- **Decision 117** (the author, 2026-12-19): songs 06 (lead L3), 11 (lead L2 then L1, bass L3) and 0F (lead L3 L5 L6, the tune 1 dB down: L2 above it as on the arcade) by ear; built (snd34; deferred 254); on hw29.
- **Decision 118** (the author, 2026-12-19): the 68060 ring study's proposals: P1a (a counting build) run, failed its 35 % gate (P1 not built); P2 built and applied: the lifts' ring chosen at run time by measurement on every CPU (replaces decision 114's fixed 68020 / 68030 gate); deferred 255.
- **Decisions 119-123** (the author, 2026-12-20, after session 34's unattended evening): 119: measure how much WHDLoad really needs out of 2 MB of fast RAM (decision 51's minimum for the hard-drive install waits for it); 120: 234 (the WHDLoad slave) continues from w234b's note; 121: deferred 283 fixed (the background sets closed beyond the recordings), room found on the disks if needed; 122: 269 waits for the author's check on the A1200; 123: deferred 245 closed (the ending's transition matches the arcade's). Up to three agents at once for 119-121.
- **Decision 124** (the author, 2026-12-20, after col29's diagnosis of the hw29 photos, deferred 284): the colour rule from fast RAM (PAL_R3C + R3C_FAST) IN the product for hw30: decision 83's removal undone in R3C_FAST's form (hw27 C1: the same speed on the 060; 1 MB about -2 %). The product sets: mkset17.sh r3c with X17_DEF='--define R3C_FAST' (build/m7/opt/m36/s36rf); the WHDLoad version with the same defines (mkwhd.sh's DEFINES). The tree's defaults are unchanged (the recipe carries it).
- **Colour findings**: 280 (the shotgun's yellow) and 257 (the dark knife) are the arcade's own item palette sharing (SPR col 4) and glint: no fix (deferred 257, 280).
- **hw29** (build/m7/hw29: mug_s45, mug_s45t from build/m7/opt/m36/s35 = P2 + the songs): replaces hw28. proof7.txt: pftest ring rc 0: RESULT PASS; pftest rpt rc 0: RESULT PASS; pftest off rc 0: RESULT PASS; s35 20:15 END ok p t c g; run26 rc 0 20:47 END clean (15 jobs): chain 060 rc 0 ok, chain f1 rc 0 ok, game 060 rc 0 ok, game f1 rc 0 ok, plain 060 rc 0 ok, plain f1 rc 0 ok, opt rc 0 ok, stage 2 060 rc 0 ok, stage 4 060 rc 0 ok, stage 5 060 rc 0 ok, stage 7 060 rc 0 ok, stage 2 f1 rc 0 ok, stage 4 f1 rc 0 ok, stage 5 f1 rc 0 ok, stage 7 f1 rc 0 ok; chk rc 0 21:51 scen_sharc=0;s11acc_src=0;bench_buildrc=0;bench_emurc=0;ph_chip_onrc=0;ph_fast_onrc=0;accept_fastrc=0;accept_chiprc=1; working tree unchanged scenario/timing/bench SHA-1s: DIFFER: bench/mugbench.adf bench/mugbench_fast.adf chip/exac m2map.py --check: ok, 25 regions ({"checks": "ok", "regions": 25, "subregions": 25, "chip_ 
- **241 and 245 (g241, 2026-12-19, MEASURED)**: two whole bot games on the product set through the three disks to the ending (units in order, swaps 2, 3, 1, no load error): 241 PASS; the ending's hold as MAME's, the wipe after a button press (the game's own) matches the arcade's after its name entry (86 against 84 frames to the next scene). New: background tiles the recordings never showed are missing in play (S5's road crack, S6's wall; deferred 283, the author's word asked).
- **234, the WHDLoad path (w234, w234b, 2026-12-19)**: stopped at its envelope before the slave. The product's fast need (964 KB of ExpMem) exceeds what WHDLoad starts on 1 MB of fast (640 KB): a WHDLoad install does not run on the minimum (EST.): decision 51 needs the author. The HAL / loader's WHD path is written in a scratch tree (WHD=0 byte-identical); the slave, the proofs and the install floppy are left (EST. 6M).
- **Decision 119's result (wm1, 2026-12-20, MEASURED in PUAE)**: the WHDLoad install runs on 2 MB of fast RAM: the game's 968 KB of ExpMem starts with 723 KB free (WHDLoad and a bare boot take about 357 KB of the 2 MB; the OS's chip costs fast one for one); not on 1 MB. So the hard-drive install's minimum is an A1200 with 2 MB of fast RAM (decision 51 to restate: the author), with about 700 KB of room for the author's Workbench (its `Avail` asked).
- **Deferred 283 fixed (decision 121, bg283, 2026-12-20)**: the background sets closed by the ROM's level maps (tools/build/diskset.py level_maps()); 13 tiles added (S5's crack, S6's wall: 1-px slivers at a camera overshoot); disk 3 +299 B; 0 tilemap misses in two whole bot games. Sets build/m7/opt/m36/s36 (P2 + the songs + 283).
- **hw29 (the author, 2026-12-20)**: every item ok (B1, S1-S3: songs 06 / 0F / 11, L1: the lifts with P2, X1); new photos of items in the wrong colours (rec/hw/2026-12-20a: levels 5 and 6) and the chicken / rat dips seen, plus a drop at a still large crate.
- **234 done (w234d)**: the WHDLoad version (MUGW.PRG + Mug.slave + the install floppy, tools/build/mkwhd.sh) in the tree; the hard-drive install's minimum is an A1200 with 2 MB of fast RAM (decision 119's measurement).
- **hw30** (build/m7/hw30, 2026-12-20, unattended): replaces hw29. mug_s46 / mug_s46t = build/m7/opt/m36/s36rf (hw29 + deferred 283 + the colour rule, decision 124: mkset17.sh r3c with X17_DEF='--define R3C_FAST'; only disk 1 differs from s36); mug_s46w_inst.adf = the WHDLoad install floppy (MugWHD.lha inside, LhA level-2 headers; mkwhd.sh with 'PAL_R3C R3C_FAST'; WHD off = the set's payload). proof8.txt (the tree with 283 + WHD + LhA): run 26 END clean (15 jobs); chk m36c2 rc 0, accept_chip rc 1 as in every check since m34c1, the working tree unchanged. proof9.txt (s36rf): run 26 END clean (15 jobs); the WHDLoad smoke runs to the attract, stage 1 and F10 back to the OS: a1200f2 41.34 r/s (w234d's r/w20b without the rule 41.40; the screenshots equal), a1200_060 42.55 r/s uncached (r/w60n 42.75). Every disk byte-equal to the proved set. Run sheet: B1, C1, C2, W1-W7, X1.
- **Decision 125** (the author, 2026-12-20, after hw29): the dips with rats and chickens and the drop at a still large crate: 'do whatever has the most chance of optimising this, even if it requires a study'; then 'include the vans in the speed measurements' (deferred 269).
- **L1, clipped redraws (op1, op2, op2b, 2026-12-20; deferred 269, docs/spr-renderer.md 4.3a)**: a still object that a figure crosses is redrawn only over what changed under it, not whole. Proved exact (the model over about 84k renders; the 12 renderer-exact sprtest jobs on the Amiga); PUAE A/B: every stage faster on a1200f1 (+3.8-9.5 %) and a1200_060 (+2.6-20.5 %), the vans +8-23 %, the crate up to +23 % (a1200f1), one stage 4 crate scene -8 % on the 060 (open). On by default in the tree (spr.s SPR_L1; --define SPR_L1OFF: off; the lead, under decision 125: the author's A1200 run decides). 576 bytes of resident code (the product with the colour rule: 1,608 bytes left).
- **hw31** (build/m7/hw31, 2026-12-20, unattended): replaces hw30 (hw30 = the same without L1, kept for the run sheet's L2). mug_s47 / mug_s47t = build/m7/opt/m36/s37rf (s36rf + L1, on by default in the tree; only disk 1 differs from hw30's); mug_s47w_inst.adf from build/m7/opt/m36/whd47 (mkwhd.sh with 'PAL_R3C R3C_FAST'; WHD off = the set's payload). proof10.txt: run 26 END clean (15 jobs); the WHDLoad smoke runs to the attract, stage 1 and F10 back to the OS: a1200f2 42.44 r/s (hw30's 41.34), a1200_060 44.55 (42.55), the screenshots equal but one (the frame at F10 on the 68020: a later animation frame, the renders faster); the long check m37c1 rc 0 on the tree with L1 (05:01-07:01): 205 / 205 dumps equal and renderer exact 165 / 165 on both profiles, accept_chip's build_play rc 1 as in every check since m34c1, the bench 16.65 / 16.55 / 9.43 / 9.34 r/s against m36c2's 16.33 / 16.40 / 9.24 / 9.16, the working tree unchanged. Every disk byte-equal to the proved set. Run sheet: B1, C1, C2, L1-L3, W1-W7, X1.
- **hw31 (the author, 2026-12-20, rec/hw/2026-12-20b; the A1200 with the TF1260 IN: 68060, 128 MB fast RAM, OS 3.2.2.1, WHDLoad 18.6, LhA 2.15)**: ok B1, C1 ('perfect now': the colour rule fixes every photo of hw29), L1 (the crates and vans), L2 (stage 4's crate against hw30), L3 (the chickens' and rats' dips smaller), W1-W4, W6 (the quit key back to Workbench, a second start), W7 (CUSTOM1=1 the same on level 1), X1. NO: C2 (level 6 slows down noticeably when pick-ups land with the colour rule: its cost not yet nailed, deferred 284) and W5 (the WHDLoad version loads faster than the floppies but not near-instantly: no unit kept (the attract reloads even with 128 MB), several seconds of LOADING bars with PRELOAD on, UNPACKING shown only at a load's end; deferred 234). New (the author): a slowdown with the bomb carrier near the barriers that must be smashed, the barrier perhaps briefly in a wrong colour; stage 5's vertical scroll down into the underground and back up choppy; the unit files' names ('+', '~') questioned; the WHDLoad install to read like whdload.de's, the quit key not named as F10, icons (the drawer's left to the OS, a README icon, a style that works across OS versions, the game's icon); a loading screen at boot (several seconds of black and silence before the first bar).

### 1.44 Session 35: decisions 126-127; four measurements; fast WHDLoad loads, the rename and the install; hw32 (2026-12-20; MEASURED unless EST.)

- **Decision 126** (the author, 2026-12-20, session 35's list and about 12:20, after hw31 W5): the WHDLoad loading fix: option (b), the install converts every data file once (no Shrinkler at a load) and runs the bank's packer, so a WHD load only copies; the LOADING band only when a load is slow; on WHDLoad 18.6 (the A1200's) PRELOAD is the keep (WHDLoad 20's ws_MemConfig not used); the unit files' '~' rename in the same change; the install worded like whdload.de's current installs, the quit key named as WHDLoad's QuitKey; a boot loading screen made with Layer.
- **Decision 127** (the author, about 12:35): the colour rule's levers wait for all four measurements; no fix is built without the author's word.
- **The four measurements** (one agent at a time, no fix built): the colour rule at level 6's pick-ups (hw31 C2): deferred 284's session 35 part; the bomb carrier: deferred 285; level 5's vertical scroll: deferred 286; the stacked dwarves: deferred 287 (the arcade's rule). The carrier comes in stages 1 (twice), 2a, 3b, 4a, 5a and 6a (the author's correction; the lead's scan of full2).
- **Fast WHDLoad loads (deferred 234, decision 126)**: MugConv at install time (src/whd/conv.s, tools/build/whdconv.py), the WHD path for converted files (src/whd/mug.s, src/hal/tl.s, bank.s, load.s, all under WHD), the band after 25 frames. Stage 1's load: a1200_060 PRELOAD 14.08 -> 1.24 s, a1200f2 33.5 -> 2.34 s (build/m7/opt/m37/lead/p4_sum.txt, p5_sum.txt); r/s unchanged.
- **The rename**: the disks' unit files '~' -> '.' (tools/build/diskset.py): payloads byte-equal; sets build/m7/opt/m37/wbb/s1 (p t c g, all verify PASS).
- **The install** (wi5, wi5b): tools/build/whdinst.py, tools/build/mkwhd.sh (--capture), src/whd/README, the slave's info string, tools/amiga/icon.py, tools/build/whdicons.py; details in deferred 234. The README now says tested with WHDLoad 18.6 and about 3 MB on the hard drive.
- **The boot picture with Layer**: not started; Layer's connection for this repository is pending (its MCP server is set up for another project only).
- **Proofs** (build/m7/opt/m37/lead/proof35.txt): run 26 on wbb/s1: END clean (15 jobs); the long check m38c1 on the tree (15:23-16:56): accept fast PASS (86 jobs, no unexpected exit code), 205 of 205 dumps equal, 165 of 165 renderer-exact and MAME-exact; accept chip only build_play rc 1 (as every check since m34c1); the scenario / timing / bench SHA-1s differ as in m37c1; playable free bytes chip 21,308 / fast 20,020; bench 16.648 / 16.551 / 9.425 / 9.340 r/s (m37c1's); the working tree unchanged. The WHDLoad smoke runs on the install build (p5): the same frames and loads as p4. romguard OK on the 12 changed source files.
- **hw32** (build/m7/hw32): replaces hw31. mug_s48 / mug_s48t = build/m7/opt/m37/wbb/s1 (p, t: hw31's game with the renamed files, M5's sound set, mkset17.sh r3c with X17_DEF='--define R3C_FAST'); mug_s48w_inst.adf from build/m7/opt/m37/wbb/w48b (mkwhd.sh with 'PAL_R3C R3C_FAST'; WHD off = the set's payload). Run sheet: the renamed disks (B1, B2), the install over hw31's (Delete), the conversion's time, the drawer's icons, the loads with and without PRELOAD, Skip (W1-W7).

### 1.45 Sessions 35 (later) and 36: decisions 128-130; the loading picture, the icon, levers 2, 3 and 5, r3cf; hw32 rebuilt (2026-12-20 / 21; MEASURED unless EST.)

- **Decision 128** (the author, 2026-12-20 about 19:15): the loading picture as a boot stage: MUG.PIC on disk 1, read and shown before MUG.PRG; over the picture only the progress bar (no band, no text), close to the picture's bottom; every other load keeps the band; under WHDLoad the picture held until a button or 10 s.
- **Decision 129** (the author, 19:00 and 23:00): the colour rule's levers go into hw32, each only if its look and speed proofs pass: levers 2, 3 and 5; lever 4 skipped ('A').
- **Decision 130** (the author, 23:00): the WHDLoad blink on the 2 MB minimum accepted (PRELOAD has no room there; the icon carries it): deferred 234, src/whd/README.
- **Decision 131** (the author, 2026-12-22, hw32c D4): under WHDLoad the loading picture is no longer held for 10 s or a press: the bar's fill on a 68060 keeps it on screen long enough (ld_hold removed; deferred 234).
- **Decision 132** (the author, 2026-12-22): the A500 version is parked until the repository has gone public and a first release is made. It will be made, but its sprite / tile engine is to be developed independently, as an engine other games will need too, not inside this port.
- **Decision 133** (the author, 2026-12-22): the stage 6 knife drawn in the can's colours is the colour rule's own give-way (20 palettes for 16 banks there); 'pick-ups never give way' is not built (modelled: it moves the errors to signs and backgrounds and leaves the knife wrong; deferred 284).
- **Decision 134** (the author, 2026-12-22): built next, one agent at a time: 286's cheaper full redraw (lever 2), 240's sound read overlapped with the bank's unpack, 269's pinned environment tiles; then the loose ends and the release's preparation; up to 50M more tokens for the round. deferred.md to be kept grouped into done and to do.
- **The loading picture** (agents lp, lp2, lp3; build/m7/opt/m37/lp3_note.md): art/loading.png (320 x 256, 64 colours, made with Layer: art/README.md) packed as MUG.PIC (52,280 B) on disk 1 (free 62.0 -> 9.0 KB; disks 2 / 3 unchanged). The bootblock's new stage (src/boot/lpic.s, src/hal/lpic.i, tools/build/lpic.py, diskset.py; the bootblock 175 B free) reads and shows it; MUG.PRG then loads under it with the bar over the picture's foot (rows 244-251, 24 steps; er_on / er_off). The picture from 7.68 s after power-on on the a1200f1 (6.84 s on the 060, 5.76 s on the 030), on screen 65.4 / 50.2 / 44.1 s, exact, no black gap, no torn frame. Under WHDLoad: held 499 frames (9.98 s) or until a fire / key release (ld_hold; the press swallowed); removed after hw32c (decision 131): the picture ends with the initial load.
- **The icon** (the lead; tools/build/whdicons.py, tools/amiga/icon.py): the title logo on its brick wall at rest, the logo alone when selected; the classic planar images unchanged (73 x 41). The colour images were 152 x 87 in 255 colours + grey and did not show on the author's Workbench 3.2.2.1 (hw32 W3); since session 36 they are 76 x 44 in 63 colours + grey, about the size of other WHDLoad icons, and the Install checks its copies of the slave and the icon (deferred 234). hw32 B1: the picture about 18 s after power-on with the TF1260: its Shrinkler unpack ran with Kickstart's caches (deferred 289); since then MUG.PIC is packed with ZX0 (55,550 B; disk 1's free blocks 16 -> 10): in PUAE the picture 4.36 s after power-on on the a1200f1 (was 7.66), 3.84 s on the 060 (6.82); under WHDLoad 11.2 s earlier on the 060. hw32b: the picture 3 s after power-on; the wait before the bar was the boot's image unpack with Shrinkler's contexts in chip RAM (deferred 290), now on the loader's fast stack (PUAE, the program's start to the bar: 11.9 -> 3.6 s on the 060, 12.7 -> 8.7 s on the a1200f1, 12.2 -> 3.6 s under WHDLoad on the 060); the Install's choice for an existing drawer: Delete / Over / Cancel.
- **Lever 2** (agents lv2, lv2b): R3c's state head in fast RAM under R3C_FAST: deferred 284. Its relocation reserve first failed m2accept's playable build (M2_DEFINES not counted); fixed in m2.py.
- **Lever 3** (agent lv3): stable rider banks (R3C_HYST 2; --define R3C_KEEPOFF: the old pick): deferred 285.
- **Lever 4** skipped (decision 129): its ceiling after lever 3 about 0.05 frame a render on the 060, 0.15-0.2 on the a1200f1.
- **Lever 5** (agent lv5, build/m7/opt/m37/lv5_note.md): BUILT (session 36, decision 129; src/hal/r_main.s, R3C_FAST builds only; --define R3G_EVERY: off; R3G_K = 8 by default): al_r3g keeps its last give-way result for at most R3G_K renders while the on-screen slot set stands, and the FG / BG masks while both windows stand still; the sprite masks are worked out every render (they animate); 24 B of state in the fast page after PM's head. Holding the give-way choice alone gained almost nothing: the masks are nearly all of al_r3g's cost. Stage 6 bot runs, renders matched on slots, pieces and tile misses (build/m7/opt/m37/lv5/fl5.txt): al_r3g a1200f1 37.0k -> 14.4k CCK a render, a1200_060 16.2k -> 6.0k; a1200f1 at 17-19 slots 10.50 -> 12.71 r/s (4.76 -> 3.94 frames a render), 20+ 10.26 -> 12.17; a1200_060 at 17-19 16.73 -> 17.04 (the rule does not pace the 060's renders there). Look (--rgb, build/accept/s35rgbB before, the scratch copy's s35rgbA after; 10 jobs, 12,672,000 pixels): colour-error pixels 0 -> 0; overflow pixels 0 -> 1 (one pixel of a left-out rider slot in one frame, exact_duo1_stage1 vbl 6226: the class the rule allows; whether the held choice or the held masks caused it was not studied, R3G_K not varied); 205 of 205 dumps equal and 165 of 168 renderer- and MAME-exact, as before; accept PASS (86 jobs, 328 conditions). The lead applied it on these proofs (the colour error unchanged); the pen-mode accept on the tree (build/accept/s36lv5a): PASS (86 jobs, 20 controls, 328 conditions); resident free bytes p / t / c / g 956 / 868 / 1,024 / 456 (208 B below lever 3 alone). Agent lv5: 68 requests, 9.06M (stopped by its guard before its last steps; the lead finished the diff, the sets and the pen-mode run).
- **r3cf**: the debug halt's R3c save moved above the 68040 / 68060 MMU tables (deferred 288; proof builds only).
- **The WHD build's room** (session 36): lever 5 pushed the WHD build 72 B past the HAL region; under WHD the trackloader's floppy routines are left out (src/hal/tl.s; dead there): 1,380 B free; the floppy builds unchanged (deferred 234).
- **Proofs** (build/m7/opt/m37/lead/proof36.txt): the product sets lead/s36 (mkset17.sh r3c, X17_DEF='--define R3C_FAST'): END ok p t c g, verify PASS, resident free bytes p / t / c / g 956 / 868 / 1,024 / 456; lever 5's pen-mode accept build/accept/s36lv5a (PAL_R3C R3C_FAST): PASS (86 jobs, 20 controls, 328 conditions); run 26 on lead/s36: END clean (15 jobs); the long check m39c1 (lead/chk36.sh: chk.sh with m2accept through m2cap.py; 11:01-12:14): accept fast: every check passes and every control fails but the tree key (arc/.DS_Store rewritten by the Finder during the run: not a ROM, not a build input), 205 of 205 dumps equal, 165 of 165 renderer-exact and MAME-exact; accept chip: build_play rc 1 and its ADF item, as m38c1's; playable free bytes chip 21,308 / fast 20,020; bench 16.648 / 16.551 / 9.425 / 9.340 r/s (m38c1's: the bench build takes no R3C_FAST); the working tree unchanged. The install floppy then failed (the WHD build 72 B past the HAL region): whdfit (above); after it (lead/post36.txt) the sets again (lead/s36b): payloads p / t / c / g byte-equal to s36's; the install floppy lead/w49b (= whdfit's, WHD 1,380 B free); romguard OK on the changed files.
- **hw32 rebuilt** (build/m7/hw32; the earlier mug_s48 files moved to build/m7/hw32/pre36): mug_s49 / mug_s49t = lead/s36 (p, t; M5's sound set), mug_s49w_inst.adf = lead/w49b; RUN_SHEET.md: B1-B2 (the picture at boot), C1-C2 (level 6's pick-ups, the bomb carrier), W1-W7 (the icon, the hold, PRELOAD); hw32.txt; sha1.txt.

### 1.46 Session 37: 286's cheaper full redraw, 240 (a)'s overlapped sound read; 269 (c) and 284's pick-ups measured (2026-12-22; MEASURED unless EST.)

- **The knife** (deferred 284, decision 133): the stage 6 knife in the can's colours is the colour rule's own give-way; 'pick-ups never give way' modelled (the knife unchanged, more FG / BG frames wrong), not built.
- **286, lever 2** (agents vs2, vs2b; src/hal/pf.s, tools/amiga/pftest.py; --define PF_SCN1OFF: the old code): on a scene render the cells go straight into the target and the clean copy is refreshed on the next render. Level 5's descent 11.5 -> 14.9 r/s a1200f1, 12.6 -> 16.1 a1200_060; the climb 7.6 -> 9.5, 11.2 -> 14.2; the look equal; accept s37vs2 PASS.
- **269 (c)** (agent pin): the rats' and chickens' pinned tiles: at most about +0.06 r/s at S4's dip; the room it costs outweighs it: not built.
- **240 (a)** (agents ovl, ovlb; src/hal/bank.s, hal.s, load.s; --define LD_SNDSEROFF: the old order): a unit's sound files read and unpacked in the bank fill's pipeline: a floppy stage change 7.0-8.4 s shorter on an A1200 + 1 MB (S1 -> S2 69.17 -> 60.80 s), 3.8-3.9 s on a 68060; accept s37ovl PASS; deferred 240.
- **Order** (the author, 2026-12-22): the loose ends in session 38, before the next hardware run; then the release's preparation.

### 1.47 Session 38: the loose ends, decisions 135-139, hw33 (2026-12-22 / 23; MEASURED unless EST.)

- **Decision 135** (the author, 2026-12-22): 231 closed unbuilt (in the product the 68060 reads a track in 301 ms, the A1200 + 1 MB in 307); LD_AUTO's three whole-load retries after a read error kept.
- **Decision 136** (the author, 2026-12-22): 265 left open with the probe's figures, no fix now (an uncounted shown column in stage 4 only; a palette only there in 1 render of 179,774).
- **Decision 137** (the author, 2026-12-22): the WHDLoad install's default drawer and its program named MugSmashers (the drawer, the slave, the icon; deferred 234).
- **Decision 138** (the author, 2026-12-23): 271 closed on PUAE's proof: the 68020's 8 px sea step cannot be seen on the author's hardware (no A1200 board with fast RAM that keeps the 68020); the 68060's 4 px was seen in hw25.
- **Decision 139** (the author, 2026-12-23): t230's sightings (b) and (c) addressed: a missing disk (TE_NODISK, TE_CHANGED, TE_NOTMNT) gets the insert prompt at once, in the boot's load and at a unit change, without the read-error text or the LD_AUTO tries (src/hal/load.s ld_out, .fset, .eins; --define LD_INSOFF: the old code; not under WHD). PUAE-proved on a1200f1 and a1200_060 (the prompt 2 frames after the pull; the wrong disk keeps it; the right one loads); +72 bytes of resident room (g 56 B free).
- **The loose ends** (the lead and one agent at a time; deferred.md): 228 OBSOLETE; 229 fixed (src/bench/mfm.s: the sync word in front of BS_RAW, the DMA at BS_RAW+2; forced, 23 reads for 23 tracks, was 46; the product payload byte-equal); 230: every failure path the product can reach PROVED in PUAE (hw33's E1 left); 231 measured and closed (decision 135); 262 a room watch (g 128 B free); 265 measured (decision 136); 278 DONE; 163 (snd.s's comment), 189 (the chip acceptance: m2.py's s1 store check, stores.py's capture lock, m2accept's chip comparison; the first chip PASS since 2026-12-05), 190 (s4acc's quit check), 78 (the fast --dump build assembles); deferred.md's 33 'to check' items and its head / text mismatches settled by a checking agent; section D's preamble shortened.
- **Run 26's chain check** (deferred 240): lt9t.py's sound check 15 s after the chain cannot hold under 240 (a)'s order (the BANK_TEST chain's next change copies the next unit's tables 2-7 s after a load, with Paula off); lt9t5.py / run26_5.sh (build/m7/opt/m39/lead) check each unit until the next unit's load replaces it: 15 of 15.
- **Checks** (build/m7/opt/m39/lead/go38.txt, go38b.txt): romguard OK; the product sets lead/s38 END ok p t c g, their payloads byte-equal to 2faf92c's; the install floppy; run 26 15 of 15 (r26c, and r26d for the chain f1 job); the long check m41c1: the bench as m40c1 (16.690 / 16.606 / 9.423 / 9.433 r/s), s11acc 0 FAIL lines, accept fast PASS, accept chip PASS after 189's follow-ups (s11m41c2chip); the WHDLoad install in PUAE (the real Install, then WHDLoad from the new drawer to stage 1).
- **After the author's answers** (2026-12-23; build/m7/opt/m39/lead/go38c.txt, go38d.txt): decision 139 built (the old code's four payloads byte-equal to 2faf92c's; the new sets lead/s38n2: disks 2-3 byte-equal to s38's, the install floppy byte-equal to mug_s54w_inst; t230's ej / bej on both machines PASS; run 26 15 of 15, r26f); s4acc's baseline refreshed (scen_sha --write, 26 ADFs; the S7 chain ok); 271 closed (decision 138); src/whd/README's memory line (the author, 2026-12-23, no measurement asked): 'Requires: ... 2 MB OtherMem (+3 MB for PRELOAD)' and the PRELOAD paragraph (about 3 MB more fast RAM, 5 MB in all; with less, part of the files): EST. from decision 119's measurement (2026-12-20: 723 KB free at the game's start on 2 MB of fast, 2,771 KB on 4 MB; Preload leaves 70-80 KB) and the installed data drawer (2,989 KB, MEASURED on r54's install): a whole preload needs about 4.3 MB of fast after a bare boot, more with the chip a Workbench holds; the install floppy rebuilt as mug_s56w_inst (build/m7/opt/m39/lead/w56; its archive's files byte-equal to mug_s54w_inst's but MugInst/README).
- **hw33** (build/m7/hw33): mug_s55 / mug_s55t (lead/s38n2's p and t, M5's sound set; disks 2-3 byte for byte mug_s53's, which the author had begun with: pre55/), mug_s54w_inst (the MugSmashers names); RUN_SHEET.md: L1-L2 (level 5's lift), T1-T3 (the stage change times), E1 (a disk pulled during a read), P1, B2, W1, X1.
- **hw33's results** (rec/hw/2026-12-23a; the TF1260 in): L1 / L2 ok (286: level 5's scroll smoother), T1 ok (3 / 11 / 23 s), T2 ok (stage 1 -> 2 27 s, LOADING then briefly UNPACKING, the music from its start), T3 ok (2 -> 3 14 s, as before) (240 (a)); E1 / E2 ok on the earlier disk 1s (230: the old code's texts and prompts; decision 139's prompt not yet on the A1200; DF1 not testable on the author's drive); P1 no (160: the pause stops the music on the A1200, PUAE's proof not borne out; the author accepts it); B2 ok (191); W1 ok (234: the MugSmashers install and start); X1 ok. 160, 191, 240 and 286 closed.

### 1.48 Session 39: the release's preparation, decisions 140-149 (2026-12-23 / 24; MEASURED unless EST.)

- **Decision 140** (the author, 2026-12-23): the port's own code and documents are licensed under the GNU GPL, version 3 or (at the user's option) any later version (GPL-3.0-or-later; LICENSE, the FSF's text, sha256 3972dc97...); the third-party code keeps its own licences (NOTICE: Shrinkler's decompressor in src/hal/shr.s, unzx0_68000 in src/boot/lpic.s and, altered, src/hal/gfx.s, ymfm in tools/ext). The README credits the author as kurtz988am.
- **Decision 141** (the author, 2026-12-23): the first public release is "Mug Smashers AGA" version 0.9 (beta): the source only, on GitHub, no disk images anywhere (as the project's goal always said: the disks hold ROM content). The public repository starts as a fresh one from the release tree, as one commit; this repository stays private with its history.
- **Decision 142** (the author, 2026-12-23): NOTICE (the credits and the third-party licences, 3,067 B of ASCII) goes on disk 2 as a plain FFS file outside the trackloader's table (tools/build/diskset.py NOTICE_DISK: the game never reads it, every game file keeps its place; disk 2 55 blocks free); the WHDLoad Install leaves it out of the data drawer (tools/build/whdinst.py: Copy ~(MUG.PRG|DISK.TOC|NOTICE)). The version shows in the WHDLoad splash (src/whd/mug.s: name 'Mug Smashers AGA', info 'Version 0.9 (beta)') and in src/whd/README.
- **Decision 143** (the author, 2026-12-23): 250 closed: the public texts make no claim about the ROMs' provenance (the author: the game is sold today, claims must be prudent). The study moved to private/ (gitignored); the tracked mentions reworded (docs/analysis/sound.md 0, 3, 7, 9; m5-design, feasibility, STATUS, tools/analysis/sound_z80seq.py's docstring): the sound program is described as a sequencer driver, its origin not discussed.
- **Decision 144** (the author, 2026-12-23): the build must work from a fresh clone and the builder's own ROM set (deferred 291). An open() trace of the product build (build/m7/opt/m40/trace) found gitignored inputs made over many sessions; the design: the ROM-free lists tracked (each unit's tile numbers, the balance figures, song 0A's role edit as a tracked step), everything that holds ROM content rebuilt from the ROMs by tracked tools, no MAME (at most for the install's icon). The alternative, replaying the author's recordings in MAME on every build (about 30 min plus 1.5-2 h of video captures, EST.), was declined. The map so far: build/m7/opt/m40/map40/facts.md (MAME 0.289 deterministic: the usage lists rebuilt byte-equal from re-runs).
- **Decision 145** (the author, 2026-12-23): the release disks and hw34 in session 39; the prepare step in a fresh session 40, proved to give disks byte-equal to session 39's set, so that hw34's disks are the release's; publishing waits for it.
- **The texts** (deferred 3, 72): README.md (what the port is, the machines, the build in outline: its section is final after 291, the layout, credits, licence), NOTICE, LICENSE, docs/README.md (where to start in the documents; the working notes' shorthand). romguard OK on each.
- **The public repository's checks**: romguard --all OK (283 tracked and new files); the history (86 commits) never held a ROM, disk-image or recording file, its largest blobs are docs/deferred.md's versions (report only: the public repository starts fresh); the tree's only binary file is art/loading.png (42,708 B, new artwork; it shows the game's characters); no personal paths or addresses in any tracked file; .gitignore covers the ROMs, build/, rec/, tools/src-ext and now private/.
- **The verification batch** (STATUS.md, "Deferred independent verifications"): nothing in it tests the release disks; left for later: the bench disk's leftovers (the floppy writer's planted faults, the long 060 session, the AmigaOS sequence), performance item 4's open mechanisms and parts, M5's NOT SHOWN clauses (deferred 165), M4's two PUAE checks (116, 136). The release's own checks are the cumulative ones below.
- **docs/arcade-hardware.md** (new, agent hwdoc): the arcade board in one page (the CPUs, the memory map, the video, the sound, the inputs, what each means for the port), from MAME 0.289's listing and the analysis documents; linked from docs/README.md.
- **Checks** on the final tree (build/m7/opt/m40/lead/go39a.txt): the four sets (mkset17 with R3C_FAST: p / t / c / g) verify PASS with bfit 9 fits (resident free 556 / 468 / 632 / 56 B); disks 1 and 3 of p byte-equal to hw33's mug_s55_d1 / d3, t's disk 1 to mug_s55t_d1; disk 2 against mug_s55_d2: NOTICE new, every other file's content and place unchanged, the FFS check clean; the install floppy (mkwhd) 1,394 blocks free, its Install run in PUAE (a1200f2) to the end (MugConv 98 files, 124 s), the drawer checked file by file (w57/check2.log ALL PASS: 100 files in data/, the 98 converted equal to whdconv.py's, no NOTICE); run 26 15 of 15 clean; the long check m42c1 against m41c1: every rc 0, the 26 ADFs' SHA-1s ok, s11acc 0 FAIL lines, accept fast and chip 86 jobs each with no unexpected exit (205 of 205 dumps equal, the mutations caught), the bench equal to the digit (16.690 / 16.606 / 9.423 / 9.433 r/s); romguard OK on every changed and new file.
- **hw34** (rec/hw/2026-12-24a; the TF1260 in; build/m7/hw34, mug_s57*, mug_s57w_inst), the last hardware run: R1 3 / 11 / 23 s (as hw33), R3 the stage change 23 s with stage 2's music from its start, R4 NOTICE readable from a Shell; E1 / E2 the insert prompt at once on the A1200 (decision 139; 230 DONE); C2 6a's bomb carrier ok; W1 the install, W2 with PRELOAD the splash's name and version, 7 s to the title, 3 s a stage change; W3 without PRELOAD 15 s to the title, the picture black for a moment at each read (21 before the title, 13 to stage 1, about 20 to stage 2: WHDLoad switches to the system for each file not preloaded, whatever the memory: its own documentation; the run sheet's 'with the TF1260's memory it should not' was wrong); G1 na: the run sheet put 258 in stage 7 (the item's first wording; session 31 placed it in stage 6b).
- **Decision 146** (the author, 2026-12-24): hw34 C1, stage 1's second bomb carrier: the barrier, then the bystander beside it, briefly in wrong colours (lime edges, grey hair; the author's photos in rec/hw/2026-12-24a): the colour rule's give-way at 18 palettes against the display's 16, its class as in decision 133, accepted; README.md states the limit; 285 DONE.
- **Decision 147** (the author, 2026-12-24, after hw34 R4): no year for the arcade game in any text (MAME lists it as 1990 with a question mark; the author knows of a 1992 magazine preview): README.md, NOTICE, docs/feasibility.md, docs/arcade-hardware.md.
- **Decision 148** (the author, 2026-12-24): hw34 W3's remark (under WHDLoad without PRELOAD, fire held to speed up the map, the player seemed to enter the stage punching) checked in PUAE in session 40 (deferred 292, EST. 2-4M).
- **Decision 149** (the author, 2026-12-24): the follow-ups in session 39: the texts (146, 147, src/whd/README's PRELOAD paragraph: a file not preloaded is read when needed, with a black moment at each read) and the release set rebuilt as build/m7/opt/m40/s58 with the install floppy w58; session 40's prepare step proves its disks against s58 / w58. Checks (build/m7/opt/m40/lead/go39b.txt): the four sets verify PASS with bfit 9 fits and the same payloads as s57's (p 9f0c07fe...); every disk but disk 2 byte-equal to s57's; disk 2 differs only in NOTICE's content (no file moved, the FFS check clean, NOTICE = the tree's), the manifests only in disk 2's SHA-1; the install floppy w58 1,394 blocks free, its archive differing from w57's only in MugInst/README (= src/whd/README); romguard OK on every changed file.

### 1.49 Session 40: 292, the prepare step, version 0.9.1, decisions 150-152 (2026-12-24; MEASURED unless EST.)
- **292** (hw34 W3: under WHDLoad without PRELOAD the player seemed to enter a stage punching, no button pressed,
  after a button was held to speed up the map; PUAE, build/m7/opt/m41/p292): the author played with the right Alt
  key (Button 1 of player 1's keys). The keys are kept as a bitmap by the keyboard interrupt; a key released while
  WHDLoad has switched to the system for a file read loses its key-up (the event goes to the system): released
  just before the stage's load, the key stayed down through the stage's start (to its frame 1,200 at least), so
  Button 1 was held when the player could act. Released during or after the reads, or from the floppies (no
  switch), the key-up was seen. The joystick is read from the hardware every frame: not affected; with fire held
  into the moment of control the 1-button scheme sends its fourth move (Buttons 2 + 3, the spin) at once, as
  designed (the move waits until he can act). Fix (src/hal/tl.s tl_whd): the keys' bitmap cleared after every
  call of the slave's services but find (the calls that may switch); --define WHDKEYOFF: the old code (MUGW.PRG
  byte-equal to w58's). WHD only: the floppy payloads byte-equal. PUAE: released just before the load, the
  bitmap clear from the map's read on, no key held at control; a key still held across a read reads up until
  pressed again.
- **Decision 150** (the author, 2026-12-24): 292's keyboard fix only; the joystick's fourth move at the moment of
  control left as designed.
- **Decision 151** (the author, 2026-12-24): the release is "Mug Smashers AGA" version 0.9.1 (beta) (NOTICE,
  README.md, src/whd/README, the WHDLoad splash); a tag v0.9.1 and a GitHub release on the public repository, made
  by the author (the fresh repository of decision 141).
- **The prepare step (deferred 291, decisions 144-145)**: the graphics' tile lists tracked as tools/build/usage.txt
  (tools/build/usage.py export / check: each unit's sprite and background tile numbers, the recordings' JSON
  merged; diskset.py reads it, the disks byte-equal); the sound chain re-run from the ROM (agent snd41,
  build/m7/opt/m41/snd41/facts.md): sound_z80seq, songc, ymrender's build, songm, songs, oki --used, instr make
  --played --attack auto (11025 / 8363 / 5512), song 10's release (tools/sound/s10port.py, session 35's step,
  decision 109), the roles' check (tools/sound/roles.py); the figures measured once and kept in
  tools/sound/measured (balance, ident, linebal, played.json, oki_used.json, s10_slopes.json: numbers only; a
  re-run of ident / linebal does not reproduce them: 0 and 2 of 18 equal). tools/prepare.sh (the ROM check, the
  sound, the manifest, the icon's 900-frame MAME capture when MAME is there) and tools/build/release.sh OUT (the
  product build, the disks, the install floppy, sha1.txt). The proof: a fresh tree (the 334 tracked and new files),
  tools/setup.sh 68 s, the venv 8 s, prepare.sh 114 s, release.sh 355 s (the packers' cache cold): disks 1-3 and the
  install floppy byte-equal to s59 / w59. Small fixes found by it: m2.py made build/m2's file before the folder
  existed; mkwhd.sh's md5 for Linux; ymrender's compiler ${CXX:-c++}.
- **Decision 152** (the author, 2026-12-24): romguard's sound manifest (tools/sound/manifest.py) leaves out the files
  byte-equal to a tracked list of tools/sound/measured (inputs prepare.sh copies into build/, not the pipeline's
  outputs); romguard's other checks still read the lists (OK). The lead also left out m2.py's *.work folders under
  build/m5 (an M5 experiment's program builds: their listings repeat m2.py's own text, four false matches after the
  manifest's rebuild) and matched the port's own disk images (*.adf) and memory dumps (*.chip) left under build/m5
  by their SHA-1 only, no 64-byte windows (two of the source's own tables, hal.s's keyboard rows and sndplay.s's
  semitone steps, matched them; their sound is in the indexed pipeline files; the window index 388 -> 12 MB): for
  the author's review. romguard --all OK (334 files).
- **The release set**: build/m7/opt/m41/s59 (fix 1 and 0.9.1; mkset17 r3c with R3C_FAST): the four payloads
  byte-equal to s58's, disks 1 and 3 byte-equal, disk 2 differing only in NOTICE (the version); the install floppy
  w59: its archive differs from w58's in README, MUGW.PRG (fix 1) and the slave (the version); the Install in PUAE
  ALL PASS (10 checks, no NOTICE in the drawer), WHDLoad from the installed drawer without Preload to stage 1 and
  back. SHA-1s: d1 88b16772..., d2 2352957d..., d3 d26d5dd5..., install 2e065c7a... (README.md lists them).
- **A disk builder on itch.io (deferred 293, the author's question)**: analysed, not decided
  (build/m7/opt/m41/itch/builder-feasibility.md): the Ghouls 'n Ghosts builder is a Windows program that applies a
  fixed recipe to one ROM and checks the release's checksums; ours must run the conversion and the packing on the
  user's machine (packed files mix our bytes and the ROM's). Recommended: a frozen Python application per platform
  with the native helpers, after a measuring step (Linux and Windows builds compared with s59).
- **The long check** m43c1 (build/m7/opt/lead/m43c1/result.txt) as session 39's m42c1: every rc 0, the 26 ADFs'
  SHA-1s ok, s11acc 0 FAIL lines, accept fast and chip 205 of 205 dumps equal, the bench figures equal.

### 1.50 Session 41: the web builder's measuring step, decisions 153-154 (2026-12-24; MEASURED unless EST.)
- **Decision 153** (the author, 2026-12-24, after session 40's report): no hardware check for 292's fix (PUAE's
  proof stands); the disk builder (deferred 293) GO, in its own repository, reusable by the author's other projects,
  each project keeping its recipe and its own build in its own repository; the route: a web page that builds
  everything in the visitor's browser (nothing uploaded), after the prototype of the author's HKM project (its Python
  build run unchanged under Pyodide, vasm compiled in the browser from its author's unmodified source archive), in
  place of the native packages of the feasibility analysis; the measuring step first (session 41). The author's test
  machines: a Windows 10 PC and an Apple Silicon MacBook Air (a browser check each).
- **The web builder's measuring step** (deferred 293; build/m7/opt/m42/measure41.md, not tracked): vasm 2.0g
  (http://www.compilers.de/vasm.tar.gz, Volker Barthelmann's snapshot of 14 Dec 2026, SHA-256 45a00dd9...; tools/setup.sh's
  sun.hasenbraten.de address answers 404, its web.archive.org fallback 200) built with its own Makefile, and a fresh
  tree's cold and warm releases with 2.0g in place of 2.0f: disks 1-3 and the install floppy byte-equal to s59 / w59;
  all 32 vasm runs equal in output, listing, messages and return code. tools/prepare.sh's Python steps under Pyodide
  314.0.8 (CPython 3.14.2, numpy 2.4.6; natively 3.15.3, numpy 2.5.5) in Node, ymrender's native outputs served by a
  process shim of our own: 1,151 of 1,170 files byte-equal, the 19 others songm's per-channel analysis cache
  (a timestamp and spectral centroids in the last digit) and the manifest's SHA-1s of it; every file made from them
  equal; the Python about 1.1x native, Node's peak 943 MiB. Shrinkler, ZX0 and ymrender compiled to wasm32-wasip1
  with YoWASP's clang in Node (Shrinkler and ymrender with -fno-exceptions): byte-equal to the native tools on the
  release's blobs and on all 329 ymrender schedules; Shrinkler 1.17-1.6x native, ZX0 1.4-2x, ymrender 1.0x (Node's
  own WASI crashed on a growing memory: the shell's WASI layer to be checked on that case). The cold release:
  326 s, Shrinkler 100 calls and 1,261 s of CPU, ZX0 one call (the loading picture, 54-58 s, on every build); in a
  browser EST. about 30 min serially, about 10 min with 6 Web Workers, about 1 min for a second build from the
  browser's storage. A draft of the generic shell (build/m7/opt/m42/web-builder-draft.md): the page, the worker,
  the process shim, the WASI layer, vasm compiled in the browser, a worker pool by collect-and-rerun, persistent
  caches; each project's recipe (inputs with acceptance rules, options, steps, tools, caches, outputs with SHA-1s).
  itch.io's HTML5 limits fit (1,000 files, 500 MB, 200 MB a file); its iframe's policy, storage and workers are not
  in its docs (a private test upload). Still to do for the web route: a Python driver for the bash scripts, the
  install icon without MAME's capture (whdicons.py draws the title logo from it).
- **Decision 154** (the author, 2026-12-24, after session 41's report): tools/setup.sh builds vasm 2.0g from Volker
  Barthelmann's own snapshot (http://www.compilers.de/vasm.tar.gz, SHA-256 45a00dd9..., the Internet Archive's capture
  of 2026-12-15 as the fallback; the archive has no obj/ folder: setup.sh makes it; docs/toolchain.md). Proved from a
  fresh tree (build/m7/opt/m42/lead/go41d.txt): setup.sh asm fetched and verified the snapshot and built 2.0g;
  prepare.sh and release.sh then gave disks 1-3 and the install floppy byte-equal to s59 / w59. The working tree's
  tools/bin keeps 2.0f until session 42's long check. vlink's sun.hasenbraten.de address answers 404 too (its
  archive fallback works; the build does not use vlink). The install icon to be rendered from the ROM without MAME
  (session 42). The shell's own repository under GPL-3.0-or-later, the port's licence (what the site ships allows it:
  Pyodide MPL-2.0, YoWASP's clang Apache-2.0 with the LLVM exception, numpy BSD, Pillow HPND, Shrinkler's own
  licence, ZX0 and ymfm BSD-3, unzx0_68000 zlib; vasm's archive hosted unmodified beside it, a separate work).

### 1.51 Session 42: vasm 2.0g in tools/bin, the Python driver, the install icon from the ROM (2026-12-24; MEASURED unless EST.)
- **vasm 2.0g in tools/bin** (decision 154): `tools/setup.sh asm` in the working tree: vasm 2.0f (m68k backend 2.8c,
  mot syntax 3.19f) replaced by 2.0g (2.8e, 3.20); vlink 0.18a rebuilt from the same pinned archive. The long check
  m44c1 against session 40's m43c1: every step rc 0, the 26 ADFs' SHA-1s ok, s11acc's log byte-equal to m43c1's (15
  ok lines, every check "failed": 0; chk.sh's counter now reads its 7 "failed": 0 fields as 7 'fail' lines, its match
  being case-insensitive, where m43c1's result read 0), accept fast and chip 86 jobs each with 205 of 205 dumps equal
  and 165 of 165 frames exact against the renderer and MAME, the bench's figures equal; the working tree unchanged.
- **The Python driver** (deferred 293): tools/build/driver.py runs tools/prepare.sh's, tools/build/release.sh's and
  tools/build/mkwhd.sh's steps, each a Python command (a script of the tree and its arguments, run with the driver's
  interpreter from the tree's root, its output in its own log). What the scripts did in the shell (mkdir, cp, the md5
  comparison, sha1.txt, the song list's JSON read, FAST_ALLOC's grep, ymrender's C++ compile, the slave's and
  MugConv's vasm calls) is the driver's own helpers (`driver.py do NAME`), steps too. `driver.py steps prepare |
  release OUT | whd TREE SET OUT.adf [DEFINES]` prints the steps as JSON for the web builder's recipe: name, group,
  argv, log, weight (each step's seconds in the proof's cold run), native (ymrender's compile, which a web build
  replaces with its WebAssembly build). Prepare 12 steps, release 15 (the install floppy's 9 included).
  The three bash scripts are thin callers: README.md's commands are unchanged; prepare's logs stay in
  build/prepare/STEP.log, release's are in OUT/set (the install floppy's work in OUT/set/inst_w).
- **The install icon from the ROM** (decision 154), measured first in scripted searches over the icon's frame
  (frame 508 of build/video/runs/attract/capture.vfr.gz) and the ROM regions (build/m7/opt/m43/icon/find1-4.py, not
  tracked): the frame's two tilemaps are two screen records of the program ROM. Each record is 5 words (1, two words
  not used here, the columns, the rows), then the tile numbers column by column (0 for an empty cell, every
  attribute 0): the brick wall, 20 x 15 cells at the back layer's row 0, column 0; the logo, 19 x 11 at the front
  layer's row 3, column 1; the rest of both maps empty. Its colours are two 16-word palettes of the ROM (palette RAM
  entries 0x100 and 0x200; none of the capture's 45 other non-zero entries shows on screen), its scroll 512, 512,
  512, 504. Rebuilt from the ROM by that map: both tilemaps equal word for word, the palettes and the scroll equal,
  the whole screen pixel-equal, the four .info files byte-equal to today's. No game code has to run. In
  tools/build/whdicons.py: TITLE_LAYERS, TITLE_PALETTES, TITLE_SCROLL (offsets, cells, scroll: numbers only;
  romguard OK), title_state(), the icon from the ROM by default; `whdicons.py check [--capture C]` repeats the
  comparison when a capture is there (equal on the working tree's). whdinst.py's --capture is optional (the icon from
  a capture's frame). Prepare's MAME capture step and release's branch without a capture are gone: the build needs
  no MAME.
- **The proof** (build/m7/opt/m43/lead/go43b.txt): a fresh tree (334 tracked files + the new ones), setup.sh asm
  + packers, the venv, the ROMs linked, a stand-in `mame` first on the PATH that logs every call and fails; prepare
  131 s, release 434 s cold, through the driver: disks 1-3 byte-equal to s59, the install floppy to w59, the
  payload and MUGW.PRG equal; MAME called 0 times, no capture made. The driver's step weights were set from that
  run's times afterwards (they change no output).
- Next (deferred 293): the WebAssembly tools' pinned build script (Shrinkler, ZX0, ymrender; EST. 1-2M), then the
  shell in its own repository (EST. 2 sessions, 12-18M), then the Mug Smashers page (EST. 6-10M).

### 1.52 Session 42 continued: the WebAssembly tools' pinned build, the shell's first part, decision 155 (2026-12-24; MEASURED unless EST.)
- **The WebAssembly tools' pinned build** (deferred 293): `tools/setup.sh wasm` (after `packers`; needs node and npm)
  installs YoWASP's clang (@yowasp/clang 22.0.0-git20695-13, pinned by tools/wasm/package-lock.json's integrity
  hash, into tools/src-ext/wasm) and compiles Shrinkler, ZX0 and ymrender to wasm32-wasip1 with session 41's flags
  (tools/wasm/yclang.mjs) into tools/bin/wasm, then checks them against tools/wasm/SHA256SUMS. Shrinkler's banner
  carries its compile date and time (__DATE__ / __TIME__): pinned to the epoch, so its bytes no longer depend on the
  day (its 14 bytes differing from session 41's binary all lie in that banner). The working tree and a fresh tree
  (tracked files only) build the three files identical to each other; ZX0 and ymrender identical to session 41's
  proven binaries. tools/wasm/check.py (the wasm tool against the native one, in Node's WASI through
  tools/wasm/wrun.mjs): Shrinkler and ZX0 on two of the release's blobs (6,086 and 18,176 B) and ymrender on 8 of
  the release's schedules, every output byte-equal. tools/wasm/README.md lists the parts' licences.
- **Decision 155** (the author, 2026-12-24, during session 42): the shell's repository is named rom-disk-builder,
  a folder beside this repository (../rom-disk-builder), and its first part is
  built in session 42 itself, not in a fresh session.
- **The shell's first part** (rom-disk-builder, GPL-3.0-or-later, not yet under git: the author's to initialise and
  commit): shell/core.mjs (the engine: the recipe, vasm compiled from its archive, Pyodide, the recipe's wasm
  tools, the tree, the inputs, the steps, the outputs with SHA-1s), shell/rdb_shim.py (subprocess.run in Pyodide:
  Python scripts in the same interpreter, tools through WASI), shell/wasi.mjs and shell/vasmc.mjs (taken over
  unchanged from the author's HKM prototype), site/make_site.py (a project's site from its recipe; HKM's vasm,
  clang and archive parts unchanged), docs/recipe.md (the recipe's format as built; options, archive inputs,
  persistent caches and the worker pool planned), tests/test_node.mjs with a sample project (stdlib Python, vasm,
  ZX0, a nested Python process; no game data): built natively and through its site in Node, both outputs
  byte-equal and equal to the recipe's SHA-1s; vasm 2.0g compiled in Node in 23 s (484,547 B), the build about
  0.1 s. Not yet: the page (form, worker, progress, downloads), a browser run, the worker pool, persistent caches,
  archive inputs, the site's third-party licence list, Mug Smashers' recipe.
- Next (deferred 293): the shell's part 2 (the page and its worker, a browser test, the licence list; EST. 6-9M in a
  fresh session), then Mug Smashers' recipe and page (the MAME set as input, driver.py's steps, the three tools,
  stubs for tools/bin; EST. 6-10M).

### 1.53 Session 42 part 3: the shell's page, its worker, a browser test (2026-12-24; MEASURED unless EST.)
- **The page** (rom-disk-builder, deferred 293): shell/index.html, app.js, style.css, icon.svg, generic and filled
  from the recipe (about's name, text and title; the inputs' table; the outputs). The visitor's files come by drag
  and drop or a file picker and are checked at once in the page (shell/inputs.mjs): each file, and each member of a
  zip archive (stored or deflated), by its SHA-1; an input without a SHA-1 by its name globs; a file named as an
  input but with other bytes is named as such. The progress bar follows the steps' weights (core.mjs's step
  callback gives done and total); the outputs are Blob downloads with their SHA-1s against the recipe's. The
  Content-Security-Policy and the "Test the lock" probe are the HKM prototype's (connect-src 'self', workers from
  blob: URLs).
- **The worker and the Cache API store**: shell/worker.js follows the HKM prototype's design. It starts from a
  blob: URL, so it runs under the page's policy; vasm is compiled in a worker of its own, which ends before Python
  loads. vasmc.mjs's cacheStore is renamed rom-disk-builder, and an older vasm is now removed from this site's
  folder only (itch.io serves every HTML game from one origin).
- **The licence list**: site/make_site.py writes licenses/THIRD_PARTY.txt. It starts from shell/THIRD_PARTY.txt
  (the page; Pyodide with CPython; vasm's archive; YoWASP's clang with wasi-libc), then adds the recipe's packages
  (the licence texts of their wheels), its tools (each one's text from --tool-license NAME=FILE, required) and the
  project (the recipe's licence_files). The texts come from rom-disk-builder's licenses/ (CPython's, LLVM's,
  wasi-libc's, musl's, YoWASP's, nanotar's, copied from the HKM prototype's site; SOURCES.txt gives each one's
  upstream) and its LICENSE.
- **Tests**: tests/test_node.mjs now also checks the matching on a folder of files (the input inside a deflated
  zip, a file of the input's name with other bytes, a stray file). The zip member fills the slot by its SHA-1, and
  the three others are named. tests/test_browser.mjs follows HKM's test_browser.mjs (which is not changed), with
  playwright-core 1.66.1 as a dev dependency:
  - headless Chrome 159, two visits: the first compiled vasm in 19.6-19.8 s (484,547 B, SHA-256 8fbb81e4..., as in
    Node). The second took it from the Cache API, fetched no compiler and no vasm source, and was Ready 2.0-2.3 s
    after the page load.
  - headless Firefox 162 (Playwright's build, in rom-disk-builder/build/pw), offline after Ready: vasm the same
    bytes. The Firefox 155 build left from HKM's runs did not reach Ready in 10 minutes with this playwright-core.
  - In both browsers the policy refused the lock's probe. No request went anywhere but the site, none was not a
    GET, none came after Ready, and every output, downloaded through its link, had the recipe's SHA-1.
- Next (deferred 293): Mug Smashers' recipe: the MAME set's 15 files as inputs (zipped or loose), driver.py's
  steps, the three tools, stubs for tools/bin, numpy, the four outputs with README.md's SHA-1s, and a Node run of
  the whole release (EST. about 10 min). EST. 6-10M in a fresh session.

### 1.54 Session 43: Mug Smashers' recipe, the release built in the browser, the install icon's sort, the LhA archive (2026-12-24; MEASURED unless EST.)

- **tools/web/site.py** (new): `site.py recipe FILE` writes rom-disk-builder's recipe from the tree; `site.py site
  OUT --wheels DIR [--rdb DIR]` writes it and runs rom-disk-builder's site/make_site.py into OUT.
  - The inputs: the MAME set's 15 files, with tools/roms.py's names and SHA-1s, at arc/mugsmash/ as prepare reads
    them; the page takes them loose or zipped.
  - The steps: driver.py's prepare and release steps, the release into out/. ymrender's native compile is left
    out: the site carries ymrender.wasm.
  - The tools: tools/bin/wasm's three, by tools/wasm/SHA256SUMS, with their licence texts (Shrinkler's and ZX0's
    from tools/src-ext, ymfm's for ymrender). Stubs stand at tools/bin/{vasmm68k_mot,shrinkler,zx0} and
    build/m5/bin/ymrender.
  - The packages: numpy 2.4.6 and Pillow 12.2.0 (Pyodide 314.0.8's).
  - The outputs: five, with README.md's SHA-1s.
  - The tree: the tracked files but docs/ (git ls-files), plus the 68000 unpackers' sources the assembly
    includes (tools/src-ext: ShrinklerDecompress.S, unzx0_68000.S) and their licences.
  - licence_files: LICENSE, NOTICE and the three third-party licences.
  - Each step's weight and tool calls come from the web build (WEB: its seconds and calls).
  - The site: 73 files, 97 MB. The compiler is 73 MB of it, fetched on a first visit only.
- **Measured first** (session 41's process trace and the scripts):
  - The tools are called by absolute paths under tools/bin and build/m5/bin.
  - bsdtar is called only by whdinst.py's optional check, which is skipped when bsdtar is absent.
  - diskset.py runs a ThreadPoolExecutor(6) over Shrinkler, whdconv.py a ProcessPoolExecutor(6).
  - lpic.py runs ZX0 and vasm on files in /tmp. Nothing else is written outside the tree.
- **rom-disk-builder**, changes any project can use:
  - rdb_shim.py runs the pools' jobs one after the other (Pyodide has no threads or processes).
  - The tools may open /tmp.
  - make_site.py: `tree.files` (an exact list, no walk through the folders: build/ holds 88 GB) and `--wheels`.
    licence_files keep their paths (several are named LICENSE).
  - Progress: the bytes loaded, vasm's compile, each step's tool calls (the recipe's `calls`) and the time left.
  - tests/run_site.mjs (a site's build in Node); test_browser.mjs --watch.
- **The install floppy's mismatch.** The first Node run made disks 1-3 identical but the install floppy not
  (afc691cb... against w59's 2e065c7a...).
  - In the archive only MugInst/inst/MugSmashers.info differed: the game icon's colour images.
  - tools/build/whdicons.py's median cut sorted each box with numpy's default argsort. That sort is not stable:
    its order of equal values is its implementation's (SIMD code on this Intel Mac, another in WebAssembly,
    possibly another on an ARM machine). The palette, and with it the install floppy's SHA-1, depended on the
    machine.
  - Fixed with a stable sort, whose order of ties is defined. No other numpy sort in the build's scripts lacks a
    `kind`.
  - The game disks are unchanged. The install floppy is now 591762de...: its icon's 63 colours are picked a little
    differently (2,138 of 3,344 pixels, by at most 39 in a channel), the same picture to the eye
    (build/m7/opt/m45/lead/icons_old_web_new.png).
- **The LhA archive** (the author): `whdinst.py --lha FILE` writes the floppy's MugWHD.lha alone. driver.py's install
  steps put it beside the floppy, and the release copies it to OUT/MugSmashers_inst.lha (19688881...), listed in
  sha1.txt. mkwhd.sh gives OUT.lha. README.md's build section and SHA-1 list are updated; the site offers the archive
  too.
- **Proof:**
  - A native release (build/m7/opt/m45/r60): disks 1-3 = s59; the floppy 591762de...; the .lha byte-equal to the
    floppy's archive.
  - Through the site in Node (run_site.mjs, node2): every output identical, in 1,705 s. Shrinkler's 100 calls, one
    at a time, took 1,452 s; ymrender's 719 calls 63 s; ZX0's 81 s. Node's peak memory was 776 MB.
  - Headless Chrome 159 (chrome1): Ready in 22.8 s (92.5 MiB, vasm compiled), the build in 1,447 s, every
    output downloaded identical. The lock's probe was refused; no request went anywhere but the site, none after
    Ready.
  - The progress, watched in Chrome: the compile's sources (n of 35), the bar per tool call, and the time left
    ("about 19-21 min left" at 3-8 %; the build took 24 min).
- **Next** (deferred 293):
  - a worker pool for Shrinkler's calls (EST. the packing 4-6x faster);
  - the build's caches kept between visits (EST. about 1-2 min for a second build);
  - Firefox on this site;
  - the site's publication (itch.io).
  - 0.9.1's install floppy SHA-1 depended on the machine; whether the fix makes a 0.9.2 is the author's call
    (it does: decision 156, 1.55).

### 1.55 Session 44: version 0.9.2, decision 156 (2026-12-24; MEASURED unless EST.)

- **Decision 156** (the author, 2026-12-24): the release after session 43's fix of the install icon's sort is
  "Mug Smashers AGA" version 0.9.2 (beta): NOTICE, README.md, src/whd/README (its history) and the WHDLoad splash
  (src/whd/mug.s).
- **The release set**: build/m7/opt/m46/r61 (tools/build/release.sh, 71 s warm): disks 1 and 3 unchanged
  (88b16772..., d26d5dd5...); disk 2 1a34b27e... (NOTICE only); the install floppy 908d01f4... and its LhA archive
  f79cf185... (the README and the splash). README.md's SHA-1 list updated.
- The personal path in 1.52 (decision 155's folder) is now relative.

### 1.56 Session 44: the web builder's worker pool (2026-12-24; MEASURED unless EST.)

- **The design** (deferred 293's step 1): Python in Pyodide runs in one thread and cannot wait for a worker without
  SharedArrayBuffer (cross-origin isolation, which the hosts would have to allow), so a step whose pool calls a tool
  the recipe marks `pool` runs in passes: rom-disk-builder's shim hands each such call (its command line and input
  files) to the engine and stops the step; the engine runs the calls in parallel workers (shell/pool.mjs: Web
  Workers, worker threads in Node; each call in a fresh instance on an in-memory file system; the workers' script
  carries the code, nothing fetched after Ready) and runs the step again, whose calls take their results from a memo
  keyed by the tool, its arguments and its input files' SHA-1s (diskset's temporary names do not matter).
- **Here**: tools/web/site.py marks Shrinkler and ZX0 `pool`; tools/build/diskset.py's shrink() removes its
  temporary input in a `finally` (a stopped step leaves no stray file; native output unchanged).
- **Proof** (the machine loaded by another session's work: load average 10-21, the CPU's speed limit 60-66 %):
  rom-disk-builder's sample with a pooled step (4 ZX0 calls) equal to native; Mug Smashers' release through the
  site with 5 workers, every output identical to 0.9.2's: Node 1,078 s (session 43: 1,705 s; diskset 752 s against
  1,476 s: the 98 Shrinkler calls 3,094 s of CPU, each about 2.1x slower than alone, spread over about 4.1
  workers), headless Chrome 159 705 s (session 43: 1,447 s), Ready in 26.0 s, no request but to the site and
  none after Ready. EST. unloaded: the build 8-10 min.
- **Next** (deferred 293): the build's caches kept between visits; Firefox on this site; the site's publication.

### 1.57 Session 44: the build's work kept between visits, Firefox on the site (2026-12-24; MEASURED unless EST.)

- **The design** (deferred 293's step 2): a recipe's `persist` names folders of the tree that hold the build's own
  caches. After a build whose every output has the recipe's SHA-1, rom-disk-builder keeps their files in the
  visitor's browser (the Cache API under the site's origin: one zip for the site, written and read in the browser,
  nothing sent) and puts them back into the tree before the next build. The zip's key is the site's manifest.json
  and the inputs' SHA-1s, so a new site, or other files, start afresh. The page's box "Keep the build's own work in
  this browser" (ticked by default), unticked, uses none, keeps none and drops what was kept.
- **Here**: tools/web/site.py's recipe gives `persist` build/diskset_cache (diskset.py's Shrinkler packs and the
  sound layout's blobs) and build/m2/cache (m2.py's packs), all keyed by their data's SHA-1.
- **Proof** (the machine loaded by other work: load average 4-17): Mug Smashers' release through the site with 5
  workers, every output identical to 0.9.2's on every run. Node: 949 s, then 264 s with the kept work (208 files,
  3.3 MB; no Shrinkler call; m2 1.1 s against 93.8 s, diskset 86 s against 608 s). Headless Chrome 159: 908 s,
  then 368 s (Ready 34.3 s, then 4.6 s with vasm from the browser's storage). Playwright's Firefox 162 (deferred
  293's Firefox on this site): 896 s, then 478 s (Ready 22.8 s, then 5.6 s), offline after each Ready. No request
  but to the site and none after a Ready; the lock's probe refused.
- **Short of the EST.** (1-2 min): what a second build still does is the sound chain (songm 66 s and instr 55 s
  in Node: ymrender's 719 calls), the loading picture's ZX0 pack (lpic.py in diskset: 77 s, not cached) and the
  sound layout's blobs, rebuilt. sndlay.py's cache key hashes build/m5/chanrend/*.json, whose own key holds the
  events file's mtime (songm.py), so it changes with every build in the browser (natively, prepare runs once). The
  outputs are not affected, but the kept work grows by 1.7 MB a visit (the old blobs stay: 218 files, 5.0 MB after
  the second). Open, for the author: that key by content, and caches for the rest (EST. a second build 2-3 min).
### 1.58 Session 45: a second build's own work kept by content (2026-12-25; MEASURED unless EST.)
- **Measured first** (a scratch copy, two native prepare runs, a Python audit hook tracing each step's file opens,
  listings and launches: build/m7/opt/m47/meas): songm (50 s) and instr (56 s) ran all their ymrender calls (133,
  585) on every prepare, natively too: the events are rewritten each time and songm's key held their mtime.
  sndlay.py's key differed between the two runs by 15 of its 285 files, all build/m5/chanrend/*.json (their key
  field): songm's key by content is the whole fix, sndlay.py is unchanged. s10port.py rewrites chanrend/10.json and
  two files of instr/8363 after instr.
- **songm.py** (CHR_VERSION 2): a song's channel renders kept in build/stepcache/chanrend_<cmd>_<hash>.json, keyed by
  the events file's SHA-1, render_key() (CHR_IN: songm.py, instr.py, roms.py, sound_patchrender.py, oki.py,
  patches.json, ymrender, tools/wasm/SHA256SUMS; the M5_ switches; the sound CPU's ROM) and the channels' note counts;
  chanrend/<cmd>.json is written on every run (s10port's change then applies to a fresh file). The chanrend files'
  key field changes once; build/m5/manifest.json (romguard's list) follows; no disk reads either.
- **tools/build/stepcache.py** (new): a step's outputs kept by the SHA-1 of its name, arguments, environment switches
  (by prefix) and every file it reads; the outputs are the files of the named folders that the run wrote (by time);
  an entry is published by a rename; one build at a time in one tree. driver.py's do_instr keeps instr's rate
  folders by it (INSTR_IN, traced: instr.py, songs.py, songm.py, resample.py, roms.py, sound_patchrender.py, oki.py,
  instr_req.json, played.json, patches.json, ymrender, SHA256SUMS; the sound CPU's ROM; the INSTR_ / M5_ switches);
  instr.py ends with sys.exit(main()), so do_instr takes a 0 exit as success (the first try stored nothing); `--rate`
  runs are not kept. After a hit in a fresh tree build/m5/instr/work holds no renders (no step reads them).
- **lpic.py** zx0(): the loading picture's pack kept in build/diskset_cache by the options, zx0's bytes, SHA256SUMS and
  the raw bytes (published as diskset.py's shrink()). **site.py**: PERSIST + build/stepcache. In the page a native
  tool is an empty stub: the keys hold tools/wasm/SHA256SUMS for the WebAssembly builds (rom-disk-builder's
  docs/recipe.md now says so for every recipe).
- **Review** (one agent, stopped by its guard at 3.1M with its findings in: build/m7/opt/m47/rev/rev_result.json):
  the SystemExit, the stubs' identity, an entry taking leftovers, `--rate`: fixed; manifest.json after a hit and two
  builds in one tree: documented. Checked sound: songm's notes depend on the events and songm.py only; a hit writes
  the same bytes as a miss; render_key's memo; s10port's interplay.
- **Proof**: the patched chain twice in a scratch copy: the second prepare 15.9 s (the first 171 s), no ymrender call
  in songm or instr, sndlay's key unchanged, the 798 files identical to the first run's and to the unpatched tree's
  but the 18 chanrend files' key field and manifest.json. Native, the working tree: tools/prepare.sh and
  tools/build/release.sh twice (r66 cold, r67 kept): README.md's five SHA-1s both times (the warm release's diskset
  2 s). The site (build/m7/opt/m47/site5; tree.zip 311 files): Node, 5 workers: 900 s, then 62 s and 64 s with the
  kept work (816 files, 4.7 MB; the third visit's the same files as the second's, the page: "kept: unchanged"; one
  ymrender call, s10port's; no ZX0); headless Chrome 159: 795 s, then 38 s and 37 s (Ready 3.4 s); every output
  identical on every visit; no request but to the site, none after a Ready. A first site failed at instr: the new
  stepcache.py was untracked and the site's tree is `git ls-files` (proof4 built it from a scratch index; the author
  adds the file). What a second build still runs: Ready (25-26 s in Node), whd_inst (13-18 s), diskset 3.7 s.
- **Next** (deferred 293): the site's publication. The author's choices (2026-12-25): GitHub Pages (itch.io's frame
  is cross-site: Safari's kept work, .mjs unconfirmed; build/m7/opt/m47/host/host_facts.json), a new site-only
  repository, the texts drafted and reviewed first (build/m7/opt/m47/publish45.md), the public repository's catch-up
  commit with the site.

### 1.59 Session 46: the web disk builder's publication prepared (2026-12-25; MEASURED unless EST.)
- **The author's review** (build/m7/opt/m47/publish45.md): the site's repository kurtz988am/mugsmash-ami-builder on
  GitHub Pages (https://kurtz988am.github.io/mugsmash-ami-builder/); the page's text with links under it; both README
  lines as drafted; rom-disk-builder is public and linked.
- **tools/web/site.py** about(): the text names the 1 MB of fast RAM, the install's LhA archive, the first build's time
  (about 15 minutes) and a later one's (about a minute), the browsers tested; `links`: the port's source and
  rom-disk-builder. **README.md**: "In your browser" at the top of Building.
- **rom-disk-builder**: the recipe's about takes `links` ([{text, url}], https:// only: make_site.py refuses others,
  the page skips them), shown under the text (shell/app.js, index.html, docs/recipe.md; the sample recipe has one).
  tests/test_browser.mjs checks the links shown and takes `--url URL`: the site as published, SITE's files (not its
  dot files) first fetched from URL and compared by SHA-1, no server, "served" = the responses from URL as the
  browser got them. Proved on the sample: Node, Chrome and Firefox (2 visits); --url against a local server (44
  files identical, the same 58 responses as served from SITE; a changed file fails); make_site.py refuses an
  http:// link and writes nothing.
- **Proof** (build/m7/opt/m48: the site from the working tree, 74 files, 93 MB, tree.zip 311 files; 5 workers; the
  machine loaded by other work, load average 7-16): Node 1,060 s, then 85 s with the kept work (816 files, 4.96 MB);
  headless Chrome: Ready 31 s, the build 645 s, then Ready 4.5 s and 51 s; Playwright's Firefox (offline after each
  Ready): Ready 49 s, the build 879 s, then Ready 3.0 s and 36 s. Every output identical to the recipe's (README.md's
  SHA-1s) on every visit, the two links shown, no request but to the site and none after a Ready.
- **Published** (2026-12-25, the author's steps in build/m7/opt/m48/publish46.md): the public repository's catch-up
  commit 89fced64 (its tree = the private fa92310's: 0.9.2's + 10 files, no personal path or address in their added
  lines; no tag: the disks are 0.9.2's); the site rebuilt from fa92310 byte-identical to the proved one (no personal
  path, name or address in its 74 files or their archives' members); kurtz988am/mugsmash-ami-builder 9a24022 (the
  site, its .nojekyll, README.md naming both commits) on GitHub Pages: https://kurtz988am.github.io/mugsmash-ami-builder/.
- **The live check**: the published copy checked by test_browser --url (rom-disk-builder 69a5d3f): the 74 files of the folder identical to the ones Pages serves, then two visits a browser: headless Chrome 159: Ready
  26.7 s, the build 583 s, then Ready 6.6 s and 36 s; Playwright's Firefox 162 (offline after each Ready): Ready
  41.1 s, the build 1,158 s (the machine loaded by other work), then Ready 7.2 s and 53 s. Every output identical to
  the recipe's on every visit, the two links shown, no request but to the site and none after a Ready; Pages
  compresses: 34.7 MiB fetched before the first Ready (92.6 MiB from the local server). The author's own visit in
  Firefox worked. Deferred 293 DONE.

### 1.60 Session 47: decision 157; 262 then 265 (2026-12-25; MEASURED unless EST.)

- **Decision 157** (the author, 2026-12-25, after session 46): the A500 version stays parked although decision 132's
  terms are met (the repository is public, 0.9.2 released: decision 156): first the feedback on the AGA version. Its
  sprite / tile engine may come from another A500 brawler developed together later.
- **Decision 158** (the author, session 47): 262 (room in the g set) then 265 (the palette allocator's window), EST.
  9-16M; 265's fix now (decision 136 had left it open with no fix).
- **262 built** (src/hal/gfx.s, GFX_MISSLOG builds only): the miss log's 6-byte entries (GFX_MLN 60: 360 bytes) leave
  the resident part for the game work RAM's tail at MAP_WRAM+$9C00 ($1C9C00-$1C9D67), right after blit.s's bq_queue
  (BQ_QBYTES 7,168; deferred 276 (a) has the MAME watches that free the tail) and inside m1_lockstep.py's BQ_WINDOW.
  The count and the last call's words stay resident; gfx_mle (a long, relocated with the WRAM class) holds the
  entries' address for the harness (build/m7/opt/m49/lead/lp9.py: lp8.py with that reader). Two assembly checks:
  the entries must not overlap bq_queue nor pass the window. The sets (mkset17's recipe; build/m7/opt/m49/s0 before,
  s1 after): p, t and c byte-identical (md5); g's resident room 56 -> 408 bytes (56 today: the HAL grew 72 bytes
  after session 37's 128). Proof: run 26's g game job (lp8.py prod, a1200f1, three disks, 105,090 frames, 1,049 misses) on both g sets: the log full (60 entries) in both, the new one's entries at $22DC00 (the fast profile's relocated work RAM) and equal to the resident log's, entry for entry (build/m7/opt/m49/r0).
- **265 built** (src/hal/m2api.i, pf.s, r_main.s; session 38's drafted patch build/m7/opt/m39/v265, first assembled
  here, build/m7/opt/m49/v265full.diff): r_alloc counts each layer's columns as pf_prepare will show them. pf_xwin,
  called first in r_alloc, writes AL_WIN (AL_SIZE 500 -> 508) from a dry run of pf_prepare's own PF_XFG mode step
  (the local routines .xgm and .xrn; the step's counts put back); r_alloc's four window reads and al_r3g's three read
  AL_WIN. --define AL_XWOFF builds the old window byte-identically (all four sets' md5 equal to s1's); --define
  AL_XWP is the measuring probe (8 words at chip $17F1EC). Resident cost 132 bytes (EST. was 110-120): free p 556 ->
  424, t 468 -> 336, c 632 -> 500, g 408 -> 276.
- **The probe** (a1200f1, 1P bot games on stage 4's two areas, the same source with and without AL_XWOFF;
  build/m7/opt/m49/{b1,a1}_s{7,8}_a1200f1): the old window left shown columns uncounted on the pier ($40, 5,060
  renders: BG 81, FG 2, layer-renders differing 848) and the deck ($41, 4,265: BG 616, FG 1, differing 721); the new
  one none (pier 8,719 renders, deck 2,897: every count 0). Speed: the bot games do not repeat between builds, so no
  exact figure: the front end per render (RL_FECCK) on the pier 69,626 -> 69,995 CCK mean at the same load (125.7 /
  126.0 pieces); matched by piece count +2.6 % (pier) and +2.9 % (deck), the bins spread -12 % .. +19 % (EST.: at
  most about 1 % of the render rate). The stage-1 replays (m2phases, the bench) never leave the cell grid.
- pftest PASS; m2test core PASS (no frame pixel-checked: no_shadow, as before). Long check m49c1: every step rc 0, the working tree unchanged, accept fast and chip 205 of 205 dumps equal and 165 of 165 MAME-exact with the planted-fault margins as m44c1's, s11acc as m44c1 (15 ok / 7 fail lines), m2map --check ok, playable free bytes chip 20,944 / fast 19,656 (m44c1 21,016 / 19,728), the bench 16.54 / 16.58 / 9.43 / 9.40 r/s (m44c1 16.69 / 16.61 / 9.42 / 9.43), the scenario / bench SHA-1s differ (pf.s and r_main.s changed: expected).
- Not measured: 2P, faster CPUs (the 4 px step gives other shifts), the deck on real hardware.

### 1.61 Session 47 continued: 265 on the 68060, 2P not probed; 0.9.3 (decision 159) (2026-12-25; MEASURED unless EST.)

- **Decision 159** (the author, session 47, after 265): its probe on the 68060 and in 2P, then the release 0.9.3
  (beta), 0.9.2 with 265's fix, in this session (a go of up to 12M more).
- **The probe on the 68060** (a1200_060, 1P bot games on stage 4, 1.60's sets with and without AL_XWOFF;
  build/m7/opt/m49/{c0,c1}_s{7,8}_a1200_060): the old window left shown columns uncounted on the pier ($40, 12,914
  renders: BG 303, FG 7, layer-renders differing 872) and the deck ($41, 4,182: BG 145, FG 2, differing 451); the new
  one none (pier 8,927 renders, deck 1,575 + 3,647: every count 0). No palette seen only in an uncounted column in
  either build (session 38: 1 render of 179,774).
- **2P not probed**: the in-game P2 bot (CEIL_BOT) needs the CEIL measuring build, whose CEILING page (MS_BLK) the
  stage sets do not hold: the assembly stops (hal.s's CEIL sums: illegal relocation). A P2 driven by the harness
  (lpb.py bots P1 only): EST. 2-3M, not built. EST.: 2P moves the camera otherwise; the window's rule is the same.
- **0.9.3 (beta)**: the version in NOTICE, README.md, src/whd/mug.s and src/whd/README (its history line: the colours
  of the scrolling layers' edge columns chosen as they are shown). tools/build/release.sh build/m7/opt/m49/rel from
  the working tree (14 s: the kept work): d1 b77c5f7d (MUG.PRG 184,784 -> 184,916 bytes, the files after it one
  block on), d2 c9cdbb1a (one byte: its NOTICE copy's version), d3 d26d5dd5 (0.9.2's), inst.adf 7da5678e, inst.lha
  7171d14c; README.md's five SHA-1s these. The long check m49c1 ran on 265's tree before the version texts.
- **The site for 0.9.3** (tools/web/site.py site from the working tree, build/m7/opt/m49/site, 74 files; rom-disk-
  builder da7ed7a; 5 workers, a machine loaded by other work): Node 899 s with 0.9.2's kept work given (not taken:
  the key holds the site's manifest, so a new site starts afresh, by design; the entry replaced) and 848 s new;
  headless Chrome 529 s, then 28 s with the kept work; Playwright's Firefox (offline after each Ready) 618 s, then
  41 s; every output identical to README.md's SHA-1s on every visit, the two links shown, no request but to the
  site and none after a Ready.
- The publication: the author's steps in build/m7/opt/m49/publish47.md (the commit, the public catch-up with the tag
  v0.9.3 and a pre-release, the site's repository; then the live check); the release text
  build/m7/opt/m49/lead/release093.md. The lines added to the public tree since fa92310: no personal path, name or
  address (scanned).
- Not measured: 2P; 0.9.3 on real hardware.
