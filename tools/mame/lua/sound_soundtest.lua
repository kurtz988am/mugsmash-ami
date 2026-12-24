-- Drive the game's built-in Sound Test (Service Mode + "Sound Test" DIP):
-- for code = 0..SND_MAXCODE: press P1 Start (play), log what reaches the latch,
-- then press P1 Right (next code). Output: $MUG_OUT/soundtest.tsv (code, frame, latch values)
--   SND_MAXCODE=140 tools/mame/run.py --lua tools/mame/lua/sound_soundtest.lua --frames 6000 --out build/sound/soundtest
local out = os.getenv("MUG_OUT")
local frames = tonumber(os.getenv("MUG_FRAMES")) or 0
local maxcode = tonumber(os.getenv("SND_MAXCODE") or "140")
local machine = manager.machine
local scr = machine.screens[":screen"]
local ports = machine.ioport.ports
ports[":IN1"].fields["Service Mode"].user_value = 0
ports[":IN1"].fields["Sound Test"].user_value = 0
local start = ports[":IN0"].fields["1 Player Start"]
local right = ports[":IN0"].fields["P1 Right"]
local main = machine.devices[":maincpu"].spaces["program"]
local fh = io.open(out .. "/soundtest.tsv", "w")
fh:write("code\tframe\tlatch\n")
local code, pending = 0, {}
SND_ST_TAP = main:install_write_tap(0x140002, 0x140003, "st_latch", function(offset, data, mask)
  pending[#pending + 1] = string.format("%02x", data & 0xff)
end)
local PERIOD = 24
emu.register_frame_done(function()
  local f = scr:frame_number()
  local ph = (f - 120) % PERIOD
  if f >= 120 and code <= maxcode then
    if ph == 0 then pending = {} end
    if ph < 3 then start:set_value(1) else start:clear_value() end
    if ph == 12 then
      fh:write(string.format("%d\t%d\t%s\n", code, f, table.concat(pending, ",")))
      if code % 16 == 0 then scr:snapshot(string.format("%s/st_code%03d.png", out, code)) end
    end
    if ph >= 14 and ph < 17 then right:set_value(1) else right:clear_value() end
    if ph == PERIOD - 1 then code = code + 1 end
  end
  if (frames > 0 and f >= frames) or code > maxcode then
    fh:close(); machine:exit()
  end
end)
