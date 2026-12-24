"""The tile-usage lists the disk set is built from (decision 144, deferred 291).

Each unit's sprite and background tile numbers, as MAME showed them in the recorded playthroughs (1P: the full2
recording and the attract runs; 2P: the duo1 recording), merged per unit. They are indices into the ROM's tile sets:
no ROM bytes. tools/build/usage.txt holds them (tracked) and tools/build/diskset.py reads it, so a fresh clone
builds the disks from the ROMs and this list alone.

  usage.py export [--out F]   rebuild the list from the recordings' JSON (build/full2, build/gfx, build/video and the
                              2P set): for maintainers who re-ran the MAME recordings (docs/analysis/full2-coverage.md)
  usage.py check              the list equals the merge of those JSON files

Format: '# ...' comments; a unit's kind starts a line 'UNIT KIND' (UNIT one of diskset.UNITS, KIND spr or bg), its
numbers follow on indented lines as decimal ranges 'a-b' or single numbers, ascending.
"""
import argparse, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIST = ROOT / "tools/build/usage.txt"
F2 = ROOT / "build/full2"
P2_DIR = ROOT / "build/m7/opt/m23/g/d2"
KINDS = {"spr": "sprites", "bg": "bgtiles"}


def sources(u: str) -> list[Path]:
    """The recordings' JSON files merged into unit u (as diskset.py read them before the list)."""
    if u == "A":
        return [ROOT / "build/gfx/used_gfx_attract.json", ROOT / "build/video/used_attract.json",
                F2 / "used_gfx_stage_title_attract.json"]
    if u == "E":
        return [F2 / "used_gfx_area_100_ending.json", P2_DIR / "used_gfx_area_100_ending.json"]
    return [F2 / f"used_gfx_stage_{u[1:]}.json", P2_DIR / f"used_gfx_stage_{u[1:]}.json"]


def from_json(units) -> dict:
    out = {}
    for u in units:
        d = {k: set() for k in KINDS}
        for p in sources(u):
            if p.exists():
                o = json.loads(p.read_text())
                for k, j in KINDS.items():
                    d[k].update(int(x) for x in o.get(j, []))
        out[u] = d
    return out


def ranges(s) -> list[str]:
    v, out, i = sorted(s), [], 0
    while i < len(v):
        j = i
        while j + 1 < len(v) and v[j + 1] == v[j] + 1:
            j += 1
        out.append(str(v[i]) if i == j else f"{v[i]}-{v[j]}")
        i = j + 1
    return out


def write(d: dict, path: Path):
    lines = ["# Tile-usage lists (tools/build/usage.py): per unit, the sprite (spr) and background (bg) tile numbers",
             "# MAME showed in the recorded playthroughs, merged. Indices only: no ROM bytes."]
    for u, kinds in d.items():
        for k in KINDS:
            lines.append(f"{u} {k}")
            row = " "
            for r in ranges(kinds[k]):
                if len(row) + len(r) + 1 > 100:
                    lines.append(row); row = " "
                row += " " + r
            if row.strip():
                lines.append(row)
    path.write_text("\n".join(lines) + "\n")


def read(path: Path = LIST) -> dict:
    """-> {unit: {"sprites": set, "bgtiles": set}} (the keys diskset.py's unit_sets reads)."""
    out, cur = {}, None
    for ln in path.read_text().splitlines():
        if not ln.strip() or ln.startswith("#"):
            continue
        if not ln[0].isspace():
            u, k = ln.split()
            cur = out.setdefault(u, {j: set() for j in KINDS.values()})[KINDS[k]]
            continue
        for r in ln.split():
            a, _, b = r.partition("-")
            cur.update(range(int(a), int(b or a) + 1))
    return out


def main():
    sys.path.insert(0, str(ROOT / "tools/build"))
    from diskset import UNITS
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["export", "check"])
    ap.add_argument("--out", type=Path, default=LIST)
    a = ap.parse_args()
    d = from_json(UNITS)
    if a.cmd == "export":
        write(d, a.out)
        print(f"{a.out}: {len(d)} units, " + ", ".join(f"{u} {len(v['spr'])}/{len(v['bg'])}" for u, v in d.items()))
        return
    got = read()
    bad = [u for u in UNITS if got.get(u) != {KINDS[k]: d[u][k] for k in KINDS}]
    print("usage.txt " + ("EQUAL to the JSON merge" if not bad else f"DIFFERS in {bad}"))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
