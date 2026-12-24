# CPU budget per frame (Phase 0 feasibility)

Question: how much 68000 time does the original Mug Smashers main-CPU code need per frame, and can
it run natively on a 14 MHz A1200 and a 7.09 MHz A500?

All numbers are 68000 clock cycles of the arcade CPU (12 MHz, one 60 Hz frame = **200,000
cycles**) unless stated otherwise. "Measured" = produced by the tools in section 10 on the
datasets of section 3; "estimate" = derived with an explicit model (section 7).
No ROM-derived bytes are in this document; addresses refer to the maincpu ROM / work RAM.

**Verification (2026-11-20): confirmed with corrections.** An independent re-count (wait-loop
iterations x 22 cycles instead of timestamps) agrees within ~38 cycles/frame over 49k frames; all
headline measurements reproduce. Corrected: the A500 blitter assumption (0.2 ms/tile, flat 50 %)
was optimistic, so the A500 verdict is now "depends on the blit budget, marginal at best"; the
A1200 60 Hz verdict is conditional on blitter load. Changes are marked "Verifier".

## 0. Verdict (short)

| target / scheme | CPU verdict | basis |
|---|---|---|
| **A1200**, logic 60 Hz (CIA-timer driven), display 50 Hz, original code + sprite-upload patch | **OK in the central case, conditional on blitter load** - worst 6-tick window needs 39-76 % of 5 PAL frames with the blitter busy 50 % of the time; ~89 % at a pessimistic speed factor (S 0.84), ~103-120 % with a saturated blitter (see Verifier note in section 7) | measured ticks x estimated 68EC020 factor 0.98-1.78 |
| **A1200**, logic 50 Hz, 1 tick per frame | **comfortable** - worst tick 35-66 % of a frame (~77 % at the pessimistic corner) | same |
| **A500**, logic 50 Hz (game 17 % slower), display 25 Hz (2 ticks / displayed frame), original code + upload patch | **marginal at best; depends on the blit budget** - p99 105-109 %, worst 132-140 % with a flat 50 % blitter load; with display-aware per-tile blit costs p99 125-159 % | measured ticks x contention model |
| **A500**, same + "metasprite hook" (HAL draws whole objects instead of the game expanding them into 16x16 sprite entries) | **depends on the graphics design** - p99 80-83 %, worst 101-107 % only under the flat B = 50 % assumption; with per-16x16-tile BOBs at the display-aware cost (0.31 ms, 4 planes) p99 116-121 %, worst 147-156 %, 6-18 % of displayed frames over budget. Needs pre-composed objects, hardware sprites, fewer planes or a lower display rate (section 8) | same, savings from the profile |
| **A500**, logic 60 Hz (arcade speed) | **not realistic** with typical contention (p99 96-218 % depending on scheme); only with the hook, light blitter load and buffering (61-64 % p99) | same |
| A500 512 KB chip only vs 512 K chip + 512 K $C00000 | **no CPU difference**: $C00000 "slow" RAM sits on the chip bus and has the same contention as chip RAM | hardware fact |

**The A500 is blitter-bound before it is CPU-bound** (verifier correction): at p99 sprite counts,
per-16x16-tile BOB drawing needs more than a whole 25 Hz frame (40 ms) of blitter time on its own
in 6.7 % (4 planes) / ~40 % (5 planes) of 1P ticks, even with an idle CPU. The A500 outcome is
decided by the graphics design, not by the CPU numbers in this report.

Key measured facts behind it:
- The arcade game never needs more than one frame per logic tick in gameplay: **0 of 31,000
  (1P) and 0 of 66,000 (2P bot) gameplay ticks overran**; logic runs at a solid 60 Hz.
- Gameplay load (1P recording, stages 1-3): mean **62.8k** cycles/frame (31 %), p99 **103.6k**,
  worst tick **134.6k** (67 %, stage 2). 2P bot (stages 1-2): mean 79-81k, p99 107-108k, worst
  **138.0k**.
- 40-46 % of that time feeds or builds arcade video data: the vblank IRQ's sprite-RAM upload
  ($4602, 14-17 % of busy time) and the metasprite expansion into the 16x16 sprite list ($4550,
  26-29 %). The upload must be replaced by the HAL anyway ($200000 does not exist on an Amiga),
  the expansion can be replaced by an object-level HAL hook.

## 1. Frame structure

- **Main loop** (entry $0001C8, loop head $000200): a state machine. The main state is kept in
  D6 (0 = attract, 1 = title/start, $10 = stage 1, $20 = stage 2, $21 = stage 3 elevator,
  $22 = stage 3 hotel; the further values $30, $31, $40, $41, $50-$52, $60, $61, $70, $100 are
  presumably the later stages and the ending - not reached by any dataset) and a
  sub-state in D5 ($10 = stage init, $20 = play, $30/$40 = end of stage, $50 = POWER bonus
  scene). Every iteration ends at $1A02 by writing 1 to the vblank flag word $1C17AC and spinning
  on it ($1A08/$1A0C, test + branch-if-not-zero), then jumps back to $000200.
- **Level-6 vblank IRQ** (vector $78 -> $000102): saves D0-D7/A0-A6, calls $4D76, restores,
  writes $140004 (IRQ acknowledge), RTE. $4D76 does, in order:
  1. spins while the "Freeze" DIP (SW2-8, $180006 bit 9) is on (no-op in normal play);
  2. if the main code flagged it ($1C01B6 bits), copies 1-3 palette banks of 512 bytes from the
     work-RAM shadow $1C4000/$1C4200/$1C4400 to palette RAM ($4DD4);
  3. if flag bit $1C019E.0 is set (every gameplay frame), **uploads the sprite list** ($4602):
     the main code builds a list of 5-byte sprite entries at $1C0C7A (end pointer $1C0168); the IRQ
     expands each byte to a word into sprite RAM from entry 50 ($200320) and clears entries left
     over from the previous frame. Entries 0-49 are written directly by the main code (HUD
     texts/digits $4170, fixed-slot metasprites $4492, clears $40E0);
  4. reads inputs ($48F6, $4BDE x2, which also writes the 4 scroll registers);
  5. decrements 16 timer words $1C17AC-$1C17CA that are non-zero. The first is the main-loop
     flag; the others are used by scripted sequences that busy-wait on them.
- **Rate**: one logic tick per vblank (60 Hz) as long as the tick fits in a frame. If a tick
  overruns, the flag is already 0 when the IRQ comes, the loop arms it again and waits for the
  next vblank: the game slows down (no frame skipping). Game timers count vblanks, so the game
  speed is tied to the IRQ rate.
- **Other wait loops** ("secondary waits", 29 polling PCs, e.g. $3B0E, $1B1C0, $1D9CC): scripted
  sequences (stage walk-ins, POWER scene, attract, transitions) wait on timers $17AE-$17B2
  instead of the main flag. Three of them are not tight loops (stage walk-ins at $1B612 and $1B23A
  run one scripted step each time the timer reaches 0; the POWER scene waits on two timers at
  $1D73C/$1D752).
- **IRQ handler duration** (measured, section 4): ~1.8k cycles without sprites (title), gameplay
  mean 10.8k (1P) / 13.4-14.0k (2P), p99 18.4k, max 27.2k (sprite upload + palette upload in the
  same frame). The sprite upload is 81-91 % of the IRQ time in the profile windows (79-86 % over
  all gameplay frames, verifier's full-data measurement).

## 2. Method

**Tap-based accounting** (tools/mame/lua/cpu_frames.lua, no debugger, runs at ~4x real time).
Inside a MAME memory tap, `manager.machine.time` is the executing CPU's local time, so
`time x 12e6` is the main CPU cycle counter at the access. Taps mark every state change:
level-6 vector fetch at $78 (IRQ entry = frame boundary), write $140004 (IRQ exit, + 20 cycles
for the RTE), write 1 to $1C17AC (main loop enters its wait), reads of $1C17AE-$1C17BF/$1C01B6
from the known secondary wait PCs (scripted idle while non-zero). Each cycle is charged to one of
BUSY (main thread), IRQ, IDLE_MAIN, IDLE_SEC. Per vblank interval (frames.csv): busy = BUSY+IRQ,
lag = main thread still BUSY when the next IRQ arrives. Per logic tick (ticks.csv, one main-loop
iteration): work, IRQ, number of vblanks spanned, sprite-list length, D6/D5. Tick cost used
below = work + one IRQ. Ticks containing a scripted wait (IDLE_SEC > 0) are cut-scene steps
spanning many frames; they are reported per frame only.

**Validation** against full instruction traces (MAME debugger `trace` with `totalcycles`,
tools/analysis/cpu_trace.py `frames`): 5 windows x 120 frames (stage 1 play, stage 1 boss,
stage 2 play, stage 3 hotel from the recording; bot 2P stage 1). Matched 595/595 frames;
tap minus trace busy = **+30..+40 cycles per frame** (max relative error 0.1 %), i.e. a constant
offset of one wait-loop instruction. Frame periods agree to the cycle.

**Wait-loop discovery**: tight test-and-branch-to-self loops on timers were found by a static
scan and confirmed by tools/mame/lua/cpu_pollscan.lua (counts reads per PC of every location the
IRQ modifies). Frames still reported as 100 % busy were then traced (2-3 frames each): this found
the stage-2 walk-in and POWER-scene loops (added), and showed that the remaining 100 % frames are
**real work**: palette-fade routines ($37AE, $4222, writing the palette shadow) that take more
than one frame per fade step during stage intros/transitions.

**Profiling** (cpu_trace.py `profile`): exclusive/inclusive cycles per subroutine with a shadow
call stack over the same 5 trace windows, plus an instruction-fetch model of the 68020 256-byte
I-cache (64 x 4-byte direct-mapped lines) and a data-access count parsed from each executed
instruction's addressing modes (16-bit and 32-bit bus views).

**Hardware-write attribution** (tools/mame/lua/cpu_vidwrites.lua + tools/analysis/cpu_vw.py):
bytes written per frame to tilemap VRAM, palette, scroll, sound latch, sprite RAM and the palette
shadow, mapped to the writing subroutine.

## 3. Datasets and coverage

| dataset | input | frames | coverage |
|---|---|---:|---|
| **1P recording (PRIMARY)** | rec/inp/full1.inp + rec/cfg (Free Play) | 34,155 (input ends; MAME exits at frame 34155 with -exit_after_playback) | boot, title, stage 1 street (+ BIGMAN boss), POWER bonus, stage 2 factory (+ hammer-man boss), stage 3 elevator ($21) and hotel/ninjas ($22) up to the game over / continue countdown |
| attract | no input | 12,000 | attract loop (demo, title, scene loads) |
| bot 2P seed 1 / seed 2 | tools/mame/lua/bot.lua, 2 players | 36,000 each | stage 1 + POWER + stage 2 (5.8k / 11.4k frames of stage 2 play) |

**Not covered: stages 4 and later** (D6 $30-$70), the stage 3 boss, and 2-player play beyond
stage 2. Their load is unknown. Stage 3 (1P) had lower peaks than stages 1-2 (hotel p99 90k vs
102-112k) but the highest mean (74k vs 64-65k), so later stages with more enemies may well be
heavier than anything measured here.

Segments of the recording come from D6/D5 at each tick. Boss fights start at the last scroll
lock of the stage (bg scroll register constant from frame 12443 resp. 25570), confirmed on
periodic snapshots (BIGMAN health bar at 12600; hammer man on screen at 26100).
Frame numbers below are cpu_frames.lua indices (MAME frame number - 1).

## 4. Results: per-frame and per-tick load (measured)

busy = main thread + IRQ cycles inside one vblank interval (of 200,000). Tick cost = one logic
tick (main-loop iteration + its IRQ), gameplay ticks without scripted waits.

| dataset / segment | frames | busy mean | p50 | p90 | p99 | IRQ mean | lag frames | ticks > 1 frame | tick p99 | tick max (frame) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1P: stage 1 street (before boss) | 11,536 | 65.4k | 65.4k | 88.5k | 102.0k | 11.0k | 1 (fade) | 0 | 102.0k | 118.5k (8431) |
| 1P: stage 1 boss BIGMAN | 1,636 | 50.7k | 45.3k | 70.4k | 76.1k | 10.4k | 0 | 0 | 76.1k | 79.7k (12657) |
| 1P: POWER bonus scene | 1,090 | 21.4k | 20.4k | 31.3k | 106.7k | 4.8k | 10 (fade) | 0 | 34.1k | 34.3k |
| 1P: stage 2 factory (before boss) | 10,200 | 64.2k | 64.6k | 86.8k | 111.6k | 10.8k | 1 (fade) | 0 | 111.6k | **134.6k (22352)** |
| 1P: stage 2 boss hammer man | 2,269 | 46.3k | 46.2k | 50.1k | 62.4k | 9.6k | 0 | 0 | 62.4k | 74.1k (25569) |
| 1P: stage 3a elevator | 2,238 | 48.7k | 36.9k | 78.0k | 89.8k | 8.6k | 1 (fade) | 0 | 81.7k | 87.0k (28301) |
| 1P: stage 3b hotel / ninjas | 4,079 | 74.1k | 77.2k | 82.9k | 89.9k | 12.1k | 10 (fade) | 0 | 89.4k | 114.9k (30330) |
| **1P: all gameplay (stages 1-3 + bosses)** | 31,958 | **62.8k** | 64.3k | 83.7k | **103.6k** | 10.8k | 13 (all fades) | **0** | 103.2k | **134.6k** |
| 1P: title / start | 218 | 6.3k | 3.3k | 8.6k | 39.2k | 1.9k | 2 | - | - | - |
| attract (after boot) | 11,514 | 24.3k | 29.4k | 44.3k | 92.4k | 4.9k | 33 (loads/fades) | 8 (scene loads) | 125.0k | 427.9k (load) |
| bot 2P s1: stage 1 play | 27,700 | 79.3k | 82.5k | 96.5k | 109.2k | 13.4k | 1 | 0 | 109.2k | **138.0k (16500)** |
| bot 2P s1: stage 2 play | 6,046 | 75.9k | 77.1k | 83.8k | 91.9k | 13.5k | 1 | 0 | 91.7k | 98.9k |
| bot 2P s2: stage 1 play | 22,395 | 81.9k | 84.2k | 95.9k | 108.7k | 13.9k | 1 | 0 | 108.7k | 123.1k (14707) |
| bot 2P s2: stage 2 play | 11,414 | 80.2k | 80.2k | 92.4k | 98.7k | 14.2k | 1 | 0 | 98.7k | 105.6k |
| **bot 2P: all gameplay (both seeds)** | 67,555 | 78.7-81.3k | 80-83k | 95k | 107-108k | 13.4-14.0k | 2+2 | **0** | 107-108k | **138.0k** |

Non-gameplay spikes (measured): boot RAM/ROM test 485 frames fully busy (95.8M cycles; not
ported); stage 1 init 4 frames / 784.8k cycles (frames 705-709); stage 2 init 2 frames /
419.8k; attract scene loads ~428k over 3 frames. Palette-fade steps in intros/transitions take
slightly more than one frame each (the 13 gameplay "lag frames"). On the Amiga these happen behind
a transition and only make it slightly longer.

Sprite-list length (entries of 16x16 sprites built by the main loop, measured in frames.csv over
stage frames): 1P mean 80, p99 155, max 212; 2P mean 104-109, p99 154-155, max 169-181.

**Worst frames, snapshots** (PNG next to the CSVs):
- 1P recording, 5 worst gameplay ticks: 22352 (134.6k, stage 2: player, 3 enemies, crates and
  debris), 22536 (122.4k, stage 2), 8431 (118.5k, stage 1), 22971 (117.1k, stage 2), 9834
  (116.6k, stage 1): build/cpu/runs/inp_full1/worstplay_<frame>.png; including loads:
  worst_<frame>.png. Worst tick of each stage segment: build/cpu/runs/inp_stage_worst/at_<MAME
  frame>.png (8432, 12658, 22353, 25570, 28302, 30331).
- bot 2P seed 1: 16500, 19148, 19650, 16702, 16587 (117.5-138.0k); seed 2: 14707, 15699, 14195,
  14022, 13868 (118.6-123.1k): build/cpu/runs/bot2p_s{1,2}/worstplay_<frame>.png.
- attract: build/cpu/runs/attract/worst_<frame>.png (scene loads).
- Periodic snapshots of the recording every 300 frames: build/cpu/runs/inp_full1/periodic_*.png.

## 5. Where the time goes (profile of busy windows, measured)

Exclusive cycles per frame (inclusive in brackets), 120-frame trace windows:

| routine | role (from code reading) | stage 1 play (8400-8519) | stage 1 boss (13000-) | stage 2 play (22300-) | stage 3 hotel (33000-) | bot 2P stage 1 (16450-) |
|---|---|---:|---:|---:|---:|---:|
| busy per frame | | 101.1k | 45.1k | 113.5k | 79.6k | 85.0k |
| IRQ total ($000102) | vblank handler | 17.4k | 9.7k | 19.7k | 13.5k | 13.8k |
| $4602 | **IRQ: sprite list -> sprite RAM upload + clear** | 15.5k | 7.8k | 17.9k | 11.6k | 12.0k |
| $4550 | **metasprite expansion: object frame -> N 5-byte sprite entries** (definitions in ROM at $30000), ~9 calls/frame in these busy windows (5.8 on average over all gameplay frames) | 28.1k | 12.9k | 32.8k | 20.5k | 21.7k |
| $47EC | depth sort of objects (bubble sort on Y) + per-object draw loop | 8.2k (36.2k) | 1.9k (14.8k) | 11.5k (44.4k) | 5.0k (25.5k) | 5.3k (27.0k) |
| $9426 | per-character update (player/enemy state, ~5 calls/frame) | 19.6k (23.3k) | 4.3k (5.6k) | 19.8k (23.5k) | 15.6k (18.5k) | 18.8k (22.2k) |
| $1A3AC | camera / scrolling control (probable) | 6.1k | 4.0k | 7.2k | 5.3k | 5.7k |
| $19B38 | gameplay update root | 2.7k (76.5k) | 2.2k (30.1k) | 2.9k (87.9k) | 2.4k (60.4k) | 2.5k (63.4k) |
| $6092 | object logic, occasionally writes sound commands to the latch | 2.3k | 2.0k | 2.1k | 2.2k | 2.1k |
| others (each < 2.5k) | game logic | ~19k | ~10k | ~19k | ~16k | ~16k |

Classification:
- **Arcade-video feeders, removable by the HAL**: $4602 (14.1-17.4 % of busy time). It writes
  to $200000, which does not exist on an A1200 (24-bit bus, nothing mapped) or A500, so it must be
  patched anyway; the HAL renders from the 5-byte list in work RAM instead. Smaller direct feeders:
  $40E0 (sprite-RAM clear, 0.2-0.6k), $4170 (HUD text), $4492 (fixed-slot metasprites, <1.4k),
  $4BDE (scroll registers, 0.4k), $4DD4 (palette upload, ~5k per bank but only on palette changes,
  ~4 bytes/frame on average), $4ABC/$4C4A (tile column streaming into VRAM, ~1 byte/frame on
  average, bursts of up to 1,920 bytes).
- **Display-list builders, replaceable by an object-level hook**: $4550 (25.5-28.9 %). If the
  build pipeline pre-composes each metasprite frame into one bitmap (or a short list of blits),
  the HAL can take (object, frame, x, y, flip, palette) at the $4550 call and skip the per-tile
  expansion; estimated saving 80 % of $4550 (the rest pays for the hook). The depth sort
  ($47EC, 4-10 %) is still needed for draw order.
- **Pure game logic** (kept as is): ~45-55 % of busy time ($9426 character logic, camera,
  collisions, AI, sound commands). It is compiler-generated code (frame pointers, many
  `ext.l`/shift sequences), so hand-optimising a few hot routines is a further option.

Hardware writes per frame (1P recording gameplay, measured): sprite RAM mean 939 bytes (max
5,480), tilemap VRAM ~1 byte per layer (max 1,920), palette 4 bytes (max 1,536), palette shadow
1 byte (max 1,222), scroll 8 bytes, sound latch ~2 bytes. 2P bot: sprite RAM 1,141 bytes/frame.
The tilemaps are almost static; the per-frame video traffic is the sprite upload.

Estimated savings (fractions applied to the measured tick costs, conservative = minimum over
the 5 windows): upload patch -14.1 %, plus metasprite hook -20.4 % (80 % of 25.5 %):

| arcade cycles per gameplay tick | mean | p99 | max |
|---|---:|---:|---:|
| 1P original | 63.6k | 103.2k | 134.6k |
| 1P, upload patched (minimal port) | 54.6k | 88.6k | 115.6k |
| 1P, + metasprite hook | 41.7k | 67.6k | 88.1k |
| 2P bot original | 80.8k | 107.4k | 138.0k |
| 2P bot, upload patched | 69.4k | 92.2k | 118.5k |
| 2P bot, + metasprite hook | 53.0k | 70.3k | 90.4k |

## 6. Code-level observations useful for the wrapper

- The game synchronises only through the $1C17AC flag and the 16 IRQ-decremented timers. The HAL
  can drive the game's tick by calling the original IRQ body (patched) from any interrupt source:
  the Amiga vertical blank is level 3 (VERTB), not level 6; a CIA timer can generate 60 Hz ticks
  independently of a 50 Hz display.
- Idle time is spent in the $1A08 loop and the secondary waits; on the Amiga that time is free
  for the HAL (rendering, sound).
- Patching needed for the CPU path (not exhaustive): sprite RAM base immediates ($200000) in
  $40E0, $4170, $4492, $4602 (or skip $4602); the Freeze-DIP spin and the input/DIP reads at
  $180000-$180007; the sound latch $140002; palette RAM $100000; scroll $0C0000; VRAM $080000/
  $082000 (on an A1200 with the ROM image at $000000 those can be plain chip RAM read by the HAL).

## 7. Amiga models and assumptions (estimates)

**A500** (68000 @ 7.09379 MHz, 141,876 clocks per 50 Hz frame; strictly a PAL non-interlaced frame
is 313 x 227 x 2 = 142,102 clocks at 49.92 Hz, 0.16 % more, so the figures here are slightly
conservative). Instruction timings equal the
arcade's, so the measured cycle counts apply 1:1; contention reduces what is available:
- The traces show the game code is bus-bound: **84 % of its 68000 cycles are bus cycles**
  (instruction words + parsed data accesses x 4 clocks).
- Display DMA: <= 4 lores bitplanes leave the CPU's even slots free (no loss). A 5th (6th) lores
  plane takes 1 (2) of the 4 even slots during the fetch window (~240/312 lines x 160/227 colour
  clocks = 54 % of the frame): loss = 0.54 x 0.25 x 0.84 = **11 %** for 5 planes (22 % for 6).
- Blitter: busy a fraction B of the frame; without BLTPRI the CPU gets roughly half of the slots
  it needs while the blitter runs: loss = B x 0.5 x 0.84. B depends on the graphics design:
  ~80-155 16x16 sprite tiles per frame (section 4) at ~0.2 ms each (masked 4-plane blit plus
  background restore) is 16-30 ms of blitter time per displayed frame, i.e. more than a whole
  50 Hz frame, or ~50 % of a 25 Hz frame. The "typical" scenario below uses B = 50 %, which is
  realistic only for a 25 Hz display or for pre-composed object blits.
  **Verifier correction:** 0.2 ms is the raw blitter time (768 cycles: restore A->D plus ABCD
  cookie-cut, 2 words x 16 lines x 4 planes) and ignores that bitplane DMA takes half of the slots
  in the fetch window. The display-aware cost is **0.31 ms (4 planes) / 0.43 ms (5 planes)** per
  16x16 object, matching the bobbench bound in [toolchain.md](../toolchain.md) section 5; measured
  with CPU setup it is 0.46 / 0.64 ms. The 5-plane "typical" column also used the 4-plane cost.
  B is also not flat: CPU load and sprite count correlate (r = 0.90 1P, 0.75 2P), so the p99/max
  CPU ticks are also the heaviest blitter frames. Recomputing with B = n_sprites x t_tile / 40 ms
  per displayed frame (25 Hz + hook): with 0.2 ms p99 96-97 %, max 138 %, 0.6-0.7 % of displayed
  frames over; with 0.31 ms p99 116-121 %, max 147-156 %, 6-18 % of frames over; the minimal port
  gives p99 125-159 %. The A500 cells in section 8 are therefore optimistic.
- Unmodelled (unverified): on OCS the 68000's chip-bus accesses are said to align to even colour
  clocks, so instructions whose timing is 2 mod 4 (taken branches, cmp.l, some shifts) may cost
  +2 clocks in chip or slow RAM. The toolchain's hello loop measured ~35.4 cycles per iteration
  against 34 nominal. This could add a few % to every A500 number.
- HAL + sound + input overhead H: 10k (best) / 15k (typical) cycles per displayed frame
  (blit setup, music replay on Paula, palette/copper updates). To be refined by the graphics
  and sound analyses.
- $C00000 slow RAM is on the chip bus: same speed and contention as chip RAM, so a
  chip-only build and a chip+slow build have the same CPU budget.

**A1200** (68EC020 @ 14.18758 MHz, 2 MB chip RAM, no fast RAM). Model per trace window:
time = (I-cache misses + data accesses) x C + instructions x E, with C = 8..10 clocks per
chip-RAM access (the CPU gets at most one chip-bus slot every 2 colour clocks = 564 ns = 8
clocks; 10 adds synchronisation/DMA losses) and E = 0..2 non-overlapped execution clocks per
instruction. Simulated I-cache miss rate 28-33 % of longword fetches; data accesses 2.3-6.7k per
frame (32-bit bus; long accesses counted once if aligned, twice if not).

| window | busy (arcade) | 68000 bus utilisation | instructions | I-cache misses | A1200 time | speed factor S vs arcade |
|---|---:|---:|---:|---:|---:|---:|
| stage 1 play | 101.1k (8.42 ms) | 83 % | 10.6k | 3.75k (30 %) | 4.88-8.31 ms | 1.01-1.73 (mid 1.28) |
| stage 1 boss | 45.1k | 84 % | 4.6k | 1.55k (28 %) | 2.14-3.69 ms | 1.02-1.75 (mid 1.29) |
| stage 2 play | 113.5k (9.46 ms) | 83 % | 11.9k | 3.88k (28 %) | 5.31-9.12 ms | 1.04-1.78 (mid 1.32) |
| stage 3 hotel | 79.6k | 84 % | 8.2k | 3.26k (33 %) | 4.00-6.76 ms | 0.98-1.66 (mid 1.24) |
| bot 2P stage 1 | 85.0k | 84 % | 8.8k | 3.46k (33 %) | 4.27-7.21 ms | 0.98-1.66 (mid 1.24) |

=> **A1200 S = 0.98-1.78 x the 12 MHz arcade 68000 (central ~1.3)**, i.e. about 2.2x an A500
for this code (A500 time = busy / 7.09 MHz, e.g. 16.0 ms for the stage 2 window). The A1200 is
not much faster than the arcade CPU because, without fast RAM, every data access and I-cache
miss goes to chip RAM at A500-like slot rates; it is faster mainly thanks to 32-bit accesses and
the ~70 % I-cache hit rate. Blitter contention is modelled as 50 % busy x 0.5 x 80 % bus-bound;
H = 0.7 ms per displayed frame. The AGA blitter is no faster than the OCS one.

> **Verifier note (unverifiable, sensitivity only).** t_lo/t_hi re-derive correctly from
> profile.json, but the model itself cannot be checked without an A1200 run of the real code.
> With E = 4 clocks per instruction (68020 cache-case timings are often 2-6), S_min drops to 0.84:
> the 50 Hz 1:1 worst case becomes ~77 % and the 60 Hz buffered 2P minimal ~89 % (B = 50 %).
> With a saturated blitter (B = 100 %, e.g. all sprites blitted in 8 planes at ~0.7 ms per object,
> toolchain bobbench) the latter reaches ~103 % (E = 2) to ~120 % (E = 4). So "A1200 50 Hz
> comfortable" is robust; "A1200 60 Hz with the original code OK" holds in the central case and is
> conditional on the blitter load. Milestone 1 (original code on an emulated A1200) will measure S.

## 8. Budget check per scheme (estimate from measured ticks)

Needed CPU time / available CPU time. A500 cells: p99 / max over the gameplay ticks (max over
sliding windows for multi-tick schemes); minimal port = upload patched; hook = + metasprite hook.
A1200 cells: max, range over S. > 100 % = that frame overruns (momentary slowdown, as the arcade
itself would on a slower CPU).

| scheme | dataset, code | A500 best (4 planes, no blitter overlap, H=10k) | A500 typical (5 planes, blitter 50 %, H=15k) | A1200 (blitter 50 %, H=0.7 ms) |
|---|---|---:|---:|---:|
| 50 Hz logic, 1 tick / 50 Hz frame (game 17 % slower) | 1P, minimal | 67 % / 88 % | 105 % / 137 % | 35-64 % |
| | 1P, hook | 51 % / 67 % | 80 % / 104 % | 27-49 % |
| | 2P, minimal | 70 % / 90 % | 109 % / 140 % | 36-66 % |
| | 2P, hook | 53 % / 69 % | 83 % / 107 % | 28-50 % |
| 50 Hz logic, 25 Hz display (2 ticks / displayed frame) | 1P, minimal | 67 % / 85 % | 105 % / 132 % | 34-62 % |
| | 1P, hook | 51 % / 65 % | 80 % / 101 % | 26-47 % |
| | 2P, minimal | 70 % / 90 % | 109 % / 140 % | 36-66 % |
| | 2P, hook | 53 % / 68 % | 83 % / 107 % | 28-50 % |
| 60 Hz logic, 50 Hz display, strict (2 ticks in the 6th frame) | 1P, minimal | 134 % / 169 % | 209 % / 265 % | 68-124 % |
| | 2P, hook | 106 % / 137 % | 166 % / 214 % | 55-100 % |
| 60 Hz logic, 50 Hz display, buffered (6 ticks per 5 frames) | 1P, minimal | 80 % / 97 % | 125 % / 151 % | 39-71 % |
| | 1P, hook | 61 % / 74 % | 96 % / 115 % | 30-54 % |
| | 2P, minimal | 83 % / 103 % | 130 % / 162 % | 42-76 % |
| | 2P, hook | 64 % / 79 % | 99 % / 123 % | 32-58 % |
| 60 Hz logic, 25 Hz display (2-3 ticks / displayed frame) | 1P, minimal | 101 % / 125 % | 157 % / 195 % | 50-91 % |
| | 2P, hook | 80 % / 102 % | 124 % / 159 % | 41-75 % |
| 60 Hz logic, 25 Hz display, buffered (12 ticks per 10 frames) | 1P, minimal | 80 % / 96 % | 125 % / 149 % | 39-70 % |
| | 2P, hook | 64 % / 77 % | 99 % / 119 % | 31-56 % |

(Full table with every combination: build/cpu/amiga.md.) "Buffered" means logic decoupled from
display (a CIA-timer tick at 60 Hz, triple buffering or a render queue) so that a heavy tick can
borrow time from the next frame.

Reading:
> **Verifier correction:** the A500 columns use 0.2 ms per tile and a flat B = 50 %, both
> optimistic (section 7). With display-aware blit costs and B scaled by the frame's sprite count,
> the "1P/2P hook, 25 Hz display" rows become p99 116-121 % / max 147-156 % at 4 planes, with 6-18 %
> of displayed frames over budget. Re-run cpu_amiga.py with the blit costs from
> [gfx-assets.md](gfx-assets.md) / [toolchain.md](../toolchain.md) once the A500 graphics scheme is
> chosen.

- **A1200**: the CPU is not the bottleneck. Full-speed 60 Hz logic with a 50 Hz display works with
  the original code (buffered: 39-76 % worst case) as long as the blitter is not saturated (see
  the Verifier note in section 7); 50 Hz 1:1 is comfortable. The limits will be
  the blitter (same speed as OCS) for 80-155 sprite tiles per frame and the chip bus shared by
  CPU, blitter and display.
- **A500**: CPU time alone (best column) fits a 50 Hz tick with the minimal port (p99 67-70 %,
  max 88-90 %), but the blitter load needed to draw the sprites takes the bus away from the CPU.
  With realistic contention the minimal port overruns on 2.2 % (1P) / 5.4 % (2P) of gameplay ticks
  (p99 105-109 %); the metasprite hook brings it to p99 80-83 % with 1 (1P, of 30,968) / 5 (2P, of
  66,307) overrunning ticks (max 101-107 %) - **under the flat B = 50 % assumption only**; with
  per-tile BOBs at the display-aware blit cost these become p99 116-121 % and 6-18 % of displayed
  frames over budget (verifier correction above). Candidate
  A500 scheme: **50 Hz logic (game 17 % slower), 25 Hz display, 4 bitplanes, upload patch +
  metasprite hook, and a graphics design that cuts blitter time** (pre-composed objects,
  hardware sprites for some objects, fewer planes); without such a design the A500 is "marginal at
  best". Arcade-speed 60 Hz logic on the A500 only if the graphics design keeps the blitter load
  well below 50 %.
- Larger levers if needed: replace the bubble-sort ($47EC, 4-10 %), hand-optimise $9426 and
  $4550 (compiler-generated code), skip palette-fade computations in the HAL.

## 9. Risks and open points

- Stages 4+ (D6 $30-$70), the stage 3 boss and 2P play beyond stage 2 are not measured. A heavier
  later stage would move every A500 number up; the 2P bot stage-1 load (worst tick 138.0k)
  is the best available worst case.
- The A1200 factor is a model (chip-access cost 8-10 clocks, execution overlap 0-2 clocks,
  parsed data-access counts), not a measurement on hardware or in a cycle-exact Amiga emulator.
  A quick check: run the main loop on a WinUAE/FS-UAE cycle-exact A1200 config.
- The A500 contention numbers (11 % for 5 planes, blitter B = 50 %, H = 10-15k) are estimates and,
  per the verification, B = 50 % with 0.2 ms per tile is optimistic for per-tile BOBs (section 7);
  B is the largest single unknown and depends on the graphics design (per-tile vs pre-composed
  BOBs, hardware sprites for some objects, dual playfield). They should be re-run with the
  graphics analysis' blit budget (edit the constants in tools/analysis/cpu_amiga.py).
- The metasprite-hook saving (80 % of $4550) is an estimate; the hook's own cost depends on
  the HAL design.
- The sound CPU (Z80) work is not in these numbers: a 68000-side music/sample driver is part of H.
- The tap method needs the list of secondary wait loops; an unknown wait loop would show up as
  100 % busy frames (all such frames in the datasets were traced and explained).

## 10. Re-run (exact commands, from the project root)

```sh
PY=tools/.venv/bin/python
# 1. per-frame / per-tick measurements (~2-10 min each, can run in parallel)
CPU_SNAP_EVERY=300 $PY tools/mame/run.py --lua tools/mame/lua/cpu_frames.lua --frames 34600 \
  --playback rec/inp/full1.inp --cfg-from rec/cfg --out build/cpu/runs/inp_full1 -- -exit_after_playback
CPU_BOT=2 CPU_SEED=1 $PY tools/mame/run.py --lua tools/mame/lua/cpu_frames.lua --frames 36000 --out build/cpu/runs/bot2p_s1
CPU_BOT=2 CPU_SEED=2 $PY tools/mame/run.py --lua tools/mame/lua/cpu_frames.lua --frames 36000 --out build/cpu/runs/bot2p_s2
$PY tools/mame/run.py --lua tools/mame/lua/cpu_frames.lua --frames 12000 --out build/cpu/runs/attract
# per-stage worst-tick snapshots of the recording
CPU_SNAP=0 CPU_SNAP_AT=8432,12658,22353,25570,28302,30331 $PY tools/mame/run.py --lua tools/mame/lua/cpu_frames.lua \
  --frames 30340 --playback rec/inp/full1.inp --cfg-from rec/cfg --out build/cpu/runs/inp_stage_worst -- -exit_after_playback
# 2. statistics tables (section 4) -> stdout + build/cpu/stats.json
$PY tools/analysis/cpu_stats.py > build/cpu/stats.md
# 3. trace windows (validation + profile); one 120-frame window per run, ~80 MB trace each
T=$PWD/build/cpu/trace; mkdir -p $T
CPU_SNAP=0 CPU_TRACE_AT=8400 CPU_TRACE_FRAMES=120 CPU_TRACE_FILE=$T/s1_play.log $PY tools/mame/run.py --debug \
  --lua tools/mame/lua/cpu_frames.lua --frames 8530 --playback rec/inp/full1.inp --cfg-from rec/cfg \
  --out build/cpu/trace/s1_play -- -exit_after_playback
#    same with (name, CPU_TRACE_AT, --frames): (s1_boss 13000 13130) (s2_play 22300 22430) (s3_hotel 33000 33130)
#    and for the bot: CPU_BOT=2 CPU_SEED=1 ... CPU_TRACE_AT=16450 --frames 16580 --out build/cpu/trace/bot2p_s1 (no --playback)
for w in s1_play s1_boss s2_play s3_hotel bot2p_s1; do
  $PY tools/analysis/cpu_trace.py frames build/cpu/trace/$w.log --csv build/cpu/trace/$w/frames.csv --json build/cpu/trace/$w/validate.json
  $PY tools/analysis/cpu_trace.py profile build/cpu/trace/$w.log --cache-model --json build/cpu/trace/$w/profile.json
done
rm build/cpu/trace/*.log      # traces are large; the JSON summaries are kept
# 4. hardware-write attribution (section 5)
CPU_VW_WINDOWS=all $PY tools/mame/run.py --lua tools/mame/lua/cpu_vidwrites.lua --frames 34600 \
  --playback rec/inp/full1.inp --cfg-from rec/cfg --out build/cpu/runs/vw_inp_full1 -- -exit_after_playback
CPU_VW_WINDOWS=all CPU_BOT=2 CPU_SEED=1 $PY tools/mame/run.py --lua tools/mame/lua/cpu_vidwrites.lua --frames 36000 \
  --out build/cpu/runs/vw_bot2p_s1
$PY tools/analysis/cpu_vw.py
# 5. Amiga budget tables (sections 7-8) -> build/cpu/amiga.md
$PY tools/analysis/cpu_amiga.py > build/cpu/amiga.md
# optional: polling-loop scan used to find wait loops
CPU_BOT=2 CPU_SEED=1 $PY tools/mame/run.py --lua tools/mame/lua/cpu_pollscan.lua --frames 20000 --out build/cpu/pollscan_2p_s1
```

Files: tools/mame/lua/cpu_frames.lua, cpu_vidwrites.lua, cpu_pollscan.lua;
tools/analysis/cpu_stats.py, cpu_trace.py, cpu_vw.py, cpu_amiga.py. Outputs: build/cpu/.

## Addendum: stages 4 and later (full2 recording)

Added 2026-11-20. Details, tables and method in [full2-coverage.md](full2-coverage.md) sections 2-3;
the text above is unchanged. The game numbers its stages by the high nibble of D6, so Phase 0's
"stage 3" ($21 elevator, $22 hotel) is the end of stage 2, and the new data is stages 3-7 ($30-$70)
plus the ending ($100). Measured on the emulated arcade (MAME); Amiga figures are estimates with
this report's model.

- **Dataset:** `rec/inp/full2.inp` (1P, 199,089 frames, all 7 stages and the ending, 22
  continues; an idle P2 joins twice in the final room). 145,838 gameplay frames in $30-$70.
- **Later stages are heavier:** gameplay busy p99 **123.6k** cycles (stages 5-6: 120-132k), worst
  tick **160.8k = 80 % of a frame** (stage 6b warehouse, frame 162,104), against 103.6k / 134.6k
  in section 4. Still **0 of 144,763 gameplay ticks over one frame**: 60 Hz logic holds.
- **Budget (section 8 model):** A1200 50 Hz 1:1 with the upload replaced: worst **42-77 %**
  (was 35-64 %; about 90 % at S = 0.84). A1200 60 Hz buffered: worst **47-85 %** (about 99 % at
  S = 0.84), so 60 Hz logic on the A1200 now depends on a fast enough 68EC020 as well as on the
  blitter. A500 typical (5 planes, blitter 50 %), 50 Hz: p99 **125 %**, worst 163 % (was 105 % /
  137 %); with the metasprite hook p99 95 %, worst 125 %. The A500 verdict (marginal, decided by
  the blitter) gets worse, not different.
- **Final room (stage 7)** is light (mean 36.7k), also with the idle P2 (p99 52.9k): no new 2P
  worst case. The 2P bot figures of section 4 remain the only 2P data for busy stages.
- **Two scripted waits missing from `cpu_frames.lua`'s `WAIT_TST`:** $1C5B8/$1C5E2 (end of the
  car bonus scene) and $1B4D2 (scripted loop at the start of stage 5, with a credit-display call).
  They make 191 frames look 100 % busy. Add them before re-running this report's tools on full2.
- **Correction to section 4:** the "boot RAM/ROM test, 485 frames" of full1 is the game's service
  screen. full1's recorded IN1 default has the Service switch on for frames 0-484. With the switch
  off (full2) the title appears after 4 frames.
