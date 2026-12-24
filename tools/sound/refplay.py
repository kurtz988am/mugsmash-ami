#!/usr/bin/env python3
"""Reference Paula player (M5 phase B, b1p): stream lines + instruments (+ OKI effects) -> stereo WAV.

Paula model (HRM): 4 channels, AUD0/AUD3 left, AUD1/AUD2 right; 8-bit signed, zero-order hold for `period`
colour clocks (box-filtered exactly into the 44,100 Hz output); volume 0..64 linear; attack once then loop;
a new note cuts the old one; period >= 124 (clamped, counted). Key-off = the note stops (no release).
"""
import json, os, sys, wave
from pathlib import Path
import numpy as np

M = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(M / "tools/sound"))
import songs  # noqa: E402

PAULA = 3546895
FS = 44100
TICK_HZ = 99.87569754464286
ENV_ON = os.environ.get("REFPLAY_ENV", "1") != "0"     # b1k7 switch: 0 = ignore the instruments' env_vol
PMIN = 124


class Sample:
    def __init__(self, data, loop_start=0, loop_len=0, period=0, ref_pitch=0, gain=1.0):
        x = data.astype(np.float64) / 128.0
        self.x, self.ls, self.ll = x, loop_start, loop_len
        self.S = np.concatenate([[0.0], np.cumsum(x)])          # S[k] = sum x[0:k]
        self.period, self.ref, self.gain = period, ref_pitch, gain
        self.lsum = self.S[loop_start + loop_len] - self.S[loop_start] if loop_len else 0.0
        self.trem = None                                         # b1x: (hz, db, wave) from the index
        self.env = None                                          # b1k7: env_vol (0..64 per tick) from the index

    def integ(self, p):
        """Integral of the held signal from position 0 to p (sample units), loop unrolled; silence after a one-shot."""
        p = np.asarray(p, dtype=np.float64)
        n = len(self.x)
        if self.ll:
            beyond = p >= self.ls
            q = np.where(beyond, p - self.ls, 0.0)
            k = np.floor(q / self.ll)
            r = q - k * self.ll
            pp = np.where(beyond, self.ls + r, p)
            base = np.where(beyond, k * self.lsum, 0.0)
        else:
            pp, base = np.minimum(p, n), 0.0
        i = np.minimum(np.floor(pp).astype(np.int64), n - 1)
        return base + self.S[i] + (pp - i) * self.x[i]


def load_instr(rate):
    d = M / "build/m5/instr" / str(rate)
    idx = json.load(open(d / "index.json"))
    songs.idmap_check(idx, f"build/m5/instr/{rate}")          # b1k8: staleness guard
    out = {}
    for s in idx["samples"]:
        raw = np.frombuffer(open(d / s["file"], "rb").read(), dtype=np.int8)
        ll = s["loop_len"] if s["kind"] == "loop" else 0
        smp = Sample(raw, s["loop_start"], ll, s["period"], s["ref_pitch"], s["gain"])
        if s.get("trem_db"):
            smp.trem = (s["trem_hz"], s["trem_db"], s["trem_wave"])
        if s.get("env_vol") and ENV_ON:
            smp.env = np.asarray(s["env_vol"], dtype=np.float64) / 64.0
        out[(s["id"], s["octave"])] = smp
    return out


def loop_part(smp, d):
    """b1k8 a3: the sample's loop part as a looping sample (Paula AUDxLC / AUDxLEN set to the loop), its envelope
    continued from tick d after key-on (the resumed note's current level; the tremolo phase restarts)."""
    x = smp.x[smp.ls:smp.ls + smp.ll]
    s = Sample(x * 128.0, 0, len(x), smp.period, smp.ref, smp.gain)   # Sample() scales by 1/128
    s.trem = smp.trem
    if smp.env is not None:
        s.env = smp.env[min(int(d), len(smp.env) - 1):]
    return s


def pick(instr, iid, pitch):
    o = pitch // 12
    if (iid, o) in instr:
        return instr[(iid, o)]
    octs = sorted(k[1] for k in instr if k[0] == iid)
    return instr[(iid, min(octs, key=lambda a: abs(a - o)))] if octs else None


def slide(a, b, d, n):
    if not d or a == b:
        return b
    return min(b, a + n * d) if b > a else max(b, a - n * d)


def pitch_at(e, n):
    """Pitch in 1/64 semitone n ticks after key-on (porta and legato changes as songc)."""
    cur, t0, pr = e["pitch"] * 64 + e["kf"], 0, e["porta"]
    for c in e["changes"]:
        if c["dt"] <= n:
            cur, t0, pr = c["note"] * 64 + c["kf"], c["dt"], c["porta"]
    if pr:
        return int(slide(pr["from"], pr["to"], pr["per_tick"], n - t0))
    return cur


class Channel:
    def __init__(self, nsamp):
        self.y = np.zeros(nsamp)
        self.clamped = 0

    def play(self, smp, vol, t_on, t_end, pfun=None, period=None):
        """Play smp from t_on to t_end (s) at volume vol (0..64); pfun(tick) -> period, or a fixed period."""
        n0, n1 = int(round(t_on * FS)), min(len(self.y), int(round(t_end * FS)))
        if n1 <= n0 or smp is None or vol <= 0:
            return
        t = (np.arange(n0, n1 + 1) / FS) - t_on                # output sample boundaries, s after key-on
        if smp.trem:                # b1x fix 2: tremolo = one Paula volume step per tick
            import instr as _I
            tk = np.floor(t[:-1] * TICK_HZ)
            vol = np.round(vol * _I.trem_factor(tk / TICK_HZ, *smp.trem))
        if smp.env is not None:     # b1k7: the decay envelope = one Paula volume step per tick
            tk = np.minimum(np.floor(t[:-1] * TICK_HZ).astype(np.int64), len(smp.env) - 1)
            vol = np.round(vol * smp.env[tk])
        if pfun is None:
            per = np.full(len(t) - 1, float(period))
        else:
            ticks = np.floor(t[:-1] * TICK_HZ).astype(np.int64)
            uniq = np.unique(ticks)
            pmap = {int(k): pfun(int(k)) for k in uniq}
            per = np.array([pmap[int(k)] for k in ticks], dtype=np.float64)
        low = per < PMIN
        if low.any():
            self.clamped += 1
            per = np.maximum(per, PMIN)
        rate = PAULA / per / FS                                 # samples advanced per output sample
        p = np.concatenate([[0.0], np.cumsum(rate)])
        I = smp.integ(p)
        self.y[n0:n1] += np.diff(I) / rate * (vol / 64.0)


def note_period(smp, e):
    def f(n):
        p = pitch_at(e, n)
        return round(smp.period * 2 ** ((smp.ref * 64 - p) / 768.0))
    return f


def expand(line, t_end_tick):
    """Absolute events of a decoded line, looped until t_end_tick (intro + loops)."""
    evs = list(line["events"])
    out = [dict(e) for e in evs if e["on"] < t_end_tick]
    lt, et = line["loop_tick"], line["end_tick"]
    if lt is None or et is None or et <= lt:
        return out
    loop = [e for e in evs if lt <= e["on"] < et]
    k = 1
    while loop and et + (k - 1) * (et - lt) < t_end_tick:
        off = k * (et - lt)
        out += [dict(e, on=e["on"] + off) for e in loop if e["on"] + off < t_end_tick]
        k += 1
    return out


def render_line(ch, line, instr, gmax, t_end_tick, instr_db=None):
    evs = expand(line, t_end_tick)
    for i, e in enumerate(evs):
        smp = pick(instr, e["instr"], e["pitch"])
        if smp is None:
            continue
        nxt = evs[i + 1]["on"] if i + 1 < len(evs) else t_end_tick
        off = min(e["on"] + e["len"], nxt, t_end_tick)
        vol = round(e["vol"] * smp.gain / gmax * 10 ** ((instr_db or {}).get(e["instr"], 0.0) / 20))
        ch.play(smp, vol, e["on"] / TICK_HZ, off / TICK_HZ, pfun=note_period(smp, e))


def write_wav(path, left, right):
    a = np.stack([left, right], axis=1) * 32767.0
    peak = np.abs(a).max() if a.size else 0
    clip = int((np.abs(a) > 32767).sum())
    a = np.clip(np.round(a), -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(FS)
        w.writeframes(a.tobytes())
    return peak / 32767.0, clip


# ---------------------------------------------------------------- effects (OKI phrases)
OKI_ATT_DB = [0.0, -3.2, -6.0, -9.2, -12.0, -14.5, -18.0, -20.5, -24.0]   # MSM6295 datasheet (HRM-like)
_FX = {}


def fx_sample(phrase, rate):
    """OKI phrase decoded (tools/assets/oki.py) at 8,500 Hz, or resampled (tools/sound/resample.py); int8."""
    key = (phrase, rate)
    if key not in _FX:
        sys.path.insert(0, str(M / "tools/assets"))
        import oki
        from resample import resample
        if "rom" not in _FX:
            _FX["rom"] = oki.load_oki_rom()
            _FX["ph"] = {q["id"]: q for q in oki.parse_phrases(_FX["rom"])}
        q = _FX["ph"].get(phrase)
        if q is None:
            _FX[key] = None
        else:
            x = oki.decode(_FX["rom"], q["start"], q["end"]).astype(np.float64)
            if rate != oki.NATIVE_RATE:
                x = resample(x, oki.NATIVE_RATE, rate)
            per = round(PAULA / rate)
            _FX[key] = Sample(oki.to_s8(x), 0, 0, per, 0, 1.0)
    return _FX[key]


def set_fx_rates(report):
    """b1m2: {raw phrase id: Hz} from a setbuild report's phrase lines (dups mapped as setbuild); absent -> 0."""
    sys.path.insert(0, str(M / "tools/sound"))
    import setbuild
    _, dups, _ = setbuild.load_phrases()
    per = {int(f[2]): int(f[6]) for f in (ln.split() for ln in open(report)) if f and f[0] == "phrase"}
    return {i: (PAULA / per[dups.get(i, i)] if dups.get(i, i) in per else 0) for i in range(256)}


def read_fx(path):
    """Command list: time_s <tab> phrase <tab> att (header line allowed)."""
    out = []
    for r in open(path):
        f = r.split()
        if f and f[0][0].isdigit():
            out.append((float(f[0]), int(f[1]), int(f[2]) if len(f) > 2 else 0))
    return out


def alloc_fx(starts, rate, level, t_end_s, fx_vol=64, fx_rates=None):
    """Effect channel allocation -> [(aud, t_on, t_off, sample, vol, phrase)], cuts (both busy)."""
    chans = {2: None, 3: None}                                   # aud -> [t_on, t_off, idx]
    out, cuts, side = [], 0, 0
    for t, ph, att in starts:
        if t >= t_end_s:
            break
        if fx_rates is not None and not fx_rates.get(ph):        # b1m2: a set's phrase rates; absent -> not played
            continue
        smp = fx_sample(ph, fx_rates[ph] if fx_rates is not None else rate)
        if smp is None:
            continue
        dur = len(smp.x) * smp.period / PAULA
        free = [a for a in (2, 3) if chans[a] is None or chans[a][1] <= t]
        if level in ("L0", "L1", "L2"):                          # L0/L1/L2: AUD2 (right) first, AUD3 second
            order = [2, 3]
        else:                                                    # "22": first choice alternates sides
            order = [2, 3] if side == 0 else [3, 2]
            side ^= 1
        pick_a = next((a for a in order if a in free), None)
        if pick_a is None:                                       # both busy, as the engine (design 8): the same
            cuts += 1                                            # phrase retriggers, else the least time left (tie AUD2)
            pick_a = next((a for a in (2, 3) if chans[a][3] == ph), None)
            pick_a = pick_a if pick_a is not None else min((2, 3), key=lambda a: chans[a][1])
            j = chans[pick_a][2]
            out[j] = out[j][:2] + (t,) + out[j][3:]
        vol = min(64, round(fx_vol * 10 ** (OKI_ATT_DB[min(att, 8)] / 20)))
        chans[pick_a] = [t, t + dur, len(out), ph]
        out.append((pick_a, t, min(t + dur, t_end_s), smp, vol, ph))
    return out, cuts


# ---------------------------------------------------------------- song render
def intervals_mask(iv, nsamp):
    m = np.zeros(nsamp, dtype=bool)
    for a, b in iv:
        m[int(round(a * FS)):int(round(b * FS))] = True
    return m


def render_line3_shared(ch, line, instr, gmax, t_end, fx_iv, stats, instr_db=None):
    """L2: line 3 on AUD3; an effect on AUD3 cuts it; it comes back at its next note start after the effect."""
    evs = expand(line, t_end)
    want, got = [], []
    for i, e in enumerate(evs):
        smp = pick(instr, e["instr"], e["pitch"])
        nxt = evs[i + 1]["on"] if i + 1 < len(evs) else t_end
        a, b = e["on"] / TICK_HZ, min(e["on"] + e["len"], nxt, t_end) / TICK_HZ
        want.append((a, b))
        if smp is None or any(x <= a < y for x, y in fx_iv):
            continue
        b = min([b] + [x for x, y in fx_iv if a < x < b])
        got.append((a, b))
        ch.play(smp, round(e["vol"] * smp.gain / gmax * 10 ** ((instr_db or {}).get(e["instr"], 0.0) / 20)), a, b,
                pfun=note_period(smp, e))
    n = len(ch.y)
    w, g = intervals_mask(want, n), intervals_mask(got, n)
    stats["line3_on_aud3_pct"] = round(100 * g.mean(), 1)
    stats["line3_silenced_by_fx_pct"] = round(100 * (w & ~g).mean(), 1)
    stats["line3_wants_pct"] = round(100 * w.mean(), 1)


def biquad_lp(x, fc, q=0.7071):
    w0 = 2 * np.pi * fc / FS
    al = np.sin(w0) / (2 * q); c = np.cos(w0)
    b = np.array([(1 - c) / 2, 1 - c, (1 - c) / 2]) / (1 + al)
    a1, a2 = -2 * c / (1 + al), (1 - al) / (1 + al)
    y = np.zeros_like(x); x1 = x2 = y1 = y2 = 0.0
    for i in range(len(x)):                                      # plain loop: ~1 s per minute of audio
        v = b[0] * x[i] + b[1] * x1 + b[2] * x2 - a1 * y1 - a2 * y2
        x2, x1, y2, y1 = x1, x[i], y1, v
        y[i] = v
    return y


def line_correction(cmd, level, mode="lower"):
    """b1m3: per-line dB from build/m5/linebal/<cmd>.json (linebal.py measure); "lower" = minus their max (no line
    raised), "match" = as measured (energy-preserving), "off"/None = []."""
    if isinstance(mode, (list, tuple)):                                           # explicit dB per line
        return list(mode)
    f = M / f"build/m5/linebal/{cmd}.json"
    if mode in (None, "off") or level not in ("L1", "L2") or not f.exists():
        return []
    d = json.loads(f.read_text())[level]
    return [round(v - max(d), 3) for v in d] if mode == "lower" else list(d)


def render(cmd, level, irate, fxrate, fx=None, oneshot=None, led=False, max_s=90.0, music_gain=True, fx_vol=64, music_trim_db=0.0, fx_rates=None, pack_db=None,
           line_bal=None, instr_db=None):
    """b1m2: level "L0" = no music (effects alone, the song gives the length); fx_rates {phrase: Hz} (set_fx_rates)."""
    stats = {"cmd": cmd, "level": level, "rates": f"{irate},{fxrate}"}
    lines = songs.decode(open(M / f"build/m5/streams/{cmd}.bin", "rb").read())
    instr = load_instr(irate)
    used = {e["instr"] for ln in lines for e in ln["events"]}
    gmax = max([s.gain for k, s in instr.items() if k[0] in used] or [1.0])
    loud = max([e["vol"] * s.gain / gmax for ln in lines for e in ln["events"]
                for s in [pick(instr, e["instr"], e["pitch"])] if s is not None] or [64.0])
    stats["music_gain"] = round(64.0 / loud, 4) if music_gain else 1.0       # loudest note -> Paula vol 64
    stats["fx_vol"], stats["music_trim_db"] = fx_vol, music_trim_db                # trim: balance.py
    stats["music_gain"] = round(stats["music_gain"] * 10 ** (music_trim_db / 20), 4)
    gmax = gmax / stats["music_gain"]
    t_end = min(max(ln["end_tick"] or 0 for ln in lines), int(max_s * TICK_HZ))
    if oneshot:
        smp = Sample(np.frombuffer(open(oneshot, "rb").read(), dtype=np.int8), 0, 0, round(PAULA / 8000))
        t_end = min(int(max_s * TICK_HZ), int(len(smp.x) * smp.period / PAULA * TICK_HZ) + 1)
    nsamp = int(t_end / TICK_HZ * FS) + 1
    t_end_s = t_end / TICK_HZ
    stats["seconds"] = round(nsamp / FS, 2)
    ldb = line_correction(cmd, level, line_bal)
    gl = lambda k: gmax / 10 ** ((ldb[k] if k < len(ldb) else 0.0) / 20)       # b1m3: per-line level
    stats["line_bal"], stats["line_db"] = line_bal or "off", ldb
    if instr_db:
        stats["instr_db"] = {str(k): v for k, v in instr_db.items()}
    if level == "all":
        chs = [Channel(nsamp) for _ in lines]
        for c, ln in zip(chs, lines):
            render_line(c, ln, instr, gmax, t_end)
        L = sum(c.y for c in chs[0::2]); R = sum(c.y for c in chs[1::2])
        k = max(2, len(chs[0::2]))
        left, right, aud = L / k, R / k, chs
        stats["lines"] = len(lines)
    elif level == "pack":                        # b1k: per-note packing of all lines (tools/sound/pack.py)
        import pack
        aud = [Channel(nsamp) for _ in range(4)]
        pl = pack.load(cmd, irate)
        ns = pack.notes(pl, t_end)
        side, _ = pack.sides(pl, ns)
        fxn = pack.fx_notes(fx, t_end, fxrate, fx_vol) if fx else []
        stats["fx_cut"] = pack.allocate(ns, side, pack.CHANSETS[4], fxn)
        c = pack.counts(ns, side, len(pl))
        pdb = pack.line_db(cmd, len(pl), pack_db)                       # b1k2: never-raise rule + author's cuts
        stats["pack_line_db"] = pdb
        stats.update(pack_bass_lost=c["bass_dropped"] + c["bass_cut"], pack_lost_pct=round(c["lost"], 1), pack_dropped=c["dropped"], pack_notes=c["notes"],
                     pack_other_side_pct=round(c["other_pct"], 1), fx_starts=len(fxn), sides="".join(side[k] for k in range(len(pl))),
                     pack_lead_lost=c["lead_dropped"] + c["lead_cut"], pack_pin=pack.PIN, pack_lead=c["lead"], pack_bass=c["bass"],
                     pack_borrowed=c["borrowed"], pack_perc_lost=f'{c["perc_lost"]}/{c["perc_notes"]}')   # b1k3 / b1k4
        stats.update(pack_percopt=pack.PERCOPT, pack_percprot=pack.PERCPROT, pack_resumed=c["resumed"], pack_perc_cut_by=c["perc_cut_by"])  # b1k8
        stats.update(pack_line_lost_pct=c.get("line_lost_pct"), pack_lead_lost_pct=round(c.get("lead_lost_pct", 0.0), 1), pack_leads=c["leads"], pack_lead_selfcut=c["lead_selfcut"], pack_lead_sat=c["lead_sat"],   # b1k9
                     fx_dropped=sum(1 for f in fxn if "end" not in f))
        stats.update(pack_leadset=pack.LEADSET, pack_harm=c["harm"], pack_harm_dropped=c["harm_dropped"],   # b1k10
                     pack_harm_cut=c["harm_cut"], pack_harm_resumed=c["harm_resumed"], pack_lead_resumed=c["lead_resumed"])
        stats.update(pack_tune=c["tune"], pack_tune_lost=c["tune_lost"])                 # b1k11
        for n in ns:
            if n.get("end") is None or n["end"] <= n["on"]:
                continue
            e = n["ev"]
            smp = pick(instr, e["instr"], e["pitch"])
            if smp is not None and n.get("gaps"):          # b1k8 a3: [on, gap0), then the loop part after each hit
                v, pf = round(e["vol"] * smp.gain / gmax * 10 ** (pdb[n["line"]] / 20)), note_period(smp, e)
                g = n["gaps"]
                aud[n["ch"]].play(smp, v, n["on"] / TICK_HZ, g[0][0] / TICK_HZ, pfun=pf)
                for i, (g0, g1) in enumerate(g):
                    stop = g[i + 1][0] if i + 1 < len(g) else n["end"]
                    if not smp.ll:
                        stats["pack_resumed_silent"] = stats.get("pack_resumed_silent", 0) + 1; break
                    aud[n["ch"]].play(loop_part(smp, g1 - n["on"]), v, g1 / TICK_HZ, stop / TICK_HZ,
                                      pfun=lambda k, pf=pf, d=g1 - n["on"]: pf(k + d))
            elif smp is not None:
                aud[n["ch"]].play(smp, round(e["vol"] * smp.gain / gmax * 10 ** (pdb[n["line"]] / 20)), n["on"] / TICK_HZ, n["end"] / TICK_HZ,
                                  pfun=note_period(smp, e))
        for f in fxn:
            if f.get("end", 0) > f["on"]:
                aud[f["ch"]].play(f["smp"], f["vol"], f["on"] / TICK_HZ, f["end"] / TICK_HZ, period=f["smp"].period)
        stats["fx_right"] = sum(1 for f in fxn if f.get("ch") in (1, 2))
        stats["fx_left"] = sum(1 for f in fxn if f.get("ch") in (0, 3))
        left, right = (aud[0].y + aud[3].y) / 2, (aud[1].y + aud[2].y) / 2
    else:
        aud = [Channel(nsamp) for _ in range(4)]
        if oneshot:
            aud[0].play(smp, 64, 0, t_end_s, period=smp.period)
            aud[1].play(smp, 64, 0, t_end_s, period=smp.period)
        else:
            for k in range(min(2, len(lines)) if level != "L0" else 0):
                render_line(aud[k], lines[k], instr, gl(k), t_end, instr_db)
        fxl, cuts = alloc_fx(read_fx(fx), fxrate, level, t_end_s, fx_vol, fx_rates) if fx else ([], 0)
        stats["fx_starts"], stats["fx_cut"] = len(fxl), cuts
        stats["fx_right_aud2"] = sum(1 for f in fxl if f[0] == 2)
        stats["fx_left_aud3"] = sum(1 for f in fxl if f[0] == 3)
        for a, t0, t1, s, v, ph in fxl:
            aud[a].play(s, v, t0, t1, period=s.period)
        if level == "L2" and len(lines) > 2 and not oneshot:
            render_line3_shared(aud[3], lines[2], instr, gl(2), t_end,
                                [(t0, t1) for a, t0, t1, *_ in fxl if a == 3], stats, instr_db)
        left, right = (aud[0].y + aud[3].y) / 2, (aud[1].y + aud[2].y) / 2
    if led:
        left, right = biquad_lp(left, 3300.0), biquad_lp(right, 3300.0)
    stats["clamped124"] = sum(c.clamped for c in aud)
    return left, right, stats


def storm(run, out, win=60.0):
    """Busiest `win` s (most effect starts) of build/sound/log/<run>/oki.tsv -> command list (time from 0, phrase, att)."""
    sys.path.insert(0, str(M / "tools/analysis"))
    from sound_inventory import oki_starts
    rows = [r.rstrip("\n").split("\t") for r in open(M / "build/sound/log" / run / "oki.tsv")][1:]
    st, _ = oki_starts(rows)
    ded, last = [], {}
    for t, f, ph, m, att in st:                    # the driver writes each start pair twice (sound_latch rule)
        if (ph, m) in last and t - last[(ph, m)] < 0.010:
            continue
        last[(ph, m)] = t
        ded.append((t, ph, att))
    ts = np.array([d[0] for d in ded])
    cnt = np.searchsorted(ts, ts + win) - np.arange(len(ts))
    i = int(np.argmax(cnt)); t0 = ts[i]
    sel = [d for d in ded if t0 <= d[0] < t0 + win]
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w") as f:
        f.write(f"# {run} oki.tsv window {t0:.3f}-{t0 + win:.3f} s, {len(sel)} starts (of {len(ded)})\ntime\tphrase\tatt\n")
        for t, ph, att in sel:
            f.write(f"{t - t0:.4f}\t{ph}\t{att}\n")
    print(f"{out}: window {t0:.1f} s, {len(sel)} starts of {len(ded)}, {len(set(d[1] for d in sel))} phrases; "
          f"mean {len(ded) / (ts[-1] - ts[0]) * win:.0f} per {win:.0f} s")


def main(argv):
    if argv and argv[0] == "storm":
        return storm(argv[1], argv[2])
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd")
    ap.add_argument("out")
    ap.add_argument("--no-music-gain", action="store_true", help="old scale: vol x gain / max gain (no per-song gain)")
    ap.add_argument("--fx-vol", type=float, default=64, help="Paula volume of an effect at OKI att 0")
    ap.add_argument("--music-trim-db", type=float, default=0.0, help="added to the music gain (balance.py)")
    ap.add_argument("--level", default="L2", choices=["L0", "L1", "L2", "22", "all", "pack"])
    ap.add_argument("--fx-set", help="b1m2: a set report (setbuild .txt): phrase rates from its periods")
    ap.add_argument("--fx", help="effect command list (time phrase att), see `storm`")
    ap.add_argument("--rates", default="11025,8500", help="instrument dir rate, effect rate")
    ap.add_argument("--oneshot", help="play this 8-bit raw (8,000 Hz nominal) on AUD0 + AUD1 instead of the lines")
    ap.add_argument("--led", action="store_true", help="LED filter on (2-pole low-pass 3.3 kHz)")
    ap.add_argument("--max-s", type=float, default=90.0)
    ap.add_argument("--line-bal", default="lower", choices=["lower", "match", "off"],
                    help="b1m3: per-line level from build/m5/linebal/<cmd>.json; off = old behaviour")
    a = ap.parse_args(argv)
    ir, fr = (int(v) for v in a.rates.split(","))
    left, right, st = render(a.cmd, a.level, ir, fr, a.fx, a.oneshot, a.led, a.max_s, not a.no_music_gain, a.fx_vol, a.music_trim_db,
                            set_fx_rates(a.fx_set) if a.fx_set else None, line_bal=a.line_bal)   # s2f2: was positional = pack_db
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    st["peak"], st["clip"] = write_wav(out, left, right)
    st["peak"] = round(float(st["peak"]), 3)
    print(json.dumps(st))
    return st


if __name__ == "__main__":
    main(sys.argv[1:])
