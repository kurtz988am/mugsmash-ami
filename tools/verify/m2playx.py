#!/usr/bin/env python3
"""Two further checks of the playable ADF. Both replay the joystick script of
tools/amiga/m2play.py (its Script class, with the same 25-frame detection grid), so they see the
same game as that test.

  tools/.venv/bin/python tools/verify/m2playx.py scan ADF TILES_JSON OUT.json FRAMES
      Every 5th frame once the HAL runs: list the sprite tiles of the shown export slot's piece
      list that the build's tile store does not hold. The store's content is read from
      TILES_JSON (tiles.json of the store directory the ADF was built from), not from chip RAM
      as m2play.py does. Exit 0 = frames were scanned and none shows a missing tile.

  tools/.venv/bin/python tools/verify/m2playx.py probe ADF OUTDIR F0 F1
      Renderer self-check (m2check rule cur, then best) on every frame from F0 to F1.
      OUTDIR/rows.json holds one row per frame; frames that are not exact also get a
      screenshot, a diff image and the chip RAM. Exit 0 = every frame is exact.

Emulated A1200 (PUAE, turbo floppy), headless. Nothing is written outside OUT/OUTDIR.
"""
import ctypes
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in ("tools/amiga", "tools/build", "tools/analysis", "tools/assets", "tools"):
    sys.path.insert(0, str(ROOT / p))

STATUS = 0x1FF000


MODE = "pen"                # probe: ... --mode rgbself [--profile P]: check_frame's mode for a M3_DEBUGPAL=0 build
PROFILE = "chip"            # --profile fast: an m2.py --profile fast build on model a1200f; it must relocate


def fast_ok(e, res: dict) -> bool:
    """Fast-profile runs: the status block shows the relocation (recorded in res)."""
    if PROFILE != "fast":
        return True
    import m2play
    res["fast"] = m2play.fast_state(e.chip_ram(), m2play.MODEL[PROFILE])
    return res["fast"]["ok"]


def start(adf: Path, core_log: Path):
    """The emulator with the play script on the port-2 joystick; returns (emu, script, stdout fd)."""
    import emu
    import m2play
    fd = emu._quiet_fds(core_log)
    sc = m2play.Script()
    e = emu.Emu(m2play.MODEL[PROFILE], [adf], {"puae_floppy_speed": "0"})
    e.input_fn = sc
    e.lib.retro_set_controller_port_device.argtypes = [ctypes.c_uint, ctypes.c_uint]
    e.lib.retro_set_controller_port_device(0, 1)
    return e, sc, fd


def detect(sc, ram: bytes, f: int) -> None:
    """The HAL's start and the game's start, as m2play.py detects them (called on the grid)."""
    import m2play
    if sc.hal is None and ram[STATUS:STATUS + 4] == b"MUG1":
        sc.hal = f
    if sc.hal is not None and sc.started is None and m2play.game_peek(ram)[0] not in (0, 0xFF) and f > sc.hal + 1500:
        sc.started = f


def cmd_scan(adf: Path, tiles_json: Path, out: Path, frames: int) -> int:
    import emu
    import m2check as MC
    have = {int(k) for k in json.loads(tiles_json.read_text())["tile_block"]["spr"]}
    out.parent.mkdir(parents=True, exist_ok=True)
    e, sc, fd = start(adf, out.with_suffix(".core.log"))
    miss_frames, tiles, scanned = [], {}, 0
    for f in range(frames):
        e.run(1)
        if f % 25 == 0:
            detect(sc, e.chip_ram(), f)
        if f % 5 or sc.hal is None:
            continue
        ram = MC.live_ram(e)           # M6-1: the moved shadows / piece lists (m2check.live_ram)
        try:
            slot = MC.read_export(ram)["cur"]
        except Exception:  # noqa: BLE001 - no export block yet (the payload is still unpacking)
            continue
        if not slot["npieces"]:
            continue
        scanned += 1
        bad = sorted({int(r[2]) & 0x7FFF for r in MC.slot_pieces(ram, slot)} - have)
        if bad:
            miss_frames.append(f)
            for t in bad:
                tiles[t] = tiles.get(t, 0) + 1
    res = {"frames_scanned": scanned, "frames_with_missing_tiles": len(miss_frames), "first": miss_frames[:5],
           "last": miss_frames[-5:], "missing_tiles": tiles, "started": sc.started}
    out.write_text(json.dumps(res, indent=1) + "\n")
    emu._finish(fd, res, 0 if fast_ok(e, res) and scanned and not miss_frames else 1)


def cmd_probe(adf: Path, out: Path, f0: int, f1: int) -> int:
    import emu
    import m2check as MC
    import m2play
    out.mkdir(parents=True, exist_ok=True)
    e, sc, fd = start(adf, out / "core.log")
    R = MC.Renderer()
    rows = []
    hist = {} if MODE == "rgbself" else None     # rgbself: the palette lists kept frame to frame
    for f in range(f1 + 1):
        e.run(1)
        if f % 25 == 0 or f == f1:
            detect(sc, e.chip_ram(), f)
        if f < f0:
            if hist is not None and f >= f0 - 8:        # the lists just before the range
                try:
                    MC.rgbself_keep(MC.live_ram(e), hist)
                except ValueError:
                    pass
            continue
        ram = MC.live_ram(e)           # M6-1: the moved shadows / piece lists (m2check.live_ram)
        img = e.screenshot()
        try:
            r = MC.check_frame(img, ram, R, None, "cur", mode=MODE, pal_hist=hist)
            rb = MC.check_frame(img, ram, R, None, "best", mode=MODE, pal_hist=hist) if r.get("status") != "exact" else r
        except ValueError as ex:
            rows.append({"frame": f, "status": str(ex)})
            continue
        rows.append({"frame": f, "cur": r.get("status"), "cur_px": r.get("self_mismatch"), "best": rb.get("status"),
                     "best_px": rb.get("self_mismatch"), "slot": rb.get("slot"), "tag": r.get("tag"),
                     "players": m2play.game_peek(ram)[0], "bgx": m2play.game_peek(ram)[1],
                     "commits": MC.read_export(ram)["commits"]})
        if MODE != "pen":                   # rgbself: the block that judged, the bad pixels by bank, the ring
            rows[-1].update(pal_block=rb.get("pal_block"), bad_by_bank=rb.get("bad_by_bank"),
                            **({} if rb.get("status") == "exact" else {"ring": rb.get("ring")}))
        if rb.get("status") != "exact":
            e.save_png(out / f"f{f:06d}.png")
            MC.check_frame(img, ram, R, None, "best", diff_png=out / f"f{f:06d}_diff.png", mode=MODE, pal_hist=hist)
            (out / f"f{f:06d}_chip.bin").write_bytes(ram)
    (out / "rows.json").write_text(json.dumps(rows, indent=0) + "\n")
    bad = [r for r in rows if r.get("best") not in ("exact", "block-ahead")]   # block-ahead (rgbself): not checkable, apart
    res = {"frames": len(rows), "started": sc.started, "bad": len(bad), "bad_rows": bad[:40]}
    if MODE != "pen":
        res.update(mode=MODE, block_ahead=sum(r.get("best") == "block-ahead" for r in rows),
                   kept_block=sum(r.get("pal_block") == "kept" for r in rows))
    emu._finish(fd, res, 0 if fast_ok(e, res) and rows and not bad else 1)


def main(argv=None) -> int:
    global PROFILE, MODE
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[-2:-1] == ["--profile"]:            # last: --profile chip|fast
        PROFILE = argv[-1]
        argv = argv[:-2]
    if argv[-2:-1] == ["--mode"] and argv[-1] in ("pen", "rgbself"):   # then last: --mode (before --profile)
        MODE = argv[-1]
        argv = argv[:-2]
    if len(argv) == 5 and argv[0] == "scan":
        return cmd_scan(Path(argv[1]), Path(argv[2]), Path(argv[3]), int(argv[4]))
    if len(argv) == 5 and argv[0] == "probe":
        return cmd_probe(Path(argv[1]), Path(argv[2]), int(argv[3]), int(argv[4]))
    raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main())
