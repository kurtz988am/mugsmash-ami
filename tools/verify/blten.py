#!/usr/bin/env python3
"""Static guard: no DMACON write in the product's code may switch blitter DMA off.

Why: on real AGA hardware a blit is corrupted when blitter DMA is switched off and on while it
runs or ends (docs/perf4.md 11.9). PUAE does not model the fault, so no emulated test catches its
return (docs/deferred.md item 57). The renderer keeps BLTEN set from r_init on.

What is checked: every write to DMACON in the enforced directories, by the CPU (an instruction
whose destination is DMACON(An), $96(An) or $dff096) or by the copper (CMOVE DMACON,... and
dc.w $0096,... pairs). A write gates the blitter when bit 15 (SET/CLR) is clear and BLTEN ($0040)
or the master DMAEN ($0200) is set. Such a write, and any write whose value this script cannot
evaluate, must be on the ALLOW list below with its reason. Stand-alone test programs (src/test,
src/hwtest) are counted, not enforced.

Not seen: a DMACON write through a computed address (lea DMACON(a6),a0 / move.w d0,(a0)) and
copper words stored by code other than CMOVE. Lines that take DMACON's address or use its offset
as an immediate are reported as unresolved.

usage: blten.py [--list] [--self-test] [--plant]
  --list       also print the allowed writes and the test programs' gating writes
  --self-test  run the classifier on synthetic lines (exit 2 when it fails)
  --plant      control: scan with the old schedule's clear planted, in memory, in
               src/hal/r_main.s; exit 0 when the scan then fails as it must, 2 when it does not
exit: 0 clean, 1 violations, 2 a control failed
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NOT_ENFORCED = ('src/test/', 'src/hwtest/')
GATE = 0x0240          # BLTEN | DMAEN

# (file, enclosing global label, code with blanks collapsed): reason
ALLOW = {
    ('src/bench/bench.s', 'bn_quiesce', 'move.w #$7fff,DMACON(a6)'):
        'all DMA off after the copper is stopped and BBUSY has cleared (or 2 s have passed): no chain can run',
    ('src/bench/bench.s', 'bn_restart', 'move.w #$7fff,DMACON(a6)'):
        'restart between runs, after bn_quiesce: no chain can run',
    ('src/boot/boot.s', 'bootfail', 'move.w #$7fff,$96(a0)'):
        'boot failure screen: the renderer never started',
    ('src/boot/boot.s', 'super', 'move.w #$7fff,$96(a0)'):
        'boot code, before the program is loaded and the renderer starts',
    ('src/hal/hal.s', 'hal_exc', 'move.w #$7fff,DMACON(a0)'):
        'fatal exception stop (builds without BENCH): nothing is drawn afterwards',
    ('src/hal/stub/r_main.s', 'r_stub_list', 'CMOVE DMACON,DMAF_BLTEN,a0'):
        'the stub renderer keeps the OLD schedule (BLTEN cleared at the frame start); payloads with '
        'r_main=stub run in the emulator only, never on a disk (docs/deferred.md item 57)',
}

DEST = re.compile(r'(?i)(?<![\w$])(dmacon(?!r)\b|\$0*96\(|\$0*dff096\b)')
REG = re.compile(r'(?i)(dmacon|\$0*96)')
EQU = re.compile(r'(?i)^(?:m2_equ\s+([a-z_.][\w.]*)\s*,|([a-z_.][\w.]*):?\s*(?:=|\bequ\b))\s*(.+)$')
COPW = re.compile(r'(?i)(#\$0096\b|^\S*\s*dc(\.w)?\s.*(?<![\w$])\$0*96\s*,)')
LABEL = re.compile(r'^([A-Za-z_]\w*):?(\s|$)')


def code_of(line):
    return '' if line.lstrip().startswith('*') else line.split(';', 1)[0].rstrip()


def split_ops(s):
    out, depth, cur = [], 0, ''
    for ch in s:
        depth += (ch == '(') - (ch == ')')
        if ch == ',' and depth == 0:
            out.append(cur.strip())
            cur = ''
        else:
            cur += ch
    return out + [cur.strip()]


class Syms:
    """equates per file; a name not defined in the file resolves when all other files agree"""

    def __init__(self):
        self.per, self.memo = {}, {}

    def value(self, n, f, depth=0):
        if (n, f) in self.memo:
            return self.memo[(n, f)]
        self.memo[(n, f)] = v = None                      # cycle guard
        if n in self.per.get(f, {}):
            v = evaluate(self.per[f][n], self, f, depth + 1)
        else:
            vals = {evaluate(t[n], self, g, depth + 1) for g, t in self.per.items() if n in t}
            v = vals.pop() if len(vals) == 1 else None
        self.memo[(n, f)] = v
        return v


def evaluate(expr, syms, f, depth=0):
    """value of an assembler expression, or None"""
    if depth > 12:
        return None

    def name(m):
        v = syms.value(m.group(0), f, depth)
        if v is None:
            raise KeyError(m.group(0))
        return str(v)
    try:
        e = expr.strip().replace('!', '|')
        e = re.sub(r'\$([0-9a-fA-F]+)', lambda m: str(int(m.group(1), 16)), e)
        e = re.sub(r'%([01]+)', lambda m: str(int(m.group(1), 2)), e)
        e = re.sub(r'[A-Za-z_.][\w.]*', name, e)
        if not re.fullmatch(r'[\d\s|&+\-*~()<>^]+', e):
            return None
        return int(eval(e, {'__builtins__': {}}, {})) & 0xffff
    except Exception:
        return None


def verdict(v):
    if v is None:
        return 'unresolved'
    if v & 0x8000:
        return 'set'
    return 'gates' if v & GATE else 'other'


def scan(texts):
    """-> [(file, line, label, code, kind, value, verdict)]"""
    syms = Syms()
    for f, text in texts.items():
        for raw in text.splitlines():
            m = EQU.match(code_of(raw).strip())
            if m:
                syms.per.setdefault(f, {})[m.group(1) or m.group(2)] = m.group(3)
    found = []
    for f, text in texts.items():
        label = ''
        for i, raw in enumerate(text.splitlines(), 1):
            c = code_of(raw)
            s = c.strip()
            if not s or EQU.match(s):
                continue
            m = LABEL.match(c)
            if m:
                label = m.group(1)
            if not DEST.search(s) and not COPW.search(s):
                continue
            body = re.sub(r'^[.\w\\@]+:\s*', '', s)
            parts = body.split(None, 1)
            if not parts:
                continue
            op = parts[0].lower()
            args = split_ops(parts[1]) if len(parts) > 1 else []
            norm = ' '.join(body.split())
            hits = []
            if op == 'cmove' and len(args) >= 2 and REG.fullmatch(args[0]):
                hits.append(('copper', evaluate(args[1], syms, f)))
            elif op in ('dc.w', 'dc'):
                hits += [('copper', evaluate(args[j + 1], syms, f))
                         for j, a in enumerate(args[:-1]) if REG.fullmatch(a)]
            elif args and DEST.search(args[-1]):
                imm = op in ('move', 'move.w') and len(args) == 2 and args[0].startswith('#')
                hits.append(('cpu', evaluate(args[0][1:], syms, f) if imm else None))
            else:
                hits.append(('addr', None))
            found += [(f, i, label, norm, k, v, verdict(v)) for k, v in hits]
    return found


def read_tree():
    texts = {}
    for d, _, names in os.walk(os.path.join(ROOT, 'src')):
        for n in names:
            if n.endswith(('.s', '.S', '.i', '.asm')):
                p = os.path.join(d, n)
                texts[os.path.relpath(p, ROOT)] = open(p, encoding='latin-1').read()
    return texts


def fmt(e):
    val = '-' if e[5] is None else '$%04x' % e[5]
    return '%s:%d [%s] %s %s %s: %s' % (e[0], e[1], e[2], e[4], e[6], val, e[3])


def self_test():
    lines = [('\tmove.w\t#$0040,DMACON(a6)', 'gates'), ('\tmove.w\t#$7fff,$96(a0)', 'gates'),
             ('.a:\tCMOVE\tDMACON,DMAF_BLTEN,a0', 'gates'), ('\tdc.w\t$0096,$0040,$0180,0', 'gates'),
             ('\tmove.w\t#$0200,$dff096', 'gates'), ('\tmove.w\td0,DMACON(a6)', 'unresolved'),
             ('\tlea\tDMACON(a6),a0', 'unresolved'), ('\tmove.w\t#$8240,DMACON(a6)', 'set'),
             ('\tmove.w\t#DMAF_SETCLR|DMAF_BLTEN,DMACON(a6)', 'set'), ('\tCMOVE\tDMACON,0,a0', 'other'),
             ('\tmove.w\t#$0400,$96(a6)', 'other'), ('\tmove.w\tDMACONR(a6),d0', None),
             ('\tmove.w\t#$0040,DMACON(a6)\t; note', 'gates'), ('; move.w #$0040,DMACON(a6)', None)]
    text = 'DMACON = $096\nDMAF_SETCLR = $8000\nDMAF_BLTEN = 1<<6\n' + '\n'.join(l for l, _ in lines)
    got = {e[1] - 3: e[6] for e in scan({'src/hal/_selftest.s': text})}
    bad = [(l, w, got.get(i)) for i, (l, w) in enumerate(lines, 1) if got.get(i) != w]
    for l, w, g in bad:
        print('SELF-TEST FAIL want %s got %s: %s' % (w, g, l.strip()))
    print('blten.py self-test: %d lines, %d wrong' % (len(lines), len(bad)))
    return 2 if bad else 0


def main():
    if '--self-test' in sys.argv:
        return self_test()
    texts = read_tree()
    if '--plant' in sys.argv:
        f = 'src/hal/r_main.s'
        texts[f], n = re.subn(r'CMOVE(\s+)DMACON\s*,\s*0\s*,', r'CMOVE\1DMACON,DMAF_BLTEN,', texts[f], count=1)
        hit = [e for e in scan(texts) if e[0] == f and e[4] == 'copper' and e[6] == 'gates']
        print('blten.py plant: %d line planted, %d caught' % (n, len(hit)))
        return 0 if n == 1 and len(hit) == 1 else 2
    found = scan(texts)
    enforced = [e for e in found if not e[0].startswith(NOT_ENFORCED)]
    tests = [e for e in found if e[0].startswith(NOT_ENFORCED)]
    need = [e for e in enforced if e[6] in ('gates', 'unresolved')]
    viol = [e for e in need if (e[0], e[2], e[3]) not in ALLOW]
    stale = [k for k in ALLOW if k not in {(e[0], e[2], e[3]) for e in need}]
    for e in viol:
        print('VIOLATION ' + fmt(e))
    for k in stale:
        print('STALE allow entry (no such write any more): %s [%s] %s' % k)
    if '--list' in sys.argv:
        for e in need:
            if e not in viol:
                print('allowed   ' + fmt(e) + '\n          reason: ' + ALLOW[(e[0], e[2], e[3])])
        for e in tests:
            if e[6] in ('gates', 'unresolved'):
                print('test      ' + fmt(e))
    print('blten.py: %d DMACON writes in enforced code, %d gate the blitter or are unresolved, %d allowed, '
          '%d violations, %d stale; test programs: %d writes, %d gating or unresolved (not enforced)'
          % (len(enforced), len(need), len(need) - len(viol), len(viol), len(stale), len(tests),
             sum(e[6] in ('gates', 'unresolved') for e in tests)))
    return 1 if viol or stale else 0


if __name__ == '__main__':
    sys.exit(main())
