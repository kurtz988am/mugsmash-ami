#!/usr/bin/env python3
"""M5 T4, the cost check (docs/m5-design.md 13.1; s5m1, B7): run a playable ADF headless in PUAE (tools/amiga/emu.py,
turbo floppy as m2play.py) on a scripted run and report over a window of frames: renders shown (r_export's
EX_COMMITS, chip RAM in both profiles), r/s = renders x 50 / frames, the sound ticks (SB_TICKS, SB_MISSED), with
SND_DIAG the engine's mean / worst E clocks per tick (SB_DSUM / SB_DN, SB_DMAX), with SND_BURN the burned CCK per
frame (SND_BRN: BR_SUM x 5 / frames).

  tools/.venv/bin/python tools/sound/t4.py --adf X.adf [--model a1200] --run attract|1p|2p [--from F] [--to F]
                                          [--burn N] [--shift K] [--out DIR] [--tag T]
--shift K (s5p1, the noise floor): every scripted input K frames later (the inputs see frame - K; the anchors hal /
start and the window unchanged).

--run: attract = no input; 1p = m2play.py's built-in script (port 0); 2p = the same + P2's fire (port 1) at
hal+1830/1880/1930 (the join screen) and start+200/260/320 (build/perf/m5b/s3p2/two.json's events). --from / --to:
the window, frames after the sound's start (attract: the first frame with 0 < SB_TICKS < 50) or after the game's
start (1p, 2p: as m2play.py, 25-frame grid; MUG1, then the players byte after hal+1500). --burn N (SND_BURN builds): the run-time word
BR_PCT := N from the sound's start (snd_reset; else the build's N). The flags come from X.json's "defines" (m2.py) when present.
Prints one line and writes DIR/TAG.json (default DIR build/m5/t4, TAG from the ADF, run, burn).
"""
from __future__ import annotations

import argparse
import ctypes as C
import json
import os
import struct
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "amiga"))
import m2play as MP  # noqa: E402  (its sys.path set-up, Script, Inputs, game_peek)
import emu as E  # noqa: E402
import m2check as MC  # noqa: E402

BLK = 0x140010                       # snd.s SND_BLK: +0 SB_TICKS, +4 SB_MISSED; SND_DIAG: +86 DMAX .w, +88 DSUM, +92 DN
BRN = 0x140EF8                       # snd.s SND_BRN (SND_BURN): +0 BR_PCT .w, +2 BR_LAST .w, +4 BR_SUM .l, +8 BR_N .l
NLOG = 0x140600                      # sndplay.s SND_NLOG: +0 W .w, +2 N .w, +4 S .l (the song's start, SB_TICKS)
LOG = 0x140100                       # snd.s SND_LOG: +4 write index .w, +6 count .w (saturating), +8 256 x (tick .w, cmd .b, 0)
KEYP = 0x18005D                      # hal.s KEY_PAUSE (READ payload.lst, chip and fast builds): s5m2b --pause-at
RECS = ("demo", "1p", "2p")          # snd.s MS_REC (s5m2b): 3 x 28 b at MS+56: 5 .l, worst .w, mode, burn, count .w, end
MS = 0x140F04                       # snd.s MS_BLK (SND_MEAS, s5m2): +0 MS_MODE .w, +2 MS_CUR .b, +8 MS_SN .l, ...
HAL_SND = 1599                       # s5m2: snd - hal on a1200 (MEASURED s5p1: hal 200, snd 1799): the script's anchor
TWO_P = [("hal", 1830), ("hal", 1880), ("hal", 1930), ("start", 200), ("start", 260), ("start", 320)]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--adf", type=Path, required=True)
    ap.add_argument("--model", default="a1200")
    ap.add_argument("--run", default="attract", choices=("attract", "1p", "2p"))
    ap.add_argument("--from", dest="f0", type=int, default=None, help="default: attract 500, 1p / 2p 500")
    ap.add_argument("--to", dest="f1", type=int, default=None, help="default: attract 3500, 1p / 2p 3000")
    ap.add_argument("--burn", type=int, default=None)
    ap.add_argument("--mode", type=int, default=None, help="SND_MEAS: MS_MODE := N after snd_reset (0 SOUND 1 TICK 2 OFF 3 STORM)")
    ap.add_argument("--shift", type=int, default=0, help="every scripted input K frames later (s5p1)")
    ap.add_argument("--mode-at", default="", help="s5m2: F:N,... (or /) MS_MODE := N at the anchor + F (a trace of each switch in the json)")
    ap.add_argument("--probe", default="", help="s5m2: ADDR.b|w|l,... (hex): each change after hal into the json [f - anchor, values]")
    ap.add_argument("--log", action="store_true", help="s5m2: the command log's ring at the window's end into the json")
    ap.add_argument("--diag", action="store_true", help="force the SND_DIAG read (no X.json)")
    ap.add_argument("--pause-at", type=int, default=None, help="s5m2b: KEY_PAUSE := $FF at the anchor + F (as the P key)")
    ap.add_argument("--out", type=Path, default=ROOT / "build/m5/t4")
    ap.add_argument("--tag")
    a = ap.parse_args(argv)
    f0 = 500 if a.f0 is None else a.f0
    f1 = (3500 if a.run == "attract" else 3000) if a.f1 is None else a.f1
    js = a.adf.with_suffix(".json")
    defs = json.loads(js.read_text()).get("defines", []) if js.exists() else []
    diag = a.diag or any(d.split("=")[0] == "SND_DIAG" for d in defs)
    mat = {int(x.split(":")[0]): int(x.split(":")[1]) for x in a.mode_at.replace("/", ",").split(",") if x}
    meas = any(d.split("=")[0] == "SND_MEAS" for d in defs) or a.mode is not None or bool(mat)
    burn_b = any(d.split("=")[0] == "SND_BURN" for d in defs) or a.burn is not None or meas
    A = MC.api()
    commits = A["MAP_R_EXPORT"] + A["EX_COMMITS"]
    tag = a.tag or f"{a.adf.stem}_{a.model}_{a.run}" + (f"_b{a.burn}" if a.burn is not None else "") + \
        (f"_m{a.mode}" if a.mode is not None else "") + \
        (f"_s{a.shift}" if a.shift else "")
    a.out.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    out_fd = E._quiet_fds(a.out / f"{tag}.core.log")
    t0 = time.time()
    sc = MP.Script()
    spec = {"builtin": a.run != "attract",
            "events": [{"at": at, "from": f, "frames": 6, "port": 1, "press": ["b"]} for at, f in TWO_P]
            if a.run == "2p" else []}
    inp = MP.Inputs(sc, spec)
    e = E.Emu(a.model, [a.adf], {"puae_floppy_speed": "0"})
    e.input_fn = inp if not a.shift else (lambda fr, *r: inp(fr - a.shift, *r))   # s5p1 --shift
    e.lib.retro_set_controller_port_device.argtypes = [C.c_uint, C.c_uint]
    e.lib.retro_set_controller_port_device(0, 1)
    e.lib.retro_set_controller_port_device(1, 1)
    e.lib.retro_get_memory_data.restype = C.c_void_p

    def rd(addr, n):
        return C.string_at(e.lib.retro_get_memory_data(2) + addr, n)

    def snap():
        b = rd(BLK, 96)
        s = {"frame": e.frames_run, "commits": struct.unpack(">I", rd(commits, 4))[0],
             "ticks": struct.unpack_from(">I", b, 0)[0], "missed": struct.unpack_from(">I", b, 4)[0]}
        if diag:
            s.update(dmax=struct.unpack_from(">H", b, 86)[0], dsum=struct.unpack_from(">I", b, 88)[0],
                     dn=struct.unpack_from(">I", b, 92)[0])
        if burn_b:
            r = rd(BRN, 12)
            s.update(pct=struct.unpack_from(">H", r, 0)[0], bsum=struct.unpack_from(">I", r, 4)[0],
                     bn=struct.unpack_from(">I", r, 8)[0])
        if meas:                                 # s5m2: MS_BLK (snd.s): mode, in force, STORM's count, the whole tick
            r = rd(MS, 28)
            s.update(mode=struct.unpack_from(">H", r, 0)[0], cur=r[2], sn=struct.unpack_from(">I", r, 8)[0],
                     tsum=struct.unpack_from(">I", r, 16)[0], tn=struct.unpack_from(">I", r, 20)[0],
                     tmax=struct.unpack_from(">H", r, 24)[0])
        s["logn"] = struct.unpack(">H", rd(LOG + 6, 2))[0]
        return s

    def logdump():                               # s5m2: the command log's ring, oldest first: [tick, cmd]
        b = rd(LOG, 8 + 4 * 256)
        w, n = struct.unpack_from(">HH", b, 4)
        n = min(n, 256)                          # the count saturates past the ring's 256
        return [list(struct.unpack_from(">HB", b, 8 + 4 * ((w - n + i) % 256))) for i in range(n)]

    anchor = "snd" if a.run == "attract" else "start"
    hal = None                                   # the HAL's MUG1 (25-frame grid)
    pb = [(int(x.split(".")[0], 16), {"b": 1, "w": 2, "l": 4}[x.split(".")[1]]) for x in a.probe.replace("/", ",").split(",") if x]
    probe, pv = [], None
    mode, sw, trace = a.mode, None, []           # s5m2: the mode to poke, the last switch's frame, its trace
    snd = None                                   # the first frame with 0 < SB_TICKS < 50 (snd_reset ran; the
    s0 = s1 = None                               # block holds garbage before it, MEASURED s5m1)
    peek = []
    hist, s4, cprev, clast, hfirst, hlast = [0] * 5, 0, None, None, None, None   # s5m2b: gaps 0, 1, 2, 3, 4+
    ost, obits, ostart, own = 0, 0, None, []     # s5m2b: t4's own game windows
    limit = 30000
    for f in range(limit):
        inp.mask = {0: 0, 1: 0}
        e.run(1)
        base = e.lib.retro_get_memory_data(2)
        if snd is not None and a.burn is not None:      # after snd_reset only: earlier, $140EF8 is load data
            if struct.unpack(">H", rd(BRN, 2))[0] != a.burn:
                C.memmove(base + BRN, struct.pack(">H", a.burn), 2)
        rf = snd if anchor == "snd" else sc.started
        if pb and hal is not None and len(probe) < 2000:  # s5m2 --probe
            v = [int.from_bytes(rd(ad, n), "big") for ad, n in pb]
            if v != pv:
                probe.append([f - (rf if rf is not None else 0), f] + v)
                pv = v
        if rf is not None and f - rf in mat:             # s5m2 --mode-at: a switch, traced for 4 frames
            mode, sw = mat[f - rf], f
        if sw is not None and f - sw <= 3:
            r, nl = rd(MS, 4), rd(NLOG, 8)
            trace.append([f - rf, mode, struct.unpack(">I", rd(BLK, 4))[0], r[2], struct.unpack_from(">H", nl, 0)[0],
                          struct.unpack_from(">I", nl, 4)[0]])
        if snd is not None and mode is not None:         # s5m2 SND_MEAS: the mode word, as the burn's
            if struct.unpack(">H", rd(MS, 2))[0] != mode:
                C.memmove(base + MS, struct.pack(">H", mode), 2)
        if snd is None and hal is not None and 0 < struct.unpack(">I", rd(BLK, 4))[0] < 50:
            snd = f
            sc.hal = snd - HAL_SND                     # s5m2: the script's (and two.json's) hal, from snd_reset
        if rf is not None and a.pause_at is not None and f - rf == a.pause_at:
            C.memmove(base + KEYP, b"\xff", 1)           # s5m2b: the pause key's flag, as key_scan's `not.b`
        if snd is not None:                              # s5m2b: per-frame renders (the histogram), the own window
            c = struct.unpack(">I", rd(commits, 4))[0]
            if cprev is None:
                clast = f
            elif c > cprev:
                if rf is not None and f0 < f - rf <= f1:     # the renders s0..s1 count: frames f0+1 .. f1
                    g = f - clast
                    hist[min(g, 4)] += 1
                    hist[0] += c - cprev - 1             # more than one in a frame: gap 0
                    s4 += g if g >= 4 else 0
                    hfirst = clast if hfirst is None else hfirst
                    hlast = f
                clast = f
            cprev = c
            if meas:                                     # t4's own game window, as snd_mwin's rule
                pl, kp = MP.game_peek(e.chip_ram())[0], rd(KEYP, 1)[0]
                game = pl not in (0, 0xFF)
                now = [f, c, *struct.unpack(">II", rd(BLK, 8)), struct.unpack(">I", rd(MS + 16, 4))[0]]
                if ost == 0 and game and not kp:
                    ost, obits, ostart = 1, pl, now
                elif ost == 1 and (not game or kp):
                    own.append(dict(kind="2p" if obits & 2 else "1p", end=2 if game else 1, f0=ostart[0] - (rf or 0),
                                    **{k: now[i] - ostart[i] for i, k in enumerate(("frames", "renders", "ticks", "missed", "tsum"))}))
                    ost = 3 if game else 0
                elif ost == 1:
                    obits |= pl
                elif ost == 3 and not game:
                    ost = 0
        if base and sc.started is not None:          # m2play: no presses while player 1 is out
            sc.out = rd(MP.FPEEK, 4) != b"PEEK" and struct.unpack(">H", rd(MP.P1STATE, 2))[0] in (0, 4)
        if f % 25 == 0:
            ram = e.chip_ram()
            if hal is None:
                if ram[MP.STATUS:MP.STATUS + 4] == b"MUG1":
                    hal = f
            elif snd is not None:                        # s5m2: the players byte read after snd_reset only
                players, bgx = MP.game_peek(ram)
                if sc.started is None and players not in (0, 0xFF) and f > sc.hal + 1500 and f > snd:
                    sc.started = f
                if sc.started is not None and sc.over is None and f > sc.started and players in (0, 0xFF):
                    sc.over = f
                ref = snd if anchor == "snd" else sc.started
                if ref is not None and f0 <= f - ref <= f1:
                    peek.append((f - ref, players, bgx))
        ref = snd if anchor == "snd" else sc.started
        if ref is not None:
            if f - ref == f0:
                s0 = snap()
            if f - ref == f1:
                s1 = snap()
                if a.log:
                    s1["log"] = logdump()
                break
    res = {"adf": str(a.adf), "model": a.model, "run": a.run, "anchor": anchor, "from": f0, "to": f1,
           "burn_set": a.burn, "shift": a.shift, "defines": defs, "hal": hal, "hal_script": sc.hal, "snd": snd, "started": sc.started, "over": sc.over,
           "wall_s": round(time.time() - t0, 1), "s0": s0, "s1": s1,
           "trace": trace, "probe": probe, "players": sorted({p for _, p, _ in peek}), "bgx_max": max((x for _, _, x in peek), default=None)}
    if s0 and s1:
        n = s1["frame"] - s0["frame"]
        d = {k: s1[k] - s0[k] for k in s0 if k not in ("frame", "dmax", "pct", "mode", "cur", "tmax")}
        res.update(frames=n, renders=d["commits"], rps=round(d["commits"] * 50 / n, 3), ticks=d["ticks"],
                   missed=d["missed"], ticks_per_frame=round(d["ticks"] / n, 4))
        if diag:
            res.update(e_mean=round(d["dsum"] / max(1, d["dn"]), 1), e_dmax=s1["dmax"], e_dmax_rose=s1["dmax"] > s0["dmax"])
        if burn_b:
            res.update(pct=s1["pct"], burn_ticks=d["bn"], burn_e=d["bsum"], burn_cck_per_frame=round(d["bsum"] * 5 / n, 1))
        if meas:
            res.update(mode=s1["mode"], cur=s1["cur"], storm=d["sn"], storm_per_s=round(d["sn"] * 50 / n, 3),
                       t_n=d["tn"], t_mean=round(d["tsum"] / max(1, d["tn"]), 1), t_max=s1["tmax"])
        res["log_n"] = d["logn"]
        r = renders = d["commits"]                 # s5m2b: frames between renders; sum(gaps) = span exactly,
        span = (hlast - hfirst) if hlast is not None else 0       # frames = span - head + tail
        head = (s0["frame"] - hfirst) if hfirst is not None else 0
        tail = (s1["frame"] - hlast) if hlast is not None else n
        res["hist"] = dict(n0=hist[0], n1=hist[1], n2=hist[2], n3=hist[3], n4p=hist[4], sum4p=s4, span=span, head=head,
                           tail=tail, gaps=hist[1] + 2 * hist[2] + 3 * hist[3] + s4, frames_check=span - head + tail,
                           shares=[round(x / max(1, r), 4) for x in hist[1:]])
    if meas and snd is not None:                   # s5m2b: the records (snd.s MS_REC) and t4's own windows
        b = rd(MS, 140)
        res["wst"] = b[30]
        res["rec"] = {}
        for i, nm in enumerate(RECS):
            o = 56 + 28 * i
            fr, rn, tk, ts, ms = struct.unpack_from(">5I", b, o)
            res["rec"][nm] = dict(frames=fr, renders=rn, ticks=tk, tsum=ts, missed=ms, worst=struct.unpack_from(">H", b, o + 20)[0],
                                  mode=b[o + 22], burn=b[o + 23], count=struct.unpack_from(">H", b, o + 24)[0], end=b[o + 26],
                                  t_mean=round(ts / max(1, tk), 1), rps=round(rn * 50 / max(1, fr), 3))
        res["own"] = own
    (a.out / f"{tag}.json").write_text(json.dumps(res, indent=1) + "\n")
    keys = ("frames", "renders", "rps", "ticks", "missed", "e_mean", "e_dmax", "pct", "burn_cck_per_frame", "mode", "cur",
            "storm_per_s", "t_mean", "t_max", "log_n")
    line = f"t4 {tag}: hal {hal} snd {snd} start {sc.started} over {sc.over} players {res['players']} " + \
           " ".join(f"{k} {res[k]}" for k in keys if k in res) + ("" if s1 else " NO WINDOW")
    if "hist" in res:                              # s5m2b: shares of 1-, 2-, 3-, 4+-frame renders
        line += " hist " + "/".join(f"{x:.3f}" for x in res["hist"]["shares"])
    for nm, v in res.get("rec", {}).items():       # s5m2b: the records closed so far, then t4's own windows
        if v["count"]:
            line += f" rec{nm} {v['frames']}/{v['renders']}/{v['ticks']}/{v['t_mean']}/{v['worst']}/{v['missed']} m{v['mode']} b{v['burn']} e{v['end']} n{v['count']}"
    for w in res.get("own", []):
        line += f" own{w['kind']}@{w['f0']} {w['frames']}/{w['renders']}/{w['ticks']}/{round(w['tsum'] / max(1, w['ticks']), 1)}/-/{w['missed']} e{w['end']}"
    sys.stdout.flush(); sys.stderr.flush()
    E._flush_c_stdio()
    os.write(out_fd, (line + "\n").encode())
    os._exit(0 if s1 else 1)          # no core teardown (emu._finish)


if __name__ == "__main__":
    sys.exit(main())
