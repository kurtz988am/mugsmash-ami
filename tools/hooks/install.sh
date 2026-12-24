#!/bin/sh
# Install the romguard hooks for this clone.
#
# The hooks and a copy of the guard go into the clone's git directory, and
# core.hooksPath points there. They then run on every branch and checkout,
# including orphan branches and old commits without tools/hooks/. When the working
# tree has tools/romguard.py the hooks use it, and refresh the installed copy from it.
set -eu
root=$(git rev-parse --show-toplevel)
gitdir=$(cd "$(git rev-parse --git-common-dir)" && pwd)
dest="$gitdir/romguard"
mkdir -p "$dest/hooks" "$dest/lib/assets"
cp "$root/tools/romguard.py" "$root/tools/roms.py" "$dest/lib/"
cp "$root/tools/assets/gfx.py" "$root/tools/assets/oki.py" "$dest/lib/assets/"
cp "$root/tools/hooks/pre-commit" "$root/tools/hooks/pre-push" "$root/tools/hooks/commit-msg" "$dest/hooks/"
chmod +x "$dest/hooks/"*
if [ -x "$root/tools/.venv/bin/python" ]; then
    ln -sf "$root/tools/.venv/bin/python" "$dest/python"
fi
git config core.hooksPath "$dest/hooks"
echo "romguard hooks installed in $dest/hooks (core.hooksPath set)."
echo "Checking the files git add -A would stage..."
ROMGUARD_ROOT="$root" "$root/tools/.venv/bin/python" "$root/tools/romguard.py" --all
