"""M6-5, deferred 239 (session 30): the product's sound files: a disk's units' sets (tools/sound/units.json, built by
setbuild.build_blob at the playable fast set's quality) as shared item files and one table file per unit, placed for
the bank build's sound area (bankfill.snd_pieces(): the HAL's chip copy past its first 64 bytes, PFDATA up to 1 KB
under the boot stack, S3's top SND_TOP bytes; SND_SET = the first piece's address).

Items are a blob's data pieces (setbuild.place()'s entries: song streams, instrument samples, phrases), each from its
offset to the next one. On a disk an item with the same bytes in several units' blobs is kept once. Items are grouped by
the set of the disk's units that use them, PCM items (samples, phrases) byte-delta coded (each byte = its difference
from the one before, the first as is), and cut into files SI_<units>_<n> of at most CUT raw bytes (packed under
diskset.PKMAX). Each unit's set is placed by setbuild.place()'s rule (the tables at SND_SET, each item whole, the
largest first into the first piece with room). Per unit SND_<u>.DAT (big-endian, at most TABMAX bytes):

    the placed tables        blob[:tb]: header, maps, entries (offsets from SND_SET) and extension
    dc.w  nfiles
    per file: dc.l file id (tltest.file_id), dc.w nitems
              per item: dc.l its offset from SND_SET, dc.l its offset in the file's unpacked bytes,
                        dc.l bytes (bit 31: delta coded)

load.s sn_load copies the tables to SND_SET, unpacks each listed file and copies its items, undoing the deltas.
join() is that model on the host: build() checks that it gives setbuild.place()'s pieces for every unit.
"""
import contextlib
import hashlib
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/sound"))
sys.path.insert(0, str(ROOT / "tools/build"))
UNITS_JSON = ROOT / "tools/sound/units.json"
CUT = 65536
TABMAX = 0x4000          # load.s SN_TABMAX: the table file's bytes at most (the items' files unpack after it)


def _more_inputs(songs, spec) -> bytes:
    """session 31 pre-commit review (rv:tools): the rest of build_blob's inputs, so that a change to any of them rebuilds
    the blobs: the instrument samples (build/m5/instr/<irate>: index.json + the .raw files), the OKI phrases and their
    decode / resample code, the line levels' inputs (build/m5/linebal, lines, chanrend per song; refplay.py, songs.py) and
    pack.py's environment switches M5_AUTHORIDENT / M5_IDENTSKIP."""
    import os
    parts = [os.environ.get("M5_AUTHORIDENT", "1").encode(), b"|", os.environ.get("M5_IDENTSKIP", "").encode(), b"|"]
    files = sorted((ROOT / f"build/m5/instr/{spec['irate']}").glob("*"))
    files += [ROOT / "build/sound/oki/phrases.json", ROOT / "tools/assets/oki.py", ROOT / "tools/sound/resample.py",
              ROOT / "tools/sound/refplay.py", ROOT / "tools/sound/songs.py"]
    for s in songs:
        files += sorted((ROOT / "build/m5/linebal").glob(f"{s}*.json"))
        files += [ROOT / f"build/m5/lines/{s}.json", ROOT / f"build/m5/chanrend/{s}.json"]
    for f in files:
        if f.is_file():
            parts += [str(f.relative_to(ROOT)).encode(), f.read_bytes()]
    return b"".join(parts)


def unit_blobs(cache: Path) -> dict:
    """{unit: setbuild blob} for every unit in units.json; cached by the inputs' hash (units.json, the trims, setbuild.py)."""
    import setbuild as sb
    spec = json.loads(UNITS_JSON.read_text())
    # session 30 part 9: the key also holds the packing's rules and the author's idents (pack.py, mix_author.json,
    # build/m5/ident): an ident change rebuilt nothing before
    songs = sorted({s for x in spec["units"].values() for s in x["songs"]})
    h = hashlib.sha1(UNITS_JSON.read_bytes() + (ROOT / "tools/sound/setbuild.py").read_bytes()
                     + (ROOT / "tools/sound/pack.py").read_bytes() + (ROOT / "tools/sound/mix_author.json").read_bytes()
                     + b"".join((ROOT / f"build/m5/ident/{s}.json").read_bytes() for s in songs
                                if (ROOT / f"build/m5/ident/{s}.json").exists())
                     + b"".join((ROOT / f"build/m5/streams/{s}.bin").read_bytes() for s in songs)   # part 10: the role bytes
                     + b"".join((ROOT / t).read_bytes() for t in spec["trims"])
                     + _more_inputs(songs, spec)).hexdigest()[:16]
    cdir = cache / f"snd_{h}"
    if cdir.is_dir() and (cdir / "done").exists() and all((cdir / f"{u}.bin").exists() for u in spec["units"]):
        return {u: (cdir / f"{u}.bin").read_bytes() for u in spec["units"]}
    trims = {}
    for t in spec["trims"]:
        trims.update({c: r["music_trim_db"] for c, r in json.loads((ROOT / t).read_text())["songs"].items()})
    out = {}
    for u, x in spec["units"].items():
        out[u] = bytes(sb.build_blob({"songs": x["songs"], "phr": x["phr"]}, spec["irate"],
                                     {i: spec["prate"] for i in x["phr"]}, None, trims)[0])
    cdir.mkdir(parents=True, exist_ok=True)
    for u, b in out.items():
        (cdir / f"{u}.bin").write_bytes(b)
    (cdir / "done").write_text("ok\n")   # session 31 review: a blob set cut short by a killed write is never reused
    return out


def pieces() -> list:
    import bankfill
    return bankfill.snd_pieces()


def entries(blob: bytes):
    """(tb, [entry offset-field positions], sorted item offsets): setbuild.place()'s entry walk."""
    import setbuild as sb
    nst, nsa, nph, nid = (int.from_bytes(blob[k:k + 2], "big") for k in (6, 8, 10, 12))
    tb = int.from_bytes(blob[20:24], "big")
    e = sb.HDR + sb.CMDMAP + sb.PHRMAP + nid * sb.OCT
    ents = [(e + sb.STREAM_E * k + 4, "stream") for k in range(nst)]
    e += sb.STREAM_E * nst
    ents += [(e + sb.SAMPLE_E * k, "sample") for k in range(nsa)]
    e += sb.SAMPLE_E * nsa
    ents += [(e + sb.PHRASE_E * k, "phrase") for k in range(nph)]
    offs = sorted({int.from_bytes(blob[p:p + 4], "big") for p, _ in ents})
    if offs and offs[0] != tb:
        raise ValueError(f"sound blob: data starts at {offs[0]}, tables end at {tb}")
    return tb, ents, offs


def place(blob: bytes, pcs: list) -> tuple:
    """setbuild.place()'s rule: ({item offset in the blob: its offset from SND_SET}, the placed tables)."""
    tb, ents, offs = entries(blob)
    ends = dict(zip(offs, offs[1:] + [len(blob)]))
    used = [tb] + [0] * (len(pcs) - 1)
    room = [s for _, s in pcs]
    tabs, done = bytearray(blob[:tb]), {}
    order = [(p, int.from_bytes(blob[p:p + 4], "big")) for p, _ in ents]
    for p, o in sorted(order, key=lambda y: -(ends[y[1]] - y[1])):
        if o not in done:
            n = ends[o] - o
            j = next((j for j in range(len(pcs)) if used[j] + n <= room[j]), None)
            if j is None:
                raise ValueError(f"sound set: an item of {n} B fits no piece")
            done[o] = pcs[j][0] + used[j] - pcs[0][0]
            used[j] += n
        tabs[p:p + 4] = done[o].to_bytes(4, "big")
    return done, bytes(tabs)


def delta(b: bytes) -> bytes:
    return bytes([b[0]] + [(b[i] - b[i - 1]) & 0xFF for i in range(1, len(b))]) if b else b


def undelta(b: bytes) -> bytes:
    o, a = bytearray(len(b)), 0
    for i, x in enumerate(b):
        a = (a + x) & 0xFF
        o[i] = a
    return bytes(o)


def layout(disks: list, blobs: dict, file_id, pcs: list) -> tuple:
    """disks: [[unit, ...], ...] (diskset.DISKS). Returns ({file name: raw bytes}, {unit: SND_<u>.DAT bytes},
    {file name: units})."""
    files, tables, fu = {}, {}, {}
    for us in disks:
        us = [u for u in us if u in blobs]
        pool, uitems = {}, {}
        for u in us:
            b = blobs[u]
            tb, ents, offs = entries(b)
            kind = {int.from_bytes(b[p:p + 4], "big"): k for p, k in ents}
            ends = offs[1:] + [len(b)]
            uitems[u] = []
            for o, e in zip(offs, ends):
                h = hashlib.sha1(b[o:e]).hexdigest()
                pool.setdefault(h, [kind[o] != "stream", b[o:e], set()])[2].add(u)
                uitems[u].append((o, h))
        groups = {}
        for h, (pcm, b, s) in pool.items():
            groups.setdefault(tuple(u for u in us if u in s), []).append(h)
        where = {}                                   # item hash -> (file name, offset, bytes | delta flag)
        for g, hs in groups.items():
            hs.sort(key=lambda h: (-len(pool[h][1]), h))
            k, cur = 0, bytearray()
            for h in hs + [None]:
                if h is None or (cur and len(cur) + len(pool[h][1]) > CUT):
                    n = f"SI_{'+'.join(g)}_{k}"
                    files[n], fu[n] = bytes(cur), set(g)
                    k, cur = k + 1, bytearray()
                if h is not None:
                    pcm, b, _ = pool[h]
                    where[h] = (f"SI_{'+'.join(g)}_{k}", len(cur), len(b) | (0x80000000 if pcm else 0))
                    cur += delta(b) if pcm else b
        for u in us:
            dest, tabs = place(blobs[u], pcs)
            per = {}
            for o, h in uitems[u]:
                per.setdefault(where[h][0], []).append((dest[o], where[h][1], where[h][2]))
            t = bytearray(tabs) + len(per).to_bytes(2, "big")
            for n in sorted(per):
                t += file_id(n).to_bytes(4, "big") + len(per[n]).to_bytes(2, "big")
                for d, o, nb in per[n]:
                    t += d.to_bytes(4, "big") + o.to_bytes(4, "big") + nb.to_bytes(4, "big")
            if len(t) > TABMAX or len(tabs) & 1:
                raise ValueError(f"SND_{u}.DAT: {len(t)} B (at most {TABMAX}), tables {len(tabs)} B (even)")
            tables[u] = bytes(t)
    return files, tables, fu


def join(table: bytes, files_by_id: dict, pcs: list) -> list:
    """The loader's model (load.s sn_load): the sound area's pieces from one unit's SND_<u>.DAT and the unpacked item
    files ({file id: bytes}); each piece's bytes up to the last one written."""
    tb = int.from_bytes(table[20:24], "big")
    img = [bytearray() for _ in pcs]
    def put(off, b):
        a = pcs[0][0] + off
        j = next(j for j, (pa, ps) in enumerate(pcs) if pa <= a and a + len(b) <= pa + ps)
        q = a - pcs[j][0]
        if len(img[j]) < q + len(b):
            img[j] += bytes(q + len(b) - len(img[j]))
        img[j][q:q + len(b)] = b
    put(0, table[:tb])
    p = tb
    nf = int.from_bytes(table[p:p + 2], "big"); p += 2
    for _ in range(nf):
        fid, n = int.from_bytes(table[p:p + 4], "big"), int.from_bytes(table[p + 4:p + 6], "big"); p += 6
        for _ in range(n):
            d, o, nb = (int.from_bytes(table[p + 4 * k:p + 4 * k + 4], "big") for k in range(3))
            p += 12
            raw = files_by_id[fid][o:o + (nb & 0x7FFFFFFF)]
            put(d, undelta(raw) if nb & 0x80000000 else raw)
    if p != len(table):
        raise ValueError("SND table: bad length")
    return [bytes(x) for x in img]


def build(disks: list, cache: Path, file_id) -> tuple:
    """diskset's entry: the layout, then every unit's pieces rebuilt by join() and compared with setbuild.place()'s."""
    import setbuild as sb
    blobs, pcs = unit_blobs(cache), pieces()
    files, tables, fu = layout(disks, blobs, file_id, pcs)
    byid = {file_id(n): b for n, b in files.items()}
    if len(byid) != len(files):
        raise ValueError("SND item files: file id collision")
    for u, t in tables.items():
        with contextlib.redirect_stdout(io.StringIO()):
            want = sb.place(blobs[u], pcs)[0]
        if join(t, byid, pcs) != [bytes(x) for x in want]:
            raise ValueError(f"SND_{u}.DAT: join() does not give setbuild.place()'s pieces")
    return files, tables, fu
