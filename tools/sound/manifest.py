#!/usr/bin/env python3
"""manifest: list every file the sound pipeline derived from the user's ROMs.

Scans build/m5 and build/sound (both gitignored; copies of the tracked lists in tools/sound/measured left out) and
writes build/m5/manifest.json:
    {"version": 1, "files": [{"path", "sha1", "bytes", "kind", "index"}, ...]}
- sha1 is the plain SHA-1 of the file's bytes; kind is guessed from the path and the header;
- index = true: romguard also matches 64-byte windows of the file (as it does for the ROMs);
  false: whole-file SHA-1 only (large rendered audio, images, disk images, memory dumps, synthetic fixtures).
romguard.py reads the manifest as a source. Code only: nothing from a ROM is written here.

Usage: manifest.py [--root DIR] [--out FILE] [--summary]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCAN = ("build/m5", "build/sound")
SKIP_DIRS = {"build/m5/bin", "build/m5/tone"}       # our own tools; b2t1's synthetic tone
SKIP_NAMES = {"manifest.json"}
MEASURED = "tools/sound/measured"                   # decision 144: tracked figures, copied into build/ by tools/prepare.sh
INDEX_MAX = 4 << 20                                 # larger files: whole-file SHA-1 only
NO_INDEX_KINDS = {"image", "audio", "text", "disk", "dump"}  # text: SHA-1 only (false alarms on docs); disk / dump:
                                                    # the port's own disk images and emulator memory dumps left under
                                                    # build/m5 (the port's code in them matches the source's tables;
                                                    # their sound is in the indexed files; session 40)


def kind_of(rel: str, head: bytes) -> str:
    low = rel.lower()
    if head[:4] == b"MSET":
        return "set"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "audio"
    if head[:4] == b"FORM" and head[8:12] in (b"8SVX", b"AIFF", b"AIFC", b"16SV"):
        return "audio"
    if low.endswith((".adf", ".hdf")):
        return "disk"
    if low.endswith(".chip"):
        return "dump"
    if low.endswith((".png", ".jpg", ".gif")):
        return "image"
    if low.endswith((".json", ".txt", ".log", ".tsv", ".md", ".asm", ".out", ".err", ".stderr", ".cfg")):
        return "text"
    if "/streams/" in low:
        return "stream"
    if "/instr/" in low or "patchrender" in low:
        return "instrument"
    if "/oneshot/" in low or "/oki/" in low:
        return "phrase"
    return "binary"


def scan(root: Path) -> list[dict]:
    out = []
    # The tracked measured lists (tools/sound/measured: numbers, no ROM content; romguard's other checks still read
    # them) are inputs prepare.sh copies into build/, not outputs derived from the ROMs: their copies are left out.
    tracked = {hashlib.sha1(p.read_bytes()).hexdigest() for p in (root / MEASURED).rglob("*") if p.is_file()}
    for top in SCAN:
        base = root / top
        if not base.is_dir():
            continue
        for dirpath, dirs, files in os.walk(base):
            rel_dir = Path(dirpath).relative_to(root).as_posix()
            # m2.py's work folders (*.work: an experiment's program builds kept under build/m5, their listings and
            # payloads; romguard's ROM and code checks cover them) are not the sound pipeline's: left out (session 40)
            dirs[:] = sorted(d for d in dirs if f"{rel_dir}/{d}" not in SKIP_DIRS and not d.endswith(".work"))
            for name in sorted(files):
                if name in SKIP_NAMES:
                    continue
                p = Path(dirpath) / name
                if p.is_symlink() or not p.is_file():
                    continue
                data = p.read_bytes()
                if hashlib.sha1(data).hexdigest() in tracked:
                    continue
                rel = p.relative_to(root).as_posix()
                kind = kind_of(rel, data[:16])
                out.append({"path": rel, "sha1": hashlib.sha1(data).hexdigest(), "bytes": len(data),
                            "kind": kind, "index": kind not in NO_INDEX_KINDS and len(data) <= INDEX_MAX})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--out", default=None)
    ap.add_argument("--summary", action="store_true", help="print counts and bytes by kind")
    a = ap.parse_args()
    root = Path(a.root)
    files = scan(root)
    out = Path(a.out) if a.out else root / "build" / "m5" / "manifest.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": 1, "files": files}, indent=0))
    os.replace(tmp, out)
    idx = sum(f["bytes"] for f in files if f["index"])
    print(f"manifest: {len(files)} files, {sum(f['bytes'] for f in files):,} bytes, "
          f"{idx:,} bytes window-indexed -> {out}")
    if a.summary:
        by: dict[str, list[int]] = {}
        for f in files:
            s = by.setdefault(f["kind"], [0, 0, 0])
            s[0] += 1
            s[1] += f["bytes"]
            s[2] += f["bytes"] if f["index"] else 0
        for k, (n, b, i) in sorted(by.items()):
            print(f"  {k:<11} {n:5} files {b:>13,} bytes {i:>13,} indexed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
