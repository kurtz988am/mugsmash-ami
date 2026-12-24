-- cpu_pollscan.lua - find busy-wait / polling loops empirically.
-- Counts, per (PC, address), the main-CPU reads of every location the vblank
-- IRQ handler modifies (timers $1C17AE-$1C17CB, flags $1C019E/$1C01B6, coin
-- state, credits) and of the input ports. A PC that reads the same location
-- thousands of times per frame is a polling loop. Output: $MUG_OUT/pollscan.txt
-- Env: CPU_BOT=0|1|2, CPU_SEED=n (same as cpu_frames.lua)
local out, frames, root = os.getenv("MUG_OUT"), tonumber(os.getenv("MUG_FRAMES")), os.getenv("MUG_ROOT")
local nbot = tonumber(os.getenv("CPU_BOT") or "0")
local bot = nil
if nbot > 0 then bot = dofile(root .. "/tools/mame/lua/bot.lua"); bot.install{ players = nbot, seed = tonumber(os.getenv("CPU_SEED") or "1") } end
local cpu = manager.machine.devices[":maincpu"]
local space = cpu.spaces["program"]
local scr = manager.machine.screens[":screen"]
local cnt = {}
-- numeric key: pc<<25 | addr<<1 | nonzero  (cheap: this runs for every poll)
local function cb(off, data, mask)
  local k = (cpu.state["PC"].value << 25) | ((off & 0xffffff) << 1) | (data ~= 0 and 1 or 0)
  cnt[k] = (cnt[k] or 0) + 1
end
local function mk() return cb end
CPU_POLL_TAPS = {
  -- $1C17AC itself is the known main-loop wait ($1A08) and is left out for speed
  space:install_read_tap(0x1c17ae, 0x1c17cb, "cpu_p1", mk()),
  space:install_read_tap(0x1c019e, 0x1c019f, "cpu_p2", mk()),
  space:install_read_tap(0x1c01b6, 0x1c01b7, "cpu_p3", mk()),
  space:install_read_tap(0x1c01a4, 0x1c01a5, "cpu_p4", mk()),
  space:install_read_tap(0x1c176c, 0x1c1771, "cpu_p5", mk()),
  space:install_read_tap(0x180000, 0x180007, "cpu_p6", mk()),
}
emu.register_frame_done(function()
  local f = scr:frame_number()
  if bot then bot.tick(f) end
  if f >= frames then
    local keys = {}
    for k, v in pairs(cnt) do keys[#keys + 1] = k end
    table.sort(keys, function(a, b) return cnt[a] > cnt[b] end)
    local fh = io.open(out .. "/pollscan.txt", "w")
    fh:write(string.format("# frames=%d  columns: count pc addr data(z/nz)\n", f))
    for _, k in ipairs(keys) do
      fh:write(string.format("%10d %06x %06x %s\n", cnt[k], k >> 25, (k >> 1) & 0xffffff, (k & 1) == 1 and "nz" or "z"))
    end
    fh:close()
    manager.machine:exit()
  end
end)
