"""Minimal but exact MC68000 instruction decoder for static analysis.

Decodes one instruction into a semantic record: mnemonic, operand size, the
effective addresses with their exact byte offsets inside the instruction
(needed to produce relocation/patch lists), data-access direction, and control
flow.  Only the plain 68000 instruction set is accepted; 68010/68020-only
encodings (brief extension words with bit 8 set, 32-bit branch displacements,
bitfields, MULL/DIVL, RTD, MOVEC/MOVES, ...) are rejected so that data is not
mistaken for code.  A brief extension word whose scale bits (9-10) are
non-zero is accepted (the 68000 ignores them) but flagged `scale_bits`,
because a 68020 would scale the index.

This module contains no ROM-derived data.
"""
from __future__ import annotations

from dataclasses import dataclass, field

SIZES = {0: "b", 1: "w", 2: "l"}
CC = ["t", "f", "hi", "ls", "cc", "cs", "ne", "eq", "vc", "vs", "pl", "mi", "ge", "lt", "gt", "le"]


class Bad(Exception):
    pass


def hx(v: int) -> str:
    return f"-${-v:x}" if v < 0 else f"${v:x}"


@dataclass
class EA:
    mode: str            # dn an ind postinc predec d16an d8anx absw absl d16pc d8pcx imm sr ccr usp
    reg: int = 0         # register number (0-7)
    disp: int = 0        # signed displacement
    idx: str = ""        # index register name, e.g. "d0" / "a3"
    idxl: bool = False   # index is .l
    addr: int | None = None  # absolute address (absw sign-extended, absl as encoded), PC-rel base target
    imm: int | None = None
    off: int = 0         # byte offset of this EA's extension data inside the instruction
    extlen: int = 0      # bytes of extension data
    scale_bits: bool = False

    def is_mem(self) -> bool:
        return self.mode in ("ind", "postinc", "predec", "d16an", "d8anx", "absw", "absl", "d16pc", "d8pcx")

    def text(self) -> str:
        m = self.mode
        if m == "dn": return f"d{self.reg}"
        if m == "an": return f"a{self.reg}"
        if m == "ind": return f"(a{self.reg})"
        if m == "postinc": return f"(a{self.reg})+"
        if m == "predec": return f"-(a{self.reg})"
        if m == "d16an": return f"{hx(self.disp)}(a{self.reg})"
        if m == "d8anx": return f"{hx(self.disp)}(a{self.reg},{self.idx}.{'l' if self.idxl else 'w'})"
        if m == "absw": return f"${self.addr & 0xffffff:x}.w"
        if m == "absl": return f"${self.addr:x}.l"
        if m == "d16pc": return f"${self.addr:x}(pc)"
        if m == "d8pcx": return f"${self.addr:x}(pc,{self.idx}.{'l' if self.idxl else 'w'})"
        if m == "imm": return f"#${self.imm:x}"
        return m


@dataclass
class Insn:
    addr: int
    size: int
    name: str
    sz: str | None
    ops: list            # list of (EA, access) ; access in r w rw a (address only) n (none)
    flow: str = "seq"    # seq bra bcc dbcc bsr jmp jsr rts rte rtr trap stop illegal
    target: int | None = None
    flags: set = field(default_factory=set)
    cc: str = ""

    def falls_through(self) -> bool:
        return self.flow in ("seq", "bcc", "dbcc", "bsr", "jsr", "trap")


class Decoder:
    def __init__(self, mem: bytes, base: int = 0):
        self.mem = mem
        self.base = base

    def w(self, a: int) -> int:
        o = a - self.base
        if o < 0 or o + 2 > len(self.mem):
            raise Bad("out of range")
        return (self.mem[o] << 8) | self.mem[o + 1]

    def l(self, a: int) -> int:
        return (self.w(a) << 16) | self.w(a + 2)

    @staticmethod
    def sx16(v: int) -> int:
        return v - 0x10000 if v & 0x8000 else v

    @staticmethod
    def sx8(v: int) -> int:
        return v - 0x100 if v & 0x80 else v

    # ------------------------------------------------------------------ EA
    def ea(self, start: int, pos: int, mode: int, reg: int, sz: str | None, allowed: str) -> tuple[EA, int]:
        """Decode EA (mode, reg) with extension data at address pos.

        allowed: string of classes the instruction accepts:
          D=Dn A=An M=memory modes (2-6, abs) P=PC-relative I=immediate
        Returns (EA, new pos)."""
        off = pos - start
        if mode == 0:
            if "D" not in allowed: raise Bad("ea dn")
            return EA("dn", reg), pos
        if mode == 1:
            if "A" not in allowed or sz == "b": raise Bad("ea an")
            return EA("an", reg), pos
        if mode in (2, 3, 4, 5, 6) and "M" not in allowed and not ("C" in allowed and mode in (2, 5, 6)):
            raise Bad("ea mem")
        if mode == 2: return EA("ind", reg), pos
        if mode == 3:
            if "C" in allowed and "M" not in allowed: raise Bad("ea postinc")
            return EA("postinc", reg), pos
        if mode == 4:
            if "C" in allowed and "M" not in allowed: raise Bad("ea predec")
            return EA("predec", reg), pos
        if mode == 5:
            return EA("d16an", reg, disp=self.sx16(self.w(pos)), off=off, extlen=2), pos + 2
        if mode == 6:
            e = self.brief(pos)
            e.mode, e.reg, e.off, e.extlen = "d8anx", reg, off, 2
            return e, pos + 2
        # mode 7
        if reg == 0:
            if "M" not in allowed and "C" not in allowed: raise Bad("ea absw")
            return EA("absw", addr=self.sx16(self.w(pos)) & 0xffffffff, off=off, extlen=2), pos + 2
        if reg == 1:
            if "M" not in allowed and "C" not in allowed: raise Bad("ea absl")
            return EA("absl", addr=self.l(pos), off=off, extlen=4), pos + 4
        if reg == 2:
            if "P" not in allowed: raise Bad("ea d16pc")
            return EA("d16pc", disp=self.sx16(self.w(pos)), addr=(pos + self.sx16(self.w(pos))) & 0xffffffff, off=off, extlen=2), pos + 2
        if reg == 3:
            if "P" not in allowed: raise Bad("ea d8pcx")
            e = self.brief(pos)
            e.mode, e.addr, e.off, e.extlen = "d8pcx", (pos + e.disp) & 0xffffffff, off, 2
            return e, pos + 2
        if reg == 4:
            if "I" not in allowed or sz is None: raise Bad("ea imm")
            if sz == "b":
                v = self.w(pos)
                if v & 0xff00 not in (0, 0xff00): raise Bad("imm.b high byte")
                return EA("imm", imm=v & 0xff, off=off + 1, extlen=1), pos + 2
            if sz == "w":
                return EA("imm", imm=self.w(pos), off=off, extlen=2), pos + 2
            return EA("imm", imm=self.l(pos), off=off, extlen=4), pos + 4
        raise Bad("ea 7.5-7")

    def brief(self, pos: int) -> EA:
        x = self.w(pos)
        if x & 0x0100:
            raise Bad("full extension word (68020)")
        e = EA("d8anx")
        e.idx = ("a" if x & 0x8000 else "d") + str((x >> 12) & 7)
        e.idxl = bool(x & 0x0800)
        e.disp = self.sx8(x & 0xff)
        e.scale_bits = bool(x & 0x0600)
        return e

    # ------------------------------------------------------------ decode
    def decode(self, a: int) -> Insn:
        op = self.w(a)
        hi = op >> 12
        p = a + 2
        mode, reg = (op >> 3) & 7, op & 7
        ALL, DATA, MEM, CTRL = "DAMPI", "DMPI", "MPI", "CP"
        ALT, DALT, MALT = "DAM", "DM", "M"

        def mk(name, sz, ops, end, **kw):
            i = Insn(a, end - a, name, sz, ops)
            for k, v in kw.items():
                setattr(i, k, v)
            return i

        if hi == 0:
            if op & 0x0100 and mode == 1:  # MOVEP
                d16 = self.sx16(self.w(p))
                e = EA("d16an", reg, disp=d16, off=2, extlen=2)
                opm = (op >> 6) & 3
                sz = "w" if opm in (0, 2) else "l"
                acc = "r" if opm < 2 else "w"
                return mk("movep", sz, [(e, acc), (EA("dn", (op >> 9) & 7), "w" if acc == "r" else "r")], p + 2, flags={"movep"})
            if op & 0x0100:  # dynamic bit op
                t = (op >> 6) & 3
                name = ["btst", "bchg", "bclr", "bset"][t]
                allowed = "DMPI" if t == 0 else "DM"
                e, p2 = self.ea(a, p, mode, reg, "b" if mode else "l", allowed)
                return mk(name, "b" if mode else "l", [(EA("dn", (op >> 9) & 7), "r"), (e, "r" if t == 0 else "rw")], p2)
            sel = (op >> 9) & 7
            if sel == 4:  # static bit op
                t = (op >> 6) & 3
                name = ["btst", "bchg", "bclr", "bset"][t]
                bn = self.w(p)
                if bn & 0xff00: raise Bad("bit#")
                allowed = "DMP" if t == 0 else "DM"
                e, p2 = self.ea(a, p + 2, mode, reg, "b" if mode else "l", allowed)
                return mk(name, "b" if mode else "l", [(EA("imm", imm=bn, off=3, extlen=1), "r"), (e, "r" if t == 0 else "rw")], p2)
            if sel in (0, 1, 2, 3, 5, 6):
                name = {0: "ori", 1: "andi", 2: "subi", 3: "addi", 5: "eori", 6: "cmpi"}[sel]
                s = (op >> 6) & 3
                if s == 3: raise Bad("imm op size")
                sz = SIZES[s]
                imm, p2 = self.ea(a, p, 7, 4, sz, "I")
                if mode == 7 and reg == 4 and sel in (0, 1, 5):
                    if sz == "b":
                        return mk(name, "b", [(imm, "r"), (EA("ccr"), "rw")], p2)
                    if sz == "w":
                        return mk(name, "w", [(imm, "r"), (EA("sr"), "rw")], p2, flags={"priv", "sr_write"})
                    raise Bad("imm sr")
                e, p3 = self.ea(a, p2, mode, reg, sz, "DM" if sel != 6 else "DM")
                return mk(name, sz, [(imm, "r"), (e, "r" if sel == 6 else "rw")], p3)
            raise Bad("line0")

        if hi in (1, 2, 3):
            sz = {1: "b", 3: "w", 2: "l"}[hi]
            src, p2 = self.ea(a, p, mode, reg, sz, ALL)
            dmode, dreg = (op >> 6) & 7, (op >> 9) & 7
            if dmode == 1:
                if sz == "b": raise Bad("movea.b")
                return mk("movea", sz, [(src, "r"), (EA("an", dreg), "w")], p2)
            dst, p3 = self.ea(a, p2, dmode, dreg, sz, "DM")
            if dst.mode in ("d16pc", "d8pcx", "imm"): raise Bad("move dst")
            return mk("move", sz, [(src, "r"), (dst, "w")], p3)

        if hi == 4:
            if op & 0x01c0 == 0x01c0:  # LEA
                e, p2 = self.ea(a, p, mode, reg, None, "CP")
                return mk("lea", "l", [(e, "a"), (EA("an", (op >> 9) & 7), "w")], p2)
            if op & 0x01c0 == 0x0180:  # CHK.W
                e, p2 = self.ea(a, p, mode, reg, "w", DATA)
                return mk("chk", "w", [(e, "r"), (EA("dn", (op >> 9) & 7), "r")], p2, flags={"chk"})
            if op & 0x0100: raise Bad("line4 bit8")
            sub = (op >> 8) & 0xf
            s = (op >> 6) & 3
            if sub in (0, 2, 4, 6) and s != 3:
                name = {0: "negx", 2: "clr", 4: "neg", 6: "not"}[sub]
                e, p2 = self.ea(a, p, mode, reg, SIZES[s], "DM")
                return mk(name, SIZES[s], [(e, "w" if name == "clr" else "rw")], p2)
            if sub == 0 and s == 3:
                e, p2 = self.ea(a, p, mode, reg, "w", "DM")
                return mk("move", "w", [(EA("sr"), "r"), (e, "w")], p2, flags={"sr_read"})
            if sub == 4 and s == 3:
                e, p2 = self.ea(a, p, mode, reg, "w", DATA)
                return mk("move", "w", [(e, "r"), (EA("ccr"), "w")], p2)
            if sub == 6 and s == 3:
                e, p2 = self.ea(a, p, mode, reg, "w", DATA)
                return mk("move", "w", [(e, "r"), (EA("sr"), "w")], p2, flags={"priv", "sr_write"})
            if sub == 8:
                if s == 0:
                    e, p2 = self.ea(a, p, mode, reg, "b", "DM")
                    return mk("nbcd", "b", [(e, "rw")], p2)
                if s == 1:
                    if mode == 0: return mk("swap", "w", [(EA("dn", reg), "rw")], p)
                    e, p2 = self.ea(a, p, mode, reg, None, "CP")
                    return mk("pea", "l", [(e, "a")], p2)
                if mode == 0:
                    return mk("ext", "w" if s == 2 else "l", [(EA("dn", reg), "rw")], p)
                mask = self.w(p)
                e, p2 = self.ea(a, p + 2, mode, reg, None, "M" if mode != 3 else "")
                if mode in (3,) or e.mode in ("d16pc", "d8pcx", "imm"): raise Bad("movem dst")
                return mk("movem", "w" if s == 2 else "l", [(EA("imm", imm=mask, off=2, extlen=2), "n"), (e, "w")], p2, flags={"movem"})
            if sub == 0xc:
                if s in (0, 1): raise Bad("mull/divl")
                mask = self.w(p)
                e, p2 = self.ea(a, p + 2, mode, reg, None, "MP")
                if mode == 4 or e.mode == "imm": raise Bad("movem src")
                return mk("movem", "w" if s == 2 else "l", [(EA("imm", imm=mask, off=2, extlen=2), "n"), (e, "r")], p2, flags={"movem"})
            if sub == 0xa:
                if op == 0x4afc: return mk("illegal", None, [], p, flow="illegal")
                if s == 3:
                    e, p2 = self.ea(a, p, mode, reg, "b", "DM")
                    return mk("tas", "b", [(e, "rw")], p2, flags={"tas"})
                e, p2 = self.ea(a, p, mode, reg, SIZES[s], "DM" if s == 0 else "DMP")
                return mk("tst", SIZES[s], [(e, "r")], p2)
            if sub == 0xe:
                if s == 1:
                    lo = op & 0x3f
                    if lo < 0x10: return mk("trap", None, [(EA("imm", imm=lo & 15), "n")], p, flow="trap", flags={"trap"})
                    if lo < 0x18:
                        d = self.sx16(self.w(p))
                        return mk("link", None, [(EA("an", reg), "rw"), (EA("imm", imm=d & 0xffff, off=2, extlen=2), "r")], p + 2)
                    if lo < 0x20: return mk("unlk", None, [(EA("an", reg), "rw")], p)
                    if lo < 0x28: return mk("move", "l", [(EA("an", reg), "r"), (EA("usp"), "w")], p, flags={"priv", "usp"})
                    if lo < 0x30: return mk("move", "l", [(EA("usp"), "r"), (EA("an", reg), "w")], p, flags={"priv", "usp"})
                    if op == 0x4e70: return mk("reset", None, [], p, flags={"priv", "reset"})
                    if op == 0x4e71: return mk("nop", None, [], p)
                    if op == 0x4e72:
                        return mk("stop", None, [(EA("imm", imm=self.w(p), off=2, extlen=2), "r")], p + 2, flow="stop", flags={"priv", "stop"})
                    if op == 0x4e73: return mk("rte", None, [], p, flow="rte", flags={"priv"})
                    if op == 0x4e75: return mk("rts", None, [], p, flow="rts")
                    if op == 0x4e76: return mk("trapv", None, [], p, flags={"trap"})
                    if op == 0x4e77: return mk("rtr", None, [], p, flow="rtr")
                    raise Bad("4e7x")
                if s in (2, 3):
                    e, p2 = self.ea(a, p, mode, reg, None, "CP")
                    name = "jsr" if s == 2 else "jmp"
                    tgt = e.addr if e.mode in ("absw", "absl", "d16pc") else None
                    if tgt is not None: tgt &= 0xffffff
                    return mk(name, None, [(e, "a")], p2, flow=name, target=tgt)
            raise Bad("line4")

        if hi == 5:
            s = (op >> 6) & 3
            if s == 3:
                cc = CC[(op >> 8) & 15]
                if mode == 1:
                    d = self.sx16(self.w(p))
                    return mk("db" + cc, "w", [(EA("dn", reg), "rw")], p + 2, flow="dbcc", target=(p + d) & 0xffffff, cc=cc)
                e, p2 = self.ea(a, p, mode, reg, "b", "DM")
                return mk("s" + cc, "b", [(e, "w")], p2, cc=cc)
            q = (op >> 9) & 7 or 8
            name = "subq" if op & 0x100 else "addq"
            e, p2 = self.ea(a, p, mode, reg, SIZES[s], "DAM")
            return mk(name, SIZES[s], [(EA("imm", imm=q), "r"), (e, "rw")], p2)

        if hi == 6:
            c = (op >> 8) & 15
            d8 = op & 0xff
            if d8 == 0:
                d = self.sx16(self.w(p))
                end = p + 2
            elif d8 == 0xff:
                raise Bad("bcc.l (68020)")
            else:
                d = self.sx8(d8)
                end = p
            tgt = (p + d) & 0xffffff
            if c == 0: return mk("bra", None, [], end, flow="bra", target=tgt)
            if c == 1: return mk("bsr", None, [], end, flow="bsr", target=tgt)
            return mk("b" + CC[c], None, [], end, flow="bcc", target=tgt, cc=CC[c])

        if hi == 7:
            if op & 0x100: raise Bad("moveq bit8")
            return mk("moveq", "l", [(EA("imm", imm=op & 0xff, off=1, extlen=1), "r"), (EA("dn", (op >> 9) & 7), "w")], p)

        if hi in (8, 9, 0xb, 0xc, 0xd):
            dr = (op >> 9) & 7
            opm = (op >> 6) & 7
            if hi == 8:
                if opm in (3, 7):
                    e, p2 = self.ea(a, p, mode, reg, "w", DATA)
                    return mk("divu" if opm == 3 else "divs", "w", [(e, "r"), (EA("dn", dr), "rw")], p2, flags={"div"})
                if opm == 4 and mode in (0, 1):
                    return self._bcdx(a, "sbcd", op, p)
                if opm in (5, 6) and mode in (0, 1): raise Bad("pack/unpk")
                return self._logic(a, "or", op, p, mode, reg, dr, opm)
            if hi == 0xc:
                if opm in (3, 7):
                    e, p2 = self.ea(a, p, mode, reg, "w", DATA)
                    return mk("mulu" if opm == 3 else "muls", "w", [(e, "r"), (EA("dn", dr), "rw")], p2)
                if opm == 4 and mode in (0, 1):
                    return self._bcdx(a, "abcd", op, p)
                if opm == 5 and mode == 0: return mk("exg", "l", [(EA("dn", dr), "rw"), (EA("dn", reg), "rw")], p)
                if opm == 5 and mode == 1: return mk("exg", "l", [(EA("an", dr), "rw"), (EA("an", reg), "rw")], p)
                if opm == 6 and mode == 1: return mk("exg", "l", [(EA("dn", dr), "rw"), (EA("an", reg), "rw")], p)
                if opm in (5, 6) and mode == 0: raise Bad("exg")
                return self._logic(a, "and", op, p, mode, reg, dr, opm)
            if hi == 0xb:
                if opm in (3, 7):
                    sz = "w" if opm == 3 else "l"
                    e, p2 = self.ea(a, p, mode, reg, sz, ALL)
                    return mk("cmpa", sz, [(e, "r"), (EA("an", dr), "r")], p2)
                if opm < 3:
                    sz = SIZES[opm]
                    e, p2 = self.ea(a, p, mode, reg, sz, ALL)
                    return mk("cmp", sz, [(e, "r"), (EA("dn", dr), "r")], p2)
                sz = SIZES[opm - 4]
                if mode == 1:
                    return mk("cmpm", sz, [(EA("postinc", reg), "r"), (EA("postinc", dr), "r")], p)
                e, p2 = self.ea(a, p, mode, reg, sz, "DM")
                return mk("eor", sz, [(EA("dn", dr), "r"), (e, "rw")], p2)
            # 9 / d: sub / add
            name = "sub" if hi == 9 else "add"
            if opm in (3, 7):
                sz = "w" if opm == 3 else "l"
                e, p2 = self.ea(a, p, mode, reg, sz, ALL)
                return mk(name + "a", sz, [(e, "r"), (EA("an", dr), "rw")], p2)
            if opm < 3:
                sz = SIZES[opm]
                e, p2 = self.ea(a, p, mode, reg, sz, ALL)
                return mk(name, sz, [(e, "r"), (EA("dn", dr), "rw")], p2)
            sz = SIZES[opm - 4]
            if mode == 0:
                return mk(name + "x", sz, [(EA("dn", reg), "r"), (EA("dn", dr), "rw")], p)
            if mode == 1:
                return mk(name + "x", sz, [(EA("predec", reg), "r"), (EA("predec", dr), "rw")], p)
            e, p2 = self.ea(a, p, mode, reg, sz, "M")
            return mk(name, sz, [(EA("dn", dr), "r"), (e, "rw")], p2)

        if hi == 0xe:
            s = (op >> 6) & 3
            kinds = ["as", "ls", "rox", "ro"]
            if s == 3:
                if op & 0x0800: raise Bad("bitfield (68020)")
                k = kinds[(op >> 9) & 3]
                d = "l" if op & 0x100 else "r"
                e, p2 = self.ea(a, p, mode, reg, "w", "M")
                return mk(k + d, "w", [(e, "rw")], p2)
            k = kinds[(op >> 3) & 3]
            d = "l" if op & 0x100 else "r"
            cnt = (op >> 9) & 7
            if op & 0x20:
                src = EA("dn", cnt)
            else:
                src = EA("imm", imm=cnt or 8)
            return mk(k + d, SIZES[s], [(src, "r"), (EA("dn", reg), "rw")], p)

        if hi == 0xa: raise Bad("line A")
        raise Bad("line F")

    def _bcdx(self, a, name, op, p):
        rx, ry = (op >> 9) & 7, op & 7
        if op & 8:
            ops = [(EA("predec", ry), "r"), (EA("predec", rx), "rw")]
        else:
            ops = [(EA("dn", ry), "r"), (EA("dn", rx), "rw")]
        return Insn(a, p - a, name, "b", ops)

    def _logic(self, a, name, op, p, mode, reg, dr, opm):
        if opm < 3:
            sz = SIZES[opm]
            e, p2 = self.ea(a, p, mode, reg, sz, "DMPI")
            return Insn(a, p2 - a, name, sz, [(e, "r"), (EA("dn", dr), "rw")])
        sz = SIZES[opm - 4]
        e, p2 = self.ea(a, p, mode, reg, sz, "M")
        return Insn(a, p2 - a, name, sz, [(EA("dn", dr), "r"), (e, "rw")])
