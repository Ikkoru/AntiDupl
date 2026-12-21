/*
* AntiDupl.NET Program (http://ermig1979.github.io/AntiDupl).
*
* Permission is hereby granted, free of charge, to any person obtaining a copy
* of this software and associated documentation files (the "Software"), to deal
* in the Software without restriction, including without limitation the rights
* to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
* copies of the Software, and to permit persons to whom the Software is
* furnished to do so, subject to the following conditions:
*
* The above copyright notice and this permission notice shall be included in
* all copies or substantial portions of the Software.
*
* THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
* IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
* FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
* AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
* LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
* OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
* SOFTWARE.
*/
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <map>
#include <vector>

#include "adCodecQuality.h"

namespace ad
{
    namespace
    {
        // A part of the file. Reading past its end gives zeros and is
        // remembered: the file's numbers are then not to be trusted.
        struct TBytes
        {
            const unsigned char * data;
            size_t size;

            TBytes(const unsigned char * d = NULL, size_t s = 0) : data(d), size(s) {}
            unsigned int operator[](size_t i) const { return i < size ? data[i] : 0; }
            TBytes Part(size_t from, size_t count) const
            {
                return from >= size ? TBytes() : TBytes(data + from, std::min(count, size - from));
            }
            uint64_t Number(size_t from, size_t count) const // big endian
            {
                uint64_t v = 0;
                for (size_t i = 0; i < count; ++i)
                    v = v << 8 | (*this)[from + i];
                return v;
            }
            bool Is(size_t from, const char * name) const
            {
                return size >= 4 && from <= size - 4 && std::memcmp(data + from, name, 4) == 0;
            }
        };

        // Bits, the highest of each byte first.
        class TBits
        {
        public:
            TBits(const TBytes & bytes) : m_bytes(bytes), m_pos(0), m_failed(false) {}

            unsigned int U(int n)
            {
                unsigned int v = 0;
                for (; n > 0; --n, ++m_pos)
                {
                    m_failed = m_failed || (m_pos >> 3) >= m_bytes.size;
                    v = v << 1 | (m_bytes[m_pos >> 3] >> (7 - (m_pos & 7)) & 1);
                }
                return v;
            }
            unsigned int Ue() // Exp-Golomb
            {
                int zeros = 0;
                while (!m_failed && U(1) == 0)
                    ++zeros;
                if (zeros > 31)
                    m_failed = true;
                return m_failed ? 0 : (1u << zeros) - 1 + U(zeros);
            }
            int Se()
            {
                const unsigned int v = Ue();
                return v & 1 ? int((v + 1) / 2) : -int(v / 2);
            }
            void Skip(int n) { while (n > 0) { U(std::min(n, 32)); n -= 32; } }
            void Fail() { m_failed = true; }
            bool Failed() const { return m_failed; }

        private:
            TBytes m_bytes;
            size_t m_pos;
            bool m_failed;
        };
        //---------------------------------------------------------------------
        // VP8's arithmetic decoder (RFC 6386, section 7), as far as a frame
        // header needs it: every bit at even odds.
        class TBoolDecoder
        {
        public:
            TBoolDecoder(const TBytes & bytes)
                : m_bytes(bytes), m_pos(2), m_value(bytes[0] << 8 | bytes[1]), m_range(255), m_count(0) {}

            int Bit()
            {
                const unsigned int split = 1 + (((m_range - 1) * 128) >> 8);
                const int bit = m_value >= split << 8;
                if (bit)
                {
                    m_range -= split;
                    m_value -= split << 8;
                }
                else
                    m_range = split;
                while (m_range < 128)
                {
                    m_value <<= 1;
                    m_range <<= 1;
                    if (++m_count == 8)
                    {
                        m_count = 0;
                        m_value |= m_bytes[m_pos++];
                    }
                }
                return bit;
            }
            int U(int n)
            {
                int v = 0;
                for (; n > 0; --n)
                    v = v << 1 | Bit();
                return v;
            }
            int Signed(int n)
            {
                const int v = U(n);
                return Bit() ? -v : v;
            }

        private:
            TBytes m_bytes;
            size_t m_pos;
            unsigned int m_value, m_range;
            int m_count;
        };

        // The coarsest and the finest quantiser index (0-127) of a VP8 key
        // frame's segments; false for another frame.
        bool Vp8Quantisers(const TBytes & data, int & coarsest, int & finest)
        {
            if (data.size < 12 || (data[0] & 1) || data[3] != 0x9D || data[4] != 0x01 || data[5] != 0x2A)
                return false;
            TBoolDecoder d(data.Part(10, data.size));
            d.U(2); // colour space, clamping
            bool segments = false, absolute = false;
            int values[4] = { 0 };
            if (d.Bit())
            {
                const int map = d.Bit();
                segments = d.Bit() != 0;
                if (segments)
                {
                    absolute = d.Bit() != 0;
                    for (int & value : values)
                        value = d.Bit() ? d.Signed(7) : 0;
                    for (int i = 0; i < 4; ++i)
                        if (d.Bit())
                            d.Signed(6);
                }
                for (int i = 0; map && i < 3; ++i)
                    if (d.Bit())
                        d.U(8);
            }
            d.U(1 + 6 + 3); // the loop filter
            if (d.Bit() && d.Bit())
                for (int i = 0; i < 8; ++i)
                    if (d.Bit())
                        d.Signed(6);
            d.U(2); // partitions
            const int base = d.U(7);
            coarsest = finest = base;
            for (int i = 0; segments && i < 4; ++i)
            {
                const int q = std::min(std::max(absolute ? values[i] : base + values[i], 0), 127);
                coarsest = i ? std::max(coarsest, q) : q;
                finest = i ? std::min(finest, q) : q;
            }
            return true;
        }

        // cwebp's -q behind those (libwebp's VP8SetSegmentParams): the
        // quality gives a compression c, and each segment's is c to a power
        // between 1 - x and 1 + x, by how easy its blocks are to code, where
        // x is 0.9 * strength / 100 * 127 / 128 at a strength of spatial
        // noise shaping of 50, libwebp's default. The coarsest segment is at
        // the far end. Several qualities can give one index: the middle one.
        int WebpQuality(int coarsest, int finest)
        {
            const double power = coarsest == finest ? 1.0 : 1.0 + 0.9 * 50 / 100 * 127 / 128;
            int best = 1 << 20, from = 0, to = 0;
            for (int quality = 0; quality <= 100; ++quality)
            {
                const double linear = quality < 75 ? quality / 100.0 * (2.0 / 3) : 2 * quality / 100.0 - 1;
                const int q = int(127 * (1 - pow(linear, power / 3)));
                const int error = std::abs(q - coarsest);
                if (error < best)
                    best = error, from = quality;
                if (error == best)
                    to = quality;
            }
            return (from + to + 1) / 2;
        }
        //---------------------------------------------------------------------
        // One coded part of an AVIF or HEIC picture: its bytes, and its
        // hvcC or av1C property.
        struct TItem
        {
            TBytes data, config;
            bool hevc;
        };

        // A box's content and the place after it; false at the end.
        bool NextBox(const TBytes & file, size_t & pos, size_t end, size_t & name, TBytes & content)
        {
            if (pos + 8 > end)
                return false;
            uint64_t size = file.Number(pos, 4);
            size_t head = 8;
            if (size == 1)
            {
                size = file.Number(pos + 8, 8);
                head = 16;
            }
            else if (size == 0)
                size = end - pos;
            if (size < head || size > end - pos)
                return false;
            name = pos + 4;
            content = file.Part(pos + head, size_t(size) - head);
            pos += size_t(size);
            return true;
        }

        TBytes FindBox(const TBytes & file, size_t from, const char * wanted)
        {
            size_t pos = from, name;
            TBytes content;
            while (NextBox(file, pos, file.size, name, content))
                if (file.Is(name, wanted))
                    return content;
            return TBytes();
        }

        const size_t ITEMS_MAX = 64; // tiles of a picture that are read

        // The parts the file's main picture is coded in: itself, or the
        // tiles of a grid.
        std::vector<TItem> Items(const TBytes & file)
        {
            std::vector<TItem> result;
            const TBytes meta = FindBox(file, 0, "meta");
            const TBytes pitm = FindBox(meta, 4, "pitm"), iinf = FindBox(meta, 4, "iinf"), iloc = FindBox(meta, 4, "iloc");
            const TBytes iref = FindBox(meta, 4, "iref"), iprp = FindBox(meta, 4, "iprp"), idat = FindBox(meta, 4, "idat");
            if (!pitm.size || !iinf.size || !iloc.size || !iprp.size)
                return result;
            const uint64_t primary = pitm.Number(4, pitm[0] == 0 ? 2 : 4);

            std::map<uint64_t, TBytes> kinds; // an item's four-letter type
            size_t pos = iinf[0] == 0 ? 6 : 8, name;
            TBytes box;
            while (NextBox(iinf, pos, iinf.size, name, box))
            {
                if (!iinf.Is(name, "infe") || box[0] < 2)
                    continue;
                const size_t width = box[0] == 2 ? 2 : 4;
                kinds[box.Number(4, width)] = box.Part(4 + width + 2, 4);
            }

            std::map<uint64_t, TBytes> places;
            const int version = iloc[0];
            const size_t offsetSize = iloc[4] >> 4, lengthSize = iloc[4] & 15;
            const size_t baseSize = iloc[5] >> 4, indexSize = version ? iloc[5] & 15 : 0;
            const size_t idSize = version < 2 ? 2 : 4;
            uint64_t count = iloc.Number(6, idSize);
            pos = 6 + idSize;
            for (; count > 0 && pos < iloc.size; --count)
            {
                const uint64_t item = iloc.Number(pos, idSize);
                pos += idSize;
                int method = 0;
                if (version)
                {
                    method = int(iloc.Number(pos, 2)) & 15;
                    pos += 2;
                }
                pos += 2;
                const uint64_t base = iloc.Number(pos, baseSize);
                pos += baseSize;
                uint64_t extents = iloc.Number(pos, 2);
                pos += 2;
                for (bool first = true; extents > 0 && pos < iloc.size; --extents, first = false)
                {
                    pos += indexSize;
                    const uint64_t offset = base + iloc.Number(pos, offsetSize);
                    const uint64_t length = iloc.Number(pos + offsetSize, lengthSize);
                    pos += offsetSize + lengthSize;
                    if (first && method <= 1)
                        places[item] = (method ? idat : file).Part(size_t(offset), length ? size_t(length) : file.size);
                }
            }

            std::vector<uint64_t> parts(1, primary);
            const TBytes kind = kinds[primary];
            if (kind.Is(0, "grid") || kind.Is(0, "iovl"))
            {
                parts.clear();
                const size_t width = iref[0] ? 4 : 2;
                pos = 4;
                while (NextBox(iref, pos, iref.size, name, box))
                {
                    if (!iref.Is(name, "dimg") || box.Number(0, width) != primary)
                        continue;
                    const uint64_t links = box.Number(width, 2);
                    for (uint64_t i = 0; i < links && i < ITEMS_MAX; ++i)
                        parts.push_back(box.Number(width + 2 + width * size_t(i), width));
                }
            }

            std::vector<std::pair<TBytes, bool> > configs; // by property, empty for others
            const TBytes ipco = FindBox(iprp, 0, "ipco"), ipma = FindBox(iprp, 0, "ipma");
            pos = 0;
            while (NextBox(ipco, pos, ipco.size, name, box))
            {
                const bool hevc = ipco.Is(name, "hvcC");
                configs.push_back(std::make_pair(hevc || ipco.Is(name, "av1C") ? box : TBytes(), hevc));
            }
            std::map<uint64_t, size_t> used; // an item's place in configs
            const size_t itemSize = ipma[0] < 1 ? 2 : 4, indexWidth = ipma[3] & 1 ? 2 : 1;
            count = ipma.Number(4, 4);
            pos = 8;
            for (; count > 0 && pos < ipma.size; --count)
            {
                const uint64_t item = ipma.Number(pos, itemSize);
                pos += itemSize;
                for (unsigned int n = ipma[pos++]; n > 0; --n, pos += indexWidth)
                {
                    const size_t index = size_t(ipma.Number(pos, indexWidth)) & (indexWidth == 2 ? 0x7FFF : 0x7F);
                    if (index > 0 && index <= configs.size() && configs[index - 1].first.size)
                        used[item] = index - 1;
                }
            }

            for (const uint64_t part : parts)
            {
                const auto config = used.find(part);
                const auto place = places.find(part);
                if (config == used.end() || place == places.end() || !place->second.size)
                    continue;
                const TItem item = { place->second, configs[config->second].first, configs[config->second].second };
                result.push_back(item);
            }
            return result;
        }
        //---------------------------------------------------------------------
        // An HEVC NAL unit's bytes without the emulation prevention ones.
        std::vector<unsigned char> Unescaped(const TBytes & nal)
        {
            std::vector<unsigned char> out;
            out.reserve(nal.size);
            int zeros = 0;
            for (size_t i = 0; i < nal.size; ++i)
            {
                if (zeros >= 2 && nal[i] == 3)
                {
                    zeros = 0;
                    continue;
                }
                zeros = nal[i] == 0 ? zeros + 1 : 0;
                out.push_back(nal.data[i]);
            }
            return out;
        }

        // What of the parameter sets a slice header's reading needs.
        struct THevcSets
        {
            bool sps, pps;
            unsigned int chroma, separatePlanes, adaptiveOffset;
            unsigned int outputFlag, extraBits;
            int qp;
        };

        void ReadSps(TBits & b, THevcSets & sets)
        {
            b.U(16 + 4);
            const int layers = int(b.U(3));
            b.Skip(1 + 88 + 8);
            unsigned int profile[8] = { 0 }, level[8] = { 0 };
            for (int i = 0; i < layers; ++i)
            {
                profile[i] = b.U(1);
                level[i] = b.U(1);
            }
            if (layers)
                b.U(2 * (8 - layers));
            for (int i = 0; i < layers; ++i)
                b.Skip(int(88 * profile[i] + 8 * level[i]));
            b.Ue();
            sets.chroma = b.Ue();
            sets.separatePlanes = sets.chroma == 3 ? b.U(1) : 0;
            b.Ue(); // width
            b.Ue(); // height
            if (b.U(1)) // the window shown
                for (int i = 0; i < 4; ++i)
                    b.Ue();
            for (int i = 0; i < 3; ++i) // bit depths, picture order count
                b.Ue();
            for (int i = b.U(1) ? layers + 1 : 1; i > 0; --i)
                for (int k = 0; k < 3; ++k)
                    b.Ue();
            for (int i = 0; i < 6; ++i) // block sizes
                b.Ue();
            if (b.U(1) && b.U(1)) // scaling lists
            {
                for (int size = 0; size < 4; ++size)
                {
                    for (int matrix = 0; matrix < 6; matrix += size == 3 ? 3 : 1)
                    {
                        if (!b.U(1))
                        {
                            b.Ue();
                            continue;
                        }
                        if (size > 1)
                            b.Se();
                        for (int i = std::min(64, 1 << (4 + (size << 1))); i > 0; --i)
                            b.Se();
                    }
                }
            }
            b.U(1);
            sets.adaptiveOffset = b.U(1);
            sets.sps = !b.Failed();
        }

        void ReadPps(TBits & b, THevcSets & sets)
        {
            b.U(16);
            b.Ue();
            b.Ue();
            b.U(1);
            sets.outputFlag = b.U(1);
            sets.extraBits = b.U(3);
            b.U(2);
            b.Ue();
            b.Ue();
            sets.qp = 26 + b.Se();
            sets.pps = !b.Failed();
        }

        // The QP an HEVC picture's first slice starts from.
        bool HevcQp(const TItem & item, double & qp)
        {
            const TBytes & config = item.config;
            const size_t lengthSize = (config[21] & 3) + 1;
            THevcSets sets = { false, false };
            size_t pos = 23;
            for (unsigned int arrays = config[22]; arrays > 0 && pos < config.size; --arrays)
            {
                const unsigned int kind = config[pos] & 63;
                unsigned int count = (unsigned int)config.Number(pos + 1, 2);
                pos += 3;
                for (; count > 0 && pos < config.size; --count)
                {
                    const size_t size = size_t(config.Number(pos, 2));
                    const std::vector<unsigned char> nal = Unescaped(config.Part(pos + 2, size));
                    pos += 2 + size;
                    TBits bits(TBytes(nal.data(), nal.size()));
                    if (kind == 33 && !sets.sps)
                        ReadSps(bits, sets);
                    else if (kind == 34 && !sets.pps)
                        ReadPps(bits, sets);
                }
            }
            if (!sets.sps || !sets.pps)
                return false;
            pos = 0;
            while (pos + lengthSize + 2 < item.data.size)
            {
                const size_t size = size_t(item.data.Number(pos, lengthSize));
                pos += lengthSize;
                const unsigned int kind = item.data[pos] >> 1 & 63;
                if (kind == 19 || kind == 20) // a picture that stands alone
                {
                    const std::vector<unsigned char> nal = Unescaped(item.data.Part(pos, std::min<size_t>(size, 64)));
                    TBits b(TBytes(nal.data(), nal.size()));
                    b.U(16);
                    if (!b.U(1)) // not its first slice
                        return false;
                    b.U(1);
                    b.Ue();
                    b.U(int(sets.extraBits));
                    b.Ue();
                    b.U(int(sets.outputFlag));
                    b.U(int(2 * sets.separatePlanes));
                    if (sets.adaptiveOffset)
                    {
                        b.U(1);
                        if (sets.chroma && !sets.separatePlanes)
                            b.U(1);
                    }
                    qp = sets.qp + b.Se();
                    return !b.Failed();
                }
                if (kind < 32) // another picture: its header goes on differently
                    return false;
                pos += size;
            }
            return false;
        }
        //---------------------------------------------------------------------
        // What of AV1's sequence header its frame header's reading needs.
        struct TAv1Sequence
        {
            bool read, reduced, decoderModel, equalInterval, ids, sb128, superres, mono, separateDelta, identity;
            int timeBits, removalBits, idBits, orderBits, wideBits, highBits;
            unsigned int screenTools, integerMotion; // 2: each frame says
            unsigned int width, height;
            unsigned int points, pointsWithModel;
        };

        TAv1Sequence ReadSequence(TBits & b)
        {
            TAv1Sequence s = {};
            const unsigned int profile = b.U(3);
            b.U(1);
            s.reduced = b.U(1) != 0;
            s.points = 1;
            if (s.reduced)
                b.U(5);
            else
            {
                int delayBits = 0;
                if (b.U(1)) // timing
                {
                    b.Skip(64);
                    s.equalInterval = b.U(1) != 0;
                    if (s.equalInterval)
                        b.Ue();
                    s.decoderModel = b.U(1) != 0;
                    if (s.decoderModel)
                    {
                        delayBits = int(b.U(5)) + 1;
                        b.U(32);
                        s.removalBits = int(b.U(5)) + 1;
                        s.timeBits = int(b.U(5)) + 1;
                    }
                }
                const bool display = b.U(1) != 0;
                s.points = b.U(5) + 1;
                for (unsigned int i = 0; i < s.points; ++i)
                {
                    b.U(12);
                    if (b.U(5) > 7)
                        b.U(1);
                    if (s.decoderModel && b.U(1))
                    {
                        ++s.pointsWithModel;
                        b.Skip(2 * delayBits + 1);
                    }
                    if (display && b.U(1))
                        b.U(4);
                }
            }
            s.wideBits = int(b.U(4)) + 1;
            s.highBits = int(b.U(4)) + 1;
            s.width = b.U(s.wideBits) + 1;
            s.height = b.U(s.highBits) + 1;
            if (!s.reduced)
            {
                s.ids = b.U(1) != 0;
                if (s.ids)
                {
                    const int delta = int(b.U(4)) + 2;
                    s.idBits = int(b.U(3)) + delta + 1;
                }
            }
            s.sb128 = b.U(1) != 0;
            b.U(2);
            s.screenTools = s.integerMotion = 2;
            if (!s.reduced)
            {
                b.U(4);
                const bool order = b.U(1) != 0;
                if (order)
                    b.U(2);
                s.screenTools = b.U(1) ? 2 : b.U(1);
                if (s.screenTools)
                    s.integerMotion = b.U(1) ? 2 : b.U(1);
                if (order)
                    s.orderBits = int(b.U(3)) + 1;
            }
            s.superres = b.U(1) != 0;
            b.U(2);
            // The colour configuration.
            const bool deep = b.U(1) != 0;
            const bool twelve = profile == 2 && deep && b.U(1);
            s.mono = profile != 1 && b.U(1);
            unsigned int primaries = 2, transfer = 2, matrix = 2;
            if (b.U(1))
            {
                primaries = b.U(8);
                transfer = b.U(8);
                matrix = b.U(8);
            }
            s.identity = matrix == 0;
            if (s.mono)
                b.U(1);
            else if (primaries == 1 && transfer == 13 && matrix == 0)
                s.separateDelta = b.U(1) != 0;
            else
            {
                b.U(1);
                bool halfAcross = profile == 0 || profile == 2, halfDown = profile == 0;
                if (twelve)
                {
                    halfAcross = b.U(1) != 0;
                    halfDown = halfAcross && b.U(1);
                }
                if (halfAcross && halfDown)
                    b.U(2);
                s.separateDelta = b.U(1) != 0;
            }
            s.read = !b.Failed();
            return s;
        }

        int Log2Up(unsigned int unit, unsigned int target)
        {
            int k = 0;
            while (k < 31 && unit << k < target)
                ++k;
            return k;
        }

        // Tiles of sizes of their own along one side: how many, and the
        // widest.
        unsigned int UnevenTiles(TBits & b, unsigned int total, unsigned int most, unsigned int & widest)
        {
            unsigned int start = 0, count = 0;
            widest = 0;
            for (; start < total && !b.Failed(); ++count)
            {
                const unsigned int n = std::min(total - start, most);
                unsigned int size = 1;
                if (n > 1)
                {
                    int w = 0;
                    while (n >> (w + 1))
                        ++w;
                    const unsigned int m = (1u << (w + 1)) - n;
                    unsigned int v = b.U(w);
                    if (v >= m)
                        v = (v << 1) - m + b.U(1);
                    size = v + 1;
                }
                widest = std::max(widest, size);
                start += size;
            }
            return count;
        }

        // AV1's tile_info(), to get past it.
        void SkipTiles(TBits & b, const TAv1Sequence & s, unsigned int width, unsigned int height)
        {
            const int shift = s.sb128 ? 5 : 4, size = shift + 2;
            const unsigned int cols = (2 * ((width + 7) >> 3) + (1u << shift) - 1) >> shift;
            const unsigned int rows = (2 * ((height + 7) >> 3) + (1u << shift) - 1) >> shift;
            const unsigned int mostWide = 4096 >> size, mostArea = (4096 * 2304) >> (2 * size);
            const int low = Log2Up(mostWide, cols), lowTiles = std::max(low, Log2Up(mostArea, rows * cols));
            int c = low, r = 0;
            if (b.U(1))
            {
                while (c < Log2Up(1, std::min(cols, 64u)) && b.U(1))
                    ++c;
                const unsigned int wide = (cols + (1u << c) - 1) >> c;
                c = Log2Up(1, (cols + wide - 1) / wide);
                r = std::max(lowTiles - c, 0);
                while (r < Log2Up(1, std::min(rows, 64u)) && b.U(1))
                    ++r;
                const unsigned int high = (rows + (1u << r) - 1) >> r;
                r = Log2Up(1, (rows + high - 1) / high);
            }
            else
            {
                unsigned int widest, unused;
                c = Log2Up(1, UnevenTiles(b, cols, mostWide, widest));
                const unsigned int area = lowTiles ? (rows * cols) >> (lowTiles + 1) : rows * cols;
                r = Log2Up(1, UnevenTiles(b, rows, std::max(area / std::max(widest, 1u), 1u), unused));
            }
            if (c || r)
                b.U(c + r + 2);
        }

        int ReadDelta(TBits & b)
        {
            if (!b.U(1))
                return 0;
            const int v = int(b.U(7));
            return v & 64 ? v - 128 : v;
        }

        // What a key frame's header says after its quantiser deltas: whether
        // the steps follow a quantiser matrix (coarser for the high
        // frequencies than base_q_idx says), and whether blocks may be coded
        // at another quantiser than base_q_idx, by a segment with one of its
        // own or a delta sent per superblock. A header that ends before says
        // no to what it did not reach.
        void ReadShaping(TBits & b, const TAv1Sequence & s, int base, bool & matrix, bool & differ)
        {
            matrix = b.U(1) != 0;
            if (matrix)
            {
                b.U(4);
                matrix = !b.Failed();
                b.U(4 + (s.separateDelta ? 4 : 0));
            }
            bool segment = false;
            if (b.U(1)) // segmentation: an intra frame always sends its data
            {
                const int BITS[8] = { 8 + 1, 6 + 1, 6 + 1, 6 + 1, 6 + 1, 3, 0, 0 }; // the first is the quantiser's
                for (int i = 0; i < 8; ++i)
                    for (int j = 0; j < 8; ++j)
                        if (b.U(1))
                            segment = (b.U(BITS[j]) != 0 && j == 0) || segment;
            }
            differ = segment || (base > 0 && b.U(1));
            differ = differ && !b.Failed();
        }

        // A key frame's base_q_idx, whether nothing is lost in it, and
        // ReadShaping's two.
        bool ReadFrame(TBits & b, const TAv1Sequence & s, int & base, bool & lossless, bool & matrix, bool & differ)
        {
            unsigned int screen = s.screenTools;
            bool override = false, update;
            const auto tools = [&]
            {
                update = b.U(1) == 0;
                if (screen == 2)
                    screen = b.U(1);
                if (screen && s.integerMotion == 2)
                    b.U(1);
            };
            if (s.reduced)
                tools();
            else
            {
                if (b.U(1)) // an earlier frame shown again
                    return false;
                const unsigned int kind = b.U(2);
                const bool shown = b.U(1) != 0;
                if (kind != 0 && kind != 2) // predicted from others
                    return false;
                if (shown && s.decoderModel && !s.equalInterval)
                    b.U(s.timeBits);
                if (!shown)
                    b.U(1);
                const bool key = kind == 0 && shown;
                const bool resilient = key || b.U(1);
                tools();
                if (s.ids)
                    b.U(s.idBits);
                override = b.U(1) != 0;
                b.U(s.orderBits);
                if (s.decoderModel && b.U(1))
                    for (unsigned int i = 0; i < s.pointsWithModel; ++i)
                        b.U(s.removalBits);
                const unsigned int refreshed = key ? 255 : b.U(8);
                if (refreshed != 255 && resilient && s.orderBits)
                    for (int i = 0; i < 8; ++i)
                        b.U(s.orderBits);
            }
            unsigned int width = s.width, height = s.height;
            if (override)
            {
                width = b.U(s.wideBits) + 1;
                height = b.U(s.highBits) + 1;
            }
            const unsigned int full = width;
            if (s.superres && b.U(1))
            {
                const unsigned int divisor = b.U(3) + 9;
                width = (width * 8 + divisor / 2) / divisor;
            }
            if (b.U(1))
                b.U(32);
            if (screen && full == width)
                b.U(1);
            if (!s.reduced && update)
                b.U(1);
            SkipTiles(b, s, width, height);
            base = int(b.U(8));
            bool deltas = ReadDelta(b) != 0;
            if (!s.mono)
            {
                const int count = s.separateDelta && b.U(1) ? 4 : 2;
                for (int i = 0; i < count; ++i)
                    deltas = ReadDelta(b) != 0 || deltas;
            }
            lossless = base == 0 && !deltas;
            matrix = differ = false;
            if (b.Failed())
                return false;
            ReadShaping(b, s, base, matrix, differ);
            return true;
        }

        bool Av1Quantiser(const TItem & item, int & base, bool & lossless, bool & matrix, bool & differ)
        {
            TAv1Sequence sequence = {};
            const TBytes parts[2] = { item.config.Part(4, item.config.size), item.data };
            for (const TBytes & part : parts)
            {
                for (size_t pos = 0; pos < part.size;)
                {
                    const unsigned int head = part[pos], kind = head >> 3 & 15;
                    pos += head & 4 ? 2 : 1;
                    uint64_t size = part.size - std::min(pos, part.size);
                    if (head & 2)
                    {
                        size = 0;
                        for (int shift = 0; shift < 35; shift += 7)
                        {
                            const unsigned int v = part[pos++];
                            size |= uint64_t(v & 127) << shift;
                            if (v < 128)
                                break;
                        }
                    }
                    TBits bits(part.Part(pos, size_t(size)));
                    if (kind == 1)
                        sequence = ReadSequence(bits);
                    else if ((kind == 3 || kind == 6) && sequence.read)
                    {
                        if (!ReadFrame(bits, sequence, base, lossless, matrix, differ))
                            return false;
                        // An RGB picture's other matrices round its colours.
                        lossless = lossless && (sequence.identity || sequence.mono);
                        return true;
                    }
                    pos += size_t(size);
                }
            }
            return false;
        }

        struct TPoint
        {
            double x, y;
        };

        // Along the points in order of x, level beyond their ends.
        double Along(const TPoint * points, size_t count, double x)
        {
            if (x <= points[0].x)
                return points[0].y;
            for (size_t i = 1; i < count; ++i)
                if (x <= points[i].x)
                    return points[i - 1].y + (points[i].y - points[i - 1].y) * (x - points[i - 1].x) / (points[i].x - points[i - 1].x);
            return points[count - 1].y;
        }

        // avifenc's and Pillow's quality behind AV1's base_q_idx: libavif
        // 1 with libaom, measured with codec_header.py on files saved at
        // each, the same for every picture.
        const TPoint AVIF_QUALITY[] = {
            { 0, 100 }, { 16, 95 }, { 32, 90 }, { 48, 85 }, { 60, 80 }, { 76, 75 }, { 92, 70 }, { 120, 60 }, { 148, 50 },
            { 172, 40 }, { 196, 30 }, { 216, 20 }, { 236, 10 }, { 255, 0 }
        };
    }

    int GetCodecQuality(adImageType type, const unsigned char * data, size_t size, bool & lossless, int & kind)
    {
        lossless = false;
        kind = 0;
        const TBytes file(data, size);
        if (type == AD_IMAGE_WEBP)
        {
            int coarsest, finest;
            return Vp8Quantisers(file, coarsest, finest) ? std::max(1, WebpQuality(coarsest, finest)) : 0;
        }
        const std::vector<TItem> items = Items(file);
        double sum = 0;
        size_t count = 0, withoutLoss = 0;
        bool hevc = false, matrix = false, differ = false;
        for (const TItem & item : items)
        {
            double qp = 0;
            if (item.hevc)
            {
                if (!HevcQp(item, qp))
                    return 0;
                hevc = true;
            }
            else
            {
                int base;
                bool none, differs;
                if (!Av1Quantiser(item, base, none, matrix, differs))
                    return 0;
                qp = base;
                withoutLoss += none;
                differ = differ || differs;
            }
            sum += qp;
            ++count;
        }
        if (count == 0)
            return 0;
        lossless = withoutLoss == count;
        if (!hevc && !lossless)
            kind = (matrix ? AD_AVIF_MATRIX : 0) | (differ ? AD_AVIF_BLOCKS : 0);
        const double quality = hevc ? 100 - 2 * sum / count :
            Along(AVIF_QUALITY, sizeof(AVIF_QUALITY) / sizeof(AVIF_QUALITY[0]), sum / count);
        return int(std::min(std::max(quality, 1.0), 100.0) + 0.5);
    }
}
