# Recording a 2-player game alone (P2 helper)

The busy late stages (5 and 6) have no 2-player data yet: `rec/inp/full2.inp` is a 1-player
game, and its idle P2 joins only in the final room (analysis/full2-coverage.md, section 9). This
page explains how to record a 2-player game alone: you play P1 in MAME, and a deterministic Lua
bot, the **P2 helper**, plays P2. The recording replays exactly, so every MAME probe of the
full2 analysis can run on it.

Files:

| File | What it is |
|---|---|
| `tools/mame/play.py` | launcher: `record`, `practice`, `verify`, `selftest` |
| `tools/mame/lua/p2_helper.lua` | the P2 helper (parameters and RAM addresses in its header) |
| `tools/mame/lua/chain.lua` | loads several Lua scripts in one MAME session (helper + probe) |
| `tools/mame/run.py --p2` | headless replay with the helper, for the analysis probes |

## 1. Record

Stop any background MAME or emulator jobs first. The recording session opens a MAME window and
takes the keyboard.

```sh
tools/.venv/bin/python tools/mame/play.py record duo1            # full screen
tools/.venv/bin/python tools/mame/play.py record duo1 --window   # in a window
```

- **Name.** `duo1` is the recording name; use letters, digits, `-`, `_`. The launcher writes
  four files to `rec/inp/` and refuses a name that already exists:

  | File | Content |
  |---|---|
  | `duo1.inp` | MAME's input recording (your inputs; P2 appears idle in it) |
  | `duo1.p2.json` | sidecar: helper version and SHA-256, parameters, config, log summary |
  | `duo1.p2log` | what the helper pressed for P2 at every vblank, plus RAM checkpoints |
  | `duo1.p2_helper.lua` | a copy of the helper that made the recording |

  Keep the four files together. A replay needs all of them.
- **Configuration.** The session uses the same setup as the earlier recordings: `rec/cfg` (Free
  Play), the driver's default DIPs (2 lives, Easy, continues allowed), and the ROMs in `arc/`.
  The cfg directory is copied, so `rec/cfg` is never modified. MAME reads no `mame.ini`
  (`-noreadconfig`), so the key mapping is MAME's default.
- **Controls (MAME defaults):**

  | Key | P1 action |
  |---|---|
  | arrow keys | walk (up/down = depth) |
  | Left Ctrl | Button 1: attack (repeat for combos) |
  | Left Alt (Option) | Button 2: jump |
  | Space | Button 3: back attack |
  | Left Ctrl + Left Alt | special attack |
  | `1` | start, and continue after a game over |
  | `P` | pause (safe) |
  | `Esc` | quit and close the recording |

- **Free Play.** Press `1` at the start screen. Once the stage is under way (play phase, at
  least 1.5 s after P1 started), the helper presses P2's start and P2 joins. When P2 loses its last life, it continues by itself. It
  stops joining and continuing when 30 or fewer credits are left, so P1 always keeps credits
  (Free Play starts with 99).
- **What to play.** Ideally the whole game (about an hour). At the very least, play stages 5
  and 6 with both players in action: these are the stages the analysis needs. When P1 loses,
  continue with `1`. The P2 keys on the keyboard do nothing; the helper owns P2.
- **What breaks a recording.** MAME's input recording only records inputs, so during a
  recording do **not** use any of these:
  - save or load states (`F7`, `Shift+F7`);
  - rewind;
  - soft or hard reset (`F3`, `Shift+F3`);
  - DIP or input changes in the `Tab` menu.

  Pausing, throttle changes and frame skipping are safe. A small note at the bottom left of the
  screen shows that the helper is active. It is drawn by MAME's UI layer, not by the game.

When MAME closes, the launcher completes the sidecar and prints the verify command.

**Practice without recording.** This mode writes nothing to `rec/`:

```sh
tools/.venv/bin/python tools/mame/play.py practice [--window]
```

## 2. Verify (one command)

```sh
tools/.venv/bin/python tools/mame/play.py verify rec/inp/duo1.inp
```

The verify command:
- replays the recording headless with the stored helper and parameters, through
  `tools/mame/run.py` with SDL dummy drivers (no window);
- compares P2's inputs at every vblank and the RAM checkpoints with the recording;
- prints `OK: the recording replays exactly` (exit code 0), or the first mismatching vblank;
- prints P2's statistics.

It runs at about 14x real time, so a one-hour game takes about 4-5 minutes.

## 3. Run the analysis on a 2P recording

Every probe runs through `tools/mame/run.py` with `--p2`. This option:
- loads the helper first, with the sidecar's parameters, then the probe given with `--lua`
  (`tools/mame/lua/chain.lua` chains them);
- checks the replayed P2 log against `duo1.p2log`. The result is in `<out>/p2verify.json`;
  run.py prints `P2 log MATCHES ...` and exits with code 3 on a mismatch;
- writes `<out>/p2stats.json`.

If `tools/mame/lua/p2_helper.lua` changes later, run.py uses the stored copy
`duo1.p2_helper.lua`. It picks the file by its SHA-256 in the sidecar.

The full2 analysis scripts (`tools/analysis/full2_*.py`) read and write `build/full2/`. To keep
the 1-player results, move them aside while the 2P pipeline runs, then swap back. The commands
below are those of analysis/full2-coverage.md, section 11, with `--p2` and the 2P recording.
They are written out in full, so they also work in zsh, which does not word-split `$VAR`.

```sh
PY=tools/.venv/bin/python
I=rec/inp/duo1.inp          # set --seconds above the recording's length (verify prints it)
mv build/full2 build/full2-1p && mkdir -p build/full2

# MAME runs (headless; at most 4 at once; each about as long as for full2)
FULL2_SNAP_EVERY=1200 $PY tools/mame/run.py --p2 --lua tools/mame/lua/full2_timeline.lua --frames 0 --seconds 4000 --playback $I --cfg-from rec/cfg --out build/full2/timeline -- -exit_after_playback
CPU_SNAP_EVERY=0      $PY tools/mame/run.py --p2 --lua tools/mame/lua/cpu_frames.lua    --frames 0 --seconds 4000 --playback $I --cfg-from rec/cfg --out build/full2/cpu -- -exit_after_playback
VIDEO_SNAP_EVERY=1800 $PY tools/mame/run.py --p2 --lua tools/mame/lua/video_capture.lua --frames 0 --seconds 4000 --playback $I --cfg-from rec/cfg --out build/full2/video -- -exit_after_playback
MUG_GFX_BOT=          $PY tools/mame/run.py --p2 --lua tools/mame/lua/gfx_usage.lua     --frames <recording frames> --seconds 4000 --playback $I --cfg-from rec/cfg --out build/full2/gfxusage
$PY tools/mame/run.py --p2 --lua tools/mame/lua/sound_log.lua --frames 0 --seconds 4000 --playback $I --cfg-from rec/cfg --out build/full2/sound -- -exit_after_playback
# windowed probes work the same way, e.g. the polling-loop scan:
FULL2_FROM=<from> FULL2_SCRIPT=tools/mame/lua/cpu_pollscan.lua $PY tools/mame/run.py --p2 --lua tools/mame/lua/full2_window.lua --frames <to> --seconds 4000 --playback $I --cfg-from rec/cfg --out build/full2/poll_x -- -exit_after_playback

# analysis (unchanged)
$PY tools/analysis/full2_timeline.py
$PY tools/analysis/full2_cpu.py --amiga
$PY tools/analysis/video_analyze.py build/full2/video
$PY tools/analysis/full2_video.py blit && $PY tools/analysis/full2_video.py report && $PY tools/analysis/full2_video.py scroll
$PY tools/analysis/full2_gfx.py
# sound and code: as in full2-coverage.md section 11 (full2_sound.py needs sound_inv/commands.json first)

# keep the 2P results as build/duo1 and restore the 1P ones
mv build/full2 build/duo1 && mv build/full2-1p build/full2
```

Notes for reading the results:

- The **players byte** `$1C01A9` (column `pl` of the timeline, 3 = both players) marks the
  2-player frames.
- `full2_timeline.lua`'s `inputs.csv` reads the input ports through MAME's input system, so it
  never sees P2's presses. P2's inputs are in `<out>/p2log.txt` (`<vbl> <frame> <bits>`; bits
  01 right, 02 left, 04 up, 08 down, 10 B1, 20 B2, 40 B3, 80 start).
- The helper adds three write taps and a little Lua per vblank. Replays run about 15 % slower
  (about 14.5x instead of 17x real time headless).

## 4. How the helper works

- **Inputs.** A read tap on `$180002-$180003` replaces IN1's low byte, which holds P2's
  joystick, buttons and start (active low; layout in m1-reference.md section 2). IN1's DIP bits
  and all of IN0 (P1) pass through. The tap changes only what the 68000 reads, so the `.inp`
  holds your real inputs and an idle P2. That is why a replay must run the same helper with the
  same parameters, and why the sidecar and the P2 log exist.
- **One decision per game vblank.** The helper decides at the IRQ entry: the read of the level-6
  vector `$000078`, the same "vbl" as in m1-reference.md. Its inputs are:
  - the vbl count;
  - P1's port as MAME presents it (live when recording, from the `.inp` when replaying);
  - work RAM;
  - a seeded xorshift PRNG, advanced once per vbl.

  It uses no wall clock and no frame callbacks (MAME calls those while paused too).
- **RAM through a shadow.** The helper never reads work RAM directly. Write taps keep a copy of
  the ranges it uses. Direct reads are not reliable here:
  - `read_direct_*` returns 0 for addresses under another script's read tap (`cpu_frames.lua`,
    `cpu_pollscan.lua` and `code_cov.lua` have such taps);
  - `read_u16` would trigger those taps.

  With the shadow, a replay that runs a probe decides exactly as the recording session did.
  Measured: identical with `cpu_frames.lua`, `full2_timeline.lua`, `full2_window.lua` +
  `cpu_pollscan.lua` (which taps the credit counter), and `code_cov.lua` with work-RAM taps. A
  test mode (`P2_SHADOW_CHECK=1`) compares the shadow with RAM every 60 vbls: 0 differences in
  6,000 vbls of 2-player play.
- **Work RAM used** (found with headless probes on full2 and scripted runs; the actor table
  layout is in analysis/code-map.md section 7.3):

  | Address | Meaning |
  |---|---|
  | `$1C01A9` | players in the game, bit 0 = P1, bit 1 = P2 |
  | `$1C01A4` | credits (99 under Free Play) |
  | `$1C0194` | camera x (world x of the view). In stage 4, `$1C0192` is a different value (parallax) |
  | `$1C171C` / `$1C171E` | P1 / P2 score ÷ 100 |
  | `$1C1724` / `$1C1726` | P1 / P2 lives |
  | actor field `$1C0488` | x (world, signed) |
  | actor field `$1C0548` | ground y (depth). `$1C0508` is the drawn y, which rises during a jump |
  | actor field `$1C0588` | active: 1 = in play. For players, 4 = out of lives (continue countdown) |
  | actor field `$1C0608` | class: slot 0 = P1, slot 1 = P2 (1 when present); 5 = enemy (slots 11-23); 2/3 = held or thrown items; 4 = floor items; 6 = props |
  | actor field `$1C0708` | facing (bit 7 = left) |
  | actor field `$1C0848` | health (players start at 192; HUD copy at `$1C17E6`) |

  Actor fields hold 32 words, one per slot (field + 2 × slot). The scene code D6 and the phase
  D5 are read at the main-loop tick (write of 1 to `$1C17AC`), as `full2_timeline.lua` does.
  P2 joins only during the play phase (D5 = $20).
- **Behaviour (mode `bot`).** P2:
  - joins and continues by pressing its start, but only when needed. Measured: start pulses
    while P2 is playing change nothing (work and sprite RAM and every per-vbl player value are
    identical with and without them).
  - picks the nearest live enemy on screen within the leash distance of P1, walks to attack
    range on the enemy's depth line, faces it, and attacks with punches. Sometimes it uses a
    jump attack, the special (B1+B2), or a back attack.
  - holds its fire when P1 is in the line of attack. **P2's punches hurt P1** (measured: P1
    loses health and the combo knocks P1 down).
  - takes the far side of an enemy that P1 is fighting (pincer).
  - with no enemy near, follows P1 at about 56 px and copies P1's buttons 6 vbls later (meant
    for the bonus scenes, where both players punch; not checked in detail).
  - jumps now and then while walking, and escapes after 45 vbls without moving.
- **Fallback modes:** `mode=shadow` (P1's inputs delayed by `delay` vbls, plus an attack every
  `attack_every` vbls) and `mode=idle`. Parameters go through `--params` (play.py) or
  `--p2-params` (run.py) as `k=v,k=v`. Unknown keys stop the helper with an error. All
  parameters are listed in the helper's header.

## 5. Tests (headless)

```sh
tools/.venv/bin/python tools/mame/play.py selftest [--frames 6000] [--behaviour-frames 36000]
```

The selftest (results in `build/p2helper/selftest/`):
1. **Records** 6,000 frames with `-record`, with the helper on. P1 presses full2's P1 inputs
   through MAME's input fields (`ioport field:set_value`), so the `.inp` stores them like keys.
2. **Replays** the recording twice and compares:
   - work RAM and sprite RAM hashes at 12 points;
   - the P2 log at every vbl and its 10 RAM checkpoints;
   - the P2 statistics.

   All must be identical.
3. **Behaviour:** replays full2.inp with the helper twice (the game diverges from the original,
   which is fine). It checks that the two runs are identical and that P2 is active.

Results (2026-11-20, MAME 0.289, helper 1.0, default parameters):

- **Record → replay:** both replays were identical to the recording. That covers work and
  sprite RAM hashes at 12 vbls, P2's inputs at all 6,000 vbls, the 10 log checkpoints and the
  P2 statistics. A replay with a different seed is caught: the first difference is at vbl 630,
  and run.py exits with code 3.
- **With probes chained:** the replays of the test recording match with `cpu_frames.lua`,
  `full2_timeline.lua`, `full2_window.lua` + `cpu_pollscan.lua` and `code_cov.lua`
  (`CODE_TAPS=io,ram`).
- **Behaviour** on full2's P1 inputs over all 199,089 frames, two identical runs:

  | Measure | Value |
  |---|---|
  | game reached | stage 6a ($60) when the inputs end. P1's inputs no longer fit the game, so P2 carries much of it |
  | P2 in play | 198,439 of 199,088 vbls (99.7 %). Both players in play 121,116 vbls (61 %) |
  | stage 5 ($50-$52) | 73,348 vbls, P2 in play in 73,309 of them |
  | joins / continues / deaths | 1 / 33 / 66 (34 start presses; credits never below the reserve) |
  | hits taken | 1,030 (health lost 12,738) |
  | attacks | 4,202 (76 per minute of play). Specials 309, back attacks 248, jumps 861 |
  | score gained by P2 | 1,639,900 |
  | distance to P1 | mean 77 px. 0-31 px 22 %, 32-63 25 %, 64-127 35 %, 128-191 14 %, 192+ 4 % |
  | off screen | 1,292 vbls (0.6 %) |
  | stuck escapes | 153 |
  | P1 hits while P2 was close and no enemy was | 52 of 464 (an upper bound for friendly fire) |

## 6. Troubleshooting

- **`verify` reports a mismatch.** Check the following:
  - Was a save state, rewind or reset used during the recording?
  - Was the recording made with a different MAME version? The sidecar has a `mame` field.
  - Is a sidecar or helper copy missing or edited?

  Every run.py `--p2` replay prints which helper file it used.
- **P2 never joins.** P2 needs Free Play (`rec/cfg/mugsmash.cfg`) and more than 30 credits.
- **A different helper behaviour.** Record with new parameters (for example
  `play.py record duo2 --params follow=40,seed=3`). Existing recordings keep theirs.
