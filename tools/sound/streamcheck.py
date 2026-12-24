#!/usr/bin/env python3
"""streamcheck: decode build/m5/streams/<cmd>.bin (all lines) and lay it against songc's events
(build/m5/events/cmd_XX.json, one pass per channel as songm): every event present? (M5 phase B, b1c2)
Usage: tools/.venv/bin/python tools/sound/streamcheck.py 17 [0d ...] [--all] [--lines N]
s2f (v2): also the role byte per line against pack.ident / mix_author.json, the audible end per note against
build/m5/chanrend (as pack.load) -- check_v2.
"""
import json, os, sys
from collections import Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import songm, songs


def check(cmd, nlines=None):
    blob = open(os.path.join(songs.OUT, "streams", "%02x.bin" % cmd), "rb").read()
    inst = json.load(open(os.path.join(songs.OUT, "instr_req.json")))["instruments"]
    dec = songs.decode(blob)[:nlines]
    got = Counter()
    for ln in dec:
        for e in ln["events"]:
            for c in inst[e["instr"]]["components"]:
                got[(e["on"] + c["delay"], (e["pitch"] + c["semis"]) & 0xFF, c["patch"])] += 1
    d = songm.load(cmd)
    chans = songm.song_window(d)
    want = Counter((n["on"], n["note"] & 0xFF, n["patch"]) for v in chans.values() for n in v)
    hit = sum((want & got).values())
    extra = sum((got - want).values())
    print("$%02X lines %d: song notes %d, stream components %d, present %d (%.1f %%), not in the song %d"
          % (cmd, len(dec), sum(want.values()), sum(got.values()), hit, 100 * hit / sum(want.values()), extra))
    miss = want - got
    if miss:
        print("  missing (first 5):", sorted(miss)[:5])


def check_v2(cmd):
    """v2 fields against their sources: roles (pack.ident, author_ident, LEADSET) and aud (pack.load's audible ticks)."""
    import math
    import pack
    c = "%02x" % cmd
    blob = open(os.path.join(songs.OUT, "streams", c + ".bin"), "rb").read()
    if blob[2] != 2:
        print("$%02X v%d: no v2 fields" % (cmd, blob[2])); return 0
    dec = songs.decode(blob)
    lead, leads, bass, perc = pack.ident(c)
    au = pack.author_ident(c) if pack.IDENT else None
    tune = au.get("tune") if au else None
    order = list(leads) or ([lead] if lead is not None else [])
    harm = set(order[1:]) if pack.LEADSET == "harm" and len(order) > 1 else set()
    want = [(1 if k in order else 0) | (2 if k == bass else 0) | (4 if k == tune else 0) | (8 if k in perc else 0)
            | (16 if k in harm else 0) | ((min(7, order.index(k)) << 5) if k in order else 0) for k in range(len(dec))]
    rbad = sum(w != ln["role"] for w, ln in zip(want, dec))
    pl = pack.load(c)                                   # aud = min(gate, chanrend) per event (float)
    abad = nst = 0
    for ln, pn in zip(dec, pl):
        evs = pn["events"]
        for i, (e, q) in enumerate(zip(ln["events"], evs)):
            nxt = evs[i + 1]["on"] if i + 1 < len(evs) else q["on"] + q["len"]
            w = max(1, min(q["len"], nxt - q["on"]))
            x = min(w, math.ceil(q["aud"]))
            abad += e["aud"] != (x if x < w else None)
            nst += e["aud"] is not None
    print("$%02X v2: roles %s (errors %d); aud stored %d, errors %d (%s)"
          % (cmd, "".join("%02x" % ln["role"] for ln in dec), rbad, nst, abad, pl[0]["aud_src"] if pl else "-"))
    return rbad + abad


if __name__ == "__main__":
    a = sys.argv[1:]
    n = int(a[a.index("--lines") + 1]) if "--lines" in a else None
    cs = [x for x in a if not x.startswith("-") and not (n is not None and x == str(n))]
    if "--all" in a:
        cs = sorted(f[:2] for f in os.listdir(os.path.join(songs.OUT, "streams")) if f.endswith(".bin"))
    err = 0
    for c in cs:
        check(int(c, 16), n)
        err += check_v2(int(c, 16))
    print("v2 errors in all: %d" % err)
