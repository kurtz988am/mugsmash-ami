-- Coin-insert probe: default DIPs (not Free Play), insert a coin at frame 400
-- and 700, press 1P Start at frame 1000; log every sound-latch write.
-- tools/mame/run.py --lua tools/mame/lua/sound_coin.lua --frames 1600 --out build/sound/coin
local out = os.getenv("MUG_OUT")
local frames = tonumber(os.getenv("MUG_FRAMES")) or 1600
local machine = manager.machine
local scr = machine.screens[":screen"]
local main = machine.devices[":maincpu"].spaces["program"]
local fh = io.open(out .. "/latch.tsv", "w")
fh:write("frame\tdata\n")
SND_COIN_TAP = main:install_write_tap(0x140002, 0x140003, "coin_latch", function(o, d, m)
  fh:write(string.format("%d\t%04x\n", scr:frame_number(), d))
end)
local coin = machine.ioport.ports[":IN0"].fields["Coin 1"]
local start = machine.ioport.ports[":IN0"].fields["1 Player Start"]
local hold = {}
SND_COIN_SUB = emu.register_frame_done(function()
  local f = scr:frame_number()
  if f == 400 or f == 700 then coin:set_value(1); hold.c = f + 4 end
  if hold.c and f == hold.c then coin:set_value(0); hold.c = nil end
  if f == 1000 then start:set_value(1) end
  if f == 1004 then start:set_value(0) end
  if f == 410 or f == 1100 then scr:snapshot(string.format("%s/f%05d.png", out, f)) end
  if f >= frames then fh:close(); machine:exit() end
end)
