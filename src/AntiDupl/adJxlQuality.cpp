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
// dec_huffman.cc and dec_context_map.cc.
//
// Three things lie between the headers and the quantiser as entropy-coded
// data with no length in bytes: an ICC profile stream after the image
// header, the permutation of a permuted table of contents, and patches and
// splines at the start of a VarDCT frame's first section. They are decoded
// only to find where they end.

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
            TEntropyStream(TBitReader & br, size_t contexts, TWork & work, bool lz77Allowed = true)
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
            // Which distribution each context uses.
            void ReadContextMap(size_t size)
            {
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

        // Past a table of contents' permutation; returns the place of the
        // first section among those stored.
        uint64_t ReadTocPermutation(TBitReader & br, uint64_t size, TWork & work)
        {
            TEntropyStream stream(br, 8, work);
            const uint64_t end = stream.Read(size_t(std::min(BitLength(size), 7)));
            if (end > size)
                Stop("invalid TOC permutation");
            uint64_t last = 0, first = 0;
            for (uint64_t i = 0; i < end; ++i)
            {
                last = stream.Read(size_t(std::min(BitLength(last), 7)));
                if (last >= size - i)
                    Stop("invalid TOC permutation");
                if (i == 0)
                    first = last;
            }
            stream.Finish();
            return first;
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

        const uint64_t FLAG_NOISE = 1, FLAG_PATCHES = 2, FLAG_SPLINES = 16, FLAG_USE_LF_FRAME = 32;
        enum { REGULAR, LF_FRAME, REFERENCE_ONLY, SKIP_PROGRESSIVE };
        enum { SPACE_RGB, SPACE_GRAY, SPACE_XYB };
        enum { DECODED_ICC = 1, DECODED_TOC = 2, DECODED_PATCHES = 4, DECODED_SPLINES = 8 };

        // A channel's chroma subsampling mode: how far its sampling factor
        // is shifted across and down.
        const int SUBSAMPLING_HSHIFT[4] = { 0, 1, 1, 0 };
        const int SUBSAMPLING_VSHIFT[4] = { 0, 1, 0, 1 };

        // Width over height of the fixed aspect ratios a size header can
        // name.
        const uint64_t ASPECT_RATIOS[7][2] = { { 1, 1 }, { 12, 10 }, { 4, 3 }, { 3, 2 }, { 16, 9 }, { 5, 4 }, { 2, 1 } };

        struct TFrame
        {
            int type;
            bool modular;
            uint64_t flags;
            bool doYcbcr;
            int subsampling[3];
            int upsampling, groupSizeShift, xQmScale, passes, lfLevel;
            uint64_t width, height;
            int64_t x0, y0;
            uint64_t duration, saveAsReference;
            bool isLast;
            uint64_t tocEntries;
            bool tocPermuted;
            bool hasPatches, hasSplines, hasLfDequant, hasGlobalScale, hasQuantDc;
            uint64_t patches, splines;
            double lfDequant[3];
            uint32_t globalScale, quantDc;
            // Why the quantiser was not reached.
            const char * stopped;

            TFrame(uint64_t width_, uint64_t height_)
                : type(REGULAR), modular(false), flags(0), doYcbcr(false), subsampling(), upsampling(1),
                groupSizeShift(1), xQmScale(3), passes(1), lfLevel(0), width(width_), height(height_), x0(0), y0(0),
                duration(0), saveAsReference(0), isLast(true), tocEntries(0), tocPermuted(false),
                hasPatches(false), hasSplines(false), hasLfDequant(false), hasGlobalScale(false), hasQuantDc(false),
                patches(0), splines(0), lfDequant(), globalScale(0), quantDc(0), stopped(NULL)
            {
            }
        };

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
            // The first frame that is shown.
            bool hasFrame;
            TFrame frame;
            uint64_t framesRead;
            int tocOk; // -1: the last frame's end was not reached
            int decoded;

            TInfo()
                : container(false), jbrd(false), boxStopped(NULL), stopped(NULL), hasImageHeader(false), width(0), height(0),
                xyb(false), wantIcc(false), hasPreview(false), animation(false), timecodes(false), colorSpace(SPACE_RGB),
                previewWidth(0), previewHeight(0), extraChannels(0), iccSize(0), hasFrame(false), frame(0, 0),
                framesRead(0), tocOk(-1), decoded(0)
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

        void ReadExtraChannel(TBitReader & br)
        {
            if (br.Bool()) // an 8-bit alpha channel
                return;
            const uint64_t kind = br.Enum();
            ReadBitDepth(br);
            br.U32(Val(0), Val(3), Val(4), BitsOffset(3, 1)); // dim_shift
            br.Name();
            if (kind == 0) // alpha
                br.Bool();
            else if (kind == 2) // spot colour
                for (int i = 0; i < 4; ++i)
                    br.F16();
            else if (kind == 5) // colour filter array
                br.U32(Val(1), BitsOffset(2), BitsOffset(4, 3), BitsOffset(8, 19));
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
                    ReadExtraChannel(br);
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

        void ReadLoopFilter(TBitReader & br, bool modular)
        {
            if (br.Bool())
                return;
            if (br.Bool() && br.Bool()) // gaborish, with weights of its own
                for (int i = 0; i < 6; ++i)
                    br.F16();
            if (br.Bits(2)) // epf_iters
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
                    br.U32(Val(1), Val(2), Val(4), Val(8));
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
            ReadLoopFilter(br, frame.modular);
            br.Extensions();
        }

        // The number of entries in the frame's table of contents.
        uint64_t CountSections(const TFrame & frame)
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
            const uint64_t lfGroups = CeilDiv(blocksX, groupDim) * CeilDiv(blocksY, groupDim);
            if (groups == 1 && frame.passes == 1)
                return 1;
            return 2 + lfGroups + groups * uint64_t(frame.passes);
        }

        // The quantiser from the start of a VarDCT frame's first section,
        // which holds, in this order: patches, splines, noise parameters,
        // the LF channels' dequantisation weights, then the quantiser.
        void ReadLfGlobal(const unsigned char * data, uint64_t start, uint64_t size, TFrame & frame, TInfo & info, TWork & work)
        {
            TBitReader br(data, start + size, start);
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
            frame.globalScale = uint32_t(br.U32(BitsOffset(11, 1), BitsOffset(11, 2049), BitsOffset(12, 4097), BitsOffset(16, 8193)));
            frame.hasGlobalScale = true;
            frame.quantDc = uint32_t(br.U32(Val(16), BitsOffset(5, 1), BitsOffset(8, 1), BitsOffset(16, 1)));
            frame.hasQuantDc = true;
        }

        // One frame's header and table of contents, and a VarDCT frame's
        // quantiser; returns where the frame's sections end, which can lie
        // past the data.
        uint64_t ReadFrame(const unsigned char * data, uint64_t size, uint64_t pos, TInfo & info, TFrame & frame, TWork & work)
        {
            TBitReader br(data, size, pos);
            ReadFrameHeader(br, info, frame);
            frame.tocEntries = CountSections(frame);
            if (frame.tocEntries > 65536)
                Stop("too many TOC entries");
            frame.tocPermuted = br.Bool();
            uint64_t first = 0; // the place of the first section among those stored
            if (frame.tocPermuted)
            {
                first = ReadTocPermutation(br, frame.tocEntries, work);
                info.decoded |= DECODED_TOC;
            }
            br.ToByteBoundary();
            uint64_t total = 0, before = 0, firstSize = 0;
            for (uint64_t i = 0; i < frame.tocEntries; ++i)
            {
                const uint64_t section = br.U32(BitsOffset(10), BitsOffset(14, 1024), BitsOffset(22, 17408), BitsOffset(30, 4211712));
                if (i < first)
                    before += section;
                else if (i == first)
                    firstSize = section;
                total += section;
            }
            br.ToByteBoundary();
            const uint64_t start = br.BytePos(), end = start + total;
            if (!frame.modular && end <= size)
            {
                try
                {
                    ReadLfGlobal(data, start + before, firstSize, frame, info, work);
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
                pos = ReadFrame(data, size, pos, info, preview, work);
            }

            uint64_t count = 0;
            while (true)
            {
                TFrame frame(info.width, info.height);
                const uint64_t end = ReadFrame(data, size, pos, info, frame, work);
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
        // numerator, knee and power are known, each named after the first
        // libjxl version seen using it.
        struct TLfCurve
        {
            double numerator, knee, power;
        };
        const TLfCurve LF_CURVE_07 = { 1.12, 2.9, 0.57 };
        const TLfCurve LF_CURVE_08 = { 1.1, 1.5, 0.66 };
        const TLfCurve LF_CURVE_010 = { 1.095924047623553, 0.3, 0.83 };
        const double LF_QUANT_MAX = 50.0;

        // With the 0.10 curve the encoder also sets the global scale from
        // the distance alone, int(numerator / distance), unless it searches
        // for the best quantisation (effort 8 and up). The numerator is the
        // first of these at efforts 5 to 7 and the second below, and the
        // global scale is capped at GLOBAL_SCALE_CAP times the LF quantiser.
        const double GLOBAL_SCALE_NUMERATOR = 65536 * 0.39 / 5;
        const double GLOBAL_SCALE_NUMERATOR_FAST = 65536 * 0.79 / 5;
        const double GLOBAL_SCALE_CAP = 4096 * 1.6;
        const uint32_t GLOBAL_SCALE_MAX = 32768;

        // quant_dc is a rounded integer of at least 10, which leaves the LF
        // quantiser, and through the 0.10 curve the distance, known only to
        // within this factor.
        const double LF_DISTANCE_SLACK = 1.06;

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

        // The distance, if the global scale is int(numerator / distance)
        // and quant_dc is what the 0.10 curve stores for that distance;
        // else 0.
        double GlobalScaleDistance(uint32_t globalScale, uint32_t quantDc, double numerator)
        {
            if (globalScale >= GLOBAL_SCALE_MAX)
                return 0;
            const double low = numerator / (globalScale + 1), high = numerator / globalScale;
            if (globalScale > GLOBAL_SCALE_CAP * LfQuant(low, LF_CURVE_010))
                return 0;
            if (StoredQuantDc(LfQuant(high, LF_CURVE_010), globalScale) <= int64_t(quantDc) &&
                int64_t(quantDc) <= StoredQuantDc(LfQuant(low, LF_CURVE_010), globalScale))
                return numerator / (globalScale + 0.5);
            return 0;
        }

        // The distance under each reading the stored values fit. The LF
        // quantiser a file stores is globalScale * quantDc / 65536, and a
        // curve read backwards turns it into a distance; which curve the
        // encoder used is not stored. What tells them apart: the 0.7 curve
        // always comes with quant_dc 16, and with the LF in a frame of its
        // own (lfFrame) at high distances; the 0.7 and 0.8 curves come with
        // x_qm_scale 2 at low distances and 3 above; the 0.10 curve with 3
        // or more, and 4 or more at high distances.
        void EstimateDistance(uint32_t globalScale, uint32_t quantDc, int xQmScale, bool lfFrame, TJxlQuality & result)
        {
            double distance = GlobalScaleDistance(globalScale, quantDc, GLOBAL_SCALE_NUMERATOR);
            if (distance == 0 && xQmScale >= 4)
                distance = GlobalScaleDistance(globalScale, quantDc, GLOBAL_SCALE_NUMERATOR_FAST);
            if (distance != 0)
            {
                result.distance = result.distanceLow = result.distanceHigh = distance;
                result.exact = true;
                return;
            }
            const double stored = double(uint64_t(globalScale) * quantDc) / 65536;
            const double by07 = DistanceOfLfQuant(stored, LF_CURVE_07), by08 = DistanceOfLfQuant(stored, LF_CURVE_08),
                by010 = DistanceOfLfQuant(stored, LF_CURVE_010);
            struct TOld
            {
                static bool Fits(int xQmScale, double d) { return (xQmScale == 2 && d < 2.5) || (xQmScale == 3 && d > 1); }
            };
            double fits[3];
            int count = 0;
            bool only07 = false;
            if (quantDc == 16 && TOld::Fits(xQmScale, by07))
            {
                fits[count++] = by07;
                only07 = lfFrame;
            }
            if (!only07)
            {
                if (TOld::Fits(xQmScale, by08))
                    fits[count++] = by08;
                if (xQmScale >= 4 || (xQmScale == 3 && by010 <= 2.5 * LF_DISTANCE_SLACK))
                    fits[count++] = by010;
            }
            if (count == 0)
                fits[count++] = by010;
            result.distanceLow = *std::min_element(fits, fits + count);
            result.distanceHigh = *std::max_element(fits, fits + count);
            result.distance = std::pow(result.distanceLow * result.distanceHigh, 0.5);
            result.exact = false;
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
            result.distance = result.distanceLow = result.distanceHigh = 0;
            result.exact = false;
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
                if (vardct && quantiser)
                {
                    if (info.xyb)
                        EstimateDistance(frame.globalScale, frame.quantDc, frame.xQmScale, (frame.flags & FLAG_USE_LF_FRAME) != 0, result);
                    else
                        result.distance = result.distanceLow = result.distanceHigh =
                            DistanceOfLfQuant(double(uint64_t(frame.globalScale) * frame.quantDc) / 65536, LF_CURVE_010);
                }
            }
            else if (info.hasFrame && frame.modular)
                result.storage = TJxlQuality::Lossless;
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
