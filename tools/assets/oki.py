#!/usr/bin/env python3
"""OKI MSM6295 sample ROM: phrase table parser and ADPCM decoder.

Works on the user's own ROMs only (via tools/roms.py); every output goes to
build/ (never commit decoded samples).

MSM6295 ROM layout (no banking on Mug Smashers: the 256 KB "oki" region is the
chip's whole 18-bit address space):
  * phrase table at $000-$3FF: 128 entries x 8 bytes; entry n (1..127) holds a
    24-bit big-endian start address, a 24-bit big-endian end address (both
    masked to 18 bits, end inclusive) and 2 unused bytes. Entry 0 is unused.
  * sample data: 4-bit OKI/Dialogic ADPCM, high nibble first, 2 samples/byte.
Decoder is bit-exact with MAME's oki_adpcm_state (signal starts at -2, step 0,
12-bit signed output clamped to -2048..2047).
Playback rate = chip clock / 132 (pin 7 high) = 1.122 MHz / 132 = 8500 Hz.

CLI:
  tools/.venv/bin/python tools/assets/oki.py [--out build/sound/oki] [--rates 8500,7000,5500]
writes one 16-bit WAV per phrase at the native rate, phrases.json (table +
lengths) and prints a size summary for 8-bit Paula samples at each rate.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

OKI_CLOCK = 1_122_000
NATIVE_RATE = OKI_CLOCK / 132          # pin 7 high -> 8500.0 Hz
PAULA_PAL_CLOCK = 3_546_895            # Paula period -> rate: clock / period

# The ADPCM decoder (step table, index shifts, start value and clamping) follows MAME's
# src/devices/sound/okiadpcm.cpp (license: BSD-3-Clause, copyright-holders: Andrew Gardner,
# Aaron Giles), which implements the standard OKI/Dialogic ADPCM algorithm.
_INDEX_SHIFT = (-1, -1, -1, -1, 2, 4, 6, 8)


def _diff_table() -> np.ndarray:
    nbl2bit = [(1 if n < 8 else -1, (n >> 2) & 1, (n >> 1) & 1, n & 1) for n in range(16)]
    tab = np.zeros(49 * 16, dtype=np.int32)
    for step in range(49):
        sv = math.floor(16.0 * math.pow(11.0 / 10.0, step))
        for nib in range(16):
            s, b2, b1, b0 = nbl2bit[nib]
            tab[step * 16 + nib] = s * (sv * b2 + sv // 2 * b1 + sv // 4 * b0 + sv // 8)
    return tab


_DIFF = _diff_table()


def parse_phrases(rom: bytes) -> list[dict]:
    """Return the plausible phrase-table entries as dicts.

    The table ends where the first sample begins (on Mug Smashers $200, i.e. 64
    entries). Entries covering more than half the ROM are chip-test "whole ROM"
    entries and are reported with bogus=True. Entries sharing the same data get
    dup_of = first id with that data.
    """
    out, seen = [], {}
    table_end = 128 * 8
    n = 1
    while n < 128 and n * 8 < table_end:
        e = rom[n * 8:n * 8 + 8]
        start = int.from_bytes(e[0:3], "big") & 0x3FFFF
        end = int.from_bytes(e[3:6], "big") & 0x3FFFF
        n += 1
        if end <= start or end >= len(rom):
            continue
        bogus = (end - start) >= len(rom) // 2 or start < 8
        if not bogus:
            table_end = min(table_end, start)
        nbytes = end - start + 1
        d = {"id": n - 1, "start": start, "end": end, "bytes": nbytes, "samples": 2 * nbytes, "bogus": bogus}
        if (start, end) in seen:
            d["dup_of"] = seen[(start, end)]
        else:
            seen[(start, end)] = n - 1
        out.append(d)
    return [p for p in out if p["id"] * 8 < table_end]


def decode(rom: bytes, start: int, end: int) -> np.ndarray:
    """Decode one phrase (end inclusive) to 12-bit signed samples (int16 array)."""
    data = rom[start:end + 1]
    out = np.empty(2 * len(data), dtype=np.int16)
    sig, step, i = -2, 0, 0
    diff = _DIFF
    for b in data:
        for nib in (b >> 4, b & 15):
            sig += int(diff[step * 16 + nib])
            sig = 2047 if sig > 2047 else (-2048 if sig < -2048 else sig)
            step += _INDEX_SHIFT[nib & 7]
            step = 48 if step > 48 else (0 if step < 0 else step)
            out[i] = sig
            i += 1
    return out


def resample(x: np.ndarray, src_rate: float, dst_rate: float) -> np.ndarray:
    """Band-limited (FFT) resampling; good enough for asset conversion and validation."""
    if abs(src_rate - dst_rate) < 1e-9:
        return x.astype(np.float64)
    n_out = max(1, int(round(len(x) * dst_rate / src_rate)))
    X = np.fft.rfft(x.astype(np.float64))
    Y = np.zeros(n_out // 2 + 1, dtype=complex)
    m = min(len(X), len(Y))
    Y[:m] = X[:m]
    return np.fft.irfft(Y, n_out) * (n_out / len(x))


def to_s8(x: np.ndarray) -> np.ndarray:
    """12-bit-range samples -> signed 8-bit (Paula), with rounding and clamping."""
    return np.clip(np.round(np.asarray(x, dtype=np.float64) / 16.0), -128, 127).astype(np.int8)


def write_wav(path: Path, pcm16: np.ndarray, rate: int, channels: int = 1) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(int(rate))
        w.writeframes(np.asarray(pcm16, dtype="<i2").tobytes())


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    """Return (float samples [n, ch], rate)."""
    with wave.open(str(path), "rb") as w:
        ch, sw, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    dt = {1: np.uint8, 2: "<i2", 4: "<i4"}[sw]
    a = np.frombuffer(raw, dtype=dt).astype(np.float64)
    if sw == 1:
        a -= 128
    return a.reshape(-1, ch), rate


def load_oki_rom() -> bytes:
    import roms
    return roms.load_regions()["oki"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "build" / "sound" / "oki"))
    ap.add_argument("--rates", default="8500,7000,5500,4250", help="Paula target rates for the size summary")
    ap.add_argument("--used", help="optional JSON list of phrase ids used in practice (from sound_inventory.py)")
    ap.add_argument("--no-wav", action="store_true")
    a = ap.parse_args()

    rom = load_oki_rom()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    phrases = parse_phrases(rom)
    rates = [float(r) for r in a.rates.split(",")]
    used = set(json.load(open(a.used))) if a.used else None

    stats = []
    phrases_all = phrases
    phrases = [p for p in phrases if not p["bogus"]]
    for p in phrases:
        pcm = decode(rom, p["start"], p["end"])
        peak = int(np.max(np.abs(pcm.astype(np.int32)))) if len(pcm) else 0
        # trailing near-silence (|x| < 32 of 2048) that a converter could trim
        nz = np.nonzero(np.abs(pcm.astype(np.int32) - int(pcm[-1])) > 32)[0]
        trimmed = int(nz[-1] + 1) if len(nz) else 0
        p.update(seconds=round(len(pcm) / NATIVE_RATE, 4), peak=peak, trimmed_samples=trimmed)
        if not a.no_wav and "dup_of" not in p:
            write_wav(out / f"oki_{p['id']:03d}.wav", pcm.astype(np.int32) * 16, int(NATIVE_RATE))
        stats.append(p)

    hdr_end = min(p["start"] for p in phrases)
    data_end = max(p["end"] for p in phrases)
    summary = {
        "native_rate": NATIVE_RATE,
        "count": len(phrases),
        "ids": [p["id"] for p in phrases],
        "bogus_ids": [p["id"] for p in phrases_all if p["bogus"]],
        "dups": {p["id"]: p["dup_of"] for p in phrases if "dup_of" in p},
        "unique_count": sum(1 for p in phrases if "dup_of" not in p),
        "data_range": [hdr_end, data_end],
        "rom_bytes_used": sum(p["bytes"] for p in phrases if "dup_of" not in p),
        "pcm_samples_total": sum(p["samples"] for p in phrases if "dup_of" not in p),
        "phrases": stats,
    }
    sizes = {}
    uniq = [p for p in stats if "dup_of" not in p]
    used_data = None
    if used is not None:   # map used ids to their data owner, then dedupe
        used_data = {p.get("dup_of", p["id"]) for p in stats if p["id"] in used}
    for sel_name, sel in (("all", uniq), ("used", [p for p in uniq if used_data is None or p["id"] in used_data])):
        for r in rates:
            n = sum(int(math.ceil(p["samples"] * r / NATIVE_RATE)) for p in sel)
            nt = sum(int(math.ceil(p["trimmed_samples"] * r / NATIVE_RATE)) for p in sel)
            sizes[f"{sel_name}@{int(r)}"] = {"s8_bytes": n, "s8_bytes_trimmed": nt,
                                              "paula_period_pal": round(PAULA_PAL_CLOCK / r)}
    summary["paula_sizes"] = sizes
    (out / "phrases.json").write_text(json.dumps(summary, indent=1))

    print(f"bogus (whole-ROM) entries: {summary['bogus_ids']}  duplicates: {summary['dups']}")
    print(f"phrases: {len(phrases)} ({summary['unique_count']} unique)  ids {phrases[0]['id']}..{phrases[-1]['id']}  data ${hdr_end:05X}-${data_end:05X}")
    print(f"ADPCM bytes: {summary['rom_bytes_used']}  PCM samples: {summary['pcm_samples_total']} "
          f"({summary['pcm_samples_total'] / NATIVE_RATE:.1f} s at {NATIVE_RATE:.0f} Hz)")
    for k, v in sizes.items():
        print(f"  {k:>10}: 8-bit {v['s8_bytes']:>7} B  trimmed {v['s8_bytes_trimmed']:>7} B  (PAL period {v['paula_period_pal']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
