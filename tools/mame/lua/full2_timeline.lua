-- full2_timeline.lua - scene/stage timeline of an .inp playback (full2 analysis).
--
-- Logs one row whenever the game state changes:
--   d6, d5   scene code and phase of main(), read from the CPU registers at the
--            moment the main loop arms its vblank flag (write of 1 to $1C17AC,
--            PC in the main loop at $001A02), i.e. once per logic tick
--   pl       $1C01A9 bitmask of players in the game (0 = attract/title/select)
--   sc       $1C0171 scene index of the current game (0 street, 1/2 bonus, 3 factory, ...)
--   ar       $1C0173 area / tileset index
--   b175, b199  $1C0175 / $1C0199 (other state bytes used by the stage logs)
--   w        values of the words listed in FULL2_WATCH (hex addresses, default 1c01a4 =
--            credit counter; Free Play sets it to 99 and every start/continue takes one)
-- plus start-button and P2-input edges (IN0/IN1 read through the ioport API).
--
-- Outputs ($MUG_OUT):
--   timeline.csv  frame,d6,d5,pl,sc,ar,b175,b199,w,event   (w = watched words, '/'-separated)
--   inputs.csv    frame,port,event   (start presses, first/last P2 activity per 600 frames)
--   snap/sNNNNNN.png  a snapshot 30 frames after every d6/d5/pl/sc change (rate limited),
--                 and every FULL2_SNAP_EVERY frames (default 1200)
--   last.txt      last frame seen
-- Run (playback; MAME exits when the input ends):
--   tools/.venv/bin/python tools/mame/run.py --lua tools/mame/lua/full2_timeline.lua \
--     --frames 0 --seconds 3600 --playback rec/inp/full2.inp --cfg-from rec/cfg \
--     --out build/full2/timeline -- -exit_after_playback

local out = os.getenv("MUG_OUT")
local frames = tonumber(os.getenv("MUG_FRAMES") or "0") or 0
local snap_every = tonumber(os.getenv("FULL2_SNAP_EVERY") or "1200") or 1200
local watch = {}
for w in string.gmatch(os.getenv("FULL2_WATCH") or "1c01a4", "[^,]+") do watch[#watch + 1] = tonumber(w, 16) end
local machine = manager.machine
local cpu = machine.devices[":maincpu"]
local sp = cpu.spaces["program"]
local scr = machine.screens[":screen"]
local in0 = machine.ioport.ports[":IN0"]
local in1 = machine.ioport.ports[":IN1"]
os.execute('mkdir -p "' .. out .. '/snap"')

local d6, d5 = -1, -1
local h_flag = sp:install_write_tap(0x1c17ac, 0x1c17ad, "full2_flag", function(off, data, mask)
  if data ~= 1 then return end
  local pc = cpu.state["PC"].value
  if pc < 0x19f0 or pc > 0x1a10 then return end   -- IRQ timer decrements also write here
  d6 = cpu.state["D6"].value & 0xffff
  d5 = cpu.state["D5"].value & 0xffff
end)
FULL2_TAPS = { h_flag }   -- keep the handle reachable (GC would remove the tap)

local tf = io.open(out .. "/timeline.csv", "w")
tf:write("frame,d6,d5,pl,sc,ar,b175,b199,w,event\n")
local inf = io.open(out .. "/inputs.csv", "w")
inf:write("frame,port,event\n")

local last = ""
local lastkey = ""
local snap_pending = -1
local last_snap = -1000
local prev0, prev1 = 0xffff, 0xffff
local p2_active_win = false
local finished = false

local function finish(f)
  if finished then return end
  finished = true
  tf:write(string.format("%d,%d,%d,,,,,,,end\n", f, d6, d5))
  tf:close(); inf:close()
  local lf = io.open(out .. "/last.txt", "w"); lf:write(f .. "\n"); lf:close()
end
FULL2_STOP = emu.add_machine_stop_notifier(function() finish(scr:frame_number()) end)

emu.register_frame_done(function()
  if finished then return end
  local f = scr:frame_number()
  local pl = sp:read_u8(0x1c01a9)
  local sc = sp:read_u8(0x1c0171)
  local ar = sp:read_u8(0x1c0173)
  local b175 = sp:read_u8(0x1c0175)
  local b199 = sp:read_u8(0x1c0199)
  local wv = {}
  for i, a in ipairs(watch) do wv[i] = string.format("%d", sp:read_u16(a)) end
  local row = string.format("%d,%d,%d,%d,%d,%d,%d,%s", d6, d5, pl, sc, ar, b175, b199, table.concat(wv, "/"))
  if row ~= last then
    tf:write(string.format("%d,%s,\n", f, row)); tf:flush()
    last = row
    local key = string.format("%d,%d,%d,%d", d6, d5, pl, sc)
    if key ~= lastkey then
      lastkey = key
      if f - last_snap > 120 then snap_pending = f + 30 end
    end
  end
  -- inputs (active low): start buttons are bit 7 of IN0 (P1) and IN1 (P2)
  local v0 = in0:read() & 0xffff
  local v1 = in1:read() & 0xffff
  if (prev0 & 0x80) ~= 0 and (v0 & 0x80) == 0 then inf:write(string.format("%d,P1,start\n", f)) end
  if (prev1 & 0x80) ~= 0 and (v1 & 0x80) == 0 then inf:write(string.format("%d,P2,start\n", f)) end
  if (v1 & 0x7f) ~= 0x7f then p2_active_win = true end
  if f % 600 == 0 then
    if p2_active_win then inf:write(string.format("%d,P2,active_in_last_600\n", f)) end
    p2_active_win = false
  end
  prev0, prev1 = v0, v1
  if f == snap_pending or (snap_every > 0 and f % snap_every == 0) then
    scr:snapshot(string.format("%s/snap/s%06d.png", out, f))
    if f == snap_pending then last_snap = f end
  end
  if frames > 0 and f >= frames then
    finish(f)
    machine:exit()
  end
end)
