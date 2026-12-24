#!/usr/bin/env python3
"""Song compiler, stage 2 part 1: the events of one music command, per YM channel, in driver ticks.

  tools/.venv/bin/python tools/sound/songc.py [cmd_hex ...] [--all] [--out build/m5/events]

Runs the Z80 sequencer model (tools/analysis/sound_z80seq.py, by import) on the user's audiocpu ROM and
writes build/m5/events/cmd_XX.json (ROM-derived: build/ only). Note = key-on tick, key-off tick, pitch,
patch id (index into the sorted patch list of build/sound/patches.json), vol, expr; intro / loop ticks.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools" / "analysis"))
import sound_z80seq as zs  # noqa: E402


def load_z80() -> bytes:
    import roms
    return roms.load_regions()["audiocpu"]


def song_tracks(z: bytes, cmd: int):
    e = z[0x1002 + 4 * (cmd - 1):0x1002 + 4 * cmd]
    p = 0x1000 + (e[0] | e[1] << 8)
    tracks = []
    while z[p] != 0xFF:
        if z[p] != 0xFE:
            tracks.append((z[p], z[p + 1] != 0, zs.rel16(z, p + 2)))
        p += 4
    return tracks


NOTE_CODE = [0, 1, 2, 4, 5, 6, 8, 9, 10, 12, 13, 14]     # YM2151 KC: 12 of 16 note codes per octave
LEGATO_TIES = True          # a note after a tied note: pitch change, no key-on (MEASURED vs MAME logs)
FIRST_PORTA_FINE0 = True    # see compile_song
FIRST_PORTA_RULE = "seqheld"  # first note after D7 keys at own pitch unless the previous note is still held (MEASURED, note 2b)
PATCH_TRANSPOSE = 0x2B       # last driver byte of a patch: signed semitone transpose (MEASURED vs MAME logs)


def kc_of(pitch: int) -> int:
    """KC of an 8-bit driver pitch; below 0 (bit 7) -> KC 0, above octave 7 -> $7E (MEASURED vs MAME logs)."""
    if pitch & 0x80:
        return 0
    if pitch >= 96:
        return 0x7E
    return ((pitch // 12) << 4 | NOTE_CODE[pitch % 12]) & 0x7F


def patch_ids() -> dict[int, int]:
    pj = json.loads((ROOT / "build" / "sound" / "patches.json").read_text())
    return {int(k, 16): i for i, k in enumerate(sorted(pj, key=lambda k: int(k, 16)))}


_orig_step = zs.Chan.step
X_OPS = {0xC0, 0xC1, 0xC2, 0xC3, 0xCA, 0xCB, 0xCC, 0xCD, 0xCE, 0xCF, 0xD5, 0xD7, 0xD8, 0xD9, 0xDC, 0xDD, 0xEB}


class Tracer(set):
    """Replaces sound_z80seq.COVER: sees every opcode address in execution order; records the
    operands of the ops the model skips into the current channel's x state."""
    chan = None

    def add(self, pc):
        super().add(pc)
        c = Tracer.chan
        o = c.z[pc]
        if o in X_OPS:
            x = c.__dict__.setdefault("x", {})
            k = zs.OPNAME[o]
            x[k] = c.z[pc + 1] if zs.OPLEN[o] else 1
            if o == 0xD9:
                x.pop("porta-on", None); x.pop("porta-on2", None)
            if o in (0xD7, 0xD8):
                x.pop("porta-off", None)
            if o == 0xCF:
                for k2 in ("expr-slide-up", "expr-slide-down", "vol-slide-up", "vol-slide-down"):
                    x.pop(k2, None)


zs.COVER = Tracer()


def _step_with_steps(self, g, tick, events):
    n = len(events)
    Tracer.chan = self
    _orig_step(self, g, tick, events)
    x = dict(self.__dict__.get("x", {}))
    for i in range(n, len(events)):
        events[i] = (*events[i], x, self.steps)     # last fields: unmodelled op state, the channel's step (1-based)


zs.Chan.step = _step_with_steps


def gain_db(vol: int, expr: int) -> float:
    """Carrier attenuation from vol/expr (MEASURED fit on 18 YM logs, b1c1c 3b): TL steps = (127-vol)>>1 +
    (127-expr)//5, 0.75 dB each; 0 = the patch at its base TL (before the driver's per-op key-level offset)."""
    return -0.75 * (((127 - vol) >> 1) + (127 - expr) // 5)


def slide_pos(lp, t: int) -> int:
    """Pitch (1/64 semitone) at tick t of a note keyed at lp = (tick, from, to, per_tick)."""
    t0, a, b, d = lp
    if not d or a == b:
        return b
    n = max(0, t - t0)
    return int(min(b, a + n * d) if b > a else max(b, a - n * d))


def compile_song(z: bytes, cmd: int, pids: dict[int, int]) -> dict:
    tracks = song_tracks(z, cmd)
    chans, events, g, ticks = zs.simulate(z, tracks)
    notes, open_, last_p, porta_seq, last_n = [], {}, {}, set(), {}
    for ev in events:
        t, ch, kind = ev[0], ev[1], ev[2]
        if kind == "on":
            tr = 0 if ev[4] is None else z[ev[4] + PATCH_TRANSPOSE]
            pitch = (ev[3] + (tr if tr < 128 else tr - 256)) & 0xFF
            kf = ev[-2].get("porta-fine=", 0) >> 2
            if ch in open_ and LEGATO_TIES:
                # the previous note was tied (no key-off): the driver changes pitch without a key-on
                chg = {"tick": t, "step": ev[-1] - 1, "note": pitch, "kc": kc_of(pitch), "kf": kf}
                rate = ev[-2].get("porta-on")
                if rate and "porta-off" not in ev[-2] and ch in last_p:
                    # (j) legato change while porta is on (MEASURED $14 ch0 t254, $10 ch0 t2866): a new slide from
                    # the current pitch, per tick = whole semitones (target - floor(pos)) * 64 * rate / 256
                    pos, tgt = slide_pos(last_p[ch], t), pitch * 64 + kf
                    d = abs(pitch - pos // 64) * 64 * rate / 256
                    chg["porta"] = {"from": pos, "to": tgt, "rate": rate, "per_tick": d}
                    chg["kc"], chg["kf"] = kc_of(pos // 64), pos % 64
                    last_p[ch] = (t, pos, tgt, d)
                open_[ch].setdefault("changes", []).append(chg)
                continue
            held = ch in open_ or (ch in last_n and last_n[ch]["off"] == t and bool(last_n[ch].get("changes")))   # a tied chain ending this tick counts as held
            if ch in open_:
                open_[ch]["off"] = t
                open_[ch]["off_step"] = ev[-1] - 1   # retrigger without key-off: closed by the new key-on
            pt = ev[-2].get("porta-on")
            first_porta = bool(pt) and "porta-off" not in ev[-2] and (ch not in porta_seq and not held if FIRST_PORTA_RULE == "seqheld" else ch not in porta_seq if FIRST_PORTA_RULE == "seq" else ch not in last_p)
            if first_porta and FIRST_PORTA_FINE0 and ch not in last_p:
                kf = 0     # first note after porta-on: own pitch, fine 0, no slide (MEASURED $16 ch4/ch7)
            if pt and "porta-off" not in ev[-2]:
                porta_seq.add(ch)
            else:
                porta_seq.discard(ch)
            if pt and "porta-off" not in ev[-2] and ch in last_p and not first_porta:
                # portamento (MEASURED): key-on at the channel's previous pitch, then from the next tick
                # the pitch moves by |distance| * rate / 256 (1/64 semitone units) per tick to the target
                start = slide_pos(last_p[ch], t)
                tgt = pitch * 64 + kf
                n0 = {"from": start, "to": tgt, "rate": pt, "per_tick": max(1, abs(tgt - start) * pt >> 8)}
            else:
                n0 = None
            if n0:
                kc_on, kf_on = kc_of(n0["from"] // 64), n0["from"] % 64
            else:
                kc_on, kf_on = kc_of(pitch), kf
            last_p[ch] = (t, n0["from"] if n0 else pitch * 64 + kf, pitch * 64 + kf, n0["per_tick"] if n0 else 0)
            n = {"ch": ch, "on": t, "off": None, "step": ev[-1] - 1, "note": pitch, "kc": kc_on, "kf": kf_on, "porta": n0,
                 "patch": pids.get(ev[4], -1), "vol": ev[5], "expr": ev[6],
                 "gain_db": gain_db(ev[5], ev[6]), "x": ev[-2]}
            notes.append(n)
            open_[ch] = last_n[ch] = n
        else:
            if ch in open_:
                n = open_.pop(ch)
                n["off"], n["off_step"] = t, ev[-1] - 1
    loops = {c.num: {"start_step": c.loop[0] - c.loop[1] - 1, "end_step": c.loop[0] - 1,
                     "start_tick": max(0, 2 * c.loop_tick[0] - c.loop_tick[1]), "end_tick": c.loop_tick[0]}
             for c in chans if c.loop}
    return {"cmd": cmd, "tick_hz": zs.TICK_HZ, "ticks": ticks, "loops": loops,
            "tempo_changes": g["tempo_changes"], "notes": notes}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmds", nargs="*")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "build" / "m5" / "events"))
    a = ap.parse_args()
    z = load_z80()
    pids = patch_ids()
    cmds = [int(c, 16) for c in a.cmds]
    if a.all:
        cj = json.loads((ROOT / "build" / "sound" / "commands.json").read_text())
        cmds = cj["distinct_songs"]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for c in cmds:
        s = compile_song(z, c, pids)
        (out / f"cmd_{c:02x}.json").write_text(json.dumps(s))
        print(f"${c:02X}: notes {len(s['notes'])} ticks {s['ticks']} loops {s['loops']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
