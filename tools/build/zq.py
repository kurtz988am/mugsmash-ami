"""The bank form A8's packer (decision 71; docs/m6-design.md 1.17-1.19): the Python twin of the 68k zq_pack
(build/m7/opt/m26/c/zqt.s; src/hal in M6-5 part 2). Copied from build/m7/opt/m26/c/zq.py (session 26 STEP A,
proved byte-exact with the 68k code there). A greedy parse over a short ascending offset table, the 'rep' match
only right after literals, ties to the first offset; zx0 v2.2's bit writer (the renderer's gfx_unzx0 reads it).
pack(b, offs) -> (block, stats). The product's table: OFFS_A8."""
OFFS_A8 = (8, 16)

def pack(b, offs):
    n = len(b)
    out = bytearray()
    st = {"mask": 0, "ctl": 0, "bt": False}
    S = dict(lr=0, lb=0, rep=0, new=0, mlong=0, mshort=0)

    def wbit(v):
        if st["bt"]:
            if v:
                out[-1] |= 1
            st["bt"] = False
            return
        if not st["mask"]:
            st["mask"], st["ctl"] = 128, len(out)
            out.append(0)
        if v:
            out[st["ctl"]] |= st["mask"]
        st["mask"] >>= 1

    def elias(v):
        t = v.bit_length() - 1
        for k in range(t - 1, -1, -1):
            wbit(0)
            wbit((v >> k) & 1)
        wbit(1)

    def ml(i, o):
        if o > i or b[i] != b[i - o]:
            return 0
        k = 1
        while i + k < n and b[i + k] == b[i + k - o]:
            k += 1
        return k

    i, last, run = 0, 1, 0

    def flush():
        nonlocal run
        if run:
            if i - run:
                wbit(0)
            elias(run)
            out.extend(b[i - run:i])
            S["lr"] += 1
            S["lb"] += run
            run = 0

    def mstat(m, o):
        S["mlong" if m >= 4 and o >= 4 else "mshort"] += m
    while i < n:
        bl = bo = 0
        for o in offs:
            if o > i:
                break
            m = ml(i, o)
            if m > bl:
                bl, bo = m, o
        rl = ml(i, last) if run else 0
        if rl >= 1 and rl >= bl - 1:
            flush()
            wbit(0)
            elias(rl)
            S["rep"] += 1
            mstat(rl, last)
            i += rl
        elif bl >= 2:
            flush()
            wbit(1)
            wbit(1)
            out.append(((128 - bo) << 1) & 0xFF)
            st["bt"] = True
            elias(bl - 1)
            S["new"] += 1
            mstat(bl, bo)
            last = bo
            i += bl
        else:
            run += 1
            i += 1
    flush()
    wbit(1)
    for _ in range(8):
        wbit(0)
        wbit(1)
    wbit(1)
    return bytes(out), S
