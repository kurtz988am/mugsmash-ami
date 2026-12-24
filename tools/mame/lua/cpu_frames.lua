-- cpu_frames.lua - per-frame / per-tick 68000 CPU budget of Mug Smashers.
--
-- Method (no debugger needed, ~cycle exact):
--   MAME's scheduler returns the executing CPU's *local* time from inside a
--   memory tap, so manager.machine.time * 12e6 is the maincpu cycle counter at
--   the moment of the access. Four cheap taps mark the state changes of the CPU:
--     * read  $000078      level-6 autovector fetch      -> IRQ entry (frame boundary)
--     * write $140004      last write of the IRQ handler -> IRQ exit (+20 cyc RTE)
--     * write $1C17AC := 1 main loop arms its vblank flag -> main loop idle
--     * read  $1C17AE-$1C17BF, $1C01B6 from one of the secondary busy-wait
--       loops (PC list below)                             -> scripted idle
--   Every cycle is attributed to exactly one state: BUSY (main thread work),
--   IRQ (vblank handler), IDLE_MAIN (main vblank wait at $1A08),
--   IDLE_SEC (other "wait N vblanks" loops, used by transitions/intros).
--
-- Outputs ($MUG_OUT):
--   frames.csv : one row per vblank interval [IRQ(f), IRQ(f+1))
--   ticks.csv  : one row per main-loop iteration (logic tick)
--   worst.txt, worst_<frame>.png : the 5 most expensive ticks (>=60 frames apart)
--   worstplay_<frame>.png : same, restricted to live play (>=4 sprites, no scripted wait)
--   meta.txt   : scenario description
--
-- Environment (all optional):
--   CPU_BOT=0|1|2   0 = no input (attract mode / .inp playback), 1/2 = bot players
--   CPU_SEED=n      bot seed
--   CPU_SNAP=0      disable snapshots
--   CPU_TOPN=5      number of worst ticks to snapshot
--   CPU_SNAP_EVERY=n also snapshot every n-th frame (periodic_<frame>.png)
--   CPU_SNAP_AT=a,b  also snapshot these MAME frames (at_<frame>.png)
--   CPU_TRACE_AT=f, CPU_TRACE_FRAMES=n, CPU_TRACE_FILE=path (needs run.py --debug):
--                   full maincpu instruction trace (noloop) of frames f..f+n, each
--                   line prefixed with the debugger's totalcycles; path may be a
--                   FIFO read by tools/analysis/cpu_trace.py
--
-- Run (exact commands in docs/analysis/cpu-budget.md, section 10):
--   CPU_SNAP_EVERY=300 tools/.venv/bin/python tools/mame/run.py --lua tools/mame/lua/cpu_frames.lua \
--     --frames 34600 --playback rec/inp/full1.inp --cfg-from rec/cfg --out build/cpu/runs/inp_full1 \
--     -- -exit_after_playback
--   CPU_BOT=2 CPU_SEED=1 tools/.venv/bin/python tools/mame/run.py --lua tools/mame/lua/cpu_frames.lua \
--     --frames 36000 --out build/cpu/runs/bot2p_s1

local out    = os.getenv("MUG_OUT")
local frames = tonumber(os.getenv("MUG_FRAMES") or "0")
local root   = os.getenv("MUG_ROOT")
local nbot   = tonumber(os.getenv("CPU_BOT") or "0")
local seed   = tonumber(os.getenv("CPU_SEED") or "1")
local dosnap = (os.getenv("CPU_SNAP") or "1") ~= "0"
local topn   = tonumber(os.getenv("CPU_TOPN") or "5")
local tr_at  = tonumber(os.getenv("CPU_TRACE_AT") or "-1")
local tr_n   = tonumber(os.getenv("CPU_TRACE_FRAMES") or "60")
local tr_file = os.getenv("CPU_TRACE_FILE")
local debug  = os.getenv("MUG_DEBUG") == "1"
local snap_every = tonumber(os.getenv("CPU_SNAP_EVERY") or "0")
local snap_at = {}   -- CPU_SNAP_AT="f1,f2,..." : snapshot these MAME frames (at_<frame>.png)
for v in string.gmatch(os.getenv("CPU_SNAP_AT") or "", "%d+") do snap_at[tonumber(v)] = true end

local machine = manager.machine
local cpu   = machine.devices[":maincpu"]
local space = cpu.spaces["program"]
local scr   = machine.screens[":screen"]
local CLK   = 12000000.0

local bot = nil
if nbot > 0 then
  bot = dofile(root .. "/tools/mame/lua/bot.lua")
  bot.install{ players = nbot, seed = seed }
end

local function now() return machine.time:as_double() * CLK end

-- secondary busy-wait loops: "tst.w timer(a5) / bne.b self" (found by a scan
-- of the disassembly for self-branching tst/bne pairs, then confirmed by
-- tools/mame/lua/cpu_pollscan.lua which counts reads per PC of everything the
-- IRQ handler modifies). In a read tap MAME reports PC =
-- the extension word (tst+2) for these, so tst, tst+2 and tst+4 are accepted.
local WAIT_TST = {
  0x1002, 0x30b6, 0x3140, 0x3168, 0x3254, 0x3296, 0x3386, 0x3420, 0x3452,
  0x34ce, 0x350e, 0x352c, 0x3838, 0x38d8, 0x3b0e, 0x3f90, 0x5a8c,
  0x1b1c0, 0x1b45a, 0x1b574, 0x1b5ac, 0x1b7e4, 0x1d6be, 0x1d9cc, 0x1df18,
  -- not a tight loop: stage-entry walk-in loop $1B612-$1B65C polls $17B2 at
  -- $1B618 and runs one logic step whenever it reaches 0 (found by cpu_pollscan.lua)
  0x1b618,
  -- same pattern for the stage 2 walk-in ($1B23A polls $17B2, step code at $1B242..)
  0x1b23a,
  -- two-timer wait of the POWER bonus scene: loops while $17B0 and $17B2 are both
  -- non-zero ($1D73C / $1D752) (both found by short instruction traces of frames
  -- the tap method had reported as 100% busy)
  0x1d73c, 0x1d752,
}
local WAITPC = {}
for _, a in ipairs(WAIT_TST) do WAITPC[a] = true; WAITPC[a + 2] = true; WAITPC[a + 4] = true end

local RAM = 0x1c0000
local function rd16(a) return space:read_u16(a) end
local function rd32(a) return space:read_u32(a) end

-- ---------------------------------------------------------------- state ---
local BUSY, IRQ, IDLE_MAIN, IDLE_SEC = 1, 2, 3, 4
local state, saved = BUSY, BUSY
local tlast = nil          -- time of last state change (cycles)
local acc = {0, 0, 0, 0}   -- per-frame accumulators by state
local tick = {0, 0, 0, 0}  -- per-tick accumulators by state
local frame_t0 = nil       -- IRQ entry time of current frame
local frame_mame = 0       -- MAME frame number at IRQ entry
local frame_idx = -1
local frame_done_at = -1   -- cycles from IRQ to first main-loop completion
local frame_ndone = 0
local frame_irq_len = 0
local tick_idx, tick_f0, tick_nirq = 0, 0, 0
local secpolls = 0

local ff = io.open(out .. "/frames.csv", "w")
ff:write("frame,mame_frame,t0,period,busy,irq,idle_main,idle_sec,irq_len,done_at,ndone,lag,nspr,secpolls,d6,scroll_fg,scroll_bg\n")
last_d6 = -1
local scroll = {0, 0, 0, 0}
local tf = io.open(out .. "/ticks.csv", "w")
tf:write("tick,start_frame,end_frame,work,irq,idle_sec,nirq,nspr,d6,d5\n")

local function charge(t)
  if tlast then
    local d = t - tlast
    acc[state] = acc[state] + d
    tick[state] = tick[state] + d
  end
  tlast = t
end

local function setstate(s, t) charge(t); state = s end

-- sprite list length built by the main loop (5 bytes per sprite, $C7A(a5) .. ptr at $168(a5))
local function nsprites()
  local p = rd32(RAM + 0x168)
  local n = (p - (RAM + 0xc7a)) // 5
  if n < 0 or n > 1024 then n = -1 end
  return n
end

-- worst ticks (by work + mean IRQ of that tick), kept >= 60 frames apart.
-- Only ticks without a scripted wait inside are ranked. Two lists: "worst"
-- (includes one-off scene loads, boot) and "worstplay" (>= 4 sprites in the
-- sprite list, i.e. live gameplay or attract demo).
local function tracker(prefix)
  return { prefix = prefix, list = {} }
end
local trackers = { tracker("worst"), tracker("worstplay") }
local snap_queue = {}
local function consider(tr, cost, f0, f1)
  if not dosnap or topn <= 0 then return end
  local worst = tr.list
  for i, w in ipairs(worst) do
    if math.abs(w.f - f0) < 60 then
      if cost > w.cost then
        if w.file then os.remove(w.file) end
        table.remove(worst, i)
        break
      else
        return
      end
    end
  end
  if #worst >= topn then
    local mi = 1
    for i, w in ipairs(worst) do if w.cost < worst[mi].cost then mi = i end end
    if cost <= worst[mi].cost then return end
    if worst[mi].file then os.remove(worst[mi].file) end
    table.remove(worst, mi)
  end
  local e = { cost = cost, f = f0, f1 = f1, file = nil, prefix = tr.prefix }
  table.insert(worst, e)
  table.insert(snap_queue, e)
end
local function consider_worst(cost, f0, f1, nspr, idle_sec)
  -- ticks containing a scripted wait are cut-scenes/intros whose "work" spans
  -- many frames; they are judged per frame (frames.csv), not ranked here
  if idle_sec > 0 then return end
  consider(trackers[1], cost, f0, f1)
  if nspr >= 4 then consider(trackers[2], cost, f0, f1) end
end

local function end_tick(t)
  -- called when the main loop arms the vblank flag: one logic tick finished
  local nspr = nsprites()
  -- the flag write is at $1A02 in the main loop: d6/d5 hold the game state there
  local d6 = cpu.state["D6"].value & 0xffff
  local d5 = cpu.state["D5"].value & 0xffff
  last_d6 = d6
  tf:write(string.format("%d,%d,%d,%.0f,%.0f,%.0f,%d,%d,%d,%d\n", tick_idx, tick_f0, frame_idx,
    tick[BUSY], tick[IRQ], tick[IDLE_SEC], tick_nirq, nspr, d6, d5))
  consider_worst(tick[BUSY] + tick[IRQ] / math.max(1, tick_nirq), tick_f0, frame_idx, nspr, tick[IDLE_SEC])
  tick = {0, 0, 0, 0}
  tick_idx = tick_idx + 1
  tick_nirq = 0
  tick_f0 = frame_idx + 1   -- next tick starts after the coming vblank
end

-- ----------------------------------------------------------------- taps ---
local h_vec = space:install_read_tap(0x78, 0x7b, "cpu_vec", function(off, data, mask)
  if off ~= 0x78 then return end
  local t = now()
  -- close the frame that ends here
  if frame_t0 then
    charge(t)
    local lag = (state == BUSY) and 1 or 0
    ff:write(string.format("%d,%d,%.0f,%.0f,%.0f,%.0f,%.0f,%.0f,%.0f,%.0f,%d,%d,%d,%d,%d,%d,%d\n",
      frame_idx, frame_mame, frame_t0, t - frame_t0,
      acc[BUSY] + acc[IRQ], acc[IRQ], acc[IDLE_MAIN], acc[IDLE_SEC],
      frame_irq_len, frame_done_at, frame_ndone, lag, nsprites(), secpolls,
      last_d6, scroll[1], scroll[3]))
  else
    tlast = t
  end
  acc = {0, 0, 0, 0}
  frame_idx = frame_idx + 1
  frame_mame = scr:frame_number()
  frame_t0 = t
  frame_done_at, frame_ndone, secpolls = -1, 0, 0
  if state == IDLE_MAIN then
    -- the wait loop exits right after this IRQ: the next tick starts now
  else
    tick_nirq = tick_nirq + 1
  end
  saved = state
  setstate(IRQ, t)
end)

local h_ack = space:install_write_tap(0x140004, 0x140005, "cpu_ack", function(off, data, mask)
  if state ~= IRQ then return end            -- reset code also writes here
  local t = now() + 20                        -- + RTE
  frame_irq_len = t - frame_t0
  charge(t)
  if saved == IDLE_MAIN then
    tick_nirq = tick_nirq + 1                 -- the IRQ that releases the tick belongs to it
    state = BUSY                              -- flag was 1 -> now 0, loop exits
  else
    state = saved
  end
end)

local h_flag = space:install_write_tap(0x1c17ac, 0x1c17ad, "cpu_flag", function(off, data, mask)
  if data ~= 1 or state ~= BUSY then return end  -- IRQ decrements also write here
  local t = now()
  if frame_ndone == 0 then frame_done_at = t - frame_t0 end
  frame_ndone = frame_ndone + 1
  setstate(IDLE_MAIN, t)
  end_tick(t)
end)

local function secpoll(off, data, mask)
  -- cheap early exits first: this runs for every iteration of a polling loop
  -- (~9000 times per frame), and reading the PC from Lua is comparatively slow
  if data ~= 0 then
    if state ~= BUSY then return end
  else
    if state ~= IDLE_SEC then return end
  end
  local pc = cpu.state["PC"].value
  if not WAITPC[pc] then return end
  secpolls = secpolls + 1      -- counts BUSY<->IDLE_SEC transitions
  local t = now()
  if data ~= 0 then setstate(IDLE_SEC, t) else setstate(BUSY, t) end
end
local h_sec1 = space:install_read_tap(0x1c17ae, 0x1c17bf, "cpu_sec1", secpoll)
local h_sec2 = space:install_read_tap(0x1c01b6, 0x1c01b7, "cpu_sec2", secpoll)
-- scroll registers (write-only on the arcade board): fg x = $0C0000, bg x = $0C0004
local h_scr = space:install_write_tap(0x0c0000, 0x0c0007, "cpu_scroll", function(off, data, mask)
  scroll[((off - 0x0c0000) >> 1) + 1] = data
end)
-- Tap handles MUST stay reachable: if the GC collects them the taps are removed
-- (and MAME can crash when that happens inside a dispatch). Keep them global.
CPU_FRAMES_TAPS = { h_vec, h_ack, h_flag, h_sec1, h_sec2, h_scr }

-- ---------------------------------------------------------------- frame ---
local mf = io.open(out .. "/meta.txt", "w")
mf:write(string.format("bot=%d seed=%d frames=%d snap=%s\n", nbot, seed, frames, tostring(dosnap)))
mf:close()

local finished = false
local function finish()
  if finished then return end
  finished = true
  ff:close(); tf:close()
  local wf = io.open(out .. "/worst.txt", "w")
  wf:write("# list start_frame end_frame cost_cycles(work+mean irq) snapshot\n")
  for _, tr in ipairs(trackers) do
    table.sort(tr.list, function(a, b) return a.cost > b.cost end)
    for _, w in ipairs(tr.list) do
      wf:write(string.format("%s %d %d %.0f %s\n", tr.prefix, w.f, w.f1, w.cost, w.file or ""))
    end
  end
  wf:close()
end
-- .inp playback ends with MAME exiting (-exit_after_playback): flush everything then
CPU_FRAMES_STOP = emu.add_machine_stop_notifier(finish)

emu.register_frame_done(function()
  if finished then return end
  local f = scr:frame_number()
  if bot then bot.tick(f) end
  for _, e in ipairs(snap_queue) do
    e.file = string.format("%s/%s_%06d.png", out, e.prefix, e.f)
    scr:snapshot(e.file)
  end
  snap_queue = {}
  if snap_at[f] then scr:snapshot(string.format("%s/at_%06d.png", out, f)) end
  if snap_every > 0 and f % snap_every == 0 then
    scr:snapshot(string.format("%s/periodic_%06d.png", out, f))
  end
  if debug and tr_file and tr_at >= 0 then
    if f == tr_at then
      machine.debugger:command(string.format('trace %s,maincpu,noloop,{tracelog "%%d ",totalcycles}', tr_file))
      machine.debugger:command("go")
    elseif f == tr_at + tr_n then
      machine.debugger:command("trace off,maincpu")
    end
  end
  if frames > 0 and f >= frames then
    if debug and tr_file and tr_at >= 0 and f < tr_at + tr_n then machine.debugger:command("trace off,maincpu") end
    finish()
    machine:exit()
  end
end)
