# Milestone 5 design: sound on the A1200

**Status (2026-12-05): a proposal; nothing here is implemented.** Built from the working notes of
phase A under build/perf/m5a/ (untracked): the fact notes m5f1, m5f2, m5f3 and the design notes
m5d1, m5d2. No ROM content. Sections 1-6 are facts, 7-17 proposals: the author decides (section 15).

**How to read the numbers.**
- "m5f1 2" = section 2 of the m5f1 note (the numbering runs through a note's files); "(9)" =
  section 9 here. Numbers are quoted from the notes, not re-derived, with their labels.
- READ = read in the source or the listing; MEASURED = measured by a script or on the emulated
  A1200; MAME = a run of the arcade game in MAME; HRM = Amiga hardware knowledge, NOT checked here;
  EST. = an estimate, with its model; (design) = the design agents' own figure or rule;
  (proposal) = not decided.
- KB and KiB (1,024 b) stand as the notes use them; b = bytes; r/s = renders a second; M = million
  tokens (section 14). $00xxxx = the game's ROM; A5+$xxx = a word of the game's work RAM.

## 0. Summary

**The facts.**
- The port has no sound code and the harness records none (3.1, 3.4). The whole game starts 28
  effect phrases, 292 KiB (2.1); no song fits four channels (6.3).
- The real stock A1200 renders 5.89 times a second with two players, 54 % of the author's bar of
  11, before any sound (6.1); mixing 8 voices would cost an estimated 14-32 % of its CPU (6.2).
- The chip build has no sample room until M6 loads graphics per area (5.1-5.2).

**Phase B, 2026-12-06:** B1's gate passed on the packing route (18), which supersedes 7.3's ladder and
9's split for music: every line packed per note, the lead and the bass pinned, effects never dropped.

**The proposals.**
- One format and one player: songs compiled at build time from the user's ROMs into ranked lines,
  a ladder of levels per target, no mixer on the A1200 (7.3). Effects at the native rate on two
  channels, never dropped (8). The tick on CIA-B timer B, music in real time (10.1-10.2). Capture
  first by a read once per tick, then at the patched write sites (10.3).
- **A gate before any player is written:** the author hears a PC render of the reduced songs (7.4).
- M5 is developed and proved on the fast build first; on the stock chip build with today's content
  it delivers the whole engine and no sound, or stage 1 with reduced sound in a variant build;
  full sound there needs M6's bank (11.1). Sets are built against a byte budget per area (11.2);
  the ROM guard learns the derived data (11.4); the engine takes an estimated 3.7-10.0 KB (11.5).
- Four option rows, sounds for the menu, pause as silence, a sound test (12).
- Proof by a recording, a command log, a reference player and a cost check in PUAE; twelve
  acceptance lines; one hardware round with M4's deferred 145 and one board removal (13).
- Phase B: seven build steps, the hardware round and a close: about 100-230M tokens, of which
  two fix rounds after the hardware runs are 28-78M (14). Twelve questions (15), twelve risks (16).

## 1. The arcade's sound and its command interface

Notation of part I: $00xxxx = an address in the game's code; A5+$xxx = a word of its work RAM
(a long where said); b = bytes; KB = 1,000 b, KiB = 1,024 b (the sources use both: 2.1, 5.6);
us = microseconds of arcade time. Phrase n = entry n of the OKI's phrase table, sent as command
n + $1F. full1 = Phase 0's primary recording (areas $10, $20, $21, $22, one bonus scene); P0 =
all 9 logged runs of Phase 0 (full1, the bots, the attract); full2 = the recording of the whole
game with one player (7 stages, the bonus scenes, the ending). "Not flagged" = without the
listing's run flag.

### 1.1 The hardware and the driver (sound.md 0)

A Z80 beside the 68000 runs the sound program: a sequencer driver for the two chips, with the song
data in the same ROM in the driver's own format. Music: a YM2151 (8 FM voices; 18 distinct
songs in 30 music slots; 37 FM patches used of 85 slots, all mono). Effects: an MSM6295, "the
OKI" (4 voices: m5f1 5, from sound.md 3.4; 61 ADPCM phrases, 58 unique, at 8,500 Hz). The ROMs:
the Z80 program 64 KB, the OKI region 256 KB in two files (m5f1 1, READ tools/roms.py:30-34).
The interface is a one-way command sink: the 68000 writes one byte to the latch at $140002 and
never reads anything back. Three kinds of command were seen: $00 (reset; "stop" in m5f1), a
music number ($01-$1F) and an OKI number ($20-$5C; $60 and above are invalid: m5f1 5, MEASURED
over commands.txt); no fade, tempo change or other stop command in any run.

### 1.2 The 68000 side (m5f1 2: READ and MEASURED over the listing; nothing was run)

- **The pointer.** The long A5+$16C holds the latch address. Setters: the init image (a long
  at ROM $01E832: $140002), $00030A ($140002; executed) and $000326 (a dummy, $1C4600, in the
  work RAM = the mute; never executed in P0). Both code setters lie in the main loop's scene-0
  branch $0002FC-$000334: credits (A5+$1A4) non-zero: $140002; credits 0 and A5+$17D6
  non-zero: the dummy; both zero: the cell is left as it is.
- **The sites.** 97 references to A5+$16C = the 2 setters + 95 loads (92 into A4, 3 into A0).
  Every load is a 4-byte instruction directly followed by ONE store through that register: 93
  store an immediate word (4 bytes; 36 distinct command numbers), 2 a word from a ROM table
  indexed by D1 ($001CF2, $002560: the scene's music). No second store uses the register.
- **No common send routine:** the 95 pairs are scattered over 21 of the code's 4 KB blocks
  (most: $006xxx 15, $008xxx 13, $012xxx 10, $013xxx 10).
- **Two direct writes** bypass the pointer, and with it the mute: $001CDC writes 0 (8 bytes;
  executed; 4 instructions before the table site $001CEE / $001CF2) and $0050C8 (the test
  mode's Sound Test, m4-design 5; never executed). In all 97 store sites.
- **Executed:** the listing's run flag is on 61 of the 95 loads (59 immediate + 2 table).
  code-map 7.6 says 64 of 95 "in some run", sound.md 2 "50 distinct writer PCs in full1"; the
  listing supports 61. The 34 sites not flagged include two whole copies ($0132xx, $013Cxx) of
  the $24 / $47 / $48 / $27 group.
- **Back-to-back pairs:** at 12 places two load + store pairs lie 8 bytes apart: $24 then $47
  x 4 (loads at $0127A6, $012CBE, $013252, $013C96), $48 then $27 x 4 ($01280A, $012D22,
  $0132B6, $013CFA), $39 then $42 x 2 ($00EE34, $018798), $27 then $26 ($00A4C6) and $0D then
  $46 ($01C154, not flagged).
- **Per frame** (MEASURED over P0's latch logs): at most 7 writes. full1: 1,311 frames with
  writes = 851 with one, 360 with 2, 65 with 3, 25 with 4, 7 with 5, 2 with 6, 1 with 7. The
  order is the program's order within the tick (the 68000 side has no queue); the usual groups
  are the back-to-back pairs and "0, then the scene's music" ($001CDC, then $001CF2).

### 1.3 Delivery: written against received (m5f1 2-3, sound.md 0)

- **Measured in MAME** (sound.md 0): in full1 the 68000 wrote 1,920 commands and the Z80
  received 1,416. The other 504 (26 %) were overwritten 2-23 us later by the next write, before
  the Z80's NMI handler read the latch (it needs about 29-35 us to reach the read). Every
  received write is at least 102 us away from the next one.
- **Two classes of loss** (m5f1 3, READ sound.md 8.5): 2-3 us, the first write of a
  back-to-back pair: 429 of full1's 504; 16-23 us: 75, a class that hangs on the Z80's 4 MHz
  clock, which is not verified.
- **Always lost:** sound.md's 7 always-lost writer PCs are the 7 executed first halves of the
  12 pairs (m5f1 2). So $24 (phrase 5; 1,145 writes in P0) and $39 (phrase 26; 20 writes) are
  never heard (m5f1 3, MEASURED), and neither starts in full2 (m5f2 1).
- **A port that kept every write** would play the 26 % too: sounds the arcade never plays
  (sound.md 0), phrases 5 and 26 among them.
- The gaps are arcade times: on the 68EC020 / 68060 they are shorter and differ per model
  (m5f1 6; not measured).
  (Corrected 2026-12-07, s5h2, MEASURED: the $04 -> $17 time at a 1P start equals the arcade's in game frames on
  every model (219 / 220-222 frames without input, 47 / 48 with fire on the map); in seconds the port's is 1.2 x
  longer (50 against 59.85 Hz). 18.9.)

## 2. The commands and their sizes

Sizes are mono 8-bit PCM. A phrase at the OKI's native 8,500 Hz takes 2 b per ROM byte (m5f2 1,
READ sound.md:343-349); it is "used" when the Z80 started it on the chip. No quality level
below has been listened to: these are sizes only (m5f2 3).

### 2.1 Effects (m5f2 1, MEASURED t1.py; all 58 rows: m5f2/t1_effects.md)

| Set | Phrases | s | b @ 8,500 Hz | KiB |
|---|---:|---:|---:|---:|
| all unique (61 table entries; 15, 16 and 44 alias phrase 4) | 58 | 59.5 | 505,856 | 494.0 |
| **used in full2 = the whole game** | **28** | 35.2 | **299,008** | 292.0 |
| used in full1 | 23 | 23.8 | 202,240 | 197.5 |
| full2 only: 23, 24, 38, 39, 57 | 5 | 11.4 | 96,768 | 94.5 |
| sent, always overwritten, never start: 5 ($24), 26 ($39) | 2 | 2.0 | 17,408 | 17.0 |
| never sent (2.4) | 28 | 22.3 | 189,440 | 185.0 |
| in all 7 stages: 4 (sent as $2E), 7, 8, 13, 14, 34, 40, 41, 47, 48 | 10 | 5.0 | 42,496 | 41.5 |
| bonus scenes only: 23, 27, 38, 39 | 4 | 7.8 | 66,048 | 64.5 |

| full2 | st 1 | st 2 | st 3 | st 4 | st 5 | st 6 | st 7 | bonus | title, ending |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| phrases | 20 | 19 | 20 | 18 | 19 | 16 | 13 | 7 | 0 |
| b @ 8,500 Hz | 155,136 | 130,048 | 165,888 | 97,280 | 104,960 | 88,064 | 66,048 | 82,432 | 0 |
| b beyond the 10 | 112,640 | 87,552 | 123,392 | 54,784 | 62,464 | 45,568 | 23,552 | 76,288 | 0 |

- "The 10" = the phrases in all 7 stages; 17 phrases (92,672 b) are in 6 or 7 stages. Phrases
  of one group only: stage 1 48,128 b (54, 55), stage 3 32,768 b (57), the bonus scenes
  66,048 b. Per area: $10 155,136 b and $31 133,120 b are the largest; the other 12 areas hold
  66,048 ($70) to 87,040 b ($50). The largest phrases are 3.86 s = 32,768 b each (57: area $31
  only; 58: stages 2 and 3).
- The bonus column = the frames from a $0D command to the next music command (5 windows in
  full2; the last is the ending, where no phrase starts). The attract's demos (P0, demo sounds
  on) start 8 phrases, all in the used set (10, 13, 14, 17, 21, 22, 48, 49); the 2P bots add
  none (sound.md:363). Trimming trailing silence saves 0.07 % only.
- **"23 phrases, 202 KB" against "28 phrases, 292 KB".** sound.md (0, 8.6): 202,240 b in
  decimal KB = the phrases started in P0, which reaches game stage 2 only. m6-design:71 (from
  build/perf/m4b/d6a/sound_k.py): 298,677 b (trimmed) / 1,024 = 292 KiB = the phrases started
  in full2. Both are right for their data; the difference is the 5 full2-only phrases
  (96,768 b) and the unit. **The whole game needs 28 phrases = 299,008 b = 299 KB = 292 KiB at
  8,500 Hz.** sound_k.md's per-stage rows count each bonus scene into the stage before it
  (stage 1: 21 phrases, 161 KiB); the table above counts the bonus scenes apart.

### 2.2 Music (m5f2 2, MEASURED t2.py -> m5f2/t2_music.md)

Heard = full2's areas; P0 / att = heard in full1 / a song of an attract demo. Seq b = from the
song's track list to the next list. Notes = the (patch, octave) renders the song itself plays
/ all rendered octaves of its patches. H = the measured renders, T = the trimmed model (both
below the table): b at 11,025 Hz for the song's own notes.

| Cmd | Heard in full2 | P0 / att | Intro + loop s | Seq b | Patches | Notes | H b | T b |
|---|---|---|---|---:|---:|---|---:|---:|
| $01 | never | - / - | 3.68 one-shot | 281 | 4 | 8 / 8 | 53,361 | 28,233 |
| $04 | $10 $20 $30 $40 $50 $60 | y / - | 4.91 one-shot | 337 | 5 | 9 / 14 | 33,185 | 28,782 |
| $06 | $21 $30 $60 | y / - | 4.11 one-shot | 162 | 3 | 5 / 15 | 19,293 | 17,425 |
| $07 | never | - / - | 5.78 + 46.32 | 2,074 | 8 | 18 / 23 | 72,434 | 62,090 |
| $08 | $21 $30 | y / y | 0 + 23.07 | 979 | 5 | 11 / 17 | 39,359 | 38,825 |
| $09 | $22 | y / y | 0 + 34.18 | 1,664 | 5 | 12 / 20 | 42,997 | 40,365 |
| $0A | $31 $61 | - / y | 0 + 35.79 | 877 | 4 | 7 / 15 | 23,924 | 24,706 |
| $0B | $51 | - / - | 0.68 + 21.87 | 873 | 5 | 11 / 18 | 39,359 | 38,823 |
| $0C | $50 | - / y | 0 + 42.64 | 1,237 | 5 | 13 / 15 | 48,620 | 42,016 |
| $0D | bonus scenes 1-4, ending | y / - | 0.46 + 45.43 | 922 | 7 | 14 / 18 | 75,300 | 56,033 |
| $0E | $40 $41 $70 | - / y | 1.76 + 30.32 | 1,223 | 7 | 12 / 18 | 62,070 | 44,118 |
| $0F | $60 | - / - | 7.02 + 14.06 | 508 | 7 | 10 / 18 | 43,438 | 32,530 |
| $10 | $20 | y / y | 0 + 39.37 | 645 | 9 | 16 / 17 | 90,294 | 59,997 |
| $11 | $52 | - / - | 0 + 34.73 | 406 | 8 | 14 / 17 | 54,904 | 41,788 |
| $14 | title / start screen | y / - | 30.75 one-shot | 704 | 7 | 12 / 20 | 64,165 | 41,578 |
| $15 | never | - / - | 3.06 one-shot | 205 | 3 | 6 / 8 | 52,258 | 20,290 |
| $16 | each area's clear (14 places) | y / - | 3.07 one-shot | 213 | 2 | 5 / 8 | 19,293 | 19,855 |
| $17 | $10 | y / y | 0 + 47.72 | 1,636 | 7 | 19 / 27 | 66,150 | 63,745 |

- Roles (m5f2 2, m5f1 5): $04 the stage start, $06 a fanfare, $16 an area's clear, $14 the
  title / coin jingle (3.5), $0D the bonus scenes and the ending. $12 is the same song as $10.
- **H** (READ tools/analysis/sound_patchrender.py): MAME's YM2151; one note per patch and
  octave that any song uses, held 1.5 s and released 1.0 s, at the patch's base levels (no
  velocity or key scaling). Stored: a note that decays while held as a one-shot to -40 dB (25
  of 103 notes), a sustaining one as 0.35 s (attack and room for a loop; no loop points were
  computed). 103 notes, 47.5 s: 524,018 b @ 11,025 Hz / 397,493 @ 8,363 / 261,985 @ 5,512.
- **T** (EST.: estimates.json, never rendered): a sustaining note = 0.2 s attack + 0.05 s
  loop, decays capped at 0.8 s: 360,300 b @ 11,025 Hz for 104 samples (356,660 b over the 103
  rendered notes). Neither model has the level layers of the 10 voices whose modulator level
  changes between key-ons (sound.md:443-447).
- **Totals.** 18 songs: 14,946 b of sequence (+ 35 b of non-song lists, + 382 b of command
  table), patch data 37 x 44 = 1,628 b, 103 notes. **The 15 songs of the whole game: 12,386 b
  of sequence, 34 patches, 92 notes, H 428,321 / T 317,288 b**; their per-song H figures sum
  to 722,358 b, so shared voices save 41 %.

### 2.3 Sizes per option (m5f2 3, MEASURED t3b.py -> m5f2/t3_sizes.md)

A stage = its areas, the jingles sent in them and the bonus scene after it (stages 1-4).

**(a) Pre-rendered music** (intro + one loop; one-shots + a 0.5 s tail; KB = 1,000 b). The 15
used songs last 423.9 s: 3,392 / 4,674 / 6,783 / 9,348 KB at 8,000 / 11,025 / 16,000 / 22,050
Hz; all 18: 483.8 s, 3,870 / 5,334 / 7,740 / 10,667 KB. Per stage 1-7 at 8,000 Hz: 821 / 1,249
/ 947 / 696 / 871 / 564 / 285 KB (102.6 / 156.1 / 118.3 / 87.0 / 108.9 / 70.5 / 35.6 s); the
title ($14) 250, the ending ($0D) 367. One song at a time: the longest, $17 (47.7 s), is 382 /
526 / 764 / 1,052 KB; the jingles $04, $06, $16 together (13.6 s) 109 KB at 8,000 Hz.

**(b) Sequence + instruments, (c) effects:** the sets and the peak chip RAM per stage, in b.
H and T at 11,025 Hz, fx at 8,500 Hz (the phrases include the stage's bonus scene); hi = H +
fx; mid = T + fx; lo = T @ 8,363 Hz + fx @ 5,500 Hz.

| Group | Seq b | Notes | H | T | Phrases | fx | hi | mid | lo |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| stage 1 | 3,108 | 41 | 174,636 | 146,577 | 21 | 164,864 | 339,500 | 311,441 | 217,863 |
| stage 2 | 4,922 | 53 | 254,236 | 193,452 | 21 | 153,600 | **407,836** | 347,052 | 246,131 |
| stage 3 | 3,490 | 36 | 159,421 | 132,355 | 23 | 218,112 | 377,533 | 350,467 | 241,529 |
| stage 4 | 2,695 | 37 | 179,817 | 138,202 | 20 | 120,832 | 300,649 | 259,034 | 183,018 |
| stage 5 | 3,066 | 39 | 147,404 | 127,481 | 19 | 104,960 | 252,364 | 232,441 | 164,616 |
| stage 6 | 2,097 | 27 | 108,045 | 91,315 | 16 | 88,064 | 196,109 | 179,379 | 126,249 |
| stage 7 | 1,436 | 16 | 77,505 | 59,340 | 13 | 66,048 | 143,553 | 125,388 | 87,749 |
| attract, sounds on | 8,965 | 67 | 305,282 | 231,711 | 8 | 43,008 | 348,290 | 274,719 | 203,593 |
| whole game | 12,386 | 92 | 428,321 | 317,288 | 28 | 299,008 | **727,329** | 616,296 | 434,154 |
| all 18 / 58 | 14,946 | 103 | 524,018 | 356,660 | 58 | 505,856 | 1,029,874 | 862,516 | 597,862 |

- Songs: stage 1: $04 $0D $16 $17; 2: $04 $06 $08 $09 $0D $10 $16; 3: $04 $06 $08 $0A $0D $16;
  4: $04 $0D $0E $16; 5: $04 $0B $0C $11 $16; 6: $04 $06 $0A $0F $16; 7: $0E $16; the attract
  with demo sounds on: $14 + 7 demo songs. The title ($14 alone) and the ending ($0D alone, no
  phrase) are 2.2's rows; their lo is 31,539 and 42,504 b.
- Effects by rate (linear), the 28 used: 299,008 b @ 8,500 Hz / 246,241 @ 7,000 / 193,475 @
  5,500 / 149,504 @ 4,250. One instrument set per song: H 19,293-90,294 b, T 17,425-63,745 b.
- The sequence data needs no chip RAM, only the samples do (on the stock A1200 all RAM is chip
  RAM).

### 2.4 Never sent, never triggered

- **Phrases never sent** in P0 or full2: 28 (22.3 s, 189,440 b): 1-3, 6, 9, 12, 18-20, 25,
  28-33, 36, 37, 43, 45, 46, 51-53, 56, 59-61 (m5f2 1, MEASURED). **Sent, never started:** 5
  and 26 (1.3). So 30 of the 58 never start.
- **The code's immediates:** 36 distinct numbers = stop, 5 songs, 30 OKI commands, beside the
  songs of the 2 table sites (m5f1 5, MEASURED). As counts, 30 = the 28 used + the 2 always
  overwritten; the notes list neither the 30, nor the 5 songs, nor the tables' songs (5.5).
- m5f1 5 puts $36, $37, $45, $46, $58 among the commands never heard ("sites never run"): that
  holds for P0. They are the 5 full2-only phrases (23, 24, 38, 39, 57): full2 starts them.
- **Songs never heard:** $01, $07, $15: not in P0, nor in full2's play to the ending (m5f2 2,
  MEASURED). $01: a 3.68 s one-shot on 8 channels, also the entry of 12 unused command slots;
  $07: a full BGM (5.78 + 46.32 s, 8 patches, the largest sequence); $15: a 3.06 s one-shot.
  Roles unknown (sound.md:660). They add 2,560 b of sequence and 11 notes (95,697 b H).
- **Settled (phase B session 2, build/perf/m5b/s2q_note.md): the game cannot send $01, $07 or $15** (READ
  over every latch writer: none of the 93 immediates, no reachable entry of the attract table ($001CF2, 10 entries)
  or the stage table ($002560, 14 entries); nor any of the 11 other command slots that lead to $01's data: $02 $03
  $05 $13 $18-$1E). Only the test mode's Sound Test ($0050C8) writes them. MAME (8 runs: game over, continue taken
  and not, 2P join, one or both players dead, one continuing, a time-up) wrote only commands the recordings had.
  Not run in MAME: the name entry (no sound site there: READ) and stages 2 and later. M6's sets leave all three out.

## 3. The port today

### 3.1 No sound code; Paula as the boot leaves it (m5f1 1-2)

- src/ holds no sound code and no reference to AUDx, ADKCON or the audio filter (MEASURED: a
  grep of src/ finds 7 lines in 4 files, all false hits).
- READ: the boot writes $7FFF to INTENA, INTREQ and DMACON; the HAL later enables only INTEN,
  VERTB, SOFT, EXTER, PORTS and DMAEN, COPEN, BPLEN, BLTEN. Audio DMA (DMACON bits 0-3) and
  the audio interrupts (INTENA bits 7-10, level 4) stay off. Never written: AUDx; ADKCON (its
  audio modulation bits 0-7 are as the boot ROM left them: HRM, a sound init must clear
  them); the audio filter (CIA-A PRA bit 1, with the power LED). The crash path writes $7FFF
  to INTENA and DMACON (hal.s:4045-4046): as it stands it would silence audio DMA.
- $140002 is plain chip RAM in every build (region LATCH, a 4 KB CPU-only page): hal_restart
  clears it once, nothing reads it, and the game's word write leaves the tick's last command
  in $140003 (READ, MEASURED). No patch touches a sound site: the 95 pairs overlap none of
  m2_patches.tsv's 14 sites nor hal_menupatch's (MEASURED; the nearest pair ends 4 bytes
  before the menu patch at $000360). Fast profile: the cell A5+$16C lies in fast RAM with the
  work RAM; $140002 stays where it is.

### 3.2 The tools, the Phase-0 data, the way to an ADF (m5f1 1)

- Phase 0's data under build/sound/ (gitignored; MEASURED: all exist): the phrases decoded by
  tools/assets/oki.py (bit-exact with MAME), the static analysis of the driver's data, the 18
  songs recorded in MAME (WAV + YM register log), each FM patch rendered per octave, the latch
  / Z80-read / OKI logs of the 9 runs, the sound test's log. The scripts: m5f1 1's table.
- ROMs to ADF (READ tools/build/m2.py:20-34): roms.py verifies each ROM by SHA-1 and loads
  the regions; the image is patched; stores.py builds the tile store; Shrinkler packs the
  image, the stores and any `--blob PATH@ADDR` file; vasm assembles the payload with the
  blobs; adf.py writes the ADF; all under build/. A sound extraction sits beside the
  tile-store step and enters the payload as blobs.
- romguard (the commit / push guard) matches the audiocpu and oki ROM bytes and the OKI PCM as
  oki.py decodes it (16-bit BE / LE, 8-bit: READ romguard.py:430-446). It does NOT catch
  resampled or filtered PCM, nor rendered YM audio.

### 3.3 The BUILD RULE (m5f1 4, READ)

- Code added after M3 exists only in the playable build; scenario, timing and bench ADFs stay
  byte-identical (m4-design 12.4); build/perf/m4b/scen_sha.sh proves it by SHA-1 against a
  baseline, with the bench build id pinned.
- **The flag:** HAS_SCENARIO (generated by m2.py; 0 = the playable build): 19 `ifeq
  HAS_SCENARIO` in hal.s, 2 in r_main.s (MEASURED). M4's code, data and level-2 vector lie
  inside it; an audio (level 4) or CIA vector goes the same way. Data on disk: the playable
  build has its own content set ("m2p") and takes `--blob` files.
- **Patches:** m2_patches.tsv is applied to EVERY build (m2.py:886-889), so it cannot carry a
  sound patch. M4's game patches are written at RUN time by hal_menupatch (under the flag,
  after the unpacking, before cpu_flush; about 12 sites, HAL-side constants): the image on
  disk is the same in every build. A capture's sites can go that way, or into a second table
  that m2.py applies to the playable build only (none exists today).
- Sound must not go into m1_patches.tsv, m2_patches.tsv, fast_wram.tsv, src/boot/boot.s, an
  unconditional line of hal.s, r_main.s or the five modules, nor an m2map.py value that a
  scenario build assembles (taking S3 back is one: 5.1).

### 3.4 The test harness (m5f1 1, 4)

- **No harness can hear or check sound today:** MAME runs with `-sound none` unless `--wav`,
  and emu.py discards the PUAE core's audio (READ emu.py:264-270).
- No reader reads $140000-$140007 (MEASURED). The play scripts press inputs at fixed frames:
  sound code that lengthens a tick or drops a render can move an event by a frame (EST.).
  opts.py does not read +$17D6. m2accept.py: the playable SHA-1 and the free bytes change
  with M5 (re-accept); the baseline ADFs must not.

### 3.5 What M4 left (m5f1 5, READ; m4-design 18)

- **Demo Sounds:** A5+$17D6 (a word, 0 = on), copied from the DIP once at boot; later the
  variable itself must be written. Its one reader is main $00031E, on each scene-0 pass
  without a credit (1.2). "Off" silences the pointer sends of the attract (demo, ranking,
  title screens) and nothing else; $001CDC's zero still arrives. The port: fixed "On", no
  demo-sound byte in the settings block; a credit comes only with a press, so the attract is
  all the setting covers there too.
- **The pointer trap:** from off back to on the pointer is NOT restored (with $17D6 = 0 and no
  credit the code leaves the cell alone): the attract stays silent until a credit comes.
- **Under the menu:** entering scene 1 the game sends $14 once ($000354 / $000358, behind the
  flag A5+$1C2), before the first hal_menu call. It is the code's ONLY $14 site, so the
  arcade's "coin" jingle (sound.md 4.2): a one-shot of 30.75 s, cut in the runs after
  0.5-3.7 s by the next music command. At the start: $00 ($002922), $04 ($002D6A), the stage
  intro $01B006 ($55, $56 twice), then the stage's music (table site $002560).
- **The silent screens:** the start / join / continue routine $001ABA, the player state
  machine $019150 (countdown, name entry) and the name entry's $018AF4 / $018BD4 hold NO sound
  site (a routine they call is not excluded: 5.5). The HAL's own screens (menu, OPTIONS,
  redefine, join, pause, quit) send nothing. Pause skips the game's body: nothing is sent,
  and nothing would stop a playing song or sample.
- Sent outside the fights (roles not identified): the music one-shots $14, $04 (EST.: a music
  command replaces the playing song); OKI $55, $56, $59, $4E, $3A, $58 (not flagged), each
  taking one of the 4 OKI voices and leaving the music playing (sound.md 3.4, 8.5).
- **The arcade's sound test** (m4-design 5): a sub-screen of the test mode (Service Mode DIP
  on at boot, then the Sound Test DIP): P1 chooses a code, P1 Start writes it through $0050C8;
  numbers, no names. The port cannot reach it (the DIPs are preset). Phase 0 drove it in MAME
  (141 rows). What a list would hold (MEASURED over commands.txt): $00; 12 loops ($07-$11,
  $17), 7 one-shots ($01, $04, $06, $14, $15, $16, $1F), 12 alias numbers; OKI $20-$5C.

## 4. Capturing the commands: the options

Facts only (m5f1 3); no choice is made in part I. Sites and pairs: 1.2; delivery: 1.3. Every
patch form is an address plus HAL-side opcodes: the command words stay where the ROM has them.
The costs are EST.: nothing was built.

| Option | Game patches | Delivers | Cost per command |
|---|---|---|---|
| A3: the load becomes a short call | 95 x 4 b + 2 direct x 8 b | every write | ~10 instructions |
| A3 by TRAP | 93 x 2 b; 4 sites in a form of their own | every write | A3 + TRAP, RTE |
| A3 by a long call | 93 x 6 b; 3 sites in 8-b forms | every write | A3 + ~3 instructions |
| A3': the HAL reads once per tick | 0 | each tick's last write | 1 read, 1 store per tick |
| retarget A5+$16C at a HAL cell | 2 x 4-b operands | as A3' | as A3' |
| a faster poll by a timer | 0 | by its period | per period (section 6) |

- **A3** (READ code-map 5.1): each load becomes `jsr abs.W` to one of two hooks (A4, A0) that
  return the next queue slot; the game's own store fills it. The hooks must lie below $008000
  (code-map: $000008-$0000FF, free on the A1200 because VBR points at the HAL's table; on M8's
  68000 the vectors live there) and must test A5+$16C, or the mute is lost.
- **By TRAP** (READ sound.md 8.5): the store's opcode word becomes a TRAP, the immediate
  stays; the register still holds the pointer, so the mute is one compare. **By a long call**
  (found by m5f1): `jsr abs.L` replaces the load and the store's opcode word, the immediate
  stays at +6 (READ: store = load + 4 at all 93 sites) and the hook reads it through its
  return address; the hook can lie anywhere in the HAL, as the kinds hook and mark do today.
- **Every A3 form keeps EVERY write**, the 26 % of 1.3 included, so its queue needs an
  overwrite rule (READ sound.md 8.5): (i) a CIA one-shot of about 50 arcade-us per write, or
  (ii) static: the 12 first halves of the back-to-back pairs stay UNPATCHED (12 fewer patches,
  no code: their writes fall into plain RAM as today). (ii) reproduces the 2-3 us class (429
  of full1's 504 losses); the 16-23 us class (75) needs the timer or a rule per site.
- **A3'** (READ code-map 5.1): the HAL reads $140002 once per tick (hal_tick_end is the tick's
  end in every build), then stores a "nothing" marker with a non-zero high byte. MEASURED over
  P0's 9 logs: the last write of a frame is always one the Z80 receives (0 exceptions in
  17,336 frames with writes), so A3' never plays what the arcade does not. It drops 1,563 of
  the 18,899 received commands (8.3 %); by kind of run: full1 105 of 1,416 (7.4 %: $27 x 57,
  $47 x 21, $29 x 19); bot 1P 0.5-1.8 %; bot 2P 9.1-10.5 % ($2C, $2D, $2E, $26, $34); attract
  92 of 213 (43 %: $2C, $4F, $2D). Of the music commands only $00 is dropped (6 times, each
  before another command of the same frame): no song start is lost. The mute needs nothing:
  muted writes never reach $140002.
- **Retargeting** (the operand at $00030A and the init image's long at $01E832, or the HAL
  rewrites the cell): a plain cell keeps only the last write, as $140002 does: nothing is
  gained on the A1200; it is what M8 needs (no RAM at $140002 there). Without an MMU no write
  can trap. **The mute path** ($000326) is no capture: it swaps the pointer for a dummy, and
  $001CDC bypasses it. **A faster poll** must run under 102 arcade-us to tell two received
  writes apart.
- **Builds touched** (m5f1 4): a patch in m2_patches.tsv reaches every build; one written at
  run time under the flag, or from a playable-only table, the playable build alone (3.3). A3'
  patches nothing; a retargeted A5+$16C would show in m2check's work-RAM compare.

## 5. Memory and disk: the facts

In this section KiB = 1,024 b: m2-design and m6-design write "KB" for KiB, so M5's "300 KB" is
300 KiB = 307,200 b (m5f2 4). hi / mid / lo: 2.3. "m6's rates" = effects at 8,500 Hz and the
measured instruments x 0.76 (for 8.4 kHz).

### 5.1 Chip RAM today (m5f2 4)

- **The map as built** (READ m2-design.md:1365-1378): all 2,048 KiB are assigned: the
  arcade's pages 622, the packed tile store 556 (S1 192, S2 192, S3 172; S4's 20 inside the
  image), renderer 764, copper 40, HAL region 62, status 4. No sound buffer is counted.
- **18,072 / 16,196 b** (chip / fast build; MEASURED, M4's build reports) = the unused tail of
  the HAL region ($110000 - hal_resident_end): room for resident code and tables, not for
  samples; in the fast build that region runs in fast RAM, so its tail is not chip RAM.
- **The region once reserved for sound**, S3 (176,128 b at $1D4000; m2map.py:190 still says
  so), is full: the playable build's content set (stages 1-2 up to bonus scene 1, the player
  frames) leaves 36 b in S1, 42 in S2, 4,042 in S3 and 14,670 in S4 (MEASURED).
- **Chip build (the stock A1200): no sample room today.** Slack 18,072 + 18,790 b; the 10
  common phrases alone are 42,496 b. With a content set that fits S1 + S2 + S4 (418 KiB;
  stage 1's set is 270) S3 would return: it holds area $10 at T @ 8,363 Hz + effects @ 4,250
  (157,293 b), not at lo (180,108 b). Two cache levers of m2-design.md:1350-1356 (64 + 40
  KiB, each at a render cost) and S3 make 276 KiB; area $10 at hi is 260.
- **Fast build** (READ m2-design.md:1384-1387): 168 KiB move to fast RAM and their chip
  ranges "are not reused yet": 172,032 b in two pieces (62 KiB at $100800; 100 KiB at
  $1BB000-$1D3FFF, directly below S3); with S3 340 KiB (stage 1 at hi: 332). With >= 2 MB of
  fast RAM (EST.) the stores and all CPU-only data can leave chip RAM (1,320 KiB); the whole
  game's sound at hi is 710 KiB.

### 5.2 After M6's per-area loading (m5f2 4)

READ m2-design.md:1391-1395, m6-design:85-87: one bank of 590 KiB (S1 + S2 + S3 + S4's hole)
holds an area's graphics AND the sound; with 300 KiB of sound 290 remain, and 7 of 19 areas
need more (3b 403, 4a 351, 6a 349, 6b 344, 7 319, 5c 313, 5a 301; 1P sets). MEASURED (t4.py;
KiB; room = 590 - the graphics of the stage's largest area):

| Stage (with its bonus) | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---:|---:|---:|---:|---:|---:|---:|
| sound hi | 332 | 398 | 369 | 294 | 246 | 192 | 140 |
| sound mid | 304 | 339 | 342 | 253 | 227 | 175 | 122 |
| sound lo | 213 | 240 | 236 | 179 | 161 | 123 | 86 |
| room beside the largest area | 321 | 319 | 187 | 239 | 277 | 241 | 271 |
| fits there | mid, lo | lo | none | lo | all | all | all |
| within 300 KiB | lo | lo | lo | all | all | all | all |

- Per AREA (its songs and jingles, its phrases), hi / mid / lo in the room: $10 260 / 254 /
  176 in 321; $20 221 / 187 / 133 in 319; $31 172 / 174 / 117 in 187; $40 189 / 168 / 118 in
  239; $50 166 / 157 / 110 in 289; $52 157 / 145 / 100 in 277; $60 174 / 157 / 111 in 241;
  $61 112 / 114 / 78 in 246; $70 140 / 122 / 86 in 271: every one fits at all three levels
  (the other areas have smaller graphics; mid exceeds hi where a song's T exceeds its H).
  With a 2P margin on the graphics $31 leaves 127 KiB at +15 % (lo only) and 98 at +22 %
  (none): arithmetic on m6-design's figures.
- The whole game resident: 710 / 602 / 424 KiB, and 301 at T @ 5,512 Hz + effects @ 4,250:
  over 300 KiB at every level.

### 5.3 The disk (m5f2 5; READ m6-design.md:147-287; MEASURED t4.py; KiB)

- **m6's accounting** (EST.): 300 of sound per stage disk (M5's chip budget as an upper
  bound), 250 for the full attract's songs; sound raw on stage disks, Shrinkler only for data
  read once. Layout C+R (recommended: 7 disks, stock): C1 300 + 84 ($14), C2-C7 300 each less
  the resident part (+R's sound ~112); A (3 disks, >= 2 MB fast RAM) and E (two drives): all
  sound packed and read once, "400-600"; B (8 disks, the fallback): 250, then 300 each.
- **Measured, raw, stages 1-7 at m6's rates** (shared voices counted once): 290 / 338 / 331 /
  251 / 212 / 166 / 122: stages 2 and 3 are over 300. The title's $14: 48, not 84; the ending
  56. At lo: 213 / 240 / 236 / 179 / 161 / 123 / 86. Packed at m6's rates: ZX0 per sample 215
  / 252 / 244 / 187 / 158 / 123 / 90; Shrinkler per set 197 / 232 / 223 / 172 / 145 / 113 /
  83. +R's common sound: 10 phrases 41.5 + the instruments of $04 and $16 (38.9 at 8,363 Hz,
  51.2 at 11,025) = 80-93, against m6's ~112.
- **All sound once** (A, E), de-duplicated: raw 609 at m6's rates (hi 710, mid 602, lo 424);
  packed ZX0 453, Shrinkler 417; effects as ADPCM + instruments in ZX0 388: m6's "400-600
  packed" holds for hi to mid. The attract with demo sounds ($14 + 7 demo songs + 8 phrases):
  340 at hi, 268 at mid, 199 at lo, against m6's 250.
- **Time per stage start** (EST.: read 25 KiB/s; 23.3 MEASURED emulated, the real drive
  unmeasured; Shrinkler unpacks ~18 KiB/s on the stock A1200; a bulk ZX0 speed: not found):
  raw read at m6's rates 4.9-13.5 s (stage 7 to stage 2), Shrinkler-packed read + unpack
  10.1-28.1 s, on top of the graphics bank's ~24 s (m6-design:87).
- **Waiting for M5 in m6-design:** its decisions 9 (sound per stage disk: up to 300, 187-277
  while a whole area is in the bank; OKI 8.5 or 7 kHz, instruments 11 or 8.4), 4 (2P sets:
  +R, else lower sound rates on stages 3, 5, 6, 7), 2 (the short attract: $14 kept or dropped
  on C1), 7 (C1 fits only with stage 1's real sound: assumed 300 + 84, measured 290 + 48), 6
  (E: the unpack time); its measurements 5 (per-stage sound with shared voices: answered
  offline here, the instrument format remains), 9 (unpack speeds), 10 (the bank after M2's
  levers), 7 (the real drive's read speed), 8 (attract sets per demo cycle).

### 5.4 Packing (m5f2 6: MEASURED offline by t6.py, ratios only)

- Packed / in, 8-bit PCM. The 28 used phrases (299,008 b): ZX0 79.3 %, with delta 72.4 %;
  Shrinkler 72.1 %, with delta **65.5 %**. The 103 notes, normalised (524,039 b in t6; 2.2
  has 524,018): 80.1 / 76.3 / 73.7 / **71.0 %**. ZX0 = the stores' packer, one stream per
  phrase or note (random access); Shrinkler = the payload's packer, one stream per set (read
  once); delta = byte differences modulo 256.
- **ADPCM kept on disk, decoded at load:** exactly 50 % of the 8-bit size at the native rate
  (149,504 b for the 28 used; it hardly packs further: 95.7 % ZX0, 89.7 % Shrinkler): below
  every packed PCM form. The RAM copy is then at 8,500 Hz unless the loader also decimates.
  The decoder's step table is computed (tools/assets/oki.py:43-57): it is not ROM data.
- Decode time on the 68020 (EST., no run): 12-16 instructions per sample; at 35 (sound.md
  8.2) / 60 / 90 cycles and 14.19 MHz the 28 used take 0.74 / 1.26 / 1.90 s, stage 3 with its
  bonus 0.54 / 0.92 / 1.38 s. The read time saved for the 28 used: 5.8 s at 25 KiB/s.

### 5.5 Open: claims to confirm and "needs" (m5f1 6, m5f2 7)

Nothing above was run or built for M5: m5f1 is static reading, m5f2 offline computation.
- **A MAME run:** (a) the mute: with A5+$17D6 non-zero and no credit, A5+$16C becomes the
  dummy at the next scene-0 pass and returns with a credit; only $001CDC's zero still
  arrives. (b) Every latch write is a word with high byte 0 (A3''s marker): one script line
  over latch.tsv (READ on 2 rows only). (c) Sound sites reached from the continue and the
  name entry: a latch log with PCs (full1 has neither, the bot logs no PCs). (d) 2P sets:
  P0's 2P bots add no phrase in stages 1-2; stages 3-7 were never recorded with two players.
- **A PUAE run of today's build:** (e) the HAL's credit write is seen by a scene-0 pass, so
  $00030A restores the pointer before scene 1 sends $14. (f) $14 is sent before the first
  hal_menu call ($140003 = $14 while the menu shows). (g) The unpack speeds of ZX0 and
  Shrinkler on sample data and the ADPCM decoder's cycles per sample.
- **A patched playable build:** (h) a tick of the port carries the same write groups as a
  MAME frame (at most 7). (i) The port's own gaps between two writes, per CPU (1.3's are
  arcade times). (j) The hook's cost, the queue's fill per tick, and that the register is
  dead after each pair (checked for 4 instructions only). (k) scen_sha.sh on that tree and on
  one with S3 taken back. (l) An audio capture in emu.py, or the queue's log in the status
  block, before any PUAE acceptance. (m) That the fast build's vacated chip ranges (and with
  --fast-mmu the chip image range) are unused after boot. (n) A converter prototype and a
  listening test: the instrument bytes are bounds (H: 1.5-s renders without loop points; T:
  a model never rendered); the lower rates and the level layers of 10 voices are unheard and
  uncounted.
- **The A1200:** (o) the real drive's read speed during play: one hwtest floppy, with
  deferred 145's round.
- **A static read (no run):** (p) which 5 songs the immediates send and which the 2 tables
  hold: whether the 68000 can send $01, $07, $15 at all; if not, they need no disk space. (q)
  The pair $0D then $46 at $01C154 is not flagged, yet full2 starts phrase 39 ($46) twice in
  bonus scene 3: which runs the flag covers, and whether a $0D is lost there as a first half:
  (not in the notes). (r) $1F: a 7th one-shot for m5f1 5 (19 songs); m5f2 2 and commands.txt's
  head line have 18. With it $01-$1F are 31 numbers (12 + 7 + 12: 3.5), against 1.1's 30 slots.
- m5f2's claims (28 phrases, 15 songs; S3 full; the per-area fits; shared voices 722,358 ->
  428,321 b; the packing ratios) are its own computations, not independently checked.

### 5.6 Corrections to earlier documents (for phase B)

- sound.md 0, 8.6: its coverage figures rest on P0 ("23 phrases, 202 KB, all resident"; "12
  of 18 songs heard"; "35 of 58 phrases never triggered"; "stages 4 and later not covered"):
  full2 gives 28 phrases (299,008 b), 15 songs, 30 phrases that never start (2.1, 2.4).
- sound.md 2 "50 distinct writer PCs in full1" and code-map 7.6 "64 of 95 loads in some run":
  the listing's flag is on 61 (1.2).
- sound.md 0 "43-110 KB per song" matches the all-octaves bank in KiB (t2_music.md: 43,548 to
  113,116 b); a song's own notes are 19,293-90,294 b (H) (m5f2 2).
- m2-design and m6-design write KB for KiB; m6-design:71's "292 KB" is 298,677 b (2.1).
- m6-design's sound assumptions against 5.3: 300 per stage (stages 2 and 3: 338, 331); $14 84
  (48); +R's sound ~112 (80-93); the attract 250 (340 / 268 / 199). d6a/sound_k.md counts
  each bonus scene into the stage before it.
- m2map.py:190 labels S3 "reserved for sound (M5)"; docs/deferred.md:882 (item 69,
  2026-11-25: "S3 134,812 free (reserved for sound), S2 33,060, HAL region 27,292") is the
  state before the playable build's content set: both outdated (5.1).
- m5f1 5's "$36, $37, $45, $46, $58: sites never run" holds for P0 only (2.4).

## 6. The Amiga side: the budget, Paula, the tick

Units (m5f3 head, READ hal.md:298-306): 1 CCK = 282 ns = 4 clocks of the 14.19 MHz 68EC020; a PAL
frame = 71,051 CCK = 20.03 ms. 1 % of the CPU = 710 CCK per frame = 35.5k CCK/s = 142k clocks/s.

### 6.1 The CPU budget

The stock A1200, real machine, game colours, disk BC0 (m5f3 1, READ bench.md:1673-1695):

| | one player | two players |
|---|---|---|
| renders per second (overlap run) | 10.69 (10.65) | 5.89 (5.88) |
| wall time per render | 93.5 ms = 332k CCK | 170 ms = 602k CCK |
| front end (CPU) per render | 159k CCK = 44.8 ms | 298k CCK = 84.0 ms |
| blitter phase per render, sequential / overlap | 51k / 91k CCK | 55k / 123k CCK |
| game logic per tick (one per 50 Hz vblank) | 22k CCK = 31 % of a frame | 25k CCK = 35 % |
| share of a second: front end / logic / rest (EST.) | 48 / 31 / 21 % | 49 / 35 / 15 % |
| PUAE, model a1200, renders per second | 13.71 | 7.50 |
| renders per second lost per 1 % of CPU (EST.) | 0.18-0.22 | 0.10-0.12 |

- **The bar** (11 renders/s, two players; STATUS.md:120-124): 5.89 is 54 % of it, before any sound.
- **Real against PUAE** (m5f3 1, READ bench.md:1630-1635, 704-715): real = 0.78-0.79 of PUAE's rate.
  The front end takes 1.38-1.42x PUAE's CCK (m5f3 6 writes 1.35-1.42), the blitter phase is
  within 2-5 %, the logic runs at 0.92-0.98 of its speed: a CPU cost read off PUAE grows by up to
  1.4 for memory-heavy code.
- **What 1 % costs** (m5f3 1, EST.): interrupt-driven sound takes its cycles from the front end.
  Upper bound 35.5k / 298k = 0.12 renders/s with two players (0.22 with one); lower bound (the part
  falling into "the rest" is free) 0.10 / 0.18: about 2 % of the rate per 1 %. At the bar (a front
  end of about 160k CCK) 0.22 renders/s. Linear for small shares only; not measured (6.7).
- **TF1260** (m5f3 1, READ bench.md:1646-1652, REAL): 24.91 / 16.28 renders/s, quantised by the
  vblank: sound costs nothing until a render crosses a frame, then a whole step (16.7 to 12.5).
  A mixer with its code and tables in fast RAM costs about half its chip-RAM clocks (READ
  hal.md:1110-1111, the overlap profiles; m5f3 1 gives it for a 68020 with fast RAM, a1200f1).

### 6.2 What each music route costs

Stock A1200, every row EST. (m5f3 2; m5f3/q2.sh computes it). The mixer model: per voice and output
sample a read of the sample byte, a volume-table read (or a multiply), a store; only data accesses
cost a chip bus slot of 8-10 clocks (READ cpu_amiga.py:27-33). Low / mid / high = 22 / 34 / 50
clocks, plus 0.8 % per-chunk work. The real machine's 1.4x over PUAE (6.1) is NOT applied.

| route | CPU % | renders/s lost, two players |
|---|---|---|
| (i) sequencer alone, hardware channels, literal port | 2.7-5.4 | 0.27-0.65 |
| (i) the same, native and event-driven | 0.8-2.1 | 0.08-0.25 |
| (ii) 8 voices in 2 channels, 8,363 / 11,025 / 14,000 Hz | 11-24 / 14-32 / 18-40 | 1.1-4.8 |
| (ii) only sounding voices, 11,025 Hz, $17 (audible / keyed) | 12-27 / 9-19 | 1.2-3.2 / 0.9-2.3 |
| (iii) 4 voices mixed, the same three rates | 6-13 / 8-16 / 9-21 | 0.6-1.5 / 0.8-2.0 / 1.0-2.5 |
| (iii) mixing on demand, 11,025 Hz, $17 (audible / keyed) | 9-19 / 6-12 | 0.9-2.3 / 0.6-1.4 |
| (iii) the same, $10 | 5-11 / 3-6 | 0.5-1.3 / 0.3-0.7 |
| each voice mixed, 8,363 / 11,025 / 14,000 Hz | 1.3-3.0 / 1.7-3.9 / 2.2-4.9 | 0.13-0.59 |
| (iv) pre-rendered and resident, Paula's DMA plays it | under 0.001 | 0 |
| effects on hardware channels, 2-3.3 starts/s | 0.01-0.02 | 0 |
| effects mixed instead at 8,500 Hz, 1.2 voices ... all 4 | 1.6 ... 12 | 0.16 ... 1.4 |
| latch capture, 0.1 to 7 commands per tick | 0.01-0.37 | under 0.05 |

- The literal sequencer: sound.md:603 gives 1.5-3.5 % from the modelled speed (S 1.3-2.2); the real
  machine's S of about 1.0 (bench.md:704-715) supports 2.7-5.4 %. The mixer: sound.md:571's 20-30
  clocks is the low end, its verifier's 15-30 % (sound.md:669-671) the mid to high (m5f3 2).
- Every mixing route pays a sequencer row on top; (iv) needs none. (iv) streamed from disk: the
  loader's cost is not found. Mixing on demand: a voice changes between a channel and the mix only
  at a note start (HRM): the cost lies between the keyed and the audible figures (m5f3 2).

### 6.3 Voices at once

Songs (m5f3 3, MEASURED: m5f3/q3.sh on build/sound/ym_XX.log). K = channels keyed on; A = channels
audible by an envelope model (EST.: under 48 dB, written from memory, release tails count). Shares
are % of the song's time; "in the mix" = mean voices in the one mixed channel of 3 for music.

| song | K: >2 / >3 / >4 | K max, mean | A: >2 / >3 / >4 | A mean | in the mix, K / A |
|---|---|---|---|---|---|
| $17 stage 1 | 76 / 69 / 57 | 8, 4.8 | 100 / 100 / 98 | 6.7 | 2.9 / 4.7 |
| $10 stage 2 | 59 / 48 / 33 | 7, 3.3 | 97 / 84 / 56 | 4.7 | 1.4 / 2.6 |
| $08 stage 3, area 1 | 85 / 45 / 7 | 7, 3.5 | 95 / 66 / 50 | 4.4 | 1.1 / 2.1 |
| $09 stage 3, hotel | 81 / 49 / 42 | 7, 3.8 | 95 / 87 / 56 | 4.8 | 1.7 / 2.7 |
| $0D POWER bonus | 97 / 93 / 92 | 8, 6.9 | 100 / 100 / 100 | 7.2 | 4.9 / 5.2 |
| $14 credit, player select | 35 / 32 / 29 | 8, 2.8 | 73 / 63 / 50 | 4.1 | 1.4 / 2.3 |
| jingles $04, $06, $16 | >4: 77, 78, 92 | mean 5.0, 4.8, 7.5 | >4: 97, 58, 100 | 5.7, 4.6, 7.8 | |

No song fits 4 voices: keyed notes alone exceed 4 for 29-92 % of the time in the songs heard in
Phase 0's play ($08: 7 %), with release tails 50-100 %; the maximum is 7 or 8 in 15 songs. The six
songs that only full2's play adds (2.2; m5f3 3 has them as attract only or never heard): keyed
above 4 for 70-80 % ($0A: 7 %). At 36 dB the A shares are 2-15 points lower. sound.md 6's static
count agrees with K (m5f3 3, MEASURED).

Effects in play (m5f3 3, MEASURED on the 9 runs' oki.tsv; a start on a busy voice is ignored):

| runs | effects sound, % of run | 2+ / 3+ / 4 voices, % of it | mean | all N busy, N = 1 / 2 / 3 |
|---|---|---|---|---|
| bot, one player | 57-62 | 32-35 / 7 / 1 | 1.4 | 59-65 / 17-20 / 4-6 % |
| bot, two players | 68-73 | 51-52 / 18-20 / 4-5 | 1.75 | 77-80 / 41-43 / 14-16 % |
| full1 (a person, one player) | 52 | 57 / 32 / 9 | 2.0 | 79 / 59 / 34 % |
| attract | 9 | 85 / 9 / 8 | 2.0 | (not in the notes) |

Last column: the starts that find all N effect channels busy (a sound is cut or dropped). Starts
per second: 1.9-2.4 with one player, 3.0-3.3 with two. The 23 phrases used in Phase 0 last
0.30-3.86 s: each fits one AUDxLEN (the whole game uses 28, none longer than 3.86 s: 2.1). The
driver never drops a phrase (READ sound.md:236-244).

### 6.4 Paula as it bounds the design

These are HRM facts written from memory, not checked against the manual (m5f3 4), unless marked.
- **Channels:** 4, each with a pointer (chip RAM), a length (at most 131,070 bytes = 15.4 s at
  8.5 kHz, 11.9 s at 11,025 Hz), a period, a volume (0-64); 8-bit signed. 0 and 3 are left, 1 and 2
  right, no pan; the arcade is mono (READ sound.md:449): a voice on one channel is on one side.
- **Rate** = 3,546,895 / period; the period stays at 124 or above (28.6 kHz) in the port's 15.6 kHz
  PAL mode (READ hal.md:298-306, 1275); planes and blitter take no audio DMA slot. Periods:
  8,500 Hz = 417 (sound.md:379), 8,363 = 424, 11,025 = 322, 14,000 = 253, 22,050 = 161.
- **Volume** takes effect at once; a period from the next sample pair. Two channels of one side at
  volumes 64 and 1 give about 14 bits for a mixed or pre-rendered stream (it takes both channels).
- **Chaining:** setting a channel's DMA bit loads pointer and length and raises its request (INTREQ
  bits 7-10, level 4); when the counter runs out Paula reloads and requests again. The registers
  hold the NEXT part: after a one-shot a 2-byte silent loop or a cleared DMA bit, for a stream two
  buffers exchanged at each request. A restart needs the DMA bit off for about one period (6.7).
- **ADKCON** bits 0-7 (modulation) must be 0; bits 8-15 are the disk's. **Chip RAM** holds all the
  DMA reads: samples played by a hardware channel, mix and stream buffers; not sequence data, the
  engine, volume tables, instruments only mixed in software.
- **Filter:** the A1200's low-pass (about 3.3 kHz) is CIA-A PRA bit 1 (0 = on), never written today
  (m5f1 1). Off, replay at 8.5 kHz leaves the images above 4.25 kHz; on, it dulls all 4 channels.

### 6.5 Frame rate, the tick, interrupts and timers

- **Rates.** The port is PAL, 49.92 frames/s; the arcade makes one game update per 60 Hz vblank
  (READ code-map.md:591; MAME's exact refresh: not found). The HAL runs one vblank body per Amiga
  frame (READ hal.md:284-292), so game time runs at 0.83 of the arcade's (m5f3 4). The arcade's
  sound driver does not follow the video: at its tempo a jingle lasts the same seconds but fewer
  game ticks ($16: 3.07 s = 184 arcade frames = 153 port ticks).
- **The driver's tick** (m5f3 5, READ sound.md:130-147, 188-192): 99.88 Hz, the YM2151's timer B;
  music steps 35-70 times per second (14-28 ms). A CIA timer (709,379 Hz) gives it as 7,102.3
  counts, exact to 0.005 %; two ticks per PAL frame = 99.84 Hz, 0.04 % slow, the second needing a
  mid-frame trigger (back to back instead, every second tick is 10 ms off) (arithmetic).

| level | source | taken by (m5f3 5, READ hal.s:764-792) | builds |
|---|---|---|---|
| 1 | SOFT; INTREQ bit 0 as the renderer's wake-up | hal_soft (hal.s:3390) | all |
| 2 | CIA-A: keyboard SP, timer B as its handshake one-shot | hal_lev2 (hal.s:3830) | playable |
| 3 | VERTB; COPER's request bit is polled, never enabled | hal_vertb (hal.s:3307) | all |
| 4 | AUD0-3 | free (hal_unexp) | |
| 5 | RBF, DSKSYNC | free (hal_unexp) | |
| 6 | CIA-B timer A, one-shot: the overlap mode's deadline | r_lev6 (r_main.s:2561) | M2, overlap |

- **Free** (m5f3 5, READ): CIA-B timer B and TOD; CIA-A timer A (its control register also holds
  the keyboard's SP direction bit 6, hal.s:3841) and TOD; the audio interrupts; level 5. r_lev6's
  read of CIAB_ICR clears all of CIA-B's flags (r_main.s:2563) and CIA-B's mask is timer A alone
  (r_main.s:402-405): a second CIA-B source needs a dispatch there. hal_lev2: the same for CIA-A.
- **Jitter** (m5f3 5, MEASURED line counts, times EST.). Level 4 or 6: mask 7 at run time only in
  hal_tick_end, once per tick: about 300 CCK = 0.1 ms. Level 3 and below (VERTB, COPER, CIA-A):
  the tick-end snapshot holds SR at $2300 (READ r_main.s:1151) for 7-8 ms emulated, EST. 10-11 ms
  on the real machine, plus the VERTB handler and vblank body: a tick there can be 10 ms late.
- An interrupt at level 4 or 6 preempts the VERTB handler, the vblank body and the snapshot: its
  time lands inside what the HAL times (hal.md:1096-1099). Playable build only (m5f3 5).
- **M6's loader:** m6-design.md names no interrupt or timer (m5f3 5, READ). HRM: an in-play loader
  wants DSKBLK (level 1) or DSKSYNC (level 5), ADKCON bits 8-15, a timebase, CPU from the same 49 %.

### 6.6 What PUAE shows and what only the A1200 shows

- **Timing:** PUAE's a1200 model is cycle-exact and deterministic (READ emu.py:11, 129): interrupt
  order and the latch sequence can be developed there. a1200_060 is not cycle-exact (m5f3 6).
- **CPU cost:** a cost measured in PUAE is a lower bound: x 1.0 to 1.4 on the machine (6.1).
- **Paula:** PUAE models the channel state machine (HRM, not checked). Only the A1200 shows the
  analogue side: filter and output stage, noise, aliasing, hard left / right; judged by ear.
- **The harness** (m5f3 6, READ tools/amiga/emu.py:4, 264-270): the core hands over Paula's stereo
  output each frame and the harness drops it. To record sound it needs a batch callback that
  appends the frames to a WAV (a tools/ change, no core build). Register writes are not available:
  it reads chip RAM only (emu.py:392-393). No puae_sound_* option is set: the core's defaults.

### 6.7 Open

Each with what would settle it (m5f3 7; nothing here was run or built).
- The slope of 6.1 (0.10 or 0.12 per 1 %; linear or not): a patched build burning 5 / 10 / 20 % of
  a frame in a level-6 interrupt, on PUAE and the A1200. A mixer's clocks per voice and sample,
  and whether the 1.4 applies: a patched build on the stock A1200 with the M2 display on.
- The latency of a CIA-B timer in the playable build (6.5's jitter): a patched build.
- An audio capture in emu.py, checked with a known tone, PUAE's sound options set: a PUAE run.
- 6.3's A columns: the envelope maths against ymfm's source or a per-channel MAME recording.
- A playing channel takes a new start only after about one period of DMA off: PUAE, then the A1200.
- CIA-B timer B beside timer A's one-shot, one ICR read in r_lev6 serving both: a PUAE run.
- CIA-A timer A running while CRA bit 6 does the keyboard handshake: the A1200's real keyboard.
- Filter off: whether the images of 8.5 kHz effects are heard: the A1200, by ear.
- Not found: the arcade's exact frame rate; whether game code waits for a sound; the 060's front
  end per render and bench rates for a1200f1; the loader's cost in play; the core's sound options.

## 7. The targets and the music route

Labels as in the notes: (design) = the design agent's own figure or judgment, no run behind it;
(proposal) = the author decides. r/s = renders per second; 1P / 2P = one / two players.

### 7.1 The targets

| | stock A1200 (chip build) | A1200 + fast RAM (68020) | 68060 board (TF1260) |
|---|---|---|---|
| r/s today, 1P / 2P | 10.69 / **5.89**, real | no machine, no bench figure | 24.91 / 16.28, real |
| 1 % of the CPU costs | 0.10-0.12 r/s 2P | 0.27 r/s (design) | nothing, then one step |
| chip RAM for samples today | none | 172,032 b, unused | as the fast build |
| after M6 | 187-321 KiB per area | all sound resident | as left |
| the bar, 11 r/s 2P | 5.89 = 54 % of it | what the bar falls back on | met by 5.3 r/s |

- **Rates** (m5f3 1, READ; 6.1): fast RAM: an old EST. of 20.7 / 13.6; 68060: 2 / 3 frames a render.
- **1 %** = 710 CCK per frame (6.1). Stock: 0.18-0.22 r/s 1P, 2 % of the rate, 0.22 r/s once at the
  bar (m5f3 1, EST.; not measured). Fast RAM: (not in the notes); 2 % of 13.6 (design); code and
  tables in fast RAM cost about half their chip-RAM clocks (m5f3 1, READ). 68060: nothing until a
  render crosses a frame, then 16.7 -> 12.5 r/s; the margin to that step: not found (m5f3 1).
- **Chip RAM today** (m5f2 4; 5.1): stock: 4,042 b free in S3, 18,790 b in all stores (MEASURED),
  157-176 KiB only if the content set or the caches give way. Fast build: two pieces, 62 + 100 KiB
  (READ); whether --fast-mmu also frees chip $000000-$07FFFF: not checked.
- **After M6** (m5f2 4; 5.2): stock: one 590-KiB bank for an area's graphics AND its sound; per-AREA
  sets fit at every level, per-stage sets do not (MEASURED). >= 2 MB of fast RAM: up to 1,320 KiB
  leave chip RAM (EST.), all sound (710 KiB at hi) fits; 1 MB, the 68060's RAM: (not in the notes).
- **A500 (M8):** a rewrite with overlays (STATUS.md:100-102); the notes hold two facts: no RAM at
  $140002, the vectors occupy $000008-$0000FF (m5f1 3). Rates and budget: (not in the notes).

The stock A1200 is CPU-bound, the bar speaks of it (STATUS.md:120-124), and sound only moves the
distance M7 must cover (m5f3 1). **Budget (proposal, design): all sound within 1.5 % of the CPU**
= 0.15-0.18 r/s 2P = 3 % of the rate (0.33 r/s at the bar). Only the fast build has sample room
today, so sound is brought up there first; the chip build stays silent until M6, or until m5f2 4's
lever 1 is taken (m5d2). The 68060's limit is the unknown margin to the 3-frame step, not a share.

### 7.2 The options side by side

CPU and r/s: m5f3 2, EST., stock A1200, 2P (6.2); the real machine's 1.4 (6.1) is NOT applied.

| route | CPU % | r/s lost | the listener loses |
|---|---|---|---|
| A. pre-rendered songs | under 0.001 | 0 | the treble above 4 kHz; one side per channel |
| B. sequencer, 8 voices mixed into 2 | 14-32 + 0.8-2.1 | 1.5-3.8 | 8 voices share 8 bits |
| C. sequencer on Paula channels | 0.8-2.1 / 2.7-5.4 | 0.08-0.25 / 0.27-0.65 | every voice above M |
| D. voices merged at BUILD time | as C | as C | a group shares one envelope |
| E. C / D + the excess mixed on demand | $17: 9-19 / 6-12 | stock 0.5-2.3 | the 8-bit mix only |

- **A fails on memory and disks:** 15 songs = 3,392 KB @ 8,000 Hz, one song up to 382 KB ($17),
  the 3 jingles 109 KB (m5f2 3a, MEASURED; 2.3), against 187-321 KiB of room; 3.9 floppies raw,
  1.9 as ADPCM (design, from m5f2 3a, 6). Streaming's loader cost: not found (m5f3 2). Build
  work: render 424 s with a YM2151 model (m5f2 2).
- **B fails on the stock CPU:** 25-65 % of the stock rate, at 11,025 Hz. Memory: instruments
  17-64 KB per song, per-area sets with effects 78-254 KiB at lo / mid (m5f2 3b, 4; EST.), + 2
  buffers. Build work: instrument renders (103 notes: m5f2 2) + the sequence.
- **C** (native / a literal port of the driver) is cheap but untested by ear. Memory: as B, no
  buffers, samples in chip RAM; build work: as B + the drop rule. It drops for the
  share of a song's time with more voices keyed than M = 2 / 3 / 4 (m5f3 3, MEASURED; 6.3):
  $0D 97 / 93 / 92, $16 92 / 92 / 92, $06 100 / 100 / 78, $04 96 / 81 / 77, $17 76 / 69 / 57,
  $09 81 / 49 / 42, $08 85 / 45 / 7, $10 59 / 48 / 33, $14 35 / 32 / 29 %: the bonus song $0D,
  the jingles and stage 1's $17 lose most; release tails add to it (EST.).
- **D** has no mixer at run time. Memory: as C + one sample per distinct chord (the count: not in
  the notes); build work: as C + an analysis of the events (doubles, chords, ranks). Chord loops
  beat (design); sizes and quality are unmeasured.
- **E** ($10: 5-11 / 3-6 % at chip clocks, about half in fast RAM: m5f3 1, 2). Memory: as C + a
  mixer + 1 buffer; build work: as D; fast-RAM r/s lost: unknown. Risk: the mixer's loop and
  a1200f1's rate are unmeasured (m5f3 7).
- Every route needs a YM2151 model in the build (today MAME's: m5f2 2) and keeps the ROM rule.

### 7.3 The proposal: one format, one player, a ladder

**Superseded for music by 18 (B1's decision, 2026-12-06).**

**(proposal)** A song is compiled at build time into up to V ranked LINES of events timed in driver
ticks; instruments are samples per (patch or merged group, octave). The player has two back ends:
a Paula channel and, at L3 / L4 only, a mix voice.

- **Merge first, drop what is left** (design). A voice that doubles another (unison, octave,
  detune, echo) becomes one instrument; notes that start and end together become one chord
  instrument, or an arpeggio at no memory; a one-shot song may become ONE sample on both music
  channels: $16 = 3.57 s = 28,560 b @ 8,000 Hz (design); its instrument set: 19,855 b (m5f2 2).
- **Rank, not stealing** (proposal, design): line 1 = the lead, line 2 = the bass, the rest by
  sounding time x level. A line keeps its channel for the whole song, so it never changes sides
  (section 9); a new note cuts only its own line's tail. Merges and ranks are a program's output.
- **Compiled, not interpreted.** The driver's bytecode at run time: 44 commands, 8 tracks
  (sound.md 3.3), no look-ahead, 0.8-2.1 % (m5f3 2, EST.), data 12,386 b (m5f2 2, MEASURED; 2.2).
  The event player: 0.6-0.9 % for 3 lines (design); about 6 b per note, $17 about 3-16 KB against
  1,636 b (design, EST.). Compiling allows look-ahead, a number of lines per target from one
  source, and a check on the PC: the stream renders to a WAV, against the MAME recording.

Levels: **L0** effects only; **L1** lines 1-2; **L2** L1 + line 3 on the shared channel while no
effect holds it; **L3** L2 with lines 3..V mixed into that channel; **L4** all 8 voices and the 4
effect voices mixed, mono, centred, samples in fast RAM.

| target | music (proposal) | cost |
|---|---|---|
| stock A1200 | **L2, merges as D, no mixer**; jingles as samples | 0.06-0.15 r/s 2P |
| A1200 + fast RAM | L2 as shipped; L3 only after measurements | L3: + 2-10 % (design) |
| 68060 | L2 first (phase B's first sound); L4 later | L4: 32-47 % of a stock CPU (design) |
| chip build before M6 | silent or L0 (m5d2) | - |

Stock: player 0.6-0.9 % (design) + capture up to 0.37 % (m5f3 2, EST.); jingles as single samples
where the area's room allows. L4's cost on the 060 itself: (not in the notes).

### 7.4 What is not known yet

No player is safe to write before these are measured (10.5 says when):
1. what the merges remove per song, and what L1 / L2 then lose: (not in the notes); counted first;
2. the reduced $17, $0D, $16 and $10 by ear against MAME, from the PC render;
3. the instruments at the T sizes by ear: no level has been listened to (m5f2 3);
4. the stream's size, the tool's first output;
5. the player's real cost and m5f3 1's slope on the A1200 (6.1: not measured).

## 8. Effects

The OKI's phrases (m5d1 3). Every row's answer is a (proposal).

| question | (proposal) |
|---|---|
| sample rate | 8,500 Hz = period 417, the OKI's own (m5f3 4): no resampling |
| channels | stock and fast-RAM A1200: N = 2, one fixed + the shared one; 68060 at L4: the OKI's 4 |
| every channel busy | never dropped: retrigger the same command, else cut the LEAST TIME LEFT |
| priorities | none among effects (sound.md:240-241); before music line 3, never before lines 1-2 |
| a start on a sounding channel | two sound ticks (10 ms): DMA off, then registers and DMA on |
| the end of a one-shot | a 2-byte silent loop one tick after the start; a countdown frees it |
| stop commands | silence the channels the named command owns: one owner byte per channel |
| phrase 15 (command $2E) | plays phrase 4's data like any phrase (corrected in 18.5; m5f3 3 had "a no-op", from its missing wav) |

- **Rate.** The 28 used phrases take 299,008 b @ 8,500 Hz, 246,241 @ 7,000, 193,475 @ 5,500,
  149,504 @ 4,250 (m5f2 3, MEASURED). On a hardware channel the rate costs memory only, CPU
  0.01-0.02 % (m5f3 2, EST.; 6.2): per phrase down to 5,500 Hz only where an area's room demands.
- **How often all N are busy** (m5f3 3, MEASURED, the arcade's pace; 6.3), bot 1P / bot 2P / a
  person: N = 1: 59-65 / 77-80 / 79 %; N = 2: 17-20 / 41-43 / 59 %; N = 3: 4-6 / 14-16 / 34 %.
  N = 2, 2P: 1.2-1.4 cuts/s at 3.0-3.3 starts/s; at the port's 0.83 pace (m5f3 4) about 2.5-2.7
  starts/s (design, not computed). N = 3 leaves music one channel, on one side.
- **The cut.** The driver never drops a start (sound.md 3.4) and cuts "the 4th voice". Dropping the
  new one loses the hit that just landed; cutting the oldest may cut a long phrase early. "Least
  time left" cuts a tail, where it is quietest (design); the median phrase is 0.66 s (m5f3 3).
- **Paula** (6.4) takes a new start only after about one period of DMA off (m5f3 4, HRM). No audio
  interrupt (design): the countdown comes from the build; every phrase fits one AUDxLEN (m5f3 3).
- Phrase 15: it starts a voice on the arcade and sounds (18.5); the counts above leave it out (m5f3 3), so the
  channels are busier than they say (not re-measured; the packing reference's storm cells count it).
- **Close to the OKI:** the same rate; the same order of choice (free, same command, else cut);
  never a drop; stops by owner (sound.md:244). **Different:** 2 voices instead of 4 below L4;
  which voice is cut; 8-bit PCM decoded at build time (quiet tails get noisier: HRM); each effect
  on ONE side; attenuation becomes AUDxVOL (whether any phrase uses one: not in the notes).
- **The low-pass filter** (CIA-A PRA bit 1, never written today: m5f3 4): off leaves the images
  above 4.25 kHz, on dulls everything. (proposal) off until heard on the A1200 (m5f3 7 claim 5).

## 9. Channels with two players

**Superseded for music by 18 (B1's decision, 2026-12-06).**

Paula (6.4): AUD0 and AUD3 are left, AUD1 and AUD2 right, fixed, no pan (m5f3 4, HRM); the arcade
is mono (m5f3 4). Nothing in the notes says a sound command names its player, so a side cannot
stand for "player 1" or "player 2" (m5d1 4).

| split, music : effects | effects cut, 1P / 2P | music | balance |
|---|---|---|---|
| fixed 3 : 1 | 59-65 / 77-80 % | 3 lines always | every effect on one side |
| fixed 2 : 2 | 17-20 / 41-43 % | 2 lines, line 3 never | both left + right |
| **moving: 2 + one shared + 1 (proposal)** | as 2 : 2 | line 3 when free | first effect: one side |
| moving, effects may take 3 | 4-6 / 14-16 % | the lead alone under 3 effects | music loses a side |
| all mixed (L4, 68060) | the arcade's 4 voices | all 8 voices | mono, centred |

- Effects: m5f3 3, MEASURED, starts that find every effect channel busy (6.3). 3 : 1 is out: the
  hits are the feedback, and with 2P 8 starts in 10 would cut another.
- **The moving split (proposal)** has the effects of 2 : 2 and adds line 3 for 62-82 % of the time:
  it is absent while two effects sound, 18-22 % (1P) / 35-38 % (2P) of the time (design, from
  m5f3 3), and then until its next note: a voice changes channel only at a note start (m5f3 2,
  HRM). The first effect cannot alternate sides. No music line moves: no note jumps sides.
- **The simpler fallback:** fixed 2 : 2, the effects' first choice alternating sides. If the PC
  render (7.4, 2) shows that line 3 adds little after the merges: one decision, by ear.
The map per target (proposal):

| target | AUD0, left | AUD1, right | AUD2, right | AUD3, left |
|---|---|---|---|---|
| stock and fast-RAM A1200 (L2) | line 1 | line 2 | effects, first | effects, second; else line 3 |
| fast-RAM A1200 at L3 (option) | line 1 | line 2 | effects | the mix: lines 3..V, 2nd effect |
| 68060 at L4 | the mix, volume 64 | the same buffer | low bits, volume 1 | as AUD2 |

- **Left to the ear.** Below L4 every voice sounds on one side: left = the lead + line 3 or the
  second effect, right = the bass + the first effect. Speakers give a wide mono, headphones hard
  left / right; only the A1200 shows how it is heard (m5f3 6). Paula has no pan: no other remedy.
- Centred at no cost: a one-shot jingle as one sample plays on AUD0 + AUD1; at L4 two channels of
  a side at volumes 64 and 1 give the one buffer about 14 bits (m5f3 4, HRM).
- Levels: AUDxVOL 0-64 = the stream's or the phrase's volume x a music or an effect level (m5d2).

## 10. The tick and the capture

### 10.1 The tick source and the interrupt structure

Facts: m5f3 5, READ / EST. as there (6.5).

| source | rate | conflict | jitter |
|---|---|---|---|
| **CIA-B timer B, 7,102 counts (proposal)** | 99.88 Hz | level 6 is the deadline's | 0.1 ms |
| two ticks per VERTB | 99.84 Hz | a 10 ms one-shot, or back to back | up to a whole tick |
| CIA-A timer A | exact | the keyboard's handshake bit | level 2: as VERTB |
| a Paula channel's interrupt (level 4) | period x length | one of the 4 channels | 0.1 ms |
| CIA-B TOD alarm | counts lines | timer B's ICR and level: no gain | as timer B |

- Only a level above 3 keeps the rhythm: VERTB waits behind the snapshot's $2300, 7-8 ms emulated,
  EST. 10-11 ms real, most of the shortest music step (14 ms). That leaves timer B. Its conflict:
  r_lev6's one read of CIAB_ICR clears all of CIA-B's flags. Its jitter: hal_tick_end's mask-7
  stretch, about 300 CCK (EST.), + the deadline handler's run (its length: not in the notes).
- The timer runs free against the vblank: no alignment can be relied on (design). CIA-A timer A
  and the two TODs stay free for M6's loader (m5f3 5).
**The structure (proposal, design):**
1. r_lev6 reads CIAB_ICR once and serves both bits: timer A = the deadline, timer B = the tick.
   The dispatch exists in the playable build only (BUILD RULE): the bench keeps today's code.
2. The tick acknowledges, sets a busy flag, lowers the mask to level 4 and calls the engine: the
   deadline waits for the dispatch only. A tick that finds the flag set only counts itself.
3. The engine per tick: drain the command queue (10.4); channel housekeeping (section 8); the
   player, one driver tick. EVERY write to AUDx and DMACON's audio bits comes from here.
4. The deadline's prediction P (m5f3 5) needs the engine's worst case as margin (P's margin today:
   not in the notes). At level 4 the engine holds VERTB back 250-350 CCK per tick (design).
5. At L3 / L4 the mixer runs on its own channel's interrupt (level 4: m5f3 4), not on the tick.

### 10.2 Tempo

| | real time, the CIA's 99.88 Hz (proposal) | tied to the port's game ticks |
|---|---|---|
| driver ticks | 2.0008 per port tick | 1.665 per port tick = 83.1 per second (design) |
| music | the arcade's tempo and pitch | 17 % slower in every bar, pitch kept |
| cues | a jingle may end early | jingles fill frame-counted waits |
| effects | real time | real time too: so two clocks |
| under load | never slows | follows the tick |

The game's pace (0.83, m5f3 4) is not sound's to mend (proposal). If the game waits by frames, $16's
3.07 s = 153 port ticks against 184 (m5f3 4) leave 0.6 s of silence (design); whether the game
waits for a sound: not found (m5f3 4). Slowed by 17 % a phrase would drop 3.2 semitones (design).

### 10.3 The capture, in two steps

Options and figures: m5f1 3's table, MEASURED / EST. there (section 4).

| | A3, every write | **A3 + rule (ii) (proposal, shipped)** | **A3' (proposal, first)** |
|---|---|---|---|
| plays what the arcade never plays | the 26 % the Z80 never receives | 75 of 504 losses | never |
| loses what the arcade plays | nothing | nothing | 8.3 % of the commands; no song start |
| patches | 97 | 85 (design) | 0 |
| CPU | 0.01-0.37 % (m5f3 2, EST.) | the same | one read, one store per tick |

- **Step 1, A3':** the tick's last write: no patch, 0 exceptions in 17,336 frames; it feeds the
  same queue, so the engine is built and heard on it. Its losses: full1 7.4 %, bot 2P 9.1-10.5 %.
- **Step 2, A3 by a long call** (m5f1 3) with the 12 first halves unpatched, checked against MAME's
  latch log. The hook lies in the HAL, so it carries over to M8; playable build only.
- **Reproduce the arcade's losses (proposal):** a command the Z80 never receives was never part of
  the game's sound. Which commands the 75 of the 16-23 us class are: (not in the notes).

### 10.4 From capture to player (proposal, design)

- **Queue:** a ring of 16 bytes in the HAL (at most 7 writes per tick: m5f1 2); one writer (the
  hook), one reader (the tick). A full ring drops the new byte and counts it: never expected.
- **Order:** the program's (m5f1 2). **Decoding:** a build-time table (the driver's: 382 b, m5f2 2).
- **Reset:** command $00 does what the driver does (sound.md 3.2, not read here). hal_restart
  empties the ring, zeroes the volumes, clears the audio DMA bits and ADKCON's $00FF (m5f3 4).
- **Mute:** the game's own (m5f1 2), through the hook's compare. **Latency:** 10 ms at most.

### 10.5 What the design rests on

| # | claim no run has confirmed | how to settle it | when |
|---|---|---|---|
| 1 | merged, 2-3 lines carry each song (m5f3 3) | PC render against MAME, by ear | B's FIRST step |
| 2 | sampled FM at the T sizes sounds right (m5f2 2-3) | the same PC render | with 1 |
| 3 | the stream is small, its timing the driver's | the tool's count; MAME's YM log | with 1 |
| 4 | timer B beside timer A; mask at 4 (m5f3 7) | a patched build: PUAE, A1200 | 1st Amiga step |
| 5 | sound within 1.5 % (m5f3 1-2, EST.) | a build that burns CCK in the tick | with the player |
| 6 | Paula restart; the silent loop (m5f3 7) | PUAE's audio capture, A1200 | 1st engine step |
| 7 | capture: high byte 0, groups (m5f1 6) | a script over latch.tsv; a hook | BEFORE phase B |
| 8 | real time is safe; the mixer's figures (m5f3 7) | a MAME run; builds | phase B |

Claim 1 is a gate: if it fails the stock A1200 falls to L1 or L0; claim 4 has no good fallback;
the mixer's figures gate L3 / L4 only. Only by ear on the A1200: the filter and left / right.

## 11. Memory and disks

All m5d2 1: proposals on 7.3's ladder; nothing was run. KiB = 1,024 b; fx = the OKI's phrases.

### 11.1 Where the data lives, per target

A set at L2 (m5d2 1a): tables and compiled streams (the 15 songs 23-142 KB before repeats are
shared: design), made from the ROMs, so never in src/; instruments (317,288 b the game at 11,025 Hz,
240,678 at 8,363: m5f2 3, EST.; L2's net: (not in the notes)); phrases at 8,500 Hz (the 28 used
299,008 b: m5f2 3, MEASURED).
- Once M6 loads per area (m5d2 1b, proposal), stock A1200: resident the engine (11.5) and R = the 10
  common phrases 41.5 KiB + the instruments of $04 and $16 38.9-51.2 KiB = 80-93 KiB (m5f2 5,
  MEASURED). Per area, in the 590-KiB bank beside its graphics: 114-254 KiB at mid against 187-321
  KiB of room; every area fits at hi, mid and lo with 1P graphics (m5f2 4, MEASURED). Tight: $31
  with a 2P margin: 127 KiB at +15 % (only lo, 117, fits), 98 at +22 % (nothing fits).
- Fast RAM >= 2 MB: all sound in chip RAM, read once: 602 KiB at mid (hi 710, lo 424) of the 1,320
  KiB that can leave chip RAM (m5f2 4, EST.). 1 MB: (not in the notes); as stock, cached (m6 1.6
  #11). 68060 at L4: samples in fast RAM, two mix buffers in chip RAM (m5d1 2).

Before M6 (no loader after boot): one resident set, a `--blob` in the playable ADF only (m5f1 4):

| target, content set | room today | M5 delivers (proposal) |
|---|---|---|
| fast build, m2p | 165,888 b vacated chip RAM, two pieces | L2 + fx, area $10, lowered rates |
| fast build, "s1" | + S3's 176,128 b = 342,016 b | stage 1, bonus, title: 307,589 b |
| stock (chip), m2p | no sample room: 4,042 b free in S3 | silent: engine, empty set |
| stock, "s1" | S3's 176,128 b | area $10 at low rates, or L0 |

- **M5 is developed and proved on the fast build first** (proposal): the only build with room and
  unchanged graphics (62 KiB at $100800, 100 KiB at $1BB000-$1D3FFF: m5f2 4, READ). m5d2 refines
  7.1's 172,032 b (m5f2 4's total) to 165,888 b: the two pieces are what a sample can use. The
  fits: T @ 8,363 + fx @ 4,250 = 157,293 b, or stage 1 with its bonus at T @ 5,512 + fx @ 4,250 =
  155,714 b (m5f2 4, MEASURED). 68060: + 512 KiB at $000000 if --fast-mmu leaves it unused: not
  checked.
- "s1" = stage 1 alone (its graphics fit S1 + S2 + S4: m5f2 4), T @ 8,363 + fx @ 8,500 (design sum):
  fast build, **the ADF the author listens to**; stock, at low rates, the cost run and the ear.
- **Plainly (proposal, Q5): on the stock chip build with today's content M5 would deliver the
  whole engine and NO sound**: the set is empty, the timer off, the cost 0. A stub set (a real
  stream, 32-b loops, in S4's 14,670 free b: design) proves the tick and the player's cost on
  the a1200 model. Full sound there needs M6's bank: until then sound and stage 2's tiles want
  the same 172 KiB (S3).
- Not taken (proposal): M2's caches (64 + 40 KiB, each with a render cost: m5f2 4). Open: R4 (16);
  whether a store can move to the fast block (not in the notes).

### 11.2 The sets and their budgets

- **A set is built against a byte budget (proposal, design).** The tool takes (area, bytes) and
  lowers in a fixed order until the set fits: instruments 11,025 -> 8,363 Hz; the longest phrases
  8,500 -> 7,000 -> 5,500 (m5d1 3); then line 3's instruments (L2 -> L1). Its report is the figure
  M6 plans with; the budget = the bank less the area's graphics with their 2P margin.
- At an area change only the samples the bank lacks are read (a kept sample keeps its address:
  design); the engine stops every channel first. Both sets are build parameters (m5f1 4).

### 11.3 M6's decisions (D) and measurements (M) that waited for M5

Numbered as docs/m6-design.md 1.5-1.6; each answer is a (proposal) (m5d2 1d).

| # | M5's answer | figures |
|---|---|---|
| D9 | a budget per area in RAM; on disk per stage, ADPCM phrases | 210 / 264 / 225 KiB, st. 1-3 |
| D4 | 2P sets: +R; rates fall only where the tool lowers them | R 80-93 KiB against m6's ~112 |
| D2 | $14 stays on C1 whatever the attract: the menu plays it | 48 KiB at m6's rates, not 84 |
| D6 | no Shrinkler on sound; E = ADPCM phrases + ZX0 instruments | 388 KiB against 417 |
| D7 | M5 hands over C1's sound: 338 KiB raw, 258 with ADPCM | 46-126 KiB back of m6's 384 |
| M5 | answered offline; left: a table per area, phase B's first output | - |
| M7 | one floppy in 13.4's round: read idle and with the tick on | 25 KiB/s assumed, 23.3 emul. |
| M8 | demo sound only for the demos a disk holds: on C1, $17 | full attract 268 KiB, m6 250 |
| M9 | ratios done; one emulator run in phase B for the speeds | 35-90 cycles per sample |
| M10 | per-area budgets end the 300-KiB conflict for 1P sets | 2P margins stay M6's |

- D9: raw at m6's rates stages 2-3 exceed 300 KiB (m5f2 5, MEASURED); the ADPCM figures are
  (design); decoding 0.4-1.4 s, Shrinkler 24-28 s per start (m5f2 5, EST.); ZX0's speed: not found.

### 11.4 The build pipeline and the ROM guard

At build time, from the user's ROMs, every product under build/, gitignored (m5d2 1e):

| stage | makes | state |
|---|---|---|
| 1 extract | decoded phrases (8,500 Hz), command list, driver's tables | exists (Phase 0) |
| 2 compile the songs | events, D's merges, ranked lines, one stream a song | new |
| 3 render instruments | per (patch, octave): loops, level, 8-bit samples | 103 notes rendered |
| 4 phrases | 8-bit at 8,500 Hz or decimated; countdowns; or ADPCM kept | decoder exists |
| 5 build a set | (area or build, budget) -> one blob + the size report | new |
| 6 reference render | a set + a command list -> a WAV as Paula plays it | new |

- Stage 2's static model matched 92-100 % of the key-ons (m5d1 6); stage 3's T sizes were never
  rendered (m5f2 7). Stages 2-6 are new files outside every existing build path; the blob enters the
  playable ADF only (BUILD RULE, 3.3). MAME's YM2151 model is kept for M5 (proposal; Q10).
- **The blind spot** (m5f1 1, READ romguard.py:430-446): the guard matches the two sound ROMs and
  the phrases as decoded; resampled PCM, rendered YM audio, streams and sets it cannot see.
- **Closing it (proposal, design):** (1) stages 2-5 write a manifest of every derived file, which
  the guard reads as sources; (2) a rule by form: a staged WAV / IFF sample, a set blob (by its
  magic) or an unlisted binary above 2 KB is refused; fixtures are synthetic tones listed by SHA-1;
  (3) the proof: a resampled phrase, a rendered note and a stream, planted in a tracked path, are
  refused. Only (2) catches a copy resampled by hand.

### 11.5 The engine's own room

Counted by part (m5d2 1f, EST., design): **2.9-4.8 KB**; M4's count was low by 1.3-2.1
(docs/m4.md:147), so **3.7-10.0 KB** against 18,072 b (chip) / 16,196 b (fast build), shared with
M6's loader (its need: not in the notes). (proposal) A ceiling of 8,000 b per profile, read from
scen_sha.sh's free-bytes line at every step; first to go: the sound test, then the logs.

## 12. Settings and what M4 left

All m5d2 2; the facts are 3.5's. The OPTIONS screen's room for four more rows: (not in the notes).

| row | values (proposal) | does | b (design, EST.) |
|---|---|---|---|
| MUSIC | OFF, 1-4; default 4 | a level into the music channels' AUDxVOL | 180-260 with EFFECTS |
| EFFECTS | OFF, 1-4; default 4 | the same for phrases | - |
| DEMO SOUND | ON / OFF; default ON | the arcade's switch: writes A5+$17D6 | 60-100 |
| SOUND TEST | opens the sub-screen | - | 300-600 |

- MUSIC OFF: the player is not stepped; EFFECTS OFF: commands are drained, no phrase starts. 4 / 4 =
  the set's own balance (design). Not rows (proposal): the filter (m5d1 3), the ladder level.
- **Demo sound** (m5f1 5a, READ): the game reads it only in the attract while credits = 0 ($00031E)
  and swaps the latch pointer A5+$16C for a dummy; $00030A swaps it back on the pass that sees a
  credit. **The trap:** OFF -> ON does not bring the pointer back until a credit comes. The port's
  rows come after the HAL's credit, so the path is safe (design; needs: opts.py reading A5+$16C).
- (proposal) Do not rely on the path: on a change the HAL writes A5+$17D6 and, for ON, the latch
  address to A5+$16C. Alternatives: a third state of MUSIC / EFFECTS, or dropped, fixed ON (0 b).
  The menu's sounds follow MUSIC / EFFECTS, never DEMO SOUND.
- **The HAL's screens** send nothing (m5f1 5b). Under the menu $14 plays (the game's): a one-shot of
  30.75 s that the arcade cuts after 0.5-3.7 s. (proposal) Once; a loop (30-50 b) is for the ear.

| role | command (proposal) | note |
|---|---|---|
| cursor move, value change | one of $55, $56, $59, $4E, $3A, $58 | chosen by ear in the test |
| back (button 2), refused key | a second one of them | - |
| join countdown, each second | a third, or none | a callee's send is not excluded |
| confirm, START GAME | none: the game sends $00, $04, the intro | m5f1 5b |
| pause on / off | no command: volumes 0, player and countdowns held | alt.: music plays on |
| quit (Esc in pause) | hal_restart's reset (m5d1 5d) | - |

- What each candidate sounds like is not identified (m5f1 5b). A menu phrase must be resident: free
  if among the 10 common (which: not in the notes), else it joins R. The ring has one writer: the
  HAL sends from the game's context (needs a look). Cost (design): 110-160 b; pause 60-100 b.
- **The sound test** (the arcade's is never reached: m5f1 5c). (proposal) A sub-screen of OPTIONS:
  left / right choose $00-$5F, fire queues it, button 2 sends $00 and returns; a number the set
  lacks shows as absent. For the author (13.4) and the harness (13.2). Alternative: a build flag.

## 13. Proof

All m5d2 3 (proposal, design). Today emu.py drops the core's audio; no harness can hear (3.4).

### 13.1 The tools to build (tools/ only)

- **T1 the recording**: emu.py's batch callback appends Paula's stereo frames to a WAV, no core
  build; PUAE's sound options set explicitly; checked with a known tone (m5f3 6). Proves what a
  build plays in PUAE. Open: the core's defaults; whether the audio repeats run to run.
- **T2 the command log**: the engine logs each drained command with its tick in a chip-RAM ring,
  compared by script with what MAME's Z80 received. Proves the capture: exact over the attract; in
  play per scene (songs in order, phrase counts within a tolerance). Open: the status page's room.
- **T3 the reference player**: 11.4's stage 6. By ear against MAME's recording (the gate); by script
  against T1: every note start within one tick (10 ms), on the same channel.
- **T4 the cost check**: (i) a build that burns 710 x 5 / 10 / 20 CCK per frame in the tick: r/s
  against the share; (ii) under a diagnostic flag the engine's mean and worst clocks per tick (never
  in the release); (iii) r/s on the same scripted 1P and 2P runs, sound off against on. Budget: 1.5
  % = 0.15-0.18 r/s 2P on stock (m5d1 1); the slope is an EST. until (i) runs.
- **T5 the old proofs**: scen_sha.sh; m2accept re-accepted (m5f1 4); the guard's planted files.

### 13.2 Acceptance

PUAE unless marked. a1200: chip build, cycle-exact; a1200f1, a1200f, a1200_060: fast build.
- **A1** (all builds): scen_sha.sh: every scenario, timing and bench ADF keeps its baseline SHA-1;
  `m2map.py --check` ok with 25 regions for them (a sound region in the playable map only); the
  playable build's free bytes >= 18,072 / 16,196 less M5's ceiling (11.5).
- **A2** (all): M4's suites (m2play at 12,000 / 18,000 frames, flow, opts, redef) pass with sound
  on, on the four models; a press that sound moved by a frame is re-anchored, not waived.
- **A3** (a1200, a1200f1): the attract's command log equals MAME's received sequence under the
  capture's rule: A3' = a subset holding every song start; A3 + rule (ii) = equal but for the 16-23
  us class, each extra listed (m5d1 5c).
- **A4** (the fast build first): each song of the set: T1 against T3 within one tick per note start,
  the channel map of m5d1 4, its length within 0.1 %.
- **A5** (both builds): each phrase, sent from the sound test: it sounds at the next tick, on a
  sounding channel one tick later (m5d1 3), runs its length when not cut, frees its channel.
- **A6** (both): the channel rules, by scripted commands: with both effect channels busy the same
  command retriggers, else the least time left is cut; with one free, a repeated command starts a
  second copy there (B8, 18.10: READ snd.s:696-723); a stop silences by owner; $2E plays phrase 4's data (18.5); line 3 yields to the
  second effect and returns at a note start (m5d1 3, 4).
- **A7** (both): MUSIC OFF = no write to the music channels and no player step; a level scales
  AUDxVOL; DEMO SOUND OFF = a silent attract and a sounding game; OFF -> ON = a sounding attract
  with no credit given (12).
- **A8** (both): pause, quit, hal_restart: the four volumes at 0 within a tick and a silent
  recording after it; no command lost on resume.
- **A9** (a1200, a1200_060): the overlap deadline's statistics on the scripted runs are no worse
  than M4's (the tick lands in its prediction P: m5d1 5).
- **A10** (a1200): the regular chip ADF (set m2p, empty sound set): r/s as M4's within the run's
  noise; no timer-B interrupt counted.
- **A11** (a1200, a1200_060): T4 (iii) within the budget with the stub or the s1 set; on a1200_060
  the share of 2-frame renders does not fall (it pays in whole frames: m5d1 1).
- **A12** (the A1200): 13.4's lines, by the author's ear and the benchmark's figures.

### 13.3 What PUAE proves and what only the A1200 shows (m5f3 6; see 6.6)

- PUAE: the order of interrupts and the latch sequence (a1200 is cycle-exact); Paula to first order
  (HRM); the byte-identical rule; a cost that is a lower bound (x 1.0-1.4 on the machine).
- Only the A1200: the filter and the output stage, hard left / right, effects against music as
  heard; the distance to the bar; for certain, the 8520's one ICR read for two timers and Paula's
  restart rule (m5d1 6 claims 4, 6); the 68060's margin to the 3-frame step; the drive's read speed.
- Only a floppy's file leaves the machine: figures by screen and photo or a result file; sound by
  ear, or a recording of the line output (Q12).

### 13.4 The hardware round: one, with M4's deferred 145

145 (READ deferred.md:1062-1069) wants the stock checks "board OUT first, then board IN, one
removal"; the board is IN now. Steps 1-2 need no swap and can follow B4; 3-5 wait for B7.

| step | board | disk | settles |
|---|---|---|---|
| 1 | IN, as it is | M5_fast_s1.adf | the analogue side; claims 4 and 6 on the real chips |
| 2 | IN | measuring floppy, fast build | does a render cross into the third frame |
| 3 | OUT: the one removal | M4_chip.adf | M4's stock checks, on M4's own disk |
| 4 | OUT | measuring floppy, chip build | the slope, the budget, the drive's read speed |
| 5 | OUT | M5_chip_s1.adf | how the reduced set sounds |
| 6 | stays OUT | - | **the author (2026-12-06): no step 6; once out, the board stays out until the stock A1200's optimisations are done** |

- The author, step 1: plays stage 1 in 1P and 2P and listens: $14 under the menu; $17 against the PC
  reference; the jingles and the gap after them; hits in a 2P fight (cut tails); left / right on
  speakers and headphones; the filter off and on; pause, quit, the rows; picks 12's phrases. Step 2:
  photographs r/s with sound off / the tick alone / L2 / L2 under an effect storm of 3.0-3.3 starts
  a second (m5d1 3). Step 3: 145 as written (B1-B6, J1-J3, R1, M1-M3 filmed; about 10 min). Step 4:
  photographs the slope (burn 5 / 10 / 20), the engine's clocks per tick, r/s 1P and 2P sound off
  against on, the read speed idle and with the tick running (m6 1.6 #7). Step 5: a spot check by
  ear, 1P and 2P: only the rates differ from step 1.
- A measuring floppy is the playable build under a flag, not a bench ADF (BUILD RULE): r/s and the
  tick's clocks on the screen (design; linking the bench's result-file writer: not in the notes).

## 14. Phase B's steps and their cost

All m5d2 4 (proposal). The unit costs are M4's (READ docs/m4.md 6; M = million tokens): a build step
all in 6.7-14.0M; a fix round after hardware 14-39M, 53-84M with a long search; the close 16M. M4's
five fix rounds were 84 % of its 264M and its plan held none. Per step: an implementing agent, then
a narrow proving one; a step with src/ ends on A1's lines. "2" = two agents on disjoint files.

| step | builds | proof | at once | agents | lead |
|---|---|---|---|---|---|
| B1 the gate (PC) | stages 2, 3, 6; the WAVs | counts; the ear | 2 | 9.6-18.4M | 3.8-9.6M |
| B2 facts, tools | claims; T1, T2; guard; sets | claims; planted files | 2 | 4.8-9.2M | 1.9-4.8M |
| B3 tick, effects (L0) | timer B, ring, A3', N = 2 | A3', A5, A6, A8-A10 | 1 | 7-12M | 3-6M |
| B4 player (L1, L2) | three lines, shared channel | A4, A6, T4 (ii) | 2 | 4.8-9.2M | 1.9-4.8M |
| B5 capture A3 + (ii) | the 85 sites, at run time | A3 in full; a hook | with B6 | 3-6M | 1.5-3M |
| B6 rows, menu, test | section 12; opts.py | A7, A8; A2 | see B5 | 4.8-9.2M | 1.9-4.8M |
| B7 cost build, disks | flags; 5 disks, runsheet | A11, T4; A2 | 1 | 4.8-9.2M | 1.9-4.8M |
| H hardware round | 13.4 | A12 | - | 28-78M all in | in it |
| B8 batch, close | verifications, docs/m5.md | A1-A11 | per check | 4-7M | 8-13M |

- **B1, the gate**: the song compiler with D's merges and ranks, the instruments at the T sizes, the
  reference player; WAVs of $17, $0D, $16, $10 at L1 / L2 / all voices, both splits, with an effect
  storm. Proof: the counts m5d1 asked for (voices removed, time lost per level, bytes); the stream's
  events against MAME's YM log; then **the author's ear: no player is written before it** (7.4; m5d1
  6 claims 1-3). Two at once when the lead has fixed the stream and set format: (a) compiler, (b)
  instruments and player. Plus 3-6M per re-render after a verdict, 1-3 times (design).
- **B2** (tools/ only; beside B1): the open facts as claim lines (as M4's S1): the latch.tsv script,
  the ADF's free sectors, the fast block's bound, the vacated ranges, the status page's room,
  hal_menu's context, A5+$16C on the ways into OPTIONS; T1 with its tone check; T2's reader; the
  guard's extension; stage 5 with the budget fit; the sets s1 and stub. Proof: none undecided; the
  tone read back from the WAV; scen_sha.sh on the tree with s1.
- **B3**: timer B and r_lev6's dispatch (playable build only), the busy flag and the lowered mask,
  reset and hal_restart, the command log, the blob's loader; the fast build first, then the chip
  build on the stub set. Also m5d1 6 claims 4 and 6 in PUAE. One agent: the interrupt path and the
  engine meet in the same lines; M4's dearer step, the riskiest code (design).
- **B4**: (a) the player in src/ with the real set s1, (b) the compare script and T4 in tools/; A6's
  line 3. **B5**: written as hal_menupatch does (m5f1 4); a counting hook (m5d1 6 claim 7); beside
  B6 only if the capture table and the menu code lie in different files (B2 says). **B6**: opts.py
  reads +$17D6 and +$16C. **B7**: the burn flag, the diagnostic counters, the measuring flag; T4
  (i)-(iii) in PUAE on a1200 and a1200_060; A2 on the four models; the lead writes the runsheet.
  **B8**: the acceptance on four models, STATUS, the sets' table for M6, by a fresh agent.
- **Total (L2 on every target): about 100-230M tokens** = steps 70-149M (B1 16.4-46.0 with its
  re-renders, B2 6.7-14.0, B3 10-18, B4 6.7-14.0, B5 4.5-9, B6 6.7-14.0, B7 6.7-14.0, B8 12-20) +
  two fix rounds 28-78M (2 x M4's 14-39M). M4's found rows: 264M.
- **What pushes it to the upper end, and past it:** a gate that fails (the analysis redone for L1 or
  a mixer); claim 4 failing on the real chips: no fallback (m5d1 5a); a defect only the ear finds: a
  search like M4's two (53M, 84M) with only a recording; a third round or a second board removal;
  agents taking 1.5-2x their requests, as in phase A; the suites' fixed-frame presses moving (A2).
- What keeps the rounds small (design): 13.4's steps 1-2 early; the sound test and the command log
  on the machine; a cap per round, as S11's 25M.
- Not in the total: L3 on the fast-RAM A1200 (a mixer step 7-14M + a round 14-39M) and L4 on the
  68060 (two steps + a round), both after m5f3 7's needs 2 and 5 are measured.

## 15. Questions for the author

Nothing is decided (m5d2 5; Q1-Q4: m5d1's). Each: proposal, alternative, what the answer changes.
- **Q1 The ladder level per target, by ear at the gate.** Proposal: L2 on the stock A1200, the
  fast-RAM A1200 and the 68060; L3 / L4 after M5's close. Alternative: stock L1 or L0 if two or
  three lines are too thin; L3 or L4 inside M5. Changes: the lines compiled, the instrument sets
  (11.1), a mixer step and its round in phase B (14).
- **Q2 The channel split, by ear at the gate.** Proposal: moving: 2 music + 1 shared + 1 effects (9;
  m5d1 4). Alternative: fixed 2 : 2, effects alternating sides. Changes: whether line 3 and its
  instruments exist; the shared-channel code; 11.2's last lowering step.
- **Q3 The stock machine's budget.** Proposal: all sound within 1.5 % of the CPU = 0.15-0.18 r/s 2P
  (m5d1 1). Alternative: 1 % (L1 at most), or up to 3 %. Changes: A11's threshold; what M7 must win
  back; whether line 3 is affordable.
- **Q4 Lost commands and tempo** (10.2-10.3). Proposal: reproduce the arcade's losses (A3 + rule
  (ii)); music in real time. Alternative: every write plays; music tied to the game's ticks (17 %
  slower, jingles fill their waits). Changes: B5's form (85 or 97 sites, or A3' kept with 8.3 %
  lost: m5d1 5c); the 0.6 s after a jingle.
- **Q5 The stock A1200 before M6.** Proposal: the regular chip ADF silent; a variant s1 (stage 1
  alone, S3 to sound, low rates) for the cost run and the ear (11.1). Alternative: s1 becomes THE
  chip build until M6 (stage 2 leaves it); or no sound on stock before M6, the cost measured on the
  stub set. Changes: the content sets to build; 13.4's steps 4-5; what a stock user gets from M5.
- **Q6 The fast build before M6.** Proposal: the ADF to listen to is s1 (stage 1 at full rates); the
  m2p build carries a small fitted set. Alternative: m2p only, phrases at about half rate; or S3's
  store moved to fast RAM (a new mechanism). Changes: what the author judges in 13.4's step 1.
- **Q7 The rows.** Proposal: MUSIC and EFFECTS as OFF, 1-4; DEMO SOUND kept, ON / OFF (12).
  Alternative: DEMO SOUND dropped (fixed ON) or folded in; levels as ON / OFF only. Changes: 60-360
  b; opts.py; what M6 saves.
- **Q8 The HAL's screens.** Proposal: cursor, back and countdown phrases picked by ear from the
  game's own; $14 once under the menu; pause = silence (12). Alternative: silent menus as today; $14
  looped; music playing on in pause. Changes: 110-310 b; the resident part R.
- **Q9 The sound test and the filter.** Proposal: the test in OPTIONS, in the release; the filter
  fixed, off unless the ear says on (12; m5d1 3). Alternative: the test behind a build flag; the
  filter as a row. Changes: 300-600 b; how 13.4's step 1 is done.
- **Q10 The YM2151 model in a user's build.** Proposal: MAME stays the build's dependency through M5
  (11.4). Alternative: a vendored FM core: a third party's source and licence in the repo. Changes:
  what a user needs to build the disks; decided before a release, not phase B.
- **Q11 For M6** (11.3). Proposal: sets per area fitted to the bank, not a flat 300 KiB; phrases as
  ADPCM on disk; $14 on C1; demo sound only for demos the disk holds. Alternative: the flat 300 KiB
  with lower rates in stages 2-3; raw PCM on disk. Changes: M6's sums (C1's sound 258 against 384
  KiB); a decoder in the loader.
- **Q12 The hardware round** (13.4). Proposal: steps 1-2 early with the board in; then one removal
  for 145 and M5's stock runs; figures by photo; can the line output be recorded? Alternative: one
  late sitting; 145 on M5's chip ADF. Changes: when the real chips answer (M4's dearest part); the
  swaps; whether a by-ear defect can be analysed.

**The author's answers (2026-12-05, after phase A; they replace the proposals where they differ).**
- **Q1, Q2:** decided by ear at the gate (B1). The author hears both: lines 1-2 with line 3 on the
  shared channel (9's moving split) and the fixed 2 : 2 split, each with an effect storm.
- **Q3:** 1.5 %, as proposed. **Q4:** the arcade's losses reproduced, music in real time.
- **Q5, changed:** the stage-1 disk becomes THE stock build until M6: stage 1, the bonus round
  after it in both its forms (1P and 2P), the title. Stage 2 leaves the stock build. When the
  bonus round ends, the game returns to the attract the way Esc does (the diamond wipe), at the
  point where it would switch to stage 2's route map; whether a ranking entry should come first:
  B2 looks. The stock set fits S3 at instruments 5,512 Hz and effects 4,250 Hz (11.1; B2 sizes
  it). The stub set of 11.1 is no longer needed.
- **Q6:** as proposed. **Q7:** as proposed; a song number the loaded set lacks plays silence; the
  stage-1 disk runs the short attract (stage 1's demo only). The author: today's port shows a black
  screen where a demo's stage graphics are missing (B2 checks).
- **Q8:** as proposed. **Q9:** the sound test as proposed; it plays only what is in memory, never
  a disk swap. The filter (the power LED's, CIA-A PRA bit 1) is a FILTER row in OPTIONS (ON / OFF),
  in the release too; the author judges its default on the A1200.
- **Q10:** ymfm (Aaron Giles; BSD-3-Clause, to be confirmed from its licence file) is vendored for
  the user's build; MAME stays a developer tool, for the checks against its logs.
- **Q11:** as proposed. **Q12:** the board stays IN during phase B (13.4's steps 1-2); the one
  removal comes at the very end, with deferred.md 145 and the other stock items (steps 3-5). No
  line recording: the author films with a phone.
- **Phase B:** the go is given; its cap is accepted at about 250M tokens (14's 100-230M, + 7-14M
  for Q5's stock disk and short attract, + 2-4M for Q10).

## 16. Risks and open facts

m5d2 6 (as is 17): each with what settles it and when.
- **R1** Two or three lines are too thin after D's merges; the T-size instruments were never heard
  (m5d1 6 claims 1-2). Settles: B1's counts and renders, the author's ear. The gate.
- **R2** One ICR read for two timers, the mask lowered inside level 6, the deadline's margin: no
  fallback (m5d1 6 claim 4). Settles: PUAE a1200 in B3; the real chips in 13.4's step 1, early.
  B3.
- **R3** The cost is an EST. throughout: 1 % = 0.10-0.12 r/s, the player 0.6-0.9 % (m5d1 1, 2).
  Settles: T4 in PUAE; 13.4's step 4. B7.
- **R4** The room before M6: the ADF's free sectors, the fast block's bound, the vacated ranges, set
  s1 touching the playable build only (11.1). Settles: B2's claims; scen_sha.sh. B2.
- **R5** The code room: 3.7-10.0 KB EST. of 18,072 / 16,196 b, shared with M6's loader (need
  unknown); M4 overran its count 1.3-2.1x. Settles: every step's free-bytes line; the 8,000-b
  ceiling (11.5). Every step.
- **R6** The stream's size (23-142 KB for the game, design) and its timing against the driver's.
  Settles: B1's count; its events against MAME's YM log. The gate.
- **R7** M4's suites press at fixed frames; sound can move one (m5f1 4). Settles: A2, from B3.
- **R8** Defects only the ear finds (a click at a restart or a one-shot's end, tick jitter, the
  filter, hard left / right). Settles: the sound test, the command log, a recording. 13.4.
- **R9** Derived sound data passing the guard (11.4). Settles: the manifest, the rule by form, the
  planted files. B2, before a set exists in the tree's reach.
- **R10** The sets are 1P; stages 3-7 were never recorded with two players (m5f2 7; m6 1.6 #1); the
  3 unheard songs and 30 unstarted phrases may need no room. Settles: M6's 2P recordings; a static
  look at the send sites. M6.
- **R11** The ring's single writer and the HAL's sends; sends from callees in the continue and the
  name entry (m5f1 5b). Settles: hal_menu's context; a MAME latch log with PCs. B2, B6.
- **R12** PUAE's audio: repeats, defaults unknown; a1200_060 not cycle-exact; a1200f1's rates
  unmeasured; the 68060's 3-frame margin (m5f3 6, 7). Settles: T1's tone check; 13.4's step 2. B2,
  H.

## 17. What M5 leaves to M6, M7, M8

- **M6:** the loader for sets (per area, only the samples the bank lacks, the ADPCM decoder, stop -
  swap - start); the sets of stages 2-7 and with them the stock A1200's full sound; the 2P margins
  against the sound rates ($31); all sound resident with >= 2 MB of fast RAM, the 1-MB cache; saving
  the rows (m6 1.5 #11); sound during a load and at a disk prompt (not designed here).
- **M7:** the distance to the bar, plus sound's up to 1.5 % (m5d1 1); L3 on the fast-RAM A1200 once
  the mixer's loop is measured; the gaps after jingles where the game counts frames, if heard.
- **M8 (A500):** the same stream and set format at L0 / L1 and lower rates; the hook lies in the HAL
  and carries over (m5d1 5c); the 68000's cost and the room in 512 K: (not in the notes).
- **After M5's close, on its own decision:** L4 on the 68060.

## 18. B1's decision: the packing route (phase B session 1, 2026-12-06)

The author's ear passed B1's gate on the PACKING ROUTE. The ranked lines L1 / L2 of 7.3 were heard first and
rejected: they drop whole instruments. Notes and tools: build/perf/m5b/ (b1k4, b1k7, b1k8, b1k10, b1k11 notes),
tools/sound/pack.py and refplay.py; the author's settings in tools/sound/mix_author.json. Where this section and
7.3, 8, 9, 11 or 14 differ, this section holds (18.4).

### 18.1 The rules (the author's)
- **The full arrangement, packed per note** into Paula's four channels: every line of the song is kept; each note
  takes a channel when it starts (pack.py). No music is streamed from disk; at most two arrangements, one per target.
- **Lead and bass pinned:** the lead owns AUD0 (left), the bass AUD1 (right) for the whole song. During an owner's
  rest (no owner note keyed, or its tail past the audible end, -20 dB) another voice may borrow the channel; it is
  cut at the owner's next note (b1k4 1). The lead melody is never lost; the bass is kept at least when no effect
  sounds over it.
- **Lead sets and the tune:** a lead may be a set of lines on the lead channel (LEADSET all: $08, $09; b1k10 2).
  $08 has no bass: its tune (L1) is pinned to AUD1 in the bass's place (b1k11 2). The author's identifications
  override the measured ones (mix_author.json "ident": $01 $04 $07 $08 $09).
- **The other voices:** a free channel first (AUD2, AUD3 or an owner's rest), then a tail, then the keyed note of
  lowest priority (line level x audible length) if lower than the new one's, else the new note is dropped.
- **Effects:** only on AUD2 / AUD3, never on an owner's channel, NEVER dropped: a free channel (right first), a
  tail, the lowest keyed music note, last a keyed lead-set voice (it resumes after the effect); with both busy the
  same command retriggers, else the effect with the LEAST TIME LEFT is cut (a tie: AUD2), as the engine does (8;
  snd.s). The author, 2026-12-06; the PC reference (pack.py, refplay.py) follows since phase B session 3 (it keys
  "the same command" by phrase). Session 1 had cut the older effect (b1k4 1, b1k10 1).
- **Percussion, option a3 with protection** (b1k8 1-2): a hit may cut the lowest-priority keyed note that is
  neither an owner's nor a hit; the hit is shortened to its audible end and the cut note resumes from its loop
  start at its current level. A non-percussion note never takes a keyed hit's channel. No CPU mixing (option b,
  about 8 % of a stock 68020 while a hit mixes, was not taken).
- **Levels:** the arcade-share cut may lower a line, never raise one, and never lowers the owners. $17's
  right-side buzz (line 3, YM channel 6) at -6 dB. Decaying instruments carry a per-tick volume envelope
  (env_vol, b1k7); looped instruments may carry a tremolo (b1x). Both are part of what the author heard.
- **The LED filter OFF by default** (the author; the FILTER row of 15 Q9 stays).

### 18.2 The verdicts, the losses, the sizes, the cost
- **By ear (2026-12-06):** $17 $0D $10 $16 $04 $08 $09 accepted; $0D's few buzz beeps on the right accepted as
  the price of the effects' room; LEADSET all for $08 and $09. $01, $07, $15 never played in any recording,
  and the game cannot send them (2.4).
- **Losses** (MEASURED, 11025p, storm = an effect storm of up to 90 s; counts per song: b1k8 1-2, b1k10 2-3,
  b1k11 3): the lead, the lead sets, the tune and the bass lost 0 notes in every song, plain and under the storm;
  effects dropped 0 in all 36 cells (18 songs x plain / storm). Percussion hits lost, plain: $17 1 of 231, $10 0
  of 494, $0D 30 of 271 (all cut by the owners). Under the storm, hits and accompaniment lose most (e.g. $17 117
  of 231 hits): effects take AUD2 / AUD3.
- **Re-counted with the engine's cut rule** (phase B session 3, MEASURED build/perf/m5b/s3l/cells.py, before /
  after): the 18 plain cells unchanged; in the 18 storm cells the effect cuts rise by 1-7 each and the hits lost
  move by -2..+4; effects dropped 0 in all 36; the lead line, the tune and the bass lose 0; the lead-set voices
  taken by an effect (they resume) $09 14 -> 17, $08 3 -> 3.
- **Sizes** (MEASURED b1k7 5): the fast build's set s1 ($17, $0D, $14, $16, $04 and 21 phrases at 8,500 Hz) at
  instruments 11025p (percussion at about 22 kHz): 68 samples 142,012 b, total 318,622 b of 342,016 b, a margin of
  23,394 b; the envelopes not yet counted (1,436 ticks, about 1.5 KB EST.). The stock build: effects alone until
  M6's per-area loading, then a re-fit (the author's decision).
- **The player's cost** (EST., b1k8 3, 68020 at 14.18 MHz): a3 adds about 200 cycles per hit, 150 per resume, 20 per
  note and 16 per tick: the worst plain song ($10) about 4.5k cycles a second, 0.03 %; a3's state 96 b at most.
  The event player itself: 7.3's 0.6-0.9 % (design), to be measured by T4.
- **Cost of B1:** phase B session 1 read about 133M tokens (B1 with the redesign and its re-renders, B2) against
  14's 16.4-46.0M for B1 and 6.7-14.0M for B2.

### 18.3 What the stream and the set must carry
Per line the role (lead, lead set and its order, tune, bass, percussion); a priority (per note or per line);
the audible ends (the tail and keyed tests, a3's shortened hit); the line levels; per sample the loop (in the set
already), env_vol and the tremolo. **Built in phase B session 2** (build/perf/m5b/formats.md "stream v2" and
"set v2"; s2f, s2f2 notes; MEASURED):
- Stream v2: a role byte per line; per note an audible end in ticks (flag bit 4), stored only where the note falls
  silent before its gate (1,334 of 6,594 notes over the 18 songs). 18 songs: 41,457 -> 42,879 b (+3.4 %).
- The priority is not stored: the player derives it as volume x the sample's volume scale x audible ticks. The
  allocation's counts are then identical to the PC model's in 36 of 36 cells (18 songs, plain and storm); one
  priority per line failed 4 of 36; an audible end derived at run time failed 4 (the $14 storm lost 2 owner notes).
- Set v2: v1's header and tables keep their places (a v1 reader finds the maps and the phrases unchanged); an
  extension, found through the header's last u16, carries env_vol and the tremolo per sample, the line levels,
  the sides and the LED filter's default. `setbuild.py check` compares every field with its source.
- Sizes: s1_fast (all lines, instruments 11025p, phrases 8,500 Hz) 320,796 b of 342,016 (21,220 b to spare);
  s1_stock_fx (effects alone) 122,744 b of 123,584.
- (proposal, B4) The player rounds the volume product before its shift: truncating leaves 686 of 1,454 notes in
  s1 one step below the PC model; rounding, 9.

### 18.4 What it supersedes
- **7.3:** the ranked lines and the ladder for music: all lines are packed; L0 (effects alone) stays as the stock
  build's state before M6; L3 / L4 (mixers) are not planned. **7.4:** items 1-4 are settled by B1.
- **8:** N = 2 on AUD2 / AUD3 stays; "before music line 3, never before lines 1-2" becomes: before any non-owner
  note, never on an owner's channel; a lead-set voice may be taken and resumes.
- **9:** the moving split and its map: lead AUD0 and bass AUD1 pinned; effects AUD2 / AUD3; the other voices go
  where a channel is free, so they may change sides from note to note (the author accepted).
- **11.1-11.2:** the fit's order (rates, then line 3) no longer applies to the fast build, which fits at full rates.
- **13.2:** A4 compares against the packing reference render; A6's "line 3 yields to the second effect" becomes
  the rules of 18.1.
- **14:** B4 is the packing allocator with a3 and resumes, not "three lines, shared channel".
- **15 Q1 / Q2:** answered: neither split; the packing route. Q9: the filter's default is OFF.

### 18.5 Phase B session 3 (2026-12-06): session 2's fixes, the stage-1 build, B4
- **The effect cut** (the author's rule): a second effect while both effect channels sound retriggers the one with
  the same command, else cuts the one with the LEAST TIME LEFT (a tie: AUD2). pack.py and refplay.py model it; 18.1
  and 18.2 re-counted. The reference now also times effects as the engine does (an effect sounds from the tick after
  its command; its channel frees when the engine's countdown ends): plain cells unchanged, 17 of 18 storm cells moved
  (effect cuts +1..+3). The storm reference WAVs were re-rendered twice (build/m5/wav/pack_s3l, then pack_s3l2).
- **The click at phrase ends:** setbuild fades each phrase's last max(8 samples, 4 ms) linearly to 0, length kept;
  PUAE: every phrase end steps by at most 85 (was up to 6,997) (MEASURED s3p1).
- **The DC level after a stop or $00:** writing VOL 0 before DMA off was not enough in PUAE (it applies VOL at a
  sample fetch, EST.); the engine now writes VOL 0 at once and turns DMA off one tick later (snd_doff). PUAE: no
  level held after a $00 (was R -4010 / L -2218) (MEASURED s3b4a3).
- **inmap a1200's hold judge** re-anchored on the player's state (A5+$688+2p, the pad waits while it is above 2):
  synthetic controls pass and fail as expected; M4's menu suite on four models: 20 / 20, then 22 / 22 with the
  stage-1 build as the default (MEASURED s3d2, the lead's scratch suites).
- **The stage-1 build (Q5)** (`m2.py --content s1`, the default for the stock profile; define CONTENT_S1, all HAL
  changes under it): stage 1, its bonus round in 1P and 2P, the title and the short attract (title, stage 1's demo,
  the how-to screen; the ranking, story, bios and FBI screens skipped: the full attract would cost about 40 KB of
  sound room, EST.). At the bonus round's end the game returns to the attract as Esc does (the diamond wipe); no
  ranking entry (the lead's decision: the game's ranking screens are not in the set). Proved in PUAE: 1P and 2P
  bonus ends on both profiles, the attract over 1.5 cycles, a 20,000-frame bot run, 0 missing tiles; scen_sha:
  scenario, timing and bench ADFs byte-identical.
- **The fast build's room:** s1_fast (320,796 b) does not fit: the payload must end below $1C0000; with
  --shrink-level 9 the sound has three pieces, 253,178 b in all, and the player's code takes about 6.5 KB of the
  payload. The lead's fit keeps the music whole (every line and instrument at 11025p, percussion about 22 kHz) and
  lowers the effects alone: at budget 244,000 (243,636 b) 11 phrases at 5,500 Hz and the 10 longest at 4,250 Hz (A,
  the build's set). The alternative at the same budget, the design's fit order (instruments 8,363p, effects 20 at
  7,000 Hz and 1 at 5,500) (B), is rendered beside A for the author's ear (build/m5/wav/s3_rates2, INDEX.txt): THE
  AUTHOR'S CHOICE. No note or instrument is removed in either. The stock build: effects alone, s1_stock_fx
  103,532 b in S3's tail.
- **Phrase 15 (command $2E) plays** (corrects 8, 13.2 A6): the arcade's OKI log has 493 phrase-15 starts in the
  bot2 stage-1 run ($8F, then a voice byte $10 / $20 / $40 / $80 at full level, as every other phrase's), and the
  ROM's phrase 15 is an alias of phrase 4's data (2.1: 15, 16 and 44 alias phrase 4), which is audible;
  m5f3's "no-op" came from its missing wav. It is one of the game's frequent effects
  ($2E sixth in full1, 62 sends; sound.md 4.4). The sets already mapped it to phrase 4 and the packing reference already played
  it; the engine (B3) ignored it until B4 (MEASURED the lead, s3b4b2 found the 9 storm effects the engine missed).
- **B4, the player** (src/hal/sndplay.s, included by snd.s; the fast build; MEASURED in PUAE against pack.py with
  tools/sound/cmpplay.py, s3b4a-s3b4b3, s3p4): a song command starts its lines (a song not in the set: silence; $00
  stops all); the lines' clocks and the note log; lead AUD0 and bass / tune AUD1 pinned, the lead sets; the other
  voices: a free channel, then a tail, then the keyed note of lowest derived priority (vol x scale x audible ticks);
  percussion a3 (a hit keeps its channel through int(on + aud), the voice it suspended resumes); effects on AUD2 /
  AUD3 first, then a tail, the lowest keyed music note, last a lead-set voice (it resumes); env_vol, the tremolo, the
  porta and the pitch changes per tick (the integer tremolo equals refplay's in 96.7 % of 288,000 cases, else one
  volume step off); the volume rounded before the shift; a stop: VOL 0 now, DMA off a tick later. A song started
  over a song starts from the released state, as pack. The stock build: the same engine, effects alone.
  Verdicts (cmpplay: key-ons within one tick, channels, periods, cuts, resumes, ends): $17 plain ok (668 / 668);
  $17 under an injected effect storm ok (898 / 898 key-ons, 243 / 243 effects; s3b4b3 run 3, its first 3 effects
  carried from the run's log); on the lead's final build (s3p4): $04 ok (69 / 69, instr 5's octave-18 notes sound)
  and $14 ok (235 / 235), $0D ok, $16 ok with the effect carried from $0D (`--carry`) (s3p4, s3c5): "cmpplay: ok" on
  all six. cmpplay learnt two edge rules (s3c5, self-test 18 / 18): rows at or past the song's length are not
  compared; `--carry T:PH` starts the model with an effect the game left sounding (never automatic). The storm run's
  own effect list (fx.tsv) lacked its first 3 effects (the engine played them): a harness point, open.
- **The set's instrument map** (setbuild, fixed by the lead from s3b4b3's finding): an octave of 8 or more (instr 5
  at pitch 216 = octave 18, in $04 and $14) was written past its 8-column row into the next instrument's, so its
  notes had no sample on the Amiga ($04 10 notes, $14 25) and `check` passed. Now it sits in its row's last column,
  where the engine's nearest-octave search finds it (exact when it is the instrument's one sample; setbuild refuses
  otherwise), and `check` reads the same rule (it now fails the old sets). The rebuilt fast set differs in 2 bytes.
- **T4 (ii)** (CIA E clocks per tick of 7,103; PUAE's 68020 timing is approximate): B4a's rules (s3b4a3): $17 mean
  124 (1.7 %), worst 1,463 (20.6 %); the full player (s3b4b3 run 3, SND_DIAG): $17 under the storm mean 179 (2.5 %),
  worst 1,840 (25.9 %); $17 plain mean 203 (2.9 %), worst 2,035 (28.7 %, about 2.9 ms; the music's, not the storm's).
  The lead's final build (s3p4): mean $14 125, $16 163, $04 163, $0D 227 (1.8-3.2 %), worst 1,584 ($0D, 22.3 %).
  Means of 1.8-3.2 % of the CPU are 2-5 x 7.3's 0.6-0.9 % (design): OPEN, for B7's T4 and the hardware round.
- **The compare tool:** tools/sound/cmpplay.py checks the engine's note log against pack.py's allocation (A4: key-on
  within one tick, the channel, the period, the volume, the end); build/perf/m5b/formats.md "note log". Partial
  windows are not valid (--ticks clips pack's notes, which moves sides and priorities).
- **Cost:** about 139M tokens (agents about 85M, the lead about 54M) against the estimate of 35-57M (item 1 8-12M,
  item 2 12-20M, B4 15-25M); every src agent reached its 8M stop. Phase B: about 344M of its ~250M cap.
- **Open:** the author's choice of the fast set's rates (A or B above); the player's CPU cost (T4 above); the
  harness's fx.tsv; the stock build's music (M6).

### 18.6 Phase B session 3, after the author's answers (2026-12-06, after commit cbb01c7)
- **The author's answers:** (1) the fast set's rates: B, the design's fit order ("B seems to preserve more of the
  percussions than A does"); (2) the player's cost: optimise first. Asked: the minute of silence at the start of the
  run WAVs; whether each song restarts properly.
- **The silence is the loading time:** the engine's first tick comes at frame 3,636 (72.7 s at floppy speed in PUAE;
  M2's playable build 60.1 s: the sound set adds about 12.6 s), the game's attract sends $17 at once (the arcade at
  0.8 s), and the tests injected their songs at frame 4,000 (MEASURED the lead, s3d6). M6's trackloader shortens it.
- **The restarts:** each line loops at its own LOOP mark (the stream's END jumps there; a line without one stops), as
  the arcade's sequencer (sound.md 3.3, 6) and refplay.expand. $17 and $0D loop; $04 (stage-start jingle), $14
  (credit / player-select theme) and $16 (stage-clear jingle) are one-shots and stop (sound.md 6). Proved past the
  first pass on the final build: cmpplay learnt `--window T` (rows before T, the looping lines repeated, the sides
  from the set, one-shots stopped at their END; self-test 30 / 30): $0D through 1,982 ticks of its second pass
  (1,042 / 1,042 key-ons, 16 / 16 effects) and $17 through 2,348 (946 / 946, 17 / 17): "cmpplay: ok"; $04, $14, $16
  to their END: ok (MEASURED the lead's loopchk.py first, then s3p8).
- **The optimisation** (s3d6's diagnosis: SND_PROF section timers, off by default; s3o7a-d; every step "cmpplay: ok"
  on complete passes, the behaviour unchanged; mean / worst E clocks per tick, corrected profile, $0D + the game's
  $17): 223.8 / 2,208 -> 201.6 / 1,919 (the channel choice once per tick; a cheaper song start) -> 153.7 / 1,948 (one
  pass over the lines with absolute due ticks, the gates folded in) -> 117.9 / 1,233 (the player's state in fast RAM;
  incremental volume and pitch effects) -> 106.6 / 1,222 (per-line period and sample memos; a tremolo gain cache).
  Clean (SND_DIAG only, the final build, s3p8): $0D mean 110 E (1.55 % of the CPU), $17 97 (1.37 %), $04 79, $14 54,
  $16 41; worst 1,217 E (17 % of a tick, 1.7 ms). Before: $0D 227 / 2,035. The worst ticks are bursts of new notes:
  about 130 E plus about 170 per note that gets a channel (s3o7d's regression); <= 710 would need about 95 per note.
  The target (mean <= 71 E = 1 %, worst <= 710) is not reached; the agents' returns fell to about 11 E per agent.
- **The player's state** (SND_PSZ 2,996 b: globals, voices, lines, the tremolo cache) lies past hal_resident_end,
  through a5 from a PC-relative lea (no fast_reloc entry): on the fast build in the HAL's fast block, on the chip
  build in the packed-blob gap, dead after unpacking (hal.s: the blob loop, snd_load, snd_reset, then the tick).
  tools/build/m2.py refuses a build whose resident free bytes fall below SND_PSZ. What the test harness reads stays in
  the latch page (SND_BLK, the command and note logs, SND_PROF's records).
- **The fast set B** (build/m5/s1/sets/s1_fast.*; A's kept in sets/a244000/): instruments 8,363p, effects 20 at
  7,000 Hz and 1 at 5,500, every line, 241,718 b, setbuild check OK; the fast payload ends at $1BF6C7. The chip
  build: effects alone, all 21 sound (s3p8). scen_sha: the scenario, timing and bench ADFs byte-identical.
- **The render-rate cost** (at most about 1.5 % where the game is CPU-bound, EST., from the CPU share) is past the
  project's 1 % line and not measurable by m2phases (the timing builds carry no sound). **The author's answer
  (2026-12-06): accepted until B7 measures it** (deferred.md item 147); B7's T4 (iii) and A11 judge it against
  Q3's 1.5 % budget for all sound.
- **Open:** the burst ticks (17 % of a tick). A control for cmpplay's window self-test (its real-data
  twin: r1's $0D failed before the horizon fix, passed after).
- **Cost:** about 72M tokens after the answers (agents 45M: s3d6 5.6, s3o7a 8.6, s3o7b 8.8, s3o7c 7.1, s3o7d 8.5,
  s3p8 6.6; the lead about 26M) against the lead's estimate of 20-30M; session 3 in all about 211M.

### 18.7 Phase B session 4 (2026-12-06): B5, the capture A3; B6, the rows, the menu, the sound test
- **B5, A3 + rule (ii) by a long call:** `jsr abs.L` over the load + store opcode word, the immediate read through
  the return address; patched at RUN TIME from a table of addresses in the HAL (hal_cappatch after hal_menupatch;
  playable build only; each site's words checked first; 0 mismatched). The hook keeps A4/A0 = A5+$16C, the other
  registers and the CCR; the mute (A5+$16C not the cell): the store goes through the pointer, nothing captured. The
  tick no longer reads the cell; `--define SND_CAP_A3P` gives A3' back. No send site runs in the vblank body
  (irqreach.py): one writer, no mask (s4c1).
- **The sites:** 97 stores - 12 first halves = 85; $001CDC's direct `$00` stays unpatched (the lead's decision after
  s4p1: in MAME's attract it is followed 6.0-7.0 us later by $001CF2's song write and the Z80 received none of its 7):
  84 sites, 2 b per site in the table (s4m2b). $0050C8 (the test mode's write) patched, never reached.
- **The counting hook:** counters at $140E08 (captured, muted, ring drops, non-zero high bytes, most drained per
  tick, one per site, mismatched sites); reader s4m1/caps.py (s4c1, s4m1).
- **A3 PROVED** (the lead, s4l/a3re.sh + a3recv.py; full-content builds `--content m2p`; MAME's full attract, 600 s):
  the port's command log = MAME's 220 68000 writes less $001CDC's 7 `$00`, 213 / 213 in order, on a1200 and
  a1200f1, and = MAME's received (zlatch) sequence exactly, 213 / 213, 0 diffs (zlatch's first row, t = 6 us, is the
  latch's power-on value, not a write; s4p1 had read it as a received boot `$00`). Control: the same check on s4p1's
  runs ($001CDC patched) fails (151 diffs). Counters: 84 patched, 0 mismatched, 0 muted, 0 drops, 0 high bytes, at
  most 2 drained per tick, 23 of 84 sites hit. The 16-23 us loss class does not occur in the attract (open for the
  game: full1 had 75). Harness: pinj.py's `FRAME:CC` (the cell) no longer injects under A3; `FRAME:q:CC` does.
- **B6, the rows:** OPTIONS has no room for five rows: line 9 SOUND (BACK = 10) opens a SOUND page: MUSIC OFF/1-4
  (default 4), EFFECTS OFF/1-4 (4), DEMO SOUND ON/OFF (ON), FILTER ON/OFF (OFF), SOUND TEST, BACK; settings
  SET_DIPS+3..+5 and byte 35; RD_PG = the page. The engine reads the levels each tick (snd_lvl, SND_LV $140EF0):
  music volume x L/4 at each key-on, phrases 16 x E; OFF: the player not stepped / no phrase starts, sounding voices
  silenced as a stop. DEMO SOUND: A5+$17D6 := 1 - DEMO every body outside a game ($17D6 0 = demo sound ON: READ
  $0047AC, $000302-326); ON writes A5+$16C := the cell at once (the trap). FILTER: CIA-A PRA bit 1 set = LED dim =
  filter OFF (HRM; PUAE's cia.c / audio.c agree) (s4m1, s4m1b, s4m2).
- **Pause:** the four volumes 0 at once, the tick held; unpause restores at once; quit runs the `$00` reset.
- **The sound test:** $00-$5F, left / right, fire sends through snd_put, button 2 sends `$00` and returns; the kind
  shown (SONG / EFFECT / STOP / ABSENT) from the set's own maps; an absent song plays silence and stops the song.
- **The menu sounds:** table `opt_mt` in src/hal/hal.s (cursor $3A, back $4E, countdown 0 = none), the one place to
  change; cursor = moves and value changes (main menu, OPTIONS, SOUND page, the test's number); back = Esc / button 2
  / BACK and refused keys on the redefine screen; countdown = once per second of the join countdown. Candidates in
  both s1 sets: $3A 1,145 ms, $4E 1,265 ms, $55 2,771 ms, $56 2,891 ms; $58, $59 absent (s4m2, s4m2c).
  **The author's answer (2026-12-06):** the four candidates are long musical pieces ("different segments of the same
  audio track"), not clicks: the table is now 0, 0, 0 (the menus silent) until the author picks by ear from a
  catalogue of every effect phrase of the s1 sets (build/m5/s4l/catalog/: 24 commands, 21 distinct sounds, 301 ms to
  2,891 ms, each alone with the music stopped and no demo effect within 0.3 s; INDEX.txt). Products rebuilt (fin4):
  scen_sha ok; the smoke run's menu presses send no command (the lead).
- **ROOM** (s4m2b, s4m2c; the set NOT changed, the author's B set): the fast payload had overflowed $1C0000 (the gap
  below S2 fell under m2.py's 8,192 b split minimum). Fixed by: m2.py splits a blob into the gap when the payload
  would otherwise overflow (builds that fit are unchanged), 64 b split steps for set builds, a Shrinkler copy without
  ShrinklerLoad / ShrinklerFree (never called); the capture table 8 -> 2 b per site; cpu_restore, spr_prefetch (+
  spr_pf_tile), pf_palhdr assembled only without SND_SET (gfx_pass is NOT dead: gfx_decode falls into it). Final:
  fast payload ends $1BFABF (1,344 b below $1C0000), fast_diag 1,252 b; fast_reloc 638 / 640 b (new code PC-relative
  only). Resident free: chip 11,120, fast 9,220, fast_diag 9,132 (SND_PSZ $BB4).
- **PROOFS** (s4p2, s4p2b): A8 pause ok (silent from one tick after the key to the unpause, sounding again within a
  tick, the command log equal to a run without the pause; also with MUSIC OFF; a command queued in the pause plays
  after it); A8 quit ok; A8 restart ok; the sound test ok (four sends in order; screens "00 STOP", "17 SONG", "2C
  EFFECT", "1F ABSENT"); A7 levels: MUSIC 2 = 0.483 of 4 (-6.3 dB), EFFECTS 2 = 0.4998 / 0.5001, OFF silent; MUSIC
  OFF: no music key-on, effects at full level; DEMO OFF: the attract silent >= 20 s, the game sounds after a credit;
  OFF -> ON: the attract sounds; FILTER ON: centroid 6,692 -> 2,415 Hz on the same span (b1d3: 990 -> 575 on $16);
  the chip build: pause and the sound test ok. opts.py (s4m1b, s4p2): the SOUND page, RD_PG, $17D6 / $16C, SL_*, the
  SOUND TEST presses; options --adfdir, OPTS_SHIFT=320 (set builds boot about 300 frames later).
- **scen_sha** after every src step and at the end (fin4): the scenario, timing and bench SHA-1s ok (26 ADFs); m2map
  --check ok, 25 regions; playable free bytes chip 16,304 / fast 14,464.
- **A2** (the lead's s4l/acc_s4.sh in scratch copy ts4 + s4l/opts_rerun.sh): flow, keymap, redef ok on 4 models; opts
  ok on 4 models, play and set ADFs; inmap schemes 3, 2 ok on 4 models; scheme 1 ok on a1200 but 1 mismatch on
  a1200f1, a1200f, a1200_060 (port 1 f3564, a 40-frame B2+B3 hold; session 3 passed it). s4d1: NOT the port's: player
  2 is hit just after the B1 release (D7 = $10, frames 3543-3556) and pad_sch waits while D7 > 2 as designed; the fast
  judge had no D7 readout. **The inmap finding:** a harness bug since M4: tools/amiga/inmap.py's workers never got
  --model, so every "fast model" inmap run (M4's, session 3's, this session's first) ran the fast ADF on a plain
  a1200. Fixed in inmap.py (workers get --model; the fast judge reads D7 at GAME_WRAM = ST_FBASE - $800 + $16000
  through PUAE's memory_get_word, checked against the game's A5) (s4d1). The rerun on the fast models for real (the
  lead, s4l/inmap_rerun.sh in ts4): schemes 3 / 2 / 1 ok, 0 mismatches, on a1200f1, a1200f, a1200_060 (16 / 24 / 30
  answers). A2 is complete: all suites ok on four models.
- **Findings and proposals for the author:** (1) an effect sounding when the pause starts loses its rest (Paula plays
  it out at volume 0): (proposal) accept; the alternative, resume it from its offset (about 100 b). (2) DEMO OFF: the
  menu's song plays on for up to 50 frames into the muted attract: (proposal) a `$00` when the menu leaves for the
  attract (a few bytes). (3) The menu sounds by ear: build/m5/s4l/menu/menu_{3a,4e,55,56}.wav (INDEX.txt); the
  choice goes into `opt_mt`. (4) A harness oddity (s4p2b): EFFECTS poked to 2 from the boot made the game leave the
  menu by itself; the boot time shifts with the sound settings' pokes. s4d1 (started only): s4p2b's drv.py writes a
  poke without @ every frame from 'MUG1' on, around hal_setinit too (EST. the harness); needs about 3 requests.
  deferred.md items 148-153.
- **The author's decisions (2026-12-06):** 148 accepted; 153 the menus silent (`opt_mt` 0, 0, 0; the catalogue of
  every effect phrase, build/m5/s4l/catalog/INDEX.txt, for a later pick); 149 implemented (s4f1): a `$00` through
  opt_snd at hal_menu's .att, both ways to the attract; DEMO OFF silent from the exit frame, DEMO ON as before less
  the menu's 24-frame tail (MEASURED, 2 PUAE runs); fast margin 1,344 b, fast_reloc 638 / 640 (unchanged).
- **$0D's beeps (s4x1, tools only):** line 5's percussion hits share AUD1 with the bass (cut short in its rests) and
  suspend lines 2-4's long notes, which come back in 50-150 ms bursts between hits; four reference renders for the
  author's ear, build/m5/s4x1/ (deferred.md item 154).
- **e0 (the author, 2026-12-06, after solo renders: the beeps are lines 2-4's short returns; line 5 not lowered):** a
  music note a hit suspends never resumes, in every song (only $17 and $0D had resumes). s4r1: sndplay.s's resume under
  `ifd SND_RSM`, pack.py PACK_RESUME (default off); the lead kept b1k10's effect resume in the model (rs_hit). PUAE:
  cmpplay ok on $0D 1056/1056 and $17 959/959, 0 resumes, controls FAIL; fast payload 1,680 b below $1C0000
  (deferred.md 154, 155; build/m5/s4r1/game_{0d,17}_e0.wav).
- **Open:** the 16-23 us loss class in the game; the burst ticks (18.6); items 147, 150-152, 155.
- **Cost** (MEASURED, guard logs, me.py): agents 55.8M (s4c1 6.02, s4p1 1.71, s4m1 8.87, s4m1b 4.25, s4m2 8.42,
  s4m2b 6.08, s4m2c 5.00, s4p2 6.54, s4p2b 4.45, s4d1 4.46); after the author's answers s4f1 1.52, s4x1 4.33, s4r1 4.65;
  s4docs 0.6M; agents 66.9M; the lead 48.1M (MEASURED me.py, 254 requests); in all about 115M; the session estimate 70-95M.

### 18.8 Phase B session 5 (2026-12-06): B7, the cost build, the measuring floppies, the round's disks

- **The flags** (every added src line under a flag: the products built with build/perf/m5b/s4l/fin4.sh's commands
  stay byte-identical to build/perf/m5b/s5l/products_sha1.txt: proved by s5m1, s5m2b, s5m3, s5p2, s5p3 and the lead;
  scen_sha "ok (26 ADFs)"): **SND_BURN** (src/hal/sndburn.s; `ifd SND_BURN` in snd.s): the tick burns 71 x N E
  clocks (= 710 x N CCK a frame, N % of the CPU) waiting on timer B; the run-time word BR_PCT $140EF8 (clamped to 50
  under SND_MEAS). **SND_DIAG** (B4's engine counters, kept). **SND_MEAS** (src/hal/sndmeas.s; `ifd SND_MEAS` in
  snd.s, hal.s, sndburn.s): the MODE word $140F04 (0 SOUND, 1 TICK: the tick returns at once, 2 OFF: timer B
  stopped, 3 STORM: an effect about 3.22 a second through the engine, the set's 24 effects $23-$56 in turn); the
  whole-tick counters (snd_mt0 to snd_mt1: the interrupt's latency and r_lev6's dispatch left out; against
  SND_DIAG's engine-only figures 42.8 E more a tick on the mean, a1200f1 2P); the records DEMO $140F3C (the attract's
  demo pass: a game song command while no game runs, to the next $00), 1P $140F58, 2P $140F74 (the players byte
  leaving 0 / $FF, to game over = end 1 or the pause key = end 2), 28 b each: frames, renders (EX_COMMITS), ticks,
  the clock sum, worst, missed, mode, burn; the render histogram $140F90-$140FAB (every VERTB: 1 / 2 / 3 / 4+
  frames). tools/sound/t4.py (new) runs and reads all of it (--run attract / 1p / 2p, --mode, --mode-at, --burn,
  --shift, --probe; the scripts anchored to snd_reset).
- **The measuring page** (SND_MEAS only): the SOUND page's rows MUSIC, EFFECTS, DEMO SOUND, FILTER, MEASURE (SOUND /
  TICK / OFF / STORM), BURN (0 / 5 / 10 / 20), FIGURES, BACK; FIGURES (RD_PG 3) shows per record r/s, the tick's
  mean (% of the time) and worst (% of a tick), the mode letter S / T / O / X, the burn (`+` = changed inside the
  record), frames; and the last record's histogram. Nothing is drawn during play. The SOUND TEST page is left out of
  the measuring build (`ifnd SND_MEAS`: 408 b, the lead's decision; the fast payload ends 200 b below $1C0000,
  fast_reloc 638 / 640). Proved in PUAE on a1200, a1200f1, a1200_060: the page equals t4's decoding to its 2
  decimals (one 1-frame render at a window's edge); the page falls to the attract after 30.0 s without a press
  (MENU_IDLE); the records survive it; a demo pass replaces DEMO and LAST.
- **T4 (ii)-(iii) and the slope** (the lead's matrix build/perf/m5b/s5l/t4m.sh + t4m_sum.py: 420 PUAE runs,
  7 conditions x 1P / 2P x K = 0..9 input shifts x 3 models; and demo_m.sh: the demo record, 7 conditions x 2 passes
  x 3 models, on the round's own disks). The tick's share of the CPU (MEASURED, the whole tick):

  | model | TICK | SOUND (games / demo) | STORM | SOUND's worst tick |
  |---|---|---|---|---|
  | a1200 (chip build) | 0.80-0.84 % | 2.81-2.91 % / 2.27 % | 2.97-3.13 % | 13-15 % of a tick |
  | a1200f1 (fast) | 0.33-0.36 % | 1.70-1.72 % / 1.71 % | 1.52-1.67 % | 15 % |
  | a1200_060 (fast) | 0.19-0.21 % | 0.78-0.81 % / 0.68 % | 0.71-0.86 % | 7 % |

  r/s against OFF on the demo (the game's recorded inputs: the same pass under every mode, OFF repeated within 0.14 %
  between passes): a1200 TICK -0.4 / -0.7 %, SOUND -1.1 / -1.0 %, STORM -1.0 / -1.1 %, burn 5 / 10 / 20: -3.6 /
  -6.1 / -17.2 % (0.5 % of r/s per 1 % of the CPU up to 10 %); a1200f1 SOUND -0.3 / -0.4 %; a1200_060 SOUND 0 /
  -0.2 %. The scripted games' r/s cannot resolve 1.5 % (deferred 156): a1200 1P SOUND -7.3 +- 2.2 %, 2P -3.6 +-
  5.5 %; their burn slope 0.9-1.3 % of r/s per 1 % of the CPU (fuller scenes than the demo's). TICK alone in the 1P
  game -6.6 +- 2.3 % (deferred 157: not on the demo).
- **A11** (a1200_060, the share of renders done within 2 frames, paired by K against OFF): SOUND 1P +0.9 +- 2.4
  points, 2P -0.6 +- 0.8; STORM 2P -1.4 +- 0.8: no fall resolved (3 and 4+ frame renders 7-11 % in 1P, 6-8 % in 2P
  under every mode). On the demo the 060's r/s is unchanged by SOUND in one pass, -0.2 % in the other.
- **Item 147 against Q3** (1.5 % of the CPU for all sound): OVER on the chip build (2.3-2.9 %, about 1.9 x) and on
  a1200f1 (1.7 %), within on the 68060 (0.7-0.8 %); in r/s the demo loses 1.0 % on the chip build (within 1.5 % of
  r/s), the games EST. 2.5-3.8 % from their slope. **The author (2026-12-06): accepted until the hardware round**
  (13.4 step 4); deferred 147 stays open.
- **A2** (the lead's background script in the scratch copy ts5): green on HEAD's products on a1200, a1200f1,
  a1200f, a1200_060 (build/perf/m5b/s5l/acc/summary.txt); it stands for the end state (the products byte-identical).
- **The round's disks** (build/m5/hw/, sha1.txt): 1_M5_fast_s1 (3923f2c7), 2_M5_meas_fast (cd8f64dc), 3_M4_chip
  (3ac01fac, item 145's disk), 4_M5_meas_chip (1f5308cc), 5_M5_chip_s1 (e9dc2807); the run sheet
  build/m5/hw/runsheet.md (steps 1-5, about 2 h, one board removal, and the board stays out: no step 6, the author;
  the fill-in sheet m5h.txt, 47 lines; count.py).
  The measuring steps use the demo record (hands-free, the same each pass) and 2-minute 1P / 2P games. The drive's
  read speed is not built (deferred 159). Ready, not run. The sheet's measuring procedure proved by key presses on
  disks 4 (a1200) and 2 (a1200_060) (s5p4): the power-on defaults (SOUND, 0); the hands-free demo record (the attract
  1,500 frames after the last press, the mode kept, `DEMO 37.43 0.00 0.00 O 0 3558` = memory); an up / down press
  keeps FIGURES; a fire later than about 8.9 s after the demo's close cuts the next pass and replaces the record
  (deferred 158; the sheet says so).
- **Cost** (MEASURED, guard logs, me.py): agents s5m1 7.65M, s5p1 2.08, s5m2 9.68 (stopped by the guard), s5m2b
  3.78, s5p2 2.06, s5m3 9.26, s5p3 2.94, s5p4 3.33: 40.8M; the lead about 21M; in all about 62M; the session
  estimate 40-70M.

### 18.9 The hardware round 2026-12-06a and session 5h (2026-12-07)

- **The round** (rec/hw/2026-12-06a: m5h.txt, 19 FIGURES photos, films M1-M3; the lead's reading
  build/m5/hw6a/results.md, figures.py, films.sh): steps 1-5, the board out since step 3. Sheet (count.py): 41 ok,
  6 no (L2, L4, L7, S1-S3).
- **Item 147 on hardware** (disk 4, stock a1200, effects alone, the demo record; READ from the photos):

  | stock a1200, demo | OFF | TICK | SOUND | STORM | B5 | B10 | B20 |
  |---|---|---|---|---|---|---|---|
  | HW r/s (vs OFF) | 32.81 | -2.2 % | -3.1 % | -3.6 % | -14.0 % | -15.5 % | -22.9 % |
  | PUAE r/s (vs OFF) | 37.61 | -0.5 % | -1.0 % | -1.1 % | -3.6 % | -6.1 % | -17.2 % |
  | HW tick mean % / worst % of a tick | - | 0.71 / 1.6 | 2.34 / 7.4 | 2.58 / 11.4 | 7.67 | 12.67 | 22.70 |

  The tick's share equals PUAE's (demo 2.34 against 2.27 %; games 2.82 / 2.83 against 2.81-2.91 %; worst in the
  games 17.5 / 18.9 % of a tick): OVER Q3 about 1.6-1.9 x, CONFIRMED. Its r/s cost is 3 x PUAE's (the real machine
  is closer to CPU-bound: OFF 32.8 against 37.6 r/s); one pass per condition. EST. in a 2P game at 6-9 r/s: 0.2-0.3
  r/s lost. TF1260 (disk 2): 0.83 % demo, 0.94 / 0.96 % games; r/s 42.96 -> 43.02: within Q3. The hand-played games
  resolve nothing (stock 1P 9.4-10.6, 2P 8.3-9.2 r/s).
- **The author's decisions** (2026-12-07): item 147: "Accept the stock cost: everything will be established on the
  decisive round, whether we can still hope for a stock A1200 as the basic requirement." (deferred 147 CLOSED:
  accepted.) L2: "Yes: keep playing the menu tune on BACK". FILTER: "sorry, I meant I liked L11 with the filter OFF
  (power LED dimmed)": the default (OFF) stays. "go ahead with the L7 fix and the L4 measurement".
- **L7 (BUG, fixed):** after P, P the music was one held note (a "buzz"). Cause: snd_tick counts SB_TICKS before
  snd_pause holds the tick; the song tick SB_TICKS - S ran on during the pause and snd_lines plays a line only when
  PX_LDUE EQUALS it, so every line fell behind until MP_T wrapped (about 11 min). REPRODUCED by s5h1 on
  build/m5/s1/fast.adf (a1200f1): after a 2 s or 5 s pause no note-log row (reference: 275-276 rows, 138-139 key-ons
  in the next 1000 ticks). FIX src/hal/snd.s snd_pause: `addq.l #1,SND_NLOG+4` (6 b: S follows the held tick; the
  other SB_TICKS readers are wall clocks). PROVED (PUAE, build/m5/s5h/fast.adf, pauses 1 / 5 / 30 s, a1200f1 and
  a1200_060): the key-ons equal the reference at the same song ticks; P+Esc silent then the attract; MUSIC OFF pause
  ok. s4p2's pause proof (2 s, by amplitude) missed it: a held note sounds. The stock build (effects alone) was not
  affected audibly.
- **L2 (done):** the SOUND TEST page's Button 2 no longer sends $00 (src/hal/hal.s; the page has no BACK row; Esc
  unchanged: $00). PROVED: $14 and a $17 started in the test go on after Button 2. Open: leaving OPTIONS for the
  menu still stops a song started in the test (the game sends $00 then $14, as before): deferred 162.
- **L4 (no gap, as the arcade):** $17 always cuts $04 (4.91 s). s5h2, MEASURED, $04 -> $17 at a 1P start: arcade
  (MAME 59.85 Hz) no input 219 frames = 3.659 s, fire on the map 47 frames = 0.792 s (fire skips the map: $17 43-47
  frames after the press); port (PUAE 50 Hz) a1200f1 222 / 48, a1200_060 220 / 48, a1200 220 / 48 frames. Equal in
  game frames on every model; 1.2 x longer in seconds ($04 plays about 90 % before the cut). Section 1's "not
  measured" corrected. No fix (proposal).
- **S1-S3: the run sheet's error, not the build's.** The chip build is effects alone by the design (18 "The stock
  build: effects alone"); step 5 promised "the same tunes, a little duller". Corrected step 5 in
  build/m5/hw/runsheet.md: the effects by ear against step 1 (5,500 / 4,250 Hz), no music: deferred 161.
- **M1-M3** (item 145, stock, disk 3): ok, also by film (every frame scored against its neighbours' median: the only
  bursts are the results -> map cut; no tester frame).
- **Still to check on hardware:** L7 and L2 by ear (need the music: the fast build on the TF1260, out until the
  stock optimisations are done: deferred 160, batched); S1-S3 by ear on the stock machine, any time (deferred 161).
- **Products** (build/m5/s5h): chip d016efc9, fast 9e8b5778, fast_diag 8b23ca3c; free chip 11452 (-4), fast 9552,
  fast_diag 9464; m2map 25 regions; playable free chip 16304 / fast 14464.
- **A2** (build/perf/m5b/s5hl/acc/summary.txt, MEASURED): scen_sha ok (26 ADFs); flow, keymap, opts, redef, inmap ok
  on a1200, a1200f1, a1200f, a1200_060 (20 ok, 0 FAIL); opts on the old set builds 4 ok and on the build/m5/s5h set
  builds 4 ok.
- **Cleanup** (the author: "clean up the excess files in ./build"): build/accept 41 GB; 69 unreferenced runs lost
  their subfolders (about 26.8 GB), their verdict files kept; lists build/clean7/{plan,done}.txt.
- **Cost** (MEASURED, guard logs): s5h1 4.02M (54 requests), s5h2 1.93M (37 requests).

### 18.10 B8, M5's close (session 6, 2026-12-07)

The report: [m5.md](m5.md). B8 verifies and documents; it changed nothing in src/ or tools/build/.
- **The rebuild** (the lead's build/perf/m5b/b8l/run.sh; summary b8l/acc/summary.txt; MEASURED): a scratch copy of
  HEAD 09d9ace; the sets rebuilt from the ROMs (s1_fast.{bin,p0,p1,p2}, s1_stock_fx.{bin,p0}) byte-identical to
  build/m5/s1/sets; the products byte-identical to build/m5/s5h (chip d016efc9, fast 9e8b5778, fast_diag 8b23ca3c;
  resident free chip 11452, fast 9552, fast_diag 9464).
- **A1:** scen_sha ok (26 ADFs); m2map --check ok, 25 regions; playable free chip 16304 / fast 14464. m2phases /
  m2accept not re-run: the scenario builds are unchanged since the baseline (2026-12-02). **A2:** flow, keymap, opts,
  redef, inmap ok on a1200, a1200f1, a1200f, a1200_060 (20 ok, 0 FAIL); opts on the rebuilt set builds ok on the four.
- **The verification** (deferred independent verifications, M5's batch): the inventory b8i1 / b8i2
  (build/perf/m5b/b8i1/inv.tsv: A3-A11, K1-K13, kind RERUN / READ / GAP / HW, each with its note's own command and
  figure); the re-runs as background chains (rr_chain.sh, rr_kchain.sh: about 100 PUAE-minutes); the judge b8j1 /
  b8j2 (b8j1_note.md's table). EQUAL: A3 (0 diffs, 2 / 2), A4 (cmpplay ok, 4 songs), A7b, A8b's states and log,
  K1, K8's ranges, K11's first row. HOLDS (rules hold, ticks moved with the boot): A5, A6, A8a; A7d within noise; A9
  1P within noise. DIFFERS by intended changes: A5b (L2, 153), A7c (149), A6's first $56 on AUD3. K12 differs in size
  only. NOT SHOWN: A7a e4 (harness timing), A6's one-tick tie, A5's and A8b's WAV clauses, A9 2P (path noise), A11's
  2-frame share (the summary prints r/s; STORM 2P -1.44 +- 0.80 r/s), K10 / K13's latch watch: deferred 165.
- **The static check** (b8v1, b8v2: fresh verifiers given the claims and the code): CONFIRMED A6 (qualified: a
  repeated effect retriggers only when both effect channels are busy; with one free it starts a second copy there,
  snd.s:696-723; 13.2's A6 line corrected), A7, A8, L7's fix, K2, K5, K6, K13, K3 / K4 (the route-map routine's
  identity not read). Open: SND_MEAS's TICK / OFF modes let the song tick jump (the measuring build only: 158).
- **The triage** (the lead's; deferred.md): CLOSED 148, 149, 152, 153, 154, 156, 157, 158; CARRIED TO M6 150, 151,
  155, 159; FOR THE AUTHOR 162 (proposal: accept); open on hardware 160, 161. New: 163 (snd.s:557's "IPL 4"
  comment), 164 (emu.py --dump saves chip RAM only: K8's fast-RAM evidence), 165 (B8's NOT SHOWN clauses), 166 (A6's
  wording, done here).
- **The sets' table for M6** (b8s1): m5.md 4.
- **Cost** (MEASURED, guard logs): b8i1 3.41M, b8i2 0.80, b8v1 3.43, b8v2 0.51, b8s1 1.54, b8j1 1.88; b8j2 and
  b8d1: their guard logs; the lead: me.py.
