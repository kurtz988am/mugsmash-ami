-- gfx_capture.lua: dump video state + MAME snapshot at selected frames.
--
-- Used to validate tools/assets/ref_render.py pixel-exact against MAME, and to
-- capture palette RAM for contact sheets.  Works in attract mode, with the bot,
-- or during .inp playback (then do not set MUG_GFX_BOT).
--
-- Environment (in addition to run.py's MUG_OUT/MUG_FRAMES/MUG_ROOT):
--   MUG_GFX_FRAMES  comma list of frame numbers to dump (default: every MUG_GFX_EVERY)
--   MUG_GFX_EVERY   dump every N frames (default 600)
--   MUG_GFX_BOT     "players:seed" to drive the bot (e.g. "2:7"); empty = no input
--
-- Per dump frame F writes into $MUG_OUT:
--   fF.vram0.bin  $080000-$080FFF  (layer 0 / front)
--   fF.vram1.bin  $082000-$082FFF  (layer 1 / back)
--   fF.pal.bin    $100000-$1005FF
--   fF.spr.bin    $200000-$203FFF
--   fF.regs.json  scroll registers and the *effective* tilemap scroll values,
--                 tracked exactly like mugsmash_state::reg_w (MAME applies the
--                 scroll of tilemap 1 when regs 0/1 are written, using regs 2/3).
--   fF.png        MAME's own rendering (screen:snapshot)
-- Everything is read in the frame_done callback, i.e. at the same emulated
-- instant MAME rendered the frame, so the dump and the PNG correspond.

local out = os.getenv("MUG_OUT")
local frames = tonumber(os.getenv("MUG_FRAMES")) or 0
local every = tonumber(os.getenv("MUG_GFX_EVERY") or "600")
local want = {}
local list = os.getenv("MUG_GFX_FRAMES") or ""
for n in list:gmatch("%d+") do want[tonumber(n)] = true end
local use_list = next(want) ~= nil

local bot = nil
local botspec = os.getenv("MUG_GFX_BOT") or ""
if botspec ~= "" then
  local pl, seed = botspec:match("(%d+):(%d+)")
  bot = dofile(os.getenv("MUG_ROOT") .. "/tools/mame/lua/bot.lua")
  bot.install{ players = tonumber(pl), seed = tonumber(seed) }
end

local cpu = manager.machine.devices[":maincpu"]
local sp = cpu.spaces["program"]
local screen = manager.machine.screens[":screen"]

local regs = {0, 0, 0, 0}
local scr = { fg_x = 0, fg_y = 0, bg_x = 0, bg_y = 0 }
local masks_seen = {}
-- The tap handle MUST stay reachable (global), otherwise Lua garbage-collects it
-- after a few hundred frames and the tap silently stops firing.
GFX_CAPTURE_TAPS = {}
GFX_CAPTURE_TAPS.regs = sp:install_write_tap(0x0c0000, 0x0c0007, "gfx_regs", function(offset, data, mask)
  local o = (offset - 0x0c0000) // 2
  masks_seen[mask] = true
  regs[o + 1] = data & 0xffff
  if o == 0 then scr.bg_x = regs[3] + 7
  elseif o == 1 then scr.bg_y = regs[4] + 4
  elseif o == 2 then scr.fg_x = regs[1] + 3
  elseif o == 3 then scr.fg_y = regs[2] + 4 end
end)

local function dump(f)
  local base = string.format("%s/f%06d", out, f)
  local function w(sfx, a, b)
    local fh = io.open(base .. sfx, "wb"); fh:write(sp:read_range(a, b, 8)); fh:close()
  end
  w(".vram0.bin", 0x080000, 0x080fff)
  w(".vram1.bin", 0x082000, 0x082fff)
  w(".pal.bin", 0x100000, 0x1005ff)
  w(".spr.bin", 0x200000, 0x203fff)
  local ms = {}
  for m in pairs(masks_seen) do ms[#ms + 1] = string.format("%d", m) end
  local fh = io.open(base .. ".regs.json", "w")
  fh:write(string.format(
    '{"frame": %d, "regs": [%d, %d, %d, %d], "fg_scrollx": %d, "fg_scrolly": %d, "bg_scrollx": %d, "bg_scrolly": %d, "write_masks": [%s], "pc": %d}\n',
    f, regs[1], regs[2], regs[3], regs[4], scr.fg_x, scr.fg_y, scr.bg_x, scr.bg_y,
    table.concat(ms, ", "), cpu.state["PC"].value))
  fh:close()
  screen:snapshot(base .. ".png")
end

emu.register_frame_done(function()
  local f = screen:frame_number()
  if bot then bot.tick(f) end
  if (use_list and want[f]) or ((not use_list) and every > 0 and f > 0 and f % every == 0) then
    dump(f)
  end
  if frames > 0 and f >= frames then
    manager.machine:exit()
  end
end)
