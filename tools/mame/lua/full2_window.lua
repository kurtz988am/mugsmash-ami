-- full2_window.lua - run another probe on a window [FULL2_FROM, MUG_FRAMES] of a long
-- .inp playback.
--
-- Some probes slow MAME down a lot (code_cov.lua's opcode-fetch tap runs below real time),
-- so a 200,000-frame recording is split into windows that run in parallel. This wrapper
-- lets MAME run untapped (fast) up to frame FULL2_FROM, then loads FULL2_SCRIPT (default
-- tools/mame/lua/code_cov.lua), which installs its taps and writes its usual outputs.
-- The loaded probe ends the run at MUG_FRAMES (or MAME exits at the end of the input with
-- -exit_after_playback). All environment variables of the loaded probe apply unchanged.
--
--   FULL2_FROM=50000 CODE_TAPS=io,romw,unmapped,romr CODE_REGS=D5,D6 CODE_LOGW=140002 \
--   tools/.venv/bin/python tools/mame/run.py --lua tools/mame/lua/full2_window.lua \
--     --frames 100000 --seconds 3400 --playback rec/inp/full2.inp --cfg-from rec/cfg \
--     --out build/full2/cov_w1 -- -exit_after_playback
--   FULL2_FROM=98470 FULL2_SCRIPT=tools/mame/lua/cpu_pollscan.lua tools/.venv/bin/python \
--     tools/mame/run.py --lua tools/mame/lua/full2_window.lua --frames 98590 ... --out build/full2/poll_50

local root = os.getenv("MUG_ROOT")
local from = tonumber(os.getenv("FULL2_FROM") or "0") or 0
local path = root .. "/" .. (os.getenv("FULL2_SCRIPT") or "tools/mame/lua/code_cov.lua")
local scr = manager.machine.screens[":screen"]
if from <= 0 then
  dofile(path)
else
  local loaded = false
  FULL2_WINDOW_SUB = emu.register_frame_done(function()
    if loaded then return end
    if scr:frame_number() >= from - 1 then
      loaded = true
      dofile(path)
    end
  end)
end
