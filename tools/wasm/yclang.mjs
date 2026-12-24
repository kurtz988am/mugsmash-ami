// tools/wasm/yclang.mjs: compile with YoWASP's clang in Node, for wasm32-wasip1 (tools/setup.sh wasm; deferred 293).
//   node yclang.mjs OUT.wasm NAME=HOSTDIR... -- clang++|clang ARGS...
// Each HOSTDIR is given to clang as the folder NAME/ of its virtual file system (so the output does not depend on
// where the sources are); the file the ARGS name after -o is written to OUT.wasm.
// Part of the Mug Smashers AGA port; GPL-3.0-or-later (LICENSE). From session 41's measuring step.
import fs from 'node:fs'; import path from 'node:path';
import { commands } from '@yowasp/clang';
const a = process.argv.slice(2); const out = a.shift(); const k = a.indexOf('--');
const dirs = a.slice(0, k), cmd = a.slice(k + 1);
function load(h) { const t = {}; for (const e of fs.readdirSync(h, { withFileTypes: true })) {
  const p = path.join(h, e.name); if (e.isDirectory()) t[e.name] = load(p); else if (e.isFile()) t[e.name] = fs.readFileSync(p); } return t; }
const tree = {}; for (const d of dirs) { const i = d.indexOf('='); tree[d.slice(0, i)] = load(d.slice(i + 1)); }
const t0 = performance.now(); let err = '';
let res;
try { res = await commands[cmd[0]](cmd.slice(1), tree, { stderr: (b) => { if (b) err += Buffer.from(b).toString(); } }); }
catch (e) { console.error(err.slice(-3000)); console.error('FAILED', e.code ?? e); process.exit(1); }
const o = cmd[cmd.indexOf('-o') + 1]; const b = o.split('/').reduce((t, n) => t[n], res);
fs.writeFileSync(out, b);
console.log(`compiled ${path.basename(out)} ${b.length} B in ${((performance.now() - t0) / 1000).toFixed(1)} s, warnings ${(err.match(/warning:/g) || []).length}`);
