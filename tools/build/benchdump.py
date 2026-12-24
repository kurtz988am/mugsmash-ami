#!/usr/bin/env python3
"""bench.py dump SRC: the state dumps of a `bench.py build --dump` disk (debug; build/perf/i4s3/z2_note.md).

SRC: a directory with the copied RESULTnn.TXT files, one file, or an .adf. The dump parts ('MBDM') are
put together per slot, unpacked (bench.s bn_dpack: control word c, bit 15 set = c & $7fff zero words,
else c literal words) and read (slot header 'MBDS', the shown buffer's 240 lines of 384 bytes, the
renderer's regions). Per dump: MAME's picture at Vref (tag, or tag - 1 for a VERTB snapshot; m2check's
Renderer as bench.py diag), the window's 320 x 240 pixels from the dump at the recorded bitmap x, the
differing pixels (count, rows, columns, word columns, 8-line bands, bounding box), a got | want | diff PNG,
the regions as .bin files, and spr's object lists of both buffers (SV_BL) with the objects whose box
overlaps the differing pixels. Exit 0 only if every dump had a reference and none differs.
"""
import argparse
import json
import re
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import benchdiag as BD                         # files_of, CAPS, ROOT, m2check on the path

ROOT = BD.ROOT
PART = struct.Struct(">4sHHHHIIIII")           # 'MBDM', version, slot, part, parts, build, raw, packed, offset, n
SLOT = struct.Struct(">4sHHHHIHHHHIIIIIHHI")   # 'MBDS', ver, run, slot, trigger, tag, buf, src, x, line, vbl,
                                               # frames, bitmap base, build, raw bytes, regions, header, pixel bytes
REGIONS = {9: ["R_VARS", "R_EXPORT", "VIEW_A", "VIEW_B", "SPR_VARS", "SPR_LISTS", "COPPER", "R_LOG", "PFDATA"],
           11: ["R_VARS", "R_EXPORT", "VIEW_A", "VIEW_B", "SPR_VARS", "SPR_LISTS", "COP_LISTS", "COP_CHAIN0",
                "COP_CHAIN1", "R_LOG", "PFDATA"],      # z2 disks | z3: the chain buffers cut after their end
           10: ["R_VARS", "R_EXPORT", "VIEW_A", "VIEW_B", "SPR_VARS", "SPR_LISTS", "COP_LISTS", "COP_CHAIN", "R_LOG",
                "PFDATA"]}             # z4: the buffer's own chain buffer only (named COP_CHAIN0 for A, 1 for B)
PAIR2 = ["SPR_VARS", "SPR_LIST", "COP_CHAIN"]  # z4 (slot version 2): a pair's second slot, its own buffer's state
TRIG = {1: "mouse", 2: "dump-at", 3: "end of run 1", 4: "auto"}
SCEN_OF_RUN = {0: "m1_stage1", 1: "m1_stage1", 2: "duo1_stage1", 3: "duo1_stage1"}
W, H, LB = 320, 240, 384


def unpack(b: bytes) -> bytes:
    out, i = bytearray(), 0
    while i + 2 <= len(b):
        c = int.from_bytes(b[i:i + 2], "big")
        i += 2
        if c & 0x8000:
            out += bytes(2 * (c & 0x7FFF))
        else:
            out += b[i:i + 2 * c]
            i += 2 * c
    return bytes(out)


def equates(path: Path, prefix: str) -> dict:
    eq = {}
    for ln in path.read_text(errors="replace").splitlines():
        m = re.match(r"^(" + prefix + r"\w+)\s*=\s*(\$[0-9a-fA-F]+|\d+)\s*(;.*)?$", ln)
        if m:
            v = m.group(2)
            eq[m.group(1)] = int(v[1:], 16) if v[0] == "$" else int(v)
    return eq


def ranges(v) -> str:
    v = sorted(set(int(x) for x in v))
    out, i = [], 0
    while i < len(v):
        j = i
        while j + 1 < len(v) and v[j + 1] == v[j] + 1:
            j += 1
        out.append(str(v[i]) if i == j else f"{v[i]}-{v[j]}")
        i = j + 1
    return ",".join(out)


def planar_to_val(pix: bytes, rb: int = 48) -> np.ndarray:
    """240 lines x 8 planes x rb bytes -> val[240, 8 * rb] (bit p = plane p)."""
    a = np.frombuffer(pix, np.uint8).reshape(H, 8, rb)
    bits = np.unpackbits(a, axis=2)            # [240, 8, 8 * rb], MSB first = leftmost pixel
    val = np.zeros((H, 8 * rb), np.int64)
    for p in range(8):
        val |= bits[:, p, :].astype(np.int64) << p
    return val


def png(path: Path, rgb: np.ndarray) -> None:
    h, w, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def colour(val: np.ndarray) -> np.ndarray:
    v = val.astype(np.int64)
    return np.stack([(v * 37 + 40) & 255, (v * 91 + 20) & 255, (v * 173 + 60) & 255], -1).astype(np.uint8)


def objects(regs: dict, buf: int) -> dict:
    sv, lists = regs.get("SPR_VARS"), regs.get("SPR_LISTS")
    if sv is None or lists is None:
        return {"error": "no spr regions"}
    eq = equates(ROOT / "src/hal/spr.s", r"(?:SV_|LH_|OB_)")
    idx = int.from_bytes(sv[eq["SV_BL"] + 2 * buf: eq["SV_BL"] + 2 * buf + 2], "big")
    ls = len(lists) // 3
    if idx >= 3 or ls == 0:
        return {"list": idx, "error": "no list (NIL) or lists not dumped"}
    L = lists[idx * ls:(idx + 1) * ls]
    n = int.from_bytes(L[eq["LH_N"]:eq["LH_N"] + 2], "big")
    hdr = {k: int.from_bytes(L[v:v + 2], "big") for k, v in eq.items() if k.startswith("LH_") and v < eq["LH_SIZE"]}
    obf = sorted((v, k) for k, v in eq.items() if k.startswith("OB_") and k != "OB_SIZE")
    osz = eq["OB_SIZE"]
    objs = []
    for i in range(min(n, (ls - eq["LH_SIZE"]) // osz)):
        o = L[eq["LH_SIZE"] + i * osz: eq["LH_SIZE"] + (i + 1) * osz]
        d = {"i": i}
        for j, (off, k) in enumerate(obf):
            end = obf[j + 1][0] if j + 1 < len(obf) else osz
            wd = {1: 1, 2: 2}.get(end - off, 4 if end - off >= 4 else 2)
            d[k[3:].lower()] = int.from_bytes(o[off:off + wd], "big", signed=wd == 2 and k in ("OB_WX",))
        objs.append(d)
    return {"list": idx, "header": hdr, "n": n, "objects": objs}


def box(o: dict):
    x0 = o.get("wx")
    y0 = next((o[k] for k in ("wy", "y", "v") if k in o), None)
    w, h = o.get("wpx"), o.get("hpx")
    if x0 is None or w is None:
        return None
    return (x0, x0 + w, y0, None if y0 is None or h is None else y0 + h)


def pair_regs(own: dict, own_ad: dict, base: dict, base_ad: dict, buf: int) -> dict:
    """A pair's second slot (z4, slot version 2): the first slot's regions (the state both share) with this
    slot's spr variables, its buffer's object list (SV_BL) in that list's place, and its chain buffer."""
    regs = dict(base)
    sv, lst = own.get("SPR_VARS"), own.get("SPR_LIST", b"")
    if sv is not None:
        regs["SPR_VARS"] = sv
    if sv is not None and lst:
        eq = equates(ROOT / "src/hal/spr.s", r"SV_")
        idx = int.from_bytes(sv[eq["SV_BL"] + 2 * buf: eq["SV_BL"] + 2 * buf + 2], "big")
        lists = bytearray(base.get("SPR_LISTS") or bytes(3 * len(lst)))
        ls = len(lists) // 3
        if idx < 3 and ls == len(lst):
            lists[idx * ls:(idx + 1) * ls] = lst
        regs["SPR_LISTS"] = bytes(lists)
    for k in ("COP_CHAIN0", "COP_CHAIN1"):     # its own buffer's chain buffer
        if k in own:
            regs[k] = own[k]
    return regs


# ---- K4 (build/perf/i4s3/k4_note.md): the render history, the watchdog dumps, the index
WREG = ["REGS", "PROBES", "R_VARS", "COPW", "BQ_VARS", "SPR_VARS", "R_EXPORT", "VIEW_A", "VIEW_B", "TAIL0", "TAIL1",
        "RING", "COPPER", "R_LOG", "COP_CHAIN0", "COP_CHAIN1", "SPR_LISTS"]
RGF = {0: "overlap", 1: "early", 2: "late", 3: "big", 4: "wake2"}
RVW = {"RV_STATE": 0, "RV_PLAN": 2, "RV_PBUF": 4, "RV_SHOWN": 6, "RV_PID": 8, "RV_DONE": 10, "RV_LATE": 12, "RV_STRB": 14,
       "RV_TESEEN": 16, "RV_BUSYVB": 18, "RV_SET": 20, "RV_OVL": 22, "RV_MODE": 24, "RV_PACT": 120, "RV_SUSP": 122}
RVL = {"RV_PTAG": 28, "RV_SNAPN": 36, "RV_FREEF": 40, "RV_BLTON": 44, "RV_DONEF": 116, "RV_BLTONF": 160}
RVWAIT = {"RV_WAIT": 0, "RV_WBUF": 2, "RV_WDONE": 4, "RV_WLATE": 6, "RV_CEID": 8}    # words from RV_WAIT (the dump's header)
BQL = ["bq_wp", "bq_lim", "bq_first", "bq_ready", "bq_list", "bq_qwp", "bq_qrp", "bq_rlog", "bq_okey"]
BQW = ["bq_mode", "bq_rbuf", "bq_cur", "bq_used", "bq_pbuf", "bq_qmode", "bq_noq"]


def unpack_prefix(b: bytes) -> bytes:
    """bn_dpack's stream, maybe cut short (a watchdog dump is saved as far as the disk has room)."""
    out, p = bytearray(), 0
    while p + 2 <= len(b):
        c = int.from_bytes(b[p:p + 2], "big")
        p += 2
        if c & 0x8000:
            out += bytes(2 * (c & 0x7FFF))
        else:
            out += b[p:p + 2 * c]
            p += 2 * c
    return bytes(out)


def k4_ring(b: bytes) -> dict:
    """bench.s bn_rg: l entries written, l, 256 x 16 bytes. Oldest first."""
    n = int.from_bytes(b[:4], "big")
    ents = []
    for k in range(max(0, n - 256), n):
        o = 8 + 16 * (k % 256)
        if o + 16 > len(b):
            continue
        tag, vs, de, rid, rb, fl, blocks = struct.unpack_from(">IIHHBBH", b, o)
        ents.append({"n": k, "run": (rb >> 4) + 1, "tag": tag, "buf": "AB"[rb & 1], "vbl_start": vs,
                     "vbl_end": vs + de - 1 if de else None, "id": rid, "blocks": blocks,
                     "flags": [v for i, v in RGF.items() if fl >> i & 1]})
    return {"written": n, "entries": ents}


def k4_ring_text(name: str, rg: dict) -> list:
    return [f"ring {name} #{e['n']} run {e['run']} tag {e['tag']} buf {e['buf']} start vbl {e['vbl_start']} chain end vbl "
            f"{'-' if e['vbl_end'] is None else e['vbl_end']} id {e['id']} blocks {e['blocks']} {','.join(e['flags']) or '-'}"
            for e in rg["entries"]]


def k4_wdog(b: bytes, s: dict, out: Path) -> dict:
    """bench.s bn_wcap ('MBDW'), unpacked as far as it was saved."""
    r = {"slot": s["slot"], "files": s["files"], "raw": s["raw"], "packed": s["packed"], "unpacked": len(b), "problems": []}
    if len(b) < 64 or b[:4] != b"MBDW":
        r["problems"].append("no watchdog header")
        return r
    (ver, run, idx, _f, vbl, ticks, rstart, rdone, lt, frames, build, rawb, nreg, hb, rvwait, rvsize, prsz, nprobe) = \
        struct.unpack_from(">4H8I6H", b, 4)
    r |= {"index": idx, "run": run + 1, "vbl": vbl, "ticks": ticks, "render_starts": rstart, "renders_done": rdone,
          "ticks_at_last_start": lt, "ticks_without_start": ticks - lt, "frames": frames, "probe_records": nprobe}
    regs, p, r["regions"] = {}, hb, []
    for i in range(nreg):
        if 64 + 12 * i + 12 > len(b):
            break
        ad, ln, st = struct.unpack_from(">III", b, 64 + 12 * i)
        nm = WREG[i] if i < len(WREG) else f"R{i}"
        regs[nm] = b[p:p + st]
        (out / f"wd{idx}_{nm}.bin").write_bytes(regs[nm])
        r["regions"].append({"name": nm, "address": hex(ad), "bytes": ln, "stored": st, "have": len(regs[nm])})
        p += st
    r["whole"] = [g["name"] for g in r["regions"] if g["have"] == g["stored"] == (g["bytes"] + 3 & ~3)]
    r["cut"] = [f"{g['name']} {g['have']}/{g['bytes']}" for g in r["regions"] if g["name"] not in r["whole"]]
    d = regs.get("REGS", b"")
    r["samples"] = []
    for k in range(len(d) // 12):
        dm, iq, ie, dm2, beam = struct.unpack_from(">HHHHI", d, 12 * k)
        r["samples"].append({"beam": f"{beam >> 8}.{beam & 255}", "dmaconr": f"${dm:04X}", "bbusy": int(bool((dm | dm2) & 0x4000)),
                             "blten": dm >> 6 & 1, "intreqr": f"${iq:04X}", "wake_bit": iq & 1, "intenar": f"${ie:04X}"})
    d = regs.get("R_VARS", b"")
    if rvsize and len(d) >= rvsize:
        r["rv"] = {k: int.from_bytes(d[o:o + 2], "big") for k, o in RVW.items()} \
            | {k: int.from_bytes(d[o:o + 4], "big") for k, o in RVL.items()} \
            | {k: int.from_bytes(d[rvwait + o:rvwait + o + 2], "big") for k, o in RVWAIT.items()}
        if rvwait != 212:
            r["problems"].append(f"RV_WAIT is {rvwait}, not 212: the RV offsets of benchdump.py are old")
    d = regs.get("COPW", b"")
    if len(d) >= 4:
        r["map_r_done"], r["segment_marker"] = struct.unpack_from(">HH", d, 0)
    d = regs.get("BQ_VARS", b"")
    if len(d) >= 118:
        r["bq"] = {n: f"${v:08X}" for n, v in zip(BQL, struct.unpack_from(">9I", d, 0))} | dict(zip(BQW, struct.unpack_from(">7H", d, 104)))
    d = regs.get("PROBES", b"")
    r["probes"] = []
    for k in range(min(nprobe, len(d) // prsz if prsz else 0)):
        q = d[k * prsz:(k + 1) * prsz]
        kind, _z, tk, rs, rd, mdone, dm, iq, ie = struct.unpack_from(">HHIIIHHHH", q, 0)
        pr = {"probe": {0: "nothing", 1: "BLTEN set", 2: "wake-up bit raised"}.get(kind, kind), "ticks": tk, "render_starts": rs,
              "renders_done": rd, "map_r_done": mdone, "dmaconr": f"${dm:04X}", "intreqr": f"${iq:04X}", "intenar": f"${ie:04X}"}
        v = q[32:]
        if len(v) >= rvsize and rvsize:
            pr["rv"] = {k2: int.from_bytes(v[o:o + 2], "big") for k2, o in RVW.items()} \
                | {k2: int.from_bytes(v[rvwait + o:rvwait + o + 2], "big") for k2, o in RVWAIT.items()}
        r["probes"].append(pr)
    if len(regs.get("RING", b"")) >= 24:
        r["ring"] = k4_ring(regs["RING"])
    return r


def k4_wdog_text(w: dict) -> list:
    t = [f"watchdog run {w.get('run')} vbl {w.get('vbl')} ticks {w.get('ticks')}: no render start for "
         f"{w.get('ticks_without_start')} ticks; render starts {w.get('render_starts')} done {w.get('renders_done')}; "
         f"unpacked {w['unpacked']} of {w['raw']} bytes; not whole: {w.get('cut')}; problems {w['problems']}"]
    if "rv" in w:
        t.append("  RV " + " ".join(f"{k[3:]}={v}" for k, v in w["rv"].items()))
    if "map_r_done" in w:
        t.append(f"  MAP_R_DONE {w['map_r_done']} segment marker {w['segment_marker']}")
    for s in w.get("samples", []):
        t.append("  beam {beam} DMACONR {dmaconr} BBUSY {bbusy} BLTEN {blten} INTREQR {intreqr} wake {wake_bit} INTENAR {intenar}".format(**s))
    if "bq" in w:
        t.append("  bq " + " ".join(f"{k[3:]}={v}" for k, v in w["bq"].items()))
    for q in w.get("probes", []):
        t.append("  probe " + " ".join(f"{k}={v}" for k, v in q.items()))
    if "ring" in w:
        t += k4_ring_text(f"watchdog run {w.get('run')}", w["ring"])
    return t


def k4_index(b: bytes) -> dict:
    """bench.s bn_dix: what was held and what bn_dsave wrote (the last dump file of the disk)."""
    dn, dsv, dres, dok, dpn, wn, wok, files = struct.unpack_from(">IIiIIIIH", b, 0)
    wsz = struct.unpack_from(">8I", b, 32)
    pl = []
    for k in range(min(dpn, 8)):
        run, trig, tag, vbl = struct.unpack_from(">HHII", b, 64 + 12 * k)
        pl.append({"run": run + 1, "trigger": TRIG.get(trig, trig), "tag": tag, "vbl": vbl, "held": False})
    if pl:
        pl[-1] |= {"held": True, "saved": dn > 0 and dok == dn}
    return {"slots_held": dn, "slots_tried": dsv, "slots_saved": dok, "last_save_result": dres, "triggers": dpn,
            "trigger_list": pl, "watchdog_dumps": wn, "watchdog_saved": wok, "files_before_index": files,
            "watchdog_bytes": [{"packed": wsz[2 * k], "saved": wsz[2 * k + 1]} for k in range(min(wn, 4))]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src")
    ap.add_argument("--out", help="PNGs and region .bin files here (default: SRC's directory / dump)")
    ap.add_argument("--json", help="write the full report here")
    ap.add_argument("--capture-m1")
    ap.add_argument("--capture-duo1")
    ap.add_argument("--plant", help="SLOT:X:Y - flip plane 0 of that window pixel before the compare (tests)")
    a = ap.parse_args(argv)
    src = Path(a.src)
    out = Path(a.out) if a.out else (src if src.is_dir() else src.parent) / "dump"
    out.mkdir(parents=True, exist_ok=True)
    slots: dict = {}
    for name, b in BD.files_of(src):
        if b[:4] != b"MBDM" or len(b) < PART.size:
            continue
        (_, ver, slot, part, parts, build, raw, packed, off, n) = PART.unpack_from(b, 0)
        s = slots.setdefault((build, slot), {"build": build, "slot": slot, "parts": parts, "raw": raw,
                                             "packed": packed, "got": {}, "files": [], "problems": []})
        s["got"][part] = (off, b[PART.size:PART.size + n])
        s["files"].append(name)
    if not slots:
        print(json.dumps({"error": f"no dump parts ('MBDM') in {src}"}))
        return 2
    import m2check as MC
    A, R = MC.api(), MC.Renderer()
    caps = {"m1_stage1": a.capture_m1, "duo1_stage1": a.capture_duo1}
    plant = tuple(int(x) for x in a.plant.split(":")) if a.plant else None
    ok, rep = True, {"src": str(src), "out": str(out), "dumps": []}
    seen: dict = {}                            # (build, slot) -> (regions, region addresses): a pair's shared state
    for key in sorted(slots):
        s = slots[key]
        got = s.pop("got")
        if key[1] >= 0x100:                       # K4: watchdog dumps ($100 + n, maybe cut), the index ($7fff, not packed)
            d0 = b"".join(d for _, d in sorted(got.values()))
            if key[1] == 0x7FFF:
                rep["index"] = k4_index(d0)
            else:
                rep.setdefault("watchdog", []).append(k4_wdog(unpack_prefix(d0), s, out))
            continue
        r = {k: v for k, v in s.items()}
        if len(got) != s["parts"]:
            r["problems"].append(f"{len(got)} of {s['parts']} parts")
        pk = bytearray(s["packed"])
        for off, d in got.values():
            pk[off:off + len(d)] = d
        raw = unpack(bytes(pk))
        if len(raw) != s["raw"]:
            r["problems"].append(f"unpacked {len(raw)} bytes, header says {s['raw']}")
        if len(raw) < SLOT.size or raw[:4] != b"MBDS":
            r["problems"].append("no slot header")
            ok = False
            rep["dumps"].append(r)
            continue
        (_, ver, run, slot, trig, tag, buf, srcv, x, line, vbl, frames, base, build, rawb, nreg, hb, pb) = \
            SLOT.unpack_from(raw, 0)
        first = int.from_bytes(raw[52:54], "big", signed=True) if ver >= 2 else -1   # z4: a pair's second slot
        r |= {"run": run + 1, "trigger": TRIG.get(trig, trig), "tag": tag, "buf": "AB"[buf] if buf < 2 else buf,
              "src": srcv, "x": x, "fine": x & 15, "line": line, "vbl_at_dump": vbl, "frames": frames,
              "bitmap_base": hex(base)}
        pix = raw[hb:hb + pb]
        regs, p = {}, hb + pb
        r["regions"] = []
        for i in range(nreg):
            ad, ln, st = struct.unpack_from(">III", raw, 64 + 12 * i)
            names = (list(PAIR2) + ["RING"]) if first >= 0 else REGIONS.get(nreg, [])
            nm = names[i] if i < len(names) else f"R{i}"
            if nm == "COP_CHAIN" and buf < 2:
                nm = f"COP_CHAIN{buf}"          # the buffer's own chain buffer (A 0, B 1; r_main.s bq_begin)
            regs[nm] = raw[p:p + st]
            (out / f"slot{slot}_{nm}.bin").write_bytes(regs[nm])
            r["regions"].append({"name": nm, "address": hex(ad), "bytes": ln, "stored": st})
            p += st
        ads = {g["name"]: int(g["address"], 16) for g in r["regions"]}
        seen[(key[0], slot)] = (regs, ads)
        if len(regs.get("RING", b"")) >= 24:      # K4: the render history, frozen at the pair's second export
            r["ring"] = k4_ring(regs["RING"])
        oregs = {0: regs, 1: regs}                # per buffer: the regions its objects are read from
        if first >= 0 and buf < 2:                # the pair's second slot: the shared state from its first
            r["shared_from_slot"] = first
            f = seen.get((key[0], first))
            if f is None:
                r["problems"].append(f"the pair's first slot {first} is not on the disk: no shared state")
            fregs, fads = f if f else ({}, {})
            oregs = {buf: pair_regs(regs, ads, fregs, fads, buf), 1 - buf: fregs or regs}
        rb = pb // (H * 8)                     # bytes per plane row: 48 (z2: from the line start) or 42
        c0 = x if rb == 48 else x & 15         # (z3: from the window's first word, bench.s BN_DROW)
        if rb == 0 or len(pix) != pb or pb != H * 8 * rb or c0 + W > 8 * rb:
            r["problems"].append(f"pixels: {len(pix)} of {pb} bytes, {rb} per plane row, window column {c0}")
            ok = False
            rep["dumps"].append(r)
            continue
        val = planar_to_val(pix, rb)
        gotw = val[:, c0:c0 + W].copy()
        if plant and plant[0] == slot:
            gotw[plant[2], plant[1]] ^= 1
            r["planted"] = {"x": plant[1], "y": plant[2]}
        scen = SCEN_OF_RUN.get(run)
        cap = caps.get(scen) or next((c for c in BD.CAPS.get(scen, []) if (ROOT / c).exists()), None)
        r["vref"] = vref = tag - (1 if srcv == A["SNS_VERTB"] else 0)
        r["objects"] = {b: objects(oregs[i], i) for i, b in enumerate("AB")}
        if first >= 0 and buf < 2:
            r["objects"]["AB"[1 - buf]]["from_slot"] = first   # the other buffer: as at the first slot's dump
        if cap is None:
            r["problems"].append("no capture")
            ok = False
            rep["dumps"].append(r)
            continue
        cap = Path(cap) if Path(cap).is_absolute() else ROOT / cap
        st = MC.CaptureRef(cap, {vref}).r_state(vref)
        if st is None:
            r["problems"].append(f"no reference state at V {vref}")
            ok = False
            rep["dumps"].append(r)
            continue
        want = np.asarray(R.render_mame(st)["val"], np.int64)
        diff = gotw != want
        ys, xs = np.nonzero(diff)
        r["differing_pixels"] = int(diff.sum())
        if len(ys):
            ok = False
            bb = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
            r |= {"bbox_x0y0x1y1": bb, "rows": ranges(ys), "cols": ranges(xs),
                  "word_cols": ranges((xs + (x & 15)) // 16), "bands8": ranges(ys // 8),
                  "first": [{"x": int(xx), "y": int(yy), "got": int(gotw[yy, xx]), "want": int(want[yy, xx])}
                            for yy, xx in list(zip(ys, xs))[:8]]}
            for b, ol in r["objects"].items():
                for o in ol.get("objects", []):
                    bx = box(o)
                    if bx and bx[0] <= bb[2] and bx[1] > bb[0] and (bx[2] is None or bx[3] is None
                                                                     or (bx[2] <= bb[3] and bx[3] > bb[1])):
                        o["overlaps_diff"] = True
        gap = np.zeros((H, 4, 3), np.uint8)
        dimg = colour(gotw) // 3
        dimg[diff] = (255, 0, 0)
        png(out / f"slot{slot}_got_want_diff.png", np.concatenate([colour(gotw), gap, colour(want), gap, dimg], 1))
        r["png"] = str(out / f"slot{slot}_got_want_diff.png")
        if r["problems"]:
            ok = False
        rep["dumps"].append(r)
    rep["ok"] = ok
    if a.json:
        Path(a.json).write_text(json.dumps(rep, indent=1) + "\n")
    short = {"ok": ok, "dumps": [{k: v for k, v in d.items() if k not in ("objects", "regions", "ring")}
                                 | {"overlapping_objects": {b: [o["i"] for o in ol.get("objects", [])
                                                                if o.get("overlaps_diff")]
                                                            for b, ol in d.get("objects", {}).items()},
                                    "lists": {b: (ol.get("list"), ol.get("n")) for b, ol in d.get("objects", {}).items()}}
                                 for d in rep["dumps"]]}
    for d in rep["dumps"]:                        # K4: one line per render of the history, the watchdog dumps, the index
        if "ring" in d:
            print("\n".join(k4_ring_text(f"slot {d['slot']}", d["ring"])))
    for w in rep.get("watchdog", []):
        print("\n".join(k4_wdog_text(w)))
    short["index"] = rep.get("index")
    short["watchdog"] = [{k: v for k, v in w.items() if k not in ("ring", "regions", "samples")} for w in rep.get("watchdog", [])]
    print(json.dumps(short, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
