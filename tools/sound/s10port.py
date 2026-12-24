"""Song 10 in the port (decision 109, deferred 254; session 35's one-off step as a chain step of tools/prepare.sh, deferred 291).
The author's song 10: the lead 'L3 then L4' (tools/sound/mix_author.json '10', already tracked), L1 and L5 with their
release. After songs.py and instr.py make (8363), before roles.py:
- build/m5/instr/8363: + V5 (instr 63's release one-shot, 0.77 s: L5) and V1[h] (instr 54's three samples, SHARED data,
  each with an envelope = the held part for h ticks, then the arcade's release slope on L1's notes);
- build/m5/streams/10.bin + lines/10.json: L1 / L5 notes on the variants, each gate through its release (capped by the
  line's next note and the loop end), aud = the -20 dB tick; chanrend/10.json's aud the same.
The release slopes (dB/s per octave of instr 54) are MEASURED figures (s10port.py's fit on MAME's YM log of song 10),
read from tools/sound/measured/s10_slopes.json: no MAME here. Refuses a second run (the variants already in index.json).
  tools/.venv/bin/python tools/sound/s10port.py [ROOT [SLOPES.json]]"""
import json, sys
import numpy as np
from pathlib import Path
R = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2]
SLF = Path(sys.argv[2]) if len(sys.argv) > 2 else R / "tools/sound/measured/s10_slopes.json"
sys.path.insert(0, str(R / "tools/sound"))
import instr as I, refplay as rp, songs
ST, LN, CR = R / "build/m5/streams/10.bin", R / "build/m5/lines/10.json", R / "build/m5/chanrend/10.json"
ID = R / "build/m5/instr/8363"; IX = ID / "index.json"
song = json.loads(LN.read_text()); orig = ST.read_bytes()
assert songs.encode(song)[0] == orig, "encode(lines json) != the stored stream"
idx = json.loads(IX.read_text()); rows = {(r["id"], r["octave"]): r for r in idx["samples"]}
if any("m35" in r for r in idx["samples"]):
    print("s10port: already applied (index.json holds the variants): nothing done"); sys.exit(0)
N = max(len(I.requests()["instruments"]), max(k[0] for k in rows) + 1)
TH = rp.TICK_HZ; PER = rows[(63, 3)]["period"]; EFF = I.PAULA / PER
# --- L5: instr 63's release as a one-shot
x = I.render(63, 3, 0.02, EFF, rel_s=1.2); e = I.env_db(x, EFF); top = e.max()
last = int(np.nonzero(e > top - 40)[0][-1]) + 1; a20 = int(np.nonzero(e > top - 20)[0][-1]) + 1
n = int(last / 100 * EFF) & ~1; y = x[:n].copy(); f = int(0.005 * EFF); y[-f:] *= np.linspace(1, 0, f)
pk = float(np.abs(x).max()); d = np.clip(np.round(y / pk * 127), -128, 127).astype(np.int8)
V5 = N; TK5 = int(np.ceil(len(d) / EFF * TH)); AUD5 = int(round(a20 / 100 * TH))
(ID / f"{V5}_3.raw").write_bytes(d.tobytes())
r = dict(rows[(63, 3)])
for k in ("env_vol", "env_tick_hz", "env_raw_db"): r.pop(k, None)
r.update(id=V5, file=f"{V5}_3.raw", bytes=len(d), kind="oneshot", loop_start=0, loop_len=0, gain=round(pk, 5),
         gain_peak=round(pk, 5), songs=["10"], attack_s=0.0, corr=None, m35="instr 63's release one-shot (song 10 L5)")
new = [r]
# --- L1: the arcade's release slopes (the measured list), envelopes per hold group on 54's samples
L1, L5 = song["lines"][0]["events"], song["lines"][4]["events"]
O54 = sorted(o for (i, o) in rows if i == 54)
oct_of = lambda p: min(O54, key=lambda o: abs(o - p // 12))
SL = {int(o): float(v) for o, v in json.loads(SLF.read_text())["slopes_db_s"].items()}
assert sorted(SL) == O54, (sorted(SL), O54)
G = {8: 9, 9: 9, 15: 16, 16: 16, 32: 33, 33: 33, 75: 75}
V1 = {h: N + 1 + j for j, h in enumerate(sorted(set(G.values())))}
env1, aud1 = {}, {}
for ev in L1:
    h, o = G[ev["len"]], oct_of(ev["pitch"])
    if (h, o) in env1: continue
    e0 = rows[(54, o)].get("env_vol") or [64]
    held = [int(e0[min(k, len(e0) - 1)]) for k in range(h)]
    v, s, tail, k = held[-1], SL[o] / TH, [], 1
    while True:
        t = int(round(v * 10 ** (-s * k / 20)))
        tail.append(t); k += 1
        if t < 1: break
    env = held + tail
    pkv = max(env); env1[(h, o)] = env
    aud1[(h, o)] = next((k for k in range(h, len(env)) if env[k] <= pkv / 10), len(env))
    r = dict(rows[(54, o)]); r.update(id=V1[h], env_vol=env, env_tick_hz=rows[(54, o)].get("env_tick_hz", TH), songs=["10"],
                                      m35=f"instr 54's sample, held {h} ticks then the arcade's release {SL[o]:.1f} dB/s (song 10 L1)")
    new.append(r)
idx["samples"] += new
IX.write_text(json.dumps(idx, indent=0))
# --- the notes
cr = json.loads(CR.read_text())
assert len(cr["ch"]["5"]["aud"]) == len(L1) and len(cr["ch"]["6"]["aud"]) == len(L5)
def cap(ln, i):
    on = ln["events"][i]["on"]; c = [ln["loop"][1] - on] if ln.get("loop") and on < ln["loop"][1] else []
    if i + 1 < len(ln["events"]): c.append(ln["events"][i + 1]["on"] - on)
    return min(c) if c else 1 << 15
def setnote(ln, i, vid, g, au, chk):
    ev = ln["events"][i]; old = ev["len"]
    ln2 = max(old, min(cap(ln, i), g)); au = min(ln2, au)
    nxt = ln["events"][i + 1]["on"] if i + 1 < len(ln["events"]) else ev["on"] + ln2
    w = max(1, min(ln2, nxt - ev["on"]))
    ev.update(instr=vid, len=ln2, aud=(au if au < w else None)); cr["ch"][chk]["aud"][i] = float(au)
for i, ev in enumerate(L5):
    assert ev["instr"] == 63; setnote(song["lines"][4], i, V5, TK5, AUD5, "6")
for i, ev in enumerate(L1):
    assert ev["instr"] == 54; h, o = G[ev["len"]], oct_of(ev["pitch"])
    setnote(song["lines"][0], i, V1[h], len(env1[(h, o)]), aud1[(h, o)], "5")
blob, _ = songs.encode(song)
dec = songs.decode(blob)
for k in (0, 4):
    for a_, b_ in zip(dec[k]["events"], song["lines"][k]["events"]):
        assert (a_["instr"], a_["len"], a_["aud"]) == (b_["instr"], b_["len"], b_["aud"]), (k, a_, b_)
ST.write_bytes(blob); LN.write_text(json.dumps(song)); CR.write_text(json.dumps(cr))
print(f"s10port: V5 {V5} ({len(d)} B, {TK5} ticks, aud {AUD5}); V1 {V1}; slopes dB/s {({o: round(v, 1) for o, v in SL.items()})}; "
      f"stream {len(orig)} -> {len(blob)} B")
