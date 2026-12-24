#!/usr/bin/env python3
"""M5 (b1m2): line levels matched to the arcade's per-voice energy shares.

  tools/.venv/bin/python tools/sound/linebal.py measure CMD[,CMD..] [--secs 30] [--notes LINE]

Arcade: each line's YM channel group rendered alone by build/m5/bin/ymrender (schedule from
build/m5/events/cmd_<cmd>.json as b1d2/s2.py; cache build/m5/linebal/<cmd>_l<k>.wav). Ours: the same line alone
through refplay.render_line (instruments build/m5/instr/11025). Energy over the first SECS s.
Rule: for a map keeping lines 1..n, line k gets 10*log10(arcade share / our share) dB (shares among the kept
lines; the music's total energy is unchanged). Writes build/m5/linebal/<cmd>.json {L2: [dB x 3], L1: [dB x 2],
lines: [...]}: refplay render(line_db=...) / gate2 read it.
--notes LINE: per instrument of that line (1-based), the median note level ours - arcade (dB), note = [on, off].
"""
import argparse, json, subprocess, sys, wave
from pathlib import Path
import numpy as np

M = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(M / "tools/sound"))
import instr, refplay as r, songs  # noqa: E402

OUT = M / "build/m5/linebal"


def ym_group(cmd, chs, secs, tag):
    """the channel group's YM render alone (mono float at instr.YM_RATE), cached."""
    if instr.KEYOFF_GAP_S > 0:   # b1k5: the fixed reference cached apart from the old one
        tag = f"{tag}_k{int(instr.KEYOFF_GAP_S * 1e4)}"
    p_ = OUT / f"{tag}.wav"
    ev = json.loads((M / f"build/m5/events/cmd_{cmd}.json").read_text())
    hz, YR = ev["tick_hz"], instr.YM_RATE
    if not p_.exists():
        smp = lambda t: int(round(t / hz * YR))
        w = [(0, 0, 0x01, 0x02), (0, 0, 0x01, 0x00), (0, 0, 0x0F, 0x00)]
        for n in ev["notes"]:
            if n["ch"] not in chs or n["on"] / hz > secs:
                continue
            ch, t0, p = n["ch"], smp(n["on"]), instr.patches()[n["patch"]]
            tl = instr.tls(p, n["note"], n["vol"], n["expr"])
            pw = list(instr.patch_writes(p, ch)) + [(0x60 + 8 * k + ch, tl[k]) for k in range(4)]
            pw += [(0x28 + ch, instr.kc_of(n["note"])), (0x30 + ch, (n["kf"] & 0x3F) << 2)]
            w += [(t0, 1, 0x08, ch)] + [(t0, 2, rg, v) for rg, v in pw] + [(t0, 3, 0x08, 0x78 | ch)]
            off = n["off"] if n["off"] is not None else ev["ticks"]
            w.append((instr.keyoff_smp(t0, smp(off)), 0, 0x08, ch))   # b1k5: 2 ms early (M5_KEYOFF_GAP)
        w.sort(key=lambda x: (x[0], x[1]))
        s = "\n".join(f"{t} 0x{rg:02X} 0x{v:02X}" for t, _, rg, v in w) + f"\nend {int((secs + 1.5) * YR)}\n"
        (OUT / f"{tag}.txt").write_text(s)
        subprocess.run([str(instr.BIN), str(OUT / f"{tag}.txt"), str(p_)], check=True, capture_output=True)
    with wave.open(str(p_)) as f:
        x = np.frombuffer(f.readframes(f.getnframes()), "<i2").astype(float).reshape(-1, f.getnchannels()).mean(axis=1) / 32768
    return x[: int(secs * YR)], YR


def ours_line(lines, k, secs, instr_d):
    """line k alone through refplay (common gmax of the song: the lines' ratios as in render)."""
    used = {e["instr"] for ln in lines for e in ln["events"]}
    gmax = max([s.gain for kk, s in instr_d.items() if kk[0] in used] or [1.0])
    t_end = int(secs * r.TICK_HZ)
    ch = r.Channel(int(secs * r.FS) + 1)
    r.render_line(ch, lines[k], instr_d, gmax, t_end)
    return ch.y, r.FS


def measure(cmd, secs, notes=None):
    OUT.mkdir(parents=True, exist_ok=True)
    lj = json.loads((M / f"build/m5/lines/{cmd}.json").read_text())["lines"]
    lines = songs.decode((M / f"build/m5/streams/{cmd}.bin").read_bytes())
    instr_d = r.load_instr(11025)
    rows = []
    for k, ln in enumerate(lj):
        a, fa = ym_group(cmd, set(ln["channels"]), secs, f"{cmd}_l{k + 1}")
        o, fo = ours_line(lines, k, secs, instr_d)
        rows.append({"line": k + 1, "channels": ln["channels"], "arcade_e": float((a ** 2).sum() / fa),
                     "ours_e": float((o ** 2).sum() / fo)})
    res = {"cmd": cmd, "secs": secs, "lines": rows}
    for name, n in (("L2", 3), ("L1", 2)):
        kept = rows[:n]
        A, O = sum(x["arcade_e"] for x in kept), sum(x["ours_e"] for x in kept)
        res[name] = [round(float(10 * np.log10((x["arcade_e"] / A) / max(x["ours_e"] / O, 1e-12))), 2) if x["ours_e"] > 0 else 0.0
                     for x in kept]
    (OUT / f"{cmd}.json").write_text(json.dumps(res, indent=1))
    print(f"${cmd.upper()}: " + "; ".join(f"line {x['line']} ch{x['channels']} arcade {10 * np.log10(x['arcade_e'] + 1e-20):.1f}"
                                         f" ours {10 * np.log10(x['ours_e'] + 1e-20):.1f} dB" for x in rows))
    print(f"   rule L2 {res['L2']} dB, L1 {res['L1']} dB")
    if notes:
        note_levels(cmd, lj, lines, instr_d, notes - 1, secs)
    return res


def note_levels(cmd, lj, lines, instr_d, k, secs):
    """per instrument of line k: median over its notes of (ours - arcade) RMS dB on [on, off]; the line's median."""
    a, fa = ym_group(cmd, set(lj[k]["channels"]), secs, f"{cmd}_l{k + 1}")
    o, fo = ours_line(lines, k, secs, instr_d)
    req = {i["id"]: i for i in json.loads((M / "build/m5/instr_req.json").read_text())["instruments"]}
    idx = {(s["id"], s["octave"]): s for s in json.loads((M / "build/m5/instr/11025/index.json").read_text())["samples"]}
    evs = r.expand(lines[k], int(secs * r.TICK_HZ)); per = {}
    for i, e in enumerate(evs):
        nxt = evs[i + 1]["on"] if i + 1 < len(evs) else e["on"] + e["len"]
        t0, t1 = e["on"] / r.TICK_HZ, min(e["on"] + e["len"], nxt) / r.TICK_HZ
        if t1 - t0 < 0.03 or t1 > secs:
            continue
        rm = lambda x, f: np.sqrt((x[int(t0 * f):int(t1 * f)] ** 2).mean() + 1e-20)
        per.setdefault(e["instr"], []).append((20 * np.log10(rm(o, fo) / rm(a, fa)), t1 - t0, e["pitch"] // 12))
    allv = [v[0] for vs in per.values() for v in vs]; med = float(np.median(allv))
    print(f"   line {k + 1} notes: median ours - arcade {med:+.2f} dB over {len(allv)} notes")
    for iid, vs in sorted(per.items(), key=lambda kv: -len(kv[1])):
        comps = req[iid]["components"]; kinds = {idx[(iid, o)]["kind"] for _, _, o in vs if (iid, o) in idx}
        print(f"   instr {iid}: {len(vs)} notes, {len(comps)} voice(s) patches {[c['patch'] for c in comps]}, {'/'.join(sorted(kinds))},"
              f" held median {np.median([v[1] for v in vs]):.2f} s, ours - arcade median {np.median([v[0] for v in vs]):+.2f} dB"
              f" (vs line {np.median([v[0] for v in vs]) - med:+.2f})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["measure"])
    ap.add_argument("cmds")
    ap.add_argument("--secs", type=float, default=30.0)
    ap.add_argument("--notes", type=int)
    a = ap.parse_args()
    for c in a.cmds.split(","):
        measure(c, a.secs, a.notes)


if __name__ == "__main__":
    main()
