#!/bin/bash
# mkwhd.sh TREE SET OUT.adf [DEFINES] (deferred 234, M6-7 part 1; w234d): the WHDLoad version from a source tree and a
# product set (SET/pset: manifest, files, disks; SET/m2/prod.work/payload.bin): MUGW.PRG (the payload with --define WHD
# and the product's flags), the slave (src/whd/mug.s; EXPMEM = the payload's FAST_ALLOC), the install's converter
# MugConv (src/whd/conv.s: the data files converted once, at install time; tools/build/whdconv.py) and the install
# floppy OUT.adf (tools/build/whdinst.py: MugWHD.lha, the install drawer packed with tools/amiga/lzh.py, + a README
# saying how to unpack it; the drawer's README: src/whd/README; the icons: tools/build/whdicons.py, the game's the
# arcade's title screen, rendered from the ROMs) and the archive alone, OUT without .adf + .lha. Work files: OUT
# without .adf + _w/ (must not exist).
# The tree must build the set's own payload with WHD off (md5 checked), so MUGW.PRG goes with the set's disks.
# The steps are tools/build/driver.py's (`driver.py steps whd TREE SET OUT.adf [DEFINES]`), run from TREE.
T=$(cd "${1:?tree}" && pwd) || exit 1
PY=$T/tools/.venv/bin/python; [ -x "$PY" ] || PY=python3
exec "$PY" "$(cd "$(dirname "$0")" && pwd)/driver.py" whd "$@"
