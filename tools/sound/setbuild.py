"""M5 stage 5: build a sound set against a byte budget (docs/m5-design.md 11.2, 11.4).

Usage: tools/.venv/bin/python tools/sound/setbuild.py size SET [--irate R] [--prate R] [--lines K]
       tools/.venv/bin/python tools/sound/setbuild.py fit SET --budget BYTES [--stock] [--name N]
SET = a content set name (CONTENT below). Reads build/m5/streams, build/m5/instr/<rate>/index.json,
build/sound/oki/phrases.json, build/sound/log/<run>/oki.tsv. Writes nothing in size mode.
"""
import argparse, json, sys
from pathlib import Path

M = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(M / "tools" / "sound"))
import songs  # noqa: E402

PAULA = 3546895
IRATES = (11025, 8363, 5512)
PRATES = (8500, 7000, 5500, 4250)
TAIL_S = 0.004                                              # s3: each phrase's fade-out (seconds)
ATTRACT_SONGS = ("17", "10", "08", "09", "0a", "0e", "0c", "0b", "11", "0f")  # b2b2 note 10b (MEASURED)

# phrase windows per bot run (frames, from build/sound/inventory.txt music lines; b2b k12.py)
WIN = {"bot1_s1": [(0, 116, "title"), (116, 10**9, "stage1")],
       "bot1_s2": [(0, 104, "title"), (104, 10**9, "stage1")],
       "bot1_s3": [(0, 88, "title"), (88, 35720, "stage1"), (35720, 10**9, "bonus")],
       "bot2_s1": [(0, 148, "title"), (148, 28029, "stage1"), (28029, 29917, "bonus")],
       "bot2_s2": [(0, 88, "title"), (88, 22661, "stage1"), (22661, 24549, "bonus")],
       "bot2_s3": [(0, 148, "title"), (148, 27524, "stage1"), (27524, 29412, "bonus")],
       "bot2_s4": [(0, 92, "title"), (92, 29468, "stage1"), (29468, 31356, "bonus")]}

# content sets: songs (streams, in priority order: the last ones are dropped first) and phrase parts
CONTENT = {"s1": {"songs": ["17", "0d", "14", "16", "04"], "parts": ["stage1", "bonus", "title"]},
           # b1m2: the stock pre-M6 test set: effects alone (no song), stage 1 + bonus + title
           "s1fx": {"songs": [], "parts": ["stage1", "bonus", "title"]}}


def eff(rate):
    """Paula-snapped rate: clock / round(clock / rate)."""
    return PAULA / round(PAULA / rate)


def phrase_ids(parts):
    got = set()
    for run, ws in WIN.items():
        pend = False
        for line in (M / "build/sound/log" / run / "oki.tsv").read_text().splitlines()[1:]:
            fr, _, v = line.split("\t")
            fr, v = int(fr), int(v, 16)
            if pend:
                pend = False
                if any(f0 <= fr < f1 and n in parts for f0, f1, n in ws):
                    got.add(ph)
            elif v & 0x80:
                ph, pend = v & 0x7F, True
    return got


def load_phrases():
    d = json.loads((M / "build/sound/oki/phrases.json").read_text())
    dups = {int(k): v for k, v in d["dups"].items()}
    return {p["id"]: p for p in d["phrases"]}, dups, d["native_rate"]


def pbytes(n, rate, native):
    b = int(n * eff(rate) / native)
    return b + (b & 1)


def index(rate):
    d = json.loads((M / "build/m5/instr" / str(rate) / "index.json").read_text())
    songs.idmap_check(d, f"build/m5/instr/{rate}")            # b1k8: staleness guard
    return {(s["id"], s["octave"]): s for s in d["samples"]}


def song_info(cmd):
    raw = (M / "build/m5/streams" / f"{cmd}.bin").read_bytes()
    n = raw[3]
    offs = [int.from_bytes(raw[4 + 2 * i:6 + 2 * i], "big") for i in range(n)] + [len(raw)]
    lines = songs.decode(raw)
    keys = [{(e["instr"], e["pitch"] // 12) for e in ln["events"]} for ln in lines]
    return {"cmd": cmd, "nlines": n, "line_bytes": [offs[i + 1] - offs[i] for i in range(n)], "keys": keys,
            "hline": 3 if raw[2] >= 2 else 2}                    # s2f: header bytes per line (v2: offset + role)


def measure(cs, irate, prate_of, lines, songs_in=None, phr_in=None):
    """cs: content dict; prate_of: {phrase id: rate}; lines: lines per song (None = all)."""
    idx = index(irate)
    sl = songs_in if songs_in is not None else cs["songs"]
    info = [song_info(c) for c in sl]
    keys, sbytes = set(), 0
    for s in info:
        k = s["nlines"] if lines is None else min(lines, s["nlines"])
        keys |= set().union(*s["keys"][:k])
        b = 4 + s["hline"] * k + sum(s["line_bytes"][:k])
        sbytes += b + (b & 1)
    miss = sorted(k for k in keys if k not in idx)
    ib = sum({idx[k]["file"]: idx[k]["bytes"] for k in keys if k in idx}.values())   # m35: rows sharing a file share its bytes
    ph, dups, native = load_phrases()
    ids = phr_in if phr_in is not None else cs["phr"]
    pb = sum(pbytes(ph[i]["samples"], prate_of[i], native) for i in ids)
    used = [k for k in keys if k in idx]
    tb = table_bytes(len(used), max([k[0] for k in used] or [-1 if not sl else 0]), len(ids), len(sl))  # b1m2: no song -> no instr map
    tb += ext_bytes([idx[k] for k in used], sum(s["nlines"] if lines is None else min(lines, s["nlines"]) for s in info))   # s2f v2
    return {"tbytes": tb, "irate": irate, "lines": lines, "songs": sl, "nsamples": len(keys) - len(miss), "missing": miss,
            "ibytes": ib, "sbytes": sbytes, "nphr": len(ids), "pbytes": pb, "total": ib + sbytes + pb + tb}


HDR, CMDMAP, PHRMAP, OCT = 32, 64, 128, 8
SAMPLE_E, PHRASE_E, STREAM_E = 16, 12, 8


def table_bytes(nsamp, maxid, nphr, nsongs):
    """blob tables (format: build/perf/m5b/formats.md "set"): header, maps, entries."""
    return HDR + CMDMAP + PHRMAP + (maxid + 1) * OCT + nsamp * SAMPLE_E + nphr * PHRASE_E + nsongs * STREAM_E


EXT_HDR, SAMPX_E, LINE_E = 16, 8, 4       # s2f set v2: the extension (formats.md "set v2")


def env_list(s):
    """a sample row's env_vol (b1k7) as the player reads it (REFPLAY_ENV=0: none)."""
    import refplay
    return [int(v) for v in s["env_vol"]] if s.get("env_vol") and refplay.ENV_ON else []


def ext_bytes(rows, nlines):
    """v2 extension: header, a sample-ext entry per sample, a line record per kept line, the env pool (even)."""
    pool = sum(len(env_list(r)) for r in rows)
    return EXT_HDR + SAMPX_E * len(rows) + LINE_E * nlines + pool + (pool & 1)


def fit(cs, budget, stock, lines0=3, order="author", irate0=None):
    """order "author" (b1m2, the author's 2026-12-05 order): L2 -> L1 first, then instruments down, then the
    longest phrases down. order "design" (design 11.2, b2s): instruments, phrases, then L2 -> L1. order "music"
    (s3i2b, the lead's s3 decision): the music untouched (the given instruments and lines); the longest phrases
    down first, 8,500 -> 7,000 -> 5,500 -> 4,250 Hz on both profiles."""
    ph, _, _ = load_phrases()
    irates = IRATES if stock else IRATES[:2]
    prates = PRATES if stock or order == "music" else PRATES[:3]
    longest = sorted(cs["phr"], key=lambda i: -ph[i]["samples"])
    pr = {i: prates[0] for i in cs["phr"]}
    steps = []
    if irate0 is not None and irate0 != irates[0]:            # s2f: start at a given dir (e.g. 11025p)
        irates = (irate0,) + tuple(r for r in irates if r < int(str(irate0).rstrip("p")))
    st = {"irate": irates[0], "lines": lines0}

    def m(tag):
        r = measure(cs, st["irate"], pr, st["lines"])
        steps.append((tag, r))
        return r["total"] <= budget

    if m("start"):
        return steps, pr
    if order == "author" and cs["songs"]:
        while st["lines"] is not None and st["lines"] > 2:     # s2f: lines None = all, never cut here
            st["lines"] -= 1
            if m(f"lines -> L{st['lines'] - 1}"):
                return steps, pr
    for ir in (irates[1:] if cs["songs"] and order != "music" else ()):   # b1m2: no song -> no instrument step
        st["irate"] = ir
        if m(f"instruments -> {ir}"):
            return steps, pr
    for prt in prates[1:]:
        for k, i in enumerate(longest):
            pr[i] = prt
            r = measure(cs, st["irate"], pr, st["lines"])
            if r["total"] <= budget:
                steps.append((f"phrases -> {prt}: the {k + 1} longest", r))
                return steps, pr
        steps.append((f"phrases -> {prt}: all {len(longest)}", r))
    while order == "design" and st["lines"] is not None and st["lines"] > 2:
        st["lines"] -= 1
        if m(f"lines -> L{st['lines'] - 1}"):
            return steps, pr
    return steps, pr


def options(cs, budget, irate, prate, pr_last):
    """what fits when the fixed order does not: drop songs from the end, phrase parts, L1/L0 (no choice)."""
    out = []
    for nd in range(len(cs["songs"])):
        sl = cs["songs"][:len(cs["songs"]) - nd]
        for lines in (3, 2, 1):
            r = measure(cs, irate, pr_last, lines, songs_in=sl)
            out.append((f"songs {'+'.join(sl)} L{lines - 1}", r))
    return out


MAGIC, VERSION = b"MSET", 2          # s2f: v2 = v1 + the extension (header's last u16 = its offset); v1 still read
WAVES = {"": 0, "tri": 1, "square": 2}


def stream_bytes(cmd, k):
    """the stream cut to its first k lines, header rewritten (formats.md "stream")."""
    raw = (M / "build/m5/streams" / f"{cmd}.bin").read_bytes()
    n = raw[3]
    k = n if k is None else min(k, n)
    offs = [int.from_bytes(raw[4 + 2 * i:6 + 2 * i], "big") for i in range(n)] + [len(raw)]
    body = raw[offs[0]:offs[k]]
    roles = raw[4 + 2 * n:4 + 2 * n + k] if raw[2] >= 2 else b""      # s2f: v2 = a role byte per line after the offsets
    sh = offs[0] - (4 + 2 * k + len(roles))
    hdr = raw[:3] + bytes([k]) + b"".join((o - sh).to_bytes(2, "big") for o in offs[:k]) + roles
    return hdr + body


def phrase_pcm(rom, p, rate, native):
    import numpy as np
    sys.path.insert(0, str(M / "tools" / "assets"))
    import oki, resample
    x = oki.decode(rom, p["start"], p["end"]).astype(np.float64)
    y = resample.resample(x, native, eff(rate))
    k = min(len(y), max(8, round(eff(rate) * TAIL_S)))      # s3: the tail fades to 0 (p3e: a phrase that ends on a
    y[-k:] *= np.linspace(1.0, 0.0, k)                      # non-zero sample clicks into the silent loop); length kept
    y = oki.to_s8(y).tobytes()
    return y + b"\0" * (len(y) & 1)


def line_levels(cmd, irate, nk, gmax_set, trims):
    """s2f: per kept line (level, side) of the packed render (refplay.render "pack" + pack): Paula volume =
    vol x scale/255 x level, level = gmax_set / gmax_song x music_gain (loudest note -> 64, x the trim) x 10^(line_db/20);
    side 1 = right, from pack.sides over the whole song (pack.run's window)."""
    import pack
    import refplay as R
    pl = pack.load(cmd, irate)                                 # sets pack's ident globals and LBSET = the dir
    instr = R.load_instr(irate)
    used = {e["instr"] for ln in pl for e in ln["events"]}
    gm = max([v.gain for k, v in instr.items() if k[0] in used] or [1.0])
    loud = max([e["vol"] * v.gain / gm for ln in pl for e in ln["events"] for v in [R.pick(instr, e["instr"], e["pitch"])]
                if v is not None] or [64.0])
    mg = round(round(64.0 / loud, 4) * 10 ** (trims.get(cmd, 0.0) / 20), 4)
    pdb = pack.line_db(cmd, len(pl))
    side, _ = pack.sides(pl, pack.notes(pl, max(ln["end_tick"] or 0 for ln in pl)))
    return [(gmax_set / gm * mg * 10 ** (pdb[k] / 20), 1 if side[k] == "R" else 0) for k in range(nk)]


def aliases(keys, nid0):
    """Session 30 (deferred 239): an instrument with samples at several octaves, one of them past the map's row
    (octave >= OCT: the last column, where the engine's nearest-octave search lands), cannot hold them in one row:
    each such sample gets an id of its own (a row after the others), the lowest one past the row staying when all
    are past it. Returns {(instrument, octave): alias id}; empty for sets without such an instrument (byte-equal)."""
    byi, alias = {}, {}
    for i, o in keys:
        byi.setdefault(i, []).append(o)
    for i, os_ in sorted(byi.items()):
        if len(os_) > 1:
            hi = sorted(x for x in os_ if x >= OCT)
            for o in hi[(0 if any(x < OCT for x in os_) else 1):]:
                alias[(i, o)] = nid0 + len(alias)
    return alias


def realias(b, alias):
    """A stream (formats.md "stream") with its NOTEs of an aliased (instrument, pitch // 12) naming the alias id."""
    if not alias:
        return b
    am = {}
    for (i, o), a in alias.items():
        am.setdefault(i, {})[o] = a
    b = bytearray(b)
    n = b[3]
    offs = [int.from_bytes(b[4 + 2 * i:6 + 2 * i], "big") for i in range(n)] + [len(b)]
    for li in range(n):
        p, e = offs[li], offs[li + 1]
        while p < e:
            op = b[p]
            if op & 0x80:
                f = op & 0x7F
                if b[p + 2] in am and b[p + 3] // 12 in am[b[p + 2]]:
                    b[p + 2] = am[b[p + 2]][b[p + 3] // 12]
                ln = 2 if f & 1 else 1                       # the length; v2 bit4: aud after it, the same width
                q = p + 5 + ln + (ln if f & 16 else 0) + (1 if f & 2 else 0) + (6 if f & 4 else 0)
                if f & 8:
                    cnt = b[q]
                    q += 1
                    for _ in range(cnt):
                        q += 5 + (6 if b[q + 4] else 0)
                p = q
            elif op == 1:
                p += 3
            elif op == 2:
                p += 1
            elif op == 3:
                p += 2
            else:
                raise ValueError(f"stream op ${op:02X} at {p}: not a stream")
    return bytes(b)


def build_blob(cs, irate, pr, lines, trims=None, led=False):
    """returns (blob bytes, report lines). Layout: build/perf/m5b/formats.md "set"."""
    import hashlib
    sys.path.insert(0, str(M / "tools" / "assets"))
    import oki
    idx = index(irate)
    ph, dups, native = load_phrases()
    rom = oki.load_oki_rom()
    keys = set()
    for c in cs["songs"]:
        si = song_info(c)
        k = si["nlines"] if lines is None else min(lines, si["nlines"])
        keys |= set().union(*si["keys"][:k])
    keys = sorted(k for k in keys if k in idx)
    assert len(keys) < 255 and len(cs["phr"]) < 255 and all(int(c, 16) < CMDMAP for c in cs["songs"])
    nids = max([k[0] for k in keys] or [-1]) + 1   # b1m2: effects-alone set
    alias = aliases(keys, nids)                     # session 30 (deferred 239): samples past the map's row
    nids += len(alias)
    assert nids <= 255
    tb = table_bytes(len(keys), nids - 1, len(cs["phr"]), len(cs["songs"]))
    xo = tb                                                    # s2f v2: the extension starts after the phrase entries
    tb += ext_bytes([idx[k] for k in keys], sum(stream_bytes(c, lines)[3] for c in cs["songs"]))
    data, ents = bytearray(), {"stream": [], "sample": [], "phrase": []}

    def put(b):
        off = tb + len(data)
        data.extend(b)
        if len(data) & 1:
            data.append(0)
        return off
    for c in cs["songs"]:
        b = realias(stream_bytes(c, lines), alias)
        ents["stream"].append((int(c, 16), b[3], len(b), put(b)))
    gmax = max([idx[k]["gain"] for k in keys] or [1.0])   # b1m2: effects-alone set
    idir = M / "build/m5/instr" / str(irate)
    fo = {}                                                     # m35: rows sharing a file share its bytes
    for k in keys:
        s = idx[k]
        b = (idir / s["file"]).read_bytes()
        assert len(b) % 2 == 0 and s["loop_start"] % 2 == 0 and s["loop_len"] % 2 == 0
        if s["file"] not in fo:
            fo[s["file"]] = put(b)
        ents["sample"].append((fo[s["file"]], len(b) // 2, s["loop_start"] // 2, s["loop_len"] // 2, s["period"],
                               s["ref_pitch"] & 0xFF, round(255 * s["gain"] / gmax), alias.get(k, k[0]), k[1]))
    for i in cs["phr"]:
        b = phrase_pcm(rom, ph[i], pr[i], native)
        ents["phrase"].append((put(b), len(b) // 2, round(PAULA / pr[i]), i, pr[i]))
    cmap = bytearray([0xFF] * CMDMAP)
    for j, e in enumerate(ents["stream"]):
        cmap[e[0]] = j
    pmap = bytearray([0xFF] * PHRMAP)
    pos = {e[3]: j for j, e in enumerate(ents["phrase"])}
    for oid in range(PHRMAP):
        t = dups.get(oid, oid)
        if t in pos:
            pmap[oid] = pos[t]
    imap = bytearray([0xFF] * (nids * OCT))
    octs = {}
    for e in ents["sample"]:
        octs.setdefault(e[7], []).append(e[8])
    for j, e in enumerate(ents["sample"]):
        # an octave past the row (s3b4b3: instr 5 at octave 18, pitch 216) goes in its last column, where the
        # engine's nearest-octave search finds it first; exact only when it is the instrument's one sample
        if e[8] >= OCT and len(octs[e[7]]) > 1:
            raise ValueError(f"instrument {e[7]}: octave {e[8]} with other octaves {octs[e[7]]}: the map cannot hold it")
        imap[e[7] * OCT + min(e[8], OCT - 1)] = j
    tab = bytearray(cmap + pmap + imap)
    for e in ents["stream"]:
        tab += bytes([e[0], e[1]]) + e[2].to_bytes(2, "big") + e[3].to_bytes(4, "big")
    for e in ents["sample"]:
        tab += e[0].to_bytes(4, "big") + b"".join(v.to_bytes(2, "big") for v in e[1:5]) + bytes(e[5:9])
    for e in ents["phrase"]:
        tab += e[0].to_bytes(4, "big") + e[1].to_bytes(2, "big") + e[2].to_bytes(2, "big") + bytes([e[3], 0, 0, 0])
    assert HDR + len(tab) == xo
    gl = max([idx[k]["gain"] for k in keys] or [1.0])
    trims = trims or {}
    lrec = [r for e in ents["stream"] for r in line_levels(f"{e[0]:02x}", irate, e[1], gl, trims)]
    envs = [env_list(idx[k]) for k in keys]
    sx, pool = [], bytearray()
    for k, ev in zip(keys, envs):
        t = idx[k]
        lag = round(100.0 / t["trem_hz"]) if t.get("trem_db") else 0
        sx.append((len(pool) if ev else 0xFFFF, len(ev), lag, round(4 * t.get("trem_db", 0.0)) if lag else 0,
                   WAVES[t.get("trem_wave", "")] if lag else 0))
        pool += bytes(ev)
    pool += b"\0" * (len(pool) & 1)
    xs, xl = xo + EXT_HDR, xo + EXT_HDR + SAMPX_E * len(keys)
    xp = xl + LINE_E * len(lrec)
    lq = [min(0xFFFF, round(L * 65536 / 255)) for L, _ in lrec]
    sub = "p" if str(irate).endswith("p") else ""
    ext = (b"EX" + (xp + len(pool) - xo).to_bytes(2, "big") + (1 if led else 0).to_bytes(2, "big")
           + b"".join(v.to_bytes(2, "big") for v in (xs, xl, xp, len(pool), 1 if sub else 0)))
    ext += b"".join(e[0].to_bytes(2, "big") + e[1].to_bytes(2, "big") + bytes([e[2], e[3], e[4], 0]) for e in sx)
    ext += b"".join(q.to_bytes(2, "big") + bytes([sd, 0]) for q, (_, sd) in zip(lq, lrec)) + pool
    tab += ext
    assert HDR + len(tab) == tb and tb < 0x10000, (HDR + len(tab), tb)
    total = HDR + len(tab) + len(data)
    csum = sum(data) & 0xFFFFFFFF
    hdr = (MAGIC + VERSION.to_bytes(2, "big") + b"".join(v.to_bytes(2, "big") for v in
           (len(ents["stream"]), len(ents["sample"]), len(ents["phrase"]), nids, lines or 0))
           + total.to_bytes(4, "big") + tb.to_bytes(4, "big") + csum.to_bytes(4, "big") + int(str(irate).rstrip("p")).to_bytes(2, "big")
           + xo.to_bytes(2, "big"))                         # s2f v2: the extension's offset
    blob = hdr + tab + data
    rep = [f"blob {total} tables {tb} data {len(data)} streams {len(ents['stream'])} samples {len(ents['sample'])}"
           f" phrases {len(ents['phrase'])} nids {nids} lines {lines or 0} irate {irate} csum {csum:08x}"
           f" sha1 {hashlib.sha1(blob).hexdigest()}"]
    rep += [f"stream cmd {e[0]:02x} lines {e[1]} bytes {e[2]} off {e[3]}" for e in ents["stream"]]
    rep += [f"sample id {e[7]} oct {e[8]} words {e[1]} loop {e[2]} {e[3]} period {e[4]} off {e[0]}"
            for e in ents["sample"]]
    rep += [f"phrase id {e[3]} words {e[1]} period {e[2]} off {e[0]}" for e in ents["phrase"]]
    rep += [f"ext off {xo} bytes {xp + len(pool) - xo} led {1 if led else 0} idir {sub or '-'} sampx {xs} lines {xl} pool {xp} {len(pool)}"]
    rep += [f"sampx id {k[0]} oct {k[1]} env {e[0]} {e[1]} trem {e[2]} {e[3]} {e[4]}" for k, e in zip(keys, sx)]
    rep += [f"line {j} level {q} side {sd}" for j, (q, (_, sd)) in enumerate(zip(lq, lrec))]
    return blob, rep


def read_blob(blob):
    """the reader: parses a blob, checks its structure, returns the report lines (as build_blob's)."""
    import hashlib
    u16 = lambda o: int.from_bytes(blob[o:o + 2], "big")
    u32 = lambda o: int.from_bytes(blob[o:o + 4], "big")
    err = []
    ver = u16(4)
    if blob[:4] != MAGIC or ver not in (1, 2):                  # s2f2: v1 and v2 read
        return None, ["bad magic/version"]
    ns, nm, np_, nids, lines = (u16(6 + 2 * i) for i in range(5))
    total, tb, csum, irate = u32(16), u32(20), u32(24), u16(28)
    if total != len(blob):
        err.append(f"total {total} != file {len(blob)}")
    xo = u16(30) if ver >= 2 else tb                           # s2f2: v2 = the extension's offset
    if xo != table_bytes(nm, nids - 1, np_, ns):
        err.append("table size")
    if sum(blob[tb:]) & 0xFFFFFFFF != csum:
        err.append("checksum")
    o = HDR
    cmap, pmap, imap = blob[o:o + CMDMAP], blob[o + CMDMAP:o + CMDMAP + PHRMAP], blob[o + CMDMAP + PHRMAP:o + CMDMAP + PHRMAP + nids * OCT]
    o += CMDMAP + PHRMAP + nids * OCT
    rep = [f"blob {total} tables {tb} data {total - tb} streams {ns} samples {nm} phrases {np_} nids {nids}"
           f" lines {lines} irate {irate} csum {csum:08x} sha1 {hashlib.sha1(blob).hexdigest()}"]
    spans, skeys, nl = [], [], 0
    for j in range(ns):
        c, k, b, off = blob[o], blob[o + 1], u16(o + 2), u32(o + 4)
        o += STREAM_E
        rep.append(f"stream cmd {c:02x} lines {k} bytes {b} off {off}")
        spans.append((off, b))
        nl += k
        if cmap[c] != j or blob[off:off + 2] != b"MS" or blob[off + 3] != k:
            err.append(f"stream {c:02x}")
    for j in range(nm):
        off, w, ls, ll, per = u32(o), u16(o + 4), u16(o + 6), u16(o + 8), u16(o + 10)
        rp, vol, i, octv = blob[o + 12:o + 16]
        o += SAMPLE_E
        rep.append(f"sample id {i} oct {octv} words {w} loop {ls} {ll} period {per} off {off}")
        spans.append((off, 2 * w))
        skeys.append((i, octv))
        if imap[i * OCT + min(octv, OCT - 1)] != j or ls + ll > w or per < 113:
            err.append(f"sample {i}/{octv}")
    for j in range(np_):
        off, w, per, i = u32(o), u16(o + 4), u16(o + 6), blob[o + 8]
        o += PHRASE_E
        rep.append(f"phrase id {i} words {w} period {per} off {off}")
        spans.append((off, 2 * w))
        if pmap[i] != j or per < 113:
            err.append(f"phrase {i}")
    for off, b in spans:
        if off & 1 or off < tb or off + b > total:
            err.append(f"span {off}+{b}")
    if any(v != 0xFF and v >= ns for v in cmap) or any(v != 0xFF and v >= np_ for v in pmap) \
            or any(v != 0xFF and v >= nm for v in imap):
        err.append("map index")
    if ver >= 2:
        r2, e2 = read_ext(blob, xo, tb, skeys, nl)
        rep, err = rep + r2, err + e2
        if r2 and " idir p " in r2[0]:                          # the dir name: <rate>p
            rep[0] = rep[0].replace(f" irate {irate} ", f" irate {irate}p ")
    return rep, err


def read_ext(blob, xo, tb, skeys, nl):
    """s2f2: the v2 extension (formats.md "set v2"): report lines as build_blob's, structural errors."""
    u16 = lambda o: int.from_bytes(blob[o:o + 2], "big")
    if blob[xo:xo + 2] != b"EX":
        return [], ["ext magic"]
    nb, led, xs, xl, xp, npool, idir = (u16(xo + 2 + 2 * i) for i in range(7))
    rep = [f"ext off {xo} bytes {nb} led {led} idir {'p' if idir else '-'} sampx {xs} lines {xl} pool {xp} {npool}"]
    err = [] if (xo + nb == tb == xp + npool and not npool & 1 and xs == xo + EXT_HDR and xl == xs + SAMPX_E * len(skeys)
                 and xp == xl + LINE_E * nl and led < 2 and idir < 2) else ["ext layout"]
    for j, (i, octv) in enumerate(skeys):
        o = xs + SAMPX_E * j
        eo, et, (lag, dep, wv, z) = u16(o), u16(o + 2), blob[o + 4:o + 8]
        rep.append(f"sampx id {i} oct {octv} env {eo} {et} trem {lag} {dep} {wv}")
        env_bad = (eo == 0xFFFF) != (et == 0) or (et and (eo + et > npool or max(blob[xp + eo:xp + eo + et]) > 64))
        if env_bad or wv > 2 or z or (lag == 0 and (dep or wv)):
            err.append(f"sampx {i}/{octv}")
    for j in range(nl):
        o = xl + LINE_E * j
        rep.append(f"line {j} level {u16(o)} side {blob[o + 2]}")
        if blob[o + 2] > 1 or blob[o + 3]:
            err.append(f"line {j}")
    return rep, err


def check_src(blob, rep, trims):
    """s2f2: the v2 fields against their sources: sampx vs index.json (env_vol, trem_*); each stream copy vs
    build/m5/streams cut to its lines, roles by streamcheck.check_v2 (pack.ident / mix_author); the player's volume
    (vol x scale x level >> 16) vs refplay's pack-mode v per note; sides vs refplay's 90 s window (info)."""
    import pack, streamcheck
    import refplay as R
    dig = lambda ln: [int(v) for v in ln.split() if v.isdigit()]
    t0, ext = rep[0].split(), next(ln.split() for ln in rep if ln.startswith("ext "))
    ir = t0[t0.index("irate") + 1]
    ir = int(ir) if ir.isdigit() else ir
    idx, instr, xp, err = index(ir), R.load_instr(ir), int(ext[ext.index("pool") + 1]), []
    for i, o, eo, et, lag, dep, wv in (dig(ln) for ln in rep if ln.startswith("sampx ")):
        s = idx[(i, o)]
        l0 = round(100.0 / s["trem_hz"]) if s.get("trem_db") else 0
        want = (l0, round(4 * s.get("trem_db", 0.0)) if l0 else 0, WAVES[s.get("trem_wave", "")] if l0 else 0)
        if list(blob[xp + eo:xp + eo + et]) != env_list(s) or (lag, dep, wv) != want:
            err.append(f"src sampx {i}/{o}")
    sb = HDR + CMDMAP + PHRMAP + int.from_bytes(blob[12:14], "big") * OCT + int.from_bytes(blob[6:8], "big") * STREAM_E
    scale = {tuple(dig(ln)[:2]): blob[sb + SAMPLE_E * j + 13] for j, ln in enumerate(x for x in rep if x.startswith("sample "))}
    key_of, lv = {id(v): k for k, v in instr.items()}, [dig(ln) for ln in rep if ln.startswith("line ")]
    st = {"n": 0, "d0": 0, "d1": 0, "dmore": 0, "dmax": 0, "rnd_d0": 0, "miss": 0, "side_diff": 0}
    j = 0
    for t in (ln.split() for ln in rep if ln.startswith("stream ")):
        c, k, nb, off = t[2], int(t[4]), int(t[6]), int(t[8])
        if blob[off:off + nb] != stream_bytes(c, k):
            err.append(f"src stream {c}")
        if streamcheck.check_v2(int(c, 16)):
            err.append(f"src roles {c}")
        pl = pack.load(c, ir)
        used = {e["instr"] for x in pl for e in x["events"]}
        gm = max([v.gain for q, v in instr.items() if q[0] in used] or [1.0])
        loud = max([e["vol"] * v.gain / gm for x in pl for e in x["events"] for v in [R.pick(instr, e["instr"], e["pitch"])]
                    if v is not None] or [64.0])
        mg = round(round(64.0 / loud, 4) * 10 ** (trims.get(c, 0.0) / 20), 4)
        pdb = pack.line_db(c, len(pl))
        sref, _ = pack.sides(pl, pack.notes(pl, min(max(x["end_tick"] or 0 for x in pl), int(90.0 * R.TICK_HZ))))
        for kk in range(k):
            q, sd = lv[j][1], lv[j][2]
            j += 1
            st["side_diff"] += (sd == 1) != (sref[kk] == "R")
            for e in pl[kk]["events"]:
                v = R.pick(instr, e["instr"], e["pitch"])
                if v is None:
                    continue
                if key_of[id(v)] not in scale:
                    st["miss"] += 1
                    continue
                vr = min(64, round(e["vol"] * v.gain / (gm / mg) * 10 ** (pdb[kk] / 20)))
                x = e["vol"] * scale[key_of[id(v)]] * q
                d = abs(min(64, x >> 16) - vr)
                st["n"] += 1
                st["d0" if d == 0 else "d1" if d == 1 else "dmore"] += 1
                st["dmax"] = max(st["dmax"], d)
                st["rnd_d0"] += min(64, (x + 0x8000) >> 16) == vr
    print("src: player vol vs refplay v " + " ".join(f"{a} {b}" for a, b in st.items()))
    return err + (["src levels"] if st["dmore"] or st["miss"] else [])


def place(blob, pieces):
    """b3e --place ADDR:SIZE,...: the set cut into pieces at fixed addresses (m2.py --snd-blob, the fast build).
    Header, tables and extension stay at the first piece's start; each data item whole, the largest first into the
    first piece with room; its entry's offset becomes its address - the first piece's address (no relocation at
    run time). Returns (piece bytes list, report lines)."""
    nst, nsa, nph, nid = (int.from_bytes(blob[k:k + 2], "big") for k in (6, 8, 10, 12))
    do = int.from_bytes(blob[20:24], "big")
    e = HDR + CMDMAP + PHRMAP + nid * OCT                      # stream entries, then samples, then phrases
    items = [(e + STREAM_E * k + 4, 2, "stream", k) for k in range(nst)]
    e += STREAM_E * nst
    items += [(e + SAMPLE_E * k, 4, "sample", k) for k in range(nsa)]
    e += SAMPLE_E * nsa
    items += [(e + PHRASE_E * k, 4, "phrase", k) for k in range(nph)]
    ents = []
    for pos, _, kind, k in items:                              # pos = the entry's u32 offset field
        ents.append([pos, kind, k, int.from_bytes(blob[pos:pos + 4], "big")])
    offs = sorted({x[3] for x in ents}) + [len(blob)]
    for x in ents:
        x.append(offs[offs.index(x[3]) + 1] - x[3])
    bufs, room = [bytearray(blob[:do])] + [bytearray() for _ in pieces[1:]], [s for _, s in pieces]
    rep, done = [], {}
    for x in sorted(ents, key=lambda y: -y[4]):
        if x[3] not in done:
            j = next((j for j in range(len(pieces)) if len(bufs[j]) + x[4] <= room[j]), None)
            if j is None:
                raise SystemExit(f"--place: {x[1]} {x[2]} ({x[4]} b) fits no piece")
            done[x[3]] = (j, pieces[j][0] + len(bufs[j]) - pieces[0][0])
            bufs[j] += blob[x[3]:x[3] + x[4]]
        j, no = done[x[3]]
        bufs[0][x[0]:x[0] + 4] = no.to_bytes(4, "big")          # the item's size: to the next offset
        rep.append(f"place {x[1]} {x[2]} bytes {x[4]} piece {j} at ${pieces[0][0] + no:06X}")
    rep += [f"piece {j} ${a:06X} size {s} used {len(bufs[j])} free {s - len(bufs[j])}" for j, (a, s) in enumerate(pieces)]
    return [bytes(b) for b in bufs], rep


def content(name):
    cs = dict(CONTENT[name])
    _, dups, _ = load_phrases()
    cs["phr"] = sorted({dups.get(i, i) for i in phrase_ids(set(cs["parts"]))})
    return cs


def fmt(r):
    return (f"instr @{r['irate']} L{'all' if r['lines'] is None else r['lines'] - 1}: {r['nsamples']} samples "
            f"{r['ibytes']:,} b (missing {len(r['missing'])}); streams {len(r['songs'])} {r['sbytes']:,} b; "
            f"phrases {r['nphr']} {r['pbytes']:,} b; tables {r['tbytes']:,} b; total {r['total']:,} b")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["size", "fit", "build", "check"])
    ap.add_argument("set")
    ap.add_argument("--irate", default="11025", help="instrument dir under build/m5/instr (11025, 11025p, ...)")
    ap.add_argument("--prate", type=int, default=8500)
    ap.add_argument("--lines", default=None, help="lines kept per song (L1 = 2, L2 = 3; all = every line)")
    ap.add_argument("--trims", default="", help="s2f: balance.py --json files (comma list; later files win): music trims")
    ap.add_argument("--led", action="store_true", help="s2f: the LED filter's default ON in the set (default off)")
    ap.add_argument("--budget", type=int, default=0)
    ap.add_argument("--out", help="build: blob path (the report = same path, .txt)")
    ap.add_argument("--place", default="", help="b3e, build: ADDR:SIZE,... (hex ok) -> OUT.p<j>.bin pieces at fixed "
                    "addresses (offsets absolute from the first piece) + OUT.place.txt; the flat blob is kept")
    ap.add_argument("--stock", action="store_true", help="stock order: instruments to 5,512, phrases to 4,250")
    ap.add_argument("--order", choices=["author", "design", "music"], default="author",
                    help="author (b1m2): L2 -> L1 before any rate; design (b2s, 11.2): rates first, lines last; "
                    "music (s3i2b): instruments and lines untouched, the longest phrases down to 4,250 Hz")
    a = ap.parse_args()
    a.irate = int(a.irate) if a.irate.isdigit() else a.irate
    a.lines = 3 if a.lines is None else (None if a.lines == "all" else int(a.lines))   # s2f2: L2 default; all only by --lines all
    trims = {}
    for f in [x for x in a.trims.split(",") if x]:
        trims.update({c: r["music_trim_db"] for c, r in json.loads(Path(f).read_text())["songs"].items()})
    if a.mode == "check":  # SET = the blob path; compares with its .txt report
        blob = Path(a.set).read_bytes()
        rep, err = read_blob(blob)
        want = [ln for ln in Path(a.set).with_suffix(".txt").read_text().splitlines()
                if ln.startswith(("blob ", "stream ", "sample ", "phrase ", "ext ", "sampx ", "line "))]
        if rep != want:
            diff = [(x, y) for x, y in zip(rep or [], want) if x != y][:5]
            err.append(f"report differs: {len(rep or [])} vs {len(want)} lines; first {diff}")
        if not err and any(ln.startswith("ext ") for ln in rep):            # s2f2: v2 fields vs their sources
            tl = [ln for ln in Path(a.set).with_suffix(".txt").read_text().splitlines() if ln.startswith("trims ")]
            err += check_src(blob, rep, json.loads(tl[0][6:tl[0].rindex(" from ")]) if tl else {})
        print(f"{a.set}: {'OK' if not err else 'FAIL'} ({len(want)} report lines) {err[:5]}")
        sys.exit(1 if err else 0)
    cs = content(a.set)
    print(f"set {a.set}: songs {'+'.join(cs['songs'])}; phrase ids {len(cs['phr'])}")
    silent = [c for c in ATTRACT_SONGS if c not in cs["songs"]]
    print(f"attract stage songs not in the set (mapped to silence): {len(silent)} {'+'.join(silent)}")
    if a.mode in ("size",):
        r = measure(cs, a.irate, {i: a.prate for i in cs["phr"]}, a.lines)
        print(fmt(r))
    if a.mode in ("fit", "build"):
        steps, pr = fit(cs, a.budget, a.stock, lines0=a.lines, order=a.order, irate0=a.irate)
        print(f"fit to {a.budget:,} b ({'stock' if a.stock else 'fast'} rates, {a.order} order):")
        for tag, r in steps:
            print(f"  {tag:34s} {fmt(r)}  [{'fits' if r['total'] <= a.budget else 'over'} {a.budget - r['total']:+,}]")
        last = steps[-1][1]
        if a.mode == "build":
            if last["total"] > a.budget:
                sys.exit("does not fit: no blob written")
            blob, rep = build_blob(cs, last["irate"], pr, last["lines"], trims, a.led)
            out = Path(a.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(blob)
            hd = [f"set {a.set} budget {a.budget} {'stock' if a.stock else 'fast'}; measured total {last['total']}"]
            hd += [f"step {t}: {fmt(r)}" for t, r in steps]
            hd += [f"trims {json.dumps(trims, sort_keys=True)} from {a.trims or '-'}"]
            out.with_suffix(".txt").write_text("\n".join(hd + rep) + "\n")
            print(rep[0])
            if a.place:
                pcs = [tuple(int(v, 0) for v in x.split(":")) for x in a.place.split(",")]
                bufs, prep = place(blob, pcs)
                for j, b in enumerate(bufs):
                    out.with_suffix(f".p{j}.bin").write_bytes(b)
                out.with_suffix(".place.txt").write_text("\n".join(prep) + "\n")
                print("\n".join(prep[-len(pcs):]))
        if last["total"] > a.budget:
            print("does not fit; options (author's choice):")
            for tag, r in options(cs, a.budget, last["irate"], 0, pr):
                if r["total"] <= a.budget:
                    print(f"  {tag:34s} total {r['total']:,} b (room {a.budget - r['total']:+,})")


if __name__ == "__main__":
    main()
