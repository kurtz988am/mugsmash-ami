-- Sound-command inventory logger (Mug Smashers).
--
-- Logs, with frame number and emulated time:
--   latch.tsv : every 68000 write to $140000-$140007 (offset 2 = sound latch)
--   zlatch.tsv: every Z80 read of the latch at $A000 (what the driver received)
--   oki.tsv   : every Z80 write to the OKI6295 at $9800
--   ym.tsv    : every YM2151 register write (only if SND_YM=1; large)
--   snaps     : a screenshot every SND_SNAP frames (default 1800, 0 = off)
--
-- Environment:
--   SND_MODE    attract | bot | play     (play = .inp playback: no DIP/bot changes)
--   BOT_PLAYERS 1 | 2                    (bot mode)
--   BOT_SEED    integer                  (bot mode)
--   SND_YM      1 to also log YM2151 writes
--   SND_SNAP    snapshot period in frames
--
-- Examples (from the repo root):
--   SND_MODE=attract tools/mame/run.py --lua tools/mame/lua/sound_log.lua --frames 18000 --out build/sound/log/attract
--   SND_MODE=bot BOT_PLAYERS=2 BOT_SEED=7 tools/mame/run.py --lua tools/mame/lua/sound_log.lua --frames 36000 --out build/sound/log/bot2_s7
--   SND_MODE=play tools/mame/run.py --lua tools/mame/lua/sound_log.lua --frames 400000 \
--       --playback rec/inp/full1.inp --cfg-from rec/cfg --out build/sound/log/full1 -- -exit_after_playback
-- Then: tools/.venv/bin/python tools/analysis/sound_inventory.py build/sound/log/*

local out = os.getenv("MUG_OUT")
local frames = tonumber(os.getenv("MUG_FRAMES")) or 0
local mode = os.getenv("SND_MODE") or "attract"
local snap_every = tonumber(os.getenv("SND_SNAP") or "1800")
local log_ym = os.getenv("SND_YM") == "1"

local machine = manager.machine
local scr = machine.screens[":screen"]
local maincpu = machine.devices[":maincpu"]
local main = maincpu.spaces["program"]
local zsp = machine.devices[":audiocpu"].spaces["program"]

local bot = nil
if mode == "bot" then
  bot = dofile(os.getenv("MUG_ROOT") .. "/tools/mame/lua/bot.lua")
  bot.install{ players = tonumber(os.getenv("BOT_PLAYERS") or "1"), seed = tonumber(os.getenv("BOT_SEED") or "1") }
elseif mode == "attract" then
  -- attract mode with demo sounds ON (MAME default is already On; set explicitly)
  local f = machine.ioport.ports[":IN2"].fields["Demo Sounds"]
  if f then f.user_value = 0x0000 end
end

local last_frame, last_time = 0, 0.0
local function now() return machine.time:as_double() end
local function frame() return scr:frame_number() end

local flatch = io.open(out .. "/latch.tsv", "w")
local fzl = io.open(out .. "/zlatch.tsv", "w")
local foki = io.open(out .. "/oki.tsv", "w")
local fym = log_ym and io.open(out .. "/ym.tsv", "w") or nil
flatch:write("frame\ttime\toffset\tdata\tmask\tpc\n")
fzl:write("frame\ttime\tvalue\n")
foki:write("frame\ttime\tvalue\n")
if fym then fym:write("time\treg\tvalue\n") end

-- keep handles referenced from a GLOBAL (taps are removed when garbage collected;
-- a top-level local that no closure uses is collectable once the chunk returns)
SND_LOG_TAPS = {}
local taps = SND_LOG_TAPS
local other_regs2 = {}   -- writes to $140000/4/6 are counted, not logged ($140004 is written every frame)
taps[#taps + 1] = main:install_write_tap(0x140000, 0x140007, "snd_latch", function(offset, data, mask)
  if offset & ~1 == 0x140002 then
    flatch:write(string.format("%d\t%.6f\t%x\t%04x\t%04x\t%06x\n", frame(), now(), offset, data, mask, maincpu.state["PC"].value))
  else
    other_regs2[offset] = (other_regs2[offset] or 0) + 1
  end
end)
taps[#taps + 1] = zsp:install_read_tap(0xa000, 0xa000, "snd_zlatch", function(offset, data, mask)
  fzl:write(string.format("%d\t%.6f\t%02x\n", frame(), now(), data))
end)
taps[#taps + 1] = zsp:install_write_tap(0x9800, 0x9800, "snd_oki", function(offset, data, mask)
  foki:write(string.format("%d\t%.6f\t%02x\n", frame(), now(), data))
end)
if fym then
  local reg = 0
  taps[#taps + 1] = zsp:install_write_tap(0x8800, 0x8801, "snd_ym", function(offset, data, mask)
    if offset == 0x8800 then reg = data
    else fym:write(string.format("%.6f\t%02x\t%02x\n", now(), reg, data)) end
  end)
end

local finished = false
local function finish()
  if finished then return end
  finished = true
  flatch:close(); fzl:close(); foki:close()
  if fym then fym:close() end
  local fh = io.open(out .. "/run.txt", "w")
  fh:write(string.format("mode=%s players=%s seed=%s frames=%d time=%.3f\n", mode,
    os.getenv("BOT_PLAYERS") or "-", os.getenv("BOT_SEED") or "-", last_frame, last_time))
  for o, n in pairs(other_regs2) do fh:write(string.format("regs2 write %06x x%d\n", o, n)) end
  fh:close()
end

emu.register_frame_done(function()
  local f = frame()
  last_frame, last_time = f, now()
  if bot then bot.tick(f) end
  if snap_every > 0 and f > 0 and f % snap_every == 0 then
    scr:snapshot(string.format("%s/f%06d.png", out, f))
  end
  if frames > 0 and f >= frames then
    finish()
    machine:exit()
  end
end)

-- playback runs may end via -exit_after_playback: flush on stop as well
-- (the returned subscription must stay referenced, like the taps)
SND_LOG_STOP_SUB = emu.add_machine_stop_notifier(function() pcall(finish) end)
