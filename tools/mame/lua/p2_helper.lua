-- p2_helper.lua - deterministic player-2 helper for Mug Smashers (MAME 0.289, driver mugsmash).
--
-- Lets one person record a 2-player game: the person plays P1, this script plays P2.
-- Docs: docs/recording-2p.md. Launcher: tools/mame/play.py. Playback: tools/mame/run.py --p2.
--
-- How P2 is driven
--   A read tap on IN1 ($180002-$180003) replaces the low byte (the P2 joystick, buttons and
--   start; active low, layout in docs/m1-reference.md) with the helper's choice. The high byte
--   (Service, Coinage, Allow Continue, Sound Test) and IN0 (P1) pass through untouched. A tap
--   changes only what the CPU reads, so MAME's .inp holds the person's real inputs and an idle
--   P2. A playback is only faithful when the same helper runs with the same parameters, which
--   is why run.py --p2 reads the recording's sidecar (<name>.p2.json) and compares this
--   script's P2 log with the recorded one.
--
-- Determinism
--   One decision per game vblank body ("vbl", as in m1_scenario.lua): the decision is taken at
--   each read of the level-6 autovector ($000078), i.e. at the IRQ entry, in emulated time.
--   Inputs to the decision: the vbl count, P1's port IN0 as MAME presents it at that moment
--   (the person's input when recording, the .inp when replaying), game work RAM (read from a
--   shadow copy kept by write taps, see "RAM access"), and a seeded xorshift PRNG advanced
--   exactly once per vbl. No wall clock, no frame callbacks (MAME also calls those while
--   paused), no unseeded randomness.
--
-- Work RAM used (addresses only; found with headless probes, see docs/recording-2p.md):
--   $1C01A9 byte  players in the game (bit 0 = P1, bit 1 = P2)
--   $1C01A4 word  credits (Free Play starts at 99; every start or continue takes one)
--   $1C0194 word  camera x (world x of the view; signed)
--   $1C171C/$1C171E  P1/P2 score / 100      $1C1724/$1C1726  P1/P2 lives
--   actor table: 32 slots, one word per slot, field base + 2*slot (code-map.md 7.3)
--     $1C0488 x (world, signed)   $1C0548 ground y (depth)   $1C0508 drawn y (ground - height)
--     $1C0588 active (1 = in play; players: 4 = out of lives, continue countdown)
--     $1C0608 class (slot 0 = P1, slot 1 = P2: 1 when present; slots 11-23 class 5 = enemies;
--             2/3 held or thrown items, 4 floor items, 6 props)
--     $1C0708 facing (bit 7 = left)   $1C07C8 animation state   $1C0848 health (players start at 192)
--   main-loop tick: write of 1 to $1C17AC from PC $19F0-$1A10; D6 = scene code, D5 = phase
--     ($20 = play; P2 joins only then), as in full2_timeline.lua
--
-- Parameters: P2_PARAMS="key=value,key=value" (unknown keys are an error). Defaults below.
--   mode        bot | shadow | idle   bot: follows P1 and fights; shadow: P1's inputs delayed
--               by `delay` vbls plus an attack every `attack_every` vbls; idle: never presses
--   seed        PRNG seed                       join        1 = join and continue automatically
--   join_delay  vbls P1 must be in the game before P2 joins
--   reserve     do not join or continue when credits <= reserve (keeps credits for P1)
--   follow      x distance kept from P1 when no enemy is near
--   leash       only enemies within this x distance of P1 are fought
--   reach       x distance at which P2 attacks     ytol   depth tolerance for an attack
--   think       vbls between target choices       jump   per-mille chance per moving vbl to jump
--   special     percent of attacks done as Button 1+2      delay, attack_every   shadow mode
--
-- Other environment variables (they do not change P2's behaviour):
--   P2_LOG   per-vbl log of P2's output (default $MUG_OUT/p2log.txt when MUG_OUT is set). Lines:
--              "# ..." header;  "<vbl> <frame> <xx>" P2 bits pressed (active high: 01 right,
--              02 left, 04 up, 08 down, 10 B1, 20 B2, 40 B3, 80 start);
--              "c <vbl> <frame> <work> <sprite>" FNV-1a hashes, at the IRQ entry every 600 vbls,
--              of the shadowed work RAM (the three SHADOW ranges below) and of sprite RAM
--              $200000-$203FFF;  "e <vbl> <frame>" end of the session
--   P2_STATS P2 activity statistics as JSON (default $MUG_OUT/p2stats.json when MUG_OUT is set)
--   P2_OSD   "1": show a small "P2 helper" note on screen (interactive play only; cosmetic)

local VERSION = "1.0"

local machine = manager.machine
local cpu = machine.devices[":maincpu"]
local sp = cpu.spaces["program"]
local scr = machine.screens[":screen"]
local in0 = machine.ioport.ports[":IN0"]

-- ------------------------------------------------------------------ parameters ---
local P = {mode = "bot", seed = 1, join = 1, join_delay = 90, reserve = 30, follow = 56, leash = 190,
           reach = 34, ytol = 6, think = 4, jump = 5, special = 8, delay = 30, attack_every = 40}
local KEYS = {"mode", "seed", "join", "join_delay", "reserve", "follow", "leash", "reach", "ytol",
              "think", "jump", "special", "delay", "attack_every"}
do
  local spec = os.getenv("P2_PARAMS") or ""
  for item in string.gmatch(spec, "[^,%s]+") do
    local k, v = item:match("^([%w_]+)=(.*)$")
    if not k or P[k] == nil then error("p2_helper: bad parameter '" .. item .. "' in P2_PARAMS") end
    if type(P[k]) == "number" then
      local n = tonumber(v)
      if not n or n ~= math.floor(n) then error("p2_helper: parameter " .. k .. " needs an integer") end
      P[k] = n
    else
      P[k] = v
    end
  end
  if P.mode ~= "bot" and P.mode ~= "shadow" and P.mode ~= "idle" then
    error("p2_helper: mode must be bot, shadow or idle")
  end
  if P.think < 1 then P.think = 1 end
end
local function params_string()
  local t = {}
  for _, k in ipairs(KEYS) do t[#t + 1] = k .. "=" .. tostring(P[k]) end
  return table.concat(t, ",")
end

-- ------------------------------------------------------------------ RAM access ---
local A = {
  PLAYERS = 0x1c01a9, CREDITS = 0x1c01a4, CAMX = 0x1c0194,
  SCORE2 = 0x1c171e, LIVES1 = 0x1c1724, LIVES2 = 0x1c1726,
  X = 0x1c0488, YG = 0x1c0548, ACT = 0x1c0588, CLASS = 0x1c0608, FACE = 0x1c0708, HP = 0x1c0848,
}
-- The helper reads work RAM from its own shadow copy, kept exact by write taps that see every
-- CPU write from reset on (the board has no DMA; MAME powers up with zeroed RAM). Reading the
-- RAM itself is not safe here: read_direct returns 0 for addresses under another script's read
-- tap (cpu_frames.lua, cpu_pollscan.lua and code_cov.lua install such taps), and read_u16 would
-- fire those taps. The shadow gives the same values whatever probes run alongside, so a replay
-- with analysis scripts decides exactly as the recording session did.
local SHADOW = {{0x1c0180, 0x1c01af}, {0x1c0488, 0x1c0887}, {0x1c1718, 0x1c172f}}
local mem = {}
for _, r in ipairs(SHADOW) do for a = r[1], r[2] do mem[a] = 0 end end
local function shadow_tap(off, data, mask)
  if mask & 0xff00 ~= 0 then mem[off] = (data >> 8) & 0xff end
  if mask & 0x00ff ~= 0 then mem[off + 1] = data & 0xff end
end
local function r8(a) return mem[a] end
local function r16(a) return (mem[a] << 8) | mem[a + 1] end
local function s16(a) local v = (mem[a] << 8) | mem[a + 1]; if v >= 0x8000 then v = v - 0x10000 end; return v end
local function field(base, slot) return base + 2 * slot end
local spriteram = machine.memory.shares[":spriteram"]

local ENEMY_FIRST, ENEMY_LAST = 11, 23
local SCREEN_W = 320
local REL_MIN, REL_MAX = -4, 268      -- where a player can stand relative to the camera (measured)

-- ------------------------------------------------------------------- PRNG ---
local rng = (P.seed ~ 0x2545f491) & 0xffffffff
if rng == 0 then rng = 0x6d2b79f5 end
local function rng_step()
  local x = rng
  x = x ~ ((x << 13) & 0xffffffff)
  x = x ~ (x >> 17)
  x = x ~ ((x << 5) & 0xffffffff)
  rng = x & 0xffffffff
end
-- k-th independent draw of this vbl, 0 <= r < n
local function rnd(k, n)
  local h = (rng ~ ((k * 0x9e3779b9) & 0xffffffff)) & 0xffffffff
  h = ((h ~ (h >> 16)) * 0x45d9f3b) & 0xffffffff
  h = ((h ~ (h >> 16)) * 0x45d9f3b) & 0xffffffff
  h = h ~ (h >> 16)
  return h % n
end

-- ---------------------------------------------------------------- outputs ---
local R, L, U, D, B1, B2, B3, ST = 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80
local cur = 0              -- P2 bits pressed this vbl (active high)
local vbl = -1
local d6, d5 = 0, 0        -- scene code and phase at the last main-loop tick ($20 = play)

-- button sequencer: list of {bits, vbls} played one entry after the other (attacks, jumps)
local seq = {}
local function seq_push(bits, n) seq[#seq + 1] = {bits, n} end
local function seq_step()
  local s = seq[1]
  if not s then return 0 end
  s[2] = s[2] - 1
  if s[2] <= 0 then table.remove(seq, 1) end
  return s[1]
end

-- ------------------------------------------------------------------ logging ---
local out = os.getenv("MUG_OUT")
local logpath = os.getenv("P2_LOG") or (out and (out .. "/p2log.txt"))
local statspath = os.getenv("P2_STATS") or (out and (out .. "/p2stats.json"))
local logf = nil
if logpath and logpath ~= "" then
  logf = assert(io.open(logpath, "w"))
  logf:write(string.format("# p2_helper %s mame %s\n# params %s\n", VERSION, emu.app_version(), params_string()))
end

-- checkpoint hashes (FNV-1a over 32-bit words): the shadowed work RAM (globals, actor table,
-- scores and lives) and sprite RAM (read through its memory share, which no tap can hide)
local function fnv_shadow()
  local h = 0x811c9dc5
  for _, r in ipairs(SHADOW) do
    for a = r[1], r[2], 2 do h = ((h ~ ((mem[a] << 8) | mem[a + 1])) * 0x01000193) & 0xffffffff end
  end
  return h
end
local function fnv_sprites()
  local h = 0x811c9dc5
  for o = 0, 0x3ffc, 4 do h = ((h ~ spriteram:read_u32(o)) * 0x01000193) & 0xffffffff end
  return h
end

-- -------------------------------------------------------------- statistics ---
local S = {vbls = 0, p2_in_game = 0, p2_in_play = 0, p1_in_play = 0, both_in_play = 0,
           joins = 0, continues = 0, deaths = 0, hits_taken = 0, health_lost = 0,
           attacks = 0, specials = 0, back_attacks = 0, jumps = 0, start_presses = 0,
           off_screen = 0, stuck_escapes = 0, score_gained = 0, fights = 0, follows = 0,
           dist_sum = 0, dist_n = 0, dist_hist = {0, 0, 0, 0, 0}, enemies_sum = 0,
           held_fire = 0, p1_hits = 0, p1_hits_p2_near = 0, by_scene = {}}
local prev = {p2in = false, lives2 = 0, hp2 = 0, score2 = 0, bits = 0, hp1 = 0, lives1 = 0}

-- ------------------------------------------------------------------ the bot ---
local hist = {}            -- P1 input bits per vbl (ring of 256)
local p1_in_since = nil
local start_t0 = nil
local target = nil         -- current enemy slot or nil
local plan_mode = "follow"
local tx, ty = 0, 0
local stuck_n, stuck_x, stuck_y = 0, 0, 0
local escape_until, escape_bits = -1, 0

local function enemies_on_screen(cam)
  local list = {}
  for s = ENEMY_FIRST, ENEMY_LAST do
    if r16(field(A.CLASS, s)) == 5 and r16(field(A.ACT, s)) == 1 and r16(field(A.HP, s)) > 0 then
      local x = s16(field(A.X, s))
      local rel = x - cam
      if rel > -8 and rel < SCREEN_W - 20 then
        list[#list + 1] = {s = s, x = x, y = r16(field(A.YG, s))}
      end
    end
  end
  return list
end

local function clamp(v, lo, hi) if v < lo then return lo elseif v > hi then return hi end return v end

local function choose_target(x2, y2, x1, enemies)
  local best, bestc, curc = nil, 1e9, nil
  for _, e in ipairs(enemies) do
    if math.abs(e.x - x1) <= P.leash then
      local c = math.abs(e.x - x2) + 2 * math.abs(e.y - y2) + math.abs(e.x - x1) // 2
      if c < bestc then best, bestc = e, c end
      if target and e.s == target then curc = c end
    end
  end
  -- keep the current target unless another one is clearly closer
  if curc and best and best.s ~= target and bestc * 5 > curc * 4 then
    for _, e in ipairs(enemies) do if e.s == target then return e end end
  end
  return best
end

-- P2's attacks also hurt P1 (measured with punches), so P2 holds its fire when P1 is in the
-- way, and attacks an enemy that P1 is fighting from the other side
local function bot(x2, y2, face_left, x1, y1, p1ok, cam, enemies)
  -- re-plan every `think` vbls
  if vbl % P.think == 0 then
    local e = choose_target(x2, y2, x1, enemies)
    if e then
      target = e.s
      plan_mode = "fight"
      local side
      if p1ok and math.abs(e.x - x1) < 96 then
        side = (e.x >= x1) and 1 or -1               -- far side from P1 (pincer)
      else
        side = (x2 <= e.x) and -1 or 1               -- the side P2 is on
      end
      local px = e.x + side * P.reach
      if px - cam < REL_MIN + 4 or px - cam > REL_MAX - 4 then px = e.x - side * P.reach end
      tx, ty = px, e.y
    else
      target = nil
      plan_mode = "follow"
      local side = (x2 <= x1) and -1 or 1
      tx = x1 + side * P.follow
      if tx - cam < REL_MIN + 8 or tx - cam > REL_MAX - 8 then tx = x1 - side * P.follow end
      ty = y1 + ((y2 >= y1) and 14 or -14)
    end
    tx = clamp(tx, cam + REL_MIN + 6, cam + REL_MAX - 6)
  end
  if plan_mode == "fight" then S.fights = S.fights + 1 else S.follows = S.follows + 1 end

  -- escape manoeuvre after being stuck
  if vbl < escape_until then return escape_bits | seq_step() end

  local bits = 0
  local e = nil
  if target then
    for _, c in ipairs(enemies) do if c.s == target then e = c end end
  end
  if e then
    local dx, dy = e.x - x2, e.y - y2
    local adx = math.abs(dx)
    local facing_ok = (dx >= 0 and not face_left) or (dx < 0 and face_left)
    -- every attack used here hits towards the enemy; P1 there (within reach) would be hit
    local f1 = (x1 - x2) * ((dx >= 0) and 1 or -1)
    local p1_row = p1ok and math.abs(y1 - y2) <= P.ytol + 8
    local p1_front = p1_row and f1 > 0 and f1 <= adx + 24
    local p1_back = p1_row and f1 <= 0 and f1 >= -40
    local in_range = adx <= P.reach + 10 and math.abs(dy) <= P.ytol
    if in_range and #seq > 0 then return bits | seq_step() end      -- attack in progress
    if in_range and not p1_front then
      if not facing_ok then
        if adx < 14 and rnd(1, 100) < 40 then
          seq_push(B3, 3); seq_push(0, 8)                -- back attack (hits behind P2)
          S.back_attacks = S.back_attacks + 1
          S.attacks = S.attacks + 1
        else
          bits = bits | ((dx >= 0) and R or L)             -- turn round first
        end
      else
        local r = rnd(2, 100)
        if r < P.special and not p1_back then
          seq_push(B1 | B2, 3); seq_push(0, 12)            -- special (hits both sides)
          S.specials = S.specials + 1
        elseif r < P.special + 6 then
          seq_push(B2, 3); seq_push(0, 7); seq_push(B1, 3); seq_push(0, 10)   -- jump attack
          S.jumps = S.jumps + 1
        else
          seq_push(B1, 3); seq_push(0, 4 + rnd(3, 4))
        end
        S.attacks = S.attacks + 1
      end
      return bits | seq_step()
    end
    if in_range then S.held_fire = S.held_fire + 1 end   -- P1 in the way: walk round (plan)
  end

  -- move towards (tx, ty)
  local xdead = (plan_mode == "fight") and 6 or 18
  local ydead = (plan_mode == "fight") and 3 or 8
  if x2 < tx - xdead then bits = bits | R elseif x2 > tx + xdead then bits = bits | L end
  if y2 < ty - ydead then bits = bits | D elseif y2 > ty + ydead then bits = bits | U end

  -- in follow mode with nothing to fight, copy P1's buttons a little later (bonus scenes:
  -- both players punch the machine)
  if plan_mode == "follow" and #seq == 0 then
    local b = (hist[(vbl - 6) % 256] or 0) & (B1 | B2 | B3)
    local p1_near = p1ok and math.abs(y1 - y2) <= P.ytol + 8 and math.abs(x1 - x2) < P.reach + 30
    if b ~= 0 and math.abs(x2 - x1) < 140 and not p1_near then bits = bits | b end
  end

  -- occasional jump while walking
  if (bits & (R | L)) ~= 0 and #seq == 0 and rnd(4, 1000) < P.jump then
    seq_push(B2, 3); seq_push(0, 4)
    S.jumps = S.jumps + 1
  end

  -- stuck: pressing a direction for 45 vbls without moving
  if (bits & (R | L | U | D)) ~= 0 then
    if x2 == stuck_x and y2 == stuck_y then stuck_n = stuck_n + 1 else stuck_n = 0 end
  else
    stuck_n = 0
  end
  stuck_x, stuck_y = x2, y2
  if stuck_n >= 45 then
    stuck_n = 0
    escape_until = vbl + 30
    local h = (bits & R) ~= 0 and L or R
    escape_bits = h | ((rnd(5, 2) == 0) and U or D)
    seq = {}; seq_push(B2, 3); seq_push(0, 4)
    S.stuck_escapes = S.stuck_escapes + 1
    S.jumps = S.jumps + 1
    return escape_bits | seq_step()
  end

  local sb = seq_step()
  if sb ~= 0 then bits = bits | sb end
  return bits
end

local shadow_n = 0
local function shadow()
  local b = (hist[(vbl - P.delay) % 256] or 0) & 0x7f
  shadow_n = shadow_n + 1
  if #seq == 0 and P.attack_every > 0 and shadow_n % P.attack_every == 0 then
    seq_push(B1, 3); seq_push(0, 4)
    S.attacks = S.attacks + 1
  end
  local sb = seq_step()
  if sb ~= 0 then b = (b & ~(B1 | B2 | B3)) | sb end
  return b
end

-- ------------------------------------------------------------ per-vbl step ---
local function step()
  rng_step()
  local p1bits = (~in0:read()) & 0x7f
  hist[vbl % 256] = p1bits

  local pl = r8(A.PLAYERS)
  local credits = r16(A.CREDITS)
  local p2in = (pl & 2) ~= 0
  local act2 = r16(field(A.ACT, 1))
  local lives2 = r16(A.LIVES2)
  local cam = s16(A.CAMX)
  local x2, y2 = s16(field(A.X, 1)), r16(field(A.YG, 1))
  local x1, y1 = s16(field(A.X, 0)), r16(field(A.YG, 0))
  local act1 = r16(field(A.ACT, 0))
  local hp2 = r16(field(A.HP, 1))
  local score2 = r16(A.SCORE2)

  local bits = 0
  if P.mode ~= "idle" then
    -- joining and continuing
    local need_start = false
    if (pl & 1) ~= 0 then p1_in_since = p1_in_since or vbl else p1_in_since = nil end
    if P.join == 1 and credits > P.reserve then
      if not p2in then
        need_start = d5 == 0x20 and p1_in_since ~= nil and vbl - p1_in_since >= P.join_delay
      elseif act2 == 4 or lives2 == 0 then
        need_start = true
      end
    end
    if need_start then
      start_t0 = start_t0 or vbl
      if (vbl - start_t0) % 30 < 4 then bits = ST end
      seq = {}
    else
      start_t0 = nil
      if p2in and act2 == 1 then
        if P.mode == "bot" then
          local enemies = enemies_on_screen(cam)
          S.enemies_sum = S.enemies_sum + #enemies
          local p1ok = (pl & 1) ~= 0 and act1 == 1
          bits = bot(x2, y2, (r16(field(A.FACE, 1)) & 0x80) ~= 0, x1, y1, p1ok, cam, enemies)
        else
          bits = shadow()
        end
      else
        seq = {}; target = nil; stuck_n = 0; escape_until = -1
      end
    end
  end
  cur = bits & 0xff

  -- statistics
  S.vbls = S.vbls + 1
  local sc = S.by_scene[d6]
  if not sc then sc = {vbls = 0, p2_in_play = 0}; S.by_scene[d6] = sc end
  sc.vbls = sc.vbls + 1
  if p2in then S.p2_in_game = S.p2_in_game + 1 end
  if act1 == 1 and (pl & 1) ~= 0 then S.p1_in_play = S.p1_in_play + 1 end
  if p2in and act2 == 1 then
    S.p2_in_play = S.p2_in_play + 1
    sc.p2_in_play = sc.p2_in_play + 1
    local rel = x2 - cam
    if rel < -16 or rel > SCREEN_W - 16 then S.off_screen = S.off_screen + 1 end
    if act1 == 1 and (pl & 1) ~= 0 then
      S.both_in_play = S.both_in_play + 1
      local d = math.abs(x2 - x1)
      S.dist_sum = S.dist_sum + d; S.dist_n = S.dist_n + 1
      local k = (d < 32 and 1) or (d < 64 and 2) or (d < 128 and 3) or (d < 192 and 4) or 5
      S.dist_hist[k] = S.dist_hist[k] + 1
    end
  end
  if p2in and not prev.p2in then S.joins = S.joins + 1 end
  if p2in and prev.p2in then
    if lives2 < prev.lives2 then S.deaths = S.deaths + 1 end
    if lives2 > prev.lives2 and prev.lives2 == 0 then S.continues = S.continues + 1 end
    if lives2 == prev.lives2 and hp2 < prev.hp2 then
      S.hits_taken = S.hits_taken + 1
      S.health_lost = S.health_lost + (prev.hp2 - hp2)
    end
    if score2 > prev.score2 then S.score_gained = S.score_gained + (score2 - prev.score2) end
  end
  if (cur & ST) ~= 0 and (prev.bits & ST) == 0 then S.start_presses = S.start_presses + 1 end
  -- P1 hits: likely friendly fire when P2 is close to P1 and no enemy is
  local hp1, lives1 = r16(field(A.HP, 0)), r16(A.LIVES1)
  if p2in and act2 == 1 and lives1 == prev.lives1 and hp1 < prev.hp1 then
    S.p1_hits = S.p1_hits + 1
    if math.abs(x1 - x2) < 64 and math.abs(y1 - y2) < 16 then
      local enemy_near = false
      for s = ENEMY_FIRST, ENEMY_LAST do
        if r16(field(A.CLASS, s)) == 5 and r16(field(A.ACT, s)) == 1 and
           math.abs(s16(field(A.X, s)) - x1) < 64 and math.abs(r16(field(A.YG, s)) - y1) < 16 then
          enemy_near = true
        end
      end
      if not enemy_near then S.p1_hits_p2_near = S.p1_hits_p2_near + 1 end
    end
  end
  prev.p2in, prev.lives2, prev.hp2, prev.score2, prev.bits = p2in, lives2, hp2, score2, cur
  prev.hp1, prev.lives1 = hp1, lives1

  if logf then
    local f = scr:frame_number()
    logf:write(string.format("%d %d %02x\n", vbl, f, cur))
    if vbl % 600 == 0 then
      logf:write(string.format("c %d %d %08x %08x\n", vbl, f, fnv_shadow(), fnv_sprites()))
    end
  end
end

-- --------------------------------------------------------------------- taps ---
local finished = false
P2_HELPER_TAPS = {}
for i, r in ipairs(SHADOW) do
  P2_HELPER_TAPS[#P2_HELPER_TAPS + 1] = sp:install_write_tap(r[1], r[2], "p2_helper_shadow" .. i, shadow_tap)
end
-- P2_SHADOW_CHECK=1 (tests): compare the shadow with RAM every 60 vbls; only meaningful
-- when no other script has read taps on these addresses
local shadow_check = os.getenv("P2_SHADOW_CHECK") == "1"
local shadow_bad = 0
local function check_shadow()
  for _, r in ipairs(SHADOW) do
    for a = r[1], r[2] do
      if sp:read_direct_u8(a) ~= mem[a] then
        shadow_bad = shadow_bad + 1
        if shadow_bad <= 10 then print(string.format("p2_helper: shadow differs at %06x (vbl %d)", a, vbl)) end
      end
    end
  end
end
for _, t in ipairs({
  sp:install_read_tap(0x78, 0x7b, "p2_helper_vec", function(off, data, mask)
    if off ~= 0x78 or finished then return end
    vbl = vbl + 1
    step()
    if shadow_check and vbl % 60 == 0 then check_shadow() end
  end),
  sp:install_read_tap(0x180002, 0x180003, "p2_helper_in1", function(off, data, mask)
    local v = (data & 0xff00) | ((~cur) & 0x00ff)
    return (v & mask) | (data & ~mask & 0xffff)
  end),
  sp:install_write_tap(0x1c17ac, 0x1c17ad, "p2_helper_tick", function(off, data, mask)
    if data ~= 1 then return end
    local pc = cpu.state["PC"].value
    if pc >= 0x19f0 and pc <= 0x1a10 then
      d6 = cpu.state["D6"].value & 0xffff
      d5 = cpu.state["D5"].value & 0xffff
    end
  end),
}) do P2_HELPER_TAPS[#P2_HELPER_TAPS + 1] = t end

-- ----------------------------------------------------------------- shutdown ---
local function json_stats()
  local keys = {}
  for k in pairs(S) do if k ~= "by_scene" and k ~= "dist_hist" then keys[#keys + 1] = k end end
  table.sort(keys)
  local t = {string.format('"version": "%s"', VERSION), string.format('"params": "%s"', params_string())}
  for _, k in ipairs(keys) do t[#t + 1] = string.format('"%s": %d', k, S[k]) end
  t[#t + 1] = string.format('"dist_mean": %.1f', S.dist_n > 0 and S.dist_sum / S.dist_n or 0)
  t[#t + 1] = string.format('"dist_hist": {"0-31": %d, "32-63": %d, "64-127": %d, "128-191": %d, "192+": %d}',
    S.dist_hist[1], S.dist_hist[2], S.dist_hist[3], S.dist_hist[4], S.dist_hist[5])
  local sk = {}
  for k in pairs(S.by_scene) do sk[#sk + 1] = k end
  table.sort(sk)
  local st = {}
  for _, k in ipairs(sk) do
    st[#st + 1] = string.format('"%x": {"vbls": %d, "p2_in_play": %d}', k, S.by_scene[k].vbls, S.by_scene[k].p2_in_play)
  end
  t[#t + 1] = '"by_scene": {' .. table.concat(st, ", ") .. "}"
  if shadow_check then t[#t + 1] = string.format('"shadow_mismatches": %d', shadow_bad) end
  return "{\n  " .. table.concat(t, ",\n  ") .. "\n}\n"
end

local function finish()
  if finished then return end
  finished = true
  if logf then
    logf:write(string.format("e %d %d\n", vbl, scr:frame_number()))
    logf:close(); logf = nil
  end
  if statspath and statspath ~= "" then
    local fh = io.open(statspath, "w")
    if fh then fh:write(json_stats()); fh:close() end
  end
end
P2_HELPER_STOP = emu.add_machine_stop_notifier(finish)

-- optional on-screen note (cosmetic: drawn on the UI layer, never read by the game)
if os.getenv("P2_OSD") == "1" then
  emu.register_frame_done(function()
    pcall(function()
      scr:draw_text(2, 230, string.format("P2 helper %s %s", P.mode, logf and "log" or ""), 0xc0ffffff, 0x00000000)
    end)
  end)
end

print(string.format("p2_helper %s: mode=%s, log=%s", VERSION, P.mode, logpath or "none"))
