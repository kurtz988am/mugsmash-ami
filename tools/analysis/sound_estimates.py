#!/usr/bin/env python3
"""Size / voice estimates for the Amiga sound options (reads the outputs of
sound_z80seq.py, oki.py, sound_inventory.py; writes build/sound/estimates.json
and prints a summary).

  tools/.venv/bin/python tools/analysis/sound_estimates.py

All figures are derived from the user's ROM data and the measurements; the
per-sample durations used for option (b) are stated assumptions (see ASSUME).
"""
from __future__ import annotations

import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
B = ROOT / "build" / "sound"

# carrier slots per YM2151 algorithm (slot order in the patch: M1, M2, C1, C2)
CARRIERS = {0: [3], 1: [3], 2: [3], 3: [3], 4: [2, 3], 5: [1, 2, 3], 6: [1, 2, 3], 7: [0, 1, 2, 3]}
ASSUME = {
    "sustain_attack_s": 0.20,     # one-shot part of a sustaining instrument sample
    "sustain_loop_s": 0.05,       # looped part
    "decay_cap_s": 0.80,          # decaying instruments: rendered until silent, capped
    "rate_hz": 11025,             # render rate for instrument samples
}


def env_class(p: dict) -> str:
    """'sustain' if every carrier holds its level while keyed on (D2R = 0),
    else 'decay' (the sound dies away even while the key is held)."""
    for slot in CARRIERS[p["con"]]:
        d2r = p["ops"][slot]["dt2_d2r"] & 0x1F
        d1l = p["ops"][slot]["d1l_rr"] >> 4
        if d2r != 0 and d1l != 0:
            return "decay"
        if d2r != 0 and d1l == 0:
            return "decay"
    return "sustain"


def main() -> int:
    cmds = json.loads((B / "commands.json").read_text())
    patches = json.loads((B / "patches.json").read_text())
    phrases = json.loads((B / "oki" / "phrases.json").read_text())
    inv = json.loads((B / "inventory.json").read_text()) if (B / "inventory.json").exists() else None
    tick = cmds["tick_hz"]
    songs = [c for c in cmds["commands"] if c["kind"] == "music" and "same_as" not in c and "tracks" in c]
    heard = set()
    if inv:
        for r in inv["runs"].values():
            for f, c in r["music_timeline"]:
                heard.add(int(c, 16))
    heard_base = {next((s["cmd"] for s in songs if s["cmd"] == c or s["cmd"] == next(
        (x.get("same_as") for x in cmds["commands"] if x["cmd"] == c), None)), c) for c in heard}

    # ---- (a) pre-rendered music
    pre = []
    for s in songs:
        secs = (s["intro_s"] + s["loop_s"]) if s.get("loops") else s["length_s"] + 0.5
        pre.append({"cmd": s["cmd"], "seconds": round(secs, 2), "loops": s.get("loops", False),
                    "heard_in_runs": s["cmd"] in heard_base})
    tot = sum(p["seconds"] for p in pre)
    tot_heard = sum(p["seconds"] for p in pre if p["heard_in_runs"])
    a_sizes = {f"{r}Hz_8bit": int(tot * r) for r in (11025, 8363, 8000, 5512)}
    a_sizes["5512Hz_4bit_adpcm"] = int(tot * 5512 / 2)

    # ---- per-patch usage from the simulated event streams
    use = defaultdict(lambda: {"notes": 0, "songs": set(), "pitches": Counter(), "len_ticks": []})
    poly_hist: dict[int, Counter] = {}
    for s in songs:
        ev = json.loads((B / "events" / f"cmd_{s['cmd']:02x}.json").read_text())["events"]
        on = {}
        active = set()
        hist: Counter = Counter()
        last_t = 0
        for e in ev:
            t = e[0]
            hist[len(active)] += t - last_t
            last_t = t
            ch = e[1]
            if e[2] == "on":
                _, _, _, pitch, patch, vol, expr = e
                if ch in on:
                    use[on[ch][1]]["len_ticks"].append(t - on[ch][0])
                on[ch] = (t, patch)
                active.add(ch)
                if patch is not None:
                    u = use[patch]
                    u["notes"] += 1
                    u["songs"].add(s["cmd"])
                    u["pitches"][pitch] += 1
            else:
                if ch in on:
                    use[on[ch][1]]["len_ticks"].append(t - on[ch][0])
                    del on[ch]
                active.discard(ch)
        poly_hist[s["cmd"]] = hist
    pat_rows = []
    b_bytes = 0
    b_samples = 0
    for addr, p in sorted(patches.items()):
        a = int(addr, 16)
        u = use.get(a)
        if not u:
            continue
        octs = sorted({pp // 12 for pp in u["pitches"]})
        cls = env_class(p)
        med_len = statistics.median(u["len_ticks"]) / tick if u["len_ticks"] else 0.2
        if cls == "sustain":
            dur = ASSUME["sustain_attack_s"] + ASSUME["sustain_loop_s"]
        else:
            dur = min(ASSUME["decay_cap_s"], max(0.1, med_len + 0.2))
        nbytes = int(len(octs) * dur * ASSUME["rate_hz"])
        b_bytes += nbytes
        b_samples += len(octs)
        pat_rows.append({"patch": addr, "con": p["con"], "fb": p["fb"], "lfo": p["lfo_on"], "class": cls,
                         "notes": u["notes"], "songs": sorted(u["songs"]), "pitch_min": min(u["pitches"]),
                         "pitch_max": max(u["pitches"]), "octaves": len(octs),
                         "median_note_s": round(med_len, 3), "est_bytes": nbytes})
    # polyphony shares (time-weighted, simulation ticks)
    poly = {}
    for c, h in poly_hist.items():
        t = sum(h.values()) or 1
        poly[f"{c:02x}"] = {"share": {k: round(v / t, 3) for k, v in sorted(h.items())},
                            "mean": round(sum(k * v for k, v in h.items()) / t, 2),
                            "p_le4": round(sum(v for k, v in h.items() if k <= 4) / t, 3),
                            "p_le3": round(sum(v for k, v in h.items() if k <= 3) / t, 3)}
    ext = cmds["data_extent"]
    seq_bytes = ext["bytecode_opcode_range"][1] - ext["command_table"][0] + 1
    patch_bytes = ext["patch_count"] * 0x2C
    oki_all = phrases["paula_sizes"]
    out = {
        "a_prerendered": {"songs": pre, "total_s": round(tot, 1), "heard_s": round(tot_heard, 1),
                          "bytes": a_sizes},
        "b_sampled_instruments": {"assumptions": ASSUME, "samples": b_samples, "bytes": b_bytes,
                                  "patches": pat_rows,
                                  "sequence_data_bytes_upper_bound": seq_bytes, "patch_bytes": patch_bytes},
        "polyphony": poly,
        "oki": oki_all,
    }
    (B / "estimates.json").write_text(json.dumps(out, indent=1, default=list))
    print(f"(a) pre-rendered: {len(pre)} songs, {tot:.0f} s (heard in runs: {tot_heard:.0f} s)")
    for k, v in a_sizes.items():
        print(f"     {k:>18}: {v / 1024:8.0f} KB")
    print(f"(b) {len(pat_rows)} patches used, {b_samples} instrument samples (patch x octave), "
          f"~{b_bytes / 1024:.0f} KB at {ASSUME['rate_hz']} Hz 8-bit; sequence data <= {seq_bytes} B, patches {patch_bytes} B")
    print(f"    classes: {Counter(r['class'] for r in pat_rows)}")
    for c, pp in poly.items():
        print(f"    ${c.upper()} mean voices {pp['mean']:.2f}  time with <=4 voices {pp['p_le4']:.2f}  <=3 {pp['p_le3']:.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
