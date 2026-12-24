#!/bin/bash
# tools/build/release.sh OUT: the release's disks from the tracked tree (decision 144, deferred 291), after
# tools/setup.sh, the Python environment and tools/prepare.sh (README.md, "Building"). OUT must not exist. It gets:
#   OUT/MugSmashers_d1.adf .. _d3.adf   the three game disks (MUG1-MUG3: the floppy version)
#   OUT/MugSmashers_inst.adf            the WHDLoad install floppy (MugWHD.lha)
#   OUT/MugSmashers_inst.lha            the same install as a plain LhA archive (the floppy's MugWHD.lha)
#   OUT/sha1.txt                        the SHA-1 of each
#   OUT/set/                            the work: the program (set/m2/prod.work), the disks' files and manifest
#                                       (set/pset), the install floppy's (set/inst_w), each step's log
# The program is the product build (m2.py with the release's flags: the fast profile, the colour rule R3c with its
# state in fast RAM); the disks are tools/build/diskset.py's; the install floppy is the same program built with
# --define WHD, its slave and the install's converter, packed by tools/build/whdinst.py; the install floppy's game
# icon is the arcade's title screen, rendered from the ROMs (tools/build/whdicons.py).
# The steps are tools/build/driver.py's (`tools/.venv/bin/python tools/build/driver.py steps release OUT`).
T=$(cd "$(dirname "$0")/../.." && pwd) || exit 1
PY=$T/tools/.venv/bin/python; [ -x "$PY" ] || { echo "no $PY: make the Python environment first (README.md)"; exit 1; }
exec "$PY" "$T/tools/build/driver.py" release "${1:?usage: tools/build/release.sh OUT}"
