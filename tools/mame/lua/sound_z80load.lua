-- Z80 sound-CPU load probe (Mug Smashers).
-- The driver's idle loop (Z80 $0083-$009E: no queued command, no pending timer
-- tick) reads RAM $8302 once per iteration and costs 73 T-states. Counting
-- $8302 reads per video frame gives idle time; busy = elapsed - idle.
-- (Busy includes the driver's busy-waits: YM2151 busy-flag polling and the
-- ~1,600 T-state delay loop after every OKI write.)
-- Output: $MUG_OUT/z80load.tsv  frame, seconds, idle_reads, oki_writes, ym_writes
-- tools/mame/run.py --lua tools/mame/lua/sound_z80load.lua --frames 34156 \
--   --playback rec/inp/full1.inp --cfg-from rec/cfg --out build/sound/z80load
local out = os.getenv("MUG_OUT")
local frames = tonumber(os.getenv("MUG_FRAMES")) or 0
local machine = manager.machine
local scr = machine.screens[":screen"]
local zsp = machine.devices[":audiocpu"].spaces["program"]
local fh = io.open(out .. "/z80load.tsv", "w")
fh:write("frame\ttime\tidle_reads\toki_writes\tym_writes\n")
local idle, oki, ym = 0, 0, 0
SND_Z80LOAD_TAPS = {
  zsp:install_read_tap(0x8302, 0x8302, "z80idle", function(o, d, m) idle = idle + 1 end),
  zsp:install_write_tap(0x9800, 0x9800, "z80oki", function(o, d, m) oki = oki + 1 end),
  zsp:install_write_tap(0x8801, 0x8801, "z80ym", function(o, d, m) ym = ym + 1 end),
}
local done = false
local function finish() if not done then done = true; fh:close() end end
SND_Z80LOAD_SUB = emu.register_frame_done(function()
  local f = scr:frame_number()
  fh:write(string.format("%d\t%.6f\t%d\t%d\t%d\n", f, machine.time:as_double(), idle, oki, ym))
  idle, oki, ym = 0, 0, 0
  if frames > 0 and f >= frames then finish(); machine:exit() end
end)
SND_Z80LOAD_STOP = emu.add_machine_stop_notifier(function() pcall(finish) end)
