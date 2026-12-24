#!/usr/bin/env python3
"""romguard: keep ROM-derived content out of the repository.

The repository must only hold code that rebuilds the game from the user's own
ROM files. romguard runs from the git hooks in tools/hooks/:
  pre-commit  the staged files;
  commit-msg  the commit message;
  pre-push    every file, commit message and tag in the commits being pushed (this
              also catches commits made with --no-verify, merges and rebases).
Install the hooks once per clone with `tools/hooks/install.sh`. It installs them
into the clone's git directory, so they also run on branches and old commits that
have no tools/hooks/ folder.

Checks:
  path      ROM, disk, recording, dump and capture file types, and the arc/,
            rec/ and build/ folders. Refused even when force-added.
  gitlink   embedded repositories and submodules.
  binary    binary files. Allowed only when listed with their blob SHA-1
            (game screenshots and dumps are binary).
  size      files over 1 MiB (allowed only by blob SHA-1).
  embedded  base64 blobs that decode to images, archives or compressed data.
  match     a run that also occurs in the game data. Two kinds of source:
              - ROM bytes: the files, the interleaved 68000 and sprite regions, and
                the byte-swapped 68000 image; runs of >= 12 bytes;
              - decoded assets: tile pens, Amiga bitplanes, OKI PCM; runs of
                >= 32 bytes, hash-sampled, so pastes of about 64 bytes or more
                are caught.
            Searched in:
              - the raw file;
              - number-literal runs (hex dumps, dc.b/dc.w, C/Python/Lua arrays,
                signed values, suffixes, binary literals), read as bytes and as
                16/32-bit words in both byte orders;
              - escaped strings (\\xNN, \\ddd);
              - quoted hex;
              - contiguous hex digits, as bytes and as one pen per digit;
              - base64, including compressed payloads.
            Low-information runs are ignored: few distinct values, a dominant
            value, short periods, slowly varying tables, and word-level
            progressions. Matches are reported by source and offset; the bytes
            are never printed.
  listing   >= 4 disassembly-style lines (address, then a 68000/Z80 mnemonic)
            within 8 significant lines.
  code      >= 2 runs of 5 consecutive 68000 instructions (normalised: no sizes,
            labels and absolute addresses as L) that also occur in the game's
            68000 code. Catches re-typed or re-sourced game routines.
  sound     (M5) the sound pipeline's derived files, listed in build/m5/manifest.json
            by tools/sound/manifest.py: a file with the SHA-1 of one is refused, and
            runs of >= 64 bytes of the indexed ones count as matches (as for the ROMs,
            also through number literals, strings and base64). By form: a WAV, an
            IFF 8SVX/AIFF sample or an M5 set blob (MSET), also when decoded from
            text, and a binary above 2 KB. No romguard-allow.txt exception lifts the
            forms; synthetic test tones are listed by SHA-1 in tools/sound/fixtures.sha1
            (which also lifts their binary and *.wav findings); a binary above 2 KB
            may also be listed as a 'binary' exception. Without the manifest the
            SHA-1 and run checks are skipped (the OK line says so).

The game-data checks need the ROM set (default arc/mugsmash, or $MUG_ROMS).
Without it, pre-commit and commit-msg fail, unless ROMGUARD_NO_ROMS=1 is set:
then they run the other checks and say the comparison was skipped. pre-push
always requires the ROMs. Not covered: the Z80 sound code by instruction
(its bytes are covered), and anything committed through the GitHub web UI;
vet such changes with `--range BASE..HEAD` before merging.

Exceptions go in tools/hooks/romguard-allow.txt, one per line, with a reason:
    CHECK  PATH  [LINE | BLOB-SHA1]   # reason
- PATH is an exact path, not a glob.
- match, listing, code and embedded need the LINE the finding starts on.
- binary and size need the file's blob SHA-1 (git hash-object FILE).

Usage:
  romguard.py --staged | --all | --message FILE | --pre-push REMOTE | --range A..B | FILE...
              (--range: objects in B but not in A; '..B' or 'B' checks the whole history of B)
  romguard.py --selftest    # detection and false-alarm rates on samples generated from the ROMs
"""
from __future__ import annotations

import argparse
import base64
import binascii
import bz2
import codecs
import gzip
import hashlib
import io
import lzma
import os
import re
import shutil
import subprocess
import sys
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent            # tools/ in a checkout, or the installed lib/
sys.path[:0] = [str(HERE), str(HERE / "assets")]


def _toplevel() -> Path:
    env = os.environ.get("ROMGUARD_ROOT")
    if env:
        return Path(env)
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, check=True).stdout
        return Path(os.fsdecode(out.strip()))
    except (subprocess.CalledProcessError, FileNotFoundError):
        return HERE.parent


ROOT = _toplevel()
ALLOW_FILE = ROOT / "tools" / "hooks" / "romguard-allow.txt"
CACHE_DIR = ROOT / "build" / "romguard"
INDEX_VERSION = 3
N_RAW, N_DER, DER_SAMPLE, SHINGLE, N_TEXT = 12, 32, 4, 5, 28
MAX_SIZE = 1 << 20
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
ZERO_SHA = "0" * 40
CHECKS = {"path", "binary", "size", "gitlink", "match", "listing", "code", "embedded"}
LIB_FILES = ("romguard.py", "roms.py", "assets/gfx.py", "assets/oki.py")
# M5 sound: the sound pipeline's manifest of derived files (tools/sound/manifest.py), and the
# rule by form (check "sound"): no romguard-allow.txt exception; only synthetic fixtures listed
# by SHA-1 in tools/sound/fixtures.sha1 pass.
MANIFEST = ROOT / "build" / "m5" / "manifest.json"
FIXTURES = ROOT / "tools" / "sound" / "fixtures.sha1"
N_MAN, FORM_MIN = 64, 2048

FORBIDDEN_DIRS = ("arc/", "rec/", "build/")
FORBIDDEN_GLOBS = (
    "*.bin", "*.zip", "*.7z", "*.rom", "*.key", "kick*.a500", "kick*.a1200",
    "*.adf", "*.adz", "*.dms", "*.ipf", "*.hdf",
    "*.inp", "*.sta", "*.nv", "*.uss", "*.chip", "*.wav", "*.avi", "*.mng",
)

_CC = "t f hi ls cc cs ne eq vc vs pl mi ge lt gt le hs lo".split()
M68K = set(("move movea movem movep moveq lea pea jsr jmp bsr bra tst cmp cmpa cmpi cmpm add adda addi "
            "addq addx sub suba subi subq subx and andi or ori eor eori not neg negx clr ext swap exg lsl lsr "
            "asl asr rol ror roxl roxr btst bset bclr bchg mulu muls divu divs rts rte rtr link unlk trap "
            "trapv nop chk tas abcd sbcd nbcd illegal reset stop dbra").split())
M68K |= {"b" + c for c in _CC if c not in ("t", "f")} | {"db" + c for c in _CC} | {"s" + c for c in _CC}
Z80 = set(("ld ldi ldir ldd lddr jp jr call ret reti retn push pop inc dec djnz out in exx ex di ei im rst "
           "halt cp cpl cpi cpir xor adc sbc rla rra rlca rrca rl rr rlc rrc sla sra srl bit set res neg "
           "daa").split())
_MN_ALT = "|".join(sorted(M68K | Z80, key=len, reverse=True))
_LST_PREFIX = (r"^\s*(?:(?:;|#|//|\*|>|--|\|)\s*)?(?:[XSDJ]{1,3}\s+)?(?:\$|0x)?[0-9A-Fa-f]{4,8}(?:\s*:|h)?"
               r"[\s|]+(?:[0-9A-Fa-f]{2,4}\s+)*")
LISTING_LINE = re.compile(_LST_PREFIX + r"(?:" + _MN_ALT + r")(?:\.[bwlsBWLS])?(?:\s|$|\|)", re.I)
_LST_STRIP = re.compile(_LST_PREFIX)
_SKIP_LINE = re.compile(r"^\s*(?:$|[A-Za-z_.][\w.]*:\s*$|(?:;|#|//|\*)(?!.*\b[0-9A-Fa-f]{4,8}\b))")

# ---------------------------------------------------------------------------
# findings and allowlist


@dataclass
class Finding:
    check: str
    path: str
    line: int | None
    detail: str

    def __str__(self) -> str:
        loc = f"{self.path}:{self.line}" if self.line else self.path
        return f"  [{self.check}] {loc}: {self.detail}"


class GuardError(Exception):
    pass


def load_allow() -> list[tuple[str, str, str | None]]:
    rules = []
    if not ALLOW_FILE.exists():
        return rules
    for n, raw in enumerate(ALLOW_FILE.read_text().splitlines(), 1):
        body, _, reason = raw.partition("#")
        parts = body.split()
        if not parts:
            continue
        where = f"{ALLOW_FILE.relative_to(ROOT)}:{n}"
        if len(parts) not in (2, 3) or parts[0] not in CHECKS:
            raise GuardError(f"{where}: expected 'CHECK PATH [LINE|SHA1]  # reason'")
        if not reason.strip():
            raise GuardError(f"{where}: every exception needs a '# reason'")
        if any(c in parts[1] for c in "*?["):
            raise GuardError(f"{where}: paths must be exact, not globs")
        check, arg = parts[0], parts[2] if len(parts) == 3 else None
        if check in ("match", "listing", "code", "embedded") and not (arg and arg.isdigit()):
            raise GuardError(f"{where}: '{check}' exceptions need the LINE number")
        if check in ("binary", "size") and not (arg and re.fullmatch(r"[0-9a-f]{40}", arg)):
            raise GuardError(f"{where}: '{check}' exceptions need the file's blob SHA-1 (git hash-object)")
        rules.append((check, parts[1], arg))
    return rules


def blob_sha(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def allowed(f: Finding, rules, data: bytes | None) -> bool:
    for check, path, arg in rules:
        if check != f.check or path != f.path:
            continue
        if arg is None or (arg.isdigit() and f.line == int(arg)) or (data is not None and arg == blob_sha(data)):
            return True
    return False


# ---------------------------------------------------------------------------
# fingerprint indexes

_P = 0x100000001B3
_CHUNK = 1 << 22


def _fp_chunks(buf: bytes, n: int):
    """Yield (offset, uint64 fingerprints) of every n-byte window, chunk by chunk."""
    import numpy as np
    a = np.frombuffer(buf, dtype=np.uint8)
    m = len(a) - n + 1
    p = np.uint64(_P)
    for s in range(0, max(m, 0), _CHUNK):
        e = min(m, s + _CHUNK)
        h = np.zeros(e - s, dtype=np.uint64)
        for j in range(n):
            h = h * p + a[s + j:e + j].astype(np.uint64)
        yield s, h


def _sampled(h, sample: int):
    import numpy as np
    return h if sample == 1 else ((h >> np.uint64(29)) & np.uint64(sample - 1)) == 0


class Index:
    """Sorted fingerprints of all (or hash-sampled) n-byte windows of some sources."""

    def __init__(self, name: str, srcs: dict[str, bytes], n: int, sample: int, key: str):
        import numpy as np
        self.np, self.srcs, self.n, self.sample = np, srcs, n, sample
        cache = CACHE_DIR / f"{name}_{key}.npy"
        self.idx = None
        if cache.exists():
            try:
                self.idx = np.load(cache)
            except Exception:
                self.idx = None
        if self.idx is None:
            parts = []
            for v in srcs.values():
                for _, h in _fp_chunks(v, n):
                    parts.append(np.unique(h if sample == 1 else h[_sampled(h, sample)]))
            self.idx = np.unique(np.concatenate(parts)) if parts else np.empty(0, np.uint64)
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            tmp = cache.with_suffix(f".tmp{os.getpid()}.npy")
            np.save(tmp, self.idx)
            os.replace(tmp, cache)

    def hits(self, buf: bytes) -> list[int]:
        np, out = self.np, []
        if not len(self.idx):
            return out
        for s, h in _fp_chunks(buf, self.n):
            pos = np.searchsorted(self.idx, h)
            pos[pos == len(self.idx)] = len(self.idx) - 1
            out.extend((np.nonzero(self.idx[pos] == h)[0] + s).tolist())
        return out

    def locate(self, window: bytes) -> str | None:
        for name, data in self.srcs.items():
            off = data.find(window)
            if off >= 0:
                return f"{name} @ ${off:X}"
        return None


def _counts(w: bytes) -> dict[int, int]:
    c: dict[int, int] = {}
    for b in w:
        c[b] = c.get(b, 0) + 1
    return c


def _periodic(w: bytes, pmax: int) -> bool:
    return any(all(w[i] == w[i + p] for i in range(len(w) - p)) for p in range(1, pmax + 1))


def _word_regular(w: bytes) -> bool:
    """Arithmetic progression or period <= 2 when read as 16/32-bit words (any alignment, both orders)."""
    for width in (2, 4):
        mask = (1 << (8 * width)) - 1
        for k in range(width):
            for order in ("big", "little"):
                ws = [int.from_bytes(w[i:i + width], order) for i in range(k, len(w) - width + 1, width)]
                if len(ws) >= 3 and (len({(ws[i + 1] - ws[i]) & mask for i in range(len(ws) - 1)}) == 1
                                     or all(ws[i] == ws[i + 2] for i in range(len(ws) - 2))):
                    return True
    return False


def _table_like(w: bytes, steps: list[int]) -> bool:
    """Shapes of generated tables rather than data: words of small values (every other byte
    constant), counters that wrap, ramps with a single jump or reset."""
    if len(set(w[0::2])) == 1 or len(set(w[1::2])) == 1:
        return True
    big = [s for s in steps if abs(s) > 4]
    rest = [s for s in steps if abs(s) <= 4]
    return len(big) <= 1 and (all(s >= 0 for s in rest) or all(s <= 0 for s in rest))


def trivial_raw(w: bytes) -> bool:
    """Low-information 12-byte windows that match ROM filler by coincidence."""
    c = _counts(w)
    if len(c) < 5 or max(c.values()) >= len(w) // 2:
        return True
    steps = [((w[i + 1] - w[i] + 128) & 255) - 128 for i in range(len(w) - 1)]
    if all(-2 <= s <= 2 for s in steps) or len({s & 255 for s in steps}) == 1:
        return True
    if _table_like(w, steps):
        return True                               # ramps, wrapping counters, small words
    return _periodic(w, 6) or _word_regular(w)


def trivial_der(w: bytes) -> bool:
    """Low-information 32-byte windows of decoded assets (flat pens, silence)."""
    c = _counts(w)
    if len(c) < 4 or max(c.values()) * 4 >= len(w) * 3 or (len(c) == 4 and max(c.values()) * 3 >= len(w) * 2):
        return True
    steps = [((w[i + 1] - w[i] + 128) & 255) - 128 for i in range(len(w) - 1)]
    return all(-1 <= s <= 1 for s in steps) or _table_like(w, steps) or _periodic(w, 8)


def _run_informative(run: bytes, smooth_check: bool = True) -> bool:
    """A long run whose windows are each dull can still be real data (a sparse sprite tile),
    but not if it is smooth (maths tables, alphabets) or a regular word sequence."""
    run = run[:512]
    c = _counts(run)
    if len(c) < 4 or max(c.values()) * 4 >= len(run) * 3 or _periodic(run, 8):
        return False
    steps = [((run[i + 1] - run[i] + 128) & 255) - 128 for i in range(len(run) - 1)]
    moves = [s for s in steps if s]
    if smooth_check and (not moves or sum(1 for s in moves if -2 <= s <= 2) * 4 >= len(moves) * 3):
        return False                          # smooth: maths tables, alphabets (not for pixel data)
    for width in (2, 4):
        mask = (1 << (8 * width)) - 1
        for k in range(width):
            for order in ("big", "little"):
                ws = [int.from_bytes(run[i:i + width], order) for i in range(k, len(run) - width + 1, width)]
                d = [(ws[i + 1] - ws[i]) & mask for i in range(len(ws) - 1)]
                if d and max(_counts_list(d).values()) * 2 >= len(d):
                    return False
    return True


def _counts_list(xs) -> dict:
    c: dict = {}
    for x in xs:
        c[x] = c.get(x, 0) + 1
    return c


_BOILER = re.compile(rb"(?i)copyright")


def match_runs(index: Index, buf: bytes, trivial) -> list[tuple[int, int, str]]:
    """Confirmed, informative matches of buf against index: (start, length, where)."""
    return runs_from_offsets(index, buf, index.hits(buf), trivial)


def batch_match(index: Index, streams: list[bytes], trivial) -> dict[int, list[tuple[int, int, str]]]:
    """match_runs for many buffers with one fingerprint pass: {stream number: runs}."""
    import bisect
    n = index.n
    keep = [i for i, b in enumerate(streams) if len(b) >= n]
    if not keep:
        return {}
    starts, pos = [], 0
    for i in keep:
        starts.append(pos)
        pos += len(streams[i])
    per: dict[int, list[int]] = {}
    for o in index.hits(b"".join(streams[i] for i in keep)):
        k = bisect.bisect_right(starts, o) - 1
        if o + n <= starts[k] + len(streams[keep[k]]):       # window inside one stream
            per.setdefault(k, []).append(o - starts[k])
    out = {}
    for k, offs in per.items():
        runs = runs_from_offsets(index, streams[keep[k]], offs, trivial)
        if runs:
            out[keep[k]] = runs
    return out


def runs_from_offsets(index: Index, buf: bytes, offs: list[int], trivial) -> list[tuple[int, int, str]]:
    n, out = index.n, []
    i = 0
    gap = n if index.sample > 1 else 1        # sampled indexes hit sparsely inside one run
    while i < len(offs):
        j = i
        while j + 1 < len(offs) and offs[j + 1] - offs[j] <= gap:
            j += 1
        start, end = offs[i], offs[j] + n
        cand = [o for o in offs[i:j + 1] if not trivial(buf[o:o + n])]
        if not cand and end - start >= 2 * n and _run_informative(buf[start:end]):
            cand = [offs[i]]                    # long run of individually dull windows (M5)
        for o in cand[:3]:
            where = index.locate(buf[o:o + n])  # confirms away 64-bit fingerprint collisions
            if where:
                run = buf[start:end]
                ascii_text = all(32 <= b < 127 for b in run)
                if ascii_text and (len(run) < 16 or (len(run) < 24 and _BOILER.search(run))):
                    break                       # short phrases and licence boilerplate ("Sound System")
                out.append((start, end - start, where))
                break
        i = j + 1
    return out


# ---------------------------------------------------------------------------
# game-data sources


def _swap16(b: bytes) -> bytes:
    b = b[: len(b) & ~1]
    sw = bytearray(len(b))
    sw[0::2], sw[1::2] = b[1::2], b[0::2]
    return bytes(sw)


def load_game_data(romdir: Path):
    import roms
    files = roms.verify(romdir)
    regions = roms.load_regions(romdir)
    raw = dict(files)
    raw["maincpu"], raw["sprites"] = regions["maincpu"], regions["sprites"]
    raw["maincpu(byte-swapped)"] = _swap16(regions["maincpu"])
    key = hashlib.sha1(repr((INDEX_VERSION, sorted(roms_sha(files)))).encode()).hexdigest()[:16]
    text = [m.group().lower() for src in list(raw.values()) for m in re.finditer(rb"[\x20-\x7e]{12,}", src)]
    return raw, regions, key, {"ROM text (case-folded)": b"\0".join(text)}


def roms_sha(files: dict[str, bytes]):
    return [(k, hashlib.sha1(v).hexdigest()) for k, v in files.items()]


def derived_sources(regions: dict[str, bytes]) -> dict[str, bytes]:
    import numpy as np
    import gfx
    import oki
    spr, bg = gfx.decode_sprites(regions["sprites"]), gfx.decode_bgtiles(regions["bgtiles"])
    der = {"sprite pens": spr.tobytes(), "bg pens": bg.tobytes()}
    for name, t in (("sprite", spr), ("bg", bg)):
        der[f"{name} planes"] = gfx.amiga_blob(t, 4, False, "interleaved")
        der[f"{name} planes+mask"] = gfx.amiga_blob(t, 4, True, "interleaved")
        der[f"{name} planes (sequential)"] = gfx.amiga_blob(t, 4, False, "sequential")
    rom = regions["oki"]
    pcm = [oki.decode(rom, p["start"], p["end"]) for p in oki.parse_phrases(rom)
           if not p["bogus"] and "dup_of" not in p]
    s16 = np.concatenate(pcm).astype(np.int16)
    der["OKI PCM 16-bit BE"] = s16.astype(">i2").tobytes()
    der["OKI PCM 16-bit LE"] = s16.astype("<i2").tobytes()
    der["OKI PCM 8-bit"] = oki.to_s8(s16).tobytes()
    return der


def trivial_man(w: bytes) -> bool:
    """Low-information 64-byte windows of the sound pipeline's files (silence, ramps, fills)."""
    c = _counts(w)
    if len(c) < 6 or max(c.values()) * 2 >= len(w) or _periodic(w, 8):
        return True
    return len({(w[i + 1] - w[i]) & 255 for i in range(len(w) - 1)}) == 1 or _word_regular(w)


def load_manifest():
    """The sound pipeline's derived files: ({sha1: path}, {path: bytes} to window-index, cache key)."""
    import json
    if not MANIFEST.exists():
        return {}, {}, None
    try:
        raw = MANIFEST.read_bytes()
        files = json.loads(raw)["files"]
    except Exception as e:
        raise GuardError(f"cannot read {MANIFEST.relative_to(ROOT)}: {e} (rerun tools/sound/manifest.py)")
    shas, srcs = {}, {}
    for f in files:
        shas.setdefault(f["sha1"], f["path"])
        if f.get("index"):
            try:
                data = (ROOT / f["path"]).read_bytes()
            except OSError:
                continue                            # gone since the manifest: its SHA-1 still counts
            if hashlib.sha1(data).hexdigest() == f["sha1"]:
                srcs[f["path"]] = data
    key = hashlib.sha1(repr((INDEX_VERSION, N_MAN, sorted((p, hashlib.sha1(d).hexdigest())
                                                          for p, d in srcs.items()))).encode()).hexdigest()[:16]
    return shas, srcs, key


UNLISTED = "unlisted binary"


def sound_form(data: bytes) -> str | None:
    """The form of a sound file or set blob, from its header."""
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "WAV file (RIFF/WAVE)"
    if data[:4] in (b"FORM", b"LIST", b"CAT ") and data[8:12] in (b"8SVX", b"16SV", b"AIFF", b"AIFC"):
        return f"IFF sound file ({data[8:12].decode()})"
    if data[:4] == b"MSET" and len(data) >= 32:
        return "M5 sound set blob (MSET)"
    return None


def load_fixtures() -> set[str]:
    """Synthetic sound fixtures that may be committed: plain SHA-1 per line, '# reason' required."""
    out = set()
    if not FIXTURES.exists():
        return out
    for n, raw in enumerate(FIXTURES.read_text().splitlines(), 1):
        body, _, reason = raw.partition("#")
        parts = body.split()
        if not parts:
            continue
        if len(parts) != 1 or not re.fullmatch(r"[0-9a-f]{40}", parts[0]) or not reason.strip():
            raise GuardError(f"{FIXTURES.relative_to(ROOT)}:{n}: expected 'SHA1  # what synthetic tone'")
        out.add(parts[0])
    return out


# ---------------------------------------------------------------------------
# 68000 instruction shingles

_REG = re.compile(r"^(?:[ad][0-7]|sp|pc|sr|ccr|usp)$")
_NUMTOK = re.compile(r"^-?(?:\$[0-9a-f]+|0x[0-9a-f]+|%[01]+|[0-9]+)$")
_SIZE = re.compile(r"\.[bwls]$")
_ALIAS = {"movea": "move", "adda": "add", "addi": "add", "suba": "sub", "subi": "sub", "cmpa": "cmp",
          "cmpi": "cmp", "andi": "and", "ori": "or", "eori": "eor", "dbf": "dbra", "bhs": "bcc", "blo": "bcs",
          "dbhs": "dbcc", "dblo": "dbcs"}


def _num(t: str) -> int | None:
    t = t.strip().lower()
    if not _NUMTOK.match(t):
        return None
    neg = t.startswith("-")
    t = t.lstrip("-")
    v = int(t[1:], 16) if t[0] == "$" else int(t[2:], 16) if t[:2] == "0x" else int(t[1:], 2) if t[0] == "%" else int(t)
    return -v if neg else v


def _split_ops(ops: str) -> list[str]:
    out, depth, cur = [], 0, ""
    for ch in ops:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    return out + [cur] if cur.strip() else out


def _norm_op(op: str, mn: str) -> str:
    o = re.sub(r"\s+", "", op.lower()).replace("sp", "a7") if "sp" in op.lower() else re.sub(r"\s+", "", op.lower())
    if o.startswith("#"):
        v = _num(o[1:])
        return "#L" if v is None else f"#{v & (0xFF if mn == 'moveq' else 0xFFFF):x}"
    if _REG.match(o) or re.fullmatch(r"-?\((?:a[0-7])\)\+?", o) or re.fullmatch(r"[ad][0-7](?:-[ad][0-7])?(?:/[ad][0-7](?:-[ad][0-7])?)*", o):
        return o
    m = re.fullmatch(r"\((.+),((?:a[0-7]|pc))((?:,[ad][0-7](?:\.[wl])?)?)\)", o) or \
        re.fullmatch(r"(.+)\(((?:a[0-7]|pc))((?:,[ad][0-7](?:\.[wl])?)?)\)", o)
    if m:
        d, base, ix = m.groups()
        if ix and not re.search(r"\.[wl]$", ix):
            ix += ".w"
        if base == "pc":
            return f"L(pc{ix})"
        v = _num(d)
        return f"{'L' if v is None else format(v & 0xFFFF, 'x')}({base}{ix})"
    return "L"                                   # absolute address or label


def norm_insn(mn: str, ops: str) -> str | None:
    mn = _SIZE.sub("", mn.lower())
    mn = _ALIAS.get(mn, mn)
    if mn not in M68K and mn not in _ALIAS.values():
        return None
    return mn + " " + ",".join(_norm_op(o, mn) for o in _split_ops(ops))


def _shingle_hashes(insns: list[str]):
    for i in range(len(insns) - SHINGLE + 1):
        win = insns[i:i + SHINGLE]
        if len({w.split(" ", 1)[0] for w in win}) < 2 or len(set(win)) < 3:
            continue                              # e.g. five clr's in a row
        yield i, int.from_bytes(hashlib.sha1("\n".join(win).encode()).digest()[:8], "big")


class CodeIndex:
    """Shingles of the game's 68000 code, from a linear capstone sweep of the program ROM."""

    def __init__(self, maincpu: bytes, key: str):
        import numpy as np
        self.np = np
        cache = CACHE_DIR / f"code_{key}.npz"
        if cache.exists():
            try:
                z = np.load(cache)
                self.h, self.addr = z["h"], z["addr"]
                return
            except Exception:
                pass
        import capstone
        md = capstone.Cs(capstone.CS_ARCH_M68K, capstone.CS_MODE_M68K_000)
        md.skipdata = True
        insns, addrs = [], []
        for ins in md.disasm(maincpu, 0):
            k = norm_insn(ins.mnemonic, ins.op_str) if not ins.mnemonic.startswith(".") else None
            if k is None:
                if len(insns) and insns[-1] != "\0":
                    insns.append("\0")
                    addrs.append(ins.address)
                continue
            insns.append(k)
            addrs.append(ins.address)
        hs = [(h, addrs[i]) for i, h in _shingle_hashes(insns) if "\0" not in insns[i:i + SHINGLE]]
        arr = np.array(sorted(hs), dtype=np.uint64).reshape(-1, 2)
        self.h, self.addr = arr[:, 0].copy(), arr[:, 1].copy()
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_suffix(f".tmp{os.getpid()}.npz")
        np.savez(tmp, h=self.h, addr=self.addr)
        os.replace(tmp, cache)

    def matches(self, insns: list[tuple[int, str]]) -> list[tuple[int, int]]:
        """(line, ROM address) of each source shingle found in the game code."""
        np, out = self.np, []
        if not len(self.h):
            return out
        for i, h in _shingle_hashes([s for _, s in insns]):
            p = int(np.searchsorted(self.h, np.uint64(h)))
            if p < len(self.h) and int(self.h[p]) == h:
                out.append((insns[i][0], int(self.addr[p])))
        return out


_INSN_PREFIX = re.compile(r"^\s*(?:(?:;|#|//|\*|>|--|\|)\s*)?(?:[XSDJ]{1,3}\s+)?(?:(?:\$|0x)?[0-9A-Fa-f]{4,8}(?:\s*:|h)?[\s|]+(?:[0-9A-Fa-f]{4}\s+)*)?")


def source_insns(text: str) -> list[tuple[int, str]]:
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        line = re.split(r"\s;|^;|//", line, maxsplit=1)[0]
        line = _INSN_PREFIX.sub("", line, count=1)
        toks = line.replace("|", " ").split(None, 1)
        if not toks:
            continue
        if toks[0].endswith(":") or (len(toks) == 2 and not norm_insn(toks[0], "") and
                                     re.match(r"^[A-Za-z_.][\w.]*$", toks[0])):
            rest = toks[1] if len(toks) == 2 else ""
            toks = rest.split(None, 1)
            if not toks:
                continue
        k = norm_insn(toks[0], toks[1] if len(toks) == 2 else "")
        if k:
            out.append((n, k))
    return out


# ---------------------------------------------------------------------------
# streams decoded from text

_NUM_RE = re.compile(r"""(?x)
    (?<![\w$.])
    (?P<neg>-)?
    (?:0[xX](?P<hx>[0-9A-Fa-f]+) | \$(?P<dl>[0-9A-Fa-f]+) | 0[bB](?P<b1>[01]+) | %(?P<b2>[01]+)
       | (?P<h>[0-9][0-9A-Fa-f]*)[hH] | (?P<d>[0-9A-Fa-f]+))
    (?:[uUlL]{1,3})?
    (?![\w$])""")
_SEP_RE = re.compile(r"^[\s,\[\]{}()|:'\"=]*$")
_DIRECTIVE_GAP = re.compile(r"\s*(?:dc\.[bwl]|d[bwd]|\.(?:byte|word|long|short|int))\s*", re.I)
_BLOCK = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT = re.compile(r"(//|;|(?<![\w$#])#(?=[\s!])|--(?=\s)|(?<=\s)\*\s).*$", re.M)
_LABEL = re.compile(r"^[ \t]*[A-Za-z_.][\w.]*:(?=\s|$)", re.M)
_ADDR_COL = re.compile(r"^[ \t]*\|?[ \t]*(?:\$|0x)?[0-9A-Fa-f]{4,8}(?::|[ \t]{2,}|\t|[ \t]*\|)", re.M)
_CAST = re.compile(r"\(\s*(?:unsigned\s+|signed\s+)?(?:u?int(?:8|16|32)_t|char|short|int|long|[usUS](?:8|16|32)"
                   r"|BYTE|WORD|UWORD|UBYTE)\s*\)")


def _line_tokens(line: str):
    out, pos = [], 0
    for m in _NUM_RE.finditer(line):
        gap = line[pos:m.start()]
        if not _SEP_RE.match(gap) and not _DIRECTIVE_GAP.fullmatch(gap):
            out.append(None)
        pos = m.end()
        g = m.groupdict()
        neg = bool(g["neg"])
        if g["hx"] is not None:
            v = int(g["hx"], 16)
        elif g["dl"] is not None:
            v = int(g["dl"], 16)
        elif g["b1"] is not None or g["b2"] is not None:
            v = int(g["b1"] or g["b2"], 2)
        elif g["h"] is not None:
            v = int(g["h"], 16)
        else:
            out.append(("bare", g["d"], neg))
            continue
        out.append((-v if neg else v,))
    if pos < len(line) and not _SEP_RE.match(line[pos:]):
        out.append(None)
    return out


def _views(run):
    hexy = any(t[0] == "bare" and not t[1].isdigit() for t in run)
    for base in ((16,) if hexy else (10, 16)):
        vals = []
        for t in run:
            if t[0] == "bare":
                v = int(t[1], base)
                vals.append(-v if t[2] else v)
            else:
                vals.append(t[0])
        for width in (1, 2, 4):
            lo, hi, mask = -(1 << (8 * width - 1)), (1 << (8 * width)) - 1, (1 << (8 * width)) - 1
            seg = []
            for v in vals + [None]:
                if v is not None and lo <= v <= hi:
                    seg.append(v & mask)
                    continue
                if len(seg) * width >= N_RAW:
                    yield b"".join(x.to_bytes(width, "big") for x in seg)
                    if width > 1:
                        yield b"".join(x.to_bytes(width, "little") for x in seg)
                seg = []
        if base == 16 or hexy:
            # hex dumps without prefixes: concatenated digits
            digits = []
            for t in run:
                if t[0] == "bare" and not t[2]:
                    d = t[1]
                    digits.append(d if len(d) % 2 == 0 else "0" + d)
                else:
                    digits = []
                    break
            if digits and sum(len(d) for d in digits) >= 2 * N_RAW:
                yield bytes.fromhex("".join(digits))


def number_streams(text: str):
    """(line, bytes) for every run of number literals, per interpretation."""
    for variant in (text, _strip_code_noise(text)):
        run, line0 = [], 1
        for ln_no, line in enumerate(variant.split("\n"), 1):
            for tk in _line_tokens(line):
                if tk is None:
                    if len(run) >= 3:
                        yield from ((line0, b) for b in _views(run))
                    run = []
                    continue
                if not run:
                    line0 = ln_no
                run.append(tk)
        if len(run) >= 3:
            yield from ((line0, b) for b in _views(run))


def _strip_code_noise(text: str) -> str:
    t = _BLOCK.sub(lambda m: re.sub(r"[^\n]", " ", m.group()), text)
    t = _CAST.sub(" ", t)
    t = _LINE_COMMENT.sub("", t)
    t = _LABEL.sub(" ", t)
    t = _ADDR_COL.sub(" ", t)
    t = re.sub(r"(?<![0-9A-Fa-f])([0-9A-Fa-f]{2})-(?=[0-9A-Fa-f]{2}(?![0-9A-Fa-f]))", r"\1 ", t)
    return re.sub(r"(?i)\b(?:dc|ds)\.[bwl]\b|\.(?:byte|word|long|short|int)\b|\bd[bwd]\b", " ", t)


def string_streams(text: str):
    """Escaped string literals, quoted hex tokens and contiguous hex digits."""
    for m in re.finditer(r"""b?(['"])((?:\\.|(?!\1).)*?\\(?:x[0-9a-fA-F]{2}|[0-9]{1,3})(?:\\.|(?!\1).)*)\1""", text):
        body = m.group(2)
        if body.count("\\") < 4:
            continue
        line = text.count("\n", 0, m.start()) + 1
        try:
            yield line, codecs.escape_decode(body.encode("latin-1", "backslashreplace"))[0]
        except Exception:
            pass
        if re.search(r"\\[0-9]{1,3}", body):          # Lua decimal escapes
            yield line, re.sub(rb"\\([0-9]{1,3})", lambda k: bytes([int(k.group(1)) & 255]),
                               body.encode("latin-1", "backslashreplace"))
    for m in re.finditer(r"""(?:['"][0-9A-Fa-f]{2,64}['"]\s*[,;]?\s*){2,}""", text):
        h = "".join(re.findall(r"""['"]([0-9A-Fa-f]{2,64})['"]""", m.group()))
        line = text.count("\n", 0, m.start()) + 1
        if len(h) % 2 == 0 and len(h) >= 2 * N_RAW:
            yield line, bytes.fromhex(h)
        if len(h) >= N_DER:
            yield line, bytes(int(c, 16) for c in h)       # one pen per hex digit
    for m in re.finditer(r"(?<![0-9A-Fa-f])[0-9A-Fa-f]{%d,}(?![0-9A-Fa-f])" % (2 * N_RAW), text):
        s, line = m.group(), text.count("\n", 0, m.start()) + 1
        b = bytes.fromhex(s if len(s) % 2 == 0 else s[:-1])
        yield line, b
        yield line, _swap16(b)
        if len(s) >= N_DER:
            yield line, bytes(int(c, 16) for c in s)       # one pen per hex digit
    for m in re.finditer(r"[!-~]{40,}", text):           # base85 / ascii85 blobs
        s, line = m.group(), text.count("\n", 0, m.start()) + 1
        for dec in (base64.b85decode, base64.a85decode):
            try:
                yield line, dec(s.strip("<~>").encode())
            except Exception:
                pass


_B64 = re.compile(rb"[A-Za-z0-9+/_-]{16,}={0,2}")
_MAGIC = ((b"\x89PNG", "PNG image"), (b"\xff\xd8\xff", "JPEG image"), (b"GIF8", "GIF image"),
          (b"RIFF", "RIFF (WAV/AVI) data"), (b"\x1f\x8b", "gzip data"), (b"PK\x03\x04", "ZIP archive"),
          (b"BZh", "bzip2 data"), (b"\xfd7zXZ\x00", "xz data"), (b"\x78\x9c", "zlib data"),
          (b"\x78\xda", "zlib data"), (b"\x78\x01", "zlib data"), (b"\x78\x5e", "zlib data"), (b"7z\xbc\xaf", "7z archive"),
          (b"FORM", "IFF data"))


def _unpack(d: bytes) -> bytes | None:
    try:
        if d[:1] == b"\x78" and d[1:2] in (b"\x01", b"\x5e", b"\x9c", b"\xda"):
            return zlib.decompressobj().decompress(d, 1 << 24)
        if d[:2] == b"\x1f\x8b":
            return gzip.GzipFile(fileobj=io.BytesIO(d)).read(1 << 24)
        if d[:3] == b"BZh":
            return bz2.BZ2Decompressor().decompress(d, 1 << 24)
        if d[:6] == b"\xfd7zXZ\x00":
            return lzma.LZMADecompressor().decompress(d, 1 << 24)
        if d[:4] == b"PK\x03\x04":
            with zipfile.ZipFile(io.BytesIO(d)) as z:
                return b"".join(z.read(i)[: 1 << 24] for i in z.infolist()[:16])
    except Exception:
        return None
    return None


def b64_streams(data: bytes):
    """(line, decoded, magic) for base64 blobs (4 alignments, URL-safe too)."""
    for m in _B64.finditer(data):
        s, line = m.group().rstrip(b"="), data.count(b"\n", 0, m.start()) + 1
        for k in range(4):
            t = s[k:]
            t = t[: len(t) - len(t) % 4] if len(t) % 4 == 1 else t
            try:
                d = base64.b64decode(t.replace(b"-", b"+").replace(b"_", b"/") + b"=" * (-len(t) % 4), validate=True)
            except (binascii.Error, ValueError):
                continue
            magic = next((name for sig, name in _MAGIC if d.startswith(sig)), None)
            inner = _unpack(d) if magic else None
            if magic and inner is None and magic.split()[0] in ("zlib", "gzip", "bzip2", "xz", "ZIP"):
                magic = None                    # 2-3 byte signature by chance; not a real stream
            yield line, d, magic
            if inner:
                yield line, inner, None
            if magic:
                break


# ---------------------------------------------------------------------------
# per-file checks


class Guard:
    def __init__(self, romdir: Path | None, require_roms: bool):
        self.raw = self.der = self.code = self.text = self.man = None
        self.note = "NO game-data comparison"
        self.man_sha, srcs, key = load_manifest()
        self.fixtures = load_fixtures()
        if srcs:
            self.man = Index("sound", srcs, N_MAN, 1, key)
        self.man_note = (f"; sound manifest: {len(self.man_sha)} files, {len(srcs)} window-indexed"
                         if self.man_sha else "; NO sound manifest (tools/sound/manifest.py)")
        if romdir is None:
            return
        try:
            import numpy  # noqa: F401
        except ImportError:
            raise GuardError("numpy is missing: create the venv with "
                             "`python3 -m venv tools/.venv && tools/.venv/bin/pip install -r tools/requirements.txt`")
        try:
            raw, regions, key, folded = load_game_data(romdir)
        except Exception as e:  # roms.RomError and I/O errors
            msg = f"cannot read the ROM set at {romdir}:\n  {e}"
            if require_roms or os.environ.get("ROMGUARD_NO_ROMS") != "1":
                raise GuardError(msg + "\n  Put the ROM set in arc/mugsmash (or set MUG_ROMS)."
                                 + ("" if require_roms else
                                    " ROMGUARD_NO_ROMS=1 skips the game-data checks for one commit."))
            print(f"romguard: WARNING: {msg}\n  game-data checks SKIPPED (ROMGUARD_NO_ROMS=1)", file=sys.stderr)
            return
        self.raw = Index("raw", raw, N_RAW, 1, key)
        self.text = Index("text", folded, N_RAW, 1, key)
        try:
            self.der = Index("derived", derived_sources(regions), N_DER, DER_SAMPLE, key)
        except Exception as e:
            raise GuardError(f"cannot build the decoded-asset index: {e.__class__.__name__}: {e}")
        try:
            self.code = CodeIndex(regions["maincpu"], key)
        except ImportError:
            raise GuardError("capstone is missing: tools/.venv/bin/pip install -r tools/requirements.txt")
        self.note = f"game data compared ({N_RAW}-byte ROM runs, {N_DER}-byte asset runs, {SHINGLE}-instruction code)"

    def _match(self, buf: bytes):
        for index, triv in ((self.raw, trivial_raw), (self.der, trivial_der), (self.man, trivial_man)):
            if index is not None and len(buf) >= index.n:
                yield from match_runs(index, buf, triv)

    def _sound(self, path: str, data: bytes, is_binary: bool) -> list[Finding]:
        """M5: the sound pipeline's files by SHA-1, and sound data by its form."""
        sha = hashlib.sha1(data).hexdigest()
        if sha in self.fixtures:
            return []
        if sha in self.man_sha:
            return [Finding("sound", path, None, f"identical to the derived file {self.man_sha[sha]} (manifest)")]
        form = sound_form(data)
        if form:
            return [Finding("sound", path, None, f"{form}: sound data is never committed "
                                                 "(synthetic fixtures: SHA-1 in tools/sound/fixtures.sha1)")]
        if is_binary and len(data) > FORM_MIN:
            return [Finding("sound", path, None, f"{UNLISTED} above {FORM_MIN:,} bytes ({len(data):,}): could be "
                                                 "resampled or rendered sound (list it by SHA-1)")]
        return []

    def check(self, path: str, data: bytes, message: bool = False) -> list[Finding]:
        out: list[Finding] = []
        big = len(data) > MAX_SIZE
        if big and not message:
            out.append(Finding("size", path, None, f"{len(data):,} bytes (limit {MAX_SIZE:,})"))
        is_binary = b"\0" in data[:8192]
        text = None
        if not is_binary:
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                is_binary = True
        if is_binary and not message:
            out.append(Finding("binary", path, None, "binary file (allowed only by blob SHA-1 in the allowlist)"))
        if not message:
            out += self._sound(path, data, is_binary)

        seen = set()

        def report(line, length, where, how):
            if (line, where) not in seen:
                seen.add((line, where))
                out.append(Finding("match", path, line, f"{length} bytes identical to {where} ({how})"))

        if self.raw is not None or self.man is not None:
            for start, length, where in self._match(data):
                report(data.count(b"\n", 0, start) + 1, length, where, "raw bytes")
            if text is not None and not big and self.text is not None:
                low = data.lower()
                for start, length, where in match_runs(self.text, low, trivial_raw):
                    run = low[start:start + length]
                    moves = [d for d in (run[i + 1] - run[i] for i in range(len(run) - 1)) if d]
                    smooth = moves and sum(1 for d in moves if -2 <= d <= 2) * 4 >= len(moves) * 3
                    if length >= N_TEXT and not smooth:      # names and charset tables are shorter / smooth
                        report(data.count(b"\n", 0, start) + 1, length, where, "text, ignoring case")
        streams: dict[bytes, tuple[int, str]] = {}      # decoded buffer -> (line, how), deduplicated
        if text is not None and not big:
            if self.raw is not None or self.man is not None:
                for line, buf in number_streams(text):
                    streams.setdefault(buf, (line, "number literals"))
                for line, buf in string_streams(text):
                    streams.setdefault(buf, (line, "string/hex text"))
            out += self._listing(path, text)
            if self.code is not None:
                hits = self.code.matches(source_insns(text))
                if len(hits) >= 2:
                    out.append(Finding("code", path, hits[0][0],
                                       f"{len(hits)} runs of {SHINGLE} instructions identical to the game's 68000 "
                                       f"code (first at ROM ${hits[0][1]:X})"))
        if not big:
            for line, buf, magic in b64_streams(data):
                if magic:
                    out.append(Finding("embedded", path, line, f"base64 blob decodes to {magic}"))
                streams.setdefault(buf, (line, "base64"))
        if not message:
            for buf, (line, how) in streams.items():
                form = sound_form(buf)
                if form and hashlib.sha1(buf).hexdigest() not in self.fixtures:
                    out.append(Finding("sound", path, line, f"{form}, as {how}"))
        if streams and (self.raw is not None or self.man is not None):
            bufs = list(streams)
            for index, triv in ((self.raw, trivial_raw), (self.der, trivial_der), (self.man, trivial_man)):
                if index is None:
                    continue
                for k, runs in batch_match(index, bufs, triv).items():
                    line, how = streams[bufs[k]]
                    for _, length, where in runs:
                        report(line, length, where, how)
        return out

    @staticmethod
    def _listing(path: str, text: str) -> list[Finding]:
        out, sig = [], []
        for n, ln in enumerate(text.splitlines(), 1):
            hit = bool(LISTING_LINE.match(ln))
            if hit or not _SKIP_LINE.match(ln):
                sig.append((n, hit))
        i, last = 0, -1
        while i < len(sig):
            win = sig[i:i + 8]
            if sig[i][1] and sum(h for _, h in win) >= 4:
                j = i
                while j < len(sig) and sum(h for _, h in sig[j:j + 8]) >= 4:
                    j += 1
                end = sig[min(j + 6, len(sig) - 1)][0]
                out.append(Finding("listing", path, sig[i][0],
                                   f"disassembly-style lines (address + mnemonic) up to line {end}"))
                i = j + 8
                continue
            i += 1
        return out


def check_path(path: str) -> list[Finding]:
    p = path.lower()
    out = []
    if p.startswith(FORBIDDEN_DIRS):
        out.append(Finding("path", path, None, "lives in a folder that holds ROMs, recordings or build output"))
    name = p.rsplit("/", 1)[-1]
    for g in FORBIDDEN_GLOBS:
        if re.fullmatch(re.escape(g).replace(r"\*", ".*"), name):
            out.append(Finding("path", path, None, f"file type {g} is never committed (ROM, disk image, dump or capture)"))
            break
    return out


# ---------------------------------------------------------------------------
# git plumbing


def git(*args: str, input: bytes | None = None) -> bytes:
    return subprocess.run(["git", "-C", str(ROOT), *args], input=input, check=True, stdout=subprocess.PIPE).stdout


def cat_objects(oids: list[str]) -> list[bytes]:
    if not oids:
        return []
    raw = git("cat-file", "--batch", input=("\n".join(oids) + "\n").encode())
    out, pos = [], 0
    for oid in oids:
        nl = raw.index(b"\n", pos)
        header = raw[pos:nl].split()
        if header[-1] == b"missing":
            raise GuardError(f"git object {oid} is missing")
        size = int(header[2])
        out.append(raw[nl + 1:nl + 1 + size])
        pos = nl + 1 + size + 1
    return out


Entry = tuple[str, str, bytes | None, bool]      # path, mode, content, is_message


def staged_entries() -> list[Entry]:
    try:
        git("rev-parse", "--verify", "-q", "HEAD")
        base = "HEAD"
    except subprocess.CalledProcessError:
        base = EMPTY_TREE
    raw = git("diff", "--cached", "--raw", "-z", "--no-abbrev", "--no-renames", "--diff-filter=ACMT", base).split(b"\0")
    rows = []
    for meta, path in zip(raw[0::2], raw[1::2]):
        if not meta:
            continue
        f = meta.decode().split()
        rows.append((os.fsdecode(path), f[1], f[3]))
    blobs = cat_objects([oid for _, mode, oid in rows if mode != "160000"])
    it = iter(blobs)
    return [(p, m, None if m == "160000" else next(it), False) for p, m, _ in rows]


def range_entries(specs: list[tuple[str, list[str]]]) -> list[Entry]:
    """Files, gitlinks, commit messages and tags reachable from each tip but not from its exclusions."""
    seen, oids, entries = set(), [], []
    for tip, excl in specs:
        rev = [tip, "--not", *excl] if excl else [tip]
        for line in git("rev-list", "--objects", *rev).decode("utf-8", "surrogateescape").splitlines():
            oid, _, path = line.partition(" ")
            if oid not in seen:
                seen.add(oid)
                oids.append((oid, path))
        log = git("log", "--format=", "--raw", "-z", "--no-abbrev", "--no-renames", *rev).split(b"\0")
        for meta, path in zip(log[0::2], log[1::2]):
            m = meta.decode(errors="replace").split()
            if len(m) >= 2 and m[1] == "160000":
                entries.append((os.fsdecode(path), "160000", None, False))
    if not oids:
        return entries
    types = git("cat-file", "--batch-check=%(objectname) %(objecttype)",
                input=("\n".join(o for o, _ in oids) + "\n").encode()).decode().split("\n")
    kind = dict(t.split() for t in types if len(t.split()) == 2)
    want = [(o, p) for o, p in oids if kind.get(o) in ("blob", "commit", "tag")]
    for (oid, path), data in zip(want, cat_objects([o for o, _ in want])):
        if kind[oid] == "blob":
            entries.append((path, "100644", data, False))
        else:
            entries.append((f"<{kind[oid]} {oid[:12]}>", "msg", data, True))
    return entries


def push_specs(remote: str, stdin: str) -> list[tuple[str, list[str]]]:
    specs = []
    for line in stdin.splitlines():
        parts = line.split()
        if len(parts) != 4 or parts[1] == ZERO_SHA:
            continue
        local_sha, remote_sha = parts[1], parts[3]
        known = remote_sha != ZERO_SHA and subprocess.run(
            ["git", "-C", str(ROOT), "cat-file", "-e", f"{remote_sha}^{{commit}}"], capture_output=True).returncode == 0
        specs.append((local_sha, [remote_sha] if known else [f"--remotes={remote}"]))
    return specs


def worktree_entries(paths: list[str]) -> list[Entry]:
    out = []
    for p in paths:
        fp = Path(p) if Path(p).is_absolute() else ROOT / p
        if fp.is_symlink():
            out.append((p, "120000", os.fsencode(os.readlink(fp)), False))
        elif fp.is_dir() and (fp / ".git").exists():
            out.append((p, "160000", None, False))
        elif fp.is_file():
            out.append((p, "100644", fp.read_bytes(), False))
    return out


def refresh_lib() -> None:
    """Keep the copy installed by tools/hooks/install.sh in step with the working tree."""
    lib = os.environ.get("ROMGUARD_LIB")
    if not lib or Path(lib).resolve() == HERE:
        return
    for rel in LIB_FILES:
        src, dst = ROOT / "tools" / rel, Path(lib) / rel
        try:
            if src.exists() and (not dst.exists() or dst.read_bytes() != src.read_bytes()):
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
        except OSError:
            pass


# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# self-test: leak samples generated in memory from the user's ROMs (nothing is written),
# and legitimate tables that must pass. Run after changing any filter.


def selftest(romdir: Path) -> int:
    import base64 as b64
    import math
    import random
    import capstone
    import numpy as np
    import gfx
    import oki
    g = Guard(romdir, True)
    raw, regions, _, _ = load_game_data(romdir)
    spr, bg = gfx.decode_sprites(regions["sprites"]), gfx.decode_bgtiles(regions["bgtiles"])
    mc, z80, okr = regions["maincpu"], regions["audiocpu"], regions["oki"]
    rnd = random.Random(1)
    rich = lambda tiles: [i for i in rnd.sample(range(len(tiles)), 3000) if len(np.unique(tiles[i])) >= 5][:40]
    S, B = rich(spr), rich(bg)
    hexw = lambda b: ",".join(f"${int.from_bytes(b[j:j + 2], 'big'):04x}" for j in range(0, len(b), 2))
    md = capstone.Cs(capstone.CS_ARCH_M68K, capstone.CS_MODE_M68K_000)

    def resourced(a):
        lines = []
        for ins in md.disasm(mc[a:a + 80], a):
            ops = re.sub(r"\$([0-9a-f]{3,6})\.l", r"sub_\1", ins.op_str)
            lines.append(f"{'loop' if not lines else '':8s}{ins.mnemonic:8s}{ops}")
            if len(lines) == 10:
                break
        return "\n".join(lines)

    md.skipdata = True
    starts = [i.address for i in md.disasm(mc[0x200:0x1E000], 0x200) if not i.mnemonic.startswith(".")]
    md.skipdata = False
    phr = [p for p in oki.parse_phrases(okr) if not p["bogus"]]
    leaks = {
        "sprite tile, pen list": (0.85, [("T = " + str(spr[i].tolist())) for i in S]),
        "bg tile, pen list": (0.80, [("T = " + str(bg[i].tolist())) for i in B]),
        "sprite tile ROM bytes, dc.b": (0.85, ["\n".join("  dc.b " + ",".join(f"${x:02x}" for x in
                                       regions["sprites"][i * 128 + r * 16:i * 128 + r * 16 + 16]) for r in range(8)) for i in S]),
        "sprite tile, Amiga planes dc.w": (0.85, ["  dc.w " + hexw(gfx.amiga_blob(spr[i:i + 1], 4, True)) for i in S]),
        "OKI phrase, PCM list": (0.85, ["S = " + str(oki.decode(okr, p["start"], p["end"])[200:264].tolist())
                                         for p in rnd.sample(phr, min(20, len(phr)))]),
        "68000 code, dc.w": (0.95, ["  dc.w " + hexw(mc[a:a + 32]) for a in rnd.sample(range(0x200, 0x1E000, 2), 40)]),
        "68000 code, base64": (0.95, [b64.b64encode(mc[a:a + 48]).decode() for a in rnd.sample(range(0x200, 0x1E000, 2), 20)]),
        "68000 code, Python repr": (0.95, [repr(mc[a:a + 32]) for a in rnd.sample(range(0x200, 0x1E000, 2), 20)]),
        "Z80 code, hex dump": (0.85, [" ".join(f"{x:02X}" for x in z80[a:a + 24]) for a in rnd.sample(range(0x100, 0x3000), 30)]),
        "68000 routine, re-sourced": (0.90, [s for s in (resourced(a) for a in rnd.sample(starts, 60))
                                             if s.count("\n") == 9][:30]),
    }
    legit = {
        "sine tables": [str([round(127 * math.sin(2 * math.pi * i / 256)) for i in range(256)]),
                        "  dc.w " + ",".join(str(round(16384 * math.sin(2 * math.pi * i / 1024))) for i in range(1024))],
        "multiplication tables": ["  dc.w " + ",".join(str(i * s) for i in range(256)) for s in (2, 4, 8, 40, 44, 80, 160, 256, 320)]
                                 + ["  dc.l " + ",".join(str(i * s) for i in range(256)) for s in (2, 4, 256, 640, 4096)],
        "maths tables": [str([i * i // 256 for i in range(256)]), str([int(i ** 0.5) for i in range(1024)]),
                         str([round(255 * (i / 255) ** 2.2) for i in range(256)]), str([bin(i).count("1") for i in range(256)]),
                         str([int(f"{i:08b}"[::-1], 2) for i in range(256)]), str([round(64 * i / 255) for i in range(256)])],
        "alphabets and boilerplate": ["0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz",
                                      " !\"#$%&'()*+,-./0123456789:;<=>?@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_",
                                      "(c) Copyright 2026 by the authors", "Copyright  (C) 2026 The Authors",
                                      "Windows Sound System", "Mug Smashers, Electronic Devices (Italy)"],
        "project sources": [p.read_text() for p in sorted((ROOT / "src").rglob("*.s"))],
    }
    failed = 0
    for name, (need, items) in leaks.items():
        hit = sum(any(f.check in ("match", "code") for f in g.check("selftest.txt", s.encode())) for s in items)
        ok = hit >= need * len(items)
        failed += not ok
        print(f"  {'ok  ' if ok else 'FAIL'} leak   {name:34s} {hit:3d}/{len(items)} caught (need {need:.0%})")
    for name, items in legit.items():
        bad = sum(any(f.check in ("match", "code", "listing") for f in g.check("selftest.txt", s.encode())) for s in items)
        failed += bad > 0
        print(f"  {'ok  ' if not bad else 'FAIL'} legit  {name:34s} {bad:3d}/{len(items)} flagged (need 0)")
    print("romguard selftest:", "PASS" if not failed else f"{failed} FAILURES")
    return 1 if failed else 0


def _use_project_python() -> None:
    """Re-run under tools/.venv when started with another interpreter (numpy, capstone live there)."""
    venv = ROOT / "tools" / ".venv"
    py = venv / "bin" / "python"
    if py.exists() and Path(sys.prefix).resolve() != venv.resolve() and not os.environ.get("ROMGUARD_REEXEC"):
        os.environ["ROMGUARD_REEXEC"] = "1"
        os.execv(str(py), [str(py), str(Path(__file__).resolve()), *sys.argv[1:]])


def main() -> int:
    _use_project_python()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--staged", action="store_true")
    g.add_argument("--all", action="store_true")
    g.add_argument("--message", metavar="FILE")
    g.add_argument("--pre-push", metavar="REMOTE")
    g.add_argument("--range", metavar="A..B")
    g.add_argument("--selftest", action="store_true", help="check detection and false alarms on generated samples")
    ap.add_argument("files", nargs="*")
    ap.add_argument("--roms", default=os.environ.get("MUG_ROMS", str(ROOT / "arc" / "mugsmash")))
    a = ap.parse_args()
    if a.selftest:
        return selftest(Path(a.roms))
    try:
        refresh_lib()
        require = bool(a.pre_push or a.range)
        if a.staged:
            entries, what = staged_entries(), "staged files"
        elif a.all:
            paths = [os.fsdecode(p) for p in git("ls-files", "-z", "-co", "--exclude-standard").split(b"\0") if p]
            entries, what = worktree_entries(paths), "tracked and addable files"
        elif a.message:
            entries, what = [("<commit message>", "msg", Path(a.message).read_bytes(), True)], "commit message"
        elif a.pre_push:
            entries, what = range_entries(push_specs(a.pre_push, sys.stdin.read())), f"objects pushed to {a.pre_push}"
        elif a.range:
            base, _, tip = a.range.partition("..") if ".." in a.range else ("", "", a.range)
            tip = tip or "HEAD"
            for rev in filter(None, (base, tip)):
                if subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--verify", "-q", f"{rev}^{{commit}}"],
                                  capture_output=True).returncode:
                    raise GuardError(f"unknown revision '{rev}' in --range {a.range}\n"
                                     "  Use BASE..TIP (e.g. main..my-feature), or ..TIP / TIP for the whole history.")
            entries, what = range_entries([(tip, [base] if base else [])]), f"objects in {a.range}"
        elif a.files:
            entries, what = worktree_entries(a.files), "given files"
        else:
            ap.error("give --staged, --all, --message FILE, --pre-push REMOTE, --range A..B or files")
        if not entries:
            return 0
        rules = load_allow()
        guard = Guard(Path(a.roms), require)
    except GuardError as e:
        print(f"romguard: {e}", file=sys.stderr)
        return 2
    except subprocess.CalledProcessError as e:
        print(f"romguard: git failed ({' '.join(map(str, e.cmd[3:]))}); see the message above", file=sys.stderr)
        return 2

    findings = []
    for path, mode, data, is_msg in entries:
        fs = [] if is_msg else check_path(path)
        if mode == "160000":
            fs.append(Finding("gitlink", path, None, "embedded repository or submodule"))
        elif data is not None:
            try:
                if is_msg:
                    fs += guard.check(path, data, message=True)
                elif mode != "120000":           # a symlink stores only its target path
                    fs += guard.check(path, data)
            except Exception as e:               # fail closed, but say why
                fs.append(Finding("error", path, None, f"check crashed ({e.__class__.__name__}: {e}); "
                                                       "please report it; this file is refused"))
            if path.endswith(".gitattributes") and re.search(rb"(?m)\bfilter=", data):
                fs.append(Finding("path", path, None, "filter= attributes (e.g. LFS) hide content from the guard"))
            if data.startswith(b"version https://git-lfs"):
                fs.append(Finding("path", path, None, "LFS pointer: the real content is not checked"))
        if data is not None and not is_msg and hashlib.sha1(data).hexdigest() in guard.fixtures:
            fs = [f for f in fs if not (f.check == "binary" or (f.check == "path" and "*.wav" in f.detail))]
        fs = [f for f in fs if not (f.check == "sound" and f.detail.startswith(UNLISTED)
                                    and allowed(Finding("binary", f.path, None, ""), rules, data))]
        findings += [f for f in fs if not allowed(f, rules, data)]

    if findings:
        print(f"romguard: {len(findings)} problem(s) in {what}:", file=sys.stderr)
        for f in findings:
            print(f, file=sys.stderr)
        print("Fix them, or add a justified exception to tools/hooks/romguard-allow.txt.", file=sys.stderr)
        return 1
    print(f"romguard: OK ({len(entries)} {what}; {guard.note}{guard.man_note})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
