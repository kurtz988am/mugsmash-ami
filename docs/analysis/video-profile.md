# Video usage profile (Phase 0 / feasibility)

Status: complete for stages 1-3 (attempt 3, 2026-11-20). **Verification (2026-11-20): confirmed
with corrections.** An independent gfx decoder, capture parser and renderer matched MAME on 185/185
snapshots with 0 mismatching pixels, and every per-frame metric re-derived on every 10th frame
reproduced. Corrections, marked "Verifier": sprite-RAM entries 0-7 are used in the 1P bonus scene
(the HAL hook must cover them); the pooled headline statistics are dominated by bot runs (about
89 % of action frames, half 2-player), so the user's recording is now quoted next to them (25 %
of pieces flipped, not 8 %; 64 colours fit 25 % of its frames); the vblank handler's scroll and
palette writes spill into visible lines 8-25 in some frames.

This report measures, frame by frame in MAME, how Mug Smashers drives its video hardware. The
numbers size the Amiga renderer: A1200/AGA first, A500/OCS later. Every figure states how it
was obtained. **Measured** means counted on captured emulator frames. **Estimated** means
derived from measurements with a stated model. All ROM- or RAM-derived outputs live under
`build/video/` (gitignored). This document contains only counts, sizes, indices and prose.

## 0. Key findings

- **Sprite load is the bottleneck, not tilemaps or palette.**
  - In gameplay the game draws a median of 154 visible, non-blank 16×16 sprite pieces per
    frame (p99 229), pooled over all runs. The pool is about 89 % bot frames, half of them
    2-player worst case. **Per run (verifier): the user's 1P recording p50 123, 1P bots 133-136,
    2P bots 174-177.** Of those, 44-63 form the HUD and the rest are world objects (p50 76-111,
    p99 147-170; `full1` world 76/147, HUD 48).
  - Sprites peak at 52 pieces on one scanline in play (48 below the HUD band). The opaque
    sprite area is a median of 16.5k pixels per frame (21% of the screen).
- **The HUD is made only of sprites.** It sits at fixed sprite-RAM indices 550-867 and is
  almost entirely palette 0. The FG tilemap holds scenery only: doors, bins, lamp posts and
  the elevator cabin.
- **One scroll for both layers.**
  - The game writes the same X to both layers. Raw registers differ by a constant 4 in every
    gameplay frame except 2 per run, at scene init.
  - It scrolls only to the right, in 2.5-6.6% of frames per run (up to 9.5% in the street
    scene), at 2-4 px/frame (rare 16-23 px catch-up jumps). The only leftward steps are the
    stage-start resets.
  - Vertical scroll exists only in the stage-3 glass-elevator scene (BG only) and as a "hide
    FG" trick in the 2-player bonus scene.
  - MAME shows FG lagging BG by one frame while scrolling. This is an artefact of the driver's
    cross-wired register handler (section 4.1).
- **Tilemaps are almost static.**
  - Changes arrive as one 15-tile column per layer (30 word writes) when the scroll crosses a
    16-px boundary.
  - Other small rewrites cover 4-20 tiles. Full rewrites happen only at scene setup.
  - Writes happen during the visible frame, from the game loop, not in vblank.
- **Palette is quiet.**
  - Palette RAM is written by the vblank handler, as whole 256-word banks from the RAM shadow,
    in 0.3-0.5% of stage frames. Large reloads (above about 460 words, e.g. a full 768-word
    reload) run into visible lines 8-23 in 16-37 frames per run (verifier).
  - There are a few colour-cycling animations and 2-17-frame fades at transitions.
  - Gameplay frames use 126 colour-RAM entries (p50, max 204), from 12 arcade palettes (p50,
    max 19).
- **Colours on screen:**
  - **24-bit:** 91 distinct colours per frame (p50), p99 117, max 127.
  - **12-bit (OCS DAC):** 80 colours (p50), p99 101, max 114.
  - **OCS:** only 0.6% of gameplay frames fit 32 colours and 8.4% fit 64 (pooled sample with
    `full1` at step 2 and the bots at step 4; a uniform sample gives 0.5% / 6.6%). **Per run
    (verifier): the user's 1P recording fits 32 colours in 1.8% and 64 in 24.9% of frames; the
    bots fit 64 in 1.2-6.7%.** Even the BG layer alone fits 16 colours in only 14% of frames.
  - **AGA:** 100% of frames fit 128 colours and every frame's colour-RAM entries fit 256.
    OCS needs colour reduction on almost every frame; AGA can be exact.
- **Per stage (union over all runs):**

  | Stage | Sprite tiles | BG+FG tiles | Arcade palettes |
  |---|---|---|---|
  | 1 | 6,441 | 1,296 | 32 |
  | 2 | 7,768 | 682 | 22 |
  | 3 (partial) | 4,993 | 661 | 25 |
  | All | 10,475 of 24,576 | 3,851 of 16,384 | 36 of 48 |
- **Renderer budget (estimate from the measured emulator BOB benchmark).**
  - Redrawing every world piece as a 16×16 BOB at 50 Hz is about 2.4-7.9× over budget on both
    machines (grouped metasprite blits: 2.0-6.5×; verifier correction, the earlier "2-6×" quoted
    the grouped figure). The A1200 at 8 planes with 2 players at p99 is the 7.9× corner.
  - It is worst on the A1200 at 8 bitplanes, which draws fewer BOBs per frame than an A500 at
    4 planes.
  - Levers: keep the HUD static (35-40% of pieces); redraw only changed pieces (only 39-44% of
    world pieces change between still frames); merge pieces into metasprite blits (-18%
    words); use a 25 Hz display; use fewer planes; and on AGA, wide hardware sprites. See
    section 8.

## 1. Method

- **Capture.** `tools/mame/lua/video_capture.lua` runs inside headless MAME 0.289 through
  `tools/mame/run.py` (`-video none`, SDL dummy drivers, no window). At every `frame_done` it
  appends one record to `build/video/runs/<run>/capture.vfr.gz`. Each record holds:
  - both videoram layers (`$080000`, `$082000`, 4 KB each);
  - palette RAM (`$100000`, 0x600 bytes) and sprite RAM (`$200000`, 16 KB);
  - raw scroll registers and the scroll MAME actually applied;
  - per-region write counts from write taps, with the beam line of the first and last write;
  - every 60 frames, work RAM `$1C0000-$1CFFFF`.

  Every scroll-register write is also logged (`scroll_writes.txt`), and a MAME snapshot is
  saved every 1,800 frames.
- **Reference renderer.** `tools/analysis/video_gfx.py` decodes the sprite and tile regions
  with the driver's gfx layouts. It composes the frame exactly like `screen_update`: layer 1
  (BG, opaque), then layer 0 (FG, pen 0 transparent), then sprites in RAM order (later entries
  on top, pen 0 transparent). The result is a colour-RAM index image of the visible 320×240
  (screen lines 8-247), so per-layer statistics fall out directly.
- **Validation (measured).** The renderer was compared pixel-exact with MAME on 185 snapshots
  across all 7 runs: 0 mismatching pixels.
- **Passes** (all under `tools/analysis/`):

  | Script | What it does |
  |---|---|
  | `video_analyze.py` | Per-frame metrics: `frames.npz`, 60-frame block bitsets in `blocks.npz`, sprites-per-line histogram, metasprite grouping on every 10th frame, validation |
  | `video_extra.py` | Sprite-RAM bit usage, tilemap attribute bits, 12-bit colour counts per layer and screen band (every 2nd-4th frame), "referenced" tile sets |
  | `video_report.py` | Aggregation per scene label: `summary.json`, `tables.md`, `used_*.json`, `referenced_*.json`, worst-case PNGs |
  | `video_blitcost.py` | Blitter words per bitplane under three blit strategies |
  | `video_sprconv.py` | Sprite-RAM layout and unused-entry convention, flip usage, frame-to-frame piece persistence (this attempt) |
  | `video_details.py` | Scroll, write-timing and colour-fit aggregates (this attempt) |
- **Scene labels.** Labels come from work RAM sampled every 60 frames (rules in the
  `video_report.py` header):
  - `$1C01A9` is the bitmask of players in the game (0 means attract).
  - `$1C0171` is the scene index of the current game:

    | Index | Scene | Label |
    |---|---|---|
    | 0 | Stage 1 street | `stage1_street` |
    | 1 | Bonus scene, 1 player | `stage1_bonus` |
    | 2 | Bonus scene, 2 players | `stage1_bonus` |
    | 3 | Stage 2 factory | `stage2_factory` |
    | 4 | Stage 3 glass elevator | `stage3_ninja` |
    | 5 | Stage 3 hotel | `stage3_hotel` |

  Labels were cross-checked against rendered contact sheets. "Stage N" merges the labels with
  that prefix.
- **Frame classes:**
  - **game:** players ≠ 0.
  - **action:** game frames minus bonus scenes, minus frames where sprites cover at least half
    the screen (title pictures, wipes), minus frames with at least 32 visible palette-15
    pieces. Those are the diamond-wipe transitions, which use palette 15.
- **Statistics.** Percentiles are over frames: p50 / p95 / p99 / max.

## 2. Datasets and coverage

| Run | Input | Frames | Scenes (frames) | Snapshots (mismatching) |
|---|---|---|---|---|
| `full1` | User recording `rec/inp/full1.inp`, 1 player (**primary**) | 34,157 | attract 720, bonus 900, street 13,560, factory 12,780, hotel 3,917, elevator 2,280 | 19 (0) |
| `attract` | No input | 18,001 | attract | 11 (0) |
| `bot1p_s1`, `bot1p_s2` | Deterministic bot, 1 player, seeds 1-2 | 54,001 each | street, bonus, factory (part) | 31 (0) each |
| `bot2p_s1`, `bot2p_s3` | Bot, 2 players (worst case), seeds 1 and 3 | 54,001 each | street, bonus, factory | 31 (0) each |
| `bot2p_s2` | Bot, 2 players, seed 2 | 54,001 | street, bonus, factory, hotel 5,161, elevator 3,240 | 31 (0) |

Totals: 322,163 frames, of which 303,142 are gameplay and 293,503 are action frames.

- **Stage 1** (street and bonus) and **stage 2** (factory) are covered by all six gameplay
  runs.
- **Stage 3** is covered only by `full1` and `bot2p_s2` (14,598 frames), and probably not
  to its end.
- **Stages 4 and later: no data.** Their numbers can be higher, especially sprite-tile and
  palette unions and possibly boss sprite loads.

The 2-player bot is a deliberate worst case: twice the players and busier fights. The
recording is the realistic 1-player profile.

## 3. Sprites

### 3.1 Entry format as the game uses it (measured)

Each sprite is 16 bytes in the hardware; MAME reads 5 words, using the low byte of each:

| Word | Content |
|---|---|
| 0 | X low byte |
| 1 | Attributes `f?XY cccc` |
| 2 | Tile number high byte |
| 3 | Tile number low byte |
| 4 | Y low byte |

- Screen position is `x = X + 256·Xmsb − 28` and `y = Y + 256·Ymsb − 16`.
- Words 5-7 are never written. They are 0 in all 322k frames.
- **Attribute bit 6** ("unknown, probably y-flip" in MAME) is never set: the OR over all
  entries of all frames lacks bit 6 (`spr_bit6` = 0 everywhere). No y-flip is needed.
- **Bit 7 (x-flip)** is used; see 3.6.
- **Tile numbers** stay below 0x8000. None reaches 24,576, the number of tiles in the sprite
  ROM, so MAME's wrap never triggers (`spr_num_hi` = 0).
- **High bytes.** In 60-75% of drawn entries the high byte of words 0-4 is non-zero. Bits 8-9
  appear in words 0, 1, 2 and 4, and up to 0x5F appears in word 3. MAME masks these to 8 bits
  and its output matches the game; they are probably residue of the vblank copy loop. **The
  Amiga layer must mask every field to 8 bits.**

### 3.2 Layout and the unused-entry convention (verified)

Measured with `video_sprconv.py` on every 4th frame of the 6 gameplay runs (about 76k frames).
Each entry is classified as:

- **Z:** all zero.
- **A:** drawn (on screen, tile has opaque pixels).
- **B:** on screen, but the tile is fully transparent (a spacer).
- **O:** non-zero but entirely off screen.

| Index range | Gameplay use | Classes (`full1`, share of frames) |
|---|---|---|
| 0-49 | Zero in every bot-run gameplay frame **except the 1P bonus scene**, where entries 0-7 hold 8 drawn pieces (a 2×4 block in palette 4: the punch pad on the POWER machine) in almost every frame (90/90 sampled `full1` frames, 98/102 in the 1P bots; verifier correction, the 2% layout threshold hid it). In attract, 0-259 carry the full-screen title and portrait pictures | Z ≈100% outside the bonus scene |
| 50 to about 199-260 | **Dynamic object list.** The vblank copy (`$004602`, code map) writes one entry per 5-byte RAM record, starting at 50 | A 39-96%, B up to 42%, O 2-52% |
| End of list to 349 | Cleared. All zero after the first zero entry in 91% (`full1`) to 98% (bots) of frames | Z |
| 350-533 | Block of transition (wipe) pieces, parked off screen when idle (Y MSB set, y ≥ 248) | O ≈70%, Z ≈30% |
| 534-549 | Unused | Z 100% |
| 550-867 | **HUD and overlay pieces at fixed indices** (scores, life bars, portraits, TIME, CREDIT(S), CONTINUE). Not part of the list | A where shown, else Z |
| 868-1023 | Unused | Z 100% |

The list is **not compact**:

- In gameplay, 397 entries are non-zero (p50), but only 150 are drawn.
- 205 non-zero entries are off screen (p50, max 414). They are mostly the parked block and
  objects below or beside the view.
- 31 entries are blank spacers inside metasprite grids (p50, p99 118).
- The first non-zero dynamic entry is index 50 in 98% of sampled `full1` frames. The list
  length (first zero at or after 50, minus 50) is 150-177 at p50 and 150-300 at p99. In `full1`
  and `bot2p_s2`, the p99 frame has no zero entry in 50-349 at all.

**Convention for the HAL:** an entry is drawn iff it is non-zero, its position intersects the
screen and its tile is not blank. Retired entries are zeroed by the vblank copy (high-water
clearing). Parked entries are moved to y ≥ 248 with the Y MSB set.

The cheapest interface is the game's own 5-byte record list (`A5+$C7A`, end pointer
`A5+$168`) plus the fixed HUD block 550-867 **plus entries 0-49 (or the fixed-entry routines that
write them)**, because the 1P bonus scene's punch pad lives at 0-7. This avoids scanning 1,024
entries.

The code map's remark that entries 0-49 are written by fixed-sprite routines is partly right: in
gameplay they are used only by the bonus scene's punch pad; otherwise they carry the attract
pictures, and the fixed HUD lives at 550-867 (see section 9).

### 3.3 Counts and area per frame (measured, p50 / p99 / max)

| Metric | Attract | Bonus | Street | Factory | Hotel | Elevator | **Action (all)** |
|---|---|---|---|---|---|---|---|
| Drawn pieces (A) | 53/292/408 | 70/141/361 | 150/227/506 | 167/234/514 | 156/192/473 | 123/356/519 | **154/229/263** |
| Blank spacers on screen (B) | 5/47/64 | 10/27/28 | 32/104/144 | 28/116/171 | 97/144/177 | 78/140/141 | 31/118/177 |
| Opaque sprite pixels | 5.7k/62k/87k | 7.6k/13k/81k | 15.9k/25.0k/96.6k | 18.2k/28.6k/98.9k | 16.2k/20.1k/92.5k | 11.9k/61k/98k | **16.5k/27.6k/31.5k** |
| Final pixels showing a sprite | 5.6k/61k/77k | 6.9k/11k/77k | 14.4k/22k/77k | 15.8k/24k/77k | 14.5k/18k/77k | 10.8k/55k/77k | 14.8k/22.9k/29.3k |
| Distinct tiles drawn | 41/152/158 | 57/86/86 | 123/185/213 | 126/200/229 | 121/150/166 | 90/170/187 | 124/194/229 |
| Entries changed vs previous frame | 0/224/508 | 1/52/384 | 56/143/475 | 56/166/384 | 60/126/288 | 35/160/288 | 56/151/475 |

- Maxima of 500 or more and 77k pixels (full screen) occur only in the diamond wipes and
  full-screen pictures, which are excluded from action frames. On the Amiga those should be
  done another way, for example a blitter fill or a copper effect, not as 350 BOBs.
- The opaque area counts overlapped pixels several times. The final-pixel row counts what is
  visible.

HUD versus world split (`video_blitcost.py`, every 4th action frame, HUD = indices 550-749).
**Verifier note:** the report elsewhere uses HUD = 550-867. Indices 750-867 carry up to 20 drawn HUD
pieces (CONTINUE text etc.) in 16% of action frames (mean 2.3), which this table counts as world
pieces (code fix for the main session: use 550-867 in video_blitcost.py):

| Run | HUD pieces p50/p99/max | World pieces p50/p99/max | World metasprites p50/p99/max |
|---|---|---|---|
| `full1` | 48/52/56 | 77/149/212 | 9/18/26 |
| `bot1p_s1` | 44/48/56 | 91/133/167 | 10/18/25 |
| `bot2p_s2` | 63/67/75 | 110/170/193 | 12/22/31 |

### 3.4 Blit volume (measured counts, cost estimated in section 8)

16-bit words per bitplane per action frame for the world pieces, from `video_blitcost.py`:

- **piece:** each 16×16 piece as its own shifted blit, 2 words × 16 rows.
- **trimmed:** only the rows that have opaque pixels.
- **group:** one blit per metasprite bounding box, (⌈w/16⌉+1) words × h rows.

| Run | Piece p50/p99/max | Trimmed p50/p99/max | Group p50/p99/max | HUD (piece) p50/p99 |
|---|---|---|---|---|
| `full1` | 2,464/4,768/6,784 | 1,934/3,854/5,568 | 2,032/3,856/4,736 | 1,536/1,664 |
| `bot1p_s1` | 2,912/4,256/5,344 | 2,272/3,476/4,368 | 2,352/3,424/4,240 | 1,408/1,536 |
| `bot2p_s2` | 3,520/5,440/6,176 | 2,746/4,366/4,918 | 2,880/4,448/5,088 | 2,016/2,144 |

**Frame-to-frame persistence** (`video_sprconv.py`, every gameplay frame). A world piece counts
as changed if no piece with the same x, y, tile and attributes existed in the previous frame.

| Run | Still frames: drawn p50 | Changed p50/p99/max | Changed share | Scroll frames: changed share |
|---|---|---|---|---|
| `full1` | 77 | 28/97/176 | 39% | 62% |
| `bot1p_s1` | 88 | 37/88/176 | 44% | 84% |
| `bot2p_s2` | 110 | 45/109/176 | 43% | 66% |

### 3.5 Sprites per scanline (measured)

Counts are 16×16 boxes of drawn pieces crossing each line; blank spacers are excluded.

| Screen lines | Gameplay p50 | Action p99 | Action max | Gameplay max (with wipes) |
|---|---|---|---|---|
| 8-47 (HUD band) | 40 | 44 | 52 | 66 |
| 48-87 | 5 | 17 | 30 | 39 |
| 88-127 | 13 | 26 | 35 | 39 |
| 128-167 | 17 | 31 | 48 | 48 |
| 168-207 | 15 | 30 | 48 | 48 |
| 208-247 | 13 | 33 | 48 | 48 |

- The HUD band carries a constant 40-44 pieces on its densest line: the score and life-bar
  rows, plus the CREDIT(S) row at the bottom. That median comes from the 2-player runs; the
  user's 1P recording has a HUD-band p50 of 21 and max 36 (verifier).
- Below the HUD the play area peaks at 48 pieces on a line (p99 33).
- Counting only piece rows that contain opaque pixels, the densest line anywhere on screen has
  p50 22, p99 29, max 44 pieces.
- Hardware sprites cannot carry this load on either Amiga chipset: there are 8 sprite channels
  per line.

### 3.6 Palettes, flip and metasprites (measured)

- **Distinct sprite palettes among drawn pieces:** action frames p50 7, p99 10, max 12. By
  scene, p99 is 5 in the bonus scene and 10 in the street and factory.
- **HUD pieces** (indices ≥ 534) are 95% palette 0. The rest are player portraits in the
  character palettes.
- **X-flip:**
  - Drawn x-flipped pieces per action frame: p50 0, p99 70, max 123. That is 8% of drawn
    pieces on average, **pooled**. Per run (verifier): the user's recording 24.6% (p50 26, p99
    97 per frame); the bots 4.8-7.9%, because they rarely turn round.
  - Per run, 3,771-6,273 distinct tiles are drawn flipped at least once.
  - 3,165-5,675 tiles are drawn both ways, and only 598-1,079 are drawn flipped only.
  - A full pre-flipped copy would therefore nearly double sprite storage. A runtime flip (CPU
    table) or a per-character flipped cache are the alternatives.
- **Pieces per character.** Grouping consecutive entries with the same attribute word and
  touching boxes, on every 10th frame:
  - **Count:** 84-85% of pieces belong to groups of 6 or more.
  - **Size:** the piece-weighted median of those groups is 13-14 pieces; the largest is 83.
  - **Per frame:** there are 8.4 such characters per frame on average (`full1`), and 9-12
    world metasprites at p50 (p99 18-22).
  - **Bounding boxes:** typical character boxes are 3×7, 4×7, 3×6 and 2×7 pieces (about
    48-64 × 96-112 px).
  - **HUD shapes:** HUD groups are 1×1 and 4×1, 5×1 or 8×1 strips (digits, life bars).

## 4. Tilemaps and scrolling

### 4.1 Scroll behaviour (measured, `video_details.py` and `video_report.py`)

**The scroll registers** are written by the vblank handler, 4 writes per frame in the order r2,
r3, r0, r1, in 34,148 of 34,156 frames. 16.6% of the scroll writes in `full1` (22,634 of 136,652)
fall at estimated lines 8-25, inside the visible frame, because the handler runs into the top of
the frame (verifier; harmless for the port). The vblank routine `$004BDE` computes them from RAM globals with
fixed offsets.

- **X: one value drives both layers.** Raw r0 − r2 = 4 in every gameplay frame except 2 per
  run (scene init).
- **Y:** r1 = r3 except in the scenes listed below.

**MAME artefact.** MAME's `reg_w` cross-wires the registers. A write to offset 2 sets layer-0
X from the *stored* r0, and a write to offset 0 sets layer-1 X from r2. Combined with the
game's write order, layer 0 (FG) applies the previous frame's X. The FG/BG difference
histogram matches the BG per-frame step histogram exactly: 0 px in 93% of `full1` gameplay
frames, otherwise −2, −3 or −4 px (rarely more).

- On real hardware the two layers almost certainly scroll together.
- The port should use one X for both layers. It will differ from MAME by 2-4 px on FG for one
  frame while scrolling, which is invisible.
- Because of this lag, the BG+FG "same scroll" test used for composite cells (4.4) holds in
  only 87-94% of frames.

**Horizontal motion:**

- Right only: 0 px of leftward motion in any run. The game is a classic push-right
  beat-'em-up.
- The scroll moves in only 6.6% of `full1` gameplay frames and 2.5-3.6% of bot frames.
- Steps are 2 px (most common), 3 or 4 px per frame. Rare catch-up steps of 5-23 px (mostly
  16 or 18 px) occur in 9-35 frames per run.
- Stage starts reset X by about −176 to −179 (mod 512).
- Total scroll per scene is identical across runs:
  - street: 2,736-2,738 px, about 191 columns including the screen;
  - factory: 1,712-1,715 px in complete runs;
  - hotel: 336-374 px (partial);
  - bonus and elevator: none.

**Vertical motion:**

- Applied Y is fixed at 504, so the screen shows map rows from the top, except in two places.
- **Elevator (scene 4):** the BG scrolls vertically, mostly at −4 px/frame, otherwise −1 to −3.
  Over 2,037 frames (`full1`) and 3,017 frames (`bot2p_s2`) it wraps the 512-px map repeatedly.
  The FG stays fixed: it is the elevator cabin covering 75% of the screen (FG opaque pixels
  p50 57.9k).
- **2-player bonus scene:** the FG Y is set to 247, apparently to hide the FG layer. 1,835-1,870
  frames per 2P run; never in 1P runs.

### 4.2 Tilemap writes and changes (measured, gameplay frames)

| | FG (layer 0, `$080000`) | BG (layer 1, `$082000`) |
|---|---|---|
| Frames with any write (`full1` / bot runs) | 479 / 425-500 (1.4% / 0.8-0.9%) | 312 / 240-315 (0.9% / 0.4-0.6%) |
| Typical write counts per write frame | 30 (one column), 8, 12, 40, 18 words; 960 or 2,048 at scene setup | 30 (one column); 60-900 and 2,048 at setup |
| Changed entries when changed (top values) | 4, 17, 9, 6, 10, 8, 7, 5 | 15, 9, 8, 11, 14; 300 or 480 at setup |
| Changed entries per action frame p50/p99/max | 0/0/204 | 0/0/480 |

- **BG changes are almost purely column streaming:**
  - `$004ABC` writes one 16-px column of up to 15 tiles (2 words per tile) at `column & 31`.
  - It runs when the scroll crosses a 16-px boundary, at most once per frame per layer.
- **FG has extra small updates** (4-20 tiles): animated or breakable scenery via `$004C4A` and
  `$004118`.
- **Timing:** tilemap writes mostly start between beam lines 16 and 64. They come from the
  game loop during the visible frame: 80-97% of FG write frames and 99-100% of BG write frames
  have writes inside lines 8-247. The HAL must buffer them, for example as a queue applied to
  the back buffer, not write into the displayed bitplanes.
- **Full-layer rewrites** (2,048 words) happen only at scene setup.

### 4.3 Attribute bits (measured over all frames)

- **FG:** the attribute OR is 0x00CF. Colour bits 0-3, bit 6 (x-flip) and bit 7 (y-flip) are
  used.
  - Distribution over sampled entries: no flip 97.9%, x 1.7%, y 0.12%, xy 0.02%.
  - Visible flipped FG tiles per action frame: p50 0, p99 129.
- **BG:** the attribute OR is 0x004F. Only x-flip is used (1.5% of entries). Visible flipped:
  p50 0, p99 75.
- **Unused:** bits 4-5 and 8-15 are never set on either layer. Tile codes stay below 16,384
  (`*_code_hi` = 0).
- **Implication:** BG and FG tile sets need x-flipped variants, or flip at conversion time
  when composing cells. A few FG tiles also need y-flip.

### 4.4 Content of the layers (measured)

- **BG:** opaque, scrolling scenery. Visible distinct BG tiles per action frame: p50 81, p99
  150, max 250 (setup frames).
- **FG:** pen-0-transparent scenery in front of the BG and always below the sprites. Examples
  are doors, bins, lamp posts, signs and water jets in the street, and the cabin in the
  elevator.
  - FG opaque pixels per action frame: p50 11.9k, p99 57.9k (elevator).
  - Pixels showing FG in the final image: p50 9.9k.
  - Distinct visible FG tiles: p50 30, p99 124.
- **FG and BG never share a tile code.** The intersection of the sets is 0 in every scene, so
  they are separate tile sets in ROM.
- **Composite cells.** When both layers have the same applied scroll, their 16-px grids
  coincide, and BG+FG can be pre-merged into one layer of unique 16×16 cells. The cell counts
  are below; they are 1.2-1.6× the separate BG+FG tile counts.

  | Scene | Composite cells |
  |---|---|
  | Street | 1,612 |
  | Factory | 820 |
  | Hotel | 336 |
  | Elevator | 720 |
  | Bonus | 454 |
  | Stage 1 | 1,732 |
  | Stage 2 | 820 |
  | Stage 3 | 857 |
  | All scenes, including attract | 4,544 |

  This is valid because sprites are always on top of both layers. The exceptions are the
  elevator (vertical BG motion under a static FG) and the 2P bonus scene (FG hidden).

### 4.5 HUD (measured and visually checked)

- **The HUD uses sprites only.** It has 44-63 pieces (p50, depending on players), at fixed
  indices 550-867, 95% in palette 0. It shows:
  - 1P/2P labels and scores, HI-SC, life bars and portraits, TIME and digits;
  - CREDIT(S) at the bottom and "n CONTINUE ?".
- **The FG does not carry the HUD.** FG pixels inside the top band (lines 8-47) are scenery
  that scrolls with the map: 0 in the bonus scene, about 3k in the street, 9k in the elevator.
- **The HUD overlays the scrolling BG.** BG shows through 62% of the top band (p50 7.9k of
  12.8k pixels). A copper split cannot separate a static HUD playfield from the scrolling one
  without changing the look.
- **Update rate:** the HUD changes rarely (score, timer once per second, life). It is the
  ideal candidate for drawing once and refreshing only on change.

## 5. Palette activity (measured)

**Write path:**

- Game code writes the RAM shadow `$1C4000-$1C45FF` and sets one dirty bit per 256-entry bank
  (code map).
- The vblank copies each dirty bank to palette RAM. Palette writes start at beam line 248 and
  usually end by line 255; 2 frames per run start at lines 231-244, and full 768-word reloads
  (and others above about 460 words) end at lines 8-23 in 16-37 frames per run (verifier).
- Write sizes: 256 words (one bank) in 88-96% of write frames, 768 (all three banks) in most
  of the rest.

| | Attract | Bonus | Street | Factory | Hotel | Elevator |
|---|---|---|---|---|---|---|
| Frames with palette writes | 352 of 19,021 | 588 of 8,640 | 909 of 167,460 | 541 of 112,444 | 53 of 9,078 | 54 of 5,520 |
| Frames where an entry really changes | 280 | 582 | 343 | 152 | 19 | 36 |
| Entries changed per frame p99 / max | 108 / 495 | 6 / 137 | 0 / 460 | 0 / 494 | 0 / 29 | 0 / 501 |
| Colour-RAM entries visible (union over scene) | 238 | 98 | 441 | 268 | 215 | 222 |

- **Fades and flashes.** Episodes changing 256 or more entries:
  - 3 per 1-player bot run, 3-7 per 2-player run, 8 in `full1`;
  - 12 in attract (title fades).
  - Most gameplay episodes last 2-17 frames, at 289-501 entries per frame: stage start and
    end, continue, scene changes. Two 802-frame "episodes" in the 1-player bot runs appear to be a
    fade merged with a long cycling animation by the 4-frame gap rule (not inspected
    further).
  - Attract fades last up to 41 frames.
  - These are real per-frame palette rewrites and need full palette reloads on the Amiga. That
    is cheap with the copper or CPU, 256 entries at most per frame.
- **Colour-cycling animations** (entry index = 16·palette + pen; palettes 0-15 sprites, 16-31
  FG, 32-47 BG):
  - **Bonus scene:** FG palette 16 pens 10, 11, 13 and 14 change 571 times in 8,640 frames,
    about every 15 frames.
  - **Attract:** BG palette 32 pens 6-15 cycle.
  - **Street:** sprite palette 9 (pens 7-13) changes about 90 times, a flashing object. One
    `full1` street episode lasts 702 frames at 6 or fewer entries per frame.
  - These animate tile or sprite colours without touching the pixels. On AGA or OCS they are
    single colour-register writes, provided the animated pens keep their own hardware colour
    registers after any palette reduction.
- **Entries in use per frame** (action): p50 126, p99 183, max 204 colour-RAM entries. That is
  ≤ 256 in 100% of frames.
- **Arcade palettes per frame** (sprites + FG + BG): p50 12, p95 15, p99 17, max 19. 98.5% of
  frames need 16 or fewer. FG+BG alone: p50 5, max 9.

## 6. Colours on screen (measured)

"rgb" counts distinct 24-bit colours (MAME pal5bit expansion of xRGB555). "rgb12" counts
distinct colours after reduction to the OCS 12-bit RGB444 DAC. "idx" counts distinct
colour-RAM entries, that is (palette, pen) pairs, in the final image. The rgb12 columns come
from every 2nd-4th frame (81,460 action frames sampled).

| Per frame, p50 / p99 / max | Attract | Bonus | Street | Factory | Hotel | Elevator | **Action** |
|---|---|---|---|---|---|---|---|
| Distinct RGB (24-bit) | 38/83/83 | 47/59/59 | 96/118/127 | 85/103/111 | 86/108/110 | 64/84/88 | **91/117/127** |
| Distinct RGB444 (12-bit) | 37/81/81 | 45/54/54 | 82/103/114 | 78/94/100 | 77/97/98 | 58/77/80 | **80/101/114** |
| Colour-RAM entries | 58/119/123 | 52/71/71 | 142/186/204 | 108/141/155 | 112/152/157 | 83/135/139 | **126/183/204** |
| Sprite (palette, pen) pairs | 11/43/47 | 36/42/43 | 74/108/125 | 69/101/116 | 73/100/105 | 48/101/108 | 72/107/125 |
| FG (palette, pen) pairs | 22/60/60 | 0/26/26 | 35/54/58 | 7/12/12 | 22/27/27 | 15/15/22 | 32/53/58 |
| BG (palette, pen) pairs | 16/36/36 | 14/14/14 | 30/50/56 | 34/41/45 | 18/32/32 | 21/26/32 | 33/50/56 |
| RGB444, sprites | 8/39/41 | 29/35/36 | 48/63/69 | 49/64/71 | 49/65/69 | 38/60/63 | 48/64/71 |
| RGB444, FG | 20/38/38 | 0/22/22 | 27/41/44 | 7/12/12 | 18/24/24 | 14/14/20 | 23/40/44 |
| RGB444, BG | 16/20/33 | 14/14/14 | 19/36/36 | 29/34/34 | 17/20/20 | 9/14/20 | 23/35/36 |
| RGB444, BG+FG | 33/48/48 | 14/35/35 | 41/60/60 | 33/41/42 | 32/38/38 | 23/28/36 | 38/56/60 |
| RGB444, top band (lines 8-47) | 10/24/27 | 13/23/23 | 47/55/62 | 38/48/56 | 37/46/49 | 32/36/37 | 43/55/62 |
| RGB444, play area (48-247) | 36/81/81 | 40/50/50 | 75/95/107 | 74/90/97 | 74/93/94 | 53/72/76 | 74/94/107 |
| Visible palettes, sprites / FG / BG (p99) | 5/4/3 | 5/2/1 | 10/6/4 | 10/2/4 | 9/4/3 | 9/1/2 | 10/6/4 |

Share of action frames whose 12-bit colours fit a given count:

| Scope | ≤ 8 | ≤ 16 | ≤ 32 | ≤ 64 | ≤ 128 |
|---|---|---|---|---|---|
| Whole frame (pooled) | | | 0.6% | 8.4% | 100% |
| Whole frame, uniform every-10th-frame sample (verifier) | | | 0.5% | 6.6% | |
| Whole frame, `full1` only (verifier) | | | 1.8% | 24.9% | |
| Play area (lines 48-247) | | | 0.6% | 13.6% | |
| BG+FG | 0.2% | 1.4% | 25.3% | | |
| BG | 0.2% | 13.8% | | | |
| FG | 30.3% | 42.5% | | | |
| Sprites | | 0.4% | 3.4% | | |
| Top band | | 0.7% | 13.2% | | |

Union over a whole scene (all frames, including fades):

| Distinct 24-bit colours | Count |
|---|---|
| Stage 1 | 526 |
| Stage 2 | 379 |
| Stage 3 | 323 |
| Of which sprites, per stage | 337 / 288 / 193 |
| BG+FG, per stage | 244 / 117 / 152 |
| All runs | 1,365 |

**Reading:**

- The arcade uses about 80 colours per frame (12-bit), spread across 7 sprite palettes and 6-8
  tile palettes.
- **AGA** can show every frame exactly (≤ 127 colours, ≤ 204 colour-RAM entries, 7-8 planes).
  The obstacle is keeping pixel indices stable while palettes come and go (section 8a).
- **OCS:**
  - No OCS mode shows a typical frame exactly. 32 colours fit 0.6% of frames, EHB's 64 fit
    8.4% (and EHB's half-bright constraint makes it worse).
  - Dual playfield's 7+7 colours fit the BG alone in only 0.2% of frames.
  - Colour reduction is therefore unavoidable on OCS, and its quality has to be judged on
    converted images (graphics-assets report).

## 7. Per-stage aggregates and used-tiles files

Unions are over all frames of all runs with that label. "Used" means drawn on screen with at
least one opaque pixel: sprites with a visible non-blank piece, FG tiles with opaque pixels in
the visible window, any BG tile in the visible window. "Referenced" means present anywhere in
the tilemaps or in non-zero sprite entries, including off screen. Referenced is the safe
superset for asset conversion.

| Stage | Frames | Sprite tiles used (ref.) | FG tiles | BG tiles | BG+FG tiles used (ref.) | Palettes (spr/FG/BG) | Colour-RAM entries visible | Composite cells |
|---|---|---|---|---|---|---|---|---|
| Stage 1 (street + bonus) | 176,100 | 6,441 (6,441) | 612 | 684 | 1,296 (1,296) | 32 (15/12/5) | 441 | 1,732 |
| Stage 2 (factory) | 112,444 | 7,768 (7,781) | 157 | 525 | 682 (682) | 22 (14/3/5) | 268 | 820 |
| Stage 3 (hotel + elevator, partial) | 14,598 | 4,993 (5,070) | 260 | 401 | 661 (682) | 25 (13/5/7) | 263 | 857 |
| Attract | 19,021 | 2,780 (2,783) | 495 | 2,127 | 2,622 (2,740) | 23 | 238 | 2,787 |
| **All** | 322,163 | **10,475 (10,530) of 24,576** | 1,144 | 2,707 | **3,851 (3,851) of 16,384** | **36 of 48** | | 4,544 |

Raw 4bpp sizes, at 128 bytes per 16×16 tile:

| Stage | Sprite tiles | BG+FG tiles |
|---|---|---|
| Stage 1 | 824 KB | 166 KB |
| Stage 2 | 994 KB | 87 KB |
| Stage 3 | 639 KB | 85 KB |

Sprites dominate memory and disk. Storage is the graphics-assets report's subject.

Files in the shared format `{"sprites": [...], "bgtiles": [...], "palettes": [0..47]}`:

- `build/video/used_<x>.json` and `referenced_<x>.json`, for x in `all`, `attract`, `stage1`,
  `stage2`, `stage3`, `stage1_street`, `stage1_bonus`, `stage2_factory`, `stage3_hotel` and
  `stage3_ninja` (the elevator; the `video_report.py` header calls scene 4 "ninja room", but it
  is the glass elevator, checked visually by the verifier - a naming fix for the main session).
- `bgtiles` is the FG ∪ BG union, since both layers index the same tile region. The FG/BG
  split, colours and composite cells per label are in `build/video/used_details.json`.

## 8. Design implications

### 8.0 Common to both targets

1. **Hook the sprite list, not sprite RAM.** Take the game's 5-byte records (`A5+$C7A` up to
   `A5+$168`) in the vblank hook, plus the fixed HUD block, **plus entries 0-49** (the 1P bonus
   scene's punch pad is at 0-7; verifier). Then:
   - mask fields to 8 bits;
   - skip zero entries, parked entries (y ≥ 248) and blank-tile spacers (a precomputed 1-bit
     flag per tile).

   This removes 60% of the 400 non-zero entries, and the 16 KB sprite-RAM copy (section 3.2).
2. **HUD as a static overlay.** 35-40% of the drawn pieces are HUD pieces. They change only
   when score, time, life or credits change.
   - Draw them into the playfield once.
   - Re-blit only the changed digits or bars.
   - Move the HUD with the playfield only when the scroll changes, in 2.5-6.6% of frames per
     run.
     There is no copper-split shortcut, because the HUD overlays the scrolling BG (4.5).
3. **One scroll value.** Both layers share X. BG+FG can be pre-composited into unique 16×16
   cells (4.4), giving a single playfield for both.
   - The elevator (vertical BG under a static FG cabin) and the 2P bonus scene (FG hidden)
     need a special case. Options: dual playfield there, or a scene-specific mode.
   - Column streaming: one 16-px column (15 cells) when the scroll crosses a 16-px boundary,
     right only, at most 4 px/frame normally. That is about 1 column every 4-8 scrolling
     frames.
4. **Tilemap and palette writes.**
   - Queue the game's tilemap writes, which happen in the visible frame. Apply them to the
     back buffer.
   - Apply palette banks at vblank as the game does.
   - Fades rewrite up to all 768 entries for 2-17 frames; cycles touch a few pens.
5. **Wipes and full-screen pictures** use 350-520 sprite pieces covering the whole screen. They
   should be re-implemented with the blitter (fills or diamond masks) or the copper, not drawn
   as BOBs.
6. **X-flip.**
   - 8% of drawn pieces are flipped in the pooled data, but **24.6% in the user's recording**
     (p50 26 per frame, p99 97); the bots rarely turn round (4.8-7.9%). Size a runtime flip or
     flip cache for about 25%. Most character tiles are drawn both ways.
   - Choose between pre-flipped data (about 2× sprite storage) and a CPU flip into a cache.
   - Tiles need x-flip variants, and a few FG tiles need y-flip, both resolvable at conversion
     time for composite cells.

**BOB budget (estimate).** Capacity comes from `docs/toolchain.md` §5: emulated cycle-exact
PUAE, 16×16 masked BOB restore plus draw, 100% of a 50 Hz frame, no game logic:

| Machine and planes | BOBs per frame, blitter nasty off / on |
|---|---|
| A500, 4 planes | 43.2 / 52.5 |
| A500, 5 planes | 31.2 / 39.0 |
| A1200, 8 planes, FMODE 3 | 28.6 / 35.8 |
| A1200, 5 planes | 33.3 / 43.4 |

Demand, in 16×16-BOB equivalents, is the world words per plane ÷ 32, HUD excluded (section
3.4):

| Run | Full redraw, piece p50/p99 | Grouped blits p50/p99 | Changed pieces only (still frames) p50/p99 |
|---|---|---|---|
| `full1` (1P) | 77/149 | 63/121 | 28/97 |
| `bot2p_s2` (2P) | 110/170 | 90/139 | 45/109 |

Assume a realistic 60% of the frame for BOBs (the toolchain report suggests 50-70%), at the
nasty-on capacity. Then:

- **Full redraw of grouped blits** needs about this many 50 Hz frames per displayed frame:

  | Machine and planes | 1P p50 | 2P p50 | p99 |
  |---|---|---|---|
  | A1200, 8 planes | 3.0 | 4.2 | 5.6-6.5 |
  | A500, 4 planes | 2.0 | 2.9 | 3.8-4.4 |
  | A500, 5 planes | 2.7 | 3.8 | about 5-6 |

- **Changed-pieces-only** (dirty-rectangle) rendering roughly halves the median. The changed
  set has to be applied to two buffers when double-buffering, and overlapping static pieces
  must be redrawn, so the real gain is smaller than the raw counts.

Hence:

### 8a. A1200 / AGA

- **Colour can be exact.**
  - Each frame needs ≤ 127 distinct colours and ≤ 204 colour-RAM entries, from ≤ 19 arcade
    palettes (≤ 16 in 98.5% of frames). 8 bitplanes hold every frame, and 7 planes (128
    colours) would hold every measured frame's distinct colours.
  - The difficulty is index stability: pixel values baked into the playfield and BOBs must
    keep meaning the same colour.
  - **A workable scheme:**
    - Treat the 256 AGA registers as 16 banks of 16.
    - Map each arcade palette that is on screen to a bank.
    - Store graphics as 4bpp, and write the bank number into the upper 4 planes at draw time.
      For BOBs the blitter can fill the upper planes through the mask (A=mask, B=constant).
    - Reserve banks per scene for BG+FG (≤ 9 palettes per frame; per stage 8-17) and sprites
      (7-10 per frame).
  - **Remaining risk:** per-stage tile-palette unions exceed 16 in stage 1 (12 FG + 5 BG). This
    needs either a check that they never co-occur, or palette merging at conversion time.
- **The blitter is the bottleneck, not the 68EC020.** At 8 planes an A1200 draws fewer 16×16
  BOBs than an A500 at 4 planes.
  - A full 8-plane redraw of the arcade's world sprites needs about 3-4 frames at p50. Even a
    25 Hz display is not reached without the measures below.
- **Recommended direction for the A1200 renderer**, to be prototyped in milestone 1-2:
  1. Static HUD.
  2. Metasprite blits (pre-composed per animation frame at build time), cutting the cost by
     18% versus pieces.
  3. Dirty-rectangle redraw of changed objects only.
  4. 25 Hz display with 60 Hz logic, a split the CPU-budget report already considers.
  5. If still short, either:
     - fewer bitplanes (6 planes or 64 colours, with per-scene palettes, at 3/4 of the
       8-plane cost), or
     - AGA hardware sprites for the player characters. Four attached 64-px-wide pairs give 15
       colours each, and one arcade palette is 15 colours plus transparent. A character is
       2-4 pieces (32-64 px) wide. The sprite colour bank is global per pair group (BPLCON4),
       so both players would need compatible palettes or copper-timed bank switches.
- **Display DMA:** FMODE=3 is mandatory for 8 planes. It doubles the BOB rate versus FMODE=0.

### 8b. A500 / OCS

- **Colour reduction is unavoidable.** Single playfield at 5 planes (32 colours) is the natural
  mode. Use per-scene palettes chosen at conversion time, with copper palette reloads at scene
  changes and for fades.
  - EHB (64) costs 6 planes of DMA and blit work, and its half-bright pairs rarely match arcade
    palettes.
  - Dual playfield (7+7) fails even for the BG alone (BG 12-bit colours p50 23, p99 35).
  - The quality of a 32-colour reduction per scene must be judged visually on converted frames
    (graphics-assets report). The measured per-frame load is 80 colours (p50, 12-bit).
- **Blitter budget:**
  - At 4 planes a 50 Hz full redraw needs about 2-3 frames at p50.
  - Feasible plan: 25 Hz (or lower under load) display; static HUD; metasprite blits;
    dirty-rectangle restore; and fewer, larger blits. Characters are about 13 pieces in 3-4
    columns, so one blit per character is (⌈w/16⌉+1) words per row instead of 2 per piece.
  - Optionally use 4 planes (16 colours) in the busiest scenes, or for sprites.
- **Hardware sprites** cannot replace BOBs: 8 channels of 16 px, 3 colours (15 attached).
  - They can still take small items: the score digits if a re-positioned sprite is used per
    HUD row, or projectiles and effects.
- **Memory:** per-stage sprite data is 640-990 KB raw at 4bpp. On the A500 it must be reduced,
  for example to fewer animation frames, 3-plane sprites or compression with streaming from
  the $C00000 slow RAM. That decision belongs to the graphics-assets and A500-scheme
  decisions.

## 9. Open questions and coverage gaps

- **Stages 4 and later are not measured.** No dataset reaches them. Sprite-tile unions,
  palettes and boss loads may exceed the numbers above. A longer recording is needed.
- **Stage 3 is partial:** 14.6k frames from two runs.
- **Real-hardware scroll timing.** The FG one-frame lag is attributed to MAME's cross-wired
  `reg_w`. This cannot be checked without hardware, but it does not matter for the port.
- **Code-map discrepancy.** The code map says entries 0-49 are written by the HUD and fixed
  routines `$0040E0`, `$004170` and `$004492`. The data shows 0-49 are used only in attract,
  where pictures span 0-259, and the HUD lives at 550-867. The routine-to-index mapping should
  be re-checked in the code map.
- **Upper bytes of sprite words** (bits 8-9, word-3 values up to 0x5F) are ignored by MAME. The
  MAME output matches the game, but whether real hardware uses them (for example as priority)
  is unknown. The validation only proves agreement with MAME.
- **Dirty-rectangle potential** is measured per piece. The real saving depends on the
  double-buffer and overlap strategy and must be prototyped.
- **The BOB budget is from emulation** (PUAE cycle-exact), not real hardware.

## 10. Re-run commands

All outputs go to `build/video/`. Wall-clock times are on this Mac. Runs are headless; MAME
needs `kill -9` if it is interrupted.

```sh
PY=tools/.venv/bin/python
# 1. captures (headless MAME; about 15-25 min for the 54k-frame runs, 4 in parallel)
$PY tools/analysis/video_profile.py capture --name full1 --playback rec/inp/full1.inp --cfg-from rec/cfg --frames 34500
$PY tools/analysis/video_profile.py capture --name attract --frames 18000
$PY tools/analysis/video_profile.py capture --name bot1p_s1 --bot 1 --seed 1 --frames 54000   # also bot1p_s2 (seed 2)
$PY tools/analysis/video_profile.py capture --name bot2p_s1 --bot 2 --seed 1 --frames 54000   # also bot2p_s2/_s3 (seeds 2/3)
#    (build/video/launch_all.sh starts the six non-recording captures in two parallel batches)
# 2. per-frame pass and supplemental pass (per run)
$PY tools/analysis/video_profile.py analyze build/video/runs/full1        # video_analyze.py
$PY tools/analysis/video_extra.py build/video/runs/full1 --step 2         # --step 4 used for 54k-frame runs
# 3. aggregation (summary.json, tables.md, used_*/referenced_*.json, worst-case PNGs)
$PY tools/analysis/video_profile.py report build/video/runs/*
# 4. blit volume, sprite-RAM convention / flip / persistence, scroll & colour-fit details
$PY tools/analysis/video_blitcost.py build/video/runs/full1 build/video/runs/bot1p_s1 build/video/runs/bot2p_s2 --step 4
for r in full1 bot1p_s1 bot1p_s2 bot2p_s1 bot2p_s2 bot2p_s3; do $PY tools/analysis/video_sprconv.py build/video/runs/$r --step 4; done
$PY tools/analysis/video_details.py
```

Main outputs:

| Output | Contents |
|---|---|
| `build/video/summary.json`, `tables.md` | All per-label metrics |
| `build/video/runs/<run>/sprconv.json` | Sprite-RAM layout, flip sets, persistence |
| `build/video/scroll_tilemap_detail.json` | Scroll and write timing |
| `build/video/colour_fit.json` | Colour-fit fractions |
| `build/video/blitcost_<run>.json` | Blit volumes |
| `build/video/worst_action_*.png`, `worst_any_*.png` | Worst-case frames with sprite boxes and per-line histogram |
| `build/video/layers_full1_a.png` | BG / FG / sprite layer separation |

## Addendum: stages 4 and later (full2 recording)

Added 2026-11-20. Details in [full2-coverage.md](full2-coverage.md) sections 4, 6 and 9; the
text above is unchanged. The game numbers its stages by the high nibble of D6, so Phase 0's "stage 3" ($21 elevator,
$22 hotel) is the end of stage 2; the new data is stages 3-7 ($30-$70) and the ending ($100).
Measured in MAME (`video_capture.lua` on `rec/inp/full2.inp`, all
199,089 frames, re-rendered with 0 mismatches against 111 snapshots); Amiga costs use the
emulated BOB rates of section 8.0.

- **Sprites:** later-stage action frames draw 129/208/277 pieces (p50/p99/max), world pieces
  77/161/211. Stages 5-6 alone: world p50 86-100, grouped-blit p99 6.5 frames on the A1200 at
  8 planes and 4.5 on the A500 at 4 planes, the level of the 2P corner in section 8.0, with one
  player. Max 43 pieces on a line below the HUD.
- **Correction to 4.1 "one scroll for both layers":** it fails in the harbour ($40), the ship
  deck ($41) and the car bonus scene, where the game writes different X values to the layers
  (parallax: in $40 the FG moves 1.9 times as far as the BG). The final room ($70) scrolls left
  and right; the tube elevator ($30) scrolls the BG vertically like $21; stage 5 pans both layers
  vertically at its area changes. The single composited playfield of 8.0 cannot show $40/$41 as
  they are.
- **Tilemaps:** as before, except animated FG tiles in $51 (12 entries in 15 % of frames). The
  ending rewrites whole tilemaps and draws up to 455 sprite pieces per frame.
- **Colours (AGA, 8a):** up to 140 colours, 211 colour-RAM entries and 21 palettes in a frame
  ($60; > 16 palettes in 21 % of its frames). 8 planes stay exact; 7 planes and the plain
  16-banks-of-16 mapping do not. Palette writes remain rare (0.27 % of gameplay frames).
- **2 players** appear only in the final room with an idle P2 (+19 HUD pieces); no new 2P worst
  case was recorded.
