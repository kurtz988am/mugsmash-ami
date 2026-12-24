-- gfx_stagelog.lua: log the game's scene state every frame (for per-stage gfx working sets).
--
-- Work RAM bytes (offsets from $1C0000), as identified by the video agent
-- (tools/analysis/video_report.py, LABEL RULES):
--   $1C0175  0 while no game is running (attract/title), else 1-based stage number
--   $1C0173  0-based stage index (in attract: the stage background shown)
--   $1C0199  0xFF from "STAGE n CLEARED" until the next stage starts
-- Output: $MUG_OUT/stagelog.csv with one line per change (frame,game,stage,inter),
-- plus the last frame.  Use with .inp playback (run.py --playback ... --cfg-from ...)
-- or MUG_GFX_BOT="players:seed".

local out = os.getenv("MUG_OUT")
local frames = tonumber(os.getenv("MUG_FRAMES")) or 0
local bot = nil
local botspec = os.getenv("MUG_GFX_BOT") or ""
if botspec ~= "" then
  local pl, seed = botspec:match("(%d+):(%d+)")
  bot = dofile(os.getenv("MUG_ROOT") .. "/tools/mame/lua/bot.lua")
  bot.install{ players = tonumber(pl), seed = tonumber(seed) }
end
local sp = manager.machine.devices[":maincpu"].spaces["program"]
local screen = manager.machine.screens[":screen"]
local fh = io.open(out .. "/stagelog.csv", "w")
fh:write("frame,game,stage,inter\n")
local last = ""
emu.register_frame_done(function()
  local f = screen:frame_number()
  if bot then bot.tick(f) end
  local g = sp:read_u8(0x1c0175)
  local s = sp:read_u8(0x1c0173)
  local i = sp:read_u8(0x1c0199)
  local k = string.format("%d,%d,%d", g, s, i)
  if k ~= last or (frames > 0 and f >= frames) then
    fh:write(string.format("%d,%s\n", f, k)); fh:flush()
    last = k
  end
  if frames > 0 and f >= frames then
    fh:close()
    manager.machine:exit()
  end
end)
