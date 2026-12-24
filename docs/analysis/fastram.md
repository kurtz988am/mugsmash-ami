# A1200 + fast RAM: how much, how to get the code there, what it buys (M2 step 1, spike F)

Status (2026-11-20): spike done and revised after an independent review, nothing adopted yet.
The review found two errors, both now fixed here: option c's blitter factor (section 4), and a
validation that relied on replay sync alone (section 3.1). A consistency pass at the start of
M2 step 2 (2026-11-21) added the caveats below on the rate model, the all-in-fast build and
real RAM products; no measured figure changed. This document holds no ROM content:
only addresses, counts, sizes and measurements. Scratch work, scripts and builds are in
`build/m2s1/fastram/` (gitignored).

**Since this spike** (M2 step 2, 2026-11-21; m2-design sections 12, 15 and [../m2.md](../m2.md)):
- the display rate was recomputed with the recalibrated demand (section 4, "Not computed yet");
- the renderer's CPU cost per render was measured at about ten times the 15k CCK this spike's
  model assumed, so with all game code and data in fast RAM the renderer's CPU work, not the
  blitter, limits the display rate;
- the author decided that no MMU is assumed: fast RAM is used through relocation (options c
  and a), and option b is not pursued;
- run 2 of the hardware test disk found an LC060 on the TF1260, with its fast RAM at
  $08000020-$10000000.

**How to read the numbers.**
- **Measured (emulated)** = PUAE, cycle-exact, A1200 model, 68EC020 at 14.19 MHz, 2 MB chip RAM,
  plus PUAE's Z2 fast RAM at $200000 (1 MB unless stated; 1 MB and 4 MB gave identical times),
  under the M2 display (8 planes, FMODE 3). Nothing here ran on real hardware.
- **MAME** = counted in MAME 0.289.
- **(est.)** = derived from measurements with a stated model.
- PUAE's 68030 is **not** cycle-exact: a cached register loop runs 10x faster than on the 68EC020
  at the same clock. The 68060 probe ran with its caches off, because the bootblock's CACR value
  means "caches off" on a 040/060. Both were used only for functional tests, never for timing.

**Terms.**
- **Fast RAM**: RAM the custom chips cannot see. The CPU reaches it without waiting for chip-bus
  slots, so it does not compete with the blitter, copper or display.
- **S**: speed factor of the game's logic tick, arcade time / Amiga time (m1.md 4.1). 1.075 is the
  chip-only A1200 with the M2 display; 0.463 is the same while the blitter runs all frame.
- **CCK**: PAL colour clock, 4 CPU clocks; one frame is 71,051 CCK.
- **B1**: relocating the whole program image (code-map.md 5.3), here into fast RAM.
- **Field**: one 4-byte address value in the image that a relocation must change.

---------------------------------------------------------------------------------------------------

## 0. Answer

**Yes, 1 MB of fast RAM is enough for the whole speed gain.** The program image, the game's RAM
and the HAL need about 0.7 MB. Once the CPU stops touching chip RAM, it no longer slows the
blitter, so more fast RAM does not add speed. In this spike's model the blitter alone then limits
the frame rate; with the renderer's CPU cost measured in step 2, the renderer's CPU work limits
it instead (m2-design 15.1). More fast RAM does free chip RAM: with 2 MB the packed tile stores
leave chip RAM too, and with 4 MB the graphics of the whole game stay resident.

| Fast RAM | What fits | Speed (emulated) | Chip RAM freed |
|---|---|---|---|
| 128-256 KB | only option c: work RAM, stack, sprite buffer (80 KB) | S 1.39 alone, 0.70 under blitter load (measured) | 80 KB |
| **1 MB** | the image, all game RAM and the HAL/renderer CPU data (~0.7 MB); ~0.3 MB spare (one area's tile store for most areas) | **S 2.45 alone, 2.39 under blitter load** (measured with the game parts in fast RAM; the HAL, the IO pages and a stand-in renderer still in chip RAM) | ~0.6-0.9 MB |
| 2 MB | + the packed tile stores of the playable content set (~450-604 KB) | same | ~1.3 MB: chip holds only blitter, copper, display and sound output data |
| 4 MB or more | + all areas' tile stores (1.1-1.4 MB), sound source data | same | same; no graphics loading between areas |

**What "fast RAM" means here.** 32-bit RAM without wait states, as PUAE emulates it.
- Real products of that kind: the 32-bit RAM of A1200 trapdoor boards and of accelerators. No
  real board was measured, and a real board may add wait states.
- A 16-bit PCMCIA RAM card does **not** meet the assumption: half the bus width, and Gayle (the
  A1200's PCMCIA controller) adds wait states. It was not measured; it would give less (est.).

**The all-in-fast figures are for the game only.** The measured "both" build (section 2.3) kept
the HAL, the IO pages and a stand-in renderer in chip RAM. The real renderer's CPU work (chain
writes, decode output, its own data) is not in the measured S and blitter rates; section 4's
model charges it as an estimate.

**Expected display rate (est., section 4), double / triple buffering, p50 / p99.** These rates
come from the **demand model of the M2 design's first revision**, before spike W's
recalibration (HUD strips, the minimal planner, measured cache misses and block costs;
m2-design section 9). They compare the fast-RAM profiles with each other; they are not
comparable with m2-design 9.3. The recompute with the recalibrated demand is step-2 work for
T5 (m2-design sections 10 and 12).

| Area | M2 baseline (chip only) | Chip + overlap + logic hooks | Work RAM in fast (c) + overlap | All game code and data in fast |
|---|---|---|---|---|
| stage 1 ($10) | 16.7 / 7.1 | 25 / 12.5; triple 31 / 16 | 25 / 16.7; triple 34 / 20 (with hooks) | 25 / 16.7; triple 37 / 22 |
| stage 5c ($52) | 12.5 / 4.2 | 25 / 10; triple 25 / 11 | 25 / 10; triple 28 / 15 | 25 / 16.7; triple 30 / 17 |
| stage 7 ($70) | 25 / 12.5 | 25 / 16.7; triple 40 / 24 | 25 / 25; triple 44 / 26 | 25 / 25; triple 48 / 29 |

**How to get the code there**, cheapest first:
1. **Option c, work RAM + stack + sprite buffer** (128 fields, every value in the work-RAM range;
   Phase 0 counts 73 of the 93 code operands as "ambiguous by opcode"): removes 43 % of the
   slowdown under blitter load. Works on every fast-RAM machine, including the stock 68EC020.
   It passed the same acceptance test as option a (section 3.1).
2. **Option a, B1 whole-image relocation**: 2,289 fields plus the 128 of option c. In this spike
   it ran through the whole M1 stage-1 scenario in exact replay sync with MAME and with the same
   game state at all 29 reference dumps, with the old chip locations filled with ILLEGAL words.
   Only part of the game's code has been validated so far (section 3.1). Needed on CPUs
   without an MMU: the stock 68EC020, the 68020 of the author's A500 accelerator, and any
   EC030/EC040/EC060.
3. **Option b, MMU remapping**: zero game patches. It needs an MMU (68030, LC040/LC060, full
   040/060) and about 300-500 lines of HAL code (est.). PUAE's 68030 MMU remapped a page correctly
   in a probe. *Not pursued:* the author decided on 2026-11-21 that no MMU is assumed (m2-design
   12).

---------------------------------------------------------------------------------------------------

## 1. What can move, what must stay in chip RAM

**Must stay in chip RAM**: everything the blitter, copper, display or Paula read or write. In the
M2 map (m2-design 7):
- display bitmaps A and B (2 x 104 KB);
- the clean background (104 KB);
- copper display lists and chain buffers (40 KB);
- the sprite tile cache (160 KB), the composed-object cache (88 KB) and the composite cell cache
  (128 KB);
- sound: Paula's output buffers. The source samples can be in fast RAM if the CPU mixes them (M5);
  the mixed output still goes to chip RAM, and the blitter time those writes cost is unmeasured.
- Total **728 KB** without the sound output buffers, whose size M5 sets; plus 104 KB with
  triple buffering.

**CPU-only** (can move to fast RAM), about **1,300 KB** in the M2 map:

| Item | Range (arcade/M2) | Bytes |
|---|---|---|
| Program image (vectors, code, tables, data, fill) | $000000-$07BD9B | 507,292 (512 KB as one block) |
| VRAM incl. the stray-write area | $080000-$0830CF | 12,496 |
| Scroll, palette, latch and input pages | $0C0000, $100000, $140000, $180000 | 1,560 (4 pages of 4 KB with an MMU) |
| Work RAM incl. stack and palette shadow | $1C0000-$1CFFFF | 65,536 (live part 17,922) |
| Sprite buffer (patch A1) | $1D0000-$1D3FFF | 16,384 |
| **Game total** | | **603,268 (589 KB); 608 KB with 4 KB MMU pages** |
| HAL and renderer code and data, status block | $100800-$10FFFF, $1FF000 | 66 KB |
| Renderer CPU data: VRAM shadows, cell hash, dirty bitmaps, state, blank-tile flags | | 28 KB |
| Packed tile stores S1-S3 | | 604 KB (playable set ~450 KB) |

**Address spaces.**
- **68EC020 (stock A1200), 24-bit bus.** Trapdoor fast RAM sits at $200000-$9FFFFF and PCMCIA RAM
  at $600000 (16-bit, at most 4 MB, and it clashes with more than 4 MB of trapdoor RAM). Image
  pointers keep a zero top byte. Tested: image at $280000, work RAM at $220000, sprite buffer at
  $230000, all inside 1 MB at $200000. The 16-bit PCMCIA case was not measured.
- **68030/040/060 boards** usually put 32-bit fast RAM at $08000000 or higher.
  - Phase 0 found no `andi.l #$00FFFFFF`-style masks and no tagged pointers (code-map 6).
  - Tested: B1 with the image at $40100000 (top byte $40) on PUAE's 68030 with Z3 RAM. It ran in
    exact replay sync through the same scenario and passed the full state compare of 3.1, so
    the exercised code does not depend on the top byte.
  - The game compares pointers signed in places (for example in the sprite-list upload), so fast
    RAM must lie below $80000000. That holds for $08000000 and $40000000.
  - With an MMU the logical addresses stay at their arcade values, so the question disappears.
- **Exec's memory list** gives the fast RAM ranges. The probe payload walks it from the boot
  payload before taking over the machine. It worked on the emulated 68EC020 (Z2 at $200000),
  68030 (Z2 and Z3 at $40000000) and 68060 (Z3).

---------------------------------------------------------------------------------------------------

## 2. Where the slowdown comes from (measured)

### 2.1 Cost of one chip access (probe payload `fbench`, emulated)

Kernels run with code and data in chip or fast RAM, with the blitter idle or running copper-chained
ABCD blits all frame (BLTPRI off). Values are CCK per kernel pass.

| Kernel | chip / chip | code fast | data fast | fast / fast |
|---|---|---|---|---|
| straight-line register code, 1,050 longword fetches | 2,782 (blitter: 6,225) | 1,118 (1,157) | - | - |
| cached loop, 900 data accesses | 2,224 (5,294) | - | 989 (1,037) | - |
| mixed straight-line: 1,050 fetches, 840 data accesses | 4,754 (11,056) | 3,274 (6,139) | 3,758 (7,230) | 1,646 (1,679) |
| cached loop, 400 long writes | 1,021 (2,410) | - | 506 (551) | - |

- **One chip access costs about 1.3-1.6 CCK more than fast RAM** with the blitter idle, and
  **4.6-4.8 CCK more** while the blitter runs. Instruction fetches and data accesses cost about
  the same.
- **From fast RAM the CPU does not notice the blitter.** The mixed kernel runs 2 % slower under
  blitter load.
- **The blitter keeps its full speed:** 12,650-13,000 words per frame with the CPU in fast RAM,
  against 10,140-10,190 with the CPU in chip RAM.

### 2.2 The game's memory accesses (MAME, m1_stage1, frames 760-4360)

These are 32-bit-bus data accesses per frame. Polling in the frame-wait loops is excluded (idle
time). The tick averages 52.3k arcade cycles per frame, the vblank body 9.7k.

| Region | Logic tick | Vblank body |
|---|---|---|
| work-RAM globals $1C0000-$1C2FFF and palette shadow $1C4000-$1C45FF | 958 (42.7 %) | 397 (46.2 %) |
| stack $1C3000-$1C3FFF | 1,130 (50.4 %) | 94 (10.9 %) |
| ROM data, blocks T / D / L | 75 / 52 / 1 (5.7 %) | 0 |
| sprite RAM | 23 (1.0 %) | 362 (42.0 %) |
| video, scroll, palette, latch, input registers | 4 (0.2 %) | 7 (0.8 %) |
| **Total** | **2,243 (0.043 per arcade cycle)** | **860** |

Correction after review: MAME's 68000 writes the low word of a long first when it pushes or
writes with predecrement. The first count paired the two word halves of a long only in
high-word-first order, so it counted most long stack writes twice. The recount pairs both
orders within one aligned long (a word pairs at most once). It gives the table above, the same
as the reviewer's count; the first count was 2,428 / 886, stack 1,315 / 120.

Instruction fetches cannot be tapped in MAME. Phase 0's I-cache model of the stage-1 trace window
(cpu-budget 7: 450k misses in 12.1M busy cycles) gives about 0.037 missed longword fetches per
arcade cycle, about 1,940 per frame here.

### 2.3 The game with parts moved to fast RAM (timing builds, emulated)

Setup: the M1 stage-1 exact-replay timing build with the M2 prototype's stand-in renderer
(build/m2-proto), 3,601 ticks of gameplay (vbl 760-4360).
- "Blitter load" = ABCD blits all frame. The blitter rate is measured while the game runs.
- **Every build stayed in exact replay sync with MAME:**
  - 4,090 ticks to vbl 4,401, every tick ending at the same vbl as in MAME;
  - all 312 interrupt-point bodies matched their register and timer hash;
  - no crash.
- Replay sync alone does not prove a relocated build correct (3.1). The acceptance builds of the
  three fast-RAM rows (the same code plus a mirror, a poison fill and halts for dumps) also gave
  the same game state as MAME at all 29 reference dumps.
- S is exactly reproducible for the same disk. A small boot-time change (such as the poison
  fill) moves it by up to 0.6 %, so its third decimal is not significant.

| In fast RAM | Fields patched | S, blitter idle | S, blitter load | Blitter words/frame | Tick busy, median / max (load) | VERTB handler CCK, idle / load |
|---|---|---|---|---|---|---|
| nothing (M1/M2) | 0 | 1.075 | 0.463 | 10,164 | 49.4 / 65.0 % | 2,790 / 6,633 |
| work RAM + stack + sprite buffer (c) | 128 | 1.387 | 0.701 | 12,163 | 32.5 / 43.9 % | 1,686 / 2,546 |
| program image only (B1) | 2,289 | 1.649 | 0.896 | 10,310 | 25.7 / 33.5 % | 2,649 / 6,154 |
| both | 2,417 | **2.452** | **2.394** | **12,951** | **9.5 / 12.8 %** | 1,522 / 2,054 |

The free blitter rate (CPU off the chip bus) is 12,960 words per frame. In the last row, the HAL,
the IO pages and the stand-in renderer were still in chip RAM.

### 2.4 Decomposition

Time per arcade cycle is 1/S. Under blitter load the chip-only build loses
1/0.463 - 1/1.075 = 1.23 units against the idle blitter.
- **Moving the work RAM** removes 0.52 of them (**43 %**).
- **Moving the image** removes 0.72 (**58 %**).
- The two parts add up within 2 %. What is left in the "both" build (0.01) is IO and HAL.
- **By access type** (the image part minus ROM data, via the MAME mix of 2.2):
  - **instruction fetches about 56 %**;
  - **data about 44 %**: stack 23 %, work-RAM globals 19 %, ROM data 2.5 %, sprite and IO
    0.5 %.
- **With the blitter idle**, 56 % of the chip-only tick time is waiting for the chip bus
  (1/1.075 - 1/2.452).
- **Cross-check (est.):** the per-access costs of 2.1 times the counts of 2.2 explain 42 % of the
  idle tick time, against 56 % measured. So the counts or the costs are about 33 % low.

---------------------------------------------------------------------------------------------------

## 3. The options

| Option | Game patches | Works on | Speed (measured) | Cost | Risk |
|---|---|---|---|---|---|
| c: work RAM + stack + sprite buffer | 128 fields (93 code operands, all values in $1C0000-$1CFFFF; init-image destination; 34 init-image pointers) + A1's 11 re-targeted | any fast RAM | S 1.39 / 0.70; blitter 0.94x per frame, 0.82x while the CPU works (section 4) | small (a B2-sized job) | low: passed the acceptance test (3.1); 86 of 93 operands ran in MAME |
| c2: c + blocks D, D2, L (Phase 0's B2) | + 87 | any | +1-2 % over c (est.: ROM data is 5 % of data accesses, T stays) | small | low; not worth it alone |
| a: B1 whole image + c | 2,417 fields | any, incl. 68EC020 and 68020 | S 2.45 / 2.39; blitter 1.0x | table tooling, validation runs | medium: validated on one scenario (3.1) |
| b: MMU remap | 0 | 68030, LC040, LC060, full 040/060 | as a (est.) | HAL MMU code per CPU family (3.2) | medium: CPU-specific code, real-hardware details |

### 3.1 B1 with tooling (the experiment)

**The relocation list** (`b1list.py`). Phase 0's tables, plus five rules this spike found. Every
rule can be applied by a script:
- **Code operands: 1,474.**
  - 991 abs.L operands, 324 `movea.l` immediates, and 159 of the 188 ambiguous immediates.
  - **Kept as numbers:**
    - all 21 `cmpi.l`. 20 of them compare a word value (sign- or zero-extended), so the
      immediate is a number. The one at $00AB2A compares a long table entry, which holds either
      a small number or a pointer, with $1F180 (a T address) to tell the two apart. Left
      unrelocated it still works, because every relocated pointer lies above $1F180 and the
      numbers in that table stay below it (checked in review);
    - 6 `andi.l` masks;
    - 2 `addi.l` of A5 offsets.
- **Data: 815.**
  - 350 table slots in block T (Phase 0's slots minus its 9 false values);
  - 29 level headers, the 3-entry table at $020884, the 21 init-image pointers;
  - **412 slots from a wider table extension.**
    - Phase 0 extended its pointer tables only over even values.
    - Tables at $0215C0-$021667 and $02173A-$0217C2 hold odd byte pointers.
    - Accepting odd values adds 338 odd and 74 even slots. The walk accepts only values in
      $01E1FE-$07BD9B (data targets, not code).
- **Left as they are:** the 27 slots Phase 0 found in block D (small values), and the residual
  candidates.

**Result.**
- The image ran at $280000 (68EC020, 24-bit) and at $40100000 (68030, 32-bit), with nothing of the
  image in chip RAM.
- Both runs stayed in **exact replay sync through m1_stage1**: boot, title and stage 1, 4,401
  vbls. Both also passed the acceptance test below.

**How the miss was found** (this is the automatable part).
1. The first list lost sync at vbl 346-564.
2. A build with a "safety copy" of the unrelocated image in chip RAM stayed in sync, because a
   missed pointer then reads correct data. That proved the misses were pointers, not wrong
   patches.
3. Zeroing quarters of the safety copy found the region in 5 rounds of 4 builds (about
   5 minutes per round). The rule above followed.

**How much of the classification is automatic.**
- Of the 188 ambiguous immediates, 168 have now run in MAME (Phase 0 runs plus full2). But the
  decisive evidence was static: what produces the compared or added value, plus value patterns
  such as odd text pointers, block bases and record strides.
- Runtime traces were not needed for the code operands.
- For data, MAME's read logs only show that 553 of 855 loose T candidates were read by some long
  read. That is weak evidence; the Amiga runs decided (replay sync and the acceptance test
  below).

**The acceptance test for fast-RAM builds** (`fcheck.py`, `fcompare.py`, `facc.sh`).

Replay sync alone is not enough. It checks the CPU registers and timers at the 312 interrupt
points and the tick ends, so it misses a relocation error whose effect never reaches them. The
review showed this with two dropped fields that kept replay sync (the controls in the table
below). A fast-RAM build is therefore accepted only when one run passes three checks:
1. **Replay sync**, as before.
2. **Full state compare** with MAME's 29 reference dumps, over M1's lockstep regions (VRAM,
   scroll, palette, sprite RAM, work RAM).
   - Chip dumps do not contain fast RAM. At each harness halt, the HAL copies the fast work RAM
     and sprite buffer to their old chip addresses ("mirror").
   - In the work RAM, a differing long is accepted only if it is exactly a relocated pointer: a
     work-RAM, sprite-buffer or image address moved by the build's own offset.
3. **Poison fill and write check.**
   - After unpacking, the HAL fills the old chip locations of everything moved with ILLEGAL
     words ($4AFC). A missed pointer then reads wrong data or crashes, instead of finding a
     correct old copy.
   - Before each mirror copy, the HAL counts the longs in the old work-RAM and sprite-buffer
     locations that no longer hold the poison, and it fills them again after the halt. The old
     image area is checked in the dumps.
   - So a missed pointer used for a write shows up even when the game state stays right.

Results (emulated, m1_stage1, 4,401 vbls, 1 MB Z2 fast RAM unless stated):

| Build | Replay sync | Dumps with equal state | Dumps with poison intact |
|---|---|---|---|
| option c, blitter idle and under ABCD load | yes | 29 / 29 | 29 / 29 |
| image only (B1) | yes | 29 / 29 | 29 / 29 |
| B1 + c, blitter idle and under ABCD load | yes | 29 / 29 | 29 / 29 |
| B1 + c at $40100000, 68030 with Z3 RAM | yes | 29 / 29 | 29 / 29 |
| control: option c without the operand at $0020E2 | yes | 25 / 29: palette wrong at vbl 10-120 | 4 / 29: 8 longs written at $1C4400 from vbl 10 |
| control: B1 + c without the data pointer at $0029D8 | yes | 26 / 29: 859 BG VRAM bytes wrong at vbl 180-300 | 29 / 29 (this miss only reads) |

- "Replay sync" here: 4,089-4,090 ticks to vbl 4,401, all 312 interrupt points matched, no
  crash. At every dump the tick count equals MAME's, after M1's documented offset of 1 from
  vbl 540.
- The compare accepted 986 relocated work-RAM pointers, 27 sprite-buffer pointers and (B1) 951
  image pointers, summed over the 29 dumps.
- Controls of the compare itself:
  - a byte flip and a relocated pointer off by 2, planted in the vbl-1200 dump, were both
    reported;
  - a wrong work-RAM or image offset gives 0 / 29.
- The build hooks leave the timing builds of 2.3 byte-identical. The test costs about 1 minute
  per build.
- **Limits.**
  - It covers only the code and data the scenario uses (see below). In the review, two other
    dropped fields (an odd byte-pointer slot and an init-image pointer) changed nothing in this
    scenario.
  - A number wrongly relocated into a value that looks like a relocated pointer is accepted,
    because the compare recognises a relocated pointer only by its value (MAME's value plus the
    build's offset). The B1 replay hash has the same blind spot, because it subtracts the image
    base. Such an error shows only through its effects.
  - Reads of old locations also show only through their effects; the poison makes them wrong
    data.
- **Step 2 should use this test for every fast-RAM profile.**

**Still open: the code and data this scenario never touched.** That is most of the game's code
(the scenario ends early in stage 1), 20 ambiguous immediates that never ran anywhere, and the
412 rule-based slots. Validation tools, cheapest first (est.):
1. **MAME mirror test over full2** (all 7 stages, about 1 day of tooling).
   - Relocate only the data pointers to an unmapped mirror range that a Lua read tap serves from
     the ROM, and trap data reads of the original T/D/L range.
   - Every missed or extra pointer then shows up with its PC.
2. **Trap build on PUAE's 68030** (not cycle-exact, but the replay does not depend on timing).
   - The MMU marks the old image range invalid, so the first stray access faults with PC and
     address.
   - It covers only the Amiga scenarios.
3. **Amiga-side replay of full2** (inputs and interrupt points for 199k vbls): the largest job.

**Runtime:**
- The table is generated from the user's ROM at build time and travels on the built disk, like
  the other patch lists.
- The HAL applies it at boot with the fast RAM base it finds (delta = base). So one disk works on
  any fast RAM location.

### 3.2 MMU remapping: what the HAL needs

- **CPU and MMU detection.** KS 3.1 reports a 68060 as a 68040 without 68060.library, so detect
  it through MOVEC PCR. Then test the MMU by mapping one page, as the probe does. The EC030,
  EC040 and EC060 have no MMU.
- **Tables in fast RAM.**
  - The game's 152 logical pages of 4 KB are mapped to fast RAM, everything else identity-mapped.
    - The 68030 uses short descriptors with early termination (as the probe).
    - The 040/060 use three levels with 4 KB or 8 KB pages.
  - Cache modes:
    - chip RAM non-cacheable (the blitter writes it);
    - custom chips and CIAs cache-inhibited and serialized (TTRs on 040/060);
    - fast pages copyback on 040/060.
- **The chip RAM under the remapped pages** (608 KB) is reachable only through an alias (for
  example logical $00200000+ on a 32-bit CPU). The renderer puts DMA data there by physical
  address.
- **The palette page $100000 also holds the HAL entry** (fixed at $100808/$10080C for patch H1).
  Map that page to fast RAM together with the HAL code, or move the HAL entry, which is a build
  constant.
- **Cache maintenance** for the replay breakpoints: CINVA/CPUSHA on 040/060 instead of the
  68020's CACR bit.
- **The 060 itself.** The bootblock leaves CACR = $0809, which on a 040/060 means caches off, so
  the HAL sets 060 caches and PCR itself. The game uses none of the 060's unimplemented integer
  instructions (code-map 6).

---------------------------------------------------------------------------------------------------

## 4. Display rate per area (est.)

**Model:** `build/m2s1/fastram/scripts/fbudget.py`.
- It is the design's model2 (`build/m2-proto/budget_model.py`: demand, areas, front-end 15k CCK
  per render, cache misses 3/10 %), with the CPU side replaced per profile.
- **Its demand side is the first revision's, from before spike W's recalibration.** Spike W
  (run in parallel with this spike) replaced it with an offline replay of the recorded game:
  HUD strips, the minimal planner, measured cache misses and block costs (m2-design section 9).
  So every rate in this section uses the pre-recalibration demand model. The rates compare the
  profiles with each other, not with m2-design 9.3.
- The chip row reproduces the closed-form table of the design's first revision (its section 9,
  computed by `budget_model.py`). That table is gone from m2-design: its 9.2 is now the table
  of model inputs, and 9.3 holds the recalibrated closed form.
- **Not computed yet:** the fast-RAM profiles with the recalibrated demand. In particular,
  whether "all, free, triple" comes close to the offline model's "blitter never waits" ceiling
  (a mean of 30.2-36.6 renders per second in stages 1-6, m2-design 9.3) is open. T5 recomputes
  the profiles in step 2 with the inputs below (m2-design sections 10 and 12). *Done in step 2*
  (m2-design 15.1, est.): "all, free, triple" gives 31.8 renders per second over all gameplay
  with the step-1 CPU costs, and 21.5 with the CPU costs measured on target (17.4 with double
  buffering). *T6, final* (frame model 2, the costs refitted with the render CPU clock, m2-design
  9.5): 31.6 with the step-1 costs; **20.7** with the measured costs (17.3 with double buffering;
  2P 13.6 / 11.7).
- **Inputs** (measured, section 2.3), recomputable when the recalibration changes the demand
  side:

| Profile | S alone | S under blitter | Blitter while CPU works | Body vs chip | Renderer CPU vs chip (est. = tick) |
|---|---|---|---|---|---|
| chip | 1.075 | 0.463 | 0.79 (measured 0.784-0.787) | 1 | 1 |
| c | 1.387 | 0.701 | 0.82 (measured 0.821-0.828; the frame average 0.939 is not it) | 0.55 | 0.775 |
| image only | 1.649 | 0.896 | 0.796 (frame average; the two methods give 0.80-0.83) | 0.94 | 0.652 |
| all | 2.452 | 2.394 | 0.999 (measured 0.989-0.993), minus 2 % for the renderer's own chip writes (est.) | 0.49 | 0.438 |

The "all" row was measured with the HAL, the IO pages and a stand-in renderer still in chip RAM
(section 2.3). The real renderer enters only through estimates: its CPU time through the last
column (taken equal to the tick's factor) and its chip accesses through the 2 %.

**The blitter factor is the one while the CPU works** (corrected after review).
- The model needs the blitter's rate while the CPU runs game work: the VERTB handler, the vblank
  body and the logic tick. The first version of this spike used the whole-frame average.
- For option c that was wrong. The game's frame wait spins in fast RAM there, so outside the
  CPU work the blitter runs at its free rate. The frame average (12,163 / 12,960 = 0.939)
  therefore overstates the factor.
- `bfactor.py` measures it from the per-frame logs of the "blitter load" runs of 2.3. Per frame,
  blitter words = r_wait x (frame - CPU work) + r_cpu x CPU work, where CPU work = that frame's
  VERTB handler time plus the busy time of the ticks that ended in it. Two methods:
  - two windows: solve the equation for the start screen (vbl 20-115, little CPU work) and the
    gameplay window (vbl 760-4360) together;
  - regression of words on CPU work over the 3,601 gameplay frames.

| Profile | Frame average | Two windows (rate while waiting / while working) | Regression (slope words per CCK, r) |
|---|---|---|---|
| chip | 0.784 | 0.780 / 0.787 | 0.784 (+0.0001, r = 0.00) |
| c | 0.939 | 1.001 / **0.821** | **0.828 ± 0.013** (-0.031, r = -0.21) |
| image only | 0.795 | 0.780 / 0.828 | 0.800 (+0.001, r = 0.02) |
| all | 0.999 | 1.000 / 0.993 | 0.989 (-0.002, r = -0.01) |

- Only option c has a real slope. In the chip and image-only profiles the frame wait also uses
  the chip bus, because it polls the work RAM in chip RAM. In the "all" profile nothing of the
  game does. So the frame average applies to those three.
- The c rows below use 0.82 (the first version used 0.939). The display rate falls at p99 in the
  busier areas, and with triple buffering.

**Schedulers:**
- "seq" = time-sliced (M2 baseline);
- "ovl" = overlap with a deadline at 95 %, using the profile's factors;
- "free" = no slicing (the blitter runs all frame beside the CPU). "Free" is valid only for the
  "all" profile.

**Display rate, Hz, p50 / p99** (est.; pre-recalibration demand model, see above):

| Case | stage 1 | 2a | 3b | 4a | 5c | 6b | 7 |
|---|---|---|---|---|---|---|---|
| chip, seq (M2 baseline) | 16.7 / 7.1 | 16.7 / 6.2 | 16.7 / 6.2 | 16.7 / 7.1 | 12.5 / 4.2 | 16.7 / 4.5 | 25 / 12.5 |
| chip, ovl + hooks | 25 / 12.5 | 25 / 12.5 | 25 / 12.5 | 25 / 12.5 | 25 / 10 | 25 / 10 | 25 / 16.7 |
| chip, ovl + hooks, triple | 31 / 16.4 | 33 / 13.9 | 29 / 13.4 | 28 / 16 | 25 / 11.3 | 26 / 11.4 | 40 / 24 |
| c, seq | 16.7 / 10 | 25 / 8.3 | 16.7 / 8.3 | 16.7 / 10 | 16.7 / 7.1 | 16.7 / 7.1 | 25 / 16.7 |
| c, ovl | 25 / 16.7 | 25 / 12.5 | 25 / 12.5 | 25 / 16.7 | 25 / 10 | 25 / 10 | 25 / 25 |
| c, ovl + hooks, triple | 34 / 19.7 | 36 / 16.9 | 31 / 16.1 | 31 / 18.8 | 28 / 14.8 | 29 / 14.8 | 44 / 26 |
| image only, ovl | 25 / 16.7 | 25 / 12.5 | 25 / 12.5 | 25 / 16.7 | 25 / 12.5 | 25 / 12.5 | 25 / 25 |
| all, free | 25 / 16.7 | 25 / 16.7 | 25 / 16.7 | 25 / 16.7 | 25 / 16.7 | 25 / 16.7 | 25 / 25 |
| all, free, triple | 37 / 22 | 40 / 19.2 | 34 / 18.2 | 33 / 21 | 30 / 17.1 | 32 / 17 | 48 / 29 |

**Reading.**
- **In this model every fast-RAM profile is blitter-bound** (with the measured front end of
  step 2 it is not: m2-design 15.1). Blitter capacity is 55-57k CCK per frame with all
  game code and data in fast RAM and 50-53k with option c, against 32-39k in the M2 baseline and
  48-51k with overlap and hooks.
- **Double buffering rounds most p50 cases to 25 Hz.** The gains show at p99 and with triple
  buffering.
- **Option c with overlap matches the "all" result at p50, not at p99** (10-12.5 Hz against
  16.7 Hz in the busier areas). Its CPU runs at 0.505x and the blitter at 0.82x while both work,
  against 0.43x and 0.79x on chip only. The tick still stretches 2x, so the deadline
  logic stays, and p99 ticks without hooks come close to it (CPU share up to 55 %).
- **"All in fast" needs neither time slicing nor the logic hooks.** CPU work is 15-33 % of a frame
  at 2.4x the arcade speed. The only remaining levers are on the demand side: dirty skip,
  combined restore, and triple buffering, which the freed chip RAM now pays for.

---------------------------------------------------------------------------------------------------

## 5. The author's machines and the A500 profiles

- **A1200 + TerribleFire TF1260** (68060 without FPU, 128 MB).
  - Size is no issue.
  - "Without FPU" means an LC060 (MMU, option b) or an EC060 (no MMU, option a). The test disk
    must tell which. *Since answered:* run 2 found an LC060; fast RAM is still used by
    relocation (option a), since no MMU is assumed.
  - The CPU part of a frame becomes small: logic about 1-5 % of a frame (est.; PUAE's 060 is not
    cycle-exact).
  - In this model the display rate is then the blitter-bound "all" row of section 4, the same as
    a 68EC020 with fast RAM. With the front end measured in step 2 a 68EC020 is limited by the
    renderer's CPU work, which a 68060 should run much faster; the 68060's rate is not computed
    (m2-design 15.4). More than the blitter allows would need the CPU to draw or restore into
    chip RAM itself, beside the blitter (M7 idea, est.).
  - Real-hardware unknowns: the board's RAM base, booting KS 3.1 from a bootblock without
    68060.library, and cache setup.
- **A500 + Classic 520** (68020 at 25 MHz, 8 MB fast, KS 3.1).
  - There is no MMU, so the route is option a: B1 into fast RAM, plus the A500's 47 mandatory IO
    patches (aliasing, code-map 5.3).
  - **This changes the A500 picture:**
    - the program image and work RAM leave the 512 KB chip RAM;
    - all packed graphics of the game (1.1-1.4 MB) fit in fast RAM;
    - only bitmaps and decoded caches need chip RAM (about 350-450 KB at 4-5 planes, est.).
    - So the "reduced asset set" that Phase 0 required for the A500 is probably not needed there.
  - CPU about S 4 (est.: 2.45 x 25/14.19, if the board's RAM has no wait states); the OCS blitter
    stays the limit.
- **A500 stock** (68000, 512 KB chip + 512 KB slow RAM, KS 1.2; also the A500 above with the
  Classic 520 disabled).
  - Slow RAM at $C00000 sits on the chip bus (cpu-budget 7), so moving code or data there buys no
    speed; it only frees chip RAM.
  - The B1 result here makes B1 a realistic choice for M8: it frees about 136 KB more chip RAM
    than B2, at the cost of the 2,289-field table and the validation of 3.1.

---------------------------------------------------------------------------------------------------

## 6. What this means for M2 (step 2)

1. **Keep CPU-only data relocatable.**
   - `m2map.i` should tag each region as chip-required or CPU-only (section 1).
   - The renderer should reach CPU-only data through symbols only, never assuming it is chip RAM.
2. **Make the HAL's game constants build symbols:** GAME_WRAM, SPRBUF, GAME_RESET, GAME_VBLANK and
   the image base. Today they are fixed in hal.s.
3. **Make the replay register hash relocation-aware** on both sides (build and HAL): map relocated
   ranges back to arcade values. Done in this spike's copies; about 10 lines each.
4. **Fast-RAM lockstep and acceptance test** (3.1).
   - Chip dumps no longer contain the moved game pages. Debug-halt builds of a fast profile
     copy them to their chip addresses at each halt: the work RAM and sprite buffer (80 KB) in
     this spike's builds. The image needs no copy, because the game does not write it.
   - The alternative is a fast-RAM read path in the harness; PUAE's libretro interface exposes
     only chip RAM.
   - Accept a fast-RAM build only after replay sync, the full state compare and the poison
     write check (3.1), not after replay sync alone. `fcheck.py` (HAL and build hooks) and
     `fcompare.py` hold a working version to port into m2.py / m2run.
5. **Record exec's fast-RAM ranges at boot** (the memory-list walk of the probe). M2 itself does
   not use them.
6. **Scheduler.**
   - Take the overlap mode's CPU slow-down from a profile value instead of the fixed 0.43: 0.505
     for option c, 0.98 for "all". The same goes for the blitter's factor while the CPU works:
     0.79 chip only, 0.82 for option c, 0.99 for "all" (section 4). For option c it is not the
     frame average.
   - Add a "free" mode (no BLTEN pause) for the all-fast profile.
   - **Recompute section 4's rates with the recalibrated demand** (T5, m2-design section 12),
     with the inputs of section 4 and the real renderer's measured CPU costs once they exist.
7. **Work breakdown: a fast-RAM profile after the M2 baseline**, in this order:
   1. option c (cheap, passed the acceptance test of 3.1);
   2. B1 with load-time relocation, the acceptance test of 3.1, and one of the wider validation
      tools of 3.1;
   3. an MMU HAL, if the TF1260 has an LC060. *Dropped:* no MMU is assumed (the author's decision
      of 2026-11-21, m2-design 12).

---------------------------------------------------------------------------------------------------

## 7. Open issues

- **All Amiga figures are emulated (PUAE).** Real trapdoor boards may have wait states, so the
  gains may be smaller. PCMCIA (16-bit) RAM was not measured.
- **The real-hardware check is the hardware test disk of spike H** ([../hwtest.md](../hwtest.md)),
  not this spike's probe. The disk already measures chip vs fast RAM contention on the
  author's machines: four CPU workloads in every RAM type the machine has, alone and while the
  blitter runs, and the blitter's speed against each (its CPU and BLR lines). Run 2 (A1200 +
  TF1260) and run 4 (A500 + Classic 520) cover fast RAM; run 1 (stock A1200) settles the
  chip-only figure, risk R6 of m2-design.
- **The rate tables (sections 0 and 4) use the pre-recalibration demand model;** the recompute
  with spike W's demand was left to step 2 and is done there (T5, then T6 with the measured CPU
  costs; m2-design 15.1 and section 4 above).
- **The all-in-fast build kept the HAL, the IO pages and a stand-in renderer in chip RAM**
  (2.3). A build with the real renderer is measured only after the M2 baseline (m2-design 12).
- **B1 and option c are validated on one scenario only** (3.1). The acceptance test also has
  blind spots (3.1, limits).
- **The probe `fbench` is scratch.**
  - `build/m2s1/fastram/src/fbench.s` boots from the project's bootblock and reports the CPU
    flags, the memory list, MMU presence (68030 only) and the chip/fast costs with and without
    the blitter.
  - On a 040/060 it runs with caches off, and its MMU probe covers only the 68030. The
    hardware test disk sets the caches through `src/hal/cpu.s` instead.
  - Moving it to `src/test/` is the author's call; real hardware does not need it.
- **No accelerator timing exists here:** PUAE's 68030 is not cycle-exact, and the 68060 probe ran
  uncached.

---------------------------------------------------------------------------------------------------

## 8. Files and re-run

All under `build/m2s1/fastram/` (gitignored). Each timing run takes about 1 minute; run at most 4
at once.

```sh
PY=tools/.venv/bin/python
F=build/m2s1/fastram
# probe payload: chip vs fast costs, memory list, MMU (any PUAE core options)
$PY $F/scripts/fbench.py z2_1m puae_fastmem_size=1            # -> $F/fbench/z2_1m.json
$PY $F/scripts/fbench.py c030_z3 puae_cpu_model=68030 puae_z3mem_size=8
# MAME access mix (headless): m1_stage1 inputs, frames 760-4360 -> $F/mame_acc/acc.tsv
M1_INPUTS=$PWD/build/m1/ref/m1_stage1/inputs.txt M1_DUMP_AT= M1_SNAP=0 CPU_SNAP=0 CPU_BOT=0 \
  ACC_FROM=760 ACC_TO=4360 $PY tools/mame/run.py --pre-lua $F/lua/acc_count.lua \
  --lua tools/mame/lua/m1_scenario.lua --out $F/mame_acc --frames 0 --seconds 160
# relocation lists (work RAM, B1) and coverage counts
$PY $F/scripts/reloc.py; $PY $F/scripts/b1list.py
# timing builds and runs (1 MB Z2), summary
$PY $F/scripts/wbuild.py disp8_chip abcd_chip disp8_w abcd_w
$PY $F/scripts/bbuild.py disp8_all abcd_all disp8_img abcd_img
$F/scripts/wrun.sh 1 disp8_chip abcd_chip disp8_w abcd_w       # then: disp8_all abcd_all disp8_img abcd_img
$PY $F/scripts/wanalyze.py disp8_chip abcd_chip disp8_w abcd_w disp8_all abcd_all disp8_img abcd_img
# 32-bit B1 test on the 68030 (functional only)
B1_IMG=40100000 B1_WDELTA=40040000 $PY $F/scripts/bbuild.py disp8_z3
$PY tools/build/m1run.py run --adf $F/adf/disp8_z3.adf --frames 16000 --turbo --until-vbl 4401 \
  --opt puae_cpu_model=68030 --opt puae_z3mem_size=8 --out $F/runs/disp8_z3
# missed-pointer bisection with the chip safety copy (quarters of a range)
$F/scripts/bisect.sh 020000 022200
# acceptance test (3.1): FC_CHECK builds (mirror, poison, write check, --debug-halt), runs with
# dumps at MAME's 29 reference vbls, full state compare -> $F/runs/<name>/fcompare.json
FC_CHECK=1 $PY $F/scripts/wbuild.py disp8_w abcd_w              # -> adf/disp8_w_acc.adf ...
FC_CHECK=1 $PY $F/scripts/bbuild.py disp8_all abcd_all disp8_img
$F/scripts/facc.sh "" disp8_w_acc abcd_w_acc disp8_all_acc abcd_all_acc   # then disp8_img_acc
B1_IMG=40100000 B1_WDELTA=40040000 FC_CHECK=1 $PY $F/scripts/bbuild.py disp8_z3
$F/scripts/facc.sh "--opt puae_cpu_model=68030 --opt puae_z3mem_size=8" disp8_z3_acc
# negative controls: dropped fields (FC_DROP), planted errors, wrong offsets
FC_CHECK=1 FC_DROP=0020E2 FC_TAG=_d20E2 $PY $F/scripts/wbuild.py disp8_w
FC_CHECK=1 FC_DROP=0029D8 FC_TAG=_d29D8 $PY $F/scripts/bbuild.py disp8_all
$F/scripts/facc.sh "" disp8_w_d20E2 disp8_all_d29D8
$PY $F/scripts/fcompare.py $F/runs/disp8_all_acc --plant
$PY $F/scripts/fcompare.py $F/runs/disp8_all_acc --img 27FFFE --tag wrongimg
# blitter factor while the CPU works (section 4), from the "blitter load" timing runs
$PY $F/scripts/bfactor.py $F/runs/abcd_chip $F/runs/abcd_w $F/runs/abcd_img $F/runs/abcd_all
# display-rate model
$PY $F/scripts/fbudget.py                                       # -> $F/fbudget.json
```
