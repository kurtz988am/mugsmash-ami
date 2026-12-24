// tools/wasm/wrun.mjs: run a wasm32-wasip1 tool in Node's WASI (preview 1), the working folder preopened as '.'
// (relative paths only). Usage: node wrun.mjs TOOL.wasm ARGS...  (its exit code passed on). For tools/wasm/check.py.
// Part of the Mug Smashers AGA port; GPL-3.0-or-later (LICENSE). From session 41's measuring step.
import fs from 'node:fs'; import { WASI } from 'node:wasi';
const [w, ...args] = process.argv.slice(2);
const wasi = new WASI({ version: 'preview1', args: [w, ...args], env: {}, preopens: { '.': process.cwd() }, returnOnExit: true });
const inst = await WebAssembly.instantiate(await WebAssembly.compile(fs.readFileSync(w)), wasi.getImportObject());
process.exit(wasi.start(inst));
