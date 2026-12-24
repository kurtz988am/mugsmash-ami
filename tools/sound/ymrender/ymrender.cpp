// ymrender: render a YM2151 register-write schedule to a WAV with ymfm (tools/ext/ymfm).
//
// Usage: ymrender [-c clock_hz] [-s] in.txt out.wav
//   -c  chip clock in Hz (default 3579545, docs/analysis/sound.md 3.1)
//   -s  stereo output (default: mono, (L+R)/2)
// Output rate: clock / 64 (the chip's native rate, 55,930 Hz at the default clock), 16-bit PCM.
//
// Schedule format (text, one write per line, times non-decreasing):
//   <sample> <reg> <value>
//   sample = time in YM output samples (integer, from 0); reg, value = 0-255, decimal or 0x.. hex.
//   The write happens before that sample is generated. Blank lines and lines starting with '#'
//   are ignored. A line "end <sample>" sets the total length (default: last write + 1 s).
#include "ymfm_opm.h"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

struct Write { uint64_t t; uint8_t reg, val; };

static void put16(FILE *f, uint16_t v) { fputc(v & 0xff, f); fputc(v >> 8, f); }
static void put32(FILE *f, uint32_t v) { put16(f, v & 0xffff); put16(f, v >> 16); }

int main(int argc, char **argv) {
	uint32_t clock = 3579545; bool stereo = false; int a = 1;
	for (; a < argc && argv[a][0] == '-'; a++) {
		if (!strcmp(argv[a], "-c") && a + 1 < argc) clock = (uint32_t)strtoul(argv[++a], nullptr, 0);
		else if (!strcmp(argv[a], "-s")) stereo = true;
		else { fprintf(stderr, "unknown option %s\n", argv[a]); return 2; }
	}
	if (argc - a != 2) { fprintf(stderr, "usage: ymrender [-c clock] [-s] in.txt out.wav\n"); return 2; }
	FILE *in = fopen(argv[a], "r");
	if (!in) { perror(argv[a]); return 1; }
	std::vector<Write> w; uint64_t end = 0; bool have_end = false;
	char line[256]; int ln = 0;
	while (fgets(line, sizeof line, in)) {
		ln++;
		char *p = line; while (*p == ' ' || *p == '\t') p++;
		if (!*p || *p == '#' || *p == '\n' || *p == '\r') continue;
		if (!strncmp(p, "end", 3)) { end = strtoull(p + 3, nullptr, 0); have_end = true; continue; }
		char *q; Write x;
		x.t = strtoull(p, &q, 0); unsigned long r = strtoul(q, &q, 0); unsigned long v = strtoul(q, &q, 0);
		if (r > 255 || v > 255 || (!w.empty() && x.t < w.back().t)) {
			fprintf(stderr, "%s:%d: bad line\n", argv[a], ln); return 1;
		}
		x.reg = (uint8_t)r; x.val = (uint8_t)v; w.push_back(x);
	}
	fclose(in);
	ymfm::ymfm_interface intf;
	ymfm::ym2151 chip(intf);
	uint32_t rate = chip.sample_rate(clock);
	if (!have_end) end = (w.empty() ? 0 : w.back().t + 1) + rate;
	chip.reset();
	int ch = stereo ? 2 : 1;
	FILE *out = fopen(argv[a + 1], "wb");
	if (!out) { perror(argv[a + 1]); return 1; }
	uint32_t bytes = (uint32_t)(end * ch * 2);
	fwrite("RIFF", 1, 4, out); put32(out, 36 + bytes); fwrite("WAVEfmt ", 1, 8, out);
	put32(out, 16); put16(out, 1); put16(out, ch); put32(out, rate); put32(out, rate * ch * 2);
	put16(out, ch * 2); put16(out, 16); fwrite("data", 1, 4, out); put32(out, bytes);
	size_t wi = 0; ymfm::ym2151::output_data o;
	for (uint64_t t = 0; t < end; t++) {
		while (wi < w.size() && w[wi].t <= t) {
			chip.write_address(w[wi].reg); chip.write_data(w[wi].val); wi++;
		}
		chip.generate(&o, 1);
		int32_t l = o.data[0], r = o.data[1];
		auto clip = [](int32_t s) { return (uint16_t)(int16_t)(s < -32768 ? -32768 : s > 32767 ? 32767 : s); };
		if (stereo) { put16(out, clip(l)); put16(out, clip(r)); }
		else put16(out, clip((l + r) / 2));
	}
	fclose(out);
	fprintf(stderr, "ymrender: %zu writes, %llu samples at %u Hz\n", w.size(), (unsigned long long)end, rate);
	return 0;
}
