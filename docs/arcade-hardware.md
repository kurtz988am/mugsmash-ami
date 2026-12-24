# The arcade hardware: a one-page overview

This page describes the Mug Smashers arcade board as far as the port needs it, so that the other documents make
sense to a reader new to the project. Every fact names its source in brackets. Figures carry the mark their source
gives them: MEASURED (logged from runs of the game in MAME), READ (read from the code), EST. (estimated).

## 1. The board at a glance

| Part | What it is | Source |
|---|---|---|
| Main CPU | Motorola MC68000 at 12 MHz | (MAME -listxml) |
| Sound CPU | Zilog Z80 at 4 MHz (MAME marks the clock as a guess) | (MAME -listxml; sound.md 2) |
| FM chip | Yamaha YM2151 (OPM) at 3.579545 MHz | (MAME -listxml) |
| Sample chip | OKI MSM6295 ADPCM at 1.122 MHz, 4 voices | (MAME -listxml; sound.md 3.2) |
| Screen | raster, 320 x 240, 60 Hz, horizontal | (MAME -listxml) |
| Picture | two scrolling 16 x 16 tile layers and 16 x 16 sprite pieces | (video-profile 0, 4.4) |
| Colours | 768 palette entries in xRGB555 (3 banks of 256) | (code-map 4.2; video-profile 5, 6) |
| Controls | 2 players, 2 coin slots, an 8-way joystick and 3 buttons each | (MAME -listxml) |

MAME lists the game as made by Electronic Devices Italy / 3D Games England, in its
driver edevices/mugsmash.cpp (MAME -listxml).

## 2. Memory map (68000 side)

| Range | Contents | Game's use | Source |
|---|---|---|---|
| $000000-$07BD9B | program ROM: code and data | never written | (code-map 4.2) |
| $080000-$082FFF | video RAM: the two tile layers | write-only | (code-map 4.2) |
| $0C0000-$0C0007 | scroll registers | write-only, 4 writes a frame | (code-map 4.2; video-profile 4.1) |
| $100000-$1005FF | palette RAM, 768 words | write-only, vblank upload | (code-map 4.2; video-profile 5) |
| $140000-$140007 | sound latch ($140002) and two other registers | write-only | (code-map 4.2; sound.md 2) |
| $180000-$180007 | inputs and DIP switches, 4 words IN0-IN3 | read-only | (code-map 4.2; hal.md 5.1) |
| $1C0000-$1CFFFF | work RAM, 64 KB | cleared at reset | (code-map 4.2) |
| $200000-$203FFF | sprite RAM, 16 KB | write-only | (code-map 4.2) |

The game keeps a copy of the palette in work RAM at $1C4000-$1C45FF and copies the changed banks in the vertical
blank (video-profile 5). The main loop runs at interrupt level 4; the arcade's vertical blank is level 6 (code-map
5.2). The ROM has no checksum test: no word of the code is ever read as data (code-map 5.1, MEASURED).

## 3. Video

**Tile layers.** Two layers of 16 x 16 tiles at 4 bits per pixel, 128 bytes a tile (video-profile 4.4, 7):
- BG: opaque scrolling scenery; p50 81, p99 150 distinct visible tiles a frame (video-profile 4.4, MEASURED).
- FG: scenery drawn with pen 0 transparent, in front of BG and always under the sprites: doors, bins, lamp posts,
  the lift's cabin (video-profile 4.4, MEASURED).
- BG and FG never share a tile code: they are separate tile sets (video-profile 4.4, MEASURED).
- One X scroll value drives both layers; Y is the same for both except in a few scenes (video-profile 4.1,
  MEASURED). The vertical-blank routine writes the 4 scroll registers once a frame (video-profile 4.1).

**Sprites.** Each sprite entry is 16 bytes, of which MAME reads the low byte of 5 words: X, attributes, tile number
(high, low) and Y (video-profile 3.1). 16 KB of sprite RAM thus holds 1,024 entries (derived from code-map 4.2 and
video-profile 3.1).
- Every piece is 16 x 16 pixels; in play the game draws a median of 154 visible pieces a frame (video-profile 0,
  MEASURED).
- The sprite ROM holds 24,576 tiles; the game's tile numbers stay below $8000 (video-profile 3.1, MEASURED).
- X-flip is used, Y-flip never (video-profile 3.1, 3.6, MEASURED).
- A character is built from many pieces: 84-85% of pieces belong to groups of 6 or more that share an attribute
  word and touch each other (video-profile 3.6, MEASURED).
- The score panel is made of sprites too: pieces from index 534 up, 95% of them in palette 0 (video-profile 3.6,
  MEASURED).
- Up to 12 distinct sprite palettes in one action frame, p99 10 (video-profile 3.6, MEASURED).

**Palette.** 768 entries of xRGB555 in three banks of 256 (video-profile 5, 6). The vertical blank uploads one
bank in 88-96% of the frames that write the palette, all three in most of the rest (video-profile 5, MEASURED).
At most 127 distinct colours were seen on screen in one frame (video-profile 6, MEASURED).

## 4. Sound

- **The Z80** has its own ROM ($0000-$7FFF), 2 KB of RAM ($8000-$87FF), the YM2151 at $8800/$8801, the MSM6295 at
  $9800 and the latch at $A000 (sound.md 2, from MAME's driver).
- **The YM2151** gives 8 FM channels (sound.md 3.2); its timer B ticks the sequencer at 99.88 Hz through the
  Z80's INT (sound.md 3.1, READ).
- **The MSM6295** plays ADPCM samples on 4 voices (sound.md 3.2, READ).
- **Commands.** The 68000 writes one byte to the latch at $140002; the latch's data-pending line raises the Z80's
  NMI, which puts the byte into a 256-byte ring buffer; the Z80's main loop takes the bytes one at a time (sound.md
  2, 3.1, READ). The latch is read 29-35 microseconds after the 68000's write (sound.md 3.1, from the cycle counts).
- Command classes: $00 a full reset, $01-$7F a table entry (a song or an effect), $81-$EF stop that command, $F0-$F3
  two-byte controls, $FE stop the music, $FF stop the samples (sound.md 3.2, READ).
- **No feedback.** The sound side never answers the 68000, so the game's logic cannot depend on sound timing
  (sound.md 2).
- MAME 0.289 declares one speaker channel (MAME -listxml); every FM patch sets both output bits, so the music is
  in effect mono (sound.md 2, from the logged run).

The Z80 code is called "the sound program" in these documents; sound.md 3-6 describes it.

## 5. Inputs and settings

The game reads 4 words at $180000-$180007, IN0-IN3, active low (code-map 4.2; hal.md 5.1). IN0's low byte holds
player 1's joystick (bits 0-3), button 1 (bit 4) and the 1-player start (bit 7) (hal.md 5.1). The DIP switches sit
in the high bytes of the same words (MAME -listxml masks):

| Port | DIP switches (MAME's names) |
|---|---|
| IN0 | Color Test, Draw SF. |
| IN1 | Service Mode, Coinage, Allow Continue, Sound Test |
| IN2 | Demo Sounds, Lives, Unused SW 2-4, Difficulty |
| IN3 | Draw Objects, Freeze |

The port's free-play preset sets IN1 to $EFFF, the 1 coin 1 credit preset to $E1FF; Service and Freeze always read
off (hal.md 5.1).

## 6. What it means for the Amiga port

- The A1200's chip RAM covers $000000-$1FFFFF, so every arcade region below $200000 exists at its own address;
  sprite RAM ($200000) does not and moves to a 16 KB chip buffer by patching 11 constants (code-map 4.2, 5.1).
- AGA can show every frame's colours exactly with 7-8 bitplanes (video-profile 6); one 320 x 256 x 8-plane buffer
  is 80 KB (code-map 4.2). The display runs 8 planes with the 64-bit fetch (FMODE 3) (video-profile 8.0).
- The sprites become blitter objects. Phase 0's first measurement, before any of the port's renderer work: 28.6 /
  35.8 masked 16 x 16 objects a 50 Hz frame at 8 planes, FMODE 3, blitter-nasty off / on (video-profile 8.0,
  MEASURED in PUAE), far below the arcade's median of 154 pieces. The renderer's answers (whole objects, redrawing
  only what changed, the CPU's work in fast RAM) are in pf-renderer.md, spr-renderer.md and perf2-4.md.
- The YM2151 and the MSM6295 have no Amiga counterpart: the port catches the 68000's commands at the latch and plays
  the music (converted at build time from the sound program's song data, with sampled instruments) and the samples
  on Paula's four channels (m5-design.md).
- [README.md](README.md) lists the documents with the details (the HAL, the renderer, the sound, the loading).

Sources: MAME 0.289's driver edevices/mugsmash.cpp via `mame -listxml mugsmash`; docs/analysis/code-map.md 4.2,
5.1-5.2; docs/analysis/sound.md 2-3; docs/analysis/video-profile.md 0, 3-8; docs/hal.md 5.
