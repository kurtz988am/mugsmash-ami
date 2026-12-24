#!/usr/bin/env python3
"""The diagnostic records of a benchmark disk built with `bench.py build --diag` (src/bench/bench.s
bn_dgrec, bn_dgsave; docs/bench.md 9.6), read back and checked against the MAME reference.

  bench.py diag SRC [--capture-m1 C.vfr.gz] [--capture-duo1 C.vfr.gz] [--json OUT] [--show N]
                    [--plant RUN:REC:COL] [--no-compare]

SRC: a directory holding the RESULTnn.TXT files copied off the disk, one such file, or an .adf
(a Greaseweazle image or bench.py emu's disk.adf). Files starting with 'MBDG' are diagnostic
parts; the others (the results file) are ignored.

A record: the render's tag, the buffer on screen, the snapshot source, the bitmap x and line of
window pixel (0, 0), and per 16-pixel word column of the window (21 columns from word x >> 4, the
first and last masked to the window's pixels) the sum mod $10000 of its words over the 8 planes
and 240 lines. The compare computes the same sums from m2check's expected picture R(Vref)
(Renderer.render_mame of the MAME capture's state Vref = tag - 1 for a VERTB snapshot, else tag;
the rule of m2check.read_slot), placed at the recorded fine scroll, and reports the records that
differ: run, record, tag, Vref, buffer, columns (window pixels). --plant flips one bit of one
recorded sum first (control of the compare). Exit 0 only if every record compared and none differs.
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for _d in sorted((ROOT / "tools").iterdir()):
    if _d.is_dir() and str(_d) not in sys.path:
        sys.path.append(str(_d))

import numpy as np  # noqa: E402

HDR = struct.Struct(">4sHHHHIHHIHHHH")      # 32 bytes: 'MBDG', version, run, part, parts, build, scen, mode,
                                            # records of the run, first record, records here, record bytes, K
REC = struct.Struct(">IBBHH21H")            # 52 bytes: tag, buffer, source, x, line, 21 column sums
NCOL = 21
SCEN = {0: "m1_stage1", 1: "duo1_stage1"}
CAPS = {"m1_stage1": ["build/accept/i4s3fast/ref/m1_stage1/capture/capture.vfr.gz",
                      "build/accept/f1fix/ref/m1_stage1/capture/capture.vfr.gz"],
        "duo1_stage1": ["build/accept/f1fix/ref/duo1_stage1/capture/capture.vfr.gz",
                        "build/accept/fx/ref/duo1_stage1/capture/capture.vfr.gz"]}


def files_of(src: Path) -> list[tuple[str, bytes]]:
    if src.is_dir():
        return [(p.name, p.read_bytes()) for p in sorted(src.iterdir())
                if p.is_file() and p.name.upper().startswith("RESULT") and p.name.upper().endswith(".TXT")]
    data = src.read_bytes()
    if src.suffix.lower() == ".adf" and len(data) == 901120:
        import ffs
        v = ffs.Volume(data)
        return [(f["path"], v.read(f["path"])) for f in v.check()["files"]
                if f["path"].upper().startswith("RESULT") and f["path"].upper().endswith(".TXT")]
    return [(src.name, data)]


def colsums(val: np.ndarray, fine: int) -> np.ndarray:
    """The 21 column sums of bench.s bn_dgrec for a window picture val[240, 320] (bank * 16 + pen =
    the 8-plane pixel) at fine scroll `fine`: column k = bitmap word (x >> 4) + k."""
    h = val.shape[0]
    a = np.zeros((h, 16 * NCOL), np.int64)
    a[:, fine:fine + val.shape[1]] = val
    a = a.reshape(h, NCOL, 16)
    w = (1 << (15 - np.arange(16))).astype(np.int64)
    tot = np.zeros(NCOL, np.int64)
    for p in range(8):
        tot += (((a >> p) & 1) * w).sum(axis=(0, 2))
    return tot & 0xFFFF


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src")
    ap.add_argument("--capture-m1")
    ap.add_argument("--capture-duo1")
    ap.add_argument("--json", help="write the full report here")
    ap.add_argument("--show", type=int, default=12, help="differing records listed (default 12)")
    ap.add_argument("--plant", help="RUN:REC:COL - flip bit 0 of that recorded sum before the compare")
    ap.add_argument("--no-compare", action="store_true")
    a = ap.parse_args(argv)
    src = Path(a.src)
    raw: dict = {}
    for name, b in files_of(src):
        if b[:4] != b"MBDG" or len(b) < HDR.size:
            continue
        (_, ver, run, part, parts, build, scen, mode, total, first, n, rsz, k) = HDR.unpack_from(b, 0)
        r = raw.setdefault((build, run), {"build": build, "run": run + 1, "scenario": SCEN.get(scen, scen),
                                          "mode": mode, "records_announced": total, "parts_announced": parts,
                                          "every": k, "files": [], "parts": {}, "problems": []})
        if ver != 1 or rsz != REC.size or len(b) < HDR.size + n * rsz:
            r["problems"].append(f"{name}: version {ver}, record bytes {rsz}, {len(b)} bytes for {n} records")
            continue
        if part in r["parts"]:
            r["problems"].append(f"{name}: part {part} again (ignored)")
            continue
        recs = []
        for i in range(n):
            t = REC.unpack_from(b, HDR.size + i * rsz)
            recs.append({"rec": first + i, "tag": t[0], "buf": t[1], "src": t[2] & 15, "late": t[2] >> 4, "x": t[3], "y": t[4],
                         "sums": list(t[5:])})
        r["parts"][part] = recs
        r["files"].append(name)
    if not raw:
        print(json.dumps({"error": f"no diagnostic parts ('MBDG') in {src}"}))
        return 2
    plant = tuple(int(x) for x in a.plant.split(":")) if a.plant else None
    ok = True
    report = {"src": str(src), "runs": []}
    import m2check as MC
    A = MC.api() if not a.no_compare else None
    R = MC.Renderer() if not a.no_compare else None
    caps = {"m1_stage1": a.capture_m1, "duo1_stage1": a.capture_duo1}
    for key in sorted(raw):
        r = raw[key]
        recs = [x for p in sorted(r["parts"]) for x in r["parts"][p]]
        parts = r.pop("parts")
        r["parts_read"] = len(parts)
        r["records"] = len(recs)
        if len(parts) != r["parts_announced"] or len(recs) != r["records_announced"]:
            r["problems"].append(f"{len(parts)} of {r['parts_announced']} parts, {len(recs)} of "
                                 f"{r['records_announced']} records")
        if [x["rec"] for x in recs] != list(range(len(recs))):
            r["problems"].append("record numbers not consecutive from 0")
        if recs:
            r["tags"] = [recs[0]["tag"], recs[-1]["tag"]]
            r["buffers"] = sorted({x["buf"] for x in recs})
            r["x_range"] = [min(x["x"] for x in recs), max(x["x"] for x in recs)]
            r["line_range"] = [min(x["y"] for x in recs), max(x["y"] for x in recs)]
        if plant and plant[0] == r["run"] and plant[1] < len(recs):
            recs[plant[1]]["sums"][plant[2]] ^= 1
            r["planted"] = {"rec": plant[1], "col": plant[2]}
        if r["problems"]:
            ok = False
        if a.no_compare:
            report["runs"].append(r)
            continue
        cap = caps.get(r["scenario"]) or next((c for c in CAPS.get(r["scenario"], []) if (ROOT / c).exists()), None)
        if cap is None:
            r["problems"].append("no capture for the scenario")
            ok = False
            report["runs"].append(r)
            continue
        cap = Path(cap) if Path(cap).is_absolute() else ROOT / cap
        r["capture"] = str(cap.relative_to(ROOT)) if cap.is_relative_to(ROOT) else str(cap)
        for x in recs:
            x["vref"] = x["tag"] - (1 if x["src"] == A["SNS_VERTB"] else 0)
        ref = MC.CaptureRef(cap, {x["vref"] for x in recs})
        bad, noref, first_buf = [], 0, {}
        for x in recs:
            st = ref.r_state(x["vref"])
            if st is None:
                noref += 1
                continue
            want = colsums(R.render_mame(st)["val"], x["x"] & 15)
            got = np.array(x["sums"], np.int64)
            cols = [int(c) for c in np.nonzero(want != got)[0]]
            if cols:
                fine = x["x"] & 15
                d = {k: x[k] for k in ("rec", "tag", "vref", "buf", "x", "y")} | {
                    "cols": cols, "window_px": [[16 * c - fine, 16 * c + 15 - fine] for c in cols],
                    "got": [int(got[c]) for c in cols], "want": [int(want[c]) for c in cols]}
                bad.append(d)
                first_buf.setdefault(x["buf"], d)
        r["compared"] = len(recs) - noref
        r["no_reference"] = noref
        r["differing"] = len(bad)
        r["first_per_buffer"] = {("A" if b == 0 else "B" if b == 1 else str(b)): d for b, d in first_buf.items()}
        r["differing_list"] = bad
        if bad or noref:
            ok = False
        report["runs"].append(r)
    report["ok"] = ok
    if a.json:
        Path(a.json).write_text(json.dumps(report, indent=1) + "\n")
    short = {"ok": ok, "runs": [{k: (v[:a.show] if k == "differing_list" else v) for k, v in r.items()}
                                for r in report["runs"]]}
    print(json.dumps(short, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
