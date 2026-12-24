#!/usr/bin/env python3
"""Negative control of the MAME check (tools/build/m2run.py m2check): plant one fault in the
check's own mapping from MAME state to the expected picture, then run the check on an existing
exact run. A check that still passes with a fault planted would prove nothing.

  tools/.venv/bin/python tools/verify/m2plant.py KIND RUN REF CAPTURE OUT [--mode rgb [--rgb-pal v|next]]

KIND:
  none          nothing planted (the check must pass exactly as without this wrapper)
  fgy_plus1     FG scroll Y one pixel off
  bgx_plus1     BG scroll X one pixel off
  list_from_v   sprite list entries 50-349 taken from the other dump of the pair
  vref_eq_tag   snapshots referenced at their tag (the fallback rule for late snapshots dropped)
  vref_minus1   every reference one vbl early
RUN is an m2run.py run directory, REF its MAME reference, CAPTURE the reference's capture stream.
The results go to OUT (a view; RUN stays untouched) and the summary line to stdout.

Exit code: m2check's own, 0 = every checked frame is pen-exact and MAME-exact, 1 = not. A fault
counts as caught when the exit code is 1 and the summary shows mame_exact below mame_compared.
A fault is only visible on frames that use the state it changes: list_from_v needs a dump point
at which sprite entries 50-349 are in use.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in ("tools/amiga", "tools/build", "tools/analysis", "tools/assets", "tools"):
    sys.path.insert(0, str(ROOT / p))

KINDS = ("none", "fgy_plus1", "bgx_plus1", "list_from_v", "vref_eq_tag", "vref_minus1")


def plant(kind: str) -> None:
    import m2check as MC
    state0, slot0 = MC._state, MC.read_slot

    def state_with(change):
        def f(a, b, list_rule="records", scroll_rule="latch"):
            rs = state0(a, b, list_rule, scroll_rule)
            change(rs, a)
            return rs
        return f

    def slot_with(change):
        def f(ram, a):
            s = slot0(ram, a)
            change(s)
            return s
        return f

    def list_from_v(rs, a):
        import numpy as np
        rs["spr"][50:350] = np.asarray(a["spr"], dtype=np.uint16).reshape(1024, 8)[50:350]

    if kind == "fgy_plus1":
        MC._state = state_with(lambda rs, a: rs.__setitem__("fgy", (rs["fgy"] + 1) & 511))
    elif kind == "bgx_plus1":
        MC._state = state_with(lambda rs, a: rs.__setitem__("bgx", (rs["bgx"] + 1) & 511))
    elif kind == "list_from_v":
        MC._state = state_with(list_from_v)
    elif kind == "vref_eq_tag":
        MC.read_slot = slot_with(lambda s: s.__setitem__("vref", s["tag"]))
    elif kind == "vref_minus1":
        MC.read_slot = slot_with(lambda s: s.__setitem__("vref", s["vref"] - 1))
    elif kind != "none":
        raise SystemExit(f"unknown kind {kind}; choose from {', '.join(KINDS)}")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    # m2accept --rgb: --mode rgb [--rgb-pal tag|v|next] (passed on to m2check; its default is tag)
    mode = argv[5:] if len(argv) in (7, 9) and argv[5] == "--mode" and (len(argv) == 7 or argv[7] == "--rgb-pal") else []
    argv = argv[:5] if mode else argv
    if len(argv) != 5:
        raise SystemExit(__doc__)
    kind, run, ref, cap, out = argv
    plant(kind)
    import m2run
    return m2run.main(["m2check", "--run", run, "--ref", ref, "--capture", cap, "--out", out, "--no-diffs",
                      "--mame-banks", "export", *mode])


if __name__ == "__main__":
    sys.exit(main())
