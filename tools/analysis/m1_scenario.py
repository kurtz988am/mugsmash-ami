#!/usr/bin/env python3
"""Scripted-input scenarios for milestone 1 (format: docs/m1-reference.md).

A scenario is a JSON file in tools/scenarios/:
  {"name": "m1_stage1", "description": "...", "dips": "freeplay", "end": 4200,
   "events": [{"from": 600, "to": 606, "hold": ["1 Player Start"]}, ...]}
Inputs in "hold" are pressed for every vbl with from <= vbl < to. Overlapping events add
up. "vbl" = number of game vblank bodies executed since the game's reset entry.
Optional repeat: "every": P, "until": U repeats the window [from, to) every P vbls while
its start is < U (to - from must be < P).

This module turns a scenario into the four 16-bit words the game reads at $180000-$180007
(active low, layout of MAME's mugsmash.cpp INPUT_PORTS), as runs of constant words.

  m1_scenario.py check   tools/scenarios/m1_stage1.json         validate, print a summary
  m1_scenario.py compile tools/scenarios/m1_stage1.json -o F    text file for m1_scenario.lua
  m1_scenario.py asm     tools/scenarios/m1_stage1.json -o F.s  vasm table for the HAL
  m1_scenario.py words   tools/scenarios/m1_stage1.json --vbl N print IN0-IN3 at vbl N

asm table (big endian, one 12-byte record per run, sorted, terminated by from = $FFFFFFFF):
  dc.l from_vbl ; dc.w IN0, IN1, IN2, IN3
A record applies from its vbl until the next record's vbl. The first record has from = 0
and also gives the words the HAL writes before it jumps to the reset entry (the DIPs).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# (port index, bit) of every input field, by MAME field name. IN0 = $180000 ... IN3 = $180006.
FIELDS = {
    "P1 Right": (0, 0x0001), "P1 Left": (0, 0x0002), "P1 Up": (0, 0x0004), "P1 Down": (0, 0x0008),
    "P1 Button 1": (0, 0x0010), "P1 Button 2": (0, 0x0020), "P1 Button 3": (0, 0x0040),
    "1 Player Start": (0, 0x0080), "Coin 1": (0, 0x0100), "Coin 2": (0, 0x0200),
    "P2 Right": (1, 0x0001), "P2 Left": (1, 0x0002), "P2 Up": (1, 0x0004), "P2 Down": (1, 0x0008),
    "P2 Button 1": (1, 0x0010), "P2 Button 2": (1, 0x0020), "P2 Button 3": (1, 0x0040),
    "2 Players Start": (1, 0x0080), "Service Mode": (1, 0x0100),
}

# Idle words (nothing pressed) for each DIP preset. "freeplay" = MAME's default DIP settings
# except Coinage = Free Play: IN1 bits $0E00 set; Service (IN1 $0100) and Freeze (IN3 $0200)
# read 1 = off; Lives 2, Difficulty Easy, Demo Sounds on, Allow Continue yes.
DIPS = {
    "freeplay": (0xFFFF, 0xEFFF, 0xDAFF, 0xFFFF),
    # all MAME defaults (Coinage 1 coin 1 credit): the only preset with the attract demo,
    # since with Free Play the game waits on the start screen and never runs the demo
    "default": (0xFFFF, 0xE1FF, 0xDAFF, 0xFFFF),
}

MAX_VBL = 0xFFFFFFFE


class ScenarioError(ValueError):
    pass


def load(path: Path) -> dict:
    sc = json.loads(Path(path).read_text())
    validate(sc)
    return sc


def validate(sc: dict) -> None:
    for k in ("name", "dips", "events"):
        if k not in sc:
            raise ScenarioError(f"missing key {k!r}")
    if sc["dips"] not in DIPS:
        raise ScenarioError(f"unknown dips {sc['dips']!r}; known: {sorted(DIPS)}")
    for i, e in enumerate(sc["events"]):
        f, t = e.get("from"), e.get("to")
        if not (isinstance(f, int) and isinstance(t, int) and 0 <= f < t <= MAX_VBL):
            raise ScenarioError(f"event {i}: need integers 0 <= from < to")
        for name in e.get("hold", []):
            if name not in FIELDS:
                raise ScenarioError(f"event {i}: unknown input {name!r}")
        if "every" in e or "until" in e:
            p, u = e.get("every"), e.get("until")
            if not (isinstance(p, int) and isinstance(u, int) and t - f < p and u > f):
                raise ScenarioError(f"event {i}: repeat needs integers every > to - from and until > from")
    end = sc.get("end")
    if end is not None and not (isinstance(end, int) and end > 0):
        raise ScenarioError("end must be a positive integer")


def windows(sc: dict) -> list[tuple[int, int, list[str]]]:
    """All hold windows (from, to, inputs) with the repeats expanded."""
    out = []
    for e in sc["events"]:
        f, t, hold = e["from"], e["to"], e.get("hold", [])
        if "every" in e:
            while f < e["until"]:
                out.append((f, t, hold))
                f, t = f + e["every"], t + e["every"]
        else:
            out.append((f, t, hold))
    return out


def runs(sc: dict) -> list[tuple[int, tuple[int, int, int, int]]]:
    """[(from_vbl, (IN0, IN1, IN2, IN3)), ...]: sorted, first from = 0, adjacent runs differ."""
    idle = DIPS[sc["dips"]]
    wins = windows(sc)
    cuts = {0}
    for f, t, _ in wins:
        cuts.add(f)
        cuts.add(t)
    out: list[tuple[int, tuple[int, int, int, int]]] = []
    for c in sorted(cuts):
        w = list(idle)
        for f, t, hold in wins:
            if f <= c < t:
                for name in hold:
                    port, bit = FIELDS[name]
                    w[port] &= ~bit & 0xFFFF
        words = tuple(w)
        if not out or out[-1][1] != words:
            out.append((c, words))
    return out


def words_at(sc: dict, vbl: int) -> tuple[int, int, int, int]:
    cur = DIPS[sc["dips"]]
    for f, w in runs(sc):
        if f > vbl:
            break
        cur = w
    return cur


def compile_text(sc: dict) -> str:
    """Input file for tools/mame/lua/m1_scenario.lua."""
    idle = DIPS[sc["dips"]]
    rs = runs(sc)
    lines = [f"# compiled from scenario {sc['name']}", "base " + " ".join(f"{w:04x}" for w in idle)]
    for i, (f, w) in enumerate(rs):
        to = rs[i + 1][0] if i + 1 < len(rs) else MAX_VBL + 1
        if w != idle:
            lines.append(f"seg {f} {to} " + " ".join(f"{x:04x}" for x in w))
    if sc.get("end"):
        lines.append(f"end {sc['end']}")
    return "\n".join(lines) + "\n"


def compile_asm(sc: dict, label: str) -> str:
    lines = [f"; scripted inputs of scenario {sc['name']} (generated by tools/analysis/m1_scenario.py)",
             "; record: dc.l from_vbl / dc.w IN0,IN1,IN2,IN3 ; end: from = $FFFFFFFF",
             f"{label}:"]
    for f, w in runs(sc):
        lines.append(f"\tdc.l\t{f}\n\tdc.w\t" + ",".join(f"${x:04X}" for x in w))
    lines.append("\tdc.l\t$FFFFFFFF\n\tdc.w\t" + ",".join(f"${x:04X}" for x in DIPS[sc["dips"]]))
    if sc.get("end"):
        lines.append(f"{label}_end_vbl\tequ\t{sc['end']}")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check", "compile", "asm", "words"])
    ap.add_argument("scenario", type=Path)
    ap.add_argument("-o", "--out", type=Path)
    ap.add_argument("--label", default="scenario_inputs")
    ap.add_argument("--vbl", type=int, default=0)
    a = ap.parse_args(argv)
    sc = load(a.scenario)
    if a.cmd == "check":
        rs = runs(sc)
        print(json.dumps({"name": sc["name"], "events": len(sc["events"]), "runs": len(rs),
                          "end": sc.get("end"), "last_event_vbl": max((t for _, t, _ in windows(sc)), default=0)}))
        return 0
    if a.cmd == "words":
        print(" ".join(f"{w:04x}" for w in words_at(sc, a.vbl)))
        return 0
    text = compile_text(sc) if a.cmd == "compile" else compile_asm(sc, a.label)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(text)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
