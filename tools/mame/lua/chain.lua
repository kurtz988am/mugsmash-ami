-- chain.lua - run several Lua scripts in one MAME session (MAME takes one -autoboot_script).
--
-- MUG_CHAIN lists the scripts, separated by ";", in load order. tools/mame/run.py sets it for
-- --pre-lua and --p2: the P2 helper first, then the analysis probe given with --lua, e.g.
--   tools/mame/run.py --p2 --playback rec/inp/x.inp --cfg-from rec/cfg --lua tools/mame/lua/cpu_frames.lua ...
-- Every script runs as its own chunk (its locals stay private) at the same emulated moment
-- (autoboot time), and keeps reading its usual environment variables.

local chain = os.getenv("MUG_CHAIN") or ""
local n = 0
for path in string.gmatch(chain, "[^;]+") do
  dofile(path)
  n = n + 1
end
if n == 0 then error("chain.lua: MUG_CHAIN is empty") end
