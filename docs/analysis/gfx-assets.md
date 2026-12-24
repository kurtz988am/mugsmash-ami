# Graphics assets: decoder validation, static statistics, storage and budgets

Status: complete for Phase 0 (attempt 3, 2026-11-20). **Verification (2026-11-20): confirmed with
corrections.** An independent ROM loader/decoder (identical on all 40,960 tiles), an independent
renderer (246/246 exact, with negative controls) and a fresh MAME capture (3/3 exact) confirm the
reference model; static stats, used sets, zlib/Shrinkler/ZX0 sizes and the cache simulation
reproduce. No decisive number was refuted. Corrections, marked "Verifier": the A1200 margin under
the recommended drawing model is about zero; the A500 reduction factor is 8-18x, not 4-8x; bg
tiles are also drawn X-flipped; refill cost is probably 1.5-2x optimistic; small text errors.
Stages 4+ are not covered by any dataset (section 1).

Legal note: this document holds counts, sizes, tile numbers and formats only. Every
ROM-derived output (decoded tiles, contact sheets, packed blobs, usage lists) lives under
`build/gfx/` and `build/video/` (gitignored) and is regenerated from the user's ROMs.

## 0. Verdict (short)

- **Reference model: done.** `tools/assets/ref_render.py` reproduces MAME's frames pixel-exact
  from VRAM / palette / sprite RAM / scroll dumps: **246 of 246 frames, 0 differing pixels**
  (recording, transitions, attract, 1P/2P bots). It is the acceptance test for the Amiga HAL.
- **ROM content**: 24,576 sprite tiles and 16,384 bg tiles (16x16, 4 bpp). After removing
  blank tiles, erased-EPROM filler (14 % / 28 % of the ROMs) and exact duplicates: **17,940 +
  10,883 unique tiles = 3.5 MB raw** (4.4 MB with masks). Flip-aware merging saves under 1.3 %.
  83 % of sprite tiles and 93 % of bg tiles use 7 or fewer non-zero pens. The only foreign
  content is a never-displayed Spanish distributor credit (10 tiles).
- **Seen in the data** (stages 1-3, attract; union of this agent's and the video agent's runs):
  13,044 unique tiles (1.6 MB raw). Half of the sprite and two thirds of the bg content is
  never seen and presumably belongs to stages 4+, so the disk must carry everything.
- **Packed size of all content: 851 KB (Shrinkler), 1,035 KB (ZX0 in 16 KiB chunks), 1,140-1,383 KB
  as random-access ZX0 blocks** (16 tiles / 1 tile per block). Store chunky: planar layouts are
  26-41 % larger after packing (chunky is about 21-29 % smaller).
- **Disk: fits on 3 DD disks with 0.46-1.2 MB to spare**, after the program image (119 KB
  packed), loader/HAL and the sound estimate of `sound.md`. Two disks are only possible with
  Shrinkler packing and a re-encode at stage load.
- **Memory: no target can hold a stage's tiles in drawable form** (stage 2: 7,629 unique tiles
  = 1.19 MB with masks, 2.1 MB with the pre-mirrored copies the blitter needs). Both targets
  need a **decoded-tile cache** over a per-stage packed store.
  - **A1200: feasible but tight.** Graphics need 664-824 KB (stage 2: 392 KB packed store +
    160-320 KB cache + tables) out of 216-872 KB left after the ROM image, arcade RAM, display
    and sound. It works if display and sound stay near the low end of their ranges (display
    256 KB + sound 300 KB leaves 808 KB: enough with a 1,024-1,536-entry cache). Cache refills
    cost an estimated 2-5 % of the 68EC020 on average (8-22 % in the p99 second) with 2,048
    entries, 3-14 % (10-32 %) with 1,024 entries (refill cost estimate probably 1.5-2x
    optimistic, see 7.3). **Verifier correction:** the recommended HAL drawing model (section 8:
    both tilemap layers as scrolled bitmaps) is exactly the top of the display range (448 KB).
    With it and sound at 300 KB, 616 KB is left: stage 2 then fits only with N = 1,024 and 16-tile
    store blocks (610 KB) or by dropping the 80 KB tilemap-tile cache, i.e. **a margin of
    essentially zero**.
  - **A500 (512K chip + 512K slow): not feasible with the original graphics.** The relocated
    program and work RAM take about half of the 1 MB; 66-156 KB remain for graphics against
    357-552 KB needed. An A500 version needs a much smaller asset set per stage (fully resident
    in 66-156 KB: about 420-1,000 masked tiles against 7,629 for stage 2, i.e. **8-18x fewer**;
    verifier correction of the earlier underived "4-8x"), more RAM than the target, or per-stage
    overlays of the program's ROM data.

## 1. Data, tools and coverage

- ROM regions come from `tools/roms.py load_regions()`: `sprites` (0x300000 bytes = 24,576
  tiles of 16x16 4bpp) and `bgtiles` (0x200000 bytes = 16,384 tiles of 16x16 4bpp).
- Decoders: `tools/assets/gfx.py` (both layouts as in the MAME driver gfx decode; Amiga
  planar/mask/chunky serialisers). Reference renderer: `tools/assets/ref_render.py`.
- Usage capture: `tools/mame/lua/gfx_usage.lua` (headless MAME, every frame, 60-frame
  windows) and `tools/mame/lua/gfx_stagelog.lua` (stage index from work RAM). Datasets:
  - **full1**: the user's recording `rec/inp/full1.inp` (34,157 frames of input covering
    stages 1-3; analysed to frame 34,500, i.e. into the continue countdown). Primary dataset.
  - bots: 1P seeds 1/2/3 and 2P seeds 7/11/23 (18,000 frames each, stage 1), 2P seed 5
    (54,000 frames, reaches stage 2). Worst-case supplement for sprite load.
  - attract: 10,800 frames of attract mode without coins.
  - The video agent's sets (`build/video/used_*.json`, written by
    `tools/analysis/video_report.py` from its own runs: full1, attract, 1P/2P bots) are
    merged in as a union wherever this report says "union".
- **Coverage gap:** stages 4 and later have no data at all (the main-state values $30-$100 in
  `cpu-budget.md` section 1 are never reached). Every "used" number below is therefore a
  lower bound for the whole game, and the disk must carry the full content set.

## 2. Decoder and reference renderer validation (measured)

`ref_render.py` re-implements the driver's screen update: layer 1 ($082000, opaque, colours
0x200+16c), then layer 0 ($080000, pen 0 transparent, 0x100+16c), then all 1024 sprite entries
in RAM order (later entries on top, pen 0 transparent, colours 0x000+16c, X flip only, no
priority bits, clipped to the visible area, no wrap). Tilemaps are 32x32 cells of 16x16 tiles
(512x512 px, row-major, wrap-around); a cell is an attribute word (bit 7 flip Y, bit 6 flip X,
bits 0-3 palette) and a tile word (modulo 16,384). Colours are xRGB555 expanded as
`(v<<3)|(v>>2)`. Screen 320x240 = bitmap lines 8..247.

Scroll quirk reproduced from MAME: the tilemap scroll is latched when a register is written,
with fixed offsets (layer 1 X = reg2+7, Y = reg3+4; layer 0 X = reg0+3, Y = reg1+4), and
layer 1 takes its values at the moment regs 0/1 are written. `gfx_capture.lua` tracks these
writes and stores the effective values next to the dumps. Sprite coordinates are
`x = low byte of word 0 + 256*(word1 bit 5) - 28`, `y = low byte of word 4 + 256*(word1 bit 4) - 16`.

Method: `gfx_capture.lua` dumps both videoram layers, palette RAM, sprite RAM and the
effective scroll values in MAME's `frame_done` callback, together with MAME's own snapshot of
the same frame; `ref_render.py DUMPDIR` renders every dump and compares RGB pixel by pixel.

| capture set | frames | differing pixels |
|---|---:|---:|
| full1, every 250 frames from 250 to 34,500 (stages 1-3, map screens, POWER bonus, continue) | 138 | 0 |
| full1, 15 frames around the three stage changes (14,200-15,200, 27,900-28,100, 30,150-30,400) and the end of the input (34,160-34,480) | 15 | 0 |
| attract mode, every 300 frames to 6,000 | 20 | 0 |
| 1P bot seed 3, every 900 frames to 18,000 (stage 1) | 20 | 0 |
| 2P bots: seed 11 every 1,000 frames; seed 5 incl. its stage 1 -> 2 change (37,500-38,500); seed 7 incl. 4 consecutive frames | 18 + 12 + 8 | 0 |
| **total** | **246** | **0 (246/246 pixel-exact)** |

Re-run on 2026-11-20 (attempt 3): all 246 still exact (`build/gfx/capture/*_validate.txt`).

There are no differences to explain. Caveats:
- The model is MAME's, not the PCB's. The scroll offsets and the "layer 1 latches on reg 0/1
  write" behaviour are MAME's implementation; if real hardware differs, the arcade game
  would look different too. The Amiga HAL should copy MAME, which matches the recordings.
- Sprite Y flip, sprite-vs-tilemap priority and raster effects do not exist in this
  driver, and no frame needed them.
- This renderer is the executable specification the Amiga HAL has to match (same inputs:
  the two 4 KB videoram images, 0x600 bytes of palette RAM, the sprite list, 4 scroll words).

## 3. Static statistics (measured, `tools/analysis/gfx_stats.py`)

### 3.1 Tile counts, blank and filler

| | sprites | bgtiles |
|---|---:|---:|
| tiles in ROM | 24,576 | 16,384 |
| blank (all pen 0) | 31 (30 of them in tiles 0-1023) | 3 |
| filler: all pen 15 = erased EPROM bytes $FF | 3,484, of which 3,462 are the run 21,114-24,575 | 4,660 = the run 11,724-16,383 |
| other single-colour tiles | 79 | 131 |
| **content tiles** (neither blank nor filler) | **21,061** | **11,721** |

The filler runs are 433 KB of the sprite ROMs (14 %) and 583 KB of the tile ROMs (28 %)
(KB = 1,024 bytes throughout).
The 22 scattered all-pen-15 sprite tiles are real solid blocks: they occur in the usage sets.

### 3.2 Duplicates (content tiles)

| | sprites | bgtiles |
|---|---:|---:|
| unique, exact | 17,940 (3,121 duplicates, 14.8 %) | 10,883 (838 duplicates, 7.1 %) |
| unique modulo X flip | 17,815 (-125 more) | 10,803 (-80) |
| unique modulo Y flip | 17,856 | 10,868 |
| unique modulo XY flip | 17,844 | 10,856 |
| unique modulo any flip | 17,714 (-226 vs exact) | 10,775 (-108 vs exact) |

The hardware can flip sprites in X only and tilemap cells in X and Y. Flip-aware merging saves
under 1.3 %; exact merging is the only deduplication worth doing.

### 3.3 Pens per tile

Counted on content tiles; "opaque pens" excludes pen 0 (transparent for sprites and layer 0;
a real colour for layer 1, so for bgtiles the "all pens" row is the relevant one).

| | sprites | bgtiles |
|---|---:|---:|
| mean distinct pens per tile | 5.78 | 4.60 |
| opaque pens <= 3 (2 planes + transparency would do) | 7,047 (33 %) | 4,490 (38 %) |
| opaque pens <= 7 (3 planes + transparency) | 17,573 (83 %) | 10,877 (93 %) |
| opaque pens <= 15 | 21,061 (100 %) | 11,721 (100 %) |
| all pens <= 4 / <= 8 / <= 16 | 7,428 / 17,708 / 21,061 | 6,294 / 11,211 / 11,721 |
| mean transparent (pen 0) pixel fraction | 49.7 % | 11.3 % |

Same numbers for the union of used tiles (10,475 sprite / 3,851 tile numbers): sprites
opaque <= 3: 33 %, <= 7: 81 %, mean 5.94 pens, 51.9 % transparent; bgtiles all pens <= 4: 59 %,
<= 8: 97 %, mean 4.36 pens. (Verifier note: `build/gfx/stats.json` on disk was produced from the
gfx-only used set, 10,050 tiles, mean 5.96; regenerate it with `--used build/gfx/used_gfx_all.json
build/video/used_all.json` so the artefact matches this text.)
Pen counts only say how many colours a tile uses, not which: dropping a bitplane needs a per-tile
pen remap, i.e. a per-tile (or per-object) palette, which Amiga blits do not have. Section 3.4
gives the planes that are really empty.

### 3.4 Bitplane occupancy (pen bit k = plane k)

Unique used tiles (union): sprites 9,357 tiles x 4 planes, of which 4,322 planes (11.5 %) are
all zero (mean 3.54 planes with data); bgtiles 3,687 tiles, 1,072 zero planes (7.3 %, mean 3.71).
Skipping zero planes would save 11 % of raw planar memory and some blit time, at the cost of
per-tile plane masks in the blit routine. Not worth it for memory; the packers already exploit it.

### 3.5 Unused and foreign content

- **Sprite tiles 21,056-21,065** hold a credit for a Spanish distributor, drawn in the same
  style as the developer's logo in tiles 21,050-21,055. The English logo is shown (title screen); the Spanish credit is never
  displayed in any dataset. Tiles 21,066-21,113 (48 tiles of scenery shards after it) are also
  never seen.
- **Tile ROM 2,154-9,170 (7,017 content tiles in one run)** and 10,419-10,796 (378) are never
  drawn in stages 1-3 or attract. The contact sheet shows ordinary scenery (buildings, fences,
  signs, interiors): almost certainly the backgrounds of stages 4 and later, not foreign
  content. In total 7,871 of 11,721 content bgtiles (67 %) are unseen.
- **Sprites: 10,608 of 21,061 content tiles (50 %) are unseen**, in runs of 300-2,200 tiles
  spread over the whole ROM (largest: 5,906-7,583 and 9,653-11,823). These are presumably the
  enemies, bosses and props of stages 4+.
- Nothing else foreign (other titles, test patterns) was found in the contact sheets
  `build/gfx/sheet_*.png`.
- Consequence: no meaningful content can be dropped without data for stages 4+. The only safe
  removals are blank/filler tiles, exact duplicates and the 10 Spanish-credit tiles (1.3 KB).

## 4. Usage per stage (measured)

Method: `gfx_usage.lua` scans sprite RAM and both tilemaps every frame (a sprite counts if its
16x16 box intersects the visible area; a tilemap cell counts if it is inside the scrolled
320x240 window) and writes one record per 60-frame window. `gfx_stagelog.lua` logs the stage
index at $1C0173 and the play flag at $1C0175; `tools/analysis/gfx_stages.py` labels each
window by its middle frame (so a stage includes the wipe into it). Sprite tiles that are fully
transparent are not counted. "Unique" = after merging exact pixel duplicates. "Sliding max" =
most distinct tiles in any 1 / 10 / 30 s span inside the stage.

User recording full1 (1 player):

| stage (frames, s) | sprite tiles (unique) | of which drawn X-flipped | bg tiles layer 0 / layer 1 / total (unique) | palettes used | max visible sprite entries | sliding max sprite tiles 1 / 10 / 30 s | sliding max bg tiles 1 / 10 / 30 s |
|---|---:|---:|---:|---:|---:|---:|---:|
| boot + title (1-720, 12 s) | 187 (159) | 0 | 16 / 291 / 306 (293) | 8 | 260 | 186 / 187 / 187 | 306 / 306 / 306 |
| 1 street, incl. boss, POWER bonus, map (721-15,180, 241 s) | 4,647 (4,174) | 3,475 | 607 / 592 / 1,198 (1,144) | 31 | 509 | 928 / 2,012 / 2,715 | 345 / 393 / 572 |
| 2 factory (15,181-27,900, 212 s) | 5,425 (4,826) | 4,706 | 34 / 503 / 536 (483) | 21 | 472 | 885 / 2,281 / 2,884 | 374 / 380 / 403 |
| 3a ninja room / elevator (27,901-30,240, 39 s) | 1,919 (1,766) | 1,778 | 189 / 401 / 589 (563) | 24 | 514 | 755 / 1,728 / 1,860 | 486 / 502 / 502 |
| 3b hotel (30,241-34,500, 71 s, incl. continue screen after the input ends, so slightly inflated by non-gameplay screens) | 2,402 (2,221) | 2,160 | 122 / 147 / 269 (268) | 18 | 490 | 721 / 1,583 / 2,340 | 209 / 209 / 254 |
| whole recording | 8,108 | - | 885 / 1,180 / 2,064 | 36 | 514 | - | - |

Union with the bots (1P seeds 1-3, 2P seeds 5/7/11/23; stage 2 only reached by 2P seed 5):

| stage | sprite tiles (unique) | X-flipped | bg tiles (unique) | palettes | max visible entries | sliding max sprite tiles 1 / 10 / 30 s |
|---|---:|---:|---:|---:|---:|---:|
| 1 street (2,664 s of play in total) | 6,277 (5,666) | 5,415 | 1,198 (1,144) | 33 | 521 | 1,233 / 2,907 / 3,535 |
| 2 factory (482 s) | 7,248 (6,556) | 6,205 | 540 (487) | 22 | 491 | 974 / 2,716 / 3,653 |

Observations:
- The bot runs (mostly 2P) raise the stage-1 sprite set by 35 % over the recording (second
  character, more enemies on screen at once) and the 1-s working set from 928 to 1,233 tiles.
- Almost every sprite tile is used in both orientations over a stage (75-93 % are drawn
  X-flipped at least once): characters face both ways.
- Sprite-RAM occupancy peaks at 521 of 1,024 entries.
- Stage 1 alone uses nearly as many bg tiles (1,198) as stages 2, 3a and 3b together (1,394); stage 2 has almost no
  foreground layer (34 tiles).
- Every per-stage number above is from few runs per stage; a different route or more enemies
  can add tiles. The video agent's independent per-stage sets (`build/video/used_stage*.json`,
  other bot seeds, including a 2P bot that reached stage 3) are merged into the sizing below:

| final set (union of both agents) | sprite tile numbers (unique) | bg tile numbers (unique) | sprites vs. this agent's union |
|---|---:|---:|---:|
| title + attract demo + high scores | 2,780 (2,605) | 2,622 (2,562) | (attract demo shows stage scenes) |
| stage 1 | 6,441 (5,804) | 1,296 (1,239) | +3 % |
| stage 2 | 7,788 (6,997) | 686 (632) | +7 % |
| stage 3a | 3,473 (3,228) | 589 (563) | +81 % (2P) |
| stage 3b | 4,376 (4,078) | 269 (268) | +82 % (2P) |
| all of the above ("used") | 10,475 (9,357) | 3,851 (3,687) | +4 % |

  Tiles shared by all four game stages: 2,448 sprite tile numbers (player characters, HUD,
  common enemies); 5,755 sprite tiles occur in two or more stages. Bg tiles are almost
  stage-specific (1 tile in all four stages).

## 5. Storage: raw, masked, compressed (measured)

Method (`tools/analysis/gfx_pack.py`, `build/gfx/pack.json`): each set is its unique tiles
(exact duplicates merged, tile-number order), serialised "chunky" (4 bpp, 2 pixels per byte,
128 bytes per tile) and compressed with zlib level 9, **ZX0 v2.2** (`tools/bin/zx0`, optimal
parser) and **Shrinkler -3** (git 17cff110, v4.7 line; `tools/bin/shrinkler -d -3`). ZX0's optimal parser is very slow
on this data (16 KiB: 3.4 s, 32 KiB: 23 s, 64 KiB: minutes), so every set is compressed in
independent 16 KiB chunks; six 64 KiB calibration samples (sprites, bg tiles, program) show a
single stream is 4.2 % smaller (factor 0.958), applied in the "one stream (est.)" column. Raw
4-plane size = tiles x 128; the cookie-cut mask plane (OCS/AGA blitter "BOB" format) adds 32 B
per tile. Masks are derived from the pixel data and never need to be stored on disk. Sizes in
KB (1,024 bytes); percentages of raw.

| set | unique tiles | raw 4 planes | + mask plane | zlib -9 | ZX0, 16 KiB chunks | ZX0 one stream (est.) | Shrinkler -3, 64 KiB chunks | Shrinkler -3, one stream |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| all content, sprites | 17,940 | 2,242 | 2,803 | 682 (30%) | 714 (32%) | 684 | 584 (26%) | - |
| all content, bgtiles | 10,883 | 1,360 | 1,700 | 324 (24%) | 321 (24%) | 307 | 267 (20%) | 279 |
| **all content** | **28,823** | **3,603** | **4,504** | 1,006 (28%) | **1,035 (29%)** | 992 | **851 (24%)** | - |
| used (stages 1-3 + attract), sprites | 9,357 | 1,170 | 1,462 | 365 (31%) | 380 (33%) | 364 | 312 (27%) | 315 |
| used, bgtiles | 3,687 | 461 | 576 | 107 (23%) | 106 (23%) | 101 | 87 (19%) | 88 |
| **used** | **13,044** | **1,630** | **2,038** | 471 (29%) | **486 (30%)** | 466 | **399 (24%)** | 403 |
| never seen (content minus used) | 16,076 | 2,010 | 2,512 | 548 (27%) | 555 (28%) | 532 | 461 (23%) | 464 |
| stage set: title + attract | 5,167 | 646 | 807 | 177 (27%) | 184 (28%) | 176 | 152 (24%) | 148 |
| stage set: stage 1 | 7,043 | 880 | 1,100 | 279 (32%) | 289 (33%) | 277 | 241 (27%) | 235 |
| stage set: stage 2 | 7,629 | 954 | 1,192 | 294 (31%) | 307 (32%) | 294 | 252 (26%) | 246 |
| stage set: stage 3a | 3,791 | 474 | 592 | 155 (33%) | 162 (34%) | 155 | 135 (29%) | 133 |
| stage set: stage 3b | 4,346 | 543 | 679 | 182 (34%) | 193 (36%) | 185 | 160 (29%) | 156 |

(The "never seen" set counts about 295-297 unique tiles (608 tile numbers) that duplicate a
used tile - verifier correction of an earlier "244"; its own duplicates are merged. No size
changes materially.) For comparison, the ROM regions as they are (with filler and duplicates) pack to
752 KB (sprites, zlib) and 440 KB (bg tiles, zlib); lzma -9e reaches 529 KB + 247 KB on the
content sets (`gfx_storage.py`), the practical floor for LZ-type packers.

Code and sound regions, same packers (for the disk budget): program ROM 512 KB -> zlib 161,
ZX0 156 (one stream est. 150), Shrinkler 119; Z80 ROM 64 KB -> 42 / 42 / 20; OKI ADPCM
256 KB -> 219 / 236 / 220 (already compressed; sound.md converts it anyway).

**Layout study** (`gfx_storage.py`, content sets, zlib / lzma): chunky packs best. Planar
layouts are 26-41 % larger after packing: sprites chunky 682 / 529 KB vs interleaved planar
885 / 726, plane-sequential 861 / 732, plane-major 882 / 745; bg tiles chunky 324 / 247 vs
423-433 / 328-345. Shrinkler 64 KiB chunks: sprites chunky 584 vs interleaved 799 KB. So the
disk and RAM stores should be chunky, converted to planar when a tile enters the cache.

**Random access** (`gfx_blocks.py`): the cache must decode single tiles, so the in-RAM store
is cut into independent ZX0 blocks:

| set | 1 tile (128 B) | 4 tiles | 16 tiles (2 KiB) | 128 tiles (16 KiB) |
|---|---:|---:|---:|---:|
| stage 1 sprites (5,804 tiles) | 43.2 % | 39.7 % | 37.8 % (interleaved planar: 47.2 %) | 34.4 % |
| stage 2 sprites / bg (6,997 / 632) | 42.4 % / 27.1 % | - | 36.9 % / 18.6 % | - |
| all content sprites / bg | 40.9 % / 34.2 % | - | 35.2 % / 25.8 % | 31.8 % / 23.6 % |
| all content, total KB | **1,383** | - | **1,140** | 1,035 |

Per-tile random access costs about a third more space than 16 KiB chunks; 16-tile blocks
are a middle ground (decode 2 KiB to get one tile, keep the other 15 if there is room).

Deduplication and pens (section 3) in bytes: exact merging saves 390 KB raw of sprites and
105 KB of bg tiles; flip-aware merging another 28 KB + 14 KB raw (about 12 KB packed, estimate);
skipping all-zero planes 11 % of raw (packers already exploit it).

## 6. Disk budget (3 x 901,120 bytes)

Model (`tools/analysis/gfx_budget.py`): standard 11-sector DD tracks read by a trackloader,
2,640 KB in total. Fixed items: 4 KB per disk for bootblock / file table / sector rounding
(ASSUMED), 40 KB for loader + HAL + depackers (ASSUMED), the 512 KB program ROM image
(measured: 119 KB with Shrinkler, a one-off boot-time unpack), and sound as estimated in
`sound.md` section 8.6 (A1200 400-600 KB, A500 300-400 KB, compressed). That leaves **1,869-2,069
KB for graphics on the A1200 and 2,069-2,169 KB on the A500**.

| graphics on disk (all content, because stages 4+ are unmeasured) | KB | A1200 margin | A500 margin |
|---|---:|---:|---:|
| one global Shrinkler store, each unique tile once (not random access) | 851 | 1,018-1,218 | 1,218-1,318 |
| one global ZX0 store in 16 KiB chunks | 1,035 | 834-1,034 | 1,034-1,134 |
| one global ZX0 store, 16-tile blocks (= RAM store format) | 1,140 | 729-929 | 929-1,029 |
| one global ZX0 store, one block per tile (= RAM store format) | 1,383 | 486-686 | 686-786 |
| per-stage Shrinkler files (title/attract, 1, 2, 3a, 3b) + never-seen content as one file | 1,402 | 467-667 | 667-767 |

All variants fit on three disks. The per-stage-file variant is the risky one: every stage file
repeats the tiles shared by all stages (2,448 sprite tiles, 85-100 KB packed), so 3-5 more
stages would eat 300-500 KB of its margin. Recommended: one global store in first-use order
(title, stage 1, new tiles of stage 2, ...) in the same block format as the RAM store, so a
stage load reads only the blocks it does not already hold and copies them into RAM without
re-encoding: 1,140-1,383 KB, at least 0.47 MB spare on three disks.

Two disks (1,760 KB) would hold the A1200 game only with the Shrinkler variant (free
993-1,193 KB after 4 KB x 2, loader, program and 400-600 KB of sound), which needs an
on-Amiga re-encoder into a random-access format at each stage load. Not recommended.

Loading time (ESTIMATE): a trackloader reads at most 11 x 512 bytes per 200 ms revolution,
about 25 KB/s including steps. A full stage-2 store (392 KB per-tile, 337 KB in 16-tile blocks)
takes 13-16 s from scratch; less when the shared tiles stay resident from the previous stage.


## 7. Memory budget per target

Units: KB = 1,024 bytes. "ASSUMED" items are planning values from other reports or explicit
guesses (constants at the top of `tools/analysis/gfx_budget.py`); everything else is measured
or follows from the arcade memory map.

What a stage needs in drawable form (unique tiles of the final union sets, section 4; a tile is
128 B as 4 planes, 160 B with a cookie-cut mask; the blitter cannot mirror, so a sprite tile
drawn X-flipped needs a second, pre-mirrored copy; "X-flipped share" from section 4):

| stage set | sprite + bg tiles (unique) | 4 planes, no mask | 4 planes + mask | + mirrored copies | packed store, one ZX0 block per tile |
|---|---:|---:|---:|---:|---:|
| title + attract | 2,605 + 2,562 | 646 | 807 | n/a | 249 (est.) |
| stage 1 | 5,804 + 1,239 | 880 | 1,100 | 1,883 (86 % flipped) | 368 (measured) |
| stage 2 | 6,997 + 632 | 954 | 1,192 | 2,128 (86 %) | 392 (measured) |
| stage 3a | 3,228 + 563 | 474 | 592 | 1,060 (93 %) | 197 (est.) |
| stage 3b | 4,078 + 268 | 543 | 679 | 1,252 (90 %) | 229 (est.) |
| tiles shared by all 4 stages | 2,448 sprite numbers | 306 | 383 | - | - |

Per-tile store: measured with `gfx_blocks.py` for stages 1 and 2 (sprites 43.2 / 42.4 % of
raw, bg tiles 35.4 / 27.1 %); the other rows use those ratios (estimate). No target can hold a
stage's set in drawable form, so both need the **tile cache** of section 7.3: a per-stage packed
store of independently decodable tiles plus N decoded entries.

### 7.1 A1200 (2 MB chip, plan A: ROM image at its native address)

| item | KB | basis |
|---|---:|---|
| ROM image $000000-$07FFFF | 512 | fixed (code-map plan A) |
| videoram $080000-$082FFF (incl. 4 KB gap) | 12 | fixed |
| work RAM $1C0000-$1CFFFF | 64 | fixed |
| sprite-list stand-in for $200000 (patched base) | 16 | code-map |
| 4 KB pages at $0C0000 / $100000 / $140000 / $180000 (scroll, palette, latch, inputs) | 16 | fixed |
| **free chip RAM** | **1,428** | in six holes of 192-256 KB between the arcade addresses |
| display: from 2 x 8-plane 352x272 buffers (187) up to that plus two 512x512 4-plane layer caches (+256) | 192-448 | ASSUMED (video design pending) |
| sound in chip RAM | 300-700 | sound.md 8.6 (estimate) |
| HAL code, copper lists, tables, MFM track buffer, stacks | 64 | ASSUMED |
| **left for graphics** | **216 / 544 / 872** | worst / middle / best of the ranges above |

Graphics with the cache scheme, worst stage (stage 2): packed store 392 + sprite cache
(N = 1,024: 160; N = 2,048: 320) + 512-entry tilemap-tile cache 80 + tile-number-to-slot
tables 32 = **664-824 KB** (610-770 KB with 16-tile store blocks). Stage 1 needs 24 KB less.

Verdict A1200: feasible, but only if the display stays near 192-256 KB and sound near
300 KB of chip RAM (the low ends of both ranges); at the middle of the ranges graphics are
about 120-280 KB short.

> **Verifier correction.** Section 8 recommends keeping both tilemap layers as scrolled bitmaps,
> which is the top of the display range (+256 KB of layer caches, 448 KB in total). With that
> model, sound at 300 KB and 64 KB of HAL: 1,428 - 448 - 300 - 64 = **616 KB** left. Stage 2 fits
> only with N = 1,024 and 16-tile store blocks (610 KB) or without the 80 KB tilemap-tile cache.
> "Feasible but tight" therefore means a margin of essentially zero under the recommended model;
> the levers below (or a cheaper tilemap scheme, e.g. one pre-composited playfield as in
> video-profile.md 8.0 item 3) are needed, not optional. Levers, in order of cost: smaller sprite cache (N = 1,024 means about
240 refills/s in 2P, an estimated 7-14 % of the 68EC020 on average and up to about 30 % in the
p99 second, so peaks need prefetching at wave/boss triggers); 16-tile packed blocks
(-12 % store, section 5); sound at the low end of sound.md's plan (per-song instruments);
reclaiming the 68 KB of $FF blocks inside the ROM image if a write/read watch proves them
unused. The six 192-256 KB holes are large enough for every buffer listed.

### 7.2 A500 (512 KB chip + 512 KB slow RAM at $C00000)

| item | KB | basis |
|---|---:|---|
| ROM image, relocated, without the 17 all-$FF 4 KB blocks | 444 (512 if kept whole) | code-map plan B; filler measured |
| work RAM | 64 | fixed |
| videoram, palette and sprite-list shadows | 32 | |
| **left of 1,024 KB** | **484** (416 with the whole image) | the image fills the 512 KB slow RAM; the rest is chip |
| display: 2 x 5-plane 336x256 buffers + restore/layer buffers | 150-190 | ASSUMED |
| sound in chip RAM | 130-180 | sound.md 8.6 |
| HAL, copper lists, tables, track buffer, stacks | 48 | ASSUMED |
| **left for graphics** | **66 / 111 / 156** (0-88 with the whole image) | worst / middle / best |

Graphics need with the cache scheme: packed store 197-392 KB per stage (slow RAM would do,
the CPU decodes it) plus a decoded cache in chip RAM of at least 160 KB (N = 1,024; 512
entries thrash in 115 s of the 575 s recording and in over 90 % of 2P seconds): **at least
357-552 KB, 2.3-8.4 times what is left (3.2-5.0 times at the middle values)**. The refill CPU
cost (section 7.3) comes on top of a CPU budget that `cpu-budget.md` already calls marginal.

Verdict A500: **the original graphics cannot run on a 512K + 512K A500** in any of the forms
measured here. A playable A500 version needs at least one of:
1. a reduced asset set, about 8-18x fewer unique tiles per stage if it must sit fully decoded
   with no cache (66-156 KB holds about 420-1,000 masked tiles, before mirrored copies, against
   7,629 for stage 2; verifier correction of an underived "4-8x") (fewer animation frames,
   fewer enemy variants, 1P only; 3-plane art would save a further 20 % per tile);
2. more memory than the target (e.g. 1.5 MB of $C00000 slow RAM holds the packed store, or
   1 MB chip on ECS); or
3. a much smaller program image: per-stage overlays of the ROM data, which needs a
   per-stage map of the ROM data the game reads (not done yet).

### 7.3 Tile cache: refill rate vs. cache size (estimate from measured usage)

A stage's tile set does not fit in Amiga chip RAM in drawable form (section 7.1/7.2), so the HAL
needs a cache of decoded tiles (4 planes + mask = 160 B each) refilled from a packed store.
`tools/analysis/gfx_cache.py` replays the 1-s usage windows through an LRU cache of N entries.
Because the blitter cannot mirror, a sprite tile drawn in both orientations needs two entries:
the flip-aware runs (`tools/mame/gfx_runs.sh usage_fx`, windows with `sprx`/`sprn`) key the cache by
(tile, orientation). Exact duplicates are merged first. The first window (initial fill) is
excluded. Sprite tiles drawn in one second, measured: max **862** (1P recording), **1,113 /
1,153** (2P bots).

Sprite-tile misses per second (entries keyed by tile + orientation):

| N entries (KB at 160 B) | full1, 1P, 575 s: mean / p99 / max | 2P seed 5, 900 s: mean / p99 / max | 2P seed 23, 300 s: mean / p99 / max |
|---|---:|---:|---:|
| 512 (80 KB) | 157 / 479 / 605, 115 s overfull | 450 / 765 / 871, 820 s overfull | 442 / 785 / 998, 289 s overfull |
| 1,024 (160 KB) | 95 / 353 / 482 | 240 / 529 / 654 (4 s overfull) | 239 / 562 / 739 (4 s overfull) |
| 1,536 (240 KB) | 71 / 310 / 420 | 142 / 425 / 551 | 141 / 414 / 540 |
| 2,048 (320 KB) | 58 / 300 / 404 | 87 / 341 / 523 | 84 / 389 / 472 |
| 3,072 (480 KB) | 41 / 228 / 321 | 42 / 267 / 486 | 45 / 266 / 460 |

("overfull" = seconds whose working set alone exceeds N, i.e. the cache thrashes.) Ignoring
orientation (one entry per tile) lowers the mean miss rate at N = 1,024-3,072 by 37-57 % (1P)
and 22-66 % (2P), which is what mirroring on the fly at blit time would buy.

Tilemap tiles (layer 0 + layer 1, a separate 512-entry cache, only needed when a column/row
scrolls in or a screen is rebuilt): mean 1.5-4 misses/s, p99 33-65, max 79-252 (the maxima are
stage transitions that redraw the whole map; they happen behind a wipe).

The miss maxima are dominated by scene changes (new enemy wave, boss entry, stage clear), the
p99 by fights with several enemy types on screen. Per-miss work is: decode one tile (or the
block containing it) from the packed store, convert chunky to planar, build the mask, mirror
if needed. Measured on stage 1: packing every tile alone costs 43 % of raw with ZX0 (vs 40 % in
blocks of 4 tiles and 38 % in blocks of 16; `gfx_blocks.py`), so per-tile random access is
affordable. CPU cost per miss is an ESTIMATE: 4,000-8,000 68000 cycles (decode 128 bytes at
20-40 cycles/byte, table-driven chunky-to-planar with mirroring folded in, mask by OR of the
planes). That gives, at N = 2,048:

| | 1P mean / p99 / max | 2P mean / p99 / max |
|---|---|---|
| A500, % of 7.09 MHz | 3-7 % / 17-34 % / 23-46 % | 5-10 % / 19-44 % / 27-59 % |
| A1200, % of 14.18 MHz (same cycle count, ESTIMATE) | 2-3 % / 8-17 % / 11-23 % | 2-5 % / 10-22 % / 13-30 % |

With N = 1,024 the mean miss rates are 1.6x (1P) to 2.8x (2P) higher, the p99 rates 1.2-1.6x.

The A1200 numbers are affordable (the logic needs 35-66 % of a 50 Hz frame at worst,
`cpu-budget.md`); refills can be spread over frames with a small prefetch queue. On the A500
they come on top of a CPU budget that is already marginal.

> **Verifier note (unverifiable until the routines exist).** A table-driven 4bpp chunky-to-planar
> of 256 pixels on a 68000 is about 3-7k cycles on its own, and a bit-oriented ZX0 decode of a
> 128-byte block about 3-5k, so 4,000-8,000 cycles per miss is likely optimistic by 1.5-2x (about
> 7-12k). At N = 2,048 the A1200 mean stays affordable (about 4-10 %), but the p99 second could
> reach about 20-40 % of the 68EC020 on top of the logic. Prefetching, and timing in the PUAE
> harness, are needed before this is relied on.

## 8. Implications for the asset pipeline and the HAL

- **Reference model.** `ref_render.py` is the acceptance test for the Amiga renderer: feed it
  the same VRAM / palette / sprite-list / scroll state the HAL sees and compare. Its rules
  (section 2) are the complete list of what the HAL must reproduce: two wrap-around 512x512
  tilemaps with per-cell palette and X/Y flip, 16x16 sprites with X flip only, RAM-order
  priority, no sprite-tilemap priority.
- **Build-time converter** (from the user's ROMs, outputs under `build/`): decode both tile
  regions, drop blank/filler tiles and exact duplicates, order the unique tiles by first use
  (title, stage 1, new tiles of stage 2, ...), and pack them chunky 4 bpp (planar layouts are
  26-41 % larger after packing, section 5) as independent ZX0 blocks of 1-16 tiles. Disk and RAM use the same
  format, so a stage load only copies blocks (section 6); Shrinkler is kept for the program
  image and other one-off boot data. A remap table per stage turns arcade tile numbers into
  store indices.
- **Masks and mirrored copies are never stored on disk**: both are derived when a tile enters
  the cache (mask = OR of the 4 planes; mirror folded into the chunky-to-planar table).
- **HAL drawing model**: blit from a decoded-tile cache keyed by (tile, orientation); keep the
  two tilemap layers as scrolled bitmaps updated column by column, so tilemap tiles are needed
  only when a column scrolls in. (This costs +256 KB of chip RAM on the A1200, which leaves
  essentially no margin; see the Verifier correction in 7.1.)
- **Tilemap tiles are drawn X-flipped too** (verifier addition): in `full1` 168 of 885 layer-0
  and 159 of 1,180 layer-1 tile numbers occur flipped; in the 2P bot seed 5, 76/621 and 113/807.
  Y flip is rare (20 layer-0 tiles in `full1`, none in layer 1). A layer-bitmap HAL that draws
  tilemap tiles with the blitter needs mirrored copies or CPU mirroring for these, so the
  512-entry tilemap-tile cache and the drawable-form table must key bg tiles by orientation too
  (about 15 % more bg entries or refills).
- **Flip-aware deduplication and empty-plane skipping are not worth it** (under 1.3 % and 11 %).
- **A500**: plan a separate, reduced asset set (section 7.2) rather than a straight wrapper of
  the arcade tiles; the per-stage numbers of section 4 are the budget to cut from.

## 9. Risks and open questions

- **Stages 4+ are unmeasured.** Half of the sprite content and two thirds of the tile content
  are never seen in the data. Per-stage sizes for those stages are unknown; the disk budget
  carries all content, the memory budget assumes later stages are no larger than stage 2.
  A recording that reaches the ending would settle it (rerun `gfx_usage.lua`,
  `gfx_stages.py`, `gfx_pack.py`, `gfx_budget.py`).
- **Usage sets are route- and player-count-dependent.** The video agent's runs (other bot
  seeds) add 3-7 % to the sprite sets of stages 1-2 over this agent's union, and nearly double
  stage 3 (2P vs. 1P); more seeds would add more. The tile-cache design tolerates this; a
  "preload exactly the stage set" design would not.
- **1-s granularity of the cache model.** Misses inside one second are not resolved; a
  per-frame trace of (tile, orientation) would tighten the p99/max figures.
- **Per-miss CPU cost** (4,000-8,000 cycles) is an estimate until the decoder and the
  chunky-to-planar routine are written and timed in the emulator harness.
- **ZX0 stream sizes** are measured on 16 KiB chunks; whole-stream sizes are estimated with a
  calibration factor measured on 64 KiB samples (section 5).
- **A1200 memory map holes.** Plan A assumes the game touches only the documented arcade
  addresses (no mirrors), so the gaps between them are free for Amiga buffers. To be confirmed
  with a write-watch over a full recording.
- **ROM data per stage.** On the A500 the 512 KB program image is the largest fixed item; if
  per-stage ROM data (level layouts, animation tables) could be overlaid, chip/slow RAM would
  open up. Needs a data-read coverage map per stage (code-map work).

## 10. Files and how to re-run

Tracked tools (no ROM data inside):

| file | role |
|---|---|
| `tools/assets/gfx.py` | tile decoders, flip/pen helpers, Amiga planar/mask/chunky serialisers, contact sheets |
| `tools/assets/ref_render.py` | reference renderer + comparison with MAME snapshots |
| `tools/mame/lua/gfx_capture.lua` | dumps VRAM/palette/sprite RAM/effective scroll + MAME snapshot |
| `tools/mame/lua/gfx_usage.lua` | per-frame usage scan, 60-frame windows (`spr`, `sprx`, `sprn`, `l0`, `l1`, palettes) |
| `tools/mame/lua/gfx_stagelog.lua` | stage index / play flag log |
| `tools/mame/gfx_runs.sh` | the headless MAME runs (usage, stagelog, usage_fx, capture) |
| `tools/analysis/gfx_common.py` | shared helpers (blank/filler masks, used-set I/O) |
| `tools/analysis/gfx_stats.py` | section 3 statistics, contact sheets, usage maps |
| `tools/analysis/gfx_usage.py` | used-tile sets per run (`build/gfx/used_gfx_*.json`) |
| `tools/analysis/gfx_stages.py` | per-stage working sets (section 4) |
| `tools/analysis/gfx_planes.py` | bitplane occupancy |
| `tools/analysis/gfx_storage.py` | layout study (chunky vs planar), lzma, Shrinkler -1 |
| `tools/analysis/gfx_pack.py` | measured zlib / ZX0 / Shrinkler sizes of the final sets (section 5) |
| `tools/analysis/gfx_blocks.py` | packed size vs. block size (random access) |
| `tools/analysis/gfx_cache.py` | LRU tile-cache simulation (section 7.3) |
| `tools/analysis/gfx_budget.py` | disk and memory budget tables (sections 6-7) |

Commands (all MAME runs headless through `tools/mame/run.py`):

```sh
PY=tools/.venv/bin/python
# validation dumps + comparison (other capture sets: MUG_GFX_FRAMES / MUG_GFX_BOT, see the Lua header)
tools/mame/gfx_runs.sh capture
$PY tools/assets/ref_render.py build/gfx/capture/full1
# usage scans (attract, bots, recording), stage logs, flip-aware scans
tools/mame/gfx_runs.sh usage ; tools/mame/gfx_runs.sh stagelog ; tools/mame/gfx_runs.sh usage_fx
$PY tools/analysis/gfx_stats.py ; $PY tools/analysis/gfx_usage.py ; $PY tools/analysis/gfx_stages.py
$PY tools/analysis/gfx_storage.py --jobs 10        # layout study
$PY tools/analysis/gfx_pack.py --jobs 15           # 40 min on a busy 16-core host (ZX0 is slow)
$PY tools/analysis/gfx_blocks.py --set stage1
$PY tools/analysis/gfx_blocks.py --set content --kinds sprites bgtiles --tiles-per-block 1 16
$PY tools/analysis/gfx_blocks.py --set stage2 --kinds sprites bgtiles --tiles-per-block 1 16
$PY tools/analysis/gfx_cache.py                    # tile-number keyed, all runs
$PY tools/analysis/gfx_cache.py --base usage_fx --runs full1 bot2_s5_long bot2_s23
$PY tools/analysis/gfx_budget.py
```

## Addendum: stages 4 and later (full2 recording)

Added 2026-11-20. Details in [full2-coverage.md](full2-coverage.md) section 5; the text above is
unchanged. The game numbers its stages by the high nibble of D6, so Phase 0's "stage 3" ($21 elevator,
$22 hotel) is the end of stage 2; the new data is stages 3-7 ($30-$70) and the ending ($100).
Tile sets are measured with `gfx_usage.lua` on `rec/inp/full2.inp` (1P);
store sizes are measured ZX0 per-tile blocks; chip-RAM figures are estimates with the 7.1 model.

- **Bigger sets than Phase 0 sized:** unique sprite tiles per area up to 6,969 ($31), per stage up
  to 8,248 (stage 5; BG 1,799); the 1-s working set peaks at 1,012 sprite tiles ($52). Per-stage
  stores 404-496 KB (stage 2-6), per-area up to 403 KB.
- **ROM coverage:** with Phase 0, 18,195 of 21,061 non-blank sprite tiles and 10,671 of 11,721 BG
  tiles have been displayed; the disk must carry everything, as planned.
- **A1200 chip RAM:** with both layers as bitmaps (616 KB left) every stage 2-6 is 60-152 KB
  short per stage and up to 59 KB short per area at N = 1,024. With one pre-composited
  playfield (808 KB left) every stage fits at N = 1,024 with 40-132 KB to spare. Stage 4 needs
  two layers (parallax): per-area store, $40 at about zero margin (-7 to +4 KB, depending on
  which 60-frame window at the area change is counted), +35 KB with 16-tile blocks. N = 2,048
  is out of reach in the busy stages. A 2P game in stage 5 would add about 150 KB (est.).
- **A500:** stage 5 has 10,047 unique tiles, so a resident set needs **10-24x** fewer tiles (was
  8-18x).
- **Palettes per stage** (sprite / FG / BG): up to 15 / 15 / 14 (stage 5).
