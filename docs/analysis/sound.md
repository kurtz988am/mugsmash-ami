# Mug Smashers sound system, and how to reproduce it with Paula (Phase 0 analysis)

This document covers the arcade sound hardware and the Z80 sound program. It lists every sound
command the 68000 game sends, the OKI6295 samples and the YM2151 music. It ends with sized
options for reproducing all of this on the Amiga's Paula chip (A1200 first, then A500).

Legal note: this file holds no ROM content. It gives addresses, counts, sizes, formats and
descriptions only, plus short factual attributions (maker names and a date, paraphrased, never
quoted). Every extracted or decoded artefact sits under `build/sound/` (gitignored),
and the tools that make them read the user's own ROMs through `tools/roms.py`.

**Verification (2026-11-20): confirmed with corrections.** Every decision-relevant measurement
was re-derived independently and matched (command delivery and loss, music timeline, OKI phrase
counts and sizes, decoder bit-exact, loop lengths, Z80 busy). Corrections applied: the logged
writer PCs are MAME prefetch PCs (+6 bytes); the Z80-emulation cost in 8.4 (iterations vs
instructions); song bytecode ≤ 14,913 bytes; 93 immediate-store sites; songs use 5-8 YM channels;
the TL caveat on the 37 voices; two classes of lost writes. The mixer and 68k sequencer costs
remain estimates (Verifier notes in 8.4 and 9).

---------------------------------------------------------------------------------------------------

## 0. Verdict (summary)

* **The sound program is a sequencer driver for the YM2151 and MSM6295.** The song data sits in
  the same ROM, in that driver's own format.
* **The interface is a one-way command sink, which makes it easy to wrap.** The 68000 writes a
  single byte to the latch at $140002. It never reads anything back from the sound side.
  In practice the game only sends three kinds of command: $00 (reset), a music number, or an
  OKI sample number. No fades, tempo changes or stop commands were observed in any run.
* **Commands get overwritten (measured).** In the primary recording, the 68000 wrote 1,920
  commands and the Z80 received 1,416. The other **504 (26 %)** were overwritten 2-23 µs later
  by the next write, before the Z80's NMI handler read them. That handler needs about 29-35 µs
  to reach the latch read. Every delivered write is at least 102 µs away from the next one.
  Command $24 (OKI phrase 5) is **always** lost, so it is never heard. An Amiga HAL that
  delivered every write would play sounds the arcade never plays. Section 8.5 shows how to
  reproduce the loss.
* **Size of the content:**
  * 18 distinct songs, out of 30 music slots in the command table. 12 of them were heard in
    our data.
  * 37 FM patches are used, out of 85 patch slots in the ROM. All of them are mono.
  * The OKI ROM holds 61 phrases (58 unique). 23 are used in stages 1-3, attract and the bot
    runs: 23.8 s of sound, 202,240 bytes as 8-bit PCM at the native 8.5 kHz.
* **Recommended Amiga route: (b), done automatically at build time.**
  1. Write a new 68k player for the bytecode format documented in section 3 (no translation of
     the Z80 code). It interprets the song data extracted from the user's ROM at build time (≤ 14.9 KB) and is driven by a CIA timer at the original 99.88 Hz tick.
  2. Render the 37 FM patches into looped 8-bit instrument samples at build time, with a
     YM2151 emulator (about 360-525 KB for all of them; 43-110 KB per song).
  3. Play the OKI samples as plain 8-bit Paula samples.

  Pre-rendered music (a) does not fit the floppy budget (1.9-4 MB). A hand-made MOD (c) cannot
  be published under the project's "no ROM content" rule, because a transcription is still the
  copyrighted composition.
* **Paula channel split:**
  * **A1200:** mix the 8 FM voices in software into 2 Paula channels (estimated 9-19 % of the
    68EC020; the verifier suggests budgeting 15-30 % on a chip-RAM-only A1200 until benchmarked,
    see section 9), and give the OKI SFX the other 2 channels in hardware.
  * **A500:** no software mixing. Reduce the music to 2-3 voices and let the SFX take channels
    from the music (playable, not arcade-perfect). Paula can only read samples from chip RAM,
    which makes the 512 KB chip-only A500 very tight.
* **CPU (measured on the Z80, then estimated for 68k).** The original driver keeps the 4 MHz Z80
  21.5 % busy on average (p95 53 %, spikes to 100 % at song starts). Converted to 68000 cycles,
  a 68k sequencer costs an estimated 4.5-9 % of an A500 and 1.5-3.5 % of an A1200. Run-time
  YM2151 or Z80 emulation is out of reach on both targets.
* **Coverage gaps:** stages 4 and later are not covered by any data. 6 of the 18 songs and
  35 of the 58 unique phrases were never triggered. Their roles are unknown and their sizes are
  counted in the "all" figures.

---------------------------------------------------------------------------------------------------

## 1. Datasets and method

| dataset | how it was made | coverage |
|---|---|---|
| **full1 (PRIMARY)** | Replay of the user's recording `rec/inp/full1.inp` with `--cfg-from rec/cfg` (Free Play, service mode off). Logged with `tools/mame/lua/sound_log.lua` (SND_MODE=play, SND_YM=1). Run on 2026-11-20 in this attempt. | 34,157 input frames = 569.3 s (MAME exits at the end of the input via `-exit_after_playback`; the last logged frame is 34,156). Content: title, then the player-select screen (f488), stage 1 street (f929, including the boss), the POWER bonus scene (f14080), stage 2 factory (f15173), stage 3 ninja room / elevator / hotel (f27840) until the input ends mid-stage 3. One continue is used (credits go from 96 to 95 between f30300 and f33900). |
| attract | Same logger, no input, default DIPs, Demo Sounds on, 36,000 frames | Attract loop: the "how to play" demo, character bios and the FBI screen. It cycles through 7 songs. |
| bot1_s1-3, bot2_s1-4 | Same logger with `tools/mame/lua/bot.lua`: 1P × 3 seeds × 36,000 frames, and 2P × 4 seeds × 54,000 frames | Stress and worst case for SFX density. Bots reach stage 1-3 (one 2P run plays the stage-3 songs $08/$06/$09). |
| coin probe | `tools/mame/lua/sound_coin.lua`, default DIPs, coin at f400 | A coin insert sends $00 then $14 (credit / select theme). |
| per-song recordings | Previous attempt: `tools/analysis/sound_record.py` + `tools/mame/lua/sound_trigger.lua`. Each song command is written to the latch in an otherwise quiet machine, with MAME `-wavwrite` and a YM2151 register log. | All 18 distinct songs, first pass plus one more loop. |
| static analysis | `tools/analysis/sound_z80seq.py`. Parses the command table and simulates the Z80 driver's sequencer on the ROM data. | All commands. Loop lengths were cross-checked against the real register streams (section 6). |

The previous attempt also produced a full1 log with a service-mode-on cfg. It has been
**discarded and deleted**. The fresh `--cfg-from rec/cfg` replay turned out byte-identical in
its latch log anyway.

Numbers below are marked **measured** (from these logs or renders) or **estimate** (computed
from stated assumptions).

---------------------------------------------------------------------------------------------------

## 2. Hardware and the 68000 → sound interface

* **68000 side (measured from the ROM and the logs).**
  * The game writes sound commands as a word write to $140002; only the low byte is used
    (MAME `reg2_w`, offset 1 → `generic_latch_8`).
  * The latch address is kept in a work-RAM pointer at A5+$16C (= $1C016C). It is set up once,
    at ROM $00030A.
  * 95 code sites load that pointer into an address register. 93 of them (verifier recount;
    first count 92) are directly followed by an immediate store through it. A few more sites write $140002 by absolute address: for
    example ROM $001CDC writes 0, and ROM $0050C8 writes a command held in a stack-frame
    variable.
  * In full1, 50 distinct writer PCs were active.
  * $140004 is also written once per frame (34,157 writes; not sound related as far as MAME
    knows), and $140006 is written once at boot.
* **No feedback path.** The sound side never sends anything back to the 68000: MAME maps
  $140000-$140007 as write-only. Game logic therefore cannot depend on sound timing.
* **Z80 side (MAME driver).**
  * Z80 at 4 MHz (marked "guess" in MAME).
  * Memory: ROM $0000-$7FFF (`mugs_03` is 64 KB, its two 32 KB halves are identical, and only
    the low half is mapped), RAM $8000-$87FF, YM2151 at $8800/$8801, OKI6295 at $9800, latch
    read at $A000.
  * Latch "data pending" drives the Z80 NMI. The YM2151 IRQ (its timers) drives the Z80 INT
    (IM 1, RST $38).
* **Audio routing (MAME).** The YM2151 left and right outputs each go to one side at gain 1.0.
  The OKI goes to both sides at 0.5. All 37 patches set both RL bits, and all 1,042 RL writes in
  full1 had both bits set, so **the music is effectively mono**.

---------------------------------------------------------------------------------------------------

## 3. The Z80 program (the driver for the YM2151 and MSM6295)

Source: the MAME disassembly `build/sound/z80_mame.asm` (made by `tools/mame/lua/sound_dasm.lua`)
and `tools/analysis/sound_z80seq.py`. Addresses are Z80 addresses.

### 3.1 Reset, interrupts, main loop
* **Reset ($0000).**
  * Sets SP to $8800 and raises an "initialising" flag at $8304.
  * Initialises the YM2151, writing timer B = $DD in register $12. That gives
    3,579,545 / (1024 × (256 − 221)) = **99.88 Hz**.
  * Clears the voice tables, clears the flag, enables interrupts and enters the main loop.
* **INT / RST $38 (YM2151 timer B).** Increments a pending-tick counter at $8303 and re-arms
  the timer (register $14). That is all it does.
* **NMI ($0066, latch).**
  * While the init flag is set, it returns at once.
  * Otherwise it stores the latch byte into a **256-byte ring buffer at $8400** (write index
    $8301) and returns.
  * About 116 T-states pass between NMI acceptance and the latch read. Add the instruction
    that was interrupted, and the latch is read 29-35 µs after the 68000's write.
* **Main loop ($0083).**
  * If the ring buffer is not empty, it takes one byte and dispatches it through a handler
    pointer at $821A. That pointer is normally the command dispatcher; it is switched
    temporarily for two-byte commands.
  * Otherwise, if a timer tick is pending, it runs the music/FM sequencer ($035A) and then the
    OKI-sequence ticker ($0DC6).
  * The idle path costs 73 T-states per iteration.

### 3.2 Command dispatch ($00EC) and command classes
| byte | meaning |
|---|---|
| $00 | **Full reset**: all 8 FM channels silenced and released, OKI stopped (all 4 voices), OKI sequence stopped. |
| $01-$7F | **Table command** (see the command table below). |
| $80 | ignored |
| $81-$EF (bit 7 set) | **Stop** command `n & $7F`. Releases the FM channels, or stops the OKI voices, owned by that command. |
| $F0-$F3 | **Two-byte control**. The next latch byte is a parameter: $F0 = tempo; $F1-$F3 = attenuation / fade parameters (via $8210/$8217-$8219). The meaning comes from reading the code; none of these were ever sent. |
| $FE | Stop all music (channel reset, same as part of $00). |
| $FF | Stop all OKI voices. |

**Command table at $1000.**
* A count byte comes first. It says $7F, but only $5F entries are real: entries from $60 up
  overlap the data they point to.
* Then 4-byte entries start at $1002: a 16-bit pointer relative to $1000, a priority byte, and
  a type byte.
* **Type $00, FM track list.** A list of 4-byte records, ended by $FF (records starting with
  $FE are skipped). Each record gives a YM channel 0-7, a "music" flag and a relative pointer
  to that channel's bytecode.
  * A track only takes a channel if its priority is ≥ the priority of the channel's current
    owner.
  * Music tracks also reset the global tempo to $78 and the tempo accumulator.
  * Track lists have at most 8 records. Songs actually use 5-8 YM channels ($06 uses 5, $04 and
    $15 use 6, several use 7; see the song table in section 6). (Verifier correction: an earlier
    version said "all 18 songs use 8 tracks".)
* **Type $FF, OKI phrase.** The bytes are [phrase, attenuation, priority].
* **Type $FE, OKI phrase sequence.** A timed list of phrases. None is defined in this game.
* **Other types: control macro.** These hold tempo/attenuation opcodes. None is defined in this
  game.

**What the table holds in Mug Smashers (static, `build/sound/commands.json`):**
* $01-$1E are music slots, but only **18 distinct songs** exist: $01, $04, $06-$11, $14-$17.
  Slots $02, $03, $05, $13 and $18-$1E reuse song $01's track list, and $12 reuses $10's.
* $1F = "stop music": 8 non-music tracks that key off and end.
* **$20-$5F = OKI phrases 1-64** (command − $1F). All of them have attenuation 0 and the same
  priority, $F0.

### 3.3 Music sequencer and data format
* **Timing.**
  * The sequencer runs once per timer-B tick (99.88 Hz).
  * Music channels only advance when an 8-bit tempo accumulator overflows (`acc += tempo`).
    The rate is therefore 99.88 × tempo / 256 steps per second; at the default tempo $78 that
    is 46.8 steps/s.
  * Per-song tempos run from $5A to $B4, i.e. 35-70 steps/s. Tempo slides exist.
  * Non-music tracks (FM SFX) step on every tick. None is defined in this game.
* **Channel bytecode.** Each channel has a 64-byte state block at $8000 + 64·ch.
  * $00 = no-op.
  * $01-$7F set the note length in steps.
  * $80-$BF is a note: the low 5 bits are a semitone index over an octave base plus a
    transpose. If bit 5 is set, one extra flag byte follows (tie/legato style flags).
  * $C0-$EB are 44 commands, dispatched through a jump table at $08AC. They cover:
    pitch / fine-tune / detune / transpose / octave set and step; volume / expression /
    accent set; volume, expression and tempo slides; tempo set and step; legato key-on;
    explicit key-off; portamento (on/fine/off); gate cap and gate ratio (key-off after
    `length × ratio / 256` steps); vibrato; rest; **select patch** (relative pointer to a
    44-byte patch); jump, call/return, and loop start/end with "if pass ==/!=" branches; end;
    wait.
  * Note numbers go to the YM2151 KC register through the chip's 12-of-16 note-code table.
* **FM patch format.** 44 ($2C) bytes, written in this order:
  * the RL/FB/CON byte;
  * for each of the 4 operators: DT1/MUL, KS/AR, AMS-EN/D1R, DT2/D2R, D1L/RR;
  * noise, LFO frequency, AMD, PMD, PMS/AMS, LFO waveform/enable;
  * the 4 operator TLs;
  * 13 driver-specific bytes.

  The patch bank at $4DE7-$5C82 has room for **85 patches; the songs use 37** (range / 44 bytes; every used patch sits on that 44-byte grid).
  Their algorithms are CON 0-7 (all eight are used). 20 of the 37 use the LFO; noise is never
  enabled.
* **Data extents.**

  | Z80 range | contents |
  |---|---|
  | $1000-$117D | command table |
  | $11C2-$4C02 | song bytecode executed by the simulation (≤ 14,913 bytes; 15,363 is $1000-$4C02 including the command table) |
  | $4DE7-$5C82 | patch bank (the 37 used patches = 1,628 bytes) |
  | $5C83-$7FFF | **~9 KB unreachable by the driver** |

  The unreachable tail has no patch-select or rest opcodes. Its byte statistics look like
  low-amplitude 4-bit ADPCM rather than bytecode, so it is probably leftover EPROM content
  (unverified).
* **Validation of the static model (measured).** `sound_ymlog.py` compared the simulated song
  structure with the real YM2151 register streams recorded from MAME:
  * The key-on pattern one loop apart matches at **92-100 %** for every looping song (100 %
    for 9 of 12).
  * The best-matching loop length agrees with the simulated loop length within 0.02 s.

### 3.4 OKI handling
* **Phrase command ($0C61).**
  1. Read the OKI status register and release the voice-table entries of voices that have
     finished.
  2. Pick a voice in this order: a **free** voice; else a voice already owned by the **same
     command** (retrigger); else the first voice whose priority is ≤ the new one. With all
     priorities equal ($F0), that is always the 4th voice. The phrase is never dropped.
  3. If the voice was busy, stop it, then start the phrase. The driver writes the 2-byte start
     sequence **twice**, with a ~1,600 T-state (0.4 ms) busy-wait after each OKI write.
* **Stop.** A stop command ($80 | n) stops only the voices owned by command n.
* **Sequences.** The OKI-sequence feature (type $FE: a timed phrase list ticked at 99.88 Hz)
  exists in the driver but is unused here.

---------------------------------------------------------------------------------------------------

## 4. Command inventory (measured)

Tools: `tools/analysis/sound_latch.py` writes `build/sound/latch_delivery.{json,txt}`. It pairs
every 68000 write with the Z80's latch reads. `tools/analysis/sound_inventory.py` writes
`build/sound/inventory.{json,txt}`, which holds the OKI starts and concurrency.

### 4.1 Commands that occur
Across all runs, only these values were ever written:

| class | values (count over all runs) |
|---|---|
| reset | $00 (59). Sent at boot and right before each music change. |
| music | $04 (13), $06 (2), $08 (3), $09 (3), $0A (1), $0C (1), $0D (6), $0E (1), $10 (6), $14 (8), $16 (10), $17 (9) |
| OKI SFX | $24, $26, $27, $29, $2A, $2C, $2D, $2E, $30, $34, $35, $39, $3A, $41, $42, $47, $48, $49, $4E, $4F, $50, $51, $55, $56, $59 (25 values = phrases 5, 7, 8, 10, 11, 13, 14, 15, 17, 21, 22, 26, 27, 34, 35, 40, 41, 42, 47, 48, 49, 50, 54, 55, 58) |
| never seen | stop ($81+), $F0-$F3, $FE, $FF, $1F, and music $01, $07, $0B, $0F, $11, $15 |

### 4.2 Primary recording full1: music timeline (frame / 60 = seconds)
| frame | cmd | what is on screen | time playing in full1 |
|---|---|---|---|
| 488 | $14 | credit / start screen (not a player select: m4-design 4.2; the coin probe confirms a coin insert sends $14 too) | 3.7 s (cut) |
| 710 | $04 | stage start jingle | 3.6 s |
| 929 | $17 | **stage 1** street BGM, until the boss is beaten | 219.2 s |
| 14080 | $16 | stage clear jingle | 3.0 s |
| 14261 | $0D | **POWER** bonus scene | 15.2 s |
| 15173 | $04 | stage start jingle | 3.7 s |
| 15392 | $10 | **stage 2** factory BGM | 207.5 s |
| 27840 | $16 | stage clear jingle | 1.9 s |
| 27951 | $08 | **stage 3** ninja room / elevator BGM | 30.9 s |
| 29803 | $06 | fanfare when the elevator area is cleared (victory pose) | 4.6 s |
| 30077 | $16 | area clear jingle (fade to the hotel) | 2.7 s |
| 30238 | $09 | **stage 3** hotel BGM, until the input ends | 65.3 s |

The attract loop cycles one song per demo cycle (91 s each): $17, $10, $08, $09, $0A, $0E, $0C.
The first four are the stage 1-3 songs. So $0A, $0E and $0C are very likely the BGMs of later
stages, but this is **unverified**: no stage 4+ data exists.

### 4.3 Delivery: written vs received by the Z80
| run | writes | received | lost | max writes in one frame | SFX commands received / min |
|---|---|---|---|---|---|
| **full1** | 1,920 | 1,416 | **504 (26.3 %)** | 7 | 147 |
| attract | 220 | 213 | 7 (only $00 right before a music command) | 2 | 20 |
| bot1 (3 seeds) | 4,661 | 3,952 | 709 (15.2 %) | 7 | 126-136 |
| bot2 (4 seeds) | 15,068 | 13,318 | 1,750 (11.6 %) | 7 | 216-228 |

Lost writes in full1, by (lost → overwriting command @ 68000 PC). **Note (verifier):** the PCs in
this section and in 8.5 are MAME's prefetch-advanced runtime PCs, 6 bytes past the start of the
store instruction. The instruction addresses to patch are 6 lower: e.g. $012CC2 ($24) and $012CCA
($47), $012D26 ($48) and $012D2E ($27). Section 2's static addresses ($001CDC, $0050C8, $00030A)
are real instruction addresses.
* $24@$012CC8 → $47@$012CD0: 251 times
* $48@$012D2C → $27@$012D34: 149
* $27@$012D34 → $48@$012D8A: 48
* $47@$012CD0 → $48@$012D8A: 26
* a few rare pairs ($24/$47 at $0127B0/$0127B8, $48/$27 at $012814/$01281C, $27/$26 at
  $00A4D0/$00A4D8, $39/$42 at $0187A2/$0187AA and $00EE3E/$00EE46)

Seven writer PCs are **always** lost: $012CC8, $012D2C, $0187A2, $00A4D0, $00EE3E, $0127B0 and
$012814. Three are sometimes lost, depending on the code path: $012D34, $012CD0 and $01281C.

The gaps are clean:
* every lost write is overwritten 2-3 µs later (back-to-back stores) or 16-23 µs later;
* every delivered write is ≥ 102 µs before the next one.

Two classes of loss (verifier addition): **429** of the 504 are back-to-back stores 2-3 µs apart,
lost whatever the real Z80 clock. The other **75** ($27 logged at PC $012D34, 48x; $47 logged at
$012CD0, 26x; $27 logged at $01281C, 1x) have 16-23 µs gaps and are lost only because the NMI
latency at the assumed 4 MHz Z80 clock is 29-35 µs. If the real Z80 ran at about 5.5 MHz or more,
those would be delivered. This matters for the HAL's timer threshold and for the static rule in 8.5.

Command $24 (phrase 5) is lost on all 1,145 occasions in all runs, and $39 (phrase 26) on all
20. Neither sound is ever heard.

This loss comes out of MAME's model: the latch's "data pending" holds NMI asserted, so a second
write before the read replaces the byte. The real board very likely behaves the same way,
because the handler cannot read the latch sooner than about 29 µs after the write. This has not
been verified on hardware.

### 4.4 SFX use in full1 (commands received; phrase = command − $1F)
* By count: $2C (phrase 13) 559, $47 (40) 239, $27 (8) 217, $48 (41) 75, $26 (7) 73,
  $2E (15) 62, $29 (10) 30, $2D (14) 22, $35 (22) 22, $50 (49) 22, $41 (34) 19, $34 (21) 14,
  $30 (17) 12.
* Rare: $3A, $49, $4F, $42, $51, $56, $2A, $4E, $55, $59.

---------------------------------------------------------------------------------------------------

## 5. OKI6295 samples

* **Format** (`tools/assets/oki.py`).
  * No banking: the 256 KB ROM is the chip's whole address space.
  * The phrase table at $000-$3FF has 128 entries of 8 bytes. Each holds a 24-bit start and an
    inclusive end address, masked to 18 bits. Phrase data starts at $200, so only entries 0-63
    are a real table; entries 64-127 are sample bytes. Commands $5D-$5F (phrases 62-64) would
    play garbage, which is harmless because the game never sends them (verifier note).
  * Sample data is 4-bit OKI ADPCM, high nibble first, decoded to 12-bit.
  * Rate = 1.122 MHz / 132 = **8,500 Hz** (pin 7 high; MAME marks the clock as unverified).
* **Contents** (measured, `build/sound/oki/phrases.json`).
  * **61 valid phrase entries (1-61).** 62-63 are garbage, and 0 is unused by definition.
  * **58 unique samples**: entries 15/16 and 44 alias other phrases.
  * The phrases use 252,928 bytes of the ROM (almost all of it), which is **505,856 samples =
    59.5 s** at 8.5 kHz.
  * Lengths run from 0.18 s to 3.86 s; most are 0.3-0.6 s, and lengths come in multiples of
    256 bytes.
* **Decoder validation** (measured, previous attempt, `build/sound/val/okival.json`).
  * Method: all phrases were triggered directly on MAME's OKI and recorded with `-wavwrite`,
    then each was compared with the decoder output after resampling and alignment.
  * Normalised correlation: **min 0.936, median 0.995, max 0.9999** over 58 phrases. Residual
    SNR is 9-36 dB (median 20 dB). The residual is attributed to MAME's output resampling and
    filtering, not to the decode.
  * This is not a bit-level check of the decoder, but a correlation of 0.99 shows it is the
    same signal.
* **Used in practice** (measured, from the Z80 → OKI writes).
  * 23 phrases were started across all runs: 7, 8, 10, 11, 13, 14, 15, 17, 21, 22, 27, 34, 35,
    40, 41, 42, 47, 48, 49, 50, 54, 55, 58.
  * The 1P recording alone also starts all 23; the bots add nothing new.
  * New phrases by full1 segment: 20 in stage 1; +27 in the POWER scene; +11 in stage 2;
    +58 in stage 3.
  * The longest used phrase is 58 (3.86 s, stage 3).
  * 35 unique phrases were never started (35.7 s, 303,616 bytes at 8.5 kHz). They may belong to
    stages 4+, the ending or bosses, or be unused.

| set | phrases | seconds | 8-bit PCM @ 8,500 Hz (period 417) | @ 7,000 (507) | @ 5,500 (645) | @ 4,250 (835) |
|---|---|---|---|---|---|---|
| all 61 entries (58 unique) | 58 | 59.5 | 505,856 | 416,586 | 327,315 | 252,928 |
| used, stages 1-3 | 23 | 23.8 | **202,240** | 166,550 | 130,860 | 101,120 |
| stage 1 working set | 20 | 18.3 | 155,136 | 127,759 | 100,380 | 77,568 |
| POWER scene | 3 | 1.9 | 15,872 | 13,071 | 10,270 | 7,936 |
| stage 2 working set | 17 | 10.2 | 86,528 | 71,258 | 55,987 | 43,264 |
| stage 3 working set (partial) | 12 | 9.6 | 81,920 | 67,463 | 53,005 | 40,960 |

Periods are for PAL Paula (3,546,895 Hz). At period 417 the rate is 8,506 Hz, 0.07 % fast.

**Voice concurrency.** Measured, using a model of the driver's 4-voice allocation with phrase
lengths from the table, in `sound_inventory.py`. "Busy" means time with at least one SFX
sounding; the shares are fractions of busy time.

| run | SFX busy | 1 sound | 2 sounds | 3 sounds | 4 sounds |
|---|---|---|---|---|---|
| full1 | 310 s of 569 s (55 %) | 45.1 % | 26.0 % | 20.8 % | 8.2 % |
| bot2_s2 (worst 2P) | 693 s of 900 s (77 %) | 46.0 % | 35.0 % | 15.1 % | 3.9 % |
| bot1_s1 | 355 s of 600 s | 66.0 % | 27.6 % | 5.5 % | 0.9 % |

All 4 OKI voices are in use at the peak. With 2 hardware SFX channels, 29 % of full1's SFX-busy
time (about 90 s out of 569 s) would need voice stealing.

---------------------------------------------------------------------------------------------------

## 6. Music (YM2151)

* **WAVs** (48 kHz stereo, MAME): `build/sound/music/cmd_XX.wav`, one per distinct song. Each
  holds the first pass plus one more loop (+3 s), or the one-shot length + 3 s.
* **Register logs**: `build/sound/ym_XX.log`, hard links to `build/sound/music/ym_XX.log`
  (time, register, value). The full1 in-game stream is in `build/sound/log/full1/ym.tsv`:
  214,727 writes in 569 s, 377 writes/s.
* **Per-song stats**: `build/sound/music/ymstats.json` from `sound_ymlog.py`, based on the real
  register streams. Static data is in `commands.json` / `events/cmd_XX.json` (note-event
  streams). The table is generated into `build/sound/song_table.md`.

| cmd | length s (intro + loop) | YM channels | patches | mean polyphony | time with ≤ 4 notes | instrument bank KB @ 11 kHz | heard in | role (evidence) |
|---|---|---|---|---|---|---|---|---|
| $01 | 3.68 one-shot | 8 | 4 | 7.7 | 8 % | 52 | never | unknown. Not the coin sound (the coin sends $14). Also the default for unused slots. |
| $04 | 4.91 one-shot | 6 | 5 | 5.1 | 22 % | 51 | full1, bot | stage start jingle |
| $06 | 4.11 one-shot | 5 | 3 | 4.8 | 22 % | 69 | full1, bot | area-cleared fanfare (stage 3 elevator) |
| $07 | 5.78 + 46.32 | 8 | 8 | 5.0 | 37 % | 95 | never | unknown |
| $08 | 0 + 23.07 | 7 | 5 | 3.6 | 92 % | 57 | full1, attract, bot | stage 3 area 1 BGM; attract demo 3 |
| $09 | 0 + 34.18 | 7 | 5 | 3.9 | 56 % | 68 | full1, attract, bot | stage 3 hotel BGM; attract demo 4 |
| $0A | 0 + 35.79 | 7 | 4 | 3.1 | 92 % | 50 | attract | attract demo 5 (later stage, unverified) |
| $0B | 0.68 + 21.87 | 7 | 5 | 5.3 | 26 % | 61 | never | unknown |
| $0C | 0 + 42.64 | 8 | 5 | 5.0 | 23 % | 55 | attract | attract demo 7 (later stage, unverified) |
| $0D | 0.46 + 45.43 | 8 | 7 | 7.0 | 7 % | 92 | full1, bot | POWER bonus scene |
| $0E | 1.76 + 30.32 | 8 | 7 | 5.6 | 25 % | 96 | attract | attract demo 6 (later stage, unverified) |
| $0F | 7.02 + 14.06 | 8 | 7 | 5.7 | 28 % | 75 | never | unknown |
| $10 | 0 + 39.37 | 8 | 9 | 3.3 | 65 % | 89 | full1, attract, bot | stage 2 BGM; attract demo 2 |
| $11 | 0 + 34.73 | 8 | 8 | 6.0 | 17 % | 65 | never | unknown |
| $14 | 30.75 one-shot | 8 | 7 | 2.9 | 70 % | 110 | full1, bot, coin probe | credit / player-select theme |
| $15 | 3.06 one-shot | 6 | 3 | 4.9 | 18 % | 59 | never | unknown |
| $16 | 3.07 one-shot | 8 | 2 | 7.5 | 8 % | 43 | full1, bot | area / stage clear jingle |
| $17 | 0 + 47.72 | 8 | 7 | 5.0 | 41 % | 95 | full1, attract, bot | stage 1 BGM; attract demo 1 |

How the columns were obtained:
* **Length, polyphony, ≤ 4 notes:** static simulation, measured against the ROM data. Loop
  lengths were cross-checked on the real register streams (section 3.3).
* **"Time with ≤ 4 notes":** the share of the song's time during which at most 4 FM notes are
  keyed on at once. That is how often a straight 1:1 mapping onto 4 Paula channels would lose
  nothing. **Caveat (verifier):** this counts keyed-on notes only; released notes keep sounding
  through their release (RR), so the number of Paula voices really needed is higher than these
  polyphony figures suggest.
* **Instrument bank:** the sum of the patch renders (one note per used octave) that the song
  needs, measured from `build/sound/patchrender/`.

Totals and facts:
* **18 songs**: 483.8 s of intro plus one loop in total; 345.6 s for the 12 songs heard in any
  run; 233 s for the 9 songs of stages 1-3.
* **37 distinct FM voices.** The static parser and the register-stream analysis agree on this:
  a voice is the full operator register image at key-on, **excluding TL**. Verifier addition: with
  modulator TLs included there are 114 distinct images, because 10 of the 37 voices change
  modulator TL between key-ons by up to 12 TL steps (about 9 dB). Their brightness varies, so the
  build-time render needs several TL layers for those 10 voices or accepts a timbre error; the
  instrument bank sizes assume one render per patch and octave.
* All 8 YM channels are used; most songs keep 5-8 sounding at once.
* The LFO is used by every song except $01. Noise is never used, and nothing is panned.
* Driver sequencer: 99.88 Hz tick, tempo accumulator as in section 3.3.

---------------------------------------------------------------------------------------------------

## 7. The sound program's origin

Not covered in the public documents (decision 143).

---------------------------------------------------------------------------------------------------

## 8. Reproducing it on the Amiga

### 8.1 Constraints
* **Paula**:
  * 4 DMA channels of 8-bit signed samples, with a 6-bit volume each.
  * Channels 0+3 are left and 1+2 are right. The source is mono, so a channel pair can carry
    the same mix, or voices can be split across the two sides.
  * The useful rate goes up to about 28 kHz per channel. PAL period = 3,546,895 / rate.
  * **Paula reads chip RAM only.** The A500's $C00000 "slow" RAM cannot hold samples.
* **Software YM2151 emulation at run time is impossible on both targets.** 8 channels × 4
  operators at a 55.9 kHz internal rate is far beyond a 14 MHz 68EC020. Z80 emulation of the
  original driver is also out (see 8.4). The music therefore has to become samples, either
  whole tracks or instruments.
* **The music must be produced at build time from the user's ROM.** A hand-made transcription
  would still be the copyrighted composition, so it cannot be published in the repo either.
  This rules out shipping option (c) as a file. Options (a) and (b) need a YM2151 emulator in
  the build tools; ymfm is BSD-3-Clause, or MAME can be used as an optional tool.
* **Floppy budget:** 3 × 901,120 bytes, shared with graphics, which take most of it.

### 8.2 Options with sizes

**(a) Pre-rendered music streams.** Render each song (intro + one loop) at build time and play it
on 1-2 Paula channels, looping.
* Measured song lengths, estimated sizes:

  | song set | 8-bit @ 11,025 Hz | @ 8,363 Hz | @ 5,512 Hz | 4-bit ADPCM @ 5,512 Hz |
  |---|---|---|---|---|
  | all 18 songs | 5.33 MB | 4.05 MB | 2.67 MB | 1.33 MB |
  | 9 songs of stages 1-3 | 2.57 MB | 1.95 MB | 1.28 MB | 0.64 MB |
* Per stage, for an A1200 that loads per stage: stage 1 song $17 (47.7 s) is 526 KB at 11 kHz
  or 399 KB at 8.4 kHz.
* Fidelity is perfect at a good rate. CPU cost is close to 0, or 1-2 % with a software ADPCM
  decoder (estimate).
* **Verdict:** this does not fit the 1-3 floppy budget next to the graphics, except at low-fi
  4-bit 5.5 kHz quality. It is only reasonable for the short jingles ($04/$06/$16 together are
  12 s, about 100 KB at 8.4 kHz). It is a fallback for the A1200 if (b) sounds wrong.

**(b) Automatic conversion: the Z80 driver's sequencer on 68k + sampled FM instruments (recommended).**
* **Sequencer.**
  * Write a new 68k sequencer that implements the bytecode semantics documented in section 3
    (a clean reimplementation, not a translation of the Z80 code). For scale: the driver's own
    sequencer is about 3 KB of Z80 code between $0300 and $0DC6, plus the dispatcher.
  * It interprets the original bytecode, converted at build time: 16-bit little-endian relative
    pointers become 68k-friendly pointers.
  * **Song data ≤ 14,913 bytes (15,363 with the command table) + patch data 1,628 bytes**, all 18 songs (measured extents).
  * Tick it from a CIA timer at 99.88 Hz (CIA count 7,102 on PAL) so tempo and loops are exact
    and independent of the 50 Hz video.
* **Instruments.**
  * At build time, render each (patch, octave) pair that is used with a YM2151 emulator into
    an 8-bit sample: attack, then a loop for sustaining patches, then the release, or a one-shot
    for decaying patches.
  * Size of the full set (measured with MAME's YM2151, previous attempt): 103 notes, 47.5 s,
    **524 KB at 11,025 Hz or 397 KB at 8,363 Hz**. With trimmed sustain loops (assumption:
    attack 0.2 s + 0.05 s loop, decays capped at 0.8 s) it is about **360 KB at 11 kHz**
    (estimate).
  * Per song, 43-110 KB at 11 kHz, so per-stage loading is easy.
* **Runtime voice engine.** Each sequencer key-on, KC/KF and TL change, and key-off becomes a
  sample voice. Pitch comes from the period; volume comes from TL and expression mapped to the
  6-bit volume or a mixer volume table.
* **Fidelity losses.** The timbre is frozen per octave: FM brightness no longer changes with TL
  or velocity or within the note. LFO vibrato and tremolo, portamento and detune have to be
  approximated (period modulation is cheap). Long evolving notes loop.
* **Total for all 18 songs:** about 380-540 KB raw on disk, or roughly 250-350 KB compressed
  (estimate, delta + LZ).

**(c) Hand-made MOD / MED.** An arrangement of 8 FM voices into 4 channels with sampled
instruments.
* Typical size is 40-120 KB per song; about 150-300 KB for 12-18 songs with shared samples
  (estimate).
* It sounds "Amiga-native", and is the best quality you can get on 4 voices without mixing.
* But it is **not publishable** (see 8.1) and needs a lot of human work. It is only a
  possibility as a **build-time automatic reduction** of (b)'s event stream into a 4-channel
  tracker module (see (d2)).

**(d) Other.**
* **(d1) Z80 emulation of the original driver**, plus (b)'s voice engine: too slow. Measured in
  8.4: the driver is 21.5 % busy on average, and up to 100 % in spikes, on a 4 MHz Z80. An
  interpreted Z80 costs roughly 40-80 68020 cycles per Z80 instruction, and the idle loop alone
  runs about 55 k iterations (about 440 k instructions) per second.
* **(d2) Build-time reduction to N voices.** Run (b)'s sequencer offline, keep the N most
  important channels by role (bass / lead / drums, chosen per song, with optional per-song
  override tables in tools/, which hold no ROM data) and emit a 3-4-channel stream for the
  A500. This is option (c) automated.
* **(d3) Keep the OKI samples as 4-bit ADPCM** and decode them in software: it halves SFX
  memory (101 KB for the 23 used phrases) but costs about 4 × 8.5 k × 35 cycles, roughly 8 % of
  an A1200. Not worth it on the A1200; maybe as a disk format only.

### 8.3 Paula channel allocation

The source mix has music on 5-8 FM voices at once and SFX on 0-4 OKI voices.

| target | music | SFX | notes |
|---|---|---|---|
| **A1200** (68EC020, 2 MB chip, no fast RAM) | (b) with a **software mixer**: the 8 FM voices mixed into 2 Paula channels (one per side, or voices split L/R) at 11-14 kHz | **2 hardware DMA channels**, samples at the native 8.5 kHz (period 417), no CPU cost | The mixer is estimated at 8 voices × 11,025 Hz × 20-30 cycles = 1.8-2.6 M cycles/s = **12-19 % of the 68EC020**, or 9-14 % at 8 kHz. These are estimates: the 020 runs from chip RAM only and competes with the display DMA. If the CPU budget is short: mix 4-5 voices (the ≤ 4-note share in section 6 shows which songs suffer), or 2 voices per channel. With only 2 SFX channels, 3-4 simultaneous sounds (29 % of SFX-busy time in full1) steal the oldest voice. Mixing SFX in as well (4 OKI voices) would add about 6 %. |
| **A500** (7.09 MHz 68000, 512 KB chip) | (d2)/(b) reduced to **2-3 DMA voices**, no mixing | **1 dedicated channel, plus temporarily stealing 1 music channel** for a 2nd simultaneous SFX | Classic Amiga arrangement: playable, not arcade-perfect. With 1-2 SFX channels, 2+ simultaneous sounds (55 % of SFX-busy time in full1) lose the 2nd/3rd sound or a music voice. All samples must sit in **chip RAM**, per stage. SFX for stage 1 take 100 KB at 5.5 kHz (78 KB at 4.25 kHz); the instrument bank for one song takes about 31-80 KB at 8 kHz. That is about 130-180 KB of chip RAM for audio, which is a serious strain next to the screens and blitter graphics. **512 KB chip-only: audio would have to drop to about 64-100 KB** (SFX at ~4 kHz, a smaller instrument set), which is very tight. |

### 8.4 CPU cost of the sequencer

**Method (measured).** `tools/mame/lua/sound_z80load.lua` counts the idle-loop iterations of the
original driver in every frame of the full1 replay: one read of RAM $8302 per iteration, 73
T-states each. Busy = 1 − idle × 73 / T, where T = 4 MHz × the frame's emulated time.
`tools/analysis/sound_z80load.py` writes `build/sound/z80load/summary.json`. The "work" figure
also removes the driver's pure waiting:
* about 1,630 T-states of delay loop per OKI write;
* about 100 T-states of YM busy-flag polling per YM write.

Both are estimates from the code, and a Paula version needs neither.

| segment of full1 | Z80 busy, mean | p95 | work (waits removed), mean | p95 | YM writes/s | OKI writes/s |
|---|---|---|---|---|---|---|
| whole run (34,155 frames) | **21.5 %** | 53 % | **20.1 %** | 47 % | 377 | 12.3 |
| title (no music yet) | 13.0 % | 16 % | 12.7 % | 15 % | 110 | 0.4 |
| stage 1 | 21.9 % | 56 % | 20.4 % | 50 % | 397 | 14.0 |
| stage 2 | 21.5 % | 49 % | 20.2 % | 43 % | 355 | 10.9 |
| stage 3 (partial) | 21.2 % | 51 % | 19.8 % | 45 % | 397 | 8.6 |

What the numbers show:
* **Baseline.** About 13 % of the Z80 goes to the 99.88 Hz tick even with no song playing. It
  walks all 8 channel blocks with slow IX-indexed code.
* **Average.** In game, the work is about 0.8 M Z80 T-states/s.
* **Spikes.** 84 frames are more than 90 % busy. They come at song starts (f489/710/930) and
  at periodic points inside songs, most likely patch loads, which are bursts of YM writes.

**Estimate for a 68k port.** Assume 0.4-0.8 68000 cycles per Z80 T-state for this kind of
8-bit, IX-indexed code. Then the port needs **0.3-0.65 M cycles/s: about 4.5-9 % of an A500**
(7.09 MHz) and **about 1.5-3.5 % of an A1200**. On the A500, a song-start spike could cost a
third of one frame. The port drops the YM-only work (LFO and patch register writes) and keeps
the sequencing, so the real cost should land in the lower half of this range.

> **Verifier note (unverifiable until the port exists).** The Z80 input (0.8-0.86 M T-states/s)
> reproduces; the 0.4-0.8 conversion factor is an assumption. The measured worst burst is about
> 43 ms / 172 k T-states at the start of $16 and contains 364 YM writes (patch loads). The
> "third of a frame" spike figure holds only if that patch-load burst really disappears in a
> sample-based port. A naive implementation (about 1 cycle per Z80 T-state) would cost about 11 %
> of an A500.

**Run-time Z80 emulation is clearly out.** Even the idle path runs about 55 k loop iterations
per second, each of 8 instructions: about 440 k Z80 instructions per second. At 40-80 cycles per
interpreted instruction that alone is about 17-35 M cycles/s, more than either target has. The
busy portion alone (about 0.86 M T-states/s, roughly 120 k instructions/s) would cost 5-10 M
cycles/s. (Corrected by the verifier: an earlier version took the 55 k iterations for instructions
and gave 2.2-4.4 M cycles/s.)

### 8.5 Reproducing the latch semantics in the HAL (A1200 native map and A500)
* **Why writes must be intercepted at the code sites.** With the arcade map in chip RAM,
  $140002 is just RAM. The 68EC020 has no MMU, and the game can write up to 7 commands in one
  frame. Polling once per frame would therefore lose commands, so every write must be caught
  where it happens.
* **How to patch.** At build time, find every `move.w <cmd>,(An)` that follows
  `movea.l $16C(a5),An` (95 sites), plus the absolute-address writes. Replace each store with a
  2-byte TRAP followed by the immediate. This is mechanical, needs no knowledge of what the
  command means, and should be checked against the PCs observed in the logs.
* **How to keep the "overwrite" behaviour (section 4.3)**, in one of two ways:
  1. **Timer rule (faithful, general).** The HAL stores the byte in a one-byte mailbox and arms
     a CIA one-shot of about 50 arcade-µs. Scale it to the target CPU; for example about 50 µs
     on the A1200 and about 100 µs on the A500. A new write before the timer fires replaces the
     mailbox; the timer interrupt commits the byte to the sound engine. The measured gaps
     (≤ 23 µs lost, ≥ 102 µs kept) leave a margin of about 2× on each side. Only the 2-3 µs
     back-to-back class is clock-independent; the 16-23 µs class depends on the unverified 4 MHz
     Z80 clock (section 4.3).
  2. **Static rule.** NOP out the 7 always-overwritten sites, and keep the timer rule only for
     the 3 sometimes-lost sites. Use the **instruction addresses** (MAME PC − 6, e.g. $012CC2,
     $012D26), not the logged PCs.
* **Mute.** The game mutes sound by pointing A5+$16C at a dummy work-RAM byte ($1C4600, set at
  $000326). A hook that replaces `movea.l $16C(a5),An` must still check A5+$16C to keep the mute
  behaviour (from the code-map verification).
* **What the sound engine must implement.** The table semantics: priorities, ownership, and
  the OKI 4-voice allocation of section 3.4. Map those 4 logical voices onto however many Paula
  channels the target grants (A1200: 2 hardware; A500: 1-2 by stealing).

### 8.6 Memory and disk summary (sound only)
| item | A1200 plan | A500 plan |
|---|---|---|
| SFX (used 23 phrases) | 202 KB at 8.5 kHz, all resident (506 KB if all 58 are kept "just in case") | per stage: 78-100 KB at 4.25-5.5 kHz |
| music | sequencer data 17 KB + instruments 360-525 KB (all), or 43-110 KB per song | data 17 KB + 31-80 KB of instruments per stage (reduced set, 8 kHz) |
| chip RAM peak | about 0.3-0.7 MB of the 2 MB | about 130-180 KB of 512 KB (too much for chip-only) |
| disk (compressed, estimate) | about 0.4-0.6 MB | about 0.3-0.4 MB |

---------------------------------------------------------------------------------------------------

## 9. Risks and open questions
* **Stages 4+ are not covered by any data.** The stage BGMs there are only inferred from the
  attract jukebox ($0A, $0E, $0C). The roles of $01, $07, $0B, $0F, $11 and $15 are unknown
  (boss, ending, game over, name entry, or unused?). 35 OKI phrases have never been heard.
  Sizes above give "used" and "all" figures for this reason.
* **FM → sample fidelity** is the main quality risk of (b): timbre changes with TL, LFO and
  portamento. It needs a listening test early in Phase 1 against `build/sound/music/*.wav`.
* **A500 chip RAM** has to hold audio next to the graphics. A chip-only 512 KB machine leaves
  maybe 64-100 KB for audio.
* **A1200 CPU budget.** The mixer cost (12-19 % estimated) must be checked against the
  68EC020 time needed for the wrapped game code (CPU analysis is done elsewhere).
  **Verifier note:** the 20-30 cycles per voice-sample is assumed. On a stock A1200 without
  fast RAM the sample and volume-table reads come from contended chip RAM, so budget **15-30 %**
  until the mixer is benchmarked in the emulator harness.
* **The latch-loss behaviour comes from emulation.** It rests on MAME's latch model plus a
  T-state count. The Z80 clock (4 MHz) and the OKI clock and pin 7 are marked "not verified"
  in MAME.
* **The OKI decoder check is a correlation (median 0.995)**, not a bit-exact comparison with
  MAME's internal stream. (The verification since compared `tools/assets/oki.py` with an
  independent MSM6295 implementation: bit-exact on all 63 parsed entries.)
* **Leftover data:** the ~9 KB tail and the 48 unused patches are not analysed further.

## 10. Files and how to re-run

Tools (tracked, no ROM data):
* `tools/assets/oki.py`: OKI phrase table and decoder (WAVs to `build/sound/oki/`).
* `tools/analysis/sound_z80seq.py`: command table, sequencer simulation, patches → `build/sound/commands.json`, `patches.json`, `events/`.
* `tools/analysis/sound_record.py` + `tools/mame/lua/sound_trigger.lua`: per-song WAV and YM logs → `build/sound/music/`.
* `tools/analysis/sound_ymlog.py`: loop and polyphony checks on the register streams → `build/sound/music/ymstats.json`.
* `tools/analysis/sound_patchrender.py` + `tools/mame/lua/sound_ymwrite.lua`: patch renders → `build/sound/patchrender/`.
* `tools/analysis/sound_okival.py`: decoder vs MAME audio → `build/sound/val/okival.json`.
* `tools/mame/lua/sound_log.lua` + `tools/analysis/sound_runs.sh`: latch/OKI/YM logs for attract and bot runs → `build/sound/log/<run>/`.
* `tools/analysis/sound_latch.py`: delivery and per-segment analysis → `build/sound/latch_delivery.{json,txt}`.
* `tools/analysis/sound_inventory.py`: inventory and OKI concurrency → `build/sound/inventory.{json,txt}`, `oki_used.json`.
* `tools/analysis/sound_estimates.py`: size estimates → `build/sound/estimates.json`.
* `tools/mame/lua/sound_coin.lua`, `sound_snaps.lua`, `sound_z80load.lua` + `tools/analysis/sound_z80load.py`: coin probe, replay snapshots, Z80 load → `build/sound/coin/`, `build/sound/full1/`, `build/sound/z80load/summary.json`.

Commands (from the repo root; MAME runs headless):
```
tools/.venv/bin/python tools/analysis/sound_z80seq.py
tools/.venv/bin/python tools/assets/oki.py
SND_MODE=play SND_YM=1 SND_SNAP=600 tools/.venv/bin/python tools/mame/run.py --lua tools/mame/lua/sound_log.lua \
    --frames 34600 --playback rec/inp/full1.inp --cfg-from rec/cfg --out build/sound/log/full1 -- -exit_after_playback
tools/analysis/sound_runs.sh 4            # attract + bot runs
tools/.venv/bin/python tools/analysis/sound_inventory.py build/sound/log/*/
tools/.venv/bin/python tools/analysis/sound_latch.py build/sound/log/*/
tools/.venv/bin/python tools/analysis/sound_record.py --jobs 4 && tools/.venv/bin/python tools/analysis/sound_ymlog.py
tools/.venv/bin/python tools/analysis/sound_estimates.py
tools/.venv/bin/python tools/mame/run.py --lua tools/mame/lua/sound_z80load.lua --frames 34156 \
    --playback rec/inp/full1.inp --cfg-from rec/cfg --out build/sound/z80load -- -exit_after_playback
tools/.venv/bin/python tools/analysis/sound_z80load.py
tools/.venv/bin/python tools/mame/run.py --lua tools/mame/lua/sound_coin.lua --frames 1600 --out build/sound/coin
```

## Addendum: stages 4 and later (full2 recording)

Added 2026-11-20. Details in [full2-coverage.md](full2-coverage.md) section 7; the text above is
unchanged. Phase 0's "stage 3" ($21/$22) is the end of the game's stage 2; the new data covers
stages 3-7 ($30-$70) and the ending. Measured in MAME (`sound_log.lua` on `rec/inp/full2.inp`).

- **Songs of the later stages (4.2 guess confirmed):** $0A plays in $31 and $61, $0E in $40, $41
  and the final room $70, $0C in $50. Three songs Phase 0 never saw are used too: **$0B** ($51),
  **$11** ($52), **$0F** ($60). The tube elevator $30 reuses $08, every bonus scene and the ending
  use $0D. Still never sent: $01, $07, $15. The full game uses 15 music commands (11 stage/bonus
  songs and 4 jingles).
- **SFX:** 5 more OKI phrases (23, 24, 38, 39, 57): 28 of 63 are used. Peak concurrency is still
  4 voices.
- **Latch traffic:** up to **13 writes in one frame** (4.3 says 7), 28 % of writes lost to the
  overwrite rule. The HAL's capture queue must take at least 13 entries per frame.
- **Static loss rule (8.5):** 12 always-overwritten sites now (7 above), adding $013256, $0132BA,
  $013C9A, $013CFE, $01879C, $01C158; 8 sometimes-overwritten. The new ones are copies of the
  known hit-sound pairs.
- **No new writer pattern:** all 80 store instructions that wrote the latch sit behind one of the
  95 A3 pointer loads or the direct site $001CDC. 91 of the 95 A3 sites have now run.
