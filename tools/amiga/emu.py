#!/usr/bin/env python3
"""Headless, scriptable Amiga emulator runner (PUAE libretro core + minimal ctypes front-end).

No window, no GUI app registration, no audio device: the core is a plain dylib (links only
libSystem) driven frame by frame from Python, as fast as the host allows.

  emu.py run --model a500 --adf build/amiga/hello.adf --seconds 8 --png build/amiga/emu/out.png [--dump build/amiga/emu/chip.bin]
  emu.py run --model a1200 --adf d1.adf --adf d2.adf --swap 600:1 --shot 5:build/amiga/emu/a.png --shot 9:build/amiga/emu/b.png
  emu.py selftest            # build hello.adf, boot it on every model, check pixels + RAM

Models (PAL, cycle-exact CPU+blitter, no frameskip):
  a500   Kickstart 1.2 (33.180), 68000 @7.09 MHz, OCS, 512 KB chip + 512 KB slow ($C00000)
  a500c  Kickstart 1.2 (33.180), 68000 @7.09 MHz, OCS, 512 KB chip only
  a1200  Kickstart 3.1 (40.68),  68EC020 @14 MHz, AGA, 2 MB chip, no fast RAM
Accelerated models (added for the hardware test disk, docs/hwtest.md):
  a1200f     a1200 + 8 MB Zorro II fast RAM ($200000)
  a1200f1    a1200 + 1 MB fast RAM: the minimum (the fast build allocates FAST_ALLOC, 176 KB)
  a500acc    A500 OCS, Kickstart 3.1 (the A1200 ROM), 68020 @24.8 MHz (PUAE applies the
             multiplier as 7 x 3.55 MHz), 512 KB chip + 512 KB slow + 8 MB fast (like a
             Classic 520 board at 25 MHz)
  a1200_030  a1200 + 68030 @28 MHz (no FPU), 8 MB fast
  a1200_030_25  a1200_030 at 25 MHz (multiplier 7: 24.83 MHz, the A3000's top 68030)
  a1200_040  a1200 + 68040 @28 MHz (no FPU), 32 MB Zorro III fast
  a1200_060  a1200 + 68060 @57 MHz (no FPU), 128 MB Zorro III fast (like a TF1260)
  PUAE runs 68030-68060 with its MMU emulation: not cycle-exact (timing approximate).
  a1200_ec040, a1200_ec060  as a1200_040 / a1200_060 with PUAE's MMU emulation off: the MMU
             registers answer but nothing is translated, as on an MC68EC040 / MC68EC060
             (function only; the extra UAE config line goes in a sidecar of the content)
  a1200_040dc, a1200_060dc  as a1200_040 / a1200_060 with UAE's cpu_data_cache=true (PUAE's
             68040/68060 data-cache emulation; the same sidecar mechanism). PUAE accepts it (no
             fixup rejection in the log); that copyback and CINV/CPUSH hazards then show is not
             yet proven (item 35: the m1_stage1 timing run equals a1200_060's byte for byte)

Kickstarts are never copied into the repo. They are found via, in order: env MUG_KS12 /
MUG_KS31, tools/local.cfg (lines "KS12=/path", "KS31=/path", gitignored), then the default
FS-UAE folder ~/Documents/FS-UAE/Kickstarts/. The run creates symlinks to them under
build/amiga/emu/system/ (gitignored) with the file names PUAE expects.

Python API: Emu(model, adfs, options).run(frames, on_frame=cb) / .screenshot() / .chip_ram().
One core instance per process (libretro cores are not re-entrant): use one process per run.
"""
from __future__ import annotations

import argparse
import ctypes as C
import hashlib
import json
import os
import struct
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CORE = ROOT / "tools" / "bin" / ("puae_libretro.dylib" if sys.platform == "darwin" else "puae_libretro.so")
WORK = ROOT / "build" / "amiga" / "emu"
PY = ROOT / "tools" / ".venv" / "bin" / "python"

KICKSTARTS = {
    "KS12": ("Kickstart v1.2 rev 33.180 (1986)(Commodore)(A500-A1000-A2000).rom",
             "kick33180.A500", "11f9e62cf299f72184835b7b2a70a16333fc0d88"),
    "KS31": ("Kickstart v3.1 rev 40.68 (1993)(Commodore)(A1200)[!].rom",
             "kick40068.A1200", "e21545723fe8374e91342617604f1b3d703094f1"),
}

MODELS = {
    "a500": dict(ks="KS12", puae_model="A500", desc="A500 KS1.2 68000 OCS 512K chip + 512K slow"),
    "a500c": dict(ks="KS12", puae_model="A500OG", desc="A500 KS1.2 68000 OCS 512K chip only"),
    "a1200": dict(ks="KS31", puae_model="A1200OG", desc="A1200 KS3.1 68EC020 AGA 2MB chip"),
    # accelerated configurations (core option overrides in "opts"; --opt still wins)
    "a1200f": dict(ks="KS31", puae_model="A1200", desc="A1200 KS3.1 68EC020 AGA 2MB chip + 8MB fast"),
    "a1200f1": dict(ks="KS31", puae_model="A1200", opts={"puae_fastmem_size": "1"},
                    desc="A1200 KS3.1 68EC020 AGA 2MB chip + 1MB fast (a RAM-only trapdoor board)"),
    "a500acc": dict(ks="KS31", puae_model="A500",
                    opts={"puae_cpu_model": "68020", "puae_cpu_multiplier": "7.05",
                          "puae_fastmem_size": "8"},
                    desc="A500 OCS KS3.1 68020 24.8MHz 512K chip + 512K slow + 8MB fast"),
    "a1200_030": dict(ks="KS31", puae_model="A1200",
                      opts={"puae_cpu_model": "68030", "puae_fpu_model": "0",
                            "puae_cpu_multiplier": "8"},
                      desc="A1200 KS3.1 68030 28MHz AGA 2MB chip + 8MB fast (approximate timing)"),
    "a1200_030_25": dict(ks="KS31", puae_model="A1200",
                         opts={"puae_cpu_model": "68030", "puae_fpu_model": "0",
                               "puae_cpu_multiplier": "7"},
                         desc="A1200 KS3.1 68030 25MHz AGA 2MB chip + 8MB fast (approximate timing)"),
    "a1200_040": dict(ks="KS31", puae_model="A1200",
                      opts={"puae_cpu_model": "68040", "puae_fpu_model": "0",
                            "puae_cpu_multiplier": "8", "puae_fastmem_size": "0",
                            "puae_z3mem_size": "32"},
                      desc="A1200 KS3.1 68LC040 28MHz AGA 2MB chip + 32MB Z3 fast (approximate timing)"),
    "a1200_060": dict(ks="KS31", puae_model="A1200",
                      opts={"puae_cpu_model": "68060", "puae_fpu_model": "0",
                            "puae_cpu_multiplier": "16", "puae_fastmem_size": "0",
                            "puae_z3mem_size": "128"},
                      desc="A1200 KS3.1 68LC060 57MHz AGA 2MB chip + 128MB Z3 fast (approximate timing)"),
    # EC parts (no paged MMU): PUAE's 68040/68060 with its MMU emulation off. The MMU
    # registers still answer MOVEC and the TTRs still work, but nothing is translated, as on
    # an MC68EC040/EC060 (function only; "uae" = extra UAE config lines, see Emu._content)
    "a1200_ec040": dict(ks="KS31", puae_model="A1200",
                        opts={"puae_cpu_model": "68040", "puae_fpu_model": "0",
                              "puae_cpu_multiplier": "8", "puae_fastmem_size": "0",
                              "puae_z3mem_size": "32"},
                        uae=["mmu_model=0"],
                        desc="A1200 KS3.1 68040 without MMU (like an EC040) 28MHz AGA 2MB chip + 32MB Z3 fast (approximate timing)"),
    "a1200_ec060": dict(ks="KS31", puae_model="A1200",
                        opts={"puae_cpu_model": "68060", "puae_fpu_model": "0",
                              "puae_cpu_multiplier": "16", "puae_fastmem_size": "0",
                              "puae_z3mem_size": "128"},
                        uae=["mmu_model=0"],
                        desc="A1200 KS3.1 68060 without MMU (like an EC060) 57MHz AGA 2MB chip + 128MB Z3 fast (approximate timing)"),
    # Data cache on (UAE cpu_data_cache; off in the other models): meant to keep lines in the CPU's
    # data cache (copyback where the TTRs/pages say so) so a missing CPUSH or a stale line shows; unproven
    "a1200_040dc": dict(ks="KS31", puae_model="A1200",
                        opts={"puae_cpu_model": "68040", "puae_fpu_model": "0",
                              "puae_cpu_multiplier": "8", "puae_fastmem_size": "0",
                              "puae_z3mem_size": "32"},
                        uae=["cpu_data_cache=true"],
                        desc="A1200 KS3.1 68040 with data-cache emulation 28MHz AGA 2MB chip + 32MB Z3 fast (approximate timing)"),
    "a1200_060dc": dict(ks="KS31", puae_model="A1200",
                        opts={"puae_cpu_model": "68060", "puae_fpu_model": "0",
                              "puae_cpu_multiplier": "16", "puae_fastmem_size": "0",
                              "puae_z3mem_size": "128"},
                        uae=["cpu_data_cache=true"],
                        desc="A1200 KS3.1 68060 with data-cache emulation 57MHz AGA 2MB chip + 128MB Z3 fast (approximate timing)"),
}

# --wav only (M5 T1): Paula's sound set explicitly; --opt still overrides. Floppy sound "100" = 0 % volume.
SOUND_OPTIONS = {
    "puae_sound_stereo_separation": "100%",  # hard left/right, as the hardware
    "puae_sound_interpol": "none",           # no resampling interpolation
    "puae_sound_filter": "emulated",         # LED filter follows the program (the hardware's way)
    "puae_sound_filter_type": "auto",        # A500 / A1200 filter by model
    "puae_floppy_sound": "100",              # floppy drive noise muted
}

BASE_OPTIONS = {
    "puae_video_standard": "PAL",
    "puae_video_resolution": "lores",        # 1 output pixel = 1 lores pixel horizontally
    "puae_video_vresolution": "single",      # 1 output line = 1 PAL line (non-interlaced)
    "puae_crop": "disabled",
    "puae_gfx_colors": "24bit",
    "puae_gfx_framerate": "disabled",        # no frameskip
    "puae_cpu_compatibility": "exact",       # cpu_cycle_exact + memory + blitter cycle-exact
    "puae_cpu_multiplier": "0",              # model default (A500 7.09 MHz, A1200 14.18 MHz)
    "puae_immediate_blits": "false",
    "puae_floppy_speed": "100",              # real drive speed (boot timing is meaningful)
    "puae_floppy_write_protection": "enabled",
    "puae_statusbar_startup": "disabled",
    "puae_statusbar_messages": "disabled",
    "puae_kickstart": "auto",
    "puae_chipmem_size": "auto",
    "puae_bogomem_size": "auto",
    "puae_fastmem_size": "auto",
    "puae_use_whdload": "disabled",
}

# --- libretro ABI ---------------------------------------------------------------------------
ENV_CB = C.CFUNCTYPE(C.c_bool, C.c_uint, C.c_void_p)
VIDEO_CB = C.CFUNCTYPE(None, C.c_void_p, C.c_uint, C.c_uint, C.c_size_t)
AUDIO_CB = C.CFUNCTYPE(None, C.c_int16, C.c_int16)
AUDIOB_CB = C.CFUNCTYPE(C.c_size_t, C.c_void_p, C.c_size_t)
POLL_CB = C.CFUNCTYPE(None)
STATE_CB = C.CFUNCTYPE(C.c_int16, C.c_uint, C.c_uint, C.c_uint, C.c_uint)
# retro_log_printf_t is variadic; on the x86-64 SysV / arm64 ABIs a fixed-arg callback still
# receives (level, fmt) correctly. The extra arguments are ignored (fmt is logged unformatted).
LOG_CB = C.CFUNCTYPE(None, C.c_int, C.c_char_p)


class RetroVariable(C.Structure):
    _fields_ = [("key", C.c_char_p), ("value", C.c_void_p)]


class RetroGameInfo(C.Structure):
    _fields_ = [("path", C.c_char_p), ("data", C.c_void_p), ("size", C.c_size_t), ("meta", C.c_char_p)]


class RetroGeometry(C.Structure):
    _fields_ = [("base_width", C.c_uint), ("base_height", C.c_uint), ("max_width", C.c_uint),
                ("max_height", C.c_uint), ("aspect_ratio", C.c_float)]


class RetroAVInfo(C.Structure):
    _fields_ = [("geometry", RetroGeometry), ("fps", C.c_double), ("sample_rate", C.c_double)]


class DiskControl(C.Structure):  # retro_disk_control_callback (first 7 members of the EXT one)
    _fields_ = [("set_eject_state", C.CFUNCTYPE(C.c_bool, C.c_bool)),
                ("get_eject_state", C.CFUNCTYPE(C.c_bool)),
                ("get_image_index", C.CFUNCTYPE(C.c_uint)),
                ("set_image_index", C.CFUNCTYPE(C.c_bool, C.c_uint)),
                ("get_num_images", C.CFUNCTYPE(C.c_uint)),
                ("replace_image_index", C.c_void_p),
                ("add_image_index", C.c_void_p)]


ENV_GET_CAN_DUPE = 3
ENV_GET_SYSTEM_DIRECTORY = 9
ENV_SET_PIXEL_FORMAT = 10
ENV_SET_DISK_CONTROL_INTERFACE = 13
ENV_GET_VARIABLE = 15
ENV_SET_VARIABLES = 16
ENV_GET_VARIABLE_UPDATE = 17
ENV_GET_LOG_INTERFACE = 27
ENV_GET_SAVE_DIRECTORY = 31
ENV_SET_DISK_CONTROL_EXT_INTERFACE = 58


def _local_cfg() -> dict:
    cfg = {}
    p = ROOT / "tools" / "local.cfg"
    if p.exists():
        for line in p.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                cfg[k.strip()] = os.path.expanduser(v.strip())
    return cfg


def find_kickstart(key: str) -> Path:
    fname, _, sha1 = KICKSTARTS[key]
    cand = os.environ.get(f"MUG_{key}") or _local_cfg().get(key)
    p = Path(cand) if cand else Path.home() / "Documents" / "FS-UAE" / "Kickstarts" / fname
    if not p.is_file():
        raise SystemExit(f"Kickstart {key} not found ({p}); set MUG_{key}=/path or {key}=... in tools/local.cfg")
    got = hashlib.sha1(p.read_bytes()).hexdigest()
    if got != sha1:
        print(f"warning: {p.name} sha1 {got} != expected {sha1}", file=sys.stderr)
    return p


def system_dir(model: str) -> Path:
    sysdir = WORK / "system"
    sysdir.mkdir(parents=True, exist_ok=True)
    key = MODELS[model]["ks"]
    link = sysdir / KICKSTARTS[key][1]
    target = find_kickstart(key)
    if link.is_symlink() or link.exists():
        if link.is_symlink() and Path(os.readlink(link)) == target:
            return sysdir
        link.unlink()
    link.symlink_to(target)
    return sysdir


class Emu:
    def __init__(self, model: str, adfs: list[Path], options: dict | None = None,
                 core: Path = CORE, verbose: bool = False, wav: bool = False):
        if model not in MODELS:
            raise ValueError(f"unknown model {model}; choose from {list(MODELS)}")
        self.model = model
        self.verbose = verbose
        self.opts = dict(BASE_OPTIONS)
        self.opts["puae_model"] = MODELS[model]["puae_model"]
        self.opts["puae_kickstart"] = KICKSTARTS[MODELS[model]["ks"]][1]
        self.opts.update(MODELS[model].get("opts", {}))
        self.opts.update(options or {})
        self.defaults: dict[str, str] = {}
        self._keep: list = []
        self._vals: dict[str, C.c_char_p] = {}
        self.sysdir = str(system_dir(model)).encode()
        self.savedir = str((WORK / "saves").resolve()).encode()
        (WORK / "saves").mkdir(parents=True, exist_ok=True)
        self.pixfmt = 0
        self.frame = None                  # (ptr, w, h, pitch) of the last video frame
        self.frames_run = 0
        self.disk_cb: DiskControl | None = None
        self.input_fn = None               # optional fn(frame, port, device, index, id) -> int
        self._log_cb = LOG_CB(self._log)
        self.lib = C.CDLL(str(core))
        L = self.lib
        L.retro_get_memory_data.restype = C.c_void_p
        L.retro_get_memory_data.argtypes = [C.c_uint]
        L.retro_get_memory_size.restype = C.c_size_t
        L.retro_get_memory_size.argtypes = [C.c_uint]
        L.retro_load_game.restype = C.c_bool
        L.retro_load_game.argtypes = [C.POINTER(RetroGameInfo)]
        self.audio = bytearray() if wav else None   # int16 stereo frames (--wav, M5 T1)
        self.sample_rate = 0.0
        acb = AUDIO_CB(self._asample) if wav else AUDIO_CB(lambda l, r: None)
        abcb = AUDIOB_CB(self._abatch) if wav else AUDIOB_CB(lambda d, n: n)
        self._cbs = [ENV_CB(self._env), VIDEO_CB(self._video), acb,
                     abcb, POLL_CB(lambda: None), STATE_CB(self._input)]
        L.retro_set_environment(self._cbs[0])
        L.retro_init()
        L.retro_set_video_refresh(self._cbs[1])
        L.retro_set_audio_sample(self._cbs[2])
        L.retro_set_audio_sample_batch(self._cbs[3])
        L.retro_set_input_poll(self._cbs[4])
        L.retro_set_input_state(self._cbs[5])
        content = self._content(adfs)
        self._gi = RetroGameInfo(str(content).encode(), None, 0, None)
        ok = L.retro_load_game(C.byref(self._gi))
        if content.suffix == ".m3u":
            content.unlink(missing_ok=True)      # parsed during load
            content.with_suffix(".uae").unlink(missing_ok=True)
        if not ok:
            raise RuntimeError("retro_load_game failed")
        av = RetroAVInfo()
        L.retro_get_system_av_info(C.byref(av))
        self.fps = av.fps or 50.0
        self.sample_rate = av.sample_rate

    def _asample(self, left, right):
        self.audio += struct.pack("<hh", left, right)

    def _abatch(self, data, frames):
        self.audio += C.string_at(data, frames * 4)
        return frames

    def write_wav(self, path):
        """The recorded audio (--wav) as a 16-bit stereo WAV at the core's reported rate."""
        import wave
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(int(round(self.sample_rate)))
            w.writeframes(bytes(self.audio))

    def _content(self, adfs: list[Path]) -> Path:
        adfs = [Path(a).resolve() for a in adfs]
        uae = MODELS[self.model].get("uae")
        if len(adfs) == 1 and not uae:
            return adfs[0]
        m3u = WORK / f"set_{os.getpid()}.m3u"
        m3u.write_text("".join(f"{a}\n" for a in adfs))
        if uae:
            # PUAE appends "<content name>.uae" from the content's folder to the config it
            # generates from the core options, so these lines win; removed after loading
            m3u.with_suffix(".uae").write_text("".join(f"{line}\n" for line in uae))
        return m3u

    # --- callbacks ---
    def _env(self, cmd, data):
        cmd &= 0xFFFF  # strip EXPERIMENTAL/PRIVATE flags
        if cmd == ENV_GET_CAN_DUPE:
            C.cast(data, C.POINTER(C.c_bool))[0] = True
            return True
        if cmd == ENV_GET_SYSTEM_DIRECTORY:
            C.cast(data, C.POINTER(C.c_char_p))[0] = self.sysdir
            return True
        if cmd == ENV_GET_LOG_INTERFACE:
            C.cast(data, C.POINTER(C.c_void_p))[0] = C.cast(self._log_cb, C.c_void_p)
            return True
        if cmd == ENV_GET_SAVE_DIRECTORY:
            C.cast(data, C.POINTER(C.c_char_p))[0] = self.savedir
            return True
        if cmd == ENV_SET_PIXEL_FORMAT:
            self.pixfmt = C.cast(data, C.POINTER(C.c_uint))[0]
            return self.pixfmt in (1, 2)
        if cmd == ENV_SET_VARIABLES:
            arr = C.cast(data, C.POINTER(RetroVariable))
            i = 0
            while arr[i].key:
                desc = C.cast(arr[i].value, C.c_char_p).value.decode(errors="replace")
                vals = desc.split("; ", 1)[1] if "; " in desc else ""
                self.defaults[arr[i].key.decode()] = vals.split("|")[0]
                i += 1
            return True
        if cmd == ENV_GET_VARIABLE:
            var = C.cast(data, C.POINTER(RetroVariable))[0]
            key = var.key.decode()
            val = self.opts.get(key, self.defaults.get(key))
            if val is None:
                return False
            if key not in self._vals or self._vals[key].value != val.encode():
                self._vals[key] = C.c_char_p(val.encode())
            C.cast(data, C.POINTER(RetroVariable))[0].value = C.cast(self._vals[key], C.c_void_p)
            return True
        if cmd == ENV_GET_VARIABLE_UPDATE:
            C.cast(data, C.POINTER(C.c_bool))[0] = False
            return True
        if cmd in (ENV_SET_DISK_CONTROL_INTERFACE, ENV_SET_DISK_CONTROL_EXT_INTERFACE):
            self.disk_cb = C.cast(data, C.POINTER(DiskControl))[0]
            return True
        return False

    def _log(self, level, fmt):
        if self.verbose or level >= 2:  # 0 debug, 1 info, 2 warn, 3 error
            sys.stderr.write(f"[core {level}] {(fmt or b'').decode(errors='replace').rstrip()}\n")

    def _video(self, data, w, h, pitch):
        if data:
            self.frame = (data, w, h, pitch)

    def _input(self, port, device, index, ident):
        return int(self.input_fn(self.frames_run, port, device, index, ident)) if self.input_fn else 0

    # --- API ---
    def run(self, frames: int, on_frame=None):
        for _ in range(frames):
            self.lib.retro_run()
            self.frames_run += 1
            if on_frame:
                on_frame(self)

    def insert_disk(self, index: int):
        """Disk swap through the libretro disk-control interface (index into --adf list)."""
        if not self.disk_cb:
            raise RuntimeError("core did not provide a disk-control interface")
        self.disk_cb.set_eject_state(True)
        self.disk_cb.set_image_index(index)
        self.disk_cb.set_eject_state(False)

    def screenshot(self):
        """Return the last frame as a numpy uint8 array (h, w, 3)."""
        import numpy as np
        if not self.frame:
            raise RuntimeError("no video frame yet")
        ptr, w, h, pitch = self.frame
        raw = np.frombuffer(C.string_at(ptr, pitch * h), dtype=np.uint8).reshape(h, pitch)
        if self.pixfmt == 1:  # XRGB8888 little-endian: B,G,R,X
            px = raw[:, :w * 4].reshape(h, w, 4)
            return px[:, :, [2, 1, 0]].copy()
        v = raw[:, :w * 2].copy().view("<u2").reshape(h, w).astype(np.uint32)
        r = (v >> 11) & 31
        g = (v >> 5) & 63
        b = v & 31
        return np.stack([(r * 255 + 15) // 31, (g * 255 + 31) // 63, (b * 255 + 15) // 31], -1).astype(np.uint8)

    def save_png(self, path: Path):
        from PIL import Image
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(self.screenshot()).save(path)

    def chip_ram(self) -> bytes:
        ptr = self.lib.retro_get_memory_data(2)       # RETRO_MEMORY_SYSTEM_RAM = chip RAM
        size = self.lib.retro_get_memory_size(2)
        return C.string_at(ptr, size) if ptr and size else b""


def _quiet_fds(log_path: Path | None) -> int:
    """Send fd 1/2 (core logging, including printf() noise and atexit output) to a log file
    for the rest of the process; returns a dup of the original stdout for our own result."""
    sys.stdout.flush(); sys.stderr.flush()
    out = os.dup(1)
    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
        os.dup2(fd, 1); os.dup2(fd, 2); os.close(fd)
    return out


def _finish(out_fd: int, result: dict, rc: int = 0):
    """Write the JSON result line to the real stdout and leave without running the core's
    teardown (atexit handlers print noise and are not needed)."""
    sys.stdout.flush(); sys.stderr.flush()
    _flush_c_stdio()
    os.write(out_fd, (json.dumps(result) + "\n").encode())
    os._exit(rc)


def _flush_c_stdio():
    """fflush(NULL): os._exit() skips the C runtime's exit handlers, so the core's buffered
    printf() output would otherwise be lost from the log file."""
    try:
        C.CDLL(None).fflush(None)
    except Exception:  # noqa: BLE001 - best effort, never fail the run over the log
        pass


def cmd_run(a) -> int:
    shots = []                       # (frame, path)
    emu_fps = 50.0
    for s in a.shot:
        t, _, p = s.partition(":")
        shots.append((float(t), Path(p)))
    if a.png:
        shots.append((a.seconds, Path(a.png)))
    swaps = []
    for s in a.swap:
        f, _, i = s.partition(":")
        swaps.append((int(f), int(i)))
    opts = dict(kv.split("=", 1) for kv in a.opt)
    log = Path(a.log) if a.log else WORK / f"last_{a.model}.log"
    out_fd = _quiet_fds(None if a.verbose else log)
    t0 = time.time()
    try:
        if a.wav:
            opts = {**SOUND_OPTIONS, **opts}
        emu = Emu(a.model, a.adf, opts, wav=bool(a.wav))
        emu_fps = emu.fps
        total = int(round(a.seconds * emu_fps))
        events = sorted([(int(round(t * emu_fps)), "shot", p) for t, p in shots] +
                        [(f, "swap", i) for f, i in swaps], key=lambda e: e[0])
        done = 0
        for frame, kind, arg in events:
            if frame > done:
                emu.run(frame - done)
                done = frame
            if kind == "shot":
                emu.save_png(arg)
            else:
                emu.insert_disk(arg)
        if total > done:
            emu.run(total - done)
        if a.dump:
            Path(a.dump).parent.mkdir(parents=True, exist_ok=True)
            Path(a.dump).write_bytes(emu.chip_ram())
        if a.wav:
            emu.write_wav(a.wav)
            snd = {k: (emu.opts.get(k), emu.defaults.get(k)) for k in sorted(emu.defaults)
                   if "sound" in k}
            wavinfo = {"path": a.wav, "rate": emu.sample_rate, "frames": len(emu.audio) // 4,
                       "options_set_default": snd}
        h, w = emu.screenshot().shape[:2] if emu.frame else (0, 0)
        disk = ({"index": emu.disk_cb.get_image_index(), "count": emu.disk_cb.get_num_images()}
                if emu.disk_cb else None)
    except Exception as e:  # noqa: BLE001 - report and exit non-zero
        import traceback
        traceback.print_exc()
        _finish(out_fd, {"model": a.model, "error": repr(e), "log": str(log)}, 1)
    dt = time.time() - t0
    res = {"model": a.model, "frames": emu.frames_run, "fps": emu_fps,
           "emulated_s": round(emu.frames_run / emu_fps, 3), "wall_s": round(dt, 2),
           "speed_x": round(emu.frames_run / emu_fps / dt, 2) if dt else None,
           "frame_size": [w, h], "shots": [str(p) for _, p in shots],
           "dump": a.dump, "disk": disk, "log": None if a.verbose else str(log)}
    if a.wav:
        res["wav"] = wavinfo
    _finish(out_fd, res)
    return 0


# --- hello-pattern checker -------------------------------------------------------------------
BARS = [0xF00, 0x0F0, 0x00F, 0xFF0, 0x0FF, 0xF0F, 0xFFF, 0xF80]
PALETTE = [0x000, 0xF00, 0x0F0, 0x00F, 0xFF0, 0x0FF, 0xF0F, 0xFFF, 0x888, 0xF80, 0x08F, 0x8F0,
           0xF08, 0x0F8, 0x80F, 0x444]


def rgb12(c: int) -> tuple[int, int, int]:
    return ((c >> 8) & 15) * 17, ((c >> 4) & 15) * 17, (c & 15) * 17


def _runs(seq):
    out = []
    for v in seq:
        v = tuple(int(x) for x in v)
        if out and out[-1][0] == v:
            out[-1][1] += 1
        else:
            out.append([v, 1])
    return out


BAR_LINES = 16          # hello.s: COLOR00 changes every 16 lines
BAND_PX = 20            # hello.s: band k = pixels 20k..20k+19


def check_hello(img, ram: bytes | None = None) -> dict:
    """Verify the hello.s picture: 8 copper bars of exactly 16 lines, then 15 bitplane colour
    bands (colours 1..15) of exactly 20 px. Never raises on a wrong picture: returns ok False
    and an "error" string instead."""
    h, w = img.shape[:2]
    res = {"ok": False, "bars_ok": False, "bands_ok": False}
    col = _runs(img[:, w // 2])
    want = [rgb12(c) for c in BARS]
    names = [v for v, n in col]
    try:
        i0 = names.index(want[0])
    except ValueError:
        res["error"] = "first bar colour not found in centre column"
        return res
    bars = col[i0:i0 + 8]
    res["bars"] = [[list(v), n] for v, n in bars]
    res["bar_height_px"] = bars[0][1]
    bars_ok = (len(bars) == 8 and [v for v, _ in bars] == want
               and all(n == BAR_LINES for _, n in bars))
    res["bars_ok"] = bars_ok
    if not bars_ok:
        res["error"] = f"expected 8 bars of {BAR_LINES} lines in the BARS order"
        return res
    # band row: 64 lines below the bars (half-way down the band area)
    y_bars_end = sum(n for _, n in col[:i0 + 8])
    y = y_bars_end + 4 * BAR_LINES
    res["band_row"] = y
    if y >= h:
        res["error"] = f"band row {y} is outside the {h}-line frame"
        return res
    row = _runs(img[y])
    pal = [rgb12(c) for c in PALETTE]
    bands = [(v, n) for v, n in row if v in pal]
    vals = [v for v, _ in bands]
    try:
        j = vals.index(pal[1])
    except ValueError:
        res["error"] = "band colour 1 not found"
        return res
    seqb = bands[j:j + 15]
    res["band_width_px"] = seqb[0][1]
    bands_ok = (len(seqb) == 15 and [v for v, _ in seqb] == pal[1:16]
                and all(n == BAND_PX for _, n in seqb))
    res["bands_ok"] = bands_ok
    if not bands_ok:
        res["error"] = f"expected 15 bands (colours 1..15) of {BAND_PX} px"
    ok = bars_ok and bands_ok
    if ram is not None:
        import struct
        if len(ram) < 0x120:
            res["error"] = "chip RAM dump too short for the status block"
            return res
        st = ram[0x100:0x120]
        magic = st[0:4]
        vbl, attn, chiptop, ver, deniseid, vpos, loops = struct.unpack(">IIIIIII", st[4:32])
        res["status"] = {"magic": magic.decode(errors="replace"), "vblanks": vbl, "attn": attn,
                         "maxlocmem": f"${chiptop:06X}", "exec_version": ver,
                         "deniseid": f"${deniseid:04X}", "vposr": f"${vpos:08X}", "mainloop": loops}
        st_ok = magic == b"HELO" and vbl > 0 and loops > 0
        if not st_ok and "error" not in res:
            res["error"] = "status block missing or not counting"
        ok = ok and st_ok
    res["ok"] = ok
    return res


def cmd_check(a) -> int:
    import numpy as np
    from PIL import Image
    img = np.asarray(Image.open(a.png).convert("RGB"))
    ram = Path(a.dump).read_bytes() if a.dump else None
    r = check_hello(img, ram)
    print(json.dumps(r))
    return 0 if r["ok"] else 1


def build_hello() -> Path:
    out = ROOT / "build" / "amiga"
    out.mkdir(parents=True, exist_ok=True)
    vasm = ROOT / "tools" / "bin" / "vasmm68k_mot"
    for src, dst in (("src/boot/boot.s", "boot.bin"), ("src/test/hello.s", "hello.bin")):
        subprocess.run([str(vasm), "-Fbin", "-m68000", "-quiet", "-o", str(out / dst), str(ROOT / src)],
                       check=True)
    subprocess.run([str(PY), str(ROOT / "tools/amiga/adf.py"), "build", "--boot", str(out / "boot.bin"),
                    "--payload", str(out / "hello.bin"), "--out", str(out / "hello.adf")],
                   check=True, stdout=subprocess.DEVNULL)
    return out / "hello.adf"


def cmd_selftest(a) -> int:
    adf = build_hello()
    ok_all = True
    for model in a.models:
        png = WORK / f"selftest_{model}.png"
        dump = WORK / f"selftest_{model}.chip"
        r = subprocess.run([str(PY), __file__, "run", "--model", model, "--adf", str(adf),
                            "--seconds", str(a.seconds), "--png", str(png), "--dump", str(dump)],
                           capture_output=True, text=True)
        if r.returncode:
            print(f"{model}: run failed\n{r.stderr[-2000:]}")
            ok_all = False
            continue
        info = json.loads(r.stdout.strip().splitlines()[-1])
        c = subprocess.run([str(PY), __file__, "check", str(png), "--dump", str(dump)],
                           capture_output=True, text=True)
        chk = json.loads(c.stdout)
        ok_all &= chk["ok"]
        print(json.dumps({"model": model, "ok": chk["ok"], "run": info,
                          "check": {k: chk.get(k) for k in ("bars_ok", "bands_ok", "bar_height_px",
                                                           "band_width_px", "status", "error")}}))
    print("SELFTEST", "PASS" if ok_all else "FAIL")
    return 0 if ok_all else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="boot ADF(s) headless, screenshot and/or dump chip RAM")
    r.add_argument("--model", choices=list(MODELS), default="a500")
    r.add_argument("--adf", type=Path, action="append", required=True, help="repeat for disk sets")
    r.add_argument("--seconds", type=float, default=10.0, help="emulated seconds to run")
    r.add_argument("--png", help="screenshot at the end")
    r.add_argument("--shot", action="append", default=[], help="SECONDS:PATH.png (repeatable)")
    r.add_argument("--swap", action="append", default=[], help="FRAME:DISKINDEX (0-based)")
    r.add_argument("--dump", help="write chip RAM to this file at the end")
    r.add_argument("--opt", action="append", default=[], help="core option KEY=VALUE override")
    r.add_argument("--log", help="core log file (default build/amiga/emu/last_<model>.log)")
    r.add_argument("--verbose", action="store_true", help="core log to the terminal")
    r.add_argument("--wav", help="record Paula's output (int16 stereo, core rate) to this WAV; sets "
                   "SOUND_OPTIONS (off by default: no recording, no sound option set)")
    c = sub.add_parser("check", help="verify a hello.s screenshot (+ optional chip dump)")
    c.add_argument("png")
    c.add_argument("--dump")
    s = sub.add_parser("selftest", help="build hello.adf and verify it on each model")
    s.add_argument("--models", nargs="+", default=["a500", "a500c", "a1200"])
    s.add_argument("--seconds", type=float, default=8.0)
    a = ap.parse_args(argv)
    return {"run": cmd_run, "check": cmd_check, "selftest": cmd_selftest}[a.cmd](a)


# debug (build/perf/i4s3/z_note.md): a1200_060 with a faster CPU (multiplier 24, about 85 MHz), for the forced
# render schedule of bench.s BN_FORCE, which PUAE's a1200_060 cannot keep with the diagnostic records on
MODELS["a1200_060x"] = dict(MODELS["a1200_060"], opts=dict(MODELS["a1200_060"]["opts"], puae_cpu_multiplier="24"))
# debug (z_note 7a): a1200_060 without cycle-exact chipset/blitter (compatibility "compatible"), to keep the
# TF1260 schedule with the records on; it loses blitter exactness (a blit race cannot show)
MODELS["a1200_060nce"] = dict(MODELS["a1200_060"], opts=dict(MODELS["a1200_060"]["opts"], puae_cpu_compatibility="compatible"))


if __name__ == "__main__":
    sys.exit(main())
