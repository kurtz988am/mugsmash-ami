#!/bin/sh
# Headless MAME runs behind docs/analysis/gfx-assets.md (outputs under build/gfx/, gitignored).
#   tools/mame/gfx_runs.sh usage      gfx_usage.lua: attract, 1P/2P bots, user recording full1
#   tools/mame/gfx_runs.sh stagelog   gfx_stagelog.lua for the same runs
#   tools/mame/gfx_runs.sh usage_fx   flip-aware usage scans for gfx_cache.py --base usage_fx
#   tools/mame/gfx_runs.sh capture    validation dumps of full1 every 250 frames (ref_render.py)
# Every run goes through tools/mame/run.py (SDL dummy drivers, -video none: no window).
cd "$(dirname "$0")/../.." || exit 1
PY=tools/.venv/bin/python
REC="--playback rec/inp/full1.inp --cfg-from rec/cfg"
run() { lua=$1; dir=$2; name=$3; frames=$4; bot=$5; shift 5
  mkdir -p build/gfx/$dir
  MUG_GFX_BOT=$bot $PY tools/mame/run.py --lua tools/mame/lua/$lua --out build/gfx/$dir/$name \
      --frames $frames "$@" > build/gfx/$dir/$name.log 2>&1
  echo "done $dir/$name rc=$?"
}
bots() { lua=$1; dir=$2
  run $lua $dir bot1_s1 18000 1:1 & run $lua $dir bot1_s2 18000 1:2 & run $lua $dir bot1_s3 18000 1:3 &
  run $lua $dir bot2_s7 18000 2:7 & wait
  run $lua $dir bot2_s11 18000 2:11 & run $lua $dir bot2_s23 18000 2:23 & run $lua $dir bot2_s5_long 54000 2:5 &
  run $lua $dir full1 34500 "" $REC & wait
}
case "$1" in
  usage)    run gfx_usage.lua usage attract 10800 "" & bots gfx_usage.lua usage; wait ;;
  stagelog) bots gfx_stagelog.lua stagelog ;;
  usage_fx) run gfx_usage.lua usage_fx full1 34500 "" $REC & run gfx_usage.lua usage_fx bot2_s5_long 54000 2:5 &
            run gfx_usage.lua usage_fx bot2_s23 18000 2:23 & wait ;;
  capture)  MUG_GFX_EVERY=250 run gfx_capture.lua capture full1 34500 "" $REC ;;
  *) echo "usage: $0 usage|stagelog|usage_fx|capture"; exit 2 ;;
esac
