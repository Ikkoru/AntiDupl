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
#include <cstring>
#include <limits>
#include <vector>

#include "adJxlQuality.h"

// The field layouts follow libjxl's fields.cc, headers.cc, image_metadata.cc,
// color_encoding_internal.cc, frame_header.cc, loop_filter.cc, toc.cc,
// quant_weights.cc and quantizer.cc; the entropy decoder its dec_ans.cc,
// dec_huffman.cc and dec_context_map.cc; a modular frame's trees and
// transforms its dec_ma.cc, encoding.h and transform.h.
//
// Three things lie between the headers and the quantiser as entropy-coded
// data with no length in bytes: an ICC profile stream after the image
// header, the permutation of a permuted table of contents, and patches and
// splines at the start of a frame's first section. They are decoded only to
// find where they end.
//
// Of the frame that is described, when it is modular, the tree at the start
// of each section's stream and the transforms are read too: a tree that
// divides values, or a palette of differences, is how a modular frame loses
// data, and nothing before them in the file shows it.

namespace ad
{
    namespace
    {
        // Thrown where the reader cannot go on. reason is a literal.
        struct TStop
        {
            const char * reason;
        };

        [[noreturn]] void Stop(const char * reason)
        {
            throw TStop{ reason };
        }

        const char * const ENDS = "data ends inside a header";

        // What the entropy decoder may still do. A few bits can ask for
        // thousands of table entries or millions of copied values, so every
        // entry made and every value decoded is counted against an
        // allowance: WORK_BASE and WORK_PER_BYTE for each byte of the file,
        // up to WORK_MAX, which bounds the time one file can take. libjxl's
        // decoder (icc_codec.cc) gives up on an ICC stream that decodes to
        // more than 256 values for each of its bytes, so no profile it
        // accepts is refused for its length below WORK_MAX.
        struct TWork
        {
            uint64_t left;

            void Spend(uint64_t units)
            {
                if (units > left)
                    Stop("more entropy-coded work than the file's size allows");
                left -= units;
            }
        };

        const uint64_t WORK_BASE = uint64_t(1) << 20;
        const uint64_t WORK_PER_BYTE = 256;
        const uint64_t WORK_MAX = uint64_t(1) << 24;

        int BitLength(uint64_t value)
        {
            int length = 0;
            for (; value; value >>= 1)
                ++length;
            return length;
        }

        int CeilLog2(uint64_t value) // value >= 1
        {
            return BitLength(value - 1);
        }

        uint64_t CeilDiv(uint64_t a, uint64_t b)
        {
            return a / b + (a % b ? 1 : 0);
        }

        // One of the four ways a U32 field stores its value: a constant, or
        // so many bits plus an offset.
        struct TDist
        {
            int bits;
            uint32_t offset;
        };

        TDist Val(uint32_t value)
        {
            return TDist{ 0, value };
        }

        TDist BitsOffset(int bits, uint32_t offset = 0)
        {
            return TDist{ bits, offset };
        }

        // Bit fields, least significant bit first.
        class TBitReader
        {
        public:
            TBitReader(const unsigned char * data, uint64_t size, uint64_t bytePos)
                : m_data(data), m_bytes(size), m_bits(size * 8), m_pos(bytePos * 8)
            {
            }

            uint32_t Bits(int count) // 0 to 32
            {
                if (count == 0)
                    return 0;
                if (m_pos > m_bits || uint64_t(count) > m_bits - m_pos)
                    Stop(ENDS);
                const uint64_t first = m_pos >> 3, last = (m_pos + count - 1) >> 3;
                uint64_t value = 0;
                for (uint64_t i = last + 1; i-- > first;)
                    value = value << 8 | m_data[i];
                value >>= m_pos & 7;
                m_pos += count;
                return uint32_t(value & ((uint64_t(1) << count) - 1));
            }

            // The next bits without taking them; zeros past the end. Up to
            // 15 bits.
            uint32_t Peek(int count) const
            {
                const uint64_t first = m_pos >> 3;
                uint32_t value = 0;
                for (int i = 2; i >= 0; --i)
                    value = value << 8 | (first < m_bytes && uint64_t(i) < m_bytes - first ? m_data[first + i] : 0u);
                return (value >> (m_pos & 7)) & ((1u << count) - 1);
            }

            void Skip(uint64_t count)
            {
                if (m_pos > m_bits || count > m_bits - m_pos)
                    Stop(ENDS);
                m_pos += count;
            }

            bool Bool()
            {
                return Bits(1) == 1;
            }

            uint64_t U32(TDist d0, TDist d1, TDist d2, TDist d3)
            {
                const TDist d[4] = { d0, d1, d2, d3 };
                const TDist & chosen = d[Bits(2)];
                return uint64_t(Bits(chosen.bits)) + chosen.offset;
            }

            uint64_t U64()
            {
                switch (Bits(2))
                {
                case 0: return 0;
                case 1: return 1 + Bits(4);
                case 2: return 17 + Bits(8);
                }
                uint64_t value = Bits(12);
                for (int shift = 12; Bits(1);)
                {
                    if (shift == 60)
                    {
                        value |= uint64_t(Bits(4)) << shift;
                        break;
                    }
                    value |= uint64_t(Bits(8)) << shift;
                    shift += 8;
                }
                return value;
            }

            uint64_t Enum()
            {
                return U32(Val(0), Val(1), BitsOffset(4, 2), BitsOffset(6, 18));
            }

            // An IEEE half-precision float.
            double F16()
            {
                const uint32_t half = Bits(16);
                const int exponent = (half >> 10) & 31;
                const uint32_t mantissa = half & 1023;
                double value;
                if (exponent == 0)
                    value = std::ldexp(double(mantissa), -24);
                else if (exponent == 31)
                    value = mantissa ? std::numeric_limits<double>::quiet_NaN() : std::numeric_limits<double>::infinity();
                else
                    value = std::ldexp(double(mantissa + 1024), exponent - 25);
                return half & 0x8000 ? -value : value;
            }

            void Name()
            {
                Skip(8 * U32(Val(0), BitsOffset(4), BitsOffset(5, 16), BitsOffset(10, 48)));
            }

            // The fields a later format version appended to a bundle.
            void Extensions()
            {
                uint64_t total = 0;
                bool beyond = false;
                for (uint64_t present = U64(); present; present &= present - 1)
                {
                    const uint64_t bits = U64();
                    if (bits > std::numeric_limits<uint64_t>::max() - total)
                        beyond = true;
                    else
                        total += bits;
                }
                if (beyond)
                    Stop(ENDS);
                Skip(total);
            }

            void ToByteBoundary()
            {
                m_pos = (m_pos + 7) & ~uint64_t(7);
            }

            uint64_t BytePos() const
            {
                return m_pos >> 3;
            }

            uint64_t BitsLeft() const
            {
                return m_pos < m_bits ? m_bits - m_pos : 0;
            }

        private:
            const unsigned char * m_data;
            uint64_t m_bytes, m_bits, m_pos;
        };

        //---------------------------------------------------------------------
        // The entropy decoder.

        const int ANS_TABLE_BITS = 12;
        const int ANS_TABLE_SIZE = 1 << ANS_TABLE_BITS;
        const uint64_t ANS_FINAL_STATE = 0x13 << 16;
        const int PREFIX_MAX_BITS = 15;
        const uint64_t LZ77_WINDOW = uint64_t(1) << 20;
        const size_t HISTORY_BLOCK = 1 << 12;

        // A code of a fixed table: how many bits it takes, and what it means.
        struct TFixed
        {
            int bits;
            int value;
        };

        // The order in which the code-length code's own lengths are stored.
        const int CODE_LENGTH_ORDER[18] = { 1, 2, 3, 4, 0, 5, 17, 6, 16, 7, 8, 9, 10, 11, 12, 13, 14, 15 };
        // The fixed prefix code for those lengths, by the next 4 bits.
        const TFixed CODE_LENGTH_LENGTHS[16] = {
            { 2, 0 }, { 2, 4 }, { 2, 3 }, { 3, 2 }, { 2, 0 }, { 2, 4 }, { 2, 3 }, { 4, 1 },
            { 2, 0 }, { 2, 4 }, { 2, 3 }, { 3, 2 }, { 2, 0 }, { 2, 4 }, { 2, 3 }, { 4, 5 } };
        // The fixed prefix code for an ANS histogram's log-counts, by the
        // next 7 bits: by the low 4, except where these are 1, and then by
        // the 3 above.
        const TFixed LOGCOUNT_LOW[16] = {
            { 3, 10 }, { 0, 0 }, { 3, 7 }, { 4, 3 }, { 3, 6 }, { 3, 8 }, { 3, 9 }, { 4, 5 },
            { 3, 10 }, { 4, 4 }, { 3, 7 }, { 4, 1 }, { 3, 6 }, { 3, 8 }, { 3, 9 }, { 4, 2 } };
        const TFixed LOGCOUNT_HIGH[8] = {
            { 7, 12 }, { 5, 0 }, { 6, 11 }, { 5, 0 }, { 7, 13 }, { 5, 0 }, { 6, 11 }, { 5, 0 } };
        const int LOGCOUNT_REPEAT = ANS_TABLE_BITS + 1;

        // libjxl's DecodeVarLenUint8 (3 length bits) and Uint16 (4).
        uint32_t ReadVarLen(TBitReader & br, int lengthBits)
        {
            if (!br.Bool())
                return 0;
            const int count = int(br.Bits(lengthBits));
            return count ? br.Bits(count) + (1u << count) : 1;
        }

        // How a token becomes an integer: tokens below 1 << split stand for
        // themselves, the others carry some of the integer's top and bottom
        // bits and say how many bits follow in between.
        struct TUintConfig
        {
            int split, msb, lsb;
        };

        TUintConfig ReadUintConfig(TBitReader & br, int logAlphabetSize)
        {
            TUintConfig config = { 0, 0, 0 };
            config.split = int(br.Bits(CeilLog2(logAlphabetSize + 1)));
            if (config.split != logAlphabetSize)
            {
                config.msb = int(br.Bits(CeilLog2(config.split + 1)));
                if (config.msb > config.split)
                    Stop("invalid hybrid integer configuration");
                config.lsb = int(br.Bits(CeilLog2(config.split - config.msb + 1)));
            }
            if (config.msb + config.lsb > config.split)
                Stop("invalid hybrid integer configuration");
            return config;
        }

        // At most 62 bits: 16 from the token's top, 31 read, 15 from its
        // bottom.
        uint64_t ReadHybridUint(TBitReader & br, const TUintConfig & config, uint32_t token)
        {
            const uint32_t splitToken = 1u << config.split;
            if (token < splitToken)
                return token;
            const int count = (config.split - config.msb - config.lsb + int((token - splitToken) >> (config.msb + config.lsb))) & 31;
            const uint64_t low = token & ((1u << config.lsb) - 1);
            token >>= config.lsb;
            const uint64_t high = (1u << config.msb) | (token & ((1u << config.msb) - 1));
            return (((high << count) | br.Bits(count)) << config.lsb) | low;
        }

        // A prefix code whose codes are given in canonical order: by length,
        // each the one before plus one. They are matched least significant
        // bit first, as in Brotli.
        class TPrefixCode
        {
        public:
            TPrefixCode() : m_counts(), m_first(-1), m_single(0)
            {
            }

            void Add(int symbol, int length)
            {
                if (m_first < 0)
                    m_first = symbol;
                if (length)
                {
                    m_symbols.push_back(uint16_t(symbol));
                    ++m_counts[length];
                }
            }

            // With fewer than two codes nothing is read: the symbol is the
            // one that has a code, or the first given.
            void End()
            {
                m_single = m_symbols.size() > 1 ? -1 : m_symbols.empty() ? m_first : m_symbols[0];
            }

            // The canonical code of these lengths: symbols by length, then
            // by number. Lengths are 0, for no code, to PREFIX_MAX_BITS.
            void FromLengths(const unsigned char * lengths, size_t size)
            {
                size_t place[PREFIX_MAX_BITS + 2] = {};
                for (size_t symbol = 0; symbol < size; ++symbol)
                    if (lengths[symbol])
                        ++place[lengths[symbol] + 1];
                for (int length = 1; length <= PREFIX_MAX_BITS; ++length)
                {
                    m_counts[length] = uint32_t(place[length + 1]);
                    place[length + 1] += place[length];
                }
                m_symbols.resize(place[PREFIX_MAX_BITS + 1]);
                for (size_t symbol = 0; symbol < size; ++symbol)
                    if (lengths[symbol])
                        m_symbols[place[lengths[symbol]]++] = uint16_t(symbol);
                m_first = 0;
                End();
            }

            uint32_t Read(TBitReader & br) const
            {
                if (m_single >= 0)
                    return uint32_t(m_single);
                const uint32_t window = br.Peek(PREFIX_MAX_BITS);
                int64_t code = 0, first = 0;
                size_t index = 0;
                for (int length = 1; length <= PREFIX_MAX_BITS; ++length)
                {
                    code |= (window >> (length - 1)) & 1;
                    const int64_t count = m_counts[length];
                    if (code - first < count && code >= first)
                    {
                        br.Skip(uint64_t(length));
                        return m_symbols[index + size_t(code - first)];
                    }
                    index += size_t(count);
                    first = (first + count) << 1;
                    code <<= 1;
                }
                Stop("invalid prefix code");
            }

        private:
            std::vector<uint16_t> m_symbols;
            uint32_t m_counts[PREFIX_MAX_BITS + 1];
            int m_first, m_single;
        };

        // A prefix code as the stream stores it (libjxl's
        // HuffmanDecodingData): only complete codes pass, so Read always
        // finds a symbol.
        void ReadPrefixCode(TBitReader & br, uint32_t alphabetSize, TWork & work, TPrefixCode & code)
        {
            if (alphabetSize == 1)
            {
                code.Add(0, 0);
                code.End();
                return;
            }
            const uint32_t kind = br.Bits(2);
            if (kind == 1)
            {
                const int symbolBits = BitLength(alphabetSize - 1);
                const int count = int(br.Bits(2)) + 1;
                uint32_t symbols[4];
                for (int i = 0; i < count; ++i)
                    symbols[i] = br.Bits(symbolBits);
                for (int i = 0; i < count; ++i)
                {
                    if (symbols[i] >= alphabetSize)
                        Stop("invalid prefix code");
                    for (int j = 0; j < i; ++j)
                        if (symbols[j] == symbols[i])
                            Stop("invalid prefix code");
                }
                if (count == 4 && br.Bool())
                {
                    std::sort(symbols + 2, symbols + 4);
                    code.Add(int(symbols[0]), 1);
                    code.Add(int(symbols[1]), 2);
                    code.Add(int(symbols[2]), 3);
                    code.Add(int(symbols[3]), 3);
                }
                else if (count == 1)
                    code.Add(int(symbols[0]), 0);
                else if (count == 3)
                {
                    std::sort(symbols + 1, symbols + 3);
                    code.Add(int(symbols[0]), 1);
                    code.Add(int(symbols[1]), 2);
                    code.Add(int(symbols[2]), 2);
                }
                else
                {
                    std::sort(symbols, symbols + count);
                    for (int i = 0; i < count; ++i)
                        code.Add(int(symbols[i]), count / 2);
                }
                code.End();
                return;
            }

            unsigned char lengthLengths[18] = {};
            int lengthSpace = 32, used = 0;
            for (int i = int(kind); i < 18 && lengthSpace > 0; ++i)
            {
                const TFixed & fixed = CODE_LENGTH_LENGTHS[br.Peek(4)];
                br.Skip(uint64_t(fixed.bits));
                lengthLengths[CODE_LENGTH_ORDER[i]] = (unsigned char)fixed.value;
                if (fixed.value)
                {
                    lengthSpace -= 32 >> fixed.value;
                    ++used;
                }
            }
            if (used != 1 && lengthSpace != 0)
                Stop("invalid prefix code");
            TPrefixCode lengthCode;
            lengthCode.FromLengths(lengthLengths, 18);

            // With a code-length code of one symbol the lengths cost no
            // bits: the allowance is what bounds the loop then.
            work.Spend(alphabetSize);
            std::vector<unsigned char> lengths(alphabetSize, 0);
            uint32_t symbol = 0;
            int previous = 8, repeatLength = 0;
            int64_t repeat = 0, space = 32768;
            while (symbol < alphabetSize && space > 0)
            {
                const int length = int(lengthCode.Read(br));
                if (length < 16)
                {
                    repeat = 0;
                    lengths[symbol++] = (unsigned char)length;
                    if (length)
                    {
                        previous = length;
                        space -= 32768 >> length;
                    }
                    continue;
                }
                const int extra = length - 14;
                const int newLength = length == 16 ? previous : 0;
                if (repeatLength != newLength)
                {
                    repeat = 0;
                    repeatLength = newLength;
                }
                const int64_t before = repeat;
                if (repeat > 0)
                    repeat = (repeat - 2) << extra;
                repeat += br.Bits(extra) + 3;
                const int64_t delta = repeat - before;
                if (symbol + delta > alphabetSize)
                    Stop("invalid prefix code");
                std::fill(lengths.begin() + symbol, lengths.begin() + symbol + size_t(delta), (unsigned char)repeatLength);
                symbol += uint32_t(delta);
                if (repeatLength)
                    space -= delta << (15 - repeatLength);
            }
            if (space != 0)
                Stop("invalid prefix code");
            code.FromLengths(lengths.data(), lengths.size());
        }

        // The symbol counts of one ANS distribution; they add up to
        // ANS_TABLE_SIZE.
        void ReadAnsHistogram(TBitReader & br, std::vector<int> & counts)
        {
            if (br.Bool())
            {
                const int count = int(br.Bits(1)) + 1;
                uint32_t symbols[2] = { 0, 0 };
                for (int i = 0; i < count; ++i)
                    symbols[i] = ReadVarLen(br, 3);
                counts.assign(size_t(std::max(symbols[0], symbols[1])) + 1, 0);
                if (count == 1)
                    counts[symbols[0]] = ANS_TABLE_SIZE;
                else
                {
                    if (symbols[0] == symbols[1])
                        Stop("invalid ANS histogram");
                    counts[symbols[0]] = int(br.Bits(ANS_TABLE_BITS));
                    counts[symbols[1]] = ANS_TABLE_SIZE - counts[symbols[0]];
                }
                return;
            }
            if (br.Bool())
            {
                const int size = int(ReadVarLen(br, 3)) + 1;
                counts.resize(size_t(size));
                for (int i = 0; i < size; ++i)
                    counts[i] = ANS_TABLE_SIZE / size + (i < ANS_TABLE_SIZE % size ? 1 : 0);
                return;
            }

            int log = 0;
            while (log < 3 && br.Bool())
                ++log;
            const int shift = int(br.Bits(log) | (1u << log)) - 1;
            if (shift > ANS_TABLE_BITS + 1)
                Stop("invalid ANS histogram");
            const int length = int(ReadVarLen(br, 3)) + 3;
            std::vector<int> logCounts(size_t(length), 0), repeats(size_t(length), 0);
            int omitLog = -1, omitPos = -1;
            for (int i = 0; i < length;)
            {
                const uint32_t next = br.Peek(7);
                const TFixed & fixed = (next & 15) == 1 ? LOGCOUNT_HIGH[next >> 4] : LOGCOUNT_LOW[next & 15];
                br.Skip(uint64_t(fixed.bits));
                logCounts[i] = fixed.value;
                if (fixed.value == LOGCOUNT_REPEAT)
                {
                    const int run = int(ReadVarLen(br, 3));
                    repeats[i] = run + 5;
                    i += run + 4;
                    continue;
                }
                if (fixed.value > omitLog)
                {
                    omitLog = fixed.value;
                    omitPos = i;
                }
                ++i;
            }
            if (omitPos < 0)
                Stop("invalid ANS histogram");

            counts.assign(size_t(length), 0);
            int total = 0, previous = 0, remaining = 0;
            for (int i = 0; i < length; ++i)
            {
                if (repeats[i])
                {
                    remaining = repeats[i] - 1;
                    previous = i ? counts[i - 1] : 0;
                }
                if (remaining > 0)
                {
                    counts[i] = previous;
                    --remaining;
                }
                else
                {
                    const int code = logCounts[i];
                    if (i == omitPos || code == 0)
                        continue;
                    if (code == 1)
                        counts[i] = 1;
                    else
                    {
                        const int logCount = code - 1;
                        const int precision = std::max(0, std::min(logCount, shift - ((ANS_TABLE_BITS - logCount) >> 1)));
                        counts[i] = (1 << logCount) + int(br.Bits(precision) << (logCount - precision));
                    }
                }
                total += counts[i];
            }
            counts[omitPos] = ANS_TABLE_SIZE - total;
            if (counts[omitPos] <= 0)
                Stop("invalid ANS histogram");
        }

        // From an ANS state's low 12 bits to a symbol, its offset and its
        // count, as libjxl's InitAliasTable lays it out: the order in which
        // entries with too many slots give to those with too few fixes
        // which state means which symbol.
        class TAliasTable
        {
        public:
            void Init(std::vector<int> & counts, int logAlphabetSize)
            {
                while (!counts.empty() && counts.back() == 0)
                    counts.pop_back();
                if (counts.empty())
                    counts.push_back(ANS_TABLE_SIZE);
                const size_t size = size_t(1) << logAlphabetSize, given = counts.size();
                if (given > size)
                    Stop("ANS alphabet too large");
                m_entryBits = ANS_TABLE_BITS - logAlphabetSize;
                m_single = -1;
                for (size_t i = 0; i < given && m_single < 0; ++i)
                    if (counts[i] == ANS_TABLE_SIZE)
                        m_single = int(i);
                if (m_single >= 0)
                    return;
                counts.resize(size, 0);
                m_counts = counts;
                m_cutoffs = counts;
                m_right.resize(size);
                m_offsets.assign(size, 0);
                const int entrySize = 1 << m_entryBits;
                std::vector<int> over, under;
                for (size_t i = 0; i < size; ++i)
                {
                    m_right[i] = int(i);
                    if (i < given && m_cutoffs[i] > entrySize)
                        over.push_back(int(i));
                    else if (i >= given || m_cutoffs[i] < entrySize)
                        under.push_back(int(i));
                }
                // Every turn takes one entry out of under for good.
                while (!over.empty())
                {
                    const int giver = over.back();
                    over.pop_back();
                    if (under.empty())
                        Stop("invalid ANS histogram");
                    const int taker = under.back();
                    under.pop_back();
                    m_cutoffs[giver] -= entrySize - m_cutoffs[taker];
                    m_right[taker] = giver;
                    m_offsets[taker] = m_cutoffs[giver];
                    if (m_cutoffs[giver] < entrySize)
                        under.push_back(giver);
                    else if (m_cutoffs[giver] > entrySize)
                        over.push_back(giver);
                }
                for (size_t i = 0; i < size; ++i)
                {
                    if (m_cutoffs[i] == entrySize)
                    {
                        m_right[i] = int(i);
                        m_offsets[i] = 0;
                        m_cutoffs[i] = 0;
                    }
                    else
                        m_offsets[i] -= m_cutoffs[i];
                }
            }

            void Lookup(uint32_t value, uint32_t & symbol, int64_t & offset, int64_t & frequency) const
            {
                if (m_single >= 0)
                {
                    symbol = uint32_t(m_single);
                    offset = value;
                    frequency = ANS_TABLE_SIZE;
                    return;
                }
                const uint32_t entry = value >> m_entryBits;
                const int pos = int(value & ((1u << m_entryBits) - 1));
                if (pos >= m_cutoffs[entry])
                {
                    symbol = uint32_t(m_right[entry]);
                    offset = int64_t(m_offsets[entry]) + pos;
                }
                else
                {
                    symbol = entry;
                    offset = pos;
                }
                frequency = m_counts[symbol];
            }

        private:
            int m_entryBits, m_single;
            std::vector<int> m_counts, m_cutoffs, m_right, m_offsets;
        };

        // An entropy-coded run of integers, each read under a context:
        // libjxl's DecodeHistograms and ANSSymbolReader. Prefix codes or
        // ANS, hybrid integers, and optionally LZ77 copies of earlier
        // values.
        class TEntropyStream
        {
        public:
            // lz77Allowed: libjxl refuses LZ77 in the stream that codes a
            // context map of two entries, where it would ask for a context
            // map of its own without end.
            // start false reads the distributions only: the stream's values
            // come after other data, and Read must not be called.
            TEntropyStream(TBitReader & br, size_t contexts, TWork & work, bool lz77Allowed = true, bool start = true)
                : m_br(br), m_work(work), m_minSymbol(0), m_minLength(0), m_state(0), m_count(0), m_toCopy(0), m_copyPos(0)
            {
                m_lengthConfig = TUintConfig{ 0, 0, 0 };
                m_lz77 = br.Bool();
                if (m_lz77)
                {
                    if (!lz77Allowed)
                        Stop("LZ77 in the stream of a context map of two");
                    m_minSymbol = uint32_t(br.U32(Val(224), Val(512), Val(4096), BitsOffset(15, 8)));
                    m_minLength = uint32_t(br.U32(Val(3), Val(4), BitsOffset(2, 5), BitsOffset(8, 9)));
                    m_lengthConfig = ReadUintConfig(br, 8);
                    ++contexts;
                }
                m_contextMap.assign(1, 0);
                if (contexts > 1)
                    ReadContextMap(contexts);
                m_distanceContext = m_contextMap.back();
                const size_t clusters = size_t(*std::max_element(m_contextMap.begin(), m_contextMap.end())) + 1;
                m_prefix = br.Bool();
                const int logAlphabetSize = m_prefix ? PREFIX_MAX_BITS : int(br.Bits(2)) + 5;
                m_configs.reserve(clusters);
                for (size_t i = 0; i < clusters; ++i)
                    m_configs.push_back(ReadUintConfig(br, logAlphabetSize));
                if (m_prefix)
                {
                    std::vector<uint32_t> sizes(clusters);
                    for (size_t i = 0; i < clusters; ++i)
                        sizes[i] = ReadVarLen(br, 4) + 1;
                    for (size_t i = 0; i < clusters; ++i)
                        if (sizes[i] > (1u << PREFIX_MAX_BITS))
                            Stop("prefix alphabet too large");
                    m_codes.resize(clusters);
                    for (size_t i = 0; i < clusters; ++i)
                        ReadPrefixCode(br, sizes[i], work, m_codes[i]);
                }
                else
                {
                    m_tables.resize(clusters);
                    std::vector<int> counts;
                    for (size_t i = 0; i < clusters; ++i)
                    {
                        work.Spend(uint64_t(1) << logAlphabetSize);
                        ReadAnsHistogram(br, counts);
                        m_tables[i].Init(counts, logAlphabetSize);
                    }
                    if (start)
                        m_state = br.Bits(32);
                }
            }

            uint64_t Read(size_t context)
            {
                m_work.Spend(1);
                size_t cluster = m_contextMap[context];
                if (!m_lz77)
                    return ReadHybridUint(m_br, m_configs[cluster], Token(cluster));
                if (m_toCopy > 0)
                    return Copy();
                const uint32_t token = Token(cluster);
                if (token >= m_minSymbol)
                {
                    m_toCopy = m_minLength + ReadHybridUint(m_br, m_lengthConfig, token - m_minSymbol);
                    cluster = m_distanceContext;
                    const uint32_t distanceToken = Token(cluster);
                    const uint64_t distance = 1 + ReadHybridUint(m_br, m_configs[cluster], distanceToken);
                    m_copyPos = m_count - std::min(distance, std::min(m_count, LZ77_WINDOW));
                    return Copy();
                }
                const uint64_t value = ReadHybridUint(m_br, m_configs[cluster], token);
                Append(value);
                return value;
            }

            // An ANS stream must end in the state it would start coding
            // from: that is its check.
            void Finish() const
            {
                if (!m_prefix && m_state != ANS_FINAL_STATE)
                    Stop("entropy-coded data fails its end check");
            }

        private:
            // Which distribution each context uses. A tree's leaves are
            // contexts, as many as a damaged file names: the allowance
            // bounds the map, whose entries can cost no bits.
            void ReadContextMap(size_t size)
            {
                m_work.Spend(size);
                std::vector<uint64_t> map(size);
                if (m_br.Bool())
                {
                    const int entryBits = int(m_br.Bits(2));
                    for (size_t i = 0; i < size; ++i)
                        map[i] = m_br.Bits(entryBits);
                }
                else
                {
                    const bool moveToFront = m_br.Bool();
                    TEntropyStream stream(m_br, 1, m_work, size > 2);
                    for (size_t i = 0; i < size; ++i)
                        map[i] = stream.Read(0);
                    stream.Finish();
                    for (size_t i = 0; i < size; ++i)
                        if (map[i] >= 256)
                            Stop("invalid context map");
                    if (moveToFront)
                    {
                        unsigned char order[256];
                        for (int i = 0; i < 256; ++i)
                            order[i] = (unsigned char)i;
                        for (size_t i = 0; i < size; ++i)
                        {
                            const size_t index = size_t(map[i]);
                            const unsigned char value = order[index];
                            map[i] = value;
                            std::memmove(order + 1, order, index);
                            order[0] = value;
                        }
                    }
                }
                // Every distribution up to the highest named must be used.
                bool used[256] = {};
                uint64_t highest = 0;
                for (size_t i = 0; i < size; ++i)
                {
                    used[map[i]] = true;
                    highest = std::max(highest, map[i]);
                }
                for (uint64_t i = 0; i <= highest; ++i)
                    if (!used[i])
                        Stop("invalid context map");
                m_contextMap.resize(size);
                for (size_t i = 0; i < size; ++i)
                    m_contextMap[i] = (unsigned char)map[i];
            }

            uint32_t Token(size_t cluster)
            {
                if (m_prefix)
                    return m_codes[cluster].Read(m_br);
                uint32_t symbol;
                int64_t offset, frequency;
                m_tables[cluster].Lookup(uint32_t(m_state & (ANS_TABLE_SIZE - 1)), symbol, offset, frequency);
                m_state = uint64_t(frequency * int64_t(m_state >> ANS_TABLE_BITS) + offset);
                if (m_state < (1u << 16))
                    m_state = (m_state << 16) | m_br.Bits(16);
                return symbol;
            }

            // The values decoded so far, the last LZ77_WINDOW of them kept:
            // a copy never reaches further back. In blocks, so that the
            // memory grows with what is decoded and is never moved.
            void Append(uint64_t value)
            {
                const size_t at = size_t(m_count & (LZ77_WINDOW - 1));
                if (m_count < LZ77_WINDOW && (at & (HISTORY_BLOCK - 1)) == 0)
                    m_history.push_back(std::vector<uint64_t>(HISTORY_BLOCK));
                m_history[at / HISTORY_BLOCK][at & (HISTORY_BLOCK - 1)] = value;
                ++m_count;
            }

            uint64_t Copy()
            {
                const size_t at = size_t(m_copyPos & (LZ77_WINDOW - 1));
                const uint64_t value = m_copyPos < m_count ? m_history[at / HISTORY_BLOCK][at & (HISTORY_BLOCK - 1)] : 0;
                ++m_copyPos;
                --m_toCopy;
                Append(value);
                return value;
            }

            TBitReader & m_br;
            TWork & m_work;
            bool m_lz77, m_prefix;
            uint32_t m_minSymbol, m_minLength;
            TUintConfig m_lengthConfig;
            std::vector<unsigned char> m_contextMap;
            size_t m_distanceContext;
            std::vector<TUintConfig> m_configs;
            std::vector<TPrefixCode> m_codes;
            std::vector<TAliasTable> m_tables;
            uint64_t m_state;
            std::vector<std::vector<uint64_t> > m_history;
            uint64_t m_count, m_toCopy, m_copyPos;
        };

        // The context of an ICC stream's byte, from the two bytes before it.
        size_t IccContext(uint64_t index, unsigned int previous, unsigned int beforePrevious)
        {
            if (index <= 128)
                return 0;
            struct TIs
            {
                static bool Text(unsigned int b) { return (b >= 97 && b <= 122) || (b >= 65 && b <= 90); }
                static bool Number(unsigned int b) { return (b >= 48 && b <= 57) || b == 44 || b == 46; }
            };
            unsigned int b = previous;
            const size_t kind1 = TIs::Text(b) ? 0 : TIs::Number(b) ? 1 : b < 2 ? 2 + b : b < 16 ? 4 : b == 255 ? 6 : b > 240 ? 5 : 7;
            b = beforePrevious;
            const size_t kind2 = TIs::Text(b) ? 0 : TIs::Number(b) ? 1 : b < 16 ? 2 : b > 240 ? 3 : 4;
            return 1 + kind1 + 8 * kind2;
        }

        // Past the ICC profile stream; returns its length.
        uint64_t SkipIcc(TBitReader & br, TWork & work)
        {
            const uint64_t size = br.U64();
            if (size > (uint64_t(1) << 28))
                Stop("ICC profile stream too large");
            TEntropyStream stream(br, 41, work);
            unsigned int previous = 0, beforePrevious = 0;
            for (uint64_t index = 0; index < size; ++index)
            {
                const uint64_t value = stream.Read(IccContext(index, previous, beforePrevious));
                beforePrevious = previous;
                previous = (unsigned int)(value & 255);
            }
            stream.Finish();
            return size;
        }

        // Past a table of contents' permutation: section i is stored at
        // place places[i]. The stream gives, for each of its first
        // sections, which of the places not yet taken is its own, counted
        // from the lowest; the others follow in order. size is at most
        // 65536.
        void ReadTocPermutation(TBitReader & br, uint64_t size, TWork & work, std::vector<uint32_t> & places)
        {
            TEntropyStream stream(br, 8, work);
            const uint64_t end = stream.Read(size_t(std::min(BitLength(size), 7)));
            if (end > size)
                Stop("invalid TOC permutation");
            std::vector<uint32_t> codes;
            uint64_t last = 0;
            for (uint64_t i = 0; i < end; ++i)
            {
                last = stream.Read(size_t(std::min(BitLength(last), 7)));
                if (last >= size - i)
                    Stop("invalid TOC permutation");
                codes.push_back(uint32_t(last));
            }
            stream.Finish();

            // free[i] counts the free places among the lowbit(i) up to
            // place i - 1 (a Fenwick tree), so that each code is found in
            // a few steps however many places there are.
            const uint32_t count = uint32_t(size);
            std::vector<uint32_t> free(size_t(count) + 1);
            for (uint32_t i = 1; i <= count; ++i)
                free[i] = i & (~i + 1);
            uint32_t top = 1;
            while (top * 2 <= count)
                top *= 2;
            std::vector<unsigned char> taken(count, 0);
            places.reserve(count);
            for (size_t i = 0; i < codes.size(); ++i)
            {
                uint32_t place = 0, rest = codes[i];
                for (uint32_t step = top; step; step >>= 1)
                    if (place + step <= count && free[place + step] <= rest)
                    {
                        place += step;
                        rest -= free[place];
                    }
                places.push_back(place);
                taken[place] = 1;
                for (uint32_t j = place + 1; j <= count; j += j & (~j + 1))
                    --free[j];
            }
            for (uint32_t place = 0; place < count; ++place)
                if (!taken[place])
                    places.push_back(place);
        }

        // Past a patch dictionary; returns the number of patches.
        uint64_t SkipPatches(TBitReader & br, uint64_t extraChannels, TWork & work)
        {
            TEntropyStream stream(br, 10, work);
            uint64_t total = 0;
            for (uint64_t references = stream.Read(0); references; --references)
            {
                stream.Read(1); // the frame it is taken from
                stream.Read(3); // its place there
                stream.Read(3);
                stream.Read(2); // its size
                stream.Read(2);
                const uint64_t count = stream.Read(7) + 1;
                total += count;
                if (total > (uint64_t(1) << 26))
                    Stop("too many patches");
                for (uint64_t i = 0; i < count; ++i)
                {
                    stream.Read(i == 0 ? 4 : 6); // where it goes
                    stream.Read(i == 0 ? 4 : 6);
                    for (uint64_t channel = 0; channel <= extraChannels; ++channel)
                    {
                        const uint64_t mode = stream.Read(5);
                        if (mode >= 8)
                            Stop("invalid patch blend mode");
                        if (mode >= 4 && extraChannels > 1)
                            stream.Read(8); // the alpha channel
                        if (mode >= 3)
                            stream.Read(9); // clamp
                    }
                }
            }
            stream.Finish();
            return total;
        }

        // Past the splines; returns how many there are.
        uint64_t SkipSplines(TBitReader & br, TWork & work)
        {
            TEntropyStream stream(br, 6, work);
            const uint64_t count = stream.Read(2) + 1;
            if (count > (uint64_t(1) << 20))
                Stop("too many splines");
            for (uint64_t i = 0; i < 2 * count; ++i)
                stream.Read(1); // starting points
            stream.Read(0); // quantisation adjustment
            for (uint64_t i = 0; i < count; ++i)
            {
                const uint64_t points = stream.Read(3);
                if (points > (uint64_t(1) << 20))
                    Stop("too many spline control points");
                for (uint64_t j = 0; j < 2 * points; ++j)
                    stream.Read(4);
                for (int j = 0; j < 4 * 32; ++j)
                    stream.Read(5); // the colour and thickness DCTs
            }
            stream.Finish();
            return count;
        }

        //---------------------------------------------------------------------
        // Headers.

        const uint64_t FLAG_NOISE = 1, FLAG_PATCHES = 2, FLAG_SPLINES = 16, FLAG_USE_LF_FRAME = 32,
            FLAG_SKIP_ADAPTIVE_LF_SMOOTHING = 128;
        enum { REGULAR, LF_FRAME, REFERENCE_ONLY, SKIP_PROGRESSIVE };
        enum { SPACE_RGB, SPACE_GRAY, SPACE_XYB };
        enum { DECODED_ICC = 1, DECODED_TOC = 2, DECODED_PATCHES = 4, DECODED_SPLINES = 8, DECODED_TREES = 16 };
        enum { TRANSFORM_RCT, TRANSFORM_PALETTE, TRANSFORM_SQUEEZE, TRANSFORM_COUNT };

        // A channel's chroma subsampling mode: how far its sampling factor
        // is shifted across and down.
        const int SUBSAMPLING_HSHIFT[4] = { 0, 1, 1, 0 };
        const int SUBSAMPLING_VSHIFT[4] = { 0, 1, 0, 1 };

        // Width over height of the fixed aspect ratios a size header can
        // name.
        const uint64_t ASPECT_RATIOS[7][2] = { { 1, 1 }, { 12, 10 }, { 4, 3 }, { 3, 2 }, { 16, 9 }, { 5, 4 }, { 2, 1 } };

        // What a modular frame's trees and transforms show of loss. A
        // stop on the way leaves what was found before it.
        struct TTrees
        {
            // The reading was begun; it got through every stream.
            bool begun, checked;
            // The frame has a tree that all its groups share.
            bool shared;
            // The largest number a leaf of any tree read multiplies its
            // values by: over 1, the values were divided before coding,
            // which is how libjxl's modular mode loses data on purpose.
            uint64_t multiplier;
            // The transforms met, a bit each: 1 << TRANSFORM_RCT and so on.
            int transforms;
            // A palette has entries that are differences from a predicted
            // colour, or names a predictor for such: libjxl's lossy
            // palette.
            bool deltaPalette;
            // The streams that have a tree of their own.
            uint64_t ownTrees;
            // The properties below TREE_CHANNEL_PROPERTIES that a tree
            // splits on, a bit each.
            int channelProperties;

            TTrees()
                : begun(false), checked(false), shared(false), multiplier(1), transforms(0), deltaPalette(false),
                ownTrees(0), channelProperties(0)
            {
            }
        };

        struct TFrame
        {
            int type;
            bool modular;
            uint64_t flags;
            bool doYcbcr;
            int subsampling[3];
            int upsampling, groupSizeShift, xQmScale, passes, lfLevel;
            // The largest of the extra channels' own upsampling factors,
            // each times what its channel is always stored smaller by.
            int extraUpsampling;
            // The number of edge-preserving filter passes.
            int epfIters;
            uint64_t width, height;
            int64_t x0, y0;
            uint64_t duration, saveAsReference;
            bool isLast;
            uint64_t tocEntries, lfGroups;
            bool tocPermuted;
            bool hasPatches, hasSplines, hasLfDequant, hasGlobalScale, hasQuantDc;
            uint64_t patches, splines;
            double lfDequant[3];
            uint32_t globalScale, quantDc;
            TTrees trees;
            // Why the quantiser was not reached, or not all the trees.
            const char * stopped;

            TFrame(uint64_t width_, uint64_t height_)
                : type(REGULAR), modular(false), flags(0), doYcbcr(false), subsampling(), upsampling(1),
                groupSizeShift(1), xQmScale(3), passes(1), lfLevel(0), extraUpsampling(1), epfIters(2),
                width(width_), height(height_), x0(0), y0(0),
                duration(0), saveAsReference(0), isLast(true), tocEntries(0), lfGroups(0), tocPermuted(false),
                hasPatches(false), hasSplines(false), hasLfDequant(false), hasGlobalScale(false), hasQuantDc(false),
                patches(0), splines(0), lfDequant(), globalScale(0), quantDc(0), stopped(NULL)
            {
            }
        };

        // Room for the longest name of a reading of the distance.
        const size_t BASIS_SIZE = 40;

        // What the reader found, as far as it got.
        struct TInfo
        {
            bool container, jbrd;
            // A stop met among the boxes, which stands unless the
            // codestream gives another.
            const char * boxStopped;
            const char * stopped;
            // Set once the size header is read; the image header's fields
            // have their defaults from then on.
            bool hasImageHeader;
            uint64_t width, height;
            bool xyb, wantIcc, hasPreview, animation, timecodes;
            int colorSpace;
            uint64_t previewWidth, previewHeight, extraChannels, iccSize;
            // By how many halvings each extra channel is always stored
            // smaller than the picture (its dim_shift).
            std::vector<unsigned char> dimShifts;
            // The first frame that is shown.
            bool hasFrame;
            TFrame frame;
            uint64_t framesRead;
            int tocOk; // -1: the last frame's end was not reached
            int decoded;
            // Which reading the distance comes from, under the name the
            // Python reader gives it: what the two are checked against
            // each other by. Verdict sets it.
            char basis[BASIS_SIZE];

            TInfo()
                : container(false), jbrd(false), boxStopped(NULL), stopped(NULL), hasImageHeader(false), width(0), height(0),
                xyb(false), wantIcc(false), hasPreview(false), animation(false), timecodes(false), colorSpace(SPACE_RGB),
                previewWidth(0), previewHeight(0), extraChannels(0), iccSize(0), hasFrame(false), frame(0, 0),
                framesRead(0), tocOk(-1), decoded(0), basis()
            {
            }
        };

        void ReadSize(TBitReader & br, uint64_t & width, uint64_t & height)
        {
            const bool inEights = br.Bool(); // both sides multiples of 8, up to 256
            if (inEights)
                height = (uint64_t(br.Bits(5)) + 1) * 8;
            else
                height = br.U32(BitsOffset(9, 1), BitsOffset(13, 1), BitsOffset(18, 1), BitsOffset(30, 1));
            const uint32_t ratio = br.Bits(3);
            if (ratio)
                width = height * ASPECT_RATIOS[ratio - 1][0] / ASPECT_RATIOS[ratio - 1][1];
            else if (inEights)
                width = (uint64_t(br.Bits(5)) + 1) * 8;
            else
                width = br.U32(BitsOffset(9, 1), BitsOffset(13, 1), BitsOffset(18, 1), BitsOffset(30, 1));
        }

        void ReadPreviewSize(TBitReader & br, uint64_t & width, uint64_t & height)
        {
            const bool div8 = br.Bool();
            if (div8)
                height = 8 * br.U32(Val(16), Val(32), BitsOffset(5, 1), BitsOffset(9, 33));
            else
                height = br.U32(BitsOffset(6, 1), BitsOffset(8, 65), BitsOffset(10, 321), BitsOffset(12, 1345));
            const uint32_t ratio = br.Bits(3);
            if (ratio)
                width = height * ASPECT_RATIOS[ratio - 1][0] / ASPECT_RATIOS[ratio - 1][1];
            else if (div8)
                width = 8 * br.U32(Val(16), Val(32), BitsOffset(5, 1), BitsOffset(9, 33));
            else
                width = br.U32(BitsOffset(6, 1), BitsOffset(8, 65), BitsOffset(10, 321), BitsOffset(12, 1345));
        }

        void ReadBitDepth(TBitReader & br)
        {
            if (!br.Bool())
                br.U32(Val(8), Val(10), Val(12), BitsOffset(6, 1));
            else
            {
                br.U32(Val(32), Val(16), Val(24), BitsOffset(6, 1));
                br.Bits(4); // exponent bits
            }
        }

        // Returns the channel's dim_shift.
        unsigned char ReadExtraChannel(TBitReader & br)
        {
            if (br.Bool()) // an 8-bit alpha channel
                return 0;
            const uint64_t kind = br.Enum();
            ReadBitDepth(br);
            const uint64_t dimShift = br.U32(Val(0), Val(3), Val(4), BitsOffset(3, 1));
            br.Name();
            if (kind == 0) // alpha
                br.Bool();
            else if (kind == 2) // spot colour
                for (int i = 0; i < 4; ++i)
                    br.F16();
            else if (kind == 5) // colour filter array
                br.U32(Val(1), BitsOffset(2), BitsOffset(4, 3), BitsOffset(8, 19));
            return (unsigned char)dimShift;
        }

        void ReadCustomXy(TBitReader & br)
        {
            for (int i = 0; i < 2; ++i)
                br.U32(BitsOffset(19), BitsOffset(19, 524288), BitsOffset(20, 1048576), BitsOffset(21, 2097152));
        }

        void ReadColorEncoding(TBitReader & br, TInfo & info)
        {
            info.wantIcc = false;
            info.colorSpace = SPACE_RGB;
            if (br.Bool())
                return;
            info.wantIcc = br.Bool();
            const uint64_t space = br.Enum();
            info.colorSpace = int(space);
            if (info.wantIcc)
                return;
            if (space != SPACE_XYB && br.Enum() == 2) // a white point of its own
                ReadCustomXy(br);
            if (space != SPACE_GRAY && space != SPACE_XYB && br.Enum() == 2) // primaries of its own
                for (int i = 0; i < 3; ++i)
                    ReadCustomXy(br);
            if (space != SPACE_XYB)
            {
                if (br.Bool()) // a gamma in place of a named curve
                    br.Bits(24);
                else
                    br.Enum();
            }
            br.Enum(); // rendering intent
        }

        // SizeHeader, ImageMetadata and CustomTransformData.
        void ReadImageHeader(TBitReader & br, TInfo & info)
        {
            ReadSize(br, info.width, info.height);
            info.hasImageHeader = true;
            info.xyb = true;
            if (!br.Bool())
            {
                const bool extraFields = br.Bool();
                if (extraFields)
                {
                    br.Bits(3); // orientation
                    if (br.Bool())
                    {
                        uint64_t width, height;
                        ReadSize(br, width, height); // intrinsic size
                    }
                    if (br.Bool())
                    {
                        ReadPreviewSize(br, info.previewWidth, info.previewHeight);
                        info.hasPreview = true;
                    }
                    if (br.Bool())
                    {
                        br.U32(Val(100), Val(1000), BitsOffset(10, 1), BitsOffset(30, 1));
                        br.U32(Val(1), Val(1001), BitsOffset(8, 1), BitsOffset(10, 1));
                        br.U32(Val(0), BitsOffset(3), BitsOffset(16), BitsOffset(32)); // loops
                        info.timecodes = br.Bool();
                        info.animation = true;
                    }
                }
                ReadBitDepth(br);
                br.Bool(); // modular_16_bit_buffer_sufficient
                const uint64_t channels = br.U32(Val(0), Val(1), BitsOffset(4, 2), BitsOffset(12, 1));
                for (uint64_t i = 0; i < channels; ++i)
                    info.dimShifts.push_back(ReadExtraChannel(br));
                info.extraChannels = channels;
                info.xyb = br.Bool();
                ReadColorEncoding(br, info);
                if (extraFields && !br.Bool()) // ToneMapping
                {
                    br.F16();
                    br.F16();
                    br.Bool();
                    br.F16();
                }
                br.Extensions();
            }

            if (!br.Bool()) // CustomTransformData
            {
                if (info.xyb && !br.Bool()) // OpsinInverseMatrix
                    for (int i = 0; i < 16; ++i)
                        br.F16();
                const uint32_t mask = br.Bits(3); // upsampling weights of its own
                const int counts[3] = { 15, 55, 210 };
                for (int bit = 0; bit < 3; ++bit)
                    if (mask & (1u << bit))
                        for (int i = 0; i < counts[bit]; ++i)
                            br.F16();
            }
        }

        int ReadPasses(TBitReader & br)
        {
            const int passes = int(br.U32(Val(1), Val(2), Val(3), BitsOffset(3, 4)));
            if (passes != 1)
            {
                const uint64_t count = br.U32(Val(0), Val(1), Val(2), BitsOffset(1, 3));
                for (int i = 0; i < passes - 1; ++i)
                    br.Bits(2); // shift
                for (uint64_t i = 0; i < count; ++i)
                    br.U32(Val(1), Val(2), Val(4), Val(8)); // downsample
                for (uint64_t i = 0; i < count; ++i)
                    br.U32(Val(0), Val(1), Val(2), BitsOffset(3)); // last_pass
            }
            return passes;
        }

        // BlendingInfo; returns the blend mode.
        uint64_t ReadBlending(TBitReader & br, uint64_t extraChannels, bool partial)
        {
            const uint64_t mode = br.U32(Val(0), Val(1), Val(2), BitsOffset(2, 3));
            const bool usesAlpha = extraChannels > 0 && (mode == 2 || mode == 3);
            if (usesAlpha)
                br.U32(Val(0), Val(1), Val(2), BitsOffset(3, 3));
            if (usesAlpha || mode == 4)
                br.Bool();
            if (mode != 0 || partial)
                br.U32(Val(0), Val(1), Val(2), Val(3));
            return mode;
        }

        void ReadLoopFilter(TBitReader & br, TFrame & frame)
        {
            const bool modular = frame.modular;
            if (br.Bool())
                return;
            if (br.Bool() && br.Bool()) // gaborish, with weights of its own
                for (int i = 0; i < 6; ++i)
                    br.F16();
            frame.epfIters = int(br.Bits(2));
            if (frame.epfIters)
            {
                if (!modular && br.Bool())
                    for (int i = 0; i < 8; ++i)
                        br.F16();
                if (br.Bool())
                    for (int i = 0; i < 5; ++i)
                        br.F16();
                if (br.Bool())
                    for (int i = 0; i < (modular ? 3 : 4); ++i)
                        br.F16();
                if (modular)
                    br.F16();
            }
            br.Extensions();
        }

        // frame comes with the size a frame has when its header names none.
        void ReadFrameHeader(TBitReader & br, const TInfo & info, TFrame & frame)
        {
            const uint64_t defaultWidth = frame.width, defaultHeight = frame.height;
            if (br.Bool())
            {
                if (!info.xyb)
                    frame.xQmScale = 2;
                return;
            }

            frame.type = int(br.U32(Val(0), Val(1), Val(2), Val(3)));
            frame.modular = br.Bool();
            frame.flags = br.U64();
            const bool lfFrame = (frame.flags & FLAG_USE_LF_FRAME) != 0;
            if (!info.xyb)
                frame.doYcbcr = br.Bool();
            if (frame.doYcbcr && !lfFrame)
                for (int i = 0; i < 3; ++i)
                    frame.subsampling[i] = int(br.Bits(2));
            if (!lfFrame)
            {
                frame.upsampling = int(br.U32(Val(1), Val(2), Val(4), Val(8)));
                for (uint64_t i = 0; i < info.extraChannels; ++i)
                    frame.extraUpsampling = std::max(frame.extraUpsampling,
                        int(br.U32(Val(1), Val(2), Val(4), Val(8))) << info.dimShifts[size_t(i)]);
            }
            if (frame.modular)
                frame.groupSizeShift = int(br.Bits(2));
            if (!frame.modular && info.xyb)
            {
                frame.xQmScale = int(br.Bits(3));
                br.Bits(3); // b_qm_scale
            }
            else
                frame.xQmScale = 2;
            if (frame.type != REFERENCE_ONLY)
                frame.passes = ReadPasses(br);
            if (frame.type == LF_FRAME)
                frame.lfLevel = int(br.U32(Val(1), Val(2), Val(3), Val(4)));

            const bool shown = frame.type == REGULAR || frame.type == SKIP_PROGRESSIVE;
            bool partial = false;
            if (frame.type != LF_FRAME && br.Bool())
            {
                const TDist enc[4] = { BitsOffset(8), BitsOffset(11, 256), BitsOffset(14, 2304), BitsOffset(30, 18688) };
                if (shown)
                {
                    // libjxl's PackSigned undone: 0, -1, 1, -2, ...
                    uint64_t packed = br.U32(enc[0], enc[1], enc[2], enc[3]);
                    frame.x0 = int64_t(packed >> 1) ^ -int64_t(packed & 1);
                    packed = br.U32(enc[0], enc[1], enc[2], enc[3]);
                    frame.y0 = int64_t(packed >> 1) ^ -int64_t(packed & 1);
                }
                frame.width = br.U32(enc[0], enc[1], enc[2], enc[3]);
                frame.height = br.U32(enc[0], enc[1], enc[2], enc[3]);
                if (frame.width == 0 || frame.height == 0)
                    Stop("frame with zero width or height");
                if (shown)
                    partial = frame.x0 > 0 || frame.y0 > 0 ||
                        int64_t(frame.width) + frame.x0 < int64_t(defaultWidth) ||
                        int64_t(frame.height) + frame.y0 < int64_t(defaultHeight);
            }

            uint64_t blendMode = 0;
            if (shown)
            {
                blendMode = ReadBlending(br, info.extraChannels, partial);
                for (uint64_t i = 0; i < info.extraChannels; ++i)
                    ReadBlending(br, info.extraChannels, partial);
                if (info.animation)
                {
                    frame.duration = br.U32(Val(0), Val(1), BitsOffset(8), BitsOffset(32));
                    if (info.timecodes)
                        br.Bits(32);
                }
                frame.isLast = br.Bool();
            }
            else
                frame.isLast = false;
            if (frame.type != LF_FRAME && !frame.isLast)
                frame.saveAsReference = br.U32(Val(0), Val(1), Val(2), Val(3));
            if (frame.type != LF_FRAME)
            {
                const bool canBeReferenced = !frame.isLast && (frame.duration == 0 || frame.saveAsReference != 0);
                if ((canBeReferenced && blendMode == 0 && !partial && shown) || frame.type == REFERENCE_ONLY)
                    br.Bool(); // save_before_color_transform
            }
            br.Name();
            ReadLoopFilter(br, frame);
            br.Extensions();
        }

        // The number of entries in the frame's table of contents; sets
        // lfGroups.
        uint64_t CountSections(TFrame & frame)
        {
            uint64_t width = frame.width, height = frame.height;
            if (frame.lfLevel)
            {
                width = CeilDiv(width, uint64_t(1) << (3 * frame.lfLevel));
                height = CeilDiv(height, uint64_t(1) << (3 * frame.lfLevel));
            }
            width = CeilDiv(width, uint64_t(frame.upsampling));
            height = CeilDiv(height, uint64_t(frame.upsampling));
            int maxHShift = 0, maxVShift = 0;
            for (int i = 0; i < 3; ++i)
            {
                maxHShift = std::max(maxHShift, SUBSAMPLING_HSHIFT[frame.subsampling[i]]);
                maxVShift = std::max(maxVShift, SUBSAMPLING_VSHIFT[frame.subsampling[i]]);
            }
            const uint64_t blocksX = CeilDiv(width, uint64_t(8) << maxHShift) << maxHShift;
            const uint64_t blocksY = CeilDiv(height, uint64_t(8) << maxVShift) << maxVShift;
            const uint64_t groupDim = uint64_t(128) << frame.groupSizeShift;
            const uint64_t groups = CeilDiv(width, groupDim) * CeilDiv(height, groupDim);
            frame.lfGroups = CeilDiv(blocksX, groupDim) * CeilDiv(blocksY, groupDim);
            if (groups == 1 && frame.passes == 1)
                return 1;
            return 2 + frame.lfGroups + groups * uint64_t(frame.passes);
        }

        //---------------------------------------------------------------------
        // A modular frame's trees and transforms.

        // The contexts of a tree's entropy-coded stream (libjxl's
        // MATreeContext).
        enum { TREE_SPLIT_VALUE, TREE_PROPERTY, TREE_PREDICTOR, TREE_OFFSET, TREE_MULTIPLIER_LOG, TREE_MULTIPLIER_BITS, TREE_CONTEXTS };
        // libjxl bounds a tree by the samples it codes; the reader allows a
        // frame's trees together TREE_NODES_FREE nodes a stream and one per
        // sample, at most TREE_MAX_NODES, which no tree libjxl accepts
        // exceeds.
        const uint64_t TREE_MAX_NODES = uint64_t(1) << 22;
        const uint64_t TREE_NODES_FREE = 1024;
        // The properties a tree splits on to treat channels differently
        // are the first ones: the channel's index and the stream's.
        const uint64_t TREE_CHANNEL_PROPERTIES = 2;

        // Past a tree and, with distributions, its leaves' distributions,
        // to where the data after them starts; returns the largest number
        // a leaf multiplies its values by. nodesLeft is how many nodes the
        // frame's trees may still have.
        uint64_t ReadTree(TBitReader & br, TTrees & found, uint64_t & nodesLeft, TWork & work, bool distributions)
        {
            uint64_t multiplier = 1, leaves = 0;
            {
                TEntropyStream stream(br, TREE_CONTEXTS, work);
                for (uint64_t waiting = 1; waiting; --waiting)
                {
                    if (nodesLeft == 0)
                        Stop("modular tree too large");
                    --nodesLeft;
                    const uint64_t split = stream.Read(TREE_PROPERTY);
                    if (split > 256)
                        Stop("invalid modular tree");
                    if (split)
                    {
                        if (split - 1 < TREE_CHANNEL_PROPERTIES)
                            found.channelProperties |= 1 << (split - 1);
                        stream.Read(TREE_SPLIT_VALUE);
                        waiting += 2; // its two branches, less the node itself
                        continue;
                    }
                    stream.Read(TREE_PREDICTOR);
                    stream.Read(TREE_OFFSET);
                    const uint64_t log = stream.Read(TREE_MULTIPLIER_LOG);
                    if (log >= 31)
                        Stop("invalid modular tree");
                    const uint64_t lowBits = stream.Read(TREE_MULTIPLIER_BITS);
                    if (lowBits >= (uint64_t(1) << (31 - log)) - 1)
                        Stop("invalid modular tree");
                    multiplier = std::max(multiplier, (lowBits + 1) << log);
                    ++leaves;
                }
                stream.Finish();
            }
            // The values they code come after the stream's header.
            if (distributions)
            {
                TEntropyStream past(br, size_t(leaves), work, true, false);
            }
            return multiplier;
        }

        // The start of one modular stream: its header with the transforms,
        // and its own tree when it does not use the frame's.
        void ReadModularStream(TBitReader & br, TTrees & found, uint64_t & nodesLeft, TWork & work)
        {
            const TDist begin[4] = { BitsOffset(3), BitsOffset(6, 8), BitsOffset(10, 72), BitsOffset(13, 1096) };
            const bool ownTree = !br.Bool();
            if (!br.Bool()) // the weighted predictor's parameters
                br.Skip(7 * 5 + 4 * 4);
            // Every transform takes bits, so the data bounds both loops.
            for (uint64_t transforms = br.U32(Val(0), Val(1), BitsOffset(4, 2), BitsOffset(8, 18)); transforms; --transforms)
            {
                const uint32_t kind = br.Bits(2);
                if (kind >= TRANSFORM_COUNT)
                    Stop("invalid modular transform");
                found.transforms |= 1 << kind;
                if (kind != TRANSFORM_SQUEEZE)
                    br.U32(begin[0], begin[1], begin[2], begin[3]); // the first channel
                if (kind == TRANSFORM_RCT)
                    br.U32(Val(6), BitsOffset(2), BitsOffset(4, 2), BitsOffset(6, 10));
                else if (kind == TRANSFORM_PALETTE)
                {
                    br.U32(Val(1), Val(3), Val(4), BitsOffset(13, 1)); // channels
                    br.U32(BitsOffset(8), BitsOffset(10, 256), BitsOffset(12, 1280), BitsOffset(16, 5376)); // colours
                    const uint64_t deltas = br.U32(Val(0), BitsOffset(8, 1), BitsOffset(10, 257), BitsOffset(16, 1281));
                    // The predictor serves only entries that are
                    // differences, the built-in ones included, which no
                    // count shows.
                    const uint32_t predictor = br.Bits(4);
                    if (deltas || predictor)
                        found.deltaPalette = true;
                }
                else
                    for (uint64_t steps = br.U32(Val(0), BitsOffset(4, 1), BitsOffset(6, 9), BitsOffset(8, 41)); steps; --steps)
                    {
                        br.Skip(2); // horizontal, in place
                        br.U32(begin[0], begin[1], begin[2], begin[3]);
                        br.U32(Val(1), Val(2), Val(3), BitsOffset(4, 4));
                    }
            }
            // A stream without channels ends with its header, but for
            // padding. Nothing that is read follows a stream's own tree,
            // so its leaves' distributions, most of the work, are left
            // alone.
            if (ownTree && br.BitsLeft() >= 8)
            {
                found.multiplier = std::max(found.multiplier, ReadTree(br, found, nodesLeft, work, false));
                ++found.ownTrees;
            }
        }

        // What a modular frame's trees and transforms show of loss, into
        // frame.trees. lfGlobal stands at GlobalModular, which starts with
        // the tree all groups share, when the frame has one, then the
        // stream of the channels no larger than a group. Every other
        // section of a modular frame is one stream, or empty, but HfGlobal,
        // after the LF groups, which holds none. Stored section i runs from
        // start + offsets[i] to start + offsets[i + 1]; places is empty
        // where the sections are stored in their order.
        void ReadTrees(const unsigned char * data, uint64_t start, const std::vector<uint64_t> & offsets,
            const std::vector<uint32_t> & places, TBitReader & lfGlobal, TFrame & frame, TInfo & info, TWork & work)
        {
            TTrees & found = frame.trees;
            found.begun = true;
            const uint64_t streams = frame.tocEntries > 1 ? frame.tocEntries - 1 : 1;
            uint64_t samples = frame.width * frame.height;
            samples = samples > TREE_MAX_NODES ? TREE_MAX_NODES : samples * (3 + info.extraChannels);
            uint64_t nodesLeft = std::min(TREE_MAX_NODES, TREE_NODES_FREE * streams + samples);

            found.shared = lfGlobal.Bool();
            if (found.shared)
                found.multiplier = ReadTree(lfGlobal, found, nodesLeft, work, true);
            ReadModularStream(lfGlobal, found, nodesLeft, work);
            for (uint64_t index = 1; index < frame.tocEntries; ++index)
            {
                if (index == 1 + frame.lfGroups)
                    continue;
                const size_t place = places.empty() ? size_t(index) : places[size_t(index)];
                if (offsets[place + 1] == offsets[place])
                    continue;
                TBitReader br(data, start + offsets[place + 1], start + offsets[place]);
                ReadModularStream(br, found, nodesLeft, work);
            }
            info.decoded |= DECODED_TREES;
            found.checked = true;
        }

        // The start of a frame's first section, which holds, in this order:
        // patches, splines, noise parameters, the LF channels'
        // dequantisation weights, then a VarDCT frame's quantiser (and more
        // of it), then GlobalModular. br is left after the quantiser, or
        // for a modular frame at GlobalModular.
        void ReadLfGlobal(TBitReader & br, TFrame & frame, TInfo & info, TWork & work)
        {
            if (frame.flags & FLAG_PATCHES)
            {
                frame.patches = SkipPatches(br, info.extraChannels, work);
                frame.hasPatches = true;
                info.decoded |= DECODED_PATCHES;
            }
            if (frame.flags & FLAG_SPLINES)
            {
                frame.splines = SkipSplines(br, work);
                frame.hasSplines = true;
                info.decoded |= DECODED_SPLINES;
            }
            if (frame.flags & FLAG_NOISE)
                for (int i = 0; i < 8; ++i)
                    br.Bits(10);
            if (!br.Bool())
            {
                double weights[3];
                for (int i = 0; i < 3; ++i)
                    weights[i] = br.F16() / 128;
                std::copy(weights, weights + 3, frame.lfDequant);
                frame.hasLfDequant = true;
            }
            if (frame.modular)
                return;
            frame.globalScale =uint32_t(br.U32(BitsOffset(11, 1), BitsOffset(11, 2049), BitsOffset(12, 4097), BitsOffset(16, 8193)));
            frame.hasGlobalScale = true;
            frame.quantDc = uint32_t(br.U32(Val(16), BitsOffset(5, 1), BitsOffset(8, 1), BitsOffset(16, 1)));
            frame.hasQuantDc = true;
        }

        // One frame's header and table of contents, a VarDCT frame's
        // quantiser and, with trees, the trees and transforms of a modular
        // frame that is shown; returns where the frame's sections end,
        // which can lie past the data.
        uint64_t ReadFrame(const unsigned char * data, uint64_t size, uint64_t pos, TInfo & info, TFrame & frame, bool trees, TWork & work)
        {
            TBitReader br(data, size, pos);
            ReadFrameHeader(br, info, frame);
            frame.tocEntries = CountSections(frame);
            if (frame.tocEntries > 65536)
                Stop("too many TOC entries");
            frame.tocPermuted = br.Bool();
            // The place of each section among those stored; empty where
            // they are stored in their order.
            std::vector<uint32_t> places;
            if (frame.tocPermuted)
            {
                ReadTocPermutation(br, frame.tocEntries, work, places);
                info.decoded |= DECODED_TOC;
            }
            const uint64_t first = places.empty() ? 0 : places[0];
            trees = trees && frame.modular && (frame.type == REGULAR || frame.type == SKIP_PROGRESSIVE);
            br.ToByteBoundary();
            // Where each stored section starts and the last one ends,
            // counted from the first one's start: kept only for the trees.
            // It grows as the sizes are read, so the data bounds it.
            std::vector<uint64_t> offsets;
            uint64_t total = 0, before = 0, firstSize = 0;
            for (uint64_t i = 0; i < frame.tocEntries; ++i)
            {
                const uint64_t section = br.U32(BitsOffset(10), BitsOffset(14, 1024), BitsOffset(22, 17408), BitsOffset(30, 4211712));
                if (trees)
                    offsets.push_back(total);
                if (i < first)
                    before += section;
                else if (i == first)
                    firstSize = section;
                total += section;
            }
            if (trees)
                offsets.push_back(total);
            br.ToByteBoundary();
            const uint64_t start = br.BytePos(), end = start + total;
            if ((!frame.modular || trees) && end <= size)
            {
                try
                {
                    TBitReader lfGlobal(data, start + before + firstSize, start + before);
                    ReadLfGlobal(lfGlobal, frame, info, work);
                    if (frame.modular)
                        ReadTrees(data, start, offsets, places, lfGlobal, frame, info, work);
                }
                catch (const TStop & stop)
                {
                    frame.stopped = stop.reason;
                }
            }
            return end;
        }

        void ReadCodestream(const unsigned char * data, uint64_t size, TInfo & info, TWork & work)
        {
            if (size < 2 || data[0] != 0xFF || data[1] != 0x0A)
                Stop("no codestream signature");
            TBitReader br(data, size, 2);
            ReadImageHeader(br, info);
            if (info.wantIcc)
            {
                info.iccSize = SkipIcc(br, work);
                info.decoded |= DECODED_ICC;
            }
            br.ToByteBoundary();
            uint64_t pos = br.BytePos();

            if (info.hasPreview)
            {
                TFrame preview(info.previewWidth, info.previewHeight);
                pos = ReadFrame(data, size, pos, info, preview, false, work);
            }

            uint64_t count = 0;
            while (true)
            {
                // Only the frame that is described needs its trees read.
                TFrame frame(info.width, info.height);
                const uint64_t end = ReadFrame(data, size, pos, info, frame, !info.hasFrame, work);
                ++count;
                if (!info.hasFrame && (frame.type == REGULAR || frame.type == SKIP_PROGRESSIVE))
                {
                    info.hasFrame = true;
                    info.frame = frame;
                }
                if (end > size)
                {
                    info.framesRead = count;
                    Stop("a frame's sections run past the end of the codestream");
                }
                pos = end;
                if (frame.isLast)
                    break;
            }
            info.framesRead = count;
            info.tocOk = pos == size ? 1 : 0;
            if (info.hasFrame && info.frame.stopped)
                Stop(info.frame.stopped);
        }

        // The codestream of a container file: the payload of its jxlc box,
        // or of its jxlp boxes joined in the order of their index fields,
        // which is not always their order in the file. joined holds the
        // bytes where they had to be put together.
        void ReadBoxes(const unsigned char * data, uint64_t size, TInfo & info, std::vector<unsigned char> & joined,
            const unsigned char * & stream, uint64_t & streamSize)
        {
            struct TPart
            {
                uint32_t index;
                uint64_t from, to;
                bool operator<(const TPart & other) const
                {
                    return index != other.index ? index < other.index : from != other.from ? from < other.from : to < other.to;
                }
            };
            std::vector<TPart> parts;
            uint64_t pos = 0;
            while (size - pos >= 8)
            {
                uint64_t length = uint64_t(data[pos]) << 24 | uint64_t(data[pos + 1]) << 16 | uint64_t(data[pos + 2]) << 8 | data[pos + 3];
                const unsigned char * kind = data + pos + 4;
                uint64_t header = 8;
                if (length == 1)
                {
                    if (size - pos < 16)
                        break;
                    length = 0;
                    for (int i = 8; i < 16; ++i)
                        length = length << 8 | data[pos + i];
                    header = 16;
                }
                if (length != 0 && length < header)
                {
                    info.boxStopped = "box with an impossible size";
                    break;
                }
                // A box of length 0 runs to the end of the file.
                const bool beyond = length > size - pos;
                const uint64_t end = length == 0 || beyond ? size : pos + length;
                const uint64_t payload = pos + header;
                if (std::memcmp(kind, "jxlc", 4) == 0)
                    parts.push_back(TPart{ 0, payload, end });
                else if (std::memcmp(kind, "jxlp", 4) == 0 && size - payload >= 4)
                {
                    const uint32_t index = uint32_t(data[payload]) << 24 | uint32_t(data[payload + 1]) << 16 | uint32_t(data[payload + 2]) << 8 | data[payload + 3];
                    parts.push_back(TPart{ index & 0x7FFFFFFF, payload + 4, end });
                }
                else if (std::memcmp(kind, "jbrd", 4) == 0)
                    info.jbrd = true;
                if (beyond)
                    break;
                pos = end;
            }
            if (!std::is_sorted(parts.begin(), parts.end(), [](const TPart & a, const TPart & b) { return a.index < b.index; }))
                std::sort(parts.begin(), parts.end());

            size_t filled = 0;
            const TPart * only = NULL;
            for (size_t i = 0; i < parts.size(); ++i)
                if (parts[i].to > parts[i].from)
                {
                    ++filled;
                    only = &parts[i];
                }
            if (filled == 1)
            {
                stream = data + only->from;
                streamSize = only->to - only->from;
                return;
            }
            for (size_t i = 0; i < parts.size(); ++i)
                if (parts[i].to > parts[i].from)
                    joined.insert(joined.end(), data + parts[i].from, data + parts[i].to);
            stream = joined.data();
            streamSize = joined.size();
        }

        const unsigned char CONTAINER_SIGNATURE[12] = { 0, 0, 0, 0x0C, 'J', 'X', 'L', ' ', 0x0D, 0x0A, 0x87, 0x0A };

        void Follow(const unsigned char * data, uint64_t size, TInfo & info)
        {
            std::vector<unsigned char> joined;
            const uint64_t fileSize = size;
            if (size >= sizeof(CONTAINER_SIGNATURE) && std::memcmp(data, CONTAINER_SIGNATURE, sizeof(CONTAINER_SIGNATURE)) == 0)
            {
                info.container = true;
                ReadBoxes(data, size, info, joined, data, size);
                if (size == 0)
                    Stop(info.boxStopped ? info.boxStopped : "no codestream box");
            }
            else if (size < 2 || data[0] != 0xFF || data[1] != 0x0A)
                Stop("not a JPEG XL file");
            TWork work = { fileSize < (WORK_MAX - WORK_BASE) / WORK_PER_BYTE ? WORK_BASE + WORK_PER_BYTE * fileSize : WORK_MAX };
            ReadCodestream(data, size, info, work);
        }

        void Read(const unsigned char * data, size_t size, TInfo & info)
        {
            try
            {
                if (data == NULL)
                    size = 0;
                Follow(data, size, info);
                info.stopped = info.boxStopped;
            }
            catch (const TStop & stop)
            {
                info.stopped = stop.reason;
            }
            catch (...) // no memory for the tables
            {
                info.stopped = "error";
            }
        }

        //---------------------------------------------------------------------
        // From the quantiser back to the distance the encoder was asked for.

        // libjxl sets the LF quantiser from the distance alone (InitialQuantDC
        // in enc_adaptive_quantization.cc): numerator / effective distance,
        // where the effective distance is knee * (distance / knee) ^ power,
        // kept between half the distance and the distance. Three sets of
        // numerator, knee and power are known, each named after the libjxl
        // version whose files first showed it (the last is in the sources
        // from 0.9 on).
        struct TLfCurve
        {
            const char * name;
            double numerator, knee, power;
        };
        const TLfCurve LF_CURVE_07 = { "0.7", 1.12, 2.9, 0.57 };
        const TLfCurve LF_CURVE_08 = { "0.8", 1.1, 1.5, 0.66 };
        const TLfCurve LF_CURVE_010 = { "0.10", 1.095924047623553, 0.3, 0.83 };
        const double LF_QUANT_MAX = 50.0;
        const double NO_END = std::numeric_limits<double>::infinity();

        // Which curve an encoder used is not stored. What else libjxl
        // writes for a distance narrows it down; by generation, from the
        // sources of 0.6.1, 0.7.0, 0.8.2, 0.9.2, 0.10.2, 0.11.2, 0.12.0 and
        // 0.13.0 (quantizer.cc, enc_frame.cc) and checked on files of each:
        //
        //   cap      the global scale is at most cap * the LF quantiser, so
        //            quant_dc is 65536 / cap or more, and exactly that
        //            where the cap holds (always below effort 5, often
        //            above);
        //   first, steps, more
        //            x_qm_scale is first plus one for each step the
        //            distance is past; with more the picture's content can
        //            raise it;
        //   lowXQm   x_qm_scale 3 below LOW_X_QM_DISTANCE whatever the
        //            steps say;
        //   lfFrame  from LF_FRAME_DISTANCE on, a full-size picture's LF is
        //            coded in a frame of its own unasked: at every effort,
        //            or (slow) from effort 4 up.
        enum { LF_FRAME_NEVER, LF_FRAME_SLOW, LF_FRAME_ALWAYS };
        struct TGeneration
        {
            const TLfCurve * curve;
            double cap;
            int first, stepCount;
            double steps[4];
            bool more, lowXQm;
            int lfFrame;
        };
        // In the order of GENERATIONS, each named after its first version.
        enum { GENERATION_06, GENERATION_07, GENERATION_08, GENERATION_09, GENERATION_011, GENERATION_COUNT };
        const TGeneration GENERATIONS[GENERATION_COUNT] = {
            { &LF_CURVE_07, 4096.0, 1, 3, { 0.65, 1.25, 9.0 }, false, false, LF_FRAME_ALWAYS },
            { &LF_CURVE_07, 4096.0 * 1.6, 2, 2, { 1.25, 9.0 }, false, true, LF_FRAME_SLOW },
            { &LF_CURVE_08, 4096.0 * 1.6, 2, 2, { 1.25, 9.0 }, false, true, LF_FRAME_NEVER },
            { &LF_CURVE_010, 4096.0 * 1.6, 2, 4, { 1.25, 7.0, 15.0, 24.0 }, true, false, LF_FRAME_NEVER },
            { &LF_CURVE_010, 4096.0 * 1.6, 3, 3, { 2.5, 5.5, 9.5 }, true, false, LF_FRAME_NEVER } };
        const double LOW_X_QM_DISTANCE = 0.299;
        const double LF_FRAME_DISTANCE = 4.5;

        // Every libjxl since 0.6 picks the number of edge-preserving filter
        // passes from the distance: one more at each of these, unless the
        // caller sets the passes or asks for faster decoding. For a picture
        // stored at half size it is the distance of the half-size picture,
        // as the quantiser's is.
        const double EPF_STEPS[5] = { 0.0, 0.7, 1.5, 4.0, NO_END };

        // Where libjxl does not search for the best quantisation, the
        // global scale is int(numerator / distance), unless the cap holds:
        // the first numerator at efforts 5 to 7 from libjxl 0.10 on, the
        // second below effort 5 from 0.7 on.
        const double GLOBAL_SCALE_NUMERATOR = 65536 * 0.39 / 5;
        const double GLOBAL_SCALE_NUMERATOR_FAST = 65536 * 0.79 / 5;
        const uint32_t GLOBAL_SCALE_MAX = 32768;

        // The settings people ask for are round: a distance that is a
        // multiple of ROUND_STEPS' step for its size, or the distance of a
        // whole quality. The roundest are a multiple of ROUNDEST_STEP, a
        // quality that is a multiple of ROUNDEST_QUALITY, and any quality
        // from ROUNDEST_FROM_QUALITY up.
        struct TRoundStep
        {
            double limit, step;
        };
        const TRoundStep ROUND_STEPS[4] = { { 1.0, 0.05 }, { 5.0, 0.1 }, { 10.0, 0.5 }, { 1e9, 1.0 } };
        const double ROUNDEST_STEP = 0.5;
        const int ROUNDEST_QUALITY = 5, ROUNDEST_FROM_QUALITY = 90;
        const double ROUND_SLACK = 1e-5;
        const int QUALITIES = 99, LOW_QUALITIES = 29;

        // A quotient that stops the reading where the divisor is 0, as a
        // division does in the Python reader.
        double Ratio(double a, double b)
        {
            if (b == 0)
                Stop("error");
            return a / b;
        }

        // The encoder's LF quantiser for a distance.
        double LfQuant(double distance, const TLfCurve & curve)
        {
            const double effective = std::max(0.5 * distance, std::min(distance, curve.knee * std::pow(distance / curve.knee, curve.power)));
            return std::min(curve.numerator / effective, LF_QUANT_MAX);
        }

        // LfQuant backwards; at LF_QUANT_MAX it gives the largest distance.
        double DistanceOfLfQuant(double quant, const TLfCurve & curve)
        {
            const double effective = curve.numerator / quant;
            if (effective <= curve.knee)
                return effective;
            return std::min(curve.knee * std::pow(effective / curve.knee, 1 / curve.power), 2 * effective);
        }

        // The quant_dc integer the encoder stores for an LF quantiser.
        int64_t StoredQuantDc(double quant, uint32_t globalScale)
        {
            return std::min(int64_t(quant * 65536 / globalScale + 0.5), int64_t(65536));
        }

        // cjxl's distance for a --quality of 1 to 99 (libjxl's
        // JxlEncoderDistanceFromQuality), and for one below 30 before
        // libjxl 0.9.
        double DistanceOfQuality(int quality)
        {
            if (quality >= 30)
                return 0.1 + (100 - quality) * 0.09;
            return 53.0 / 3000 * quality * quality - 23.0 / 20 * quality + 25;
        }

        double DistanceOfLowQualityBefore09(int quality)
        {
            return 6.4 + std::pow(2.5, (30 - quality) / 5.0) / 6.25;
        }

        // The distances of the whole qualities, worked out once.
        struct TQualityDistances
        {
            double current[QUALITIES], before09[LOW_QUALITIES];

            TQualityDistances()
            {
                for (int quality = 1; quality <= QUALITIES; ++quality)
                    current[quality - 1] = DistanceOfQuality(quality);
                for (int quality = 1; quality <= LOW_QUALITIES; ++quality)
                    before09[quality - 1] = DistanceOfLowQualityBefore09(quality);
            }
        };

        const TQualityDistances & QualityDistances()
        {
            static const TQualityDistances distances;
            return distances;
        }

        // Round settings, each a distance to six decimals with its rank: 0
        // for the roundest, 1 for the others.
        struct TSettings
        {
            struct TSetting
            {
                double distance;
                int rank;
            };
            TSetting items[1 + QUALITIES + LOW_QUALITIES];
            int count;

            void Add(double distance, bool roundest)
            {
                const double key = std::nearbyint(distance * 1e6) / 1e6;
                const int rank = roundest ? 0 : 1;
                for (int i = 0; i < count; ++i)
                    if (items[i].distance == key)
                    {
                        items[i].rank = std::min(items[i].rank, rank);
                        return;
                    }
                items[count].distance = key;
                items[count++].rank = rank;
            }
        };

        // The round settings between two distances. None where there is
        // none, or where the distances are far enough apart to hold two
        // multiples of their step.
        void RoundSettings(double low, double high, TSettings & found)
        {
            found.count = 0;
            double step = 0;
            for (int i = 0; i < 4 && step == 0; ++i)
                if (low < ROUND_STEPS[i].limit)
                    step = ROUND_STEPS[i].step;
            if (step == 0)
                return;
            const double multiple = std::ceil(low / step - 1e-9) * step;
            if (multiple <= high)
            {
                if (multiple + step <= high)
                    return;
                const double halves = multiple / ROUNDEST_STEP;
                found.Add(multiple, std::fabs(halves - std::floor(halves + 0.5)) < 1e-6);
            }
            const TQualityDistances & distances = QualityDistances();
            for (int quality = 1; quality <= QUALITIES; ++quality)
                if (low <= distances.current[quality - 1] && distances.current[quality - 1] <= high)
                    found.Add(distances.current[quality - 1], quality % ROUNDEST_QUALITY == 0 || quality >= ROUNDEST_FROM_QUALITY);
            for (int quality = 1; quality <= LOW_QUALITIES; ++quality)
                if (low <= distances.before09[quality - 1] && distances.before09[quality - 1] <= high)
                    found.Add(distances.before09[quality - 1], quality % ROUNDEST_QUALITY == 0);
        }

        // The roundest setting between two distances; 0, which is no
        // setting's distance, when there is none or two are as round.
        double RoundSetting(double low, double high)
        {
            TSettings found;
            RoundSettings(low, high, found);
            int best = 1, same = 0;
            double setting = 0;
            for (int i = 0; i < found.count; ++i)
                best = std::min(best, found.items[i].rank);
            for (int i = 0; i < found.count; ++i)
                if (found.items[i].rank == best)
                {
                    setting = found.items[i].distance;
                    ++same;
                }
            return same == 1 ? setting : 0;
        }

        // 0 for the roundest settings, 1 for the others.
        int RoundRank(double distance)
        {
            TSettings found;
            RoundSettings(distance * (1 - ROUND_SLACK), distance * (1 + ROUND_SLACK), found);
            int rank = 1;
            for (int i = 0; i < found.count; ++i)
                rank = std::min(rank, found.items[i].rank);
            return rank;
        }

        struct TRange
        {
            double low, high;
        };

        // The distances for which a generation stores this x_qm_scale, as
        // up to two ranges; returns how many.
        int XQmRanges(const TGeneration & generation, int xQmScale, TRange ranges[2])
        {
            // The steps, with 0 before them and no end after.
            struct TSteps
            {
                static double At(const TGeneration & generation, int index)
                {
                    return index == 0 ? 0.0 : index <= generation.stepCount ? generation.steps[index - 1] : NO_END;
                }
            };
            const int index = xQmScale - generation.first;
            if (generation.more)
            {
                if (index < 0)
                    return 0;
                ranges[0].low = 0.0;
                ranges[0].high = TSteps::At(generation, std::min(index, generation.stepCount) + 1);
                return 1;
            }
            int count = 0;
            if (index >= 0 && index <= generation.stepCount)
            {
                double low = TSteps::At(generation, index);
                const double high = TSteps::At(generation, index + 1);
                if (generation.lowXQm)
                    low = std::max(low, LOW_X_QM_DISTANCE);
                if (low < high)
                {
                    ranges[count].low = low;
                    ranges[count++].high = high;
                }
            }
            if (generation.lowXQm && xQmScale == 3)
            {
                ranges[count].low = 0.0;
                ranges[count++].high = LOW_X_QM_DISTANCE;
            }
            return count;
        }

        // How a generation could have written a frame's values: the
        // distances its curve gives for the LF quantisers that round to
        // quant_dc, cut down to those the generation writes this
        // x_qm_scale and these filter passes for. share is how much of
        // them is left after the cut, 1 for all.
        //
        // setting is 0 unless quant_dc is the generation's smallest, as it
        // is where the cap holds: the global scale, int(cap * LF
        // quantiser), then gives the distance closely, and setting is the
        // round setting it fits, if it fits one.
        struct TFit
        {
            double low, distance, high, setting, share;
        };

        // False where the generation could not have written the values.
        // epfIters -1 leaves the filter passes out; lfFrame -1 says the
        // frame cannot show whether the generation would have made an LF
        // frame, 0 that there is none, 1 that there is one.
        bool GenerationFit(const TGeneration & generation, uint32_t globalScale, uint32_t quantDc, int xQmScale, int epfIters,
            int lfFrame, TFit & best)
        {
            const double cap = generation.cap;
            const TLfCurve & curve = *generation.curve;
            const uint32_t least = uint32_t(65536 / cap + 0.5);
            if (quantDc < least)
                return false;
            // quant_dc = int(quant * 65536 / global scale + 0.5), and the
            // cap keeps quant * cap >= global scale.
            const double quantLow = std::max(globalScale * (quantDc - 0.5) / 65536, globalScale / cap);
            const double quantHigh = globalScale * (quantDc + 0.5) / 65536;
            if (quantLow >= quantHigh)
                return false;
            const double low = DistanceOfLfQuant(quantHigh, curve), high = DistanceOfLfQuant(quantLow, curve);
            const double centre = DistanceOfLfQuant(double(uint64_t(globalScale) * quantDc) / 65536, curve);
            const bool capped = quantDc == least;
            double cappedLow = 0, cappedHigh = 0;
            if (capped)
            {
                cappedLow = DistanceOfLfQuant((globalScale + 1.0) / cap, curve);
                cappedHigh = DistanceOfLfQuant(globalScale / cap, curve);
            }
            bool found = false;
            TRange ranges[2];
            const int count = XQmRanges(generation, xQmScale, ranges);
            for (int i = 0; i < count; ++i)
            {
                double rangeLow = ranges[i].low, rangeHigh = ranges[i].high;
                if (epfIters >= 0)
                {
                    rangeLow = std::max(rangeLow, EPF_STEPS[epfIters]);
                    rangeHigh = std::min(rangeHigh, EPF_STEPS[epfIters + 1]);
                }
                const double fitLow = std::max(low, rangeLow), fitHigh = std::min(high, rangeHigh);
                if (fitLow > fitHigh)
                    continue;
                // Without the frame the file is this generation's only
                // below effort 4, where the cap holds or the global scale
                // tells the distance.
                if (generation.lfFrame != LF_FRAME_NEVER && lfFrame == 0 && fitLow >= LF_FRAME_DISTANCE &&
                    !(capped && generation.lfFrame == LF_FRAME_SLOW))
                    continue;
                TFit fit;
                fit.setting = capped ? RoundSetting(std::max(cappedLow * (1 - ROUND_SLACK), fitLow),
                    std::min(cappedHigh * (1 + ROUND_SLACK), fitHigh)) : 0;
                fit.share = Ratio(std::log(fitHigh / fitLow), std::log(high / low));
                fit.low = fitLow;
                fit.distance = std::min(std::max(centre, fitLow), fitHigh);
                fit.high = fitHigh;
                if (!found || (fit.setting != 0 && best.setting == 0) ||
                    ((fit.setting != 0) == (best.setting != 0) && fit.share > best.share))
                    best = fit;
                found = true;
            }
            return found;
        }

        // The distance, if the global scale is int(numerator / distance),
        // below the generation's cap, and quant_dc, x_qm_scale and the
        // filter passes are what the generation stores for that distance;
        // else 0.
        double GlobalScaleDistance(uint32_t globalScale, uint32_t quantDc, double numerator, const TGeneration & generation,
            int xQmScale, int epfIters)
        {
            if (globalScale >= GLOBAL_SCALE_MAX)
                return 0;
            const TLfCurve & curve = *generation.curve;
            const double low = numerator / (globalScale + 1), high = numerator / globalScale;
            if (globalScale > generation.cap * LfQuant(low, curve))
                return 0;
            if (!(StoredQuantDc(LfQuant(high, curve), globalScale) <= int64_t(quantDc) &&
                int64_t(quantDc) <= StoredQuantDc(LfQuant(low, curve), globalScale)))
                return 0;
            TRange ranges[2];
            const int count = XQmRanges(generation, xQmScale, ranges);
            bool within = false;
            for (int i = 0; i < count; ++i)
                within = within || (ranges[i].low <= high && low <= ranges[i].high);
            if (!within)
                return 0;
            if (epfIters >= 0 && (high < EPF_STEPS[epfIters] || low >= EPF_STEPS[epfIters + 1]))
                return 0;
            return numerator / (globalScale + 0.5);
        }

        // One reading of a frame's stored values: the global scale tells
        // the distance, the cap does under a curve, or a curve read
        // backwards turns the LF quantiser into one. weight says how much
        // of what quant_dc's rounding allows the reading covers.
        enum { READING_GLOBAL_SCALE, READING_CAP, READING_LF };
        struct TReading
        {
            int kind;
            const TLfCurve * curve;
            double low, distance, high, weight;
        };

        // The readings in the order they are met: at most the global
        // scale's and one for each curve.
        struct TReadings
        {
            TReading items[4];
            int count;

            void Add(int kind, const TLfCurve * curve, double low, double distance, double high, double weight)
            {
                const TReading reading = { kind, curve, low, distance, high, weight };
                items[count++] = reading;
            }

            void Only(int kind, const TLfCurve * curve, double distance)
            {
                count = 0;
                Add(kind, curve, distance, distance, distance, 1);
            }
        };

        // The distance the encoder was asked for, under each reading the
        // stored values fit; none when none fits, which no libjxl file is
        // known to do:
        //
        // * the global scale's alone when it tells the distance: it is
        //   int(numerator / distance) for the numerator of efforts 5 to 7,
        //   or for that of the efforts below where that gives a round
        //   setting and no capped reading gives another;
        // * the global scale's and curves of the generations before 0.9,
        //   when the first form holds for a distance that is not a round
        //   setting and those generations fit too: their search for the
        //   best quantisation leaves such a global scale by chance, and the
        //   two cannot be told apart;
        // * the cap's when the cap holds and, of the readings that pin the
        //   distance down, one alone gives a round setting, or one rounder
        //   than the others': that one;
        // * else one for each LF curve that a generation could have used:
        //   the LF quantiser a file stores is globalScale * quantDc /
        //   65536, and a curve read backwards turns it into a distance. The
        //   weight adds up the generations' shares: one that fits only at
        //   the edge of what quant_dc's rounding allows counts little.
        //
        // Where no reading fits the filter passes (the caller of the
        // encoder set them) they are left out. lfFrame says whether the LF
        // is coded in a frame of its own, -1 for a picture stored smaller,
        // which never has one.
        void DistanceCandidates(uint32_t globalScale, uint32_t quantDc, int xQmScale, int lfFrame, int epfIters, TReadings & readings)
        {
            readings.count = 0;
            const int withAndWithout[2] = { epfIters, -1 };
            for (int attempt = 0; attempt < 2; ++attempt)
                for (int name = GENERATION_09; name <= GENERATION_011; ++name)
                {
                    const double distance = GlobalScaleDistance(globalScale, quantDc, GLOBAL_SCALE_NUMERATOR, GENERATIONS[name],
                        xQmScale, withAndWithout[attempt]);
                    if (distance == 0)
                        continue;
                    readings.Only(READING_GLOBAL_SCALE, NULL, distance);
                    if (RoundSetting(GLOBAL_SCALE_NUMERATOR / (globalScale + 1), GLOBAL_SCALE_NUMERATOR / globalScale) != 0)
                        return;
                    for (int i = 0; i < GENERATION_COUNT; ++i)
                    {
                        const TGeneration & generation = GENERATIONS[i];
                        TFit fit;
                        if (generation.curve == GENERATIONS[name].curve ||
                            !GenerationFit(generation, globalScale, quantDc, xQmScale, withAndWithout[attempt], lfFrame, fit))
                            continue;
                        bool has = false;
                        for (int j = 1; j < readings.count; ++j)
                            has = has || readings.items[j].curve == generation.curve;
                        if (!has)
                            readings.Add(READING_LF, generation.curve, fit.low, fit.distance, fit.high, fit.share);
                    }
                    return;
                }

            struct TCurveFit
            {
                const TLfCurve * curve;
                TFit fit;
            };
            TCurveFit fits[GENERATION_COUNT];
            int count = 0, fastName = -1;
            double fast = 0;
            for (int attempt = 0; attempt < 2; ++attempt)
            {
                fast = 0;
                fastName = -1;
                for (int name = GENERATION_07; name <= GENERATION_011 && fast == 0; ++name)
                {
                    fast = GlobalScaleDistance(globalScale, quantDc, GLOBAL_SCALE_NUMERATOR_FAST, GENERATIONS[name], xQmScale,
                        withAndWithout[attempt]);
                    if (fast != 0)
                        fastName = name;
                }
                count = 0;
                for (int i = 0; i < GENERATION_COUNT; ++i)
                {
                    const TGeneration & generation = GENERATIONS[i];
                    TFit fit;
                    if (!GenerationFit(generation, globalScale, quantDc, xQmScale, withAndWithout[attempt], lfFrame, fit))
                        continue;
                    int at = 0;
                    while (at < count && fits[at].curve != generation.curve)
                        ++at;
                    if (at < count)
                    {
                        // Two generations of one curve: their distances'
                        // geometric mean, each counted by its share.
                        const TFit old = fits[at].fit;
                        const double weight = old.share + fit.share;
                        fit.low = std::min(old.low, fit.low);
                        fit.distance = std::exp(Ratio(old.share * std::log(old.distance) + fit.share * std::log(fit.distance), weight));
                        fit.high = std::max(old.high, fit.high);
                        fit.setting = old.setting != 0 ? old.setting : fit.setting;
                        fit.share = weight;
                    }
                    else
                        fits[count++].curve = generation.curve;
                    fits[at].fit = fit;
                }
                if (count || fast != 0)
                    break;
            }
            if (!count && fast == 0)
                return;
            // libjxl 0.6 and 0.7 code the LF in a frame of its own from
            // LF_FRAME_DISTANCE on; later ones only when asked to.
            if (lfFrame == 1)
                for (int i = 0; i < count; ++i)
                    if (fits[i].curve == &LF_CURVE_07 && fits[i].fit.high >= LF_FRAME_DISTANCE)
                    {
                        fits[0] = fits[i];
                        count = 1;
                        if (fastName != GENERATION_07)
                            fast = 0;
                    }
            bool settings = false;
            for (int i = 0; i < count; ++i)
                settings = settings || fits[i].fit.setting != 0;
            const double fastSetting = fast == 0 ? 0 :
                RoundSetting(GLOBAL_SCALE_NUMERATOR_FAST / (globalScale + 1), GLOBAL_SCALE_NUMERATOR_FAST / globalScale);
            if (fastSetting != 0 && !settings)
            {
                readings.Only(READING_GLOBAL_SCALE, NULL, fast);
                return;
            }
            if (fastSetting == 0 && settings)
            {
                // The roundest of the settings, if those as round are one
                // distance; of their curves the first by name stands for
                // it.
                int best = 1;
                for (int i = 0; i < count; ++i)
                    if (fits[i].fit.setting != 0)
                        best = std::min(best, RoundRank(fits[i].fit.setting));
                const TCurveFit * chosen = NULL;
                bool one = true;
                for (int i = 0; i < count; ++i)
                    if (fits[i].fit.setting != 0 && RoundRank(fits[i].fit.setting) == best)
                    {
                        if (chosen && fits[i].fit.setting != chosen->fit.setting)
                            one = false;
                        if (!chosen || std::strcmp(fits[i].curve->name, chosen->curve->name) < 0)
                            chosen = &fits[i];
                    }
                if (one)
                {
                    readings.Only(READING_CAP, chosen->curve, chosen->fit.setting);
                    return;
                }
            }
            // A search for the best quantisation can leave any global
            // scale, that of the fast efforts for another distance
            // included: without a round setting it tells nothing unless no
            // curve fits.
            if (!count)
            {
                readings.Only(READING_GLOBAL_SCALE, NULL, fast);
                return;
            }
            for (int i = 0; i < count; ++i)
                readings.Add(READING_LF, fits[i].curve, fits[i].fit.low, fits[i].fit.distance, fits[i].fit.high, fits[i].fit.share);
        }

        void AppendBasis(char * basis, const char * text)
        {
            size_t used = std::strlen(basis);
            while (*text && used + 1 < BASIS_SIZE)
                basis[used++] = *text++;
            basis[used] = 0;
        }

        // One figure from DistanceCandidates into result; false when no
        // reading fits. Where several curves fit, the distance is the
        // geometric mean of their candidates, each counted by its weight,
        // and the low and high are the ends of what the candidates allow.
        // Where the global scale's form holds beside curves, the distance
        // is the form's. It is exact where the global scale or the cap
        // gives it alone.
        bool EstimateDistance(uint32_t globalScale, uint32_t quantDc, int xQmScale, int lfFrame, int epfIters, TJxlQuality & result,
            char * basis)
        {
            TReadings readings;
            DistanceCandidates(globalScale, quantDc, xQmScale, lfFrame, epfIters, readings);
            if (!readings.count)
                return false;
            const TReading * items = readings.items;
            double low = items[0].low, high = items[0].high, distance = items[0].distance;
            for (int i = 1; i < readings.count; ++i)
            {
                low = std::min(low, items[i].low);
                high = std::max(high, items[i].high);
            }
            if (readings.count > 1 && items[0].kind != READING_GLOBAL_SCALE)
            {
                double weight = 0, sum = 0;
                for (int i = 0; i < readings.count; ++i)
                {
                    weight += items[i].weight;
                    sum += items[i].weight * std::log(items[i].distance);
                }
                distance = std::exp(Ratio(sum, weight));
            }
            result.distance = distance;
            result.distanceLow = low;
            result.distanceHigh = high;
            result.exact = readings.count == 1 && items[0].kind != READING_LF;

            basis[0] = 0;
            if (items[0].kind == READING_GLOBAL_SCALE)
                AppendBasis(basis, readings.count > 1 ? "global_scale or lf " : "global_scale");
            else
                AppendBasis(basis, items[0].kind == READING_CAP ? "cap " : "lf ");
            for (int i = items[0].kind == READING_GLOBAL_SCALE ? 1 : 0; i < readings.count; ++i)
            {
                AppendBasis(basis, items[i].curve->name);
                if (i + 1 < readings.count)
                    AppendBasis(basis, "|");
            }
            return true;
        }

        //---------------------------------------------------------------------
        // From a modular frame's trees back to the distance.

        // libjxl's lossy modular mode stores XYB as integers, X in units of
        // 1 / scale, Y and B in units of 16 / scale; the units are written
        // as the frame's LF weights. With its default squeeze it then
        // divides every squeezed channel by a number that grows with the
        // distance, the largest int(numerator * distance ^ power); the
        // trees carry these numbers from the effort on that learns a tree.
        // By generation, from enc_modular.cc of 0.7.0, 0.11.2 and 0.12.0
        // and checked on files of 0.7 to 0.13.
        //
        // Such a frame does not look like a VarDCT frame of the same
        // distance. knee and slope give the VarDCT distance that measures
        // the same (against JPEGs of the same pictures): the distance
        // itself up to the knee, and slope times what is past it.
        struct TModularGeneration
        {
            const char * name;
            const char * scaleName;
            double scale, numerator, power, knee, slope;
        };
        const TModularGeneration MODULAR_GENERATIONS[3] = {
            { "0.7", "32768", 32768.0, 614.4, 1.0, 1.5, 0.62 },
            { "0.11", "65536", 65536.0, 1228.8, 1.0, 1.5, 0.62 },
            { "0.12", "65536", 65536.0, 2048.0, 1.2, 0.0, 1.07 } };
        const double MODULAR_UNITS[3] = { 1.0, 16.0, 16.0 };
        // Without squeeze it quantises by the units instead: each is
        // 1 + slope * distance times as large.
        const double MODULAR_UNIT_SLOPES[3] = { 23.0, 14.0, 14.0 };
        // An LF weight is stored as a half-precision float, of 11
        // significant bits, and libjxl does not round to the nearest.
        const double HALF_FLOAT_SLACK = 1.0 / 1024;
        // libjxl takes no larger distance; a reading past it is not
        // libjxl's.
        const double DISTANCE_MAX = 25.0;

        // A distance range libjxl's lossy modular mode may have been
        // given: squeeze says it comes from the largest number the trees
        // multiply by, under the generation; else from the LF weights of a
        // frame without squeeze, under the generation's scale alone.
        struct TModularReading
        {
            bool squeeze;
            const TModularGeneration * generation;
            double low, high;
        };

        // Fills readings, one for each generation at most, and returns how
        // many: none when the weights are not libjxl's, or the trees carry
        // no such number.
        int ModularDistanceCandidates(uint64_t multiplier, bool squeeze, const double * weights, TModularReading readings[3])
        {
            int count = 0;
            for (int g = 0; g < 3; ++g)
            {
                const TModularGeneration & generation = MODULAR_GENERATIONS[g];
                double units[3];
                bool whole = true;
                for (int i = 0; i < 3; ++i)
                {
                    units[i] = weights[i] * generation.scale / MODULAR_UNITS[i];
                    whole = whole && std::fabs(units[i] - 1) <= HALF_FLOAT_SLACK;
                }
                if (whole)
                {
                    if (squeeze && multiplier > 1)
                    {
                        const double power = 1 / generation.power;
                        const double low = std::pow(double(multiplier) / generation.numerator, power);
                        if (low <= DISTANCE_MAX)
                        {
                            const TModularReading reading = { true, &generation, low,
                                std::pow(double(multiplier + 1) / generation.numerator, power) };
                            readings[count++] = reading;
                        }
                    }
                }
                else if (!squeeze && multiplier == 1)
                {
                    double low = (units[0] * (1 - HALF_FLOAT_SLACK) - 1) / MODULAR_UNIT_SLOPES[0];
                    double high = (units[0] * (1 + HALF_FLOAT_SLACK) - 1) / MODULAR_UNIT_SLOPES[0];
                    for (int i = 1; i < 3; ++i)
                    {
                        low = std::max(low, (units[i] * (1 - HALF_FLOAT_SLACK) - 1) / MODULAR_UNIT_SLOPES[i]);
                        high = std::min(high, (units[i] * (1 + HALF_FLOAT_SLACK) - 1) / MODULAR_UNIT_SLOPES[i]);
                    }
                    if (0 < low && low <= high && low <= DISTANCE_MAX)
                    {
                        // Two generations of one scale give one reading.
                        int at = 0;
                        while (at < count && readings[at].generation->scale != generation.scale)
                            ++at;
                        const TModularReading reading = { false, &generation, low, high };
                        readings[at] = reading;
                        if (at == count)
                            ++count;
                    }
                }
            }
            return count;
        }

        // The VarDCT distance that measures the same as a squeezed modular
        // frame of this distance; 0 for a frame without squeeze, which was
        // not measured at enough distances.
        double ModularAsVardct(double distance, const TModularReading & reading)
        {
            if (!reading.squeeze)
                return 0;
            const double knee = reading.generation->knee;
            return std::min(distance, knee) + reading.generation->slope * std::max(distance - knee, 0.0);
        }

        // One figure from ModularDistanceCandidates into result, when
        // there is a reading. A reading is exact when a round setting lies
        // in its range. Of two readings the one with a round setting is
        // taken; where that does not decide, the distances are the middle
        // of both.
        void EstimateModularDistance(uint64_t multiplier, bool squeeze, const double * weights, TJxlQuality & result, char * basis)
        {
            TModularReading readings[3];
            const int count = weights ? ModularDistanceCandidates(multiplier, squeeze, weights, readings) : 0;
            if (!count)
                return;
            double rounds[3];
            int chosen = -1, rounded = 0;
            for (int i = 0; i < count; ++i)
            {
                rounds[i] = RoundSetting(readings[i].low, readings[i].high);
                if (rounds[i] != 0)
                {
                    if (chosen < 0)
                        chosen = i;
                    ++rounded;
                }
            }
            basis[0] = 0;
            const bool both = count > 1 && rounded != 1;
            for (int i = both ? 0 : std::max(chosen, 0); i < (both ? count : std::max(chosen, 0) + 1); ++i)
            {
                if (basis[0])
                    AppendBasis(basis, " or ");
                AppendBasis(basis, readings[i].squeeze ? "squeeze " : "units ");
                AppendBasis(basis, readings[i].squeeze ? readings[i].generation->name : readings[i].generation->scaleName);
            }
            if (both)
            {
                double low = readings[0].low, high = readings[0].high, least = 0, most = 0;
                bool known = true;
                for (int i = 0; i < count; ++i)
                {
                    const double worth = ModularAsVardct(std::pow(readings[i].low * readings[i].high, 0.5), readings[i]);
                    known = known && worth != 0;
                    low = std::min(low, readings[i].low);
                    high = std::max(high, readings[i].high);
                    least = i ? std::min(least, worth) : worth;
                    most = i ? std::max(most, worth) : worth;
                }
                result.distance = std::pow(low * high, 0.5);
                result.distanceLow = low;
                result.distanceHigh = high;
                result.exact = false;
                result.vardctDistance = known ? std::pow(least * most, 0.5) : 0;
                return;
            }
            const TModularReading & reading = readings[std::max(chosen, 0)];
            result.exact = chosen >= 0;
            result.distance = result.exact ? rounds[chosen] : std::pow(reading.low * reading.high, 0.5);
            result.distanceLow = reading.low;
            result.distanceHigh = reading.high;
            result.vardctDistance = ModularAsVardct(result.distance, reading);
        }

        // A recompressed JPEG keeps its coefficients as the JPEG quantised
        // them: global scale 65536 and quant_dc 1, and the LF
        // dequantisation weights are the DC steps of the JPEG's
        // quantisation tables over JPEG_LF_STEP, in the order Cb, Y, Cr.
        const uint32_t JPEG_GLOBAL_SCALE = 65536, JPEG_QUANT_DC = 1;
        const int JPEG_LF_STEP = 8 * 255;
        const int JPEG_LUMA_DC = 16, JPEG_CHROMA_DC = 17;

        // The first entry of libjpeg's quantisation table for a quality.
        int LibjpegDcStep(int base, int quality)
        {
            const int scale = quality < 50 ? 5000 / quality : 200 - 2 * quality;
            return std::max(1, std::min(255, (base * scale + 50) / 100));
        }

        // What the headers mean.
        TJxlQuality Verdict(TInfo & info)
        {
            TJxlQuality result;
            result.storage = TJxlQuality::Unknown;
            result.modular = info.hasFrame && info.frame.modular;
            result.distance = result.distanceLow = result.distanceHigh = result.vardctDistance = 0;
            result.exact = false;
            result.noDistance = TJxlQuality::NoReason;
            info.basis[0] = 0;
            result.upsampling = info.hasFrame ? info.frame.upsampling : 1;
            result.jpegQualityLow = result.jpegQualityHigh = 0;
            result.jpegLumaStep = result.jpegChromaStep = 0;
            result.chroma = 10;

            const TFrame & frame = info.frame;
            const bool vardct = info.hasFrame && !frame.modular;
            const bool quantiser = info.hasFrame && frame.hasGlobalScale && frame.hasQuantDc;
            const bool jpegQuantiser = quantiser && frame.globalScale == JPEG_GLOBAL_SCALE && frame.quantDc == JPEG_QUANT_DC;
            if (info.jbrd || (vardct && info.hasImageHeader && !info.xyb && jpegQuantiser))
            {
                result.storage = TJxlQuality::Jpeg;
                const bool gray = info.colorSpace == SPACE_GRAY;
                if (info.hasFrame && !gray)
                {
                    // The modes are those of Cb, Y and Cr; a JPEG's layout
                    // is its luminance against its Cb.
                    const int across = SUBSAMPLING_HSHIFT[frame.subsampling[1]] - SUBSAMPLING_HSHIFT[frame.subsampling[0]];
                    const int down = SUBSAMPLING_VSHIFT[frame.subsampling[1]] - SUBSAMPLING_VSHIFT[frame.subsampling[0]];
                    if (across >= 0 && down >= 0)
                        result.chroma = (1 << across) * 10 + (1 << down);
                }
                if (info.hasFrame && frame.hasLfDequant && jpegQuantiser)
                {
                    int steps[3];
                    for (int i = 0; i < 3; ++i)
                    {
                        if (!std::isfinite(frame.lfDequant[i]))
                        {
                            info.stopped = "error";
                            return result;
                        }
                        steps[i] = int(frame.lfDequant[i] * JPEG_LF_STEP + 0.5);
                    }
                    result.jpegLumaStep = steps[1];
                    result.jpegChromaStep = steps[0];
                    for (int quality = 1; quality <= 100; ++quality)
                        if (LibjpegDcStep(JPEG_LUMA_DC, quality) == steps[1] &&
                            (gray || LibjpegDcStep(JPEG_CHROMA_DC, quality) == steps[0]))
                        {
                            if (result.jpegQualityLow == 0)
                                result.jpegQualityLow = quality;
                            result.jpegQualityHigh = quality;
                        }
                }
            }
            else if ((info.hasImageHeader && info.xyb) || vardct)
            {
                result.storage = TJxlQuality::Lossy;
                try
                {
                    if (info.hasFrame && frame.modular && frame.trees.checked)
                        EstimateModularDistance(frame.trees.multiplier, (frame.trees.transforms & (1 << TRANSFORM_SQUEEZE)) != 0,
                            frame.hasLfDequant ? frame.lfDequant : NULL, result, info.basis);
                    if (vardct && quantiser)
                    {
                        // The same quantiser leaves far more error without
                        // XYB, so its distance says nothing of the quality;
                        // and libjxl sets the smoothing flag only on a
                        // recompressed JPEG.
                        if (!info.xyb)
                            result.noDistance = TJxlQuality::NotXyb;
                        else if ((frame.flags & FLAG_SKIP_ADAPTIVE_LF_SMOOTHING) ||
                            !EstimateDistance(frame.globalScale, frame.quantDc, frame.xQmScale,
                                frame.upsampling > 1 ? -1 : (frame.flags & FLAG_USE_LF_FRAME) ? 1 : 0, frame.epfIters, result, info.basis))
                            result.noDistance = TJxlQuality::NotLibjxl;
                    }
                }
                catch (const TStop &)
                {
                    info.stopped = "error";
                }
            }
            else if (info.hasFrame && frame.modular)
            {
                const TTrees & trees = frame.trees;
                if (frame.upsampling > 1 || frame.extraUpsampling > 1 || trees.multiplier > 1 || trees.deltaPalette)
                    // Stored smaller than the picture, or with values
                    // divided.
                    result.storage = TJxlQuality::Lossy;
                else if (trees.checked)
                {
                    // Squeezed channels under a tree that tells no
                    // channels apart: libjxl's lossy mode at its fastest
                    // efforts, or its lossless progressive mode at the
                    // same efforts.
                    const bool fastSqueeze = (trees.transforms & (1 << TRANSFORM_SQUEEZE)) && !trees.channelProperties;
                    result.storage = fastSqueeze ? TJxlQuality::Unknown : TJxlQuality::Lossless;
                }
            }
            return result;
        }
    }

    TJxlQuality GetJxlQuality(const unsigned char * data, size_t size)
    {
        TJxlQuality result;
        try
        {
            TInfo info;
            Read(data, size, info);
            result = Verdict(info);
            result.followed = info.stopped == NULL;
        }
        catch (...)
        {
            result = TJxlQuality();
            result.upsampling = 1;
            result.chroma = 10;
        }
        return result;
    }
}
