#!/bin/bash
# tools/prepare.sh: the data the release build reads, made from YOUR copy of the arcade ROM set and the tracked tree
# (decision 144, deferred 291). Run it once after tools/setup.sh and the Python environment, with the ROM set's files
# in arc/mugsmash (README.md, "Building"); then tools/build/release.sh OUT. It writes only into build/ (gitignored).
#   1. the ROM set checked: every file's SHA-1 as MAME lists it (tools/roms.py)
#   2. the music and the sound effects: the sound program's songs read by a model of its sequencer (songc, songm,
#      songs), the instruments rendered from the songs' YM2151 patches through ymfm (instr), the OKI phrases (oki),
#      the figures measured once and tracked in tools/sound/measured copied in, song 10's release (s10port)
#   3. the sound manifest for tools/romguard.py (tools/sound/manifest.py)
# The graphics need no step here: m2.py, diskset.py and the install floppy's icon (tools/build/whdicons.py) read the
# ROMs and tools/build/usage.txt themselves. No step needs MAME.
# The steps are tools/build/driver.py's (`tools/.venv/bin/python tools/build/driver.py steps prepare` lists them);
# each step's output goes to build/prepare/STEP.log.
T=$(cd "$(dirname "$0")/.." && pwd) || exit 1
PY=$T/tools/.venv/bin/python
[ -x "$PY" ] || { echo "no $PY: python3 -m venv tools/.venv && tools/.venv/bin/pip install -r tools/requirements.txt"; exit 1; }
exec "$PY" "$T/tools/build/driver.py" prepare "$@"
