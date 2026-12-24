-- Trigger sound commands in a quiet machine state and log what the Z80 does.
--
-- The game is booted in test mode (Service Mode DIP on): the 68000 then sits on
-- the DIP-switch screen and sends no sound commands, so the Z80 driver is idle.
-- At the requested frames this script either writes a command to the sound
-- latch through the 68000 address space ($140002 -> regs2 offset 1 -> latch ->
-- Z80 NMI) or writes an OKI6295 command directly to the chip ($9800 in Z80
-- space, bypassing the driver; used to validate tools/assets/oki.py).
--
-- Environment:
--   SND_TRIG  comma list of  <frame>:cmd:<hex>  or  <frame>:oki:<phrase>[:<att>]
--             e.g. "60:cmd:0d"  or  "60:oki:5"  or  "60:cmd:0d,3000:cmd:00"
--   SND_TAG   name for the log files (default "trig")
--   SND_SOUNDTEST=1  also set the "Sound Test" DIP (SW1-6): the game's own sound test screen
--   SND_SNAP  screenshot period in frames (optional)
-- Outputs in $MUG_OUT:  ym_<tag>.log (time reg value), oki_<tag>.log, latch_<tag>.log
--
-- Example (WAV via MAME's -wavwrite; -sound none keeps the speakers silent):
--   SND_TRIG=60:cmd:0d SND_TAG=0d tools/mame/run.py --lua tools/mame/lua/sound_trigger.lua \
--     --frames 7260 --out build/sound/music --wav build/sound/music/cmd_0d.wav -- -sound none
local out = os.getenv("MUG_OUT")
local frames = tonumber(os.getenv("MUG_FRAMES")) or 0
local tag = os.getenv("SND_TAG") or "trig"
local machine = manager.machine
local scr = machine.screens[":screen"]
local main = machine.devices[":maincpu"].spaces["program"]
local zsp = machine.devices[":audiocpu"].spaces["program"]

machine.ioport.ports[":IN1"].fields["Service Mode"].user_value = 0   -- test mode
if os.getenv("SND_SOUNDTEST") == "1" then                            -- game's own sound test
  machine.ioport.ports[":IN1"].fields["Sound Test"].user_value = 0
end

local trig = {}
for item in string.gmatch(os.getenv("SND_TRIG") or "", "[^,]+") do
  local f, kind, a, b = string.match(item, "^(%d+):(%a+):(%x+):?(%x*)$")
  if f then
    trig[#trig + 1] = { frame = tonumber(f), kind = kind,
      arg = kind == "cmd" and tonumber(a, 16) or tonumber(a), att = tonumber(b ~= "" and b or "0") }
  end
end

local function now() return machine.time:as_double() end
local fym = io.open(out .. "/ym_" .. tag .. ".log", "w")
local foki = io.open(out .. "/oki_" .. tag .. ".log", "w")
local flat = io.open(out .. "/latch_" .. tag .. ".log", "w")
fym:write("# time reg value   (YM2151 writes, Z80 $8800/$8801; time in s since power-on)\n")
SND_TRIG_TAPS = {}   -- global: keeps the tap handles alive (GC removes taps)
local taps, reg = SND_TRIG_TAPS, 0
taps[1] = zsp:install_write_tap(0x8800, 0x8801, "trig_ym", function(offset, data, mask)
  if offset == 0x8800 then reg = data else fym:write(string.format("%.6f %02x %02x\n", now(), reg, data)) end
end)
taps[2] = zsp:install_write_tap(0x9800, 0x9800, "trig_oki", function(offset, data, mask)
  foki:write(string.format("%.6f %02x\n", now(), data))
end)
taps[3] = main:install_write_tap(0x140002, 0x140003, "trig_latch", function(offset, data, mask)
  flat:write(string.format("%d %.6f %04x %04x\n", scr:frame_number(), now(), data, mask))
end)

emu.register_frame_done(function()
  local f = scr:frame_number()
  for _, t in ipairs(trig) do
    if t.frame == f then
      if t.kind == "cmd" then
        main:write_u16(0x140002, t.arg)
      elseif t.kind == "oki" then
        zsp:write_u8(0x9800, 0x80 | t.arg)          -- phrase select
        zsp:write_u8(0x9800, 0x10 | (t.att & 15))   -- voice 1, attenuation
      end
      fym:write(string.format("# trigger %s %x at %.6f frame %d\n", t.kind, t.arg, now(), f))
    end
  end
  if os.getenv("SND_SNAP") and f > 0 and f % tonumber(os.getenv("SND_SNAP")) == 0 then
    scr:snapshot(string.format("%s/%s_f%05d.png", out, tag, f))
  end
  if frames > 0 and f >= frames then
    fym:close(); foki:close(); flat:close()
    machine:exit()
  end
end)
