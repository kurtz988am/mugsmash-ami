#!/usr/bin/env python3
"""Sound-latch delivery and per-segment usage analysis (Mug Smashers).

Reads the logs written by tools/mame/lua/sound_log.lua (latch.tsv = 68000
writes to $140002, zlatch.tsv = Z80 reads of the latch at $A000 i.e. what the
driver's NMI handler really queued, oki.tsv = Z80 writes to the MSM6295) and
the command classification from sound_z80seq.py (build/sound/commands.json).

For each run it reports:
  * writes vs commands actually received by the Z80 (MAME's generic latch
    asserts NMI while data is pending; a second 68000 write before the Z80
    NMI read overwrites the first one -> the first command is lost)
  * which commands get lost, the 68000 PCs that write the latch, the largest
    number of writes in one video frame
  * music timeline and time spent in each song
  * OKI phrases started on the chip, overall and per segment
Segments for the primary recording (full1) are given by --segments
"name:first_frame,...", e.g. the default below (stage boundaries read from the
music commands and the snapshots of the replay).

  tools/.venv/bin/python tools/analysis/sound_latch.py build/sound/log/*/ [--out build/sound]

Writes <out>/latch_delivery.json and <out>/latch_delivery.txt (ROM-free:
command numbers, counts, frame numbers and 68000 addresses only).
"""
from __future__ import annotations

import argparse
import bisect
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FULL1_SEGMENTS = "title:0,select:488,stage1:929,power_bonus:14080,stage2:15173,stage3:27840"


def read_tsv(p: Path) -> list[list[str]]:
    if not p.exists():
        return []
    return [l.split("\t") for l in p.read_text().splitlines()[1:] if l.strip()]


def oki_starts(rows):
    """(time, frame, phrase, voice_mask) for each phrase-start pair written to the chip."""
    out, pending = [], None
    for r in rows:
        f, t, b = int(r[0]), float(r[1]), int(r[2], 16)
        if pending is not None:
            out.append((t, f, pending, b >> 4))
            pending = None
        elif b & 0x80:
            pending = b & 0x7F
    # the driver writes every start pair twice: keep one per (phrase, voice) within 10 ms
    dedup, last = [], {}
    for t, f, ph, m in out:
        k = (ph, m)
        if k in last and t - last[k] < 0.010:
            continue
        last[k] = t
        dedup.append((t, f, ph, m))
    return dedup


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--out", default=str(ROOT / "build" / "sound"))
    ap.add_argument("--segments", default=FULL1_SEGMENTS, help="segments for the run named full1")
    a = ap.parse_args()
    cmds = json.loads((Path(a.out) / "commands.json").read_text())["commands"]
    kind = {d["cmd"]: d.get("kind") for d in cmds}
    phrase_of = {d["cmd"]: d.get("phrase") for d in cmds if d.get("kind") == "oki"}
    same_as = {d["cmd"]: d.get("same_as", d["cmd"]) for d in cmds}

    def label(c: int) -> str:
        if c == 0:
            return "reset"
        if c >= 0x80:
            return "stop/ctl"
        k = kind.get(c)
        if k == "music":
            return f"music(={same_as.get(c, c):02X})"
        if k == "oki":
            return f"oki phrase {phrase_of[c]}"
        return k or "?"

    report, lines = {}, []
    for rd in a.runs:
        rd = Path(rd)
        name = rd.name
        lat = read_tsv(rd / "latch.tsv")
        zl = read_tsv(rd / "zlatch.tsv")
        if not lat:
            continue
        info = (rd / "run.txt").read_text().splitlines()[0] if (rd / "run.txt").exists() else ""
        # older logs have no pc column (-1 = unknown)
        w = [(float(r[1]), int(r[0]), int(r[3], 16) & 0xFF, int(r[5], 16) if len(r) > 5 else -1) for r in lat]
        rt = [float(r[1]) for r in zl]
        recv, lost, gaps_lost = [], Counter(), []
        lost_pairs = Counter()
        for i, (t, f, v, pc) in enumerate(w):
            tn = w[i + 1][0] if i + 1 < len(w) else 1e18
            j = bisect.bisect_right(rt, t)
            if j < len(rt) and rt[j] < tn:
                recv.append((t, f, v))
            else:
                lost[v] += 1
                gaps_lost.append((tn - t) * 1e6)
                if i + 1 < len(w):
                    lost_pairs[(v, w[i + 1][2])] += 1
        per_frame = Counter(f for _, f, _, _ in w)
        pcs = Counter(pc for _, _, _, pc in w)
        sent = Counter(v for _, _, v, _ in w)
        got = Counter(v for _, _, v in recv)
        frames_total = int(info.split("frames=")[1].split()[0]) if "frames=" in info else max(per_frame)
        # music timeline (received music commands) and time per song
        music = [(t, f, v) for t, f, v in recv if 0 < v < 0x20 and kind.get(v) == "music"]
        end_t = float(info.split("time=")[1].split()[0]) if "time=" in info else w[-1][0]
        per_song = Counter()
        for k, (t, f, v) in enumerate(music):
            t2 = music[k + 1][0] if k + 1 < len(music) else end_t
            per_song[f"{same_as.get(v, v):02X}"] += t2 - t
        starts = oki_starts(read_tsv(rd / "oki.tsv"))
        ph_count = Counter(ph for _, _, ph, _ in starts)
        r = {
            "info": info, "frames": frames_total,
            "writes": len(w), "received": len(recv), "lost": sum(lost.values()),
            "lost_by_cmd": {f"{c:02X}": n for c, n in sorted(lost.items())},
            "lost_pairs_top": [[f"{x:02X}->{y:02X}", n] for (x, y), n in lost_pairs.most_common(8)],
            "lost_gap_us_max": round(max(gaps_lost), 1) if gaps_lost else None,
            "max_writes_per_frame": max(per_frame.values()),
            "frames_with_writes": len(per_frame),
            "frames_with_2plus_writes": sum(1 for n in per_frame.values() if n >= 2),
            "writer_pcs": {f"{pc:06X}": n for pc, n in sorted(pcs.items())},
            "sent": {f"{c:02X}": n for c, n in sorted(sent.items())},
            "received_by_cmd": {f"{c:02X}": n for c, n in sorted(got.items())},
            "music_timeline": [[f, f"{v:02X}"] for _, f, v in music],
            "seconds_per_song": {k: round(v, 1) for k, v in sorted(per_song.items())},
            "oki_starts": len(starts),
            "oki_phrases": {str(p): n for p, n in sorted(ph_count.items())},
            "sfx_cmds_per_min": round(sum(n for c, n in got.items() if kind.get(c) == "oki") / (end_t / 60), 1),
        }
        if name == "full1":
            segs = [(s.split(":")[0], int(s.split(":")[1])) for s in a.segments.split(",")]
            seg_out = {}
            for k, (sn, f0) in enumerate(segs):
                f1 = segs[k + 1][1] if k + 1 < len(segs) else frames_total + 1
                sp = Counter(ph for _, f, ph, _ in starts if f0 <= f < f1)
                sc = Counter(v for _, f, v in recv if f0 <= f < f1)
                seg_out[sn] = {"frames": [f0, f1 - 1],
                               "music": [f"{v:02X}" for _, f, v in music if f0 <= f < f1],
                               "oki_phrases": sorted(sp), "oki_starts": sum(sp.values()),
                               "commands": {f"{c:02X}": n for c, n in sorted(sc.items())}}
            r["segments"] = seg_out
            # phrases first heard per segment (cumulative working set)
            seen, firsts = set(), {}
            for sn in seg_out:
                new = sorted(set(seg_out[sn]["oki_phrases"]) - seen)
                seen |= set(new)
                firsts[sn] = new
            r["new_phrases_per_segment"] = firsts
        report[name] = r
        lines.append(f"== {name}: {info}")
        lines.append(f"   latch writes {r['writes']}, received by Z80 {r['received']}, lost {r['lost']} "
                     f"(max gap before overwrite {r['lost_gap_us_max']} us)")
        lines.append(f"   lost by command: {r['lost_by_cmd']}  top pairs {r['lost_pairs_top'][:4]}")
        lines.append(f"   max writes/frame {r['max_writes_per_frame']}, frames with >=2 writes {r['frames_with_2plus_writes']}"
                     f" of {r['frames_with_writes']} frames with writes; writer PCs {list(r['writer_pcs'])}")
        lines.append(f"   music: {r['music_timeline']}")
        lines.append(f"   seconds per song: {r['seconds_per_song']}")
        lines.append(f"   OKI starts {r['oki_starts']}, phrases {sorted(int(p) for p in r['oki_phrases'])}, "
                     f"SFX commands/min {r['sfx_cmds_per_min']}")
        if "segments" in r:
            for sn, s in r["segments"].items():
                lines.append(f"     {sn:12s} frames {s['frames']} music {s['music']} OKI starts {s['oki_starts']} "
                             f"phrases {s['oki_phrases']}")
            lines.append(f"   new phrases per segment: {r['new_phrases_per_segment']}")
    # union
    all_ph = Counter()
    lost_all, writes_all = Counter(), 0
    for r in report.values():
        all_ph.update({int(k): v for k, v in r["oki_phrases"].items()})
        lost_all.update(r["lost_by_cmd"])
        writes_all += r["writes"]
    report["_union"] = {"oki_phrases": {str(k): v for k, v in sorted(all_ph.items())},
                        "lost_by_cmd": dict(lost_all), "writes": writes_all}
    lines.append(f"== union: OKI phrases {sorted(all_ph)} ({len(all_ph)}); lost {dict(lost_all)} of {writes_all} writes")
    out = Path(a.out)
    (out / "latch_delivery.json").write_text(json.dumps(report, indent=1))
    (out / "latch_delivery.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
