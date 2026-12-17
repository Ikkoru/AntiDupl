/*
* AntiDupl.NET Program (http://ermig1979.github.io/AntiDupl).
*
* Copyright (c) 2002-2018 Yermalayeu Ihar.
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
#include <chrono>
#include <cmath>
#include <cstring>
#include <set>
#include <unordered_map>
#include <thread>
#include <immintrin.h>
#include <intrin.h>

#include "adAlign.h"

namespace ad
{
    // Matching: Lowe's ratio test, then the transform most matches agree on,
    // by their places and by their own sizes and directions.
    static const int RATIO_NUMERATOR = 4, RATIO_DENOMINATOR = 5; // best under 0.8 of the second best
    static const size_t INLIERS_MIN = 6;
    static const double SPREAD_MIN = 0.05; // of the overlap, by the inliers' convex hull
    static const double INLIER_DISTANCE = 3.0; // pixels of the keypoints' picture
    static const size_t VOTERS_MAX = 400;
    static const size_t TRIES_MAX = 1500;
    // A small file against a crop of a large one, both copied to 3 million
    // pixels, can differ 11 times in scale; 8 missed such pairs.
    static const double SCALE_MIN = 1.0 / 16, SCALE_MAX = 16.0;
    static const double TURN_MAX = 0.35; // radians off a quarter turn: OverlapBox's box would be too small past it
    // How far two matches' own scales (in sixteenths of a doubling) and
    // turns (in 256ths of a turn) may be from each other's.
    static const int OWN_SCALE_OFF = 11, OWN_TURN_OFF = 17;
    // One match's own scale and turn place the rest only roughly: within
    // this share of the distance to it.
    static const float ROUGH_SHARE = 0.2f, ROUGH_DISTANCE = 4.0f;

    // The index.
    static const size_t INDEX_TABLES = 5;
    static const size_t KEY_BITS_MIN = 16, KEY_BITS_MAX = 25; // five tables take at most 125 of the 128 bits
    static const int HIT_BITS_OFF = 24; // of 128, between two descriptions filed together
    static const size_t HITS_AGREEING_MIN = 3;
    static const size_t HITS_LOOKED_AT = 48; // of a pair that shares more; at most 64, the bits of a set of them
    static const float HITS_EXTENT_MIN = 0.1f; // of either image's diagonal
    // What else must agree with the hits' transform: keypoints of the two
    // with descriptions this near, first looked for widely around their
    // place and, the transform fitted to those again, closer by, in pixels
    // of the picture that shows the scene smaller; and of those, so many
    // that pass the matching's ratio test.
    static const int SUPPORT_BITS_OFF = 32;
    static const float SUPPORT_DISTANCES[] = { 24, 12, 6 };
    static const size_t SUPPORT_MIN = 5;

    // Refinement.
    static const int REFINE_PATCH = 24;
    static const int REFINE_STEP = 40;
    static const int REFINE_RADII[] = { 6, 3, 2 };
    static const double REFINE_TEXTURE_MIN = 500.0; // smaller eigenvalue of the gradients' moments, per pixel
    static const double REFINE_CORRELATION_MIN = 0.7;
    static const size_t REFINE_PATCHES_MIN = 8;
    static const double REFINE_OUTLIER_MIN = 0.25; // pixels
    static const double REFINE_REACH = 3.0; // times the radius searched

    //-------------------------------------------------------------------------
    TAffine TAffine::After(const TAffine & o) const
    {
        TAffine r;
        r.a = a * o.a + b * o.d;
        r.b = a * o.b + b * o.e;
        r.c = a * o.c + b * o.f + c;
        r.d = d * o.a + e * o.d;
        r.e = d * o.b + e * o.e;
        r.f = d * o.c + e * o.f + f;
        return r;
    }

    TAffine TAffine::Inverse() const
    {
        const double det = a * e - b * d;
        TAffine r;
        r.a = e / det;
        r.b = -b / det;
        r.d = -d / det;
        r.e = a / det;
        r.c = -(r.a * c + r.b * f);
        r.f = -(r.d * c + r.e * f);
        return r;
    }

    double TAffine::Scale() const
    {
        return sqrt(fabs(a * e - b * d));
    }
    //-------------------------------------------------------------------------
    struct TPlane
    {
        int width, height;
        std::vector<uint8_t> data;

        void Resize(int w, int h)
        {
            width = w;
            height = h;
            data.resize(size_t(w) * h);
        }
        uint8_t * Row(int y) { return data.data() + size_t(y) * width; }
        const uint8_t * Row(int y) const { return data.data() + size_t(y) * width; }
    };

    // Two keypoints taken for the same place of a picture: where they are in
    // each, and the scale and turn from one to the other by their own sizes
    // and directions, in the keypoints' steps.
    struct TMatch
    {
        float fromX, fromY, toX, toY;
        int scale, turn;
        uint32_t to; // the keypoint's number
    };

    // Steps of a turn from -128 to 127.
    static int WrapTurn(int turn)
    {
        return int(int8_t(uint8_t(turn)));
    }

    // Mirrored, from's picture is taken mirrored left to right.
    static TMatch Match(const TKeypoints & from, size_t i, const TKeypoints & to, size_t j, bool mirrored)
    {
        TMatch m;
        m.fromX = mirrored ? float(from.width) - 1 - from.X(i) : from.X(i);
        m.fromY = from.Y(i);
        m.toX = to.X(j);
        m.toY = to.Y(j);
        m.scale = int(to.size[j]) - int(from.size[i]);
        m.turn = WrapTurn(int(to.direction[j]) - (mirrored ? 128 - int(from.direction[i]) : int(from.direction[i])));
        m.to = uint32_t(j);
        return m;
    }

    static bool SameOwn(const TMatch & a, const TMatch & b)
    {
        return abs(a.scale - b.scale) <= OWN_SCALE_OFF && abs(WrapTurn(a.turn - b.turn)) <= OWN_TURN_OFF;
    }

    // The scale and turn one match gives by itself, as a similarity's two numbers.
    static void Own(const TMatch & m, float & c, float & s)
    {
        const float scale = exp2(m.scale / 16.0f), turn = m.turn * (3.14159265f / 128);
        c = scale * cos(turn);
        s = scale * sin(turn);
    }

    // Whether a match lies about where another puts it by its own scale
    // (c and s, its similarity's two numbers) and turn.
    static bool RoughlyAgrees(const TMatch & by, float c, float s, const TMatch & m)
    {
        if (!SameOwn(by, m))
            return false;
        const float dx = m.fromX - by.fromX, dy = m.fromY - by.fromY;
        const float ex = by.toX + c * dx - s * dy - m.toX, ey = by.toY + s * dx + c * dy - m.toY;
        const float scale2 = c * c + s * s;
        const float off = ROUGH_DISTANCE * std::max(1.0f, sqrt(scale2)) + ROUGH_SHARE * sqrt(scale2 * (dx * dx + dy * dy));
        return ex * ex + ey * ey <= off * off;
    }
    //-------------------------------------------------------------------------
    size_t TKeypointIndex::KeyBits(size_t keypoints)
    {
        // A few keypoints per key on average; far more share the keys of
        // plain blobs, whose descriptions are alike.
        size_t bits = KEY_BITS_MIN;
        while (bits < KEY_BITS_MAX && (size_t(2) << bits) < keypoints)
            ++bits;
        return bits;
    }

    size_t TKeypointIndex::Bytes(size_t images, size_t keypointsPerImage)
    {
        const size_t keypoints = images * keypointsPerImage;
        return INDEX_TABLES * ((sizeof(uint64_t) << KeyBits(keypoints)) + keypoints * sizeof(uint32_t)) + images * sizeof(TKeypointsPtr);
    }

    size_t TKeypointIndex::Key(const uint64_t * bits, size_t table) const
    {
        const size_t from = table * m_keyBits, word = from >> 6, shift = from & 63;
        uint64_t value = bits[word] >> shift;
        if (shift + m_keyBits > 64)
            value |= bits[word + 1] << (64 - shift);
        return (table << m_keyBits) + size_t(value & ((uint64_t(1) << m_keyBits) - 1));
    }

    void TKeypointIndex::Build(const std::vector<TKeypointsPtr> & images, size_t maxCount)
    {
        m_images = images;
        m_numberBits = 1;
        while ((size_t(1) << m_numberBits) < maxCount)
            ++m_numberBits;
        // An entry holds both numbers: images past what is left for theirs
        // have no candidates (four million at a thousand keypoints each).
        const size_t count = std::min(images.size(), size_t(1) << (32 - m_numberBits));
        size_t keypoints = 0;
        for (size_t i = 0; i < count; ++i)
            keypoints += images[i]->Size();
        m_keyBits = KeyBits(keypoints);
        const size_t keys = size_t(1) << m_keyBits;
        m_starts.assign(INDEX_TABLES * keys + 1, 0);
        m_entries.resize(INDEX_TABLES * keypoints);

        std::vector<std::thread> workers;
        for (size_t table = 0; table < INDEX_TABLES; ++table)
            workers.emplace_back([&, table]()
            {
                // Two passes, counting then filling from each key's end
                // back, which leaves its entries in the images' order.
                uint64_t * starts = m_starts.data() + table * keys;
                uint64_t bits[KEYPOINT_WORDS];
                for (size_t i = 0; i < count; ++i)
                    for (size_t k = 0, n = m_images[i]->Size(); k < n; ++k)
                    {
                        m_images[i]->Description(k, bits);
                        ++starts[Key(bits, table) - table * keys];
                    }
                uint64_t end = table * keypoints;
                for (size_t key = 0; key < keys; ++key)
                    starts[key] = end += starts[key];
                for (size_t i = count; i-- > 0;)
                    for (size_t k = m_images[i]->Size(); k-- > 0;)
                    {
                        m_images[i]->Description(k, bits);
                        m_entries[--starts[Key(bits, table) - table * keys]] = uint32_t((i << m_numberBits) | k);
                    }
            });
        for (std::thread & worker : workers)
            worker.join();
        m_starts.back() = INDEX_TABLES * keypoints;
    }

    // The similarity (scale, turn, shift) nearest to the matches given.
    static bool FitSimilarity(const std::vector<TMatch> & matches, const size_t * chosen, size_t count, TAffine & t)
    {
        double mx = 0, my = 0, nx = 0, ny = 0;
        for (size_t k = 0; k < count; ++k)
        {
            const TMatch & m = matches[chosen[k]];
            mx += m.fromX;
            my += m.fromY;
            nx += m.toX;
            ny += m.toY;
        }
        const double n = double(count);
        mx /= n; my /= n; nx /= n; ny /= n;
        double dot = 0, cross = 0, norm = 0;
        for (size_t k = 0; k < count; ++k)
        {
            const TMatch & m = matches[chosen[k]];
            const double ux = m.fromX - mx, uy = m.fromY - my;
            const double vx = m.toX - nx, vy = m.toY - ny;
            dot += ux * vx + uy * vy;
            cross += ux * vy - uy * vx;
            norm += ux * ux + uy * uy;
        }
        if (norm < 1e-6)
            return false;
        const double a = dot / norm, b = cross / norm;
        t.a = a;
        t.b = -b;
        t.d = b;
        t.e = a;
        t.c = nx - (a * mx - b * my);
        t.f = ny - (b * mx + a * my);
        return true;
    }

    // The nearest and second nearest of to's descriptions to one (its four
    // 32-bit words given), by bits that differ: the nearest's earliest
    // index on ties, and the second counting every other, an equal one too.
    struct TNearest
    {
        int best, second;
        size_t bestIndex;
    };

    static const size_t HALVES = 2 * KEYPOINT_WORDS; // 32-bit words a description takes

    static TNearest NearestScalar(const uint32_t * query, const TKeypoints & to)
    {
        TNearest n = { INT32_MAX, INT32_MAX, 0 };
        for (size_t j = 0, m = to.Size(); j < m; ++j)
        {
            const uint32_t * block = to.words.data() + (j / KEYPOINT_BLOCK) * KEYPOINT_BLOCK * HALVES;
            const size_t lane = j % KEYPOINT_BLOCK;
            int d = 0;
            for (size_t w = 0; w < HALVES; ++w)
                d += int(__popcnt(query[w] ^ block[w * KEYPOINT_BLOCK + lane]));
            if (d < n.best)
            {
                n.second = n.best;
                n.best = d;
                n.bestIndex = j;
            }
            else if (d < n.second)
                n.second = d;
        }
        return n;
    }

    // The same, a block at a time: each lane keeps its own nearest (the
    // earliest on ties) and second, and the lanes merge into exactly what
    // the scalar loop finds. Bits are counted by a nibble table per byte.
    static TNearest NearestAvx2(const uint32_t * query, const TKeypoints & to)
    {
        static_assert(KEYPOINT_BLOCK == 8 && HALVES == 4, "a block is one register of 32-bit words");
        const __m256i table = _mm256_setr_epi8(0, 1, 1, 2, 1, 2, 2, 3, 1, 2, 2, 3, 2, 3, 3, 4,
            0, 1, 1, 2, 1, 2, 2, 3, 1, 2, 2, 3, 2, 3, 3, 4);
        const __m256i low = _mm256_set1_epi8(0x0f), ones8 = _mm256_set1_epi8(1), ones16 = _mm256_set1_epi16(1);
        const __m256i step = _mm256_set1_epi32(KEYPOINT_BLOCK), none = _mm256_set1_epi32(INT32_MAX);
        const __m256i count = _mm256_set1_epi32(int(to.Size()));
        __m256i q[HALVES];
        for (size_t w = 0; w < HALVES; ++w)
            q[w] = _mm256_set1_epi32(int(query[w]));
        __m256i best = none, second = none, bestIndex = _mm256_setzero_si256();
        __m256i index = _mm256_setr_epi32(0, 1, 2, 3, 4, 5, 6, 7);
        const size_t blocks = (to.Size() + KEYPOINT_BLOCK - 1) / KEYPOINT_BLOCK;
        for (size_t b = 0; b < blocks; ++b)
        {
            const __m256i * t = (const __m256i *)(to.words.data() + b * KEYPOINT_BLOCK * HALVES);
            // At most 8 bits per byte from each of the words: a byte holds the sum.
            __m256i sum = _mm256_setzero_si256();
            for (size_t w = 0; w < HALVES; ++w)
            {
                const __m256i x = _mm256_xor_si256(q[w], _mm256_loadu_si256(t + w));
                sum = _mm256_add_epi8(sum, _mm256_add_epi8(_mm256_shuffle_epi8(table, _mm256_and_si256(x, low)),
                    _mm256_shuffle_epi8(table, _mm256_and_si256(_mm256_srli_epi16(x, 4), low))));
            }
            __m256i d = _mm256_madd_epi16(_mm256_maddubs_epi16(sum, ones8), ones16);
            // The padding past the last keypoint never comes near.
            d = _mm256_blendv_epi8(none, d, _mm256_cmpgt_epi32(count, index));
            const __m256i nearer = _mm256_cmpgt_epi32(best, d), nearerSecond = _mm256_cmpgt_epi32(second, d);
            second = _mm256_blendv_epi8(second, _mm256_blendv_epi8(d, best, nearer), nearerSecond);
            best = _mm256_blendv_epi8(best, d, nearer);
            bestIndex = _mm256_blendv_epi8(bestIndex, index, nearer);
            index = _mm256_add_epi32(index, step);
        }
        alignas(32) int32_t bests[8], seconds[8], indices[8];
        _mm256_store_si256((__m256i *)bests, best);
        _mm256_store_si256((__m256i *)seconds, second);
        _mm256_store_si256((__m256i *)indices, bestIndex);
        TNearest n = { INT32_MAX, INT32_MAX, 0 };
        int lane = -1;
        for (int l = 0; l < 8; ++l)
            if (bests[l] < n.best || (bests[l] == n.best && size_t(indices[l]) < n.bestIndex))
            {
                n.best = bests[l];
                n.bestIndex = size_t(indices[l]);
                lane = l;
            }
        for (int l = 0; l < 8; ++l)
        {
            n.second = std::min(n.second, seconds[l]);
            if (l != lane)
                n.second = std::min(n.second, bests[l]);
        }
        return n;
    }
    static TNearest Nearest(const TKeypoints & from, size_t i, const TKeypoints & to, bool mirrored)
    {
        static const bool avx2 = HasAvx2();
        uint64_t bits[KEYPOINT_WORDS];
        from.Description(i, bits);
        if (mirrored)
            MirrorDescription(bits, bits);
        uint32_t query[HALVES];
        memcpy(query, bits, sizeof(query));
        return avx2 ? NearestAvx2(query, to) : NearestScalar(query, to);
    }

    // Lowe's ratio test: a description nearly as near to another place is
    // no sign of this one.
    static bool Stands(const TNearest & nearest)
    {
        return nearest.best * RATIO_DENOMINATOR < nearest.second * RATIO_NUMERATOR;
    }

    // A picture's keypoints by the square cells they lie in.
    struct TCells
    {
        float side;
        int columns, rows;
        std::vector<uint32_t> starts; // per cell, and the end
        std::vector<uint16_t> numbers; // the keypoints', cell by cell

        TCells() : side(0) {}

        void Fill(const TKeypoints & keypoints, float cellSide)
        {
            side = cellSide;
            columns = int(keypoints.width / side) + 1;
            rows = int(keypoints.height / side) + 1;
            starts.assign(size_t(columns) * rows + 1, 0);
            numbers.resize(keypoints.Size());
            const auto cellOf = [&](size_t i)
            {
                return size_t(Row(keypoints.Y(i))) * columns + Column(keypoints.X(i));
            };
            for (size_t i = 0; i < keypoints.Size(); ++i)
                ++starts[cellOf(i)];
            uint32_t sum = 0;
            for (uint32_t & start : starts)
                start = sum += start;
            for (size_t i = keypoints.Size(); i-- > 0;)
                numbers[--starts[cellOf(i)]] = uint16_t(i);
        }
        int Column(float x) const { return std::min(columns - 1, std::max(0, int(floor(x / side)))); }
        int Row(float y) const { return std::min(rows - 1, std::max(0, int(floor(y / side)))); }
    };

    // Of from's keypoints those that have one of to's with a near
    // description and their own scale and turn within distance of where t
    // puts them, each with the nearest by description. froms gets their
    // numbers.
    static void FindSupport(const TKeypoints & from, const TKeypoints & to, const TCells & cells, bool mirrored,
        const TAffine & t, float distance, std::vector<TMatch> & matches, std::vector<size_t> & froms)
    {
        matches.clear();
        froms.clear();
        const int scale = int(floor(16 * log2(t.Scale()) + 0.5)), turn = int(floor(atan2(t.d, t.a) * 128 / 3.14159265 + 0.5));
        for (size_t i = 0; i < from.Size(); ++i)
        {
            const double fx = mirrored ? double(from.width) - 1 - from.X(i) : from.X(i), fy = from.Y(i);
            const float x = float(t.a * fx + t.b * fy + t.c), y = float(t.d * fx + t.e * fy + t.f);
            if (x < 0 || y < 0 || x >= float(to.width) || y >= float(to.height))
                continue;
            uint64_t bits[KEYPOINT_WORDS];
            bool described = false;
            int best = SUPPORT_BITS_OFF + 1;
            TMatch match;
            for (int row = cells.Row(y - distance); row <= cells.Row(y + distance); ++row)
            {
                const size_t first = size_t(row) * cells.columns;
                for (uint32_t k = cells.starts[first + cells.Column(x - distance)], end = cells.starts[first + cells.Column(x + distance) + 1];
                    k < end; ++k)
                {
                    const size_t j = cells.numbers[k];
                    const float dx = to.X(j) - x, dy = to.Y(j) - y;
                    if (dx * dx + dy * dy > distance * distance)
                        continue;
                    const TMatch m = Match(from, i, to, j, mirrored);
                    if (abs(m.scale - scale) > OWN_SCALE_OFF || abs(WrapTurn(m.turn - turn)) > OWN_TURN_OFF)
                        continue;
                    if (!described)
                    {
                        from.Description(i, bits);
                        if (mirrored)
                            MirrorDescription(bits, bits);
                        described = true;
                    }
                    uint64_t others[KEYPOINT_WORDS];
                    to.Description(j, others);
                    const int off = int(__popcnt64(bits[0] ^ others[0]) + __popcnt64(bits[1] ^ others[1]));
                    if (off < best)
                    {
                        best = off;
                        match = m;
                    }
                }
            }
            if (best > SUPPORT_BITS_OFF)
                continue;
            matches.push_back(match);
            froms.push_back(i);
        }
    }

    static bool FitAll(const std::vector<TMatch> & matches, TAffine & t)
    {
        std::vector<size_t> all(matches.size());
        for (size_t i = 0; i < all.size(); ++i)
            all[i] = i;
        if (!FitSimilarity(matches, all.data(), all.size(), t))
            return false;
        const double scale = t.Scale();
        return scale >= SCALE_MIN && scale <= SCALE_MAX;
    }

    // Whether more of two pictures' keypoints agree with the transform a
    // few matches give: matched among all of the other's, they would have
    // to be the nearest there as well. Says nearly always what
    // FindTransform would, for a small part of its time: only the keypoints
    // that lie right are matched with all others. matches is used up.
    static bool Supported(const TKeypoints & from, const TKeypoints & to, const TCells & cells, bool mirrored,
        std::vector<TMatch> & matches)
    {
        std::vector<size_t> froms;
        for (const float distance : SUPPORT_DISTANCES)
        {
            TAffine t;
            if (matches.size() < HITS_AGREEING_MIN || !FitAll(matches, t))
                return false;
            FindSupport(from, to, cells, mirrored, t, distance, matches, froms);
        }
        // As FindTransform: the picture with fewer keypoints asks.
        const bool swapped = from.Size() > to.Size();
        std::set<size_t> standing;
        for (size_t i = 0; i < matches.size() && standing.size() + matches.size() - i >= SUPPORT_MIN; ++i)
        {
            const size_t asking = swapped ? matches[i].to : froms[i], asked = swapped ? froms[i] : matches[i].to;
            const TNearest nearest = swapped ? Nearest(to, asking, from, mirrored) : Nearest(from, asking, to, mirrored);
            if (nearest.bestIndex == asked && Stands(nearest))
                standing.insert(asked);
            if (standing.size() >= SUPPORT_MIN)
                return true;
        }
        return false;
    }

    // Whether the hits between two images, or the clearest of many, hold enough
    // that agree on one transform, over enough of either image, and more of
    // the two images' keypoints with them.
    static bool HitsAgree(const TKeypointIndex::THit * hits, size_t count, const TKeypoints & own, const TKeypoints & other, bool mirrored)
    {
        TMatch matches[HITS_LOOKED_AT];
        uint16_t numbers[HITS_LOOKED_AT];
        const size_t n = std::min(count, HITS_LOOKED_AT);
        std::vector<std::pair<uint32_t, uint32_t>> clearest; // how many hits share a hit's keypoints, and the hit
        if (count > n)
        {
            // Of many, those whose keypoints have the fewest others: a
            // repeated pattern's are hit by every other of its repeats.
            std::unordered_map<uint32_t, uint32_t> shared;
            for (size_t i = 0; i < count; ++i)
            {
                ++shared[hits[i].own];
                ++shared[0x10000u | hits[i].other];
            }
            for (size_t i = 0; i < count; ++i)
                clearest.push_back(std::make_pair(shared[hits[i].own] + shared[0x10000u | hits[i].other], uint32_t(i)));
            std::partial_sort(clearest.begin(), clearest.begin() + n, clearest.end());
        }
        for (size_t i = 0; i < n; ++i)
        {
            const TKeypointIndex::THit & hit = hits[count > n ? clearest[i].second : i];
            matches[i] = Match(own, hit.own, other, hit.other, mirrored);
            numbers[i] = hit.own;
        }
        TCells cells[2]; // own's, other's; filled when wanted
        std::vector<uint64_t> tried; // the sets of hits that had no support
        for (size_t i = 0; i < n; ++i)
        {
            float c, s;
            Own(matches[i], c, s);
            float box[2][4] = { { 1e9f, 1e9f, -1e9f, -1e9f }, { 1e9f, 1e9f, -1e9f, -1e9f } };
            size_t agreeing[HITS_LOOKED_AT], kept = 0;
            for (size_t j = 0; j < n; ++j)
            {
                const TMatch & m = matches[j];
                if (!RoughlyAgrees(matches[i], c, s, m))
                    continue;
                // Two hits of one keypoint count once.
                bool again = false;
                for (size_t k = 0; k < kept && !again; ++k)
                    again = numbers[agreeing[k]] == numbers[j] || matches[agreeing[k]].to == m.to;
                if (again)
                    continue;
                agreeing[kept++] = j;
                const float at[2][2] = { { m.fromX, m.fromY }, { m.toX, m.toY } };
                for (int k = 0; k < 2; ++k)
                {
                    box[k][0] = std::min(box[k][0], at[k][0]);
                    box[k][1] = std::min(box[k][1], at[k][1]);
                    box[k][2] = std::max(box[k][2], at[k][0]);
                    box[k][3] = std::max(box[k][3], at[k][1]);
                }
            }
            if (kept < HITS_AGREEING_MIN)
                continue;
            const TKeypoints * sets[2] = { &own, &other };
            bool wide = false;
            for (int k = 0; k < 2; ++k)
                wide = wide || hypot(box[k][2] - box[k][0], box[k][3] - box[k][1]) >=
                    HITS_EXTENT_MIN * hypot(float(sets[k]->width), float(sets[k]->height));
            uint64_t set = 0;
            for (size_t k = 0; k < kept; ++k)
                set |= uint64_t(1) << agreeing[k];
            if (!wide || std::find(tried.begin(), tried.end(), set) != tried.end())
                continue;
            // Towards the picture that shows the scene smaller, where the
            // few hits' similarity is off by fewer pixels.
            const bool swapped = c * c + s * s > 1;
            std::vector<TMatch> agreed(kept);
            for (size_t k = 0; k < kept; ++k)
                agreed[k] = swapped ? Match(other, matches[agreeing[k]].to, own, numbers[agreeing[k]], mirrored) : matches[agreeing[k]];
            const TKeypoints & to = swapped ? own : other;
            TCells & toCells = cells[swapped ? 0 : 1];
            if (toCells.side == 0)
                toCells.Fill(to, SUPPORT_DISTANCES[0]);
            if (Supported(swapped ? other : own, to, toCells, mirrored, agreed))
                return true;
            tried.push_back(set);
        }
        return false;
    }

    void TKeypointIndex::Find(size_t image, bool mirrored, std::vector<uint32_t> & images, std::vector<THit> & hits) const
    {
        images.clear();
        hits.clear();
        if (m_entries.empty() || image >= size_t(1) << (32 - m_numberBits))
            return;
        const TKeypoints & own = *m_images[image];
        const uint32_t mask = (uint32_t(1) << m_numberBits) - 1;
        uint64_t bits[KEYPOINT_WORDS];
        for (size_t i = 0, n = own.Size(); i < n; ++i)
        {
            own.Description(i, bits);
            if (mirrored)
                MirrorDescription(bits, bits);
            for (size_t table = 0; table < INDEX_TABLES; ++table)
            {
                const size_t key = Key(bits, table);
                const uint64_t start = m_starts[key], end = m_starts[key + 1];
                if (end - start > m_entriesPerKey)
                    continue;
                // The images after this one are at the end.
                for (uint64_t e = end; e-- > start;)
                {
                    const uint32_t found = m_entries[e] >> m_numberBits, number = m_entries[e] & mask;
                    if (found <= image)
                        break;
                    uint64_t others[KEYPOINT_WORDS];
                    m_images[found]->Description(number, others);
                    if (__popcnt64(bits[0] ^ others[0]) + __popcnt64(bits[1] ^ others[1]) > uint64_t(HIT_BITS_OFF))
                        continue;
                    const THit hit = { found, uint16_t(i), uint16_t(number) };
                    hits.push_back(hit);
                }
            }
        }
        std::sort(hits.begin(), hits.end(), [](const THit & a, const THit & b)
            { return a.image != b.image ? a.image < b.image : a.own != b.own ? a.own < b.own : a.other < b.other; });
        hits.erase(std::unique(hits.begin(), hits.end(), [](const THit & a, const THit & b)
            { return a.image == b.image && a.own == b.own && a.other == b.other; }), hits.end());
        for (size_t from = 0, to; from < hits.size(); from = to)
        {
            for (to = from + 1; to < hits.size() && hits[to].image == hits[from].image;)
                ++to;
            if (to - from >= HITS_AGREEING_MIN &&
                HitsAgree(hits.data() + from, to - from, own, *m_images[hits[from].image], mirrored))
                images.push_back(hits[from].image);
        }
    }
    //-------------------------------------------------------------------------
    // The matches a similarity lays within INLIER_DISTANCE, whose own scale
    // and turn are about its own, each keypoint of to's counted once.
    static void Inliers(const std::vector<TMatch> & matches, const TAffine & t, std::vector<size_t> & inliers, std::vector<uint32_t> & taken)
    {
        inliers.clear();
        taken.clear();
        TMatch own;
        const double scale = t.Scale();
        own.scale = int(floor(log2(scale) * 16 + 0.5));
        own.turn = WrapTurn(int(floor(atan2(t.d, t.a) * (128 / 3.14159265) + 0.5)));
        const double off = INLIER_DISTANCE * std::max(1.0, scale), limit = off * off;
        for (size_t i = 0; i < matches.size(); ++i)
        {
            const TMatch & m = matches[i];
            const double dx = t.a * m.fromX + t.b * m.fromY + t.c - m.toX;
            const double dy = t.d * m.fromX + t.e * m.fromY + t.f - m.toY;
            if (dx * dx + dy * dy <= limit && SameOwn(own, m))
            {
                // The few keypoints of to's that two of from's match are
                // found among the inliers alone: these are few, or true.
                if (inliers.size() < VOTERS_MAX)
                {
                    if (std::find(taken.begin(), taken.end(), m.to) != taken.end())
                        continue;
                    taken.push_back(m.to);
                }
                inliers.push_back(i);
            }
        }
    }

    static bool Plausible(const TAffine & t)
    {
        const double scale = t.Scale();
        int quarters;
        bool mirrored;
        double rest;
        NearestTurn(t, quarters, mirrored, rest);
        return scale >= SCALE_MIN && scale <= SCALE_MAX && fabs(rest) <= TURN_MAX;
    }

    void NearestTurn(const TAffine & t, int & quarters, bool & mirrored, double & rest)
    {
        // x' = turn(mirror(x)): where the mirrored x axis goes gives the turn.
        mirrored = t.Mirrors();
        const double turn = mirrored ? atan2(-t.d, -t.a) : atan2(t.d, t.a);
        const double quarter = 3.14159265358979 / 2;
        const int nearest = int(floor(turn / quarter + 0.5));
        rest = turn - nearest * quarter;
        quarters = nearest & 3;
    }

    // The area of the points' convex hull (Andrew's monotone chain).
    static double HullArea(std::vector<std::pair<float, float>> points)
    {
        if (points.size() < 3)
            return 0;
        std::sort(points.begin(), points.end());
        std::vector<std::pair<float, float>> hull(2 * points.size());
        auto left = [](const std::pair<float, float> & o, const std::pair<float, float> & a, const std::pair<float, float> & b)
        {
            return (double(a.first) - o.first) * (double(b.second) - o.second) - (double(a.second) - o.second) * (double(b.first) - o.first);
        };
        size_t k = 0;
        for (size_t i = 0; i < points.size(); ++i)
        {
            while (k >= 2 && left(hull[k - 2], hull[k - 1], points[i]) <= 0)
                --k;
            hull[k++] = points[i];
        }
        for (size_t i = points.size() - 1, lower = k + 1; i-- > 0;)
        {
            while (k >= lower && left(hull[k - 2], hull[k - 1], points[i]) <= 0)
                --k;
            hull[k++] = points[i];
        }
        double area = 0;
        for (size_t i = 0; i + 1 < k; ++i)
            area += double(hull[i].first) * hull[i + 1].second - double(hull[i + 1].first) * hull[i].second;
        return fabs(area) / 2;
    }

    static void FindMatches(const TKeypoints & from, const TKeypoints & to, bool mirrored, std::vector<TMatch> & matches)
    {
        matches.clear();
        if (to.Size() < 2)
            return;
        for (size_t i = 0, n = from.Size(); i < n; ++i)
        {
            const TNearest nearest = Nearest(from, i, to, mirrored);
            if (Stands(nearest))
                matches.push_back(Match(from, i, to, nearest.bestIndex, mirrored));
        }
    }

    // The similarity most matches agree on. First the match whose own scale
    // and turn put the most others about where they are, then, of the pairs
    // among those, the one whose similarity lays the most exactly.
    static bool FitMatches(const std::vector<TMatch> & matches, TAffine & transform, std::vector<size_t> & best)
    {
        best.clear();
        if (matches.size() < INLIERS_MIN)
            return false;
        const size_t voters = std::min(matches.size(), VOTERS_MAX);
        size_t most = 0, leader = 0;
        for (size_t i = 0; i < voters; ++i)
        {
            const TMatch & by = matches[i * matches.size() / voters];
            float c, s;
            Own(by, c, s);
            size_t votes = 0;
            for (size_t j = 0; j < voters; ++j)
                votes += RoughlyAgrees(by, c, s, matches[j * matches.size() / voters]);
            if (votes > most)
            {
                most = votes;
                leader = i * matches.size() / voters;
            }
        }
        std::vector<size_t> near;
        float c, s;
        Own(matches[leader], c, s);
        for (size_t i = 0; i < matches.size(); ++i)
            if (RoughlyAgrees(matches[leader], c, s, matches[i]))
                near.push_back(i);
        if (near.size() < 2)
            return false;

        // Every pair of a few, and as many at random of more: the same for
        // the same images, by a fixed seed.
        uint32_t state = 0x9E3779B9u;
        auto next = [&state](size_t range)
        {
            state = state * 1664525u + 1013904223u;
            return size_t((uint64_t(state) * range) >> 32);
        };
        const size_t pairs = near.size() * (near.size() - 1) / 2;
        std::vector<size_t> inliers;
        std::vector<uint32_t> taken;
        size_t first = 0, second = 0;
        for (size_t round = 0, rounds = std::min(pairs, TRIES_MAX); round < rounds; ++round)
        {
            if (pairs <= TRIES_MAX)
            {
                if (++second >= near.size())
                {
                    ++first;
                    second = first + 1;
                }
            }
            else
            {
                first = next(near.size());
                second = next(near.size());
            }
            const size_t chosen[2] = { near[first], near[second] };
            TAffine t;
            if (first == second || !FitSimilarity(matches, chosen, 2, t) || !Plausible(t))
                continue;
            Inliers(matches, t, inliers, taken);
            if (inliers.size() > best.size())
            {
                best.swap(inliers);
                // As many again as would have found it, were only its
                // inliers right.
                const double share = double(best.size()) / matches.size();
                if (pairs > TRIES_MAX && share > 0.2)
                    rounds = std::min(rounds, round + size_t(6 / (share * share)));
            }
        }
        // Twice: the fit to all inliers finds a few more.
        TAffine t;
        for (int i = 0; i < 2; ++i)
        {
            if (best.size() < INLIERS_MIN || !FitSimilarity(matches, best.data(), best.size(), t))
                return false;
            Inliers(matches, t, inliers, taken);
            best.swap(inliers);
        }
        if (best.size() < INLIERS_MIN || !Plausible(t))
            return false;
        transform = t;
        return true;
    }

    bool FindTransform(const TKeypoints & from, const TKeypoints & to, bool mirrored, TAffine & transform, TAgreement * pAgreement)
    {
        // The picture with fewer keypoints asks: a crop's are mostly in the
        // whole, the whole's mostly not in the crop.
        const bool swapped = from.Size() > to.Size();
        const TKeypoints & asking = swapped ? to : from;
        const TKeypoints & asked = swapped ? from : to;
        std::vector<TMatch> matches;
        std::vector<size_t> inliers;
        FindMatches(asking, asked, mirrored, matches);
        TAffine t;
        if (!FitMatches(matches, t, inliers))
            return false;

        // Different pictures share spots: a logo, a pattern, an eye drawn
        // the same. A copy agrees over the overlap.
        std::vector<std::pair<float, float>> points;
        for (const size_t i : inliers)
            points.push_back(std::make_pair(matches[i].fromX, matches[i].fromY));
        const TBox box = OverlapBox(t, asking.width, asking.height, asked.width, asked.height);
        const double area = double(box.Width()) * box.Height();
        const double spread = area > 0 ? std::min(1.0, HullArea(points) / area) : 0;
        if (spread < SPREAD_MIN)
            return false;

        if (mirrored)
        {
            const TAffine mirror = { -1, 0, double(asking.width) - 1, 0, 1, 0 };
            t = t.After(mirror);
        }
        transform = swapped ? t.Inverse() : t;
        if (pAgreement)
        {
            pAgreement->inliers = inliers.size();
            pAgreement->spread = spread;
        }
        return true;
    }

    double MatchingSeconds(size_t keypoints, size_t threads)
    {
        // Two sets of random descriptions, the same for every call.
        TKeypoints sets[2];
        uint64_t state = 0x9E3779B97F4A7C15ull;
        for (TKeypoints & set : sets)
        {
            std::vector<uint64_t> bits(keypoints * KEYPOINT_WORDS);
            for (uint64_t & word : bits)
            {
                state ^= state << 13;
                state ^= state >> 7;
                state ^= state << 17;
                word = state;
            }
            set.width = set.height = 1000;
            set.x.assign(keypoints, 0);
            set.y.assign(keypoints, 0);
            set.size.assign(keypoints, 0);
            set.direction.assign(keypoints, 0);
            set.SetDescriptions(bits);
        }
        threads = std::max<size_t>(threads, 1);
        // Enough pairs per thread that starting the threads costs little
        // beside them: a small level's pair takes under a millisecond.
        const size_t repeats = std::max<size_t>(1, (size_t(16) << 20) / (keypoints * keypoints + 1));
        // The faster of two rounds: the first can meet the threads' start.
        double best = 0;
        for (int round = 0; round < 2; ++round)
        {
            const auto start = std::chrono::steady_clock::now();
            std::vector<std::thread> workers;
            for (size_t i = 0; i < threads; ++i)
                workers.emplace_back([&sets, repeats]()
                {
                    TAffine t;
                    for (size_t r = 0; r < repeats; ++r)
                        FindTransform(sets[0], sets[1], false, t, NULL);
                });
            for (std::thread & worker : workers)
                worker.join();
            const double seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
            best = round == 0 ? seconds : std::min(best, seconds);
        }
        return best / (threads * repeats);
    }
    //-------------------------------------------------------------------------
    TBox OverlapBox(const TAffine & transform, size_t fixedWidth, size_t fixedHeight, size_t movingWidth, size_t movingHeight)
    {
        // Moving's corners in fixed's pixels; the second smallest and second
        // largest of each axis bound what a small turn leaves covered.
        const TAffine inverse = transform.Inverse();
        const double cornersX[4] = { 0, double(movingWidth), double(movingWidth), 0 };
        const double cornersY[4] = { 0, 0, double(movingHeight), double(movingHeight) };
        double xs[4], ys[4];
        for (int i = 0; i < 4; ++i)
        {
            xs[i] = inverse.a * cornersX[i] + inverse.b * cornersY[i] + inverse.c;
            ys[i] = inverse.d * cornersX[i] + inverse.e * cornersY[i] + inverse.f;
        }
        std::sort(xs, xs + 4);
        std::sort(ys, ys + 4);
        TBox box;
        box.left = std::max<ptrdiff_t>(0, ptrdiff_t(ceil(xs[1])) + 1);
        box.top = std::max<ptrdiff_t>(0, ptrdiff_t(ceil(ys[1])) + 1);
        box.right = std::min<ptrdiff_t>(fixedWidth, ptrdiff_t(floor(xs[2])) - 1);
        box.bottom = std::min<ptrdiff_t>(fixedHeight, ptrdiff_t(floor(ys[2])) - 1);
        if (box.right < box.left)
            box.right = box.left;
        if (box.bottom < box.top)
            box.bottom = box.top;
        return box;
    }

    static void WarpBilinear(const uint8_t * src, int srcWidth, int srcHeight, ptrdiff_t srcStride,
        const TAffine & t, TPlane & dst)
    {
        for (int y = 0; y < dst.height; ++y)
        {
            uint8_t * q = dst.Row(y);
            for (int x = 0; x < dst.width; ++x)
            {
                const double sx = std::min(srcWidth - 1.001, std::max(0.0, t.a * x + t.b * y + t.c));
                const double sy = std::min(srcHeight - 1.001, std::max(0.0, t.d * x + t.e * y + t.f));
                const int ix = int(sx), iy = int(sy);
                const double fx = sx - ix, fy = sy - iy;
                const uint8_t * p = src + iy * srcStride + ix;
                const double top = p[0] + fx * (p[1] - p[0]);
                const double bottom = p[srcStride] + fx * (p[srcStride + 1] - p[srcStride]);
                q[x] = uint8_t(top + fy * (bottom - top) + 0.5);
            }
        }
    }

    // A patch's shift between two planes of the same size, to a fraction of
    // a pixel: the normalised correlation's peak, a parabola through it.
    static bool PatchShift(const uint8_t * fixed, ptrdiff_t fixedStride, const TPlane & warped,
        int x, int y, int radius, double * pShiftX, double * pShiftY)
    {
        const int n = REFINE_PATCH, side = 2 * radius + 1;
        double sum = 0, sumSquares = 0;
        for (int j = 0; j < n; ++j)
        {
            const uint8_t * a = fixed + (y + j) * fixedStride + x;
            for (int i = 0; i < n; ++i)
            {
                sum += a[i];
                sumSquares += double(a[i]) * a[i];
            }
        }
        const double count = double(n) * n;
        const double fixedVariance = sumSquares - sum * sum / count;
        if (fixedVariance <= 0)
            return false;

        std::vector<double> correlation(size_t(side) * side);
        int peakX = 0, peakY = 0;
        double peak = -2;
        for (int dy = -radius; dy <= radius; ++dy)
        {
            for (int dx = -radius; dx <= radius; ++dx)
            {
                int cross = 0, s = 0, ss = 0;
                for (int j = 0; j < n; ++j)
                {
                    const uint8_t * a = fixed + (y + j) * fixedStride + x;
                    const uint8_t * b = warped.Row(y + j + dy) + x + dx;
                    int rowCross = 0, rowSum = 0, rowSquares = 0;
                    for (int i = 0; i < n; ++i)
                    {
                        rowCross += a[i] * b[i];
                        rowSum += b[i];
                        rowSquares += b[i] * b[i];
                    }
                    cross += rowCross;
                    s += rowSum;
                    ss += rowSquares;
                }
                const double variance = double(ss) - double(s) * s / count;
                const double covariance = double(cross) - sum * s / count;
                const double value = variance > 0 ? covariance / sqrt(fixedVariance * variance) : -1;
                correlation[size_t(dy + radius) * side + dx + radius] = value;
                if (value > peak)
                {
                    peak = value;
                    peakX = dx + radius;
                    peakY = dy + radius;
                }
            }
        }
        if (peak < REFINE_CORRELATION_MIN || peakX == 0 || peakY == 0 || peakX == side - 1 || peakY == side - 1)
            return false;
        const double * c = correlation.data() + size_t(peakY) * side + peakX;
        const double curveX = c[-1] - 2 * c[0] + c[1], curveY = c[-side] - 2 * c[0] + c[side];
        if (curveX >= 0 || curveY >= 0)
            return false;
        *pShiftX = peakX - radius + (c[-1] - c[1]) / (2 * curveX);
        *pShiftY = peakY - radius + (c[-side] - c[side]) / (2 * curveY);
        return true;
    }

    // Whether a patch has texture in both directions: the smaller eigenvalue
    // of its gradients' moment matrix. An edge alone can slide along itself.
    static bool Textured(const uint8_t * fixed, ptrdiff_t stride, int x, int y)
    {
        double xx = 0, yy = 0, xy = 0;
        for (int j = 0; j < REFINE_PATCH; ++j)
        {
            const uint8_t * p = fixed + (y + j) * stride + x;
            for (int i = 0; i < REFINE_PATCH; ++i, ++p)
            {
                const int dx = (p[1 - stride] - p[-1 - stride]) + 2 * (p[1] - p[-1]) + (p[1 + stride] - p[-1 + stride]);
                const int dy = (p[stride - 1] - p[-stride - 1]) + 2 * (p[stride] - p[-stride]) + (p[stride + 1] - p[-stride + 1]);
                xx += double(dx) * dx;
                yy += double(dy) * dy;
                xy += double(dx) * dy;
            }
        }
        const double half = (xx + yy) / 2, root = sqrt(std::max(0.0, half * half - (xx * yy - xy * xy)));
        return (half - root) / (REFINE_PATCH * REFINE_PATCH) >= REFINE_TEXTURE_MIN;
    }

    struct TPatchShift
    {
        double x, y, shiftX, shiftY;
    };

    // Solves the three normal equations of an affine fit of one coordinate.
    static bool Solve3(double m[3][4], double out[3])
    {
        for (int col = 0; col < 3; ++col)
        {
            int pivot = col;
            for (int row = col + 1; row < 3; ++row)
                if (fabs(m[row][col]) > fabs(m[pivot][col]))
                    pivot = row;
            if (fabs(m[pivot][col]) < 1e-9)
                return false;
            if (pivot != col)
                for (int i = 0; i < 4; ++i)
                    std::swap(m[pivot][i], m[col][i]);
            for (int row = 0; row < 3; ++row)
            {
                if (row == col)
                    continue;
                const double factor = m[row][col] / m[col][col];
                for (int i = col; i < 4; ++i)
                    m[row][i] -= factor * m[col][i];
            }
        }
        for (int i = 0; i < 3; ++i)
            out[i] = m[i][3] / m[i][i];
        return true;
    }

    // The affine map x -> x + shift(x) that the patches agree on, the ones
    // far off dropped: those lie where the two pictures differ.
    static bool FitShifts(const std::vector<TPatchShift> & patches, TAffine & t)
    {
        std::vector<char> keep(patches.size(), 1);
        std::vector<double> errors;
        double cx[3] = { 0 }, cy[3] = { 0 };
        for (int round = 0; round < 3; ++round)
        {
            double ax[3][4] = { { 0 } }, ay[3][4] = { { 0 } };
            size_t kept = 0;
            for (size_t i = 0; i < patches.size(); ++i)
            {
                if (!keep[i])
                    continue;
                ++kept;
                const double v[3] = { patches[i].x, patches[i].y, 1.0 };
                for (int r = 0; r < 3; ++r)
                {
                    for (int c = 0; c < 3; ++c)
                        ax[r][c] += v[r] * v[c];
                    ax[r][3] += v[r] * patches[i].shiftX;
                    ay[r][3] += v[r] * patches[i].shiftY;
                }
            }
            if (kept < REFINE_PATCHES_MIN)
                return false;
            for (int r = 0; r < 3; ++r)
                for (int c = 0; c < 3; ++c)
                    ay[r][c] = ax[r][c];
            if (!Solve3(ax, cx) || !Solve3(ay, cy))
                return false;

            errors.clear();
            std::vector<double> all(patches.size());
            for (size_t i = 0; i < patches.size(); ++i)
            {
                const TPatchShift & p = patches[i];
                all[i] = hypot(cx[0] * p.x + cx[1] * p.y + cx[2] - p.shiftX, cy[0] * p.x + cy[1] * p.y + cy[2] - p.shiftY);
                if (keep[i])
                    errors.push_back(all[i]);
            }
            std::nth_element(errors.begin(), errors.begin() + errors.size() / 2, errors.end());
            const double limit = std::max(REFINE_OUTLIER_MIN, 2.5 * errors[errors.size() / 2]);
            for (size_t i = 0; i < patches.size(); ++i)
                keep[i] = all[i] < limit;
        }
        t.a = 1 + cx[0];
        t.b = cx[1];
        t.c = cx[2];
        t.d = cy[0];
        t.e = 1 + cy[1];
        t.f = cy[2];
        return true;
    }

    // Whether a correction moves the picture's corners about as far as the
    // patches could have seen: patches all in one corner fit the others badly.
    static bool WithinReach(const TAffine & t, size_t width, size_t height, int radius)
    {
        for (int i = 0; i < 4; ++i)
        {
            const double x = (i & 1) ? double(width) : 0, y = (i & 2) ? double(height) : 0;
            if (hypot(t.a * x + t.b * y + t.c - x, t.d * x + t.e * y + t.f - y) > REFINE_REACH * radius)
                return false;
        }
        return true;
    }

    void RefineTransform(const uint8_t * fixed, size_t fixedWidth, size_t fixedHeight, ptrdiff_t fixedStride,
        const uint8_t * moving, size_t movingWidth, size_t movingHeight, ptrdiff_t movingStride, TAffine & transform)
    {
        TPlane warped;
        warped.Resize(int(fixedWidth), int(fixedHeight));
        std::vector<TPatchShift> patches;
        for (const int radius : REFINE_RADII)
        {
            const TBox box = OverlapBox(transform, fixedWidth, fixedHeight, movingWidth, movingHeight);
            WarpBilinear(moving, int(movingWidth), int(movingHeight), movingStride, transform, warped);
            patches.clear();
            const int margin = radius + 1;
            for (int y = int(box.top) + margin; y + REFINE_PATCH + margin < box.bottom; y += REFINE_STEP)
            {
                for (int x = int(box.left) + margin; x + REFINE_PATCH + margin < box.right; x += REFINE_STEP)
                {
                    if (!Textured(fixed, fixedStride, x, y))
                        continue;
                    TPatchShift patch = { x + REFINE_PATCH / 2.0, y + REFINE_PATCH / 2.0, 0, 0 };
                    if (PatchShift(fixed, fixedStride, warped, x, y, radius, &patch.shiftX, &patch.shiftY))
                        patches.push_back(patch);
                }
            }
            TAffine correction;
            if (patches.size() < REFINE_PATCHES_MIN || !FitShifts(patches, correction) ||
                !WithinReach(correction, fixedWidth, fixedHeight, radius))
                return;
            transform = transform.After(correction);
        }
    }
    //-------------------------------------------------------------------------
    // Solves the n normal equations m * out = m's last column.
    static bool SolveNormal(std::vector<std::vector<double> > & m, std::vector<double> & out)
    {
        const size_t n = m.size();
        for (size_t i = 0; i < n; ++i)
        {
            size_t pivot = i;
            for (size_t k = i + 1; k < n; ++k)
            {
                if (fabs(m[k][i]) > fabs(m[pivot][i]))
                    pivot = k;
            }
            if (fabs(m[pivot][i]) < 1e-9)
                return false;
            m[i].swap(m[pivot]);
            for (size_t k = 0; k < n; ++k)
            {
                if (k == i)
                    continue;
                const double factor = m[k][i] / m[i][i];
                for (size_t j = i; j <= n; ++j)
                    m[k][j] -= factor * m[i][j];
            }
        }
        out.resize(n);
        for (size_t i = 0; i < n; ++i)
            out[i] = m[i][n] / m[i][i];
        return true;
    }

    double ResidualShift(const uint8_t * laid, ptrdiff_t laidStride, const uint8_t * fixed, ptrdiff_t fixedStride,
        size_t width, size_t height, double left, double top, TAffine & shift)
    {
        shift = TAffine{ 1, 0, 0, 0, 1, 0 };
        if (width < 16 || height < 16)
            return -1;
        std::vector<float> from(width * height), to(width * height);
        for (size_t y = 0; y < height; ++y)
        {
            const uint8_t * p = laid + ptrdiff_t(y) * laidStride;
            const uint8_t * q = fixed + ptrdiff_t(y) * fixedStride;
            for (size_t x = 0; x < width; ++x, p += 3, q += 3)
            {
                from[y * width + x] = 0.114f * p[0] + 0.587f * p[1] + 0.299f * p[2];
                to[y * width + x] = 0.114f * q[0] + 0.587f * q[1] + 0.299f * q[2];
            }
        }

        // fixed = gain * (laid + slope . motion) + offset. The unknowns: the
        // six of the motion, then gain - 1 and offset; x and y from the
        // middle, in halves of the longer side, so that the equations stay
        // well scaled.
        const size_t N = 8;
        const double half = std::max(width, height) / 2.0, cx = width / 2.0, cy = height / 2.0;
        std::vector<double> solution(N, 0.0);
        double limit = 1e9, mean = -1;
        for (int pass = 0; pass < 4; ++pass)
        {
            std::vector<std::vector<double> > m(N, std::vector<double>(N + 1, 0.0));
            // The differences left after the last pass on pixels with a
            // slope, which the motion is read from, by quarters of a level.
            std::vector<size_t> histogram(1024, 0);
            size_t sloped = 0;
            double sum = 0;
            const double gain = 1 + solution[6], offset = solution[7];
            for (size_t y = 1; y + 1 < height; ++y)
            {
                const float * f = &from[y * width];
                const float * t = &to[y * width];
                const double v = (y - cy) / half;
                for (size_t x = 1; x + 1 < width; ++x)
                {
                    // The slopes of both pictures' mean: halves the error
                    // either one's leaves.
                    const double dx = (f[x + 1] - f[x - 1] + t[x + 1] - t[x - 1]) / 4;
                    const double dy = (f[x + width] - f[x - ptrdiff_t(width)] + t[x + width] - t[x - ptrdiff_t(width)]) / 4;
                    const double u = (x - cx) / half;
                    const double row[N] = { dx * u, dx * v, dx, dy * u, dy * v, dy, f[x], 1 };
                    const double apart = t[x] - f[x];
                    double rest = apart;
                    for (size_t i = 0; i < N; ++i)
                        rest -= row[i] * solution[i];
                    const double size = fabs(rest);
                    if (dx * dx + dy * dy > 16)
                    {
                        ++histogram[std::min<size_t>(1023, size_t(size * 4))];
                        ++sloped;
                    }
                    sum += fabs(t[x] - gain * f[x] - offset);
                    const double weight = size <= limit ? 1 : limit / size;
                    for (size_t i = 0; i < N; ++i)
                    {
                        const double w = weight * row[i];
                        for (size_t j = i; j < N; ++j)
                            m[i][j] += w * row[j];
                        m[i][N] += w * apart;
                    }
                }
            }
            if (pass == 3)
                mean = sum / ((width - 2.0) * (height - 2.0));
            if (sloped < 256)
                return -1;
            if (pass == 3)
                break;
            size_t seen = 0, median = 0;
            for (; median < 1023 && (seen += histogram[median]) * 2 < sloped; ++median);
            limit = std::max(0.5, 2 * (median + 0.5) / 4);
            for (size_t i = 0; i < N; ++i)
                for (size_t j = 0; j < i; ++j)
                    m[i][j] = m[j][i];
            if (!SolveNormal(m, solution))
                return -1;
        }

        // From the units above to pixels, counted from (left, top).
        const double * s = solution.data();
        shift.a = 1 + s[0] / half;
        shift.b = s[1] / half;
        shift.d = s[3] / half;
        shift.e = 1 + s[4] / half;
        shift.c = s[2] - (shift.a - 1) * (cx + left) - shift.b * (cy + top);
        shift.f = s[5] - shift.d * (cx + left) - (shift.e - 1) * (cy + top);
        return mean;
    }
    //-------------------------------------------------------------------------
    // Keys' cubic with a = -0.75, the one OpenCV's bicubic uses.
    static inline void CubicWeights(double t, float * w)
    {
        const double a = -0.75;
        const double t1 = t + 1, t2 = 1 - t, t3 = 2 - t;
        w[0] = float(((a * t1 - 5 * a) * t1 + 8 * a) * t1 - 4 * a);
        w[1] = float(((a + 2) * t - (a + 3)) * t * t + 1);
        w[2] = float(((a + 2) * t2 - (a + 3)) * t2 * t2 + 1);
        w[3] = float(((a * t3 - 5 * a) * t3 + 8 * a) * t3 - 4 * a);
    }

    void WarpBicubic(const uint8_t * moving, size_t movingWidth, size_t movingHeight, ptrdiff_t movingStride,
        size_t channels, const TAffine & t, uint8_t * dst, size_t dstWidth, size_t dstHeight, ptrdiff_t dstStride)
    {
        const int w = int(movingWidth), h = int(movingHeight), n = int(channels);
        for (size_t y = 0; y < dstHeight; ++y)
        {
            uint8_t * q = dst + y * dstStride;
            for (size_t x = 0; x < dstWidth; ++x, q += n)
            {
                const double sx = t.a * x + t.b * y + t.c, sy = t.d * x + t.e * y + t.f;
                const int ix = int(floor(sx)), iy = int(floor(sy));
                float wx[4], wy[4];
                CubicWeights(sx - ix, wx);
                CubicWeights(sy - iy, wy);
                int columns[4];
                for (int i = 0; i < 4; ++i)
                    columns[i] = std::min(w - 1, std::max(0, ix - 1 + i)) * n;
                for (int c = 0; c < n; ++c)
                {
                    float sum = 0;
                    for (int j = 0; j < 4; ++j)
                    {
                        const uint8_t * row = moving + std::min(h - 1, std::max(0, iy - 1 + j)) * movingStride + c;
                        sum += wy[j] * (wx[0] * row[columns[0]] + wx[1] * row[columns[1]] + wx[2] * row[columns[2]] + wx[3] * row[columns[3]]);
                    }
                    q[c] = uint8_t(std::min(255.0f, std::max(0.0f, sum + 0.5f)));
                }
            }
        }
    }
    //-------------------------------------------------------------------------
}
