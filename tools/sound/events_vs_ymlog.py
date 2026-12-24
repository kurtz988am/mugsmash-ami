#!/usr/bin/env python3
"""Check songc's events (build/m5/events/cmd_XX.json) against MAME's YM2151 log (build/sound/ym_XX.log).

  tools/.venv/bin/python tools/sound/events_vs_ymlog.py [cmd_hex ...] [--all] [--json out.json] [-v]

Log tick = number of reg $14 writes (one per timer-B IRQ) after the trigger. A log key-on matches a model
note when: same channel, tick within 1 (after the best global offset), KC/KF equal, voice image equal
(regs $20, $40-$FF of the channel without TL, built from build/sound/patches.json). Key-offs: matched notes
whose next key-off on that channel lies within 1 tick of the model's. Misses are counted by cause.
"""
from __future__ import annotations

import argparse
import bisect
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "analysis"))
sys.path.insert(0, str(ROOT / "tools" / "assets"))
import sound_ymlog as yl  # noqa: E402

NOTE_CODE = [0, 1, 2, 4, 5, 6, 8, 9, 10, 12, 13, 14]
IMG_BASES = (0x40, 0x80, 0xA0, 0xC0, 0xE0)
IMG_FIELDS = ("dt1_mul", "ks_ar", "ame_d1r", "dt2_d2r", "d1l_rr")


def kc_of(note: int) -> int:
    return ((note // 12) << 4 | NOTE_CODE[note % 12]) & 0x7F


def patch_images() -> list[tuple]:
    pj = json.loads((ROOT / "build" / "sound" / "patches.json").read_text())
    out = []
    for k in sorted(pj, key=lambda k: int(k, 16)):
        p = pj[k]
        img = [p["fb"] << 3 | p["con"]]
        for f in IMG_FIELDS:
            img += [p["ops"][s][f] for s in range(4)]
        out.append(tuple(img))
    return out


def log_events(cmd: str):
    """key-ons [(tick, ch, kc, kf, image)] and key-offs {ch: [ticks]} after the trigger."""
    trig, rows = yl.load_log(ROOT / "build" / "sound" / f"ym_{cmd}.log")
    regs, tick, ons, offs = [0] * 256, -1, [], {}
    for t, r, v in rows:
        regs[r] = v
        if t < trig:
            continue
        if r == 0x14:
            tick += 1
        elif r == 0x08:
            ch = v & 7
            if v & 0x78:
                img = (regs[0x20 + ch] & 0x3F,) + tuple(regs[b + 8 * s + ch] for b in IMG_BASES for s in range(4))
                ons.append((tick, ch, regs[0x28 + ch] & 0x7F, regs[0x30 + ch] >> 2, img))
            else:
                offs.setdefault(ch, []).append(tick)
    return ons, offs, tick


def compare(cmd: str, imgs: list[tuple], verbose: bool = False) -> dict:
    s = json.loads((ROOT / "build" / "m5" / "events" / f"cmd_{cmd}.json").read_text())
    ons, offs, last_tick = log_events(cmd)
    notes = [n for n in s["notes"] if n["on"] <= last_tick]
    by_ch: dict[int, list] = {}
    for n in notes:
        by_ch.setdefault(n["ch"], []).append(n)

    def near(t, ch, tol=1):
        return [n for n in by_ch.get(ch, []) if abs(n["on"] - t) <= tol]

    off = Counter()
    for t, ch, *_ in ons:
        for d in range(-1, 6):
            if any(n["on"] + d == t for n in by_ch.get(ch, [])):
                off[d] += 1
    d0 = off.most_common(1)[0][0] if off else 0
    cause, matched, used, offhit, offmiss, bad = Counter(), 0, set(), 0, Counter(), []
    for t, ch, kc, kf, img in ons:
        cand = near(t - d0, ch)
        if not cand:
            cause["time/channel"] += 1; bad.append(("time", t, ch)); continue
        ok = [n for n in cand if n["kc"] == kc and kf == n["kf"]]
        if not ok:
            cause["pitch"] += 1; bad.append(("pitch", t, ch, kc, kf, [(n["kc"], n["kf"]) for n in cand])); continue
        ok2 = [n for n in ok if 0 <= n["patch"] < len(imgs) and imgs[n["patch"]] == img]
        if not ok2:
            cause["patch image"] += 1; bad.append(("patch", t, ch)); continue
        n = min(ok2, key=lambda n: abs(n["on"] + d0 - t))
        matched += 1
        used.add(id(n))
        lo = offs.get(ch, [])
        j = bisect.bisect_right(lo, t)
        log_off = lo[j] if j < len(lo) else None
        if n["off"] is None or log_off is None:
            offmiss["no off"] += 1
        elif abs(log_off - (n["off"] + d0)) <= 1:
            offhit += 1
        else:
            offmiss["off %+d" % max(-9, min(9, log_off - n["off"] - d0))] += 1
    extra = sum(1 for n in notes if id(n) not in used)
    r = {"cmd": cmd, "offset": d0, "log_keyons": len(ons), "matched": matched,
         "pct": round(100 * matched / max(1, len(ons)), 2), "miss": dict(cause), "model_unmatched": extra,
         "off_ok": offhit, "off_miss": dict(offmiss.most_common(8)), "log_ticks": last_tick}
    if verbose:
        r["bad_first"] = bad[:12]
    return r


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmds", nargs="*")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--json")
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    cmds = [c.lower() for c in a.cmds]
    if a.all:
        cmds = [p.stem[4:] for p in sorted((ROOT / "build" / "m5" / "events").glob("cmd_*.json"))]
    imgs = patch_images()
    res = [compare(c, imgs, a.v) for c in cmds]
    for r in res:
        if a.v:
            print(json.dumps(r))
        else:
            print(f"${r['cmd'].upper()} on {r['matched']}/{r['log_keyons']} {r['pct']}% miss {r['miss']} "
                  f"model-extra {r['model_unmatched']} off ok {r['off_ok']} {r['off_miss']}")
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
