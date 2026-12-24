#!/usr/bin/env python3
"""Real-hardware test disk for the Mug Smashers Amiga port: build, emulate, read results.

  hwtest.py build   [--out DIR]                      -> DIR/hwtest.adf (+ manifest)
  hwtest.py run     [--models M ...] [--out DIR] [--jobs N] [--seconds S] [--write]
                    boots the disk headless on each emulated model, pages through the result
                    screens, saves DIR/emu/<model>.txt|json|_pN.png
  hwtest.py table   [--out DIR]                      markdown tables of the emulated results
  hwtest.py results FILE [--ref MODEL] [--baseline DIR] [--no-run]
                    read RESULTS.TXT from a written-back ADF (or a copied text file, or typed
                    lines) and compare it with the emulated baseline of the same build: the
                    first MODEL.json of that build in --baseline, DIR/emu, or any other run
                    under build/; if there is none, it runs MODEL headless on an ADF of that
                    build (FILE itself, or a built disk whose manifest has that build id) into
                    DIR/baseline-<build>/emu/ (--no-run: do not; use another build's baseline
                    with a warning)
  hwtest.py scrollcheck PNG                          check the AGA scroll-test screenshot

The disk is a valid OFS floppy: bootblock (src/hwtest/boot.s), the program
(src/hwtest/hwtest.s, relocatable) in reserved blocks, README.TXT and a pre-allocated
RESULTS.TXT that the program overwrites in place through trackdisk.device. It contains no
Kickstart, Workbench or ROM-derived data. Guide: docs/hwtest.md.

Default output directory: build/hwtest/ (gitignored).
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import struct
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VASM = ROOT / "tools" / "bin" / "vasmm68k_mot"
PY = ROOT / "tools" / ".venv" / "bin" / "python"
SRC = ROOT / "src" / "hwtest"
DEFAULT_OUT = ROOT / "build" / "hwtest"
sys.path.insert(0, str(ROOT / "tools" / "amiga"))

ADF_SIZE = 901120
BLOCKS = 1760
ROOT_BLOCK = 880
BITMAP_BLOCK = 881
RES_HDR = 882
RES_DATA = 24                 # data blocks of RESULTS.TXT (24 x 488 = 11,712 bytes)
README_HDR = RES_HDR + 1 + RES_DATA
RELOC_DELTA = 0x10010         # second assembly origin (changes the high word of every long)
DISK_NAME = "MUGHWTEST"
DATE = dt.date(2026, 11, 20)  # fixed, so that builds are reproducible

MODELS_DEFAULT = ["a500", "a500c", "a1200", "a1200f", "a500acc", "a1200_030", "a1200_040",
                  "a1200_060", "a1200_ec040", "a1200_ec060"]

README = """Mug Smashers Amiga port - hardware test disk
=============================================

Boot this disk on any Amiga (OCS/ECS/AGA, 68000 to 68060, Kickstart 1.2 to 3.1).
The program runs by itself for one to three minutes, then shows its results in
pages of 30 lines:

  left mouse button or joystick fire (port 2): next page
  right mouse button: reboot

On AGA machines the page after the last one is a visual scroll test; the text
at the top of that screen says what correct looks like.

The results are also written to RESULTS.TXT on this disk (the disk must not be
write-protected). Copy that file off, or photograph the pages, and compare them
with the emulated baseline (docs/hwtest.md in the project repository).
One run per disk image: a second run overwrites RESULTS.TXT.

If it hangs: note the screen (all purple = CPU setup; otherwise the third line
of text), any Guru Meditation numbers, and how long you waited (docs/hwtest.md
section 3.5).

This disk contains no Kickstart, Workbench or game data.
"""

RES_PLACEHOLDER = "No results yet: boot this disk to run the test.\n"


# ------------------------------------------------------------------------------- OFS writer
def be32(b: bytes | bytearray, o: int) -> int:
    return struct.unpack_from(">I", b, o)[0]


def put32(b: bytearray, o: int, v: int):
    struct.pack_into(">I", b, o, v & 0xFFFFFFFF)


def block_sum(b: bytes | bytearray) -> int:
    return sum(struct.unpack(">128I", bytes(b))) & 0xFFFFFFFF


def fix_checksum(b: bytearray, off: int = 20):
    put32(b, off, 0)
    put32(b, off, -block_sum(b))


def ofs_hash(name: str) -> int:
    h = len(name)
    for c in name.upper():
        h = (h * 13 + ord(c)) & 0x7FF
    return h % 72


def amiga_date(d: dt.date = DATE) -> tuple[int, int, int]:
    return (d - dt.date(1978, 1, 1)).days, 12 * 60, 0


def bstr(b: bytearray, off: int, s: str, maxlen: int):
    s = s[:maxlen]
    b[off] = len(s)
    b[off + 1:off + 1 + len(s)] = s.encode("ascii")


def file_blocks(name: str, data: bytes, hdr: int, nblocks: int) -> list[tuple[int, bytearray]]:
    """OFS file with a header at block hdr and nblocks contiguous data blocks after it (all
    blocks chained and listed in the header; byte_size = len(data))."""
    assert len(data) <= nblocks * 488 and 1 <= nblocks <= 72
    days, mins, ticks = amiga_date()
    h = bytearray(512)
    put32(h, 0, 2)                    # T_HEADER
    put32(h, 4, hdr)
    put32(h, 8, nblocks)              # high_seq
    put32(h, 16, hdr + 1)             # first data block
    for i in range(nblocks):
        put32(h, 24 + 4 * (71 - i), hdr + 1 + i)
    put32(h, 324, len(data))
    put32(h, 420, days); put32(h, 424, mins); put32(h, 428, ticks)
    bstr(h, 432, name, 30)
    put32(h, 500, ROOT_BLOCK)         # parent
    put32(h, 508, 0xFFFFFFFD)         # ST_FILE
    fix_checksum(h)
    out = [(hdr, h)]
    for i in range(nblocks):
        d = bytearray(512)
        chunk = data[i * 488:(i + 1) * 488]
        put32(d, 0, 8)                # T_DATA
        put32(d, 4, hdr)
        put32(d, 8, i + 1)
        put32(d, 12, len(chunk))
        put32(d, 16, hdr + 2 + i if i + 1 < nblocks else 0)
        d[24:24 + len(chunk)] = chunk
        fix_checksum(d)
        out.append((hdr + 1 + i, d))
    return out


def make_disk(boot: bytes, payload: bytes, files: list[tuple[str, bytes, int, int]]) -> bytes:
    disk = bytearray(ADF_SIZE)
    used = set()
    nprog = (len(payload) + 511) // 512
    if 2 + nprog > ROOT_BLOCK:
        raise SystemExit("program too large for the blocks before the root block")
    disk[1024:1024 + len(payload)] = payload
    used.update(range(2, 2 + nprog))
    bb = bytearray(boot.ljust(1024, b"\0"))
    assert bb[0:4] == b"DOS\0" and bb[16:20] == b"MUGH"
    put32(bb, 20, 1024)
    put32(bb, 24, nprog * 512)
    put32(bb, 28, 0)
    from adf import bootblock_checksum  # noqa: E402 (tools/amiga/adf.py)
    put32(bb, 4, 0)
    put32(bb, 4, bootblock_checksum(bytes(bb)))
    disk[0:1024] = bb
    # files
    rootb = bytearray(512)
    for name, data, hdr, n in files:
        for blk, b in file_blocks(name, data, hdr, n):
            disk[blk * 512:(blk + 1) * 512] = b
            used.add(blk)
        hs = ofs_hash(name)
        if be32(rootb, 24 + 4 * hs):
            raise SystemExit(f"hash collision for {name}")
        put32(rootb, 24 + 4 * hs, hdr)
    days, mins, ticks = amiga_date()
    put32(rootb, 0, 2)
    put32(rootb, 12, 72)
    put32(rootb, 312, 0xFFFFFFFF)     # bitmap valid
    put32(rootb, 316, BITMAP_BLOCK)
    for o in (420, 472, 484):
        put32(rootb, o, days); put32(rootb, o + 4, mins); put32(rootb, o + 8, ticks)
    bstr(rootb, 432, DISK_NAME, 30)
    put32(rootb, 508, 1)              # ST_ROOT
    fix_checksum(rootb)
    disk[ROOT_BLOCK * 512:(ROOT_BLOCK + 1) * 512] = rootb
    used.update((ROOT_BLOCK, BITMAP_BLOCK))
    bm = bytearray(512)
    for blk in range(2, BLOCKS):
        if blk not in used:
            i = blk - 2
            o = 4 + 4 * (i // 32)
            put32(bm, o, be32(bm, o) | (1 << (i % 32)))
    put32(bm, 0, 0)
    put32(bm, 0, -block_sum(bm))
    disk[BITMAP_BLOCK * 512:(BITMAP_BLOCK + 1) * 512] = bm
    return bytes(disk)


def read_ofs(adf: bytes) -> dict[str, bytes]:
    """Independent minimal OFS reader (root hash table, header chains, data blocks), with
    checksum checks: returns {name: data}."""
    def blk(n):
        return adf[n * 512:(n + 1) * 512]
    out = {}
    root = blk(ROOT_BLOCK)
    if be32(root, 0) != 2 or be32(root, 508) != 1 or block_sum(root):
        raise ValueError("bad root block")
    for i in range(72):
        h = be32(root, 24 + 4 * i)
        while h:
            hb = blk(h)
            if block_sum(hb):
                raise ValueError(f"bad header checksum at block {h}")
            name = hb[433:433 + hb[432]].decode("latin-1")
            size = be32(hb, 324)
            data = bytearray()
            d = be32(hb, 16)
            seq = 1
            while d and len(data) < size:
                db = blk(d)
                if block_sum(db) or be32(db, 0) != 8 or be32(db, 4) != h or be32(db, 8) != seq:
                    raise ValueError(f"bad data block {d} of {name}")
                n = be32(db, 12)
                data += db[24:24 + n]
                d = be32(db, 16)
                seq += 1
            out[name] = bytes(data[:size])
            h = be32(hb, 496)
    return out


# ------------------------------------------------------------------------------- build
def vasm(src: Path, out: Path, defines: dict | None = None, includes=()):
    # -no-opt: no absolute-long to absolute-short optimisation, so that both assemblies of
    # the program have the same layout and every label reference is a relocatable long
    cmd = [str(VASM), "-Fbin", "-m68000", "-quiet", "-no-opt", "-o", str(out)]
    for k, v in (defines or {}).items():
        cmd.append(f"-D{k}={v}")
    for inc in includes:
        cmd += ["-I", str(inc)]
    cmd.append(str(src))
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"vasm failed for {src}:\n{r.stdout}{r.stderr}")
    return out.read_bytes()


def relocations(a: bytes, b: bytes, delta: int) -> list[int]:
    if len(a) != len(b):
        raise SystemExit("relocation: the two assemblies differ in size")
    rel = []
    i = 0
    n = len(a)
    while i < n:
        if a[i] == b[i]:
            i += 1
            continue
        s = i & ~1
        if s + 4 > n or (be32(b, s) - be32(a, s)) & 0xFFFFFFFF != delta:
            raise SystemExit(f"relocation: unexpected difference at offset ${s:X} "
                             "(a 16-bit absolute address of a label?)")
        rel.append(s)
        i = s + 4
    return rel


def build(out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    inc = (SRC, ROOT / "src" / "hal")
    boot = vasm(SRC / "boot.s", out / "boot.bin")
    if len(boot) != 1024:
        raise SystemExit("boot.s must assemble to 1024 bytes")
    a = vasm(SRC / "hwtest.s", out / "hw_org0.bin", {"HW_ORG": 0}, inc)
    b = vasm(SRC / "hwtest.s", out / "hw_orgx.bin", {"HW_ORG": RELOC_DELTA}, inc)
    rel = relocations(a, b, RELOC_DELTA)
    srcs = sorted(SRC.glob("*.s")) + [ROOT / "src" / "hal" / "cpu.s"]
    h = hashlib.sha1()
    for p in srcs:
        h.update(p.read_bytes())
    build_id = int(h.hexdigest()[:6], 16) % 1000000
    prog = bytearray(a)
    if prog[4:8] != b"MUGH":
        raise SystemExit("hwtest.s header magic missing")
    while len(prog) % 4:
        prog.append(0)
    put32(prog, 8, len(prog))                # relocation table offset
    put32(prog, 12, RES_HDR)
    put32(prog, 16, RES_DATA)
    put32(prog, 20, build_id)
    hdr_tmpl = file_blocks("RESULTS.TXT", RES_PLACEHOLDER.encode(), RES_HDR, RES_DATA)[0][1]
    prog[24:24 + 512] = hdr_tmpl
    prog += struct.pack(">I", len(rel)) + b"".join(struct.pack(">I", r) for r in rel)
    files = [("RESULTS.TXT", RES_PLACEHOLDER.encode(), RES_HDR, RES_DATA)]
    readme = README.encode()
    nrd = (len(readme) + 487) // 488
    files.append(("README.TXT", readme, README_HDR, nrd))
    disk = make_disk(boot, bytes(prog), files)
    adf = out / "hwtest.adf"
    adf.write_bytes(disk)
    (out / "hwtest_payload.bin").write_bytes(prog)
    chk = read_ofs(disk)
    assert chk["RESULTS.TXT"] == RES_PLACEHOLDER.encode() and chk["README.TXT"] == readme
    adf_path = adf.resolve()
    if adf_path.is_relative_to(ROOT):
        adf_path = adf_path.relative_to(ROOT)
    man = {"adf": str(adf_path), "sha1": hashlib.sha1(disk).hexdigest(), "build": build_id,
           "program_bytes": len(a), "relocations": len(rel), "payload_bytes": len(prog),
           "results_header_block": RES_HDR, "results_data_blocks": RES_DATA,
           "files": {k: len(v) for k, v in chk.items()}}
    (out / "hwtest.manifest.json").write_text(json.dumps(man, indent=1) + "\n")
    return man


# ------------------------------------------------------------------------------- report parser
def parse_report(text: str) -> dict:
    """Turn the report text into a dict (same format from the emulator, a RESULTS.TXT file or
    lines typed in from a photograph)."""
    r: dict = {"sys": {}, "mem": [], "blt": {}, "cpu": {}, "blr": {}, "cac": [], "pau": [],
               "cpc": {}, "bst": {}, "end": {}}
    for line in text.splitlines():
        t = line.split()
        if not t:
            continue
        tag = t[0]
        if tag == "SYS":
            kv = t[1:]
            for k, v in zip(kv[0::2], kv[1::2]):
                r["sys"][k] = v
            if "rom" in kv:
                i = kv.index("rom")
                if i + 2 < len(kv):
                    r["sys"]["rom_size"] = kv[i + 2]
        elif tag == "MEM" and len(t) > 2 and t[1] != "test":
            r["mem"].append(" ".join(t[1:]))
        elif tag == "MEM":
            r["sys"]["test_blocks"] = " ".join(t[3:])
        elif tag == "CPC" and len(t) > 2:
            kv = t[2:]
            r["cpc"][t[1]] = dict(zip(kv[0::2], kv[1::2]))
        elif tag == "DSP":
            r["sys"]["display"] = " ".join(t[1:])
        elif tag == "BLT" and len(t) == 6 and t[1] != "mode":
            r["blt"][t[1]] = {"K": int(t[2]), "cckw_stop": float(t[3]), "cckw_spin": float(t[4]),
                              "spin_over_stop": float(t[5])}
        elif tag == "CPU" and len(t) == 9 and t[1] != "reg":
            key = f"{t[1]}/{t[2]}"
            r["cpu"][key] = {"N": int(t[3]), "cck_unit": int(t[4]),
                             "ABCD": _f(t[5]), "ACD": _f(t[6]), "AD": _f(t[7]), "D": _f(t[8])}
        elif tag == "BLR" and len(t) == 7:
            r["blr"][f"{t[1]}/{t[2]}"] = {"ABCD": _f(t[3]), "ACD": _f(t[4]), "AD": _f(t[5]),
                                          "D": _f(t[6])}
        elif tag == "CAC" and len(t) == 6 and t[1] != "reg":
            r["cac"].append({"reg": t[1], "wl": t[2], "cfg": t[3], "cck_unit": int(t[4]),
                             "time_ratio": float(t[5])})
        elif tag == "PAU" and len(t) == 8 and t[1] != "how":
            r["pau"].append({"how": t[1], "mode": t[2], "trials": int(t[3]), "pass": int(t[4]),
                             "fail": int(t[5]), "hits": int(t[6]), "leaks": int(t[7])})
        elif tag == "BST":
            kv = t[1:]
            r["bst"] = dict(zip(kv[0::2], kv[1::2]))
        elif tag == "END":
            kv = t[1:]
            r["end"] = dict(zip(kv[0::2], kv[1::2]))
    return r


def _f(s: str):
    try:
        return float(s)
    except ValueError:
        return None


# ------------------------------------------------------------------------------- emulator run
def find_report(ram: bytes) -> tuple[str, str] | None:
    i = ram.find(b"HWTR")
    while i >= 0:
        n = be32(ram, i + 4)
        st = ram[i + 8:i + 12]
        if st in (b"RUN ", b"DONE") and n < 65536:
            return st.decode(), ram[i + 16:i + 16 + n].decode("latin-1")
        i = ram.find(b"HWTR", i + 4)
    return None


def emu_one(model: str, adf: Path, outdir: Path, max_seconds: float, write: bool) -> dict:
    """Runs in its own process (one libretro core per process)."""
    from emu import Emu, _quiet_fds, _finish  # noqa: E402
    outdir.mkdir(parents=True, exist_ok=True)
    log = outdir / f"{model}.core.log"
    out_fd = _quiet_fds(log)
    t0 = time.time()
    res: dict = {"model": model}
    try:
        opts = {}
        disk = adf
        if write:
            disk = outdir / f"{model}_written.adf"
            disk.write_bytes(adf.read_bytes())
            opts["puae_floppy_write_protection"] = "disabled"
        emu = Emu(model, [disk], opts)
        press = {"until": -1}

        def inp(frame, port, device, index, ident):
            if frame < press["until"]:
                if device == 1 and ident == 0:      # RETRO_DEVICE_JOYPAD, B = fire
                    return 1
                if device == 2 and ident == 2:      # RETRO_DEVICE_MOUSE, left
                    return 1
            return 0
        emu.input_fn = inp
        fps = emu.fps
        limit = int(max_seconds * fps)
        done_at = None
        while emu.frames_run < limit:
            emu.run(50)
            rep = find_report(emu.chip_ram())
            if rep and rep[0] == "DONE":
                done_at = emu.frames_run
                break
        res["done_frame"] = done_at
        rep = find_report(emu.chip_ram())
        res["state"] = rep[0] if rep else None
        text = rep[1] if rep else ""
        res["text"] = text
        shots = []
        if done_at is not None:
            emu.run(int(8 * fps))                   # saving the file, then the first page
            lines = text.count("\n")
            pages = (lines + 29) // 30
            aga = "chips AGA" in text
            for p in range(pages):
                png = outdir / f"{model}_p{p + 1}.png"
                emu.save_png(png)
                shots.append(str(png))
                press["until"] = emu.frames_run + 6
                if p < pages - 1 or not aga:
                    emu.run(int(3 * fps))
            if aga:                                 # the last press started the scroll test
                res["scroll"] = scroll_capture(emu, model, outdir, shots)
        res["shots"] = shots
        res["frames"] = emu.frames_run
        res["wall_s"] = round(time.time() - t0, 1)
        res["emulated_s"] = round(emu.frames_run / fps, 1)
        if write and done_at is not None:
            emu.run(int(2 * fps))
            try:
                files = read_ofs(disk.read_bytes())
                res["written_results"] = files.get("RESULTS.TXT", b"").decode("latin-1")
            except Exception as e:  # noqa: BLE001
                res["written_results_error"] = repr(e)
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        res["error"] = repr(e)
    (outdir / f"{model}.json").write_text(json.dumps(res, indent=1) + "\n")
    (outdir / f"{model}.txt").write_text(res.get("text", ""))
    _finish(out_fd, {"model": model, "state": res.get("state"), "wall_s": res.get("wall_s")}, 0)
    return res


def scroll_capture(emu, model: str, outdir: Path, shots: list) -> dict:
    """Check the AGA scroll test densely: one screenshot every 10 frames from the press that
    starts it until all 16 coarse steps were seen (a step lasts 75 frames plus the redraw).
    Every shot is checked with scroll_check; the coarse step a shot shows is told apart by
    the "coarse NN" digits (text row 5, columns 35-36). The first shot of each new step is kept
    as MODEL_scrollNN.png (NN = order of appearance = coarse position, since the test starts
    at coarse 0); failing shots are kept as MODEL_scrollfail_III.png."""
    import numpy as np
    from PIL import Image
    tmp = outdir / f"{model}_scrolltmp.png"
    keys: list[bytes] = []
    order: list[int] = []                           # step index of each step change
    n = ok = 0
    started = False
    first_error = None
    prev = None
    for i in range(200):                            # 2,000 frames: 16 steps need ~1,300
        emu.run(10)
        emu.save_png(tmp)
        c = scroll_check(tmp)
        if not c["ok"] and not started:
            if i < 30:
                continue                            # the result page is still on screen
            first_error = first_error or "scroll test not seen: " + c["error"]
            break
        started = True
        n += 1
        if not c["ok"]:
            first_error = first_error or c["error"]
            Image.open(tmp).save(outdir / f"{model}_scrollfail_{i:03d}.png")
            continue
        ok += 1
        im = np.asarray(Image.open(tmp).convert("L"))
        y0, x0 = c["first_line"] - 50, c["window_x"]  # bitmap line 0, window pixel 0
        key = (im[y0 + 40:y0 + 48, x0 + 35 * 8:x0 + 37 * 8] > 128).tobytes()
        if key != prev:
            if key not in keys:
                keys.append(key)
                png = outdir / f"{model}_scroll{len(keys) - 1:02d}.png"
                Image.open(tmp).save(png)
                shots.append(str(png))
            order.append(keys.index(key))
            prev = key
        if len(keys) == 16:
            break
    tmp.unlink(missing_ok=True)
    in_order = order == list(range(len(order)))
    return {"shots": n, "pass": ok, "coarse_steps_seen": len(keys), "steps_in_order": in_order,
            "first_error": first_error}


def cmd_run(a) -> int:
    out = Path(a.out)
    man = build(out)
    adf = Path(man["adf"])
    emu_dir = out / "emu"
    emu_dir.mkdir(parents=True, exist_ok=True)

    def one(model):
        cmd = [str(PY), __file__, "_emu", model, str(adf), str(emu_dir), "--seconds",
               str(a.seconds)] + (["--write"] if a.write else [])
        r = subprocess.run(cmd, capture_output=True, text=True)
        return model, r.returncode, r.stdout.strip()[-400:], r.stderr.strip()[-400:]
    with cf.ThreadPoolExecutor(max_workers=a.jobs) as ex:
        for model, rc, so, se in ex.map(one, a.models):
            print(f"{model}: rc={rc} {so} {se}")
    return 0


# ------------------------------------------------------------------------------- tables
WL = ["loop", "strt", "data", "mix"]
BM = ["ABCD", "ACD", "AD", "D"]


def load_runs(out: Path, models) -> dict:
    runs = {}
    for m in models:
        p = out / "emu" / f"{m}.json"
        if p.exists():
            j = json.loads(p.read_text())
            j["parsed"] = parse_report(j.get("text", ""))
            runs[m] = j
    return runs


def fmt(v, nd=3):
    return "-" if v is None else f"{v:.{nd}f}"


def tables(runs: dict) -> str:
    lines = []
    lines.append("| Model | CPU | Chips | Kick | RAM regions | Pause/resume pass/fail |")
    lines.append("|---|---|---|---|---|---|")
    for m, j in runs.items():
        r = j["parsed"]
        s = r["sys"]
        pf = (sum(p["pass"] for p in r["pau"]), sum(p["fail"] for p in r["pau"]))
        regs = sorted({k.split("/")[0] for k in r["cpu"]})
        lines.append(f"| {m} | {s.get('cpu', '?')} | {s.get('chips', '?')} | "
                     f"{s.get('kick', '?')} | {', '.join(regs)} | {pf[0]}/{pf[1]} |")
    lines.append("")
    lines.append("Blitter alone, CCK per word (CPU in STOP / CPU spinning on a chip-RAM flag):")
    lines.append("")
    lines.append("| Model | " + " | ".join(BM) + " |")
    lines.append("|---|" + "---|" * len(BM))
    for m, j in runs.items():
        b = j["parsed"]["blt"]
        lines.append(f"| {m} | " + " | ".join(
            f"{b[k]['cckw_stop']:.2f} / {b[k]['cckw_spin']:.2f}" if k in b else "-" for k in BM) + " |")
    lines.append("")
    lines.append("CPU speed while the blitter runs, as a fraction of its speed alone "
                 "(ABCD / ACD / AD / D):")
    lines.append("")
    lines.append("| Model | Region | " + " | ".join(WL) + " |")
    lines.append("|---|---|" + "---|" * len(WL))
    for m, j in runs.items():
        c = j["parsed"]["cpu"]
        for reg in ("chip", "slow", "fast"):
            if not any(k.startswith(reg + "/") for k in c):
                continue
            cells = []
            for w in WL:
                e = c.get(f"{reg}/{w}")
                cells.append(" / ".join(fmt(e[k], 2) for k in BM) if e else "-")
            lines.append(f"| {m} | {reg} | " + " | ".join(cells) + " |")
    lines.append("")
    lines.append("Blitter speed while the CPU runs that workload, as a fraction of the blitter "
                 "alone (ABCD / ACD / AD / D):")
    lines.append("")
    lines.append("| Model | Region | " + " | ".join(WL) + " |")
    lines.append("|---|---|" + "---|" * len(WL))
    for m, j in runs.items():
        c = j["parsed"]["blr"]
        for reg in ("chip", "slow", "fast"):
            if not any(k.startswith(reg + "/") for k in c):
                continue
            cells = []
            for w in WL:
                e = c.get(f"{reg}/{w}")
                cells.append(" / ".join(fmt(e[k], 2) for k in BM) if e else "-")
            lines.append(f"| {m} | {reg} | " + " | ".join(cells) + " |")
    lines.append("")
    if any(j["parsed"]["cac"] for j in runs.values()):
        lines.append("Cache variants: workload time with that configuration / time with the "
                     "default caches (cck/unit in brackets):")
        lines.append("")
        lines.append("| Model | Region/workload | nocache | noss (68060) |")
        lines.append("|---|---|---|---|")
        for m, j in runs.items():
            byk: dict = {}
            for c in j["parsed"]["cac"]:
                byk.setdefault(f"{c['reg']}/{c['wl']}", {})[c["cfg"]] = c
            for k, v in byk.items():
                cells = [f"{v[c]['time_ratio']:.3f} ({v[c]['cck_unit']})" if c in v else "-"
                         for c in ("nocache", "noss")]
                lines.append(f"| {m} | {k} | " + " | ".join(cells) + " |")
        lines.append("")
    lines.append("Workload time per unit alone, colour clocks (CCK):")
    lines.append("")
    lines.append("| Model | Region | " + " | ".join(WL) + " |")
    lines.append("|---|---|" + "---|" * len(WL))
    for m, j in runs.items():
        c = j["parsed"]["cpu"]
        for reg in ("chip", "slow", "fast"):
            if not any(k.startswith(reg + "/") for k in c):
                continue
            lines.append(f"| {m} | {reg} | " + " | ".join(
                str(c[f'{reg}/{w}']['cck_unit']) if f"{reg}/{w}" in c else "-" for w in WL) + " |")
    return "\n".join(lines) + "\n"


def cmd_table(a) -> int:
    runs = load_runs(Path(a.out), a.models)
    print(tables(runs), end="")
    return 0


def report_build(text: str) -> int | None:
    """Build id from the report's first line ("... HARDWARE TEST v1 build NNN ...")."""
    for line in text.splitlines()[:3]:
        t = line.split()
        if "build" in t and "TEST" in t:
            i = t.index("build")
            if i + 1 < len(t) and t[i + 1].isdigit():
                return int(t[i + 1])
    return None


def adf_build(adf: bytes) -> int | None:
    """Build id stored in the program header of a test-disk image (disk offset 1024)."""
    if len(adf) != ADF_SIZE or adf[1028:1032] != b"MUGH":
        return None
    return be32(adf, 1024 + 20)


BASELINE_GLOBS = ("build/*/emu", "build/*/*/emu", "build/*/*/*/emu", "build/*/*/*/*/emu")


def find_baseline(model: str, build_id: int | None, dirs: list[Path]):
    """First MODEL.json in dirs, then under build/, whose report has build_id (any build if
    build_id is None). Returns (json, dir, same_build) or None; with no same-build match, the
    first baseline of another build (same_build False)."""
    seen, other = set(), None
    cands = list(dirs) + [d for g in BASELINE_GLOBS for d in sorted(ROOT.glob(g))]
    for d in cands:
        p = (d / f"{model}.json").resolve()
        if p in seen or not p.exists():
            continue
        seen.add(p)
        try:
            j = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        if not j.get("text") or j.get("state") != "DONE":
            continue
        bid = report_build(j["text"])
        if build_id is None or bid == build_id:
            return j, p.parent, True
        if other is None:
            other = (j, p.parent, False)
    return other


def find_adf_of_build(build_id: int, file_data: bytes | None) -> bytes | None:
    """A test-disk image of build_id: the results file itself if it is one, else a built
    disk whose manifest names that build."""
    if file_data is not None and adf_build(file_data) == build_id:
        return file_data
    pats = ("build/hwtest/hwtest.manifest.json", "build/*/hwtest.manifest.json",
            "build/*/*/hwtest.manifest.json", "build/*/*/*/hwtest.manifest.json",
            "build/*/*/*/*/hwtest.manifest.json")
    for m in [p for g in pats for p in sorted(ROOT.glob(g))]:
        try:
            man = json.loads(m.read_text())
        except (OSError, ValueError):
            continue
        if man.get("build") != build_id:
            continue
        adf = m.parent / "hwtest.adf"
        if adf.exists():
            data = adf.read_bytes()
            if adf_build(data) == build_id:
                return data
    return None


def cmd_results(a) -> int:
    p = Path(a.file)
    data = p.read_bytes()
    is_adf = len(data) == ADF_SIZE
    if is_adf:
        files = read_ofs(data)
        text = files.get("RESULTS.TXT", b"").decode("latin-1")
    else:
        text = data.decode("latin-1")
    if text.strip() == RES_PLACEHOLDER.strip():
        print(f"{p}: RESULTS.TXT still holds the placeholder, so no run wrote to this image.\n"
              "  A write-protected disk keeps it; FS-UAE keeps floppy writes in its overlay\n"
              "  unless writable_floppy_images = 1 (docs/hwtest.md 3.6).", file=sys.stderr)
        return 1
    r = parse_report(text)
    print(text, end="" if text.endswith("\n") else "\n")
    if r["cpc"].get("mmutest", {}).get("result") == "pending":
        print("\nnote: 'CPC mmutest result pending': the 68060 MMU test did not finish (the "
              "machine hung or was switched off during it); every other line is complete.",
              file=sys.stderr)
    if a.ref:
        bid = report_build(text)
        dirs = ([Path(a.baseline)] if a.baseline else []) + [Path(a.out) / "emu"]
        found = find_baseline(a.ref, bid, dirs)
        if (found is None or not found[2]) and bid is not None and not a.no_run:
            adf = find_adf_of_build(bid, data if is_adf else None)
            if adf is not None:
                bdir = Path(a.out) / f"baseline-{bid}"
                bdir.mkdir(parents=True, exist_ok=True)
                (bdir / "hwtest.adf").write_bytes(adf)
                print(f"\n(no emulated {a.ref} baseline of build {bid} yet: running it headless "
                      f"into {bdir / 'emu'}, about 1 minute)", file=sys.stderr)
                cmd = [str(PY), __file__, "_emu", a.ref, str(bdir / "hwtest.adf"),
                       str(bdir / "emu"), "--seconds", "400"]
                subprocess.run(cmd, capture_output=True, text=True)
                found = find_baseline(a.ref, bid, [bdir / "emu"])
        if found is None:
            print(f"\nno emulated baseline for {a.ref}: run 'hwtest.py run --models {a.ref}' "
                  "(or pass --baseline DIR)", file=sys.stderr)
            return 1
        j, bdir, same = found
        if not same:
            print(f"\nwarning: no baseline of build {bid}; comparing with build "
                  f"{report_build(j['text'])} in {bdir}. A rebuild moves the emulated figures "
                  "by up to about 1 % (docs/hwtest.md 5).", file=sys.stderr)
        ref = parse_report(j["text"])
        shown = bdir.relative_to(ROOT) if bdir.is_relative_to(ROOT) else bdir
        print(f"\n-- compared with emulated {a.ref} (real / emulated), baseline {shown} --")
        rs, fs = r["sys"], ref["sys"]
        print("SYS " + "  ".join(f"{k} {rs.get(k, '?')}/{fs.get(k, '?')}"
                                 for k in ("cpu", "fpu", "mmu", "chips", "kick", "lines")))
        rm = r["cpc"].get("mmutest", {}).get("result", "?")
        fm = ref["cpc"].get("mmutest", {}).get("result", "?")
        print(f"CPC mmutest {rm}/{fm}")
        for k, e in r["cpu"].items():
            f = ref["cpu"].get(k)
            if f:
                print(f"CPU {k:10s} " + "  ".join(
                    f"{m} {fmt(e[m])}/{fmt(f[m])}" for m in BM))
        for k, e in r["blr"].items():
            f = ref["blr"].get(k)
            if f:
                print(f"BLR {k:10s} " + "  ".join(
                    f"{m} {fmt(e[m])}/{fmt(f[m])}" for m in BM))
        for k, e in r["blt"].items():
            f = ref["blt"].get(k)
            if f:
                print(f"BLT {k:5s} stop {e['cckw_stop']:.2f}/{f['cckw_stop']:.2f}  "
                      f"spin {e['cckw_spin']:.2f}/{f['cckw_spin']:.2f}")
        refcac = {(c["reg"], c["wl"], c["cfg"]): c for c in ref["cac"]}
        for c in r["cac"]:
            f = refcac.get((c["reg"], c["wl"], c["cfg"]))
            if f:
                print(f"CAC {c['reg']}/{c['wl']} {c['cfg']:8s} ratio "
                      f"{c['time_ratio']:.2f}/{f['time_ratio']:.2f}")
        if r["bst"] or ref["bst"]:
            print("BST " + "  ".join(f"{k} {r['bst'].get(k, '?')}/{v}" for k, v in ref["bst"].items()))
    return 0


# ------------------------------------------------------------------------------- scroll check
SC_BARS = (12, 108, 204, 300)


def scroll_check(png) -> dict:
    """Check an emulator screenshot of the AGA scroll test (one output pixel per lores pixel and
    line): 192 band lines in 64 bands of 3; in every line exactly the four 4-px white bars at
    window x 12, 108, 204, 300; red 4-px bars touching the left bar (bands 0-31) or the right
    bar (bands 32-63, the first line of band 32 has none); every other window pixel in the
    band's colour, both colours alternating band by band."""
    import numpy as np
    from PIL import Image
    im = np.asarray(Image.open(png).convert("RGB")).astype(int)
    h, w, _ = im.shape
    white = (im > 200).all(-1)
    red = (im[..., 0] > 200) & (im[..., 1] < 80) & (im[..., 2] < 80)
    black = (im < 30).all(-1)
    other = ~(white | red | black)
    rows = [y for y in range(h) if other[y].sum() > 250]
    res = {"ok": False, "png": str(png)}
    if len(rows) != 192 or rows[-1] - rows[0] != 191:
        res["error"] = f"expected 192 contiguous band lines, found {len(rows)}"
        return res
    y0 = rows[0]
    xs = np.nonzero(white[y0])[0]
    if len(xs) != 16:
        res["error"] = f"line 0: {len(xs)} white pixels, expected 16"
        return res
    x0 = int(xs[0]) - SC_BARS[0]
    want_w = {x0 + b + i for b in SC_BARS for i in range(4)}
    prev_col = None
    for k, y in enumerate(rows):
        band = k // 3
        wx = set(np.nonzero(white[y])[0].tolist())
        if wx != want_w:
            res["error"] = f"band {band} line {k}: white bars at {sorted(wx)[:8]}..."
            return res
        rx = set(np.nonzero(red[y])[0].tolist())
        if band < 32:
            want_r = {x0 + SC_BARS[0] + i for i in list(range(-4, 0)) + list(range(4, 8))}
        elif k == 96:
            want_r = set()
        else:
            want_r = {x0 + SC_BARS[3] + i for i in list(range(-4, 0)) + list(range(4, 8))}
        if rx != want_r:
            res["error"] = f"band {band} line {k}: red at {sorted(rx)}, expected {sorted(want_r)}"
            return res
        win = im[y, x0:x0 + 320]
        mask = ~(white[y, x0:x0 + 320] | red[y, x0:x0 + 320])
        cols = {tuple(c) for c in win[mask].tolist()}
        if len(cols) != 1:
            res["error"] = f"band {band} line {k}: {len(cols)} background colours"
            return res
        col = cols.pop()
        if k % 3 and col != prev_col:
            res["error"] = f"band {band} line {k}: colour changes inside the band"
            return res
        if k % 3 == 0 and k and col == prev_col:
            res["error"] = f"band {band}: same colour as the band above"
            return res
        prev_col = col
        if other[y, :x0].any() or other[y, x0 + 320:].any():
            res["error"] = f"band {band} line {k}: band colour outside the 320-px window"
            return res
    res.update(ok=True, window_x=x0, first_line=y0)
    return res


def cmd_scrollcheck(a) -> int:
    ok = True
    for p in a.png:
        r = scroll_check(p)
        ok &= r["ok"]
        print(json.dumps(r))
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--out", default=str(DEFAULT_OUT))
    r = sub.add_parser("run")
    r.add_argument("--out", default=str(DEFAULT_OUT))
    r.add_argument("--models", nargs="+", default=MODELS_DEFAULT)
    r.add_argument("--jobs", type=int, default=4)
    r.add_argument("--seconds", type=float, default=400.0, help="emulated time limit per model")
    r.add_argument("--write", action="store_true", help="writable disk copy; read RESULTS.TXT back")
    t = sub.add_parser("table")
    t.add_argument("--out", default=str(DEFAULT_OUT))
    t.add_argument("--models", nargs="+", default=MODELS_DEFAULT)
    s = sub.add_parser("results")
    s.add_argument("file")
    s.add_argument("--out", default=str(DEFAULT_OUT))
    s.add_argument("--ref", help="emulated model to compare with, e.g. a1200 or a500")
    s.add_argument("--baseline", help="directory of MODEL.json baselines to try first")
    s.add_argument("--no-run", action="store_true",
                   help="never run the emulator for a missing same-build baseline")
    e = sub.add_parser("_emu")
    e.add_argument("model")
    e.add_argument("adf")
    e.add_argument("outdir")
    e.add_argument("--seconds", type=float, default=400.0)
    e.add_argument("--write", action="store_true")
    c = sub.add_parser("scrollcheck")
    c.add_argument("png", nargs="+")
    a = ap.parse_args(argv)
    if a.cmd == "build":
        print(json.dumps(build(Path(a.out)), indent=1))
        return 0
    if a.cmd == "_emu":
        emu_one(a.model, Path(a.adf), Path(a.outdir), a.seconds, a.write)
        return 0
    return {"run": cmd_run, "table": cmd_table, "results": cmd_results,
            "scrollcheck": cmd_scrollcheck}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
