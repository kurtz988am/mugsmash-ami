# Stages 3-7 and the ending: analysis of the full2 recording

Date: 2026-11-20. Follow-up to Phase 0 ([feasibility.md](../feasibility.md)), which had data only
up to the hotel ($22). Every number here was measured on the emulated arcade board (MAME 0.289,
headless playback of the user's recording `rec/inp/full2.inp`, which is not distributed) unless it
is marked as an estimate. Amiga figures are estimates from the Phase 0 models, or emulated
measurements carried over from Phase 0; nothing here ran on real hardware.

> **Stage numbering.** The game numbers its stages by the high nibble of the scene code D6.
> `$1C0175` holds that number in the first area of each stage (1, 2, 3, ... 7), and the route-map
> screen appears exactly when the nibble changes. So the glass elevator ($21) and the hotel ($22),
> which Phase 0 called "stage 3a/3b", are the second and third areas of **stage 2**. The "stages 4
> and later" of the Phase 0 plan are the game's **stages 3-7 ($30-$70) plus the ending ($100)**.
> This report uses the game's numbering and always gives the D6 code.

## 0. Summary

- **Replay valid:** 199,089 frames (55 min), all 7 stages, every boss, 4 bonus scenes and the
  ending, no desync; 22 continues by P1; an idle P2 joins twice in the final room (8,389 2P
  frames). Config = `rec/cfg` plus driver defaults (Free Play, 2 lives, Easy, service off).
- **CPU (arcade, measured):** later stages are heavier but never overrun: gameplay p99 123.6k
  cycles, worst tick **160.8k = 80 %** of a frame (stage 6b). A1200 worst case 42-77 % of a 50 Hz
  frame (est.); A500 typical-model p99 125 % (est.).
- **Blitter (est. from emulated rates):** 1P stages 5-6 equal Phase 0's 2P worst case: grouped
  p99 6.5 (A1200 8 planes) and 4.5 (A500 4 planes) 50 Hz frames per displayed frame.
- **A1200 chip RAM (est. from measured stores):** with both layers as bitmaps the margin is now
  **negative** (-60 to -152 KB per stage, up to -59 KB per area); with a single pre-composited
  playfield it is **+40 KB** at worst (stage 5, per stage, N = 1,024, 1P). Stage 4 cannot use the
  single playfield (parallax): per-area store at about zero margin at N = 1,024 (-7 to +4 KB,
  see section 5), +35 KB with 16-tile blocks.
- **Video:** new parallax (stage 4, car bonus scene), two-way scroll (final room), a second
  vertical-scroll elevator, vertical pans in stage 5, animated FG tiles, a heavy ending.
- **Palette:** up to 21 palettes and 140 colours per frame ($60): AGA stays exact at 8 planes,
  but the 16-bank scheme needs palette merging.
- **Sound:** Phase 0's song guesses $0A, $0E, $0C confirmed; 3 more songs; 28 of 63 phrases;
  up to 13 latch writes per frame.
- **Code:** 93.8 % of the static instructions have now run. **No new patch site:** no new I/O,
  sprite-RAM or sound-writer pattern; A1 11, A2 1, A3 97 unchanged. 129.5 KB of ROM data was
  never read in any run.

## 1. Method

All runs replay `rec/inp/full2.inp` with `rec/cfg` through `tools/mame/run.py` (SDL dummy drivers,
`-video none`). Outputs go to `build/full2/` (gitignored).

| run | probe | what it gives |
|---|---|---|
| `timeline` | `tools/mame/lua/full2_timeline.lua` (new) | D6/D5 at every logic tick, `$1C01A9` players, `$1C0171` scene index, `$1C0173` area, credits `$1C01A4`, lives `$1C1724`/`$1C1726`, start presses, snapshots |
| `cpu` | `cpu_frames.lua` (Phase 0) | busy cycles per frame and per logic tick |
| `video` | `video_capture.lua` (Phase 0) | per-frame VRAM, palette, sprite RAM and scroll; work RAM every 60 frames |
| `gfxusage` | `gfx_usage.lua` (Phase 0) | tiles and palettes on screen per 60-frame window |
| `sound` | `sound_log.lua` (Phase 0) | latch writes with PC, Z80 latch reads, OKI commands |
| `poll_*` | `full2_window.lua` (new) + `cpu_pollscan.lua` | polling loops inside two long "busy" stretches |
| `newcode` | `tools/mame/lua/full2_newcode.lua` (new) + `code_cov.lua` | opcode fetches inside the code no Phase 0 run executed; IO, ROM-write and unmapped taps; latch writes with the instruction address |
| `romdata_a/b` | `full2_window.lua` + `code_cov.lua` (romr, data region only) | ROM data words read from $01E1FE up (frames 42,500-199,089) |

Analysis scripts (new, all reuse the Phase 0 modules): `tools/analysis/full2_timeline.py`,
`full2_cpu.py` (imports `cpu_stats.py`, `cpu_amiga.py`), `full2_video.py` (imports
`video_analyze.py`; `video_analyze.py` itself ran unchanged on the capture), `full2_gfx.py`
(imports `gfx_common.py`, `gfx_pack.py`), `full2_sound.py` (after `sound_inventory.py` and
`sound_latch.py`), `full2_code.py` (imports `code_report.py`). Re-run commands are in section 11.

`full2_newcode.lua` exists because `code_cov.lua`'s opcode-fetch tap over the whole ROM slows
MAME to well below real time (a 200,000-frame replay would take hours). It taps only the 265
address ranges (55,520 bytes) that no Phase 0 run executed, so known code runs untapped. Every
read inside those ranges counts as fetched: this equals Phase 0's rule, where `code_report.py` adds
the code-region reads outside [CURPC, CURPC+16) (the first fetch at a branch target) back to the
fetched words. The fetch-to-instruction rule is Phase 0's. (A first run that kept only the
[CURPC, CURPC+16) reads missed branch targets and undercounted; it was redone.)

## 2. Replay validation and timeline

- **Length:** 199,089 frames (MAME: "Total playback frames: 199089"), 55 min 18 s at 60 Hz.
  MAME exits there with `-exit_after_playback`.
- **No desync.** The replay plays through all seven stages and every boss, and reaches the
  ending (D6 = $100 at frame 194,690). After the ending the game returns to attract and the
  title (frame 198,658). A desynchronised replay could not beat 7 stages and their bosses.
- **Configuration matches.** A MAME 0.289 `.inp` stores each input port's default value (the
  DIP state) in every frame next to the pressed bits. For full2 they are constant: Free Play,
  continues allowed, service off, 2 lives, Easy, demo sounds on. That is `rec/cfg` (Free Play,
  service off) plus the driver's defaults. The game shows 99 credits, as it does for Free Play,
  and gives 2 lives per credit.
- **The first frames differ from full1, and that explains a Phase 0 item.** In full1 the
  recorded IN1 default has the Service switch **on** for frames 0-484 and off from frame 485.
  The "485-frame boot RAM/ROM test" of Phase 0 is the game's service screen, shown while the
  service switch was on, not a normal boot step (re-checked: replaying full1 with today's
  `rec/cfg` still gives the 485 frames, because the switch state comes from the `.inp`). full2
  has the switch off and reaches the title after 4 frames and the start screen after about 34 (there is no character select: m4-design 4.2).
- **Continues:** 25 credits used: the first start, **22 continues by P1** and **2 joins by P2**.
  Credits go from 99 to 74. Each credit gives 2 lives (`$1C1724`).
- **Player 2** presses start twice in the final room: at frame 184,113 (P2 loses both lives by
  187,784 and leaves the game at 188,686) and at 190,875 (P2 lives run out at 193,666, P2 leaves
  at the start of the ending, 194,692). P2 never moves or presses a button (the recording has no
  P2 input except the two start presses). Two players are in the game for 8,389 frames (140 s).

Timeline (frames are MAME frame numbers; sc = `$1C0171`, area = `$1C0173`; D5 phases $10 load,
$20 play, $30/$60 scripted parts, $40 end, $50 bonus; area names describe the snapshots):

| frames | s | D6 | sc | area | credits used | area |
|---|---:|---|---:|---:|---:|---|
| 0-117 | 2 | $01 | 0 | 0 | 0 | power-on, title, start screen (m4-design 4.2) |
| 118-13,257 | 219 | $10 | 0 | 0 | 2 | stage 1 street (incl. boss) |
| 13,258-14,136 | 15 | $10 (D5 $50) | 1 | 0 | 0 | bonus scene 1 (punching machine) |
| 14,137-24,222 | 168 | $20 | 3 | 1 | 1 | stage 2a factory |
| 24,223-25,379 | 19 | $21 | 4 | 2 | 0 | stage 2b glass elevator (Phase 0 "3a") |
| 25,380-40,746 | 256 | $22 | 5 | 3 | 3 | stage 2c hotel (Phase 0 "3b", incl. boss) |
| 40,747-42,545 | 30 | $22 (D5 $50) | 6 | 3 | 0 | bonus scene 2 (row of machines) **new** |
| 42,546-44,602 | 34 | $30 | 7 | 4 | 0 | stage 3a tube elevator **new** |
| 44,603-65,717 | 352 | $31 | 8 | 5 | 3 | stage 3b tree-lined street (incl. boss) **new** |
| 65,718-67,360 | 27 | $31 (D5 $50) | 8 | 5 | 0 | bonus scene 3 (car) **new** |
| 67,361-88,718 | 356 | $40 | 9 | 6 | 1 | stage 4a harbour pier **new** |
| 88,719-96,813 | 135 | $41 | 9 | 7 | 2 | stage 4b ship deck (incl. boss) **new** |
| 96,814-98,328 | 25 | $41 (D5 $50) | 9 | 7 | 0 | bonus scene 4 (blocks) **new** |
| 98,329-112,709 | 240 | $50 | 10 | 8 | 1 | stage 5a downtown street **new** |
| 112,710-124,187 | 191 | $51 | 11 | 9 | 0 | stage 5b back alley **new** |
| 124,188-137,060 | 215 | $52 | 12 | 10 | 2 | stage 5c Chinatown street (incl. boss) **new** |
| 137,061-154,115 | 284 | $60 | 13 | 11 | 1 | stage 6a shop street **new** |
| 154,116-167,192 | 218 | $61 | 14 | 12 | 1 | stage 6b restaurant and warehouse (incl. boss) **new** |
| 167,193-194,689 | 458 | $70 | 15 | 13 | 8 | stage 7 final room: boss gauntlet; P2 joins twice **new** |
| 194,690-198,657 | 66 | $100 | 15 | 13 | 0 | ending **new** |
| 198,658-199,089 | 7 | $00/$01 | 0 | 0 | 0 | back to attract/title |

So 157,911 of the 199,089 frames (44 minutes, frames 40,747-198,657) are new data: 10 areas
($30-$70), bonus scenes 2-4 and the ending. The route map appears before stages 2-6; stage 7 starts after a wipe. Bonus scenes
follow stages 1-4, not 5 and 6. The scene index `$1C0171` takes the values 0-15 and the area index
`$1C0173` the values 0-13.

## 3. CPU (measured; Amiga figures are estimates)

Busy = main thread + vblank IRQ cycles per vblank interval (200,000 cycles at 12 MHz). Tick cost =
work + mean IRQ of one logic tick without scripted waits. Gameplay = D5 = $20.

| area (D6) | gameplay frames | busy mean | busy p99 | ticks > 1 frame | tick p99 | tick max (frame) |
|---|---:|---:|---:|---:|---:|---:|
| $10 stage 1 | 12,797 | 62.6k | 99.8k | 0 | 99.8k | 110.7k (9,029) |
| $20 stage 2a | 9,793 | 61.8k | 107.8k | 0 | 107.9k | 119.8k (19,146) |
| $21 stage 2b | 926 | 63.4k | 90.1k | 0 | 83.8k | 88.3k (24,710) |
| $22 stage 2c | 15,173 | 61.4k | 107.0k | 0 | 107.0k | 124.0k (30,924) |
| $30 stage 3a | 1,642 | 75.9k | 90.1k | 0 | 89.5k | 133.7k (42,881) |
| $31 stage 3b | 20,223 | 71.3k | 106.0k | 0 | 105.9k | 116.4k (52,967) |
| $40 stage 4a | 21,085 | 67.7k | 95.8k | 0 | 95.8k | 116.9k (81,641) |
| $41 stage 4b | 7,911 | 54.0k | 102.7k | 0 | 102.6k | 116.8k (89,851) |
| $50 stage 5a | 14,108 | 71.3k | 132.2k | 0 | 121.8k | 141.8k (106,845) |
| $51 stage 5b | 11,235 | 72.7k | 119.9k | 0 | 119.9k | 138.4k (121,571) |
| $52 stage 5c | 12,658 | 75.6k | 129.6k | 0 | 129.6k | 141.7k (127,659) |
| $60 stage 6a | 16,743 | 81.4k | 125.7k | 0 | 125.7k | 140.3k (147,738) |
| $61 stage 6b | 12,917 | 76.7k | 126.4k | 0 | 126.4k | **160.8k (162,104)** |
| $70 stage 7 | 27,316 | 36.7k | 51.2k | 0 | 50.8k | 77.1k (181,041) |
| **$10-$22 (Phase 0's range)** | 38,689 | 62.0k | 105.4k | 0 | 105.4k | 124.0k |
| **$30-$70 (new)** | 145,838 | **65.5k** | **123.6k** | **0** | **123.2k** | **160.8k** |
| 2 players (final room only) | 8,209 | 43.0k | 52.9k | 0 | 52.9k | 63.3k |

- **The later stages are heavier.** Stages 5 and 6 have a p99 of 120-132k cycles (Phase 0, full1:
  103.6k; 2P bots 107-108k). The worst gameplay tick, **160.8k cycles = 80 % of an arcade frame**,
  is in the warehouse of stage 6b (player with a gun, three enemies in a pile, crates). Phase 0's
  worst was 134.6k (1P) and 138.0k (2P bot). Stage 5a's worst (141.8k) is also a gun scene.
- **Still no overrun in gameplay:** 0 of 144,763 later-stage gameplay ticks needed more than one
  frame. The game logic keeps its solid 60 Hz.
- **Stage 7 is light** (mean 36.7k): one boss at a time in a fixed room. With the idle P2 it
  stays light (p99 52.9k), so the recording says nothing new about 2P load in busy stages.
- **Scripted waits that `cpu_frames.lua` does not know.** Two long stretches show as 100 % busy
  but are polling loops, found with `cpu_pollscan.lua` on those windows:
  - frames 67,079-67,158 (end of bonus scene 3): a two-timer wait at $01C5B8/$01C5E2 (polls
    `$17B0` and `$17B2`, like the bonus-scene wait $1D73C/$1D752 of Phase 0);
  - frames 98,476-98,586 (start of stage 5a): a scripted loop $01B4CC-$01B530 that refreshes the
    credit display ($003FF8) and polls `$17B2`.
  Both are code Phase 0 never executed. They are not load: they account for 191 of the 443 "lag
  frames" of the whole run; the rest are fades and loads (single frames). `cpu_frames.lua`'s
  `WAIT_TST` list should get $1C5B8, $1C5E2 and $1B4D2 (not changed here: the file belongs to the
  CPU report).
- **Non-gameplay:** the ending runs at 30 Hz (128 ticks of 2 frames, up to 314k cycles); stage
  loads take 2-4 frames (up to 785k cycles) as in Phase 0.

Amiga budget (estimate; `full2_cpu.py --amiga` applies `cpu_amiga.py`'s model and speed factors
S = 0.98-1.78 to the gameplay ticks; needed / available CPU time; A500 p99 / max):

| scheme | ticks | A500 best (4 planes) | A500 typical (5 planes, blitter 50 %) | A1200 max (blitter 50 %) |
|---|---|---:|---:|---:|
| 50 Hz logic, 1 tick per frame, HAL replaces the sprite upload | $10-$22 | 69 % / 81 % | 107 % / 126 % | 33-59 % |
| | **$30-$70** | 80 % / 105 % | 125 % / 163 % | **42-77 %** |
| same + metasprite hook | $30-$70 | 61 % / 80 % | 95 % / 125 % | 32-59 % |
| 60 Hz logic, 50 Hz display, buffered (6 ticks / 5 frames), upload replaced | $10-$22 | 82 % / 92 % | 128 % / 144 % | 37-68 % |
| | **$30-$70** | 96 % / 116 % | 150 % / 182 % | **47-85 %** |
| same + metasprite hook | $30-$70 | 73 % / 89 % | 114 % / 138 % | 36-65 % |

With the pessimistic A1200 factor of the Phase 0 verifier (S = 0.84) the 50 Hz worst case
becomes about 90 % and the 60 Hz buffered worst case about 99 % (scaled from the S = 0.98 column).

## 4. Video

`video_capture.lua` recorded all 199,089 frames; `video_analyze.py` re-rendered them with 0 pixel
mismatches against 111 MAME snapshots. `full2_video.py report` and `full2_video.py scroll` give the
tables (outputs `build/full2/video_report.md`, `video_scroll.md`, `video_stats.json`). "Action" =
gameplay frames (D6 $10-$70, no bonus phase) minus full-screen pictures and diamond wipes, as in
video-profile.md. Blitter columns: every 4th frame, world pieces only (HUD = sprite RAM 550-867),
cost as in video-profile.md 8.0 (emulated BOB capacity at 60 % of a 50 Hz frame).

### 4.1 Sprites and blitter load (measured; Amiga capacity emulated)

| area (D6) | action frames | pieces p50/p99/max | world pieces p50/p99/max | per line below HUD p50/p99 | opaque px p50/p99 | grouped blit, 50 Hz frames per displayed frame p50/p99: A1200 8 pl / A500 4 pl |
|---|---:|---|---|---|---|---|
| $10 stage 1 | 13,034 | 126/174/188 | 76/121/139 | 17/28 | 13.3k/18.9k | 2.91/4.84 / 1.98/3.30 |
| $20 stage 2a | 10,047 | 116/207/238 | 70/153/162 | 14/30 | 11.8k/26.1k | 2.72/5.70 / 1.86/3.89 |
| $22 stage 2c | 15,261 | 127/207/270 | 76/162/174 | 23/35 | 13.2k/25.3k | 2.86/5.93 / 1.95/4.05 |
| $30 stage 3a | 2,018 | 145/170/177 | 101/125/129 | 22/34 | 14.8k/17.7k | 3.74/4.86 / 2.55/3.32 |
| $31 stage 3b | 20,995 | 130/208/228 | 83/159/184 | 18/34 | 13.6k/34.1k | 3.21/6.10 / 2.19/4.16 |
| $40 stage 4a | 21,319 | 128/177/202 | 80/128/138 | 17/29 | 13.1k/21.9k | 3.21/5.05 / 2.19/3.44 |
| $41 stage 4b | 7,990 | 114/173/194 | 55/129/143 | 24/39 | 12.1k/18.4k | 2.19/5.19 / 1.49/3.54 |
| $50 stage 5a | 14,342 | 133/211/242 | 86/164/198 | 17/35 | 14.1k/24.2k | 3.26/6.17 / 2.22/4.21 |
| $51 stage 5b | 11,478 | 132/211/229 | 86/165/179 | 17/31 | 13.9k/25.0k | 3.35/6.28 / 2.29/4.28 |
| $52 stage 5c | 12,806 | 147/217/234 | **100**/172/184 | 23/39 | 15.8k/24.6k | **3.64/6.52** / 2.48/4.44 |
| $60 stage 6a | 17,014 | 142/207/254 | 95/163/183 | 20/36 | 14.9k/23.9k | 3.56/6.35 / 2.43/4.33 |
| $61 stage 6b | 13,038 | 142/**218/277** | 91/169/**211** | 23/**43** | 15.3k/26.2k | 3.47/**6.54** / 2.37/**4.46** |
| $70 stage 7 | 27,461 | 114/164/194 | 52/86/129 | 24/36 | 11.8k/17.7k | 2.00/3.38 / 1.37/2.30 |
| **$10-$22** (Phase 0 range, full2) | 39,460 | 124/205/270 | 74/157/174 | 18/33 | 13.1k/25.0k | 2.86/5.73 / 1.95/3.90 |
| **$30-$70** | 148,461 | 129/208/277 | 77/161/211 | 22/37 | 13.3k/25.2k | 2.96/6.17 / 2.02/4.21 |
| 2 players (final room only) | 8,388 | 148/167/175 | 68/88/90 | 24/36 | 15.1k/18.2k | 2.61/3.54 / 1.78/2.41 |

- **One player in stages 5-6 is as heavy as Phase 0's two-player bots.** World pieces p50 86-100
  (full1: 76), p99 163-172, max 211; the grouped-blit p99 of 6.5 frames on the A1200 at 8 planes
  equals Phase 0's 2P corner (5.6-6.5), and the A500 4-plane p99 (4.2-4.5) is at its top
  (3.8-4.4). A 2P game in these stages (not recorded) would be worse again: Phase 0 measured
  16-45 % more world pieces for 2P (p99 / p50).
- Sprites per scanline below the HUD reach 43 (6b); Phase 0's maximum was 48 (2P bots).
- The renderer conclusions of video-profile.md 8 hold and get firmer: metasprite blits,
  static HUD, dirty rectangles and a 25 Hz display are all needed; a full redraw at 25 Hz still
  misses the p99 of stages 5-6 on both machines (A1200 8 planes 3.3x, A500 4 planes 2.2x over a
  2-frame budget).

### 4.2 Scrolling and tilemaps (measured)

| area (D6) | frames with r0-r2 != 4 | BG px right/left (moving frames) | FG px right/left (moving frames) | Y != 504 | FG / BG tile entries changed per frame p50/p99 (frames) |
|---|---:|---|---|---|---|
| $30 tube elevator | 1 | 0/134 (1) | 0/134 (2) | BG only, 1,640 frames | 4/236 (26) / 300/499 (6) |
| $31 street | 21 | 2,225/177 (940) | same | 2 | 9/110 (128) / 13/346 (131) |
| bonus scene 3 (car) | **1,291** | 94/6 (100) | **188/15** (101) | 0 | - |
| **$40 harbour pier** | **20,626 of 21,358** | 1,982/190 (1,474) | **3,761/176** (1,473) | 2 | 10/81 (251) / 1/302 (27) |
| **$41 ship deck** | **8,055 of 8,095** | 1,589/219 (1,308) | **653/827** (373) | 1 | - (2) / - (2) |
| $50, $51, $52 | 5-52 | 1,265-2,224 right | same | both layers, 37-79 frames at the area changes | 5-12 / 8-13 p50; **$51 FG: 12 entries in 1,739 frames** |
| $60, $61 | 17-63 | 2,226-3,248 right | same | 0-2 | 11/20-54 / 15/15-244 |
| **$70 final room** | 1 | **6,142/5,951** (3,645) | same | 0 | 8/14 (188) / 15/15 (285) |
| $100 ending | 29 | 5,267/1,378 (2,509) | same | 2 | 9/289 (211) / 13/480 (233) |

New behaviour that Phase 0 did not see:

- **Independent layer scroll (parallax) in stage 4 and bonus scene 3.** The game writes
  different X values to the two layers (raw `r0 - r2` is no longer the constant 4) in 97 % of
  the harbour frames and 99.5 % of the ship-deck frames. In the harbour the FG layer scrolls
  1.9 times as far as the BG (3,761 vs 1,982 px). On the ship deck the BG scrolls forward while
  the FG moves on its own, forward and back (653 px right, 827 px left, in 373 frames). The car
  bonus scene scrolls the FG twice as fast as the BG. Phase 0's rule "one scroll for both layers"
  (video-profile.md 4.1) therefore holds for every area except $40, $41 and bonus scene 3.
- **Leftward scrolling.** The final room ($70) scrolls both ways (2-4 px per step, 13 % of the
  frames, net zero over 458 s): the camera follows the player inside a room wider than the
  screen. The ship deck FG and the ending also scroll left. Phase 0 saw only rightward motion.
- **Vertical scroll:** the tube elevator ($30) scrolls the BG vertically like the glass
  elevator ($21); the stage-5 area changes are short vertical pans of both layers (37-79
  frames around each change).
- **Animated FG tiles in the back alley ($51):** 12 FG entries are rewritten every few frames
  (1,739 frames, 15 % of the area). Otherwise tilemap traffic matches Phase 0: one 15-entry
  column per layer at 16-px boundaries, full rewrites only at scene setup.
- **Special scenes:** the route map before stages 2-6, and 11 full-screen sprite pictures or
  wipes of 24-75 frames (415 frames in all in stages 3-7). Bonus scenes 2-4 are new layouts
  with few sprites. The ending (66 s, 30 Hz logic) pans full-screen BG pictures,
  rewrites the tilemaps fully (up to 480 entries) and draws up to 455 sprite pieces in a frame
  (p50 146).

**Consequence for the display.** The "single pre-composited playfield" lever of
video-profile.md 8.0 (one bitmap for BG+FG, one scroll) cannot render $40, $41 and the car
bonus scene as they are: these areas need two independently scrolled layers (on the A1200 two
bitmaps with separate scroll, i.e. the 448 KB two-layer model of gfx-assets.md 7.1), or a
port-side simplification (both layers at one speed). Rendering the FG layer alone on five
sample frames of $40/$41 shows it fully opaque on the lowest 80-96 lines (pier and deck floor) in four of
them, and mixed with the BG above, so a two-layer composite is needed only in the upper part of the
screen. The final room needs a bitmap that
scrolls both ways, which the column-update scheme of Phase 0 supports if it can add columns on
both edges.

## 5. Graphics working sets and A1200 chip RAM

Method as gfx-assets.md section 4 (`gfx_usage.lua`, 60-frame windows labelled by the timeline;
fully transparent sprite tiles dropped; "unique" after merging exact duplicates; X-flipped = drawn
mirrored at least once in the run). Store = one ZX0 block per 128-byte chunky tile, **measured**
for every set (`tools/bin/zx0`, sizes cached in `build/full2/zx0_tile_cache.json`). 1 player only.

| set | sprite tiles (unique) | X-flipped | not seen in Phase 0 | BG tiles L0 / L1 / total (unique) | palettes spr / L0 / L1 | sliding max sprites 1 / 10 / 30 s | per-tile store KB |
|---|---:|---:|---:|---:|---|---|---:|
| $10 stage 1 | 4,545 (4,093) | 4,035 | 5 | 607 / 592 / 1,198 (1,144) | 14 / 12 / 5 | 831 / 1,945 / 2,771 | 269 |
| $20 stage 2a factory | 5,446 (4,890) | 5,038 | 16 | 34 / 503 / 536 (483) | 13 / 4 / 4 | 853 / 1,997 / 3,033 | 271 |
| $21 stage 2b glass elevator | 2,262 (2,072) | 2,156 | 0 | 140 / 254 / 393 (367) | 11 / 2 / 4 | 692 / 2,147 / 2,262 | 128 |
| $22 stage 2c hotel | 4,252 (3,901) | 4,022 | 724 | 420 / 301 / 720 (688) | 14 / 7 / 5 | 779 / 1,824 / 2,894 | 247 |
| bonus scene 2 | 428 (398) | 276 | 85 | 57 / 80 / 136 (134) | 7 / 4 / 6 | 274 / 395 / 428 | 27 |
| $30 stage 3a tube elevator | 2,312 (2,101) | 2,126 | 60 | 167 / 428 / 594 (559) | 9 / 3 / 5 | 707 / 1,685 / 2,237 | 133 |
| **$31 stage 3b street** | **7,705 (6,969)** | 7,061 | 2,251 | 294 / 785 / 1,078 (1,043) | 13 / 5 / 9 | **934 / 2,362 / 3,266** | **403** |
| bonus scene 3 (car) | 719 (357) | 500 | 618 | 158 / 511 / 668 (616) | 8 / 3 / 4 | 469 / 677 / 719 | 44 |
| $40 stage 4a harbour | 5,891 (5,352) | 5,463 | 874 | **1,324** / 375 / 1,699 (1,655) | 13 / 11 / 1 | 699 / 1,870 / 2,890 | 351 |
| $41 stage 4b ship | 2,668 (2,472) | 2,551 | 1,248 | 365 / 267 / 631 (624) | 11 / 1 / 1 | 610 / 1,436 / 2,114 | 163 |
| bonus scene 4 | 406 (382) | 268 | 74 | 16 / 458 / 473 (460) | 5 / 2 / 1 | 275 / 388 / 406 | 45 |
| $50 stage 5a downtown | 5,954 (5,106) | 5,485 | 1,199 | 279 / 893 / 1,171 (1,118) | 13 / 8 / 9 | 844 / 2,037 / 2,902 | 301 |
| $51 stage 5b alley | 5,034 (4,612) | 4,757 | 729 | 138 / 310 / 445 (439) | 13 / 5 / 6 | 866 / 2,126 / 3,130 | 273 |
| $52 stage 5c Chinatown | 6,165 (5,476) | 5,704 | 1,056 | 304 / 371 / 674 (632) | 15 / 10 / 11 | **1,012 / 2,460 / 3,382** | 313 |
| $60 stage 6a shops | 5,896 (5,334) | 5,608 | 366 | 794 / 1,111 / **1,901** (1,776) | 14 / 14 / 11 | 917 / 2,060 / 3,217 | 349 |
| $61 stage 6b restaurant/warehouse | 6,606 (5,792) | 6,331 | 1,789 | 432 / 942 / 1,374 (1,221) | 14 / 8 / 4 | 925 / 2,530 / **3,521** | 344 |
| $70 stage 7 final room | 6,606 (5,836) | 6,288 | 4,394 | 105 / 245 / 350 (317) | 10 / 4 / 4 | 659 / 1,686 / 2,369 | 319 |
| $100 ending | 675 (453) | 47 | 454 | 1,142 / 1,744 / **2,883 (2,731)** | 9 / 13 / 11 | 595 / 670 / 673 | 136 |
| **whole stage 2** ($20-$22 + bonus) | 7,566 (6,831) | 7,000 | 825 | 1,291 (1,203) | 14 / 7 / 7 | | 404 |
| **whole stage 3** ($30, $31 + bonus) | 8,497 (7,383) | 7,619 | 2,929 | 1,629 (1,513) | 13 / 6 / 10 | | 439 |
| **whole stage 4** ($40, $41 + bonus) | 6,755 (6,155) | 6,227 | 1,707 | 2,027 (1,983) | 13 / 11 / 1 | | 413 |
| **whole stage 5** ($50-$52) | **9,455 (8,248)** | 8,775 | 2,733 | 1,900 (1,799) | **15 / 15 / 14** | | **496** |
| **whole stage 6** ($60, $61) | 7,987 (7,019) | 7,533 | 2,026 | **2,980 (2,704)** | 14 / 14 / 11 | | 464 |

- **The later areas are bigger than anything Phase 0 sized.** Phase 0's largest set was stage 2a
  (factory) at 6,997 unique sprite tiles, and that was the union with 2-player bots (5,425 in
  full1 alone). In full2, single player only: area $31 has 6,969, stage 5 as a whole 8,248, and the
  1-s working set peaks at 1,012 sprite tiles ($52). 92-96 % of sprite tiles are drawn mirrored.
- **Coverage of the ROM.** full2 and Phase 0 together have now seen 18,195 of the 21,061 non-blank
  sprite tiles and 10,671 of the 11,721 BG tiles (15,511 + 10,056 unique). Only 2,888 sprite tiles
  and 1,051 BG tiles are never displayed (2P-only frames, unused poses, the distributor credit),
  so Phase 0's "half of the sprite and two thirds of the bg content belongs to stages 4+" is
  confirmed. The disk must carry everything, as Phase 0 planned.
- **Sprite store dominates:** per stage the sprite part of the store is 306-422 KB, the BG part
  13-110 KB (52-54 bytes per packed sprite tile, 39-49 per BG tile).
- **The ending** shows full-screen BG pictures: 2,883 BG tile numbers in 66 s, the largest BG set
  of the game, but few sprites.

**A1200 chip RAM** (estimate from the measured stores; gfx-assets.md 7.1 model: store + sprite
cache N x 160 B + 80 KB tilemap-tile cache + 32 KB tables):

| unit loaded at once | worst set | need, N = 1,024 / 2,048 | margin vs 616 KB (both layers as bitmaps, verifier model) | vs 808 KB (one pre-composited playfield, display 256 KB) | vs 872 KB (best ends) |
|---|---|---:|---:|---:|---:|
| Phase 0 (stage 2a with 2P bots) | factory | 664 / 824 | -48 / -208 | | |
| per area (store reloaded at each area change) | $31 | 675 / 835 | **-59** / -219 | +133 / -27 | +197 / +37 |
| | $40, $60, $61 | 616-623 / 776-783 | -7 to 0 | +185 to +192 | |
| per stage | stage 5 | 768 / 928 | **-152** / -312 | +40 / -120 | +104 / -56 |
| | stage 6, 3, 4, 2 | 676-736 / 836-896 | -60 to -120 | +72 to +132 | +136 to +196 |

- **Under the verifier's recommended display model (both tilemap layers as scrolled bitmaps,
  448 KB, sound 300 KB) stages 2-6 do not fit**: 60-152 KB short with a per-stage store, up to
  59 KB short with a per-area store. Phase 0's "margin essentially zero" was for stage 2a; it is
  now negative.
- **With a single pre-composited playfield** (video-profile.md 8.0 item 3; display about 256 KB,
  808 KB left) every stage fits at N = 1,024 with 40-132 KB to spare (1P), and every area fits at
  N = 1,024 with at least 133 KB.
- **Except stage 4.** The harbour ($40), the ship deck ($41) and bonus scene 3 scroll their two
  layers independently (section 4.2), so they cannot use the single pre-composited playfield.
  With two scrolled layers (616 KB left) the ship deck (435 KB at N = 1,024) and the bonus scene
  fit, but the harbour needs 623 KB: **7 KB short** with a per-area store, about 35 KB to spare
  with 16-tile store blocks. Stage 4 must therefore be loaded per area. (Verifier: the -7 KB is
  inside the window-edge error. The last 60-frame window counted for $40 (frames 88,681-88,740)
  also holds the ship deck's set-up, which rewrites VRAM at frame 88,721; 240 unique BG tiles,
  10.6 KB of store, are seen only there. Without that window the harbour needs 612 KB, +4 KB.
  So the harbour margin is about zero, -7 to +4 KB. In the same way, $31's -59 KB includes 175
  unique BG tiles seen only in the window across the $30/$31 change.)
- **Two players** (estimate): the Phase 0 bots had 35 % more sprite tiles per stage than the 1P
  recording. Applied to the sprite part of the store, stage 5 needs about 150 KB more (about
  920 KB at N = 1,024): it then fits only per area, or with 16-tile store blocks (-12 %) and sound
  at the low end. A 2P recording of stages 3-6 would settle this.
- Levers, unchanged from gfx-assets.md 7.1, are now required rather than optional: per-area
  stores, 16-tile blocks, the pre-composited playfield, sound at 300 KB. N = 2,048 is out of reach
  in the busy stages.
- **A500:** the gap grows. Phase 0 asked for 8-18x fewer tiles than stage 2a's 7,629; stage 5
  has 10,047 unique tiles (8,248 + 1,799), so a fully resident A500 set needs **10-24x fewer
  tiles** than the original stage 5.

## 6. Palette (measured)

From the same per-frame pass (`full2_video.py report`, third table). Colours are distinct 24-bit
colours in the final image; colour-RAM entries are distinct (palette, pen) pairs; palettes are
arcade palettes with at least one visible pixel.

| set | colours p50/p99/max | frames <= 32 / <= 64 colours | frames > 128 colours | colour-RAM entries p50/p99/max | palettes on screen p50/p99/max (BG+FG max) | frames > 16 palettes |
|---|---|---|---:|---|---|---:|
| $10-$22 (full2) | 83/110/120 | 1.3 % / 19.6 % | 0 | 112/171/196 | 11/16/18 (9) | 218 (0.6 %) |
| $30 / $31 | 71-77/92-106/95-110 | 0.4-11 % / 10-26 % | 0 | 100-105/120-150/124-161 | 9-11/10-15/11-17 (8) | 18 |
| $40 / $41 | 76 / 60 p50, max 100 | 1.1 % / 11.8 %; $41: 0.7 % / **87 %** | 0 | max 162 | max 17 (8) | 1 |
| $50 / $51 / $52 | 76-80/96-109/103-111 | 0.1-0.7 % / 3-11 % | 0 | max 164 | 12-13/16-19/17-19 (11) | 1,891 (4.9 %) |
| **$60** | 92/129/**140** | 1.3 % / 2.2 % | **190** | 134/186/**211** | 15/20/**21** (12) | **3,560 (21 %)** |
| $61 | 83/106/112 | 0.4 % / 9.0 % | 0 | 109/157/176 | 11/17/19 (11) | 184 |
| $70 | 81/98/102 | 0.2 % / 0.3 % | 0 | 97/115/126 | 9/11/12 (7) | 0 |
| **$30-$70** | 79/116/140 | 0.7 % / 11.3 % | 190 | 106/164/211 | 11/18/21 (12) | 5,654 (3.8 %) |
| Phase 0 (all runs) | 91/117/127 | 0.6 % / 8.4 % (12-bit) | 0 | 126/183/204 | 12/-/19 | 1.5 % |

- **Palette writes stay quiet:** 405 of 148,821 later-stage gameplay frames (0.27 %) change
  palette RAM, up to 584 entries at once (area changes and fades), as Phase 0 found (0.3-0.5 %).
- **AGA:** colour-RAM entries stay within 256 (max 211), so 8 bitplanes still show every frame
  exactly. Two Phase 0 statements no longer hold: "7 planes (128 colours) hold every frame" fails
  in 190 frames of $60 (up to 140 colours), and the "16 banks of 16" scheme of video-profile.md
  8a (one AGA bank per on-screen arcade palette) fails in 3.8 % of the later-stage frames and
  21 % of $60 (up to 21 palettes). Per-stage tile-palette unions reach 29 in stage 5 (15 FG +
  14 BG) and 25 in stage 6 (gfx table, section 5), against Phase 0's worst of 17 (stage 1). The
  scheme needs bank sharing: merge palettes whose used pens fit one bank at conversion time, or
  allocate pens per scene rather than whole palettes.
- **OCS:** unchanged: colour reduction is needed in almost every frame. The ship deck ($41) is
  the one area where 64 colours fit most frames (87 %). Colour counts here are 24-bit; 12-bit
  counts are slightly lower (Phase 0: 80 vs 91 at p50), so the OCS shares are lower bounds.

## 7. Sound (measured)

Music by area (received commands; $04 stage-start jingle, $16 clear jingle and $06 fanfare left out):

| area | song | Phase 0 status |
|---|---|---|
| $10 | $17 | known |
| bonus scenes 1-4, ending | $0D | known (bonus); also the ending |
| $20 | $10 | known |
| $21, **$30** | $08 | known; the tube elevator of stage 3 reuses the glass-elevator song |
| $22 | $09 | known |
| **$31, $61** | **$0A** | Phase 0 guess "later stage": **confirmed** |
| **$40, $41, $70** | **$0E** | guess **confirmed** (harbour, ship, final room) |
| **$50** | **$0C** | guess **confirmed** |
| **$51** | **$0B** | new: never seen in Phase 0 |
| **$52** | **$11** | new |
| **$60** | **$0F** | new |

- Commands: 46 distinct values (Phase 0: 38); new are the songs $0B, $0F, $11 and the OKI
  commands $36, $37, $45, $46, $58 (phrases 23, 24, 38, 39, 57). Music $01, $07 and $15 are still
  never sent.
- OKI phrases started: 28 of 63 (Phase 0: 23). Peak concurrency stays at 4 voices (time share
  1/2/3/4 voices: 42/30/20/8 % of the 1,903 s with sound).
- Latch traffic: 12,325 writes, 8,836 received, **3,489 lost (28 %)** by the overwrite rule.
  Up to **13 writes in one frame** (Phase 0: 7; 8 frames have 8 or more, all hit sequences in
  stages 5-6). SFX writes per minute of play: 163-295 per area in stages 3-6 (stage 1: 227,
  Phase 0's full1: 147 received per minute).
- **Writer sites: no new pattern.** 80 store instructions wrote the latch. All of them are
  covered by the A3 list (pointer load `movea.l $16C(a5),An` within 16 bytes before the store)
  or the direct site $001CDC. 27 A3 sites ran for the first time, so **91 of the 95 pattern
  sites** are now confirmed executed (the code coverage in section 8 gives the same count).
- For the static loss rule of sound.md 8.5: **12 sites are always overwritten** (Phase 0: 7):
  $00A4CA, $00EE38, $0127AA, $01280E, $012CC2, $012D26 plus the new $013256, $0132BA, $013C9A,
  $013CFE, $01879C and $01C158 (instruction addresses). 8 are sometimes overwritten: $0127B2,
  $012816, $012CCA, $012D2E, $01325E, $0132C2, $013D06, $01CA38. The new ones are copies of the
  known hit-sound pairs in other routines.

## 8. Code coverage and patch lists (measured)

`full2_code.py --ranges` lists the code Phase 0 never executed (265 ranges, 55,520 bytes);
`full2_newcode.lua` taps opcode reads only there and runs `code_cov.lua` for the I/O, ROM-write,
unmapped and sound-latch taps over the whole replay. Two windows of `code_cov.lua` with the
ROM-data read tap (frames 42,500-199,089; data region from $01E1FE) give the data coverage.
`full2_code.py` combines everything with the Phase 0 runs (`build/full2/code_full2.json`).
Executed = every word of the instruction fetched, Phase 0's rule.

| | Phase 0 (all runs) | new in full2 | union |
|---|---:|---:|---:|
| executed instructions (of 36,597) | 20,174 (55.1 %) | +14,143 | **34,317 (93.8 %)** |
| executed bytes | 67,614 | +47,164 | 114,778 |
| functions never executed (of 159) | 39 (38,158 B) | 35 now run | **4 (728 B)**: $0059C6, $0058CA, $01D764, $000100 |
| A3 sound-pointer sites executed (of 95) | 64 | +27 | **91**; never: $0082D6, $008510, $008BC6, $01C302 |
| direct latch writes executed (of 3) | 2 | 0 | 2; never: $0050C8 |
| A1 sprite-RAM constants executed (of 11) | 9 | 0 | 9; never: $0058D4, $005982 (inside $0058CA, $0059C6) |

- **The five big actor routines of the jump table at $020AE2** ($00D9B0, $00C7CA, $00F15A,
  $00AEAE, $00BD34; 19,382 B) all run in full2, as code-map.md 2.3 inferred: they are the
  enemy and boss types of the later stages. The window $00C000-$00DFFF, entirely unexecuted
  before, is now 95 % executed. Every 8 KB block of the code region is now 75-100 % executed.
- **I/O sites: nothing new except sound-latch stores.** full2 touched 26 sprite-RAM write
  sites, 5 VRAM0, 5 VRAM1, 5 scroll, 2 palette, 9 input-read and 2 unmapped ($083000) sites,
  all known from Phase 0, and no ROM write. The only sites Phase 0 had not seen are 27
  sound-latch stores (`$140002`), each within 16 bytes after an A3 pointer load (27 A3 sites
  ran for the first time). The highest sprite-RAM entry written is 1,023, as before.
- **Sound-command writers:** 80 store instructions wrote the latch; every one is covered by an
  A3 site or a direct site (section 7). No new writer pattern.
- **Patch lists unchanged:** A1 stays 11 sites, A2 1 site, A3 97 sites (95 pointer loads + 2
  direct writes). The 4 A3 sites, the direct site $0050C8 and the 2 A1 sites that never ran
  stay in the lists: patching them costs nothing and the 1P recording does not prove them dead.
- **New code outside the jump table:** the largest are $01BFB2 (the car bonus scene's wait at
  $01C5B8/$01C5E2 is inside it), $014632, $018BD4, $01BB92, $013D6E and the stage-5 scripted loop
  $01B4CC-$01B530 in $01B48C (section 3). None writes hardware other than the sound latch. 4 fetched words
  ($0041FC, $0042A8, $0048BA, $01B586) lie in gaps of the static listing: inline data read by
  nearby code, not new code.
- **ROM data:** the later stages read 54,743 data words that no Phase 0 run read. The level-map
  tail L ($066100-$079FFF, 81,664 B; Phase 0 read 52 B of it) is now read almost entirely
  (81,172 B), confirming code-map.md's inference. **Never read by any run, after the whole
  game:** D2 ($050000-$0576FF, 30,464 B) and four stretches of D: $022200-$030005
  (56,838 B), $037674-$040133 (35,520 B), $0418F0-$042EA5 (5,558 B) and $0465A0-$0475FF
  (4,192 B), together **132,572 B = 129.5 KB**. They are candidates for the "drop unread data" lever of
  code-map.md 5.4 (up to about 137 KB), with one caveat: full2 is one player with one character,
  so data for other characters, 2P-only or difficulty-dependent content could still sit there.
  Frames 0-42,500 of full2 (stages 1-2) were not tapped for data reads; Phase 0 covered those
  stages.

## 9. Two players (measured)

The only 2-player frames are in the final room ($70): P2 presses start at frames 184,113 and
190,875 and does nothing else, so P2 stands still until it loses its lives (section 2). 8,389
frames have two players in the game.

| | 1P, $70 | 2P, $70 |
|---|---|---|
| CPU busy mean / p99 / max tick (cycles) | 36.7k / 51.2k / 77.1k | 43.0k / 52.9k / 63.3k |
| sprite pieces p50/p99/max | 114/164/194 | 148/167/175 |
| HUD pieces p50 | 59 | 78 |
| world pieces p50/p99/max | 52/86/129 | 68/88/90 |
| grouped blit p99, 50 Hz frames per displayed frame (A1200 8 pl / A500 4 pl) | 3.38 / 2.30 | 3.54 / 2.41 |
| colours max / palettes max | 102 / 12 | 102 / 12 |

- The second player adds about 17 % to the CPU mean and 19 HUD pieces (the P2 status block),
  and costs nothing else measurable here, because the idle P2 neither fights nor draws enemies
  to itself.
- **This says nothing about two active players in the busy stages.** Phase 0's 2P bot runs
  (stages 1-2: CPU p99 107-108k, max 138k; world pieces +16-45 %) stay the only 2P reference,
  and the 1P recording of stages 5-6 already reaches that level (sections 3-4). A 2P recording
  of stages 5-6 is the main remaining measurement gap (section 10).
- No new code path is specific to the mid-game join beyond what section 8 lists.

## 10. What changes in the Phase 0 verdicts

| Phase 0 statement ([feasibility.md](../feasibility.md)) | After full2 |
|---|---|
| "Stages 4 and later have no data at all" (risk 1) | **Closed for one player.** Every stage, boss, bonus scene and the ending measured. Open: two active players in stages 3-7 |
| Logic never overruns; at most 67-69 % of an arcade frame | Still no overrun in 144,763 later-stage ticks, but the worst tick is **80 %** (160.8k cycles, stage 6b); p99 123.6k (was 103.6k) |
| A1200 CPU 35-66 % of a 50 Hz frame worst case (est.) | **42-77 %** at 50 Hz (about 90 % at the pessimistic S = 0.84); 60 Hz logic buffered 47-85 % (about 99 %). 60 Hz logic on the A1200 is now in doubt until M1 measures S |
| A500 CPU "yes at 50 Hz logic if the blitter load is kept down" | Worse, same verdict: typical model p99 125 %, worst 163 % (was 105 % / 137 %); with the metasprite hook 95 % / 125 % |
| Blitter 2.4-7.9x over budget for a naive redraw, worst = A1200 8 planes 2P | Unchanged in kind; **1P stages 5-6 reach the old 2P corner** (grouped p99 6.5 frames on the A1200 at 8 planes, 4.5 on the A500 at 4 planes). A 25 Hz full redraw still misses p99 by 3.3x / 2.2x, so dirty rectangles and metasprites are required, not optional |
| A1200 chip RAM: margin about zero (stage 2, both layers as bitmaps) | **Negative** with both layers as bitmaps: stages 2-6 are 60-152 KB short per stage, up to 59 KB per area. **Positive** with the single pre-composited playfield: +40 KB (stage 5, per stage) to +133 KB and more (per area), at N = 1,024. N = 2,048 does not fit anywhere busy |
| One scrolled playfield with BG+FG composited; dual playfield only for the elevator | **Not for stage 4 and bonus scene 3**: the two layers scroll independently (parallax). Stage 4 needs two layers and a per-area store ($40 at about zero margin at N = 1,024, -7 to +4 KB; +35 KB with 16-tile blocks). The final room scrolls both ways; the tube elevator ($30) is a second vertical-scroll scene |
| AGA colours exact: <= 127 colours, <= 204 entries, <= 19 palettes (<= 16 in 98.5 %) | Still exact at 8 planes (<= 211 entries), but 7 planes no longer suffice (140 colours in $60) and the 16-bank scheme breaks in 21 % of $60 frames (up to 21 palettes; 29 tile palettes in stage 5). Risk 8 grows from "stage 1" to "stages 1, 5, 6": palette merging at conversion is required |
| A500: 8-18x fewer tiles per stage | **10-24x** (stage 5: 10,047 unique tiles per stage, 1P) |
| Sound: songs $0A, $0E, $0C guessed for later stages | **Confirmed**, plus 3 songs Phase 0 never saw ($0B, $0F, $11). 28 of 63 OKI phrases used. Latch bursts up to 13 per frame (was 7): the HAL capture queue needs >= 13 slots per frame |
| Patch lists: A1 11, A2 1, A3 97 | **Unchanged.** No new I/O, sprite-RAM or sound-writer pattern; 91 of 95 A3 sites and 9 of 11 A1 sites have now run |
| 39 functions never executed; $00C000-$00DFFF unexecuted | 4 functions (728 B) never executed; 93.8 % of the static instructions have run |
| Drop D2 and unread parts of D (up to about 137 KB) only after a full-game recording | 129.5 KB (132,572 B) never read in any run (D2 and four stretches of D). Candidate, with the 1P/one-character caveat |
| Special scenes: elevator, 2P bonus scene, wipes, attract pictures | Add: stage 4 parallax, final-room two-way scroll, tube elevator, stage-5 vertical pans between areas, animated FG tiles in $51, the ending (full-screen BG pictures, 30 Hz, up to 455 sprite pieces) |
| "485-frame boot RAM/ROM test" | It is the service screen, shown because full1 starts with the Service switch on |

**Overall verdicts are unchanged** (A1200 yes with renderer compromises; A500 with heavy
compromises; 512K-only A500 no), but the A1200 has less slack than Phase 0 said in all three of
CPU, blitter and chip RAM, and the lean display design is now mandatory.

**Milestone plan changes:**

- M2 gains the stage-4 two-layer parallax mode, two-way column refresh for the final room, the
  tube elevator, and the ending; the composited single playfield becomes the default, not an
  option.
- M3: palette-to-bank allocation must merge or share banks (stages 5-6), not only resolve the
  stage-1 conflict.
- M5: the sound capture queue must hold at least 13 commands per frame.
- M6: per-area tile stores (at least for stages 3-6); per-stage loading only where it fits.
- M7: its "full-game recording" item is done for one player; it still needs a **2-player
  recording of stages 5-6** (the heaviest 1P stages), and `cpu_frames.lua`'s `WAIT_TST` should
  learn the three waits of section 3.

## 11. Files and re-run

Tracked (new): `tools/mame/lua/full2_timeline.lua`, `full2_window.lua`, `full2_newcode.lua`;
`tools/analysis/full2_timeline.py`, `full2_cpu.py`, `full2_video.py`, `full2_gfx.py`,
`full2_sound.py`, `full2_code.py`; this report. All data stays in `build/full2/` (gitignored).

```sh
PY=tools/.venv/bin/python
REC="--playback rec/inp/full2.inp --cfg-from rec/cfg"
# MAME runs (headless, at most 4 at once; each 40-60 min wall time on the whole recording)
FULL2_SNAP_EVERY=1200 $PY tools/mame/run.py --lua tools/mame/lua/full2_timeline.lua --frames 0 --seconds 3400 $REC --out build/full2/timeline -- -exit_after_playback
CPU_SNAP_EVERY=0      $PY tools/mame/run.py --lua tools/mame/lua/cpu_frames.lua    --frames 0 --seconds 3400 $REC --out build/full2/cpu -- -exit_after_playback
VIDEO_SNAP_EVERY=1800 $PY tools/mame/run.py --lua tools/mame/lua/video_capture.lua --frames 0 --seconds 3400 $REC --out build/full2/video -- -exit_after_playback
MUG_GFX_BOT=          $PY tools/mame/run.py --lua tools/mame/lua/gfx_usage.lua     --frames 199089 --seconds 3400 $REC --out build/full2/gfxusage
$PY tools/mame/run.py --lua tools/mame/lua/sound_log.lua --frames 0 --seconds 3400 $REC --out build/full2/sound -- -exit_after_playback
$PY tools/analysis/full2_code.py --ranges     # writes build/full2/unexec_ranges.txt from the Phase 0 runs
CODE_TAPS=io,romw,unmapped CODE_REGS=D5,D6 CODE_LOGW=140002 $PY tools/mame/run.py --lua tools/mame/lua/full2_newcode.lua \
  --frames 0 --seconds 4000 $REC --out build/full2/newcode -- -exit_after_playback
# ROM data reads, two windows (FULL2_FROM = first tapped frame, --frames = last; 0 = end of input)
FULL2_FROM=42500 FULL2_SCRIPT=tools/mame/lua/code_cov.lua CODE_TAPS=romr CODE_ROMR_LO=1e1fe \
  $PY tools/mame/run.py --lua tools/mame/lua/full2_window.lua --frames 120000 --seconds 4000 $REC --out build/full2/romdata_a -- -exit_after_playback
# polling-loop scans of the two long waits (section 3)
FULL2_FROM=67070 FULL2_SCRIPT=tools/mame/lua/cpu_pollscan.lua $PY tools/mame/run.py --lua tools/mame/lua/full2_window.lua \
  --frames 67170 --seconds 3400 $REC --out build/full2/poll_31bonus -- -exit_after_playback

# analysis
$PY tools/analysis/full2_timeline.py                   # -> build/full2/segments.json, timeline tables
$PY tools/analysis/full2_cpu.py --amiga                # -> build/full2/cpu_report.md, cpu_stats.json
$PY tools/analysis/video_analyze.py build/full2/video  # Phase 0 per-frame pass -> frames.npz
$PY tools/analysis/full2_video.py blit && $PY tools/analysis/full2_video.py report && $PY tools/analysis/full2_video.py scroll
$PY tools/analysis/full2_gfx.py                        # -> gfx_report.md, used_gfx_*.json, ZX0 store sizes
$PY tools/analysis/sound_inventory.py build/full2/sound --out build/full2/sound_inv
$PY tools/analysis/sound_latch.py build/full2/sound --out build/full2/sound_inv
$PY tools/analysis/full2_sound.py
$PY tools/analysis/full2_code.py                       # -> build/full2/code_full2.json
```

