"""The WHDLoad install floppy (deferred 234, M6-7 part 1; w234d; session 34: packed as LhA; session 35, wi5: the
WHDLoad installs' flow and wording, icons in both formats): an AmigaDOS FFS disk with one LhA archive, MugWHD.lha
(tools/amiga/lzh.py: level-2 headers, -lh5-), and a short README saying how to unpack it (README.info: MultiView).
The archive holds the install drawer MugInst (+ MugInst.info): an Execute script `Install` (icon: C:IconX) that
follows the WHDLoad installs' Installer flow where AmigaDOS can: the ReadMe first, WHDLoad checked first, the drawer
asked for (the last one kept in ENV(ARC):WHDLInstPath), an existing GAME drawer deleted or kept, its icon = the system's
default drawer icon, the three game disks asked for by volume name (the labels read from the set's disks), an end
requester; the README (src/whd/README: it must name every disk label), and inst/ {GAME.slave, GAME.info (project:
WHDLoad), MUGW.PRG}; with --conv also inst/MugConv (src/whd/conv.s) and inst/MugConv.lst (tools/build/whdconv.py's
list, made here from the set): after the copies Install runs MugConv over GAME/data, which converts every packed data
file once into the form a WHDLoad load copies. Install reads its own files through an assign MugSrc: to the drawer
it is started in (removed when it ends). Every icon in both formats (tools/build/whdicons.py; tools/amiga/icon.py): a
4-colour planar image and an OS 3.5 colour image, each parsed back to its last byte; the game's from the title logo,
rendered from the ROM's title screen (or from a capture's frame with --capture). WHDLoad itself is not packed: its licence (WHDLoad/Docs/en/copy.html: 'All
rights reserved') gives no right to pass it on; the READMEs point to whdload.de. The build checks the archive with
bsdtar when there is one (every file equal).
  whdinst.py build --pset SET/pset --prg MUGW.PRG --slave MugSmashers.slave --readme README [--conv MugConv]
                   [--capture CAPTURE.vfr.gz] --out inst.adf [--lha inst.lha]
  (--lha: the archive MugWHD.lha also as a file of its own, the same bytes: the install without the floppy, for an
  emulator's or a hard drive's folder; session 43)
  whdinst.py icon FILE.info        print a .info file's fields (tools/amiga/icon.py's reader)"""
import argparse, datetime as dt, json, shutil, subprocess, sys, tempfile, textwrap
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "amiga"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ffs  # noqa: E402
import lzh  # noqa: E402
import whdconv  # noqa: E402
import icon  # noqa: E402
import whdicons  # noqa: E402

LABEL = "MUGINST"
ARC, TOP = "MugWHD.lha", "MugInst"  # the archive on the floppy; its drawer
GAME = "MugSmashers"  # the game's drawer, its slave and icon: GAME/, GAME.slave, GAME.info (the author, 2026-12-22)
WHEN = dt.datetime(2026, 12, 20, 12, 0)
CONV_TIME = "about 2 minutes on a 68020, about 40 seconds on a 68060"  # MugConv's own time, PUAE (wba proof 1, s37rf's set)


SCRIPT = """.key TO
.bra {
.ket }
; Mug Smashers (the Amiga AGA port) for WHDLoad: the install (unpacked from @ARC@ on the floppy @LABEL@).
; Double-click its icon, or in a Shell, in its drawer:  CD @TOP@  then  Execute Install [TO <drawer>]
; It shows the ReadMe, checks that WHDLoad is in the path, asks for the drawer the game goes into (the one chosen
; is kept in ENV(ARC):WHDLInstPath, as the WHDLoad installs do), makes the drawer @GAME@ there (its icon: the system's
; default drawer icon) with the program, its icon and the ReadMe, and copies the files of the game disks into
; @GAME@/data (asked for by name: any drive will do); then it converts those files once for the hard drive (MugConv).
FailAt 21
If NOT EXISTS inst/MUGW.PRG
  Echo "Start Install in its own drawer (@TOP@): double-click its icon, or CD to that drawer first."
  Quit 10
EndIf
Assign MugSrc: ""
Echo "Mug Smashers for WHDLoad: the install. Its ReadMe opens first: close it to go on."
If EXISTS SYS:Utilities/MultiView
  SYS:Utilities/MultiView MugSrc:README
Else
  Type MugSrc:README
EndIf
Which WHDLoad >NIL:
If WARN
  Echo "You must install WHDLoad first: it must be in the path (for example in C:)."
  Echo "It is not part of this package: you can find it on https://www.whdload.de/"
  Assign MugSrc: REMOVE
  Quit 10
EndIf
If "{TO}" EQ ""
  Echo "Where should *"Mug Smashers*" be installed? A drawer *"@GAME@*" will be made there."
  Delete ENV:MugTo QUIET >NIL:
  If EXISTS ENV:WHDLInstPath
    RequestFile DRAWER "$WHDLInstPath" DRAWERSONLY NOICONS TITLE "Install Mug Smashers in which drawer?" >ENV:MugTo
    If WARN
      Delete ENV:MugTo QUIET >NIL:
    EndIf
  Else
    RequestFile DRAWERSONLY NOICONS TITLE "Install Mug Smashers in which drawer?" >ENV:MugTo
    If WARN
      Delete ENV:MugTo QUIET >NIL:
    EndIf
  EndIf
  If NOT EXISTS ENV:MugTo
    Echo "No drawer chosen: nothing installed."
    Assign MugSrc: REMOVE
    Quit 5
  EndIf
  CD $MugTo
  If WARN
    Echo "That drawer cannot be opened: nothing installed."
    Assign MugSrc: REMOVE
    Quit 10
  EndIf
  SetEnv WHDLInstPath $MugTo
  Copy ENV:WHDLInstPath ENVARC: QUIET
Else
  CD "{TO}"
  If WARN
    Echo "That drawer cannot be opened: nothing installed."
    Assign MugSrc: REMOVE
    Quit 10
  EndIf
EndIf
If EXISTS @GAME@
  RequestChoice "Mug Smashers install" "The drawer *"@GAME@*" already exists here.*NDelete: delete it, then install.*NOver: install over it (the disks are read and converted again).*NCancel: leave it as it is." "Delete" "Over" "Cancel" >ENV:MugDel
  If $MugDel EQ 0
    Echo "Nothing changed: the drawer *"@GAME@*" is as it was."
    Assign MugSrc: REMOVE
    Quit 5
  EndIf
  If $MugDel EQ 1
    Delete @GAME@ @GAME@.info ALL QUIET FORCE >NIL:
  EndIf
EndIf
If NOT EXISTS @GAME@
  MakeDir @GAME@
EndIf
If NOT EXISTS @GAME@/data
  MakeDir @GAME@/data
EndIf
If NOT EXISTS @GAME@/data
  Echo "The drawer @GAME@/data could not be made here: nothing installed."
  Assign MugSrc: REMOVE
  Quit 10
EndIf
If NOT EXISTS @GAME@.info
  If EXISTS ENV:Sys/def_drawer.info
    Copy ENV:Sys/def_drawer.info @GAME@.info QUIET
  Else
    If EXISTS ENVARC:Sys/def_drawer.info
      Copy ENVARC:Sys/def_drawer.info @GAME@.info QUIET
    EndIf
  EndIf
EndIf
Copy MugSrc:inst/@GAME@.slave @GAME@ QUIET
If WARN
  Echo "The game's slave could not be copied (is there room?): run Install again."
  Assign MugSrc: REMOVE
  Quit 10
EndIf
Copy MugSrc:inst/@GAME@.info @GAME@ QUIET
If WARN
  Echo "The game's icon could not be copied (is there room?): run Install again."
  Assign MugSrc: REMOVE
  Quit 10
EndIf
Copy MugSrc:README @GAME@ QUIET
Copy MugSrc:README.info @GAME@ QUIET
Copy MugSrc:inst/MUGW.PRG @GAME@/data QUIET
If WARN
  Echo "The program could not be copied (is there room?): run Install again."
  Assign MugSrc: REMOVE
  Quit 10
EndIf
@COPIES@Assign MugSrc: REMOVE
Echo "Installation complete: *"Mug Smashers*" is in the drawer *"@GAME@*". Start it from its icon."
Echo "Quit it with WHDLoad's QuitKey (the slave's default: F10). The drawer @TOP@ can be deleted now."
RequestChoice "Mug Smashers install" "Installation complete: *"Mug Smashers*" is in the drawer *"@GAME@*".*NStart it from its icon; quit it with WHDLoad's QuitKey (default F10).*NThe drawer @TOP@ can be deleted now." "OK" >NIL:
"""


def install_script(labels: list[str], conv: bool = False) -> str:
    """The AmigaDOS Execute script (from its icon: C:IconX; proved on the A1200 in hw31 before session 35's wording).
    The WHDLoad installs' flow (their Installer template) where AmigaDOS can follow it; every return code is tested by
    the command right after the one that set it (If / Else / EndIf are commands too)."""
    rm = "  Assign MugSrc: REMOVE\n"
    cp = "".join(f'Echo "Insert disk {i + 1} of {len(labels)} ({lab}) in any drive."\n'
                 f"Copy {lab}:~(MUG.PRG|DISK.TOC|NOTICE) {GAME}/data QUIET\n"   # NOTICE: disk 2's credits (decision 142)

                 f'If WARN\n  Echo "Disk {i + 1} ({lab}) could not be copied: run Install again."\n{rm}  Quit 10\nEndIf\n'
                 for i, lab in enumerate(labels))
    if conv:
        cp += (f'Echo "Converting the game\'s files for the hard drive, once ({CONV_TIME})..."\n'
               f"MugSrc:inst/MugConv {GAME}/data MugSrc:inst/MugConv.lst\n"
               f'If WARN\n  Echo "The files could not be converted (see above): run Install again."\n{rm}  Quit 10\nEndIf\n')
    s = SCRIPT
    for k, v in (("@ARC@", ARC), ("@LABEL@", LABEL), ("@TOP@", TOP), ("@GAME@", GAME), ("@COPIES@", cp)):
        s = s.replace(k, v)
    assert "@" not in s, s
    return s


def floppy_readme(labels: list[str], conv: bool, requires: str) -> str:
    """The floppy's README: the archive and how to unpack it, in the ReadMe's style (Short / Type / Requires;
    indented paragraphs, lines within 77 characters)."""
    def para(head: str, text: str) -> str:
        return textwrap.fill(text, 77, initial_indent=head, subsequent_indent=" " * len(head)) + "\n"
    s = (f"Short:    The WHDLoad install floppy ({LABEL}) of Mug Smashers (Amiga AGA)\nType:     game/patch\n"
         + (f"{requires}, LhA\n" if requires else "") + "\n")
    s += para(" ", f"This floppy holds one LhA archive, {ARC}: the install drawer {TOP} with Install, its "
                   "ReadMe, the program, the WHDLoad slave and the icons. WHDLoad itself is not included: you can "
                   "find it in the WHDLoad package (https://www.whdload.de/). Unpacking needs LhA, a version that "
                   "reads level-2 headers (LhA 1.38 or 2.x: aminet:util/arc).") + "\n"
    s += para(" 1. ", "Unpack the archive onto your hard drive. In a Shell, for example:")
    s += f"      LhA x {LABEL}:{ARC} DH0:\n"
    s += para("    ", f"(the destination ends in ':' or '/'; the drawer {TOP} and its icon are made there)")
    s += para(" 2. ", f"Double-click Install in the drawer {TOP} (in a Shell: CD DH0:{TOP}, then Execute Install). "
                      "It shows the ReadMe, checks that WHDLoad is in the path, asks for the drawer the game goes "
                      f"into, then for the game disks {', '.join(labels)} (any drive)."
                      + (f" Then it converts the game's files for the hard drive, once ({CONV_TIME})." if conv else ""))
    s += para(" 3. ", f"Afterwards the drawer {TOP} (and {TOP}.info) can be deleted.")
    return s


def check_lha(arc: bytes, files: dict) -> str:
    """bsdtar (libarchive) unpacks the archive into a fresh drawer: every file equal, nothing more."""
    if not shutil.which("bsdtar"):
        return "not checked (no bsdtar)"
    with tempfile.TemporaryDirectory() as t:
        (Path(t) / "a.lha").write_bytes(arc)
        (Path(t) / "x").mkdir()
        subprocess.run(["bsdtar", "-xf", "a.lha", "-C", "x"], cwd=t, check=True)
        got = {p.relative_to(Path(t) / "x").as_posix(): p.read_bytes()
               for p in (Path(t) / "x").rglob("*") if p.is_file()}
    assert got == files, sorted(set(got) ^ set(files)) or [k for k in files if got[k] != files[k]]
    return f"bsdtar -xf: {len(files)} files equal"


def build(a) -> int:
    man = json.loads((Path(a.pset) / "manifest.json").read_text())
    labels = []
    for k in sorted(man["disks"]):
        labels.append(ffs.Volume((Path(a.pset) / Path(man["disks"][k]["adf"]).name).read_bytes()).label())
    readme = Path(a.readme).read_text()
    need = labels + ([CONV_TIME] if a.conv else [])
    assert all(x in readme for x in need), f"{a.readme} does not name {[x for x in need if x not in readme]}"
    req = next((x for x in readme.splitlines() if x.startswith("Requires:")), "")
    ic = whdicons.icons(Path(a.capture) if a.capture else None)
    source = ic.pop("_source")

    def mk(name: str, kind: int, tool: str | None = None, tts: list | None = None, stack: int = 0) -> bytes:
        pl, sel, col = ic[name]
        return icon.diskobject(kind, pl, sel, tool, tts, stack, col)
    readme_icon = mk("README", icon.WBPROJECT, "MultiView", None, 8192)
    files = {f"{TOP}.info": mk("drawer", icon.WBDRAWER),
             f"{TOP}/Install": install_script(labels, bool(a.conv)).encode("latin-1"),
             f"{TOP}/Install.info": mk("Install", icon.WBPROJECT, "C:IconX",
                                       ["WINDOW=CON:0/30/640/160/Mug Smashers install/CLOSE/WAIT"], 8192),
             f"{TOP}/README": readme.encode("latin-1"),
             f"{TOP}/README.info": readme_icon,
             f"{TOP}/inst/{GAME}.slave": Path(a.slave).read_bytes(),
             f"{TOP}/inst/{GAME}.info": mk("Mug", icon.WBPROJECT, "WHDLoad",
                                        [f"SLAVE={GAME}.slave", "PRELOAD", "(CUSTOM1=1)"], 10240),
             f"{TOP}/inst/MUGW.PRG": Path(a.prg).read_bytes()}
    if a.conv:
        conv = whdconv.convert(Path(a.pset))
        files[f"{TOP}/inst/MugConv"] = Path(a.conv).read_bytes()
        files[f"{TOP}/inst/MugConv.lst"] = whdconv.list_bytes(conv)
        print(f"MugConv.lst: {len(conv)} files, {sum(v[1] for v in conv.values())} -> {sum(len(v[3]) for v in conv.values())} B")
    for n, b in files.items():  # every icon: parsed back to its last byte, 2 planar images of 2 planes, 2 colour images
        if n.endswith(".info"):
            r = icon.parse(b)
            ok = (r["parsed_bytes"] == r["file_bytes"] == len(b) and [i["depth"] for i in r["images"]] == [2, 2]
                  and len(r.get("glow", {}).get("images", [])) == 2)
            assert ok, (n, icon.summary(r))
    print(f"icons: {sum(n.endswith('.info') for n in files)} checked (planar + colour, parsed back); the game's from "
          f"the title logo, {source}")
    ents = []
    for n, b in files.items():  # each drawer before its first file
        for k in range(1, n.count("/") + 1):
            d = "/".join(n.split("/")[:k])
            if (d, None) not in ents:
                ents.append((d, None))
        ents.append((n, b))
    arc, info = lzh.archive(ents, WHEN)
    chk = check_lha(arc, files)
    v = ffs.mkfs(LABEL, WHEN)
    ffs.add_file(v, ARC, arc, WHEN)
    ffs.add_file(v, "README", floppy_readme(labels, bool(a.conv), req).encode("latin-1"), WHEN)
    ffs.add_file(v, "README.info", readme_icon, WHEN)
    Path(a.out).write_bytes(bytes(v.d))
    if a.lha:
        Path(a.lha).write_bytes(arc)
    vol = ffs.Volume(Path(a.out).read_bytes())
    res = vol.check()
    assert vol.read(ARC) == arc and vol.read("README.info") == readme_icon
    for path, m, n, z in info:
        print(f"  {path:28} -{m}- {n:7} -> {z:7}")
    print(f"{ARC}: {len(arc)} B, {len(files)} files; {chk}")
    print(f"{a.out}: {'OK' if res['ok'] else 'FAIL'} {res['used']} blocks used, {res['free']} free; labels {labels}")
    return 0 if res["ok"] else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("build")
    for k in ("pset", "prg", "slave", "out"):
        p.add_argument("--" + k, required=True)
    p.add_argument("--readme", required=True, help="the drawer's README (src/whd/README): names every disk label")
    p.add_argument("--capture", default=None, help="the game's icon from a capture's frame instead of the ROM's title "
                   "screen (whdicons.py check compares them)")
    p.add_argument("--conv", help="MugConv (src/whd/conv.s, built by mkwhd.sh): the install converts the data files")
    p.add_argument("--lha", help="the floppy's archive (MugWHD.lha) also into this file, the same bytes")
    p = sub.add_parser("icon")
    p.add_argument("file")
    a = ap.parse_args(argv)
    if a.cmd == "icon":
        print(icon.summary(icon.parse(Path(a.file).read_bytes())))
        return 0
    return build(a)


if __name__ == "__main__":
    sys.exit(main())
