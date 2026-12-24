-- Snapshot a replay at given frames (Mug Smashers sound analysis helper).
-- Env: SND_SNAPS = comma-separated frame numbers. Exits after the last one.
-- tools/mame/run.py --lua tools/mame/lua/sound_snaps.lua --frames N --playback rec/inp/full1.inp --cfg-from rec/cfg --out DIR
local out = os.getenv("MUG_OUT")
local want, last = {}, 0
for s in string.gmatch(os.getenv("SND_SNAPS") or "", "%d+") do
  local f = tonumber(s); want[f] = true; if f > last then last = f end
end
local scr = manager.machine.screens[":screen"]
SND_SNAPS_SUB = emu.register_frame_done(function()
  local f = scr:frame_number()
  if want[f] then scr:snapshot(string.format("%s/s%06d.png", out, f)) end
  if f >= last then manager.machine:exit() end
end)
