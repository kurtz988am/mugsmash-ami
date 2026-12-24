#!/usr/bin/env python3
"""cmpplay.py: M5 B4's A4 compare (s3b4c, 2026-12-06; docs/m5-design.md 13.2): the engine's note log
(build/perf/m5b/formats.md "note log") against tools/sound/pack.py's allocation of the same song (plain, or with the
effect commands of --fx), with pack's defaults (env PERCOPT, LEADSET, ... as pack reads them).

  cmpplay.py SONG LOG.tsv [--fx FX.tsv] [--carry T:PH[,T:PH...]] [--set SET.bin] [--ticks N | --window T] [--rate R]
             [--ptol P]
  cmpplay.py SONG --model OUT.tsv [--fx FX.tsv] [--carry ...] [--set SET.bin] [--ticks N | --window T]   (pack's own log)

SONG = the command in hex (17). LOG.tsv = the drained entries (tick line ch event sample period; tick since the
song's start). The window = [0, the song's length) (the longest line's end) or [0, N); rows at or past its end
(the next pass) are not compared. --carry: effects the game started before the song (T < 0 ticks, phrase PH; not
automatic): the model starts with them on their channels until their ends; their key-ons are not expected.
--window T (s3p8): every row before tick T, past the first pass (the looping lines repeat as refplay.expand; a
one-shot song stops at its END); pack's allocation over [0, T) with the engine's sides (the set's line records; no
--set: pack.sides over the first pass), not recomputed over the window; the log may end before T (the next
command): it must reach the model's last row before T - EDGE. --ticks N: the old window (sides over [0, N)).
Per line (and "fx"):
key-ons engine/pack, matched, start errors (|d| <= 1 ok), channel mismatches, dropped / cut / effect-cut / resume /
end counts engine/pack, sample / period mismatches (--set only); the line ends (event 6) against pack's loop
lengths (0.1 %); then "cmpplay: ok" or "cmpplay: FAIL (...)". Exit 0 / 1. Code only: every table comes from build/
at run time (the ROM rule).
"""
import math
import sys
from pathlib import Path

M = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(M / "tools/sound"))
import pack              # noqa: E402
import refplay as R      # noqa: E402

FF = 255
PPT = R.PAULA / R.TICK_HZ                 # Paula clocks per driver tick
START, KEYON, CUT, RESUME, END, FXCUT, LINEEND = 0, 1, 2, 3, 4, 5, 6
COLS = ("tick", "line", "ch", "event", "sample", "period")
W = 4                                     # in-order pairing window (ticks); errors above 1 tick are reported
EDGE = 2                                  # unpaired entries this close to the window's end are ignored
INFO = {}                                 # s3p8: --window's sides and their source (printed by main)


def num(s):
    return int(s[1:], 16) if s.startswith("$") else int(s, 0)


def read_log(path):
    return [dict(zip(COLS, (num(x) for x in f[:6]))) for f in (r.split() for r in open(path))
            if len(f) >= 6 and f[0][0] in "0123456789$"]


def read_fx(path):
    """FX.tsv -> [(tick, phrase, att)]: a 'time' header or a decimal point = seconds (tick = ceil(t x TICK_HZ))."""
    out, sec = [], False
    for r in open(path):
        f = r.split()
        if not f or r.startswith("#"):
            continue
        if not f[0][0].isdigit():
            sec = f[0].lower().startswith("time")
            continue
        t = math.ceil(float(f[0]) * R.TICK_HZ - 1e-6) if (sec or "." in f[0]) else int(f[0])
        out.append((t, int(f[1]), int(f[2]) if len(f) > 2 else 0))
    return out


def read_set(path):
    """The tables cmpplay needs from a set blob (formats.md "set", "set v2")."""
    import setbuild as SB
    b = open(path, "rb").read()
    u16 = lambda o: int.from_bytes(b[o:o + 2], "big")   # noqa: E731
    if b[:4] != SB.MAGIC:
        raise SystemExit(f"cmpplay: {path}: not a set")
    ver, ns, nm, np_, nids, lines = (u16(4 + 2 * i) for i in range(6))
    irate, xo = str(u16(28)), u16(30)
    if ver >= 2 and b[xo:xo + 2] == b"EX" and u16(xo + 14) == 1:
        irate += "p"                                       # idir 1: instruments from <rate>p
    o = SB.HDR
    cmap, pmap = b[o:o + SB.CMDMAP], b[o + SB.CMDMAP:o + SB.CMDMAP + SB.PHRMAP]
    o += SB.CMDMAP + SB.PHRMAP
    imap = b[o:o + nids * SB.OCT]
    so, sides, base = o + nids * SB.OCT, {}, 0                # s3p8: per command its lines' sides (v2 line records)
    ext = ver >= 2 and b[xo:xo + 2] == b"EX"
    for j in range(ns):
        c, k = b[so + SB.STREAM_E * j], b[so + SB.STREAM_E * j + 1]
        if ext:
            xl = u16(xo + 8)
            sides[c] = ["R" if b[xl + SB.LINE_E * (base + i) + 2] else "L" for i in range(k)]
        base += k
    o += nids * SB.OCT + ns * SB.STREAM_E
    smp = [(u16(o + SB.SAMPLE_E * j + 10), b[o + SB.SAMPLE_E * j + 12]) for j in range(nm)]   # (period, ref_pitch)
    o += nm * SB.SAMPLE_E
    phr = [(u16(o + SB.PHRASE_E * j + 4), u16(o + SB.PHRASE_E * j + 6)) for j in range(np_)]  # (words, period)
    alias = {}                                             # snd2 (session 31): setbuild.aliases' renames (deferred
    for j in range(ns):                                    # 239), read back from the set's streams
        e = so + SB.STREAM_E * j
        c, k, nb, off = b[e], b[e + 1], u16(e + 2), int.from_bytes(b[e + 4:e + 8], "big")
        raw, got = SB.stream_bytes(f"{c:02x}", k), b[off:off + nb]
        d = [i for i in range(min(len(raw), len(got))) if raw[i] != got[i]]
        cand = {(raw[i], raw[i + 1] // 12): got[i] for i in d}
        if len(raw) == len(got) and SB.realias(raw, cand) == got:
            alias.update(cand)
        else:
            print(f"cmpplay: warning: the set's stream ${c:02X} differs from build/m5/streams beyond aliases", file=sys.stderr)
    return dict(irate=irate, lines=lines, cmap=cmap, pmap=pmap, imap=imap, nids=nids, smp=smp, phr=phr, sides=sides,
                alias=alias)


def set_sample(st, iid, pitch):
    """The sample entry the engine plays (refplay.pick's rule on the set's instrument map); None = none."""
    row = st["imap"][iid * 8:iid * 8 + 8] if iid < st["nids"] else b""
    octs = [k for k in range(len(row)) if row[k] != FF]
    if not octs:
        return None
    o = pitch // 12
    return row[o if o in octs else min(octs, key=lambda a: abs(a - o))]


def key_period(st, j, e):
    per, ref = st["smp"][j]
    return max(R.PMIN, round(per * 2 ** ((ref * 64 - R.pitch_at(e, 0)) / 768.0)))


def looping(pl):
    return any(ln["loop_tick"] is not None and ln["end_tick"] is not None and ln["end_tick"] > ln["loop_tick"] for ln in pl)


def model(cmd, fxc=(), st=None, ticks=None, rate=None, window=None):
    """pack's allocation of the song -> (entries (tick, line, ch, event, sample, period), lines, t_end, song length).
    window (s3p8): [0, window) past the first pass (a one-shot song: [0, its END)); sides as the engine's (the set's;
    no set: pack.sides over the first pass), not recomputed over the window; a looping song's notes and allocation
    run on to T + its length (a note near T keeps its whole length, its priority as the engine's); rows < T kept."""
    pl = pack.load(cmd, rate or (st["irate"] if st else 11025))
    if st and 0 < st["lines"] < len(pl):
        pl = pl[:st["lines"]]                              # the set keeps the first k lines
    song = max(ln["end_tick"] or 0 for ln in pl)
    t_end = (window if looping(pl) else min(window, song)) if window else (ticks or song)
    hz = t_end + song if window and looping(pl) else t_end   # s3p8: notes past T keep their lengths
    ns = pack.notes(pl, hz)
    if window:
        sv = st["sides"].get(int(cmd, 16)) if st else None
        side = dict(enumerate(sv)) if sv and len(sv) == len(pl) else pack.sides(pl, pack.notes(pl, song))[0]
        INFO["sides"] = "".join(side[k] for k in range(len(pl))) + (" (the set's)" if sv and len(sv) == len(pl) else " (pass 1)")
    else:
        side, _ = pack.sides(pl, ns)
    fx = []
    for t, ph, att in fxc:                                 # as pack.fx_notes, in whole ticks
        if t >= hz:
            continue
        if st:
            j = st["pmap"][ph] if ph < len(st["pmap"]) else FF
            if j == FF:
                continue                                   # not in the set: the engine plays nothing
            n, per = 2 * st["phr"][j][0], st["phr"][j][1]
        else:
            s = R.fx_sample(ph, 8500)
            if s is None:
                continue
            j, n, per = FF, len(s.x), s.period
        fx.append(dict(fx=True, on=t, off=min(hz, t + math.ceil(n * per / PPT)), ph=ph, sidx=j, per=per))
    pack.allocate(ns, side, pack.CHANSETS[4], fx)
    ent = []

    def add(t, ln, ch, ev, s=0, p=0):
        if t < 0:
            return                                         # before the song (a --carry effect's key-on)
        ent.append((int(t), ln, FF if ch is None else ch, ev, s, p))
    fxon = {(f["ch"], f["on"]) for f in fx if f.get("ch") is not None}
    for n in ns:
        e, s, p = n["ev"], 0, 0
        if st:
            s = set_sample(st, st["alias"].get((e["instr"], e["pitch"] // 12), e["instr"]), e["pitch"])   # snd2: the alias id
            s, p = (FF, 0) if s is None else (s, key_period(st, s, e))
        add(n["on"], n["line"], n.get("ch"), KEYON, s, p)
        if n.get("end") is None:
            continue
        for g0, g1 in n.get("gaps", []):                   # a3 hit / effect on a lead-set voice: cut, then resume
            add(g0, n["line"], n["ch"], FXCUT if (n["ch"], g0) in fxon else CUT, s, p)
            add(g1, n["line"], n["ch"], RESUME, s, p)
        if n.get("cut"):
            add(n["end"], n["line"], n["ch"], FXCUT if n.get("cutby") == "fx" else CUT, s, p)
        elif n["end"] < hz:
            add(n["end"], n["line"], n["ch"], END, s, p)
    for f in fx:
        add(f["on"], FF, f.get("ch"), KEYON, f["sidx"], f["per"])
        if f.get("ch") is None or "end" not in f:
            continue
        if f.get("cut"):
            add(f["end"], FF, f["ch"], FXCUT, f["sidx"], f["per"])
        elif f["end"] < hz:
            add(f["end"], FF, f["ch"], END, f["sidx"], f["per"])
    for k, ln in enumerate(pl):                            # line ENDs: the first, then one per loop pass
        lt, et = ln["loop_tick"], ln["end_tick"]
        loops = lt is not None and et is not None and et > lt
        i = 0
        while et is not None and et + i * (et - lt if loops else 0) <= t_end:
            add(et + i * (et - lt if loops else 0), k, None, LINEEND, int(loops), i)
            if not loops:
                break
            i += 1
    ent = [x for x in ent if x[0] < t_end or x[3] == LINEEND]   # --window: the rows of [T, T + song) only steered it
    ent.sort(key=lambda x: (x[0], 0 if x[3] in (RESUME, END, LINEEND) else 1))
    return ent, len(pl), t_end, song


def write_log(path, ent, cmd):
    with open(path, "w") as f:
        f.write("\t".join(COLS) + "\n" + f"0\t{int(cmd, 16)}\t{FF}\t{START}\t0\t0\n")
        f.writelines("\t".join(str(v) for v in x) + "\n" for x in ent)


def segment(log, cmd, why):
    """The rows of the song's log: after its start entry (event 0) up to the next one (no event 0: all rows)."""
    st = [i for i, r in enumerate(log) if r["event"] == START]
    if not st:
        return log
    if log[st[0]]["line"] != int(cmd, 16):
        why.append(f"log's song ${log[st[0]]['line']:02X} != ${cmd.upper()}")
    return log[st[0] + 1:st[1] if len(st) > 1 else len(log)]


def pair(p, e):
    """In-order pairing of two tick lists within W ticks -> (pairs (i, j), unpaired p, unpaired e)."""
    i = j = 0
    pr, up, ue = [], [], []
    while i < len(p) and j < len(e):
        if abs(e[j] - p[i]) <= W:
            pr.append((i, j)); i += 1; j += 1
        elif e[j] < p[i]:
            ue.append(j); j += 1
        else:
            up.append(i); i += 1
    return pr, up + list(range(i, len(p))), ue + list(range(j, len(e)))


def compare(exp, log, nl, t_end, song, chk, ptol=1, win=None):
    """Prints the per-line report; returns the FAIL reasons ([] = ok). win (s3p8 --window T): the log may end before
    t_end (the next command): it must reach the model's last row before t_end - EDGE; line ends there not required."""
    why, cut = [], t_end - EDGE                             # rows at or past t_end: not compared
    last = max((r["tick"] for r in log), default=-1)
    if win:
        need = max((x[0] for x in exp if x[0] < cut), default=-1)
        if last < need - W:
            why.append(f"log ends at tick {last} < the model's last row {need} (window {t_end})")
        late = [r for r in log if r["line"] < nl and r["tick"] > t_end + EDGE]
        if t_end < win and late:                            # a one-shot song: nothing of its lines past its END
            why.append(f"one-shot: {len(late)} rows of its lines after its END {t_end} (first tick {late[0]['tick']})")
    elif last < t_end - 1:
        why.append(f"log ends at tick {last} < window {t_end}")
    tot = [0, 0]
    for k in list(range(nl)) + [FF]:
        nm = "fx" if k == FF else f"line {k}"
        P = [x for x in exp if x[1] == k and x[3] != LINEEND and x[0] < t_end]
        E = [(r["tick"], k, r["ch"], r["event"], r["sample"], r["period"]) for r in log
             if r["line"] == k and r["event"] != LINEEND and r["tick"] < t_end]
        cols, bad = [], []
        for ev, lab in ((KEYON, "key-on"), (CUT, "cut"), (FXCUT, "fxcut"), (RESUME, "resume"), (END, "end")):
            pe, ee = [x for x in P if x[3] == ev], [x for x in E if x[3] == ev]
            pr, up, ue = pair([x[0] for x in pe], [x[0] for x in ee])
            up = [i for i in up if pe[i][0] < cut]
            ue = [j for j in ue if ee[j][0] < cut]
            late = [ee[j][0] - pe[i][0] for i, j in pr if abs(ee[j][0] - pe[i][0]) > 1]
            ne, np_ = len(pr) + len(ue), len(pr) + len(up)
            cols.append(f"{lab} {ne}/{np_}")
            if up or ue:
                bad.append(f"{lab} {ne}/{np_}" + (f" ({len(up)} missing)" if up else "") + (f" ({len(ue)} extra)" if ue else ""))
            if late:
                bad.append(f"{lab} tick off x{len(late)} (max {max(late, key=abs):+d})")
            if ev != KEYON:
                continue
            tot[0] += len(pr)
            tot[1] += len(pe)
            cols.append(f"matched {len(pr)}")
            two = [(ee[j], pe[i]) for i, j in pr if FF not in (ee[j][2], pe[i][2])]
            chm = [(a, b) for a, b in two if a[2] != b[2]]
            one = [(a, b) for a, b in ((ee[j], pe[i]) for i, j in pr) if (a[2] == FF) != (b[2] == FF)]
            ce, cp = [j for _, j in pr] + ue, [i for i, _ in pr] + up      # the compared rows (as ne / np_)
            dre, drp = sum(1 for j in ce if ee[j][2] == FF), sum(1 for i in cp if pe[i][2] == FF)
            cols += [f"start>1 {len(late)}", f"ch {len(chm)}", f"dropped {dre}/{drp}"]
            if chm:
                bad.append(f"channel x{len(chm)} (first tick {chm[0][1][0]}: engine {chm[0][0][2]}, pack {chm[0][1][2]})")
            if one or dre != drp:
                eo = sum(1 for a, b in one if a[2] == FF)
                bad.append(f"dropped {dre}/{drp} (engine only x{eo}, pack only x{len(one) - eo}"
                           + (f", first tick {one[0][1][0]})" if one else ")"))
            if chk:
                ok2 = [(ee[j], pe[i]) for i, j in pr if ee[j][2] != FF and pe[i][2] != FF]
                sm = sum(1 for a, b in ok2 if a[4] != b[4])
                pm = sum(1 for a, b in ok2 if a[4] == b[4] and abs(a[5] - b[5]) > ptol)
                cols.append(f"smp {sm} per {pm}")
                if sm or pm:
                    bad.append(f"sample x{sm} period x{pm}")
            if up and k != FF:                              # a loop the engine did not take?
                first = next((x[0] for x in exp if x[1] == k and x[3] == LINEEND), None)
                if first is not None and all(pe[i][0] >= first for i in up) and not any(x[0] >= first for x in ee):
                    bad.insert(0, f"loop missing ({len(up)} key-ons after tick {first})")
        print(f"{nm:8s} " + "  ".join(cols))
        why += [f"{nm}: {b}" for b in bad]
    pend = {}                                               # line ends: the song's length
    for k in range(nl):
        pe = [x[0] for x in exp if x[1] == k and x[3] == LINEEND]
        ee = [r["tick"] for r in log if r["line"] == k and r["event"] == LINEEND and r["tick"] <= t_end * 1.01 + EDGE]
        ee = ee[:len(pe)]                                   # later ones: the next pass, past the window
        err = [abs(a - b) / b for a, b in zip(ee, pe) if b]
        if len(ee) < len([x for x in pe if x < cut]) if win else len(ee) < len(pe):
            why.append(f"line {k}: line ends {len(ee)}/{len(pe)}")
        if err and max(err) > 0.001:
            why.append(f"line {k}: line end off {100 * max(err):.2f} %")
        if ee:
            pend[k] = ee[0]
    eng = max(pend.values()) if pend else None
    print(f"length   engine {eng} pack {song} ticks" + (f" ({100 * abs(eng - song) / song:.3f} %)" if eng and song else "")
          + f"; key-ons matched {tot[0]}/{tot[1]}; window {t_end} ticks")
    if eng is None:
        if not (win and not any(x[3] == LINEEND and x[0] < cut for x in exp)):   # --window T before every line's end: no length
            why.append("no line ends (event 6) logged")
    elif song and abs(eng - song) / song > 0.001:
        why.append(f"length {eng}/{song} ticks ({100 * abs(eng - song) / song:.2f} %)")
    return why


def main(argv):
    a, opt = list(argv), {}
    for key in ("--fx", "--carry", "--set", "--ticks", "--window", "--rate", "--ptol", "--model"):
        if key in a:
            i = a.index(key)
            opt[key] = a[i + 1]
            del a[i:i + 2]
    if not a:
        print(__doc__)
        return 2
    cmd = a[0].lower().lstrip("$")
    st = read_set(opt["--set"]) if "--set" in opt else None
    if st and st["cmap"][int(cmd, 16)] == FF:
        print(f"cmpplay: FAIL (${cmd.upper()} not in the set)")
        return 1
    fxc = read_fx(opt["--fx"]) if "--fx" in opt else []
    cy = [tuple(int(v) for v in x.split(":")) + (0,) for x in opt.get("--carry", "").split(",") if x]
    if any(t >= 0 for t, _, _ in cy):
        print("cmpplay: FAIL (--carry T must be < 0: an effect inside the song belongs in --fx)")
        return 2
    fxc = sorted(cy + fxc, key=lambda e: e[0])
    if "--window" in opt and "--ticks" in opt:
        print("cmpplay: FAIL (--window and --ticks together: --window T replaces --ticks)")
        return 2
    win = int(opt["--window"]) if "--window" in opt else None
    exp, nl, t_end, song = model(cmd, fxc, st, int(opt["--ticks"]) if "--ticks" in opt else None, opt.get("--rate"), win)
    if win:
        print(f"window   {win} -> {t_end} ticks ({'one-shot: stops at its END' if t_end < win else 'to T'}),"
              f" {t_end / song:.2f} x the song's {song}; sides {INFO.get('sides')}")
    if "--model" in opt:
        write_log(opt["--model"], exp, cmd)
        print(f"cmpplay: model ${cmd.upper()} {len(exp)} entries, {nl} lines, window {t_end} ticks -> {opt['--model']}")
        return 0
    why = []
    log = segment(read_log(a[1]), cmd, why)
    why += compare(exp, log, nl, t_end, song, st is not None, int(opt.get("--ptol", 1)), win)
    print("cmpplay: ok" if not why else f"cmpplay: FAIL ({'; '.join(why[:6])}{'; ...' if len(why) > 6 else ''})")
    return 1 if why else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
