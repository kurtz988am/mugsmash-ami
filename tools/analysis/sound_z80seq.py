#!/usr/bin/env python3
"""Static analysis of the Mug Smashers Z80 sound driver data (an
OPM/MSM6295 sequencer driver).

Reads the user's audiocpu ROM through tools/roms.py and writes, under
build/sound/ (never commit: ROM-derived):
  commands.json   per sound command: kind (music / stop / oki / control),
                  tracks, simulated intro + loop length, notes, patches
  commands.txt    the same, human readable
  patches.json    every FM patch referenced by the music (decoded fields)
  events/<cmd>.json   per-music note event stream (tick, channel, pitch, patch,
                  volume) from the simulation - input for a future converter

Driver facts used (see docs/analysis/sound.md for the full description):
  * command table at $1002, 4 bytes/entry: rel16 (from $1000), priority, type
      type 0   -> YM sound: list of [channel, music flag, rel16 (from field)] , $FF
      type $FF -> OKI phrase: [phrase, attenuation, priority]
      type $FE -> OKI phrase sequence      other -> control macro
  * channel bytecode: $00 nop, $01-$7F set length, $80-$BF note (low 5 bits =
    semitone over octave base + transpose; bit 5 -> one flag byte follows),
    $C0-$EB commands (jump table at $08AC).
  * the sequencer runs on YM2151 timer B IRQs (reg $12 = $DD -> ~99.9 Hz);
    music channels only step when the tempo accumulator ($8214 += tempo $8213)
    overflows; tempo is $78 at song start.

  tools/.venv/bin/python tools/analysis/sound_z80seq.py [--out build/sound]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

YM_CLOCK = 3_579_545
TIMER_B_VALUE = 0xDD                      # written once at init (reg $12)
TICK_HZ = YM_CLOCK / (1024 * (256 - TIMER_B_VALUE))   # ~99.875 Hz

# operand sizes for $C0-$EB (bytes after the opcode); jumps handled separately
OPLEN = {0xC0: 1, 0xC1: 1, 0xC2: 1, 0xC3: 1, 0xC4: 1, 0xC5: 1, 0xC6: 0, 0xC7: 0,
         0xC8: 1, 0xC9: 1, 0xCA: 1, 0xCB: 1, 0xCC: 1, 0xCD: 1, 0xCE: 1, 0xCF: 0,
         0xD0: 1, 0xD1: 1, 0xD2: 1, 0xD3: 1, 0xD4: 0, 0xD5: 0, 0xD6: 0, 0xD7: 1,
         0xD8: 0, 0xD9: 0, 0xDA: 1, 0xDB: 1, 0xDC: 0, 0xDD: 0, 0xDE: 0, 0xDF: 2,
         0xE0: 2, 0xE1: 2, 0xE2: 0, 0xE3: 1, 0xE4: 3, 0xE5: 3, 0xE6: 0, 0xE7: 0,
         0xE8: 1, 0xE9: 1, 0xEA: 1, 0xEB: 1}
OPNAME = {0xC0: "pitch=", 0xC1: "pitch+=", 0xC2: "fine=", 0xC3: "detune", 0xC4: "transpose=",
          0xC5: "octave=", 0xC6: "octave+", 0xC7: "octave-", 0xC8: "vol=", 0xC9: "vol+=",
          0xCA: "accent=", 0xCB: "expr-slide-up", 0xCC: "expr-slide-down", 0xCD: "vol-slide-up",
          0xCE: "vol-slide-down", 0xCF: "slides-off", 0xD0: "tempo=", 0xD1: "tempo+=",
          0xD2: "tempo-slide-up", 0xD3: "tempo-slide-down", 0xD4: "tempo-slide-off",
          0xD5: "legato-keyon", 0xD6: "keyoff", 0xD7: "porta-on", 0xD8: "porta-on2",
          0xD9: "porta-off", 0xDA: "gate-cap=", 0xDB: "gate-ratio=", 0xDC: "vibrato-on",
          0xDD: "vibrato-on2", 0xDE: "rest", 0xDF: "patch", 0xE0: "jump", 0xE1: "call",
          0xE2: "ret", 0xE3: "loop-start", 0xE4: "if-pass==", 0xE5: "if-pass!=",
          0xE6: "loop-end", 0xE7: "end", 0xE8: "expr=", 0xE9: "expr+=", 0xEA: "wait",
          0xEB: "porta-fine="}
PATCH_SIZE = 0x2C
COVER: set[int] = set()      # bytecode addresses executed by the simulation (opcodes only)


def rel16(z: bytes, at: int) -> int:
    return (at + (z[at] | z[at + 1] << 8)) & 0xFFFF


class Chan:
    def __init__(self, z: bytes, num: int, pc: int, music: bool):
        t = z[0x306:0x346]
        self.z, self.num, self.pc, self.music = z, num, pc, music
        self.active = True
        self.length = t[0x10]
        self.count = t[0x11]
        self.gate_ratio = t[0x15]
        self.gate_cap = t[0x14]
        self.octave = t[0x0B]
        self.transpose = t[0x0A]
        self.vol = t[0x0C]
        self.expr = t[0x0D]
        self.patch = None
        self.stack: list[tuple] = []        # ("call", ret) or ("loop", start, pass, remaining)
        self.gate = 0                       # remaining steps before key-off (0 = none pending)
        self.keyon = False
        self.steps = 0
        self.seen: dict = {}
        self.loop = None                    # (start_step, length_steps)
        self.loop_tick = None
        self.notes = 0
        self.patches: set[int] = set()
        self.ops: dict[int, int] = {}
        self.min_pitch, self.max_pitch = 999, -1

    def gate_len(self) -> int:
        v = self.length * self.gate_ratio
        g = (v >> 8) + ((v >> 7) & 1)
        return g if g else 1

    def step(self, g: dict, tick: int, events: list) -> None:
        z = self.z
        if self.gate:
            self.gate -= 1
            if self.gate == 0 and self.keyon:
                events.append((tick, self.num, "off"))
                self.keyon = False
        self.count = (self.count - 1) & 0xFF
        if self.count:
            return
        guard = 0
        while True:
            guard += 1
            if guard > 10000:
                raise RuntimeError(f"runaway channel {self.num} at {self.pc:04x}")
            b = z[self.pc]
            COVER.add(self.pc)
            self.pc += 1
            if b == 0:
                continue
            if b < 0x80:
                self.length = b
                continue
            if b < 0xC0:                    # note
                flags = 0
                if b & 0x20:
                    flags = z[self.pc]
                    self.pc += 1
                self.gate = self.gate_len()
                if flags & 0x80:
                    self.gate = 0           # tie: no automatic key-off
                if flags & 0x40:
                    self.gate = min(self.gate_cap, self.length)
                pitch = ((b & 0x1F) + self.octave + self.transpose) & 0xFF   # 8-bit adds on the Z80
                self.min_pitch, self.max_pitch = min(self.min_pitch, pitch), max(self.max_pitch, pitch)
                events.append((tick, self.num, "on", pitch, self.patch, self.vol, self.expr))
                self.keyon = True
                self.notes += 1
                self.count = self.length
                return
            op = b
            self.ops[op] = self.ops.get(op, 0) + 1
            if op not in OPLEN:
                raise RuntimeError(f"bad opcode {op:02x} ch{self.num} at {self.pc - 1:04x}")
            a = self.pc
            if op == 0xC5: self.octave = z[a]
            elif op == 0xC6: self.octave = (self.octave + 12) & 0xFF
            elif op == 0xC7: self.octave = (self.octave - 12) & 0xFF
            elif op == 0xC4: self.transpose = z[a]
            elif op == 0xC8: self.vol = z[a]
            elif op == 0xC9: self.vol = max(0, min(0x7F, self.vol + (z[a] if z[a] < 128 else z[a] - 256)))
            elif op == 0xE8: self.expr = z[a]
            elif op == 0xE9: self.expr = max(0, min(0x7F, self.expr + (z[a] if z[a] < 128 else z[a] - 256)))
            elif op == 0xDA: self.gate_cap = z[a]
            elif op == 0xDB: self.gate_ratio = z[a]
            elif op == 0xD0: g["tempo"] = z[a]; g["acc"] = 0xFF; g["tempo_changes"].append((tick, z[a]))
            elif op == 0xD1: g["tempo"] = (g["tempo"] + z[a]) & 0xFF; g["acc"] = 0xFF; g["tempo_changes"].append((tick, g["tempo"]))
            elif op in (0xD2, 0xD3): g["slide"] = (op, z[a]); g["tempo_changes"].append((tick, f"slide{op:02x}"))
            elif op == 0xD4: g["slide"] = None
            elif op == 0xD6:
                if self.keyon:
                    events.append((tick, self.num, "off"))
                self.keyon = False
            elif op == 0xDF:
                self.patch = rel16(z, a)
                self.patches.add(self.patch)
            elif op == 0xDE:                # rest for the current length
                self.count = self.length
                return
            elif op == 0xEA:                # wait n steps
                self.count = z[a]
                self.pc = a + 1
                return
            elif op == 0xE7:                # end of track
                self.active = False
                if self.keyon:
                    events.append((tick, self.num, "off"))
                self.keyon = False
                return
            elif op == 0xE0:                # jump
                tgt = rel16(z, a)
                key = (tgt, tuple(self.stack))
                if key in self.seen and self.loop is None:
                    s0, t0 = self.seen[key]
                    self.loop = (s0, self.steps - s0)
                    self.loop_tick = (t0, tick)
                self.seen.setdefault(key, (self.steps, tick))
                self.pc = tgt
                continue
            elif op == 0xE1:                # call
                self.stack.append(("call", a + 2))
                self.pc = rel16(z, a)
                continue
            elif op == 0xE2:                # return
                fr = self.stack.pop()
                self.pc = fr[1]
                continue
            elif op == 0xE3:                # loop start: count
                self.stack.append(("loop", a + 1, 1, z[a]))
                self.pc = a + 1
                continue
            elif op in (0xE4, 0xE5):        # conditional jump on pass number
                fr = self.stack[-1]
                eq = fr[2] == z[a]
                if eq == (op == 0xE4):
                    self.pc = rel16(z, a + 1)
                else:
                    self.pc = a + 3
                continue
            elif op == 0xE6:                # loop end
                kind, start, pas, rem = self.stack[-1]
                rem = (rem - 1) & 0xFF
                if rem == 0:
                    self.stack.pop()
                else:
                    self.stack[-1] = (kind, start, pas + 1, rem)
                    self.pc = start
                continue
            self.pc = a + OPLEN[op]


def simulate(z: bytes, tracks: list[tuple[int, bool, int]], max_ticks: int = 100 * 60 * 15):
    g = {"tempo": 0x78, "acc": 0xFF, "slide": None, "slide_cnt": 1, "tempo_changes": []}
    chans = [Chan(z, ch, pc, music) for ch, music, pc in tracks]
    events: list = []
    tick = 0
    music_steps = 0
    while tick < max_ticks:
        # $0851: tempo accumulator; music channels step on overflow (tempo 0 = every tick)
        if g["tempo"] == 0:
            step = True
        else:
            g["acc"] += g["tempo"]
            step = g["acc"] > 0xFF
            g["acc"] &= 0xFF
        if step and g["slide"]:
            g["slide_cnt"] -= 1
            if g["slide_cnt"] == 0:
                g["slide_cnt"] = g["slide"][1]
                d = 2 if g["slide"][0] == 0xD2 else -2
                g["tempo"] = max(1, min(0xFF, g["tempo"] + d))
        for c in chans:
            if not c.active:
                continue
            if c.music and not step:
                continue
            c.steps += 1
            c.step(g, tick, events)
        if step:
            music_steps += 1
        tick += 1
        if all((not c.active) or c.loop for c in chans):
            # run one more loop length so the event stream contains a full loop
            if all(not c.active for c in chans):
                break
            longest = max(c.loop_tick[1] for c in chans if c.loop)
            if tick > longest + max((c.loop_tick[1] - c.loop_tick[0]) for c in chans if c.loop) + 2:
                break
    return chans, events, g, tick


def parse_patch(z: bytes, at: int) -> dict:
    p = z[at:at + PATCH_SIZE]
    con = p[0] & 7
    fb = (p[0] >> 3) & 7
    ops = []
    for i in range(4):          # register order M1, M2, C1, C2 (slots 0..3 -> +0,+8,+16,+24)
        ops.append({"dt1_mul": p[1 + i], "ks_ar": p[5 + i], "ame_d1r": p[9 + i], "dt2_d2r": p[13 + i],
                    "d1l_rr": p[17 + i], "tl": p[0x1B + i]})
    lfo = p[0x1A]
    return {"addr": at, "con": con, "fb": fb, "rl": p[0] >> 6, "ops": ops,
            "noise": p[0x15], "lfo_freq": p[0x16], "amd": p[0x17] & 0x7F, "pmd": p[0x18] & 0x7F,
            "pms_ams": p[0x19], "lfo_wave": lfo & 3, "lfo_on": bool(lfo & 0x80),
            "extra": list(p[0x1F:0x2C])}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "build" / "sound"))
    a = ap.parse_args()
    import roms
    z = roms.load_regions()["audiocpu"]
    out = Path(a.out)
    (out / "events").mkdir(parents=True, exist_ok=True)

    nmax = z[0x1000]
    cmds = []
    patches: dict[int, dict] = {}
    song_by_list: dict[int, int] = {}
    table_end = 0x10000          # the table cannot run into the data it points to
    for c in range(1, nmax + 1):
        at = 0x1002 + 4 * (c - 1)
        e = z[at:at + 4]
        typ = e[3]
        ptr = 0x1000 + (e[0] | e[1] << 8)
        d = {"cmd": c, "type": typ}
        if at >= table_end:
            d.update(kind="invalid", note=f"beyond the real table (entry at ${at:04X} overlaps data at ${table_end:04X}); "
                                         "the count byte at $1000 overstates the table")
            cmds.append(d)
            continue
        if typ != 0xFF and ptr > at:
            table_end = min(table_end, ptr)
        if typ == 0xFF:
            d.update(kind="oki", phrase=e[0], attenuation=e[1], priority=e[2])
        elif typ == 0xFE:
            d.update(kind="oki-sequence", data=ptr)
        elif typ != 0:
            d.update(kind="control-macro", data=ptr)
        else:
            tracks = []
            p = ptr
            ok = True
            while z[p] != 0xFF:
                if z[p] == 0xFE:
                    p += 4
                    continue
                if z[p] > 7:
                    ok = False
                    break
                tracks.append((z[p], z[p + 1] != 0, rel16(z, p + 2)))
                p += 4
            if not ok or not tracks or ptr == 0x1000:
                d.update(kind="invalid", note="table slot beyond the real command table (garbage)")
                cmds.append(d)
                continue
            d.update(list=ptr, priority=e[2], tracks=[{"ch": ch, "music": m, "pc": pc} for ch, m, pc in tracks])
            if all(not m for _, m, _ in tracks):
                # SFX-type list: check whether it only keys off/ends (= stop)
                if all(z[pc] in (0xD6, 0xE7) and z[pc + 1] in (0xE7, 0xD6) for _, _, pc in tracks):
                    d["kind"] = "stop-music"
                    cmds.append(d)
                    continue
            d["kind"] = "music" if any(m for _, m, _ in tracks) else "fm-sfx"
            if ptr in song_by_list:
                d["same_as"] = song_by_list[ptr]
                cmds.append(d)
                continue
            song_by_list[ptr] = c
            cover_before = set(COVER)
            try:
                chans, events, g, ticks = simulate(z, tracks)
            except Exception as ex:   # noqa: BLE001
                COVER.clear()
                COVER.update(cover_before)
                d["kind"] = "invalid"
                d["note"] = f"simulation failed: {ex}"
                cmds.append(d)
                continue
            for ch in chans:
                for pa in ch.patches:
                    if pa not in patches:
                        patches[pa] = parse_patch(z, pa)
            tempo0 = 0x78
            steps_per_s = TICK_HZ * tempo0 / 256
            loops = [c_.loop_tick for c_ in chans if c_.loop_tick]
            ended = [c_.num for c_ in chans if not c_.active]
            if loops and len(loops) == len([c_ for c_ in chans if c_.notes or c_.loop]):
                # loop detected at the 2nd identical jump: t0 = end of first pass,
                # t1 - t0 = loop length; the loop body started at t0 - loop length.
                loop_t = max(t1 - t0 for t0, t1 in loops)
                first_pass_t = max(t0 for t0, _ in loops)
                d["loops"] = True
                d["first_pass_s"] = round(first_pass_t / TICK_HZ, 2)
                d["intro_s"] = round(max(0, first_pass_t - loop_t) / TICK_HZ, 2)
                d["loop_s"] = round(loop_t / TICK_HZ, 2)
                d["loop_steps_by_channel"] = sorted({c_.loop[1] for c_ in chans if c_.loop})
            else:
                last = max((e_[0] for e_ in events), default=0)
                d["loops"] = False
                d["length_s"] = round((last + 1) / TICK_HZ, 2)
            d["channels_with_notes"] = [c_.num for c_ in chans if c_.notes]
            d["notes"] = sum(c_.notes for c_ in chans)
            d["patches"] = sorted({pa for c_ in chans for pa in c_.patches})
            d["tempo_changes"] = g["tempo_changes"][:20]
            d["per_channel"] = [{"ch": c_.num, "notes": c_.notes, "loop_steps": c_.loop[1] if c_.loop else None,
                                 "loop_ticks": (c_.loop_tick[1] - c_.loop_tick[0]) if c_.loop_tick else None,
                                 "ended": not c_.active, "pitch_range": [c_.min_pitch, c_.max_pitch] if c_.notes else None,
                                 "patches": sorted(c_.patches)} for c_ in chans]
            # max simultaneous sounding notes (key-on until key-off)
            on: dict[int, bool] = {}
            poly = 0
            for ev in events:
                if ev[2] == "on":
                    on[ev[1]] = True
                else:
                    on[ev[1]] = False
                poly = max(poly, sum(on.values()))
            d["max_polyphony"] = poly
            d["ticks_simulated"] = ticks
            (out / "events" / f"cmd_{c:02x}.json").write_text(json.dumps(
                {"cmd": c, "tick_hz": TICK_HZ, "events": events}))
        cmds.append(d)

    # data extent: highest address referenced by songs/patches
    used_patch_ids = {pa: i for i, pa in enumerate(sorted(patches))}
    song_lo, song_hi = (min(COVER), max(COVER)) if COVER else (0, 0)
    patch_lo = min(patches) if patches else 0
    patch_hi = max(patches) + PATCH_SIZE - 1 if patches else 0
    summary = {
        "data_extent": {"command_table": [0x1000, 0x1002 + 4 * 0x5F - 1],
                        "bytecode_opcode_range": [song_lo, song_hi],
                        "patch_range": [patch_lo, patch_hi],
                        "patch_count": len(patches)},
        "tick_hz": TICK_HZ,
        "music_step_hz_at_tempo_78": TICK_HZ * 0x78 / 256,
        "commands": cmds,
        "distinct_songs": sorted({d["cmd"] for d in cmds if d.get("kind") == "music" and "same_as" not in d}),
        "distinct_patches": len(patches),
    }
    (out / "commands.json").write_text(json.dumps(summary, indent=1))
    (out / "patches.json").write_text(json.dumps({f"{k:04x}": v for k, v in sorted(patches.items())}, indent=1))

    lines = [f"timer-B tick {TICK_HZ:.3f} Hz; music step at tempo $78 = {TICK_HZ * 120 / 256:.2f} Hz",
             f"distinct songs: {len(summary['distinct_songs'])}  distinct FM patches: {len(patches)}", ""]
    for d in cmds:
        k = d.get("kind")
        if k == "oki":
            lines.append(f"${d['cmd']:02X} OKI phrase {d['phrase']:3d} att {d['attenuation']} pri ${d['priority']:02X}")
        elif k in ("music", "fm-sfx"):
            if "same_as" in d:
                lines.append(f"${d['cmd']:02X} {k}: same data as ${d['same_as']:02X}")
                continue
            if "note" in d:
                lines.append(f"${d['cmd']:02X} {k}: {d['note']}")
                continue
            dur = (f"intro {d['intro_s']:.2f}s + loop {d['loop_s']:.2f}s (loop steps {d['loop_steps_by_channel']})" if d["loops"]
                   else f"one-shot {d['length_s']:.2f}s")
            pids = ",".join(str(used_patch_ids[p]) for p in d["patches"])
            lines.append(f"${d['cmd']:02X} {k}: {dur}; notes {d['notes']}; channels {d['channels_with_notes']}; "
                         f"poly {d['max_polyphony']}; patches [{pids}]; tempo {d['tempo_changes'][:4]}")
        else:
            lines.append(f"${d['cmd']:02X} {k} {d.get('note', '')}")
    (out / "commands.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:60]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
