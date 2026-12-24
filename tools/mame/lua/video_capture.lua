-- Video usage capture for Mug Smashers (Phase 0 / video profile).
--
-- Every frame (at frame_done, i.e. right after MAME rendered the screen from
-- the current video memory) this script appends one record to a gzip stream
-- $MUG_OUT/capture.vfr.gz containing:
--   * header: frame number, write counts per region (from write taps),
--     beam position (vpos) of the first/last write per region, raw scroll
--     registers and the scroll values MAME actually applied (the driver's
--     reg_w cross-wires offsets 0/2, see below)
--   * videoram layer0 ($080000, 4 KB), layer1 ($082000, 4 KB)
--   * palette RAM ($100000, 0x600 bytes)
--   * sprite RAM ($200000, 16 KB)
--   * every VIDEO_RAM_EVERY frames (default 60): work RAM $1C0000-$1CFFFF (64 KB)
-- All blocks are raw big-endian memory images (read_range width 8).
-- The stream is consumed by tools/analysis/video_analyze.py.
--
-- Also written:
--   $MUG_OUT/scroll_writes.txt  every write to $0C0000-$0C0007: frame regoffset data vpos
--   $MUG_OUT/snap/fNNNNNNN.png  MAME snapshots every VIDEO_SNAP_EVERY frames
--                               (default 1800; 0 = off) for renderer validation
--   $MUG_OUT/meta.txt           run parameters
--
-- Environment (all optional):
--   VIDEO_BOT        0 = no input (attract mode or .inp playback), 1 or 2 = bot players
--   VIDEO_SEED       bot seed (default 1)
--   VIDEO_SNAP_EVERY snapshot period in frames (default 1800, 0 = none)
--   VIDEO_SNAP_AT    comma separated extra frame numbers to snapshot
--   VIDEO_RAM_EVERY  work-RAM dump period in frames (default 60)
--
-- Nothing ROM-derived is written outside $MUG_OUT (which must be under build/).

local out = os.getenv("MUG_OUT")
local frames = tonumber(os.getenv("MUG_FRAMES")) or 0
local botn = tonumber(os.getenv("VIDEO_BOT") or "0") or 0
local seed = tonumber(os.getenv("VIDEO_SEED") or "1") or 1
local snap_every = tonumber(os.getenv("VIDEO_SNAP_EVERY") or "1800") or 1800
local ram_every = tonumber(os.getenv("VIDEO_RAM_EVERY") or "60") or 60
local snap_at = {}
for n in string.gmatch(os.getenv("VIDEO_SNAP_AT") or "", "%d+") do snap_at[tonumber(n)] = true end

local bot = nil
if botn > 0 then
  bot = dofile(os.getenv("MUG_ROOT") .. "/tools/mame/lua/bot.lua")
  bot.install{ players = botn, seed = seed }
end

local cpu = manager.machine.devices[":maincpu"]
local sp = cpu.spaces["program"]
local scr = manager.machine.screens[":screen"]

os.execute("mkdir -p '" .. out .. "/snap'")
local stream = assert(io.popen("gzip -1 > '" .. out .. "/capture.vfr.gz'", "w"))
local swlog = assert(io.open(out .. "/scroll_writes.txt", "w"))
local meta = assert(io.open(out .. "/meta.txt", "w"))
meta:write(string.format("frames=%d bot=%d seed=%d snap_every=%d ram_every=%d\n", frames, botn, seed, snap_every, ram_every))
meta:close()

-- per-frame counters: [1]=vram0 [2]=vram1 [3]=palette [4]=scroll [5]=sprite
local cnt = {0, 0, 0, 0, 0}
local vfirst = {-1, -1, -1, -1, -1}
local vlast = {-1, -1, -1, -1, -1}

-- The Lua screen object has no vpos(); derive the beam line from emulated
-- time since the last frame_done (which runs at vblank start = line 248).
local mach = manager.machine
local line_time = 1.0 / 60.0 / 256.0
local t_vbl = 0.0
local function vpos()
  local l = math.floor((mach.time:as_double() - t_vbl) / line_time)
  return (248 + l) % 256
end

local function hit(i)
  local v = vpos()
  cnt[i] = cnt[i] + 1
  if vfirst[i] < 0 then vfirst[i] = v end
  vlast[i] = v
end

-- MAME's reg_w: write to offset 0 sets tilemap1 scrollx = regs[2]+7,
-- offset 1 -> tilemap1 scrolly = regs[3]+4, offset 2 -> tilemap0 scrollx = regs[0]+3,
-- offset 3 -> tilemap0 scrolly = regs[1]+4 (regs[] after the write).
local regs = {0, 0, 0, 0}
local eff = {0, 0, 0, 0}   -- t0x, t0y, t1x, t1y as applied by MAME

-- taps and subscriptions must stay reachable (globals) or the GC removes them
video_taps = {}
local taps = video_taps
taps[#taps + 1] = sp:install_write_tap(0x080000, 0x080fff, "vid_vram0", function(o, d, m) hit(1) end)
taps[#taps + 1] = sp:install_write_tap(0x082000, 0x082fff, "vid_vram1", function(o, d, m) hit(2) end)
taps[#taps + 1] = sp:install_write_tap(0x100000, 0x1005ff, "vid_pal", function(o, d, m) hit(3) end)
taps[#taps + 1] = sp:install_write_tap(0x200000, 0x203fff, "vid_spr", function(o, d, m) hit(5) end)
taps[#taps + 1] = sp:install_write_tap(0x0c0000, 0x0c0007, "vid_scroll", function(o, d, m)
  hit(4)
  local r = ((o - 0x0c0000) >> 1) + 1
  -- word writes only are expected; merge with mask for safety
  regs[r] = (regs[r] & ~m) | (d & m)
  if r == 1 then eff[3] = (regs[3] + 7) & 0xffff
  elseif r == 2 then eff[4] = (regs[4] + 4) & 0xffff
  elseif r == 3 then eff[1] = (regs[1] + 3) & 0xffff
  elseif r == 4 then eff[2] = (regs[2] + 4) & 0xffff end
  swlog:write(string.format("%d %d %04x %d\n", scr:frame_number(), r - 1, d & m, vpos()))
end)

local done = false
local function finish()
  if done then return end
  done = true
  stream:close()
  swlog:close()
end
video_stop_sub = emu.add_machine_stop_notifier(finish)  -- .inp playback with -exit_after_playback

emu.register_frame_done(function()
  if done then return end
  local f = scr:frame_number()
  if bot then bot.tick(f) end
  local has_ram = (ram_every > 0 and f % ram_every == 0) and 1 or 0
  local hdr = string.pack(">c4I4I4I4I4I4I4hhhhhhhhhhHHHHHHHHB",
    "VFR1", f, cnt[1], cnt[2], cnt[3], cnt[4], cnt[5],
    vfirst[1], vlast[1], vfirst[2], vlast[2], vfirst[3], vlast[3], vfirst[4], vlast[4], vfirst[5], vlast[5],
    regs[1], regs[2], regs[3], regs[4], eff[1], eff[2], eff[3], eff[4], has_ram)
  stream:write(hdr,
    sp:read_range(0x080000, 0x080fff, 8),
    sp:read_range(0x082000, 0x082fff, 8),
    sp:read_range(0x100000, 0x1005ff, 8),
    sp:read_range(0x200000, 0x203fff, 8))
  if has_ram == 1 then stream:write(sp:read_range(0x1c0000, 0x1cffff, 8)) end
  for i = 1, 5 do cnt[i] = 0; vfirst[i] = -1; vlast[i] = -1 end
  t_vbl = mach.time:as_double()
  if (snap_every > 0 and f % snap_every == 0) or snap_at[f] then
    scr:snapshot(string.format("%s/snap/f%07d.png", out, f))
  end
  if frames > 0 and f >= frames then
    finish()
    manager.machine:exit()
  end
end)
