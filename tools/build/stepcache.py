"""A build step's outputs kept by the contents of its inputs (session 45, deferred 293).

The web disk builder keeps build/stepcache in the visitor's browser between visits (tools/web/site.py's PERSIST): a
second build puts a step's outputs back instead of running the step again. A step's key is the SHA-1 of its name, its
arguments, the environment switches it reads (by prefix) and the bytes of every file it reads, each named by its path:
its code, its data and the tools it runs (a missing file counts as missing). Its outputs are the files of the named
directories that the run wrote (by their times: files left there by earlier runs are not taken). An entry is written
under a temporary name and published by a rename, its file list last: builds side by side do not see a half-written entry, and equal inputs give equal files, whoever comes last (one build
at a time in one tree: a step's outputs are copied from the tree's own folders).

    k = stepcache.key("instr", argv, files, ("INSTR_", "M5_"))
    hit = stepcache.run("instr", k, ["build/m5/instr/11025"], build_function)
"""
import hashlib
import json
import os
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "build" / "stepcache"


def files(patterns) -> list:
    """the files the patterns name, relative to the tree's root (a plain path is kept even when the file is missing)."""
    out = set()
    for p in patterns:
        if any(c in p for c in "*?["):
            out.update(x for x in ROOT.glob(p) if x.is_file())
        else:
            out.add(ROOT / p)
    return sorted(out)


def key(name: str, argv, paths, env_prefixes=()) -> str:
    env = sorted((k, v) for k, v in os.environ.items() if k.startswith(tuple(env_prefixes))) if env_prefixes else []
    h = hashlib.sha1(json.dumps([name, [str(a) for a in argv], env]).encode())
    for f in sorted({Path(f) for f in paths}):
        f = f if f.is_absolute() else ROOT / f
        h.update(b"\0" + str(f.relative_to(ROOT)).encode() + b"\0")
        h.update(f.read_bytes() if f.is_file() else b"\0missing\0")
    return h.hexdigest()


def run(name: str, k: str, outs, build) -> bool:
    """outs: directories relative to the tree's root that build() fills. True when the outputs came from the cache."""
    e = CACHE / f"{name}_{k[:20]}"
    if (e / "files.json").is_file():
        for rel in json.loads((e / "files.json").read_text()):
            dst = ROOT / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(e / "f" / rel, dst)
        return True
    t0 = time.time() - 1.0
    build()
    t = CACHE / f".{name}_{k[:20]}.{os.getpid()}-{os.urandom(3).hex()}"
    rels = []
    try:
        for o in outs:
            for p in sorted((ROOT / o).rglob("*")):
                if p.is_file() and p.stat().st_mtime >= t0:
                    rel = str(p.relative_to(ROOT))
                    rels.append(rel)
                    (t / "f" / rel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(p, t / "f" / rel)
        (t / "files.json").write_text(json.dumps(rels, indent=0))
        if not e.exists():
            t.rename(e)
    except OSError:
        pass                    # another build published the entry first (equal inputs, equal files)
    finally:
        if t.exists():
            shutil.rmtree(t, ignore_errors=True)
    return False
