# Milestone 3 design: palette and colours on the A1200

Status (2026-11-28): **proposal for the author's review**; nothing here is implemented. M3
replaces M2's debug palette (`$RGF`, `pf_setpal`) with the game's colours. This document is
built from two facts notes only: the palette census (`build/perf/i4s3/p3c_note.md`, tool
`tools/analysis/m3_palsim.py`) and the code map (`build/perf/i4s3/p3m_note.md`). It holds no
ROM content: only addresses, sizes, counts and measurements.

**How to read the numbers.**
- "p3c N" = section N of the census note; "p3m N" = section QN of the code-map note. Numbers
  are quoted from there, not re-derived, and keep their labels.
- MEASURED = counted on stored MAME captures (p3c) or measured on the emulated A1200 (p3m,
  quoting m2-design.md). MODELLED = the census's replay of a policy on measured frames.
  EST. = an estimate from a note, with its stated model. (design) = a size proposed here.
- Datasets (p3c data): a = 1P stage 1 (bot, 11.1 min), b = 2P stage 1 (duo1, 9,313 frames),
  c = full2 stages 3-7 (42.3 min). Triples are a / b / c.
- Bank = 16 consecutive AGA colour registers (planes 4-7 of a pixel select it). AGA group =
  the 32 registers one BPLCON3 bank select reaches (two banks). CCK = PAL colour clock.

## 0. Summary

**What M3 delivers.**
- Both versions: the game's colours instead of the debug palette, 24-bit, converted exactly as
  MAME's `pal5bit`; 8 planes; one bank per arcade palette on screen, allocated per snapshot.
  Exact whenever at most 16 palettes are on screen; over the census the left-out palettes
  cover 0.002 / 0.14 / 0.05 % of pixels (p3c 3, MODELLED).
- Fast-RAM version (TF1260): 8 planes and exact colours, as STATUS.md's target directions say.
- Stock A1200 (chip RAM): proposed 8 planes too (section 7). 6 planes leave only 2-18 % of
  pixels exact (p3c 7) for a gain of 2-3 % sure, at most ~7 % EST. of a 2P render (p3m 6).
  The author decides; the plane count may differ per version (STATUS.md).

**Proposed decisions.**
- D1 Allocation P1: whole palette per bank, sticky (section 1.2).
- D2 Overflow (> 16 palettes): the palettes with the fewest uses give way and borrow the bank
  of the nearest on-screen palette (section 1.3).
- D3 Invalidation: today's `PFV_P2B` path for FG/BG, plus a new sprite-row check that sets
  `SV_FULL` in both buffers (fixes p3m 1's bug risk) (section 2).
- D4 `pal2bank`, the colours loaded and a dirty-bank mask per slot (section 3).
- D5 Colour loads: 24-bit, changed AGA groups only, in a separate palette list per slot,
  entered after the second `MOVE INTREQ` (section 4; as built in S3: 4.2 and 5).
- D6 Tracking: compare the palette shadow per render; a hook later (section 5). As built (S3,
  decision 7): `ARC_PALETTE` against its copy of the previous snapshot, not the $1C4000 shadow.
- D7 Checking: an RGB mode in `m2check`, the debug palette behind a build switch, one planted
  fault per new mechanism (section 6).
- D8 Plane count: 8 on both versions in M3 (section 7).
- Steps S1-S4, each one implementing and one proving agent, then hardware (section 8).
- Questions for the author: section 9 (overflow rule, P2, list placement, tracking, planes).

## 1. Bank allocation

### 1.1 Facts
- Pen 0 (p3c 1): BG pen 0 is OPAQUE, so register bank*16+0 is visible for BG cells; it covers
  0.05 / 0.08 / 0.11 % of pixels and is always $000000 (MEASURED). FG and sprite pen 0 are
  transparent. Pixel share spr / FG / BG: 17/21/62, 21/17/62, 17/24/59 % (MEASURED).
- P0, identity (bank = palette & 15, today's `EX_PAL2BANK`): a wrong colour in 99.9 / 97.3 /
  99.1 % of frames, mean 7.0 / 7.4 / 5.3 % of the screen wrong (p3c 2, MEASURED): the same
  palette number is used in two layers in 99-99.9 % of frames. Not usable.
- Palettes per frame p50/p99/max: 12/16/17, 13/18/19, 11/18/21; frames above 16: 193
  (0.49 %), 588 (6.3 %), 5,654 (3.7 %) (p3c 3, MEASURED).

### 1.2 Proposed policy: P1 (p3c 3, MODELLED on MEASURED frames)
- One bank per (layer, palette) on screen; all 16 pens loaded (pen 0 too: BG shows it).
- Sticky: a palette keeps its bank while it stays on screen. A newcomer takes its home bank
  (palette & 15) when free, else the least recently used free bank.
- Bank moves 28 (2.5/min), 44 (17.0/min), 326 (7.7/min); first loads 31 / 32 / 48.
- Tile-palette moves 4 / 5 / 76, tiles per move mean 6, max 9 / 9 / 20; sprite-palette moves
  24 / 39 / 250, pieces per move max 20 / 22 / 77. Most moves are sprite palettes, which are
  redrawn every frame anyway; tile invalidation stays small (<= 20 tiles).
- Area changes (c): 11, with 9 moves and 8 first loads within 2 s after.
- Palette RAM changes never force a P1 move (p3c 6): they are register reloads only.

### 1.3 Overflow rule (> 16 palettes on screen)
- Which palette gives way: the allocator counts each palette's uses in the snapshot (FG/BG
  cells in the window, sprite pieces); the palettes with the fewest uses give way. The census
  measured the left-out share in pixels (0.002 / 0.14 / 0.05 %, p3c 3); whether "fewest uses"
  leaves out the same palettes is checked in S1 by modelling the rule in `m3_palsim.py`.
- How it is drawn, two options:
  - (a, proposed) in the bank of the on-screen palette of the same layer whose 16 colours are
    nearest (summed per-pen distance, from the shadow; at most 21 candidates, p3c 3 max):
    wrong colours on few pixels.
  - (b) not drawn (sprite pieces skipped; cells in bank 0): pixels missing, not wrong.
- A palette that gives way holds no bank and costs no move until it gets one.

### 1.4 Option: P2 = P1 + exact merges (p3c 4, MODELLED)
- Two palettes share a bank when the pens used this frame agree (BG pen 0 included).
- Frames not exact: 48 (0.12 %), 412 (4.4 %), 3,016 (2.0 %), against P1's 193 / 588 / 5,654.
  In those, wrong pixels p50 < 0.5 %, max < 0.5 / 1 / 2 %; worst dE76 per frame p50 114 / 82 /
  42, max 114 / 130 / 126.
- Cost: moves 53 (4.8/min), 97 (37.5/min), 547 (12.9/min), of which forced by a merge breaking
  34 / 47 / 263; palette RAM changes force 0 / 1 / 6 moves. P2 moves more than P1.
- A sticky pen-union test (merge only while the union of the pens seen since the merge agrees)
  would move less (p3c caveats); NOT modelled. Proposed as a later step (S5), modelled first.
- P3, one fixed allocation per area (p3c 5): rejected. a and b need 30 and 31 banks; in c only
  4 of 12 areas fit, the rest need 17-34 banks.

## 2. Invalidation

### 2.1 What exists (p3m 1, p3m 2)
- FG/BG: the cell key holds the bank (`PF_NORM`, pf.s:170-175), so a moved palette's cells
  miss and are rebuilt with the new bank; old entries age out. No change for M3.
- `pf_prepare` compares `PFV_P2B` with the snapshot's `pal2bank` (pf.s:453-468); ANY FG/BG
  change calls `pf_invalidate` (pf.s:636-645): a full playfield redraw (the clean background
  keys raw VRAM, pf.s:23-25).
- Sprites: planes 4-7 come from `BO_BANK` per drawn object (spr.s:3741-3748; blit.s 800,
  1022-1029, 1443: ACD with BLTBDAT = bank bit). The composed-cache key has no bank
  (spr.s:2795-2812): under 8 planes a bank move never invalidates the composed cache.
- BUG RISK: the sprite list match (spr.s:1159-1161, 1945-1946) and hash (spr.s:1857) use the
  RAW palette and spr.s has no `pal2bank` change check: after a sprite-row move a matched
  object keeps the old bank in the buffer.

### 2.2 Proposed entry point
- One "pal2bank changed" step right after the allocator, per snapshot:
  - FG/BG rows: today's `PFV_P2B` compare and `PFV_INVAL` path, unchanged.
  - Sprite row: set `SV_FULL` (spr.s:1779) in BOTH buffers (each holds the old bank until it
    is redrawn).
- Not proposed: matching sprites on bank instead of raw palette (three sites in spr.s, more
  invasive); keying the clean diff by bank to avoid the full redraw (tile-palette moves are
  rare and small, p3c 3). Both stay options if S4 measures a move as too costly (Q6).

### 2.3 Cost of a move (p3m 2, p3c 3)
- A tile palette used by N cells: N x 6,387 CCK per cell miss (MEASURED fit, decodes
  included) plus one full playfield redraw, ~117k CCK of blits for ~384 cells (EST.).
  N per move: mean 6, max 20 (p3c 3).
- A sprite palette on M composed objects: no cache cost; each re-drawn object 5,795 CPU CCK
  plus its blits (MEASURED fit). `SV_FULL` re-draws the whole buffer's sprites, not only the M:
  its cost is measured in S4.
- Frequency: 2.5 / 17.0 / 7.7 moves per minute with P1 (p3c 3): a slow render now and then,
  no steady cost.

### 2.4 Store directory
- No M3 change listed touches the store directory (p3m 6). The rule stays in every step
  brief: code that changes the store directory (`SD_MAGIC`, `SD_BLANK`) must set `SM_ALL`
  ([perf2.md](perf2.md) 7.4). S6b would only if it changed the store format (section 7).

## 3. Per-slot state

- Today: `EX_PAL2BANK` (r_main.s:274-280, stub r_main.s:51) is the identity, 48 b, ONE table
  for both slots (m2api.i:164-172, 284). [m2.md](m2.md) section 8 (T1): M3 must carry it per
  slot or per snapshot; m2api.i:169-172 asks for it.
- Why: `r_list` builds lists A and B separately (r_main.s:366-371), each carrying its own
  slot's loads; a change written at render n must reach the other list at its next render
  (p3m 3).
- Proposed state per slot, filled when that slot is rendered (its snapshot):
  - `pal2bank[3][16]` (48 b), written from the allocator's output; `SV_PAL` (spr.s:244,
    1271) and the `PFV_P2B` compare read the slot's copy.
  - The 256 colours the slot's list last loaded, as (hi, lo) nibble words: 1 KB (design).
  - A 16-bit dirty-bank mask: a palette RAM change or a move sets the bank's bit in both
    slots; building a slot's list clears the bits it loaded.
- The allocator is ONE, global (stickiness spans renders) and runs once per snapshot; only its
  output is per slot. S1 checks that one snapshot per render holds in the code (otherwise the
  state goes per snapshot, same contents).

## 4. Colour loads

### 4.1 Facts (p3m 3)
- Today `pf_palhdr` (pf.s:58, 1311-1342): 8 x (BPLCON3 + 32 COLOR) + BPLCON3 = 265 moves,
  1,060 b, 12-bit, LOCT 0; its only caller is pftest.s:1709. The playable build loads `$RGF`
  by CPU at `pf_init` (`pf_setpal`, pf.s:267-292).
- 12-bit, 256 colours: 1,067 CCK, list 1,184 b (MEASURED, m2-design.md), ~4.03 CCK per move.
- 24-bit (LOCT: per AGA group BPLCON3 hi + 32 + BPLCON3 lo + 32): 529 moves, 2,116 b,
  ~2.1k CCK, ~9.4 lines (EST.); list ~2,240 b. Per changed group 264 b, ~265 CCK (EST.).
- The slot list today: MOVE DMACON, MOVE INTREQ (2nd), `pf_header` 28 moves (112 b; 120 b with
  `M2_STRIPE`), MOVE COPJMP2: 124 b of 1,024 (`PF_HEADER_MAX` 1000).
- Chip: the COPPER region (40 KB at $175000) has the lists at +0 / +$400 and the two chain
  buffers ending exactly at `COP_MISC`: no slack. S2/S3 slack NOT checked
  (MEASURED in M3 S2: build/perf/i4s3/m3s2l/slack.txt).

### 4.2 Proposed
- 24-bit always: 12-bit drops the low bit of each 5-bit channel, so it cannot match MAME.
- Changed AGA groups only: a slot's list loads a group when either of its two banks is dirty
  for that slot. A typical change touches 6-15 entries (p50, p3c 6), so a few groups; fades
  (>= 256 entries: 7 / 7 / 16 in the datasets) and the first frame load all 8 groups.
- Where: a separate palette list per slot, as p3m 3 sketches it (EST. design, untested): the
  slot list jumps into it (MOVE COP1LC, COPJMP1) after the second MOVE INTREQ; it loads the
  groups, ends with the trailing BPLCON3 (bank 0, LOCT 0) as `pf_palhdr` does, restores COP1LC
  to the slot's list and jumps on with COPJMP2. Sized for a full load: ~2,240 b each (p3m 3).
  The 1 KB slot list (`PF_HEADER_MAX` 1000) cannot hold a full load.
  - As built (S3, m3s3i3_note.md): the jump is after `pf_header` (`r_ljmp`); the block is 2,176 b;
    the list layout, the load rule and the end line are in section 5 (as built).
- When no group changed for the slot, the slot list skips the jump: no cost.
- Placement (Q3, DECIDED by the user 2026-11-29, m3s2l_note.md Decisions): COPPER grows by 4 KB
  by moving RSTATE (chip-required 728 -> 732 KB); the two chain buffers stay whole (not the cut,
  p3m 3); separate per-slot lists, not inline loads. Offsets and the RSTATE move: S3.
  - As built (S3; m3s3_decisions.md points 8, 9; m3s3i1_note.md): the RSTATE move is VOID: no
    CPU region has 4 KB for RSTATE (m3s3f, MEASURED). `COP_PAL_A` / `COP_PAL_B` (2,176 b each)
    are carved from the end of OCACHE (28 of its 563 units of 160 b); chip-required stays 728 KB;
    COPPER, the chains, the slot lists and `PF_HEADER_MAX` are unchanged. Cost: the
    composed-object ring 357 -> 335 units; m2phases renders/s against HEAD (m1 / m2_long / duo1;
    MEASURED, deterministic; m3s3a1/cmp_head_*.md): fast -0.3 / -0.6 / -0.6 %, chip -0.3 / -0.7 /
    -1.9 %. ACCEPTED by the user (decision 9). Separate lists, not inline loads: as decided.
- The MOVE INTREQ rule: palette loads go after the second MOVE INTREQ (pftest v2,
  pftest.s:1322), never before it.
- Pen 0 of bank k is register 16k; register 0 (bank 0, pen 0) is also the border colour.

### 4.3 Timing and the margin to re-measure
- The loads run in the slot list before the display starts: a full 24-bit load ~2.1k CCK,
  ~9.4 lines (EST.) against 1,067 CCK (MEASURED) for today's 12-bit test load.
- Re-measure in S4 (PUAE, then hardware), with a full load in place: the line where the last
  load ends against the first displayed line; the shown-buffer margin (the delay the loads add
  before COPJMP2 reaches the shown buffer's chain); `RT_LATESEEN` counts.

## 5. Palette tracking

- Sources (p3m 1, p3m 4): `ARC_PALETTE` ($100000, $600 b = 768 words, hal.s:44, 63, 66,
  cleared hal.s:696) and the game's shadow at $1C4000 (1,536 b), which p3m 4 compares. S3
  confirms which one holds the colours the snapshot shows (Q4). As built (S3): `ARC_PALETTE` (below).
- Facts for the choice (p3c 6, MEASURED): change frames in play 22.9 / 20.5 / 13.6 per min;
  entries per change p50 6 / 15 / 14, max 435 / 437 / 584; on-screen entries changed p50 4 /
  0 / 0, max 57 / 60 / 86.
- Option (a), hook: a `mark` patch (`tools/build/m2_patches.tsv` kind: a 6-byte instruction
  replaced by `jsr abs.L` to `MAP_MARK_VEC` + 6n, hal.s:243-256, 378-389) on the game's
  palette writer at $004DD4, IF it has a 6-byte instruction there (game code not read).
- Option (b, proposed), comparison per render: the shadow against the previous copy, 384
  `cmpm.l`, ~3k CCK in chip, ~1.5k with a fast-RAM copy (EST., p3m 4). It needs no game
  code and gives the changed palettes directly, which the dirty masks need.
- (a) can replace (b) later, once $004DD4 is read; the debug build then runs both and checks
  that the hook saw every change (b) found.
- Only palettes with a bank matter: a change to a palette without a bank sets no dirty bit;
  its colours are converted when it gets a bank.
- Conversion identical to MAME's `pal5bit`: per channel v5 -> (v5 << 3) | (v5 >> 2), a
  32-entry table; the 8-bit channel splits into the hi and lo nibbles of the two LOCT passes.
  The word layout and channel order come from `build/mugsmash.cpp`'s palette setup in S3, not
  assumed. The census used the same `pal5bit` colours (p3c data).
- As built (S3; decision 7 = item 88 A; m3s3t_note.md, m3s3i2b_note.md, m3s3i3_note.md):
  - Source: `ARC_PALETTE` ($100000) read at the snapshot, the same timing as VRAM (the user's
    rule), not the $1C4000 shadow. The palette RAM state it holds is the slot's TAG's, not always
    state V's: Vref's at a tick-end snapshot (vref = tag), Vref + 1's at a VERTB-sourced one (vref
    = tag - 1: that VBL's body has already run; it equals MAME's own screen) (m3s3d1_note.md
    points 1-5, m3s3x3_note.md points 1-2). m3s3t MEASURED the shadow = MAME's palette RAM of V + 1
    on 43 of 47 change pairs only (4 attract / demo scene changes fail; on 2 static pairs in
    full2's ending the shadow is ahead).
  - D6 = option (b), in `r_pal` (r_main.s, `M3_DEBUGPAL` = 0 only; in `r_render` after `r_alloc`,
    at the snapshot): `ARC_PALETTE` against its copy of the previous snapshot (PFDATA `PFD_PPAL`,
    1,536 b; 384 x `cmpm.l`; the copy updated per changed group). Dirty banks are converted from
    the copy through `r_p5t` (32 longs: c = (v << 3) | (v >> 2), the hi and lo nibble words of the
    two LOCT passes) into the target buffer's block `MAP_COP_PAL_A` / `_B` (4.2).
  - PFDATA tables (the masks are in PFDATA, not in R_VARS: no room there): `PFD_PDM` (2 w: dirty
    banks per buffer), `PFD_PCV` (2 x 16 b: per buffer and bank, slot + 1 whose colours the block
    holds), `PFD_PRG` (16 b: per bank, slot + 1 whose current colours the REGISTERS hold),
    `PFD_PJE` (2 w: per buffer its list's entry, 0 = no jump).
  - Load rule: a held bank is loaded iff `PFD_PRG`[bank] != slot + 1; a source change zeroes the
    slot's entries. It closes the case "bank b: X -> Y -> X over three snapshots" (the buffer's
    block is clean but the registers hold Y), which the block-only rule missed. Assumptions
    (r_main.s's header, not measured): renders alternate buffers and each is shown before the
    next chain starts. The rule's proof (m3s3p2, MEASURED: the workload needs it): section 8, S3.
  - List layout (m2api.i `PL_*`; block 2,176 b): 8 groups of 32 colours; a group = MOVE BPLCON3
    (bank, LOCT 0), 32 MOVE COLOR hi, MOVE BPLCON3 (LOCT 1), 32 MOVE COLOR lo (264 b); groups 1-6
    end with a link (MOVE COP1LCL = the next loaded group or the exit, MOVE COPJMP1); the exit:
    MOVE COP1LCH = the slot lists' page, MOVE COP1LCL = the return point, MOVE COPJMP1. The slot
    list jumps in after `pf_header` (`r_ljmp`: COP1LCH, COP1LCL, COPJMP1) and gets the return
    point (COP1LCL = this slot list, BPLCON3 = `DISP_BPLCON3`) before COPJMP2; with no group to
    load the slot list is as before.
  - End line (4.3): `PL_ENDLINE` = 12 (assembly check `PL_ENDLINE` <= `R_STROBE_LINE` = 20).
    MEASURED: a 3-group list returns by beam line 4; a full 8-group list (583 MOVEs) MODELLED to
    end on line 10 and MEASURED to end on line 10, chip and fast (m3s3p2: section 8, S3).
    `M3_PLMEAS` (default 0): the end-line measurement build, a debug switch only: its builds
    stall and mis-render (m3s3p2_note.md point 2, cause not established).
  - `pf_setpal` at `M3_DEBUGPAL` = 0 writes black to all 256 registers; `PF_COL0` is gone at = 0.
  - Cost per render (m2phases m1_stage1 noyield, MEASURED; m3s3i2b_note.md line 5): D6 + masks +
    the dirty banks' conversion over the allocator alone: chip +2,444 CCK (EST. was ~3k), fast
    +2,271 CCK (EST. was ~1.5k: above it). The allocator alone on chip (6, `M3_ALLOC`): renders/s
    15.035 -> 14.341 (-4.6 %; m3s3i2a_note.md lines 4-5).

## 6. Checking

- Today (p3m 5): `tools/amiga/m2check.py` compares in (bank, pen): debug palette red = bank,
  green = pen, blue 255, nibbles n x 17 (RGB565 to nearest nibble). MAME's side is (bank, pen)
  with bank = palette & 15 or the export's `pal2bank` (`mame_banks="export"`). `m2accept` runs
  it. MAME RGB reference frames were NOT checked.
- Build switch `M3_DEBUGPAL` (an assembler symbol like `M2_STRIPE`): on = `$RGF` by
  `pf_setpal`, no colour loads; off = real colours. The (bank, pen) checks and the `$RGF` tests
  (m2test.s, sprtest.s, pftest.s sites in p3m 1) stay on the switch. The debug build still
  runs the allocator, so (bank, pen) against the export's `pal2bank` checks allocation and
  invalidation without colours.
  - As built (S3; m3s3i2a_note.md lines 1-5, 17-27): `M3_DEBUGPAL` is in m2api.i, default 1 = the
    debug palette (the builds byte-identical to the baseline B1, m3s3i1's disks); 0 = real
    colours. `M3_ALLOC`'s default: 1 with `FASTPROF`, else 1 when `M3_DEBUGPAL` = 0, else 0: at
    = 0 the allocator runs on chip too (decision 10, the user 2026-12-01; = 0 with `M3_ALLOC` = 0
    fails to assemble). S1's option 3 (the allocator on fast builds only) holds for = 1 builds
    only, so a chip debug build does not run the allocator by default.
- RGB mode (new): the reference per frame is MAME's (layer, palette, pen) and that frame's
  palette RAM through `pal5bit` (the census's renderer `video_gfx.Renderer` gives it from the
  stored captures, p3c data); both sides are quantised to RGB565 before the compare. Wrong
  pixels are reported in two classes: overflow (a palette without a bank: expected, compared
  with p3c 3) and error (everything else: must be 0).
  - As built (S3; m3s3c_note.md; m3s3d1_note.md points 1-5; m3s3x3_note.md points 1-2;
    m3s3i2a_note.md lines 23-25): the reference palette is the palette RAM state of the slot's
    TAG (`--rgb-pal tag`, the default of m2check / m2run / m2accept / m2plant, per slot: the
    port's colours, section 5): Vref's at a tick-end snapshot (vref = tag), Vref + 1's at a
    VERTB-sourced one (vref = tag - 1); any other tag - vref gives `no-ref`, a failure. `v`
    (state Vref's) and `next` (state Vref + 1's: MAME's own screen, S2's reference `pal_next`)
    are forced controls; a row carries `rgb_pal_state`. MEASURED: 3 VERTB-sourced snapshots with
    a palette change, all exact under `tag` and failing under `v` (chip m2_stage1_long tag 300;
    duo1 tags 12985 chip, 12986 fast). Pixel class `rgb_timing` = the pixels where `v`'s and
    `next`'s palettes differ: reported apart, never an error. `m2accept --rgb` builds
    `M3_DEBUGPAL` = 0 and passes `--rgb-pal`; `m2plant --mode rgb`; `m2phases run --define
    NAME=VALUE`. Options: m2-reference.md 4 (c).
  - Outcomes of the acceptance (m3s3a2, m3s3a3), the proofs (m3s3p, m3s3p2, m3s3q) and the full2
    sample (not run: m3s3h): section 8, S3.
- Planted faults, one per new mechanism; each must fail the check and pass once removed
  (a fault switch in the proving agent's copy only):
  - F1 stale cell after a bank move: skip `PFV_INVAL` on one FG/BG move.
  - F2 missed reload: clear one dirty bit for one slot without loading its group.
  - F3 wrong slot: write `pal2bank` (S1) or the colour loads (S3) into the other slot.
  - F4 stale sprite bank: skip the `SV_FULL` on a sprite-row move (p3m 1's bug risk).
  - F5 conversion: (v5 << 3) without the low bits.

## 7. Plane count

| exact px / mean / p99 / max dE76 (p3c 7, MODELLED) | a | b | c |
|---|---|---|---|
| S6a 4 banks x 16, palettes merged | 2.5 % / 10.7 / 77 / 150 | 6.1 % / 12.1 / 90 / 142 | 17.9 % / 9.5 / 78 / 146 |
| S6b 64 free registers, LUT, k-means | 4.1 % / 3.7 / 62 / 196 | 2.1 % / 4.7 / 73 / 137 | 15.0 % / 3.2 / 59 / 200 |
| S7a 8 banks x 16, merged | 7.3 % / 6.6 / 62 / 159 | 9.8 % / 7.0 / 66 / 135 | 32.9 % / 4.5 / 57 / 141 |
- 8 planes with P1: exact but for 0.002 / 0.14 / 0.05 % of pixels (p3c 3). Every reduced
  scheme leaves ~1 % of pixels badly off (p99 57-90 dE76; JND ~2.3).
- Gain bound (p3m 6), S6a per 2P render: blit phase 53,304 CCK (MEASURED); object blits
  ~-21 %, cells and copies -25 %: <= 11-13k CCK (EST.); decode <= 1.4k (MODELLED); display
  DMA ~22k per render, usable only where contended (EST.). Total ~12-15k sure (2-3 % of ~548k
  CCK per render), <= ~37k (7 %) EST. 1P ~2-3 % EST. (no measured 1P blit phase).
- Chip saved at 6 planes: 73.7 KB of bitmaps and 32 KB of cell cache (p3m 6, computed).
- S6b: planes 4-5 no longer constant (TE 5 -> 7 rows, cells remapped per pixel, the composed
  cache becomes bank-dependent): gain below S6a, possibly negative (EST.). S7a: no bound in
  p3m; it keeps the bank structure on 7 planes (not bounded here).
- The switch: ~90 lines plus the map (EST., p3m 6 lists the sites).
- Recommendation: 8 planes on both versions in M3. The sure gain (2-3 %) does not pay for 6
  planes with only 2-18 % of pixels exact (p3c 7); if M7 needs speed or chip on the stock A1200,
  S6a is the variant with a bound, and its chip saving may matter more than its speed. S6b is
  not recommended. The author decides (Q5).

## 8. Implementation steps

Each step: one implementing agent (at most 25 requests), then one proving agent. Every brief
says: code that changes the store directory must set `SM_ALL` ([perf2.md](perf2.md) 7.4; no
step is expected to, section 2.4). M2's acceptance (`m2accept`, debug build) passes after each.

**S1 Allocator, per-slot `pal2bank`, invalidation (debug palette still on).** DONE 2026-11-29 (outcome below).
- Changes: `EX_PAL2BANK` per slot (m2api.i:164-172); the P1 allocator with the overflow rule
  at the snapshot (D1, D2); the sprite-row check setting `SV_FULL` in both buffers (D3); the
  `PFV_P2B` compare against the slot's copy; the export carries the per-slot table.
- Proves: `m2check` (bank, pen) with `mame_banks="export"` on duo1 stage 1 (b, the most
  overflow frames) and a full2 sample; the allocator's log (moves, first loads, overflow
  frames, left-out uses) against `m3_palsim.py` P1 with the same overflow rule on the same
  frames (differences listed and explained); planted F1, F3 (`pal2bank`), F4.
- Inputs: p3m 1-3, sections 1-3, `m3_palsim.py` q3, the census captures.
- Acceptance: no (bank, pen) error outside overflow frames; F1, F3, F4 caught; with no move,
  the render cost unchanged (m2phases within 1 %).
- Outcome (acceptance m3s1a4 PASS, build/perf/i4s3/m3s1a4/summary.txt): option 3, the user's choice
  (2026-11-29): the allocator `r_alloc` runs on fast builds only (m2api.i: `M3_ALLOC` = 1 with `FASTPROF`,
  else 0; `m2.py --define M3_ALLOC=0|1` forces it; m2test's `m2tcfg.i` sets 1, so the suites test it on both
  profiles). On chip each snapshot's `pal2bank` is a copy of `RV_P2BG`: HEAD's colours. Since S3 that holds
  for `M3_DEBUGPAL` = 1 builds only: at = 0 the allocator runs on chip too (`M3_ALLOC` defaults to 1 there:
  decision 10, the user 2026-12-01; section 6). Export version 3:
  `EX_PAL2BANK` = cur's table, `EX_P2BPREV` = prev's, `EX_ALLOC` the allocator records. From S1 on `m2accept`
  and `m2plant` pass `--mame-banks export` (the MAME check uses each dump's `EX_PAL2BANK`). The acceptance
  lines per profile, MEASURED (checks 1-3: build/perf/i4s3/m3s1p_note.md, Verdict):
  - (bank, pen) outside overflow frames: PASS on both. chip 0 of 201 (vbl 760-1360/3) and 0 of 61
    (5900-6200/5), fast 0 of 61 (5900-6200/5); m2accept fast 221/221, chip 205/205 (165/165 MAME exact).
    The full2 sample was not run (deferred.md item 80). Check 2 (the log vs `m3_palsim.py` P1): PARTIAL
    (item 81).
  - F1, F3, F4 caught (fast, check 1): F3 yes (43 of 61 frames off); F1 weakly (1 of 5 one-shot
    placements); F4 not exercised: no still sprite's bank moves in the workload, check 1 is not blind
    (item 86; m3s1p6_note.md, m3s1p7_note.md).
  - Cost, m2phases renders/s vs HEAD (m1 / m2_long / duo1): chip +0.1 / -0.2 / +0.2 %, within 1 %; fast
    -3.5 / -3.7 / -5.4 % with fix 1 in: the 1 % line is missed, accepted by the user as item 79.
  - Next: S2 (the palette-list placement moved there, Q3, item 82).

**S2 RGB checker (tools only).** DONE 2026-11-29.
- Also, moved from S1 (Q3): the palette-list placement; S1 loads no colours (deferred.md item 82).
- Changes: `m2check` RGB mode and its `m2accept` option (section 6).
- Proves: on MAME's own frames (a sample of a, b, c) the reference RGB equals MAME's
  screenshots after RGB565 quantisation; synthetic images with a wrong bank and a stale
  reload are reported in the right class.
- Inputs: p3m 5, p3c data, section 6. Acceptance: 0 differences on the sample; faults found.
- Outcome (acceptance: m3s2a PASS (build/perf/i4s3/m3s2a/summary2.txt: fast with a1200f1 221/221 dumps, 177/177 MAME exact; chip 205/205, 165/165; the planted controls fail as they must; the first run's 18 FAILs per profile were TS2 setup gaps, m3s2d_note.md)): tools only, build/perf/i4s3/m3s2/s2.diff (m2check, m2run, m2accept,
  m2plant, bench.py). `m2check` RGB mode: `rgb_compare` (pure numpy) + `_rgb_frame`; the reference is MAME's
  (palette, pen) through the frame's palette RAM at state V+1 (`pal_next`, as MAME draws frame V; no next
  state: no-ref; since S3 the default reference is the state of the slot's tag, `--rgb-pal tag`, section 6);
  both sides RGB565. Classes: overflow = the pixel's palette has no bank in the checked table
  (cur: `EX_ALLOC` AR_OUT; prev: the fallback, m3s2i_note.md Decisions), error = the rest (must be 0). CLI
  `m2check.py check --mode rgb`, `m2run m2check --mode rgb`: rgb_compared / rgb_error / rgb_overflow, exit 1
  on error. `m2accept --rgb` (default off; m2plant `--mode rgb`): for `M3_DEBUGPAL` = 0 builds (S3 on).
  The acceptance lines, MEASURED (m3s2p_note.md Verdict, m3s2x_note.md A):
  - 0 differences on the sample: 30 MAME frames (a, b, c 10 each) vs MAME's screenshots at RGB565: 26 at
    0 px; 4 differ by M2's R(V) geometry, pre-existing, a one-frame shift (b 7904 246 px, b 11503 9198,
    c 43200 28, c 109800 485; deferred.md item 87); the colour path on MAME's exact geometry 30/30 at 0 px.
    The prover found the palette timing (a 39600 1259 px with state V's palette), fixed by m3s2x (0 px).
    Not covered: no fade or palette change on a sampled b/c frame. Caveat: m3s2p's mame.py and synth.py
    call `rgb_compare` with rs["pal"] themselves; the final path's 0 px is from m3s2x/rgbframe.py (item 89).
  - Faults found: synthetic wrong bank / stale reload / left out PASS in the right class; CLI 8/8.
  - Placement (Q3, item 82): the user's S2 decision (m3s2l_note.md, Decisions: grow COPPER by moving RSTATE,
    chip-required 732 KB) is VOID since S3: no CPU region has 4 KB for RSTATE (m3s3f, MEASURED). The lists
    are carved from the end of OCACHE and chip-required stays 728 KB (decision 8; section 4.2); they are
    separate lists, not inline loads, as decided. Slack MEASURED: m3s2l/slack.txt.
  - bench.py:62 `BENCH_RELOC_WORDS` 512 -> 576 (520 needed + 56 margin): `bench.py build --profile fast`
    failed at HEAD since S1 ("needs 1040 bytes, 1024 reserved", m2.py:665-666); chip ADF with
    `--build-id 92504` byte-identical before/after; fast and fast --diag build (m3s2x_note.md B).
  - Next: S3 (its colour timing question: item 88).

**S3 Tracking, conversion, colour loads, switch.** DONE 2026-12-01 (outcome below).
- Changes: the shadow compare (D6), the `pal5bit` table, per-slot colours and dirty masks
  (section 3), the palette lists and the jump after the second MOVE INTREQ (D5), the list
  placement (Q3: S2's decision is VOID since S3, the lists are at the end of OCACHE: decision 8,
  section 4.2), the `M3_DEBUGPAL` switch.
- Proves: RGB check on b and a full2 sample with a fade (>= 256 entries) and an area change:
  errors 0, overflow pixels against p3c 3; planted F2, F3 (colours), F5.
- Inputs: p3m 1, 3, 4; sections 3-6; the palette format in `build/mugsmash.cpp`.
- Acceptance: RGB check clean; with `M3_DEBUGPAL` on, the disk is byte-identical to S1's.
- Outcome (acceptance m3s3a3, build/accept/m3s3{fast,chip}3{,r}/summary.txt: pen at `M3_DEBUGPAL` = 1 PASS
  on both profiles; `--rgb` at = 0 FAIL as run, PASS on both only as RE-JUDGED from the saved outputs, below;
  the tree is build/perf/i4s3/m3s3a3/a3_tree.diff, 1,204 lines; decisions: build/perf/i4s3/m3s3_decisions.md):
  - Built (one line each; the as-built text is in the sections named):
    - Source: `ARC_PALETTE` read at the snapshot, the palette state of the slot's tag (decision 7; section 5).
    - D6 and the conversion: `r_pal`, `PFD_PPAL`, `r_p5t`, at `M3_DEBUGPAL` = 0 only (section 5).
    - PFDATA tables `PFD_PDM`, `PFD_PCV`, `PFD_PRG`, `PFD_PJE`; the load rule on `PFD_PRG` (section 5).
    - Lists: `COP_PAL_A` / `COP_PAL_B` (2,176 b each), 8 groups, entered by `r_ljmp` after `pf_header`,
      `PL_ENDLINE` = 12 (section 5); carved from the end of OCACHE, chip-required stays 728 KB (decision 8;
      section 4.2).
    - Switch: `M3_DEBUGPAL` (m2api.i, default 1); at = 0 `M3_ALLOC` defaults to 1 on chip too (decision 10;
      section 6).
    - Checker: `--rgb-pal tag|v|next` (default tag), `rgb_timing`, `m2accept --rgb` (section 6); check_frame
      mode `rgbself` (below).
  - Acceptance, first run m3s3a2: pen at = 1 PASS on both; `--rgb` at = 0 FAILED, for three reasons:
    - play_new, play_long and probe_new judged the playable disk by pen, with no MAME reference. Now:
      check_frame mode `rgbself` (the shown slot's (bank, pen) render through the shown buffer's palette
      block; the kept blocks when a newer snapshot into that buffer exists), m2play / m2playx `--mode`,
      passed by m2accept under `--rgb` (m3s3x1_note.md, m3s3x3_note.md 3-6).
    - chip m2_stage1_long frames 324, 339: the reference's palette state. Now: `--rgb-pal tag` (section 6).
    - the control vref_minus1 was judged "not caught" under tag. Now m2accept's judge: caught = rc 1,
      compared + no-ref rows = the exact run's compared, mame_exact < mame_compared (m3s3a3/judge_patch.py).
  - Acceptance, second run m3s3a3: pen at = 1 PASS: fast 87 jobs, 20 controls, 341 conditions; chip 86 / 20 /
    328. `--rgb` at = 0 AS RUN: FAIL 3 (the vref_minus1 judge). The `--rgb` PASS is a RE-JUDGE, not a third
    run: the saved outputs judged again with the patched judge (`m2accept --summary-only`): fast PASS 87 jobs
    / 341 conditions, chip PASS 86 / 328. Thinnest control at = 0: vref_minus1 on m2_attract_pics, mame_exact
    / compared fast 13 / 15 (+ 13 no-ref), chip 9 / 11 (+ 17 no-ref).
  - The line "with `M3_DEBUGPAL` on, the disk is byte-identical to S1's": = 1 builds are byte-identical to B1
    (m3s3i1's disks, the placement build), and B1 differs from HEAD by the placement (the ring 357 -> 335;
    its cost below, decision 9).
  - Cost, m2phases renders/s vs HEAD, MEASURED (m3s3a2/cmp_head_chip.md, cmp_head_fast.md, logs/ph_*.log;
    the = 1 rows: m3s3a1/cmp_head_*.md, deterministic, accepted by the user, decision 9):

    | build | profile | m1 | m2_long | duo1 |
    |---|---|---|---|---|
    | `M3_DEBUGPAL` = 0 | chip | 15.076 -> 14.171 (-6.0 %) | 13.290 -> 12.340 (-7.1 %) | 8.581 -> 7.827 (-8.8 %) |
    | `M3_DEBUGPAL` = 0 | fast | 20.238 -> 19.823 (-2.1 %) | 17.608 -> 17.192 (-2.4 %) | 11.958 -> 11.767 (-1.6 %) |
    | = 1 (= B1, the placement) | chip | -0.3 % | -0.7 % | -1.9 % |
    | = 1 (= B1, the placement) | fast | -0.3 % | -0.6 % | -0.6 % |

    Per render at = 0 (m1_stage1 noyield): section 5. At = 0 the allocator's cost is on chip too (item 79's
    scope); the fast D6 cost + 2,271 CCK is above the EST. 1.5k.
  - Proof m3s3p (MEASURED; duo1_stage1 to vbl 13000, = 0, 743 dumps per profile, `m2run m2check --mode rgb`;
    m3s3p_note.md): chip 738 checked, 738 exact, 0 px of 56,678,400; fast 739 checked, 738 exact, 0 px of
    56,755,200; the 1 fast row "mismatch" has rgb_error 0: the stripe reader's artifact (m2check.py
    `read_stripe`: a frame count whose 12 bits equal pen 0's colour reads as "no stripe"; one count in 4,096;
    vbl 2880). Overflow in play: chip 63 frames, 0.058 % of the compared px; fast 65, 0.042 % (p3c's P1
    MODELLED 0.141 % over all in-play frames; the frame-by-frame differences are not explained). Plants
    (fast, 221 dumps vbl 3680-4120): off 0 frames; F2 6 frames (89,263 px; 13,185 px for the other group);
    F3 9 frames, 90,026 px; F5 221 of 221, 3,227,810 px. Limits: F2 / F3 show on 6 / 9 of the 221 dumps
    only; the plants ran on fast only.
  - Proof m3s3p2 (MEASURED, PUAE headless; duo1_stage1, = 0, `--rgb-pal tag`; m3s3p2_note.md):
    - The full list: every render links all 8 groups (`M3_PLANT_FULL`=1; 241 dumps, vbl 3680-4640 / 4), chip
      and fast, with the stripe and without: 241 / 241 exact on all four, 0 px of 18,508,800 each; both slot
      lists walk 8 groups in 241 of 241 dumps (583 MOVEs with the stripe, 579 without); `RT_LATESEEN` 0. The
      list's END LINE is 10 on chip and on fast (the same disks + `M3_PLMEAS`; = the MODELLED 10):
      `PL_ENDLINE` 12 leaves 2 lines. Limit: every `M3_PLMEAS`=1 build stalls and then mis-renders (9 of 9
      runs; cause not established), so the end line comes from builds whose pictures are wrong; the
      pictures' proof is the disks without the switch. `M3_PLMEAS` is a debug switch only (default 0).
    - The register rule (`PFD_PRG`, section 5): with the compare planted off (`M3_PLANT_NOPRG`=1) scenario b
      (743 dumps to vbl 13000) fails on fast in 3 frames (1,944 px) and on chip in 8 (2,851 px); plant off:
      0 px on the same dumps. So the workload needs the rule: loads asked for by the compare alone, fast 9 in
      5,772 renders, chip 10 in 4,660, none before vbl 6000 (no bite in the F2 / F3 window: 221 / 221 exact).
      Limit: the plant shows on 0.4 % (fast) / 1.1 % (chip) of the dumps; whether m2accept's RGB jobs sample
      those frames was not run.
    - Forced late swaps (`BQ_LATE`=1, every swap late): vbl 3680-4120 / 2: fast and chip 221 / 221 exact, 0
      px of 16,972,800, `RT_LATESEEN` + 126 / + 89 in the window; vbl 7000-8000 / 4: 251 / 251 exact each, 0
      px of 19,276,800, + 118 / + 98. `BQ_LATE`=16 and 2 are exact too but delay + 1 swap in the window: not
      a test of it.
    - Limits: the register rule and the late swaps ran on stripe disks only; one scenario, PUAE only.
  - Proof m3s3q (from the code + the saved runs, not a new measurement; m3s3q_note.md): with the chain's swap,
    "the old picture under new colours", "a rewrite while the copper is inside the list" and "`PFD_PRG` ahead
    of the registers" are NOT possible; 0 late swaps in the saved runs (fast 12,592 frames, chip 10,585). The
    next render's snapshot into the still-shown buffer is common (chip 144 of 481 render pairs, fast 2 of
    562). Limits: the late-swap half rests on the code (m3s3p2 measured forced late swaps on four windows,
    above); direct mode's CPU swap is not checked for the palette lists.
  - full2 sample (the "Proves" line's second half; deferred.md item 80): NOT RUN (decision 13, the lead; the
    user may overrule). m3s3h MEASURED the window (fade-out c 154051-154067, area change c 154116, 494
    entries at c 154141) and built the scenario offline; the build is blocked: scenario + irq tables 335,900
    b (room: 23,440 b in the HAL region, S2 196,608 b whole) and one store for stages 1-6 EST. 1.29 MB
    against 569,344 b (per-area store loading is not in the port) (m3s3h_note.md). The design's proof on a
    full2 sample with a fade (>= 256 entries) and an area change is open.
  - Decisions (m3s3_decisions.md): 7 item 88 = A, the user's rule (the colours from `ARC_PALETTE` at the
    snapshot); 8 the placement (the end of OCACHE; S2's RSTATE move VOID); 9 the placement's cost, chip duo1
    -1.9 %, accepted by the user; 10 the allocator on chip too at `M3_DEBUGPAL` = 0 (the user, 2026-12-01);
    13 full2 not run (the lead).
  - Next: S4. Open after S3: the limits above (deferred.md items 79, 80 and 90-103).

**S4 Measurements (PUAE, chip-only and fast-RAM configurations).** DONE 2026-12-01 (outcome below).
- Changes: none to the game (a bench switch if needed).
- Measures: the palette list's CCK and lines (full and typical), its end against the first
  displayed line, the shown-buffer margin, `RT_LATESEEN`; the cost of one tile move and one
  sprite move (`SV_FULL`); render rates before and after (bench, m2phases).
- Acceptance: a full load ends before the first displayed line (margin recorded); the added
  cost per render matches sections 4-5's estimates or the difference is explained.
- Outcome (PUAE headless, `M3_DEBUGPAL` = 0 against = 1 (the baseline B1's disks); acceptance line 1 PASS,
  line 2 partly OPEN, below; no change to the game; build/perf/i4s3/m3s4m_note.md, m3s4b_note.md):
  - Acceptance line 1 PASS: the full list ends on beam line 10 (m3s3p2) against the first displayed line 52
    without stripe = 41 whole lines, 9,488 CCK (MODELLED from 579 MOVEs x 4); with `M2_STRIPE` the stripe's
    CPU writes wait for `PL_ENDLINE` 12 (2 line numbers, 392 CCK).
  - The typical list, MEASURED (PUAE; 743 dumps per profile, the shown slot's list): no jump in 81.6 % (chip)
    / 87.6 % (fast) of the frames (35 MOVEs, 140 CCK); 1 group in 14.8 / 10.5 % (~440 CCK, 1.9 lines); at most
    6 groups on chip (1,796 CCK), 7 on fast (2,068 CCK, 9.1 lines); a full list was never shown.
  - The shown-buffer margin at = 0, MEASURED (PUAE): the commit of render N against the snapshot of N+1 was
    never 2 frames or more (chip 917 pairs, fast 1,236). `RT_LATESEEN`: chip 2 in 4,729 renders, fast 0 in
    5,895 (duo1_stage1 to vbl 13000); in m3s3a2's `--rgb` accept jobs fast 34 in 142,086 renders (40 jobs),
    chip 35 in 110,580 (39 jobs), at most 5 in one job.
  - Cost, m2phases renders/s: S3's outcome above (its Cost line, = 0 against HEAD); not run again in S4.
  - Cost, the bench, renders/s at = 1 -> = 0, runs 1-4 (m1 seq, m1 ovl, duo1 seq, duo1 ovl), MEASURED (PUAE):
    fast (a1200_060) 25.104 -> 24.910 (-0.8 %), 25.104 -> 24.896 (-0.8 %), 16.183 -> 16.085 (-0.6 %), 16.199
    -> 16.075 (-0.8 %); chip (a1200) 14.607 -> 13.705 (-6.2 %), 14.579 -> 13.677 (-6.2 %), 8.305 -> 7.497
    (-9.7 %), 8.240 -> 7.474 (-9.3 %), its front end per render +9.3 / +8.7 / +10.2 / +9.3 %.
  - `SV_FULL` (a bank move), MEASURED (PUAE, m2phases trace runs, noyield; m1 / m2_long / duo1): renders with
    `SV_FULL` at = 0, chip 17 / 115 / 176 (none at = 1), +93k / +81k / +106k front-end CCK over the median
    render, 1.6 / 3.0 / 7.2 % of the window's front-end CCK; fast 18 / 124 / 187 (at = 1 18 / 127 / 188: the
    allocator is in B1 on fast), +35k / +35k / +64k, 0.7 / 1.6 / 5.4 %. A tile move against a sprite move:
    the playfield redraw (`PFV_INVAL`) was NOT separated (deferred.md item 104).
  - Acceptance line 2, the added cost per render (m1_stage1, MEASURED means; m3s4m_note.md section 5). MATCH:
    the list's copper time (+3 / +4 %); chip's D6 + masks + conversion, +2,444 CCK against EST. ~3k (-19 %).
    OPEN: fast's D6 + masks + conversion, +2,271 CCK against EST. ~1.5k (+51 %), explained by inference only
    (the estimate was for the comparison alone; `ARC_PALETTE` is chip RAM on both profiles); the split was NOT
    measured (the lead's call: deferred, item 91).
  - In no estimate of sections 4-5 (item 108): `r_alloc` on chip, +3,770 CCK per render (m1; on fast it is in
    B1 since S1), and the redraws after moves, pf_prepare +1,474 / +1,897 / +6,990 CCK on chip (m1 / m2_long /
    duo1; fast +15 / 0 / +3).
  - Bench changes: `bench.py build --define NAME=VALUE`; src/bench/bench.s `BN_NOIK=1` (no record 3) and
    `BN_DATA2=1` (a second report buffer for runs 3-4). The chip bench needs both at = 0: its resident part
    was 1,096 b over and its report passed `rpt_c`'s cut (12,969 of 12,271 characters, item 76). Without the
    switches the = 1 disks are byte-identical to B1's (`--build-id 732588`). Described in bench.md 6.1, 9.13.
  - The two splits, MEASURED after M3's closing (2026-12-01, m3s4c; build/perf/i4s3/m3s4c_note.md; PUAE):
    - A tile move (`PFV_INVAL`: an FG / BG palette's bank move; item 104), from the saved = 0 traces: 4 / 14 / 26
      events on chip, 4 / 14 / 28 on fast (m1 / m2_long / duo1), each two renders (the recomposed buffer, then the
      other buffer's full copy), every one also with `SV_FULL`. One tile move costs +351k / +405k / +398k front-end
      CCK over the median render on chip (pf_prepare alone +365k / +388k / +364k), +139k / +154k / +184k on fast;
      a render with `SV_FULL` only +19.8k / +41.7k / +64.9k on chip, +7.1k / +22.7k / +50.0k on fast. Shares of the
      window's front-end CCK: tile moves 1.45 / 1.85 / 3.99 % (chip), 0.66 / 0.82 / 2.31 % (fast); `SV_FULL` only
      0.18 / 1.18 / 3.22 % and 0.08 / 0.83 / 3.07 %. The `SV_FULL` figures above (+93k ... +106k) are the two
      classes mixed. For Q6: these shares bound what bank-keyed diffs could save; left for M7.
    - Acceptance line 2 (item 91), by stamps inside `r_pal` (m1_stage1, mean CCK per render, the stamps' own cost
      taken off): chip compare 2,009, masks / holders 412, conversion 21, copy update 0.4 (sum 2,443 of +2,444),
      link 94; fast 1,949 / 307 / 9 / 0.3 (2,266 of +2,271), link 46. Fast's +766 over EST. ~1.5k is the compare
      loop (+449) and the holder loop (+307, in no estimate). The compare costs the same on chip and fast (5.2 /
      5.1 CCK per long; the estimate assumed 7.8 / 3.9): it is CPU-bound, and `ARC_PALETTE` being chip RAM
      explains only a small part (EST. ~0.2k). On chip the compare is 1k under its estimate, which hides the
      unestimated 412 + 21. So line 2's difference is explained.
  - Next: the author's decision on S5; both hardware sessions below are done (TF1260, stock A1200; 2026-12-01).

**S5 (only on the author's decision).** P2 with a sticky pen-union test (modelled in
`m3_palsim.py` first), or the S6a plane switch for the stock version.
- HELD (the author, 2026-12-01, after both hardware sessions; 9.2): not built in M3; M3 is closed with S1-S4.

**Hardware runs (bench disk and playable disk).**
- TF1260 first: colours right from the top line (no load visible in the display), fades,
  no one-frame wrong colours at bank moves (2P stage 1, many sprites), `RT_LATESEEN`, render
  rate against the M2 record.
  - DONE 2026-12-01, REAL HARDWARE (the author's A1200 + TF1260, 68060; rec/hw/2026-12-01a, b; bench.md 9.13).
    Renders/s, runs 1-4: BF1 (= 1) 25.05 / 25.03 / 16.46 / 16.44, BF0 (= 0) 24.91 / 24.84 / 16.28 / 16.34; = 0
    against = 1 -0.6 / -0.8 / -1.1 / -0.6 %; `RT_LATESEEN` (late swaps) 0 in all 8 runs. Against the M2 record
    F6: BF1 -3.0 / -3.2 / -5.8 / -5.9 %, BF0 -3.5 / -4.0 / -6.9 / -6.5 %; BF1 under F6 is S1's allocator cost
    on fast (the lead's attribution, not measured apart; deferred.md item 79). By eye (BF0's 2P runs; the
    playable PF0 and PF1, played by the author): "no colour-related issues" (top lines, fades, bank moves).
- Then the stock A1200: the same, plus the render-rate cost of tracking and loads in chip RAM
  and the full load's margin.
  - DONE 2026-12-01, REAL HARDWARE (the author's A1200, the board out: 68EC020, 2 MB chip; rec/hw/2026-12-01c,
    d; bench.md 9.13). Renders/s, runs 1-4: BC1 (= 1) 11.66 / 11.57 / 6.31 / 6.32, BC0 (= 0) 10.69 / 10.65 /
    5.89 / 5.88; = 0 against = 1 -8.3 / -7.9 / -6.7 / -7.1 % (PUAE -6.2 / -6.2 / -9.7 / -9.3 %); late swaps 0
    in all 8 runs. Against the M2 record C6: BC1 -0.4 / -0.7 / -2.5 / -1.4 % (S3's placement: the lead's
    attribution, not measured apart; deferred.md item 90), BC0 -8.7 / -8.6 / -9.0 / -8.4 %. BC0's file is whole
    (16,527 bytes, `BN_DATA2`). Playable PC0, PC1, played by the author: "no issues to report".

## 9. Open questions for the author

- Q1 Overflow: fewest uses gives way, drawn in the nearest bank (D2, proposed) or not drawn?
- Q2 P2 with a sticky pen-union test as S5, after M3's base, or never?
- Q3 Palette lists: S2/S3 slack (to check), cut chain buffers, or another region? Answered (9.1;
  S2's answer superseded in S3: the end of OCACHE, decision 8).
- Q4 Tracking: comparison now, hook at $004DD4 later? Which source holds the shown colours
  (`ARC_PALETTE` or the $1C4000 shadow)? Answered (9.1; the source in S3: `ARC_PALETTE`, decision 7).
- Q5 Plane count per version: 8 on both (proposed), or S6a on the stock A1200 (in M3 or M7)?
- Q6 Moves: accept the full playfield redraw and `SV_FULL`, or key the clean diff by bank and
  match sprites on bank (only if S4 finds a move too costly)?
- Q7 Census gaps (p3c): the ending, duo1 stages 2-6, a worst gameplay frame without fades, S6
  fitted per screen section. Code-map gaps (p3m): the 1P blit phase, S2/S3 chip slack,
  $004DD4's instructions. Each note needs 2 more requests.

### 9.1 Decisions (the author, 2026-11-28)

The author accepted the proposals:
- Q1: the overflow palettes (fewest uses) are drawn in the bank of the nearest on-screen palette (D2).
- Q2: P2 with a sticky pen-union test (S5) only after M3's base, and only if the overflow is visible.
- Q3: S1 measures the S2/S3 chip-RAM slack first, then places the palette lists.
  Moved to S2 (2026-11-29): S1 loads no colours (deferred.md item 82).
  Decided (the user, 2026-11-29, m3s2l_note.md Decisions): COPPER grows by 4 KB by moving RSTATE
  (chip-required 728 -> 732 KB, the chain buffers stay whole); separate per-slot lists, not inline loads.
  SUPERSEDED in S3 (2026-12-01, decision 8, build/perf/i4s3/m3s3_decisions.md): the RSTATE move is VOID (no
  CPU region has 4 KB for RSTATE, m3s3f MEASURED); the lists are carved from the end of OCACHE, chip-required
  stays 728 KB (section 4.2); the placement's cost was accepted by the user (decision 9).
- Q4: compare the palette shadow per render now (D6); S1 settles which source holds the shown
  colours (`ARC_PALETTE` or the $1C4000 shadow); the $004DD4 hook later.
  Answered in S3 (the user's rule, decision 7 = deferred.md item 88 A): the source is `ARC_PALETTE` read at
  the snapshot, not the shadow; D6 compares `ARC_PALETTE` with its copy of the previous snapshot (section 5).
- Q5: 8 planes on both versions in M3 (D8).
- Q6: a bank move takes the full playfield redraw and `SV_FULL`; bank-keyed diffs only if S4
  measures a move as too costly.
- Q7: the census and code-map gaps (p3c, p3m: about 2 requests each) go into S1's brief.

### 9.2 Decisions (the author, 2026-12-01, after S4 and both hardware sessions)

- S5 is held: "let's hold it for now". Neither option is built in M3, and M3 is closed with S1-S4.
  - P2 (bank sharing with a sticky pen-union test): 9.1's condition, "only if the overflow is visible", is not
    met: the author saw no colour issue on either machine (bench.md 9.13), and the overflow MEASURED in play is
    0.042-0.058 % of the compared pixels (duo1_stage1; deferred.md item 98). The sticky variant is still NOT
    modelled. The overflow is most frequent in the later stages (section 1.1's census), which are not playable
    before M6: a point to look again.
  - S6a (6 planes on the stock version): not in M3 (Q5 stands: 8 planes on both versions). Its sure gain, 2-3 %
    of a 2P render (section 7), is below the cost of the real colours on the real stock A1200 (-6.7 to -8.3 %
    renders per second, bench.md 9.13).
- The stock A1200's bar (STATUS.md, "Target directions"): at least 11 renders per second with two players;
  unless M7's performance work reaches it, 1 MB of fast RAM is likely to become a requirement. S5's options may
  be taken up as part of M7 (the author wrote "S3"; read as S5, the subject of the exchange).
- Left open at the closing, none blocking (the lead's list; no verdict was given on them): the cost of
  `M3_DEBUGPAL` = 0 (deferred.md item 79), the checker's palette state by the slot's tag (section 6), the full2
  run (item 80). The two cost splits not measured in S4 (items 91, 104) were measured after the closing, on the
  author's word (m3s4c; section 8, S4 outcome).
