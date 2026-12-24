"""M5 phase B (b1k): per-note packing of the full arrangement into Paula's 4 channels (proposal).

Usage:  tools/.venv/bin/python tools/sound/pack.py 17 [0d ...] [--free (b1k3's allocator, no pinning)] [--chans 4,3,2] [--fx LIST --fx-set REPORT] [--rate 11025]
Input:  build/m5/streams/<cmd>.bin (songs.decode, what refplay plays), build/m5/lines/<cmd>.json (line -> YM channels),
        build/m5/chanrend/<cmd>.json (songm's audible ticks per YM-channel note), build/m5/instr/<rate>/ (note levels).
Output: counts on stdout (one row per song x channel count); pack() returns the per-note channel plan for refplay.

Rules (all build time; the player runs the same allocator):
- A note occupies its channel from key-on to min(on+len, the line's next on) (refplay.render_line); after its
  audible end (songm: peak -> -20 dB, capped at the written length) it is a TAIL.
- priority(note) = a x h: a = Paula volume / 64 (vol x sample gain / gmax, refplay's scale), h = audible ticks.
- side(line): lines by audible weight, heaviest first, each to the side with less weight so far (left first).
- At a note start: free channel, preferring the one the line used last, then the line's side, then the other.
  None free: cut a TAIL (lowest priority, own side first); else the keyed note of lowest priority if lower than
  the new note's; else the new note is dropped.
- Effects: top priority, at most FXMAX channels at once; free channel first (right first), then a tail, then
  the lowest keyed music note; all FXMAX busy with effects -> the same phrase retriggers, else the one with the least
  time left is cut (tie: AUD2), as the engine (design 8, snd.s; the author 2026-12-06; was: the older).
"""
import json
import math
import os
import sys
from pathlib import Path

import numpy as np

M = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(M / "tools/sound"))
import refplay as R  # noqa: E402
import songs  # noqa: E402

SIDE = {0: "L", 3: "L", 1: "R", 2: "R"}     # HRM: AUD0 + AUD3 left, AUD1 + AUD2 right
CHANSETS = {4: [0, 1, 2, 3], 3: [0, 1, 3], 2: [0, 1]}
FXMAX = 2
FX_PPT = 35510        # s3b4b: the engine's Paula clocks per tick (snd.s SND_PPT)


def fx_left(nbytes, per):
    """s3b4b: the engine's effect countdown (snd.s snd_cmd): floor(bytes x period / SND_PPT) + 2 ticks."""
    return nbytes * per // FX_PPT + 2


SIDECAP = True        # at most ceil(lines/2) lines per side
PREF = "side"         # free-channel order: "side" (own side, then last channel) or "last"
BASS = 1              # the bass line (songm rank 2 = stream line 1); None = no bass rule
BASSKEEP = True       # author 2026-12-06: the bass is never cut / dropped by music; effects take it last
LEAD = 0              # the lead line (stream index); set per song by load() from build/m5/ident (IDENT)
LEADKEEP = True       # b1k3 (author 2026-12-06): the lead is never cut / dropped by music, never taken by effects
PERCFLOOR = False     # b1k3 (c): a percussion hit may cut a tail, never a keyed note (switch: --percfloor)
PERC = set()          # percussion lines (stream index), from build/m5/ident (IDENT)
IDENT = True          # b1k3: lead / bass from build/m5/ident/<cmd>.json (tools/sound/ident.py); False = songm position
PIN = True            # b1k4 (author 2026-12-06): lead owns AUD0 (left), bass AUD1 (right) for the whole song; others pack
                      # into AUD2/AUD3 + the owners' rests (borrower cut at the owner's next note); effects AUD2/AUD3 only.
                      # False (`--free`) = b1k3's free allocator.
PINCH = (0, 1)        # (lead channel, bass channel)
PERCOPT = os.environ.get("PERCOPT", "a3")   # b1k8 (author 2026-12-06 picked a3; b1d5's option): "a3" = a hit may cut the
                      # lowest-priority keyed non-owner music note, which RESUMES after the hit from its loop start;
                      # "a2" = the same without the resume; "none" (or "base") = b1k7's behaviour
RESUME = os.environ.get("PACK_RESUME") == "1"   # s4r1 e0 (author 2026-12-06): default OFF = a note suspended by an a3
                      # hit never resumes: it stays cut at the hit (also when an effect inherited the hit's resume);
                      # a voice an EFFECT suspended (b1k10, LEADSET all) still resumes; "1" = b1d5 / b1k8's resume (control)
PERCPROT = os.environ.get("PERCPROT", "1") != "0"   # b1k8: (a2/a3) a placed hit is not cut by a later non-owner music note
OWNEXEMPT = True      # b1k6 (author 2026-12-06): lead + bass (build/m5/ident) exempt from line_db's share cut; the
                      # author's mix_author.json cuts still apply. False = b1k4's rule on every line.
AUTHORIDENT = os.environ.get("M5_AUTHORIDENT", "1") != "0"   # b1k9: mix_author.json "ident" overrides build/m5/ident
                      # (0 = build/m5/ident only, b1k8's behaviour)
LEADORDER = []        # b1k9: the lead set in the author's order (chord ties: the first listed takes AUD0)
LEADMIN = os.environ.get("M5_LEADMIN", "1") != "0"   # session 30 part 9 (the author, 2026-12-12: "L1+L4 ... minimise the loss
                      # if mixing them into one line"): a lead-set note meeting a keyed set note and no channel cuts
                      # whichever loses fewer audible ticks (the old note's rest against the new note's whole length);
                      # same-tick chords and ties keep the author's order (0: the order alone, b1k9)
PERCSAT = os.environ.get("PERCSAT", "0") == "1"   # b1k9 (proposal, off): an a3 hit may suspend a satellite lead voice
LEADS = set()         # b1k9: the lead SET (stream indices; > 1 line = composite lead, e.g. $09 L1+L3+L4); LEAD = its first
LEADSET = os.environ.get("LEADSET", "all")   # b1k10: "b1k9" = b1k9's rule (an effect is DROPPED when AUD2 + AUD3 hold
                      # keyed set notes); "all" = b1k9 + an effect takes a satellite's channel (the voice resumes after it
                      # from its loop: a3's mechanism); "harm" = the first-listed set line is THE lead (AUD0), the others
                      # are HARMONY: above all other music, cut only by effects and a3 hits (both with resume)
TUNE = None           # b1k11: a "tune" line pinned on the BASS channel (AUD1) with the lead's protection (an
                      # owner of AUD1 is never cut by music, hits or effects); counted as tune_lost. None = no tune role
IDENTSKIP = set(os.environ.get("M5_IDENTSKIP", "").replace(",", " ").split())   # b1k11: songs whose author ident is
                      # ignored (e.g. "07,08,01,04" = b1k10's behaviour for these songs)
LBSET = "11025"       # b1k4: line_db reads build/m5/linebal/<LBSET>/<cmd>.json first (the instrument set load() used)


def author_ident(cmd):
    """b1k9: the author's ident for `cmd` from tools/sound/mix_author.json "ident" (lines matched by YM channels against
    build/m5/lines/<cmd>.json) -> dict(leads=[stream idx], bass=idx | None, note) or None (none, or M5_AUTHORIDENT=0)."""
    if not AUTHORIDENT or cmd in IDENTSKIP:
        return None
    a = json.loads((M / "tools/sound/mix_author.json").read_text()).get("ident", {}).get(cmd)
    if not a:
        return None
    chans = [sorted(ln["channels"]) for ln in json.load(open(M / f"build/m5/lines/{cmd}.json"))["lines"]]

    def idx(e):
        k = [i for i, c in enumerate(chans) if c == sorted(e["ym"])]
        if len(k) != 1:
            sys.exit(f"mix_author.json ident ${cmd}: YM channels {e['ym']} match {len(k)} lines {chans}")
        return k[0]
    return dict(leads=[idx(e) for e in a["lead"]], bass=idx(a["bass"]) if a.get("bass") else None, note=a.get("note", ""),
                tune=idx(a["tune"]) if a.get("tune") else None)                  # b1k11: the tune on the bass channel


def ident(cmd):
    """(lead, leads, bass, perc) for `cmd`: build/m5/ident (IDENT) with the author's override (b1k9); perc loses the owners."""
    idp = M / f"build/m5/ident/{cmd}.json"
    if IDENT and idp.exists():
        idt = json.loads(idp.read_text())
        if not AUTHORIDENT and "measured" in idt:               # written by ident.py --write with the override
            idt = dict(idt, **idt["measured"])
        lead, bass, perc = idt["lead"], idt["bass"], set(idt["perc"])
    else:
        lead, bass, perc = 0, 1, set()
    au = author_ident(cmd) if IDENT else None
    if au:
        lead, bass = au["leads"][0], (au["tune"] if au.get("tune") is not None else au["bass"])   # b1k11: tune owns AUD1
        perc -= set(au["leads"]) | {bass}
        return lead, list(au["leads"]), bass, perc
    return lead, ([] if lead is None else [lead]), bass, perc


def load(cmd, rate=11025):
    """Lines (stream order) with per-event 'aud' (audible ticks) and 'a' (level 0..1)."""
    global LEAD, BASS, PERC, LBSET, LEADS, LEADORDER
    LBSET = str(rate)
    lines = songs.decode(open(M / f"build/m5/streams/{cmd}.bin", "rb").read())
    global TUNE
    LEAD, LEADS, BASS, PERC = ident(cmd)
    au = author_ident(cmd) if IDENT else None
    TUNE = au.get("tune") if au else None   # b1k11
    LEADORDER = list(LEADS)
    LEADS = set(LEADS)
    meta = json.load(open(M / f"build/m5/lines/{cmd}.json"))["lines"]
    chr_ = json.load(open(M / f"build/m5/chanrend/{cmd}.json"))["ch"]
    instr = R.load_instr(rate)
    used = {e["instr"] for ln in lines for e in ln["events"]}
    gmax = max([s.gain for k, s in instr.items() if k[0] in used] or [1.0])
    for ln, mt in zip(lines, meta):
        evs = ln["events"]
        ln["channels"] = mt["channels"]
        aud = next((chr_[str(c)]["aud"] for c in mt["channels"]
                    if str(c) in chr_ and len(chr_[str(c)]["aud"]) == len(evs)), None)
        ln["aud_src"] = "chanrend" if aud else "written"
        for i, e in enumerate(evs):
            nxt = evs[i + 1]["on"] if i + 1 < len(evs) else e["on"] + e["len"]
            w = max(1, min(e["len"], nxt - e["on"]))
            e["aud"] = min(w, aud[i]) if aud else w
            s = R.pick(instr, e["instr"], e["pitch"])
            e["a"] = (e["vol"] * s.gain / gmax / 64.0) if s is not None else 0.0
    return lines


def line_db(cmd, nlines, extra=None):
    """Per-line level (dB) for the packed render: min(0, arcade share / our share) among ALL lines (b1k2 rule, as
    linebal.py: never raise a line; build/m5/linebal/<cmd>.json, 30 s), then min with the author's dB
    (tools/sound/mix_author.json; `extra` {line 1-based: dB} overrides it, for variants). Allocation unaffected."""
    db = [0.0] * nlines
    p = M / f"build/m5/linebal/{LBSET}/{cmd}.json"           # b1k4: shares measured with the played set
    if not p.exists():
        p = M / f"build/m5/linebal/{cmd}.json"
    if p.exists():
        rows = json.loads(p.read_text())["lines"]
        A, O = sum(x["arcade_e"] for x in rows), sum(x["ours_e"] for x in rows)
        own = set()                                           # b1k6: the owners exempt from the share cut
        idp = M / f"build/m5/ident/{cmd}.json"
        if OWNEXEMPT and (idp.exists() or author_ident(cmd)):
            _, lds, bs = ident(cmd)[:3]                      # b1k9: the author's override (all lead-set lines)
            own = {k + 1 for k in lds + [bs] if k is not None}
        for x in rows:
            if x["ours_e"] > 0 and x["arcade_e"] > 0 and x["line"] <= nlines and x["line"] not in own:
                db[x["line"] - 1] = min(0.0, float(10 * np.log10((x["arcade_e"] / A) / (x["ours_e"] / O))))
    au = {e["line"]: e["db"] for e in json.loads((M / "tools/sound/mix_author.json").read_text())["songs"].get(cmd, [])}
    au.update(extra or {})
    for ln, d in au.items():
        if ln <= nlines:
            db[ln - 1] = min(db[ln - 1], float(d))
    return [round(d, 2) for d in db]


def notes(lines, t_end):
    """Flat note list over [0, t_end) ticks: dict(line, on, off, aend, prio, a, ev)."""
    out = []
    for k, ln in enumerate(lines):
        evs = R.expand(ln, t_end)
        for i, e in enumerate(evs):
            nxt = evs[i + 1]["on"] if i + 1 < len(evs) else t_end
            off = min(e["on"] + e["len"], nxt, t_end)
            if off <= e["on"]:
                continue
            aend = min(off, e["on"] + e["aud"])
            out.append(dict(line=k, on=e["on"], off=off, aend=aend, a=e["a"], prio=e["a"] * (aend - e["on"]), ev=e))
    out.sort(key=lambda n: (n["on"], -n["prio"]))
    return out


def sides(lines, ns):
    w = [0.0] * len(lines)
    for n in ns:
        w[n["line"]] += n["prio"]
    acc, out = {"L": 0.0, "R": 0.0}, {}
    cap, cnt = (len(lines) + 1) // 2, {"L": 0, "R": 0}
    if PIN:                                                      # b1k4: the owners' sides are fixed
        for k, a in pin_owners().items():
            out[k] = SIDE[a]; cnt[SIDE[a]] += 1; acc[SIDE[a]] += w[k]
    for k in sorted((k for k in range(len(lines)) if k not in out), key=lambda k: -w[k]):
        s = "L" if acc["L"] <= acc["R"] else "R"
        if SIDECAP and cnt[s] >= cap:
            s = "R" if s == "L" else "L"
        cnt[s] += 1
        out[k] = s
        acc[s] += w[k]
    return out, w


def harm():
    """b1k10: the harmony lines (LEADSET=harm and a lead set of > 1 line): the set minus its first-listed line."""
    return set(LEADORDER[1:]) if LEADSET == "harm" and len(LEADORDER) > 1 else set()


def pin_owners():
    """{line: owned channel} for the pinned rule (a song with no lead / bass: that channel has no owner)."""
    own = {}
    for k in sorted((LEADS - harm()) | ({LEAD} if LEAD is not None else set())):   # b1k9: every lead-set line owns AUD0
        own[k] = PINCH[0]
    if BASS is not None and BASS not in own:
        own[BASS] = PINCH[1]
    return own


def allocate_pinned(ns, side, chans, fx=()):
    """b1k4: owners keep their channel; the others use AUD2/AUD3 and the owners' rests (rest = no owner note keyed:
    channel empty, a borrower, or the owner's tail past its audible end); a borrower is cut at the owner's next note.
    Music elsewhere as allocate(): free (whole gap first, own side, last channel), a tail, the lowest keyed if lower.
    Effects (FXMAX at once) only on non-owned channels: free (right first), a tail, the lowest keyed; else the same phrase, else least time left."""
    import bisect
    own = {k: a for k, a in pin_owners().items() if a in chans}
    owner = {}
    for k, a in own.items():
        owner.setdefault(a, set()).add(k)                      # b1k9: a channel's owner = a SET of lines
    nxt = {a: sorted(n["on"] for n in ns if n["line"] in ks) for a, ks in owner.items()}
    multi = len(LEADS) > 1 and not harm()                      # b1k9: composite lead (satellites, self-cut)
    lset = LEADS if multi else set()
    hs = harm(); prot = lset | hs; fxsat = LEADSET != "b1k9"    # b1k10: harmony lines; keyed notes music never cuts
    selfcut = 0
    fxch = [a for a in chans if a not in PINCH]
    occ = {a: None for a in chans}
    last = {}
    evs = [(f["on"], 0, f) for f in fx] + [(n["on"], 1, n) for n in ns]
    if multi:                                                  # b1k9: lead-set notes first in a tick, in the author's order
        evs.sort(key=lambda x: (x[0], x[1], LEADORDER.index(x[2]["line"]) - 99 if x[1] == 1 and x[2]["line"] in lset else 0))
    else:
        evs.sort(key=lambda x: (x[0], x[1]))
    fcut = 0
    prv = {}                                                   # s3b4b: the channel's last user (f / m)
    inf = float("inf")
    for t, kind, n in evs:
        for a in chans:
            if occ[a] is not None and occ[a]["end"] <= t:
                h, o = occ[a], occ[a].get("resume")
                occ[a] = None
                if (RESUME or not h.get("rs_hit")) and o is not None and o["end"] == h.get("rs_on", h["on"]) and o["off"] > h["end"]:  # b1d5 / b1k8 a3: resume
                    o["gap"], o["end"], o["cut"] = (h.get("rs_on", h["on"]), h["end"]), o["off"], False
                    o.pop("cutby", None)
                    o.setdefault("gaps", []).append(o["gap"])              # b1k8: every gap (a note may resume twice)
                    occ[a] = o if o["off"] > t else None

        def gap(a):
            if a not in owner:
                return inf
            i = bisect.bisect_left(nxt[a], t)
            return nxt[a][i] - t if i < len(nxt[a]) else inf

        def ownbusy(a):        # the owner's note is keyed (audible) on its channel
            o = occ[a]
            return a in owner and o is not None and o["line"] in owner[a] and o["aend"] > t

        def isfree(a):
            o = occ[a]
            return o is None or (a in owner and o["line"] in owner[a] and o["aend"] <= t)
        if kind == 1 and n["line"] in own:
            a = own[n["line"]]
            o = occ[a]
            if multi and n["line"] in lset and o is not None and o["line"] in lset and o["aend"] > t:
                # b1k9 rule: AUD0 keeps its keyed lead note; the new set note takes a satellite (non-owned channel:
                # free (left first), a non-lead tail, the lowest keyed non-lead music note; never an effect's)
                sat = [b for b in chans if b not in owner]
                sm = [b for b in sat if occ[b] is not None and not occ[b].get("fx") and occ[b]["line"] not in lset]
                cand = (sorted((b for b in sat if occ[b] is None), key=lambda b: (SIDE[b] != "L", b))
                        + sorted((b for b in sm if occ[b]["aend"] <= t), key=lambda b: occ[b]["prio"])
                        + sorted((b for b in sm if occ[b]["aend"] > t), key=lambda b: occ[b]["prio"]))
                if cand:
                    a = cand[0]; n["sat"] = True
                elif ((o["aend"] - t < n["aend"] - n["on"]) if (LEADMIN and o["on"] < t and o["aend"] - t != n["aend"] - n["on"])
                      else LEADORDER.index(n["line"]) < LEADORDER.index(o["line"])):   # no channel: the lesser loss (LEADMIN), else the author's order;
                    o["selfcut"] = True; selfcut += 1      # the earlier-listed line takes AUD0, the other is cut (self-cut)
                else:                                      # this voice is dropped (lead self-cut)
                    n["ch"], n["end"], n["selfcut"] = None, None, True; selfcut += 1
                    continue
        elif kind == 0:
            n.setdefault("off0", n["off"] + (0 if n.get("eng") else 1))   # s3b4b: a caller's ceil(n x per / 35,513)
            #   (cmpplay) -> the engine's floor(n x per / 35,510) + 2 (EST: equal but within ~3 clocks per tick)
            nfx = [a for a in fxch if occ[a] is not None and occ[a].get("fx")]
            if len(nfx) >= FXMAX:                         # as the engine: same phrase, else least time left
                a = next((a for a in nfx if occ[a].get("ph") == n.get("ph")), None)
                a = a if a is not None else min(nfx, key=lambda a: occ[a]["end"])
                fcut += 1
                if fxsat and occ[a].get("resume") is not None:   # b1k10: the newer effect inherits the voice's resume
                    n["resume"], n["rs_on"] = occ[a]["resume"], occ[a].get("rs_on", occ[a]["on"])
                    n["rs_hit"] = occ[a].get("rs_hit")             # s4r1 e0: a hit's suspension stays a hit's
            else:
                mus = [a for a in fxch if occ[a] is not None and not occ[a].get("fx")
                       and not (occ[a]["line"] in prot and occ[a]["aend"] > t)]   # b1k9: never a keyed lead note
                free = sorted((a for a in fxch if occ[a] is None), key=lambda a: (SIDE[a] != "R", a))
                tails = sorted((a for a in mus if occ[a]["aend"] <= t), key=lambda a: occ[a]["prio"])
                keyed = sorted((a for a in mus if occ[a]["aend"] > t), key=lambda a: occ[a]["prio"])
                a = (free + tails + keyed + [None])[0]
                if a is None and fxsat:                    # b1k10: then a keyed satellite / harmony voice (the last-listed
                    sv = [b for b in fxch if occ[b] is not None and not occ[b].get("fx") and occ[b]["line"] in prot]
                    if sv:                                 # line first, then the lowest priority); it resumes after
                        a = max(sv, key=lambda b: (LEADORDER.index(occ[b]["line"]), -occ[b]["prio"]))
                        n["resume"] = occ[a]
        else:
            pool = [a for a in chans if a not in owner or (gap(a) > 0 and not ownbusy(a))]
            s, h = side[n["line"]], n["aend"] - n["on"]
            free = [a for a in pool if isfree(a)]
            mus = [a for a in pool if not isfree(a) and not occ[a].get("fx")]
            tails = [a for a in mus if occ[a]["aend"] <= t]
            keyed = sorted((a for a in mus if occ[a]["aend"] > t and occ[a]["line"] not in prot), key=lambda a: occ[a]["prio"])
            isp, pa = n["line"] in PERC, PERCOPT in ("a2", "a3")
            if pa and PERCPROT and not isp:                # b1k8: placed hits are protected from music
                keyed = [a for a in keyed if occ[a]["line"] not in PERC]
            kv = [a for a in keyed if occ[a]["line"] not in PERC and occ[a]["line"] not in own]
            if PERCSAT and isp and lset:                   # b1k9 proposal: then a keyed satellite lead voice (resumes)
                kv += sorted((b for b in pool if b not in owner and occ[b] is not None and occ[b].get("sat") and occ[b]["aend"] > t),
                             key=lambda b: occ[b]["prio"])
            if hs and isp:                                 # b1k10: an a3 hit may suspend a harmony voice (after music; resumes)
                kv += sorted((b for b in pool if occ[b] is not None and not occ[b].get("fx") and occ[b]["line"] in hs
                              and occ[b]["aend"] > t), key=lambda b: occ[b]["prio"])
            if n["line"] in hs:                            # b1k10: harmony: non-owned channels first, an owner's rest last;
                keyed = sorted((a for a in mus if occ[a]["aend"] > t and occ[a]["line"] not in prot),   # above all other
                               key=lambda a: (occ[a]["line"] in PERC, occ[a]["prio"]))  # music: a keyed hit too, last
                if any(a not in owner for a in free + tails + keyed):
                    free, tails, keyed = ([a for a in x if a not in owner] for x in (free, tails, keyed))
                else:
                    keyed = []
            if free:
                a = min(free, key=lambda a: (gap(a) < h, SIDE[a] != s, a != last.get(n["line"]), a in owner, a))
            elif tails:
                a = min(tails, key=lambda a: (gap(a) < h, SIDE[a] != s, occ[a]["prio"]))
            elif isp and pa and kv:                        # b1d5 a2 / a3: the lowest-priority keyed non-owner note
                a = kv[0]
                if PERCOPT == "a3":
                    n["resume"] = occ[a]; n["off"] = n["aend"]; n["rs_hit"] = True   # s4r1 e0: never resumed (RESUME off)
            elif keyed and not (PERCFLOOR and n["line"] in PERC) and (occ[keyed[0]]["prio"] < n["prio"] or n["line"] in hs):
                a = keyed[0]
            else:
                n["ch"], n["end"] = None, None
                continue
        if a is None:
            if kind == 1:
                n["ch"], n["end"] = None, None
            continue
        o = occ[a]
        if o is not None:
            o["end"] = t
            o["cut"] = True
            o["cutby"] = "fx" if kind == 0 else "self" if o.get("selfcut") else "lead" if n.get("sat") else "harm" if n["line"] in hs else "owner" if n["line"] in own else "perc" if n["line"] in PERC else "music"
        if kind == 0:                                  # s3b4b: the engine's countdown; its sounding path (the channel
            n["off"] = n["off0"] + (o is not None or prv.get(a) == "m")   # held an effect or music) starts a tick later
        prv[a] = "f" if kind == 0 else "m"
        n["ch"], n["end"] = a, n["off"]
        occ[a] = n
        if kind == 1:
            last[n["line"]] = a
    if multi or hs:
        for f in fx:
            f.setdefault("dropped", "end" not in f)
    return fcut


def allocate(ns, side, chans, fx=()):
    """ns: notes (notes()); fx: [dict(on, off, ...)] in ticks. Sets n['ch'], n['end'] (None = dropped)."""
    if PIN:
        return allocate_pinned(ns, side, chans, fx)
    occ = {a: None for a in chans}
    last = {}
    evs = [(f["on"], 0, f) for f in fx] + [(n["on"], 1, n) for n in ns]
    evs.sort(key=lambda x: (x[0], x[1]))
    fcut = 0
    for t, kind, n in evs:
        for a in chans:
            o = occ[a]
            if o is not None and o["end"] <= t:
                occ[a] = None
        free = [a for a in chans if occ[a] is None]
        music = [a for a in chans if occ[a] is not None and not occ[a].get("fx")]
        isb = (lambda a: BASSKEEP and occ[a]["line"] == BASS)
        isl = (lambda a: LEADKEEP and occ[a]["line"] == LEAD)
        tails = sorted((a for a in music if occ[a]["aend"] <= t), key=lambda a: (isb(a), occ[a]["prio"]))
        keyed = sorted((a for a in music if occ[a]["aend"] > t), key=lambda a: (isb(a), occ[a]["prio"]))
        tails = [a for a in tails if not isl(a)]                 # b1k3: nothing cuts the lead
        keyed = [a for a in keyed if not isl(a)]
        if kind == 1 and BASSKEEP:                               # music never cuts the bass
            tails = [a for a in tails if not isb(a)]
            keyed = [a for a in keyed if not isb(a)]
        if kind == 0:                                            # effect
            nfx = sum(1 for a in chans if occ[a] is not None and occ[a].get("fx"))
            if nfx >= FXMAX:
                bfx = [a for a in chans if occ[a] is not None and occ[a].get("fx")]   # as the engine (design 8)
                a = next((a for a in bfx if occ[a].get("ph") == n.get("ph")), None)
                a = a if a is not None else min(bfx, key=lambda a: occ[a]["end"])
                fcut += 1
            else:
                pref = sorted(free, key=lambda a: (SIDE[a] != "R", a))
                a = pref[0] if pref else (tails[0] if tails else keyed[0] if keyed else None)
        else:
            s = side[n["line"]]
            if free:
                a = min(free, key=lambda a: ((SIDE[a] != s, a != last.get(n["line"])) if PREF == "side" else (a != last.get(n["line"]), SIDE[a] != s), a))
            elif tails:
                a = min(tails, key=lambda a: (SIDE[a] != s, occ[a]["prio"]))
            elif keyed and not (PERCFLOOR and n["line"] in PERC) and (occ[keyed[0]]["prio"] < n["prio"] or (BASSKEEP and n["line"] == BASS)
                            or (LEADKEEP and n["line"] == LEAD)):
                a = keyed[0]
            else:
                n["ch"], n["end"] = None, None
                continue
        if a is None:
            continue
        o = occ[a]
        if o is not None:
            o["end"] = t
            o["cut"] = True
        n["ch"], n["end"] = a, n["off"]
        occ[a] = n
        if kind == 1:
            last[n["line"]] = a
    return fcut


def counts(ns, side, nlines):
    tot = sum(n["a"] * (n["aend"] - n["on"]) for n in ns)
    lost = drop = tcut = kcut = other = 0
    played, chg = 0, [0] * nlines
    bdrop = bcut = ldrop = lcut = 0
    pn = plost = borrowed = bkcut = 0                                  # b1k4: percussion hits, borrowers
    resumed = pdrop = 0; pcutby = {}                                    # b1k8: a3 resumes, hits dropped / cut by whom
    owner = {}
    for k, a in (pin_owners().items() if PIN else ()):
        owner.setdefault(a, set()).add(k)
    hs = harm()                                                         # b1k10: harmony lines (LEADSET=harm)
    hn = hdrop = hcut = hres = lres = 0; hcutby = {}
    lset = (LEADS - hs) | ({LEAD} if LEAD is not None else set())
    lself = lsat = 0                                                    # b1k9: composite lead
    prev = {}
    for n in ns:
        h = n["aend"] - n["on"]
        if n["line"] in PERC:
            pn += 1
            plost += n.get("end") is None or (n.get("cut", False) and n["end"] < n["aend"])
            pdrop += n.get("end") is None
            if n.get("end") is not None and n.get("cut", False) and n["end"] < n["aend"]:
                pcutby[n.get("cutby", "?")] = pcutby.get(n.get("cutby", "?"), 0) + 1
        lsat += bool(n.get("sat")) and n.get("end") is not None
        lres += n["line"] in lset and "gap" in n and n.get("end") is not None
        if n["line"] in hs:
            hn += 1; hdrop += n.get("end") is None
            hres += "gap" in n and n.get("end") is not None
            if n.get("end") is not None and n.get("cut", False) and n["end"] < n["aend"]:
                hcut += 1; hcutby[n.get("cutby", "?")] = hcutby.get(n.get("cutby", "?"), 0) + 1
        if n.get("selfcut"):
            lself += 1
        if n.get("end") is not None and n["ch"] in owner and n["line"] not in owner[n["ch"]]:
            borrowed += 1
            bkcut += n.get("cut", False) and n["end"] < n["aend"]
        if n.get("end") is None:
            lost += n["a"] * h
            drop += 1
            bdrop += n["line"] == BASS
            ldrop += n["line"] in lset and not n.get("selfcut")
            continue
        played += 1
        if "gap" in n:                                                 # b1d5 a3: resumed after a hit
            resumed += 1
            lost += sum(n["a"] * max(0, min(g1, n["aend"]) - g0) for g0, g1 in n["gaps"])
        if n.get("cut"):
            if n["end"] >= n["aend"]:
                tcut += 1
            else:
                kcut += 1
                bcut += n["line"] == BASS
                lcut += n["line"] in lset and not n.get("selfcut")
                lost += n["a"] * (n["aend"] - max(n["end"], n["gap"][1] if "gap" in n else 0))
        sd = SIDE[n["ch"]]
        other += sd != side[n["line"]]
        if n["line"] in prev and prev[n["line"]] != sd:
            chg[n["line"]] += 1
        prev[n["line"]] = sd
    ltot = llost = 0.0                                                  # session 30 part 9: the lead's own loss
    lnt, lnl = {}, {}                                                   # and each line's (level x audible ticks, as 'lost')
    for n in ns:
        h = n["aend"] - n["on"]; x = 0.0
        if n.get("end") is None:
            x = n["a"] * h
        else:
            if "gap" in n:
                x += sum(n["a"] * max(0, min(g1, n["aend"]) - g0) for g0, g1 in n["gaps"])
            if n.get("cut") and n["end"] < n["aend"]:
                x += n["a"] * (n["aend"] - max(n["end"], n["gap"][1] if "gap" in n else 0))
        lnt[n["line"]] = lnt.get(n["line"], 0.0) + n["a"] * h; lnl[n["line"]] = lnl.get(n["line"], 0.0) + x
        if n["line"] in lset:
            ltot += n["a"] * h; llost += x
    return dict(line_lost_pct={k: round(100 * lnl[k] / lnt[k], 1) for k in sorted(lnt) if lnt[k]}, lead_lost_pct=100 * llost / ltot if ltot else 0.0, lost=100 * lost / tot if tot else 0.0, notes=len(ns), dropped=drop, keyed_cut=kcut,
                tails_cut=tcut, other_pct=100 * other / max(1, played), side_chg=chg,
                bass_dropped=bdrop, bass_cut=bcut, lead_dropped=ldrop, lead_cut=lcut, lead=LEAD, bass=BASS,
                perc_notes=pn, perc_lost=plost, borrowed=borrowed, borrow_keyed_cut=bkcut,
                resumed=resumed, perc_dropped=pdrop, perc_cut_by=pcutby, lead_selfcut=lself, lead_sat=lsat,
                leads=sorted(lset), harm=sorted(hs), harm_notes=hn, harm_dropped=hdrop, harm_cut=hcut,
                harm_cut_by=hcutby, harm_resumed=hres, lead_resumed=lres,
                tune=TUNE, tune_lost=(bdrop + bcut) if TUNE is not None else None)        # b1k11


def fixed_lines(ns, keep):
    """L1/L2-like measure: lines in `keep` kept whole, the others dropped (no effects)."""
    tot = sum(n["a"] * (n["aend"] - n["on"]) for n in ns)
    return 100 * sum(n["a"] * (n["aend"] - n["on"]) for n in ns if n["line"] not in keep) / tot


def run(cmd, nchans=(4, 3, 2)):
    lines = load(cmd)
    t_end = max(ln["end_tick"] or 0 for ln in lines)
    rows = []
    for nc in nchans:
        ns = notes(lines, t_end)
        side, w = sides(lines, ns)
        allocate(ns, side, CHANSETS[nc])
        c = counts(ns, side, len(lines))
        rows.append((nc, c))
    ns = notes(lines, t_end)
    return dict(cmd=cmd, lines=len(lines), aud=[ln["aud_src"] for ln in lines], side="".join(side[k] for k in range(len(lines))),
                rows=rows, L1=fixed_lines(ns, {0, 1}), L2=fixed_lines(ns, {0, 1, 2}))


def main(argv):
    global PREF
    for a in argv:
        if a.startswith("--pref="):
            PREF = a[7:]
    if "--all" in argv:
        argv = argv + sorted(p.stem for p in (M / "build/m5/lines").glob("*.json"))
    global SIDECAP, BASSKEEP, LEADKEEP, IDENT, PERCFLOOR
    global PIN
    PIN = "--free" not in argv
    LEADKEEP = "--nolead" not in argv
    PERCFLOOR = "--percfloor" in argv
    IDENT = "--songm" not in argv
    SIDECAP = "--nocap" not in argv
    BASSKEEP = "--nobass" not in argv
    if "--table" in argv:
        print("| song | lines | sides | L1 | L2 | 4 ch lost | 3 ch | 2 ch | 4 ch dropped / notes | keyed cut | tails cut | other side % | side changes |")
        print("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for cmd in dict.fromkeys(a for a in argv if not a.startswith("-")):
            r = run(cmd); c = dict(r["rows"])
            print(f"| ${cmd.upper()} | {r['lines']} | {r['side']} | {r['L1']:.1f} | {r['L2']:.1f} | {c[4]['lost']:.1f} | {c[3]['lost']:.1f} | {c[2]['lost']:.1f} |"
                  f" {c[4]['dropped']} / {c[4]['notes']} | {c[4]['keyed_cut']} | {c[4]['tails_cut']} | {c[4]['other_pct']:.1f} | {sum(c[4]['side_chg'])} |")
        return
    for cmd in [a for a in argv if not a.startswith("-")]:
        r = run(cmd)
        print(f"${cmd.upper()} lines {r['lines']} sides {r['side']} aud {set(r['aud'])}  L1 lost {r['L1']:.1f} %  L2 {r['L2']:.1f} %")
        for nc, c in r["rows"]:
            print(f"  {nc} ch: lost {c['lost']:5.1f} %  notes {c['notes']} dropped {c['dropped']} keyed cut {c['keyed_cut']}"
                  f" tails cut {c['tails_cut']} other side {c['other_pct']:.1f} %  side changes/line {c['side_chg']}"
                  f"  bass dropped {c['bass_dropped']} cut {c['bass_cut']}")


if __name__ == "__main__":
    main(sys.argv[1:])


STORM = M / "build/m5/wav/gate/storm_bot2_s1.tsv"


def fx_notes(path, t_end, rate=8500, fx_vol=64):
    """Effect starts (refplay.read_fx) -> dicts in ticks; the phrase at `rate` (refplay.fx_sample). s3b4b (the lead):
    the ENGINE's occupancy: on = the tick after the command (the engine's drain tick), off = on + fx_left()."""
    out = []
    for t, ph, att in R.read_fx(path):
        smp = R.fx_sample(ph, rate)
        on = math.ceil(t * R.TICK_HZ - 1e-6)
        if smp is None or on >= t_end:
            continue
        vol = min(64, round(fx_vol * 10 ** (R.OKI_ATT_DB[min(att, 8)] / 20)))
        out.append(dict(fx=True, on=on, off=min(t_end, on + fx_left(len(smp.x), smp.period)), smp=smp, vol=vol, ph=ph,
                        eng=True))
    return out


def l2_storm(ns, fx, t_end):
    """The fixed L2 under the same storm (refplay.alloc_fx L2 + render_line3_shared): lost on this measure."""
    fxl, _ = R.alloc_fx(R.read_fx(STORM), 8500, "L2", t_end / R.TICK_HZ)
    iv = [(a * R.TICK_HZ, b * R.TICK_HZ) for c, a, b, *_ in fxl if c == 3]
    tot = sum(n["a"] * (n["aend"] - n["on"]) for n in ns)
    lost = 0.0
    for n in ns:
        h = n["aend"] - n["on"]
        if n["line"] in (0, 1):
            continue
        if n["line"] > 2 or any(x <= n["on"] < y for x, y in iv):
            lost += n["a"] * h
            continue
        cut = min([n["aend"]] + [x for x, y in iv if n["on"] < x < n["aend"]])
        lost += n["a"] * (n["aend"] - cut)
    return 100 * lost / tot


def run_storm(cmd, max_s=90.0):
    lines = load(cmd)
    t_end = min(max(ln["end_tick"] or 0 for ln in lines), int(max_s * R.TICK_HZ))
    ns = notes(lines, t_end)
    side, _ = sides(lines, ns)
    fx = fx_notes(STORM, t_end)
    fcut = allocate(ns, side, CHANSETS[4], fx)
    c = counts(ns, side, len(lines))
    c.update(fx=len(fx), fx_cut=fcut, by_fx=sum(1 for n in ns if n.get("cut") and n["end"] < n["aend"]
                                                    and any(f["on"] == n["end"] for f in fx)),
             l2_storm=l2_storm(notes(lines, t_end), fx, t_end), seconds=t_end / R.TICK_HZ,
             fx_dropped=sum(1 for f in fx if "end" not in f))      # b1k10
    return c
