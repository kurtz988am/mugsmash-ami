# Milestone 4 design: input, menus and options on the A1200

Status (2026-12-02): **proposal, with the author's decisions of the same day in section 19**
(where it differs from sections 0-18, section 19 holds); nothing here is implemented. M4
gives the playable build its inputs (two joysticks, the keyboard), a menu and an options
screen. This document is built from the working notes of phase A: nine fact notes (m4f1_note,
m4f2_note, m4p_note, m4p_note2, m4h_note, m4h_note2, m4x_note, m4r_note, m4r_note2) and the
design agent's three (m4d_note, m4d_note2, m4d_note3), all under build/perf/m4a/, untracked.
It holds no ROM content: only addresses, sizes, counts and the names of registers, bits and
variables.

**How to read the numbers.**
- "m4f1 4" = section 4 of the m4f1 notes (the numbering runs through a note's files); "(9.2)"
  = section 9.2 here. Numbers are quoted from the notes, not re-derived, with their labels.
- READ = read in the source or the listing; MEASURED = measured on the emulated A1200 or
  taken from a build report; MAME = a run of the arcade game in MAME; HRM = hardware
  knowledge from memory, NOT checked against the manual; EST. = an estimate; (design) = the
  design agent's own figure or rule; (proposal) and "proposed (D4)" = not decided.
- "= 0" / "= 1" = the value of M3_DEBUGPAL (section 14); b = bytes; frames = PAL vblanks.
- $00xxxx = the game's ROM; A5+$xxx, or short "$1A4", = a word of the game's work RAM;
  status +$xx = an offset in the HAL's status block ($1FF000).

## 0. Summary

**M4 is closed (2026-12-05): what was built and proved, against this design: [m4.md](m4.md).**

**What M4 delivers (proposed).**
- Two joysticks and the keyboard for two players; one-, two- and three-button schemes.
- A menu on the game's own start screen and an options screen, both in the game's own font.
- No coins: N shared credits; Lives and Difficulty as options; nothing is saved before M6.
- The game's colours in the playable build.
- The play test extended: both ports, keys, and the screens before the game's start judged.
- Cost: EST. 3,234-5,158 resident bytes (section 12.3; m4d 5) of the 24,840 / 22,944 b free
  on chip / fast (section 6.3; m4p 3, MEASURED); no new chip RAM region.

**Proposed decisions (none is decided).**
- D1 Leaving attract: on a press hal_inputs writes the credit word; no patched site (9.2).
- D2 The menu lives on the game's start screen, through one inserted call (9.3).
- D3 Credits: N shared ones (1-9, default 3), written by the HAL; no coin is pulsed (10.1).
- D4 Two joysticks of three buttons; a press of a player who is out is his Start (8.1, 8.2).
- D5 Keyboard: a level-2 handler, two key sets for two players, a redefine screen (8.3-8.5).
- D6 One-, two- and three-button schemes: translations in hal_inputs, chosen per player (8.6).
- D7 The CD32 pad's protocol is not in M4's steps (8.7).
- D8 Drawing: way A, the game's own text routine, over the start screen's picture (11.1).
- D9 The arcade's settings: Lives and Difficulty become options; the rest: fixed or dropped (10.2).
- D10 Settings: one block at a fixed chip address, built-in defaults, no saving (12.1, 12.2).
- D11 Colours: the playable job is built at = 0 from S2 on; the source default stays 1 (14).
- D12 Tests and builds: m2play grows in S2; M4's code only in the playable build (13, 12.4).
- Steps S1-S9 (section 15): S1 open facts confirmed; S2 the play test; S3 joysticks; S4 the
  keyboard; S5 flow and menu; S6 options screen; S7 redefining keys; S8 the real A1200; S9
  closing. Agents: EST. (design) 13.7-28.4M tokens; the lead's share comes on top (15).
- Questions for the author: section 16 (Q1 what the menu's Start leads to, Q2 credits, Q3
  after a game over, Q4 button schemes, Q5 keys, Q6 a mouse in port 1, Q7 controllers and
  the CD32 pad, Q8 saving, Q9 the look of the options screen).

## 1. The arcade game's inputs

Notation of part I: $00xxxx = an address in the game's code; A5+$xxx = a word of its work RAM
(a byte or long where said); p = player 0 / 1; (-) = never executed in the listing's runs.

### 1.1 The four input words (m4f1 1)
Every bit is active low: 0 = pressed, or DIP "On"; (d) = MAME's default. DIP rows: MAME
(`-listxml`, 0.289). Player, start and coin bits: the repo's (m1_scenario.py:34-39), agreeing
with the two readers (READ). Bits not listed: no MAME field, and the game tests none (READ).

| Word | Bits | MAME name and values |
|---|---|---|
| IN0 $180000 | 0-3; 4-6; 7 | P1 Right, Left, Up, Down; P1 Button 1, 2, 3; 1 Player Start |
| | 8; 9 | Coin 1; Coin 2 |
| | 12; 13 | DIP "Color Test"; DIP "Draw SF.": each Off = 1 (d), On = 0 |
| IN1 $180002 | 0-3; 4-6; 7 | P2 Right, Left, Up, Down; P2 Button 1, 2, 3; 2 Players Start |
| | 8 | DIP "Service Mode": Off = 1 (d), On = 0. A DIP, not a button (`service="no"`) |
| | 9-11 | DIP "Coinage", field 0-7: the values are in 2.1 |
| | 12; 13 | DIP "Allow Continue": Yes = 0 (d), No = 1; DIP "Sound Test": Off = 1 (d), On = 0 |
| IN2 $180004 | 8; 11 | DIP "Demo Sounds": On = 0 (d), Off = 1; DIP "Unused SW 2-4": Off = 1 (d) |
| | 9-10 | DIP "Lives", field 0-3: "1", "2" (d), "3", "4" |
| | 12-13 | DIP "Difficulty", field 0-3: "Very Easy", "Easy" (d), "Hard", "Very Hard" |
| IN3 $180006 | 8; 9 | DIP "Draw Objects"; DIP "Freeze": each Off = 1 (d), On = 0 |

### 1.2 The readers (m4f1 2, READ, unless said)
- **Player inputs: $00466A, in the main loop, not in the vblank** (main $000274, once per
  pass; also the continue state and the test mode). It inverts IN0 and IN1 and stores bits 0-7
  of each as 16 level words, 0 or 1 (1 = down): P1's at A5+$1774 + 4n, P2's at A5+$1776 + 4n,
  n = 0-7 in the bit order of 1.1 (Button 1 = A5+$1784 / $1786, Start = A5+$1790 / $1792).
  The game's logic consumes only these words: no raw copy, no held / new split.
- **The gate bytes.** Main skips the reader while byte A5+$1D8, A5+$1D9 or A5+$183D is
  non-zero ($00025C-$000270); the words then hold what scripted code wrote (the attract demo
  $01D80C and four more writers; $01E014 clears all 16).
- Consumers: the fight code ($006092 P1; $00791E, $007FE0 P2); main for the Start words (15
  sites each); and the continue state, the name entry, the test mode and the between-stage
  sequences, some through a computed Button 1 access (A5+$1784+2p) that an operand search
  misses (m4f2 3, READ: an addition to m4f1 2).
- **Coins: $0048F6, every vblank** (3.1). **DIPs: $004716**, called by the boot routine
  $004E2A and the test viewers only (2.2).
- **Live reads of the IN words:** the vblank body spins while IN3 bit 9 (Freeze) is 0
  ($004D7C); $002D18 (14 sites in main), a screen-change countdown, halves its count (byte
  A5+$1D4, from 50) while any of the 6 buttons is down.

### 1.3 What this means for a port (m4f1 6, READ)
- Player inputs can be fed at two places: the IN words (what the port does today: 6.1), or the
  16 level words, which main rewrites on every pass unless a gate byte is set.
- Start is tested as a level (4.2, 4.3): a button still down from an earlier screen acts at
  once (m4f2 6b, READ). Coins, Freeze and the 6 buttons of $002D18 bypass the level words.
- DIP bits changed in the IN words after boot have no effect, Freeze excepted (2.2).

## 2. The DIP switches

### 2.1 Switch, variable, consumers, effect (m4f1 3, READ)

| DIP | Variable (word A5+) | Read by, when |
|---|---|---|
| Coinage | $17CC, $17CE | $0048F6 every vblank (the ratio); main $0001F0 once at boot (3.3) |
| Lives | $17D0 = 1-4 | $001C6C in $001ABA: at every start, join and continue |
| Difficulty | $17DA = 0-3; $17E4 = $17DA + 3 | $0061F4 (P1), $007A80 (P2, (-)): at every hit |
| Allow Continue | $17D2 (0 = yes) | $0193F4 in $019150: each time a player is out of lives |
| Demo Sounds | $17D6 (0 = on) | main $00031E: every pass of scene 0 without a credit |
| Service Mode | $17DE (raw bit) | $004E2A only, once at boot (section 5) |
| Sound Test, Color Test | $17E0, $17E2 | the test mode only |
| Draw SF., Draw Objects | $17D8 (raw + 1), $17DC | the test mode only |
| Freeze | $17D4, never read | no consumer; IN3 bit 9 is read live in the vblank body (1.2) |
| Unused SW 2-4 | none | nothing (a switch state on the test screen) |

- Coinage: A5+$17CC = coins per credit, A5+$17CE = credits per coin. Field 0-3: 1 and field + 1
  ("1 Coin/1 Credit" (d), "1 Coin/2, 3, 4 Credits"); 4-6: field - 2 and 1 ("2, 3, 4 Coins/1
  Credit"); 7 "Free Play": 5 and 1 (names: m4f1 1, MAME).
- Difficulty: the game reads A5+$17E4 (3-6); A5+$17DA is used by the test screen only.

### 2.2 Read once at boot
- $004E2A is called once ($0001D6), before the main loop; no indexed or absolute access to the
  DIP variables exists (m4f1 3, READ). READ, confirmed by MAME (m4x F1.1): five DIPs changed
  at frame 281 leave the variables, the coin ratio and the lives of the next start unchanged.
- **A change after boot has no effect: the variable must be written.** A5+$17D0 := 4, then a
  start, gives 4 lives (m4x F1.1, MAME). Each of these is read at its use (m4f1 6, READ):
  lives A5+$17D0; difficulty A5+$17E4 = 3-6 (not A5+$17DA); continue A5+$17D2; demo sound
  A5+$17D6; the coin ratio A5+$17CC, A5+$17CE.
- The exception is Freeze, read live in every vblank (1.2; not run: m4x 3). The game's own
  re-read is $004E2A with Service off (m4f1 6, READ).

### 2.3 What each setting does in play, as far as confirmed
- **Lives:** A5+$17D0 is copied to the lives word A5+$1724+2p at every start, join and
  continue (m4f1 3, READ, confirmed by MAME: m4x F1.1, F2.3, F2.4).
- **Difficulty = damage taken:** at every hit A5+$17E4, shifted left by a per-hit count
  (doubled on one path), is subtracted from the player's energy (A5+$848 P1, A5+$84A P2; it
  starts at $C0) (m4f1 3, READ; the energy word was EST. there and is confirmed by MAME).
  P1's first two hits take 4 and 8 with A5+$17E4 = 4 ("Easy"), 6 and 12 with 6 (m4x F1.5,
  MAME). P2 was run at "Easy" only, and its read $007A80 is (-).
- **Allow Continue:** off (A5+$17D2 := 1, written in play): the last life gives no countdown
  and the game over one frame later (m4x F1.6a, MAME). On: 4.4.
- **Demo Sounds:** off: in scene 0 without a credit the sound-latch pointer (long A5+$16C) is
  a work-RAM address (mute); it is $140002 again once a credit exists (m4f1 3, READ, confirmed
  by MAME: m4x 1 "Extra").
- **Coinage:** "1 Coin/2 Credits" at boot: a coin gives 2 credits (m4x F1.1, MAME); the other
  ratios were read, not run. "Free Play": 3.3.

## 3. Coins and credits

### 3.1 The coin path (m4f1 4, READ, confirmed by MAME: m4x F1.4)
- $0048F6, every vblank: per slot a shift register (A5+$176C Coin 1, A5+$176E Coin 2), cleared
  while released; the 2nd down vblank in a row counts one coin and a longer hold adds nothing.
  Both slots share the partial-coin counter A5+$1770: when it equals A5+$17CC it is cleared
  and A5+$17CE is added to the credits.

### 3.2 The credit word (m4f1 4, READ)
- **A5+$1A4: one word shared by both players**, capped at 99 by main on every pass ($00027A).
- **Spent at one site**, $001C60 in $001ABA(p): 1 credit for a start, a join or a continue.
  $001ABA(p) returns at once without a credit ($001AE6) and acts only when the player's state
  A5+$588+2p is 0 (a new game if the active mask A5+$1A8 is 0, else a join) or 4 (a continue).
  Confirmed by MAME (m4x F1.2, F2.2, F2.3, F2.4).
- Shown by $003FF8 (main, every pass; it redraws when A5+$1A4 differs from A5+$1A6) and by
  $0024FA at each stage load.

### 3.3 Free Play is not a mode (m4f1 4, READ, confirmed by MAME: m4x F1.3)
- Its only effect: at boot, outside the loop, A5+$17CC = 5 makes main set A5+$1A4 = 99
  ($0001F0). Starts, joins and continues cost 1 as usual; nothing refills (MAME: 98 after a
  start, still 98 at frame 6,000); with a credit always there, attract never shows.
- Today's `freeplay` preset (6.1) is therefore 99 credits at boot, not unlimited play.

### 3.4 Writing the credit word (MAME)
- In attract: A5+$1A4 := 3 gives the start screen 4 frames later, with no coin pulse (m4x
  F1.2); in the demo state 4 or 5 frames later, by the two ways of 4.1 (m4x F2.1).
- In play a written credit alone changes nothing; with a Start down it is a join (m4x F2.3)
  or, in the countdown, a continue (m4x F2.4). Left at game over it leads to the start screen
  instead of attract (m4x F2.6). Two players need 2 credits (4.2).

## 4. The flow from attract to game over

Main holds the scene in register D6 (0 attract, 1 start screen, $10 on the stages, $100 the
ending) and the stage phase in D5; neither can be written from outside main (m4f2 6, READ).

### 4.1 Attract and the demo (m4f2 1, READ, unless said)
- Scene 0, main $0002FC on every pass: a credit ($000302) gives D6 = 1; else one call of
  $001C8A, a state machine on A5+$1B0 (0 reset and load; 4 the ranking screen; $E the demo
  $01D80C). One cycle = 5,463 frames (m4x base, MAME).
- **No input is polled, and only a credit ends it** (a coin, or a write of A5+$1A4): at
  $000302 or at the demo's own test $01D9D8. READ, confirmed by MAME (m4x F2.1).
- The demo: m4f2 1 reads a blocking loop with its own vblank wait, the 16 input words being
  the script's. **m4x differs and holds (m4x 2.1, MAME):** in state $E the PC stays in main for
  200 frames and in $003B10-$003B14 for 44, and only then in the demo's loop. A credit in
  those 244 frames ends the state through main, later through the demo's own test.
- Hook sites (m4f2 6a, READ): the loop top $000200; the input call $000274; scene 0's head
  $0002FC-$000302, the one place where D6 = 0 is known; the demo's per-frame site
  $01D9D2-$01D9D8, which alone misses those 244 frames (m4x 2.1). A5+$1B0 = 0 restarts
  attract from its first state (READ; no run wrote it).

### 4.2 The start screen (scene 1; m4f2 2, READ, unless said)
- Pass 1 draws it ($0020D6); later passes test the two Start words as levels ($000360,
  $000368). **No timeout, no credit test, no other input:** it waits for a Start for ever
  (MAME: nothing changes in 93 s; 5 minutes were not run: m4x F2.2).
- **THERE IS NO CHARACTER-SELECT SCREEN** (m4f2 3, READ): player p is actor slot p; the only
  choice is which Start is pressed. What earlier documents call "character select"
  (full2-coverage.md:88, 101) is this start screen.
- A start ($000370) copies both Start words to the request bytes A5+$1D6 / A5+$1D7 and sets
  D6 = $10: one or two players = the Starts down in that one pass (P2 alone is possible). The
  cost follows in stage 1's title card (phase $10): $002D18 turns each request byte into
  $001ABA(p), 1 credit each, 3 frames after the Start (m4x 2.5, MAME). With 1 credit and both
  Starts P1 plays alone; P2 is dropped without a sign (confirmed by MAME: m4x F2.2).
- The title card counts byte A5+$1D4 from 50, 1 per blink tick (every 4 vblanks: EST. 3.3 s),
  halved per tick while a button is down (1.2); then the stage load and phase $20 = play (m4f2 3).

### 4.3 Joining during play (m4f2 3, READ, confirmed by MAME: m4x F2.3)
- Main, phase $20 (play) of each stage scene, every pass while $019692 returns 0: Start word p
  leads to $001ABA(p) (14 pairs of sites): a level test with no edge; a held Start takes no
  second credit (MAME). Not polled in the other phases (0, $10, $40, $50) nor in the ending.
- A join: score A5+$171C+2p = 0; the player appears at x = $68 + scroll, y = $E0; state 1,
  energy $C0; bit p set in A5+$1A8 (players in the game) and A5+$1AA (players with lives).
  MAME ran stage 1's site only; the join branch is (-) in the listing.

### 4.4 Losing the last life: the continue (m4f2 4, READ, unless said)
- $019150 runs on every pass of phase $20 for both players. State A5+$588+2p: 0 out, 1 playing,
  2 life lost, 3 the score check of 4.5, 4 countdown, 5 name entry. Each player's state runs
  alone: the other plays on, with no pause.
- No life left: state 4 with the countdown word A5+$1714+2p = 10 (state 3 if continues are
  off: 2.3). MAME (m4x F2.4, 2.2): 10 shows for one frame, then 9 steps of 100 frames: 901
  frames (15.0 s) to state 3; 1 step per 25 frames with Button 1 held (READ: any of the
  player's 3 buttons).
- The continue = the join test of 4.3 in state 4: 1 credit, respawn, lives = A5+$17D0, the
  score kept; without a credit a prompt blinks ((-)) and the count goes on. Confirmed by MAME
  (m4x F2.4: a credit written during the count, then Start).

### 4.5 Game over (m4f2 4, READ, unless said)
- State 3: a ranking score gives state 5 (4.6); else state 0 and bit p of A5+$1A8 cleared.
  A5+$1A8 = 0 after $019150: main clears D6 (16 sites, all (-)); the next pass is scene 0.
- Without a credit: attract from its first state (m4x F2.4, MAME). With a credit left: the
  start screen 4 frames later (m4x F2.6, MAME).
- The ending (scene $100, (-)): the players left get state 3 (name entry); then screens and
  the staff roll $003E30, which either Start word skips.
- Sites for a return (m4f2 6d, READ): the 16 sites and the ending's $0019F8; or $0002FC with
  D6 = 0 (D6 alone does not tell a game over from a running attract); or, with no code,
  A5+$1A8 going from non-zero to 0, which comes after the countdown and the name entry.

### 4.6 Name entry and the score table (m4f2 5, READ, all (-); MAME: m4x F2.5, 2.3)
- Player state 5, inside the stage or the ending, drawn while the game goes on. Left and Right
  step the cursor A5+$AC+2p through 0-$1C (wraps); Button 1 enters: $1B = back one, $1C = end,
  else the character (8 positions; the last ends the entry). No other input is read.
- Time limit: word A5+$400+2p from 50, 1 less every 32 vblanks: EST. 26.7 s; MAME: 1,594
  frames (26.6 s) with no input.
- MAME (score set by a write): Left, Right and Button 1 on "end" act as read; Button 1 on $1B
  changed nothing. A delay byte A5+$AA+p is 3 after every 32-frame pulse and accepted input
  and loses 1 per 4 frames: EST. inputs are ignored while it is non-zero.
- **The table lives in work RAM only**: 7 scores (words A5+$1C4-$1D0), 7 names of 9 bytes from
  A5+$C6; initial values from the ROM's data image at reset; MAME's driver has no NVRAM (MAME).

### 4.7 Read by shape only, or open (m4f2 open; m4x 3)
- Never run: the ending and staff roll; the between-stage sequences' inputs; the 13 later join
  sites; a join in the pass where $019692 ends a stage; P2's countdown, continue and name
  entry; Buttons 2 and 3 in the countdown; a character entry and the cursor's wrap; a
  continue with a score earned in play (m4x 2.4).
- Not read: what $0020D6 and $002166 draw; $003E30, $0058CA, $0059C6 in detail (m4f1, m4f2).

## 5. The test mode and the arcade's settings screen

- **Entered only when the Service Mode DIP is On at boot** (m4f1 5, READ, confirmed by MAME:
  m4x F1.6b): $004E2A reads A5+$17DE once. On: a loop $004E6C-$0058BE with no vblank wait,
  which re-reads DIPs and inputs on each pass until the switch is Off; then boot goes on.
  After boot nothing reads the switch (MAME: On from frame 600 to 900 has no effect).
- What it shows (m4f1 5, READ): the 16 switch states in two columns; the coinage as two
  numbers (a text for Free Play); the lives; the difficulty's name; an input test (8 inputs
  per player and 2 coins, highlighted while down).
- Four more DIPs choose sub-screens: Sound Test (P1 directions choose a code, P1 Start writes
  it to the sound latch $140002); Color Test (one palette entry steps through 4 ramps); Draw
  SF. ($0059C6, a tilemap viewer); Draw Objects ($0058CA, a sprite viewer).
- Drawn as sprites through $004170 (text) and $0042F6 (numbers), frame and palettes by
  $005AF8; only the tilemap viewer uses the tilemaps. The four sub-screens never ran: not in
  the taps (read by shape only: m4f1 5) and not in MAME (m4x 3).

## 6. The port today

### 6.1 What hal_inputs reads (m4p 1, READ src/hal/hal.s:1397-1443)
- It writes the four IN words at $180000-$180007 and copies them to the status block (+$84,
  +$88): once before the game's reset entry, then before every vblank body, at level 3.
- From hardware, port 2 only: JOY1DAT gives P1 Right, Left, Up, Down; CIA-A PRA bit 7 gives P1
  Button 1; POTINP bit 14 (pin 9) gives 1 Player Start. Not read: JOY0DAT, port 1's fire,
  POTINP bits 8, 10, 12, the keyboard.
- From the build-time preset, fixed in the image: P1 Button 2 and 3, both coins and all of
  IN1-IN3 (P2, 2 Players Start, every DIP). Presets (m2.py --dips), words IN0-IN3: `freeplay`
  (the default) $FFFF, $EFFF, $DAFF, $FFFF; `default` $FFFF, $E1FF, $DAFF, $FFFF: they differ
  in Coinage only; Service Mode and Freeze are off; the other DIPs are MAME's defaults.
- Scenario builds (HAS_SCENARIO = 1) replay a table and have the hardware block assembled out.

### 6.2 Interrupts and CIA use (m4p 2, READ)
- The OS is dead after boot; the HAL owns the vectors: level 1 = soft interrupt, level 3 =
  vertical blank, level 6 = the renderer's CIA-B handler. Levels 2, 4, 5, 7 go to hal_unexp,
  which counts at status +$5C: m2play fails a run on any such count. PORTS (level 2) is not
  enabled in INTENA.
- Free on CIA-A: timers A and B, the TOD, the serial register and CRA (the keyboard's port);
  only PRA bit 7 is read today, the ICR mask is all off, and a read of ICR (it clears all
  CIA-A flags) has no other user. With no OS the HAL must read the keyboard from CIA-A itself.
- Free on CIA-B: timer B and the TOD; timer A is the renderer's overlap deadline, and a second
  source must be dispatched inside its level-6 handler.
- The vertical-blank handler runs wholly at level 3: a level-2 handler waits for it, and a
  poll in hal_inputs runs exactly once per vblank body.

### 6.3 The room (m4p 3)
- Chip RAM: the map's 25 regions tile all 2 MB; none is unassigned (MEASURED, m2map.py
  --check). The HAL region is $100800-$10FFFF, 63,488 b, between the PALETTE page and store
  region S2 (42 b free); the build fails when the resident part passes its end (m2.py:1029).
- The playable build (MEASURED: the build reports of 2026-12-01):

| Profile | M3_DEBUGPAL | Resident b | Free b | Resident end |
|---|---|---|---|---|
| chip | 1 | 36,320 | 27,168 | $1095E0 |
| chip | 0 | 38,648 | 24,840 | $109EF8 |
| fast | 1 | 39,704 | 23,784 | $10A318 |
| fast | 0 | 40,544 | 22,944 | $10A660 |

- **Correction: the 6,572 b figure is not the playable build's.** It is the free room of the
  timing-replay build of m1_stage1 (chip, M3_DEBUGPAL = 0; trace build 6,288 b; fast 4,628
  and 4,300 b), which keeps an input table (14,460 b) and replay tables (3,764 b) in the HAL
  region: 18,224 b that the playable build does not carry (its table: 24 b) (MEASURED).
- What limits the measurement builds: resident code above about 4.3 KB breaks them if it is
  assembled into them too (the joystick block is not: HAS_SCENARIO). The benchmark disk has
  its own budget: chip 1,208 b free at 1, no assembly at 0 without BN_NOIK; fast 3,032 and
  2,008 b.
- Also: the fast profile's relocation table takes about 39 more absolute address fields
  (EST.); the disk has 255,528 b free, but there is no loader after boot; the INPUT page
  $180008-$180FFF (4,088 b, chip RAM, the HAL's) is empty (READ: the map; writes not checked).

### 6.4 M3_DEBUGPAL: what depends on its default (m4p 4, READ)
- The default is 1 (m2api.i:508-509): the M2 debug palette. 0 = the game's colours; it forces
  M3_ALLOC = 1 and costs 2,328 b resident on chip, 840 b on fast (6.3).
- On the default depend: every pen-mode check (check_frame's default mode; m2play.py,
  m2playx.py, m2run.py, m2test.py); m2accept.py's pen run; the byte identity of default builds
  with baseline B1 and m2accept's expected ADFs; bench.py's build id and the chip bench, which
  does not assemble at 0; m2phases.py's builds. The documents that state it: docs/m2.md,
  m2-reference.md, STATUS.md, m3-design.md, bench.md, deferred.md item 96 (lines: m4p 4).

### 6.5 The test tools today (m4p 5, 6, READ; no run)
- m2play.py runs the playable ADF on PUAE for 15,000 frames with one scripted joystick: idle,
  then the second button (1 Player Start) until a player is in the game, then a walk and
  punch pattern. It checks the sprite store, a screenshot against the renderer's export every
  250 frames, and at the end the crash word, unexpected interrupts and "the game started".
- **Before the game's start nothing is judged** (deferred item 8): an inexact check fails the
  run only after the start; frames without an export (the unpacking) are not checkable; the 1
  to 6 title frames are checked but cannot fail the run (EST. from the code).
- The model follows the profile (chip = a1200, fast = a1200f) and is not recorded in the
  summary; a --model option (deferred item 106) touches the sites listed in m4p 5.
- Inputs: emu.py passes every input query of the core to the script; m2play drives libretro
  port 0 as a RetroPad = the joystick in Amiga port 2. A second joystick would be libretro
  port 1 (EST., not checked). emu.py has no keyboard code: no key event can be pushed.
  Section 13.2 replaces these two statements with what m4h 8 found.
- A run can read chip RAM only (not fast RAM): the status block ($1FF000) with the IN words
  the HAL wrote for the last body, so the input mapping can be checked frame by frame without
  MAME; and the renderer's export, which covers only what the renderer drew. The status block
  has no unassigned space; emu.py has no write method.

### 6.6 Corrections to earlier documents, for phase B
- The player-input reader is $00466A (main loop); $0048F6 is the coin reader (vblank) (m4f1 2,
  READ). docs/analysis/code-map.md:275 (the IO table) calls $0048F6 the "per-frame input read
  in vblank" and gives $00466A no role (looked up by the lead, 2026-12-02).
  Applied 2026-12-05, S13: code-map.md:275 names both readers.
- "Character select": no such screen (4.2). The wording is in docs/analysis/full2-coverage.md:88
  and :101 (m4f2 2), in docs/STATUS.md:118 and docs/m2.md:684 (M4's line: "character-select /
  player-join screen"), and in docs/analysis/sound.md:269 ("credit / player-select screen");
  docs/m1-reference.md:111 already says that no separate character selection exists (looked up
  by the lead, 2026-12-02).
  Applied 2026-12-05, S13 (the 5 places); sound.md:77 and :423 still say "player-select".
- The 6,572 b figure is the timing-replay build's, not the playable build's (6.3; m4p 3).
  Applied 2026-12-05, S13: nothing to change; no other document quotes it (grep -rn docs/).
- code-map 2.3 (docs/analysis/code-map.md:116, :216) reports 1,870 new instructions for the
  Service toggle at frame 1,200 and calls the result inconclusive. A switch turned on after boot
  cannot enter the test mode (m4f1 5, READ; m4x F1.6, MAME: on after boot has no effect); which
  state the switch had at boot in that run is for phase B to look up.
  Applied 2026-12-05, S13: code-map:116 and 2.3 say so; the boot state: not looked up (not in m4b notes).

## 7. The Amiga side: what the design rests on

Facts only; the design starts in section 8. HRM = hardware knowledge from memory, not checked
against the manual: firm only where READ or MEASURED stands beside it (m4h's header).

### 7.1 Two ports and the three button pins (m4h 1)
- Directions (HRM; port 2 READ hal.s:1411-1426): port 1 = JOY0DAT $DFF00A, port 2 = JOY1DAT
  $DFF00C; right = bit 1, left = bit 9, down = bit 0 xor bit 1, up = bit 8 xor bit 9.
- Fire (pin 6): CIA-A PRA $BFE001, bit 6 = port 1 (HRM), bit 7 = port 2 (READ hal.s:1427), low
  = pressed. Nothing in src/ writes DDRA (READ, grep): both bits stay inputs.
- Pins 5 and 9 (HRM; READ in the emulator's model): POTINP $DFF016, low = pressed: bit 8 =
  port 1 pin 5, bit 10 = port 1 pin 9, bit 12 = port 2 pin 5, bit 14 = port 2 pin 9. POTGO
  $DFF034 = $FF00 drives the four pins high; the HAL writes it once today (READ hal.s:752).
- Devices (m4h 1, MEMORY: no source): a 1-button stick gives fire only; Master System and Mega
  Drive pads, and a CD32 pad without its protocol, give fire and pin 9. Pin 5 is on special
  builds only: a real third button comes through the CD32 protocol or the keyboard.
- Hazards (HRM, not checked). (a) Each pot pin has a capacitor and needs EST. hundreds of
  microseconds to rise after the POTGO write and after a release. hal_inputs follows the write
  at once (READ hal.s:752-753), so its first read of bit 14 can say "pressed" on a real
  machine: a hazard read from the source, not an observed fault. (b) With the OS dead nothing
  else writes POTGO; that a re-write per frame is needed is not proven. (c) A mouse in port 1
  moves the same JOY0DAT bits, and its left button is port 1's fire. (d) An unmodified Mega
  Drive pad takes its supply from pin 5 and drives its lines actively: a risk once the Amiga
  drives a pin.

### 7.2 The keyboard without the OS (m4h 2; m4p 2)
- Path (HRM; READ in the emulator's cia.c): each code is shifted into CIA-A's SDR $BFEC01;
  then ICR $BFED01 bit 3 (SP) is set and, with its mask bit on, INTREQ bit 3 (PORTS) raises
  level 2, vector 26. Code = not(SDR) rotated right by 1: bits 6-0 = raw key $00-$67, bit 7 =
  1 for up. A held key sends nothing more: auto-repeat was the OS's.
- Today (section 6.2; m4p 2, READ): level 2 goes to hal_unexp, which counts at status +$5C and
  fails an m2play run; PORTS is off in INTENA; CIA-A's timers, SDR and CRA are free, and no
  other code reads ICR (a read clears all CIA-A flags).
- The handshake (HRM): after reading SDR the handler holds the data line low for at least 85
  us (CRA $BFEE01 bit 6 = 1, then 0). With none within 143 ms the keyboard resynchronises and
  sends $F9 and the code again; it buffers about 10 codes, then sends $FA. That 85 us is
  enough is from memory, not checked; PUAE passes any length (7.4).
- Three ways to time the 85 us (m4h 2): (a) CIA-A timer B as a one-shot of 64 E-clock ticks
  (90 us); its underflow (ICR bit 1) is a second level-2 interrupt that releases the line;
  ICR mask $8A. (b) A beam wait of two line changes of VHPOSR (64-128 us): a loop, the same on
  every CPU, that holds level 2 for up to 130 us per event. (c) No interrupt: hal_inputs polls
  ICR and releases at the next body: 20 ms low and one event per 2 frames, so four keys
  pressed in one frame leave the last 160 ms late.
- Level 2 is below the vertical blank (3) and the renderer's deadline (6): neither waits for
  it. It is shared (A1200: Gayle's IDE and PCMCIA): a handler must clear INTREQ bit 3 also
  when no CIA-A flag is set. Ctrl + both Amiga keys is a hardware reset, with the OS dead too.

### 7.3 Two players on one keyboard (m4h 3)
- A500 (HRM, from memory): 6 rows x 15 columns without diodes, plus 7 keys on lines of their
  own (Ctrl, both Shifts, both Alts, both Amigas) that never ghost or block. A1200: the same
  raw codes; its matrix is not known.
- Ghosting: three held matrix keys forming an L (two share a row, two a column) make the
  fourth corner look pressed, or the controller holds back the third key. Which of the two, on
  either machine: not known. m4h's key table (the cursor keys in one column, the keypad digits
  apart from them) is remembered, NOT checked: where this document calls a key set free of
  ghost patterns, it means "by that table".

### 7.4 What PUAE delivers and what only a real machine shows (m4h 8)
MEASURED, one probe run (`bash build/perf/m4a/m4h/probe.sh`: A1200, the M2 ADF of 2026-11-21,
1,500 frames, emu.py unchanged):
- Port 1 works today: answers for libretro port 1 arrived in JOY0DAT (right, up), at CIA-A PRA
  bit 6 (fire) and at POTINP bit 10 (pin 9), each for exactly the frames answered. m2play's
  script answers libretro port 0 (= Amiga port 2) only.
- Pin 5 is not delivered: POTINP bits 8 and 12 stayed 1 on either port; no route was found.
- A CD32 pad set as the port's device gives, in joystick mode, red = fire and blue = pin 9.
  Its serial protocol is modelled in the emulator; nothing ran it.
- Keys go in by the core's exported retro_keyboard_event, with no change to the core. After
  the HAL's takeover the codes queue in the emulated keyboard and wait for a handshake (the
  unexpected-interrupt count stayed 0): the last step (SDR, level 2) needs a build that has a
  handler.
- Not tried: cursor keys, which the core drops while it takes them for a RetroPad unless
  puae_physical_keyboard_pass_through is set (READ in the core). Not reached: an answer
  arriving in the IN words: the probe's ADF never came to a vblank body.
- PUAE cannot show: the handshake's length, the POTGO set-up and the pins' charge time,
  keyboard ghosting (no model found), the CD32 pad's timing.

## 8. Inputs

Everything in this section is a translation in hal_inputs onto IN0 (player 1) and IN1 (player
2), written before every vblank body (section 6.1; m4p 1, READ). The game's readers (section
1.2) stay untouched. The bit numbers of the IN words are in section 1.1.

### 8.1 Sources to IN bits
Proposed (D4): port 2 = player 1, port 1 = player 2; fire, pin 9, pin 5 = Buttons 1, 2, 3;
Start is no longer a pin (8.2). POTGO $FF00 is written at the takeover and in every body, and
the pot bits count only K frames after the first write (hazard (a) of 7.1; K is set in S8).

| Source (7.1, 7.2) | IN word and bits | Player |
|---|---|---|
| Port 2: JOY1DAT; CIA-A PRA bit 7; POTINP bits 14, 12 | IN0: directions; Buttons 1, 2, 3 | 1 |
| Port 1: JOY0DAT; CIA-A PRA bit 6; POTINP bits 10, 8 | IN1: directions; Buttons 1, 2, 3 | 2 |
| The two keyboard words (8.3) | ANDed into IN0 and IN1, bit for bit | 1, 2 |
| The Start rule (8.2) | 1 Player Start; 2 Players Start | 1, 2 |
| The build's preset | the coin bits (never pulsed: 10.1); the DIP bits (10.2) | - |

The buttons are bits 4-6 of each word (m4h 5, from m4p 1); the scheme of 8.6 sits between the
pins and those bits. Pin 5 is not delivered by PUAE (7.4): hardware only. Alternative: port 1
always read (see Q6). Cost: EST. 110-150 b (port 1 40 b, pot buttons 30 b: m4h 1; POTGO and
the Start rule 40-80 b: m4d 5, EST. (design)); port 1 adds 15 instructions per body (m4h 1).

### 8.2 Start and join without a Start button
Proposed (D4): while a player is out (his state word A5+$588+2p is 0 or 4: m4f2 4), a NEW
press of any of his buttons, or of his Start key (8.4), is his Start word; a player who is in
makes no Start with a button. Each screen's reader is reached by every scheme of 8.6: the
continue reads Buttons 1-3 and Start (section 4.4; m4f2 4), the name entry reads Left, Right
and Button 1 only (section 4.6; m4f2 5), and fire is Button 1 in all schemes. Two cautions:
- A Start word held for one body can be missed when a pass of main takes over a frame (the
  reader is in main: m4f1 2), so the rule holds it until the state word changes ((design);
  proved in S3).
- Port 1 is the mouse port (7.1 c): a click would be player 2's Start and take a credit.
  Proposed: port 1 counts only while player 2 is in the game, unless an options line says
  "joystick". See Q6.

Alternative: Start on a key only. Cost: inside 8.1's.

### 8.3 The keyboard handler and the key state
Proposed (D5): a level-2 handler on vector 26 with the timer-B handshake (7.2 a): on SP it
reads SDR, holds the line (CRA bit 6), starts CIA-A timer B (64 ticks = 90 us) and releases
on the underflow; INTENA $8008 and ICR mask $8A, set at the takeover after one ICR read and
one handshake (m4h 2; m4p 2). An inverse table (104 b: raw code to action) turns an event
into one bit of two "keyboard IN" words, active low like IN0 / IN1; hal_inputs ANDs them in
(4 instructions per body, m4h 4b): keys and sticks work together. Codes >= $68 are no keys;
$F9, $FA and a menu opening or closing clear the key state. Alternative: the beam wait or
the poll (7.2 b, c). Cost: EST. 274 b (handler 110, table 104, state 8, the AND 12, rebuild
40: m4h 4) and EST. 40 us per key event (m4h 2). PUAE has shown the path up to the queue only
(7.4): S4 proves the last step, S8 the handshake on a real machine.

### 8.4 Default key sets and fixed keys
Proposed (D5; the sets are the user's: see Q5): player 1 = cursor keys, Right Alt / Right
Shift / Right Amiga = Buttons 1 / 2 / 3, Return = Start; player 2 = keypad 8 4 6 5, Left
Shift / Left Alt / Ctrl, Tab = Start (m4h 3, variant A). The buttons are on the 7 keys with
lines of their own; the set is free of ghost patterns by the unchecked table of 7.3 only.
Left Amiga stays unmapped, so play never holds Ctrl + both Amigas. Fixed keys: P = pause,
Esc = quit to the menu, each only if S1 confirms its mechanism: pause by withholding the
vblank body and quit by clearing the word $1A8 (9.4) are (design); no note read or ran them.
Alternative: variant B, a letter cross on the left for player 2 (it forms L patterns with the
cursor keys: the key test of 8.5 first); no pause or quit key.
Built (S9, section 19 "Added in S9"): player 1 keypad 8 / 5 / ( / slash, player 2 W / X / A / D, buttons and Start
as above; P = pause, Esc = quit (only while paused); redefining refuses clashing keys.

### 8.5 Remapping
Proposed (D5): a redefine screen (step S7) for 8 raw codes per player: 4 directions, 3
buttons, Start. Per prompt it waits until no key is down and takes the first key down; it
refuses Caps Lock, codes >= $68 and the fixed keys (Esc cancels), refuses or swaps a code
already in use, and rebuilds the inverse table on leaving (m4h 4). It shows the mapped keys
that are down: the ghost test, on any machine (m4h 3). Alternative: the two fixed sets only:
saves S7 and EST. 500-600 b (logic 250-350 b, key names 250 b: m4h 4). See Q5.

### 8.6 One-button and two-button schemes
Proposed (D6): three schemes, chosen per player (10.3), each a translation onto bits 4-6 of
IN0 / IN1: EST. 30-80 b each, 1-2 b of state per player (m4h 5). m4h 5's list is memory of
home conversions: it has no source. How the fight code takes the buttons (level or edge, two
at once) is not read (m4f1 Open): S1 reads it before S3, and may change what is possible.

| m4h 5 | Way to a function that has no button | Known price | Proposed |
|---|---|---|---|
| a | up + fire = jump | a punch while walking up becomes a jump | "1 button" |
| b | fire + away from the facing = back attack | no retreat while punching forward | no |
| c | down + fire = back attack | as a, for walking down | "1 button" |
| d | short press = attack, a hold = the other | the attack comes late | no |
| e | double press = the other | fast punching triggers it | no |
| f | the other function on a key | a hand off the stick | no (8.4 has the keys) |
| g | only two of the three functions | game side, not read | no |
| last line | fire + second button = back attack | a window of 2-3 frames | "2 buttons" |

- "1 button" (proposed default): fire = Button 1, up + fire = Button 2 (jump), down + fire =
  Button 3 (back attack); pin 9, where a pad has it, is jump as well.
- "2 buttons": fire, pin 9 = jump, both together = back attack. "3 buttons": the pins as they
  are (pin 5: hardware only).

Alternative: "2 buttons" as the default; b, d, e or f. See Q4.

### 8.7 The CD32 pad
Proposed (D7): the pad's protocol is not in M4's steps. In joystick mode the pad already
gives red = fire and blue = pin 9 (7.4, MEASURED in PUAE). The protocol would add the only
real third button and Play as Start. Cost if taken: EST. 120-160 b and 0.15-0.35 ms per pad
per frame (m4h 6). Its price beyond that: it drives pin 6 as an output (with a plain stick's
fire held the CIA drives into a short; a Mega Drive pad fights it: commonly reported, not
checked), PUAE's shifter has no timing, and the proof needs a real pad. Alternative: an
optional step after S8 with a per-port setting, default "joystick", so that no pin is driven
unless the user asks. See Q7.

## 9. The flow: attract, menu, game, back

Facts from section 4: main holds the scene in D6 and the phase in D5, and neither can be
written from outside main (m4f2 6, READ). Attract polls no input: only the credit word
A5+$1A4 ends it (4.1).

### 9.1 The HAL's flow states
Proposed (D1, D2): the HAL keeps one flow state. The table's form is this design's own.

| State | How the HAL knows it | Exits |
|---|---|---|
| attract | its own state: set at boot and at each return | a button or key: 9.2, to menu |
| menu | the inserted call of scene 1 runs (9.3) | Start: to game; "options"; idle: to attract |
| options | its own, inside that call (10.3, 8.5) | "Back": to menu |
| game | set when the menu leaves by a Start | A5+$1A8 falls to 0: to attract or menu (9.4) |

The state is kept beside the settings block, where a test can read it (12.1). The quit key
(8.4, (design); Q5) clears A5+$1A8 and takes the same exit; whether that exit leads to
attract or, with a credit left, to the menu is Q3's choice.

### 9.2 Leaving attract
Today's playable build has no attract: its preset is Free Play, which is 99 credits written
once at boot (section 3.3; m4x F1.3, MAME), so boot goes to the start screen (m4r 5, READ).
Proposed (D1): the playable preset becomes `default` (it differs in Coinage only: section
6.1), and in state "attract" any button or key seen in hal_inputs writes A5+$1A4 := N. The
game then leaves by itself: through main's test at $000302 in the demo's first 244 frames,
through the demo's own test at $01D9D8 after them (4.1; m4x 2.1, MAME). Hence a poll in
hal_inputs plus the write, and no poll site in the game: hal_inputs runs before every vblank
body anyway, and the demo's per-frame site alone would miss those 244 frames. Alternative:
two inserted polls, at $0002FC and $01D9D2 (m4f2 6a): 2 patched sites; or Free Play kept:
boot goes to the menu and there is no attract. Cost: 0 patched bytes, EST. (design) 50 b.
Risk: the write comes from the vblank, as the game's own coin add does (m4f1 4, READ); MAME's
writes were made at frame end (m4x F2.1). That it works on the port is not shown: S5 proves
it, on an attract sequence that the playable build has never shown.

### 9.3 The menu on the start screen
Scene 1 waits for a Start for ever: no timeout and no credit test (4.2; m4x F2.2, MAME:
nothing changed in 93 s). That makes it the menu's host. Proposed (D2): ONE call inserted in
its later-pass path ($000338-$00039E; the exact site and its registers are not read: S1)
runs the HAL's menu in main's context. It is in main because the way back to attract writes
D6, and D5 / D6 are main's registers (m4f2 6a). In that call the HAL:
- writes A5+$1A4 := N when the menu opens (10.1) and draws its lines by way A (section 11);
- leaves to the game by holding the Start word(s) for 2 passes or more (m4f2 6b): the game's
  own start at $000370 follows, with one or two players by the Starts held (4.2);
- leaves to attract after an idle time by clearing D6, A5+$1A4 and A5+$1B0 (m4f2 6a;
  A5+$1B0 = 0 restarts attract from its first state: READ, no run wrote it). See Q3.

Alternative: a menu before the game's reset entry (m4p 3b): no patched site, but way B's
screen (11.1) and no way back without a reset. Cost: 1 patched site and EST. (design) 150-250
b of flow code; the menu's logic and strings are counted in section 11. A scene rebuilt when
the menu opens or closes can make ticks late (4-21 overruns at scene builds: docs/m2.md:709,
MEASURED, via m4r 5): S5 measures it.

### 9.4 Join, continue, game over, return
- Join and continue stay the game's own: a Start word in play, or in the countdown (state
  4), takes 1 credit and is refused at 0 (4.3, 4.4; m4x F2.3, F2.4, MAME). By 8.2 the Start
  word is a button of a player who is out. MAME ran stage 1's join site and player 1's
  countdown only (4.7): the 13 later sites and player 2's side are not covered.
- The game-over rule. A5+$1A8 (the players in the game) goes from non-zero to 0 after the
  countdown and the name entry (4.5; m4f2 6d). Proposed (D2): the HAL sees it fall and
  clears A5+$1A4: the game goes to attract from its first state (m4x F2.4, MAME). With a
  credit left it goes to the start screen, so to the menu, 4 frames later (m4x F2.6, MAME).
  Which of the two is wanted: see Q3.
- Risk ((design), from m4x F2.6): after a game over main can reach scene 0's credit test
  before the next vblank body has cleared A5+$1A4; scene 1 then starts, and the inserted
  call must send it back. S5 meets it.

### 9.5 "Character select": there is none
The direction for M4 puts "the character-select / player-join screen" after the menu. The
game has no such screen: player p is actor slot p, and what earlier documents call
"character select" is the start screen of scene 1 (4.2; m4f2 3, READ). This document says
"start screen". Proposed: the menu IS that screen, with the entries "1 player", "2 players"
and "options"; a Start leads straight to stage 1's title card, and the other player joins
in play. The alternatives (a second screen as the join screen; no player entries) and what
waits for the answer: see Q1.

## 10. Credits and the arcade's settings

### 10.1 Credits
Facts (sections 3.2-3.4; m4f1 4, READ; m4x F1.3, F2.2-F2.4, MAME): the game has one credit
word, A5+$1A4, shared by both players. Every start, join and continue takes 1 from it at one
site, $001C60, and is refused at 0. Free Play is not "no coins": it is 99 credits written
once at boot. So "N credits" is a write of that word, not a patch.

Proposed (D3): the HAL writes A5+$1A4 := N when the menu opens (N = 1-9, default 3: see Q2);
the game's own credit display shows it, and the game's rules do the rest. No coin bit is
ever pulsed. A 2-player start needs N >= 2 (with 1 credit the game drops player 2 without a
sign: 4.2), so the menu does not offer it then. Alternative: N counts continues only (the
HAL writes N + the number of starters); or a patch at $001C60. Cost: EST. (design) 20 b.

### 10.2 Each DIP: option, fixed or dropped
The DIP words are read once, at boot (section 2.2; m4x F1.1, MAME); each variable is read
where it is used (m4f1 3, 6). Proposed (D9): an option writes the variable. Lives and
Difficulty become options beside the credits; the rest is fixed or dropped (the table
below). The names are MAME's.

| DIP (MAME) | In M4 | Value; variable (A5+) |
|---|---|---|
| Coinage | fixed | "1 Coin/1 Credit"; $17CC / $17CE = 1 / 1: no coin comes |
| Allow Continue | fixed | "Yes"; $17D2 = 0: the credits decide |
| Demo Sounds | fixed | "On"; $17D6 = 0: its option belongs to M5 |
| Lives | option | $17D0 |
| Difficulty | option | $17E4 with $17DA |
| Service Mode, Sound Test, Color Test | dropped | "Off" |
| Draw SF., Draw Objects, Freeze | dropped | "Off" |
| Unused SW 2-4 | dropped | "Off" |

Alternative: change the IN words and call the game's re-read at $004E2A (m4f1 6; it clears
a timer); Allow Continue as a fourth option (EST. (design) 30 b). Cost: EST. (design) 60 b
for applying the settings to the game's words (m4d 5).

### 10.3 The options screen's content
Proposed (m4d 3); the words are the port's own. The screen is reached from the menu only, so
every change precedes a game. Its look: see Q9.

| Line | Values | Default | Drives | Takes effect |
|---|---|---|---|---|
| Credits | 1-9 | 3 (Q2) | N; A5+$1A4 := N as the menu opens | on the menu at once |
| Lives | 1-4 | 2 (MAME's) | A5+$17D0 | next start, join or continue |
| Difficulty | MAME's four | Easy | A5+$17E4 = 3-6, A5+$17DA = 0-3 | at the next hit |
| Player 1 buttons | 1 / 2 / 3 | 1 (Q4) | a settings byte: IN0's scheme (8.6) | next body |
| Player 2 buttons | 1 / 2 / 3 | 1 (Q4) | the same, for IN1 | next body |
| Port 1 | after joining / joystick | after joining (Q6) | a settings byte (8.2) | next body |
| Player 1 keys | redefine, 8 actions | Q5's set | 8 raw codes (8.5) | on leaving 8.5's screen |
| Player 2 keys | redefine, 8 actions | Q5's set | the same | the same |
| Defaults | - | - | the whole block from the build's defaults (12.1) | at once |
| Back | - | - | returns to the menu | - |

- Effect times: Lives (m4x F1.1, MAME); Difficulty: seen in MAME for player 1 (m4x F1.5);
  m4d 3 leaves player 2, at the value 6, to S1. MAME's four: Very Easy, Easy, Hard, Very Hard.
- Not on the screen: the fixed and dropped DIPs of 10.2; pause and quit, which are fixed
  keys (8.4); a CD32 line per port, unless Q7 asks for one.

## 11. Drawing the menu and the options screen

How the game draws text (m4r 1, READ): one text routine, $004170, with $0042F6 for numbers,
which calls it. It writes sprite RAM only: one 16-byte entry per character, the space
included; no tilemap write, no line break, no clipping. Two fonts, both sprite tiles: a
small one (step 8) and a large one (step 16), each with room for the codes $20-$5F: 59 and
41 glyphs are drawn (capitals, digits, marks; no lower case, no accents: m4r 2, MEASURED).
The playable build's store holds both fonts whole (59 of 59, 41 of 41; 3,267 b, already
paid), and its regions have 12 / 42 / 3,998 b free: no way may add graphics (m4r 2, MEASURED).

### 11.1 The three ways and their costs
Proposed (D8): way A: HAL code calls $004170 / $0042F6 in the image with its own strings,
into sprite entries 550-867, over the start screen's picture. Every way also needs the menu's
logic and strings: EST. 1.5-3 KB resident (m4r 3). The table is m4r 3's; all sizes EST.

| Way | Chip RAM | Store | Resident | Needs from the renderers | Test |
|---|---|---|---|---|---|
| A: the game's text routine | 0 b | 0 b | 12 b a line + 80 b | nothing new | m2play as it is |
| B: a screen of the HAL's own | 19.2 KB, 2 planes | 0 b | about 1 KB | a hold path | its own |
| C2: own font into the bitmaps | 0 b | 0 b | 712 b | a hook, a kept bank | check breaks |
| C3: AGA hardware sprites | 4.0-5.3 KB | 0 b | not given | sprite DMA, a free bank | masked |

- A: the menu is ordinary sprite RAM and palette state, so m2play's self-check and its
  store-miss scan apply unchanged (READ m2play.py:28-34). At M3_DEBUGPAL = 1 it shows the
  debug palette and its look cannot be judged: hence D11 (section 14).
- B needs: a path that holds the renderer (no strobe, no commit, COP1LC away and back): not
  found in r_main. No chip RAM is unassigned (section 6.3), so its planes lie in a renderer
  region: the screen exists only before the game's reset entry, or needs a re-init path. It
  has its own font and palette, not the game's, and m2play must skip its self-check.
- C2 needs: a hook after each render and a bank that M3 keeps loaded; neither exists.
- C3 needs (HRM): 16 pointer moves per display list, sprite DMA (off today: READ
  r_main.s:389) and a bank that M3 never gives to a palette: an allocator change.

Cost of A (m4d 5, from m4r 3): EST. 1,880-3,444 b: logic and strings 1,500-3,000 b, 25 line
records of 12 b, an 80 b loop, 0-2 own palettes of 32 b.

### 11.2 Way A's limits and the layout budget
- 318 entries, 550-867, are the port's HUD range (READ spr.s:86-87): 318 characters on
  screen, spaces included, shared with what the start screen itself puts there. (The game's
  own fixed text uses 550-850: another range; way A uses the port's.) Text in other entries
  falls under the world rule, where each small character becomes an object of its own.
- A strip = entries in a row with one attribute byte: at most 128 px wide (16 small glyphs)
  and 32 px high. The composed cache's 335 units are shared with all objects: EST. 8-9 units
  per full strip (m4r 3). One of 768 tile-cache entries per glyph shown.
- A colour is one of the 16 sprite palettes, so one of M3's 16 banks; 32 b per own palette.
- Capitals, digits and the drawn marks only: every menu word must be spelt with them.
- Budget, EST. (design) (m4d 3): 10 lines of at most 14 + 8 characters, label and value as
  separate calls = 220 of the 318 entries and 20 strips; at 8-9 units a strip 160-180 of the
  335 units. The start screen's own banners and prompt (entries from 600, 650, 700, 800: m4r
  1) are cleared while the list shows. That the list fits is an estimate: S6 measures it.

### 11.3 The arcade's test screen
The direction allows an options screen that looks like the arcade's own. What m4r 4 READ: its
frame draws 140 characters and its loop 118 more plus the values, in entries that count up
from 0: below the port's HUD range. It never ran on the port: it is entered at boot with the
service switch on, and its loop has no vblank wait. Whether it would render is not known.
- Reuse (i), the screen as it is: 0 resident bytes for the drawing. needs: a trial build
  with the service bit on at boot (phase A builds nothing).
- Reuse (ii), its layout and palettes redrawn by way A from entry 550: about 260 of the 318
  entries, with nothing else on screen; its words serve only where an option keeps the
  DIP's name.

Proposed (D8): neither; the port's own list of 10.3 over the start screen's picture. See Q9.

### 11.4 Speed
- MEASURED by M2 (docs/m2.md:318, via m4r 6): 24.55 renders/s on the start screen. That is
  the timing replay build of m1_attract of 2026-11-21, in sequential mode: not today's
  playable build (overlap mode, M3's colours), for which no figure exists. needs: a timing
  build of m1_attract from today's tree (S1).
- EST. (m4r 6): the still start screen already costs 97k CCK of front end per render (27 ms:
  more than a frame), so a menu's speed is that fixed cost, not its text: about 25 renders/s
  and a key press on screen after 2-3 frames (40-60 ms), IF the old figure still holds. A
  changed line adds EST. 4-5k CCK (1.2-1.5 ms).

## 12. Settings and costs

### 12.1 The settings block
Proposed (D10): one block at a fixed chip address, in the empty INPUT page $180008-$180FFF
(4,088 b, the HAL's: section 6.3; m4p 3c): one address in both profiles, and readable by a
test, since a run can read only chip RAM of a fast build (m4p 6). Content, EST. about 40 b
(m4h 7): the keys 19 b (8.5), port devices 2, button schemes 2, the DIP choices 6, flags 1,
magic 4, version 1, checksum 2. The menu and flow state (9.1) lie beside it for the tests:
together EST. (design) 64 b. Defaults come from the build, by m2.py options beside --dips
(m4p 1). Open: that nothing writes that page beyond its first 8 bytes is not checked (S1).
Alternative: the status block (ring records, layout version 4: m4p 6). Cost: EST. 80 b
(the default block 40: m4h 7; its set-up 40: (design)).

### 12.2 Saving: not in M4; the ways and their prices
Today the bootblock reads the whole payload with one read through the OS, then the OS is
dead; the HAL has no disk code (m4h 7, READ boot.s:10-13, 100-137). Proposed (D10): no
saving in M4. Changes hold until power-off; the defaults are built in; the real save comes
with M6's trackloader, which brings the read half and the disk check that a safe save needs
(then EST. 400-500 b more: m4h 7). The ways to save earlier (m4h 7, all EST.):

| Way | Price |
|---|---|
| a: own floppy code now | 1.1-1.3 KB; borrowed chip buffers; 1.5-2 s with interrupts off |
| b: the bootblock writes after a reset | 120 b; a save is a reload; needs a hardware test |
| c: a PC tool patches the ADF's defaults | no Amiga code; for emulator and Gotek users |

Way c works because a block inside the image comes in with the bootblock's one read. A
write-protected disk and a wrong disk in the drive are risks of a and b (m4h 7). See Q8.

### 12.3 The cost table
The room (section 6.3; m4p 3): the playable build at M3_DEBUGPAL = 0 has 24,840 b free in
the HAL region (chip profile) and 22,944 b (fast). The 6,572 b of earlier notes is not this
build's: it is the timing-replay build of m1_stage1 (fast: 4,628 / 4,300 b). Those 4.3 KB
still matter: M4's code could break that build if it were assembled into it (the low end
of its estimate fits, the high end does not; 12.4).

| D | Resident bytes, EST. | From |
|---|---|---|
| D1 attract poll and write | 50 | (design) |
| D2 flow states, the scene-1 call, Start, the returns | 150-250 | (design) |
| D3 credits | 20 | (design) |
| D4 port 1, pot buttons, POTGO and the Start rule | 110-150 | m4h 1; (design) |
| D5 handler side 274; redefine logic and key names 500-600 | 774-874 | m4h 4 |
| D6 two translations and their choice | 80-200 | m4h 5 |
| D7 CD32 pad (out; 120-160 if in) | 0 | m4h 6 |
| D8 menu logic and strings, line records, loop, palettes | 1,880-3,444 | m4r 3 |
| D9 the settings applied to the game's words | 60 | (design) |
| D10 the default block and its set-up | 80 | m4h 7; (design) |
| D11 the game's colours: 2,328 / 840 b, already inside the room | 0 | m4p 3, 4 |
| D12 the menu block's writes | 30 | (design) |
| **Sum** | **3,234-5,158** | 13-21 % (chip), 14-22 % (fast) |

- All figures are estimates (m4d 5); m4r 3's and m4h 4's parts may overlap, so the top is
  an upper bound. Left after M4, EST.: 19,682-21,606 b (chip), 17,786-19,710 b (fast).
- Chip RAM: 0 b of new regions (way A); the blocks of 12.1 take EST. 64 b of the INPUT page.
  Store: 0 b. Disk: the payload grows by the resident bytes, of 255,528 b free (m4p 3).
- Fast profile: the relocation table has 78 b left, EST. 39 address fields (m4p 3): M4's
  code must reach work RAM and the image through few base addresses (not in any note: S1).
- Run time, EST. (design): about 40 instructions more per vblank body = about 20 us of a
  20 ms frame; a key event EST. 40 us (m4h 2). The render path is not changed.
- Where menu-only code lives. Proposed: resident, in the HAL region, in the playable build
  only (m4p 3a). The menu-only share (D2, D8, D5's redefine part, D9) is EST. 2.6-4.4 KB;
  what must stay resident in play is EST. 0.6-0.8 KB. Alternative: a boot blob before the
  reset entry (m4p 3b): no resident bytes, but not with way A and not reachable again; or
  an overlay from the disk (m4p 3d): needs M6's loader, and is where the menu-only share
  can go when M8 needs the bytes. (m4p 3c, the INPUT page, is proposed for 12.1's block.)

### 12.4 The build rule
Proposed (D12a): M4's resident code, the level-2 vector and the inserted call exist only in
the playable build (`ifeq HAS_SCENARIO`, as the joystick block is today: section 6.1; not in
bench builds). Scenario, timing and bench ADFs stay byte-identical, and the 4.3 KB of the
fast timing build are not touched: those builds pay 0 b. Alternative: M4's code in every
build, with the timing builds' tables placed by `m2.py --tables s2` (not checked: m4p 3):
every baseline changes. The test tooling (D12 b, c) is section 13, the palette default (D11)
section 14.

## 13. Test tooling

Proposed (D12): the play test grows in S2, in tools only; the build rule is section 12.4.

### 13.1 m2play today; items 8 and 106
- m2play.py runs the playable ADF on PUAE for 11,000 frames with one scripted joystick; its
  checks are listed in section 6.5 (m4p 5, READ; no run).
- **Before the game's start nothing is judged today** (m4p 5, READ; deferred item 8): a check
  that is not exact fails the run only after the start, the unpacking has no export to check,
  and the 1 to 6 title frames checked (EST. from the code) cannot fail it; a menu lies there.
- Item 106: the model follows the profile and is not recorded in the summary (m4p 5, READ).
- Proposed for S2: the checks before the start are judged once an export exists, the
  unpacking from the status block alone; a `--model` option. Both items close there.

### 13.2 Scripted inputs for two ports and keys
- Today m2play answers libretro port 0 only: the joystick in Amiga port 2 (m4p 5, READ).
- A second joystick works today: libretro port 1 = Amiga port 1; its answers moved JOY0DAT,
  CIA-A PRA bit 6 (fire) and POTGOR bit 10 (pin 9) for exactly the frames answered (m4h 8,
  MEASURED in a 1,500-frame probe, emu.py unchanged). A player-2 script: EST. 10 lines.
- Keys: the core does not poll ordinary keys; its exported retro_keyboard_event takes them
  from a script, with no change to the core (m4h 8, MEASURED: the key state follows in the
  same frame). This replaces 6.5's "no key event can be pushed", true of emu.py as it is.
  After the takeover the codes wait for the handshake: SDR and level 2 need S4's build.
- Not tried (m4h 8): cursor keys, which the core takes for a RetroPad unless an option is
  set (READ): S2. Not seen: an answer in the IN words (the probe's ADF ran no body): S2.

### 13.3 What a run reads
- Chip RAM only (m4p 6, READ). Fast builds move the HAL and the work RAM to fast RAM, which a
  run cannot read: what a test needs must lie at one chip address in both profiles.
- The status block ($1FF000) today (m4p 6, READ): frames, the crash word, unexpected
  interrupts (+$5C; a stray level 2 counts) and the IN words of the last body (+$84, +$88).
- Proposed (D10, D12): the settings block and a menu block (screen, cursor, flow state) at
  fixed INPUT-page addresses (section 12.1); the status block has no room left (m4p 6, READ).

### 13.4 Judging a menu without a MAME reference
The menu is not in the arcade game: no MAME frame can judge it. Three layers (proposed):
1. Inputs: the IN words (status +$84 / +$88) against the script, exact per frame (m4p 6, READ).
2. Picture: screenshot = the renderer's export slot, m2play's self-check (rgbself at = 0).
   Way A (D8) draws the menu as ordinary sprite entries and palette state, so this check and
   the store-miss scan stay valid unchanged (m4r 3 A, READ); ways B and C2 would break it.
3. Content: the export says what the renderer drew, not what the menu should show: the menu
   block and the shown piece list are compared with the port's own strings (S5, S6).

### 13.5 MAME references (the m4x engine)
- What the game itself does (flow, credits, settings) is judged against runs of the arcade
  game: `m4x.lua` in build/perf/m4a/m4x/ (m4x 4). A plan sets DIPs, presses MAME fields for n
  frames, writes work-RAM words and names moments by conditions on RAM (attract, the start
  screen, game, countdown); the engine logs the watched words at every change, with the PC.
- Used by S1's claims and S5's flow.py; the logs hold ROM-derived values and stay in build/.

### 13.6 What emulation cannot show
- PUAE passes a handshake of any length (READ), shows no POTGO set-up or charge time and does
  not deliver pin 5 (MEASURED); no model of ghosting was found, and nothing ran the CD32
  pad's protocol (all m4h 8; section 7.4). These are S8's lines, on the real A1200.

## 14. The palette default

`M3_DEBUGPAL` chooses the colours: 1, the source default, is M2's debug palette; 0 is the
game's colours (section 6.4; m4p 4, READ). In this document "= 1" and "= 0" mean its value.
- What depends on = 1 (6.4): every pen-mode check (m2play, m2playx, m2run, m2test) and
  m2accept's pen run; the byte identity of default builds with the baseline and with
  m2accept's expected ADFs; the bench's build id and the chip bench, which does not assemble
  at = 0; m2phases' builds; six documents state the default.
- Why M4 meets it: a menu's text colour is a sprite palette, and in the debug palette its
  look cannot be judged (m4r 3 A, READ).
- Proposed (D11): from S2 on the playable job of m2.py alone is built at = 0, and m2play's
  mode for it becomes rgbself. The source default stays 1: every pen-mode build, baseline
  and SHA-1 keeps its bytes.
- Its cost: 2,328 b resident on chip, 840 b on fast (6.4; m4p 4, READ), already inside the
  24,840 / 22,944 b free at = 0 (section 6.3; m4p 3, MEASURED).
- Alternative, a flip of the default in m2api.i: it touches every pen build (m2accept,
  m2test, m2phases, the chip bench), which then needs an explicit = 1, the SHA-1s and
  baseline ADFs, and 6 documents (m4p 4, READ).

## 15. Implementation steps

Proposed for phase B (m4d 4, where each step stands in full); the scripts named are new.
- **Every code step (S3-S7) keeps the scenario ADFs byte-identical** (12.4's build rule) and
  ends with three lines beside its own: their SHA-1s equal the baseline; `m2map.py --check`
  says ok with 25 regions; the playable build's free bytes at = 0, per profile (room: 6.3).
- Each step: one implementing agent, then a narrow proving agent; full independent
  verifications go to the batch in docs/STATUS.md. Play runs use a1200, a1200f1 and a1200f.

**S1 Confirm what is still open (no port code).**
- Changes: none in src/. New m4x plans (MAME), listing reads, one timing build of m1_attract.
- Proves 11 claims, each ending CONFIRMED or REFUTED. By MAME runs: C1 a Start on the start
  screen with no credit; C2 the start screen for 18,000 frames; C3 a forced end of a game by
  clearing $1A8 and both state words (the quit key); C4 player 2's countdown, continue and
  damage; C5 name entry; C9 nothing writes the INPUT page past its 8 bytes (D10). By reading:
  C6 the inserted call's site in scene 1, the prompt's colour, the palettes loaded there; C7
  how the fight code takes Buttons 1-3 (D6); C8 whether withholding the vblank body is a
  pause (Q5); C10 how HAL code calls an image routine and reaches work RAM in the fast
  profile. Measured: C11 the start screen's renders/s today, both profiles (section 11.4).
- Inputs: m4x 3, 4; the Open lines of m4f1, m4f2, m4p, m4r; section 17.
- Acceptance: `claims.py`: one line per claim, none NOT DECIDED; a REFUTED names its D or S.
Outcome (2026-12-02): C1-C12 decided (s1a-s1d: MAME runs, PUAE timing, reads; build/perf/m4b/claims.tsv).
`tools/.venv/bin/python build/perf/m4b/claims.py`: "claims: ok" (rc 0; 11 CONFIRMED, 1 REFUTED).
C7 REFUTED: Buttons 2 + 3 in one main pass are a fourth move ($848 > 0) that no scheme of D6 / Q4
reaches; S3 adds a way per scheme (proposal: s1d note 1, for the user) and holds each press and
release one main pass. C1: no credit test on the start screen: the port gates Starts on the credit
(S5). C8: pause = skip the body after hal_inputs. Open: C11's vbl 10-1,800 window; SPRBUF (fast).

**S2 The play test and the playable build's colours (tools only; items 8 and 106 close).**
- Changes: m2play.py as in 13.1-13.3: `--model`, the checks before the start, the script
  format for two ports and keys, a log of status +$84 / +$88 per frame. m2.py: the playable
  job is built at = 0 and m2play's mode for it is rgbself (section 14).
- Proves: today's game passes the new harness; a planted fault before the start fails a run.
- Inputs: m4p 4-6; m4h 8.
- Acceptance: m2play passes on the = 0 playable ADF on the three models with at least 1
  pre-start frame judged and 0 failed; a port-0 RIGHT answer is IN0 bit 0 in the +$84 log on
  exactly the frames answered; the scenario SHA-1s hold.
Outcome (2026-12-02): m2play: --model, two-port and key scripts, the per-frame +$84 / +$88 log
(s2a); the checks before the start and --plant-prestart (a planted fault: FAIL, "pre-start judged 1,
failed 1"; clean PASS), m2accept's pen mode builds --all at = 1 (s2b). `bash build/perf/m4b/s2acc.sh`:
"S2 acceptance: ok" (3 models PASS, pre-start judged 1, failed 0; RIGHT on the 40 frames answered;
26 SHA-1s ok). Open: 1 pre-start frame judged at --check-every 250 (the export appears late in the
boot); keys and port 1 reach no IN word yet (S3, S4).

**S3 Two joysticks, three buttons, the schemes, the settings block.**
- Changes (hal_inputs): port 1; POTINP bits 8-14 and the POTGO rule (D4); the Start rule for
  a player who is out; the 1-, 2- and 3-button translations (D6); the settings block with
  built-in defaults and m2.py options (D10); m2play's start press becomes a fire press.
- Proves: every source reaches its IN bit and no other, in each scheme.
- Inputs: m4h 1, 5, 8; m4p 1; S1 C7, C9; Q4, Q6.
- Acceptance: `inmap.py`: the 12 answers PUAE delivers (2 ports x 4 directions, fire, pin 9)
  give, in each of the 3 schemes, the table's IN0 / IN1 words on every frame: 0 mismatches.
Outcome (2026-12-02): ports 1 and 2, the pot buttons and POTGO, the Start rule, the 3-, 2- and 1-button
translations (with the hold for the fourth move) and the settings block; the default scheme is 1 (s3a-s3e).
`bash build/perf/m4b/s3acc.sh`: "S3 acceptance: ok" (inmap.py: schemes 3 / 2 / 1, 16 / 24 / 30 answers on both
ports, 0 mismatches; 26 SHA-1s ok; m2map ok, 25 regions; free chip 24,260 / fast 22,368 b). Open: pin 5 untested
in emulation (PUAE does not deliver it: S8); m2play's "out" test in the fast profile (s3d2 note 4); down + both
buttons' move not judged in the game.

**The CD32 step (section 19 Q7).** Outcome (2026-12-02): hal_pads reads a CD32 pad on either port (pad_cd32; c32a-c32c):
red B1, blue B2, yellow B3, green the fourth move (B2 + B3), Play Start, the shoulders nothing. PUAE artifact: after
the first input the core makes the other port a CD32 pad too; the stick keeps fire and pin 9 (c32b). `bash
build/perf/m4b/c32acc.sh`: "CD32 acceptance: ok" (cd32.py: 17 answers per port, 0 mismatches; inmap ok; 26 SHA-1s ok;
m2map ok; free chip 24,052 / fast 22,164 b). Open (S8, "PUAE only?"): port 1's pad read fails every 4th pass (no IN
word lost in cd32.py); a false-pad port's stale scheme state (1 onset frame); a real CD32 pad untested.

**S4 The keyboard.**
- Changes: the level-2 handler and the timer-B handshake; INTENA and the ICR mask at the
  takeover (m4h 2); the inverse table and the two keyboard IN words; the default sets (Q5);
  $F9 / $FA clear the key state; the fixed keys pause and quit where S1 C3, C8 allow them.
- Proves: keys reach IN bits, four in one frame, no stray interrupt. Inputs: m4h 2-4, 8; m4p 2; Q5.
- Acceptance: `keymap.py`: each of the 16 default keys, sent by retro_keyboard_event, sets
  its IN bit within 2 frames and clears it within 2 of the release; 4 keys pressed in one
  frame all arrive; status +$5C stays 0: 0 mismatches on a1200 and a1200f1.
Outcome (2026-12-02): the level-2 handler and handshake, taken over after the unpacking (the packed blobs may lie
over the key area); the 16 default keys into IN0 / IN1 (Start only through the Start rule); P pauses, Esc quits a game
(s4a-s4d). `bash build/perf/m4b/s4acc.sh`: "S4 acceptance: ok" (keymap.py: 16 keys, 0 mismatches on a1200 and
a1200f1, on and off within 2 frames; inmap ok; pause and quit ok; 26 SHA-1s ok; m2map ok, 25 regions; free chip
23,516 / fast 21,624 b). Open: $F9 / $FA untested (PUAE never overflows: S8); the default sets' ghost patterns (S8);
pause in a 2-player game; a quit with no credit left (S5 brings credits).

**S5 The flow: attract, the menu, a game, back.**
- Changes: the playable preset becomes default coinage (D1); the flow states (9.1); the
  attract poll and the write of $1A4; the inserted call in scene 1 and the menu (Q1's entries)
  by way A (D8); N credits (D3); the returns after game over and idle time (Q3); the menu block.
- Proves: both exits of attract (a press in the demo's first 244 frames and one in its own
  loop, m4x 2.1); 1- and 2-player starts; a join by a button; a lost game and the way back.
  Added: the write of $1A4 from the vblank ends attract on the port (from section 9.2); the
  idle menu returns to attract, and the late ticks at the scene builds as the menu opens and
  closes are counted (from section 9.3); after a game over with a credit left scene 1 may
  start before a body clears $1A4, and the call sends it back (from section 9.4).
- Inputs: m4f2 6; m4x 1, 2, 4; m4r 1-3, 5; S1 C1, C6, C10; Q1-Q3.
- Acceptance: `flow.py` (chip and fast): every checkpoint is reached inside its frame window
  (attract left after a press at demo frame 100 and at 1,000; the menu; a 1P start: players
  byte 1, $1A4 = N - 1; a 2P start: 3, N - 2; a join; m4x's lost game; attract again); every
  judged frame is exact (rgbself) with 0 store misses; the shown piece list holds the port's
  menu strings' glyph tiles; six work-RAM words (chip build) equal the m4x reference run's.
  Added with those items: an idle menu is back in attract inside its window; a game over
  with a credit left ends where Q3's answer puts it; the late ticks at the menu's two scene
  builds are counted and reported (no limit is set: the 4-21 overruns are M2's, m4r 5).

Outcome (2026-12-02): built by s5a-s5d2, playable build only: default coinage with N credits owned by the
HAL (SET_CRED, default 3; Starts gated on a credit: C1); the attract exit; the menu at C6's site by way A ("START
GAME" / "OPTIONS"; OPTIONS a stub until S6; idle 30 s -> attract); the join screen (500-vblank countdown "P1  JOIN
9  P2", 4x while a joined player's button is held, the joined Starts in one pass); decision 14's taps; a quit ends
in attract. `bash build/perf/m4b/s5acc.sh`: "S5 acceptance: ok" (tools/amiga/flow.py: a1200 35 checkpoints, a1200f1
21, 0 failed; keymap, inmap, pause, quit, cd32, scen_sha ok); free 22,532 / 20,648 b; late ticks at the menu's two
scene builds 1 and 1. Not judged: the six work-RAM words against m4x (its reference runs are the arcade's own flow:
no states line up); the menu's glyph tiles as a list (the store-miss scan covers every shown tile); on the fast
profile the states read from work RAM ($1A4, $588, continue, taps, name entry).

**S6 The options screen.**
- Changes: the list of section 10.3 by way A; the writes to $17D0, $17E4 / $17DA and N; the
  scheme and port-1 bytes; Defaults; the PC tool for the ADF's defaults if Q8 asks for it.
- Proves: each line drives its variable; the list fits way A's limits (section 11.2).
- Inputs: section 10.3; m4f1 3, 6; m4x 1 F1.1, F1.5; m4r 2-4.
- Acceptance: `opts.py`: for every line and value of 10.3 the settings block and the driven
  work-RAM word (chip build) equal the table after the scripted presses; a game started at
  Lives 4 has $1724 = 4; every judged frame of the list is exact, with 0 store misses.

Outcome (2026-12-02): built by s6a-s6c, playable build only: the 10 lines (CREDITS 1-6, LIVES 1-4, DIFFICULTY's four, P1 / P2
BUTTONS, PORT 1, P1 / P2 KEYS inert until S7, DEFAULTS, BACK; up / down and left / right wrap, fire steps, Esc = BACK; CREDITS
writes $1A4 at once; $17D0, $17DA, $17E4 written in every body outside a game). Look (Q9): the test screen's layout tried and
measured; option 1 (the start screen's wall x 0.35, cards removed, block centred, cursor 4 px before the labels). cd32.py SETTLE 3
after an A/B (PUAE's pad phase, not the HAL). `bash build/perf/m4b/s6acc.sh`: "S6 acceptance: ok" (tools/amiga/opts.py: a1200 77,
a1200f1 62 checkpoints, 0 failed; then s5acc); free 21,768 / 19,884 b. Not judged: the work-RAM words and the game on the fast profile (moved to fast RAM).

**S7 Redefining keys (dropped if Q5 takes the two fixed sets).**
- Changes: the redefine screen (section 8.5; m4h 4): its prompts and refusals, key names,
  the line of mapped keys that are down; the rebuild of the inverse table.
- Proves: a redefined set works and the old one is dead. Inputs: m4h 3, 4; S4; S6.
- Acceptance: `redef.py`: after a scripted redefinition of all 16 actions S4's keymap test
  passes with the new set and reports 16 of 16 old keys dead; a duplicate and Caps Lock
  leave the settings block unchanged; the judged frames are exact.

Outcome (2026-12-02): built by s7a-s7b, playable build only: the screen in the options look, opened by a keyboard select only, 8 prompts,
refusals NOT ALLOWED / IN USE across both sets, Esc cancels, the test line, the hint, DEFAULTS rebuilds the inverse table.
`bash build/perf/m4b/s7acc.sh`: "S7 acceptance: ok" (tools/amiga/redef.py: a1200 128, a1200f1 94 checkpoints, 0 failed; 14 of 14
new keys set their bit, both new Starts join, 16 of 16 old keys dead; then s6acc). Free 20,532 / 18,648 b: S7 1,236 b against
the EST. 500-600 b without drawing. Not judged: codes >= $68 (no PUAE key sends one); Caps Lock on a real keyboard (PUAE brings
LShift down early with Caps on: S8); row 8 on the fast profile (SPRBUF in fast RAM).

**S8 The real A1200 (stock first; the TF1260 is out: at most one board swap, at the end).**
- Changes: none unless a line fails. A run sheet; the ADF with FS-UAE notes for the author.
- Proves what PUAE cannot (13.6): the handshake on the real keyboard, ghosting of the
  default sets, the first pot read and K (D4), two sticks, a 2-button pad's pin 9, pin 5 if
  a device exists, a mouse left in port 1, level 2 beside Gayle. Inputs: m4h's Open; Q7.
- Acceptance: a script counts "ok" on every line of the filled run sheet (rec/hw/; filled in
  by the author, brought back by floppy); a "no" is fixed here or gets a deferred.md number.

Outcome (2026-12-03): S8 ran on the stock A1200 (rec/hw/2026-12-02a/s8.txt): 23 ok, 5 no (B1, D1-D4), 6 na. Fixed, playable
build only, `bash build/perf/m4b/s7acc.sh` "S7 acceptance: ok" and scen_sha ok after each: the how-to demo's pacing (tick end
at its two arms; 36.8 renders/s, was 20.7; 3 demos end; s8f2-s8f3); attract stills and walk-in hooked (A 35 frames vs MAME 34,
was 81); Esc quits only while paused (the intro freeze, s8t2x); mapping A (rush attacks and throws on 1-/2-button sticks,
s8t3x); "PRESS 1P OR 2P FIRE" and "NO CREDITS" (s8t4x); how-to captions in the player's controls, HOWTO_PANEL 1 (s8t5x,
s8t6x); the test line's cap and key sets A (s8t6x); the start screen's 1P / 2P markers (s8t5jx); a P2 diagnostic build
M4_DIAG (s8t1d-s8t1h). The S8b disks: build/perf/m4b/s8b/ (M4_chip 1dafb1528f4a, M4_fast f3ebfa4b5177, M4_diag eb91d3e38761;
runsheet.md, 27 lines). m2accept m4s8c (s8b/m4s8c_summary.txt): fast and fast --rgb PASS (86 jobs, 20 controls, 328
conditions), chip and chip --rgb FAIL 1 item each, play_long = deferred.md 123; m2phases +0.0 %. Open: the blink (the
diagnostic disk), the keyboard rule (H1-H5), the S8b lines on the A1200 (deferred.md 113-123).

**S9 Closing: the long run and the documents.**
- Changes: docs/hal.md (inputs, level 2, the two blocks), docs/m2.md's playable section,
  STATUS.md (items 8, 106), section 6.6's corrections, the M4 report.
- Proves: a 2-player run through the menu as far as the script's play reaches (m4x 3's sites).
- Acceptance: the menu suite (inmap, keymap, flow, opts, redef) passes on a1200, a1200f1,
  a1200f and with `--model a1200_060`; m2accept passes with the scenario SHA-1s at the
  baseline; the playable build's free bytes at = 0 are >= 19,000 b (chip), >= 17,000 b (fast).

Outcome (2026-12-04): S9 fixed S8b's findings, playable build only; `bash build/perf/m4b/scen_sha.sh` "ok (26 ADFs)" after
each. The 2P bonus freeze: a late vblank body counts the timers while main sits in a timer spin (hal.s; s9f: 2P to stage 2,
demo and stills frame-identical to S8's rule). The blink: a store gap, set "m2p" in region S4 (s9h: diag k1/k3/k4 RT_DECMISS
0, 0 Z). Port 1 JOYSTICK, markers after START GAME, the countdown ends once both joined (s9i); the how-to run hint, key sets
P1 keypad / P2 W X A D, clashing keys refused (s9j: PUAE 47 checkpoints 0 failed; D1-D4 16 chords 0 failed). N2 = deferred.md
124. s7acc: redef, opts, inmap, CD32 ok; keymap / pause / quit timing fixed by s9m (s7acc ok; see build/perf/m4b/s9m_note.md). Free chip 18532 / fast 16652 b (under
this step's 19,000 / 17,000: accepted by the author, 2026-12-04). Disks build/perf/m4b/s9/ (sha1.txt: M4_chip 0c4027e4df2e, M4_fast 274685713984, M4_diag
5829240374dc; runsheet.md, s9.txt). Waits for the A1200: the run sheet (K1-K8 keys and rule R / C, B1-B2 blink, G1-G2 bonus,
S1-S6); m2accept / m2phases (m4s9a): the lead's; open: deferred.md 113, 125-128.

Outcome (2026-12-05, S13; this closing step ran as S13, its number S9 having been reused by S9-S12's fix rounds): the
triage s13t (27 items: CLOSE 6, ACCEPT 8, CARRY M6 4 / M7 4, CHECK 2 = deferred.md 116 / 136 for the next verification
batch, DECIDE 3: the markers and the hit bars kept as built); the stock-A1200 checks since S10 = deferred.md 145.
`bash build/perf/m4b/s13acc/run.sh`: scen_sha "ok (26 ADFs)", m2map ok (25); the menu suite (flow, keymap, opts, redef, inmap)
ok on a1200, a1200f1, a1200f and a1200_060 (redef a1200_060 after a harness fix: redef a1200_060 first failed 2 of 175 checkpoints, a harness artifact (s13f: PUAE sends one Caps Lock press as down + up in one frame and the 060's menu pass missed the first; the judge fixed in tools/amiga/redef.py), then ok on all four models (s13acc/redef_all2)); m2accept m4s13:
fast and fast --rgb PASS (86 jobs, 20 controls, 328 conditions), chip and chip --rgb FAIL only play_long = deferred.md 123 (RT_DECMISS 690, 15 / 10 frames), the controls' margins as m4s12b; m2phases +0.0 %. Free chip 18,072 / fast 16,196 b (under 19,000 / 17,000: accepted by the author, 2026-12-05). Report: docs/m4.md.

| Step | Agents (docs 0.35-0.6M, code or measuring 0.9-1.9M each) | Tokens, EST. (design) |
|---|---|---|
| S1 | 1 finding (C6-C8, C10), 1 measuring (C1-C5, C9, C11) | 1.8-3.8M |
| S2 | 1 implementing; the acceptance is one script run by the lead | 0.9-1.9M |
| S3 to S7, each | 1 implementing, 1 proving | 1.8-3.8M |
| S8 | 1 docs (the run sheet); a code agent only for a failed line | 0.35-0.6M |
| S9 | 2 docs, 1 measuring | 1.6-3.1M |
| Sum | the agents; the lead's share is not estimated | 13.7-28.4M (without S7: 11.9-24.6M) |

The lead's share comes on top. In phase A it was about 0.85 of the agents' sum (agents 13.5M,
the lead 11.5M: MEASURED, 2026-12-02; m4d 4 wrote 0.7 before the writers ran). At that ratio
phase B comes to about 25-53M tokens in all (EST.).

## 16. Questions for the user

Nothing above is decided. Each question gives the proposal, the alternative and what waits.
- **Q1 What does the menu's Start lead to?** The direction names a "character-select /
  player-join screen"; the game has none (section 9.5). Proposal: the menu is the game's
  start screen with the entries "1 player", "2 players", "options"; Start leads straight to
  stage 1; the other player joins in play by a button (1 credit). Alternative A: a menu, then
  the arcade's start screen as a join screen with a port timer that waits for player 2 (EST.
  (design) 60-100 b). B: each player's own button starts him, no entries. Waits: S5.
- **Q2 Credits: how many, and what counts?** Proposal (D3; section 10.1): 1 to 9, default 3;
  every start, join and continue takes one (the game's own rule; its own display shows
  them); two players need 2. Alternative: N counts continues only; a wider range (the game
  caps at 99, m4f1 4); "Allow Continue" as an option (D9). Waits: S5 (write), S6 (line).
- **Q3 Where does the game go after a game over, and from an idle menu?** Proposal: after
  the countdown and the name entry, to attract from its start; a menu left alone for 30 s
  also returns to attract. Alternative: game over leads to the menu at once (a credit left
  does that by itself: m4x 1 F2.6, MAME); the menu never times out. Waits: S5. See 9.3, 9.4.
- **Q4 The button schemes and the default** (section 8.6). Proposal: "1 button", the default:
  fire = attack, up + fire = jump, down + fire = back attack, and a second button, where one
  exists, = jump; "2 buttons": fire, second = jump, both together = back attack; "3 buttons":
  as wired. Its known price: a punch while walking up becomes a jump (m4h 5, from memory).
  Alternative: m4h 5's other schemes (8.6); default "2 buttons". C7 may change it. Waits: S3.
- **Q5 The keyboard: default sets, fixed keys, remapping** (sections 8.4, 8.5). Proposal:
  player 1 cursor keys + Right Alt / Right Shift / Right Amiga, Start = Return; player 2
  keypad 8 4 6 5 + Left Shift / Left Alt / Ctrl, Start = Tab (m4h 3: ghosting NOT checked);
  P = pause and Esc = quit to the menu, both only if S1 C3, C8 confirm the mechanism; a
  redefine screen (S7). Alternative: a letter cross on the left for player 2; two fixed sets
  only (saves S7: 1.8-3.8M tokens, EST. 500-600 b); no pause or quit key. Waits: S4, S7.
- **Q6 Port 1 with a mouse in it.** A mouse moves the same register and its left button is
  port 1's fire (m4h 1, HRM); by D4 a button of a player who is out is his Start, so a click
  would join player 2 and take a credit. Proposal: port 1 counts only while player 2 is in
  the game (he enters by the menu's 2-player start or his Start key); an options line sets
  "joystick" (always read). Alternative: always read; off until switched on. Waits: S3, S6. See 8.2.
- **Q7 Which controllers exist for the tests, and is the CD32 pad's protocol wanted?** A
  second joystick, a 2-button pad, a CD32 pad, anything with a button on pin 5? Proposal: the
  protocol stays out of M4 (D7; section 8.7) and S8's run sheet is written for what exists.
  Alternative: a step after S8 (1.8-3.8M tokens, EST. 120-160 b, the pad needed). Waits: S8.
- **Q8 Saving the settings** (section 12.2). Proposal: not in M4: changes hold until
  power-off, the defaults are built in, and a PC tool patches the defaults in the ADF (in
  S6); the real save comes with M6's trackloader. Alternative: own floppy code now (m4h 7a:
  EST. 1.1-1.3 KB, chip buffers borrowed from a renderer cache, a save of 1.5-2 s with
  interrupts off; one step more); or a save through a reset and the bootblock (m4h 7b: a
  save is a reload; needs a hardware test). Waits: S6; a possible step.
- **Q9 The look of the options screen** (section 11.3). The direction says it "may look like
  the arcade's own in-game DIP screen". Proposal: the port's own list in the game's small
  font over the start screen's picture (way A; section 10.3). Alternative (ii): the test
  screen's layout and palettes redrawn by way A: about 260 of the 318 entries with nothing
  else on screen (m4r 4). Alternative (i): the arcade's screen itself: it never ran on the
  port (m4r 4); a trial build comes first (one more claim in S1). Waits: S6; S1 for (i).

## 17. Risks and open facts

| Open fact or risk | Label today | Met first in |
|---|---|---|
| The vblank write of $1A4 ends attract on the port | MAME only (m4x 1 F2.1) | S5 |
| Game over, credit left: scene 1 may start before $1A4 clears | (design; m4x 1 F2.6) | S5 |
| A Start word held for one body may be missed by a long pass of main | (design) | S3 |
| The inserted call's site in scene 1; a Start there with no credit | not read | S1 C1, C6 |
| How the fight code takes buttons; the scheme list | not read; no source (m4h 5) | S1 C7; Q4 |
| Pause by withholding the vblank body; quit by clearing $1A8 | (design), not run | S1 C3, C8 |
| Nothing writes the INPUT page beyond its 8 bytes | not checked (m4p Open) | S1 C9 |
| HAL code calling the image, reaching work RAM (fast) | in no note; EST. (m4p 3) | S1 C10 |
| The menu's speed: 24.55 renders/s is M2's, of 2026-11-21 | MEASURED then (m4r 6) | S1 C11 |
| Way A's room for a 10-line list (318 entries, 335 cache units) | EST. (m4r 3 A; 10.3) | S6 |
| A scene build as the menu opens or closes: 4-21 tick overruns | MEASURED (m4r 5) | S5 |
| The attract sequence in the playable build (never shown today) | READ (m4r 5) | S5 |
| The key path's last step in PUAE (SDR, level 2) | MEASURED up to the queue (m4h 8) | S4 |
| PUAE takes cursor keys for a RetroPad by default | READ, not tried (m4h 8) | S2 |
| The handshake's length; $F9 / $FA after the takeover; Gayle on level 2 | HRM (m4h 2) | S8 |
| Ghosting and the A1200's key matrix | not known (m4h 3) | S8; the A500's: M8 |
| POTGO: the first read, the charge time K, whether a re-write is needed | HRM (m4h 1) | S8 |
| Pin 5 (Button 3 on a stick) | MEASURED: not in PUAE (m4h 8) | S8, if a device exists (Q7) |
| A mouse left in port 1 | HRM (m4h 1) | S3 (the rule), S8 |
| The 13 later join sites, between-stage scenes, the ending; P2 | never run (m4x 3) | C4; S9 |
| m2play before the start: 1-6 title frames, none can fail a run | READ (m4p 5) | S2 |
| The free bytes are of 2026-12-01; m2map takes no profile | MEASURED then (m4p 3) | S3 |
| build/m2's store and ADF are of 2026-11-21 (22 + 13 glyphs missing) | MEASURED (m4r 2) | S2 |
| The continue countdown: a press is Start (D4), no hurry (4.4) | (design consequence) | S3, S5 |

Last row: a held button hurries the continue countdown (section 4.4); by D4 a new press of a
player counting down is his Start: with a credit left a press continues, and the countdown
cannot be hurried without continuing. Where two notes disagree, m4d 8 names the one followed.

## 18. What M4 leaves to M5, M6, M8

None of this is designed here. M7 is not touched: M4 leaves the render path as it is.
- M5 (sound): the demo-sound option ($17D6 and the mute path, m4f1 3), menu sounds, sound test.
- M6 (trackloader): saving the settings and the disk check (m4h 7); an overlay's loader.
- M8 (A500): the room (the menu-only share as an overlay: 12.3; m4d 5), keyboard, CPU cost.

## 19. The author's decisions (2026-12-02)

The author answered section 16's questions on 2026-12-02. Where this section differs from
sections 0-18, this section holds; the steps of section 15 are carried out with these
changes. "(reading)" marks the lead's reading of an answer, for the author to correct.

- **Q1: a menu, then a join screen** (alternative A, in the author's form). The menu has
  "start game" and "options". "Start game" leads to a join screen: the arcade's start screen
  with its two characters, on which either player or both press a button to join. After a
  countdown of about 10 s the game starts with those who joined; a player who has joined can
  hurry the countdown by pressing the button again, repeatedly or held. Player 2 may start alone, if
  the arcade game allows it: section 4 reads that it does (the start takes the Starts that
  are down in one pass); S1 confirms it in MAME (a new claim, C12). (reading) The countdown
  starts when the screen opens; if nobody has joined at its end, the menu returns. Each join
  takes one credit.
- **Q2: 1 to 6 shared credits, default 3** (an even cap, fair to two players). Every start,
  join and continue takes one, as proposed.
- **Q3: as proposed.** After the countdown and the name entry the game returns to attract; a
  menu left alone for 30 s returns to attract.
- **Q4: as proposed, with one change.** "1 button" is the default (fire = attack, up + fire =
  jump, down + fire = back attack; a second button, where one exists, = jump); "3 buttons" is
  as wired. "2 buttons" changes: both buttons together = jump, so that a mistimed press gives
  a standing attack and not a jump (the author names Double Dragon II on the NES). (reading)
  Button 1 = attack, button 2 = back attack.
- **Q5: keys.** Player 1 as proposed. Player 2's default is a letter cross on the left
  (variant B of 8.4; the keypad is too close to player 1's keys), still to be checked for
  ghost patterns by the key test of 8.5. The redefine screen is wanted (S7); it must prevent,
  or at least warn of, a key given to two functions. P = pause and Esc = quit as proposed.
- **Q6: as proposed.** Port 1 counts only while player 2 is in the game; an options line
  sets it to "joystick".
- **Q7: the CD32 pad is in M4** (D7 is reversed). The author has one 1-button and one
  2-button joystick today and will look for a CD32 pad: the protocol is implemented and
  proven on the emulator now (one step more: EST. (design) 1.8-3.8M tokens, 120-160 b); its
  lines of S8's run sheet wait for the pad. No device with a button on pin 5 exists here.
- **Q8: no saving.** Settings hold until power-off; the defaults are built in. (reading) The
  PC tool that patches the defaults in the ADF is dropped too. Nothing is planned for M6
  either: one day an OS-friendly executable, better still a WHDLoad one, will save the high
  scores, and nothing else. Section 18's M6 line on saving is void.
- **Q9: alternative (ii) is tried.** The options screen takes the arcade test screen's
  layout and palettes, redrawn by way A with nothing else on screen (m4r 4: about 260 of the
  318 entries). (reading) If S6 finds that the port's lines do not fit, it falls back to the
  proposal's list over the start screen's picture and reports it.
- **The continue countdown** (section 17's last row): put to the author with the questions,
  not answered. Until the author rules, the design's consequence stands: with a credit left
  a press continues.

Changed by these decisions: D2 and section 9.3 (the menu's entries; the join screen and its
countdown are new work in S5), D3 and 10.1 (the range), D5 and 8.4 (player 2's set), D6 and
8.6 (the 2-button scheme), D7 and 8.7 (a CD32 step), D8 and 10.3 / 11.3 (the layout), D10 and
12.2 (no patch tool), the cost table of 12.3 (the CD32 bytes; the join screen's 60-100 b,
EST. (design)), and section 15's table (one step more).

**Added after S1 (the author, 2026-12-02, morning).** S1 found (C7, REFUTED) that Button 2 + Button 3 in
one main pass is a fourth move, the crowd-control move (it costs energy: $848 > 0), which no scheme of Q4
reached. The author's answers (proposals of s1d_note section 1, taken except the 1-button one):
- 3 buttons: as wired. 2 buttons: as Q4 above; down + both buttons = the fourth move. A second button on
  pin 9 in the 1-button scheme stays jump; down + it = the fourth move. Every scheme: a key as well.
- 1 button (replaces Q4's 1-button line; the author's second answer of the same morning): fire alone =
  punch (Button 1); up + fire = the high jump (Button 2), and fire during the jump = the jumping kick if the
  arcade works that way; up + forward / up + back + fire = the jump forward / backward; forward or back +
  fire = the somersault kick (Button 3 with a side held); down + fire = the kick (Button 3 with no side
  held); fire held = the fourth move. The hold may start while the player is down: the move comes once the
  hold is long enough and the player can act (a press in a state that cannot act is lost: s1d). S3
  confirms each button's moves in the arcade (s1d: Button 2 = the jump is EST.), whether the jump follows
  the stick's side (then no facing is needed), and the hold's length, before wiring them.
- The continue countdown: decided as the design's consequence: with a credit left a press continues.
- The continue countdown, hurried (the author, 2026-12-02, for S5): a tap of left or right on the counting
  player's own stick hurries it. The HAL turns each tap into Button 1 held for about 25 frames, the arcade's
  own hurry (S1 C4: 1 count per 25 frames), so one tap takes one count off. Up and down do nothing; the other
  player's stick never touches it; fire still continues while a credit is left, and with no credit fire
  hurries too. S5's flow test covers it.

**Added during S6 (the author, 2026-12-02, evening).** Q9's outcome: the arcade test screen's layout was tried and
measured; after a comparison sheet the author chose option 1: the start screen's wall stays, darkened, the cards go,
with decisions 16 and 17: "move the cursor next to the labels"; "center the text better".

**Added after S8 (the author, 2026-12-03).**
- How-to: option 1: the captions name the player's own controls (one line when both BUTTONS settings agree, a 1P and a
  2P line when they differ); the demo keeps the arcade's moves.
- How-to panel: rule 1 (HOWTO_PANEL = 1): the stick + buttons panel only when both players are on 3 buttons; when it is
  hidden, the caption and our lines move up onto the dark band.
- Mapping A: in a rush, 1-button fire + side = running attack 1 and 2-button J = running attack 2; while holding, fire
  or J = Button 1 (the throw).
- The coin line reads "PRESS 1P OR 2P FIRE"; the countdown's line with no credit left reads "NO CREDITS".
- Key sets A: player 1 the cursor keys, player 2 keypad 8 / 5 / 4 / 6 (buttons as before).
- Esc quits only while paused (P first).
- The start screen flashes the arcade's 1P / 2P markers; a player who joins gets his marker steady (not the arcade's
  rule: built as the author asked).

**Added in S9 (the author, 2026-12-03/04).**
- Port 1: default JOYSTICK (was AFTER JOINING, Q6: a second player expects to join by pressing fire); the option line
  stays.
- The start screen's 1P / 2P markers only after START GAME (not on the menu or the options screen); the join countdown
  stops once both players have joined (the arcade has no withdraw: s9d 3).
- How-to: a "tap a side twice to run" hint under the run demo's caption (phase 10), on 1 and 2 buttons.
- Key sets (replace sets A): player 1 keypad 8 / 5 / ( / slash = up / down / left / right (REPLACED after S9's
  hardware run: the cursor keys, below), Right Alt / Right Shift / Right Amiga, Start Return; player 2 W / X / A / D
  (S does nothing), Left Shift / Left Alt / Ctrl, Start Tab. No chord of the two sets puts two keys on one matrix row
  (rules B, C and R hold: deferred.md 113); WASD was refused: S, A and D share one row (the down diagonals lost).
- Redefining stays; a clashing key is refused: one on a matrix row with a key it can be held with (the player's other
  axis and buttons, the other player's keys; modifiers always accepted). The prompt line shows "CLASHES WITH LEFT"
  (own role) or "CLASHES WITH P1 UP" (the other player's; at most 21 glyphs) for about 2 s, then asks again.
  Changed after S9 (the author, 2026-12-04; deferred.md 129; s9n, s9n2): only own clashes are refused ("CANNOT BE
  HELD WITH LEFT", the full line name, 28 glyphs at most); a clash with the other player's keys is taken with a 2 s
  warning ("TAKEN  JAMS P2 UP IN 2P"); an in-use refusal names the owner's role ("IN USE BY P2 UP"). Esc at any
  prompt, START included, cancels without taking the key (it was saved as START: s9v).
- The blink's store: all 23 missing player frames (468 tiles, ~20.3 KB) in a playable-only set "m2p", in a new store
  region S4 in the image's fill hole at $057700 (35 KB, not written in play: MAME to stage 2); the scenario builds
  stay byte-identical; M5's room (S3) untouched.

**Added after S9's hardware run (the author, 2026-12-04; S10).**
- The bonus-round quit (S9 run G1 / G2: P + Esc in a 1P or 2P bonus round did not quit): at once, as in a stage. Phase
  $50's step at $0004CA calls a HAL helper (register arguments) that takes phase $20's quit, to the attract, when Esc
  was pressed; about 70 b (s10i1; deferred.md 130).
- The start screen holds for 50 frames (about 1 s) after the join when someone joined: only the joined players'
  markers show, steady; input is ignored; then the game starts as before (s10i2, about 48 b). With it, P / Esc first
  failed in the following game in PUAE (s10x); s10x3 found the cause in the harness (m2play.py's scripted fire hold
  and absolute poke frames, shifted by the hold; hal.s unchanged) and fixed it there (deferred.md 136).
- Back from OPTIONS, the menu's cursor is on START GAME (s10i2, -2 b).
- Player 1's default keys are the cursor keys (replace S9's keypad keys): matrix rows left 1, right 2, down 3, up 5;
  the buttons on their own lines as before; Start (Return) and player 2's set unchanged; DEFAULTS restores them
  (s10i3, 0 b). The cursor keys share matrix rows with player 2's keys: accepted ("If two players then experience some
  dead inputs, so be it: it is far more likely that at least one player will be using a controller").
- The redefine screen: re-entering the default keys gives the 2 s "TAKEN  JAMS P<n> <role> IN 2P" warnings for the
  shared rows (the S9 change above); nothing is refused (s10i3's clash.py sim). Free bytes chip 18300 / fast 16424.

**Added after S10's hardware run (the author, 2026-12-04; S11).**
- O1 (S10 run, rec/hw/2026-12-04a/s10.txt: 18 ok, 2 no) was a request, agreed: button 2 = back, as on consoles. It
  does what Esc does: OPTIONS BACK (the menu, the cursor on START GAME), the redefine screen cancel; any player's (a
  stick's second fire = pin 9, a CD32 pad's blue (green too), a button-2 key); a fresh press only (held while a screen
  opens: nothing until pressed again); at a key prompt the button-2 key is captured and a port's button 2 cancels; on
  the test line the button-2 key is a plain key (its name shown), a port's does nothing, Esc leaves (s11i, s11i2). As
  built, button 2 still selects on the top menu (spec: nothing) and joins on the join screen, where Esc does nothing
  (deferred.md 137; S11 run sheet B3, B6).
- The in-game join (S10 S4: P1 "joined in automatically as soon as it went ingame"): it now needs a fresh press. An
  unjoined player's in-game latch carries its vblank stamp and expires after 50 vblanks; presses in the 1 s hold do
  not latch; a fresh press in play joins in 0-2 frames, with a credit (s11i2 jn.py; flow.py S1-S3 ok).
- M1, the pad (the 1P round's strength-meter pad, entries $0-$7, at the 2P results): not reproduced in PUAE or MAME
  (verdict (c); deferred.md 132; S11 sheet M lines). Free chip 18220 / fast 16344 (S10 18300 / 16424); s11acc: "S11 acceptance: ok".

**Added after S11's hardware run (the author, 2026-12-05; S12).**
- S11 run (rec/hw/2026-12-05a/s11.txt, TF1260 only): 10 ok, 2 no. M1 / M2 were not the pad: the author's video
  M2_bonus_end.mp4 shows ONE frame (5.555 s) of the 1P round's tester over the 2P results, just before stage 2's map.
- First try, reverted: an SNS_VERTB gate (fallback snapshots only while main sits in a wait loop; s12x-s12x4); the
  A1200 (rec/hw/2026-12-05b/s12.txt): M1 / M2 no, the tester for 4 video frames (S11: 1); R1 ok. Not on the path.
- Path (s12f3): the TICK-END snapshot (r_tickend / r_estart; scroll from the game's globals) of the tick that zeroes
  the FG Y global ($198(a5), $0004F2) and sets $170 := 3 ($000508), one tick before the VRAM / sprite clear: the
  results' VRAM and sprites with the map's scroll. The arcade latches the scroll a frame later: never pairs them.
- Rule (s12x5): r_scut (src/hal/r_main.s, playable build only): a tick-end or early-start snapshot is not committed
  while a scroll global differs from MAP_ARC_SCROLL by more than 64 px per axis (R_SCUTMAX; normal play max 18 px);
  after 4 cut ticks in a row it commits anyway (R_SCUTN). One skip per bonus switch, 0 in 1P / 2P 7600-frame games.
- Proofs (PUAE, s12x/r.py GRAB=4700-4830): fast k2880 / k2900 / k2920: HEAD shows the tester at k2880 and k2900,
  the rule at none (results -> map); chip a1 / k2880: no tester, the map's frame unchanged. Free chip 18,072 / fast
  16,196 (S11 18,220 / 16,344); s11acc: "S11 acceptance: ok" (S5-S7 chain ok, flow idle-menu 1516 frames as HEAD); m2accept m4s12b: fast / --rgb PASS (86 jobs, 20 controls, 328 conditions), chip / --rgb FAIL only play_long = deferred 123 (RT_DECMISS 690, 15 / 10 frames; controls' margins as S11); m2phases +0.0 %; the A1200 decides (S12b sheet M1-M3).
