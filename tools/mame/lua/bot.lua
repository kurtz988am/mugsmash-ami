-- Deterministic "bot" player for coverage runs when no .inp recording is used.
--
-- Usage from a measurement script:
--   local bot = dofile(os.getenv("MUG_ROOT") .. "/tools/mame/lua/bot.lua")
--   bot.install{ players = 1, seed = 1234 }   -- call once at script load
--   ...and call bot.tick(frame) from your own emu.register_frame_done handler.
--
-- Sets DIPs to Free Play, 4 lives, very easy, continues allowed, then keeps
-- pressing Start (which also continues after game over) and plays with a
-- pseudo-random policy biased towards walking right and attacking.
-- Same seed => identical run (MAME is deterministic without real-time input).

local bot = {}
local ports, fields = nil, {}
local rng = 1
local players = 1
local hold = {}   -- field name -> frames remaining

local function f(port, name)
  local p = ports[port]
  return p and p.fields[name]
end

local function rand(n)
  rng = (rng * 1103515245 + 12345) % 2147483648
  return (rng // 65536) % n
end

local function press(name, frames) hold[name] = frames end

function bot.install(opts)
  opts = opts or {}
  players = opts.players or 1
  rng = opts.seed or 1
  ports = manager.machine.ioport.ports
  local dips = {
    {":IN1", "Coinage", 0x0e00},        -- Free Play
    {":IN1", "Allow Continue", 0x0000}, -- Yes
    {":IN2", "Lives", 0x0600},          -- 4
    {":IN2", "Difficulty", opts.difficulty or 0x0000}, -- Very Easy
    {":IN2", "Demo Sounds", 0x0000},    -- On
  }
  for _, d in ipairs(dips) do
    local fld = f(d[1], d[2])
    if fld then fld.user_value = d[3] end
  end
  for _, pn in ipairs({"1", "2"}) do
    local port = pn == "1" and ":IN0" or ":IN1"
    for _, n in ipairs({"Right", "Left", "Up", "Down", "Button 1", "Button 2", "Button 3"}) do
      fields["P" .. pn .. " " .. n] = f(port, "P" .. pn .. " " .. n)
    end
  end
  fields["1 Player Start"] = f(":IN0", "1 Player Start")
  fields["2 Players Start"] = f(":IN1", "2 Players Start")
end

local function policy(pn, frame)
  local P = "P" .. pn .. " "
  local r = rand(100)
  if r < 45 then press(P .. "Right", 10 + rand(30))
  elseif r < 55 then press(P .. "Left", 5 + rand(15))
  elseif r < 65 then press(P .. (rand(2) == 0 and "Up" or "Down"), 5 + rand(20))
  end
  local a = rand(100)
  if a < 40 then press(P .. "Button 1", 3)
  elseif a < 55 then press(P .. "Button 2", 3)
  elseif a < 65 then press(P .. "Button 3", 3)
  end
end

function bot.tick(frame)
  -- Start / continue: tap Start every 2 seconds (taps are harmless in-game).
  if frame % 120 == 30 then press("1 Player Start", 4) end
  if players >= 2 and frame % 120 == 90 then press("2 Players Start", 4) end
  if frame % 8 == 0 then
    policy("1", frame)
    if players >= 2 then policy("2", frame) end
  end
  for name, fld in pairs(fields) do
    local n = hold[name]
    if n and n > 0 then
      fld:set_value(1); hold[name] = n - 1
    else
      fld:clear_value(); hold[name] = nil
    end
  end
end

return bot
