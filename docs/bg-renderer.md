# BG (layer 1) renderer for the A1200 (milestone 1)

Status (2026-11-20): implemented and verified standalone on the emulated A1200 (PUAE,
cycle-exact). 29 snapshots (title, attract screens, stage 1 street and bonus, horizontal and
vertical wrap, a moving-scroll sweep, cost probes): **every checked frame pixel-exact,
1,471 of 1,471**, including the transition frames between snapshots. Integrated into the M1
HAL and checked in the running game (docs/m1.md): 83 of 83 checked game frames pen-exact.
All figures below are emulated, not measured on real hardware.

| File | Purpose |
|---|---|
| `src/hal/bg.s` | the renderer (`bg_init`, `bg_frame`), included by the HAL |
| `tools/build/bgtiles.py` | builds the BG tile store from the ROMs into `build/m1/bg/` |
| `src/test/bgtest.s` | standalone test payload (snapshot player) |
| `tools/amiga/bgtest.py` | builds the test data, ADF, runs it headless, checks every frame |
| `tools/amiga/bgcheck.py` | screenshot + chip-RAM checker (CLI and Python API), also for the game |

## 1. Design

**Display.** PAL lores, 4 bitplanes, a 320x240 window at PAL lines $34-$123 (DIWSTRT $3481,
DIWSTOP $24C1). Bitplane fetch starts one word early (DDFSTRT $30, DDFSTOP $D0, 21 words) so
BPLCON1 can do the fine scroll. FMODE 0, BPLCON3 $0C00, BPLCON4 $0011 (OCS-compatible AGA
setup). Palette for M1: colour k = 12-bit grey $kkk (RGB 17k on AGA), so a screenshot maps
back to pens exactly. Arcade visible line 8 + v is display line $34 + v.

**Bitmap.** Each display buffer mirrors the whole 512x512 tilemap: interleaved, 4 planes,
53 words (848 px) per plane row, 512 lines (106 bytes per plane row, 424 per line,
217,088 bytes).
- Bitmap x = tilemap x + 16: word w holds tilemap column (w - 1) & 31.
- Columns 0-19 are drawn a second time at words 33-52, so every 336-px fetch window
  (fetch start word q = (sx + 15) >> 4, 0..32) is contiguous in memory. Horizontal wrap needs
  no special case.
- Word 0 is fetched only when sx = 0 and is then hidden by the fine-scroll delay; it is never
  displayed and never drawn.
- Tilemap row y = bitmap line y. Vertical wrap is a copper split: the line that shows tilemap
  row 0 gets its bitplane pointers reloaded (WAIT at hpos $E0 of the line before; the $FFDF
  wait is added when that line is 256 or later).

**Scroll registers to display.** sx, sy = effective layer-1 scroll (section 6).
- Top bitplane pointer = buffer + ((8 + sy) & 511) * 424 + 2q + plane * 106.
- BPLCON1 = d * $11 with d = (16 - (sx & 15)) & 15.
- With DIWSTRT $81 the first displayed pixel is fetched pixel 16 - d = bitmap x sx + 16.
- Modulo 424 - 42 = 382 for both playfields.

**Updates.** Only changed tilemap cells are drawn. Every `bg_frame` compares the 1,024 cells
(attr+tile long) of $082000 with the back buffer's shadow (`cmpm.l` / `dbne`). For each
difference it stores the new value in the shadow and copies the tile image with one A->D blit
(1 word x 64 lines: 16 rows x 4 interleaved planes, destination modulo 104). Cells in columns
0-19 get a second blit at +64 bytes. The game streams one 16-px column at a time, so a scroll
step normally changes 15 cells.

**Double buffering and commit.** Two bitmaps, two shadows, two copper lists.
- `bg_frame` draws only into the back buffer. It stops drawing once BG_BUDGET colour clocks
  (default 20,000, about 28 % of a frame) have passed since its entry. The rest is found by the
  next call's diff, so no work is lost.
- When the back buffer has no difference left and holds something new, the call schedules a
  swap. It always builds a complete copper list for the next frame (buffer + scroll) into the
  other list and writes COP1LC, which the copper takes at the next vertical blank. A scheduled
  state is therefore on screen exactly one frame later, never torn.
- The next call then catches the other buffer up.
- The first thing each call does is **commit** the state scheduled by the previous call, which
  is the one on screen in the current frame: it updates the exported state (section 9).

**Changes that span several frames** (scene changes, about 1,000 cells, 1,700 blits):
- the display keeps the previous complete picture until the back buffer is complete;
- the new picture appears 7-10 frames after the VRAM change (measured, section 7);
- scroll changes still apply immediately to the picture on screen.

## 2. Memory use (A1200 chip RAM)

| Range | Bytes | Content |
|---|---|---|
| $083100-$08B0FF | 32,768 | tile store: table T (16,384 words) |
| $08B100-$08B5B7 | 1,208 | tile store: 151 flip records |
| $08B5C0-$0BFFBF | 215,552 | tile store: images, part A |
| $0C0010-$0EA70F | 173,824 | tile store: images, part B (88,368 bytes of the two regions still free) |
| $140008-$175007 | 217,088 | bitmap 0 |
| $175008-$175107 | 256 | copper list 0 (188 bytes used at most) |
| $175108-$176107 | 4,096 | shadow 0 (VRAM as drawn into bitmap 0) |
| $176108-$177107 | 4,096 | `bg_shadow` (exported, current shown state) |
| $177108-$178107 | 4,096 | `bg_shadow_prev` (exported, previous shown state) |
| $178108-$178127 | 32 | `bg_scroll` export block |
| $178128-$178167 | 64 | renderer variables |
| $178168-$17818F | 40 | `bg_stats` |
| $178200-$1795FF | 5,120 | differing-cell flags (1,024 bytes) and two 1,024-word cell lists |
| $180008-$1B5007 | 217,088 | bitmap 1 |
| $1B5008-$1B5107 | 256 | copper list 1 |
| $1B5108-$1B6107 | 4,096 | shadow 1 |

- Code: 1,404 bytes inside the HAL (68020 instructions).
- `bg_init` initialises everything in $140008-$1BFFFF that it uses. It must run after the HAL
  has unpacked the payload's blobs, because the payload may extend into that area at load
  time.
- The regions $175108-$17FFFF and $1B5108-$1BFFFF hold only small data; about 37 KB and 44 KB
  are free there.

## 3. Tile-store format (`tools/build/bgtiles.py`)

- **Image.** One 16x16 tile in one orientation, 128 bytes, row-interleaved planar: for each
  of the 16 rows, the words of planes 0, 1, 2, 3. MSB = leftmost pixel; plane k = pen bit k.
  The layout matches the destination bitmap, so one blit copies a whole tile. Images are
  16-byte aligned and identical images are stored once.
- **Image code** = (address - $080000) >> 4, which fits in 15 bits for the whole store.
- **T** ($083100): 16,384 words indexed by tile number & $3FFF.
  - Bit 15 clear: the image code of the tile, used for every orientation.
  - Bit 15 set: a record index r. The record at $08B100 + 8r holds the four image codes for
    flip = (attr >> 6) & 3 (0 none, 1 X, 2 Y, 3 XY).
- Tiles or orientations outside the store point at a MISSING image: our own 4x4 checkerboard
  of pens 1 and 15. A miss is visible and the checker flags it.
- **Contents.** The builder takes everything from the game's own data (code-map.md 7.5):
  - The **level maps** for layer 1 of levels 0 (street), 1 and 2 (bonus 1P/2P) and 3
    (factory, used by the attract demo):
    - The header offsets are in the init-data image at work-RAM +$1E2 (layer 0's are at
      +$202).
    - A header is: word columns, word rows, long column dictionary, then one byte per map
      column.
    - A dictionary column is 15 x (attr, tile) words. Every dictionary column the map uses is
      included, with the flip bits of its attr words.
  - The **fixed screens** drawn into $082000 by $004C4A:
    - The screens form a chain from $040006: word columns, word rows, columns x rows tile
      words, then a 6-byte header before the next screen. The chain has 455 screens.
    - 12 of them are drawn on layer 1 by static calls; they are listed by offset in the
      builder.
    - Two word tables of offsets are used by the dynamic layer-1 calls at $0029DE and $003284.
    - Fixed screens take the caller's attr word. They are unflipped, except one that a call
      draws X-flipped.
- **Result** (from the user's ROMs, `build/m1/bg/store.json`):

  | Item | Value |
  |---|---|
  | (tile, flip) combinations | 3,156 |
  | Distinct tiles | 3,005 |
  | Combinations with a flip | 151 |
  | Unique images (including MISSING) | 3,042, of 3,731 that fit |
  | Store size | 423,360 bytes: region A 249,536, region B 173,824 |
  | Tiles that did not fit | 0 |

- `--verify` checks every layer-1 (tile, flip) of the 20 attract captures and the 57 captures
  of the user recording up to the end of stage 1 against the store: no combination is
  missing.
- Outputs: `build/m1/bg/store_a.bin` (dest $083100) and `store_b.bin` (dest $0C0010), raw and
  unpacked, listed in `build/m1/bg/blobs.json` as `[{"path", "dest"}]` for the core build to
  pack. `store.json` holds the report.

## 4. Flip handling

The blitter cannot mirror X. A Y flip cannot be done in one blit either, because the
interleaved image would need a negative modulo between rows but a positive one between the
planes of a row. Every orientation the data uses is therefore stored as its own pre-flipped
image, selected through the record of section 3:
- 151 combinations, 5 % of all;
- 37 KB of images at most, fewer after deduplication (symmetric tiles share the plain image).

The renderer cost is the same for every orientation: one table lookup, plus one record lookup
when bit 15 is set.

## 5. Scroll-latch handling

MAME latches the layer-1 scroll when registers 0 and 1 are written:
- writing reg0 sets scrollx = reg2 + 7;
- writing reg1 sets scrolly = reg3 + 4.

The game's vblank body ($004BDE, called twice from $004D76) writes reg2, reg3 and then reg0,
reg1. So after every vblank body the latched layer-1 values are a function of the final
register contents:
- sx = ($0C0004 + 7) & 511;
- sy = ($0C0006 + 4) & 511.

`bg_getscroll` computes exactly this, after the game's vblank body. These values match
`tools/mame/lua/gfx_capture.lua` on every attract and full1 capture (checked: all 158).
- The generic fill at $004118 also writes the registers, in ascending order, and MAME then
  latches from the old reg2/reg3. Any such value is replaced by the next vblank body before
  `bg_frame` runs, so it cannot reach the Amiga display.
- Display latency: register or VRAM changes seen by `bg_frame` in frame N are on screen from
  frame N+1 (VRAM changes later if the budget runs out).

## 6. Costs (emulated)

All costs below are on the A1200 in PUAE cycle-exact mode, in colour clocks, measured with the
beam position at `bg_frame` entry and exit. One frame is 313 x 227 = 71,051 colour clocks; one
line is 227. "CPU" is entry to return, including blitter waits. The blitter is idle at most
about 280 colour clocks after the return.

| Situation | CPU per frame | % of frame |
|---|---|---|
| No VRAM change (scroll only), median | 4,884 | 6.9 % |
| The frame after a swap (previous-state update, 15 cells) | 5,168-5,172 | 7.3 % |
| One streamed column, 15 cells in columns 20-31 (15 blits) | 7,836-8,169 | 11.0-11.5 % |
| One streamed column, 15 cells in columns 0-19 (30 blits) | 10,517-11,088 | 14.8-15.6 % |
| Scene change, budget-limited (max over all frames) | 21,529 | 30.3 % |

These are the figures of the last `bgtest.py` run, after the clock fix below (each beam read
is now two reads, about 1-3 % more per drawing frame). The integrated game measures the same
range (docs/m1.md section 4).

- A streamed column costs two consecutive frames at the figure above (one per buffer), then
  one frame at 5,160, then idle.
- **Per blit:** about 193 colour clocks including the per-cell CPU work (median over the
  budget-limited frames). The 64-word A->D copy alone is 128. A budget-limited frame draws
  80-90 blits, which is 40-57 cells.
- **Most of the idle cost is the diff:** 2,048 long reads of chip RAM, about 2.3 colour clocks
  each. The copper list build and the commit are a few hundred.
- Full-screen changes reach the screen after 7-10 frames, and both buffers converge after
  about twice that.
- **`bg_init`** draws both buffers completely. Its time was not measured; the estimate is
  1,664 blits x 2 x ~190 colour clocks, about 9 frames.
- An earlier version measured the option BG_NASTY (BLTPRI set while drawing): no gain. The
  per-cell work is limited by the CPU's chip-RAM accesses (code and data are all in chip RAM
  on the A1200), not by the blitter. The option is kept but off.
- Copying the two 4 KB shadows at each swap (first version) cost about 4,200 colour clocks per
  copy. The current version updates only the cells where the buffers differ.

## 7. Test procedure

```sh
tools/.venv/bin/python tools/build/bgtiles.py --verify    # tile store + check against captures
tools/.venv/bin/python tools/amiga/bgtest.py               # build test ADF, run, check every frame
tools/.venv/bin/python tools/amiga/bgcheck.py build/m1/bgtest/s28.png build/m1/bgtest/s28.chip
```

**`bgtest.py` steps:**
1. It builds the store.
2. It writes `build/m1/bgtest/bgtest_data.bin` (snapshot table, VRAM images, store blobs, all
   ROM-derived, build/ only).
3. It assembles `src/test/bgtest.s` (vasm `-m68020 -I src -I build/m1/bgtest`) and writes
   `bgtest.adf` with `adf.py`.
4. It boots the ADF with `emu.py`'s `Emu` on the a1200 model, cycle-exact, with turbo floppy
   (the payload is 490 KB).

**The payload:**
- It copies the store blobs to their places, loads snapshot 0 and calls `bg_init`.
- In every VERTB it plays the snapshot list like the game would: it writes the layer-1 VRAM
  image into $082000 and the raw registers into $0C0000-$0C0007 (game order), then calls
  `bg_frame` exactly where the HAL will.
- A snapshot is held for 56 frames, or 24-40 for the probes.
- The sweep snapshot then moves reg2/reg3 by +1/+3 per frame for 32 frames, through x wrap
  511 -> 0 and through vertical split positions.
- It writes the M1 status block at $1FF000 and a per-frame cost log at $1E0000 (16 bytes per
  VERTB).

**The runner** checks every emulated frame from the first displayed one with `bgcheck.check`.

**Snapshots** (labels in `tools/amiga/bgtest.py`; captures from `build/gfx/capture/`):
- title, story, profile, instructions, seal_screen, scores_factory (attract; X-flipped
  tiles), select;
- street at sx 28, 354, 194 (X flips), 409, 89, 473, 491 and 37 (five of them wrap
  horizontally), bonus;
- synthetic sy on real street VRAM: the split at display line 92, at lines 255, 256 and 257
  (the $FFDF cases), on the first and the last display line (the latter at sx 511);
- the sweep;
- six column probes at sx 0 and 497.

Results are written to `build/m1/bgtest/results.json`: per snapshot the frames checked, exact
frames, the first frame the new picture is shown, the slot used and the costs. The last frame
of each snapshot is saved as `sNN.png` and `sNN.diff.png` (screenshot | expected pens,
mismatches in magenta).

**Result:** 1,471/1,471 frames pixel-exact, 29/29 snapshots. 12-51 s wall time on the
reference host (last re-run, after the clock fix: 35.6 s with other emulator runs in
parallel).

## 8. Checker and emulator facts (`tools/amiga/bgcheck.py`)

- **Inputs:** a screenshot (PNG or array) and the chip-RAM dump of the same emulated frame.
- **What it reads:** the status block ($1FF000: +$10 address of `bg_shadow`, +$14 address of
  the `bg_scroll` export block).
- **What it renders:** the expected 320x240 pen image with `ref_render.tilemap_pixels`
  (layer 1 only, MAME's visible lines 8..247).
- **How it reads the screenshot:** it maps the screenshot to pens through the grey palette.
  Non-grey pixels count as mismatches.
- **What it reports:** mismatching pixels, the slot used, sx, sy, a bounding box and an
  optional diff PNG. Exit code 0 means no mismatch.
- **Window position (measured):** display pixel (0,0) is at (20, 26) in `emu.py`'s 360x287
  lores frame (`DEFAULT_OFFSET`). `--search` finds it again by trying every position.
- **Frame timing (measured):**
  - PUAE's `retro_run()` returns a few colour clocks into the next Amiga frame, after the
    level-3 interrupt has started.
  - The screenshot is the frame before that.
  - So in a dump the frame's commit may or may not have happened yet. In the test it had
    usually happened (the handler is short). In the game's halted dumps (taken before the
    vblank body, `m1run.py run --dump-png`) it never has: "cur" matched in all 83 checked
    frames (docs/m1.md section 3.2).
- **Two complete states:** the renderer therefore exports two complete states:
  - "cur" = `bg_shadow` and sx, sy;
  - "prev" = `bg_shadow_prev` and its sx, sy, the state shown in the frame before.
  - The commit makes prev equal to cur before it changes cur, so one of the two is always the
    screenshot's frame.
  - The checker compares both and reports the better one, so a one-frame display latency
    error would not be detected by this tool. The lockstep RAM checks are the place for that.
  - In the test, "prev" matched on the frames where the shown state changed, "cur" on all
    others.
- **Python API:**
  - `check(img, ram, offset=None, search=False, status=0x1FF000, diff_png=None, cache=None)`;
  - `read_state(ram)`;
  - `expected_pens(vram1, sx, sy)`;
  - `screen_pens(img)`;
  - `find_offset(img, expected)`;
  - `save_diff(path, shot, expected, bad)`.

## 9. Integration (core HAL)

- **Assembling:** `include "hal/bg.s"` (assemble with `-I src`). The code uses 68020
  addressing modes, so assemble with `-m68020`, or put `machine 68020` before the include.
  Every label starts with `bg_`, `BG_`, `BGV_`, `BGS_` or `BGX_`.
- **Overrides:** `BG_BUDGET` (default 20000) and `BG_NASTY` (off). Define them before the
  include.
- **Order at boot:**
  1. unpack the store blobs from `build/m1/bg/blobs.json` to $083100 and $0C0010;
  2. call `bg_init` (interrupts off; it enables DMAEN|BLTEN, then BPLEN|COPEN, and loads
     COP1LC);
  3. write status +$10 = `bg_shadow` and +$14 = `bg_scroll` (both constant).
- **Each VERTB:** level-3 handler → game vblank body → `jsr bg_frame`. All registers are
  preserved. The renderer owns COP1LC, the bitplane/display registers, colours 0-15 and the
  blitter while it runs (it waits for the blitter on entry).
- **Export block** at `bg_scroll`:
  - +0 w sx, +2 w sy, +4 l tag (`bg_stats` call count at commit);
  - +8 w sx, +10 w sy, +12 l tag of the previous state;
  - +16 l address of `bg_shadow_prev`.
- **`bg_stats`:**

  | Offset | Size | Content |
  |---|---|---|
  | +0 | l | calls |
  | +4 | w | cells of the last call |
  | +6 | w | blits of the last call |
  | +8 | l | CPU colour clocks of the last call |
  | +12 | l | maximum CPU colour clocks |
  | +16 | l | colour clocks until the blitter is idle |
  | +20 | l | maximum of that |
  | +24 | l | total cells |
  | +28 | l | swaps |
  | +32 | l | calls that ran out of budget |
  | +36 | w | cells of the call that set the maximum |

  Size 40 bytes.
- **Do not touch:** the HAL must not use $140008-$1BFFFF or the store regions, and must not
  enable sprite DMA in M1.

## 10. Known limits

- **Pens only.** The 4 planes hold the pen; the tile's palette (attr bits 0-3) is ignored. M3
  has to add colour, for example with more planes or per-palette copper banks.
- **Store coverage.** It covers the title, attract and stage 1 (levels 0-3 plus the layer-1
  fixed screens). Other stages show the MISSING checkerboard until their levels are added
  (one line in `LEVELS`). A per-stage store is part of the M6 loader.
- **Cost of the diff.** The full-VRAM diff costs about 7 % of every frame even without
  changes. A write hook on $004ABC/$004C4A (the optional speed hooks of feasibility.md 3.1)
  could mark dirty cells and remove most of it.
- **Scene changes** show the previous picture for 7-10 frames, with the new scroll applied to
  it.
- **Scroll during a long redraw.** The display stays on the previous complete buffer and moves
  only through scroll changes. During normal play, which streams columns ahead of the view,
  this never happens.
- **One-frame latency, measured against MAME.** The display is one frame behind the
  `bg_frame` call that saw the change. In the integrated game (docs/m1.md section 3.2) the
  frame shown between bodies N-1 and N is MAME's layer 1 of vbl N-1, while the arcade shows
  vbl N's scroll in that interval: the Amiga BG is one vblank late. It shows only while the
  scroll moves (3 of 28 stage-1 dumps; 2-3 px). The arcade's own FG scroll is one vblank
  behind its BG scroll (`ref_render.py`'s latch model), so the Amiga BG now has the FG's
  timing. M2 has to choose one latency for BG, FG and sprites.
- **Cells outside the visible tilemap.** Stray game writes to $083000-$0830CF are ignored, as
  in MAME, where they are outside the tilemap.
- **Clock read (fixed in the integration run).** `bg_beam` read VPOSR:VHPOSR as one long,
  which is two word reads: at the 255->256 and 312->0 line changes, V8 and V7-V0 could come
  from different lines (an error of 256 lines, 58,112 colour clocks). In the game this showed
  only in replay test builds, where `bg_frame` can run at any beam line: `bg_stats` maxima of
  34,065 and 63,101 colour clocks for calls the HAL measured at most 23,084. The same read
  feeds the budget check (a false "out of budget" stop). It now reads until two reads agree
  on the line.
- **Emulated only.** No real-hardware measurement. The 68020 timing in PUAE is an
  approximation, and these costs are bus-bound.
