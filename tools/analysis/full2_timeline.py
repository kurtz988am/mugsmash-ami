#!/usr/bin/env python3
"""Scene/stage timeline of the full2 recording (docs/analysis/full2-coverage.md).

Reads build/full2/timeline/{timeline.csv,inputs.csv,last.txt} written by
tools/mame/lua/full2_timeline.lua and writes:
  build/full2/segments.json   [{label, stage, d6, d5s, sc, f0, f1, secs}, ...] in frame order
                              plus continues (credit drops), P2 events, total frames
  build/full2/contact_<n>.png optional contact sheets of the timeline snapshots (--sheets)
and prints a Markdown table of the segments.

Segments: one per run of the scene code d6 (main()'s D6), split further at changes of the
scene index $1C0171 (sc) and at bonus phases (d5 = $50). Labels follow STAGE_NAMES below.
Events: credits used ($1C01A4 drops; Free Play starts at 99 and every start or continue takes
one), lives of P1/P2 ($1C1724/$1C1726, set from the Lives DIP when a credit is used), and
changes of the player mask $1C01A9.
Nothing ROM-derived is written outside build/.
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "build" / "full2"

# d6 scene code -> (stage number, short name). The game numbers its stages by the high nibble
# of d6: $1C0175 holds that number in the first area of each stage, and the route-map screen
# appears exactly when the nibble changes. Phase 0 called $21/$22 "stage 3"; under the game's
# numbering they are the second and third areas of stage 2. Names are descriptions of the
# snapshots, not game text.
STAGE_NAMES = {
    0x00: (0, "attract"), 0x01: (0, "title/select"),
    0x10: (1, "1 street"),
    0x20: (2, "2a factory"), 0x21: (2, "2b glass elevator (P0 3a)"), 0x22: (2, "2c hotel (P0 3b)"),
    0x30: (3, "3a tube elevator"), 0x31: (3, "3b tree-lined street"),
    0x40: (4, "4a harbour pier"), 0x41: (4, "4b ship deck"),
    0x50: (5, "5a downtown street"), 0x51: (5, "5b back alley"), 0x52: (5, "5c Chinatown street"),
    0x60: (6, "6a shop street"), 0x61: (6, "6b restaurant/warehouse"),
    0x70: (7, "7 final room (boss gauntlet)"), 0x100: (8, "ending"),
}


def name_of(d6: int, d5: int, sc: int) -> tuple[int, str]:
    st, nm = STAGE_NAMES.get(d6, (d6 >> 4, f"scene ${d6:02X} (sc {sc})"))
    if d5 == 0x50:
        nm = f"bonus after ${d6:02X}"
    return st, nm


def load(run: Path):
    rows = []
    with open(run / "timeline.csv") as fh:
        for r in csv.DictReader(fh):
            if r["event"] == "end":
                rows.append({"frame": int(r["frame"]), "end": True})
                continue
            rows.append({"frame": int(r["frame"]), "d6": int(r["d6"]), "d5": int(r["d5"]), "pl": int(r["pl"]),
                         "sc": int(r["sc"]), "ar": int(r["ar"]), "b175": int(r["b175"]), "b199": int(r["b199"]),
                         "w": [int(x) for x in r.get("w", "").split("/") if x != ""]})
    inputs = list(csv.DictReader(open(run / "inputs.csv"))) if (run / "inputs.csv").exists() else []
    last = int((run / "last.txt").read_text().strip()) if (run / "last.txt").exists() else rows[-1]["frame"]
    return rows, inputs, last


def segments(rows, last):
    """one segment per run of d6 (bonus phases d5 = $50 separate); sc/ar = most frequent values."""
    segs = []
    cur = None
    for r in rows:
        if r.get("end"):
            break
        key = (r["d6"], r["d5"] == 0x50)
        if cur is None or key != cur["key"]:
            if cur is not None:
                cur["f1"] = r["frame"] - 1
            st, nm = name_of(r["d6"], r["d5"], r["sc"])
            cur = {"key": key, "label": nm, "stage": st, "d6": r["d6"], "d5s": [], "f0": r["frame"],
                   "pl": set(), "scs": Counter(), "ars": Counter(), "_last": r["frame"], "_v": r}
            segs.append(cur)
        # weight the previous row's values by how long they lasted
        n = r["frame"] - cur["_last"]
        cur["scs"][cur["_v"]["sc"]] += n
        cur["ars"][cur["_v"]["ar"]] += n
        cur["_last"], cur["_v"] = r["frame"], r
        if r["d5"] not in cur["d5s"]:
            cur["d5s"].append(r["d5"])
        cur["pl"].add(r["pl"])
    if cur is not None:
        cur["f1"] = last
    for s in segs:
        n = s["f1"] + 1 - s["_last"]
        s["scs"][s["_v"]["sc"]] += n
        s["ars"][s["_v"]["ar"]] += n
        s["sc"] = s["scs"].most_common(1)[0][0]
        s["ar"] = s["ars"].most_common(1)[0][0]
        for k in ("key", "scs", "ars", "_last", "_v"):
            s.pop(k)
        s["pl"] = sorted(s["pl"])
        s["secs"] = round((s["f1"] - s["f0"] + 1) / 60, 1)
    return [s for s in segs if s["f1"] >= s["f0"]]


def events(rows):
    """credits used (start/continue), lives of P1/P2 and player-mask changes."""
    ev = []
    prev = None
    for r in rows:
        if r.get("end"):
            continue
        if prev is not None and len(r["w"]) >= 3 and len(prev["w"]) >= 3:
            if r["w"][0] < prev["w"][0]:
                ev.append({"frame": r["frame"], "what": "credit used", "credits": r["w"][0], "d6": r["d6"],
                           "lives": r["w"][1:3]})
            for i, who in ((1, "P1"), (2, "P2")):
                if r["w"][i] != prev["w"][i]:
                    ev.append({"frame": r["frame"], "what": f"{who} lives {prev['w'][i]}->{r['w'][i]}", "d6": r["d6"]})
        if prev is not None and r["pl"] != prev["pl"]:
            ev.append({"frame": r["frame"], "what": f"players {prev['pl']}->{r['pl']}", "d6": r["d6"]})
        prev = r
    return ev


def sheets(run: Path, n_per: int = 48):
    from PIL import Image
    fs = sorted((run / "snap").glob("s*.png"))
    for k in range(0, len(fs), n_per):
        part = fs[k:k + n_per]
        ims = [Image.open(f).convert("RGB").resize((160, 120)) for f in part]
        cols = 8
        sheet = Image.new("RGB", (cols * 160, ((len(ims) + cols - 1) // cols) * 132), (0, 0, 0))
        from PIL import ImageDraw
        d = ImageDraw.Draw(sheet)
        for i, (f, im) in enumerate(zip(part, ims)):
            x, y = (i % cols) * 160, (i // cols) * 132
            sheet.paste(im, (x, y))
            d.text((x + 2, y + 120), f.stem[1:], fill=(255, 255, 0))
        sheet.save(OUT / f"contact_{k // n_per:02d}.png")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", type=Path, default=OUT / "timeline")
    ap.add_argument("--sheets", action="store_true")
    a = ap.parse_args()
    rows, inputs, last = load(a.run)
    segs = segments(rows, last)
    ev = events(rows)
    res = {"last_frame": last, "segments": segs, "events": ev, "inputs": inputs}
    credits = [e for e in ev if e["what"] == "credit used"]
    res["credits_used"] = len(credits)
    print("| frames | s | d6 | d5 phases | sc | area | players | credits used | segment |")
    print("|---|---:|---|---|---:|---:|---|---:|---|")
    for s in segs:
        s["credits_used"] = sum(1 for e in credits if s["f0"] <= e["frame"] <= s["f1"])
        print(f"| {s['f0']}-{s['f1']} | {s['secs']} | ${s['d6']:02X} | {' '.join(f'${x:02X}' for x in s['d5s'])} | "
              f"{s['sc']} | {s['ar']} | {s['pl']} | {s['credits_used']} | {s['label']} |")
    (OUT / "segments.json").write_text(json.dumps(res, indent=1))
    print("\nevents:")
    for e in ev:
        print(" ", e)
    p2 = [r for r in inputs if r["port"] == "P2"]
    print("P2 input rows:", len(p2), p2[:5])
    print("last frame", last)
    if a.sheets:
        sheets(a.run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
