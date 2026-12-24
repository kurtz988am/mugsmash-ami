#!/usr/bin/env python3
"""Mug Smashers 68000 code map, reference classification and relocation analysis.

Runs entirely from the user's own ROMs (tools/roms.py verifies them) plus the
optional dynamic data collected by tools/analysis/code_cov_run.py under
build/code/runs/*/ (pcs.json = executed PCs, taps.tsv = per-instruction memory
region accesses, romdata.tsv = ROM words read as data, ramuse.tsv, summary.txt).

Everything it writes goes to build/code/ (gitignored): the full listing, the
coverage map, reference/pointer/IO/hazard/patch tables and stats.json, which
docs/analysis/code-map.md summarises (numbers and addresses only).

Usage:
  tools/.venv/bin/python tools/analysis/code_disasm.py [--runs build/code/runs] [--out build/code]
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(HERE))

import roms  # noqa: E402
from code_m68k import Bad, Decoder, EA  # noqa: E402

ROM_END = 0x80000

# ---------------------------------------------------------------- regions
REGIONS = [
    ("rom", 0x000000, 0x07FFFF),
    ("vram0", 0x080000, 0x080FFF),
    ("vram1", 0x082000, 0x082FFF),
    ("scroll", 0x0C0000, 0x0C0007),
    ("palette", 0x100000, 0x1005FF),
    ("regs2", 0x140000, 0x140007),
    ("inputs", 0x180000, 0x180007),
    ("workram", 0x1C0000, 0x1CFFFF),
    ("sprram", 0x200000, 0x203FFF),
]
IO_REGIONS = {"vram0", "vram1", "scroll", "palette", "regs2", "inputs", "sprram"}
REG_NAMES = {
    0x0C0000: "scroll0x", 0x0C0002: "scroll0y", 0x0C0004: "scroll1x", 0x0C0006: "scroll1y",
    0x140000: "regs2+0", 0x140002: "soundlatch", 0x140004: "regs2+4(irq ack?)", 0x140006: "regs2+6",
    0x180000: "IN0", 0x180002: "IN1", 0x180004: "IN2", 0x180006: "IN3",
}


def region_of(addr: int | None) -> str:
    if addr is None:
        return "unknown"
    a = addr & 0xFFFFFF
    for name, lo, hi in REGIONS:
        if lo <= a <= hi:
            return name
    return "unmapped"


# ---------------------------------------------------------------- helpers
def be32(rom: bytes, a: int) -> int:
    return struct.unpack_from(">I", rom, a)[0]


def be16(rom: bytes, a: int) -> int:
    return struct.unpack_from(">H", rom, a)[0]


class Analyzer:
    def __init__(self, rom: bytes):
        self.rom = rom
        self.N = len(rom)
        self.dec = Decoder(rom)
        self.insns: dict = {}
        self.origin: dict[int, str] = {}
        self.owner = [-1] * self.N
        self.bad: dict[int, str] = {}
        self.conflicts: dict[int, str] = {}
        self.indirect: set[int] = set()
        self.xrefs: dict[int, list] = collections.defaultdict(list)
        self.func_entries: dict[int, str] = {}
        self.jumptables: list[dict] = []
        self.fill_end = self._find_fill()

    # ------------------------------------------------------------ fill
    def _find_fill(self):
        runs = []
        i, n, r = 0, self.N, self.rom
        while i < n:
            j = i
            while j < n and r[j] == r[i]:
                j += 1
            if j - i >= 256:
                runs.append((i, j, r[i]))
            i = j
        self.fill_runs = runs
        return runs

    def is_fill(self, a: int) -> bool:
        return any(lo <= a < hi for lo, hi, _ in self.fill_runs)

    # ------------------------------------------------------------ descent
    def try_explore(self, entries, tag: str) -> int:
        """Explore heuristic entries; roll everything back if the new code hits a
        bad decode or overlaps existing code (=> the 'pointers' were data)."""
        self._added = []
        nb, nc = len(self.bad), len(self.conflicts)
        bad0, conf0 = dict(self.bad), dict(self.conflicts)
        xr0 = {k: list(v) for k, v in self.xrefs.items()}
        fe0 = dict(self.func_entries)
        ind0 = set(self.indirect)
        n = self.explore(entries, tag)
        if len(self.bad) != nb or len(self.conflicts) != nc or self.bad != bad0 or self.conflicts != conf0:
            for a in self._added:
                i = self.insns.pop(a)
                self.origin.pop(a, None)
                for b in range(a, a + i.size):
                    self.owner[b] = -1
            self.bad, self.conflicts = bad0, conf0
            self.xrefs = collections.defaultdict(list, xr0)
            self.func_entries = fe0
            self.indirect = ind0
            return -1
        return n

    def explore(self, entries, tag: str, sandbox: bool = False) -> int:
        """Recursive descent.  Returns number of new instructions."""
        n0 = len(self.insns)
        if not hasattr(self, "_added"):
            self._added = []
        work = list(entries)
        while work:
            a = work.pop()
            path_start = True
            while True:
                if a in self.insns:
                    break
                if not (0 <= a < ROM_END) or a & 1:
                    self.bad[a] = "target outside ROM or odd"
                    break
                if self.owner[a] != -1:
                    self.conflicts[a] = f"inside insn at {self.owner[a]:06x} ({tag})"
                    break
                try:
                    i = self.dec.decode(a)
                except Bad as e:
                    self.bad[a] = f"{e} ({tag}{'' if path_start else ', fallthrough'})"
                    break
                if any(self.owner[b] != -1 for b in range(a, a + i.size)):
                    self.conflicts[a] = f"overlaps following insn ({tag})"
                    break
                self.insns[a] = i
                self.origin[a] = tag
                self._added.append(a)
                for b in range(a, a + i.size):
                    self.owner[b] = a
                path_start = False
                f = i.flow
                if f in ("bra", "bcc", "dbcc", "bsr") or (f in ("jsr", "jmp") and i.target is not None):
                    t = i.target
                    self.xrefs[t].append((a, f))
                    if f in ("bsr", "jsr"):
                        self.func_entries.setdefault(t, "call")
                    work.append(t)
                elif f in ("jsr", "jmp"):
                    self.indirect.add(a)
                if not i.falls_through():
                    break
                a += i.size
        return len(self.insns) - n0

    # ------------------------------------------------------------ previous insn
    def prev_insn(self, a: int):
        for k in range(2, 12, 2):
            b = a - k
            if b in self.insns and b + self.insns[b].size == a:
                return b
        return None

    def plausible_code_ptr(self, v: int) -> bool:
        if v & 1 or not (0x100 <= v < ROM_END) or self.is_fill(v):
            return False
        if v in self.insns:
            return True
        if self.owner[v] != -1:
            return False
        try:
            self.dec.decode(v)
        except Bad:
            return False
        return True

    def scan_ptr_table(self, T: int, maxn: int = 256, allow_null: bool = True):
        """Enumerate a table of 32-bit code pointers starting at T."""
        out = []
        k = 0
        while k < maxn:
            a = T + 4 * k
            if a + 4 > self.N or self.owner[a] != -1 or self.owner[a + 2] != -1:
                break
            if k > 0 and a in self.table_starts:
                break
            v = be32(self.rom, a)
            if v == 0 and allow_null:
                out.append(0)
            elif self.plausible_code_ptr(v):
                out.append(v)
            else:
                break
            k += 1
        while out and out[-1] == 0:
            out.pop()
        return out

    def resolve_jumptables(self) -> int:
        """Pattern: base := #T / lea T ; An := (base, Dx) ; jsr/jmp (An)."""
        added = 0
        self.table_starts = {t["table"] for t in self.jumptables}
        for site in sorted(self.indirect):
            if any(t["site"] == site for t in self.jumptables):
                continue
            i = self.insns[site]
            e = i.ops[0][0]
            if e.mode != "ind":
                continue
            reg = e.reg
            # walk back looking for movea.l d8(Ab,Xn),An / movea.l (Ab),An
            b = self.prev_insn(site)
            base_reg = None
            steps = 0
            T = None
            while b is not None and steps < 10:
                pi = self.insns[b]
                if pi.name in ("movea", "move") and pi.sz == "l" and pi.ops[1][0].mode == "an" and pi.ops[1][0].reg == reg and base_reg is None:
                    src = pi.ops[0][0]
                    if src.mode in ("d8anx", "ind", "d16an"):
                        base_reg = src.reg
                    elif src.mode in ("d8pcx", "d16pc"):
                        T = src.addr
                        break
                    else:
                        break
                elif base_reg is not None and pi.ops and pi.ops[-1][0].mode == "an" and pi.ops[-1][0].reg == base_reg:
                    src = pi.ops[0][0]
                    if pi.name == "lea" and src.mode in ("absl", "absw", "d16pc"):
                        T = src.addr & 0xFFFFFF
                    elif pi.name == "movea" and src.mode == "imm":
                        T = src.imm & 0xFFFFFF
                    break
                b = self.prev_insn(b)
                steps += 1
            if T is None or not (0 <= T < ROM_END):
                continue
            ents = self.scan_ptr_table(T)
            self.jumptables.append({"site": site, "table": T, "entries": ents, "kind": "abs32 via An"})
            self.table_starts.add(T)
            for v in ents:
                if v:
                    self.func_entries.setdefault(v, "jumptable")
                    self.xrefs[v].append((T, "jtab"))
            added += self.explore([v for v in ents if v], "jtab")
        return added


# ====================================================================== dataflow
UNK = None  # unknown register value


def meet(x, y):
    if x == y:
        return x
    if x is None or y is None:
        return None
    if x[0] == y[0]:
        return (x[0], None)
    return None


def make_val(addr: int):
    addr &= 0xFFFFFF
    return (region_of(addr), addr)


class Dataflow:
    """Intra-procedural forward propagation of address-register values.

    Each An is UNK or (region, exact address or None).  A5 is pinned to
    $1C0000 and A7 to the stack (work RAM) when verified invariant."""

    def __init__(self, an: Analyzer, a5_global: bool):
        self.an = an
        self.a5_global = a5_global
        self.instate: dict[int, tuple] = {}
        self.clobbers = self._callee_clobbers()

    def entry_state(self):
        s = [UNK] * 8
        if self.a5_global:
            s[5] = ("workram", 0x1C0000)
        s[7] = ("workram", None)
        return tuple(s)

    def _writes_an(self, i):
        """Address registers written by insn i (excluding movem restores from the stack)."""
        w = set()
        for e, acc in i.ops:
            if e.mode == "an" and "w" in acc:
                w.add(e.reg)
            if e.mode in ("postinc", "predec"):
                pass  # pointer bump stays in region
        if i.name == "movem" and i.ops[1][1] == "r":
            mask = i.ops[0][0].imm
            src = i.ops[1][0]
            regs = [r - 8 for r in range(8, 16) if mask & (1 << r)]
            if not (src.mode == "postinc" and src.reg == 7):
                w.update(regs)
        if i.name in ("link", "unlk"):
            w.add(i.ops[0][0].reg)
        return w

    def _callee_clobbers(self):
        an = self.an
        # per-entry set of An written in its intra-procedural body, then transitively
        direct = {}
        calls = {}
        for f in an.func_entries:
            if f not in an.insns:
                continue
            seen = set()
            work = [f]
            w = set()
            cs = set()
            while work:
                a = work.pop()
                while a in an.insns and a not in seen:
                    seen.add(a)
                    i = an.insns[a]
                    w |= self._writes_an(i)
                    if i.flow in ("bra", "bcc", "dbcc"):
                        work.append(i.target)
                    if i.flow in ("bsr", "jsr"):
                        if i.target is not None:
                            cs.add(i.target)
                        else:
                            w |= {0, 1, 2, 3, 4, 6}
                    if i.flow == "jmp":
                        if i.target is not None:
                            work.append(i.target)
                        else:
                            w |= {0, 1, 2, 3, 4, 6}
                    if not i.falls_through():
                        break
                    a += i.size
            direct[f] = w
            calls[f] = cs
        res = {f: set(v) for f, v in direct.items()}
        changed = True
        while changed:
            changed = False
            for f in res:
                for c in calls[f]:
                    extra = res.get(c, {0, 1, 2, 3, 4, 6}) - res[f]
                    if extra:
                        res[f] |= extra
                        changed = True
        return res

    def transfer(self, i, st):
        s = list(st)
        name = i.name
        ops = i.ops
        # pointer bumps
        for e, acc in ops:
            if e.mode in ("postinc", "predec") and s[e.reg] is not None and e.reg != 7:
                s[e.reg] = (s[e.reg][0], None)
        if name == "lea":
            e, dst = ops[0][0], ops[1][0].reg
            s[dst] = self.ea_value(e, st)
        elif name == "movea":
            e, dst = ops[0][0], ops[1][0].reg
            if e.mode == "imm":
                v = e.imm
                if i.sz == "w":
                    v = (v - 0x10000 if v & 0x8000 else v) & 0xFFFFFFFF
                s[dst] = make_val(v)
            elif e.mode == "an":
                s[dst] = st[e.reg]
            else:
                s[dst] = UNK
        elif name in ("adda", "suba"):
            e, dst = ops[0][0], ops[1][0].reg
            cur = st[dst]
            if cur is not None:
                if e.mode == "imm" and cur[1] is not None:
                    d = e.imm
                    if i.sz == "w":
                        d = d - 0x10000 if d & 0x8000 else d
                    s[dst] = make_val(cur[1] + d if name == "adda" else cur[1] - d)
                    if s[dst][0] != cur[0]:
                        s[dst] = (cur[0], None)
                else:
                    s[dst] = (cur[0], None)
        elif name in ("addq", "subq") and ops[1][0].mode == "an":
            r = ops[1][0].reg
            if st[r] is not None:
                s[r] = (st[r][0], None)
        elif name == "exg" and ops[0][0].mode == "an" and ops[1][0].mode == "an":
            s[ops[0][0].reg], s[ops[1][0].reg] = st[ops[1][0].reg], st[ops[0][0].reg]
        else:
            for r in self._writes_an(i):
                s[r] = UNK
            if name == "link":
                r = ops[0][0].reg
                s[r] = ("workram", None)
            if name == "unlk":
                s[ops[0][0].reg] = UNK
        if i.flow in ("bsr", "jsr"):
            cl = self.clobbers.get(i.target, {0, 1, 2, 3, 4, 6}) if i.target is not None else {0, 1, 2, 3, 4, 6}
            for r in cl:
                if r != 7 and not (r == 5 and self.a5_global):
                    s[r] = UNK
        if self.a5_global:
            s[5] = ("workram", 0x1C0000)
        s[7] = ("workram", None)
        return tuple(s)

    def ea_value(self, e: EA, st):
        """Address computed by an EA (for lea and for classification)."""
        if e.mode in ("absw", "absl"):
            return make_val(e.addr)
        if e.mode == "d16pc":
            return make_val(e.addr)
        if e.mode == "d8pcx":
            return ("rom", None)
        if e.mode in ("ind", "postinc", "predec", "d16an", "d8anx"):
            v = st[e.reg]
            if v is None:
                return UNK
            if e.mode == "d16an" and v[1] is not None:
                nv = make_val(v[1] + e.disp)
                return nv if nv[0] == v[0] else (v[0], None) if e.reg != 5 else nv
            if e.mode in ("ind",) and v[1] is not None:
                return v
            if e.mode == "d8anx" and v[1] is not None:
                return (region_of(v[1] + e.disp), None)
            return (v[0], None)
        return UNK

    def run(self, entries):
        """Seed function entries, propagate; then seed still-unreached code (orphans)."""
        an = self.an
        pending = [e for e in entries if e in an.insns]
        while pending:
            work = collections.deque()
            for e in pending:
                if e not in self.instate:
                    self.instate[e] = self.entry_state()
                    work.append(e)
            self._propagate(work)
            pending = []
            for a in sorted(an.insns):
                if a not in self.instate:
                    pending.append(a)
                    break

    def _propagate(self, work):
        an = self.an
        while work:
            a = work.popleft()
            i = an.insns[a]
            out = self.transfer(i, self.instate[a])
            succ = []
            if i.falls_through():
                succ.append(a + i.size)
            if i.flow in ("bra", "bcc", "dbcc") or (i.flow == "jmp" and i.target is not None):
                succ.append(i.target)
            for b in succ:
                if b not in an.insns:
                    continue
                old = self.instate.get(b)
                new = out if old is None else tuple(meet(x, y) for x, y in zip(old, out))
                if new != old:
                    self.instate[b] = new
                    work.append(b)


# ====================================================================== dynamic data
def load_dynamic(runs_dir: Path):
    runs = {}
    for d in sorted(glob.glob(str(runs_dir / "*"))):
        p = Path(d)
        info = {"name": p.name}
        if (p / "pcs.json").exists():
            try:
                j = json.loads((p / "pcs.json").read_text())
                info["pcs"] = {pc: (ff, h) for pc, ff, h in j["pcs"]}
                info["frames"] = j["frames"]
                info["idle"] = j.get("idle", [])
                info["idle_set"] = {int(x, 16) for x in j.get("idle_set", [])}
            except Exception as ex:  # noqa: BLE001
                info["error"] = str(ex)
        if (p / "taps.tsv").exists():
            taps = []
            with open(p / "taps.tsv") as f:
                next(f)
                for line in f:
                    reg, rw, pc, cnt, lo, hi, mask = line.rstrip("\n").split("\t")
                    taps.append((reg, rw, int(pc, 16), int(cnt), int(lo, 16), int(hi, 16), int(mask, 16)))
            info["taps"] = taps
        if (p / "romdata.tsv").exists():
            rd = {}
            with open(p / "romdata.tsv") as f:
                next(f)
                for line in f:
                    a, c, pc = line.split("\t")
                    rd[int(a, 16)] = (int(c), int(pc, 16))
            info["romdata"] = rd
        if (p / "ramuse.tsv").exists():
            ru = {}
            with open(p / "ramuse.tsv") as f:
                next(f)
                for line in f:
                    a, fl = line.split("\t")
                    ru[int(a, 16)] = int(fl)
            info["ramuse"] = ru
        if (p / "events.tsv").exists():
            ev = []
            with open(p / "events.tsv") as f:
                next(f, None)
                for line in f:
                    parts = line.rstrip("\n").split("\t")
                    if len(parts) == 5:
                        ev.append((int(parts[0]), int(parts[1], 16), int(parts[2], 16), int(parts[3], 16), int(parts[4], 16)))
            info["events"] = ev
        if (p / "summary.txt").exists():
            info["summary"] = dict(l.split("\t", 1) for l in (p / "summary.txt").read_text().split("\n") if "\t" in l)
        if len(info) > 1:
            runs[p.name] = info
    return runs


# ====================================================================== main analysis
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default=str(ROOT / "build/code/runs"))
    ap.add_argument("--out", default=str(ROOT / "build/code"))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    rom = roms.load_regions()["maincpu"]
    an = Analyzer(rom)
    stats: dict = {"rom_size": len(rom)}

    # ---------------------------------------------------------- vectors
    vec = struct.unpack(">64I", rom[:256])
    stats["reset_ssp"] = f"{vec[0]:06x}"
    stats["reset_pc"] = f"{vec[1]:06x}"
    vec_entries = sorted({v for i, v in enumerate(vec) if i >= 1 and v not in (0,) and v < ROM_END})
    stats["vectors_nonzero"] = {f"{i*4:03x}": f"{v:06x}" for i, v in enumerate(vec) if i >= 1 and v}
    stats["vectors_zero_count"] = sum(1 for i, v in enumerate(vec) if i >= 2 and v == 0)
    for v in vec_entries:
        an.func_entries[v] = "vector"
    an.explore(vec_entries, "static")
    n_vec = len(an.insns)
    rounds = 0
    while True:
        rounds += 1
        added = an.resolve_jumptables()
        if not added:
            break
    stats["static_rounds"] = rounds

    # ---------------------------------------------------------- code-referenced pointer tables
    # any ROM data address taken by code (abs.L/abs.W/PC-rel/#imm) whose first long is a code pointer
    def code_refs_to_rom():
        for addr, i in an.insns.items():
            for e, acc in i.ops:
                t = None
                if e.mode in ("absl", "absw", "d16pc", "d8pcx"):
                    t = e.addr & 0xFFFFFF
                elif e.mode == "imm" and i.sz == "l":
                    t = e.imm
                if t is not None and 0x100 <= t < ROM_END and an.owner[t] == -1 and not t & 1:
                    yield addr, t

    ptab_added = 0
    rejected_tables = []
    for _ in range(5):
        new = 0
        an.table_starts = {t["table"] for t in an.jumptables}
        for site, T in sorted(set(code_refs_to_rom())):
            if T in an.table_starts:
                continue
            if an.owner[T] != -1:
                continue
            v = be32(rom, T)
            if not (v and an.plausible_code_ptr(v) and v >= 0x200):
                continue
            ents = an.scan_ptr_table(T, allow_null=True)
            nz = [x for x in ents if x]
            if len(nz) < 1:
                continue
            fe_before = dict(an.func_entries)
            for x in nz:
                an.func_entries.setdefault(x, "ptrtable")
            got = an.try_explore(nz, "ptrtab")
            if got < 0:
                an.func_entries = fe_before
                rejected_tables.append((site, T, len(nz)))
                continue
            an.jumptables.append({"site": site, "table": T, "entries": ents, "kind": "code-referenced ptr table"})
            an.table_starts.add(T)
            for x in nz:
                an.xrefs[x].append((T, "ptab"))
            new += got
        new += an.resolve_jumptables()
        ptab_added += new
        if not new:
            break
    stats["ptr_tables_rejected"] = [[f"{a_:06x}", f"{b_:06x}", c_] for a_, b_, c_ in rejected_tables]
    static_set = set(an.insns)
    stats["static_insns_vectors_only"] = n_vec
    stats["static_insns"] = len(static_set)

    # ---------------------------------------------------------- wait-for-vblank loops
    wait_loops = []
    for addr in sorted(an.insns):
        i = an.insns[addr]
        if i.name == "tst" and i.ops[0][0].mode == "d16an" and i.ops[0][0].reg == 5:
            j = an.insns.get(addr + i.size)
            if j is not None and j.flow == "bcc" and j.target == addr:
                wait_loops.append((addr, addr + i.size, 0x1C0000 + i.ops[0][0].disp))
    stats["wait_loops"] = [[f"{a_:06x}", f"{b_:06x}", f"{v_:06x}"] for a_, b_, v_ in wait_loops]
    wait_pcs = {x for a_, b_, _ in wait_loops for x in (a_, b_)}

    # ---------------------------------------------------------- dynamic
    runs = load_dynamic(Path(a.runs))
    dyn_pcs: dict[int, int] = {}
    run_info = {}
    for name, r in runs.items():
        if "pcs" in r:
            for pc, (ff, h) in r["pcs"].items():
                dyn_pcs[pc] = dyn_pcs.get(pc, 0) + h
            fr = r["frames"]
            idle = r.get("idle", [])
            run_info[name] = {"unique_pcs": len(r["pcs"]), "frames": len(fr) - 1}
            if fr and idle and len(idle) == len(fr):
                # per-frame busy estimate from the time spent in the wait-for-vblank loops:
                # tst.w d16(a5) = 12 cycles, bne.b taken = 10 cycles -> 11 cycles per idle instruction;
                # 12 MHz / 60 Hz = 200,000 cycles per frame.  Valid only if the run's idle set
                # contains every wait loop (older runs only counted $1A08/$1A0C).
                complete = wait_pcs <= r.get("idle_set", set())
                frames_used = [k for k in range(60, len(fr) - 1) if fr[k] > 0]
                if frames_used:
                    ins = sorted(fr[k] for k in frames_used)
                    run_info[name]["instr_per_frame_median"] = ins[len(ins) // 2]
                    run_info[name]["instr_per_frame_max"] = ins[-1]
                    run_info[name]["traced_frames"] = len(frames_used)
                    if complete:
                        busy = sorted(1.0 - min(1.0, idle[k] * 11 / 200000.0) for k in frames_used)
                        run_info[name]["busy_frac_median"] = round(busy[len(busy) // 2], 3)
                        run_info[name]["busy_frac_p95"] = round(busy[int(len(busy) * 0.95)], 3)
                        run_info[name]["busy_frac_max"] = round(busy[-1], 3)
                        run_info[name]["busy_frac_mean"] = round(sum(busy) / len(busy), 3)
                        run_info[name]["frames_without_idle"] = sum(1 for k in frames_used if idle[k] == 0)
                    else:
                        run_info[name]["busy"] = "n/a (run used an incomplete idle-loop set)"
        if "summary" in r:
            run_info.setdefault(name, {})["summary"] = r["summary"]
    stats["runs"] = run_info
    dyn_outside_rom = sorted(pc for pc in dyn_pcs if pc >= ROM_END)
    stats["dynamic_pcs_total"] = len(dyn_pcs)
    stats["dynamic_pcs_outside_rom"] = [f"{x:06x}" for x in dyn_outside_rom[:50]]
    dyn_missing = sorted(pc for pc in dyn_pcs if pc < ROM_END and pc not in static_set)
    stats["dynamic_pcs_not_in_static"] = len(dyn_missing)
    stats["dynamic_pcs_inside_static_insn"] = [f"{pc:06x}" for pc in dyn_missing if an.owner[pc] != -1][:50]
    n_before = len(an.insns)
    an.explore(dyn_missing, "dyn")
    while an.resolve_jumptables():
        pass
    stats["dyn_only_insns"] = len(an.insns) - n_before

    # ---------------------------------------------------------- service / test mode
    svc = {}
    normal_pcs = set()
    for name, r in runs.items():
        if "pcs" in r and not name.startswith("cov_svc") and r.get("summary", {}).get("service") != "true":
            normal_pcs |= set(r["pcs"])
    if "cov_svc_boot" in runs and "pcs" in runs["cov_svc_boot"]:
        tm = set(runs["cov_svc_boot"]["pcs"]) - normal_pcs
        svc["testmode_only_insns"] = len(tm)
        svc["testmode_only_bytes"] = sum(an.insns[x].size for x in tm if x in an.insns)
        svc["testmode_range"] = [f"{min(tm):06x}", f"{max(tm):06x}"] if tm else None
    if "cov_svc_rt" in runs and "pcs" in runs["cov_svc_rt"]:
        r = runs["cov_svc_rt"]
        at = int(r.get("summary", {}).get("service_at", "-1"))
        late = {pc for pc, (ff, h) in r["pcs"].items() if ff > at + 1}
        svc["runtime_toggle_frame"] = at
        svc["pcs_first_executed_after_toggle"] = len(late)
        svc["of_which_testmode_code"] = len(late & (set(runs["cov_svc_boot"]["pcs"]) - normal_pcs)) if "cov_svc_boot" in runs and "pcs" in runs["cov_svc_boot"] else None
        svc["dip_reader_4716_hits_after_toggle"] = 0x4716 in late
    stats["service_mode"] = svc

    # ---------------------------------------------------------- sound latch writes per frame
    snd = {}
    for name, r in runs.items():
        ev = [e for e in r.get("events", []) if e[2] == 0x140002]
        if not ev:
            continue
        per = collections.Counter(e[0] for e in ev)
        dist = collections.Counter(per.values())
        sites = collections.Counter(e[1] for e in ev)
        same_frame_nonzero = sum(1 for f_, c_ in per.items() if c_ > 1 and sum(1 for e in ev if e[0] == f_ and e[3] & 0xFF) > 1)
        snd[name] = {"writes": len(ev), "frames_with_writes": len(per), "writes_per_frame_hist": dict(sorted(dist.items())),
                     "sites": {f"{k:06x}": v for k, v in sorted(sites.items())},
                     "frames_with_2plus_nonzero_cmds": same_frame_nonzero,
                     "distinct_values": len({e[3] & 0xFF for e in ev})}
    stats["soundlatch"] = snd

    # ---------------------------------------------------------- function entries list
    for pc in dyn_missing:
        if pc in an.insns and an.prev_insn(pc) is None:
            an.func_entries.setdefault(pc, "dynamic")

    # ---------------------------------------------------------- A5 invariant
    a5_writes = []
    for addr, i in an.insns.items():
        dfw = Dataflow.__new__(Dataflow)
        if 5 in Dataflow._writes_an(dfw, i) or (i.name in ("adda", "suba", "addq", "subq", "exg", "lea", "movea") and any(e.mode == "an" and e.reg == 5 and "w" in acc for e, acc in i.ops)):
            a5_writes.append(addr)
    stats["a5_write_sites"] = [f"{x:06x}" for x in sorted(a5_writes)]
    a5_global = all(an.insns[x].name == "lea" and an.insns[x].ops[0][0].mode == "absl" and an.insns[x].ops[0][0].addr == 0x1C0000 for x in a5_writes)
    stats["a5_global"] = a5_global

    df = Dataflow(an, a5_global)
    df.run(sorted(an.func_entries))

    # ---------------------------------------------------------- dynamic taps per pc
    tap_regions: dict[int, dict] = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 1 << 30, -1, 0]))
    romdata_words: dict[int, tuple] = {}
    ramuse_all: dict[int, int] = {}
    minsp = None
    for name, r in runs.items():
        for reg, rw, pc, cnt, lo, hi, mask in r.get("taps", []):
            e = tap_regions[pc][(reg, rw)]
            e[0] += cnt
            e[1] = min(e[1], lo)
            e[2] = max(e[2], hi)
            e[3] |= mask
        for addr, (c, pc) in r.get("romdata", {}).items():
            if addr not in romdata_words:
                romdata_words[addr] = (c, pc)
            else:
                romdata_words[addr] = (romdata_words[addr][0] + c, romdata_words[addr][1])
        for addr, fl in r.get("ramuse", {}).items():
            ramuse_all[addr] = ramuse_all.get(addr, 0) | fl
        s = r.get("summary", {})
        if s.get("minsp") and "ram" in s.get("taps", ""):
            v = int(s["minsp"], 16)
            if v < 0x1D0000:
                minsp = v if minsp is None else min(minsp, v)
    stats["min_sp_observed"] = f"{minsp:06x}" if minsp is not None else None
    if minsp is not None:
        stats["max_stack_depth_bytes"] = 0x1C3FF0 - minsp

    # filter ROM data reads: drop branch-target prefetch (reads of code bytes by flow insns)
    data_read = {}
    fetch_noise = 0
    for addr, (c, pc) in romdata_words.items():
        if an.owner[addr] != -1:
            pi = an.insns.get(pc)
            if pi is None or pi.flow != "seq" or pc in (0,):
                fetch_noise += 1
                continue
        data_read[addr] = (c, pc)
    stats["rom_data_words_read"] = len(data_read)
    stats["rom_fetch_noise_words"] = fetch_noise
    code_bytes_read_as_data = sorted(a_ for a_ in data_read if an.owner[a_] != -1)
    stats["code_words_read_as_data"] = len(code_bytes_read_as_data)
    stats["code_words_read_as_data_pcs"] = sorted({f"{data_read[x][1]:06x}" for x in code_bytes_read_as_data})[:40]

    # ---------------------------------------------------------- truncate overlapping tables
    starts = sorted({t["table"] for t in an.jumptables})
    for t in an.jumptables:
        nxt = [x for x in starts if x > t["table"]]
        if nxt:
            lim = (nxt[0] - t["table"]) // 4
            if len(t["entries"]) > lim:
                t["entries"] = t["entries"][:lim]
    # ---------------------------------------------------------- byte classification
    N = len(rom)
    cls = bytearray(N)  # 0 unknown/data,1 code-exec,2 code-static-unexec,3 data-read,4 fill,5 vectors, 6 ptr-table
    for lo, hi, _ in an.fill_runs:
        for b in range(lo, hi):
            cls[b] = 4
    for b in range(0, 0x100):
        cls[b] = 5
    for t in an.jumptables:
        for b in range(t["table"], t["table"] + 4 * len(t["entries"])):
            if cls[b] in (0, 4):
                cls[b] = 6
    for addr in data_read:
        for b in (addr, addr + 1):
            if cls[b] in (0,):
                cls[b] = 3
    exec_set = set(pc for pc in dyn_pcs if pc in an.insns)
    for addr, i in an.insns.items():
        c = 1 if addr in exec_set else 2
        for b in range(addr, addr + i.size):
            cls[b] = c
    counts = collections.Counter(cls)
    names = {0: "data_unread_or_unknown", 1: "code_executed", 2: "code_not_executed", 3: "data_read", 4: "fill", 5: "vector_table", 6: "pointer_tables"}
    stats["bytes"] = {names[k]: counts.get(k, 0) for k in names}
    stats["code_bytes_total"] = counts.get(1, 0) + counts.get(2, 0)
    origin_bytes = collections.Counter()
    origin_insns = collections.Counter()
    for addr, i in an.insns.items():
        origin_bytes[an.origin[addr]] += i.size
        origin_insns[an.origin[addr]] += 1
    stats["code_by_origin"] = {k: {"insns": origin_insns[k], "bytes": origin_bytes[k]} for k in origin_insns}
    exec_by_origin = collections.Counter(an.origin[pc] for pc in exec_set)
    stats["executed_insns_by_origin"] = dict(exec_by_origin)
    stats["executed_insns"] = len(exec_set)
    stats["insns_total"] = len(an.insns)
    stats["code_extent"] = [f"{min(an.insns):06x}", f"{max(a_ + i.size for a_, i in an.insns.items()):06x}"]
    stats["bad_decodes"] = {f"{k:06x}": v for k, v in sorted(an.bad.items())}
    stats["conflicts"] = {f"{k:06x}": v for k, v in sorted(an.conflicts.items())}
    stats["jumptables"] = [{"site": f"{t['site']:06x}", "table": f"{t['table']:06x}", "n": len(t["entries"]),
                            "nonnull": sum(1 for x in t["entries"] if x), "kind": t["kind"]} for t in an.jumptables]
    stats["indirect_sites"] = [f"{x:06x}" for x in sorted(an.indirect)]
    stats["function_entries"] = len(an.func_entries)
    stats["function_entries_by_kind"] = dict(collections.Counter(an.func_entries.values()))

    # contiguous blocks (for the memory map)
    blocks = []
    cur = None
    for b in range(N):
        k = cls[b]
        kk = {1: "code", 2: "code", 3: "data", 0: "data", 6: "data", 4: "fill", 5: "vectors"}[k]
        if cur and cur[0] == kk:
            cur[2] = b + 1
        else:
            if cur:
                blocks.append(cur)
            cur = [kk, b, b + 1]
    blocks.append(cur)
    # merge small data gaps (<64 bytes) inside code into code for the coarse map
    coarse = []
    for blk in blocks:
        if coarse and blk[0] == coarse[-1][0]:
            coarse[-1][2] = blk[2]
        elif coarse and blk[2] - blk[1] < 64 and blk[0] == "data" and coarse[-1][0] == "code":
            coarse[-1][2] = blk[2]
        else:
            coarse.append(list(blk))
    merged = []
    for blk in coarse:
        if merged and merged[-1][0] == blk[0]:
            merged[-1][2] = blk[2]
        else:
            merged.append(blk)
    stats["coarse_map"] = [[k, f"{lo:06x}", f"{hi:06x}", hi - lo] for k, lo, hi in merged if hi - lo >= 1024]

    # ---------------------------------------------------------- reference classification
    refs = []  # rows
    region_mode = collections.Counter()
    region_mode_exec = collections.Counter()
    io_sites = []
    abs_rom_refs = []
    imm_ptrs = []
    sprram_const_sites = []
    for addr in sorted(an.insns):
        i = an.insns[addr]
        st = df.instate.get(addr)
        executed = addr in exec_set
        dyn = tap_regions.get(addr, {})
        dyn_regs = sorted({k[0] for k in dyn})
        for idx, (e, acc) in enumerate(i.ops):
            mode = None
            region = None
            exact = None
            if e.mode in ("absw", "absl"):
                mode = "abs.W" if e.mode == "absw" else "abs.L"
                exact = e.addr & 0xFFFFFF
                region = region_of(exact)
            elif e.mode in ("d16pc", "d8pcx"):
                mode = "PC-rel"
                exact = e.addr if e.mode == "d16pc" else None
                region = "rom"
            elif e.mode in ("ind", "postinc", "predec", "d16an", "d8anx"):
                if e.reg == 5 and a5_global:
                    mode = "A5-rel"
                    region = "workram"
                    if e.mode in ("d16an", "ind"):
                        exact = 0x1C0000 + (e.disp if e.mode == "d16an" else 0)
                elif e.reg == 7:
                    mode = "A7 (stack)"
                    region = "workram"
                elif e.reg == 6 and st is not None and st[6] is not None and st[6][0] == "workram" and st[6][1] is None:
                    mode = "A6 (frame)"
                    region = "workram"
                else:
                    v = df.ea_value(e, st) if st is not None else None
                    if v is not None:
                        mode = "An (constant base)"
                        region = v[0]
                        exact = v[1]
                    else:
                        mode = "An (loaded/unknown)"
                        region = "unknown"
            elif e.mode == "imm" and i.sz == "l" and acc != "n":
                v = e.imm
                rg = region_of(v)
                if v >= 0x100 and rg != "unmapped" and (rg != "rom" or v < 0x7BD9C):
                    dst = i.ops[1][0] if len(i.ops) > 1 else None
                    certain = i.name in ("movea", "adda", "suba", "cmpa") or (dst is not None and dst.mode == "an")
                    imm_ptrs.append({"site": addr, "off": e.off, "value": v, "region": rg, "insn": i.name,
                                     "certain": certain, "executed": executed})
                    mode = "#imm address"
                    region = rg
                    exact = v
            if mode is None:
                continue
            if i.name in ("lea", "pea", "jmp", "jsr"):
                access = "addr"
            elif mode == "#imm address":
                access = "const"
            else:
                access = acc
            if region == "unknown" and dyn_regs:
                reg_dyn = [r_ for r_ in dyn_regs if r_ not in ("romdata",)] or dyn_regs
                region_eff = "+".join(sorted({{"romdata": "rom"}.get(r_, r_) for r_ in reg_dyn}))
            else:
                region_eff = region
            row = {"site": addr, "insn": i.name + (("." + i.sz) if i.sz else ""), "op": idx, "mode": mode,
                   "access": access, "region": region_eff, "static_region": region, "exact": exact,
                   "off": e.off if e.mode in ("absw", "absl", "imm") else None,
                   "len": e.extlen if e.mode in ("absw", "absl", "imm") else None, "executed": executed,
                   "dyn": ",".join(f"{k[0]}:{k[1]}" for k in sorted(dyn))}
            refs.append(row)
            region_mode[(region_eff, mode)] += 1
            if executed:
                region_mode_exec[(region_eff, mode)] += 1
            if mode in ("abs.L", "abs.W") and region == "rom":
                abs_rom_refs.append(row)
            if exact is not None and region_of(exact) == "sprram" and mode in ("abs.L", "abs.W", "#imm address") or (
                    mode == "An (constant base)" and region == "sprram" and False):
                sprram_const_sites.append(row)

    # IO sites: static (exact/const-base) + dynamic taps
    io_rows = {}
    for row in refs:
        rgs = set(row["region"].split("+"))
        if rgs & IO_REGIONS and row["access"] in ("r", "w", "rw"):
            key = (row["site"], row["op"])
            io_rows[key] = row
    for pc, d in tap_regions.items():
        for (reg, rw), e in d.items():
            if reg in IO_REGIONS or reg.startswith("unm_") or reg == "rom" and rw == "w":
                io_sites.append({"site": pc, "region": reg, "rw": rw, "count": e[0], "lo": e[1], "hi": e[2], "mask": e[3]})
    stats["io_dynamic_sites"] = len({(x["site"]) for x in io_sites if x["region"] in IO_REGIONS})
    stats["unmapped_or_romwrite_dynamic"] = [x for x in io_sites if x["region"] not in IO_REGIONS]

    # ---------------------------------------------------------- tables for report
    rm = collections.defaultdict(dict)
    for (rg, md), c in region_mode.items():
        rm[rg][md] = c
    stats["refs_region_mode"] = rm
    rme = collections.defaultdict(dict)
    for (rg, md), c in region_mode_exec.items():
        rme[rg][md] = c
    stats["refs_region_mode_executed"] = rme
    stats["refs_total_operands"] = len(refs)
    stats["insns_with_mem_or_addr_operand"] = len({r["site"] for r in refs})

    # ---------------------------------------------------------- pointer scan of data
    code_starts = set(an.insns)
    ptr_rows = []
    data_ok = [cls[b] in (0, 3, 6) for b in range(N)]
    for p in range(0x100, N - 3, 2):
        if not (data_ok[p] and data_ok[p + 3]):
            continue
        v = be32(rom, p)
        rg = region_of(v)
        if rg == "unmapped" or v == 0 or v > 0xFFFFFF:
            continue
        if rg == "rom":
            if v < 0x100 or v >= 0x7BD9C:
                continue
            if v in code_starts:
                kind = "code"
            elif an.owner[v] != -1:
                kind = "mid-insn"
            elif an.is_fill(v):
                continue
            else:
                kind = "data"
        else:
            kind = rg
        hiword = v >> 16
        amb = "low" if (rg == "rom" and hiword >= 1) or rg != "rom" else "high"
        ptr_rows.append({"at": p, "value": v, "kind": kind, "amb": amb, "read": (p in data_read) or (p + 2 in data_read)})
    # tables: runs of >=3 consecutive (stride 4) candidates with same kind family
    at_set = {r["at"]: r for r in ptr_rows}
    for r in ptr_rows:
        r["intable"] = (r["at"] - 4 in at_set) or (r["at"] + 4 in at_set)
    pc_cnt = collections.Counter()
    for r in ptr_rows:
        pc_cnt[(r["kind"], r["amb"], r["intable"])] += 1
    stats["data_ptr_candidates"] = {f"{k[0]}|amb={k[1]}|table={k[2]}": v for k, v in sorted(pc_cnt.items())}
    # pointers confirmed by use: ROM long read by a movea.l / move.l-to-An instruction
    confirmed = 0
    confirmed_rows = set()
    for addr, (c, pc) in data_read.items():
        i = an.insns.get(pc)
        if i is not None and i.name == "movea" and i.sz == "l" and i.ops[0][0].mode not in ("imm",):
            if addr in at_set or (addr - 2) in at_set:
                confirmed_rows.add(addr if addr in at_set else addr - 2)
    stats["data_ptrs_confirmed_by_movea"] = len(confirmed_rows)
    for r in ptr_rows:
        r["confirmed"] = r["at"] in confirmed_rows
    # 16-bit: movea.w loads from ROM data
    movea_w_rom = set()
    for addr, (c, pc) in data_read.items():
        i = an.insns.get(pc)
        if i is not None and i.name == "movea" and i.sz == "w":
            movea_w_rom.add(pc)
    stats["movea_w_from_rom_sites"] = [f"{x:06x}" for x in sorted(movea_w_rom)]
    # every instruction that loads a 32-bit value from memory into an address register
    pl = collections.Counter()
    pl_exec_rom = set()
    for addr, i in an.insns.items():
        if i.name == "movea" and i.sz == "l" and i.ops[0][0].is_mem():
            e = i.ops[0][0]
            if e.mode in ("d16pc", "d8pcx", "absl", "absw"):
                src = "ROM table (PC-rel/abs)"
            elif e.reg == 5:
                src = "RAM global (A5)"
            elif e.reg in (6, 7):
                src = "stack/frame"
            else:
                st = df.instate.get(addr)
                v = df.ea_value(e, st) if st is not None else None
                src = f"An-based ({v[0] if v else 'unknown base'})"
            pl[src] += 1
            if any(k[0] == "romdata" for k in tap_regions.get(addr, {})):
                pl_exec_rom.add(addr)
    stats["pointer_load_sites"] = dict(pl)
    stats["pointer_load_sites_total"] = sum(pl.values())
    stats["pointer_load_sites_seen_reading_rom"] = len(pl_exec_rom)
    # exact ROM slots read (first reader) by pointer-load instructions
    slots = sorted(a_ for a_, (c_, pc_) in data_read.items() if pc_ in pl_exec_rom and not (a_ & 2 and (a_ - 2) in data_read and data_read[a_ - 2][1] == pc_))
    stats["rom_pointer_slots_confirmed"] = len(slots)
    slot_targets = collections.Counter()
    for a_ in slots:
        v = be32(rom, a_) if a_ + 4 <= len(rom) else 0
        slot_targets["null" if v == 0 else ("code" if v in an.insns else region_of(v) if region_of(v) != "rom" else "rom data")] += 1
    stats["rom_pointer_slots_targets"] = dict(slot_targets)
    blk = collections.Counter(a_ >> 12 for a_ in slots)
    stats["rom_pointer_slots_by_4k"] = {f"{k << 12:06x}": v for k, v in sorted(blk.items())}
    # ROM data read by size of reading instruction (dynamic)
    rsz = collections.Counter()
    for a_, (c_, pc_) in data_read.items():
        ii = an.insns.get(pc_)
        rsz[(ii.name + "." + (ii.sz or "")) if ii else "?"] += 1
    stats["rom_data_first_reader_kinds"] = dict(rsz.most_common(25))
    # data read map per 4 KB block (bytes read / block)
    used = collections.Counter((a_ >> 12) for a_ in data_read)
    stats["rom_data_read_words_by_4k"] = {f"{k << 12:06x}": v for k, v in sorted(used.items())}

    # which instructions read ROM data (dynamic), grouped
    readers = collections.Counter()
    for addr, (c, pc) in data_read.items():
        readers[pc] += 1
    stats["rom_data_reader_insns"] = len(readers)

    # ---------------------------------------------------------- hazards
    hz = collections.defaultdict(list)
    for addr in sorted(an.insns):
        i = an.insns[addr]
        ex = addr in exec_set
        tag = (addr, ex)
        if "tas" in i.flags: hz["TAS"].append(tag)
        if "movep" in i.flags: hz["MOVEP"].append(tag)
        if "sr_read" in i.flags: hz["MOVE from SR (privileged on 68010+)"].append(tag)
        if "sr_write" in i.flags:
            hz["SR write"].append(tag)
        if "usp" in i.flags: hz["MOVE USP"].append(tag)
        if "reset" in i.flags: hz["RESET"].append(tag)
        if "stop" in i.flags: hz["STOP"].append(tag)
        if "trap" in i.flags: hz["TRAP/TRAPV"].append(tag)
        if "chk" in i.flags: hz["CHK"].append(tag)
        if "div" in i.flags: hz["DIVU/DIVS (div-by-zero vector is 0)"].append(tag)
        if i.flow == "rte": hz["RTE"].append(tag)
        if i.flow == "rtr": hz["RTR"].append(tag)
        if i.flow == "illegal": hz["ILLEGAL"].append(tag)
        if any(e.scale_bits for e, _ in i.ops): hz["brief ext. word with scale bits (68020 would scale)"].append(tag)
        if i.name == "clr" and i.ops[0][0].mode in ("absl", "absw") and region_of(i.ops[0][0].addr) in IO_REGIONS:
            hz["CLR to IO (68000 read-before-write)"].append(tag)
        for e, acc in i.ops:
            if e.mode == "absl" and e.addr >> 24:
                hz["abs.L with non-zero upper byte"].append(tag)
            if e.mode == "imm" and i.sz == "l" and (e.imm >> 24) and region_of(e.imm & 0xFFFFFF) != "unmapped" and i.name in ("movea", "lea"):
                hz["address constant with non-zero upper byte"].append(tag)
        if i.name in ("move", "movea", "lea") and len(i.ops) == 2 and i.ops[1][0].mode == "an" and i.ops[1][0].reg == 7 and addr != 0x11A:
            hz["writes A7 (stack switch)"].append(tag)
    # SR write values
    srw = []
    for addr, ex in hz.get("SR write", []):
        i = an.insns[addr]
        srw.append({"site": f"{addr:06x}", "insn": i.name, "value": f"{i.ops[0][0].imm:04x}" if i.ops[0][0].mode == "imm" else i.ops[0][0].text(), "executed": ex})
    stats["sr_writes"] = srw
    # loops: backward branches
    delay_loops = []
    poll_loops = []
    for addr in sorted(an.insns):
        i = an.insns[addr]
        if i.flow in ("bcc", "dbcc", "bra") and i.target is not None and i.target <= addr and addr - i.target < 64:
            body = [b for b in range(i.target, addr + 1) if b in an.insns]
            if not all(b in an.insns for b in [i.target]):
                continue
            has_mem = False
            reads_io = set()
            calls = False
            for b in body:
                bi = an.insns[b]
                if bi.flow in ("jsr", "bsr"):
                    calls = True
                for e, acc in bi.ops:
                    if e.is_mem():
                        has_mem = True
                for (reg, rw) in tap_regions.get(b, {}):
                    if reg in IO_REGIONS and rw == "r":
                        reads_io.add(reg)
                for e, acc in bi.ops:
                    if e.mode in ("absl", "absw") and region_of(e.addr) in IO_REGIONS and "r" in acc:
                        reads_io.add(region_of(e.addr))
                st = df.instate.get(b)
                for e, acc in bi.ops:
                    if st is not None and e.mode in ("ind", "d16an", "d8anx", "postinc", "predec") and "r" in acc:
                        v = df.ea_value(e, st)
                        if v is not None and v[0] in IO_REGIONS:
                            reads_io.add(v[0])
            if not has_mem and not calls:
                delay_loops.append({"site": f"{addr:06x}", "head": f"{i.target:06x}", "len": len(body), "executed": addr in exec_set})
            if reads_io and len(body) <= 8:
                poll_loops.append({"site": f"{addr:06x}", "head": f"{i.target:06x}", "reads": sorted(reads_io), "executed": addr in exec_set})
    stats["register_only_loops"] = delay_loops
    stats["io_poll_loops"] = poll_loops
    stats["hazards"] = {k: {"sites": len(v), "executed": sum(1 for _, e in v if e), "list": [f"{x:06x}" for x, _ in v][:30]} for k, v in hz.items()}

    # ---------------------------------------------------------- patch lists
    patchA = []
    patchB = []
    for r in refs:
        rg = r["static_region"]
        if r["mode"] in ("abs.L", "abs.W", "#imm address") and rg == "sprram":
            patchA.append(("sprram address constant", r))
        if r["mode"] in ("abs.L", "abs.W", "#imm address") and rg in ("regs2",) and r["exact"] == 0x140002:
            patchA.append(("sound latch write (queue semantics)", r))
    # B: everything absolute that is not PC/An relative
    for r in refs:
        rg = r["static_region"]
        if r["mode"] == "abs.L":
            patchB.append((f"abs.L -> {rg}", r))
        elif r["mode"] == "abs.W":
            patchB.append((f"abs.W -> {rg}", r))
        elif r["mode"] == "#imm address":
            patchB.append((f"#imm address -> {rg}" + ("" if any(p["site"] == r["site"] and p["certain"] for p in imm_ptrs) else " (ambiguous)"), r))
    cntA = collections.Counter(k for k, _ in patchA)
    cntB = collections.Counter(k for k, _ in patchB)
    stats["patchA_counts"] = dict(cntA)
    stats["patchB_counts"] = dict(cntB)
    # jsr/jmp/bsr flow targets (absolute) for B
    stats["abs_flow_refs"] = dict(collections.Counter(
        (an.insns[r["site"]].name, r["mode"]) for r in refs if an.insns[r["site"]].name in ("jsr", "jmp") and r["mode"] in ("abs.L", "abs.W")))
    stats["abs_flow_refs"] = {f"{k[0]} {k[1]}": v for k, v in stats["abs_flow_refs"].items()}
    stats["pcrel_flow"] = sum(1 for i in an.insns.values() if i.flow in ("bra", "bcc", "bsr", "dbcc"))
    stats["imm_ptrs"] = {
        "total": len(imm_ptrs),
        "by_region": dict(collections.Counter(p["region"] for p in imm_ptrs)),
        "certain": sum(1 for p in imm_ptrs if p["certain"]),
        "rom_certain": sum(1 for p in imm_ptrs if p["certain"] and p["region"] == "rom"),
        "rom_ambiguous": sum(1 for p in imm_ptrs if not p["certain"] and p["region"] == "rom"),
    }

    # ---------------------------------------------------------- functions & where things happen
    # assign insns to functions by intra-procedural flood from entries (first owner wins, entries sorted)
    func_of = {}
    for f in sorted(an.func_entries):
        if f not in an.insns:
            continue
        work = [f]
        while work:
            x = work.pop()
            while x in an.insns and x not in func_of:
                func_of[x] = f
                i = an.insns[x]
                if i.flow in ("bra", "bcc", "dbcc") or (i.flow == "jmp" and i.target is not None):
                    work.append(i.target)
                if not i.falls_through():
                    break
                x += i.size
    who = collections.defaultdict(lambda: collections.defaultdict(set))
    for pc, d in tap_regions.items():
        f = func_of.get(pc)
        for (reg, rw) in d:
            who[reg + ":" + rw][f"{f:06x}" if f is not None else "?"].add(pc)
    stats["region_access_functions"] = {k: {f: len(v) for f, v in sorted(d.items())} for k, d in sorted(who.items())}
    stats["functions_count"] = len({v for v in func_of.values()})

    # RAM use
    if ramuse_all:
        rd = sorted(x for x, fl in ramuse_all.items() if fl & 1)
        stats["workram_words_read"] = len(rd)
        # 1 KB buckets
        buckets = collections.Counter((x - 0x1C0000) // 1024 for x in rd)
        stats["workram_read_kb_buckets"] = {f"{0x1C0000 + k * 1024:06x}": v for k, v in sorted(buckets.items())}
        stats["workram_highest_read"] = f"{max(rd):06x}" if rd else None

    # ---------------------------------------------------------- outputs
    write_outputs(out, an, rom, cls, exec_set, refs, io_sites, ptr_rows, imm_ptrs, patchA, patchB, hz, data_read, df, func_of, stats)
    (out / "stats.json").write_text(json.dumps(stats, indent=1, default=str))
    print(json.dumps({k: stats[k] for k in ("insns_total", "static_insns", "dyn_only_insns", "executed_insns", "bytes", "code_bytes_total")}, indent=1))
    return 0


def write_outputs(out, an, rom, cls, exec_set, refs, io_sites, ptr_rows, imm_ptrs, patchA, patchB, hz, data_read, df, func_of, stats):
    # refs.tsv
    with open(out / "refs.tsv", "w") as f:
        f.write("site\tinsn\top\tmode\taccess\tregion\tstatic_region\texact\text_off\text_len\texecuted\tdynamic\n")
        for r in refs:
            f.write(f"{r['site']:06x}\t{r['insn']}\t{r['op']}\t{r['mode']}\t{r['access']}\t{r['region']}\t{r['static_region']}\t"
                    f"{'' if r['exact'] is None else format(r['exact'], '06x')}\t{'' if r['off'] is None else r['off']}\t"
                    f"{'' if r['len'] is None else r['len']}\t{int(r['executed'])}\t{r['dyn']}\n")
    with open(out / "io_sites.tsv", "w") as f:
        f.write("# dynamic (MAME taps): one row per instruction x region x direction\n")
        f.write("site\tfunction\tregion\trw\tcount\tlo\thi\tbytelanes\tregister\n")
        for x in sorted(io_sites, key=lambda r: (r["region"], r["site"], r["rw"])):
            regname = REG_NAMES.get(x["lo"], "") if x["lo"] == x["hi"] else ""
            fn = func_of.get(x["site"])
            f.write(f"{x['site']:06x}\t{'' if fn is None else format(fn, '06x')}\t{x['region']}\t{x['rw']}\t{x['count']}\t{x['lo']:06x}\t{x['hi']:06x}\t{x['mask']:04x}\t{regname}\n")
        f.write("# static: operands whose target region is IO (exact address or constant base register)\n")
        for r in refs:
            rgs = set(r["region"].split("+"))
            if rgs & IO_REGIONS and r["access"] in ("r", "w", "rw", "addr", "const"):
                fn = func_of.get(r["site"])
                f.write(f"{r['site']:06x}\t{'' if fn is None else format(fn, '06x')}\t{r['region']}\t{r['access']}\t\t"
                        f"{'' if r['exact'] is None else format(r['exact'], '06x')}\t\t\t{r['mode']} {r['insn']} exec={int(r['executed'])}\n")
    with open(out / "pointers.tsv", "w") as f:
        f.write("at\tvalue\tkind\tambiguity\tin_table\tread_dyn\tconfirmed_movea\n")
        for r in ptr_rows:
            f.write(f"{r['at']:06x}\t{r['value']:06x}\t{r['kind']}\t{r['amb']}\t{int(r['intable'])}\t{int(r['read'])}\t{int(r['confirmed'])}\n")
    with open(out / "imm_pointers.tsv", "w") as f:
        f.write("site\text_off\tvalue\tregion\tinsn\tcertain\texecuted\n")
        for p in imm_ptrs:
            f.write(f"{p['site']:06x}\t{p['off']}\t{p['value']:06x}\t{p['region']}\t{p['insn']}\t{int(p['certain'])}\t{int(p['executed'])}\n")
    with open(out / "jumptables.tsv", "w") as f:
        f.write("site\ttable\tn_entries\tnonnull\tkind\n")
        for t in an.jumptables:
            f.write(f"{t['site']:06x}\t{t['table']:06x}\t{len(t['entries'])}\t{sum(1 for x in t['entries'] if x)}\t{t['kind']}\n")
    for name, pl in (("patches_A.tsv", patchA), ("patches_B.tsv", patchB)):
        with open(out / name, "w") as f:
            f.write("category\tsite\tinsn\text_off\text_len\texact\texecuted\n")
            for cat, r in pl:
                f.write(f"{cat}\t{r['site']:06x}\t{r['insn']}\t{'' if r['off'] is None else r['off']}\t{'' if r['len'] is None else r['len']}\t"
                        f"{'' if r['exact'] is None else format(r['exact'], '06x')}\t{int(r['executed'])}\n")
    with open(out / "hazards.tsv", "w") as f:
        f.write("hazard\tsite\texecuted\n")
        for k, v in hz.items():
            for x, e in v:
                f.write(f"{k}\t{x:06x}\t{int(e)}\n")
    with open(out / "functions.tsv", "w") as f:
        f.write("entry\tkind\tinsns\texecuted_insns\n")
        cnt = collections.Counter(func_of.values())
        ex = collections.Counter(func_of[x] for x in exec_set if x in func_of)
        for e in sorted(an.func_entries):
            f.write(f"{e:06x}\t{an.func_entries[e]}\t{cnt.get(e, 0)}\t{ex.get(e, 0)}\n")
    with open(out / "codemap.tsv", "w") as f:
        f.write("start\tend\tclass\n")
        names = {0: "data_unread", 1: "code_exec", 2: "code_unexec", 3: "data_read", 4: "fill", 5: "vectors", 6: "ptr_table"}
        s = 0
        for b in range(1, len(cls) + 1):
            if b == len(cls) or cls[b] != cls[s]:
                f.write(f"{s:06x}\t{b:06x}\t{names[cls[s]]}\n")
                s = b
    # coverage PNG: 1 pixel per 4 bytes (dominant class), 512 px wide -> 256 rows
    try:
        from PIL import Image
        col = {0: (90, 90, 90), 1: (40, 180, 60), 2: (230, 160, 30), 3: (60, 120, 230), 4: (15, 15, 15), 5: (200, 60, 200), 6: (230, 60, 60)}
        W = 512
        H = len(cls) // 4 // W
        img = Image.new("RGB", (W, H))
        px = img.load()
        for k in range(W * H):
            seg = cls[4 * k: 4 * k + 4]
            c = max(set(seg), key=seg.count)
            px[k % W, k // W] = col[c]
        img = img.resize((W * 2, H * 2), Image.NEAREST)
        img.save(out / "coverage_map.png")
    except Exception as ex:  # noqa: BLE001
        print("coverage png failed:", ex, file=sys.stderr)
    # listing
    labels = set(an.xrefs) | set(an.func_entries)
    with open(out / "listing.asm", "w") as f:
        f.write("; Mug Smashers main CPU listing generated by tools/analysis/code_disasm.py from the user's ROMs.\n")
        f.write("; BUILD OUTPUT - never commit.  Columns: flags (X=executed S=static-only D=found only dynamically, J=via ptr table), address, text\n")
        f.write("; region notes: [rgn] = resolved data region of the operand(s)\n")
        a = 0
        N = len(rom)
        while a < N:
            if a in an.insns:
                i = an.insns[a]
                if a in an.func_entries:
                    f.write(f"\n; ---- function {a:06x} ({an.func_entries[a]})\n")
                if a in labels:
                    xr = an.xrefs.get(a, [])
                    f.write(f"L{a:06x}:" + (f"    ; xrefs: {', '.join(f'{s:06x}' for s, _ in xr[:8])}{' ...' if len(xr) > 8 else ''}" if xr else "") + "\n")
                fl = ("X" if a in exec_set else " ") + {"static": "S", "jtab": "J", "ptrtab": "J", "dyn": "D"}.get(an.origin[a], "?")
                txt = insn_text(i)
                st = df.instate.get(a)
                notes = []
                for e, acc in i.ops:
                    if e.is_mem() and st is not None:
                        v = df.ea_value(e, st)
                        if v is not None and v[0] != "workram":
                            notes.append(v[0])
                    elif e.mode == "imm" and i.sz == "l" and region_of(e.imm) not in ("unmapped",) and e.imm >= 0x100:
                        notes.append("#" + region_of(e.imm))
                f.write(f"{fl} {a:06x}  {txt}" + (f"    ; [{','.join(notes)}]" if notes else "") + "\n")
                a += i.size
            else:
                # data run until next insn
                b = a
                while b < N and b not in an.insns and an.owner[b] == -1:
                    b += 1
                if cls[a] == 4 and b - a >= 16:
                    f.write(f"  {a:06x}  ; fill ${rom[a]:02x} x {b - a:#x} bytes\n")
                    a = b
                    continue
                f.write(f"; data {a:06x}-{b:06x} ({b - a} bytes)\n")
                while a < b:
                    n = min(16, b - a)
                    if a in labels:
                        f.write(f"L{a:06x}:\n")
                    chunk = rom[a:a + n]
                    mark = "r" if any((x & ~1) in data_read for x in range(a, a + n)) else " "
                    f.write(f" {mark} {a:06x}  dc.b " + ",".join(f"${c:02x}" for c in chunk) + "\n")
                    a += n


def insn_text(i) -> str:
    nm = i.name + (("." + i.sz) if i.sz and i.name not in ("lea", "pea", "moveq", "exg") and not i.name.startswith("db") and not i.name.startswith("s") else "")
    if i.name.startswith("s") and i.name not in ("sub", "suba", "subi", "subq", "subx", "swap", "sbcd", "stop"):
        nm = i.name
    if i.flow in ("bra", "bcc", "bsr"):
        return f"{nm:9s}L{i.target:06x}"
    if i.flow == "dbcc":
        return f"{nm:9s}{i.ops[0][0].text()},L{i.target:06x}"
    if i.name == "movem":
        mask = i.ops[0][0].imm
        e = i.ops[1][0]
        regs = [("d" if r < 8 else "a") + str(r & 7) for r in range(16) if mask & (1 << r)]
        if e.mode == "predec":
            regs = [("d" if r < 8 else "a") + str(r & 7) for r in range(16) if mask & (1 << (15 - r))]
        lst = "/".join(regs)
        return f"{nm:9s}{lst},{e.text()}" if i.ops[1][1] == "w" else f"{nm:9s}{e.text()},{lst}"
    ops = []
    for e, acc in i.ops:
        if e.mode in ("jsr", "jmp"):
            pass
        ops.append(e.text())
    if i.flow in ("jsr", "jmp") and i.target is not None:
        return f"{nm:9s}L{i.target:06x}" + ("" if i.ops[0][0].mode == "absl" else f"  ; {i.ops[0][0].mode}")
    return f"{nm:9s}" + ",".join(ops)


if __name__ == "__main__":
    sys.exit(main())
