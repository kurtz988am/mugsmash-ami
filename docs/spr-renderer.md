# M2 sprite renderer and tile decoder (T3)

Status (2026-11-21, M2 step 2, task T3, resumed after T6's integration). The module was built
and tested in step 2's first round (standalone test, game builds with the step-2 foundation's
stubs), reviewed, and integrated by T6 with T1's playfield and T2's chain engine and scheduler
([m2.md](m2.md)). The resumed round (section 12):
- re-verified every acceptance result on the current tree (all of them hold; the integrated
  ADF set rebuilds byte-identical to the one T6 verified);
- measured the renderer **in the game, phase by phase**, with the nested interrupts taken out
  (section 8.5): it explains the "doubling" of `spr_prepare` that T6 left open, and shows that
  the in-game decode figure of design section 9.5 (3.7k CCK per tile) counts logic ticks that
  ran while the planning was suspended (the clean figure is 2.55k);
- rewrote the tile-cache access path to the design's CPU code rules (section 8.6): the cache
  pass costs 37 % less in the game, the whole front end about 5 % less, with every check
  re-run on the final code (section 9.6).

This document covers `src/hal/spr.s` (the `spr_` calls), `src/hal/gfx.s` (`gfx_decode`), their
standalone test (`src/test/sprtest.s`, `tools/amiga/sprtest.py`) and the measurements of
m2-design section 10 that T3 owns (items 3, 4 and 8, and the on-target side of 5 and 6). The
design is [m2-design.md](m2-design.md) sections 2.3, 3.5 and 4; the interfaces are
`src/hal/m2api.i`.

**How to read the numbers.** Every Amiga figure is **emulated**: PUAE, cycle-exact A1200
(68EC020 at 14.19 MHz, 2 MB chip RAM, no fast RAM), the 8-plane FMODE 3 display on, code and
data in chip RAM. Nothing ran on real hardware. Times are in CCK (colour clocks; one 50 Hz
frame is 71,051 CCK). "Direct mode" means the blit stub runs each blit at once from the CPU,
which waits for it; times measured around blits in direct mode include those blits and are not
chain-mode times. "(est.)" marks estimates.

**Terms.**
- **Piece**: one 16x16 sprite entry after normalisation (`PC_*`, 8 bytes).
- **Object**: a run of consecutive pieces drawn as one unit (grid object or HUD strip).
- **Grid object**: an object whose pieces lie on a common 16-px grid without repeated cells.
- **Masked strip**: a HUD object whose pieces overlap or lie off the 16-px grid.
- **Identity**: an object's piece list relative to its origin: (dx, dy, tile, flip) per piece;
  ordered for masked strips, a set for grid objects. The palette is not part of it.
- **Tile entry**: a decoded tile in the tile cache, 160 bytes (16 lines x planes 0-3 + mask).
- **Slot**: a composed object in the composed cache, same 5-row layout, W x H units.
- **Restore**: an AD copy from the clean background into the target buffer.
- **iso**: an object drawn with the combined restore and draw (C reads the clean background).
- **u**: x measured from the left edge of the first word column the window touches.

---------------------------------------------------------------------------------------------------

## 1. Summary

**Status, criterion by criterion (T3's part of section 11).**

| Criterion | Result (emulated) |
|---|---|
| Lockstep unchanged with the real `spr.s` and `gfx.s` in the game (stub blit, render loop, playfield; HAL and bootblock from git HEAD) and **T5's default store** (`--store auto` = the m2 set, which fills S1, S2 and all but 5 KB of S3) | m1_attract 20/20 dumps equal, m1_demo 34/34, m1_stage1 29/29; again with the final code of the resumed round (9.6) |
| Integrated with T1's playfield and T2's chain engine and scheduler (T6) | T6's acceptance ([m2.md](m2.md) 2): 558 of 558 dumps equal, 535 of 535 checked game frames pen-exact and MAME-exact. Resumed round: before T3's change, the whole ADF set rebuilds byte-identical to T6's; with the final code, the five exact scenarios re-run as in 9.6 |
| The store survives the renderer (section 7) | in the final chip RAM of the stub-module runs every store region equals the build's files and all 7,013 stored sprite tiles and 3,624 tilemap tiles still decode to their ROM tiles (`stores.py dump`); with the old placement the same check fails (81,674 bytes of S3 overwritten) |
| Standalone frames with sprites pen-exact | 6,759 of 6,759 frames (2,544 renders) in the first round; with the final code 6,716 of 6,716 frames of the same 14 runs, plus 2,106 frames at the game's render cadence (section 9.6): synthetic sweeps, attract pictures, the demo fight, the start screen, stage-1 play, the busiest 2P stretch, order and hash-collision cases, renders with more pieces than tile entries |
| Plans and misses equal `m2_cachesim.RenderSim` on the same snapshots, with the payload's cache sizes | every compared render: drawn objects, iso objects, the restore raster, tile and composed-cache accesses and misses (section 9.3); unchanged by the final code |
| Record layout and timing confirmed | 53 of 53 consecutive MAME dump pairs follow the rule of section 2, entries 50-349 exactly |
| Measurement 3 (front end) | standalone, stage 1: 44.4k CCK per render at p50 (8.1), 43.1k with the final code. **In the game, by phase** (8.5): the sprite renderer takes 114k of the 155k front end per render (mean, m1_stage1 gameplay), 108k with the final code; the planner proper (group, plan, caches) 43.8k, 37.7k with the final code; the design assumed 15k for parse, group, plan and chain building |
| Measurement 4 (decode + c2p + mask) | 2,217 CCK per tile, 2,462 with flip x, 4,238 while an ABCD blit runs (8.2; since performance item 2 step 1: 1,605 / 1,753 / 3,126); in the game 2,550-2,580 per tile miss without nested interrupts or suspended ticks (8.5); the design assumed 1k |
| Measurement 8 (HUD) | stage-1 scroll renders redraw 8 strips, 6,208 + 3,744 plane-words at p50; the model prices them at 33.5k CCK, the direct-mode draws take 42.5k (section 8.3); in the game the HUD draw blocks cost 6.7k CPU per render (3.9 strips drawn, mean; 8.5) |

**The findings that matter for the budget.** The front end and the tile decode both cost two to
three times the design's estimates on the emulated 68EC020 with data in chip RAM (section 8).
In the game the sprite renderer is 70 % of the front end; its largest parts are the tile
decode (17k per render), the cache pass (16k, 10k with the final code), the snapshot parse
and the grouping (14k each), the composition and restore blocks (21k, mostly T2's per-call
writer cost) and the draw blocks (15k). Section 8.4 lists what would reduce them.

**The memory finding.** The design's map gives T3 1 KB for "cache index tables"; the module
needs 72 KB of CPU-only data next to its caches (section 7). Without a region of its own it now
takes that space from its cache regions: 768 tile entries instead of 1,024 and a 56 KB composed
cache instead of 88 KB. Measured, that costs 1-4 % of front-end time on stage 1 and 13 % in the
busiest 2P stretch; modelled, 2-4 % more CPU + blitter work per render (est.). A CPU-only region
of 83 KB would restore the map's sizes (section 10, request 2).

---------------------------------------------------------------------------------------------------

## 2. The game's sprite list and the snapshot

**Layout (confirmed against MAME dumps).** A tick builds its moving objects as 5-byte records at
A5+$C7A (A5 = $1C0000) up to the end pointer at A5+$168, and sets bit 0 of A5+$19E when the
list is ready. Each record holds the low bytes of sprite words 0-4 in that order: X, attribute,
tile high, tile low, Y. The next vblank body, if the bit is set, clears it and uploads the list:
- record k goes to sprite entry 50 + k (words 0-4; the high bytes are the copy loop's residue,
  masked to 8 bits as MAME does);
- the upload has no upper limit: a list longer than 300 records would run into entries 350+;
- it keeps the end of the previous upload (a pointer into sprite RAM at A5+$C76, the "high
  water"); when the new list is shorter, it clears **only the tile words** (words 2 and 3) of the
  entries from the new end up to and including the old high-water entry. X, attribute and Y stay.
  Tile 0 is blank, so those entries become invisible; entries beyond the high water keep their
  old content and stay visible if they were;
- with the bit clear it uploads nothing: entries 50-349 keep their content.

The pointer at A5+$C76 is relocated by patch A1 like the sprite RAM ($1Dxxxx on the Amiga;
checked in the lockstep dumps).

**Timing (confirmed).** The records of tick T are in work RAM at dump T+1 and in sprite RAM
entries 50+ at dump T+2 (MAME dump "vbl V" = state at the IRQ entry of vbl V).

**Evidence.** Headless MAME references with consecutive dumps (m1_stage1 at vbl 700-711,
1500-1505, 2500-2505, 3333-3338, 4100-4105; m1_demo at 300-303, 900-903, 2500-2505,
3000-3005, 4000-4003, 5600-5603): for all 53 pairs (V, V+1), sprite RAM entries 50-349 at V+1
equal the rule applied to dump V (44 pairs with the bit set, 9 clear; lists of 0-91 records). Two
pairs differ in fixed entries, which the tick between the dumps writes directly. The longest list
in the 3,319 work-RAM samples of the full2 capture has 270 records. Scripts and data:
`build/m2/t3/scripts/reccheck*.py`, `recrule.py`, `build/m2/t3/ref_*` (ROM-derived, build/ only).

**Other routines write entries 50-349 too** (found in performance item 2 step 3, 2026-11-22;
perf2.md 7.3). The upload is not the only writer of these entries: the game's text writer and
its fixed-slot writers take the entry number as an argument (code-map.md 5.1). The Amiga chip
RAM dumps of the exact runs (`build/accept/prep3`) hold entries above the high-water entry
whose tile words are non-zero and whose high bytes are not the upload's residue: 50 in every
m1_stage1 gameplay dump (vbl 579-4363, none of them in the window) and 197 at vbl 426 (82 in
the window); 200 and 198 in duo1_stage1 at vbl 4052 and 4084 (102 and 45 in the window) and 200
at vbl 12946 and 12962 (168 in the window); 200 in 20 of 32 m2_attract_pics dumps. duo1_stage1
also has entries below the high water that other routines rewrote (2.2 per dump on average).
So the upload does not tell what the entries above the list hold, and the snapshot has to read
them from the buffer, as the paths below do.

**What `spr_snap` reads** (a0 = r_snap):
- **Tick end** (`SN_SRC` = 0) with the list bit set: entries 0-49 of `MAP_SPRBUF`; the records
  as entries 50..50+n-1; then `MAP_SPRBUF` from the first entry after the cleared range (or after
  the records, if nothing is cleared). This is exactly the sprite RAM the next body leaves, i.e.
  the list MAME shows in the interval after it (m2-design 2.3).
- **Tick end with the bit clear**: `MAP_SPRBUF` as it is, and `SNF_KEPT` is set.
- **VERTB fallback** (`SN_SRC` = 1): `MAP_SPRBUF` entries 0-1023 as they are (after the body).

**Normalisation** (as m2_workload.py's extraction):
- every field masked to 8 bits;
- x = X + 256 Xmsb - 28 (attribute bit 5), y = Y + 256 Ymsb - 24 (bit 4) in window lines (T6
  integration; T3 wrote screen lines, Y + 256 Ymsb - 16, see 10.1);
- tile = (hi << 8 | lo) mod 24,576 (MAME's wrap);
- skipped: pieces whose 16x16 box misses the window (x not in [-15, 319], screen lines not
  meeting [8, 248), i.e. window lines not meeting [0, 240)), and blank tiles (the blank-flag
  table, section 5.1). An all-zero entry falls out by the x test.
- Output `PC_*` entries in sprite-RAM order: `PC_X` = x, `PC_Y` = y (the window line, see 10.1),
  `PC_TILE`, `PC_ATTR` = flip bit 7 | palette bits 0-3, `PC_FLAGS` = `PCF_REC` (records) or
  `PCF_FIXED` (buffer), plus `PCF_HUD` for entries 550-867.

**The parse loops** (since performance item 2 step 3, perf2.md 7.3; the output is unchanged).
`spr_parse_buf` parses a run of buffer entries (count 0..1,024, any start). It skips
never-written entries eight at a time: the X and attribute longs of eight entries are ORed and
tested with one branch; an entry whose X and attribute words are both zero is not parsed, as
before (the x test would reject it). A block with a written entry is parsed entry by entry from
its start, and so is the run of written entries that follows it, up to its first empty entry;
then blocks again. A written entry takes the Y window test first, then X, then the tile and the
blank flag; the HUD flag comes from the entry's address. `spr_parse_rec` parses the records: X,
attribute and tile from one long read of the record (at any alignment, which the 68020 allows:
a note for the A500 profiles) and Y from a byte read. Both write a piece as two longs. The
order of the tests changes which test rejects an entry, not which entries are accepted. The
build switch `SPR_SNAPCHK` checks the snapshot in the game (default 0, no code; 1 = every
snapshot is parsed a second time and compared, a difference stops with 'CRSH' in the status
block; 2 = the same with a planted difference). At step 3 the second parse used the routines
of before that step; since step 4 it is the full parse described here (`spr_snap_full`), and
what it checks is the snapshot by blocks.

**The snapshot by blocks** (since performance item 2 step 4, 2026-11-22; perf2.md 7.4; the
output is unchanged). In game builds (`SPR_MARKS` = 1) a snapshot no longer reads every entry.
The game's routines that write sprite RAM carry marks (patch kind `mark`, hal.md 3): the HAL's
mark hooks note, in a map of 128 blocks of 8 entries, which blocks were written since the marks
were last taken; the upload's hook notes the highest entry the uploads touched; a writer whose
range the hook cannot tell marks everything. `spr_snap` then calls `spr_snap_inc`:
- **parsed:** the marked blocks, the records (`spr_snap_rec`), entries 48-49 and the entries
  from the list's end to the next block boundary; also every block whose pieces in the
  previous list are not valid, which are the blocks under the list part and the blocks an
  upload touched;
- **kept:** the pieces of every other block are copied from the piece list of the previous
  `spr_snap` call, whatever its path (the state is `SK_*` in `MAP_TINDEX`, m2api.i: the pieces
  per block, the maps of valid and filled blocks, the last list). The invariant: for a kept
  block the previous list holds exactly the pieces a parse of the block gives now, in block
  order;
- **the three paths** read what the list above says. Tick end with the list bit set: blocks
  0-5, entries 48-49, the records, then the buffer behind the list by blocks. Tick end with the
  bit clear: the whole buffer by blocks. The VERTB fallback parses everything;
- **the VERTB rule:** a tick-end snapshot runs in the main thread between two ticks with
  level-3 interrupts masked, so no writer stands between a write and its mark; it reads and
  clears the marks, once. A VERTB snapshot can interrupt a writer, so it keeps nothing and
  leaves the marks for the next tick-end snapshot;
- **nothing is kept** by the first snapshot, after a mark for everything, and when a snapshot
  goes into the same list as the previous one (`r_main` rotates three lists): these parse
  every block;
- **test builds** (sprtest, m2test) assemble with `SPR_MARKS` = 0: `spr_snap` then calls the
  full parse (`spr_snap_full`, the paths and loops above). Their harnesses write the buffer
  themselves and need no marks; the snapshot by blocks is covered by the game builds and
  `SPR_SNAPCHK`.

Measured (emulated): spr_snap 10.9k -> 6.2k CCK per render in 1P, 11.7k -> 6.5k late in stage 1
and 13.3k -> 8.2k in 2P.

This list is the **piece-list export**: r_main points the export slot at `SN_PIECES`
(`ES_PIECES`, `ES_NPIECES`); nothing else is copied.

---------------------------------------------------------------------------------------------------

## 3. Grouping and identity

**Rule** (identical to `m2_workload.group_strips(..., masked_h=32)`, the step-1 "hudstrip32"):
- consecutive pieces with the same attribute byte and the same HUD class form one object;
- world pieces: on the 16-px grid of the object's first piece, no repeated cell, union box within
  128 x 128 px; the first piece that fails ends the object;
- HUD pieces (entries 550-867): any offsets and overlaps; union within 128 x 128; as long as the
  pieces stay on the first piece's grid without a repeated cell the strip is a grid object;
  the first piece off the grid (or on an occupied cell) makes it a masked strip, accepted only if
  the strip stays at most 32 px tall; from then on every piece is checked against that height.

**Implementation.** One loop over the pieces (196 bytes). The union box is kept as the range the
next piece may lie in: x in [x1 - 128, x0 + 112] (likewise y), so the 128-px test is two
compares per axis; the strip-height test is derived from the same range. Occupied cells are
group-stamped words in a 16 x 16 grid around the first piece (no clearing between groups).

**Taking unchanged groups over** (performance item 2 step 4, 2026-11-22; perf2.md 7.4; game
builds, `SPR_GRPKEEP` = 1, which is the default with `SPR_MARKS` = 1). `spr_group_only` keeps
from one grouping to the next the object list it wrote, the piece list it was made from and
the snapshot count (`SG_*` in `MAP_TINDEX`). Groups may be taken over when the old object list
is not the one being written and is not over `OBJ_MAX`, and `spr_snap` has since run not at
all, or once and into another piece list: the old pieces and records are then as the old
grouping left them. Otherwise every group is made afresh.
- **Rule:** at a group start the candidate is the old group whose first piece lies at the same
  distance from the end of its list. It is taken over if and only if its N pieces equal the
  next N new pieces in all 8 bytes, and the piece behind them equals the old one in x, y,
  attribute and flags, or both lists end there.
- **Taken over:** the record gets the old record's `OB_HASH`, `OB_Y`, `OB_WPX`, `OB_HPX`,
  `OB_PAL`, `OB_KIND`, `OB_W`, `OB_H`, `OB_WX`, the masked bit and the N piece longs; `OB_N`,
  `OB_P` and the list's counts are computed; the per-render fields are written by the later
  phases, as for a fresh group.
- **Invariant:** the grouping of a group reads only the pieces from its start up to and
  including the piece that ends it (the cell stamps are private to one group), and the record
  is made from the group's pieces alone: equal input, equal record. The rule does not read the
  ending piece's tile, so it is not compared. Any failed test leads into the plain grouping of
  that group. The fixed pieces lie at the end of the list, so the distance from the end keeps
  them aligned when the number of record pieces changes.
- **Switches:** `SPR_GRPKEEP` = 0 gives the plain grouping (the code of before the step; the
  test builds have it, with `SPR_MARKS` = 0). `SPR_GRPCHK` = 1 makes every grouping a second
  time by the plain grouping and compares the header counts and every record's piece longs and
  grouping fields; a difference stops with 'CRSH'; 2 plants a difference; a snapshot over 210
  pieces has no room for the second list and is not compared.

In the check runs 68 % (m1_stage1), 88 % (duo1_stage1) and 93 % (m2_attract_pics) of all groups
were taken over; group went from 14.6k to 9.7k CCK per render in 1P, from 15.8k to 10.8k late
in stage 1 and from 20.9k to 14.5k in 2P (emulated).

**Identity hash.** Per piece the long PL = dy << 24 | dx << 16 | flip << 15 | tile (dx, dy from
the union origin). The hash is a sum of mixed PL values for grid objects (order-independent, so
the same set in another order hashes the same) and an order-dependent mix for masked strips, plus
the piece count, the size in units and the masked bit. **The hash is only a lookup key**: every
match is verified by comparing the piece lists (section 4.2 and 5.2).

**Objects too many for the list.** A list holds 128 objects (192 before the review; cut to save
data space, section 7). The last record takes all remaining pieces as one REST object drawn piece
by piece with each piece's own palette (any partition into consecutive runs draws exactly); the
render is then a full repaint over a restored window, and the next render into that buffer too.
The captures stay well below: at most 85 objects per snapshot (m1_demo), 62 in full2 and p2.

---------------------------------------------------------------------------------------------------

## 4. The planner (m2-design 4.5)

### 4.1 Per-buffer lists

Each display buffer keeps the object list of its last render: per object the identity hash, the
origin (u, window line), the clipped box, the blit rectangle, piece count, palette and flags, and
the piece longs (4 bytes each). The list records the world X of its word 0, so an old list
compares with a new render by world position. Three lists rotate: buffer A's, buffer B's, and the
one being built.

**Full repaint** (every object drawn, nothing matched, no restores of stale areas):
- pf rebuilt the buffer (dirty list `PDF_ALL`, view `BVF_REBASED`);
- the buffer has no list, its list overflowed, or the view's `BV_Y` changed: then the renderer
  restores the whole window itself first (one `bq_copy8`, counted in `SV_C_FREST`).

### 4.2 Matching

New objects are matched with the old list by (identity, palette, world x, window line); the first
unmatched old object with the same key wins, as in the model. Candidates come from a 256-bucket
hash of the old list; a candidate with equal hash, palette, position, count and kind is accepted
only if its piece longs are equal (in order, or as a set for grid objects). Unmatched new objects
are dirty; unmatched old objects have vanished. Order changes: a matched object whose old index
is below that of an earlier matched object makes both dirty when their boxes overlap (checked only
when the running maximum shows an inversion).

Since performance item 2 step 5 ([perf2.md](perf2.md) 7.5; the rule is unchanged) `spr_match`
computes the key inline (`spr_okey` is gone), clears the buckets by `movem`, builds the bucket
chains of the old list with a running pointer (one multiplication per render) and compares the
pieces in order inline; `spr_same_pieces` remains for the set compare of objects that are not
masked.

### 4.3 Dirty, iso, restores

- **Areas**: the vanished objects' old clipped boxes widened to whole words and clipped to the
  window, plus the dirty list's entries (columns and cells pf copies into the buffer).
- An object whose clipped box meets an area is dirty; then, in draw order, every object whose box
  meets an earlier dirty object's box.
- **iso**: a dirty object whose blit rectangle meets no other valid object's blit rectangle.
- **Restore raster** (one 32-bit word mask per window line): NEED = the areas of vanished objects,
  COV = the dirty-list areas and the iso objects' blit rectangles; the render restores NEED & ~COV
  as rectangles (runs of lines with equal masks, then runs of words). Only the lines of the
  vanished objects are touched. `spr_emit_rest` finds the word runs with `bfffo` (lowest set
  bit, carry through the run) and collects the rectangles in an 8-entry list on the stack (96
  bytes), which `bq_copy8n` writes (`spr_rest_fl`). This is performance item 2 step 2
  ([perf2.md](perf2.md) 7.2); before it the search tested bit by bit and each rectangle was
  one `bq_copy8` call. The rectangles and their order are the same.

**Correctness rules** (section 4.5 of the design): all areas are word-aligned; the buffer is exact
over the whole word columns the window touches (every clip is to those columns); isolation is
tested on blit rectangles.

### 4.3a Clipped redraws (L1, `SPR_L1`, session 34)

Without L1 a matched (still) object that 4.3's rule makes dirty is redrawn whole. A large still
object (stage 2-6's crates, the vans of stages 3 and 5, ROM record r103) was redrawn whole whenever
a figure crossed its box: 619 of the crate's 641 drawn words a render (build/m7/opt/m36/op1_note.md).
With `SPR_L1` (on by default since session 34; `--define SPR_L1OFF` turns it off) such an object is
redrawn only over the part of its box that changed under it:
- `spr_dirty` marks the objects dirty before the areas pass (unmatched, order changes) whole
  (`OB_L1` = $FF, byte 41 of the object);
- `spr_l1`, after `spr_iso`, walks the list in draw order: a whole, iso or HUD object keeps its blit
  rectangle as its region; any other object's region = its box & the bounding box of (the areas, the
  regions earlier objects were redrawn over), widened to whole words; an object whose region is empty
  is not dirty. The regions (first word, end word, first and last line: 4 bytes) live in `L1RG`
  (the match's hash table `OHASH`, free after `spr_match`); `OB_L1` = the region's index + 1, so
  `DIRTY`, the caches and the drawn counts follow L1's set;
- `spr_emit` hands the region to `spr_draw` (`SV_L1A`.. `SV_L1ON`), which clips lines and words to it
  with 4.4's left-clip and right-clip code (first-word mask (1 << s) - 1 one word before the region,
  last-word mask ~((1 << s) - 1)).
The model (`m2_cachesim.py` `RenderSim.l1`) follows the same rule and `sprtest.py` reads `SPR_L1`
from the listing. PROOF (MEASURED): the model's checker 0 bad pixels in about 84,000 renders over the
whole game; the 12 renderer-exact sprtest jobs pass on the Amiga with L1 (bad 0, never shown 0,
adjusted plan diffs 0; L1 changes the plan in 7 of them). Cost: 576 bytes of resident code, the
front end +1-3 %. Speed (PUAE A/B in one run, op2b): every stage faster on a1200f1 (+3.8-9.5 %)
and a1200_060 (+2.6-20.5 %); the vans +8-23 %; the crate +3.5-23 % on a1200f1; one stage 4 crate
scene on the 060 -8 %, +2.7 % frame time with the scene's crowding held equal (deferred 269). `SPR_L1AB` (measuring builds only) applies L1 only while the byte
`SV_L1AB` is set, for A/B windows in one run.

### 4.4 Drawing an object and clipping

`spr_draw` fills a `BO_*` descriptor (8 per-plane blits, 4.3 of the design). Since performance
item 2 step 2 the descriptor is the next entry of a 6-entry list on the stack (192 bytes;
`SV_BO` holds the list's write pointer, start and end) and `spr_bo_flush` hands the list to
`bq_objects` (the flush points: 4.5); before that step each descriptor went to `bq_object` at
once. The descriptor:
- source = the slot (or the tile entry for a one-piece object), stride W words;
- vertical clip: lines outside 0-239 are skipped (`BO_SLOT` advances, `BO_H` shrinks);
- the blit covers words w0 .. w0 + W (W + 1 words, shift s = u & 15);
- **left clip** (w0 < 0): the blit starts one word before the window (column c0 - 1, a spare
  column of the shear layout), at source word -w0 - 1, with the first-word mask (1 << s) - 1:
  the blitter masks A before shifting, so this keeps exactly the bits that spill into word 0 and
  writes nothing visible into column c0 - 1 (C = screen there, or the clean background for an iso
  object, which is harmless: a column re-entering the window is copied fresh by pf);
- **right clip** (w0 + W > last window word): the blit ends at the last window word with the
  last-word mask ~((1 << s) - 1), so no bits carry into the next line's first word (the shifter
  keeps its carry across lines);
- unclipped: masks $FFFF / $0000 (the zero-filled default).
- The blit rectangle used for iso and COV is the window part of this blit: words max(w0, 0) ..
  min(w0 + W, last). **Difference from the model**: for an object clipped at the left edge with a
  non-zero shift, `m2_cachesim` takes a rectangle one word wider than the blit; the renderer uses
  the blit's (otherwise the combined restore would miss that word). The comparisons of section 9.3
  run against the model as is and against the model with this one change ("adjusted").

### 4.5 Block order

`spr_prepare` emits group 2 (all compose blits) then group 3 (all restores); `spr_emit` emits
group 5 (all draws, in sprite order, so the HUD entries 550-867 come after the world list and the
wipe block). spr.s only calls `bq_*`; the blitter register-state tracking across block types
(section 12 T3, "restore, cell, compose and draw blocks") belongs to the chain writer in `blit.s`
(T2), which sees every block. Each group uses one block type, which suits that tracking. T2's
writer does it (`bq_st`: per blitter register the value the chain leaves in it; a block writes
a register only when the value changes), across every block type and across chain-buffer jumps.

**List calls and flush points** (performance item 2 step 2, [perf2.md](perf2.md) 7.2). The
blocks are written through the blit queue's list entry points (hal.md 11): `bq_composen` for a
composed object's pieces (16 per call, 5.3), `bq_copy8n` for the restore rectangles (8 per
call, 4.3) and `bq_objects` for the draws (6 descriptors per call, 4.4). The order of the
blocks is the one the single calls gave: `spr_bo_flush` writes the pending draw list when it is
full, at the end of the draw loop, and before the iso restore (`bq_copy8`) of an object drawn
piece by piece. With `SPR_TIMING` the list is also flushed at both ends of a stretch of HUD
strips, and `SV_T_HUD` is one interval per stretch (2 `spr_now` calls per stretch instead of 2
per strip): the HUD part includes the flush of the HUD stretch and leaves out the flush of the
objects before it.

---------------------------------------------------------------------------------------------------

## 5. Caches and composition

### 5.1 Tile cache (`TC_N` entries of 160 bytes from `MAP_TCACHE`; 768 by default)

Exact LRU over (tile, flip) keys, as `m2_cachesim.LRU(TC_N)`: a hash table (1,024 buckets) and a
doubly linked list. Free entries sit at the least-recently-used end, so the cache fills before
it evicts. `TC_N` is 768 in the default placement and 1,024 (the map's size) when the build
gives `SPR_DATA` a region of its own (section 7). The accesses of an object run in one call of
`spr_tile_run` (8.6); since performance item 2 step 5 a miss is handled there as well, inline
from the failed lookup (victim, hash unlink, insert, decode job), and `spr_tc_get` and
`spr_tc_mru` are gone ([perf2.md](perf2.md) 7.5). Big renders' spill entries and `SV_C_TERR`
stay out of line in the same routine.

**Protection.** Entries the current render uses are never evicted. A victim used by the previous
render is skipped too (that render's chain may still read it while this render is planned); the
skips are counted (`SV_C_TSKIP`). When only previous-render entries are left, the
least-recently-used one is taken anyway (`SV_C_TERR`; safe in sequential mode, a hazard only for
an overlapped scheduler). Both counters were 0 in every run with game data: the busiest snapshot
of the 1P and 2P whole-game captures shows 268 distinct tiles.

**Big renders.** A render can only run out of entries if it has more pieces than `TC_N` (each
piece is one access). The game never comes near (at most 551 pieces and 268 distinct tiles per
snapshot), but the renderer stays exact anyway: when the current list holds more than `TC_N`
pieces (`SV_C_BIG` counts these renders), it empties the composed cache, draws every object piece
by piece, and gives a miss that finds no victim a **spill entry**: the next unit of the ring,
outside the hash and the LRU list. The ring starts right after the last tile entry, so tile entry
i is at `TC_BASE` + 160 i for spill entries too, and an assembler check keeps `TC_N` + `OC_CAP`
at or above `MAP_PIECE_MAX` (1,024), so spill entries never run out. A big render is slow (about
0.27M CCK of front end for 966 pieces, plus one decode per distinct tile) but exact; the `big`
test case covers it (section 9).

Blank flags (`MAP_BLANK`, 3,072 bytes): bit (t & 7) of byte (t >> 3) is 1 when sprite tile t has
no opaque pixel; read through `SD_BLANK` of the store directory (no directory: no tile counts as
blank).

### 5.2 Composed cache (`OC_CAP` units of 160 bytes; 357 by default, 563 with a data region)

Since M3 S3 the default ring is 335 units (the palette blocks take the end of OCACHE: section
7). The 357 here and in sections 7, 8 and 11 is the count before S3 (their tables and counts
were taken with it); no count after S3 is recorded for the 563- and 140-unit placements.

The design's ring allocator, as `m2_cachesim.Ring`: a slot of W x H units is allocated at the
head; it wraps when it does not fit before the end; entries in the way are evicted unless pinned
(used by this render) or kept (present in the previous render, drawn or not), and then the head
skips past them; more than 4 x entries + 4 skips is an overflow (the object is drawn piece by
piece from the tile cache). After an overflow the head stays where the last skip left it, as in
the model (the verifier found that the first version kept the old head, which made the two
caches drift apart after an overflow; pictures were not affected). Entries are kept in address
order with a cursor at the head, so an allocation looks only at the entries in its range.

**Hit verification.** Each entry stores its identity's piece longs in a side area (16 bytes per
unit of its slot, so 4 pieces per unit; masked strips use at most 3.5 pieces per unit in full2).
A lookup compares the stored list with the object's: in order first, then as a set for grid
objects. Hash collisions therefore cost a lookup, never a wrong picture (`SV_C_VFAIL`; the
`collide` test case plants 24 of them).

Since performance item 2 step 5 ([perf2.md](perf2.md) 7.5; the rules above are unchanged) the
lookup (`spr_oc_find`) and the insert (`spr_oc_insert`) make no call and save no registers on
their common path: bucket, entry address, head compare and in-order piece compare are inline,
and the insert removes evicted entries in its own loop (`spr_oc_remove` is gone). Only a set
compare goes out of line (`spr_oc_vset`, which calls `spr_cmp_pl`). Both return the entry's
address to `spr_cache`.

"Present" stamps for the keep rule are written after all accesses of a render (the keep set of a
render is the previous render's present set); a matched object inherits its old object's entry
when that entry still holds the same identity, otherwise it is probed.

### 5.3 Composition on a miss

- **Grid objects**: one compose blit per piece (AD, 80 rows) into the slot (group 2).
  `spr_emit_comp` puts an object's pairs of tile entry and slot destination into a 16-pair
  list on the stack (128 bytes) and calls `bq_composen` once per 16 pieces (performance item 2
  step 2; before it, one `bq_compose` call per piece). Cells no
  piece covers must be transparent: the CPU clears their 16 mask words when the slot is
  allocated (the plane words there do not matter, because every draw selects them by the mask).
  Grid objects of several pieces have 3.8-4.0 empty cells on average in the captures.
- **Masked HUD strips**: composed by the CPU at plan time: the slot's mask rows are cleared,
  then each piece is laid "over" in order, shifted by dx & 15: planes = (planes & ~m) | piece,
  mask |= m (word operations at shift 0, long operations across two words otherwise).
- CPU writes into slots are safe while the previous render's chain runs: the slot was evicted, so
  it is neither pinned nor kept.

---------------------------------------------------------------------------------------------------

## 6. The tile decoder (`gfx_decode`) and decode overlap

**Call** (m2api.i): a0 = 160-byte destination, d0.w = tile, d1.w = `GFX_FLIPX` | `GFX_FLIPY` |
set (`GFX_SET_SPR`, `GFX_SET_TILE`); out d0.l = 0, or -1 when the tile is not in the store (the
destination is then cleared). Shared with T1 for tilemap tiles (`GFX_SET_TILE`; T1 reduces the
code to 14 bits first, as MAME does).

**Misses are counted (T7).** Every "not in the store" answer adds 1 to `r_stats` `RT_DECMISS`
(m2api.i), for both sets, so a content set that lacks a tile the game shows no longer just
leaves the tile out: `m2run.py m2check` fails a run whose dumps show a nonzero count, and
`tools/amiga/m2play.py` fails the playable test on it. The counting stub (`gfx_miss`) sits after
the decoder's code; the lookup's branches only changed their target, so no instruction of the
decode paths moved and the timing of every render stayed bit-identical (m2.md 7.1). Before T7,
spr.s ignored the answer (pf.s counts its own, `PFS_DECFAIL`), and the final M2 verification
found HUD letters missing in the playable build's name entry without any trace.

**Steps** (since performance item 2 step 1, store format MST1 version 2: [perf2.md](perf2.md)
7.1; the header of `src/hal/gfx.s` is the reference).
1. Store lookup (the directory of m2api.i `SD_*`, as `tools/build/stores.py` writes it, format
   version 2). A directory of another format version counts as "no store": every tile is a
   miss.
2. ZX0 unpack of the block into a 128-byte buffer: 16 lines of 8 bytes, one byte per pair of
   pixels, left pair first. A byte holds the pair's four planes as bit pairs, the left pixel in
   the higher bit: bits 7-6 plane 2, 5-4 plane 0, 3-2 plane 3, 1-0 plane 1. Byte for byte this
   is a renaming of the 4 bpp chunky byte, so a block packs exactly as the chunky tile did
   (rows of plain bitplane words pack 16-24 % worse over the m2 set and do not fit the store
   regions). The unpack loop is gfx.s's own, `gfx_unzx0`: derived from the upstream 68000
   depacker (`tools/src-ext/unzx0_68000`, zlib licence; gfx.s names the source and lists the
   alterations), with the Elias reader written out at its call sites and a short path for the
   value 1, matches of 4 bytes or more from at least 4 bytes back copied long by long, and the
   end marker recognised by the first control bit of an offset's high part (that part is 1 for
   every offset up to 128). It may write up to 3 bytes past the buffer's end; the buffer has 4
   spare bytes. `stores.py` holds a bit-exact model of the routine and checks every block of a
   store through it.
3. Line conversion in registers: a line is two longs; with the index of a bit in them written
   as (long; b4 b3 b2 b1 b0), exchanging the index bits (long, b3), then (long, b1), then
   (b4, b2) in both longs leaves planes (0, 1) in one long and (2, 3) in the other, in output
   order: 4 delta swaps, no word swap. Flip x first exchanges the two longs, reverses the
   bytes of each and exchanges the two bits of every bit pair; flip y writes the lines
   bottom-up; the mask is the OR of the four planes. `stores.py` models the conversion and the
   flips, and its selftest checks the model against the bitplanes for every bit and flip; the
   benchmark checks 256 decodes on target (section 8.2).

Each loop (unpack, lines, flipped lines) is under 256 bytes, the 68020's instruction cache.

**Steps as built in M2** (store format version 1, replaced by the above; the figures of
section 8 that are not marked as step 1 were measured with them. Its four exchanges of index
bits cost 7 delta swaps: three of the exchanges run in each long).
1. Store lookup (the directory of m2api.i `SD_*`, as T5's `tools/build/stores.py` writes it,
   format version 1: the reader and writer agree field for field).
2. ZX0 decode of the block into a 128-byte chunky buffer, with the unmodified upstream 68000
   depacker (`tools/src-ext/unzx0_68000`, zlib licence; included, not copied).
3. Chunky to planar in registers: a line's 16 pixels are two longs; with the index of a pixel bit
   as (long J3; J2 J1 J0 k1 k0) (J = 15 - pixel, k = plane), four delta swaps of index bits
   (1, 3), (0, 2), the cross swap (3, 5) and (2, 4) leave planes (1, 0) in one long and (3, 2) in
   the other; a word swap puts them in output order. Flip x reverses the nibbles first (byte
   reverse, nibble swap, exchange of the two longs); flip y writes the lines bottom-up; the mask
   is the OR of the four planes. No tables, no memory access besides 2 long reads and 3 writes per
   line. The permutation was checked in Python on 20,000 random lines before writing the code;
   the benchmark checks 256 decodes on target (section 8.2).

**Decode overlap (`spr_prefetch`, an addition to the API).** m2-design 4.2 asks to plan the decode
burst (p99 50-60 tiles) to run while the blitter executes the previous render's chain.
`spr_prefetch` (a0 = r_snap; after `spr_snap`, before `spr_prepare` of the same snapshot, no other
`spr_` call in between) groups the snapshot (spr_prepare then reuses the grouping) and decodes
into a staging area (32 tiles) every tile that a one-piece object, or a multi-piece object missing
from the composed cache, would need and that the tile cache does not hold. It only probes the
caches, so the plan and the cache state are exactly those without it; `spr_decode` copies a staged
tile (40 longs) instead of decoding it. It calls no `bq_` function. Whether and when to call it is
T2's scheduling (section 10).

---------------------------------------------------------------------------------------------------

## 7. Data and code size

**Code**: 8,736 bytes (spr.s and gfx.s together, with gfx.s's 128-byte buffer) in the HAL region,
8,904 with the resumed round's tile path (8.6). Game builds with them and T5's m2 store left
30.5 KB of the resident region free in the m1_stage1 exact build with the stub modules, 48.6 KB
in m1_attract and 7.8 KB in m1_demo (its replay tables are large); with every module real see
m2.md 1 (the m2_stage1_long replay builds are the tightest: 5,572 bytes free with the final
code).

Since performance item 2 step 1 gfx.s holds its own unpack loop instead of including the
upstream depacker (section 6), so the sizes above are M2's; the code size was not measured
again. The playable build's free resident bytes went from 30,332 to 30,364
([perf2.md](perf2.md) 7.1).

**`SPR_DATA`**, the module's CPU-only data:

| Part | Bytes (default) |
|---|---:|
| variables and counters | 512 |
| tile-cache index: 1,024 buckets, then keys, chains, LRU links and stamps (10 bytes per entry) | 9,776 |
| composed-cache entries (24 bytes each, `OC_CAP` + 14), 512 buckets, verification lists (16 bytes per unit) | 15,656 |
| restore rasters (3 x 240 longs), cell stamps, areas (384), old-list hash and chains | 7,232 |
| decode jobs and piece entries (1,024 each) | 6,144 |
| prefetch staging (32 tiles), with alignment | 5,192 |
| three object lists: 128 objects of 44 bytes and 1,024 piece longs each | 29,280 |
| **total** | **73,792** (72.1 KB) |

**The problem the review found.** `SPR_DATA` used to take the top 92 KB of store region S3,
because the map gives T3 only TFLAGS (3 KB of blank flags and 1 KB of "cache index tables").
T5's store fills S2, S1 and then S3, and the m2 set ends at $1FDB8E, so `spr_init`, which clears
`SPR_DATA`, wiped 81,674 bytes of stored tiles in a default build (the negative control of 9.4
shows it). No region of the map is free for 72-83 KB: the 2 MB of chip RAM are fully assigned.

**Placement now** (build time, `spr.s` header):

| Placement | Tile entries | Ring units | `SPR_DATA` | Written outside T3's regions |
|---|---:|---:|---|---|
| **default** (`SPR_DATA` not defined): tile entries from `MAP_TCACHE`, the ring right after them, `SPR_DATA` at the end of OCACHE | 768 | 357 (55.8 KB) before M3 S3; 335 since (below) | $0ECF20-$0FEF5F (73,792 bytes) | nothing |
| `--define SPR_DATA=ADDR`, a CPU-only area the map gives T3 | 1,024 | 563 (88 KB) | 84,592 bytes at ADDR | that area |
| `--define SPR_TC_N=1024` (default placement, the map's tile count) | 1,024 | 140 (21.9 KB) | $0EE780- (67,664 bytes) | nothing |

`SPR_TC_N` and `SPR_OC_CAP` set the sizes; the ring then takes what is left. Assembler checks:
the tile entries, the ring and `SPR_DATA` fit their space and do not overlap; `TC_N` + `OC_CAP`
>= `MAP_PIECE_MAX` (big renders, 5.1); and **`SPR_DATA`, or the trace ring of `SPR_TRACE` builds,
inside S1, S2 or S3 is refused** unless `SPR_IN_STORE=1` declares that the build keeps that part
of the region free (test builds with `--store none`). TCACHE and OCACHE are chip-required;
`SPR_DATA` is CPU-only data inside them and is reached through symbols only, so a fast-RAM
profile can move it with `--define SPR_DATA=...`.

M3 S3 (build/perf/i4s3/m3s3i1_note.md; m3s3_decisions.md points 8, 9): the two palette blocks
`COP_PAL_A` / `COP_PAL_B` (2,176 b each; m3-design.md 4.2 and 5) are carved from the end of
OCACHE (28 of its 563 units of 160 b). The default ring is then 335 units, not the 357 of this
section's tables and measurements (all taken before S3); chip-required stays 728 KB. m2phases
renders/s against HEAD (m1 / m2_long / duo1; MEASURED, deterministic; m3s3a1/cmp_head_*.md): fast
-0.3 / -0.6 / -0.6 %, chip -0.3 / -0.7 / -1.9 %; ACCEPTED by the user (decision 9).

**Why 768 tile entries and not a smaller ring.** Keeping 1,024 tile entries leaves 140 ring
units, less than one stage-1 frame's composed objects: every render then overflows the ring
about once, and the overflow search and the piece-by-piece draws cost more than the extra tile
misses of a 768-entry cache. Measured (emulated, standalone, p50 unless stated):

| | 1,024 / 563 (map sizes, before) | **768 / 357 (default before M3 S3; 335 since)** | 1,024 / 140 |
|---|---:|---:|---:|
| stage 1 2300-2600: front end | 42.9k | **44.4k** | 51.4k |
| stage 1 2300-2600: draws (group 5, direct mode) | 96.9k | **97.0k** | 124.8k |
| stage 1 2300-2600: ring overflows in 300 renders | 0 | **0** | 313 |
| stage 1, in the game (trace build): front end | 44.2k | **44.5k** | 53.1k |
| p2 186259-186409 (busiest 2P): front end | 91.2k | **102.8k** | 127.2k |
| p2 186259-186409: ring overflows in 150 renders | 3 | **194** | 836 |

The first column is the code before the review (the verifier's reruns); the standalone 1,024 /
140 runs used this round's code before the big-render fallback was added, which does not run in
these cases; everything else is the final code.

Modelled (`m2_cachesim.RenderSim`, minimal planner, hudstrip32, step-1 unit costs with T3's
decode cost; mean blitter + CPU CCK per gameplay render, est.):

| Workload, rate | 1,024 / 563 | **768 / 357** (before M3 S3; 335 since) | 1,024 / 140 |
|---|---:|---:|---:|
| full2 1P, 50 Hz | 97.1k | **99.0k** (+2 %) | 104.2k (+7 %) |
| full2 1P, 16.7 Hz | 123.3k | **128.3k** (+4 %) | 130.8k (+6 %) |
| p2 2P, 50 Hz | 116.6k | **119.4k** (+2 %) | 127.1k (+9 %) |
| p2 2P, 16.7 Hz | 153.6k | **160.3k** (+4 %) | 163.3k (+6 %) |

At 768 entries the model's tile misses rise by about 23 % (full2 1P, 16.7 Hz: 9.61 per render
against 7.86) and the composed misses by 22 % (1.42 against 1.16). Scripts and results:
`build/m2/t3/scripts/cachesplit.py`, `build/m2/t3/split/`.

---------------------------------------------------------------------------------------------------

## 8. Measurements (emulated)

### 8.1 Front end (measurement 3)

Measured with r_now around each pass, per render, in the standalone test (VERTB snapshots: the
whole sprite buffer is parsed; the first render into each buffer is left out). "Front end" =
parse + group + plan (match, dirty, iso, raster) + cache; it does not include chain writing (T2:
the blit stub runs in direct mode), the tile decode (8.2) or the CPU composition (p90 2.0-2.3k on
stage 1). CCK, p50 unless stated. Default placement (768 tile entries, 357 ring units: the
default before M3 S3, 335 units since, section 7; the figures with the map's sizes, from before
the review, are in section 7).

| Content | Pieces | Objects | Parse | Group | Match | Dirty | Iso | Raster | Cache (p90) | Front end p50 / p90 / p99 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| stage 1, play (m1_stage1 2300-2600) | 129 | 12 | 11.9k | 14.7k | 5.3k | 2.4k | 0.5k | 3.6k | 4.9k (13.8k) | **44.4k** / 52.6k / 57.9k |
| stage 1, play, every 2nd snapshot (3500-3740) | 126 | 12 | 11.7k | 14.6k | 5.0k | 2.4k | 0.5k | 3.8k | 7.9k (15.5k) | 44.5k / 54.1k / 64.7k |
| stage 1, walk-in and first scroll (640-940) | 84 | 10 | 9.9k | 10.7k | 5.0k | 1.2k | 0.3k | 0.3k | 1.3k (6.3k) | 30.3k / 42.7k / 53.0k |
| start screen (m1_attract 0-300) | 161 | 30 | 13.9k | 26.8k | 13.0k | 4.2k | 0.4k | 0.5k | 3.1k (3.6k) | 62.7k / 66.1k / 66.5k |
| demo fight (m1_demo 2450-2750) | 58 | 4 | 8.8k | 6.2k | 2.6k | 0.7k | 0.2k | 0.3k | 0.8k (2.2k) | 20.2k / 24.0k / 38.5k |
| busiest 2P stretch (p2 186259-186409) | 274 | 28 | 19.6k | 31.5k | 10.7k | 7.2k | 1.1k | 5.4k | 27.6k (45.6k) | 102.8k / 121.8k / 140.6k |

- **In the game** (m1_stage1 timing build with the trace ring, stub render loop and playfield;
  the last 1,024 of 2,378 renders, of which 345 have valid timestamps, see 11.10): 126 pieces,
  12 objects; parse 15.0k, group 13.5k, plan 10.9k, cache 4.5k (p90 11.3k); front end **44.5k** /
  50.9k / 57.7k (p50 / p90 / p99), 358 CCK per piece at p50.
- **The planner's own cost** (group + plan + cache, without the parse): 32.5k at p50 on stage 1.
- **With `spr_prefetch`** (stage 1 2300-2600): spr_prepare's front end falls to 30.7k at p50
  (the grouping moves into spr_prefetch); spr_prefetch takes 18.1k at p50 and 58.5k at p90 (the
  grouping plus the staged decodes).
- **Per piece.** Over the 1,768 renders of the captured-workload runs, front end = 5.6k + 358 CCK
  per piece (least squares; the verifier's fit over its own runs with the map's cache sizes:
  7.2k + 295). The ring overflows of the busiest 2P stretch (194 in 150 renders, each a search of
  up to 4 x entries + 4 skips) steepen the slope. `build/m2/t3/costs_t3.json` gives T5's model
  `front_end_cpu` = 5,616 and `fe_per_piece` = 358.3 (and `tile_decode_cpu`), in the
  value/status/source form that `m2_cachesim.py run --costs` reads.
- **Against the design**: 15k was assumed for parse, group, plan and chain building together;
  spike B measured chain writing alone at 3.2-6.4k per render at p50. The model's sensitivity
  runs covered 7-25k (+/-8 % of the mean rate). The stage-1 mean is now 40.3k.

### 8.2 Tile decode + c2p + mask (measurement 4)

Microbenchmark first (`sprtest.py bench`): 64 random non-blank sprite tiles of the store, 8
repeats, decoded into chip RAM, display on; each loop ends with a check that the blitter is still
busy where it should be.

| Loop | CCK per tile |
|---|---:|
| `gfx_decode`, no flip | **2,217** |
| `gfx_decode`, flip x | 2,462 |
| ZX0 alone | 1,143 |
| c2p + mask alone, no flip / flip x | 969 / 1,228 |
| `gfx_decode` while an ABCD blit runs (blitter busy throughout) | **4,238** (x1.91) |
| same, flip x | 4,508 |
| ZX0 alone while an ABCD blit runs | 2,507 |

- All 256 decodes of the correctness pass (64 tiles x the 4 flip combinations, including flip y)
  equal the expected planes and mask.
- gfx.s did not change, but the figures move by 1-3 % between builds (2,226 before the review,
  2,241 and 2,217 since): its address, and so its alignment against the 68020's instruction
  cache and the chip-RAM slots, moves with spr.s's size.
- **In place** (the render's decode pass): 2,194 CCK per miss at p50 (2,564 p90) on stage 1
  2300-2600 standalone, 2,221 (2,427 p90) in the game with the stub render loop; consistent with
  the microbenchmark. With the integrated modules (8.5): 2,550-2,580 per miss without nested
  interrupts and without suspended ticks, 2,280 standalone at the game's cadence. The 3.7k of
  design section 9.5 is RL_DECCCK per miss in builds with suspended planning, which counts the
  logic ticks that run while a decode pass is suspended (8.5, finding 2).
- The resumed round's microbenchmark (gfx.s unchanged): 2,223 / 2,468 (flip x) / 4,252 (under
  an ABCD blit) CCK per tile before T3's change, 2,214 / 2,472 / 4,228 with the final spr.s;
  256 of 256 decodes correct each time.
- **Performance item 2 step 1** (2026-11-22; store format version 2 and the decoder of section
  6; `sprtest.py bench` on the final tree, `build/perf/step1w/bench6.log`), M2's figures of
  the table above -> step 1: no flip 2,217 -> **1,605**; flip x 2,462 -> 1,753; ZX0 alone
  1,143 -> 889; conversion + mask alone 969 / 1,228 -> 497 / 537; while an ABCD blit runs
  4,238 -> **3,126** (x1.95), with flip x 4,508 -> 3,343, ZX0 alone 2,507 -> 1,855. 256 of 256
  decodes correct. In place: 1,706-1,746 CCK per tile miss in the trace builds, against
  2,560-2,586 before ([perf2.md](perf2.md) 7.1).
- **Against the design**: 1k was assumed. The p99 decode burst of 50-60 tiles costs about
  110-135k CCK (est.) in sequential mode; with `spr_prefetch` while a blit runs it costs the CPU
  about 1.9x that but takes it off the critical path (consequence 3 of design 1.1).

### 8.3 HUD (measurement 8)

Per render, in the standalone test: HUD strips drawn, HUD draw and restore plane-words, the time
of the HUD draws in spr_emit (direct mode: the blits plus the CPU's set-up and polling), and the
model's HUD cost for the same render (`m2_cachesim` h_draw + h_rest, model units). "Scroll
renders" are those whose buffer view moved since that buffer's previous render.

| Run | Renders | Strips drawn p50 | Draw / restore plane-words p50 | HUD draws, direct mode, CCK p50 / p90 | Model HUD CCK p50 / p90 |
|---|---:|---:|---|---|---|
| stage 1 640-940, scroll renders | 58 | 8 | 6,208 / 3,744 | 42.5k / 45.2k | **33.5k** / 34.2k |
| stage 1 640-940, other renders | 238 | 0 (1 at p90) | 0 / 0 | 0 / 5.5k | 0 / 3.6k |
| stage 1 2300-2600 (no scroll), all | 296 | 0.5 (2 at p90) | 256 / 0 | 2.3k / 13.5k | 1.9k / 7.6k |
| synthetic `scroll`, scroll renders | 78 | 3 | 2,176 / 128 | 12.9k / 15.9k | 8.9k / 10.7k |

- The renderer draws exactly the model's HUD objects (8 strips on stage-1 scroll renders, the
  design's 1P figure); the model's 33.5k agrees with step 1's offline 33.7k.
- The direct-mode time is not the chain-mode cost: it includes the CPU's per-blit set-up and its
  BBUSY polling (which slows the blitter to about 0.8x), and not the restores (group 3, mixed
  with the world's). T2's chain engine gives the real figure.

### 8.4 What would bring the costs down

- **The upload hook** (design 4.1, decision G): records only, no 1,024-entry parse: up to
  10-15k per render (the parse) and the 16-byte upload of the body. **Examined in performance
  item 2 step 3 (2026-11-22) and not adopted:** other game routines write visible entries into
  entries 50-349 (section 2), so the snapshot must still read every entry and the hook alone
  saves the parse nothing. The parse loops were made cheaper instead: spr_snap 15.0k -> 10.9k
  per render in 1P, 16.2k -> 11.7k late in stage 1 and 18.2k -> 13.3k in 2P (perf2.md 7.3).
  **Adopted in step 4 (2026-11-22) as a mark, with the dirty flags:** the upload is marked, not
  replaced (its hook notes the highest entry it touched), the game's other sprite-RAM writers
  mark the 8-entry blocks they write, and the snapshot parses the marked blocks and the
  records only (section 2): spr_snap 10.9k -> 6.2k in 1P, 11.7k -> 6.5k late and 13.3k -> 8.2k
  in 2P (perf2.md 7.4). The upload itself still runs in the vblank body.
- **Reusing the grouping of unchanged runs** of the record list between snapshots (most of the
  list is unchanged); grouping is 13-15k on stage 1 and 27k on the start screen. **Done in
  performance item 2 step 4 (2026-11-22) for the groups whose pieces are unchanged** (section
  3; perf2.md 7.4): group 14.6k -> 9.7k in 1P, 15.8k -> 10.8k late and 20.9k -> 14.5k in 2P.
  "Most of the list is unchanged" is corrected by the measurement made before the step: it is
  true for the fixed/HUD groups (94-97 % of the pieces from fixed entries lie in a group with
  the same shape and position as in the previous snapshot) and false for the record list
  (17-25 % of the records are identical at the same index, the whole list in 5-9 % of the
  snapshot intervals, and 24-33 % of the record pieces lie in a group with the same shape and
  position). The record side of the grouping (5.8k / 6.6k / 9.4k in 1P / late / 2P by a rough
  regression) is untouched; a metasprite hook with a shape cache would act on it and was not
  built.
- **Leaner match and cache passes**: fewer calls and register saves per candidate (match is
  5k on stage 1, 13k on the start screen). Done for the tile-cache accesses and the present
  stamps in the resumed round (8.6); the composed-cache lookup (`spr_oc_find`: four nested
  calls with register saves, about 500 CCK per access in the game) is the next one. **Done in
  performance item 2 step 5 (2026-11-22)** ([perf2.md](perf2.md) 7.5) for the tile-miss path,
  the composed lookup and insert and the match (sections 4.2, 5.1, 5.2): before it a tile miss
  cost 412-476 CCK in the cache pass besides its decode, a composed hit about 590 and a match
  candidate about 350 (premise check, 1P / late / 2P). The cache pass went from 9.1k to 5.1k in
  1P, 12.9k to 6.5k late and 25.4k to 11.9k in 2P, the match from 4.7k to 2.3k, 5.5k to 2.4k
  and 7.1k to 3.0k (trace builds, emulated); RL_FECCK fell by 7,774 / 11,608 / 23,635 CCK in
  the timing builds. The taken-over groups of step 4 still look their composed entries up
  (2.6 / 1.9 / 2.8 per render); keeping those lookups was left optional and not built.
- **Fewer block-writing calls** (T2's writer, measured in place in 8.5): one `bq_compose` per
  composed piece costs about 520 CCK (26.5 pieces, 13.7k per render on stage 1); a call that
  composes a whole object, and an object-list draw call (`bq_objects`, T2's proposal), would
  cut most of the per-call cost. **Done in performance item 2 step 2** ([perf2.md](perf2.md) 7.2)
  as list calls: `bq_composen` takes up to 16 pieces of an object per call (515 -> 132 CCK per
  piece in 1P, 495 -> 124 in 2P), `bq_objects` up to 6 descriptors (1,883 -> 1,629 CCK per
  object in 1P, 1,687 -> 1,421 in 2P). Per render the composition blocks went from 13.4k to
  3.3k in 1P and from 26.3k to 6.4k in 2P, the draw blocks from 14.7k to 12.4k and from 32.0k
  to 25.7k (trace builds, emulated). The draw blocks gained least: `bq_e_object` is unchanged
  and its common path (about 530 bytes) still does not fit the instruction cache.
- **The restore emission** (`spr_emit_rest`, 1,190 CCK per restore blit including T2's
  `bq_copy8`): its run search scans bits one by one; `bfffo` would find word runs directly
  (est. 2-3k per render). **Done in performance item 2 step 2** (perf2.md 7.2): with the
  `bfffo` search and `bq_copy8n` (8 rectangles per call) a restore rectangle costs 1,114 ->
  544 CCK in 1P and 962 -> 414 in 2P, the restore blocks 7.0k -> 3.4k per render in 1P and
  9.9k -> 4.1k in 2P (trace builds, emulated).
- **Pre-planarised tiles** in the store (4 planes, ZX0) would drop the c2p (about 1k of the
  2.2k) at the cost of the flip in the c2p step (a bit reverse per word instead). **Done in
  performance item 2 step 1** ([perf2.md](perf2.md) 7.1), in a plane-pair form: rows of plain
  bitplane words pack 16-24 % worse over the m2 set and do not fit the store regions, while a
  byte that holds a pixel pair's four planes as bit pairs packs exactly as the chunky byte
  and converts in 4 delta swaps instead of 7 (section 6). With the decoder's own unpack loop
  that gave 2,217 -> 1,605 CCK per tile in the microbenchmark (8.2), 2,560-2,586 ->
  1,706-1,746 per tile miss in the game, and 8.6k (1P) / 18.4k (late) / 43.5k (2P) CCK per
  render (emulated).
- **`spr_prefetch`** takes the decode burst off the critical path (6).
- **A data region for `SPR_DATA`** (section 7) gives back the map's cache sizes: 1-4 % of the
  front end on stage 1, 13 % in the busiest 2P stretch, 2-4 % of modelled CPU + blitter work.
- **A cheaper ring-overflow search**: an overflow walks up to 4 x entries + 4 skips (the model's
  rule, kept so that plans match); stopping after one lap needs the same change in the model.
- **Fast RAM** (design section 15) runs the same CPU work 2-3x faster and without slowing the
  blitter.

### 8.5 In the game, by phase (resumed round)

T6 measured 98k CCK per render for `spr_prepare` in the game, twice T3's standalone front end,
and left the cause open (m2.md 4.3). This section times every phase of the sprite renderer in
the integrated game.

**Method.**
- **Build:** the m1_stage1 timing replay with the integrated modules exactly as T6 verified
  them (frozen copies of `hal.s`, `boot.s`, `blit.s`, `r_main.s` and `pf.s` in
  `build/m2/t3/integ/`), the scenario's own tile store (it leaves S3 free for the trace ring) and
  three diagnostic switches:
  - `SPR_TRACE=2`: a 128-byte record per render (all phases, counts, call counts) in a ring of
    1,024 at `MAP_S3`;
  - `SPR_EXCL=1`: every timestamp is `r_now` minus the HAL's running sum of VERTB-handler time
    (status +$60), so a phase leaves out the handlers that nested inside it, and a phase during
    which a logic tick ended is flagged;
  - `R_YIELD=0` (T2's switch): the planning is not suspended, so no tick runs inside a phase. T6's
    per-call diagnostic used the same setting.
- **Check of the method:** the same build with suspended planning (`R_YIELD=1`, the baseline)
  has a tick end inside the planning of 649 of 650 renders. The phases without one agree with
  the `R_YIELD=0` figures within 8 % (the per-call costs within 6 %).
- **Without the switches nothing changes:** the default build assembles byte-identical (checked
  for the stub-module and the integrated m1_stage1 builds).
- **Data:** gameplay vbl 760-4,360, 705 renders, means in CCK (emulated).
- **Standalone at the game's cadence:** `sprtest.py run wl:m1_stage1:760:2560:6` and
  `wl:m1_stage1:2560:4360:6` (every 6th snapshot, about the game's 9 renders per second; 596
  renders, the first render into each buffer left out). Earlier standalone figures render every
  snapshot (50 Hz).

| Phase | In the game | Standalone, game cadence | Standalone, 50 Hz (8.1, p50) |
|---|---:|---:|---:|
| `spr_snap` (the game's record list and the sprite buffer, 112 pieces) | 14.4k | 11.3k (VERTB snapshot: the whole buffer) | 11.9k |
| group | 14.5k | 13.7k | 14.7k |
| match / dirty / iso / raster | 4.1k / 2.1k / 1.0k / 5.9k | 3.9k / 1.9k / 1.0k / 6.2k | 5.3k / 2.4k / 0.5k / 3.6k |
| cache pass (27.8 tile and 6.6 composed accesses) | 16.3k | 13.6k | 4.9k |
| tile decode (6.7 misses) | 17.1k (2,550 per miss) | 16.6k (2,280 per miss) | - |
| CPU composition | 3.1k | 3.1k | - |
| group 2: composition blocks (26.5 `bq_compose`) | 13.7k (520 per call) | direct mode | - |
| group 3: restore blocks (6.4 `bq_copy8`) | 7.1k (1,190 per call) | direct mode | - |
| group 5: draw blocks (7.8 `bq_object`; HUD 6.7k of it) | 14.9k (1,900 per call) | direct mode | - |
| **sprite renderer** (the three calls) | **114.1k** | | |
| of it **`spr_prepare`** | **84.8k** | | |
| the render from `spr_snap` to the end of `spr_emit` (pf calls included) | 149.8k | | |
| VERTB handlers nested in that interval (left out above) | 2.9k | | |
| `RL_FECCK` (T2's per-render front end: snapshot, planning and chain writing; handlers included) | 155.4k | | |

**Findings.**
1. **The "doubling" of `spr_prepare` is explained.** In the game `spr_prepare` = the planner
   (group, plan, caches: 43.8k) + the decode (17.1k) + the CPU composition (3.1k) + writing the
   composition and restore blocks (20.8k). T3's standalone front end (43k at p50) left out the
   decode, the CPU composition and the block writing (the stub's direct-mode blits ran there)
   and rendered every snapshot. At the game's cadence more objects change between two renders
   into the same buffer, so the cache pass costs about three times as much (13.6k instead of
   4.9k) and the planner 40.4k instead of 32.5k. In the game the planner costs 8 % more than
   standalone at the same cadence, mostly from a cache pass 20 % slower (finding 4); the
   tick-end snapshot costs 3k more than the standalone VERTB snapshot. Nested interrupts are
   2.9k per render (2 %) in this build.
2. **The design's in-game decode figure counts logic ticks.** RL_DECCCK (the decode pass's
   `r_now` interval) per miss is 2,550 without suspended planning and 3,540 with it (the
   `R_YIELD=1` build: 181 of 650 decode passes contain a tick end, and they hold 4,393 of the
   4,633 misses); T6's timing run gives 3,700. With suspended planning a decode pass that is
   suspended counts the tick that runs meanwhile. RL_FECCK is right (T2 counts only the planning's
   own segments), so in `build/m2/t6/model/costs_t6.json` `tile_decode_cpu` (3,740) is about
   1.2k too high and the fitted `front_end_cpu` (RL_FECCK minus RL_DECCCK minus RL_CELLCCK)
   correspondingly too low; their sum per render is right. RL_CELLCCK (T1's) is timed the same
   way and is probably affected too (not checked). Request 7 (section 10) gives the fix.
3. **The block-writing calls dominate groups 2, 3 and 5.** Per call, T2's writer plus T3's set-up:
   520 CCK per `bq_compose` (T3's loop: about 70 per piece, est.), 1,190 per restore (with T3's
   raster scan), 1,900 per `bq_object` (T3's `spr_draw`: about 300, est.; T2 measured its writer
   at 950-1,040 standalone). Together 35.7k per render, 31 % of the sprite renderer.
4. **The cache pass is slower in the game than standalone** (in the first version 350 against
   255 CCK per tile access, fitted). Not the code layout (a standalone build with the diagnostic
   switches costs the same as the default), not the blitter (none of the 705 renders found it
   busy at any timestamp), not the display window (cache passes that start in the vertical
   blank cost the same as those inside the window). The cause is not isolated.
5. **Late stage 1** (m2_stage1_long, the same build, renders of vbl 8,700-11,100, 326 renders):
   140 pieces, 27 tile misses per render: the decode takes 68.8k, the cache pass 29.3k, the
   sprite renderer 209k of a 250k front end (84 %). The 768-entry tile cache thrashes there
   (section 7; request 2).

**Re-measuring.** `tools/build/m2phases.py` repeats this measurement on the current sources for
m1_stage1, m2_stage1_long and duo1_stage1: the switch `R_PHASES=1` (`r_main.s`) adds the time of
each call of the render to the record, the ring now sits at the end of S3 (after the scenario's
store) and is read out every frame, and record word 114 holds the low word of `BV_WX` (to find
scroll renders). `m2phases.py run --out DIR` builds and runs them (2.5 min); `m2phases.py compare
A B` sets two reports side by side. Method and baseline: [perf2.md](perf2.md) sections 3-4.

### 8.6 The tile-cache access path (resumed round)

The cache pass broke the design's CPU code rules (m2-design 4.1: hot loops under 256 bytes,
values in registers): each tile access went through three nested calls (`spr_tile_piece`,
`spr_tc_get`, `spr_tc_mru`) with 15 registers saved and restored on the stack in chip RAM, and
two counters in memory.

**Change** (`spr.s`, `spr_tile_run`). One call per object runs all its tile accesses:
- the hash lookup, the move to the most recently used end of the LRU list and the render stamp
  stay in registers;
- the counters are added once per object;
- a miss goes out of line to the unchanged `spr_tc_get`, which repeats the lookup and takes the
  victim.

(Since performance item 2 step 5 a miss no longer leaves `spr_tile_run`: the victim search and
the insert are inline, `spr_tc_get` and `spr_tc_mru` are gone, and the composed lookup makes no
call either; 8.4, [perf2.md](perf2.md) 7.5.)

The present-stamp loop of the cache pass inlines its head compare
(`spr_oc_same_head`), so its common path (the static objects of a static screen) calls
nothing. The first version of the change without that inlining made the start screen's cache
pass 62 % slower, because the larger code moved that loop and its callees into conflict in
the 256-byte instruction cache. The final code is faster in every measured case.

**Effect** (emulated; the plans, cache accesses and misses are unchanged, section 9.6):

| Run | Cache pass before / after | Front end (parse to cache) before / after |
|---|---|---|
| standalone stage 1 2300-2600 (mean) | 6.9k / 5.2k | 45.3k / 43.6k |
| standalone stage 1 3500-3740, every 2nd | 8.2k / 6.2k | 46.0k / 44.0k |
| standalone start screen | 3.5k / 2.9k | 62.5k / 61.9k |
| standalone busiest 2P stretch | 28.7k / 20.5k | 104.6k / 96.4k |
| standalone `scroll tickend cache` | 22.1k / 14.5k | 55.4k / 47.7k |
| standalone stage 1 at the game's cadence (596 renders) | 13.6k / 9.4k | 51.7k / 47.5k |
| **in the game, m1_stage1 gameplay** (8.5 method) | **16.3k / 10.2k** | sprite renderer 115.2k / 107.8k; RL_FECCK 156.7k / 149.1k (-4.9 %) |
| in the game, late stage 1 (m2_stage1_long) | 29.3k / 22.2k | sprite renderer 209.0k / 208.1k (more misses in the second run: 28.6 against 27.0 per render) |

A tile hit now costs about 50-130 CCK instead of 250-330 (fitted, standalone). The display-rate
effect in the baseline timing runs is in section 9.6.

---------------------------------------------------------------------------------------------------

## 9. Tests

### 9.1 The standalone test

`src/test/sprtest.s` boots without the game. It holds the modules under test (spr.s, gfx.s), the
foundation's direct-mode blit stub, and its own minimal playfield: three views with a common origin,
column streaming (every column that entered a buffer's window since its last render is copied
from the clean background and listed in the dirty list; the first render into a buffer copies the
window and sets `PDF_ALL`) and the display header of m2-design 3.2. The clean background is a
synthetic pattern defined by the byte offset from the bitmap base (word at offset o = high word of
(o / 2) x $9E3779B1), so it is consistent with the shear layout by construction. Each display list
writes COLOR00 = the snapshot number in the top border, so every screenshot names its snapshot.

`tools/amiga/sprtest.py` builds the snapshot stream (sprite-buffer writes per snapshot, records
and game flags for tick-end snapshots), the tile store (ZX0 per tile, the directory format of
section 6) and the blank flags, boots the payload, and compares every frame pen by pen ($RGF debug
palette: bank and pen) with the expected picture (pattern, then every visible piece in sprite-RAM
order). It then runs `m2_cachesim.RenderSim` (planner "minimal", hudstrip32, 2 buffers) on the
same snapshots, **with the payload's cache sizes** (`TC_N` tile entries and a ring of `OC_CAP`
units, read from the listing), and compares each render's plan with the payload's log.
`--define NAME=VAL` passes assembler symbols (for example `SPR_TC_N=1024`).

**Cases** (`sprtest.py list`): `shifts` (all 16 shifts, both flips, both side edges, top and bottom
edges), `scroll` (steps of 1-70 px both ways over static world objects; HUD strips changing and
redrawn on scroll), `overlap` (overlapping objects and clusters, an order swap, an object that
vanishes and returns), `edge` (high bytes in every field, zero, parked and blank entries, tile
numbers above 24,575, 1-px corners, more than 128 objects), `tickend` (record lists growing and
shrinking with the high-water clearing, the list bit clear, fixed and HUD entries), `cache`
(composed-ring wrap, pins and keeps; more than 1,024 distinct tiles), and since the review:
`order` (static overlapping objects whose sprite order flips, so only the order-change rule can
redraw them, plus propagation), `collide` (objects whose identity hashes collide, at the same
place and elsewhere, and the same piece set in another order; the verifier's construction) and
`big` (renders with 966 visible pieces of 940 distinct tiles, more than the tile cache holds, 5.1).
Captured segments are `wl:NAME:START:END[:STEP]` from the step-1 workloads (MAME captures,
build/ only), NAME one of m1_stage1, m1_demo, m1_attract, full2, p2.

### 9.2 Pictures: pen-exact

Final runs (`sprtest.py accept`, plus the prefetch variants; default placement), every frame
checked:

| Run | Renders | Frames checked | Wrong frames |
|---|---:|---:|---:|
| `shifts overlap edge` | 90 | 190 | 0 |
| `scroll tickend cache` | 142 | 518 | 0 |
| attract pictures, m1_demo 0-330 every 2nd | 165 | 326 | 0 |
| attract pictures, m1_demo 600-930 every 2nd | 165 | 170 | 0 |
| demo fight, m1_demo 2450-2750 | 300 | 422 | 0 |
| start screen, m1_attract 0-300 | 300 | 392 | 0 |
| stage 1 walk-in and scroll, m1_stage1 640-940 | 300 | 478 | 0 |
| stage 1 play, m1_stage1 2300-2600 | 300 | 893 | 0 |
| stage 1 play, m1_stage1 3500-3740 every 2nd | 120 | 378 | 0 |
| `order collide` | 58 | 67 | 0 |
| busiest 2P stretch, p2 186259-186409 (194 ring overflows) | 150 | 1,081 | 0 |
| `big` (6 big renders) | 12 | 408 | 0 |
| `scroll tickend cache` with `spr_prefetch` | 142 | 523 | 0 |
| m1_stage1 2300-2600 with `spr_prefetch` | 300 | 913 | 0 |

6,759 frames of 2,544 renders, 0 wrong pixels; every snapshot was shown in at least one frame.
Counters over all runs: hash collisions rejected 24 (all planted, `collide`), ring overflows 200
(194 in the 2P stretch, 6 in big renders), list overflows 13 (`edge` 7, `big` 6), tile-protection
skips and `SV_C_TERR` takes only in `big`, area overflows 0.
`sprtest.py selftest`: planted faults in the expected picture (one pen, one bank, a piece 1 px
off, a missing piece, a swapped order, a 16-px scroll error) are each caught, the unchanged
picture is not; a planted plan-checksum change is caught.

**The verifier's two planted faults** that the first suite missed are now caught by `order
collide` (`build/m2/t3/scripts/plant_check.py`): the order-change rule removed gives 11 wrong
frames and 7 differing plans; the composed-cache hit verification removed gives 19 wrong frames.

Faults found by these tests during the work, all fixed: a packed (x, y) subtraction that borrowed
across the halves when a group started above the window (the edge sweep), and two test-harness
bugs (one emulator core per process; the replay's game-flag writes over the test's log).

**Timing records.** The test's own r_now sometimes reads up to 24 CCK behind its previous value,
so a tiny phase (a decode pass with no miss, for example) can come out negative; such values are
set to 0 and counted (`timing_glitches` in results.json: at most 33 phase values in a run of 300
renders). They do not affect the checks.

### 9.3 Plans and misses against `m2_cachesim.RenderSim`

For every render of every run above: the drawn objects and the iso objects (a checksum over
index and flag in draw order, and their counts), the restore raster (checksum and word count),
tile-cache accesses and misses, composed-cache accesses and misses, and the object count are
equal to the model's with the same cache sizes, adjusted for the left-clip rectangle (4.4):
**0 differing renders**. Against the model as is: 34 renders differ (29 in the demo fight, 5 in
the 2P stretch), all by that rectangle. Reported apart: the 7 renders of the `edge` case with
more than 128 objects (the list-overflow fallback, 3) and the `big` case from its first big
render on (9 renders: the renderer empties its ring there, the model does not). The 2P stretch,
whose 3 ring overflows made 23 renders differ in the verifier's run, now matches with 194
overflows: the renderer keeps the model's head position after an overflow (5.2).

Since the resumed round `sprtest.py` also reports apart the render that follows an overflowing
one into the same buffer (render i + 2; the payload alternates the buffers), because that
buffer's list overflowed and the render is a full repaint by the fallback rule (the verifier's
remark, m2.md 8). The results say whether such renders still matched the model; in the
acceptance runs there are none (in `edge` the overflowing renders follow one another).

### 9.4 Game builds and the record rule

- **Lockstep with T5's default store.** Exact replay builds with the final spr.s and gfx.s and
  `--store auto` (the m2 set: S1, S2 and S3 up to $1FDB8E), stub blit queue, render loop and
  playfield, HAL and bootblock from git HEAD: m1_attract 20 of 20 dumps equal, m1_demo 34 of 34,
  m1_stage1 29 of 29; 1,366, 3,205 and 2,404 renders ran. The stub render loop renders inside the
  VERTB handler, in direct mode, whenever its previous render is on screen. The m1_attract and
  m1_stage1 builds needed `--no-fill-gap` then (10.6; no longer since T6).
- **The store survives.** `stores.py dump` on the final chip RAM of each run: every store region
  equals the build's files, and all 7,013 sprite tiles and 3,624 tilemap tiles in the store
  decode to their ROM tiles.
- **Negative control** (`build/m2/t3/scripts/fix_negative.sh`, m1_attract): the old placement
  (`--define SPR_DATA=$1E8000`) is refused by the assembler; forced with `SPR_IN_STORE=1`, the
  store check of the final chip RAM fails: 81,674 bytes of S3 differ, 1,475 sprite and 276
  tilemap tiles decode wrong.
- **Record rule** against MAME: section 2 (53 of 53 dump pairs; the verifier's own check: 85 of
  85).

### 9.5 Re-run

Since T6 `m2.py` builds every module real with the working-tree HAL by default, so a build with
T3's modules alone must name the stubs and the HAL explicitly.

```sh
PY=tools/.venv/bin/python
$PY tools/amiga/sprtest.py accept              # every acceptance case, one process each
$PY tools/amiga/sprtest.py run scroll --prefetch   # one case, with spr_prefetch
$PY tools/amiga/sprtest.py run wl:m1_stage1:2300:2600 --define SPR_TC_N=1024   # other cache sizes
$PY tools/amiga/sprtest.py run wl:m1_stage1:760:2560:6   # the game's render cadence (8.5)
$PY tools/amiga/sprtest.py bench               # decode microbenchmark (measurement 4)
$PY tools/amiga/sprtest.py selftest            # planted faults in the checks
$PY tools/amiga/sprtest.py report              # measurements 3, 4, 8 -> build/m2/t3/report.json
# game build with T3's modules and the foundation's stubs, T5's default store, the M1 HAL;
# lockstep and the store check
$PY tools/build/m2.py --modules all=stub,spr=real,gfx=real --hal head --boot head --debug-halt \
    --scenario tools/scenarios/m1_stage1.json --irqpts build/m1/irqpts/m1_stage1/irqpts.csv \
    --out D/exact_m1_stage1.adf
$PY tools/build/m2run.py run --adf D/exact_m1_stage1.adf --frames 30000 --turbo --out D/exact_m1_stage1 \
    --dump-vbl $($PY tools/analysis/m1_ref.py dumplist 4400) --until-vbl 4401 --final-dump
$PY tools/build/m2run.py lockstep --run D/exact_m1_stage1 --ref build/m1/ref/m1_stage1
$PY tools/build/stores.py dump D/exact_m1_stage1/chip_final.bin --store D/exact_m1_stage1.work/store
# the in-game diagnostic of 8.5 (I = the other modules, e.g. build/m2/t3/integ)
$PY tools/build/m2.py --modules blit=I/blit.s,r_main=I/r_main.s,pf=I/pf.s,spr=real,gfx=real \
    --hal I/hal.s --boot I/boot.s --define SPR_TRACE=2 --define SPR_EXCL=1 --define SPR_IN_STORE=1 \
    --define R_YIELD=0 --store scenario --scenario tools/scenarios/m1_stage1.json \
    --irqpts build/m1/irqpts/m1_stage1/irqpts.csv --out D/diag.adf
$PY tools/build/m2run.py run --adf D/diag.adf --frames 40000 --turbo --frame-log --final-dump \
    --dump-vbl 760,4360 --until-vbl 4401 --out D/diag
$PY build/m2/t3/scripts/trace2.py D/diag/chip_final.bin --from-vbl 760 --to-vbl 4360 \
    --renders D/diag/renders.csv
```
Scripts of the resumed round (outputs under `build/m2/t3/r2`, `r3`, `r4`):
`build/m2/t3/scripts/accept.sh` (`OUT=DIR`: the 14 sprtest runs, bench, selftest), `game.sh`
(the stub-module lockstep runs), `r2_diag_run.sh` (a diagnostic timing run), `trace2.py` (the
trace reader) and `integ_accept.sh DIR` (9.6). The first round's `fix_*.sh` scripts used
`m2.py`'s old defaults.

### 9.6 Resumed round: re-verification and the final code

**The integrated modules.** T1 and T2 may change their files while this task runs, so the tests
with the integrated renderer use frozen copies of `hal.s`, `boot.s`, `blit.s`, `r_main.s` and
`pf.s` taken at the start of the round (`build/m2/t3/integ/`). Built with the spr.s of that
moment, all 11 ADFs of `m2.py --all` are byte-identical to T6's verified set
(`build/m2/t6/final`). So T6's acceptance holds for those sources, and T0's comment-only edit of
`m2api.i` changed no binary.

**Before T3's change** (the code T6 integrated plus the diagnostic switches, which leave the
default build byte-identical): the 14 sprtest runs of 9.2 pass (6,763 frames, 0 wrong, 0 plan
differences after the left-clip adjustment), the bench and the selftest pass, and the
stub-module game builds stay in lockstep (m1_attract 20 of 20, m1_demo 34 of 34, m1_stage1 29 of
29, store intact).

**The final code** (8.6, `spr.s` SHA-1 6968bc2d...; `gfx.s` unchanged):

| Test | Result (emulated) |
|---|---|
| sprtest, the 14 runs of 9.2 | 14 of 14 PASS: 6,716 frames, 0 wrong pixels; plans, cache accesses and misses equal the model in every render (adjusted for the left-clip rectangle: 29 and 5 renders differ from the unadjusted model, as before) |
| sprtest at the game's cadence (`wl:m1_stage1:760:2560:6`, `2560:4360:6`) | 2,106 frames, 0 wrong, 0 plan differences (before the change 2,141, and 1,002 with the diagnostic switches); cache pass 13.6k -> 9.4k per render, front end (parse to cache) 51.7k -> 47.5k mean |
| bench, selftest | 256 of 256 decodes correct; every planted fault caught |
| stub-module game builds, m2 store, M1 HAL | lockstep m1_attract 20 of 20, m1_demo 34 of 34, m1_stage1 29 of 29; every store region intact, 7,013 + 3,624 tiles decode to their ROM tiles |
| integrated, criterion 1 (lockstep) | m1_attract 20 of 20, m1_demo 34 of 34, m1_stage1 29 of 29, m2_attract_pics 269 of 269, m2_stage1_long 206 of 206 |
| integrated, criterion 2 (pen-exact against the export slot) | 535 of 535 checked frames (15 + 30 + 24 + 265 + 201); 23 frames before the first commit are not checkable, as in T6's run |
| integrated, criterion 3 (MAME-exact, R(V)) | 535 of 535 |
| integrated, criterion 4 (sequential mode, gameplay; S = arcade busy time / Amiga busy time of a tick) | m1_stage1 S median 1.053 (p05 1.006), m2_stage1_long 1.076 (1.010); 0 Amiga-only overruns in both |
| display rate (timing replay builds, gameplay windows) | m1_stage1 **9.38** renders per second (T6: 9.09), p50 10, p5 5.56; m2_stage1_long 8.05 (7.95), p50 8.33, p5 4.55 |
| front end per render (RL_FECCK, same windows) | m1_stage1 mean 158.0k (T6: 165.6k, -4.6 %), p50 137.5k (144.8k); m2_stage1_long 198.4k (203.7k, -2.6 %) |
| code size | +168 bytes: the m2_stage1_long replay builds leave 5,572 bytes of the HAL region free (T6: 5,740) |

Two things needed more than T6's recipe to check every frame; neither is a renderer fault:
- **Late frame stripes** (m2_attract_pics, frames 99, 2100, 2102 and 2104): there the VERTB
  handler started a few lines late, so its frame stripe (COLOR00 = the frame count) begins at
  frame row 6-10 instead of at the top. `m2check`'s default rule then sees no frame stripe in
  rows 2-13 but a uniform colour in rows 16-23, takes it for a tag stripe (which exact builds do
  not have), finds no slot with that tag and reports "no slot". With `--rule frame` the four
  frames are pen-exact against slot "cur" and the run passes (265 of 265; request 8).
- **New Vrefs** (Vref = the MAME frame whose picture R(V) a displayed render must equal: its
  tag for a tick-end snapshot, tag - 1 for a VERTB fallback). The renders now finish at other
  times, so many displayed tags differ from T6's run, and T6's dense references hold no dump pair for them (m1_demo 10, m1_stage1 13 frames
  not compared; m2_stage1_long 15 frames only in the capture stream, which gives false
  mismatches in list-direct frames, as T4 documented). Headless MAME references with the
  missing pairs (`tools/analysis/m1_ref.py run`, `build/m2/t3/r4/ref/`) close the gap: every
  checked frame of the five scenarios is then MAME-exact.

Outputs: `build/m2/t3/r2` (re-verification), `r3` (first version of the change), `r4` (final
code: `r4/logs`, `r4/integ/runs`, `r4/ref`), `r2/diag` (the in-game traces of 8.5 and 8.6).

---------------------------------------------------------------------------------------------------

## 10. Interface notes and requests

1. **`PC_Y`.** m2api.i said "window y = Y + 256 Ymsb - 16". That formula gives the MAME screen
   line, and the window starts at screen line 8. spr.s followed the formula (window line =
   `PC_Y` - 8; one equate, `SPR_YOFF`). **Resolved by T6:** `PC_Y` is the window line,
   Y + 256 Ymsb - 24, as m2api.i's name, m2_workload.py and T4's checker have it. In spr.s only
   the two equates changed (`SPR_YOFF` 16 -> 24, `SPR_WIN_Y0` 8 -> 0): every conversion goes
   through them, and all 12 acceptance runs of 9.2 still pass unchanged (frames, plans; m2.md).
2. **A CPU-only data region for T3** of 84,592 bytes (83 KB), for example `MAP_SPRDATA`, built
   with `--define SPR_DATA=MAP_SPRDATA`: the tile cache and the composed cache then keep the
   map's sizes (1,024 entries, 88 KB). Until the map has one, the default placement inside
   TCACHE + OCACHE (section 7) is safe and costs 1-4 % of the front end on stage 1. The other
   ways out are map trade-offs for the integrator: the design's levers of section 7 (a 256-entry
   cell cache frees 64 KB; the work-RAM tail, 46.5 KB, once a write watch confirms it), a smaller
   store region, or `--define SPR_TC_N=...` to trade tile entries for ring units inside T3's
   regions (section 7).
3. **`spr_prefetch`** (section 6): an optional call for T2's scheduler, best placed while the
   previous chain runs.
4. Optional, for cost only: a strided D-only fill in bq (to clear a slot's mask rows by blit
   instead of the CPU), and a masked compose block (HUD strips by blit instead of the CPU).
5. **`m2_cachesim`** (T5): adopt the renderer's blit rectangle for objects clipped at the left
   window edge with a non-zero shift (4.4). The ring-overflow difference the verifier found is
   gone: the renderer now follows the model (5.2).
6. **`m2.py` gap fill** (T0/T5): with the real gfx.s and the m2 store, the m1_stage1 and
   m1_attract exact builds stopped with "the resident part and the gap blobs reach into S2";
   `--no-fill-gap` built them. **Resolved by T6** (a false alarm of a first-pass assembler
   conditional; the check moved to Python).
7. **A planning CPU clock** (T2, `r_main.s`): a call, for example `r_cpu` (out d0.l = the
   planning's own CPU time so far: RV_FEACC plus the current segment), that spr.s and pf.s use
   for their phase timestamps instead of `r_now`. With suspended planning, an `r_now` interval
   that spans a suspension counts the logic tick that ran meanwhile: RL_DECCCK comes out at 3.5-
   3.7k CCK per tile miss instead of 2.55k (8.5, finding 2), and RL_CELLCCK is timed the same way.
   Until then the decode figure for the model is the one of 8.5, and `costs_t6.json` should move
   about 1.2k per tile miss from `tile_decode_cpu` to the per-render front end (T5/T6).
   **Done by T6:** `r_cpu` in r_main.s (m2api.i), used by `spr_now` (except under `SPR_EXCL`) and
   T1's `pf_now`; in the game decode now measures 2.85k per tile miss and cell composition 6.4k
   per cell, and the refitted model costs are the preset `step2` (design 9.5).
8. **`m2check` and late frame stripes** (T4): in builds without a tag stripe (every exact build:
   T4's tag stripe was not adopted), a frame stripe that starts a few rows late is read as a tag
   stripe and the frame becomes "no slot" (9.6: 4 frames of m2_attract_pics). The default rule
   could ignore a "tag stripe" whose value equals the frame count (or use the tag rule only when
   the build defines one). **Done by T6:** m2check reads such a stripe as the late frame stripe
   when it is the frame count of the frame just shown and matches neither slot's tag (1 frame of
   T6's final m2_stage1_long run).
9. **A per-object composition call** (T2): `bq_compose` per piece costs about 520 CCK in place
   (8.5), 13.7k per stage-1 render; one call for a whole composed object (its pieces and their
   slot offsets) would save most of it. Optional, for cost only, like `bq_objects`. Both exist
   since performance item 2 step 2, as the list calls `bq_composen` and `bq_objects` (8.4).

---------------------------------------------------------------------------------------------------

## 11. Open issues

1. **The front end costs several times the design's estimate.** In the game the sprite renderer
   takes 108k CCK per stage-1 render with the final code (70 % of the front end) against the 15k
   the design assumed for parse, group, plan and chain building; the tile decode 2.55k per miss
   against 1k (8.5). Section 8.4 lists the levers; the largest remaining parts are the decode,
   the block-writing calls (T2's writer, requests 9 and `bq_objects`), the snapshot parse (the
   upload hook) and the grouping. (Performance item 2 has since cut the decode in step 1 and
   the block-writing calls in step 2: perf2.md 7.1 and 7.2. Step 3 made the snapshot parse
   cheaper without the upload hook: perf2.md 7.3. Step 4 made the snapshot work by blocks from
   marks on the game's sprite-RAM writers, the upload among them, and lets the grouping take
   unchanged groups over: perf2.md 7.4.)
2. **Resolved by T6 (request 7):** the in-game decode is now timed with `r_cpu` (2.85k per tile
   miss) and the model's costs were refitted (design 9.5). The original item:
   **The decode figure of design section 9.5 and `costs_t6.json`** (3.7k per tile miss) counts
   logic ticks that ran while the planning was suspended (8.5, finding 2). The fix is a planning
   CPU clock (request 7); meanwhile the model should use 2.55k and move the difference to the
   per-render front end. RL_CELLCCK (T1) probably has the same bias (not checked).
3. **The cache pass is about 20 % slower in the game than standalone** at the same cadence (8.5,
   finding 4); code layout, blitter and display window are ruled out, the cause is not isolated.
   The 68020's 256-byte instruction cache makes the passes sensitive to code placement: the first
   version of the tile-path change slowed the start screen by moving an unrelated loop (8.6).
   Any later change to spr.s should be timed on the start screen and on stage 1.
4. **`spr_prefetch`** needs T2 to call it while the previous chain runs; its contract is in 6.
   It stages at most 32 tiles (the 2P capture shows up to 108 misses in one render; late stage 1
   in the game 27 per render on average, 8.5). Only the previous render's tile entries are
   protected from eviction (5.1); a deeper pipeline (triple buffering) needs the protection
   widened. Not adopted by T6.
5. **Overlapped scheduling** (T2's overlap mode, on in the playable build) relies on three
   sequential-mode assumptions: a big render empties the ring (5.1), spill entries are ring
   units without protection, and `SV_C_TERR` takes a previous-render tile entry. Before such a
   render the previous chain must have finished. None of them occurs in the game data (T6's
   overlap runs: 0 deadline hits, every frame exact).
6. **Map**: `SPR_DATA` is inside T3's cache regions at the cost of 256 tile entries and 32 KB of
   composed cache (section 7); a region of its own is requested (10.2) and was not adopted by T6
   (no free 83 KB). Late stage 1 shows what it costs: 27 tile misses and 69k of decode per
   render (8.5, finding 5).
7. **Blitter register-state tracking** across restore, cell, compose and draw blocks: done by T2's
   chain writer (`bq_st`, 4.5). Resolved.
8. **Fallbacks rarely or never seen in the data**: more than 128 objects (full repaint; at most
   85 in the captures), a masked strip with more than 4 pieces per unit (drawn piece by piece; at
   most 3.5 in full2) and big renders (at most 551 pieces) never occur in game data. Composed-ring
   overflow (drawn piece by piece) does occur in game data with the 357-unit ring (the default
   before M3 S3, 335 units since: section 7; these counts are the 357-unit ring's): 0 in
   the stage-1 runs of 9.2, but 194 in 150 renders of the busiest 2P stretch, and in the
   verifier's runs 2 over the whole of stage 1 at every 15th snapshot, 4-6 in a whole m1_stage1
   game run (about 2,400 renders) and 11-88 per 150 renders in heavy 1P stretches of full2. All
   pen-exact, and equal to the model's overflows.
9. **The one-word rectangle difference** with the model for left-clipped shifted objects (4.4;
   request 5 to T5, not adopted yet).
10. **`m2check`'s late-frame-stripe misreading** (request 8): with the default rule, 4 frames of the
    final code's m2_attract_pics run are "no slot"; they are exact with `--rule frame`. A T4 fix.
11. **MAME references for new timings**: whenever render timing changes, the displayed tags move
    and T6's dense references may lack the dump pairs; `m1_ref.py run` with the needed pairs
    (9.6) closes the gap. A reference generator driven by an Amiga run's Vrefs would make this
    automatic (T4).
12. **Stack** (est., static reading): the deepest chain, spr_emit -> spr_draw_pieces -> spr_draw ->
    bq_object, takes about 230 bytes, about 260 with a timestamp inside; the tile path's new
    chain, before performance item 2 step 5 (spr_prepare -> spr_cache -> spr_tile_run ->
    spr_tc_get -> spr_tc_mru), about 180; since step 5 it ends in spr_tile_run, which saves
    one register (perf2.md 7.5; stackprobe not rerun). The
    renderer stack is at least 1 KB (T2). Since performance item 2 step 2 `spr_emit` holds 192
    bytes more (the draw list) and `spr_prepare` 128 or 96 bytes more while a list call runs.
    Measured then (low-water mark in the chip RAM dumps of the nine timing-report runs): 471-677
    bytes of the 1,324-byte planning stack used, 450-454 before the step (perf2.md 7.2).
13. **Identity hash**: nearly linear in tile numbers, so collisions are easy to construct (the
    `collide` case). They cost a lookup, never a wrong picture (verified lists); a stronger mix
    would make the verification a rarity.
14. **High-water clearing**: inclusive and exclusive clearing of the entry at the high-water mark
    cannot be told apart in the MAME data (that entry never held a non-zero tile); spr.s clears
    it, which is harmless either way.
15. **Optional lever not built**: the opaque bounding box of composed objects (design 4.3). With a
    CPU-bound renderer it would save blitter time only (est. about 6k free-slot CCK per stage-1
    render, about 2-3 % of a render), and `m2_cachesim` has no such option to compare plans
    with; the CPU levers of 8.4 come first.
16. **Everything is emulated** (PUAE). Nothing ran on real hardware.
