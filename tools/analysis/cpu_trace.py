#!/usr/bin/env python3
"""Aggregate a MAME maincpu instruction trace of Mug Smashers (CPU budget study).

The trace is produced by tools/mame/lua/cpu_frames.lua with CPU_TRACE_* set
(run.py --debug): every line is "<totalcycles> <PC>: <disassembly>" (noloop),
plus "(interrupted at ..., IRQ 6)" markers. The cost of an instruction is the
difference between its totalcycles and the next line's (exact 68000 cycles as
emulated by MAME, including the bus cycles of the exception sequence, which are
charged to the instruction preceding the IRQ).

The trace may be a regular file or a FIFO (mkfifo) that MAME writes into while
this script consumes it, so long windows never touch the disk.

Sub-commands
  frames   per-vblank busy cycles from the trace (idle = cycles spent at the
           busy-wait loop PCs); --csv frames.csv compares with the tap-based
           measurement of the same run (validation of cpu_frames.lua).
  profile  per-subroutine cycles with a shadow call stack (exclusive and
           inclusive), call counts, IRQ vs main thread, plus a 68020 I-cache
           simulation and memory-access mix used for the A1200 estimate.
Outputs JSON (--json) and a readable text table on stdout.

Nothing here embeds ROM bytes; instruction lengths for the cache model are
computed at run time from the user's ROMs (tools/roms.py).
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

IRQ_ENTRY = 0x000102
MAIN_WAIT = {0x1A08, 0x1A0C}
# secondary "tst.w timer(a5) / bne.b self" loops (see cpu_frames.lua)
SEC_WAIT_TST = [
    0x1002, 0x30B6, 0x3140, 0x3168, 0x3254, 0x3296, 0x3386, 0x3420, 0x3452,
    0x34CE, 0x350E, 0x352C, 0x3838, 0x38D8, 0x3B0E, 0x3F90, 0x5A8C,
    0x1B1C0, 0x1B45A, 0x1B574, 0x1B5AC, 0x1B7E4, 0x1D6BE, 0x1D9CC, 0x1DF18,
    0x1D73C, 0x1D752,   # two-timer wait (POWER bonus scene)
]
# stage walk-in polling loops $1B612-$1B65C and $1B23A-$1B2FA (idle while $17B2 != 0); the trace
# method cannot tell its idle iterations from its work by PC alone, so windows
# used for validation/profiling must avoid it (cpu_frames.lua handles it).
SEC_WAIT = set()
for _a in SEC_WAIT_TST:
    SEC_WAIT.update((_a, _a + 4))

LINE = re.compile(r"^(\d+) ([0-9A-F]{6}): (\S+)\s*(.*)$")


def read_trace(path):
    """Yield (cycles, pc, mnemonic, operands, irq_marker_before)."""
    pending_irq = False
    with open(path, "r", errors="replace") as fh:
        for raw in fh:
            if not raw.strip():
                continue
            m = LINE.match(raw)
            if not m:
                if "interrupted" in raw:
                    pending_irq = True
                continue
            yield int(m.group(1)), int(m.group(2), 16), m.group(3).lower(), m.group(4), pending_irq
            pending_irq = False


# --------------------------------------------------- data access model -----
# Approximate number of data bus accesses of one instruction, parsed from MAME's
# disassembly text. Returns (acc16, acc32_min, acc32_max): accesses on the 16-bit
# 68000 bus, and on a 32-bit bus (A1200 chip RAM) when every long access is
# aligned (1 access) or misaligned (2 accesses). Prefetch is not included.
_BRANCH = {"bra", "bsr", "jmp", "jsr", "dbra", "dbf", "nop", "lea", "pea", "moveq", "rts", "rte",
           "link", "unlk", "exg", "swap", "ext", "trap", "stop", "rtr", "rtd"}
_READONLY = {"tst", "cmp", "cmpi", "cmpa", "btst", "chk", "cmpm"}
_RMW = {"add", "addi", "addq", "addx", "sub", "subi", "subq", "subx", "and", "andi", "or", "ori",
        "eor", "eori", "neg", "negx", "not", "clr", "bset", "bclr", "bchg", "asl", "asr", "lsl",
        "lsr", "rol", "ror", "roxl", "roxr", "nbcd", "tas", "abcd", "sbcd", "scc", "st", "sf",
        "seq", "sne"}


def _split_ops(ops):
    out, depth, cur = [], 0, ""
    for ch in ops:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


def _is_mem(op):
    if op.startswith("#"):
        return False
    if "(" in op:
        return True
    return bool(re.match(r"^\$[0-9a-fA-F]+(\.[wl])?$", op))


def _nregs(lst):
    n = 0
    for part in lst.split("/"):
        if "-" in part:
            a, b = part.split("-")
            n += int(b[1]) - int(a[1]) + 1 + (8 if a[0] != b[0] else 0)
        else:
            n += 1
    return n


def mem_accesses(mn, ops):
    base, _, sz = mn.partition(".")
    if base.startswith("b") and base not in ("bset", "bclr", "bchg", "btst", "bsr"):
        base = "bra"          # bcc
    if base.startswith("db"):
        base = "dbra"
    if base in ("jsr", "bsr", "pea"):
        return 2, 1, 2        # push return address / effective address
    if base == "rts":
        return 2, 1, 2
    if base == "rte":
        return 3, 2, 3
    if base == "link":
        return 2, 1, 2
    if base == "unlk":
        return 2, 1, 2
    if base in _BRANCH:
        return 0, 0, 0
    o = _split_ops(ops)
    if base == "movem":
        regs = o[0] if not _is_mem(o[0]) else o[1]
        n = _nregs(regs) if re.match(r"^[DA]\d", regs) else 1
        return (2 * n, n, 2 * n) if sz == "l" else (n, n, n)
    is_l = sz == "l"
    if base in ("bset", "bclr", "bchg", "btst", "tas", "nbcd", "abcd", "sbcd"):
        is_l = False      # memory forms are byte operations
    one = (2, 1, 2) if is_l else (1, 1, 1)
    acc = [0, 0, 0]

    def add(k):
        for i in range(3):
            acc[i] += one[i] * k
    mems = [_is_mem(x) for x in o]
    if base in ("move", "movea"):
        add(sum(mems))
    elif base in _READONLY:
        add(sum(mems))
    elif base in _RMW:
        if len(o) == 1:
            add(2 if mems[0] else 0)
        else:
            add((1 if mems[0] else 0) + (2 if mems[-1] else 0))
    else:   # muls/mulu/divs/divu/adda/suba/... : source operand read only
        add(1 if (o and mems[0]) else 0)
    return tuple(acc)


# ------------------------------------------------------------------ frames ---
def cmd_frames(a):
    frames = []  # per IRQ interval: dict
    cur = None
    prev = None  # (cyc, pc)
    for cyc, pc, mn, ops, irq in read_trace(a.trace):
        if prev is not None and cur is not None:
            d = cyc - prev[0]
            ppc = prev[1]
            cur["total"] += d
            if ppc in MAIN_WAIT:
                cur["idle_main"] += d
            elif ppc in SEC_WAIT:
                cur["idle_sec"] += d
        if pc == IRQ_ENTRY:
            # the interval ends with the exception sequence of the next IRQ
            if cur is not None:
                cur["end"] = cyc
                frames.append(cur)
            cur = {"start": cyc, "total": 0, "idle_main": 0, "idle_sec": 0}
        prev = (cyc, pc)
    for f in frames:
        f["busy"] = f["total"] - f["idle_main"] - f["idle_sec"]
    out = {"n": len(frames), "frames": frames}
    print(f"trace frames: {len(frames)}")
    if a.csv:
        rows = list(csv.DictReader(open(a.csv)))
        # align on period start: tap t0 is IRQ vector fetch time (12 MHz cycles since
        # power-on); trace cycles are totalcycles. Both count maincpu cycles from 0.
        by_t0 = {}
        for r in rows:
            by_t0[int(float(r["t0"]))] = r
        diffs = []
        for f in frames:
            # vector fetch happens a few cycles after the trace's IRQ line timestamp
            best = None
            for dt in range(-80, 81):
                r = by_t0.get(f["start"] + dt)
                if r is not None:
                    best = (dt, r)
                    break
            if best is None:
                continue
            dt, r = best
            tap_busy = float(r["busy"])
            tap_idle = float(r["idle_main"]) + float(r["idle_sec"])
            diffs.append({"frame": int(r["frame"]), "t0_offset": dt,
                          "trace_busy": f["busy"], "tap_busy": tap_busy,
                          "diff": tap_busy - f["busy"],
                          "trace_period": f["total"], "tap_period": float(r["period"]),
                          "trace_idle": f["idle_main"] + f["idle_sec"], "tap_idle": tap_idle})
        out["compare"] = diffs
        if diffs:
            ds = [d["diff"] for d in diffs]
            print(f"matched {len(diffs)} frames; tap-minus-trace busy: min {min(ds):.0f} "
                  f"max {max(ds):.0f} mean {sum(ds)/len(ds):.1f} cycles")
            rel = [abs(d["diff"]) / max(1.0, d["trace_busy"]) for d in diffs]
            print(f"max relative error {100*max(rel):.3f}% ; frames with |diff|>200 cyc: "
                  f"{sum(1 for x in ds if abs(x) > 200)}")
            for d in diffs[: a.show]:
                print(f"  frame {d['frame']:6d} trace {d['trace_busy']:8.0f} tap {d['tap_busy']:8.0f} "
                      f"diff {d['diff']:+6.0f}  period {d['trace_period']:.0f}/{d['tap_period']:.0f}")
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1))


# ----------------------------------------------------------------- profile ---
class InsnLen:
    """Instruction length (bytes) from the user's ROM, cached per PC."""

    def __init__(self):
        from capstone import Cs, CS_ARCH_M68K, CS_MODE_BIG_ENDIAN, CS_MODE_M68K_000
        import roms
        self.rom = roms.load_regions()["maincpu"]
        self.md = Cs(CS_ARCH_M68K, CS_MODE_BIG_ENDIAN | CS_MODE_M68K_000)
        self.cache = {}

    def __call__(self, pc):
        n = self.cache.get(pc)
        if n is None:
            n = 2
            if pc < len(self.rom):
                for ins in self.md.disasm(self.rom[pc:pc + 16], pc, 1):
                    n = ins.size
            self.cache[pc] = n
        return n


def cmd_profile(a):
    ilen = InsnLen() if a.cache_model else None
    excl = defaultdict(int)       # function -> exclusive cycles
    incl = defaultdict(int)       # function -> inclusive cycles
    calls = defaultdict(int)
    callers = defaultdict(lambda: defaultdict(int))
    thread_cycles = defaultdict(int)  # main / irq / idle
    n_irq = 0
    # 68020 I-cache model: 64 x 4-byte lines, direct mapped (index = A7..A2)
    icache = [-1] * 64
    fetch_long = 0
    fetch_miss = 0
    insn_bytes = 0
    n_insn = 0
    dacc16 = dacc32lo = dacc32hi = 0
    idle_insn = 0
    main_stack = ["main@0001C8"]
    irq_stack = []
    in_irq = False
    prev = None  # (cyc, pc, mnemonic)
    pending_call = False
    pending_ret = False
    pending_rte = False
    call_site = 0
    first = last = None

    def fname(pc):
        return f"sub_{pc:06X}"

    for cyc, pc, mn, ops, irqm in read_trace(a.trace):
        if first is None:
            first = cyc
        last = cyc
        if prev is not None:
            d = cyc - prev[0]
            ppc = prev[1]
            stack = irq_stack if prev[3] else main_stack
            if ppc in MAIN_WAIT or ppc in SEC_WAIT:
                thread_cycles["idle"] += d
                idle_insn += 1
            else:
                thread_cycles["irq" if prev[3] else "main"] += d
                if stack:
                    excl[stack[-1]] += d
                    for fn in set(stack):
                        incl[fn] += d
        # control flow bookkeeping for the instruction we are about to account next
        if irqm or (pc == IRQ_ENTRY and not in_irq):
            in_irq = True
            n_irq += 1
            irq_stack = ["irq6@000102"]
            calls["irq6@000102"] += 1
            pending_call = pending_ret = pending_rte = False
        elif pending_rte:
            in_irq = False
            pending_rte = False
        if pending_call:
            stack = irq_stack if in_irq else main_stack
            fn = fname(pc)
            stack.append(fn)
            calls[fn] += 1
            callers[fn][f"{call_site:06X}"] += 1
            pending_call = False
        elif pending_ret:
            stack = irq_stack if in_irq else main_stack
            if len(stack) > 1:
                stack.pop()
            pending_ret = False
        if mn.startswith("jsr") or mn.startswith("bsr"):
            pending_call = True
            call_site = pc
        elif mn in ("rts", "rtd", "rtr"):
            pending_ret = True
        elif mn == "rte":
            pending_rte = True
        if ilen is not None and pc not in MAIN_WAIT and pc not in SEC_WAIT:
            n = ilen(pc)
            insn_bytes += n
            n_insn += 1
            a16, a32lo, a32hi = mem_accesses(mn, ops)
            dacc16 += a16
            dacc32lo += a32lo
            dacc32hi += a32hi
            for la in range(pc & ~3, pc + n, 4):
                idx = (la >> 2) & 63
                tag = la >> 8
                fetch_long += 1
                if icache[idx] != tag:
                    icache[idx] = tag
                    fetch_miss += 1
        prev = (cyc, pc, mn, in_irq)

    span = (last - first) if first is not None else 0
    busy = thread_cycles["main"] + thread_cycles["irq"]
    res = {
        "trace": str(a.trace), "span_cycles": span, "irqs": n_irq,
        "thread_cycles": dict(thread_cycles),
        "functions": [],
    }
    for fn in sorted(set(excl) | set(incl), key=lambda f: -excl.get(f, 0)):
        top_callers = sorted(callers[fn].items(), key=lambda kv: -kv[1])[:4]
        res["functions"].append({"fn": fn, "excl": excl.get(fn, 0), "incl": incl.get(fn, 0),
                                 "calls": calls.get(fn, 0), "callers": top_callers})
    if ilen is not None:
        # memory access mix (68000 view): every 4 cycles is at most one bus access
        busy_insn_cyc = busy
        res["cache_model"] = {
            "insn": n_insn, "insn_bytes": insn_bytes,
            "fetch_longwords": fetch_long, "fetch_misses": fetch_miss,
            "miss_rate": fetch_miss / max(1, fetch_long),
            "fetch_words_68000": insn_bytes // 2,
            "busy_cycles_68000": busy_insn_cyc,
            "est_data_accesses": max(0, busy_insn_cyc // 4 - insn_bytes // 2),
            "data_acc16": dacc16, "data_acc32_aligned": dacc32lo, "data_acc32_misaligned": dacc32hi,
            "internal_cycles_68000": busy_insn_cyc - 4 * (insn_bytes // 2 + dacc16),
        }
    frames = max(1, n_irq)
    print(f"span {span} cycles = {span/200000:.1f} frames, IRQs {n_irq}")
    for k, v in sorted(thread_cycles.items()):
        print(f"  {k:5s} {v:12d} cycles  {v/frames:10.0f} /frame  {100*v/max(1,span):5.1f}%")
    print(f"\n{'function':16s} {'excl/frame':>11s} {'%busy':>6s} {'incl/frame':>11s} {'calls/fr':>9s}  callers")
    for f in res["functions"][: a.top]:
        print(f"{f['fn']:16s} {f['excl']/frames:11.0f} {100*f['excl']/max(1,busy):6.1f} "
              f"{f['incl']/frames:11.0f} {f['calls']/frames:9.2f}  "
              + " ".join(f"{c}x{n}" for c, n in f["callers"]))
    if ilen is not None:
        cm = res["cache_model"]
        print(f"\n68020 I-cache model: {cm['fetch_longwords']} longword fetches, miss rate "
              f"{100*cm['miss_rate']:.1f}%; 68000 fetch words {cm['fetch_words_68000']}, "
              f"est. data accesses {cm['est_data_accesses']} (cycles/4 - fetch words); parsed data "
              f"accesses: 16-bit bus {dacc16}, 32-bit bus {dacc32lo}..{dacc32hi}; implied 68000 "
              f"internal (non-bus) cycles {cm['internal_cycles_68000']}")
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("frames")
    p.add_argument("trace")
    p.add_argument("--csv", help="frames.csv of the same (debug) run, for validation")
    p.add_argument("--json")
    p.add_argument("--show", type=int, default=10)
    p.set_defaults(fn=cmd_frames)
    p = sub.add_parser("profile")
    p.add_argument("trace")
    p.add_argument("--json")
    p.add_argument("--top", type=int, default=40)
    p.add_argument("--cache-model", action="store_true", help="simulate the 68020 256-byte I-cache (needs ROMs)")
    p.set_defaults(fn=cmd_profile)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
