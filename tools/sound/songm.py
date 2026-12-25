#!/usr/bin/env python3
"""songm: merges and ranks of one compiled song (M5 phase B, b1c2).

Input: build/m5/events/cmd_XX.json (tools/sound/songc.py). Rules (docs/m5-design.md 7.3):
 - doubling: channel b doubles channel a when most notes of both match with ONE constant
   (pitch offset, delay) and the same length (+-1 tick): unison / octave / detune / echo.
 - chord: voices whose notes start and end together (+-1 tick) most of the time.
 - ranks: line 1 = lead, line 2 = bass, the rest by sounding time x level.
Usage: tools/.venv/bin/python tools/sound/songm.py 17 [0d ...] [--all] [-v]
"""
import json, os, sys, bisect
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EVD = os.path.join(ROOT, "build", "m5", "events")
TOL = 1            # ticks, start/end tolerance
ECHO_MAX = 96      # ticks, the longest echo delay searched
DOUBLE_MIN = 0.80  # fraction of BOTH channels' notes matched -> one instrument
CHORD_MIN = 0.75   # fraction of the smaller voice's notes coinciding -> chord line


def amp(db):
    return 10.0 ** (db / 20.0)


def load(cmd):
    d = json.load(open(os.path.join(EVD, "cmd_%02x.json" % cmd)))
    return d


def song_window(d):
    """notes of one pass: intro + one loop per channel (all notes of a one-shot)."""
    out = defaultdict(list)
    for n in d["notes"]:
        lp = d["loops"].get(str(n["ch"]))
        if lp and n["on"] >= lp["end_tick"]:
            continue
        out[n["ch"]].append(n)
    # channels may loop with different lengths ($11: 144..3469 ticks): a note's weight counts its
    # repeats over the longest loop (rep); merges only between channels of the same loop length.
    LOOPLEN.clear()
    lens = {ch: (d["loops"][str(ch)]["end_tick"] - d["loops"][str(ch)]["start_tick"]) if str(ch) in d["loops"] else 0
            for ch in out}
    top = max(lens.values()) if lens else 0
    for ch in out:
        out[ch].sort(key=lambda n: n["on"])
        LOOPLEN[ch] = lens[ch]
        for n in out[ch]:
            n["rep"] = top / lens[ch] if lens[ch] else 1.0
    return dict(out)


LOOPLEN = {}


def dur(n):
    return n["off"] - n["on"]


def pair_double(na, nb):
    """best (dp, delay) relation of b to a; returns (dp, delay, matches, kf_mode, gain_diff)."""
    ons = [n["on"] for n in nb]
    hist = Counter()
    for a in na:
        i = bisect.bisect_left(ons, a["on"] - TOL)
        while i < len(nb) and nb[i]["on"] <= a["on"] + ECHO_MAX:
            b = nb[i]
            if abs(dur(b) - dur(a)) <= TOL:
                hist[(b["note"] - a["note"], b["on"] - a["on"])] += 1
            i += 1
    if not hist:
        return None
    # merge delay +-1 around the mode
    best = None
    for (dp, dl), _ in hist.most_common(6):
        c = sum(hist.get((dp, dl + k), 0) for k in (-1, 0, 1))
        if best is None or c > best[2]:
            best = (dp, dl, c)
    dp, dl, _ = best
    # count one-to-one matches and the fine/level offsets
    used, m, kfs, gd, amatch = set(), 0, Counter(), [], {}
    for a in na:
        i = bisect.bisect_left(ons, a["on"] + dl - TOL)
        while i < len(nb) and nb[i]["on"] <= a["on"] + dl + TOL:
            b = nb[i]
            if i not in used and b["note"] - a["note"] == dp and abs(dur(b) - dur(a)) <= TOL:
                used.add(i); m += 1; amatch[id(a)] = b
                kfs[b["kf"] - a["kf"]] += 1
                gd.append(b["gain_db"] - a["gain_db"])
                break
            i += 1
    kf = kfs.most_common(1)[0][0] if kfs else 0
    return dp, dl, m, kf, (sum(gd) / len(gd) if gd else 0.0), used, amatch


def weight(ns):
    return sum(dur(n) * amp(n["gain_db"]) * n["rep"] for n in ns)


# b1x2: what is heard. Each YM channel is rendered alone (ymrender, the song's own patches, build time, from
# the ROM-derived events; never MAME's logs): per note the audible time = min(written, peak -> -AUD_DB), per
# channel the median decay (peak -> -AUD_DB, 2 s window, not capped by the written length) and the centroid.
CHR = os.path.join(ROOT, "build", "m5", "chanrend")
AUD_DB = 20.0
PERC_DECAY = 0.2       # s: a line whose lead channel decays faster ...
PERC_CENTROID = 2000.0  # Hz: ... and is brighter than this is percussion: ranked last
LEAD_MIN = 0.20        # lead / bass candidates: >= this fraction of the top non-percussion weight
AUD = {}               # id(note) -> audible ticks
CHINFO = {}            # ch -> (decay s, centroid Hz)
CHR_VERSION = 2        # session 45: the key by content (1: the events file's mtime)
# session 45 (deferred 293): what a channel's render and measure read besides the events (traced: this file, instr.py
# and what they import, the patches, ymrender), with the sound CPU's ROM and the M5_ switches, by content
CHR_IN = ["tools/sound/songm.py", "tools/sound/instr.py", "tools/roms.py", "tools/analysis/sound_patchrender.py",
          "tools/assets/oki.py", "build/sound/patches.json", "build/m5/bin/ymrender",
          "tools/wasm/SHA256SUMS"]   # ymrender.wasm's identity: in the web builder build/m5/bin/ymrender is an empty stub
_RKEY = []


def render_key():
    if not _RKEY:
        import hashlib
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import instr
        h = hashlib.sha1(json.dumps(sorted((k, v) for k, v in os.environ.items() if k.startswith("M5_"))).encode())
        for f in CHR_IN:
            p = os.path.join(ROOT, f)
            h.update(f.encode() + b"\0" + (open(p, "rb").read() if os.path.isfile(p) else b"\0missing\0") + b"\0")
        _RKEY.append(h.update(instr.z80()) or h.hexdigest())
    return _RKEY[0]


def chan_measure(cmd, d, ch, ns):
    """render channel ch's window notes alone; returns (decay s, centroid Hz, [audible ticks per note])."""
    import subprocess, wave
    import numpy as np
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import instr
    hz, yr = d["tick_hz"], instr.YM_RATE
    smp = lambda t: int(round(t / hz * yr))
    w = [(0, 0, 0x01, 0x02), (0, 0, 0x01, 0x00), (0, 0, 0x0F, 0x00)]
    last = 0
    for n in ns:
        p = instr.patches()[n["patch"]]
        tl = instr.tls(p, n["note"], n["vol"], n["expr"])
        pw = list(instr.patch_writes(p, ch)) + [(0x60 + 8 * k + ch, tl[k]) for k in range(4)]
        pw += [(0x28 + ch, instr.kc_of(n["note"])), (0x30 + ch, (n["kf"] & 0x3F) << 2)]
        t0 = smp(n["on"])
        w += [(t0, 1, 0x08, ch)] + [(t0, 2, r, v) for r, v in pw] + [(t0, 3, 0x08, 0x78 | ch)]
        off = n["off"] if n["off"] is not None else d["ticks"]
        w.append((instr.keyoff_smp(t0, smp(off)), 0, 0x08, ch)); last = max(last, smp(off))   # b1k5: M5_KEYOFF_GAP
    w.sort(key=lambda x: (x[0], x[1]))
    os.makedirs(CHR, exist_ok=True)
    tx, wv = os.path.join(CHR, "tmp_%02x_%d.txt" % (cmd, ch)), os.path.join(CHR, "tmp_%02x_%d.wav" % (cmd, ch))
    with open(tx, "w") as f:
        f.write("\n".join("%d 0x%02X 0x%02X" % (t, r, v) for t, _, r, v in w) + "\nend %d\n" % (last + int(2.5 * yr)))
    subprocess.run([str(instr.BIN), tx, wv], check=True, capture_output=True)
    with wave.open(wv) as f:
        x = np.frombuffer(f.readframes(f.getnframes()), "<i2").astype(float) / 32768
    os.remove(tx); os.remove(wv)
    m = int(0.01 * yr); k = len(x) // m
    e = 10 * np.log10(np.mean(x[: k * m].reshape(k, m) ** 2, axis=1) + 1e-12)
    xs = x[: 2 ** 20]; sp = np.abs(np.fft.rfft(xs)) ** 2; fr = np.fft.rfftfreq(len(xs), 1 / yr)
    cen = float((sp * fr).sum() / max(sp.sum(), 1e-30))
    aud, dec = [], []
    for n in ns:
        ln = dur(n) if n["off"] is not None else d["ticks"] - n["on"]
        i = int(n["on"] / hz * 100); seg = e[i: i + int(ln / hz * 100) + 1]
        if len(seg) < 2:
            aud.append(ln); continue
        j = int(np.argmax(seg[:10])); u = np.nonzero(seg[j:] < seg[j] - AUD_DB)[0]
        aud.append(min(ln, (j + u[0]) / 100 * hz) if len(u) else ln)
        s2 = e[i + j: i + j + 200]; u2 = np.nonzero(s2 < s2[0] - AUD_DB)[0]
        dec.append(u2[0] / 100 if len(u2) else 2.0)
    return (float(np.median(dec)) if dec else 2.0), cen, [float(a) for a in aud]


def audible(cmd, d, chans):
    """fills AUD and CHINFO; writes build/m5/chanrend/<cmd>.json. Session 45 (deferred 293): the renders are kept in
    build/stepcache by the content of the events file and of what render_key() names (the web builder keeps that folder
    between visits); chanrend/<cmd>.json is written on every run (s10port.py changes 10.json after this step)."""
    import hashlib
    AUD.clear(); CHINFO.clear()
    src = os.path.join(EVD, "cmd_%02x.json" % cmd); cf = os.path.join(CHR, "%02x.json" % cmd)
    with open(src, "rb") as f:
        key = [CHR_VERSION, hashlib.sha1(f.read()).hexdigest(), render_key(), {str(c): len(ns) for c, ns in chans.items()}]
    kc = os.path.join(ROOT, "build", "stepcache", "chanrend_%02x_%s.json"
                      % (cmd, hashlib.sha1(json.dumps(key).encode()).hexdigest()[:20]))
    c = json.load(open(kc)) if os.path.exists(kc) else None
    if not c or c.get("key") != key:
        c = {"key": key, "ch": {}}
        for ch, ns in sorted(chans.items()):
            dec, cen, aud = chan_measure(cmd, d, ch, ns)
            c["ch"][str(ch)] = {"decay": dec, "centroid": cen, "aud": aud}
        os.makedirs(os.path.dirname(kc), exist_ok=True)
        t = "%s.%d-%s" % (kc, os.getpid(), os.urandom(3).hex())
        with open(t, "w") as f:
            json.dump(c, f)
        os.replace(t, kc)                       # published by a rename: builds side by side see whole files
    os.makedirs(CHR, exist_ok=True)
    with open(cf, "w") as f:
        json.dump(c, f)
    for ch, ns in chans.items():
        r = c["ch"][str(ch)]
        CHINFO[ch] = (r["decay"], r["centroid"])
        for n, a in zip(ns, r["aud"]):
            AUD[id(n)] = a


def heard(n, start, end):
    """ticks of note n heard inside [start, end): from start to min(end, on + audible)."""
    return max(0, min(end, n["on"] + AUD.get(id(n), 1e9)) - start)


def merges(chans, verbose=False):
    chs = sorted(chans)
    parent = {c: c for c in chs}

    def find(c):
        while parent[c] != c:
            c = parent[c]
        return c
    rel = {}
    for i, a in enumerate(chs):
        for b in chs[i + 1:]:
            r = pair_double(chans[a], chans[b])
            if not r or abs(LOOPLEN[a] - LOOPLEN[b]) > 2:
                continue
            fa, fb = r[2] / len(chans[a]), r[2] / len(chans[b])
            if verbose and min(fa, fb) >= 0.3:
                print("  pair %d-%d dp %+d delay %d match %d (%.0f%% / %.0f%%) kf %+d gain %+.1f dB"
                      % (a, b, r[0], r[1], r[2], 100 * fa, 100 * fb, r[3], r[4]))
            if min(fa, fb) >= DOUBLE_MIN:
                rel[(a, b)] = r
                parent[find(b)] = find(a)
    groups = defaultdict(list)
    for c in chs:
        groups[find(c)].append(c)
    out = []
    for g in groups.values():
        lead = max(g, key=lambda c: weight(chans[c]))
        mem = []
        for c in g:
            if c == lead:
                mem.append({"ch": c, "dp": 0, "delay": 0, "kf": 0, "gain_db": 0.0}); continue
            r = rel.get((lead, c)) or pair_double(chans[lead], chans[c])
            mem.append({"ch": c, "dp": r[0], "delay": r[1], "kf": r[3], "gain_db": round(r[4], 2),
                        "matched": len(r[5]), "amatch": r[6]})
        out.append({"lead": lead, "members": mem})
    return out


def coincide(na, nb):
    ons = [n["on"] for n in nb]
    c = 0
    for a in na:
        i = bisect.bisect_left(ons, a["on"] - TOL)
        while i < len(nb) and nb[i]["on"] <= a["on"] + TOL:
            if abs(nb[i]["off"] - a["off"]) <= TOL:
                c += 1; break
            i += 1
    return c


def voice_amp(v):
    """amplitude factor of a voice note: its lead note x (1 + the doubles' relative amplitudes)."""
    return 1.0 + sum(amp(m["gain_db"]) for m in v["members"] if m["ch"] != v["lead"])


CHORD_LOSS = 0.02  # a chord merge is taken only if the merged line cuts <= 2 % of its sounding time x level


def line_events(chans, voices, vs):
    notes = sorted(((nt, vi) for vi in vs for nt in chans[voices[vi]["lead"]]), key=lambda x: (x[0]["on"], x[0]["note"]))
    evs = []
    for nt, vi in notes:
        e = evs[-1] if evs else None
        if e and len(vs) > 1 and abs(nt["on"] - e["on"]) <= TOL and abs(nt["off"] - e["off"]) <= TOL \
                and vi not in [x[1] for x in e["notes"]]:
            e["notes"].append((nt, vi)); continue
        evs.append({"on": nt["on"], "off": nt["off"], "notes": [(nt, vi)]})
    for k, e in enumerate(evs):
        nxt = evs[k + 1]["on"] if k + 1 < len(evs) else None
        e["end"] = min(e["off"], nxt) if nxt is not None else e["off"]
    return evs


def line_loss(evs):
    full = kept = 0.0
    for e in evs:
        for nt, vi in e["notes"]:
            full += dur(nt) * amp(nt["gain_db"]); kept += max(0, e["end"] - e["on"]) * amp(nt["gain_db"])
    return (full - kept) / full if full else 0.0


def build_lines(chans, voices, verbose=False):
    """chord merges of voices -> lines (greedy, best coincidence first, only if the merged line keeps
    >= 98 % of its sounding time x level); events per line (chords clustered, monophonic cut)."""
    n = len(voices)
    cand = []
    for i in range(n):
        for j in range(i + 1, n):
            na, nb = chans[voices[i]["lead"]], chans[voices[j]["lead"]]
            c = coincide(na, nb)
            f = c / min(len(na), len(nb))
            if verbose and f >= 0.3:
                print("  chord? ch%d-ch%d %d coincide (%.0f%% of the smaller)" % (voices[i]["lead"], voices[j]["lead"], c, 100 * f))
            if f >= CHORD_MIN and abs(LOOPLEN[voices[i]["lead"]] - LOOPLEN[voices[j]["lead"]]) <= 2:
                cand.append((-f, i, j))
    sets = {i: [i] for i in range(n)}
    owner = list(range(n))
    for _, i, j in sorted(cand):
        si, sj = owner[i], owner[j]
        if si == sj:
            continue
        vs = sets[si] + sets[sj]
        loss = line_loss(line_events(chans, voices, vs))
        if verbose:
            print("  merge %s: line loss %.1f%%" % ([voices[v]["lead"] for v in vs], 100 * loss))
        if loss <= CHORD_LOSS:
            sets[si] = vs; del sets[sj]
            for v in vs:
                owner[v] = si
    return [{"voices": vs, "events": line_events(chans, voices, vs)} for vs in sets.values()]


def note_stats(chans, voices, lines):
    """per line: weight (kept sounding time x amplitude), weighted mean pitch, notes kept (channel notes)."""
    for ln in lines:
        w = wp = 0.0
        kept = 0
        for e in ln["events"]:
            d = max(0, e["end"] - e["on"])
            for nt, vi in e["notes"]:
                dbl = [m["amatch"][id(nt)] for m in voices[vi]["members"] if "amatch" in m and id(nt) in m["amatch"]]
                dh = heard(nt, e["on"], e["end"])   # b1x2: audible time, not written ticks
                w += dh * amp(nt["gain_db"]) * nt["rep"]; wp += dh * amp(nt["gain_db"]) * nt["rep"] * nt["note"]
                for b in dbl:   # the doubles sound for their own length, cut like the lead
                    db = heard(b, b["on"], min(b["off"], b["on"] + d))
                    w += db * amp(b["gain_db"]) * b["rep"]; wp += db * amp(b["gain_db"]) * b["rep"] * b["note"]
                if d > 0:
                    kept += 1 + len(dbl)
        ln["weight"], ln["pitch"], ln["kept"] = w, (wp / w if w else 0), kept
        ln["chords"] = sum(1 for e in ln["events"] if len(e["notes"]) > 1)
        ln["shapes"] = len({tuple((vi, nt["patch"], nt["note"] - min(x[0]["note"] for x in e["notes"]))
                                  for nt, vi in sorted(e["notes"], key=lambda x: x[1]))
                            for e in ln["events"] if len(e["notes"]) > 1})


def rank(lines, voices):
    """b1x2 (b1d2 4a): weight = audible time x level. Percussion (lead channel decay < PERC_DECAY and
    centroid > PERC_CENTROID) last. lead = highest weighted mean pitch among non-percussion lines with
    >= LEAD_MIN of the top weight; bass = the heaviest remaining such line below the lead; the rest by weight."""
    for l in lines:
        dec, cen = CHINFO.get(voices[l["voices"][0]]["lead"], (9.0, 0.0))
        l["perc"] = dec < PERC_DECAY and cen > PERC_CENTROID
    cand = [l for l in lines if not l["perc"]] or list(lines)
    top = max(l["weight"] for l in cand)
    big = [l for l in cand if l["weight"] >= LEAD_MIN * top]
    lead = max(big, key=lambda l: l["pitch"])
    low = [l for l in big if l is not lead and l["pitch"] < lead["pitch"]]
    bass = max(low, key=lambda l: l["weight"]) if low else None
    rest = sorted((l for l in cand if l is not lead and l is not bass), key=lambda l: -l["weight"])
    perc = [] if len(cand) == len(lines) else sorted((l for l in lines if l["perc"]), key=lambda l: -l["weight"])
    return [lead] + ([bass] if bass else []) + rest + perc


def analyse(cmd, verbose=False):
    d = load(cmd)
    chans = song_window(d)
    voices = merges(chans, verbose)
    lines = build_lines(chans, voices, verbose)
    audible(cmd, d, chans)
    note_stats(chans, voices, lines)
    lines = rank(lines, voices)
    total_w = sum(heard(n, n["on"], n["off"] if n["off"] is not None else d["ticks"]) * amp(n["gain_db"]) * n["rep"]
                  for v in chans.values() for n in v)
    total_n = sum(len(v) for v in chans.values())
    return d, chans, voices, lines, total_w, total_n


def table_row(cmd):
    d, chans, voices, lines, tw, tn = analyse(cmd)
    cells = ["$%02X" % cmd, str(len(chans)), str(len(voices)), str(len(lines)),
             str(sum(len(v["members"]) - 1 for v in voices)),
             "%d/%d" % (sum(1 for l in lines if l["chords"]), sum(l["shapes"] for l in lines))]
    for k in (2, 3, len(lines)):
        kw = sum(l["weight"] for l in lines[:k]); kn = sum(l["kept"] for l in lines[:k])
        cells.append("%.1f %% / %d" % (100 * (1 - kw / tw), tn - kn))
    lead, bass = lines[0], (lines[1] if len(lines) > 1 else None)
    cells.append("ch%s / %s" % (voices[lead["voices"][0]]["lead"], ("ch%d" % voices[bass["voices"][0]]["lead"]) if bass else "-"))
    if not d["loops"]:
        sec = d["ticks"] / d["tick_hz"]
        cells.append("%.2f s: %d / %d b" % (sec, round(sec * 8000), round(sec * 5512)))
    else:
        cells.append("-")
    return "| " + " | ".join(cells) + " |"


def report(cmd, verbose=False):
    d, chans, voices, lines, tw, tn = analyse(cmd, verbose)
    print("song $%02X: channels %d -> voices %d -> lines %d; notes %d" % (cmd, len(chans), len(voices), len(lines), tn))
    for g in voices:
        if len(g["members"]) > 1:
            print("  double: lead ch%d %s" % (g["lead"], [(m["ch"], m["dp"], m["delay"], m["kf"], m["gain_db"]) for m in g["members"] if m["ch"] != g["lead"]]))
    for r, ln in enumerate(lines):
        chs = [voices[v]["lead"] for v in ln["voices"]]
        mem = [m["ch"] for v in ln["voices"] for m in voices[v]["members"]]
        dec, cen = CHINFO.get(chs[0], (0, 0))
        print("  line %d: ch %s (all %s) events %d chords %d shapes %d pitch %.1f weight %.1f%% decay %.2f s centroid %d%s" % (r + 1, chs, mem, len(ln["events"]), ln["chords"], ln["shapes"], ln["pitch"], 100 * ln["weight"] / tw, dec, cen, " PERC" if ln["perc"] else ""))
    row = {}
    for lv, k in (("L1", 2), ("L2", 3), ("all", len(lines))):
        kw = sum(l["weight"] for l in lines[:k]); kn = sum(l["kept"] for l in lines[:k])
        row[lv] = (100 * (1 - kw / tw), tn - kn)
        print("  %s: sounding time x level lost %.1f%%, notes dropped %d/%d" % (lv, row[lv][0], tn - kn, tn))
    return row


def main(argv):
    global CHORD_MIN
    verbose = "-v" in argv
    for a in argv:
        if a.startswith("--chord-min="):
            CHORD_MIN = float(a.split("=")[1])
    argv = [a for a in argv if not a.startswith("--chord-min=")]
    cmds = [int(a, 16) for a in argv if not a.startswith("-")]
    if "--all" in argv:
        cmds = sorted(int(f[4:6], 16) for f in os.listdir(EVD) if f.startswith("cmd_"))
    if "--table" in argv:
        print("| song | ch | voices | lines | doubles | chord lines/shapes | L1 lost / dropped | L2 | all | lead/bass | one-shot @8000/5512 |")
        print("|---|---|---|---|---|---|---|---|---|---|---|")
        for cmd in cmds:
            print(table_row(cmd))
        return
    for cmd in cmds:
        report(cmd, verbose)


if __name__ == "__main__":
    main(sys.argv[1:])
