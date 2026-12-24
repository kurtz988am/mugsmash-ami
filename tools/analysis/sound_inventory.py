#!/usr/bin/env python3
"""Aggregate sound-command logs written by tools/mame/lua/sound_log.lua.

  tools/.venv/bin/python tools/analysis/sound_inventory.py build/sound/log/*/ [--out build/sound]

For every run directory (latch.tsv, oki.tsv) and for the union of all runs:
  * which latch commands were sent, how often, and what they are
    (classified with build/sound/commands.json from sound_z80seq.py)
  * music timeline (command + frame)
  * OKI phrases really started on the chip (decoded from the Z80 -> $9800 writes)
  * OKI voice concurrency: time-weighted histogram of simultaneously sounding
    voices (phrase length from the ROM phrase table), i.e. how many Paula
    channels the SFX need
Writes <out>/inventory.json, <out>/inventory.txt and <out>/oki_used.json
(list of phrase ids, for tools/assets/oki.py --used).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "assets"))
sys.path.insert(0, str(ROOT / "tools"))


def read_tsv(p: Path) -> list[list[str]]:
    if not p.exists():
        return []
    lines = p.read_text().splitlines()[1:]
    return [l.split("\t") for l in lines if l.strip()]


def oki_starts(rows: list[list[str]]) -> tuple[list[tuple], int]:
    """Decode MSM6295 command bytes -> [(time, frame, phrase, voice_mask, att)], stop count."""
    starts, stops, pending = [], 0, None
    for r in rows:
        f, t, b = int(r[0]), float(r[1]), int(r[2], 16)
        if pending is not None:
            starts.append((t, f, pending, b >> 4, b & 15))
            pending = None
        elif b & 0x80:
            pending = b & 0x7F
        elif b & 0x78:
            stops += 1
    return starts, stops


def concurrency(starts: list[tuple], durations: dict[int, float]) -> dict:
    """Voice model of the MSM6295 as driven by this Z80 driver.

    * The driver sends every phrase-start command pair twice to the same voice;
      the chip ignores a start on a voice that is still playing, so repeats on a
      busy voice within 10 ms are dropped.
    * A start on a voice that is playing an older phrase means the driver
      stopped it first (voice stealing): the old sound is cut.
    Returns time-weighted histograms of (a) busy chip voices and (b) distinct
    sounds, where the same phrase started on several voices within 10 ms (each OKI write is followed by a ~0.4 ms delay loop) (the
    68000 sometimes writes a command twice -> the driver uses 2 voices, +6 dB)
    counts as one sound, i.e. one Paula channel at higher volume.
    """
    voice = [None] * 4            # (end_time, group_id)
    groups: list[tuple] = []      # (start_time, phrase)
    intervals = []                # (start, end, group)
    for t, f, ph, mask, att in starts:
        for v in range(4):
            if not mask & (1 << v):
                continue
            cur = voice[v]
            if cur and cur[0] > t and t - groups[cur[1]][0] < 0.010 and groups[cur[1]][1] == ph:
                continue          # duplicate command to a busy voice: ignored by the chip
            if groups and groups[-1][1] == ph and t - groups[-1][0] < 0.010:
                gid = len(groups) - 1
            else:
                groups.append((t, ph))
                gid = len(groups) - 1
            if cur and cur[0] > t:            # cut the old sound on this voice
                intervals.append((cur[2], t, cur[1]))
            elif cur:
                intervals.append((cur[2], cur[0], cur[1]))
            voice[v] = (t + durations.get(ph, 0.0), gid, t)
    for cur in voice:
        if cur:
            intervals.append((cur[2], cur[0], cur[1]))
    ev = []
    for s0, e0, g in intervals:
        if e0 > s0:
            ev.append((s0, 1, g))
            ev.append((e0, -1, g))
    ev.sort(key=lambda x: (x[0], x[1]))
    hv: Counter = Counter()
    hs: Counter = Counter()
    active: Counter = Counter()
    last = None
    pv = ps = 0
    for t, d, g in ev:
        if last is not None:
            nv, ns = sum(active.values()), len(active)
            if nv:
                hv[nv] += t - last
                hs[ns] += t - last
        active[g] += d
        if active[g] <= 0:
            del active[g]
        pv = max(pv, sum(active.values()))
        ps = max(ps, len(active))
        last = t
    tv, ts = sum(hv.values()), sum(hs.values())
    return {"peak_voices": pv, "peak_sounds": ps,
            "voices_share": {k: round(v / tv, 4) for k, v in sorted(hv.items())} if tv else {},
            "sounds_share": {k: round(v / ts, 4) for k, v in sorted(hs.items())} if ts else {},
            "busy_seconds": round(tv, 1), "sounds_started": len(groups)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--out", default=str(ROOT / "build" / "sound"))
    a = ap.parse_args()
    out = Path(a.out)
    cmdinfo = json.loads((out / "commands.json").read_text()) if (out / "commands.json").exists() else {"commands": []}
    by_cmd = {d["cmd"]: d for d in cmdinfo["commands"]}
    import oki
    rom = oki.load_oki_rom()
    durations = {p["id"]: p["samples"] / oki.NATIVE_RATE for p in oki.parse_phrases(rom)}

    def label(c: int) -> str:
        if c == 0:
            return "reset/stop-all"
        if c >= 0xF0:
            return f"2-byte control ${c:02X}"
        if c & 0x80:
            return f"stop sound ${c & 0x7F:02X}"
        d = by_cmd.get(c)
        if not d:
            return "?"
        if d["kind"] == "oki":
            return f"OKI phrase {d['phrase']}"
        if d["kind"] == "music":
            base = d.get("same_as", c)
            return f"music ${base:02X}"
        return d["kind"]

    total_cmd: Counter = Counter()
    total_ph: Counter = Counter()
    all_starts = []
    report = {"runs": {}}
    lines = []
    for rd in a.runs:
        rd = Path(rd)
        if not (rd / "latch.tsv").exists():
            continue
        lat = read_tsv(rd / "latch.tsv")
        okr = read_tsv(rd / "oki.tsv")
        runinfo = (rd / "run.txt").read_text().splitlines()[0] if (rd / "run.txt").exists() else ""
        cmds = [int(r[3], 16) & 0xFF for r in lat]
        cnt = Counter(cmds)
        # collapse the game's double writes (same value twice within the same frame)
        dedup = []
        prev = None
        for r in lat:
            key = (int(r[0]), int(r[3], 16))
            if key != prev:
                dedup.append(key)
            prev = key
        music = [(f, c) for f, c in dedup if 0 < c < 0x20]
        starts, stops = oki_starts(okr)
        all_starts.extend(starts)
        ph = Counter(s[2] for s in starts)
        total_cmd.update(Counter(c for _, c in dedup))
        total_ph.update(ph)
        conc = concurrency(starts, durations)
        last_frame = int(lat[-1][0]) if lat else 0
        report["runs"][rd.name] = {
            "info": runinfo, "latch_writes": len(lat), "commands_dedup": len(dedup),
            "command_counts": {f"{c:02x}": n for c, n in sorted(Counter(c for _, c in dedup).items())},
            "music_timeline": [[f, f"{c:02x}"] for f, c in music],
            "oki_phrases_started": {str(k): v for k, v in sorted(ph.items())},
            "oki_stops": stops, "oki_concurrency": conc,
        }
        lines.append(f"== {rd.name}: {runinfo}")
        lines.append(f"   latch writes {len(lat)} (dedup {len(dedup)}), distinct commands {len(set(c for _, c in dedup))}")
        lines.append("   music: " + " ".join(f"f{f}:${c:02X}" for f, c in music))
        lines.append(f"   OKI: {conc['sounds_started']} sounds, busy {conc['busy_seconds']} s; share of busy time by "
                     f"#voices {conc['voices_share']} (peak {conc['peak_voices']}); by #distinct sounds "
                     f"{conc['sounds_share']} (peak {conc['peak_sounds']})")
    # union
    lines.append("")
    lines.append("== union of all runs: commands")
    for c, n in sorted(total_cmd.items()):
        lines.append(f"   ${c:02X} x{n:5d}  {label(c)}")
    used_ph = sorted(total_ph)
    lines.append(f"== OKI phrases started on the chip: {len(used_ph)} distinct: {used_ph}")
    allph = sorted(durations)
    lines.append(f"   never seen: {[p for p in allph if p not in total_ph]}")
    report["union_commands"] = {f"{c:02x}": {"count": n, "what": label(c)} for c, n in sorted(total_cmd.items())}
    report["oki_used"] = used_ph
    (out / "inventory.json").write_text(json.dumps(report, indent=1))
    (out / "inventory.txt").write_text("\n".join(lines) + "\n")
    (out / "oki_used.json").write_text(json.dumps(used_ph))
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
