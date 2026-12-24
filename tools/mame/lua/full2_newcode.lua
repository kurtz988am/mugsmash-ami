-- full2_newcode.lua - fast "new code" coverage: opcode-fetch taps only on code that no
-- earlier run executed, plus tools/mame/lua/code_cov.lua for everything else.
--
-- A read tap on the whole code region (code_cov.lua CODE_TAPS=romr) sees every opcode fetch
-- and slows MAME below real time. This probe taps only the address ranges listed in
-- FULL2_RANGES (default build/full2/unexec_ranges.txt, relative to the repository root; one
-- "start end" pair of hex addresses per line, end exclusive; written by
-- tools/analysis/full2_code.py --ranges from the Phase 0 runs), so known code runs untapped.
-- Every read inside these ranges counts as a fetched word. code_cov.lua keeps only reads in
-- [CURPC, CURPC+16) as fetches and files the others as data, but code_report.py then adds
-- data reads inside the code region back to the fetched words, because the first fetch at a
-- branch target happens while CURPC still points at the branch. Recording every read here
-- gives the same result in one step. code_cov.lua is then loaded for the other taps (set CODE_TAPS, e.g.
-- io,romw,unmapped,romr with CODE_ROMR_LO=1e1fe for data reads only) and ends the run.
--
-- Output ($MUG_OUT): newfetch.tsv (start, end exclusive) of fetched words inside the tapped
-- ranges, written when the machine stops; plus code_cov.lua's outputs.
--
--   FULL2_RANGES=build/full2/unexec_ranges.txt CODE_TAPS=io,romw,unmapped,romr CODE_ROMR_LO=1e1fe \
--   CODE_REGS=D5,D6 CODE_LOGW=140002 tools/.venv/bin/python tools/mame/run.py \
--     --lua tools/mame/lua/full2_newcode.lua --frames 0 --seconds 3400 \
--     --playback rec/inp/full2.inp --cfg-from rec/cfg --out build/full2/newcode -- -exit_after_playback

local out = os.getenv("MUG_OUT")
local root = os.getenv("MUG_ROOT")
local cpu = manager.machine.devices[":maincpu"]
local sp = cpu.spaces["program"]

local fetched = {}
FULL2_NEWCODE_TAPS = {}   -- keep the handles reachable, or the taps disappear on GC
local n = 0
local rpath = os.getenv("FULL2_RANGES") or "build/full2/unexec_ranges.txt"
if rpath:sub(1, 1) ~= "/" then rpath = root .. "/" .. rpath end   -- MAME runs in its own work dir
for line in io.lines(rpath) do
  local a, b = line:match("^(%x+)%s+(%x+)")
  if a then
    a, b = tonumber(a, 16), tonumber(b, 16)
    n = n + 1
    FULL2_NEWCODE_TAPS[#FULL2_NEWCODE_TAPS + 1] = sp:install_read_tap(a, b - 1, "full2_nc" .. n, function(o, d, m)
      fetched[o & ~1] = true
    end)
  end
end
print(string.format("full2_newcode: %d tapped ranges", n))

local done = false
FULL2_NEWCODE_STOP = emu.add_machine_stop_notifier(function()
  if done then return end
  done = true
  local ws = {}
  for w in pairs(fetched) do ws[#ws + 1] = w end
  table.sort(ws)
  local f = io.open(out .. "/newfetch.tsv", "w")
  f:write("start\tend\n")
  local i = 1
  while i <= #ws do
    local j = i
    while j < #ws and ws[j + 1] == ws[j] + 2 do j = j + 1 end
    f:write(string.format("%06x\t%06x\n", ws[i], ws[j] + 2))
    i = j + 1
  end
  f:close()
end)

dofile(root .. "/tools/mame/lua/code_cov.lua")
