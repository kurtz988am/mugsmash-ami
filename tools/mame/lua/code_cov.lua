-- code_cov.lua - code coverage and memory-access classification for the
-- Mug Smashers 68000 main CPU (Phase 0 / code-map analysis).
--
-- Normally launched by tools/analysis/code_cov_run.py, which creates the
-- trace FIFO and the aggregator.  Can also be run directly through
-- tools/mame/run.py.  Environment (besides MUG_OUT/MUG_FRAMES/MUG_DEBUG/MUG_ROOT):
--   CODE_PLAYERS   0 = no bot (attract mode, or .inp playback), 1 or 2 = bot players
--   CODE_SEED      bot seed (default 1)
--   CODE_TRACE     file/FIFO path for a MAME instruction trace (needs run.py --debug).
--                  A line "@F <frame>" is logged into the trace after every frame.
--   CODE_TRACE_FROM  start the trace only at this frame (default 0 = from reset)
--   CODE_TAPS      comma list of tap groups (default "io,romw,unmapped"):
--                    io       videoram/scroll/palette/regs2/inputs/spriteram, read+write
--                    romw     writes into $000000-$07FFFF (ROM; harmless on the
--                             arcade, but would corrupt a RAM copy of the ROM)
--                    unmapped reads/writes of every unmapped address range
--                    romr     data reads from ROM (opcode fetches filtered; the fetched
--                             words are kept as a coverage bitmap -> fetch.tsv)
--                    ram      work RAM $1C0000-$1CFFFF read+write (+ stack depth)
--   CODE_SNAP      save a PNG snapshot every N frames (0 = off)
--   CODE_WATCH     comma list of hex word addresses logged every frame to watch.tsv
--   CODE_REGS      comma list of CPU state names (e.g. D5,D6) logged every frame to watch.tsv
--   CODE_LOGW      comma list of hex addresses: every write is logged to events.tsv
--                  (frame, pc, address, data, mask) - e.g. 140002 for the sound latch
--   CODE_SERVICE   "1" = set the Service Mode DIP (SW1-1) on from power-on
--   CODE_SERVICE_AT  frame number at which to flip Service Mode on (runtime toggle test)
--
-- A run can be ended early, with all outputs written, by creating the file
-- $MUG_OUT/STOP (checked every 60 frames).  MAME ignores SIGTERM/SIGINT when
-- running headless with the debugger core, so this is the only clean stop.
--
-- Outputs (MUG_OUT): taps.tsv, romdata.tsv, fetch.tsv, ramuse.tsv, watch.tsv, events.tsv,
-- summary.txt, snap_<frame>.png.  Nothing is written outside MUG_OUT.

local out = os.getenv("MUG_OUT")
local frames = tonumber(os.getenv("MUG_FRAMES") or "0") or 0
local players = tonumber(os.getenv("CODE_PLAYERS") or "0") or 0
local seed = tonumber(os.getenv("CODE_SEED") or "1") or 1
local tracepath = os.getenv("CODE_TRACE")
local trace_from = tonumber(os.getenv("CODE_TRACE_FROM") or "0") or 0
local tracing = false
local tapspec = os.getenv("CODE_TAPS") or "io,romw,unmapped"
local snapevery = tonumber(os.getenv("CODE_SNAP") or "0") or 0
local service = os.getenv("CODE_SERVICE") == "1"
local service_at = tonumber(os.getenv("CODE_SERVICE_AT") or "-1") or -1

local cpu = manager.machine.devices[":maincpu"]
local sp = cpu.spaces["program"]
local screen = manager.machine.screens[":screen"]
local st_curpc = cpu.state["CURPC"]
local st_sp = cpu.state["SP"]

local groups = {}
for g in string.gmatch(tapspec, "[^,]+") do groups[g] = true end

local bot = nil
if players > 0 then
  bot = dofile(os.getenv("MUG_ROOT") .. "/tools/mame/lua/bot.lua")
  bot.install{ players = players, seed = seed }
end

local function set_service(on)
  local p = manager.machine.ioport.ports[":IN1"]
  for name, fld in pairs(p.fields) do
    if fld.mask == 0x0100 then fld.user_value = on and 0 or 0x0100 end
  end
end
if service then set_service(true) end

-- ---------------------------------------------------------------- taps
-- agg[key] = {count, minaddr, maxaddr, maskor}; key = curpc*128 + region*2 + rw
local agg = {}
local regnames = {}
-- global on purpose: tap handles that become unreachable are garbage-collected
-- and the taps silently disappear
CODE_COV_HANDLES = {}
local handles = CODE_COV_HANDLES
local nreg = 0

-- make_recorder() returns a per-tap recorder with a one-entry cache (most
-- accesses come in runs from the same instruction).
local function make_recorder()
  local lk, le = -1, nil
  return function(k, o, m)
    if k ~= lk then
      le = agg[k]
      if le == nil then le = {0, o, o, 0}; agg[k] = le end
      lk = k
    end
    le[1] = le[1] + 1
    if o < le[2] then le[2] = o elseif o > le[3] then le[3] = o end
    le[4] = le[4] | m
  end
end

local function tap(name, a, b, want_r, want_w)
  nreg = nreg + 1
  local rid = nreg
  regnames[rid] = name
  if want_r then
    local rec, base = make_recorder(), rid * 2
    handles[#handles + 1] = sp:install_read_tap(a, b, "code_r_" .. name, function(o, d, m)
      rec(st_curpc.value * 128 + base, o, m)
    end)
  end
  if want_w then
    local rec, base = make_recorder(), rid * 2 + 1
    handles[#handles + 1] = sp:install_write_tap(a, b, "code_w_" .. name, function(o, d, m)
      rec(st_curpc.value * 128 + base, o, m)
    end)
  end
end

if groups.io then
  tap("vram0", 0x080000, 0x080fff, true, true)
  tap("vram1", 0x082000, 0x082fff, true, true)
  tap("scroll", 0x0c0000, 0x0c0007, true, true)
  tap("palette", 0x100000, 0x1005ff, true, true)
  tap("regs2", 0x140000, 0x140007, true, true)
  tap("inputs", 0x180000, 0x180007, true, true)
  tap("sprram", 0x200000, 0x203fff, true, true)
end
if groups.romw then tap("rom", 0x000000, 0x07ffff, false, true) end
if groups.unmapped then
  tap("unm_081000", 0x081000, 0x081fff, true, true)
  tap("unm_083000", 0x083000, 0x0bffff, true, true)
  tap("unm_0c0008", 0x0c0008, 0x0fffff, true, true)
  tap("unm_100600", 0x100600, 0x13ffff, true, true)
  tap("unm_140008", 0x140008, 0x17ffff, true, true)
  tap("unm_180008", 0x180008, 0x1bffff, true, true)
  tap("unm_1d0000", 0x1d0000, 0x1fffff, true, true)
  tap("unm_204000", 0x204000, 0xffffff, true, true)
end

-- ROM data reads: opcode fetches/prefetches lie in [curpc, curpc+16); the
-- remaining fetch noise (branch-target prefetch) is removed offline using the
-- executed-PC set.  romdata[word offset] = {count, first curpc}
local romcnt, rompc, fetched = {}, {}, {}
if groups.romr then
  for i = 1, 0x40000 do romcnt[i] = 0; fetched[i] = 0 end
  nreg = nreg + 1
  local rid = nreg
  regnames[rid] = "romdata"
  local rec, base = make_recorder(), rid * 2
  -- CODE_ROMR_LO (hex) restricts the tap to [lo, $07FFFF], e.g. 1e000 = data
  -- region only: no opcode fetches go through Lua, so the run is several times
  -- faster, but fetch.tsv then covers nothing below lo.
  local romr_lo = tonumber(os.getenv("CODE_ROMR_LO") or "0", 16) or 0
  handles[#handles + 1] = sp:install_read_tap(romr_lo, 0x07ffff, "code_r_romdata", function(o, d, m)
    local pc = st_curpc.value
    if o >= pc and o < pc + 16 then fetched[(o >> 1) + 1] = 1; return end
    local i = (o >> 1) + 1
    local c = romcnt[i]
    if c == 0 then rompc[i] = pc end
    romcnt[i] = c + 1
    rec(pc * 128 + base, o, m)
  end)
end

-- Work RAM: per-site classification, per-word usage map and deepest stack.
local ramuse = {}
local minsp = 0xffffffff
if groups.ram then
  for i = 1, 0x8000 do ramuse[i] = 0 end
  nreg = nreg + 1
  local rid = nreg
  regnames[rid] = "workram"
  local recr, recw = make_recorder(), make_recorder()
  handles[#handles + 1] = sp:install_read_tap(0x1c0000, 0x1cffff, "code_r_ram", function(o, d, m)
    recr(st_curpc.value * 128 + rid * 2, o, m)
    local i = ((o - 0x1c0000) >> 1) + 1
    ramuse[i] = ramuse[i] | 1
  end)
  handles[#handles + 1] = sp:install_write_tap(0x1c0000, 0x1cffff, "code_w_ram", function(o, d, m)
    recw(st_curpc.value * 128 + rid * 2 + 1, o, m)
    local i = ((o - 0x1c0000) >> 1) + 1
    ramuse[i] = ramuse[i] | 2
    local s = st_sp.value
    if s < minsp then minsp = s end
  end)
end

-- ---------------------------------------------------------------- watch
local watch = {}
for w in string.gmatch(os.getenv("CODE_WATCH") or "", "[^,]+") do watch[#watch + 1] = tonumber(w, 16) end
local wregs = {}
for r in string.gmatch(os.getenv("CODE_REGS") or "", "[^,]+") do wregs[#wregs + 1] = r end
local watchf = nil
if #watch > 0 or #wregs > 0 then
  watchf = io.open(out .. "/watch.tsv", "w")
  local hdr = {"frame"}
  for _, a in ipairs(watch) do hdr[#hdr + 1] = string.format("%06x", a) end
  for _, r in ipairs(wregs) do hdr[#hdr + 1] = r end
  watchf:write(table.concat(hdr, "\t") .. "\n")
end
local curframe = 0
local eventsf = nil
for w in string.gmatch(os.getenv("CODE_LOGW") or "", "[^,]+") do
  local a = tonumber(w, 16)
  if eventsf == nil then
    eventsf = io.open(out .. "/events.tsv", "w")
    eventsf:write("frame\tpc\taddr\tdata\tmask\n")
  end
  handles[#handles + 1] = sp:install_write_tap(a, a + 1, "code_logw_" .. w, function(o, d, m)
    eventsf:write(string.format("%d\t%06x\t%06x\t%04x\t%04x\n", curframe, st_curpc.value, o, d, m))
  end)
end

-- ---------------------------------------------------------------- trace
local dbg = os.getenv("MUG_DEBUG") == "1"
if tracepath and tracepath ~= "" then
  if not dbg then
    print("code_cov: CODE_TRACE needs run.py --debug; trace disabled")
    tracepath = nil
  elseif trace_from <= 0 then
    manager.machine.debugger:command("trace " .. tracepath .. ",maincpu")
    tracing = true
  end
end
if dbg then manager.machine.debugger:command("go") end

-- ---------------------------------------------------------------- output
local done = false
local lastframe = 0
local function dump()
  if done then return end
  done = true
  if tracepath and tracing then manager.machine.debugger:command("trace off,maincpu") end
  local f = io.open(out .. "/taps.tsv", "w")
  f:write("region\trw\tpc\tcount\tminaddr\tmaxaddr\tmask\n")
  local keys = {}
  for k in pairs(agg) do keys[#keys + 1] = k end
  table.sort(keys)
  for _, k in ipairs(keys) do
    local e = agg[k]
    local pc = k // 128
    local rid = (k % 128) // 2
    local rw = (k % 2 == 1) and "w" or "r"
    f:write(string.format("%s\t%s\t%06x\t%d\t%06x\t%06x\t%04x\n", regnames[rid], rw, pc, e[1], e[2], e[3], e[4]))
  end
  f:close()
  if groups.romr then
    f = io.open(out .. "/romdata.tsv", "w")
    f:write("addr\tcount\tfirstpc\n")
    for i = 1, 0x40000 do
      if romcnt[i] > 0 then f:write(string.format("%06x\t%d\t%06x\n", (i - 1) * 2, romcnt[i], rompc[i])) end
    end
    f:close()
    -- opcode-fetch coverage: ranges of ROM words fetched inside [curpc, curpc+16)
    -- (executed instructions + up to a few prefetched words after control transfers)
    f = io.open(out .. "/fetch.tsv", "w")
    f:write("start\tend\n")
    local i = 1
    while i <= 0x40000 do
      if fetched[i] == 1 then
        local j = i
        while j < 0x40000 and fetched[j + 1] == 1 do j = j + 1 end
        f:write(string.format("%06x\t%06x\n", (i - 1) * 2, j * 2))
        i = j + 1
      else
        i = i + 1
      end
    end
    f:close()
  end
  if groups.ram then
    f = io.open(out .. "/ramuse.tsv", "w")
    f:write("addr\tflags\n")
    for i = 1, 0x8000 do
      if ramuse[i] > 0 then f:write(string.format("%06x\t%d\n", 0x1c0000 + (i - 1) * 2, ramuse[i])) end
    end
    f:close()
  end
  if watchf then watchf:close() end
  if eventsf then eventsf:close() end
  f = io.open(out .. "/summary.txt", "w")
  f:write(string.format("frames\t%d\nplayers\t%d\nseed\t%d\ntaps\t%s\nminsp\t%x\nservice\t%s\nservice_at\t%d\n",
    lastframe, players, seed, tapspec, minsp, tostring(service), service_at))
  f:close()
end

CODE_COV_STOPSUB = emu.add_machine_stop_notifier(dump)

CODE_COV_FRAMESUB = emu.register_frame_done(function()
  local fr = screen:frame_number()
  lastframe = fr
  curframe = fr
  if bot then bot.tick(fr) end
  if fr == service_at then set_service(true) end
  if tracepath and not tracing and trace_from > 0 and fr >= trace_from then
    manager.machine.debugger:command("trace " .. tracepath .. ",maincpu")
    tracing = true
  end
  if tracing then manager.machine.debugger:command(string.format("tracelog \"@F %d\\n\"", fr)) end
  if watchf then
    local row = {tostring(fr)}
    for _, a in ipairs(watch) do row[#row + 1] = string.format("%04x", sp:read_u16(a)) end
    for _, r in ipairs(wregs) do row[#row + 1] = string.format("%x", cpu.state[r].value) end
    watchf:write(table.concat(row, "\t") .. "\n")
  end
  if snapevery > 0 and fr % snapevery == 0 then screen:snapshot(string.format("%s/snap_%06d.png", out, fr)) end
  local stop = false
  if fr % 60 == 0 then
    local sf = io.open(out .. "/STOP", "r")
    if sf then sf:close(); stop = true end
  end
  if stop or (frames > 0 and fr >= frames) then
    dump()
    manager.machine:exit()
  end
end)
