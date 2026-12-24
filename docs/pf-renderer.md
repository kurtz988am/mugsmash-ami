# M2 playfield renderer (T1): BG and FG on the 8-plane display

Status (2026-11-21): M2 step 2, task T1. Implemented, integrated by T6 ([m2.md](m2.md)), and
re-verified in the resumed step 2 against the integrated tree, all on the **emulated** A1200
(PUAE, cycle-exact 68EC020 at 14 MHz, chip RAM only). Nothing here ran on real hardware.
Specification: [m2-design.md](m2-design.md) sections 3.2-3.5, 4.4, 6, 7 and 8; interfaces:
`src/hal/m2api.i` (T0). This document holds no ROM content: only addresses, sizes, counts and
measurements.

**What the resumed run added** (section 10 has the details):
- pf now detects a change of `pal2bank` (FG or BG entries) by itself and redraws the playfield,
  so M3 needs no extra entry point (section 2.3);
- the benchmark measures the final shown-buffer bit (COPER) and the margin directly, with a
  copper delay sweep (section 5.4). It also fixes a regression: since T6 changed the bit, the
  old benchmark could not complete (section 10);
- the test has a third planted fault, in the payload itself (pal2bank), and a frame matcher
  that finds its place again after a run of wrong frames (section 4).

**Terms.**
- *CCK*: a PAL colour clock (1/3,546,895 s; 227 per line, 71,051 per frame).
- *Snapshot*: the game state a render draws (`r_snap`).
- *Render*: drawing one snapshot into a back buffer.
- *View*: pf's description of one bitmap (`BV_*`).
- *Clean background*: a third bitmap with BG and FG but no objects, the source of every
  restore and copy.
- *Composite cell*: one 16x16 BG cell with the FG cell over it, as an opaque 8-plane image.
- *Shear*: scrolling by moving the bitplane pointers through a linear strip of 48-byte plane
  rows (m2-design 3.2).
- *pal2bank*: the table that maps a layer's arcade palette (0-15) to a 16-colour bank of the
  256-colour Amiga palette (m2-design 3.3; the identity in M2). M3 S1: one table per snapshot
  set (`SN_P2B`), written by the allocator `r_alloc` on fast builds (`M3_ALLOC`, section 7
  item 7); M3's design: [m3-design.md](m3-design.md).

| File | Purpose |
|---|---|
| `src/hal/pf.s` | the module: `pf_init`, `pf_view`, `pf_snap`, `pf_prepare`, `pf_emit`, `pf_header`, `pf_commit`, plus `pf_palhdr` (M3-style palette loads) |
| `src/test/pftest.s` | the display test payload: step 1's spike D (`PFT_PF = 0`) and pf.s's test driver (`PFT_PF = 1`), microbenchmarks (`PFT_BENCH = 1`), planted faults (`PFT_PLANT` 1-3) |
| `tools/amiga/pftest.py` | builds, runs and checks it: `run`, `run --spike`, `scenes`, `bench`, `selftest`, `game`, `explore` |

## 1. Results (all emulated)

Final runs of the resumed step 2, with the pf.s of this document. "Before" = the same tests on
the pf.s as T6 integrated it, re-run first in this session: identical results except where
noted.

| Test | What | Result |
|---|---|---|
| `pftest.py run` (measurement 1 with pf.s) | 1,427 synthetic states: all 64 fine positions in both buffers and both directions, steps 1-255 px, Y 0-15, both exact slack ends (x = -32,767 and +32,832, in both buffers) and the rebase 1 px past them, BGX jumps, two scene changes, cell pokes on both layers, **pal2bank changes** (14 states: both layers permuted, a merge, BG only, FG only, back to the identity; with and without a scroll), FG offsets (X +32, -16, +48; Y +16, +1, +7, +15, +5), a mode miss (X +5), cell-cache pressure (2,411 misses), 41 copper flips | **3,114 frames, 0 wrong pixels**. Every state's log (x, origin, plane pointer, BPLCON1, Y, full redraw, clean cells, column and cell copies, cache misses and accesses, dirty-list entries, copy words) equals an independent Python model, and so do pf's counters, `PFS_P2B` (6) included. The shown bit is right in all 3,114 frames. Before: 1,413 states (no pal2bank cases), 3,049 frames, 0 wrong |
| `pftest.py scenes` | M1's 29 bgtest snapshots with **both layers** at 8 planes: title, attract screens, streets with X wraps and X flips, bonus, vertical wraps at lines 255-257, the first and last line, the sweep, column probes. Also real-VRAM scroll sweeps (+7, -13, +3 px per state) and real FG offsets (X +16, -32; Y +1, -6, and +8 in a capture) | **922 frames, 0 wrong pixels**; the logs equal the model (before: 922) |
| `run` and `scenes` with `--define PF_SHADOW=2` | the same, with the window-rows shadow copy (2.6) | 3,288 and 914 frames, 0 wrong pixels; all checks pass |
| `pftest.py selftest` | faults planted in the expectation: 1, 16 and 64 px shifts, a line shift, FG only shifted, the next state's VRAM, swapped planes, one bank bit, **another pal2bank**. Faults planted in the payload: plant 1, the plane pointer without the "- 1" of the formula; plant 2, one stale cell; **plant 3, pf never sees a pal2bank change** | every fault caught. Plant 1 fails exactly in the two d = 0 states of its run, plant 2 exactly in the planted state. Plant 3 fails with 19 wrong frames, all showing pal2bank states; the failing states are the 14 pal2bank states, from the first one on, plus the next state, whose only note is the wrong frame before its flip; every later state passes |
| `pftest.py run --spike` | step 1's spike D payload with the global checks | 1,418 frames, 0 wrong pixels, all checks pass |
| `pftest.py game` | the game on the three M1 scenarios. Build: the HAL and boot block of the M1 commit (`git:1916923`) with T0's shim, stub `r_main`, blit and spr, the real `pf.s`, and a synthetic tile decoder (section 6). A frame is checked every 5th vblank body | **lockstep: 83 of 83 MAME dumps equal** (m1_stage1 29, m1_attract 20, m1_demo 34). **2,452 of 2,452 checked frames are pen-exact** against the export: m1_stage1 884 (877 "cur", 7 the pending render, see 7.4); m1_attract 364 (all "cur"); m1_demo 1,204 (1,190 "cur", 14 pending). Before the change: the same totals (m1_demo split 1,191 "cur", 12 pending, 1 "prev") |
| `pftest.py bench` | cell composition, the cell cache, the display header with M3-style palette loads, the shown-bit landing time, and the margin by a copper delay sweep, with the API's bit (COPER), also with RBF and 9 code placements of the test handler | section 5 |

In the game, m1_demo moves FG against BG vertically (FG Y offsets 8, 16, ..., 504, including
offsets of 8 inside a cell), so the two-FG-cell composition of 2.4 ran there too. Per render
(stub scheduler, one render per frame):

| Scenario | Cells into the clean background | Cell-cache misses | Copy words | Full invalidations |
|---|---|---|---|---|
| m1_stage1 | 0.73 | 0.21 | 187 | 2 in 4,122 renders |
| m1_attract | 0.53 | 0.02 | 135 | 2 in 1,814 |
| m1_demo | 11.1 | 2.4 | 1,658 | 107 in 3,602, from FG offset changes |

`PFS_P2B` is 1 in every game run: pal2bank is loaded once, at the first render, and then
stays the identity.

**The integrated build** (T6, m2.md): pf.s ran there with T2's copper chains and T3's sprites.
535 of 535 checked game frames were pen-exact and MAME-exact, and 2,820 of 2,820 frames of the
standalone test. That covers pf's chain mode, which this document's tests (direct mode, stub
blits) do not.

## 2. How it works

### 2.1 Display (section 3.2, step-1 values, `pf_header`)

- BPLCON0 $0211, BPLCON2 0, BPLCON3 $0C20 (BRDRBLNK), BPLCON4 $0011, FMODE 3, DIWSTRT $3481,
  DIWSTOP $24C1, DDFSTRT $18, DDFSTOP $A0, both modulos 336.
- x = `BV_WX - BV_ORGX` (the bitmap x of window pixel 0).
- Plane p pointer = BASE + 8 ((x - 1) asr 6) + 384 Y + 48 p.
- d = (-x) & 63; BPLCON1 = (d & 15) x $11 + ((d >> 4) & 3) x $4400.
- The header is 28 copper moves, 112 bytes.
- **Test builds** (`M2_STRIPE = 1`) leave BPLCON3 out of the early header. They end with WAIT
  line 50, BPLCON3 $0C20 and COLOR00 $00F: 29 moves and a WAIT, 120 bytes. This is the
  frame-number stripe of pftest: the VERTB handler shows the frame count in lines 0-49.
- **The debug palette** ($RGF: colour v = R v >> 4, G v & 15, blue 15) is loaded once by
  `pf_init`, with the CPU (BPLCON3 bank select, LOCT 0). A screenshot decodes to (bank, pen)
  exactly.
- `pf_palhdr` writes M3-style palette loads: 8 bank selects, 256 colour moves and a BPLCON3
  restore (265 moves, 1,060 bytes), for the header measurement of section 5.3. It does not fit
  a 1 KB display list (section 7).

### 2.2 Bitmaps, world X and the rebase

- **Three bitmaps** (`MAP_BMA`, `MAP_BMB`, `MAP_CLEAN`). Each has 256 lines of 384 bytes (8 plane
  rows of 48 bytes), plus 4 KB of slack at each end. The word of bitmap x, line L, plane p is at
  BASE + 384 L + 48 p + 2 (x asr 4), for any x (shear).
- **World X** is the BG scroll x, unwrapped: each render adds the signed step
  ((BGX - previous BGX) mod 512, in -256..255). The first render starts at WX = BGX. The picture
  depends only on WX mod 512, so a misread jump (a step of 256 px or more) is harmless.
- **One origin** ORGX (a multiple of 16) serves all three bitmaps: bitmap x = WX - ORGX. When x
  leaves [-32,767, +32,832], ORGX = WX & -16 and everything is redrawn (the **rebase**).
- **Vertical (C8):**
  - bitmap line 0 shows tilemap line R0 = (8 + BGY) & $1F0;
  - the window starts at bitmap line Y = (8 + BGY) & 15;
  - every column holds all 16 cell rows (256 lines), so any Y from 0 to 15 works without
    redrawing;
  - a change of R0 redraws everything (vertical scrolling is M7's C8V).

### 2.3 Composite cells and the cell cache (section 4.4)

- **One composite cell per BG cell:** the BG tile (opaque), the FG tile on top where its pen is
  not 0, and planes 4-7 = the bank bits. The bank is `pal2bank[layer][palette]` from
  the snapshot's table (`SN_P2B`; 0: `EX_PAL2BANK` of `r_export`; the identity in M2 and on
  M3 S1's chip builds).
  - A cell is 256 bytes; row = 8 x line + plane.
  - One AD blit (`bq_cell`) puts it into the clean background.
- **Composition on the CPU** (`pf_compose`):
  - `gfx_decode` of the BG tile and of the FG tile (tile entries: 4 planes + a mask per line);
  - then `pf_merge`: out = BG xor ((BG xor FG) and mask) for planes 0-3, and the same with
    constant bank words for planes 4-7. That is 16 lines, 9 memory accesses per line.
- **Cache:** 512 entries (`MAP_CCACHE`).
  - Keys: ((attr and $C0) or bank) << 16 or (tile and $3FFF), for BG and for FG, plus a third
    key for an FG Y offset (2.4).
  - Lookup: a hash with 1,024 buckets and chains (`PFDATA`).
  - Allocation: a ring pointer takes the next entry whose last use is by a complete render
    (render serial <= the serial that `pf_commit` released). If none is free, it takes an
    entry not used by the current render (counted in `PFS_PINEVICT`; this never happened). It
    never takes an entry of the current render, so a render never re-composes an entry it reads
    (idempotence, section 5 of the design).
- **What the clean background records** of each cell is the **raw** VRAM longs it was composed
  from (both layers). So the window diff compares raw values. A change of an attr bit the
  renderer ignores re-blits a cell that comes out identical (harmless).
- **pal2bank changes (M3).** A change of pal2bank leaves raw VRAM alone, so the diff cannot see
  it. `pf_prepare` therefore compares the FG and BG entries (32 bytes) with the copy it used for
  the previous render. On a change it takes the new table and redraws everything (a full
  invalidation, counted in `PFS_P2B`; the first render counts too). `pf_snap` sets the scene
  hint `SNF_SCENE` for it.
  - M3 S1: the table is the snapshot's own (`SN_P2B`), written by `r_alloc` before `pf_snap`
    reads it; `pf_snap` flags an FG/BG change (`PFV_INVAL`, `SNF_SCENE`) and `pf_prepare`
    redraws (src/hal/pf.s, `SN_P2B`).
  - Cached cells stay valid, because their keys hold the bank: only cells with new
    (bank, tile) pairs are composed.
  - The cost is about 60 CCK per render in `pf_prepare` and 60 in `pf_snap` (5.1).
  - This implements the design's rule (4.4, "M3 must invalidate the cells that use the
    changed banks") coarsely: the whole playfield is recomposed from the cache, not only the
    cells of the changed banks. Bank changes are rare (scene changes), so a finer rule would
    save little.

### 2.4 FG offsets (section 3.4)

- **X offset by a multiple of 16:** FG tilemap column = (world column + offset/16) & 31. Exact.
- **Y offset by a multiple of 16:** the FG rows are offset by whole cells. Exact.
- **Y offset inside a cell** (`SNF_FGYOFF`, offset o = (FGY - BGY) & 15): each composite cell is
  composed from the BG cell and **two** FG cells: lines o-15 of the upper one and lines 0..o-1
  of the lower one, each with its own bank. Exact. The design suggested an FG overlay per FG cell
  in the clean background; this composes the same picture into the cell instead, with no extra
  blits. The third key carries the second FG cell and o.
- **X offset not a multiple of 16** (`SNF_MODEMISS`): FG is drawn with its X offset rounded down
  to the cell grid, at FG tilemap x = window x + BGX + ((FGX - BGX) & $1F0), until the P mode
  exists (M7). Checkers must model this for mode-miss frames.
- **A change of either offset** recomposes everything. That is rare in gameplay, but the attract
  demo (m1_demo) moves FG vertically against BG: most of its 107 full invalidations in 3,602
  renders.

### 2.5 Column bookkeeping and the window diff (sections 3.2, 6)

- **The clean background** records, per residue class r = (bitmap column) mod 24: the world
  column it holds (or none) and a **version** (new each time it composes a column there); and,
  per cell, the raw VRAM keys it was composed from.
- **Each display buffer** records, per residue: the version it copied and a 16-bit dirty mask
  (the cells the clean background changed since that buffer's render); and its last window
  [PCL, PCR].
- **A render into buffer B**, once pf has worked out WX, x and the window columns cL..cR (20 or
  21):
  1. **Group 1, the clean background:** a window column the clean background does not hold gets
     all 16 cells composed (lookups; misses are composed) and blitted, and a new version. A held
     column's 16 cells are compared with their keys; each changed cell is re-blitted and marked
     dirty in both buffers.
  2. **Group 4, the copies into B** (emitted by `pf_emit`): a window column is copied completely
     (1 word x 256 lines x 8 planes) if B's last window did not contain it, if its version
     differs, or on a full redraw. Otherwise only its dirty cells are copied. Adjacent columns
     with the same row mask become one rectangle; each run of rows is one `bq_copy8`.
- **B is exact only over the word columns of its last window.** A column that enters B's window
  is copied even when B holds its current version, because object pixels of older renders may
  be left there. This keeps T3's "exact over whole word columns" rule simple.
- **The dirty list** (`pf_prepare`'s output, `PD_*`) is exactly the group-4 rectangles, in
  bitmap word columns and lines. It has `PDF_ALL` on a full redraw (rebase, new R0, FG offset,
  pal2bank, first render). B's view then also carries `BVF_REBASED`, which `pf_commit` of B
  clears.
- The mod-24 rule needs no separate invalidation: a residue holds one world column and one
  version, and every column write goes through the version.

### 2.6 Snapshots and VRAM shadows (export)

- `pf_snap` copies both 4 KB VRAM pages into the shadow set `SN_LIST` (`MAP_VSHADOW_0..2`, FG at
  +0, BG at +$1000) and sets `SN_FGVRAM` / `SN_BGVRAM`; the export slots point to them.
- M3 S1: each set also has its own pal2bank (`SN_P2B`, 3 x 48 b, one per set; 0: `EX_PAL2BANK`),
  written by `r_alloc` and unchanged while the set's render is cur or prev (m2api.i, `AR_*`).
- It sets `SNF_MODEMISS`, `SNF_FGYOFF`, and `SNF_SCENE` when a full redraw is due. `pf_prepare`
  adds `SNF_SCENE` (also to the render record) when the render turned out to be one.
- The window diff runs in `pf_prepare` against the shadow, so planning may run after the next
  tick has started.
- `PF_SHADOW = 2` copies only the tilemap rows a render can read (BG 16 rows, FG 18 rows:
  4.25 KB). The other rows of the shadow are then stale: fine for a checker that renders the
  window, wrong for one that compares whole VRAM pages.
- `PF_SHADOW = 0` copies nothing; `pf_prepare` then reads live VRAM, valid only before the next
  tick starts.

### 2.7 Block order and idempotence

`pf_prepare` emits group 1 (cells into the clean background) and `pf_emit` group 4 (copies into
the target). The clean background is written only in group 1, and only from cache entries
composed before the render's blits; no entry is re-composed inside a render. Re-running any
suffix of the render's blocks therefore gives the same picture.

### 2.8 Memory

| Region | Use |
|---|---|
| `MAP_BMA`, `MAP_BMB`, `MAP_CLEAN` (3 x 104 KB, chip) | bitmaps, cleared by `pf_init` |
| `MAP_CCACHE` (128 KB, chip) | 512 composite cells |
| `MAP_PFDATA` (CPU-only) | 18,636 of 20,480 bytes: views, variables, statistics (`PFS_*`), the clean background's columns and keys, the two buffers' state, the hash, the cache index, decode scratch, the dirty list |
| `MAP_VSHADOW` (CPU-only) | VRAM shadows (`pf_snap`) |

- **Code:** about 3.2 KB (3.3 KB with `PF_SHADOW = 2`).
- **Stack:** the deepest chain (diff, cell change, cache miss, compose, decode) uses 254 bytes
  below `pf_prepare`'s caller, its return address and `gfx_decode`'s return address included,
  plus `gfx_decode`'s own frame.

## 3. Calling contract (for T2's r_main)

- **Order per render**, as in m2api.i:
  1. `pf_snap` (with `SN_LIST` and the scroll words filled);
  2. `pf_view(target)`, `bq_begin`, `pf_prepare`, `spr_prepare`, `pf_emit`, `spr_emit`;
  3. the display list with `pf_header`, then `bq_end`;
  4. `pf_commit(view)` when that render is on screen.
- **Release:** `pf_commit` releases the cell-cache entries of the renders up to the committed one.
  Until then they stay pinned.
  - In the sequential baseline, and in T2's overlap mode, every render is committed before the
    next is planned (`r_render` runs only while the renderer is free), so a render always finds
    free entries (a render needs at most 21 x 16 = 336).
  - A scheduler that plans a render before the previous one is committed keeps working, but if
    the cache then runs short pf evicts entries of the uncommitted render (`PFS_PINEVICT`).
    That is unsafe while that render's chain still runs.
  - `pf_commit` also clears the committed view's `BVF_REBASED`. That too assumes the next render
    is planned after the commit.
- **Not re-entrant:** the pf_* calls share one PFDATA; r_main serialises them.
- **pal2bank** is read at `pf_prepare` from the snapshot's table (`SN_P2B`; 0: `r_export`'s, 2.3).
  It must not change between `pf_prepare` and the end of that render's chain (M3 S1: one table
  per snapshot set, 2.6). The export carries one table per slot since version 3 (`EX_PAL2BANK` =
  cur's, `EX_P2BPREV` = prev's; before, a checker of "prev" used the newer table; item 7).
- **Statistics:** pf reads `RT_CURLOG` at `pf_prepare` and adds its fields to that record:
  `RL_CACC`, `RL_CMISS`, `RL_NCLEAN`, `RL_NCOLS`, `RL_NCCOPY`, `RL_CELLCCK` (the CPU time
  composing cells, through `r_now` with the interrupt mask raised to 3), `RL_PFWORDS`; and
  `SNF_SCENE` into `RL_FLAGS`.

## 4. The tests

### 4.1 `pftest.py run`

**The payload** (`pftest.s`, `PFT_PF = 1`) includes the T0 blit stub (direct mode), `pf.s` and
its own `gfx_decode` (a copy with flips, from a pre-decoded tile store). It renders every state
the way r_main would:
1. the state's VRAM into $080000 / $082000, and its pal2bank table into `r_export`;
2. `r_snap`, `pf_snap`, `pf_view`, `bq_begin`, `pf_prepare`, `pf_emit`;
3. the design's display list (MOVE DMACON BLTEN off, MOVE INTREQ shown bit, `pf_header`,
   COPJMP2), then `bq_end`;
4. the step-1 copper flip at the state's beam position, and `pf_commit` once the state is on
   screen.

**The synthetic world** (`syn_world`): 96 random tiles, 16 tile numbers missing from the store,
4,096 raw VRAM values per layer with random flips, palettes and ignored attr and tile bits, and
five pal2bank tables (`P2B`: the identity, a permutation, a merge, BG only, FG only). The VRAM
is procedural: every tilemap column holds the world column nearest the window, as the game
streams its maps, so the picture is aperiodic in world X and every scroll changes VRAM.

**The Python side** builds the same VRAM and renders the expected picture the way MAME composes
it, with the state's pal2bank. It models pf.s independently (`PfModel`: world X, rebase, columns,
versions, dirty masks, copy plan, cache ring and pins, pal2bank) and checks:
- every frame pixel by pixel (the window, the frame-number stripe, the black border);
- per state, the payload's log against the model, and the first frame it is shown against its
  commit;
- **the global checks** (added in step 2 to step 1's exit code): every frame exact, all states
  shown, no state whose expected first frame lies outside the captured frames, the shown bit
  right in every frame, the run complete (phase 3, all states), no shown-bit wait timeout
  outside the probes, pf's counters (`PFS_*`) equal to the model's, no pinned eviction.

**How a frame is matched to a state.** Each frame is compared with the next 6 states. A frame
whose picture equals that of a neighbouring state goes to the state that the commit log puts
on screen (step 1 needed no such rule: its two buffers had different patterns). A frame that
matches none of them is also compared with every later state the payload has already rendered
(up to 64). So after a run of wrong frames the matcher resynchronises, and the states after a
fault are judged again; before, every later state of such a run counted as never shown.

### 4.2 `pftest.py scenes`

The same payload with VRAM images instead of the procedural VRAM: the MAME captures of M1's
bgtest (`build/gfx/capture/`), both layers, and the user's tiles (decoded from the ROMs by
`tools/assets/gfx.py`; all under build/). M1's scroll overrides apply to both layers, keeping
their offset; the sweep becomes 32 states.

### 4.3 `pftest.py selftest`

1. **Expectation faults**, on the run's saved sample frame: each must mismatch.
2. **Three payload builds** with `PFT_PLANT`, each in a subprocess. Each must fail, and fail
   where expected:
   - **plant 1**, plane pointers without the "- 1": in exactly the d = 0 states, judged by the
     commit log;
   - **plant 2**, one stale cell: in exactly the planted state;
   - **plant 3**, pf never sees a pal2bank change (the payload writes each new table into pf's
     copy too): only in the pal2bank states, the first of them included. Every state after the
     FG offset change that follows them passes again; the first one may only note that the frame
     before its flip was wrong.

### 4.4 `pftest.py game`

**The build:** `tools/build/m2.py --debug-halt --irqpts ... --patches
tools/build/m1_patches.tsv`, with:
- the HAL and the boot block of the M1 commit (`--hal git:1916923 --boot git:1916923`) and
  T0's shim;
- the stub r_main, blit and spr, `pf=src/hal/pf.s`;
- `gfx=` a decoder generated into `build/m2/t1/game/gfx_synth.s`. Tile t's pens are a fixed
  pseudo-random function of t: a quarter of the tiles empty and a quarter sparse, so FG
  transparency is exercised. No tile store is needed.

It names this configuration explicitly, so it does not depend on m2.py's defaults or on other
tasks' sources in progress.

**The run** halts at every 5th vblank body and at every MAME reference dump. At each halt it
compares:
- the 2 MB of chip RAM with the MAME dump (`m1_lockstep.compare`): criterion 1;
- the screenshot, pen by pen, with the export slots, rendered with the export's pal2bank (the
  same function renders the slot's VRAM shadows at its scroll): criterion 2 for the playfield.

## 5. Costs (emulated A1200, 68EC020 14 MHz, chip RAM only, 8-plane FMODE 3 display)

### 5.1 Per render (in place, `pftest.py run`; the direct-mode blits are included in the render time)

| Part | CCK |
|---|---|
| `pf_snap` (8 KB VRAM copy, `PF_SHADOW = 1`) | 8,854-11,066, p50 8,893 (before the pal2bank check: 8,831) |
| `pf_snap` with `PF_SHADOW = 2` (window rows only, 4.25 KB) | 5,033-6,353, p50 5,067 |
| render with no change (window diff of 20-21 x 16 cells, plan, header, list) | p50 8,540 (before: 8,486); with `PF_SHADOW = 2` 7,794 |
| render with one new 16-px column (16 cells into the clean background, one column copy; blits included) | p50 25,639 |
| full redraw of the target only (a 21-word x 256-line copy; the clean background already current) | 135,400-145,300 (`run` and `scenes`) |
| full redraw with 320-336 cells into the clean background, warm cache (0 misses), plus the copy; blits included | 336,600-353,200 |
| full redraw, cold cache, real tiles (`scenes`: up to 206 misses with the test decoder) | up to 1,058,400 |
| cell miss in place (compose with two test decodes, cold code; timed with `r_now`) | p50 2,348 (`scenes`) and 2,810 (`run`) |

**The playfield's CPU floor per render** is about 17.4k CCK (8.9k copy + 8.5k no-change render)
with `PF_SHADOW = 1`, and 12.9k (5.1k + 7.8k) with `PF_SHADOW = 2`. That is more than the
design's 1.7k (est.) for the diff alone and the 15k it assumed for the whole front end.
- The pal2bank check (2.3) costs about 60 CCK in `pf_snap` and 55 in `pf_prepare` (the
  differences above).
- Two changes in step 2 took the no-change render from 9,650 to about 8,500 CCK: a fast path in
  the cell diff when no row range wraps at row 31 (always the case in the game, whose Y is
  fixed); and placing the column loop and the row loop next to each other, so that the 68020's
  256-byte direct-mapped instruction cache holds both. A build that only moved the code already
  showed 760 CCK of difference.
- The diff reads 4 chip-RAM longs per cell (both layers' VRAM and keys); the copy reads and
  writes 2,048 longs. Both work on CPU-only data, so a fast-RAM profile removes most of it.
  `PF_SHADOW = 2` halves the copy; `PF_SHADOW = 0` (no export shadows, e.g. a playable build)
  removes it.

### 5.2 Cell composition microbenchmark (`pftest.py bench`, section 10 item 4)

| Measurement | CCK per cell, blitter idle | while an ABCD blit runs |
|---|---|---|
| `pf_merge` alone (the composition proper: overlay + bank planes, 16 lines) | **424** (first run 440) | 1,128 |
| cell-cache hit (`pf_getcell`) | 130 | 286 |
| cell-cache miss with two test decodes | 2,526 | 5,313 |
| the same with an FG Y offset (three decodes) | 3,191 | - |
| test `gfx_decode` (a copy, not T3's ZX0 + c2p), no flip / X and Y flip | 482 / 1,061 | - |

- **A miss without the two decodes** costs about 1,560 CCK: the merge (424), the hash and
  allocation, and fetching about 1 KB of cold code from chip RAM (the 68020's 256-byte
  instruction cache holds none of it between misses).
- **With T3's decoder** at its standalone 2.2k per tile, a miss costs about 6k (est.); the design
  assumed 2k. T6 measured 6.4k per composed cell in the game, with two real decodes (m2.md 4.4;
  8.1k in T6's first fit, which timed it with `r_now` and so counted ticks that ran while a
  planning was suspended; `pf_now` uses the render CPU clock `r_cpu` since T6).
- **While an ABCD blit runs** every figure grows 2.1-2.7x.
- **Code placement:** the merge's 424 against 440 in the first run comes from the code around
  it, which moved; the merge itself is unchanged.

### 5.3 Display header with M3-style palette loads (section 10)

| Display list | Bytes | Copper time to the end of the header |
|---|---|---|
| v0: INTREQ, header (step 1's order) | 124 | 130-134 CCK (0.59 lines) |
| v1: DMACON, INTREQ, header (the design's order) | 128 | 134 CCK (0.59 lines) |
| v2: v1 + `pf_palhdr` (265 moves) between INTREQ and the header | **1,188** | 1,199-1,201 CCK (5.29 lines) |
| v3: v1 with SOFT (INTREQ bit 2) as the shown bit | 128 | 134-136 CCK |

- The bench lists use the header without the stripe (112 bytes) and end with a 4-byte marker
  move (MOVE INTREQ) and COPJMP2.
- **The palette loads take 1,067 CCK = 4.70 lines** of copper time (est. 4.5), measured over
  8 frames each. The first run gave 1,065.
- **The list no longer fits 1 KB** (section 7).

### 5.4 Shown-buffer bit: landing time and margin (section 2.4, risk R9; for T2)

The API's bit is COPER (INTREQ bit 4) since T6. The bench uses it for v0-v2 and for the margin
runs; `--define PFTB_BIT=11` repeats them with RBF.

- **Landing:** the CPU polls INTREQR from line 311 on, one read about every 6 CCK. The first read
  that sees the changed bit comes at line 0, hpos 16-22, in all four lists. So the MOVE INTREQ
  lands within about the first 16-22 CCK of line 0 whether it is the first or the second move,
  and the palette loads behind it change nothing. COPER, SOFT and RBF land at the same time.
- **Margin, measured directly (new).** The delay sweep puts k copper no-op moves (MOVE $1FE, 4
  CCK each) between MOVE DMACON and MOVE INTREQ of list v1, k = 0..15. It runs 16 frames per k
  with the CPU in STOP and 16 with the CPU busy in a chip-RAM loop. The VERTB handler's very
  first instruction reads INTREQR (the worst case). The first k at which that read sees the old
  bit bounds the margin of the unchanged list: margin >= 4 (k - 1) and < 4 k CCK. The boundary
  was sharp in every run: 0 of 16 stale frames at k - 1, 16 of 16 at k.

| Test handler placement | Handler's beam stamp after its first read, hpos (STOP / busy) | First stale k | Margin of list v1 |
|---|---|---|---|
| default build (address $101352) | 40-42 / 42-46 | 6 (STOP and busy) | **20-23 CCK** |
| the same with RBF (`PFTB_BIT=11`) | 40-42 / 42-46 | 6 | 20-23 CCK |
| 8 placements, 16 n + 0, 2, ..., 14 bytes (`PFTB_HPAD`) | medians 30-38 / 34-42 (rising with the offset) | 3 in all 8 | **8-11 CCK** |

- So at the handler's first instruction the margin is at least 8 CCK in all 9 placements
  measured, and it depends on where the handler's code lies (PUAE's 68020 timing of exception
  entry and prefetch; not investigated further).
- T2's 18 / 20 CCK (hal.md 13.4, its own handler) lies inside that range, and this document's
  first bound ("at least 6 CCK", from the landing time and the earliest stamp) agrees with it.
  The design's "3-4 CCK (est.)" is not confirmed.
- **The HAL reads the bit after the game's body** (`r_vertb`), about 2,000 CCK later. The margin
  matters only for code that reads the bit at the start of the VERTB handler, which the design
  forbids (2.4). The palette loads come after MOVE INTREQ and do not reduce it.

## 6. Synthetic tiles of the game test

`gfx_synth.s` (generated by `pftest.py game`): for tile t and line l, plane k = bits 16-31 of
((t << 8) + (l << 3) + k) x $9E3779B1 (low 32 bits).
- t & 3 = 0: empty; t & 3 = 1: sparse (the planes ANDed with h4 AND h5); otherwise dense.
- mask = the OR of the planes; flips are applied afterwards.
- `pftest.synth_pens()` is the same function in numpy.

It replaces T3's decoder for the playfield test only.

## 7. Findings and notes for other tasks

1. **Display lists for M3 (T2, M3):** a header with 256 12-bit colours makes the display list
   1,184 bytes (MOVE DMACON, MOVE INTREQ, 1,060 bytes of loads, the 112-byte header, COPJMP2).
   The bench's list v2 in 5.3 is 1,188 bytes because it adds a 4-byte marker move. 24-bit
   colours (LOCT pairs) would need about 2.3 KB. The copper page's lists are 1 KB each.
2. **Shown-bit margin (T2):** with the design's list order, 8-23 CCK at the VERTB handler's very
   first instruction, depending on code placement (5.4), on the emulated 68020. It is not
   reduced by palette loads, and COPER behaves as RBF. The HAL's read after the body has about
   2,000 CCK.
3. **Front-end budget (T5, T6):** the playfield's CPU per render is about 17.4k CCK (copy +
   diff; 12.9k with `PF_SHADOW = 2`), in chip RAM (5.1).
4. **Debug-halt screenshots (T4):** a halt can capture the frame that already shows the render
   that `r_vertb` commits after the body (the halt comes first). With T0's current stub
   `r_main`, 21 of 2,452 checked frames of the game test showed that pending render, not "cur"
   or "prev" (the number varies with the render timing). A checker should also try the pending
   render (with the stub r_main it is `r_snap`), or count those frames separately. M1 noted the
   same ambiguity (bg-renderer.md section 8). T2's `r_halt` makes the real build consistent (T6:
   0 frames in no slot).
5. **Mode-miss frames (T4):** FG is drawn with its X offset rounded down to 16 (2.4).
6. **Release order (T2):** `pf_commit` releases cache entries (section 3).
7. **pal2bank (M3):** pf now redraws by itself when pal2bank changes (2.3). Two things were left to
   M3; M3 S1 (working tree) does both:
   - change the table only while the renderer is free, i.e. between a commit and the next
     `pf_prepare` (section 3). S1: one table per snapshot set (`SN_P2B`, 2.6);
   - carry the table per slot: export version 3, `EX_PAL2BANK` = cur's, `EX_P2BPREV` = prev's
     (copied by `r_export`); m2check judges each slot with its own (`slot_p2b`). Version 2 added
     `EX_ALLOC`, cur's allocator record (`AR_*`, m2check `read_alloc`).
   - S1 runs `r_alloc` on fast builds only: `M3_ALLOC` = 1 with `FASTPROF`, else 0 (each
     snapshot's table a copy of `RV_P2BG`, HEAD's colours); `m2.py --define M3_ALLOC=0|1` forces
     either, m2test's `m2tcfg.i` sets 1. Under the switch: spr.s's sprite-row check `SV_SP2B`
     (G2: per buffer, redraw on a change) and r_init's clear of `AL_*` (G3). Design:
     [m3-design.md](m3-design.md).
   - M3 S3 (build/perf/i4s3/m3s3i2a_note.md, m3s3i2b_note.md, m3s3i3_note.md): `M3_DEBUGPAL`
     (m2api.i, default 1 = the debug palette; 0 = real colours). `M3_ALLOC`'s default is now 1
     with `FASTPROF`, else 1 when `M3_DEBUGPAL` = 0, else 0: at = 0 the allocator runs on chip too
     (= 0 with `M3_ALLOC` = 0 fails to assemble). At = 0 `r_pal` runs in `r_render` after
     `r_alloc`, at the snapshot (the palette compare and the colour blocks `MAP_COP_PAL_A` / `_B`:
     m3-design.md 5), `pf_setpal` writes black to all 256 registers and `PF_COL0` is gone.

## 8. Open issues

- **Real hardware:** none of this ran on real hardware. The FMODE 3 picture, the shown-bit
  timing and the copper times are PUAE's model of AGA.
- **Chain mode:** this document's tests run pf with the blit stub in direct mode. With T2's chain
  engine pf ran only in T6's integration (m2.md: 535 of 535 game frames pen-exact), not in a
  pf-specific test with chains.
- **Tile decoding:** all runs here used a test decoder (a copy) or the synthetic one; T3's
  `gfx_decode` (ZX0 + c2p) is measured by T3 and in T6's game runs.
- **Costs:** the window diff and the shadow copy dominate the per-render CPU time (5.1). Ideas
  not implemented:
  - keys stored in VRAM order and compared with `cmpm` (about -1.3k est.);
  - dirty-VRAM hooks (M7);
  - fast RAM;
  - `PF_SHADOW = 2` as the default. It is tested here and saves 3.8k per render, but the
    checkers that compare whole VRAM pages would need to know (2.6).
- `SNF_SCENE` is set for full redraws only, not for many changed cells.
- **A change of the FG offset** (2.4) or of pal2bank (2.3) redraws the whole playfield; the
  attract demo changes the FG offset about 100 times in m1_demo. Recomposing only the clean
  background's cells and copying them would cost the same blits; a cheaper path would need FG
  as a separate layer (M7's P mode).

## 9. Re-run

```sh
PY=tools/.venv/bin/python
$PY tools/amiga/pftest.py run                      # measurement 1 with pf.s (about 1 minute)
$PY tools/amiga/pftest.py scenes                   # M1's bgtest snapshots and real-VRAM sweeps
$PY tools/amiga/pftest.py selftest                 # planted faults 1-3 (needs a `run` first)
$PY tools/amiga/pftest.py bench                    # sections 5.2-5.4, with the API's shown bit
$PY tools/amiga/pftest.py bench --define PFTB_BIT=11 --out build/m2/t1/bench_b11     # RBF
for h in 0 2 4 6 8 10 12 14; do                    # the handler placements of 5.4
  $PY tools/amiga/pftest.py bench --define PFTB_HPAD=$h --out build/m2/t1/bench_pad/h$h; done
$PY tools/amiga/pftest.py game --scenario m1_stage1   # also m1_attract, m1_demo
$PY tools/amiga/pftest.py run --spike              # step 1's spike D with the global checks
$PY tools/amiga/pftest.py run --define PF_SHADOW=2 --out build/m2/t1/run_shadow2
$PY tools/amiga/pftest.py scenes --define PF_SHADOW=2 --out build/m2/t1/scenes_shadow2
$PY tools/amiga/pftest.py explore --jobs 4         # step 1's register variants (spike mode)
```

**Outputs** go under `build/m2/t1/` (`run/`, `scenes/`, `bench/`, `selftest/`, `game/`, `spike/`):
- `results.json`;
- `states.json` (per state: inputs, model, log, check);
- `pftest.chip`;
- `fail/`: diff PNGs (screenshot | expected, mismatches in magenta);
- `bench.json`;
- `game_<scenario>.json`.

The resumed run's logs are in `build/m2/t1/logs2/`. The re-run of the unchanged pf.s that came
first is in `build/m2/t1/r2base/`, and the first T1 run's result files in `build/m2/t1/prev/`.

## 10. Changes in the resumed step 2

| File | Change |
|---|---|
| `src/hal/pf.s` | pal2bank change detection: `pf_prepare` compares and redraws, and `pf_snap` sets `SNF_SCENE`; new counter `PFS_P2B` (PFDATA +4 bytes); comments |
| `src/test/pftest.s` | the state's pal2bank table (`PS_P2B`, `PH_P2B`) into `r_export`; plant 3; the bench uses the API's shown bit (`PFTB_BIT`); the delay sweep (`pftb_klist`, runs 16 + 2 k + m); `PFTB_HPAD` for the handler placement |
| `tools/amiga/pftest.py` | `P2B` tables, the expectation and `PfModel` with pal2bank, the pal2bank cases; plant 3 and its criterion; the frame matcher's resync; the bench's bit, sweep and `--define`; the game test renders with the export's pal2bank; usage text |

- **The regression it fixed** (found by reading the code; the old bench was not run again):
  since T6 set `R_SHOWN_BIT = 4`, the bench's display lists cleared COPER while the bench set
  and polled RBF (bit 11), so the bench's polling loop could not end. No other test was
  affected: run, scenes, selftest, spike and game passed unchanged when re-run first.
