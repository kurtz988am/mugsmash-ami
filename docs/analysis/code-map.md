# Mug Smashers 68000 code map and relocation analysis (Phase 0)

Status: complete (attempt 3). **Verification (2026-11-20): confirmed with corrections.** An
independent capstone sweep, a fresh full1 MAME replay with new taps, and an aliasing test payload
in the PUAE A500 harness reproduced every decision-relevant number (decode completeness, the 11
sprite-RAM constants, no IO read-back, the 95/92/3 sound sites, 58 + 29 B2 relocations, IPL 4, 25
wait loops, vector table). Corrections, marked "Verifier": the 208 B "embedded data" are dead C
functions; the initialised-data image holds one more IO constant ($140002) and pointers the dynamic
method cannot see (B1 +21, work RAM +~33 without aliasing); A500 aliasing is confirmed in the
emulator; A3' needs 0 patches in Plan A, 2 in Plan B; `patches_A.tsv` is incomplete. The Plan A and
B2 conclusions stand.

Legal note: this document contains only addresses, counts, sizes, formats and descriptions in words.
All ROM-derived outputs (listing, tables, maps, per-site patch lists) are generated under
`build/code/` (gitignored) by the scripts in section 9. Nothing here is needed to rebuild them except
the user's ROMs.

Conventions: `$xxxxxx` = 68000 address in the arcade map. "A5+$n" = work-RAM global at $1C0000+$n.
KB = 1,024 bytes. Block names used throughout:

| Name | Range | Bytes | Content (section 5.4) |
|---|---|---|---|
| V | $000000-$0000FF | 256 | 68000 vector table |
| C | $000100-$01E1FD | 123,134 | all program code (122,926 B of decoded live instructions + 208 B of unreferenced dead code: 4 C functions at $0041FC, $0042A8, $0048BA, $01B586 and main's dead epilogue at $001A12; verifier) |
| T | $01E1FE-$0221FF | 16,386 | pointer tables, jump tables, initialised-data image, script tables |
| D | $022200-$04AAFF | 166,144 | object/sprite definition data, screen maps |
| D2 | $050000-$0576FF | 30,464 | unknown, never read |
| L | $060000-$07BD9B | 114,076 | level maps (per-scene headers, column dictionaries) |
| fill | $04AB00-$04FFFF, $057700-$05FFFF, $07BD9C-$07FFFF | 73,828 | $FF |

## 0. Verdict

- **The program is compiled C and well suited to a wrapper.** Evidence: `link`/`unlk` A6 frames,
  `movem` prologues, every call is `jsr abs.L` (967 live sites; 971 including 4 in a dead function), and globals are A5-relative. A5 is set
  to $1C0000 once, at $000134. The C runtime copies a 1,000-byte initialised-data image from ROM
  $01E6BE to $1C0000.
  - All code is one contiguous block, $000100-$01E1FE.
  - Every hardware access goes through about a dozen small functions in $0040E0-$004E28, plus the
    sound-command sites. Palette, sprites and scroll are all fed from work-RAM shadows.
- **Plan A (A1200, ROM image at native $000000 in chip RAM) needs no relocation.**
  - Every arcade RAM and IO region except sprite RAM falls inside the A1200's 2 MB of chip RAM at
    its native address, so plain RAM can stand in for it (section 4.2).
  - **Mandatory patches: 11 in-place 4-byte operand edits**, all redirecting the sprite-RAM base
    away from $200000.
  - **Recommended patches:**
    - 1 word to lower the game's interrupt mask (section 5.2).
    - 97 in-place sound-command patches. With them the HAL keeps every command; without them it
      gets one command per frame and loses some. The lossy variant needs **0 patches** in Plan A,
      because $140002 is plain chip RAM the HAL can poll (verifier correction: an earlier version
      said 1 patch at $00030A). If the A3 hooks are used they must still honour the mute pointer
      (section 7.6).
  - The CPU vector table moves away by setting VBR. Nothing else in the ROM image changes.
- **Plan B (A500, 512K chip + 512K slow at $C00000) needs a build-time relocator.** The best variant
  is B2:
  - Keep code and tables at their native addresses in low chip RAM ($000000-$0221FF, 136 KB).
  - Move the big data blocks (D, D2, L) to slow RAM at the same low 19 bits.
  - This costs **about 87 relocation patches** (58 code immediates + 29 level-header pointers, plus at
    most 29 pointer candidates to check by hand) and **47 IO-address patches** (46 in code plus the
    $140002 latch pointer in the initialised-data image at ROM $01E832, unless the A3 hooks replace
    every load of A5+$16C). Every IO site is mandatory: on the A500 a missed one silently writes
    over vectors, code or globals (aliasing confirmed in the emulator, below).
  - Relocating the whole image instead (B1) costs about 1,950 patches (incl. ~21 ROM pointers in
    the initialised-data image found by the verifier), plus about 455 ambiguous
    values to classify.
- **No hazard prevents running the original code natively** on a 68000 or 68EC020:
  - no TAS, MOVEP, self-modifying code or code in RAM;
  - the game never reads back video, sprite or palette RAM;
  - it has no register delay loops, and its one IO poll loop exits at once.

  The real issues are:
  1. the game's `SR=$2400` masks Amiga interrupt levels 1-4;
  2. sound commands arrive several per frame;
  3. sprite RAM sits outside the A1200's chip RAM;
  4. on an A500, the arcade IO addresses alias chip RAM (confirmed in the PUAE harness, not on
     real hardware).

## 1. Datasets and method

### 1.1 Static analysis

- **Decoder:** a recursive-descent 68000 decoder (`tools/analysis/code_m68k.py`, plain 68000 ISA).
  It starts from the reset and interrupt vectors, then follows resolved jump tables (pattern
  `table base -> movea.l (base,Dn),An -> jsr (An)`) and code-referenced pointer tables. A candidate
  table entry is rolled back if it decodes into garbage or overlaps existing code.
  - Three rounds were run.
  - Instruction lengths agree with capstone 5 (68000 mode) on 36,597 / 36,597 instructions
    (`code_decoder_check.py`).
  - The decoder found no bad decodes and no overlap conflicts.
- **Operand classification:** every operand is classified by addressing mode and target region.
  - A small data-flow pass tracks constant base registers: A5 = globals, A6 = frame, A7 = stack, and
    An loaded from an immediate.
  - When an `An` target cannot be resolved statically, it is labelled with the region that the
    dynamic taps saw that instruction access.

### 1.2 Dynamic analysis

All runs used MAME 0.289 with SDL dummy drivers.

- **Debugger instruction traces** (exact executed-PC sets and per-frame instruction counts) were
  streamed through a FIFO into `code_trace_agg.py`.
- **Lua taps** (`tools/mame/lua/code_cov.lua`) logged:
  - IO accesses per instruction;
  - ROM words read as data (address, count, first reader PC);
  - per-word work-RAM read/write flags;
  - minimum SP;
  - optionally, opcode fetches.

### 1.3 Runs

| Run | Input | Frames | What it gives |
|---|---|---|---|
| cov_full1_w0..w3 | `rec/inp/full1.inp` + `rec/cfg` (PRIMARY) | 0-34,156 in 4 windows of ≤9,000 | exact executed PCs per window |
| tap_full1 | same | 34,156 | IO/ROM-data/RAM taps, min SP. Its fetch tap produced no data, so its coverage comes from the traces |
| tap_full1_cal9k | same, first 9,000 frames | 9,000 | fetch-tap calibration: the fetch-derived executed set equals the trace set exactly (12,225 = 12,225; 0 false positives, 0 false negatives) |
| cov_attract | no input | 18,000 | attract loop, title, demo |
| cov_svc_rt | service switch toggled at frame 1,200 | 3,600 | test/service path (inconclusive; a switch turned on after boot cannot enter the test mode: section 2.3) |
| tap_bot2_s2 | deterministic bot, 2 players, seed 2 | 21,000 | fetch coverage plus taps; worst-case supplement. Reaches the stage-1 boss (snapshot at frame 18,000) |

What full1 covers, using scene codes from the CPU report:
- boot and title;
- stage 1 (scene $10, frames 705-15,169);
- the POWER bonus scene and stage 2 ($20, frames 15,170-27,927);
- stage 3 elevator ($21, frames 27,928-30,214);
- stage 3 hotel ($22, frames 30,215-34,156) up to the continue countdown.

**No data exists for stages 4 and later** (scene codes $30-$70) or the ending ($100).

## 2. Coverage

### 2.1 ROM bytes by class

| Class | Bytes | Share |
|---|---|---|
| Vector table | 256 | 0.05 % |
| Code: decoded instructions | 122,926 | 23.4 % |
| - executed in any run | 67,614 (20,174 insns) | |
| - static only (never executed) | 55,312 (16,423 insns) | |
| Unreferenced dead code inside C (first classed as embedded data; the verifier decoded it as 4 unreferenced C functions plus a dead epilogue, 60 instructions) | 208 | |
| Data blocks T + D + D2 + L | 327,070 | 62.4 % |
| - read as data in any run | 49,234 (24,617 words) | 15.1 % of data |
| Fill ($FF) | 73,828 | 14.1 % |
| **Total** | 524,288 | |

Details:
- **Static code.**
  - 36,597 instructions in all.
  - 19,274 are reachable from the vectors alone.
  - 16,827 more are reachable through 4 distinct `jsr (An)` jump tables:
    - $020AE2: 30 entries;
    - $020B5A: 24 entries, shared by two dispatch sites;
    - $0207C0 and $0207F8: 14 entries each.
  - 496 more come from one 3-entry code-referenced pointer table at $020884.
  - Six indirect-call sites exist ($009590, $00A6CA, $00FD8E, $019B64, $019C04, $01BA1A); all but
    $00FD8E have a resolved table.
  - The decoder lists 159 function entries: 3 vector, 132 called, 19 from jump tables, 5 from
    pointer tables. 3 of the 5 pointer-table entries are false:
    - $002108 (from the data record $04AA10);
    - $007FE0 (from $021BB0);
    - $010018 (from $040000).

    These are data words that happen to equal mid-function addresses. They added no code, because
    all three addresses were already decoded as part of reachable functions, so the real count is
    156 entries.
- **Dynamic code.**
  - Every traced PC is a statically decoded instruction start (0 of 19,418 traced PCs are outside
    the static set, outside the ROM, or inside an instruction). The bot run's fetch-derived set is
    mapped onto the same decode.
  - So the static decode is complete for everything the runs reached.

### 2.2 Dynamic coverage growth (executed instructions)

| Dataset | Executed insns | New vs. previous |
|---|---|---|
| full1 w0 (frames 0-9,000: boot, title, stage 1) | 12,225 | 12,225 |
| full1 w1 (9,000-18,000: stage 1 end, POWER, stage 2) | 10,576 | +2,035 |
| full1 w2 (18,000-27,000: stage 2) | 11,330 | +1,734 |
| full1 w3 (27,000-34,156: stage 3) | 11,432 | +1,288 |
| **full1 union** | **17,282** (56,912 B) | |
| attract (18,000 frames) | 6,968 | +2,136 not in full1 |
| bot 2P (fetch tap) | 13,646 | +756 not in any trace |
| **Union of all runs** | **20,174 (55.1 % of static insns)** | |

- **First execution by scene** (full1):
  - before stage 1: 1,868 instructions;
  - stage 1 ($10): 12,147;
  - stage 2 ($20): 2,244;
  - stage 3 elevator ($21): 499;
  - stage 3 hotel ($22): 524.
- **Coverage has not saturated.** Each new stage still adds 500-2,000 instructions.

### 2.3 Unexplored code

- **Never executed: 39 of 159 functions (38,158 bytes)**, plus scattered branches inside executed
  functions.
- **The 5 largest are all entries of the 30-entry jump table at $020AE2**, which the actor-update
  dispatcher at $019B64 indexes by actor type:

  | Function | Bytes |
  |---|---|
  | $00D9B0 | 4,598 |
  | $00C7CA | 4,582 |
  | $00F15A | 3,774 |
  | $00AEAE | 3,718 |
  | $00BD34 | 2,710 |

  These are almost certainly behaviour routines for enemy or boss types that first appear in stage
  4 or later. This is an inference, not verified.
- **Other large unexecuted functions:**
  - $01BFB2 (1,672 B; called from $000B58/$000B74; purpose not analysed);
  - $014632 (1,508 B);
  - the 1,300-byte block listed under the false entry $010018 (really the unexecuted tail of the
    preceding jump-table routine);
  - $018BD4 (1,160 B);
  - $01BB92 (1,056 B).
- **The 8 KB window $00C000-$00DFFF is entirely unexecuted.**
- **Service/test mode:** toggling the service switch at frame 1,200 executed 1,870 new instructions,
  but the DIP reader $004716 was not hit afterwards. Whether a real test mode exists is open; it is
  not needed for the port. Correction (M4, m4-design 6.6): a switch turned on after boot cannot
  enter the test mode (m4f1 5, READ; m4x F1.6, MAME: on after boot has no effect), so this run did
  not test it; the switch state at boot in that run: not looked up.

### 2.4 Unexplored data

Data never read in any run (sizes in bytes):

| Range | Bytes | Notes |
|---|---|---|
| $022200-$02FFFF | 56,832 | no code reference (immediate or abs.L) points into it |
| $038000-$03FFFF | 32,768 | no code reference |
| $042000-$046FFF | 20,480 | no code reference |
| D2, $050000-$0576FF | 30,464 | no code reference at all |
| L, $066100-$079FFF | ~81,700 | level-map data not used by scenes $10-$22 |

D2 has only two weakly plausible pointers to it in the table block: $021332 → $050000 (not inside a
detected table) and $02143C → $05041A (inside a table, never read). Its content is unknown. It could
be data for later stages or dead data.

Section 5.4 lists what the read parts are.

## 3. Memory references

### 3.1 Static operands by target region and addressing mode

14,247 memory or address operands in 13,497 instructions. Counts are all / executed in some run.

| Region | A5-relative | A6 frame | A7 stack | An from #imm | An loaded (resolved dynamically) | #imm address | abs.L | Total |
|---|---|---|---|---|---|---|---|---|
| work RAM $1C0000-$1CFFFF | 5,956 / 3,177 | 631 / 352 | 3,026 / 1,844 | 356 / 190 | 793 / 755 | 85 / 63 | 8 / 4 | 10,855 |
| ROM (code + data) | - | - | - | 345 / 211 | 81 / 81 | 512 / 333 | 991 / 517 (967 `jsr`) | 1,929 |
| sound/IRQ regs $140000-$140007 | - | - | - | - | 64 / 61 | 1 / 1 | 5 / 4 | 70 |
| sprite RAM $200000-$203FFF | - | - | - | 35 / 30 | - | 11 / 9 | - | 46 |
| VRAM0 $080000 / VRAM1 $082000 | - | - | - | - | - | 4+4 / 4+4 | - | 8 |
| palette $100000-$1005FF | - | - | - | 1 / 1 | - | 9 / 9 | - | 10 |
| scroll $0C0000-$0C0007 | - | - | - | 4 / 4 | - | 6 / 6 | - | 10 |
| inputs/DIPs $180000-$180007 | - | - | - | 7 / 7 | - | 4 / 4 | 2 / 2 | 13 |
| several IO regions (fill/copy routines) | - | - | - | - | 7 / 7 | - | - | 7 |
| unresolved `An` | - | - | - | - | 1,299 / 22 | - | - | 1,299 |

Notes on the table:
- **No absolute-short (abs.W) operand and no PC-relative data operand exist anywhere.** All branches
  are PC-relative (4,872). All calls are `jsr abs.L`.
- **Most unresolved `An` operands are in never-executed code.** Of the 22 executed ones, the taps saw
  no access in any tapped region (typically `lea`/`pea` address-only operands).
- **The "several IO regions" operands belong to:**
  - the word-fill routine $004118 (start, end, value), which is called for palette, scroll, sprite
    RAM, VRAM and work RAM;
  - the column copy in $004ABC ($004B2A/$004B2C, ROM → VRAM);
  - the screen copy in $004C4A ($004CF0/$004CF4, work-RAM buffer → VRAM).

### 3.2 IO access sites (dynamic union of all tapped runs; site = instruction address)

**Reads: only the input/DIP words are ever read. No video, sprite, palette, scroll or latch register
is ever read back.**

| Region | Dir | Sites | Functions: sites |
|---|---|---|---|
| inputs $180000-$180007 | R | 9 | $002D18: $002D8A (IN0), $002D9C (IN1). $00466A (player-input reader, main loop): $00467C (IN0/IN1). $004716 (DIP reader): $004726, $00472E, $004738, $004740 (IN0-IN3). $0048F6 (coin reader, vblank; m4-design 6.6): $004904 (IN0). $004D76 (Freeze-DIP spin): $004D7C (IN3) |
| palette | W | 2 | $004118 fill ($004136); $004DD4 vblank shadow upload ($004DF2) |
| scroll | W | 5 | $004118 ($004136); $004BDE: $004C00, $004C14, $004C2C, $004C40 (layer0 x/y, layer1 x/y) |
| VRAM0 / VRAM1 | W | 5 + 5 (same sites) | $004118 ($004136); $004ABC column writer ($004B2A, $004B2C); $004C4A screen copy ($004CF0, $004CF4) |
| unmapped $083000-$0830CF | W | 2 | $004C4A ($004CF0/$004CF4) writes past the end of VRAM1 (240 word writes over all runs). MAME ignores these writes |
| sprite RAM | W | 26 | $0040E0 clear (4 sites, all 1,024 entries). $004118 fill (entries 0-511). $004170 HUD/text (5 sites; entries up to 855). $004394 (5 sites; entries 588-589). $004492 fixed-slot metasprites (5 sites; entries up to 869). $004602 vblank list copy (6 sites; entries 50-262 observed) |
| $140004 / $140006 | W | 2 / 1 | IRQ acknowledge at the end of the vblank handler ($000110) and at reset ($00012C); $140006 once at reset ($000124) |
| sound latch $140002 | W | 65 | 64 of the 95 pointer-pattern sites (section 7.6) plus direct site $001CDC. $0050C8 is never executed |

### 3.3 Work RAM actually used

- **The whole 64 KB is written**, because reset clears $1C0000-$1CFFFF. Only 2,456 words are ever
  read.
- **Read areas:**
  - globals A5+$0000-$187A;
  - the stack down to $1C3EC8;
  - the palette shadow $1C4000-$1C45FF;
  - (the mute dummy latch $1C4600 is written but never read; the highest word read is $1C45FE,
    verifier).
- **Live size is about 8 KB.**
  - $1C187C-$1C3EC7 (about 9.6 KB) is free stack headroom.
  - $1C4602-$1CFFFF (about 46.5 KB) is never read.
- **Caveat:** these figures cover stages 1-3 only. Later stages may use more globals.

## 4. Pointers in data and the cost of moving the ROM

### 4.1 What points at ROM addresses

1. **Code operands: 1,503 sites.**
   - 967 `jsr abs.L` (code → code).
   - 24 `abs.L` data operands into block T.
   - 512 32-bit immediates whose value is a ROM address:
     - 324 "certain": the destination is an address register (`movea`/`adda`/`cmpa`) or the opcode is
       `lea`/`pea`.
     - 188 "ambiguous by opcode": 148 `move.l #v,…` (almost all `move.l #v,-(a7)`, i.e. pointer
       arguments pushed for a C call), 21 `cmpi.l`, 13 `addi.l`, 6 `andi.l`.
   - By target block: 995 → C (967 `jsr` + 28 ambiguous immediates, i.e. function pointers passed
     as arguments), 450 → T, 56 → D, 2 → L.
   - Every code operand is a fixed 4-byte field at a known offset, so patching is mechanical. Only
     the 188 ambiguous immediates need classifying. Values on regular record strides (e.g. $20 in
     $0371B4-$037654 and $04A8F0-$04AAB0) and block bases ($030000, $040000, $060000) make most of
     them obvious pointers.
2. **32-bit pointers stored in ROM data.**
   - **Detection:** a slot counts when a `move.l`/`movea.l` read of it returned a plausible address.
     Neighbouring slots were then grouped into tables and each table was extended over adjacent longs
     of the same kind.
   - **Raw result:** 336 slots seen in the runs, 210 tables, 403 non-null entries after extension.
   - **False positives removed:**
     - all 31 entries found in block D: small values like $00000842 read as longs from
       object-definition records;
     - 9 of the 89 "T → code" entries: the initialised-data length field (= 1,000) and 8 longs in
       $021A96-$021BD0 whose values are RGB555 colour masks ($7C00, $03E0, $7FE0, $01E0), not
       addresses;
     - 3 "IO" values: the image's destination field and two initialised words.
   - **Corrected result:**
     - **80 pointers T → code.** 64 point at a `link` (a C function entry) and 16 at an instruction
       that follows `rts`/`jmp`/`bra`. 47 were seen in the runs.
     - **270 pointers T → T.** 212 were seen in the runs, and for 209 of those the target was itself
       read. 58 come only from table extension.
     - **29 level-header pointers in block L**, each pointing at its column dictionary. 10 were seen.
   - **Total: 379 known 32-bit ROM pointers in data**, 269 confirmed and 110 by extension.
   - **Verifier addition:** the dynamic slot method sees only `move.l` reads from ROM, so it misses
     pointers that the C runtime copies into RAM. The 1,000-byte initialised-data image holds 21
     consecutive pointers into T (copied to A5+$2A-$7D, unread in full1) and 34 work-RAM pointer
     longs (A5+$168 and a 32-entry table at A5+$366-$3E5; 11 slots read in full1). B1 therefore
     needs about 21 more ROM-pointer patches, and without aliasing work RAM would need about 33 more.
     The D/L-looking longs in the image are count + offset word lists, not pointers, so B2 is
     unaffected.
   - The two "code pointers" in D found by the static decoder ($040000 → $010018, $04AA10 → $002108)
     are data, see section 2.1.
   - **No pointer from T into D, D2 or L was observed.** Code reaches the object definitions by base +
     offset, and reaches the level maps through 16-bit offsets in the initialised data (A5+$1E2,
     A5+$202) added to the immediate $060000.
3. **Residual ambiguity.** A static scan of block T finds 267 further longs at even offsets that are
   not covered by (2) but whose value looks like a ROM pointer:

   | Value looks like | Longs |
   |---|---|
   | an address inside T | 166 |
   | an instruction start | 66 |
   | a function entry | 6 |
   | an address in D or L | 29 (12 of them inside the initialised-data image) |

   Many of these are misaligned halves of word data. They are an upper bound on pointers in tables
   that no run reached. Outside T, a static scan is useless: across the data blocks more than 20,000
   longs at 2-byte steps look like plausible addresses by chance.
4. **16-bit pointers.** No abs.W operands and no `movea.w` from ROM. All 16-bit values are offsets
   relative to a base, so they move with their block.

Cost of moving the ROM away from $000000, by scheme:
- **Whole image moved by a constant delta:** all of (1) + (2) = 1,503 + 379 = **1,882 patches**
  (about 1,903 with the 21 init-image pointers found by the verifier),
  plus classifying 188 ambiguous immediates and up to 267 table candidates.
- **Only D, D2 and L moved (code and T native):** 58 code immediates + 29 level-header pointers =
  **87 patches**, plus checking 29 candidates.
- **Nothing moved (Plan A):** 0.

### 4.2 Arcade memory map against the A1200 (Plan A)

On the A1200, chip RAM covers $000000-$1FFFFF. Every arcade region below $200000 therefore exists as
ordinary chip RAM at its own address.

| Arcade region | Game's use | Plan A treatment |
|---|---|---|
| ROM $000000-$07BD9B | code + data, never written | loaded into chip RAM at $000000; vectors area unused once VBR moves |
| VRAM $080000-$082FFF | write-only | chip RAM; the HAL reads it, or hooks $004ABC/$004C4A |
| $083000-$0830CF | stray writes from $004C4A | keep free |
| scroll $0C0000-$0C0007 | write-only | chip RAM; the HAL reads it (or the A5 globals at $192-$199) |
| palette $100000-$1005FF | write-only (vblank upload) | chip RAM; the HAL reads it, or hooks $004DD4 |
| $140000-$140007 | write-only | chip RAM; latch handled by patch A3 (section 5.1) |
| inputs $180000-$180007 | read-only | the HAL writes the 4 words before the game reads them; no patch |
| work RAM $1C0000-$1CFFFF | RAM, cleared at reset | native |
| sprite RAM $200000-$203FFF | write-only | **not chip RAM** on the A1200 (Zorro-II / PCMCIA space): patch 11 constants to a 16 KB chip buffer |

Free chip RAM in Plan A (outside all arcade regions):

| Range | Bytes |
|---|---|
| $07BD9C-$07FFFF | 16,996 |
| $0830D0-$0BFFFF | 249,648 |
| $0C0008-$0FFFFF | 262,136 |
| $100600-$13FFFF | 260,608 |
| $140008-$17FFFF | 262,136 |
| $180008-$1BFFFF | 262,136 |
| $1D0000-$1FFFFF | 196,608 |
| **Total** | **≈1.44 MB** |

Two more areas are usable inside the image itself:
- the $FF fill areas (55.5 KB);
- after reset has run, the never-read work-RAM tail $1C4602-$1CFFFF (46.5 KB).

Each AGA bitplane buffer (320×256×8 = 80 KB) fits in one fragment.

## 5. Patch lists

Lists with exact sites and operand offsets are generated in `build/code/patches_A.tsv` and
`patches_B.tsv`. Only counts and addresses appear here. **Verifier note:** `patches_A.tsv` currently
holds only 14 rows (the 11 A1 sites plus $00030A, $001CDC and $0050C8); the A2 site and the 95 A3
pattern sites are not in it yet (code change for the main session: extend code_report.py).

### 5.1 Plan A: A1200, ROM image at $000000, RAM native, VBR-relocated vectors

| # | Patch | Sites | Kind | Mandatory |
|---|---|---|---|---|
| A1 | Sprite-RAM base constants $200000 / $201FFF → chip buffer (e.g. $1D0000) | 11: $0001DC, $00279C, $0027A2, $0028A6, $0040E8, $004182, $0043FC, $0044C2, $00460A, plus $0058D4 and $005982 (never executed) | 4-byte immediate, in place | yes |
| A2 | Interrupt mask at reset: `SR=$2400` → `$2000` | 1: $000186 (immediate word at +2) | 2-byte immediate | yes, unless the HAL runs entirely from level 5/6 interrupts (section 5.2) |
| A3 | Sound-command capture with queue semantics | 95 pointer-pattern sites (92 load the pointer into A4, 3 into A0) + 2 direct `abs.L` writes ($001CDC, $0050C8) = 97 | 4-byte in place: replace the 4-byte pointer load from A5+$16C with `jsr abs.W` to one of two hooks in the vector area $000008-$0000FF, which load An with the next ring-buffer slot. The 2 direct sites are 8-byte in-place edits | recommended |
| A3' | Lossy alternative: the HAL polls $140002 (plain chip RAM in Plan A) once per frame | 0 in Plan A (in Plan B: 2, the initialiser $00030A and the init-image long at $01E832) | none / 4-byte immediates | if fidelity is not needed |
| A4 | Vector table | 0 | the HAL sets VBR to its own table: level-3 VERTB or a CIA-B timer (level 6) chains to the game's vblank body $000102 | yes, but not a patch |
| A5 | Inputs and DIPs | 0 | the HAL writes $180000-$180007 each tick, with the Freeze DIP in its off state | not a patch |
| A6 | Optional speed hooks (see the CPU report) | about 4 function entries: $004602 (sprite list → HAL renderer), $004550 (object-level drawing), $004ABC (tile column → bitplanes), $004DD4 (palette) | 6-byte `jmp abs.L` at each entry | optional |

Remark of 2026-11-22 (performance item 2 step 4): in the M2 build's patch list
(`tools/build/m2_patches.tsv`) 7 of the 11 A1 sites ($0027A2, $0040E8, $0043FC, $0044C2,
$00460A, $0058D4 and $005982) are now patches of the kind `mark`; an eighth mark is at $0041E6,
in the text writer. A mark replaces the site's 6-byte instruction by a call to a HAL hook that
performs the instruction and notes which sprite entries the routine writes (hal.md section 3).
The other four A1 sites stay constant edits, and M1's list is unchanged.

**Totals:**
- mandatory: **12 in-place edits** (A1 + A2);
- with queued sound: **109**;
- no size change, no relocation; the image stays byte-identical elsewhere.
- **No ROM checksum check exists:** no word of the code block is ever read as data (0 words in all
  runs). The only ROM read below $01E1FE is the CPU's own fetch of the level-6 vector at $000078. So
  patching the code cannot trip a self-test.

### 5.2 Plan A notes and hazards specific to the Amiga

- **Interrupt levels.**
  - The game runs its main loop at IPL 4 (`SR=$2400`, set once at $000186). The arcade vblank is
    level 6.
  - On the Amiga this masks four interrupt levels whenever game code runs: TBE/DSKBLK/SOFT
    (level 1), CIA-A/PORTS (level 2, including the keyboard), VERTB/COPER/BLIT (level 3) and AUD
    (level 4). Only levels 5 (DSKSYNC/RBF), 6 (CIA-B/EXTER) and 7 get through.
  - So a mid-game disk load that relies on the disk-block interrupt (level 1) would stall. It would
    need polling or the A2 patch.
  - Either patch A2, or drive the game tick and HAL from CIA-B timer interrupts (level 6) and leave
    audio and blitter interrupts unused. The CPU report's 60 Hz CIA-timer logic fits the second
    option naturally.
- **Call convention.** The game's vblank entry $000102 saves all registers, calls $004D76, writes
  $140004, and ends with RTE. The HAL should enter it from a real interrupt frame by jumping (not
  calling) to $000102 at the end of its own handler. RTE then works with the 68020's format-0 frame
  as well as the 68000's.
- **Cache and loading.** The loader writes the image and patches, then flushes the 68EC020
  instruction cache (CACR CI bit) before jumping to $00011A. No later flush is needed, because the
  game never writes code.
- **Fixed takeover addresses.** The game itself sets SSP=$1C3FF0 and clears $1C0000-$1CFFFF. HAL data
  must not live in that range before reset finishes. Afterwards, $1C4602-$1CFFFF is free.

### 5.3 Plan B: A500 (68000, 512K chip $000000-$07FFFF, 512K slow $C00000-$C7FFFF)

**Constraints:**
- The 68000 has no VBR, so the vector table at $000000 belongs to the HAL.
- Blitter, Copper and display data must be in chip RAM.
- The ROM image (495 KB contiguous span $000000-$07BD9B, 440 KB without the $FF fill) cannot share
  the 512 KB of chip RAM with the display.

**Aliasing (confirmed in the PUAE emulator, not on real hardware).** With an OCS Agnus and 512 KB
of chip RAM, the CPU's chip window $000000-$1FFFFF mirrors the 512 KB four times: $080000,
$100000, $180000 → $000000; $0C0000, $140000, $1C0000 → $040000. The verifier's test payload wrote
markers to each arcade address on the a500 and a500c models: every marker appeared at its aliased
chip address, and reading $1C0100 returned chip $040100.
- If true, every arcade IO write would land on real chip RAM: palette → vectors, scroll and $140000
  → work RAM. So all IO address constants must be patched.
- Conversely, work RAM at $1C0000 would then reach chip $040000-$04FFFF without any patch.

Patch counts:

| Item | B1: whole image → $C00000 (delta +$C00000) | B2: C + T native at $000000; D, D2, L → $C22200-$C7BD9B (delta +$C00000) |
|---|---|---|
| Code operands → ROM | 1,503 (967 `jsr` + 24 `abs.L` + 324 certain + 188 ambiguous immediates) | 58 (56 immediates into D, 2 into L; 53 are "ambiguous" by opcode but are pointer arguments by value pattern) |
| ROM pointers in data | 379 known + up to 267 candidates to classify | 29 level-header pointers + up to 29 candidates (T → D/L) |
| IO address constants | 47: 46 in code (7 `abs.L`, 22 certain + 17 ambiguous immediates: sprite 11, palette 9, scroll 6, VRAM 8, inputs 6, $1400xx 6) + 1 in the init image ($140002 at $01E832; not needed if A3 hooks replace every A5+$16C load) | 47 (same) |
| Work-RAM address constants | 0, since the aliasing holds in the emulator (work RAM at chip $040000). Otherwise 93 (+~33 in the init image): 8 `abs.L`, 12 certain + 73 ambiguous immediates (the A5 load $00013A and the SSP $00011A are among them) | same |
| Sound queue (as A3; `jsr abs.W` reaches $0000-$7FFF only) | 97 (hooks anywhere in free chip RAM below $8000) | 97 (hooks in unused 68000 vector slots, e.g. TRAP and user vectors $000080-$0000FF; the game has no TRAP) |
| SR / IPL | as A2 | as A2 |
| Vector table | the HAL's own at $000000 | the image's vector slots are overwritten in place (the game never reads them) |
| **Total, excluding sound** | **≈1,950 (incl. 21 init-image pointers) + classification of ≈455 ambiguous values** | **≈134 (87 relocation + 47 IO) + ≤29 to check** |
| Chip RAM left for HAL, display, graphics, samples | 512 KB - work RAM (64 KB, or 17.5 KB = $1C0000-$1C4601 if the reset clear is shortened by one more patch) - vectors ≈ 448-494 KB | 512 - 136.5 (C + T) - 64 ≈ 311 KB (≈358 KB with a shortened clear) |
| Slow RAM left | ≈16.6 KB + 55.5 KB fill holes | $C00000-$C221FF (136.5 KB) + 55.5 KB fill holes; usable for HAL code, sound data, CPU-drawn assets |

**Recommendation for the A500: B2.**
- It needs about 15× fewer patches.
- Every one of its relocation targets is a block base, a level header, or a record address on a
  regular stride.
- It leaves all 995 references into code untouched.

The cost is about 136 KB more chip RAM than B1. Whether that is affordable is for the graphics-assets
report to decide. If not, B1 is feasible with the same tooling: the decoder already gives every
operand, and the risk is concentrated in the 188 ambiguous immediates and the table entries never
reached.

### 5.4 ROM-image shrink potential (what the big blocks are)

| Block | Bytes | Read in runs | Main readers | What it is |
|---|---|---|---|---|
| C code | 123,134 | 67,614 B executed | - | game code; 37 KB in 39 functions never executed (stage 4+ behaviours, ending?) |
| T $01E1FE-$01E6BD | 1,216 | yes | $004170 (from $0041BE) | HUD/text tables |
| T $01E6BE-$01EAAD (+ 4-byte zero terminator to $01EAB1) | 1,000 + 8 header | yes (once, at reset) | $000190 | initialised-data image copied to $1C0000 |
| T rest to $0221FF | ≈14,100 | 7,384 B (whole T) | $009426, $006092, $0117EA, $007FE0, $019692, $019B38, $0042D4, $002218 | pointer tables, jump tables, actor/AI/animation scripts |
| D $022200-$02FFFF | 56,832 | 0 | - | unknown; no code reference |
| D $030000-$037FFF | 32,768 | 14,208 B | $004550 (display-list builder), $004492, $0042D4 | object/metasprite frame definitions (16×16 piece lists; inferred from the reader) |
| D $038000-$03FFFF | 32,768 | 0 | - | unknown; no code reference |
| D $040000-$041FFF, $047000-$047FFF | 12,288 | 2,158 B | $004C4A | tile maps copied to VRAM by $004C4A (probably fixed screens; inferred) |
| D $042000-$046FFF | 20,480 | 0 | - | unknown; no code reference |
| D $048000-$04AAFF | 11,008 | 1,088 B | $004222, $0042D4 | fixed-slot/HUD metasprite records ($20 stride) |
| D2 $050000-$0576FF | 30,464 | 0 | - | unknown; no code reference |
| L $060000-$0660FF | 24,832 | ≈23,000 B | $004ABC, $004996 | level maps for scenes $10-$22 (column dictionaries: 60 B per 16-px column; one byte per map column) |
| L $066100-$079FFF | ≈81,700 | 0 | - | level maps for later scenes (inferred: similar low-entropy statistics to the read part) |
| L $07A000-$07BD9B | 7,580 | 1,340 B | $004ABC, $004996 | level headers and map columns |
| fill | 73,828 | - | - | $FF; free |

Shrink options:

| Option | Saving | Condition |
|---|---|---|
| Reuse the fill | 72 KB | the $FF holes keep their addresses and hold HAL data (B1, B2). Squeezing them out instead needs a separate delta per block |
| Compress L with a per-stage loader | ≈50 % of 111 KB | L has low entropy: 4.0-4.8 bits per byte, 43-53 % zero bytes. Only one stage's maps need to be resident |
| Drop D2 and the unread parts of D | up to ≈137 KB | **only after a full-game recording proves them unused**; until then they must stay |

Graphics are not in the 68000 ROM. The 3 MB of sprite and 2 MB of tile ROMs are a separate budget
(see gfx-assets).

## 6. Hazards for native execution

These are static facts over the whole code region (36,597 instructions), with dynamic confirmation
where stated.

| Hazard | Finding | Impact |
|---|---|---|
| TAS, MOVEP, CHK, TRAP/TRAPV, STOP, RESET, RTR, ILLEGAL, MOVE USP, MOVE from SR, 68010+/68020-only encodings, scaled index | none | none |
| Self-modifying code / code in RAM | no executed PC outside the ROM in any run; no write to the ROM range observed (the only out-of-map writes are the $083000 ones); no instruction stores into the code range | none. 68020 I-cache safe after one flush at load time |
| Privileged state | always supervisor; 2 SR writes ($000120 `#$2700`, $000186 `#$2400`); 2 RTE ($000100 spurious/unused autovectors, never executed; $000118 vblank) | IPL 4 masks Amiga levels 1-4 (section 5.2) |
| Exceptions | vector table: SSP=$1C3FF0, PC=$00011A, spurious and autovectors 1-5 and 7 → $000100 (bare RTE), level 6 → $000102; the other 54 vectors are 0, so bus/address error, zero divide etc. would jump to $000000 and crash | the HAL installs its own vectors via VBR (A1200) or at $000000 (A500); add catch-all debug handlers |
| Division | 7 DIVU/DIVS ($0035C0, $00432E, $0043CE, $01D496, $01D5C2, $01D7BA, $01D7DE; 4 executed); the zero-divide vector is 0 | arcade-equivalent; no zero divisor seen |
| BCD | 16 ABCD (scores) | identical on 68000/68020 for the defined flags |
| Upper pointer byte | no `andi.l #$00FFFFFF`-style masks; all observed pointer values have high byte 0; no tagged pointers found | safe on 68000 and 68EC020 (both have a 24-bit bus). Unsafe only on 32-bit-bus accelerators (68030+), which are out of scope |
| Timing loops | no register-only delay loops. 25 wait loops, all polling work-RAM words that the vblank changes: A5+$17B2 (15), A5+$17BE (4), A5+$17AE (3), A5+$17AC (main-loop frame sync, 1), A5+$17B4 (1), palette-dirty word A5+$1B6 (1) | speed-independent. Correct as long as the tick handler keeps decrementing the 16 timers A5+$17AC-$17CA |
| IO polling | 1 loop: the Freeze-DIP spin $004D76-$004D80 in the vblank handler (reads IN3 bit 9) | the HAL keeps the bit in its off state |
| Read-back of video/sprite/palette/scroll RAM | none, statically or dynamically. Palette, sprites and scroll are all generated from work-RAM shadows | the HAL never has to emulate read-back |
| Sound latch | write-only. MAME raises a Z80 NMI per write; up to 7 writes per frame; in full1, 459 of the 1,311 frames with writes carry ≥2 non-zero commands | needs the queue patch (A3) to keep every command |
| Writes outside the arcade map | $004C4A writes into $083000-$0830CF (240 word writes over all runs) | keep that chip RAM free (Plan A) or redirect (Plan B) |
| Stack depth | SSP $1C3FF0; minimum SP seen $1C3EC8 (full1, 296 B) and $1C3EE2 (bot 2P, 270 B); about 9.6 KB of never-read work RAM lies below | ample headroom. The 68020 adds 2 B per interrupt frame; HAL interrupt handlers can share the stack |
| 68020 differences | exception frame format (only matters for RTE from real interrupts: fine); instruction timing (the game is timer-driven: fine); no unaligned accesses (they would fault on the arcade); I-cache (no SMC) | none known |
| Code read as data / checksums | none (only the CPU vector fetch at $000078) | patches are safe |

## 7. High-level structure

Static reading of the listing, confirmed by the traces and work-RAM taps.

### 7.1 Reset and main loop

- **Reset ($00011A):**
  1. SSP=$1C3FF0, SR=$2700.
  2. Writes $140006 and $140004.
  3. A5=$1C0000.
  4. Clears $1C0000-$1CFFFF.
  5. Copies the initialised-data image (ROM $01E6BE; one record: length.l, dest.l, then the bytes)
     to $1C0000.
  6. SR=$2400.
  7. Calls main() at $0001C8, which never returns.
- **Vblank (level 6, $000102):** saves all registers, `jsr $004D76`, restores them, writes $140004
  (acknowledge), RTE. $004D76 then does the following, in order:
  1. Spins while the Freeze DIP (IN3 bit 9) is on.
  2. If the per-bank dirty bits in A5+$1B6 are set, copies the palette shadow ($004DD4: three
     512-byte banks from $1C4000/$1C4200/$1C4400 to $100000/$100200/$100400).
  3. If A5+$19E bit 0 is set, copies the sprite list ($004602).
  4. Reads the inputs ($0048F6).
  5. Writes both layers' scroll registers ($004BDE). The values come from A5+$192-$199, with fixed
     offsets -3/-12/-7/-12, masked to 9 bits.
  6. Decrements the 16 software timers A5+$17AC-$17CA.
- **Frame pacing:**
  - main() ends each pass by setting A5+$17AC = 1 and spinning ($001A08/$001A0C) until the vblank
    clears it: one game update per 60 Hz vblank.
  - On overrun the game slows down gracefully, since the vblank work still runs every frame.
  - Scripted sequences wait on the other timers.

### 7.2 Game state machine

main() keeps the scene code in D6 and a phase in D5.

- **Scene codes:**

  | Code | Scene |
  |---|---|
  | $00 | attract |
  | $01 | title/start |
  | $10 | stage 1 |
  | $20 | stage 2 |
  | $21 | stage 3 elevator |
  | $22 | stage 3 hotel |
  | $30, $31, $40, $41, $50, $51, $52, $60, $61, $70 | later stages and sub-areas (not observed) |
  | $100 | ending |

- **Phases:** $10/$20/$30/$40/$50/$60 (init, run, ..., end).
- **Per-scene level maps:** two 16-entry tables of 16-bit offsets in the initialised data (A5+$1E2
  and A5+$202; presumably one per layer, indexed by scene) select map headers in block L. Each offset
  ×2 + $060000 gives a header. They yield 29 distinct headers.

### 7.3 Actor (object) table

- **Layout:** structure-of-arrays in work RAM, **32 slots**, one word per slot per field, field
  stride $40 bytes. Fields:
  - **23 fields** at A5+$488, $4C8, …, $A08 (A5+$488-$A47);
  - **6 fields** at A5+$AF4, $B34, …, $C34 (A5+$AF4-$C73);
  - **5 eight-slot arrays** at A5+$434-$483 (stride $10), plus smaller indexed arrays at
    A5+$3F0-$40C.
- **Access pattern:** code computes `slot*2 + field base` into a data register and uses `0(a5,Dn)`.
  - 2,412 operands have this form.
  - For 2,202 of them, the field base is visible as an immediate within 8 instructions, which is
    how the field list above was recovered.
- **Slot use (taps):** the reads in fields $488/$708/$AF4 cluster at slots 0-5, 8-17, 20 and
  24-31. That fits 32 slots per field; the meaning of the groups was not analysed.
- **Behaviour dispatch:** the actor-update dispatcher $019B64 indexes the 30-entry jump table at
  $020AE2 by type. Two more 24-entry dispatchers ($019C04, $01BA1A) share the table at $020B5A, and
  two 14-entry ones ($009590, $00A6CA) use $0207C0/$0207F8.

### 7.4 Sprite list building and HUD

- **Object sprites:**
  - $004550 (the display-list builder) walks the actors.
  - It expands each object's frame definition (block D, $030000-$037FFF) into 16×16 pieces.
  - It appends 5-byte records to a RAM list at A5+$C7A; the end pointer is A5+$168.
  - When the list is ready it sets A5+$19E bit 0.
- **Upload:** the vblank's $004602 turns each record into one 16-byte sprite-RAM entry (5 words),
  starting at entry 50. It then clears entries up to the previous high-water mark (A5+$C76).
  Observed: entries 50-262, i.e. up to 213 pieces.
- **Fixed-slot sprites:** the HUD, text and fixed objects are written directly into sprite RAM by:
  - $004170 (text, via the tables at $01E1FE);
  - $004492 and $004394 (fixed-slot metasprites). The records come from $030000-$037FFF and
    $048000-$04AAFF, and are read by $004492, $0042D4 and $004222;
  - $0040E0 (clear all).

  They use slots across entries 0-869, so a HAL needs either a full 16 KB sprite shadow or hooks
  on these writers.

### 7.5 Tilemaps and palette

- **Column streaming:**
  - $004996 sets up a level from block L. Each header gives width, height, a 32-bit pointer to a
    column dictionary, then one byte per map column.
  - $004ABC(layer, column) writes one 16-px column into VRAM0/VRAM1 at column & 31, with a 128-byte
    row stride. A column is up to 15 tiles (60 bytes per dictionary column, 2 words per tile).
  - $004C4A copies tile maps into VRAM0/VRAM1 from two sources: block D ($040000-$041FFF,
    $047000-$047FFF; probably fixed screens, by inference) and a work-RAM buffer. It is also the
    source of the stray writes to $083000-$0830CF.
  - $004118 is a generic word fill.
- **Palette:** game code writes only the shadow at $1C4000-$1C45FF and sets dirty bits. The vblank
  is the only palette-RAM writer apart from the boot-time fill.

### 7.6 Sound command sites

- **The latch pointer:** the latch address lives in the global A5+$16C. The initialised-data
  image already sets it to $140002 (ROM $01E832, verifier); it is set again to $140002 at
  $00030A, or to the RAM dummy $1C4600 at $000326 to mute. **A3 hooks that replace
  `movea.l $16C(a5),An` bypass this mute mechanism, so the hook must check A5+$16C** (verifier).
- **95 emission sites** use the shape "load A5+$16C into An, then `move.w src,(An)`":
  - 93 write an immediate command (each site has exactly one write through An);
  - 2 write a value from a ROM table;
  - 92 use A4 and 3 use A0;
  - 64 of the 95 were executed in some run.
- **2 more sites** write $140002 directly: $001CDC (writes 0) and $0050C8 (never executed).
- **Volume:** in full1, writes come from 50 distinct PCs and carry 35 distinct values.
- **No path reads anything back.**

## 8. Open questions and gaps

1. **Stages 4 and later are unobserved**, along with the ending. Missing:
   - 39 functions (37 KB of code);
   - about 107 KB of definition data;
   - about 80 KB of level data;
   - D2 (30 KB).

   A full-game recording would:
   - confirm the jump-table behaviour routines;
   - shrink the "ambiguous" counts for B1;
   - decide whether D2 and the unread parts of D are used.
2. **A500 chip-RAM aliasing** of $080000-$1FFFFF: **closed (emulator evidence)**. The verifier's
   PUAE test on a500 and a500c confirmed it, so work RAM needs 0 patches in Plan B, and every IO
   site (including the init-image latch pointer) is mandatory. A real-hardware check remains
   desirable.
3. **Service/test mode:** the coverage test was inconclusive. It is not needed for the port.
4. **The 188 ambiguous immediates** (B1 only) have not been classified one by one. B2 needs only 53
   of them, all of which look like pointer arguments by value pattern.
5. **Verification done** (2026-11-20, confirmed with corrections; see the status line at the top).

## 9. Reproduction

- **Static analysis:** `tools/.venv/bin/python tools/analysis/code_disasm.py`. It writes:
  - `build/code/listing.asm`;
  - `codemap.tsv`, `functions.tsv`, `jumptables.tsv`;
  - `refs.tsv`, `imm_pointers.tsv`, `pointers.tsv`;
  - `io_sites.tsv`, `hazards.tsv`;
  - `patches_A.tsv`, `patches_B.tsv`;
  - `stats.json`.
- **Dynamic runs:** `tools/analysis/code_cov_run.py`, which wraps `tools/mame/run.py` with
  `tools/mame/lua/code_cov.lua` and streams traces into `code_trace_agg.py`. Outputs go to
  `build/code/runs/<run>/` (`pcs.json`, `taps.tsv`, `romdata.tsv`, `ramuse.tsv`, `fetch.tsv`,
  `events.tsv`, `summary.txt`). Logs are in `build/code/logs/`.
- **Aggregates:** `tools/.venv/bin/python tools/analysis/code_report.py` (about 5 s). It writes:
  - `build/code/report.json`;
  - `build/code/data_ptr_slots.tsv`: every known ROM pointer slot in data, with its source. This
    output was added in attempt 3. It still contains the false positives listed in section 4.1(2),
    which the report removes by hand.
- **Decoder cross-check:** `tools/analysis/code_decoder_check.py` (capstone).
- **Numbers in sections 4.1(3), 5.3 and 5.4:** the block breakdowns, the residual T-block candidate
  scan and the per-block byte statistics come from short ad-hoc scripts over these outputs. Their
  logic is described in the text; they are not stored as tools.

## Addendum: stages 4 and later (full2 recording)

Added 2026-11-20. Details in [full2-coverage.md](full2-coverage.md) section 8; the text above is
unchanged. The game numbers its stages by the high nibble of D6, so Phase 0's "stage 3" ($21 elevator,
$22 hotel) is the end of stage 2; the new data is stages 3-7 ($30-$70) and the ending ($100).
Measured in MAME: `full2_newcode.lua` (opcode reads in the code no Phase 0
run executed, plus `code_cov.lua`'s I/O, ROM-write, unmapped and latch taps) over the whole replay,
and ROM-data reads for frames 42,500-199,089.

- **Coverage:** 34,317 of 36,597 instructions (93.8 %) have now run (Phase 0: 55.1 %). 35 of the
  39 never-executed functions ran, including the five big jump-table routines of 2.3 (the
  later-stage enemy and boss types, as inferred). Still never executed: $0059C6, $0058CA,
  $01D764, $000100 (728 B).
- **No new patch sites (section 5 unchanged).** No new input, VRAM, scroll, palette, sprite-RAM,
  unmapped or ROM-write site. The only new I/O sites are 27 sound-latch stores behind A3 pointer
  loads; all 80 latch-writing stores are covered by A3 or the direct sites. A3: 91 of 95 pointer
  sites have run (never: $0082D6, $008510, $008BC6, $01C302); direct site $0050C8 and A1 sites
  $0058D4, $005982 have never run. Keep them all patched.
- **New scripted waits:** $01C5B8/$01C5E2 (in $01BFB2, end of the car bonus scene) and the loop
  $01B4CC-$01B530 (in $01B48C, start of stage 5). They poll RAM counters like the known waits.
- **Data (2.4, 5.4):** the L tail $066100-$079FFF is now read (81,172 of 81,664 B): it is
  later-stage level data, as inferred. Never read in any run: D2 and the D stretches
  $022200-$030005, $037674-$040133, $0418F0-$042EA5, $0465A0-$0475FF, together 132,572 B
  (129.5 KB, against the up to 137 KB of 5.4). They are
  candidates for the shrink lever of 5.4, with the caveat that full2 is one player with one
  character.
