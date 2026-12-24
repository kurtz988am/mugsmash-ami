-- Play a schedule of raw YM2151 register writes (used to render FM patches as
-- instrument samples with MAME's own YM2151 core).
--
-- The machine is booted in test mode so the Z80 driver is idle (all its
-- channels inactive; it only re-arms timer B via reg $14 on every IRQ).
-- Schedule file (env SND_SCHED): one write per line, "<frame> <reg hex> <value hex>",
-- lines starting with '#' are copied to the log. Writes go through the Z80
-- address space ($8800 = register select, $8801 = data).
-- Output: $MUG_OUT/ymwrite.log with the emulated time of every '#' marker line.
--
--   SND_SCHED=build/sound/patchrender/schedule.txt tools/mame/run.py --lua tools/mame/lua/sound_ymwrite.lua \
--     --frames N --out build/sound/patchrender --wav build/sound/patchrender/patches.wav -- -sound none
local out = os.getenv("MUG_OUT")
local frames = tonumber(os.getenv("MUG_FRAMES")) or 0
local machine = manager.machine
local scr = machine.screens[":screen"]
local zsp = machine.devices[":audiocpu"].spaces["program"]
machine.ioport.ports[":IN1"].fields["Service Mode"].user_value = 0

local sched = {}
for line in io.lines(os.getenv("SND_SCHED")) do
  local f, rest = string.match(line, "^(%d+)%s+(.*)$")
  if f then
    f = tonumber(f)
    sched[f] = sched[f] or {}
    table.insert(sched[f], rest)
  end
end
local log = io.open(out .. "/ymwrite.log", "w")
emu.register_frame_done(function()
  local f = scr:frame_number()
  local items = sched[f]
  if items then
    for _, it in ipairs(items) do
      if string.sub(it, 1, 1) == "#" then
        log:write(string.format("%.6f %s\n", machine.time:as_double(), it))
      else
        local r, v = string.match(it, "^(%x+)%s+(%x+)")
        zsp:write_u8(0x8800, tonumber(r, 16))
        zsp:write_u8(0x8801, tonumber(v, 16))
      end
    end
  end
  if frames > 0 and f >= frames then
    log:close()
    machine:exit()
  end
end)
