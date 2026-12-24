#!/usr/bin/env python3
"""songs: the compiled song stream (M5 phase B, b1c2). Format: build/perf/m5b/formats.md "stream".

Input: songm's lines (tools/sound/songm.py). Outputs: build/m5/lines/<cmd>.json, build/m5/streams/<cmd>.bin,
build/m5/instr_req.json (the instruments used by all songs compiled in this run, global ids).
Usage: tools/.venv/bin/python tools/sound/songs.py 17 [0d ...] [--all]
"""
import json, os, sys, struct
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import songm

OUT = os.path.join(songm.ROOT, "build", "m5")
VERSION = 2         # s2f: v2 = v1 + a role byte per line (header) + the audible end per note (F_AUD); v1 decodes
OP_NOTE, OP_WAIT, OP_LOOP, OP_END = 0x80, 0x01, 0x02, 0x03
F_LEN16, F_KF, F_PORTA, F_CHG = 0x01, 0x02, 0x04, 0x08
F_AUD = 0x10       # v2: + aud (u8, u16 if F_LEN16): audible ticks after key-on, present only when < the gate
R_LEAD, R_BASS, R_TUNE, R_PERC, R_HARM = 0x01, 0x02, 0x04, 0x08, 0x10   # v2 role byte; bits 5-7 = lead order
PT_SCALE = 16      # porta per-tick step: 1/16 of 1/64 semitone
DB_STEP = 0.75     # component levels rounded to one TL step


def paula_vol(db):
    return max(0, min(64, round(64 * songm.amp(db))))


class Instruments:
    """global instrument table: key = tuple of components (patch, semitones from the root, kf offset,
    delay ticks, level dB relative to the event's level)."""
    def __init__(self):
        self.keys, self.ids, self.use = [], {}, []

    def get(self, key):
        if key not in self.ids:
            self.ids[key] = len(self.keys); self.keys.append(key)
            self.use.append({"pitches": set(), "longest": 0, "songs": set(), "events": 0})
        return self.ids[key]


def event_components(e, voices):
    """the components sounding in one line event: each note of the event and its matched doubles."""
    comps = []
    for nt, vi in e["notes"]:
        comps.append((nt, 0))
        for m in voices[vi]["members"]:
            b = m.get("amatch", {}).get(id(nt))
            if b is not None:
                comps.append((b, b["on"] - nt["on"]))
    return comps


def compile_song(cmd, instr):
    d, chans, voices, lines, tw, tn = songm.analyse(cmd)
    out_lines = []
    for r, ln in enumerate(lines):
        chs = sorted(c for v in ln["voices"] for c in (m["ch"] for m in voices[v]["members"]))
        lp = [d["loops"][str(voices[v]["lead"])] for v in ln["voices"] if str(voices[v]["lead"]) in d["loops"]]
        loop = (min(l["start_tick"] for l in lp), max(l["end_tick"] for l in lp)) if lp else None
        evs = []
        for e in ln["events"]:
            comps = event_components(e, voices)
            root = min(nt["note"] for nt, _ in comps)
            lead = e["notes"][0][0]
            key = tuple(sorted((nt["patch"], nt["note"] - root, nt["kf"] - lead["kf"], dl,
                                round((nt["gain_db"] - lead["gain_db"]) / DB_STEP) * DB_STEP) for nt, dl in comps))
            iid = instr.get(key)
            u = instr.use[iid]
            u["pitches"].add(root); u["longest"] = max(u["longest"], e["off"] - e["on"]); u["songs"].add(cmd)
            u["events"] += 1
            # b1x fix 1: the player plays changes / portas as the event's pitch (the root): shift the lead's
            # absolute notes by (root - lead) semitones; drop a tie (same pitch, no porta before or now)
            off = root - lead["note"]
            sh = lambda p: p and dict(p, **{"from": p["from"] + 64 * off, "to": p["to"] + 64 * off})
            chg, cur, prt = [], root * 64 + lead["kf"], lead.get("porta")
            for c in (lead.get("changes") or []):
                new = (c["note"] + off) * 64 + c["kf"]
                if not (new == cur and not c.get("porta") and not prt):
                    chg.append({"dt": c["tick"] - e["on"], "note": (c["note"] + off) & 0xFF, "kf": c["kf"],
                                "porta": sh(c.get("porta"))})
                cur, prt = new, c.get("porta")
            evs.append({"on": e["on"], "len": e["off"] - e["on"], "instr": iid, "pitch": root & 0xFF,
                        "kf": lead["kf"], "vol": paula_vol(lead["gain_db"]), "porta": sh(lead.get("porta")),
                        "changes": chg})
        out_lines.append({"rank": r + 1, "channels": chs, "loop": loop, "events": evs})
    end = d["ticks"] if not d["loops"] else None
    return {"cmd": cmd, "tick_hz": d["tick_hz"], "end_tick": end, "lines": out_lines}


def porta_bytes(p):
    return struct.pack(">hhh", p["from"], p["to"], round(p["per_tick"] * PT_SCALE))


def encode_line(ln, end_tick):
    b = bytearray()
    t = 0
    loop = ln["loop"]
    looped = False

    def wait_to(tick):
        nonlocal t
        dt = tick - t
        assert dt >= 0, (tick, t)
        while dt > 255:
            n = min(dt, 0xFFFF)
            b.extend(struct.pack(">BH", OP_WAIT, n)); dt -= n
        t = tick - dt
        return dt
    for e in ln["events"]:
        if loop and not looped and e["on"] >= loop[0]:
            dt = wait_to(loop[0]); b.extend(bytes([OP_WAIT, 0, dt]) if dt else b""); t = loop[0]
            b.append(OP_LOOP); looped = True
        dt = wait_to(e["on"])
        f = (F_LEN16 if e["len"] > 255 else 0) | (F_KF if e["kf"] else 0) | (F_PORTA if e["porta"] else 0) \
            | (F_CHG if e["changes"] else 0) | (F_AUD if e.get("aud") is not None else 0)
        b.extend(bytes([OP_NOTE | f, dt, e["instr"], e["pitch"], e["vol"]]))
        b.extend(struct.pack(">H", e["len"]) if f & F_LEN16 else bytes([e["len"]]))
        if f & F_AUD:
            b.extend(struct.pack(">H", e["aud"]) if f & F_LEN16 else bytes([e["aud"]]))
        if f & F_KF:
            b.append(e["kf"])
        if f & F_PORTA:
            b.extend(porta_bytes(e["porta"]))
        if f & F_CHG:
            b.append(len(e["changes"]))
            for c in e["changes"]:
                b.extend(struct.pack(">HBBB", c["dt"], c["note"], c["kf"], 1 if c["porta"] else 0))
                if c["porta"]:
                    b.extend(porta_bytes(c["porta"]))
        t = e["on"]
    if loop and not looped:
        dt = wait_to(loop[0]); b.extend(bytes([OP_WAIT, 0, dt]) if dt else b""); t = loop[0]; b.append(OP_LOOP)
    endt = loop[1] if loop else end_tick
    dt = wait_to(max(endt, t))
    b.extend(bytes([OP_END, dt]))
    return bytes(b)


def encode(song):
    lines = [encode_line(ln, song["end_tick"]) for ln in song["lines"]]
    hdr = 4 + 3 * len(lines)                                     # v2: offsets, then one role byte per line
    head = bytearray(b"MS" + bytes([VERSION, len(lines)]))
    off = hdr
    for lb in lines:
        head.extend(struct.pack(">H", off)); off += len(lb)
    head.extend(bytes(ln.get("role", 0) for ln in song["lines"]))
    return bytes(head) + b"".join(lines), [len(x) for x in lines]


def decode(blob):
    """-> list of lines: {loop_tick, end_tick, role (v2; 0 in v1), events[{on,len,instr,pitch,kf,vol,porta,changes,
    aud (v2: audible ticks, None = the gate)}]}. Reads v1 and v2."""
    assert blob[:2] == b"MS" and blob[2] in (1, 2), blob[:3]
    n, ver = blob[3], blob[2]
    offs = [struct.unpack_from(">H", blob, 4 + 2 * i)[0] for i in range(n)]
    roles = list(blob[4 + 2 * n: 4 + 3 * n]) if ver >= 2 else [0] * n
    res = []
    for o in offs:
        p, t, evs, loop_t = o, 0, [], None
        def rp(pos):
            fr, to, pt = struct.unpack_from(">hhh", blob, pos)
            return {"from": fr, "to": to, "per_tick": pt / PT_SCALE}, pos + 6
        while True:
            op = blob[p]
            if op == OP_WAIT:
                t += struct.unpack_from(">H", blob, p + 1)[0]; p += 3
            elif op == OP_LOOP:
                loop_t = t; p += 1
            elif op == OP_END:
                t += blob[p + 1]; p += 2; break
            elif op & OP_NOTE:
                f = op & (0x1F if ver >= 2 else 0x0F)
                t += blob[p + 1]
                e = {"on": t, "instr": blob[p + 2], "pitch": blob[p + 3], "vol": blob[p + 4], "kf": 0,
                     "porta": None, "changes": [], "aud": None}
                p += 5
                if f & F_LEN16:
                    e["len"] = struct.unpack_from(">H", blob, p)[0]; p += 2
                else:
                    e["len"] = blob[p]; p += 1
                if f & F_AUD:
                    if f & F_LEN16:
                        e["aud"] = struct.unpack_from(">H", blob, p)[0]; p += 2
                    else:
                        e["aud"] = blob[p]; p += 1
                if f & F_KF:
                    e["kf"] = blob[p]; p += 1
                if f & F_PORTA:
                    e["porta"], p = rp(p)
                if f & F_CHG:
                    k = blob[p]; p += 1
                    for _ in range(k):
                        dt, nn, kf, hp = struct.unpack_from(">HBBB", blob, p); p += 5
                        c = {"dt": dt, "note": nn, "kf": kf, "porta": None}
                        if hp:
                            c["porta"], p = rp(p)
                        e["changes"].append(c)
                evs.append(e)
            else:
                raise ValueError("bad op %02x at %d" % (op, p))
        res.append({"loop_tick": loop_t, "end_tick": t, "events": evs, "role": roles[len(res)]})
    return res


def annotate(song, cmd):
    """s2f v2: the role byte per line (pack.ident: build/m5/ident + mix_author.json "ident"; needs build/m5/lines/<cmd>.json
    written first) and the audible end per event (build/m5/chanrend/<cmd>.json, as pack.load: aud = min(gate w, chanrend),
    stored as ceil ticks only when < w; w = min(len, next on - on)). Returns (roles, events with aud)."""
    import math
    import pack
    c = "%02x" % cmd
    lead, leads, bass, perc = pack.ident(c)
    au = pack.author_ident(c) if pack.IDENT else None
    tune = au.get("tune") if au else None
    harm = set(leads[1:]) if pack.LEADSET == "harm" and len(leads) > 1 else set()
    order = list(leads) or ([lead] if lead is not None else [])
    cf = os.path.join(OUT, "chanrend", c + ".json")
    chr_ = json.load(open(cf))["ch"] if os.path.exists(cf) else {}
    roles, naud = [], 0
    for k, ln in enumerate(song["lines"]):
        r = (R_LEAD if k in order else 0) | (R_BASS if k == bass else 0) | (R_TUNE if k == tune else 0) \
            | (R_PERC if k in perc else 0) | (R_HARM if k in harm else 0) | ((min(7, order.index(k)) << 5) if k in order else 0)
        ln["role"] = r; roles.append(r)
        evs = ln["events"]
        aud = next((chr_[str(ch)]["aud"] for ch in ln["channels"] if str(ch) in chr_ and len(chr_[str(ch)]["aud"]) == len(evs)), None)
        for i, e in enumerate(evs):
            nxt = evs[i + 1]["on"] if i + 1 < len(evs) else e["on"] + e["len"]
            w = max(1, min(e["len"], nxt - e["on"]))
            a = min(w, math.ceil(min(w, aud[i]))) if aud else w
            e["aud"] = a if a < w else None
            naud += e["aud"] is not None
    return roles, naud


def roundtrip(song, blob):
    dec = decode(blob)
    bad = 0
    for ln, dl in zip(song["lines"], dec):
        for a, b in zip(ln["events"], dl["events"]):
            for k in ("on", "len", "instr", "pitch", "kf", "vol"):
                bad += a[k] != b[k]
            bad += a.get("aud") != b["aud"]                                    # v2
            pa, pb = a["porta"], b["porta"]
            if bool(pa) != bool(pb) or (pa and (pa["from"], pa["to"]) != (pb["from"], pb["to"])) \
                    or (pa and abs(pa["per_tick"] - pb["per_tick"]) > 1 / PT_SCALE):
                bad += 1
            bad += len(a["changes"]) != len(b["changes"])
        bad += len(ln["events"]) != len(dl["events"])
        bad += ln.get("role", 0) != dl["role"]
        if ln["loop"]:
            bad += (dl["loop_tick"], dl["end_tick"]) != tuple(ln["loop"])
    return bad, len(dec)


def main(argv):
    cmds = [int(a, 16) for a in argv if not a.startswith("-")]
    if "--all" in argv:
        cmds = sorted(int(f[4:6], 16) for f in os.listdir(songm.EVD) if f.startswith("cmd_"))
    for sub in ("lines", "streams"):
        os.makedirs(os.path.join(OUT, sub), exist_ok=True)
    instr = Instruments()
    for cmd in cmds:
        song = compile_song(cmd, instr)
        json.dump(song, open(os.path.join(OUT, "lines", "%02x.json" % cmd), "w"))   # v2: pack.ident reads it
        roles, naud = annotate(song, cmd)
        blob, sizes = encode(song)
        bad, n = roundtrip(song, blob)
        json.dump(song, open(os.path.join(OUT, "lines", "%02x.json" % cmd), "w"))
        open(os.path.join(OUT, "streams", "%02x.bin" % cmd), "wb").write(blob)
        ne = [len(l["events"]) for l in song["lines"]]
        cum = [4 + 3 * len(sizes) + sum(sizes[:k]) for k in (2, 3, len(sizes))]   # v2 header
        print("$%02X lines %d events %s bytes/line %s total %d (L1 %d, L2 %d) b/event %.2f roundtrip errors %d roles %s aud %d"
              % (cmd, n, ne, sizes, len(blob), cum[0], cum[1], sum(sizes) / max(1, sum(ne)), bad,
                 "".join("%02x" % r for r in roles), naud))
    print("instruments: %d" % len(instr.keys))
    write_instr(instr, cmds)
    return instr


IDGUARD = os.environ.get("M5_IDGUARD", "1") != "0"   # b1k8: 0 = no staleness check (old behaviour)


def idmap_digest(instruments):
    """b1k8: digest of the global id -> instrument key map (instr_req.json's ids and components)."""
    import hashlib
    k = json.dumps([[i["id"], i["components"]] for i in instruments], sort_keys=True)
    return hashlib.sha1(k.encode()).hexdigest()[:16]


def current_digest():
    req = json.load(open(os.path.join(OUT, "instr_req.json")))
    return req.get("idmap_digest") or idmap_digest(req["instruments"])


def idmap_check(idx, where):
    """b1k8: stop when an instrument dir was built from another id map than build/m5/instr_req.json."""
    if not IDGUARD:
        return
    have, want = idx.get("idmap_digest"), current_digest()
    if have != want:
        sys.exit(f"STALE INSTRUMENTS: {where} was built from id map {have} but build/m5/instr_req.json is {want} "
                 f"(songs.py renumbered the ids). Rebuild: instr.py make ... / instr.py perc ... (or M5_IDGUARD=0).")


def write_instr(instr, cmds):
    """build/m5/instr_req.json: what b1i renders (one sample per instrument and octave used)."""
    out = []
    for iid, key in enumerate(instr.keys):
        u = instr.use[iid]
        ps = sorted(u["pitches"])
        octs = defaultdict(list)
        for q in ps:
            octs[q // 12].append(q)
        comps = [{"patch": c[0], "semis": c[1], "kf": c[2], "delay": c[3], "level_db": c[4]} for c in key]
        kind = "patch" if len(key) == 1 else ("chord" if len({c[0] for c in key}) > 1 or
                                               any(c[1] % 12 for c in key) else "group")
        out.append({"id": iid, "kind": kind, "components": comps,
                    "pitch_min": ps[0], "pitch_max": ps[-1],
                    "ref_pitch": {str(o): (min(v) + max(v)) // 2 for o, v in sorted(octs.items())},
                    "longest_ticks": u["longest"] + max(c[3] for c in key),
                    "longest_s": round((u["longest"] + max(c[3] for c in key)) / 99.875, 3),
                    "events": u["events"], "songs": ["%02x" % c for c in sorted(u["songs"])]})
    json.dump({"tick_hz": 99.875, "patches": "build/sound/patches.json (index into its sorted list, as songc)",
               "songs": ["%02x" % c for c in cmds], "idmap_digest": idmap_digest(out), "instruments": out},
              open(os.path.join(OUT, "instr_req.json"), "w"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1:])
