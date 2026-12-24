"""The stored streams' role bytes from the songs' idents (decision 108; deferred 254, 291).

songs.py writes each stream (build/m5/streams/<cmd>.bin, v2 header: one role byte per line after the offsets) and
build/m5/lines/<cmd>.json. The roles the port plays (lead, the other leads, bass, tune, percussion, harmony) come
from pack.ident: the measured idents (build/m5/ident) with the author's choices in tools/sound/mix_author.json
(song 0A: the lead L1 + L3 reinforced by L4, the bass L2, the author's hw26 Q2). This step writes those roles into
the role bytes and the lines' "role" fields: only those bytes change. Then streamcheck.check_v2 over every song.
Run after songs.py and ident (tools/prepare.sh); a second run changes nothing.

  tools/.venv/bin/python tools/sound/roles.py
"""
import io, json, os, sys, contextlib
from pathlib import Path
R = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(R / "tools/sound"))
import pack, songs, streamcheck
S, L = R / "build/m5/streams", R / "build/m5/lines"
def want(c, n):
    lead, leads, bass, perc = pack.ident(c)
    au = pack.author_ident(c) if pack.IDENT else None
    tune = au.get("tune") if au else None
    order = list(leads) or ([lead] if lead is not None else [])
    harm = set(order[1:]) if pack.LEADSET == "harm" and len(order) > 1 else set()
    return [(1 if k in order else 0) | (2 if k == bass else 0) | (4 if k == tune else 0) | (8 if k in perc else 0)
            | (16 if k in harm else 0) | ((min(7, order.index(k)) << 5) if k in order else 0) for k in range(n)]
def check(c):
    with contextlib.redirect_stdout(io.StringIO()): return streamcheck.check_v2(int(c, 16))
fixed = []
for f in sorted(S.glob("*.bin")):
    c = f.stem; b = bytearray(f.read_bytes())
    if b[2] < 2: continue
    n = b[3]; old = bytes(b[4 + 2 * n:4 + 3 * n])
    pack.load(c)
    w = bytes(want(c, n))
    if w != old:
        b[4 + 2 * n:4 + 3 * n] = w; f.write_bytes(bytes(b))
        lj = json.loads((L / f"{c}.json").read_text())
        for ln, r in zip(lj["lines"], w): ln["role"] = r
        (L / f"{c}.json").write_text(json.dumps(lj))
        fixed.append(c); print(f"{c}: roles {old.hex()} -> {w.hex()}")
bad = {f.stem: check(f.stem) for f in sorted(S.glob("*.bin"))}
print("fixed:", fixed, "| check_v2 errors after, every song:", {k: v for k, v in bad.items() if v} or "none", f"({len(bad)} songs)")
