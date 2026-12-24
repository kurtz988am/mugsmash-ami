# Performance item 4, steps 1 and 2: load-time relocation (the fast-RAM profile)

Item 4 of the performance work ([STATUS.md](STATUS.md), "Before M3") is the fast-RAM version, a build
profile: `m2.py --profile fast`. Step 1 (commit f2fa250, 2026-11-22) moves the resident HAL and renderer
code and three CPU-only data regions of the renderer to fast RAM at boot, when the machine has some.
Step 2 (commit a7be0db, 2026-11-23) adds the game's work RAM with its stack, and the game's sprite buffer
(section 8). The default stays the chip-only build. Both steps are measured and accepted (emulated).
Sections 1 to 7 are about step 1, with corrections of 2026-11-23. Section 9 (item 24, 2026-11-23)
moves the block into memory that exec allocates.

All figures are emulated (PUAE, PAL). `a1200f` is the emulated A1200 with fast RAM
($00200020-$00A00000), `a1200` the one without. Three figures in a row are 1P / late in stage 1 / 2P
(timing windows of m1_stage1, m2_stage1_long and duo1_stage1); other terms: [perf3.md](perf3.md).
Design background: [m2-design.md](m2-design.md) section 15. Boot and status block: [hal.md](hal.md) 10.5.

## 1. Summary

| Timing builds | Chip (`build/perf/fx`) | Fast, four regions (`build/perf/i4s1/ph9`) | Change (%) |
|---|---:|---:|---:|
| renders per second | 13.450 / 11.996 / 7.639 | 16.953 / 15.016 / 9.884 | +26.0 / +25.2 / +29.4 |
| RL_FECCK, mean (CCK) | 102,764 / 120,354 / 193,447 | 68,180 / 79,971 / 124,702 | -33.7 / -33.6 / -35.5 |
| blitter phase per render (CCK) | 119,458 / 119,072 / 158,278 | 115,584 / 116,905 / 155,396 | -3.2 / -1.8 / -1.8 |

The acceptance passes in both profiles (section 6); chip builds are unchanged. The premise's gain for the
HAL alone is withdrawn (section 2). Not run on real hardware; open points in sections 7, 8.5 and 9.4.

## 2. The premise check: withdrawn, the gap is closed

Before the step, a spike (`build/perf/i4w/premise`) reported +19.1 / +22.2 / +32.7 % renders per second
with the HAL alone in fast RAM. Measured here (noyield, trace runs in sync) the HAL alone gives +14.9 %
in 1P (15.455) and +17.7 % in 2P (8.991); late in stage 1 was measured with all four regions only.

- **The spike draws other content.** At equal tags `npieces` of its fast build differs from its own chip
  control and from `i3s1b` at 370 of 370 tags in 2P and 148 of 341 in 1P; `fx` and the 20 other chip
  report directories that share tags with it, that control included, agree at all of them. In 2P the
  spike draws about 20 pieces fewer per render; in 1P 1.8 more, with fewer blit blocks. Only `npieces`
  is content evidence (block counts and blitter time vary between correct builds too).
- **This build draws the chip build's content**: `npieces` differs at no common tag, with the HAL alone
  (331 tags in 2P, 337 in 1P) and with all four regions (358, 361 and 1,054 tags in the three scenarios).
- **The gap is closed (2026-11-22, `build/perf/i4s2/facts2.md` section 1).** The spike's copy read six
  PC-relative references to targets outside the resident region at wrong addresses (chip address +
  $300000): in `hal.s` `cmp.w MKB+SM_UPMAX,d0` and `lea ARC_PALETTE,a0`, in `spr.s` `lea MAP_TINDEX`
  (three times) and `move.l MAP_TINDEX+SG_OPL,a3`. With all six corrected (a scratch copy of 21d1e1d),
  `npieces` equals the control's at every common tag but tag 0 (taken as a sampling artefact, not proved
  row by row) and the HAL alone gives 15.511 / 13.870 / 9.028 renders per second: +15.3 / +15.4 / +17.7 %
  over `i3s1b`. Step 1's HAL alone: +14.9 % / not measured / +17.7 % over `fx`. The two baselines are
  different commits: compare the percentages only.
- The spike's +19.1 / +22.2 / +32.7 % is withdrawn. Open: which of the six references made it draw other
  content (all were corrected at once); the cost of the PC-relative forms this build loses (section 4) is
  not measured.
- The planning stack is in R_VARS (`R_STACK_TOP`, `src/hal/r_main.s` line 248), not in the resident region:
  with the HAL alone it stays in chip RAM.

## 3. What moves and what stays

Step 1's fast block is $16000 bytes (step 2: $2A000, section 8.1) at a 4 KB boundary of the first usable
fast range (since item 24: inside exec's allocation, section 9); each region keeps its offset within a 4 KB page. "Fields" are the 32-bit addresses the boot
relocates (time_m1_stage1). The last column is the HAL plus that region, 1P / 2P (chip 13.450 / 7.639).

| Region | Offset in block | Bytes | Fields | Renders per second |
|---|---|---:|---:|---|
| HAL (resident code and data from `LOADADDR`) | +$800 | by build | 189 | 15.455 / 8.991 |
| PFDATA | +$10000 | 20,480 | 7 | 15.635 / 9.083 |
| R_VARS (holds the planning stack) | +$15200 | 1,536 | 14 | 16.768 / 9.815 |
| TINDEX | +$15C00 | 1,024 | 15 | 15.599 / 9.025 |
| all four (step 1's default) | | | | 16.953 / 9.884 |

This default was the best of the measured sets in 1P and 2P; no region makes either slower.

Left in chip RAM: R_EXPORT, R_LOG and R_STATS (the harness reads them at chip addresses), R_SNAP (128
bytes), PIECES and VSHADOW (the checkers), BLANK (the store directory and a blob destination hold its
address as a number) and all DMA regions. Step 1 moves nothing else.

## 4. How it works

**Build** (`tools/build/m2.py`, `FASTPROF` = 1):
- Assemblies A and B use shifted copies of `m2map.i` (`fast_map`). The moved symbols are far away in
  both, because vasm turns an absolute reference within 32 KB into a PC-relative one (only `-no-opt` was
  found to stop it), so a reference such as `lea ARC_PALETTE` is abs.L in a fast build.
- `fast_link` compares A and B: a 32-bit field whose difference is a class's constant is put back at its
  chip address (the payload also runs in place) and listed. B has 16 extra bytes at `hal_resident_end`;
  the four blob pointers into the tail are rebased, not relocated. Any other difference is a BuildError.
- The table `fast_reloc` (last before `hal_resident_end`) lists the fields per class (format: hal.md
  10.5): 442-478 of 640 bytes used.
- Chip builds assemble none of it: time_m1_stage1 and trace_duo1_stage1 are byte-identical to
  `build/perf/fx` (ADF and payload). Fast build JSON has `profile` and `fast`; its symbols are chip
  addresses, while `payload.lst` holds A's shifted ones.

**Boot** ([hal.md](hal.md) 10.4, 10.5): since item 24 (section 9) the bootblock of a fast build allocates the
block's room from exec (`AllocMem`, `MEMF_FAST`) and leaves the address at $000168. `fast_boot` (68020 or
better) puts the block at that address rounded up to 4 KB, if it fits inside the allocation and the allocation
lies inside one usable fast range (lower bound >= $200000, not in $C00000-$DFFFFF); it copies and relocates the
resident part, writes the stubs in chip RAM (`LOADADDR`+12 and the seven mark slots, all eight distinct patch
values in the HAL region), sets `ST_FBASE` (+$14; 0 = in place) and returns in the copy. Otherwise it runs in
place. Data caches unchanged. (Steps 1 and 2 put the block at the bottom of the first usable range.)

## 5. Tools and commands

`m2run.py`, `m2phases.py`, `m2accept.py`, `m2play.py` and `m2playx.py` take `--profile fast` (last, in
`m2playx.py`). `m2run.py` then uses model a1200f and exits 1 when the run did not relocate.

```sh
PY=tools/.venv/bin/python
$PY tools/build/m2.py ... --profile fast [--fast-regions HAL,R_VARS]   # HAL always in; default six (section 8)
$PY tools/build/m2phases.py run --profile fast --out NEWDIR            # also takes --fast-regions
$PY tools/verify/m2accept.py --profile fast --seed 1 --ref-cache build/accept/refcache --out NEWDIR
$PY tools/build/m2.py ... --profile fast --debug-halt --define M2_STRIPE=1 --define FAST_POISON=15
```

`FAST_POISON` overwrites the chip copies with $4AFC, by mask: 1 HAL, 2 PFDATA, 4 TINDEX, 8 R_VARS after
`r_init`, 16 R_VARS at boot (15 = all four). 16 destroys part of a packed blob, so it fails by design. The
work RAM and the sprite buffer have their own poison (section 8.2).
`FAST_POISON_CTL` = 1 fills fast RAM above the block instead, as a timing control.

## 6. Measurement and acceptance

- **m2phases**, nine builds: `build/perf/i4s1/cmp_ph9.md`.
- **Poison**, exact builds with debug halt, all four regions: 1P lockstep 16 of 16, renderer-exact 12 of
  12; 2P (duo1, 14,210 frames) 24 of 24 and 20 of 20 (4 not checkable). In 1P the final dump still holds
  the poison in all moved regions (HAL up to the build's resident end): nothing wrote a stale copy.
- **Acceptance** (seed 1): `build/accept/i4s1fast` and `i4s1chip` both pass: exit 0, 86 jobs, 20 controls,
  328 conditions each. Every m2run run of the fast one relocated. Of `build/accept/fx` (a seed 2 run) only
  the 18 ADF hashes were compared. The fast one ran the exact build of m1_stage1 on four CPU models (68030,
  68040, 68060, EC060): lockstep 16 of 16, renderer-exact 12 of 12 each.
- **Game over frames** of the playable builds (the frame of `play_new`): chip 10,575 (`fx`, `i4s1chip`), fast
  11,375; not explained (other scheduling).
- **Longer probe play:** 12,000 frames (was 11,000; `PLAY` in `m2accept.py`). Fast: `play_new` passes, the
  control `play_ctl` fails as it must (`RT_DECMISS` = 12,953; 2,203 scanned frames with missing tiles).
  The chip acceptance passes with it too.
- **Planted faults**, caught frames, fast / chip, of 26 (duo1_stage1), 28 (m2_attract_pics) and 31
  (m2_stage1_long) checked. A faster build shows other frames. Thinnest (fast): 8 of 26, 8 of 28 twice,
  10 of 31. `fx` is a seed 2 run (other dump points), so its counts are left out.

| Planted fault | duo1_stage1 | m2_attract_pics | m2_stage1_long |
|---|---|---|---|
| `vref_eq_tag` | 8 / 8 | 8 / 13 | 10 / 9 |
| `list_from_v` | 16 / 16 | 8 / 7 | 17 / 17 |
| `vref_minus1` | 22 / 21 | 12 / 14 | 25 / 26 |
| `fgy_plus1` | 22 / 22 | 19 / 20 | 30 / 30 |
| `bgx_plus1` | 26 / 26 | 23 / 24 | 31 / 31 |

- **Costs:** about 860 bytes of resident room (free, fast / chip: time_m1_stage1 8,216 / 9,072, long
  26,432 / 27,300, duo1 26,420 / 27,288); payload +8,652 in time_m1_stage1, +904-908 in duo1 and long.
- Playable SHA-1: chip c95723bc66df..., fast cfae819c0757....

At the same dump points (the fast and the chip run) the thinnest planted fault catches 8 of 26-28 frames in
the fast run and 7 in the chip run; no control is blind.

## 7. Open and not verified

- Which of the six references made the spike draw other content; the cost of the lost PC-relative forms
  (section 2).
- The four regions moved in one step, not the HAL first. Poisoned runs: all four (1P, 2P) and HAL + PFDATA
  + TINDEX (1P). They cover 16 (1P) and 24 (2P) comparison points, not the HAL's first 64 bytes. Not
  poisoned: m2_stage1_long, the attract and demo scenes, the yield variants.
- The 030 model's fast RAM is in the 24-bit range, so there is no 32-bit case on it. (Corrected: the 030,
  040, 060 and EC060 models were full acceptance models, section 6, not boot runs only.)
- The data cache stays off. The bottom of fast RAM was taken as dead: an MMU table that an accelerator's ROM
  keeps there would have been overwritten (not tested). Since item 24 (section 9) the block is exec's
  allocation, not the bottom of a range. Proved (emulated): the HAL takes the base from the allocation (a
  forced base $300000 gives `ST_FBASE` $300800), and forced bases that no recorded range holds run in place.
  Not proved: that those runs leave fast RAM untouched (it was not read back; that rests on `ST_FBASE` 0), and
  that an accelerator's ROM keeps its MMU table out of the memory exec allocates (no hardware run).
- The tightest 1P trace build (suspended planning) was not built fast: about 7,400 bytes free (est.).
- `FAST_POISON_CTL` writes above the block without a room check (diagnostic builds only).
- Harness reads of the moved regions: checked by grep only, not for bgcheck, sprtest, blittest, MAME Lua.

## 8. Step 2: work RAM, stack and sprite buffer

Committed as a7be0db (base f2fa250). Emulated, as above. `ph9` is step 1's measurement
(`build/perf/i4s1/ph9`), `fx` the chip build (`build/perf/fx`).

### 8.1 Layout

| Region | Offset in block | Bytes |
|---|---|---:|
| step 1's four (section 3) | as before | as before |
| WRAM: the game's work RAM with its stack | +$16000 | 65,536 |
| SPRBUF: the game's sprite buffer | +$26000 | 16,384 |

One block of $2A000 bytes (`FAST_BLOCK`), one base, the one `fast_boot` picks. `--fast-regions` takes all six
regions by default; step 1's set is `HAL,PFDATA,R_VARS,TINDEX`.

- **Image fields:** the image on disk stays the chip image. At boot, after the unpacking and before the image
  runs, `fast_image` relocates the 132 fields of the image that name the two regions: 128 work-RAM fields
  from the tracked list `tools/build/fast_wram.tsv`, and the 4 `sprbuf` patches. The list holds no values; the
  build checks their range and the CRC of all of them against the image.
- **HAL and renderer fields** of the two regions are found by the double assembly (section 4).
- The game's image, its other data and all DMA regions stay in chip RAM.

### 8.2 Lockstep, mirror, poison

The harness reads chip RAM only. The status fields are in [hal.md](hal.md) 10.5.

- **Replay hash:** in fast builds the HAL maps register values of the moved ranges back to chip addresses.
- **Mirror:** at each harness halt `fast_mirror` copies the two regions to their chip addresses. It is in every
  fast build that moves a game region, not only in debug-halt builds: m2phases' builds also halt, and its
  sync test would stay blind without it.
- **Poison and write check** (debug-halt builds): the old chip locations hold $4AFC. At each halt, before the
  mirror, the HAL counts the longs that no longer do (`ST_FC_HITS`, the first address in `ST_FC_FIRST`);
  after the halt it poisons them again. The magic is 'FCK1' there, 'FCMR' in builds that only mirror.
- **Two-stage halt:** `ST_HALTED` is 2 while the HAL mirrors (about 3 frames), then 1. `m2run.py` takes the
  screenshot and the frame at the first 2; before that m2check lost 2 of 12 frames.
- **Compare rule** (`m1_lockstep.py`, `m2run.py lockstep`): a differing long is accepted only where it is a
  relocated pointer; the deltas are the JSON offsets plus the dump's `ST_FBASE`. A relocated dump without a
  build JSON or a valid mirror is an error.
- **Rule added:** a missed init pointer is byte-equal to MAME's, so the compare rule cannot see it. `m2run.py
  lockstep` fails when an aligned long holds a value in $1C0000-$1CFFFF, equal to MAME's, in at least 3 dumps
  and in more than half of them.
- **ST_FPEEK:** the first fast acceptance failed ("game never started"): `m2play.py` read the players byte at
  its chip address ($1C01A9). The HAL now copies it and the BG scroll X to the status block at each VBL
  (+$FA8, 'PEEK'); `m2play.game_peek` and `m2playx.py` read it there. Verified by the full acceptance, not by a
  separate test. The tick ring of fast builds has 234 records (235 before `ST_FPEEK`, 236 in chip builds).

### 8.3 Figures

Timing builds, 1P / late in stage 1 / 2P, measured on the committed tree (`build/perf/i4s2/c/ph2`).

| | Step 1 (`ph9`) | Step 2 | Change over `ph9` (%) |
|---|---:|---:|---:|
| renders per second | 16.953 / 15.016 / 9.884 | 18.880 / 16.512 / 11.186 | +11.4 / +10.0 / +13.2 |
| RL_FECCK, mean (CCK) | 68,180 / 79,971 / 124,702 | 65,018 / 76,549 / 117,716 | -4.6 / -4.3 / -5.6 |
| blitter phase per render (CCK) | 115,584 / 116,905 / 155,396 | 114,764 / 118,891 / 158,717 | -0.7 / +1.7 / +2.1 |

Against the chip build `fx` the renders per second are +40.4 / +37.6 / +46.4 %. All six trace runs are in
sync. The timing runs of the final acceptance (`build/accept/i4s2fast2`) give the same three rates. The
premise check, with both regions at fixed addresses, gave 18.868 / 16.502 / 11.123 (`build/perf/i4s2/facts2.md`
section 2). An earlier m2phases run (before `ST_FPEEK`) is superseded. Halted frames count in the window, so
the rates read at most about 0.1 % low.

### 8.4 Acceptance

Seed 1, `build/accept/i4s2fast2` and `i4s2chip2`, on the final tree; the first runs (`i4s2fast`, `i4s2chip`) are
superseded.

- Both pass: 86 jobs, 20 controls, 328 conditions each. Chip: 70 of 70 ADFs (same relative path) are
  byte-identical to `i4s1chip` and to `fx`.
- Replay: `irq_fail` 0 in all runs. Lockstep through the mirror: 1P 16 of 16 and 2P 24 of 24 dumps (six strict
  regions), `ST_FC_HITS` 0. exact_duo1_stage1: 26 of 26 renderer-exact. cpu_a1200_030, _040, _060: 12 of 12.
- **Planted faults** (15, seed 1): the thinnest catches 8 frames in the fast run (duo1_stage1 `vref_eq_tag`)
  and 7 in the chip run (m2_attract_pics `list_from_v`), as in step 1. In the fast run 7 of 15 changed by 1 to
  4 frames (m2_stage1_long `fgy_plus1` 30 -> 27, m2_attract_pics `bgx_plus1` 23 -> 27, ...).
- **Game over frames** of the playable builds: fast 10,000 (step 1: 11,375), chip 10,575; not explained (other
  scheduling).
- **Planted errors in the dumps:** a flipped byte and a pointer + 2 are reported. **Dropped fields** (`m2.py
  --fast-drop`): sprbuf $4184 is caught (13 of 16 dumps), work RAM $2990 (12 of 16) and $1EA38 (by the added
  rule only); $1FAC, $27FE and $4A8C are not caught (8.5).
- Playable SHA-1: fast 5e400471a1cf....

### 8.5 Open and not verified

- **Sweep of all 132 relocation fields** (one `--fast-drop` per run, exact builds; m1_stage1, and duo1_stage1
  for the fields 1P missed; 200 runs, `build/perf/i4s2/sweep/summary.md`). 70 are caught: 67 in 1P (64 of 128
  work-RAM fields and 3 of the 4 `sprbuf` fields), and 3 more in 2P. $1A89C differs from VBL 12,000; $3584 and $37B4
  stop the VBL counter near VBL 12,850, so the run ends with 23 of 24 dumps (all equal). The lockstep's exit code
  stays 0 there; `m2accept.py` requires the requested number of dumps, so it would catch them.
  62 are not caught: 61 work-RAM fields and the `sprbuf` field $279E. By kind, 53 of the 62 are `#imm` fields
  whose kind is "ambiguous" in `fast_wram.tsv` (73 such fields; 20 caught); the other 9: 5 of 8 abs.L, 2 of 12
  other `#imm`, 1 of 34 `init:ptr`, 1 of 4 `sprbuf`.
- **Code coverage of the 62** (2026-11-23, `build/perf/i4s2/cov`: `cov.py`, `cov.lua`, `runs/<scenario>/cov.tsv`,
  `summary62.json`): MAME with the debugger core, m1_stage1 (4,402 frames) and duo1_stage1 (13,002) with the
  scenario driver; per field a one-shot breakpoint at the instruction and a read tap on its words (for the
  `init:ptr` fields: data reads by other code). Controls: all 33 caught code fields and 34 `init:ptr` fields
  show fetches or reads; 27 of the 33 hit their breakpoint, 6 did not (sites $11A, $2966, $297A, $2B3A, $3ADE,
  $4D2A; cause not determined). So a field counts as not run only with no breakpoint hit and no fetch of its
  last word (beyond the 68000's prefetch). Breakpoints at 3 operand words in mid-instruction: 0 hits.
  - **53 never ran** in either recording (48 of the ambiguous `#imm` fields above, and the 5 abs.L): the sweep
    could not catch them.
  - **9 ran, and their drop showed no effect at the dumps:** $27FE and $2816 (`#imm` address, ambiguous; 1P
    and 2P), $4A50 and $4A8C (`#imm` address; 2P), $1B6B0, $1B6C4 and $1B744 (`#imm` address, ambiguous; 2P),
    $1E82E (`init:ptr`; 1P and 2P), $279E (`sprbuf` patch; 1P and 2P). Why there is no effect: not determined.
  - Not covered: other scenarios (attract, demo, m2_stage1_long, later stages); whether the 53 run elsewhere
    in the game.
- A sweep of the 132 drops says nothing about a field missing from the list.
- Lockstep-tested bases: block $201000 (`ST_FBASE` $201800) in step 2; since item 24 block $20E000 and
  $4000E000 too (section 9: the implementer's exact m1_stage1 on a1200f, and the acceptance). No other base.
- The playable fast build was played by the harness only. Not run on real hardware.
- The implementer's own proofs and the first m2phases run predate `ST_FPEEK`; the figures of 8.3 and both
  acceptances do not.
- `m1run.py` and `pftest.py` also read `ST_HALTED` and take any non-zero value as halted (2 too); they never
  run fast builds. `m2test.py`, `pftest.py` and `sprtest.py` still read the old chip addresses (chip profile).
- The bottom of fast RAM is no longer taken as dead: item 24 (section 9).

## 9. Item 24: the fast block from exec's AllocMem

Deferred item 24 ([STATUS.md](STATUS.md)): steps 1 and 2 put the block at the bottom of the first usable fast
range and took that memory as dead (section 7). Since 2026-11-23 the block lies in memory that exec allocates.
Emulated only (PUAE, KS 3.1 models), on the tree of b1035de. Notes: `build/perf/i4s2/i24/note.md`.

### 9.1 What changed

- **Bootblock** (`src/boot/boot.s`, [hal.md](hal.md) 10.4): a new assembly define `FAST_ALLOC` (bytes; fast
  profile only, `m2.py` passes it). Before `Disable()` the bootblock calls `AllocMem(FAST_ALLOC, MEMF_FAST)` and
  leaves the result at `BOOT_FBASE` = $000168, after exec's memory list (`BOOT_MEML`, $000100-$000167); 0 = the
  allocation failed or there is no fast RAM. The code ends with 'MUGF' and the size: `m2.py` checks that the
  boot source has the code and refuses a fast build with an older one (for example `--boot git:b1035de`).
- **Build** (`tools/build/m2.py`): `FAST_ALLOC` = `FAST_BLOCK` + $1000, the only copy of the size; the build
  JSON of fast builds has `fast.boot_alloc`.
- **HAL** (`src/hal/hal.s` `fast_boot`, [hal.md](hal.md) 10.5): the block is the allocation rounded up to 4 KB.
  `FAST_BLOCK` must fit inside the allocation, and the allocation must lie inside one recorded fast range
  (`ST_FMEM_R`; lower bound >= $200000, not in $C00000-$DFFFFF), on a 68020 or better; otherwise the build runs
  in place (`ST_FBASE` 0). There is no fallback to a range's bottom. The comments of `ST_FC` and `ST_FPEEK` are
  corrected.
- **Room:** the bootblock uses 450 of 1,024 bytes in fast builds (chip builds: 424); the HAL region has 7,676
  bytes free in the fast build (was 7,700).
- **Bases** (`ST_FBASE`; the block is $800 below): a1200f and the 030 model $0020E800 (block $0020E000); the
  040, 060 and EC060 models $4000E800 (block $4000E000). Steps 1 and 2: $00201800 and $40001800. a1200 (no
  fast RAM): `AllocMem` returns 0, in place.

### 9.2 Proofs (emulated)

- Chip builds: `boot.bin` is identical to HEAD's (also with `-DSPLIT_READ`). The acceptance's 70 chip ADFs are
  byte-identical to `i4s2chip2` by relative path (70 compared, 0 differing, 0 missing). The file
  `build/perf/i4s2/i24/logs/adfcmp.txt` matched by basename and is not valid; the by-path comparison is.
- time_m1_stage1 on a1200f, the 040 model and a1200: exit 0, the ticks at the dumps equal the chip reference.
  The 030, 060 and EC060 models run to VBL 200. Exact m1_stage1 on a1200f: lockstep 16 of 16 equal, 0 poison
  hits.
- Forced bases on a1200f (patched copies of the boot source): 0, $F00000 (outside every range), $9F0000 (the
  allocation ends past the range) and $200000 (below the range's lower bound): `ST_FBASE` 0, in place, VBL 207,
  no crash. `m2run.py`'s fast check then exits 1 by design: it requires relocation on a model with fast RAM.
  Positive control: base $300000 gives `ST_FBASE` $300800, so the HAL takes the allocation, not a range's
  bottom. Fast RAM was not read back: that the forced runs leave it untouched rests on `ST_FBASE` 0.

### 9.3 Acceptance and figures

- Seed 1, `build/accept/i24fast` and `i24chip`: both pass, 86 jobs, 20 controls, 328 conditions each.
- **Planted faults** (frames to the catch): the chip run is identical to `i4s2chip2` on all 18 (thinnest 7,
  m2_attract_pics `list_from_v`). The fast run's thinnest is 7 (m2_attract_pics `list_from_v`, was 8). Changes
  against `i4s2fast2`: m2_attract_pics `bgx_plus1` 27 -> 25, `fgy_plus1` 19 -> 21, `list_from_v` 8 -> 7,
  `vref_eq_tag` 10 -> 13, `vref_minus1` 12 -> 14; m2_stage1_long `vref_eq_tag` 9 -> 10; duo1_stage1 unchanged
  (`vref_eq_tag` 8). Cause: other render timing at the new base, as expected at every speed change.
- **Phases** (`m2phases.py`, fast, against the control `c/ph2`: the same tree but the base, with the figures of
  8.3; `build/perf/i4s2/i24/cmp_ph2.md`): renders per second 18.880 -> 18.825 (-0.3 %) in m1_stage1, 16.512 ->
  16.481 (-0.2 %) in m2_stage1_long, 11.186 -> 11.145 (-0.4 %) in duo1_stage1. Not explained (another base:
  cache or page placement, or the model's noise).

### 9.4 Open and not verified

- Emulated on KS 3.1 models, and since 2026-11-23 on one real machine: **the real-hardware run is done.** The
  TF1260 (68060, 128 MB fast RAM, Kickstart 40.68) ran four fast sessions (the fast disk of build 282859 and
  the three of build 965734): block $08017000, `ST_FBASE` $08017800 in every run, every run correct (4 of 4
  runs, replay sync kept, image unchanged; [bench.md](bench.md) 9.3, section 10 below). duo1_stage1 and the
  other scenarios only through the acceptance (on hardware: the benchmark's m1 and duo1 runs). Not run: slow
  RAM, several fast headers, an `AllocMem` that fails on a machine with fast RAM.
- A failing `AllocMem` or an unusable block runs in place silently (no message), even when another range would
  fit.
- Whether an accelerator's ROM keeps its MMU table out of the memory exec allocates: not checked (section 7).
  On the TF1260 the MMU was off at boot (TC $00000000; [bench.md](bench.md) 9.3).
- The a500acc and a500c models could not be run in the premise check before the change
  (`build/perf/i4s2/b0/facts0b.md`; exit 1, cause not determined; they are not fast-profile targets). The
  premise runs were capped at 1,500 frames, and 4 models had not reached game ticks; the implementer's runs
  (9.2) are the evidence that the build runs.
- The phases' -0.2 to -0.4 % (9.3): not explained.

## 10. Cache variants (FAST_CACHE) and the 68060 hardware results

Commit 475f2e5 (2026-11-23), and the first real-hardware runs of the fast profile (2026-11-23, the author's
A1200 with the TF1260). [bench.md](bench.md) 9.3 has the files, the machines and the register values; the
lead's summary of the results files is `build/bench/i2/facts_hw.md`.

### 10.1 What was built

- `FAST_CACHE` 0, 1 or 2 (`m2.py --fast-cache`, `bench.py build --fast-cache`; fast profile only). 0 is
  byte-identical to the build before; it was the default until item 35 made it 2 (10.5). With 1 or 2, `hal.s` calls `fast_cwin` before `cpu_setup`: 1 = ITT1
  over the block's 16 MB and `CPUF_FASTEXEC` (an instruction-cache window over the fast block); 2 = also
  `CPUF_DCACHE` (DTT1 copyback, CACR EDC, the 060's store buffer). No effect in place, on a 68020 or 68030,
  below $01000000, or when the block crosses a 16 MB boundary. Code written after `cpu_setup` goes through
  `cpu_flush` (`CPUSHA BC`). Details: [hal.md](hal.md) 10.5.
- A register report on the benchmark disk (BENCH builds only; `bench_cpuregs` after `cpu_setup`): the cache and
  MMU registers at boot and after the HAL ([bench.md](bench.md) 1.2).
- Four benchmark disks of build 965734 in `build/bench/i2/`: the chip disk and the fast disks c0, c1 and c2
  (`FAST_CACHE` 0, 1 and 2; [bench.md](bench.md) 0).
- Emulated verification (`build/bench/i2/verify/summary.md`): reproducible disks, every run renders, the
  refusals as before; exact lockstep of `--fast-cache 2` on the 060 model (a1200_060): 16 of 16 equal. PUAE has
  a 040/060 data-cache model, but no `emu.py` model turns it on (`cpu_data_cache` is not set), so copyback
  errors cannot show in emulation. Since item 35 two models set it (10.5).

### 10.2 Figures (REAL HARDWARE)

Renders per second, runs 1-4 of the benchmark (m1_stage1 sequential and overlap, duo1_stage1 sequential and
overlap), from `build/bench/hw/2026-11-23/` (stock) and `2026-11-23b/` (c0-c2):

| Disk, machine | Run 1 | Run 2 | Run 3 | Run 4 | Logic, CCK per tick (runs 1-4) | Front end, CCK per render (runs 1-4) | Deadline hits (runs 1-4) |
|---|---|---|---|---|---|---|---|
| chip 282859, stock A1200 | 10.41 | 11.39 | 5.75 | 6.26 | 16,629 / 22,856 / 19,880 / 25,383 | 145k / 142k / 278k / 272k | 0 / 0 / 0 / 220 |
| fast c0 965734, TF1260 | 12.69 | 14.88 | 6.75 | 7.81 | 24,937 / 36,334 / 31,058 / 39,394 | 71.1k / 69.2k / 128.6k / 123.8k | 0 / 899 / 0 / 2,917 |
| fast c1 965734, TF1260 | 12.69 | 14.84 | 6.72 | 7.81 | 24,975 / 36,276 / 31,052 / 39,472 | 71.3k / 68.8k / 129.4k / 123.9k | 0 / 910 / 0 / 2,935 |
| fast c2 965734, TF1260 | 18.63 | 20.67 | 11.08 | 12.66 | 15,699 / 26,249 / 19,938 / 32,469 | 53.9k / 53.0k / 88.1k / 85.9k | 0 / 0 / 0 / 430 |

- **c0** (the fast profile as built by default) reproduces the fast disk of build 282859 within 0.6 %
  (renders). From the fast block the 060 gives 1.2-1.3x the stock A1200's renders, with 1.5-1.6x its logic CCK
  per tick.
- **c1** = c0: no measurable change.
- **c2:** renders +39 to +64 % over c0 (+47, +39, +64 and +62 % in runs 1-4), 1.8-2.0x the stock A1200; logic
  CCK per tick -37 % in run 1 (-18 to -37 % over runs 1-4); front end per render -24 % in run 1 (-23 to -32 %);
  deadline hits 0 except 430 in run 4 (c0: 899 and 2,917 in runs 2 and 4).
- **Correct:** every TF1260 run of all four sessions: 4 of 4 runs, replay sync never lost, "image unchanged"
  after every run, results checksum OK, saved; block $08017000, `ST_FBASE` $08017800. No screen corruption was
  reported. These runs are the only test of the copyback data cache so far.
- The `.cmp.*` files of `2026-11-23b` compare with PUAE's 68060 (`build/bench/i2/verify/c0_060` to `c2_060`),
  which is not cycle-exact: their real / emulated ratios mean nothing. Compare the real runs with each other.

### 10.3 Interpretation (not proven)

The lead's reading of the figures, with one correction (the HAL's ITT0, checked in `src/hal/cpu.s`):

- c1 changes nothing, probably because the fast block's code was already instruction-cachable: with the MMU off
  (TC $00000000 at boot) the default cache mode is cachable, and the HAL's TTRs never excluded $08xxxxxx (ITT0
  and DTT0 cover $00xxxxxx; ITT1 and DTT1 are 0 in c0). The data cache (c2) is what helps: the work RAM, the
  stack and the HAL's data are in the fast block.
- Even with c2 the 060 needs 15.7k CCK per logic tick (run 1), the stock A1200 16.6k, the emulated 68020 with
  fast RAM (a1200f, build 282859) 11.4k. The game's program image is in chip RAM: its data reads are never
  cached and its code is fetched from chip RAM on every instruction-cache miss; how much of the 15.7k CCK per
  tick this is: not measured (item 4 step 3's premise estimates 80-100 %, 11.1). `cpu_setup` sets ITT0 = $0000C000
  and DTT0 = $0000C040 (`CPU_TTR_CHIP_I`, `CPU_TTR_CHIP_D`): on the 040 and 060 the image's code in chip RAM is
  instruction-cachable (8 KB of instruction cache on the 060), and its data reads (the image's tables, the
  other chip regions) are never cached.
- Moving the image (item 4 step 3) is then the next lever for the logic. The blitter (about 114k CCK per render
  on both machines) caps 1P at roughly 30 renders per second (est.).

### 10.4 Open

- Done by item 35 (10.5): `FAST_CACHE` 2 is the fast profile's default, the acceptance ran with it
  (`build/accept/i35fast`, `i4s3fast`), and two emulated data-cache models exist. Still open: that their data
  cache takes effect with the MMU off (10.5).
- The interpretation of 10.3: item 4 step 3's premise (11.1) is an estimate; the TF1260 run of the step 3 disk
  is the measurement (11.8).
- The chip disk of build 965734 has not run on hardware (the stock A1200 ran 282859's).
- The screen does not show the profile or the cache variant (the results file does). `bench.py`'s default
  output is still `build/bench/i1/`, kept so that the 340715 disk is not overwritten.

### 10.5 Item 35: `FAST_CACHE` 2 as the fast default, data-cache models (2026-11-23)

Sources: `build/perf/i4s3/i35_note.md` (implementer) and the acceptance `build/accept/i35fast`. Emulated only.

- **Default.** `m2.py --fast-cache` defaults to 2 with `--profile fast` (0 with chip; 0 and 1 can still be
  chosen); `bench.py build` resolves it the same way and always passes `--fast-cache N` to `m2.py`. Every fast
  build without `--fast-cache` (`m2accept`, `m2phases` scratch copies, `bench.py`) is now `FAST_CACHE` 2.
- **Byte identity** (`build/perf/i4s3/i35/base/sha1_before.txt`, `after/sha1_after.txt`; SHA-1 prefixes): all six
  pairs equal. The old default equals `--fast-cache 0` (fast `e6a2c816`, fast bench disk `50797d65`), the old
  explicit 2 equals the new default (fast `65e48d24`, fast bench disk `074c1c12`); chip `c95723bc` and the chip
  bench disk `c2c2da3e` unchanged.
- **Data-cache models.** `emu.py` a1200_040dc and a1200_060dc are a1200_040 and a1200_060 plus
  `cpu_data_cache=true` in the content's `.uae` sidecar. PUAE reads the sidecar and logs neither of its rejection
  messages. **That the data cache then runs is not proven with the MMU off:** the hardware test disk gives the
  same texts with and without it, and `time_m1_stage1` of one c2 disk on a1200_060 and a1200_060dc gives
  identical `frames.csv`, `renders.csv`, `ticks.csv` and `chip_final.bin` (`build/perf/i4s3/i35/runs/`). A pass on
  a dc model is at least as strong as one on the plain model, not shown to be stronger. With the MMU on, the
  060dc model did keep a written line that was never pushed (11.6), which points to the model running on PUAE's
  MMU path (an inference). A direct check: a copyback store, `CINVA DC` without a push, a load back.
- **Acceptance.** In the fast profile `m2accept`'s 040/060 cpu runs use the dc models (`FAST_MODELS`: a1200_030,
  a1200_040dc, a1200_060dc, a1200_ec060); the chip profile keeps `MODELS`. m1_stage1 exact lockstep on
  a1200_060dc and a1200_040dc: 16 of 16 equal (`build/perf/i4s3/i35/runs/cpu_*.lock.log`). `build/accept/i35fast`
  (seed 1): PASS, 86 jobs, 20 controls, 328 conditions; it ran in a scratch copy of the tree (same sources).
  Margins: 11.7.

## 11. Step 3: the program image through the 040/060 MMU

Item 4 step 3, option (b), built on 2026-11-23 (session 43713000). Sources: `build/perf/i4s3/design.md`
(premise and options; estimates, no build), `b_note.md` (implementer), `f_note.md` (fixer) and the acceptance
`build/accept/i4s3fast`. Emulated (11.5-11.7), then run on the real TF1260 on 2026-11-23
(11.9: +24 to +52 % renders per second over c2; the branch cache off with the MMU, on again since 2026-11-26,
item 39; blinking cells open).

### 11.1 Premise (est.)

From `design.md` section 1, a hardware-free estimate:
- The TF1260 does not cache code that runs from chip RAM, although the HAL marks it instruction-cachable (ITT0
  $0000C000): in the hardware test (`rec/hw/a1200-tf1260-v3.txt`, REAL HARDWARE) a 30-byte loop in chip RAM runs
  no faster with the caches on. Straight-line code costs 2.70 CCK per longword from chip RAM (6.1 under blitter
  load) and 0.22 from fast RAM.
- The game's tick (m1_stage1, MAME): about 5.5k instructions and 6.5k longword fetches; 2,243 data accesses, 128
  of them ROM data. Code fetch from chip RAM: about 17.4k CCK per tick (est.), against 15.7k measured in all (c2,
  run 1, 10.2). So code fetch is most of the 060's logic tick (est. 80-100 %; the model overshoots by about 10 %).
- With the image in fast RAM: logic est. 2-4k CCK per tick (-75 to -87 %). Renders per second on the TF1260
  (est.): 1P sequential 18.63 -> about 22.5 (+21 %, range +15 to +30 %), 2P sequential 11.08 -> about 14.3 (+29 %,
  range +20 to +32 %). The blitter caps 1P at about 31 per second (est.).
- Not measured: a premise disk would have been most of option (b)'s code and could only run on the hardware, so
  the step's own benchmark disk is the premise test.

### 11.2 The options and the choice

- **(a) Load-time relocation of the image** (spike F's B1): 2,289 fields, among them 159 ambiguous `#imm` and 412
  rule-based slots; est. well over half not exercised by the acceptance. Works on every machine with fast RAM
  (020 + fast, EC030/EC040/EC060, the TF1260). Cost est. 10-14M.
- **(b) MMU remap**: no game fields, correct for the CPU by construction; only CPUs with a paged MMU (the TF1260's
  68LC060, 040/LC040/060); EC parts and 020 + fast keep the image in chip RAM. Cost est. 6-9M.
- **Choice** (the author, 2026-11-23): (b). (a) later only if 020 configurations benefit (est. +12 % renders on
  the emulated 020 with fast RAM); (b)'s tables would then give (a) a trap build for its validation.

### 11.3 What was built

- **Options.** `m2.py --fast-mmu 0|1` (default 1 with `--profile fast`; an error without it) defines `FAST_MMU`
  and `FAST_ALLOC_MMU` for the HAL and the bootblock; `bench.py build --fast-mmu` the same (default fast disk
  `build/bench/i1/mugbench_fast_c2m.adf`; [bench.md](bench.md) 0).
- **Bootblock** ([hal.md](hal.md) 10.4): `AllocMem(FAST_ALLOC_MMU, MEMF_FAST)` first ($AF000 bytes), else
  `AllocMem(FAST_ALLOC)` as before; the size it got at `BOOT_FSIZE` ($00016C).
- **HAL** ([hal.md](hal.md) 10.5): `fast_mmu`, once after `fast_image`, copies $000000-$07FFFF into the
  allocation, builds the page tables, turns the MMU on (`cpu_mmuon`) and records the copy's address in `ST_FIMG`
  (status +$FA0). 8 KB pages: $000000-$07FFFF -> the copy (cachable write-through), $080000-$F7FFFF identity,
  noncachable serialized (chip RAM, slow RAM, CIAs, custom chips, autoconfig), $F80000-$FFFFFF identity, cachable
  write-through (Kickstart ROM); ITT0 and DTT0 off. Only on a 68040 or 68060 whose MMU translates, with the whole
  allocation and the fast block's ITT1 window; otherwise the image stays in chip RAM (`ST_FIMG` 0).
- **Benchmark disk** ([bench.md](bench.md) 1.2): a `SYS fmmu` line with `ST_FIMG`, TC, URP and SRP.
- **Diagnostic** `FAST_IPOISON`: fills the physical chip image with $4AFC4AFC right after `fast_mmu`.

### 11.4 Room

`FAST_ALLOC` $2B000 (176,128 bytes) -> `FAST_ALLOC_MMU` $AF000 (716,800): +540,672 bytes, that is the tables $2400
(9,216), the copy $80000 (524,288) and alignment (block to 4 KB, copy to 8 KB). A machine whose fast RAM cannot
give 716,800 bytes in one piece gets the smaller block: steps 1 and 2 as before, the image in chip RAM.

### 11.5 Proofs (emulated; `build/perf/i4s3/b/`, the final set "3")

- Byte identity: the chip build (`c95723bc`) and the fast build with `--fast-mmu 0` (`65e48d24`) equal the tree
  before the step. The later `FM_DIMG` change (11.6) is used only under `ifd FAST_MMU`.
- Image through the MMU: a1200_060 (it reports PCR $04310602, so the translation test decides, as on the TF1260)
  and a1200_040 (no FPU: the PTESTR test): `ST_FIMG` $4003C000, exact lockstep m1_stage1 16 of 16
  (`runs3/ex_adf3_m1_a1200_060`, `runs3/ex_adf3_m1_a1200_040`).
- Poison: with `FAST_IPOISON` and the MMU on, a1200_060 16 of 16, so the game no longer reads the chip image;
  with `--fast-mmu 0` and poison it crashes (illegal instruction at $0000011A), as it must.
- In place: a1200f 16 of 16; a1200_ec060 and a1200_030 to vbl 200 without a crash; `ST_FIMG` 0 on all three.
- Benchmark disk on a1200_060 (`bench3/emu060`): `SYS fmmu fimg $4003C000 tc $0000C000 urp $40038000 srp
  $40038000`. This disk predates 11.6's fix.
- Harness: no tool reads or writes $000000-$07FFFF at run time (grep over `tools/`); a tool that read the image
  from chip RAM would see the boot-time image (stale after breakpoints): read `ST_FIMG` and the copy instead.

### 11.6 The PUAE artefact and the `FM_DIMG` workaround

- With the image pages copyback under `FAST_CACHE` 2 ($39), a1200_060dc failed: 14 of 16, first differing vbl 97,
  deterministic. Two 16-byte palette lines ($100010, $100050) were never written back to chip RAM; an earlier
  code layout passed 16 of 16.
- Cause (`f_note.md`, read from PUAE's source at d366f77c, not traced in the core): with the MMU on, PUAE's data
  accesses go through a 256-entry page cache; a write takes the physical address from the write slot but the
  cache mode from the read slot of the same index (`cpummu.h` 394-396 and the other put paths). With 8 KB pages
  the index repeats every 1 MB, so the palette's page $100000 (noncachable) shares it with the image's page
  $000000 (copyback). Supervisor reads of page 0 (the vectors) leave copyback in the read slot; a palette write
  then allocates a dirty copyback line, and the dump of physical chip RAM shows the old bytes. Real hardware
  applies the descriptor's mode on every access: no hazard there.
- Workaround: `FM_DIMG` = $19 (`src/hal/hal.s`): the image pages are write-through also with `FAST_CACHE` 2. The
  image is written only for breakpoints, so copyback gained nothing; no cost on hardware. A write-through or
  noncachable mode cannot leave a dirty line.
- Not done: the fixer's own lockstep runs (the acceptance, 11.7, is the proof); a trace of the mechanism in PUAE.

### 11.7 Acceptance and margins

- `build/accept/i4s3fast` (item 35 + option b, seed 1, `--profile fast`): **PASS**, 86 jobs, 20 controls, 328
  conditions. Like `i35fast` it ran in a scratch copy of the tree (same sources).
- Exact m1_stage1 lockstep 16 of 16 (last equal vbl 4384, poison checked 16, 0 hits) on a1200_060dc,
  a1200_040dc, a1200_030 and a1200_ec060 (`runs/cpu_*.lock.log`).
- The MMU path was on where it should be: in all 16 chip dumps of each run (`runs/cpu_<model>/chip_v*.bin.gz`,
  status block at $1FF000) `ST_FIMG` is $4003C000 on a1200_060dc and a1200_040dc and 0 on a1200_030 and
  a1200_ec060 (`ST_FBASE` $4000E800, $4000E800, $0020E800, $4000E800). `status.json` does not show `ST_FIMG`.
- **Margins:** frames caught per planted fault, that is MAME-compared points minus MAME-exact ones, from the block
  "planted faults in the MAME check" of each `summary.txt` (`tools/verify/m2accept.py` lines 771-786). Every
  planted run exits 1; every unplanted one exits 0 with all points exact. Thinnest first:

  | Scenario (points compared), fault | i24fast | i35fast | i4s3fast |
  |---|---|---|---|
  | m2_attract_pics (28), list_from_v | 7 | 8 | 7 |
  | duo1_stage1 (26), vref_eq_tag | 8 | 8 | 8 |
  | m2_stage1_long (31), vref_eq_tag | 10 | 9 | 10 |
  | m2_attract_pics, vref_eq_tag | 13 | 10 | 13 |
  | m2_attract_pics, vref_minus1 | 14 | 13 | 11 |
  | duo1_stage1, list_from_v | 16 | 16 | 16 |
  | m2_stage1_long, list_from_v | 16 | 16 | 16 |
  | duo1_stage1, fgy_plus1 | 21 | 21 | 21 |
  | m2_attract_pics, fgy_plus1 | 21 | 21 | 21 |
  | duo1_stage1, vref_minus1 | 22 | 22 | 22 |
  | m2_stage1_long, vref_minus1 | 24 | 22 | 24 |
  | m2_attract_pics, bgx_plus1 | 25 | 25 | 28 |
  | duo1_stage1, bgx_plus1 | 26 | 26 | 26 |
  | m2_stage1_long, fgy_plus1 | 27 | 27 | 27 |
  | m2_stage1_long, bgx_plus1 | 31 | 31 | 31 |

  Thinnest: i24fast 7, i35fast 8, i4s3fast 7 (m2_attract_pics list_from_v; in i35fast also duo1_stage1
  vref_eq_tag). The figures move by a few frames between builds (as at item 24: other render timing); why
  exactly was not checked.

### 11.8 Open and not verified

- **Real hardware: run on 2026-11-23** (11.9, REAL HARDWARE, the TF1260): the premise holds and the speed exceeds
  its estimate. Open from those runs:
  - the branch-cache stall's mechanism: not found; the workaround (the branch cache off in `FAST_MMU` builds on
    the 060, [hal.md](hal.md) 10.5; removed 2026-11-26, item 39, disk F6 clean) was not a cure: on disk K3 (REAL
    HARDWARE, 2026-11-24) run 4 stopped starting renders for about a minute with the branch cache off (11.9,
    "The blinking cells: the investigation up to disk K3");
  - the blinking cells (real hardware only, timing-dependent, not from the MMU): solved in the tree on
    2026-11-25. The cause: the display list cleared BLTEN at line 0 while a chain's blit can run; the fix:
    blitter DMA never switched off (11.9, "The blinking cells: the cause and the fix"). Confirmed on
    hardware from the applied tree on 2026-11-25: disks F4 and F5 on the TF1260, C4 on the stock A1200, no blink
    seen. The late-swap counter is renamed RT_LATESEEN and under-counts by design (item
    62, done); still open there: two-player mode is too slow on the stock A1200;
  - the benchmark's `SYS mmu hal cacr` line was read before `fast_mmu` (it showed EBC set): fixed 2026-11-26,
    item 40 (read again after `fast_mmu`);
  - the 2-3 s pause at the map-to-game transition (every disk, also before step 3): not examined;
  - G's extra copper NOOP after each BLTSIZE: no cure, not ported (`build/perf/i4s3/g.diff`).
- No speed figure for (b) in emulation: `m2phases` was not run (a1200f has no MMU, and PUAE's 060 is not
  cycle-exact).
- The data-cache models' effect with the MMU off (10.5).
- The PUAE write-path artefact: read from the source, not traced, not reported upstream; the workaround hides it.
- The 040 PTESTR test on real 68LC040/EC040 parts (only PUAE's FPU-less 040); the MC68EC060 only through PUAE's ec
  model; `FAST_CACHE` 0 or 1 with the MMU on (built only: `b/after/fast_m1c0.adf`); `cpu_restore` does not clear
  TC (the HAL never returns to the OS).
- Option (a) for 020 configurations: not built.
- The margins: thinnest 7 frames of 28; the figures differ between builds without an explanation.

### 11.9 Real hardware (2026-11-23)

REAL HARDWARE: the author's A1200 with the TF1260 (68LC060, fast RAM at $08000000); every disk the fast profile
with `FAST_CACHE` 2. The disks, their builds and results files: [bench.md](bench.md) 9.5. "Before" is c2 (build
965734, no MMU, 10.2).

- **The MMU path on** on every MMU disk: `SYS fmmu fimg $08044000 tc $0000C000 urp $08041000 srp $08041000` (the
  copy inside the fast allocation; `fbase` $08017800 as in 10.2).
- **Renders per second** (runs 1-4: m1_stage1 sequential and overlap, duo1_stage1 sequential and overlap) and the
  logic's CCK per tick in run 1:

  | Disk (build) | What | Run 1 | Run 2 | Run 3 | Run 4 | Logic, run 1 |
  |---|---|---|---|---|---|---|
  | c2 (965734) | before: no MMU | 18.63 | 20.67 | 11.08 | 12.66 | 16k |
  | C (450729) | `--fast-mmu 0` | 18.56 | 20.78 | - | - | - |
  | A (450729) | the image through the MMU, as built | 13.53 (stalled) | 25.77 | 17.07 | 17.35 | 1k |
  | B (43415) | A, image pages noncachable | 8.69 (stalled) | 25.24 | - | - | 3k |
  | D (346979) | A, the branch cache off | 25.25 | 25.52 | - | - | - |
  | E (455530) | the working tree: MMU, the branch cache off | 25.29 | 25.54 | 16.80 | 17.09 | 2k (p95 1k) |
  | G (354573) | E + a copper NOOP after each BLTSIZE (not ported) | 25.14 | 25.43 | 16.70 | 17.05 | - |

  "-": not summarised here (in the results files). Every run of A-G: replay sync never lost, "image unchanged",
  the renderer, deadline, `decmiss` and unexpected-interrupt counters 0.
- **The premise (11.1) against the result.** E against c2: +36 / +24 / +52 / +35 % renders per second; the logic
  from 16k to 2k CCK per tick in run 1. The estimate was +21 % in 1P (range +15 to +30) and +29 % in 2P (+20 to
  +32), sequential, with the logic at 2-4k: exceeded in both, the logic at the estimate's low end. Code fetch from
  chip RAM was most of the 060's logic tick, as the premise said.
- **The stall (A and B, run 1 only).** Renders stop at about in-game TIME 94 until the run's end (A 975 renders, B
  626; no new render starts: `rstart` = `rdone`), while the ticks and the replay sync stay normal; runs 2-4 normal. D
  (the branch cache off) and E: no stall. Cause: the 68060's branch cache with the MMU-translated image; not cured by
  the branch cache off alone: disk K3 (the branch cache off) stopped starting renders in its run 4 for about a minute
  (REAL HARDWARE, 2026-11-24; "The blinking cells: the investigation up to disk K3" below). Mechanism not found: every run-time
  code write already ends in `cpu_flush`, which sets CABC in CACR and so clears the branch cache (`src/hal/cpu.s`
  416-423). PUAE models no branch cache, so the emulated proofs (11.5, 11.7) could not show it.
- **The workaround (E; removed 2026-11-26):** `fast_mmu` cleared EBC in `cpu_set_cacr`, which `cpu_mmuon` wrote
  (`src/hal/hal.s` 1095-1101; `FAST_MMU` builds, 68060 only; `build/perf/i4s3/h_note.md`; [hal.md](hal.md)
  10.5). No measurable cost: in run 2, A's only clean 1P run, D 25.52 and E 25.54 against A's 25.77 (within 1 %).
  Removed on 2026-11-26 (item 39): the branch cache is on in `FAST_MMU` builds again. Disk F6 (build 27258,
  `rec/hw/2026-11-25f`, REAL HARDWARE) ran clean on the TF1260 without it: 4 of 4 runs, checksum ok, no stall,
  CACR $A0808000, 25.82 / 25.86 / 17.47 / 17.46 renders per second (F5, the branch cache left on: 25.77 / 25.81 /
  17.48 / 17.45).
- **Reporting gap (fixed 2026-11-26, item 40).** The results file's `SYS mmu hal cacr` line was read before
  `fast_mmu`: on E it still shows $A0808000 (EBC set). `bench_mmuregs` now reads the CACR again after `fast_mmu`,
  so the line shows the running value (0 bytes added to the report).
- **Blinking cells (REAL HARDWARE only; solved in the tree on 2026-11-25, confirmed in one hardware session).**
  The cause, found on 2026-11-24 (disks K4, RT and RT2): the display list cleared BLTEN at line 0 of every frame
  and the CPU set it again; on the real machine a blit running or ending at that moment is displaced or dropped.
  The fix (blitter DMA never switched off, `build/perf/i4s3/c7/min2.diff`) is applied to the working tree for
  both profiles and accepted in PUAE; on hardware it ran from disk F3 (2026-11-24, the TF1260, the fix without
  its export hunk) and, built from the applied tree, from disks F4 and F5 (the TF1260) and C4 (the stock A1200)
  on 2026-11-25: no blink was seen in any of these runs. Not committed. The history and the fix: the two subsections below. What was
  seen: cells blink, timing-dependent, and stay in place until scrolling
  redraws them: C run 2 (TIME 88-87, the ground), D run 1 (TIME 94, at the HUD's TIME display), E run 1 (TIME 94 at
  the TIME digits, an '8'; TIME 87 on the "SMILE" wall), G run 3 (TIME 81, the hi-score display at the top). Not
  caused by the MMU (C has it). Not reproduced in PUAE: the pixel checker found 0 bad frames over m1_stage1 vbl
  760-4360, both modes, on a1200_060, a1200_040dc and a1200f (`build/perf/i4s3/k_note.md`). G's extra copper NOOP
  after each BLTSIZE (there was already one checkpoint MOVE between BLTSIZE and the next blitter WAIT) did not cure
  it; G's speed equals E's. Probably older than step 3, more visible at the MMU builds' render rates (the lead's
  reading; not proven). Disk H recorded them; disk K4 captured one (below).
- **Not examined:** the 2-3 s pause at the map-to-game transition, on every disk (also before step 3).

#### The blinking cells: the investigation up to disk K3 (history)

The state of 2026-11-24 before disk K4: the cause was not found by these steps. What they measured still holds;
the cause and the fix are in the next subsection. REAL HARDWARE unless marked "emulated": the A1200 with the
TF1260, `pcr $04310402` = 68LC060 revision 4. The
notes: `build/perf/i4s3/k_note.md` (the PUAE reproduction attempt), `g_note.md` (disk G), `x_note.md` (disk H),
`y_note.md` (the analysis, two agents), `z_note.md` (the forced-schedule mode), `z/facts.md` (the hardware
schedule), `z2_note.md` to `z4_note.md` (the dump disks K, K2 and K3).

- **Emulated, no reproduction:** PUAE's pixel checker found 0 bad frames over m1_stage1 vbl 760-4360, both modes,
  on a1200_060, a1200_040dc and a1200f (k_note 1).
- **Disk G** (`build/bench/i3/G_copwait.adf`, build 354573; `rec/hw/2026-11-23f/G.TXT`): one copper `MOVE NOOP`
  more before every blitter WAIT the chain builder writes, so two MOVEs between a BLTSIZE and the next WAIT (the
  checkpoint `MOVE COP2LCL` was already one). 25.14 / 25.43 / 16.70 / 17.05 renders per second; no blink in run 1,
  one in run 3 (about TIME 81, the hi-score display at the top). No cure; not ported (its scratch copy's diff:
  `build/perf/i4s3/g.diff`). Emulated, G passed blittest, pftest, lockstep and m2check (g_note 3): correct, only
  not a cure.
- **Disk H** (`build/bench/i3/H_diag.adf`, build 935410; [bench.md](bench.md) 9.6): disk E's tree plus the
  diagnostic records (`bench.py build --diag`): at the export of every 3rd render of runs 1 and 3, 21 column sums
  of the shown buffer, compared offline with MAME's picture by `bench.py diag`. Emulated controls (PUAE a1200_060
  and a1200f): 0 differing records; planted faults found.
- **H on the TF1260** (`rec/hw/2026-11-23g/`, `diag.json`): 20.68 / 25.50 / 14.43 / 17.15 renders per second, with
  amiga-only overruns 499 (run 1) and 836 (run 3) from the records' cost (runs 2 and 4: 0). Run 1: 7 of 498
  records differ, all buffer B, tags 4265-4360, x 869, word columns 6-13 narrowing to 6-8 (window px 91-218); the
  user saw the run-1 blink at about TIME 80, by a wall in the background. Run 3: 32 of 807 differ, buffer B from
  tag 4856 (x 415, px 65-192) and buffer A once (tag 10937, px 13-60). Emulated, the same disk in PUAE: 0
  differences.
- **Located (partly; y_note 1, 5).** In 2 of the 3 first faults (run 1 B, run 3 A) MAME's VRAM and scroll did not
  change between the buffer's last good record and its first bad one, only the sprite list: pf had nothing to copy
  (no dirty cell, no entering column; `pf_plan`, `src/hal/pf.s`). So the wrong pixels come from the sprite pass
  (its restores or draws, `src/hal/spr.s`) or from a chain blit not run as planned, not from pf's per-buffer dirty
  tracking. The wrong content matches no reference picture, no old band and no single object's ghost. Column sums
  give no rows, so H's data cannot separate the sprite pass from a blit.
- **Ruled out (by reading the source; y_note, second agent):**
  - a double commit: on the TF1260 `w_rdone` exceeds `w_rstart` by 2 in runs 3 and 4 (PUAE: equal), but a done id
    seen twice cannot commit twice (`r_wswap` makes no commit; `spr_commit` is an empty `rts`). Probably the run
    window's edge with early planning (not proven);
  - `SV_OLD` under early planning: `spr_setup` takes the target buffer's last planned list, right for the
    schedule, and planning starts only after the previous chain ended (no CPU write into a slot the blitter still
    reads was found);
  - the 68060 errata (NXP MC68060DE, Rev 4.0 of 10/1996): for revision 4 (mask 2G59Y, from a secondary source) no
    integer or branch-cache item. The spec changes S1a/S1b (one location mapped both copyback and write-through)
    and S2 hold for every mask but are not triggered: the image copy is reached only through $000000-$07FFFF, the
    fast block's data only through $08xxxxxx, and no code page is noncachable.
- **Left after disk H (both unproved then; the cause found later is neither, see the next subsection):**
  - the copper/blitter race (a blitter WAIT evaluated before Agnus reports the previous blit busy): G argues
    against it (two MOVEs in the gap, run 3 still blinked);
  - a schedule-dependent fault in the sprite or pf bookkeeping that reading did not find. The plan then
    (y_note, second agent): a mode in PUAE that forces the hardware's render schedule (for example the snapshot
    vbls recorded on the TF1260) and a reproduction; if it does not reproduce, a copper-race experiment disk.
    The mode could not keep the schedule (next point); the experiment disks became K4 and the race disks.
- **The forced-schedule mode** (emulated; `BN_FORCE`, z_note; [bench.md](bench.md) 9.7): `bench.py build
  --profile fast --diag --force TABLE.s` makes forced render j start no earlier than vbl T[j], the TF1260's tags
  of every 3rd render from disk H, the 2 renders between placed by `SPLIT` (even, early or late); the records
  carry late counts. PUAE's a1200_060 (cycle-exact chipset setting; its 68060 is not cycle-exact, timing approximate:
  `tools/amiga/emu.py`) cannot keep the TF1260's schedule with the records on: the tags
  agree only for run 1's first 7 records and run 3's first 1, then every render is late (at most 175-199 vbl in
  run 1, 555 in run 3), with any `SPLIT`; the new model a1200_060x (CPU multiplier 24) did not help: the limit is
  chip and blitter time. So it was not a test of the schedule. a1200_060nce (compatibility "compatible", no
  cycle-exact chipset) kept the tags exactly in run 1, but 21-30 records differ from tag 802 (every `SPLIT`, and
  in the unforced run 1 of the run-3 job too) and the runs stop early (238-386 of 498 records; run 3: 2 of 807):
  read as an emulation artefact, not the blink. Not tried: stalling the game ticks instead of the renderer
  (z_note 7b), which would give exact tags on a1200_060 (PUAE's cycle-exact setting; the 68060 itself is not
  cycle-exact).
- **The dump disks** (`BN_DUMP`; z2_note to z4_note; [bench.md](bench.md) 9.7): `bench.py build --profile fast
  --dump` saves whole display buffers with the renderer and sprite state, and counts a busy blitter at three
  points of the renderer; `bench.py dump` compares every pixel with MAME's picture at the tag and names the
  sprite objects over the differing pixels. Disk K (z2) captured wrong pixels for x >= 64: unusable. K2 (z3)
  saved one buffer per press; K3 (z4) one pair (the next two exports, both buffers), taken by a press or by
  itself at run 1's first export with tag >= 2180. Emulated (PUAE a1200_060): K2 and K3 ran to the end (sync
  never lost, image unchanged, renderer, deadline and `decmiss` 0, busyev 0), their dumps 0 differing pixels,
  planted faults found in each slot; without the switch the disks are byte-identical (disk E, HEAD's chip disk;
  with `--diag`, disk H).
- **The dump disks on the TF1260** (REAL HARDWARE; renders per second):

  | Disk, folder | Run 1 | Run 2 | Run 3 | Run 4 | Dump | busyev |
  |---|---|---|---|---|---|---|
  | K2, `rec/hw/2026-11-23h` | 25.15 | 25.39 | 16.77 | 17.06 | press, tag 2175, buffer B: 0 differing | 0 all runs |
  | K3, `rec/hw/2026-11-24a` | 25.22 | 25.45 | 16.78 | 12.00 (stall) | auto pair 2181 A, 2183 B: 0 differing | 0 all runs |

  The counters: 1,600-6,800 checks per run at each point, 0 busy: the blitter was never busy at the copper's
  chain-end wake or at the planning start (inside the chain is not tested). As the game runs: CACR $A0008000 (EBC
  off), PCR $04310403, TC $0000C000. No dumped buffer was wrong: K2's press (the TIME-94 ghost) landed at tag
  2175; K3 run 1 showed no blink at TIME 94, and its pair (both buffers, 0 differing) shows the capture right on
  the TF1260 for both buffers.
- **K3 run 4: the stall with the branch cache off** (REAL HARDWARE; duo1_stage1, overlap): renders stopped for
  about a minute before the run's end (commits 2011 against 2812-2859 on the other disks; `w_rstart` 2010,
  `w_rdone` 2011; sync never lost, image unchanged, late swaps 1), shortly after the user saw the TIME display
  leave a blinking ghost on the background at about TIME 81. The branch cache is off in this build: the stall of
  disks A and B (run 1, TIME 94) is not cured by that alone.
- **The user's observations** (REAL HARDWARE, blinks): K2 run 1 about TIME 94 a ghost of the TIME display (the
  press); K2 run 4 ghosts of pick-up items on the floor during the end boss; K3 run 1 no blink at TIME 94; K3
  run 3 about TIME 98 a blink left of the big door when player 2's sprite stopped blinking; K3 run 4 about TIME
  81 (above). The user's pattern: the blinks appear when something genuinely blinks on screen (pick-ups on the
  floor, dying enemies, re-appearing player characters). Earlier: run 1 about TIME 94 on disks D and E too
  ([bench.md](bench.md) 9.5).
- **Candidates after K3** (history; unproved then): the sprite bookkeeping for objects that vanish and reappear
  between renders of the same buffer (the user's pattern; schedule-dependent), with the stall as a possible
  second symptom; a blit race inside the chain (the counters check only its end). The next disk was K4
  ([bench.md](bench.md) 9.8): it caught the fault (next subsection).
- **Paused on 2026-11-23** (the blink is cosmetic and rare, and older than step 3: disk C, no MMU, has it);
  **taken up again on 2026-11-24** with disk K4.
- **The diagnostic code** (`--diag`, disk H) **is committed** (51f6994). **Not committed** (2026-11-25; HEAD is
  still 51f6994): the forced mode, the dump and K4's debug code, in `src/bench/bench.s`, `src/hal/r_main.s`,
  `tools/amiga/emu.py`, `tools/build/bench.py`, `tools/build/benchdiag.py` and the new
  `tools/build/benchdump.py`; and the fix, in `src/hal/r_main.s` (next subsection). Until the fix was applied
  the disks without `--diag`, `--force` and `--dump` were byte-identical to HEAD's (with `--build-id 455530`: the
  fast disk equals disk E, the chip disk HEAD's chip disk; x_note 5, rerun by z3 and z4; with `--diag --build-id
  935410`, disk H). With the fix in the tree the comparison is against HEAD + `min2.diff`: both build the same
  disks byte for byte without `--dump` (fixed `--build-id`: fast 64cbe473..., chip caa0e44d..., fast `--diag`
  2df58971...; `build/perf/i4s3/d1/off65c.sh`, 2026-11-25). So the debug code, off, changes nothing.

#### The blinking cells: the cause and the fix (2026-11-24 and 2026-11-25)

REAL HARDWARE (the A1200 with the TF1260) unless marked "emulated". The notes, all in `build/perf/i4s3/`:
`c1_note.md` (the K4 capture), `c3_note.md` (the race disk), `c4_note.md` (the hold design), `c5_note.md` (its
failure on hardware), `c6_note.md` (the minimal fix), `c7_note.md` (the tick-end failure), `a7/result.txt` and
`a8/result.txt` (the acceptances), `d1/facts.md` (the state of 2026-11-25). The disks: [bench.md](bench.md) 9.8
(K4), 9.9 (RT, RT2), 9.10 (F1, F3; F4, F5, C4). "Open point N" = item N of [deferred.md](deferred.md), where an
item's state lives; the open ones are repeated in [STATUS.md](STATUS.md).

- **Found: disk K4** (build 56406, `rec/hw/2026-11-24b`; bench.md 9.8). A press in run 1, 46 ticks after the
  timer's change from 94 to 93 at tag 2127 (the user's "end of TIME 94, just before 93"), took the pair of tags
  2173 (buffer A) and 2175 (buffer B). Buffer B: 0 differing pixels. Buffer A: 386 differing pixels, window x
  88-117, lines 40-56, all in plane 7 (planes 0-6 equal the reference): plane 7 was cleared under a mask,
  nothing else. The mask is the timer's "93" at 16 pixels pitch: the "3" exactly (sprite tile $0006), of the "9"
  its left contour; the surplus pixels in the 9's cell and the full row 40 are not explained (item 61, below).
- **What the capture says** (c1_note, part c1b): the place is one the timer never had. The bytes written fit the
  timer's own plane-7 blit (4 words x 32 lines) with its destination +378 bytes off = 1 line down, 3 words left,
  17 lines of it left (inferred: the upper lines lie inside HUD object 8's box, whose restores wipe them). 378 is
  the C/D modulo of a 3-word object blit in the chain (the timer's own is $178): a blitter-side quantity, not a
  planner step; planes 0-6 are untouched, and the plan has one pointer per object. All 59 complete 8-plane
  groups left in the captured chain are regular. The verdict: a right plan executed wrongly is the better fit;
  not proven by the capture (the chain of the render that did it was overwritten).
- **The cause, measured: the race disks RT and RT2** (bench.md 9.9; the test's files: `tools/hwtest/race/`).
  The display list cleared BLTEN at line 0 of every frame and the CPU set it again (`r_blten`); on the real
  machine a blit running or ending at that moment is displaced or dropped. The disk runs chains of known blits
  across the vblank and checks them: V0 = the game's display list (BLTEN cleared at line 0, set again by the
  CPU as `r_blten` does), V7 = blitter DMA never off, V9 = the hold-and-release design (below); H1 = the CPU
  writes chip RAM while the chain runs; "s" = many small boxes instead of the HUD timer's 4-word x 32-line
  blits. RT (`rec/hw/2026-11-24c`, build 442308, 8 passes, 55 events):

  | Configuration | Blocks | Missing | Other | Vblanks crossed by a running chain, per second |
  |---|---|---|---|---|
  | V0H0 | 669,312 | 2 | 9 | 33.6 |
  | V0H1 | 668,304 | 0 | 5 | 33.7 |
  | V7H0 | 760,032 | 0 | 0 | 31.4 |
  | V0H0s | 1,517,568 | 26 | 13 | 12.8 |
  | V0H1s | 1,533,952 | 0 | 0 | 12.9 |
  | V7H0s | 1,586,176 | 0 | 0 | 11.9 |

  With blitter DMA never off (the V7 rows): 2,346,208 blocks, 0 events. RT2 (`rec/hw/2026-11-24d`, build
  603051, 8 passes, 37 events): V0H0 2 missing and 5 other, V0H0s 20 missing and 10 other, the V7 rows 0, the V9
  rows 0 events in 4,409,520 blocks. "Other" = stray zeros outside any expected place; the parser names the
  nearest box of the same plane: for the 27 logged ones (of 42 in RT and RT2; the disk logs 32 events per run) an
  object's block plus 340-394 bytes, or plus 0 bytes (the exact hardware behaviour behind these figures: not
  determined, item 61, below). Emulated: PUAE a1200_060 reports nothing in any configuration; it does not model the
  fault (a BLTEN switch during a blit is a clean pause there), so no emulated run finds it (open point 57).
- **Why BLTEN was cleared** (c4_note step 1; from the code and [m2-design.md](m2-design.md) 2.2 and 5): the
  shown list's first move cleared it so that the VERTB handler and the logic tick have the chip bus alone (chip
  profile: CPU 0.43x, blitter 0.79x when both run; fast profile 0.98 / 0.99, so the purpose is almost void
  there); the chain's blit freezes and the copper stalls in its blitter wait until the CPU sets BLTEN. A second
  switch: `r_lev6` cleared it at the overlap deadline, while a blit can run, at any beam position.
- **The hold design: failed on hardware, set aside** (c4_note step 2; `build/perf/i4s3/c4/fix.diff`: never to
  be applied). Blitter DMA on once and never switched; the list ends in a hold (COP_END) instead of COPJMP2; one
  CPU strobe of COPJMP2 per frame, in `r_blten`, releases the chain; a blit running at line 0 finishes; `r_lev6`
  no longer clears BLTEN. Emulated, it passed every PUAE proof; on the TF1260 its mechanism was clean in RT2
  (the V9 rows). But its disk F1 (`F1_fix.adf`, `rec/hw/2026-11-24e`; bench.md 9.10) rendered nothing on the
  TF1260. Not reproduced (emulated; c5_note): the same disk ran its 4 runs in PUAE a1200_060x at 25.59 / 25.86 /
  16.74 / 17.02 renders per second, and six builds that delay the first round's start to chosen beam lines all
  rendered. Not explained: by c5's reading of F1's counters the release was made in every frame ("blitter per
  frame 97 %") and the chain still never ended; `rt_femax` = 65536 exactly is unexplained; three leads were not
  tested (the planning stack lies directly above the design's two new variables; a tag blit that finishes while
  the copper is in the hold; `rt_femax`). Why it fails: not determined (open point 68).
- **The minimal fix** (`build/perf/i4s3/c6/min.diff`, 3 hunks in `src/hal/r_main.s`; c6_note step 2): blitter
  DMA on in `r_init` and never switched off; `r_list`'s first move keeps its place with data 0 (list length,
  the INTREQ move's place and timing unchanged); `r_lev6`'s clear is removed (the deadline timer still runs and
  RT_DEADLINE still counts the ticks that had not ended at their deadline). `r_blten` still sets BLTEN: a no-op
  on the hardware, bookkeeping now. Every other DMACON write in `src/` was read (c6_note, M4): no BLTEN clear is
  left that can run while a chain can be running. In the applied tree `grep DMAF_BLTEN src/hal/r_main.s` shows
  lines 333 (`r_init`) and 1395, SETCLR only.
- **What relied on the blitter being off** between line 0 and `r_blten` (c6_note step 3; read, from the code):
  nothing found that breaks rendering; five figures change their meaning. In short:
  - the blitter accounting (ST_RBLT "blitter %", RT_BLTMAX, RL_BLTCCK) still counts from `r_blten`'s call to
    line 0 and so under-reports the chain's running time;
  - the late-swap counter (now RT_LATESEEN) could over-count: its rule of that time, "BLTEN not set yet in this frame,
    so the id was written before line 0", no longer held. Accounting only (nothing acts on it); the exact rule
    replaced it on 2026-11-25 (open point 62);
  - sequential mode: the tick's busy time now includes blitter DMA contention whenever a chain is in progress
    (large on chip, small on fast), and a chain can end inside a tick, so the tick end starts the next render
    early, as overlap mode already does;
  - overlap mode: `r_ovl_start`'s skip no longer keeps a running chain off the tick; after a passed deadline the
    chain runs on, so RV_OVLT is too short and `r_ovl_hist`'s unloaded-busy estimate too high for such ticks
    (accounting and prediction quality only).
- **F3: the minimal fix on the TF1260** (`F3_min.adf`, build 68771, `rec/hw/2026-11-24f`; run on 2026-11-24 at
  about 23:40; min.diff alone, without the export hunk; bench.md 9.10). Renders per second and late swaps:

  | Disk | Run 1 | Run 2 | Run 3 | Run 4 | Late swaps, runs 1-4 |
  |---|---|---|---|---|---|
  | K4 (no fix) | 25.22 | 25.42 | 16.79 | 17.11 | 1 / 0 / 0 / 1 |
  | F3 (min.diff) | 25.64 | 25.56 | 17.25 | 17.19 | 20 / 12 / 36 / 32 |

  F3: sync lost never, no stall, busyev 0, the automatic dump pair 0 differing pixels; the user saw not one
  blinking artifact. The late swaps are the counter's over-count (above; c7_note: accounting only, from the
  code). This was ONE hardware session; the runs of 2026-11-25: "On hardware from the applied tree", below.
- **The acceptance of min.diff and the tick-end failure** (emulated; `a7/result.txt`, `build/accept/min7fast`,
  `min7chip`): everything passed except `reg_m2test_tickend`, on both profiles: 3 of 570 frames
  (te_plan_m1_stage1_v2100, te_long) showed the previous slot exactly. The mechanism, MEASURED (c7_note step 1):
  m2test dumps chip RAM at PUAE's frame end, a fixed beam point a few lines after line 0, and that point fell
  inside `r_export`'s second copy loop: a torn read of the export (new tag, old frame and buffer). The swap
  itself was on time and recorded exactly: no late swap, no wrong commit frame; from the code no picture fault
  (c7_note step 2). Why only now is INFERRED: with blitter DMA always on a chain can end in a frame without an
  `r_blten` call; `r_bltacct` then returns at once and the handler reaches `r_export` about 100 CPU cycles
  earlier. So the checker's rule had held by a timing margin, not by design.
- **The export hunk; the applied patch** (`build/perf/i4s3/c7/min2.diff` = min.diff + one hunk; 4 hunks, +21 -8
  in `src/hal/r_main.s`): `r_export` writes ES_FRAME first, so a reader that cuts the update anywhere takes a
  whole slot. Nothing shown changes. Emulated: the tick-end suite passes, 570 of 570; the dump still lands
  inside the export in 5 of its frames, all 5 exact: it passes by the order, not by shifted timing. The hunk
  costs 0.1-0.4 % of the renders per second (`a8/result.txt`, PUAE timing builds). c7's alternative, closing
  the tear in the reader (m2check), was not built (open point 63).
- **The acceptance of min2** (emulated; `a8/result.txt`, `build/accept/min8fast`, `min8chip`): m2accept exit 0
  on fast and chip, 86 jobs each, no unexpected exit code; 205 of 205 dumps equal; 165 of 165 frames renderer-
  and MAME-exact; the tick-end suite passes; its control and every planted fault fail as they must (thinnest:
  vref_eq_tag on m2_stage1_long, chip, 5 of 31 frames; on duo1_stage1 8 of 26). `m2phases`, renders per second
  (PUAE timing builds):

  | Profile | State | Unpatched | min2 | Change |
  |---|---|---|---|---|
  | fast | m1_stage1 | 18.875 | 20.959 | +11.0 % |
  | fast | m2_stage1_long | 16.505 | 18.291 | +10.8 % |
  | fast | duo1_stage1 | 11.172 | 12.660 | +13.3 % |
  | chip | m1_stage1 | 13.450 | 15.086 | +12.2 % |
  | chip | m2_stage1_long | 11.996 | 13.297 | +10.8 % |
  | chip | duo1_stage1 | 7.639 | 8.565 | +12.1 % |

- **The cost in PUAE on the chip profile** (emulated; `c6/log/sum6.txt`, taken from the previous session's
  handover, not re-checked): the tick is slower in sequential runs (15,267 -> 22,247 CCK), the 2P Amiga-only
  overruns rise (0 -> 39 and 5 -> 62) and the deadline hits (99 -> 429); the renders per second rise in every
  measurement. The stock A1200 ran the chip profile with the fix on 2026-11-25 (disk C4, below).
- **Applied** (2026-11-25): min2.diff, in the working tree, for both profiles. Nothing is committed (HEAD
  51f6994).
- **On hardware from the applied tree** (REAL HARDWARE, 2026-11-25, the author's machines; bench.md 9.10; the
  figures: `build/perf/i4s3/d1/hw.txt`): three disks, each 4 of 4 runs, sync never lost, no stall. The author:
  "I haven't seen blinking glitches on any of these runs." After F3's session these are three more runs of the
  fix, two on the TF1260 and one on the stock A1200. The TF1260 has been taken out of the machine since; the
  next hardware sessions are on the stock A1200. Renders per second, runs 1-4:
  - F4 (fast profile, the dump as F3, the export hunk in; build 39434), on the A1200 with the TF1260: 25.52 /
    25.65 / 17.14 / 17.16; the dump pair 0 differing pixels (`rec/hw/2026-11-25a`). It is the first hardware
    run of the export hunk (F3 carried min.diff alone);
  - F5 (F4 with the 68060 branch cache ON; build 954813), on the same machine: 25.77 / 25.81 / 17.48 / 17.45;
    the dump pair 0 differing pixels (`rec/hw/2026-11-25b`);
  - C4 (chip profile; build 39434), on the stock A1200: 11.76 / 11.76 / 6.51 / 6.39 (`rec/hw/2026-11-25c`).
- **C4 against the stock A1200's chip run of 2026-11-23** (build 282859; the table in bench.md 9.10): the
  applied tree is faster on the real chip machine, +13.0 / +3.2 / +13.2 / +2.1 % renders per second in runs 1-4
  (10.41 / 11.39 / 5.75 / 6.26 -> 11.76 / 11.76 / 6.51 / 6.39), but the two builds differ by more than min2
  (the register report of build 965734, item 4 step 3, the benchmark's debug code), so this is not a
  measurement of min2 alone. Two-player mode stays too slow there (open point 69, below).
- **The race test on the fixed tree** (corrected 2026-11-25, late; deferred.md, item 71): `race.diff` and `race.s`
  are ported to the fixed tree (HEAD 4feccdf plus the stock bundle), and the recipe is in
  `tools/hwtest/race/README.md`. The fast and the chip disk build and ran in PUAE (8 configurations, 0 events):
  that proves build, save and parser only. Not done: any hardware run; the full-length disk (`--race 1500`) is built for the
  TF1260 session (`build/perf/i4s3/m3d/RACE_fast.adf`, build 92504, with items 39 + 40, 120 resident bytes free;
  run sheet `m3d/runsheet.md`), not run.
- **The user's decisions (2026-11-25):** min2 for BOTH profiles (no BLTEN switching on chip either); c4's hold
  design is set aside (`c4/fix.diff` is never to be applied); the late-swap counter's rule is deferred (open
  point 62; superseded, see point 62 under "Open" below); the race test is kept as tracked files, not wired
  into the build (`tools/hwtest/race/`); no commit until the fix is confirmed on hardware (it is: the runs above),
  and the user commits.
- **Open** (the numbers are those of [deferred.md](deferred.md), where an item's state lives; the wording also
  in [STATUS.md](STATUS.md), item 4, "Open after the blink fix"):
  - 62 (done 2026-11-25 23:30: renamed `RT_LATESEEN`): the late-swap counter over-counted (F3: 20 / 12 / 36 / 32 per run on the TF1260; F4: 26 / 22 / 32 / 31;
    K4, without the fix: 1 / 0 / 0 / 1; C4 on the stock A1200: 105 / 106 / 173 / 162; 15-49 in PUAE, 0 there before the
    fix); c7's hunks 0-3 and 5 (`c7/all.diff`) were ported and are in the tree
    since 2026-11-25, and the over-count is gone in PUAE and on the stock A1200 (the paragraph on disk C5 below).
    Residual by design: in builds without the header WAIT (game, bench) a truly late swap first read in the
    frame of its COP1LC move is not counted, so that rule under-counts. The user's decision (2026-11-25, 21:20):
    count that residual too, so that the counter means every late swap. A design exists (agent h1; INFERRED
    from the code: no rule in CPU code alone is exact, so the chain end's copper code gets a late path that
    leaves a mark, and `r_main` counts by it); nothing of it is built or measured, and it changes the chain
    end, so it needs a hardware run. DEFERRED by the user (2026-11-25, 22:00); then decided (2026-11-25, 23:10),
    replacing the decision of 21:20: the fallback, no code change, the counter renamed `RT_LATESEEN` (what it
    counts and the INFERRED bound of what it misses: [hal.md](hal.md), point "Late swap"); h1's design is not
    built;
  - 63: the export's tear is closed in the HAL (`r_export`'s write order), not in the reader;
  - 64: blittest's G_C4 and E4 test the old frame schedule (BLTEN cleared at line 0) through the test's own
    display list; they do not include `r_main.s` and still pass, but no longer mirror the product (decided
    2026-11-25: kept as tests of the old schedule, no test of the new one, whose guards are
    `tools/verify/blten.py` (deferred.md 57, and the entry on 57 below) and the race disk
    on real hardware; closed, deferred.md section A);
  - 66: the race test's future: tracked files for now (the decision above); in the tree as a diagnostic with an
    off = byte-identical proof it does not exist;
  - 69: two-player mode on the stock A1200 is too slow: C4's duo1_stage1 runs at 6.51 (sequential) and 6.39
    (overlap) renders per second against 11.76 in m1_stage1. The author (2026-11-25): "2P mode on a stock A1200
    is still too slow, but that might be matter for later work." Where the chip profile's time goes is measured
    since (disks C5 and C6, the paragraph on disk C5 below): the real machine's excess over PUAE is in the front
    end, and its cause is PUAE's 68020 model, not something the port could switch off. Next (the user,
    2026-11-25, 21:35): a FIND only, in a fresh session: a cost model per hot loop of the front end, priced with
    the clocks measured on the A1200 (bench.md 9.12). A rewrite is proposed only if the model predicts at least
    8 % more renders per second in 2P on the stock A1200, and the user decides then. Not started;
  - 68: not determined: why the hold design fails on the real TF1260; whether a torn export read can occur at
    m2accept's other dump points with other timing changes (the hunk makes any cut safe);
  - 39: the branch-cache stall's mechanism is not found (11.8). A displaced blit landing on chain memory would
    explain both stalls (not established). With the fix in and the branch cache on, F5 ran without a stall
    (above; one session). Done 2026-11-26: the workaround is removed, and disk F6 ran clean on the TF1260 without
    it (4 of 4 runs, no stall, 25.82 / 25.86 / 17.47 / 17.46 renders per second);
  - 57: no emulated test can catch the fault's return; the race disk on real hardware is the only regression
    test; the static guard against switching blitter DMA off while a chain can run is written:
    `tools/verify/blten.py` (0 violations; run by hand or from a session's acceptance script, not a job of
    m2accept.py: deferred.md, item 74; it does not see a BLTEN clear made through a copper-list word that
    code stores). The other writers c4 listed were checked with blten.py (deferred.md 57):
    bench.s `bn_quiesce` (line 1113) and bg.s:120 set BLTEN ($8240); blit.s has no DMACON write;
  - 61: the capture's unexplained details and the exact hardware behaviour of a displaced blit: written up in
    "Not explained" below and closed as a docs item (2026-11-25); the questions stay unanswered.
- **Closed** (2026-11-25): 57 (blten.py), 61 and 64 (docs only); 62 (renamed `RT_LATESEEN`); 65, K4's off proof after the apply (the end of the history subsection above); 58 and
  59, by the user's decision for min2 on both profiles; 67, the chip profile with min2 on the stock A1200: run
  (C4, above); 70, C4 compared with the stock chip run of 2026-11-23 (above).
- **Not explained** (the write-up of item 61, 2026-11-25; from `build/perf/i4s3/c1_note.md`, the race results above
  and bench.md 9.9; none of it was needed for the fix, and nothing here is new):
  - *The capture's surplus* (K4, buffer A, plane 7). The cleared mask is the timer's "93": the "3" exactly, of the
    "9" only its left contour. All surplus pixels lie in the 9's own 16-pixel cell (bitmap x 728-743): lines 41-56
    are solid from the contour to x 742, every pixel of the window there cleared (x 743 in line 49 only; c1/mask.txt
    holds no glyph shape: the reference has plane 7 set over the whole window). c1: not a blitter fill, not a smear,
    not one tile; "a second write or a C source with zeros in that cell" was left open.
  - *The full row 40*: line 40 is solid over 30 pixels (window x 88-117; c1's bitmap x 726-755), one row above the
    16 rows of the glyphs, where the label's last row has gaps.
  - *The exact hardware behaviour of a displaced blit*: not determined. The race test's stray zeros, where logged (27
    of its 42 "other" events; the disk logs 32 events per run), lie at an object's block plus 340-394 bytes (K4's 378
    among them; c1: 378 = 2 + 376, one word plus the timer's modulo, "a blitter-side quantity") or plus 0 bytes; these
    offsets, the missing pairs and the stray zeros at offset 0 (bench.md 9.9) have no account.
  - *The pause test on real hardware*: the hardware test disk passed BLTEN pause and resume in 480 of 480 trials on
    each of its four machines (m2.md 5), and the product's BLTEN schedule nevertheless displaced blits. The text
    above accounts for the pass in the emulator only (PUAE: a clean pause); no doc or note does for real hardware.
- **After the fix: disk C5 on the stock A1200** (2026-11-25, evening; REAL HARDWARE, `rec/hw/2026-11-25d`;
  [bench.md](bench.md) 9.11; the state of 62 and 69 is in their points under "Open" above). With the exact late-swap
  rule of 62, in the tree since, the real machine reads 0 late swaps in all four runs, as PUAE does (C4: 105
  / 106 / 173 / 162). The control run since in PUAE (deferred.md item 62) shows that this rule under-counts by
  design (83 + 83 swaps planted one frame late, 32 + 48 counted, no false count): the 0 says that the over-count
  is gone, not that no swap is late. The disk's two diagnostic records, MEASURED on the real machine against the same
  disk in PUAE: the stock A1200's front end takes 1.40-1.42 times PUAE's CCK, and the cause is PUAE's 68020 model
  (cached register code 1.504 times PUAE's count, chip-RAM data moves 1.69 times, uncached code 1.01-1.06
  times; displayed / blank as PUAE's: not display DMA). No fix in the port's code follows from these two records;
  2P stays at 6.4-6.5 renders per second. PUAE's chip-profile CCK understate the real front end by about 1.4;
  gains in percent carry over. The detail: [deferred.md](deferred.md), item 69.
  Record 3 on disk C6 (the instruction kinds timed one by one, bench.md 9.12) ran on the stock A1200 on
  2026-11-25: shifts by a constant, swaps and untaken branches take 4 clocks, rotates, shifts by a register
  and taken branches 6 (PUAE: 2.125 each), chip-RAM reads 3 CCK (PUAE: 2); adds, moves, exclusive-ors and
  chip-RAM writes are as modelled. "Gains in percent carry over" therefore holds only while a change keeps
  the mix of instruction kinds: a change that trades slow kinds for fast ones is invisible to PUAE (what is
  decided for such a pass: point 69 under "Open" above).
