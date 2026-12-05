#pragma once
// The PlayStation's own movies (GameData/PS1/Movies/<name>.STR, the disc's raw 2352-byte sectors), played by the game itself:
// no FFmpeg. Written from the formats' public descriptions:
//  - video: STR v2 frames, split over sectors (header 0x0160 0x8001, chunk, chunk count, frame, size, width, height),
//    each frame the MDEC bitstream - per 16x16 macroblock (in columns) Cr, Cb and four Y 8x8 blocks, each a 10-bit DC
//    then run/level pairs in MPEG-1's DCT coefficient code (ISO/IEC 11172-2 table B.14), dequantized with the MDEC's
//    default intra table and the frame's scale, then an 8x8 inverse DCT and YCbCr to RGB;
//  - audio: CD-XA ADPCM (18 sound groups a sector, 4- or 8-bit, mono or stereo, 37.8 or 18.9 kHz).
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <vector>

class ExplorerStr {
public:
    unsigned width = 0, height = 0, rateNum = 0, rateDen = 0, sectors = 0, audioRate = 0;
    std::vector<short> audio;   // interleaved stereo at audioRate, starting at the movie's first sector (silence before)

    bool load(const std::filesystem::path& path) {
        std::ifstream in(path, std::ios::binary | std::ios::ate); if (!in) return false;
        const auto size = size_t(in.tellg()); if (!size || size % 2352) return false;
        std::vector<unsigned char> data(size); in.seekg(0); if (!in.read(reinterpret_cast<char*>(data.data()), std::streamsize(size))) return false;
        return parse(data);
    }
    bool parse(const std::vector<unsigned char>& data) {
        frames.clear(); stream.clear(); audio.clear(); width = height = 0; sectors = unsigned(data.size() / 2352);
        std::vector<unsigned> starts; std::array<int, 2> history[2]{}; int audioStart = -1; bool open = false;
        for (unsigned s = 0; s < sectors; ++s) {
            const unsigned char* p = data.data() + size_t(s) * 2352; const unsigned submode = p[18];
            if (submode & 4) {   // XA audio
                if (audioStart < 0) { audioStart = int(s); audioRate = (p[19] & 4) ? 18900 : 37800; }
                decodeXa(p + 24, p[19], history); continue;
            }
            if (!(p[24] == 0x60 && p[25] == 0x01 && p[26] == 0x01 && p[27] == 0x80)) continue;   // not a video sector
            const unsigned chunk = u16(p + 28), w = u16(p + 40), h = u16(p + 42);
            if (!w || !h || w > 640 || h > 480) continue;
            if (chunk == 0) { starts.push_back(s); frames.push_back({stream.size(), 0}); open = true; if (!width) { width = w; height = h; } }
            if (!open) continue;
            stream.insert(stream.end(), p + 56, p + 56 + 2016); frames.back().size += 2016;
        }
        if (frames.empty() || !width) return false;
        // The frame rate, from the sectors between frames (150 sectors a second at double speed): 15 or 30 fps.
        std::vector<unsigned> gaps; for (size_t i = 1; i < starts.size(); ++i) gaps.push_back(starts[i] - starts[i - 1]);
        unsigned cadence = 10; if (!gaps.empty()) { std::nth_element(gaps.begin(), gaps.begin() + gaps.size() / 2, gaps.end()); cadence = std::max(1u, gaps[gaps.size() / 2]); }
        const unsigned divisor = gcd(150, cadence); rateNum = 150 / divisor; rateDen = cadence / divisor;
        if (audioStart > 0 && !audio.empty()) audio.insert(audio.begin(), size_t(std::lround(audioStart * double(audioRate) / 150)) * 2, short(0));
        return true;
    }
    unsigned frameCount() const { return unsigned(frames.size()); }
    // One frame as 0xAARRGGBB pixels (width x height).
    bool decode(unsigned index, std::vector<unsigned>& pixels) const {
        if (index >= frames.size()) return false;
        const auto& f = frames[index]; const unsigned char* d = stream.data() + f.offset; const size_t n = f.size;
        if (n < 8 || u16(d + 2) != 0x3800 || u16(d + 6) != 2) return false;
        const int q = u16(d + 4); Bits bits{d, n, 64};
        const unsigned mbw = (width + 15) / 16, mbh = (height + 15) / 16, pw = mbw * 16, ph = mbh * 16;
        luma.assign(size_t(pw) * ph, 0); cb.assign(size_t(pw / 2) * (ph / 2), 0); cr.assign(cb.size(), 0);
        std::array<int, 64> block{}; std::array<unsigned char, 64> out{};
        for (unsigned mx = 0; mx < mbw; ++mx) for (unsigned my = 0; my < mbh; ++my)
            for (int b = 0; b < 6; ++b) {   // Cr, Cb, then Y top-left, top-right, bottom-left, bottom-right
                if (!readBlock(bits, q, block)) return false;
                idct(block, out);
                unsigned char* plane; unsigned stride, x, y;
                if (b < 2) { plane = (b == 0 ? cr : cb).data(); stride = pw / 2; x = mx * 8; y = my * 8; }
                else { plane = luma.data(); stride = pw; x = mx * 16 + ((b - 2) & 1) * 8; y = my * 16 + ((b - 2) >> 1) * 8; }
                for (unsigned r = 0; r < 8; ++r) std::memcpy(plane + size_t(y + r) * stride + x, out.data() + r * 8, 8);
            }
        pixels.resize(size_t(width) * height);
        const unsigned cs = pw / 2;
        for (unsigned y = 0; y < height; ++y) for (unsigned x = 0; x < width; ++x) {
            // chroma between its samples (each covers 2x2 luma pixels, centred between them)
            const double fx = std::max(0., (x - .5) / 2), fy = std::max(0., (y - .5) / 2);
            const unsigned x0 = std::min(unsigned(fx), cs - 1), y0 = std::min(unsigned(fy), ph / 2 - 1), x1 = std::min(x0 + 1, cs - 1), y1 = std::min(y0 + 1, ph / 2 - 1);
            const double ax = fx - x0, ay = fy - y0;
            auto sample = [&](const std::vector<unsigned char>& c) { return (c[y0 * cs + x0] * (1 - ax) + c[y0 * cs + x1] * ax) * (1 - ay) + (c[y1 * cs + x0] * (1 - ax) + c[y1 * cs + x1] * ax) * ay - 128; };
            const double l = luma[size_t(y) * pw + x], u = sample(cb), v = sample(cr);
            auto clamp = [](double c) { return unsigned(std::clamp(std::lround(c), 0L, 255L)); };
            pixels[size_t(y) * width + x] = 0xff000000u | (clamp(l + 1.402 * v) << 16) | (clamp(l - .344136 * u - .714136 * v) << 8) | clamp(l + 1.772 * u);
        }
        return true;
    }

private:
    struct Frame { size_t offset, size; };
    std::vector<Frame> frames; std::vector<unsigned char> stream;
    mutable std::vector<unsigned char> luma, cb, cr;
    static unsigned u16(const unsigned char* p) { return unsigned(p[0]) | (unsigned(p[1]) << 8); }
    static unsigned gcd(unsigned a, unsigned b) { while (b) { const unsigned t = a % b; a = b; b = t; } return a; }

    // The bitstream: 16-bit little-endian words, read from their top bit down.
    struct Bits {
        const unsigned char* data; size_t size; size_t pos;   // pos in bits
        unsigned bit(size_t at) const { const size_t word = at / 16 * 2; if (word + 1 >= size) return 0; const unsigned w = u16(data + word); return (w >> (15 - at % 16)) & 1; }
        unsigned peek(unsigned n) const { unsigned v = 0; for (unsigned i = 0; i < n; ++i) v = (v << 1) | bit(pos + i); return v; }
        unsigned get(unsigned n) { const unsigned v = peek(n); pos += n; return v; }
        int sget(unsigned n) { const unsigned v = get(n); return (v & (1u << (n - 1))) ? int(v) - int(1u << n) : int(v); }
        bool ended() const { return pos / 16 * 2 + 1 >= size; }
    };
    // MPEG-1 DCT coefficient codes (table B.14, without the first-coefficient form): code, length, run, level.
    struct Code { unsigned short code; unsigned char length, run, level; };
    static constexpr Code codes[] = {{3,2,0,1},{4,4,0,2},{5,5,0,3},{6,7,0,4},{38,8,0,5},{33,8,0,6},{10,10,0,7},{29,12,0,8},{24,12,0,9},{19,12,0,10},{16,12,0,11},{26,13,0,12},{25,13,0,13},{24,13,0,14},{23,13,0,15},{31,14,0,16},{30,14,0,17},{29,14,0,18},{28,14,0,19},{27,14,0,20},{26,14,0,21},{25,14,0,22},{24,14,0,23},{23,14,0,24},{22,14,0,25},{21,14,0,26},{20,14,0,27},{19,14,0,28},{18,14,0,29},{17,14,0,30},{16,14,0,31},{24,15,0,32},{23,15,0,33},{22,15,0,34},{21,15,0,35},{20,15,0,36},{19,15,0,37},{18,15,0,38},{17,15,0,39},{16,15,0,40},{3,3,1,1},{6,6,1,2},{37,8,1,3},{12,10,1,4},{27,12,1,5},{22,13,1,6},{21,13,1,7},{31,15,1,8},{30,15,1,9},{29,15,1,10},{28,15,1,11},{27,15,1,12},{26,15,1,13},{25,15,1,14},{19,16,1,15},{18,16,1,16},{17,16,1,17},{16,16,1,18},{5,4,2,1},{4,7,2,2},{11,10,2,3},{20,12,2,4},{20,13,2,5},{7,5,3,1},{36,8,3,2},{28,12,3,3},{19,13,3,4},{6,5,4,1},{15,10,4,2},{18,12,4,3},{7,6,5,1},{9,10,5,2},{18,13,5,3},{5,6,6,1},{30,12,6,2},{20,16,6,3},{4,6,7,1},{21,12,7,2},{7,7,8,1},{17,12,8,2},{5,7,9,1},{17,13,9,2},{39,8,10,1},{16,13,10,2},{35,8,11,1},{26,16,11,2},{34,8,12,1},{25,16,12,2},{32,8,13,1},{24,16,13,2},{14,10,14,1},{23,16,14,2},{13,10,15,1},{22,16,15,2},{8,10,16,1},{21,16,16,2},{31,12,17,1},{26,12,18,1},{25,12,19,1},{23,12,20,1},{22,12,21,1},{31,13,22,1},{30,13,23,1},{29,13,24,1},{28,13,25,1},{27,13,26,1},{31,16,27,1},{30,16,28,1},{29,16,29,1},{28,16,30,1},{27,16,31,1}};
    // Lookup by the next 16 bits: index into codes, 0xfe end of block ("10"), 0xfd escape ("000001"), 0xff invalid.
    struct Lookup { std::array<unsigned char, 65536> index; std::array<unsigned char, 65536> length;
        Lookup() { index.fill(0xff); length.fill(0);
            auto put = [&](unsigned code, unsigned len, unsigned char value) { for (unsigned v = code << (16 - len); v < (code + 1) << (16 - len); ++v) { index[v] = value; length[v] = (unsigned char)len; } };
            for (unsigned i = 0; i < std::size(codes); ++i) put(codes[i].code, codes[i].length, (unsigned char)i);
            put(2, 2, 0xfe); put(1, 6, 0xfd); } };
    static const Lookup& lookup() { static const Lookup table; return table; }
    static constexpr std::array<unsigned char, 64> quant{2,16,19,22,26,27,29,34,16,16,22,24,27,29,34,37,19,22,26,27,29,34,34,38,22,22,26,27,29,34,37,40,22,26,27,29,32,35,40,48,26,27,29,32,35,40,48,58,26,27,29,34,38,46,56,69,27,29,35,38,46,56,69,83};
    static constexpr std::array<unsigned char, 64> zigzag{0,1,8,16,9,2,3,10,17,24,32,25,18,11,4,5,12,19,26,33,40,48,41,34,27,20,13,6,7,14,21,28,35,42,49,56,57,50,43,36,29,22,15,23,30,37,44,51,58,59,52,45,38,31,39,46,53,60,61,54,47,55,62,63};

    static bool readBlock(Bits& bits, int q, std::array<int, 64>& block) {
        block.fill(0); if (bits.ended()) return false;
        block[0] = bits.sget(10) * quant[0];
        const auto& table = lookup(); int i = 0;
        for (;;) {
            const unsigned next = bits.peek(16), token = table.index[next];
            if (token == 0xff) return false;
            bits.pos += table.length[next];
            if (token == 0xfe) return true;
            int run, level;
            if (token == 0xfd) { run = int(bits.get(6)); level = bits.sget(10); }
            else { run = codes[token].run; level = codes[token].level; if (bits.get(1)) level = -level; }
            i += run + 1; if (i > 63) return false;
            const int z = zigzag[i], magnitude = (std::abs(level) * q * quant[z] + 4) >> 3;
            block[z] = level < 0 ? -magnitude : magnitude;
        }
    }
    static void idct(const std::array<int, 64>& in, std::array<unsigned char, 64>& out) {
        static const auto c = [] { std::array<double, 64> m{}; for (int x = 0; x < 8; ++x) for (int u = 0; u < 8; ++u) m[x * 8 + u] = .5 * (u ? 1 : std::sqrt(.5)) * std::cos((2 * x + 1) * u * 3.14159265358979323846 / 16); return m; }();
        std::array<double, 64> t{};
        for (int v = 0; v < 8; ++v) for (int x = 0; x < 8; ++x) { double s = 0; for (int u = 0; u < 8; ++u) s += in[v * 8 + u] * c[x * 8 + u]; t[v * 8 + x] = s; }
        for (int y = 0; y < 8; ++y) for (int x = 0; x < 8; ++x) { double s = 0; for (int v = 0; v < 8; ++v) s += c[y * 8 + v] * t[v * 8 + x];
            out[y * 8 + x] = (unsigned char)std::clamp(std::lround(s + 128), 0L, 255L); }
    }

    // CD-XA ADPCM, one sector's 18 sound groups. coding: bit 0 stereo, bit 2 18.9 kHz, bit 4 8-bit.
    void decodeXa(const unsigned char* p, unsigned coding, std::array<int, 2> (&history)[2]) {
        static constexpr int k0[] = {0, 60, 115, 98}, k1[] = {0, 0, -52, -55};
        const bool stereo = coding & 1, eight = coding & 16; const unsigned units = eight ? 4 : 8;
        for (unsigned g = 0; g < 18; ++g) {
            const unsigned char* group = p + g * 128;
            std::array<std::array<short, 28>, 8> decoded{};
            for (unsigned u = 0; u < units; ++u) {
                const unsigned header = group[4 + u], shift = std::min(header & 15u, 12u), filter = (header >> 4) & 3, ch = stereo ? (u & 1) : 0;
                auto& h = history[ch];
                for (unsigned j = 0; j < 28; ++j) {
                    int raw = eight ? int(short(group[16 + j * 4 + u] << 8)) : int(short((group[16 + j * 4 + u / 2] >> ((u & 1) * 4)) << 12));
                    int s = (raw >> shift) + ((h[0] * k0[filter] + h[1] * k1[filter] + 32) >> 6);
                    s = std::clamp(s, -32768, 32767); h[1] = h[0]; h[0] = s; decoded[u][j] = short(s);
                }
            }
            if (stereo) for (unsigned u = 0; u + 1 < units; u += 2) for (unsigned j = 0; j < 28; ++j) { audio.push_back(decoded[u][j]); audio.push_back(decoded[u + 1][j]); }
            else for (unsigned u = 0; u < units; ++u) for (unsigned j = 0; j < 28; ++j) { audio.push_back(decoded[u][j]); audio.push_back(decoded[u][j]); }
        }
    }
};
