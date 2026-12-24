"""M5 phase B (b1k3): measured identities of a song's lines: the LEAD (melody), the BASS, the PERCUSSION.

Usage:  tools/.venv/bin/python tools/sound/ident.py [--all | 17 0d ...] [--write] [--table]
Input:  what pack.load reads (build/m5/streams, lines, chanrend, instr/11025); build/m5/linebal/<cmd>.json if any.
Output: a table on stdout; --write: build/m5/ident/<cmd>.json {lead, bass, perc: [stream line index], feats}.
Features per line (one pass of the song, pack.notes): energy share (sum a x audible ticks), continuity (audible
union / song length), median audible length (s), mean pitch, stepwise / leaps / repeats % of pitch moves,
centroid / decay (chanrend, mean of the line's YM channels).
Rules (b1k3): PERC = median audible < 0.2 s and centroid > 2 kHz (b1k's rule).
BASS = among non-percussion lines with share >= 5 %, those within 2 semitones of the lowest mean pitch, the
heaviest; if it is >= 5 semitones under the median of the others' means; else the line with the lowest
YM-channel centroid if < 400 Hz; else none.  LEAD = among the rest, max of score = share x continuity x motion x
register, motion = 1 - repeats, register = 1 + (mean pitch - median) / 24 clipped to [0.5, 1.5].
"""
import json
import sys
from pathlib import Path

import numpy as np

M = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(M / "tools/sound"))
import pack as P  # noqa: E402
import refplay as R  # noqa: E402


def feats(cmd):
    lines = P.load(cmd)
    t_end = max(ln["end_tick"] or 0 for ln in lines)
    ns = P.notes(lines, t_end)
    chr_ = json.load(open(M / f"build/m5/chanrend/{cmd}.json"))["ch"]
    out = []
    tot = sum(n["prio"] for n in ns) or 1.0
    for k, ln in enumerate(lines):
        mine = [n for n in ns if n["line"] == k]
        mask = np.zeros(int(t_end) + 1, bool)
        for n in mine:
            mask[int(n["on"]):int(n["aend"])] = True
        p = np.array([n["ev"]["pitch"] for n in mine], float)
        d = np.abs(np.diff(p)) if len(p) > 1 else np.zeros(0)
        nd = max(1, len(d))
        cs = [chr_[str(c)] for c in ln["channels"] if str(c) in chr_]
        cen = float(np.mean([float(c["centroid"]) for c in cs])) if cs else float("nan")
        dec = float(np.mean([float(c["decay"]) for c in cs])) if cs else float("nan")
        out.append(dict(line=k, channels=ln["channels"], notes=len(mine),
                        share=100 * sum(n["prio"] for n in mine) / tot,
                        cont=100 * mask.mean(),
                        med_s=float(np.median([n["aend"] - n["on"] for n in mine])) / R.TICK_HZ if mine else 0.0,
                        pitch=float(p.mean()) if len(p) else float("nan"),
                        step=100 * float(((d >= 1) & (d <= 2)).sum()) / nd,
                        leap=100 * float((d >= 5).sum()) / nd,
                        rep=100 * float((d == 0).sum()) / nd,
                        cen=cen, dec=dec,
                        cen_min=min([float(c["centroid"]) for c in cs] or [float("nan")])))
    return out, t_end


def classify(fs):
    perc = [f["line"] for f in fs if f["med_s"] < 0.2 and f["cen"] > 2000]
    rest = [f for f in fs if f["line"] not in perc]
    bass = None
    cand = [f for f in rest if f["share"] >= 5]
    if len(cand) >= 2:
        pmin = min(f["pitch"] for f in cand)
        lo = max((f for f in cand if f["pitch"] <= pmin + 2), key=lambda f: f["share"])
        others = [f["pitch"] for f in rest if f is not lo]
        if others and lo["pitch"] <= np.median(others) - 5:
            bass = lo["line"]
    if bass is None and cand:                      # fallback: the lowest YM-channel centroid, if < 400 Hz
        lo = min(cand, key=lambda f: f["cen_min"])
        if lo["cen_min"] < 400 and len(cand) >= 2:
            bass = lo["line"]
    rest2 = [f for f in rest if f["line"] != bass] or rest
    med = float(np.median([f["pitch"] for f in rest2]))
    for f in fs:
        reg = min(1.5, max(0.5, 1 + (f["pitch"] - med) / 24))
        f["score"] = f["share"] * f["cont"] / 100 * (1 - f["rep"] / 100) * reg
    lead = max(rest2, key=lambda f: f["score"])["line"]
    return dict(lead=lead, bass=bass, perc=perc)


def main(argv):
    cmds = [a for a in argv if not a.startswith("-")]
    if "--all" in argv:
        cmds = sorted(p.stem for p in (M / "build/m5/lines").glob("*.json"))
    for cmd in cmds:
        fs, t_end = feats(cmd)
        idt = classify(fs)
        print(f"${cmd.upper()} lead L{idt['lead'] + 1} bass {('L%d' % (idt['bass'] + 1)) if idt['bass'] is not None else '-'}"
              f" perc {[p + 1 for p in idt['perc']]}  ({t_end / R.TICK_HZ:.0f} s, {len(fs)} lines)"
              f"  songm-position {'agrees' if (idt['lead'], idt['bass']) == (0, 1) else 'DIFFERS'}")
        if "--table" in argv:
            for f in fs:
                print(f"  L{f['line'] + 1} ch{f['channels']} n{f['notes']} share {f['share']:.1f} cont {f['cont']:.0f}"
                      f" med {f['med_s']:.2f}s p {f['pitch']:.1f} st/lp/rep {f['step']:.0f}/{f['leap']:.0f}/{f['rep']:.0f}"
                      f" cen {f['cen']:.0f} dec {f['dec']:.2f} score {f['score']:.2f}")
        if "--write" in argv:
            d = M / "build/m5/ident"
            d.mkdir(parents=True, exist_ok=True)
            au = P.author_ident(cmd)                    # b1k9: the author's ear overrides (M5_AUTHORIDENT=0: not)
            if au:
                idt = dict(idt, measured=dict(lead=idt["lead"], bass=idt["bass"], perc=idt["perc"]), lead=au["leads"][0],
                           leads=au["leads"], bass=au["bass"], perc=[k for k in idt["perc"] if k not in au["leads"] + [au["bass"], au.get("tune")]],
                           author=au["note"], tune=au.get("tune"))   # b1k11: tune (pinned on the bass channel)
                print(f"  author's ident: lead {['L%d' % (k + 1) for k in au['leads']]} bass {'L%d' % (au['bass'] + 1) if au['bass'] is not None else None}"
                      f" tune {'L%d' % (au['tune'] + 1) if au.get('tune') is not None else None}")
            (d / f"{cmd}.json").write_text(json.dumps(dict(idt, feats=fs), indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
