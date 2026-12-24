#!/bin/sh
# Coverage runs for the sound-command inventory (attract + bot 1P/2P, several seeds).
# Usage: tools/analysis/sound_runs.sh [parallel_jobs]   (from anywhere)
# Outputs: build/sound/log/<run>/{latch,zlatch,oki}.tsv (+ ym.tsv for bot2_s1)
set -e
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
PY="$ROOT/tools/.venv/bin/python"
RUN="$ROOT/tools/mame/run.py"
LUA="$ROOT/tools/mame/lua/sound_log.lua"
J=${1:-4}
cd "$ROOT"
{
  echo "attract attract 1 0 36000 0"
  for s in 1 2 3; do echo "bot1_s$s bot 1 $s 36000 0"; done
  echo "bot2_s1 bot 2 1 54000 1"
  for s in 2 3 4; do echo "bot2_s$s bot 2 $s 54000 0"; done
} | xargs -P "$J" -L 1 sh -c '
  name=$0; mode=$1; pl=$2; seed=$3; fr=$4; ym=$5
  SND_MODE=$mode BOT_PLAYERS=$pl BOT_SEED=$seed SND_YM=$ym SND_SNAP=3600 \
    "'"$PY"'" "'"$RUN"'" --lua "'"$LUA"'" --frames $fr --out build/sound/log/$name > build/sound/log/$name.stderr 2>&1
  echo done $name'
