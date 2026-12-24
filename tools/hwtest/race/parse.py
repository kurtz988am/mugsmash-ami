"""c3: the race test's table from results files (RESULTnn.TXT of the RT_race disk).
usage: tools/.venv/bin/python build/perf/i4s3/c3/parse.py FILE [FILE ...]
cross = vblanks crossed by a running chain, /s = per second of the configuration's time (passes x cfg_frames / 50;
exact only for whole passes), boff = those crossings after which blitter DMA was found off (V7: 0)."""
import re, sys


def parse(path):
    txt = open(path, "rb").read().decode("latin-1")
    head = txt.splitlines()[0] if txt else ""
    m = re.search(r"build (\d+)", head)
    out = {"file": path, "build": int(m.group(1)) if m else None, "race": None, "rt": [], "ev": []}
    for ln in txt.splitlines():
        kv = dict(p.split("=", 1) for p in ln.split()[1:] if "=" in p)
        if ln.startswith("RACE "):
            out["race"] = kv
        elif ln.startswith("RT "):
            kv["plane"] = [int(x) for x in kv["plane"].split(",")]
            kv["offs"] = {a: int(b) for a, b in (p.split(":") for p in kv.get("offs", "").split(",") if p)}
            out["rt"].append(kv)
        elif ln.startswith("EV "):
            out["ev"].append(kv)
    return out


SHAPES = {False: (3, 6, 1, 8, 8, 40), True: (8, 16, 1, 3, 8, 14)}      # columns, rows, X0, X pitch, Y0, Y pitch (race.s rc_shapes)


def stray(e):
    """An 'other' event (object -1): where its first stray zeros lie, and the nearest box of the same plane."""
    if int(e.get("obj", 0)) not in (-1, 65535):
        return ""
    o = int(e["offs"])
    line, pl, word = o // 384, o % 384 // 48, o % 48 // 2
    nc, nr, x0, px, y0, py = SHAPES[e.get("cfg", "").endswith("s")]
    best = min(((o - ((y0 + r * py) * 384 + pl * 48 + (x0 + c * px) * 2), r * nc + c) for r in range(nr) for c in range(nc)),
               key=lambda t: abs(t[0]))
    return f"   <- OTHER: stray zeros from line {line} word {word} plane {pl} = object {best[1]} + {best[0]} bytes"


def show(r):
    print(f"{r['file']}: build {r['build']}  " + (" ".join(f"{k}={v}" for k, v in r["race"].items()) if r["race"] else "NO RACE LINE"))
    print(f"{'cfg':6}{'rounds':>8}{'blocks':>10}{'displaced':>10}{'missing':>8}{'other':>6}  {'per 1e6 blocks':>14} {'cross':>6} {'/s':>5} {'boff':>6}  by plane 0-7 / offsets")
    sec = int(r["race"].get("cfg_frames", 0)) / 50 * max(int(r["race"].get("passes", 1)), 1) if r["race"] else 0
    for c in r["rt"]:
        bad = int(c["displaced"]) + int(c["missing"]) + int(c["other"])
        rate = 1e6 * bad / int(c["blocks"]) if int(c["blocks"]) else 0.0
        offs = ",".join(f"{k}:{v}" for k, v in c["offs"].items()) or "-"
        print(f"{c['cfg']:6}{c['rounds']:>8}{c['blocks']:>10}{c['displaced']:>10}{c['missing']:>8}{c['other']:>6}  {rate:14.1f} {c.get('cross', '-'):>6} {(int(c.get('cross', 0)) / sec if sec else 0):5.1f} {c.get('boff', '-'):>6}  "
              f"{','.join(map(str, c['plane']))} / {offs}")
    for e in r["ev"]:
        print("  EV " + " ".join(f"{k}={v}" for k, v in e.items()) + stray(e))
    if r["race"] and r["race"].get("state") != "2":
        print("  NOTE: state is not 2 (3 = a chain did not end: the test stopped there)")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    for p in sys.argv[1:]:
        show(parse(p))
