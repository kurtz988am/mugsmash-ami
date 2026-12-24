#!/usr/bin/env python3
"""Instrument samples for the Amiga port (M5 phase B, stage 3).

  tools/.venv/bin/python tools/sound/instr.py tlcheck [cmd_hex ...]   # TL model vs MAME's YM logs

TL model (driver routines $09E6/$0A10 key/expression scaling, $097B/$09DC volume), READ from the Z80
listing: per operator i (register order $60/$68/$70/$78), with c = patch extra[i], f = patch extra[4+i]:
  ks   = ((T0F[(note>>1) + (64 if c&$80)] -> two T0E lookups with c&$0F) >> 3) & $1F
  t    = clip7F(base_tl + ks)
  ex   = T0E[(rlc(expr*2 or ~expr*2) & $F0) | f&$0F] >> 4, halved if f bit 7 clear; negated if expr >= 64
  tl36 = clip7F(ex + (16 if f&$80 else 8) + t)
  TL   = tl36 + ((255 - 2*L) >> 2) if f&$80 (L = vol - master, master taken as 0; tremolo term taken as 0)
T0E/T0F are the tables at Z80 $0E00/$0F00, read from the user's ROM at run time (never stored).
"""
from __future__ import annotations

import json
import shutil
import os
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools" / "analysis"))
sys.path.insert(0, str(ROOT / "tools" / "sound"))


@lru_cache(None)
def z80() -> bytes:
    import roms
    return bytes(roms.load_regions()["audiocpu"])


@lru_cache(None)
def patches() -> list[dict]:
    pj = json.loads((ROOT / "build" / "sound" / "patches.json").read_text())
    return [pj[k] for k in sorted(pj, key=lambda k: int(k, 16))]


def _clip(x: int) -> int:
    return 0x7F if x > 0xFF or x & 0x80 else x


def op_tl(p: dict, i: int, note: int, vol: int = 127, expr: int = 127, master: int = 0) -> int:
    z, ex = z80(), p["extra"]
    c, f = ex[i], ex[4 + i]
    a = ((note & 0xFF) >> 1) + (0x40 if c & 0x80 else 0)
    d = z[0x0F00 + (a & 0xFF)]
    b = z[0x0E00 + ((d & 0xF0) | (c & 0x0F))]
    a2 = (z[0x0E00 + (((d << 4) & 0xF0) | (c & 0x0F))] >> 4) & 0x0F
    t = _clip(((((a2 + b) & 0xFF) >> 3) & 0x1F) + p["ops"][i]["tl"])
    B = (expr * 2) & 0xFF
    a = B if B & 0x80 else (~B) & 0xFF
    a = ((a << 1) | (a >> 7)) & 0xFF
    v = (z[0x0E00 + ((a & 0xF0) | (f & 0x0F))] >> 4) & 0x0F
    e = 16
    if not f & 0x80:
        v, e = (v >> 1) & 7, 8
    if B & 0x80:
        v = -v
    tl = _clip(((v + e) & 0xFF) + t)
    if f & 0x80:
        L = max(0, vol - master)
        L = min(L, 0x7F)
        tl = (tl + (((255 - 2 * L) & 0xFF) >> 2)) & 0xFF
    return tl & 0x7F


def tls(p: dict, note: int, vol: int = 127, expr: int = 127) -> list[int]:
    return [op_tl(p, i, note, vol, expr) for i in range(4)]


def tlcheck(cmds: list[str]) -> None:
    import sound_ymlog as yl
    tot = Counter()
    for cmd in cmds:
        s = json.loads((ROOT / "build" / "m5" / "events" / f"cmd_{cmd}.json").read_text())
        trig, rows = yl.load_log(ROOT / "build" / "sound" / f"ym_{cmd}.log")
        regs, tick, ons = [0] * 256, -1, []
        for t, r, v in rows:
            regs[r] = v
            if t < trig:
                continue
            if r == 0x14:
                tick += 1
            elif r == 0x08 and v & 0x78:
                ch = v & 7
                ons.append((tick, ch, regs[0x28 + ch] & 0x7F, regs[0x30 + ch] >> 2,
                            tuple(regs[0x60 + 8 * k + ch] & 0x7F for k in range(4))))
        by = {}
        for n in s["notes"]:
            by.setdefault((n["ch"], n["kc"], n["kf"]), []).append(n)
        off = Counter()
        for t, ch, kc, kf, _ in ons:
            for d in range(-1, 6):
                if any(n["on"] + d == t for n in by.get((ch, kc, kf), [])):
                    off[d] += 1
        d0 = off.most_common(1)[0][0] if off else 0
        c = Counter()
        for t, ch, kc, kf, got in ons:
            cand = [n for n in by.get((ch, kc, kf), []) if abs(n["on"] + d0 - t) <= 1]
            if not cand:
                continue
            n = cand[0]
            p = patches()[n["patch"]]
            want = tls(p, n["note"], n["vol"], n["expr"])
            car = carriers(p["con"])
            for k in range(4):
                kind = "car" if k in car else "mod"
                dd = abs(want[k] - got[k])
                c[kind] += 1
                c[kind + "0"] += dd == 0
                c[kind + "1"] += dd <= 1
        for k in c:
            tot[k] += c[k]
        print(cmd, " ".join(f"{k} {100 * c[k + '0'] / max(1, c[k]):.1f}/{100 * c[k + '1'] / max(1, c[k]):.1f}% of {c[k]}"
                            for k in ("car", "mod")))
    print("ALL", " ".join(f"{k} exact {100 * tot[k + '0'] / max(1, tot[k]):.1f}% within1 "
                          f"{100 * tot[k + '1'] / max(1, tot[k]):.1f}% of {tot[k]}" for k in ("car", "mod")))


YM_RATE = 3579545 / 64
TICK_HZ = 99.875
NOTE_CODE = [0, 1, 2, 4, 5, 6, 8, 9, 10, 12, 13, 14]
BIN = ROOT / "build" / "m5" / "bin" / "ymrender"
OUT = ROOT / "build" / "m5" / "instr"


def kc_of(note: int) -> int:
    return ((note // 12) << 4 | NOTE_CODE[note % 12]) & 0x7F


@lru_cache(None)
def requests() -> dict:
    return json.loads((ROOT / "build" / "m5" / "instr_req.json").read_text())


def inst(iid: int) -> dict:
    return requests()["instruments"][iid]


def schedule(ins: dict, root: int, hold_s: float, rel_s: float = 1.0) -> str:
    """ymrender schedule: every component on its own channel, keyed at its delay, held hold_s, released."""
    w = [(0, 0x01, 0x02), (0, 0x01, 0x00), (0, 0x0F, 0x00)]
    comps = ins["components"]
    lfo_done = False
    end = 0
    for ch, c in enumerate(comps):
        p = patches()[c["patch"]]
        note = root + c["semis"]
        t0 = int(round(c["delay"] / TICK_HZ * YM_RATE))
        pw = [(r, v) for r, v in patch_writes(p, ch) if not (lfo_done and r in (0x18, 0x19, 0x1B))]
        lfo_done = True
        tl = tls(p, note)
        car = carriers(p["con"])
        pl = played_of(ins["id"], root // 12, ch) if PLAYED else None
        if pl:      # b1m1: modulators at the played (vol, expr); carriers keep the 127/127 level (the stream's
            tp = tls(p, note, *pl)          # volume byte carries the event level: songc gain_db)
            tl = [tl[k] if k in car else tp[k] for k in range(4)]
        dl = int(round(-c["level_db"] / 0.75))
        for k in range(4):
            pw.append((0x60 + 8 * k + ch, min(0x7F, max(0, tl[k] + (dl if k in car else 0)))))
        pw += [(0x28 + ch, kc_of(note)), (0x30 + ch, (c["kf"] & 0x3F) << 2), (0x08, ch)]
        w += [(0, r, v) for r, v in pw]
        w.append((t0, 0x08, 0x78 | ch))
        toff = t0 + int(round(hold_s * YM_RATE))
        w.append((toff, 0x08, ch))
        end = max(end, toff + int(round(rel_s * YM_RATE)))
    w.sort(key=lambda x: x[0])
    return "\n".join(f"{t} 0x{r:02X} 0x{v:02X}" for t, r, v in w) + f"\nend {end}\n"


PLAYED = os.environ.get("INSTR_PLAYED", "0") == "1"   # b1m1 switch (or --played); off = the b1i/b1x renders


def played_of(iid: int, octave: int, comp: int):
    """b1m1: (vol, expr) of component comp, modal by gate time (build/m5/instr/played.json, b1m1/played.py)."""
    d = _played().get(str(iid), {})
    r = d.get(str(octave)) or (next(iter(d.values())) if d else None)
    return tuple(r["comps"][comp]) if r and comp < len(r["comps"]) else None


@lru_cache(None)
def _played() -> dict:
    f = OUT / "played.json"
    return json.loads(f.read_text()) if f.exists() else {}


def patch_writes(p: dict, ch: int):
    import sound_patchrender as spr
    return spr.patch_writes(p, ch)


def ymrender(sched: str, tag: str):
    import subprocess
    import wave
    import numpy as np
    d = OUT / "work"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{tag}.txt").write_text(sched)
    subprocess.run([str(BIN), str(d / f"{tag}.txt"), str(d / f"{tag}.wav")], check=True, capture_output=True)
    with wave.open(str(d / f"{tag}.wav")) as f:
        x = np.frombuffer(f.readframes(f.getnframes()), dtype="<i2").astype(np.float64) / 32768
    return x


def render(iid: int, octave: int, hold_s: float, rate: float | None = None, rel_s: float = 1.0):
    """the instrument at its reference pitch of the octave, at YM_RATE or resampled to rate."""
    ins = inst(iid)
    root = ins["ref_pitch"][str(octave)]
    x = ymrender(schedule(ins, root, hold_s, rel_s), f"{iid}_{octave}")
    if rate:
        from resample import resample
        x = resample(x, YM_RATE, rate)
    return x


ATTACK_S, LOOP_MIN_S, LOOP_MAX_S, ONESHOT_MAX_S = 0.2, 0.03, 0.15, 0.8   # the T model (m5f2 note 2)


def env_db(x, rate: float, win_s: float = 0.01):
    import numpy as np
    n = max(1, int(rate * win_s))
    m = len(x) // n
    r = np.sqrt(np.mean(x[:m * n].reshape(m, n) ** 2, axis=1))
    return 20 * np.log10(np.maximum(r, 1e-9))


ATTACK_AUTO = os.environ.get("INSTR_ATTACK", "") == "auto"     # b1m1 switch (or --attack auto); off = 0.2 s
SETTLE_MIN_S, SETTLE_DB, SETTLE_FLUX, SETTLE_WIN_S = 0.03, 1.5, 0.15, 0.1


def settle_s(x, rate: float, lo_s: float = SETTLE_MIN_S) -> float:
    """b1m1: the attack length = the first t (10 ms steps, 0.03..0.2 s) from which, for SETTLE_WIN_S, the 10 ms RMS
    stays within +-SETTLE_DB of its value at t AND the 20 ms magnitude spectrum's distance (1 - cosine) to the
    one at t stays under SETTLE_FLUX; none -> ATTACK_S."""
    import numpy as np
    e = env_db(x, rate)
    n = int(0.02 * rate)
    win = np.hanning(n)
    spec = lambda k: np.abs(np.fft.rfft(x[int(k * 0.01 * rate):int(k * 0.01 * rate) + n] * win))
    W = int(round(SETTLE_WIN_S * 100))
    for k in range(int(round(max(lo_s, SETTLE_MIN_S) * 100)), int(round(ATTACK_S * 100))):
        if k + W >= len(e) or np.max(np.abs(e[k:k + W + 1] - e[k])) > SETTLE_DB:
            continue
        a = spec(k)
        if all(1 - float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12)) < SETTLE_FLUX
               for b in (spec(j) for j in range(k + 2, k + W + 1, 2))):
            return k / 100
    return ATTACK_S


def build(iid: int, octave: int, rate: float, attack_s: float = ATTACK_S, oneshot_max_s: float = ONESHOT_MAX_S):
    """-> dict(data int8 array, loop_start, loop_len (0 = one-shot), gain, kind, ref, hold_s, direct (float))."""
    import numpy as np
    ins = inst(iid)
    hold = min(max(ins["longest_s"], 0.6), 4.0)
    from resample import resample
    xy = render(iid, octave, hold)                          # YM rate (b1x: the level reference)
    x = resample(xy, YM_RATE, rate)
    peak = float(np.abs(x).max()) or 1.0
    e = env_db(x, rate)
    top = e.max()
    hold_n = int(hold * 100)
    above = np.nonzero(e[:hold_n] > top - 40)[0]
    last = int(above[-1]) + 1 if len(above) else hold_n
    res = {"ref": ins["ref_pitch"][str(octave)], "hold_s": hold, "direct": x, "rate": rate}
    if last < hold_n - 5:          # gone (< -40 dB for good) before the key-off: a one-shot
        n = int(min(last / 100, oneshot_max_s) * rate) & ~1
        y = x[:n].copy()
        f = min(len(y), int(0.005 * rate))
        y[len(y) - f:] *= np.linspace(1, 0, f)
        res.update(kind="oneshot", loop_start=0, loop_len=0)
    else:
        if ATTACK_AUTO:
            attack_s = settle_s(x, rate, max(c["delay"] for c in ins["components"]) / TICK_HZ + SETTLE_MIN_S)
        s0 = int(attack_s * rate) & ~1
        W = max(8, int(0.004 * rate))
        ref = x[s0 - W:s0 + W]
        best = None
        for L in range(int(LOOP_MIN_S * rate) & ~1, int(LOOP_MAX_S * rate), 2):
            seg = x[s0 + L - W:s0 + L + W]
            c = float(np.dot(ref, seg) / (np.linalg.norm(ref) * np.linalg.norm(seg) + 1e-12))
            sc = c - 0.02 * L / rate          # mild preference for short loops
            if best is None or sc > best[0]:
                best = (sc, L, c)
        _, L, c = best
        y = x[:s0 + L].copy()
        C = min(L // 2, int(0.01 * rate))
        w = np.linspace(0, 1, C)
        y[s0 + L - C:s0 + L] = y[s0 + L - C:s0 + L] * (1 - w) + x[s0 - C:s0] * w
        res.update(kind="loop", loop_start=s0, loop_len=L, corr=round(c, 4))
        res["attack_s"] = attack_s
    d = np.clip(np.round(y / peak * 127), -128, 127).astype(np.int8)
    if len(d) & 1:
        d = np.append(d, np.int8(0))
    res.update(data=d, gain=peak, gain_peak=peak)
    if res["loop_len"] and ENV_ON:       # b1k7: a loop held at the attack level gets the render's decay
        res["env_raw_db"] = round(check(res), 2)
        if res["env_raw_db"] > ENV_MIN_DB:
            res["env_vol"] = env_vol(res)
    level_trem(res, xy, x, rate)
    if res["loop_len"]:
        s0, e = res["loop_start"], res["loop_start"] + res["loop_len"]
        f = d.astype(np.float64)
        wrap = abs(f[s0] - 2 * f[e - 1] + f[e - 2])            # 2nd difference across the wrap
        inner = np.abs(np.diff(f[s0:e], 2))
        res["click_pct"] = round(max(0.0, wrap - float(np.percentile(inner, 95))) / 127 * 100, 1)
    return res


BAND_COMP = 0.5    # b1x: share (in dB) of the band-limit loss given back by the gain (1 = full RMS, overshot $0D)
TREM_MIN_DB, TREM_HOLD_S, TREM_MIN_AC, LEVEL_SPAN_S = 1.5, 0.8, 0.5, 0.5     # b1x fix 2: smaller AM is ignored; holds shorter are not measured


def trem_factor(t, hz: float, db: float, wave: str):
    """b1x: tremolo gain (linear) at t s after key-on: 1 at the top, -db dB at the bottom; square or triangle."""
    import numpy as np
    ph = (np.asarray(t, dtype=np.float64) * hz) % 1.0
    w = (ph >= 0.5).astype(np.float64) if wave == "square" else 1 - np.abs(1 - 2 * ph)   # 0 top .. 1 bottom
    return 10 ** (-db * w / 20)


def level_trem(res: dict, xy, x, rate: float) -> None:
    """b1x fix 2 + 3: the hold's AM (from the render at `rate`, 10 ms RMS) -> trem_hz/db/wave; then gain = the
    sample's scale that makes its played RMS (tremolo applied) equal the YM render's RMS (full band, YM rate) over
    the note: 0.05 s .. hold for a loop, the whole sample for a one-shot. gain_peak = the old peak gain."""
    import numpy as np
    res.update(trem_hz=0.0, trem_db=0.0, trem_wave="")
    hold = res["hold_s"]
    if res["loop_len"] and hold >= TREM_HOLD_S and not res.get("env_vol"):   # b1k7: env_vol carries the AM; the AM is measured: instr 13's is operator beating, no LFO
        e = env_db(x, rate)[25:int(hold * 100)]
        t = np.arange(len(e))
        r = e - np.polyval(np.polyfit(t, e, 2), t)        # quadratic: a slow rise / fall is not a tremolo
        pp = float(np.percentile(r, 97) - np.percentile(r, 3))
        c = r - r.mean()
        ac = np.correlate(c, c, "full")[len(c) - 1:] / max(1e-12, float(np.dot(c, c)))
        hi = min(150, len(ac) // 2)                         # at least two periods in the window
        lag = int(np.argmax(ac[15:hi]) + 15) if hi > 16 else 0
        if pp >= TREM_MIN_DB and lag and ac[lag] > TREM_MIN_AC:
            lo, top = np.percentile(r, 3), np.percentile(r, 97)
            ext = np.mean((r < lo + 0.25 * pp) | (r > top - 0.25 * pp))
            res.update(trem_hz=round(100.0 / lag, 3), trem_db=round(pp, 2), trem_wave="square" if ext >= 0.7 else "tri")
    if res["loop_len"]:             # the loop holds the attack-end level: calibrate on the early hold (b1d 3.3)
        a = 0.05
        b = min(hold, max(LEVEL_SPAN_S, a + (1 / res["trem_hz"] if res["trem_db"] else 0)))
    else:
        a, b = 0.0, len(res["data"]) / rate
    ref = xy[int(a * YM_RATE):int(b * YM_RATE)]
    n0, n1 = int(a * rate), int(b * rate)
    pb = playback(res, n1)
    if res["trem_db"]:
        pb = pb * trem_factor(np.arange(n1) / rate, res["trem_hz"], res["trem_db"], res["trem_wave"])
    rms = lambda v: float(np.sqrt(np.mean(v ** 2))) if len(v) else 0.0
    ro, rr, rb = rms(pb[n0:n1]), rms(ref), rms(x[n0:n1])
    ok = ro > 0 and rr > 0 and rb > 0
    res["band_db"] = round(20 * np.log10(rr / rb), 2) if ok else 0.0      # lost above the sample's Nyquist
    res["level_db"] = round(20 * np.log10(rb / ro) + BAND_COMP * res["band_db"], 2) if ok else 0.0
    res["gain"] = res["gain_peak"] * 10 ** (res["level_db"] / 20)


def playback(r: dict, n: int, env: bool = True):
    """the stored sample played at its own rate for n samples (looped), as float with the gain restored
    (b1k7: and its per-tick volume envelope env_vol, if any and env)."""
    import numpy as np
    d = r["data"].astype(np.float64) / 127 * r.get("gain_peak", r["gain"])
    if not r["loop_len"]:
        return np.concatenate([d, np.zeros(max(0, n - len(d)))])[:n]
    s0, L = r["loop_start"], r["loop_len"]
    out = list(d[:s0 + L])
    while len(out) < n:
        out.extend(d[s0:s0 + L])
    out = np.array(out[:n])
    if env and r.get("env_vol"):
        out = out * env_factor(np.arange(n) / r["rate"], r["env_vol"])
    return out


# b1k7: per-tick volume envelope. A loop row whose plain env_err_db (loop at the attack level) is above ENV_MIN_DB
# gets env_vol = Paula volume 0..64 per player tick (ENV_TICK_HZ, tick k = [k, k+1) / ENV_TICK_HZ s after key-on),
# the last value held after the list. INSTR_ENV=0 = the old behaviour (no envelope fields).
ENV_ON = os.environ.get("INSTR_ENV", "1") != "0"
ENV_MIN_DB, ENV_TICK_HZ, ENV_SMOOTH = 3.0, TICK_HZ, 3


def env_factor(t, env: list):
    """linear gain at t s after key-on: env_vol[tick] / 64, one step per tick (as the player)."""
    import numpy as np
    k = np.minimum(np.floor(np.asarray(t) * ENV_TICK_HZ).astype(np.int64), len(env) - 1)
    return np.asarray(env, dtype=np.float64)[k] / 64.0


def env_vol(r: dict) -> list:
    """the render's decay vs the plain looped sample, per tick: 64 x min(1, RMS direct / RMS looped) (ENV_SMOOTH ticks
    of energy averaged), over the held note; trailing repeats dropped."""
    import numpy as np
    rate = r["rate"]
    nt = int(r["hold_s"] * ENV_TICK_HZ)
    n = int(nt * rate / ENV_TICK_HZ) + 1
    a, b = r["direct"][:n], playback(r, n, env=False)
    k = np.minimum(np.floor(np.arange(len(a)) / rate * ENV_TICK_HZ).astype(np.int64), nt - 1)
    ea, eb = np.bincount(k, a ** 2, nt), np.bincount(k, b ** 2, nt)
    w = np.ones(ENV_SMOOTH) / ENV_SMOOTH
    ea, eb = np.convolve(ea, w, "same"), np.convolve(eb, w, "same")
    f = np.sqrt(np.where(eb > 1e-12, ea / np.maximum(eb, 1e-12), 1.0))
    v = [int(x) for x in np.clip(np.round(64 * np.minimum(f, 1.0)), 0, 64)]
    while len(v) > 1 and v[-1] == v[-2]:
        v.pop()
    return v


def check(r: dict, secs: float = 1.0) -> float:
    """mean |envelope error| dB (10 ms RMS) over the first secs of the held note, where the direct render > -40 dB."""
    import numpy as np
    rate = r["rate"]
    n = int(min(secs, r["hold_s"]) * rate)
    a, b = env_db(r["direct"][:n], rate), env_db(playback(r, n), rate)
    m = a > a.max() - 40
    return float(np.mean(np.abs(a[m] - b[m])))


PAULA = 3546895


AUTO_RATES, AUTO_HF_DB = (5512, 8363, 11025), -30.0     # b1m1 --rate auto


@lru_cache(None)
def pitch_top() -> dict:
    """b1m1: the highest root each (instrument, octave) plays in the compiled streams (build/m5/streams)."""
    import songs as sg
    top = {}
    for f in sorted((ROOT / "build" / "m5" / "streams").glob("*.bin")):
        for ln in sg.decode(f.read_bytes()):
            for e in ln["events"]:
                k = (e["instr"], e["pitch"] // 12)
                top[k] = max(top.get(k, 0), e["pitch"])
    return top


def auto_rate(iid: int, octave: int) -> tuple[int, float]:
    """b1m1: the lowest of AUTO_RATES whose Nyquist keeps the energy above it under AUTO_HF_DB of the total, for
    the instrument rendered (YM rate, its hold) at the octave's highest root; -> (rate, dB above the chosen one's
    Nyquist (the 11,025 one if none passes))."""
    import numpy as np
    ins = inst(iid)
    root = max(ins["ref_pitch"][str(octave)], pitch_top().get((iid, octave), 0))
    x = ymrender(schedule(ins, root, min(max(ins["longest_s"], 0.6), 4.0), 0.3), f"{iid}_{octave}_top")
    P = np.abs(np.fft.rfft(x)) ** 2
    f = np.fft.rfftfreq(len(x), 1 / YM_RATE)
    tot = float(P.sum()) or 1.0
    db = 0.0
    for r in AUTO_RATES:
        eff = PAULA / round(PAULA / r)
        db = 10 * np.log10(max(float(P[f > eff / 2].sum()) / tot, 1e-12))
        if db < AUTO_HF_DB:
            return r, round(float(db), 1)
    return AUTO_RATES[-1], round(float(db), 1)


def make(songs: list[str], rates: list[float]) -> dict:
    """every (instrument, octave) the songs use -> build/m5/instr/<rate>/<id>_<oct>.raw + index.json."""
    sel = [i for i in requests()["instruments"] if set(i["songs"]) & set(songs)]
    out = {}
    for rate in rates:
        period = round(PAULA / rate) if rate else 0
        eff = PAULA / period if rate else 0.0
        d = Path(os.environ.get("INSTR_DIR", str(OUT))) / ("auto" if rate == 0 else str(int(rate)))  # b1m1: INSTR_DIR = a variant's dir
        d.mkdir(parents=True, exist_ok=True)
        rows = []
        for ins in sel:
            for o in sorted(ins["ref_pitch"], key=int):
                if rate == 0:       # b1m1 --rate auto: the sample's own rate
                    nom, hf = auto_rate(ins["id"], int(o))
                    period = round(PAULA / nom); eff = PAULA / period
                r = build(ins["id"], int(o), eff)
                f = f"{ins['id']}_{o}.raw"
                (d / f).write_bytes(r["data"].tobytes())
                rows.append({"id": ins["id"], "octave": int(o), "file": f, "bytes": len(r["data"]),
                             "kind": r["kind"], "loop_start": r["loop_start"], "loop_len": r["loop_len"],
                             "ref_pitch": r["ref"], "period": period, "gain": round(r["gain"], 5),
                             "gain_peak": round(r["gain_peak"], 5), "level_db": r["level_db"],
                             "band_db": r["band_db"], "trem_hz": r["trem_hz"], "trem_db": r["trem_db"], "trem_wave": r["trem_wave"],
                             "songs": ins["songs"], "env_err_db": round(check(r), 2),
                             "click_pct": r.get("click_pct", 0.0), "corr": r.get("corr"),
                             "attack_s": r.get("attack_s", 0.0), "nominal_rate": nom if rate == 0 else rate,
                             "rate": eff, **({"hf_db": hf} if rate == 0 else {}),
                             **({"env_raw_db": r["env_raw_db"]} if "env_raw_db" in r else {}),
                             **({"env_vol": r["env_vol"], "env_tick_hz": ENV_TICK_HZ} if r.get("env_vol") else {})})
        idx = {"rate": eff, "nominal_rate": rate, "paula_clock": PAULA, "attack_s": ATTACK_S,
               "loop_s": [LOOP_MIN_S, LOOP_MAX_S], "oneshot_max_s": ONESHOT_MAX_S, "samples": rows}
        import songs as _S                                   # b1k8: the id map this dir was built from
        idx["idmap_digest"] = _S.current_digest()
        (d / "index.json").write_text(json.dumps(idx, indent=0))
        out[rate] = rows
        print(int(rate) or "auto", "samples", len(rows), "bytes", sum(r["bytes"] for r in rows),
              "loops", sum(r["kind"] == "loop" for r in rows))
    return out


# b1k5: the key-off of an events note is written KEYOFF_GAP_S early (as the driver does in MAME's log), so a
# back-to-back note sees a key-off edge and re-attacks. M5_KEYOFF_GAP=0 = the old schedule (off at the next on).
KEYOFF_GAP_S = float(os.environ.get("M5_KEYOFF_GAP", "0.002"))


def keyoff_smp(t0: int, off: int) -> int:
    """the key-off sample of a note keyed on at sample t0 whose events off is sample off."""
    if KEYOFF_GAP_S <= 0:
        return off
    return max(t0 + 1, off - int(KEYOFF_GAP_S * YM_RATE))


def song_schedule(cmd: str, rel_s: float = 1.5) -> tuple[str, float]:
    """a whole song from songc's events (build/m5/events/cmd_XX.json): patch + TL + KC/KF per key-on."""
    ev = json.loads((ROOT / "build" / "m5" / "events" / f"cmd_{cmd}.json").read_text())
    hz = ev.get("tick_hz", TICK_HZ)
    smp = lambda t: int(round(t / hz * YM_RATE))
    w = [(0, 0, 0x01, 0x02), (0, 0, 0x01, 0x00), (0, 0, 0x0F, 0x00)]
    last = 0
    for n in ev["notes"]:
        ch, t0 = n["ch"], smp(n["on"])
        p = patches()[n["patch"]]
        tl = tls(p, n["note"], n["vol"], n["expr"])
        pw = [(r, v) for r, v in patch_writes(p, ch)] + [(0x60 + 8 * k + ch, tl[k]) for k in range(4)]
        pw += [(0x28 + ch, kc_of(n["note"])), (0x30 + ch, (n["kf"] & 0x3F) << 2)]
        w += [(t0, 1, 0x08, ch)] + [(t0, 2, r, v) for r, v in pw] + [(t0, 3, 0x08, 0x78 | ch)]
        off = n["off"] if n["off"] is not None else ev["ticks"]
        w.append((keyoff_smp(t0, smp(off)), 0, 0x08, ch))
        last = max(last, smp(off))
    w.sort(key=lambda x: (x[0], x[1]))
    end = last + int(rel_s * YM_RATE)
    return "\n".join(f"{t} 0x{r:02X} 0x{v:02X}" for t, _, r, v in w) + f"\nend {end}\n", end / YM_RATE


def oneshot(cmd: str, rates: list[float]) -> None:
    """build/m5/oneshot/<cmd>_<rate>.raw: the whole song as one 8-bit sample, its release tail kept (-50 dB)."""
    import numpy as np
    from resample import resample
    sched, secs = song_schedule(cmd)
    x = ymrender(sched, f"song_{cmd}")
    d = ROOT / "build" / "m5" / "oneshot"
    d.mkdir(parents=True, exist_ok=True)
    for rate in rates:
        eff = PAULA / round(PAULA / rate)
        y = resample(x, YM_RATE, eff)
        peak = float(np.abs(y).max()) or 1.0
        e = env_db(y, eff)
        n = int((np.nonzero(e > e.max() - 50)[0][-1] + 1) * 0.01 * eff) & ~1
        n = min(n, len(y)) & ~1
        q = np.clip(np.round(y[:n] / peak * 127), -128, 127).astype(np.int8)
        (d / f"{cmd}_{int(rate)}.raw").write_bytes(q.tobytes())
        print(cmd, int(rate), "eff %.1f" % eff, "bytes", len(q), "s %.2f" % (len(q) / eff), "gain %.4f" % peak,
              "song+tail %.2f s" % secs)


def carriers(con: int) -> set[int]:
    """register-order operator indices (M1, M2, C1, C2 = 0, 1, 2, 3) that are carriers."""
    return {0: {3}, 1: {3}, 2: {3}, 3: {3}, 4: {1, 3}, 5: {1, 2, 3}, 6: {1, 2, 3}, 7: {0, 1, 2, 3}}[con]


PERC_RATE, PERC_CAP, PERC_COMP = 22050, 28600, 1.0   # b1k3: percussive one-shots' rate, Paula's top rate, band comp


def perc_pairs() -> set:
    """b1k3: (instrument, octave) played by the percussion lines of build/m5/ident/<cmd>.json (tools/sound/ident.py)."""
    import songs as sg
    out = set()
    for f in sorted((ROOT / "build" / "m5" / "ident").glob("*.json")):
        idt = json.loads(f.read_text())
        lines = sg.decode((ROOT / "build" / "m5" / "streams" / f"{f.stem}.bin").read_bytes())
        for k in idt["perc"]:
            out |= {(e["instr"], e["pitch"] // 12) for e in lines[k]["events"]}
    return out


def perc_set(src: str = "11025", dst: str = "11025p", prate: float = PERC_RATE, comp: float = PERC_COMP) -> None:
    """b1k3: a copy of build/m5/instr/<src> whose percussive one-shots (perc_pairs) are rebuilt at a higher rate
    (min(prate, PERC_CAP / the octave's top pitch ratio); kept if that is not above src's) with BAND_COMP = comp.
    Each sample keeps its own period: refplay / pack play mixed rates. -> build/m5/instr/<dst>/."""
    global BAND_COMP
    sd, dd = OUT / src, OUT / dst
    dd.mkdir(parents=True, exist_ok=True)
    idx = json.loads((sd / "index.json").read_text())
    pp, top, rows, nb = perc_pairs(), pitch_top(), [], 0
    for row in idx["samples"]:
        key = (row["id"], row["octave"])
        hi = 2 ** ((top.get(key, row["ref_pitch"]) - row["ref_pitch"]) / 12)
        nom = min(prate, PERC_CAP / max(1.0, hi))
        if key in pp and row["kind"] == "oneshot" and nom > row["rate"] * 1.05:
            period = round(PAULA / nom); eff = PAULA / period
            old, BAND_COMP = BAND_COMP, comp
            try:
                r = build(row["id"], row["octave"], eff)
            finally:
                BAND_COMP = old
            (dd / row["file"]).write_bytes(r["data"].tobytes())
            row = dict(row, bytes=len(r["data"]), kind=r["kind"], loop_start=r["loop_start"], loop_len=r["loop_len"],
                       period=period, gain=round(r["gain"], 5), gain_peak=round(r["gain_peak"], 5), level_db=r["level_db"],
                       band_db=r["band_db"], env_err_db=round(check(r), 2), nominal_rate=round(nom), rate=eff, perc=True)
            nb += 1
            print(f"perc {key} rate {eff:.0f} bytes {row['bytes']} level_db {row['level_db']} band_db {row['band_db']}")
        else:
            shutil.copy(sd / row["file"], dd / row["file"])
        rows.append(row)
    (dd / "index.json").write_text(json.dumps(dict(idx, samples=rows, perc_rate=prate, perc_comp=comp), indent=0))
    print(dst, "samples", len(rows), "rebuilt", nb, "bytes", sum(r["bytes"] for r in rows))


def main() -> int:
    global PLAYED
    a = sys.argv[1:]
    if "--played" in a:
        a.remove("--played"); PLAYED = True
    if "--rate" in a:          # b1m1: --rate auto = make's rate list "auto"
        i = a.index("--rate"); v = a[i + 1]; del a[i:i + 2]
        if a and a[0] == "make":
            a[2:3] = [v]
    global ATTACK_AUTO
    if "--attack" in a:
        i = a.index("--attack"); ATTACK_AUTO = a[i + 1] == "auto"; del a[i:i + 2]
    if a and a[0] == "tlcheck":
        cmds = a[1:] or sorted(p.stem[3:] for p in (ROOT / "build" / "sound").glob("ym_*.log"))
        tlcheck(cmds)
        return 0
    if a and a[0] == "render":
        import numpy as np
        x = render(int(a[1]), int(a[2]), float(a[3]) if len(a) > 3 else 1.5, 11025)
        env = 20 * np.log10(np.maximum(1e-9, [np.sqrt(np.mean(x[i:i + 551] ** 2)) for i in range(0, len(x), 551)]))
        print(len(x), "samples, peak", np.abs(x).max().round(3), "env dB/50ms", env.round(0).astype(int).tolist())
        return 0
    if a and a[0] == "make":
        songs = a[1].split(",")
        rates = [0.0 if x == "auto" else float(x) for x in (a[2].split(",") if len(a) > 2 else ["11025", "8363", "5512"])]
        make(songs, rates)
        return 0
    if a and a[0] == "perc":           # b1k3: perc [SRC DST [PRATE [COMP]]] (use --played as the source set)
        perc_set(*(a[1:3] or ["11025", "11025p"]), *[float(x) for x in a[3:5]])
        return 0
    if a and a[0] == "stamp":          # b1k8: stamp RATE.. = record the current id map in dirs built AFTER instr_req.json
        import songs as _S
        for r in a[1:]:
            p = OUT / r / "index.json"
            if p.stat().st_mtime < (ROOT / "build/m5/instr_req.json").stat().st_mtime:
                print(r, "REFUSED: index.json is older than instr_req.json (rebuild it)"); continue
            idx = json.loads(p.read_text()); idx["idmap_digest"] = _S.current_digest()
            p.write_text(json.dumps(idx, indent=0)); print(r, "stamped", idx["idmap_digest"])
        return 0
    if a and a[0] == "oneshot":
        for cmd in a[1].split(","):
            oneshot(cmd, [float(x) for x in (a[2].split(",") if len(a) > 2 else ["8000", "5512"])])
        return 0
    if a and a[0] == "build":
        r = build(int(a[1]), int(a[2]), float(a[3]) if len(a) > 3 else 11025)
        print({k: v for k, v in r.items() if k not in ("data", "direct")}, "bytes", len(r["data"]),
              "env err dB %.2f" % check(r))
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
