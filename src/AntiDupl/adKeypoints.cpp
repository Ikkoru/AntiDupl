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
#include <cmath>
#include <cstring>
#include <numeric>
#include <immintrin.h>
#include <intrin.h>

#include "adKeypoints.h"

namespace ad
{
    // Scale-invariant keypoints (Lowe, "Distinctive image features from
    // scale-invariant keypoints", 2004): the picture is blurred step by step
    // and halved, what stands out from its surroundings at one blur more
    // than at the next is a keypoint of that size, and the brightness
    // gradients around it, read along their main direction, describe it.
    // The description's 128 gradient sums are kept as one bit each: whether
    // a sum is over the description's median.
    static const int LAYERS = 3; // sizes found per halving
    static const int BLURS = LAYERS + 3;
    static const double SIGMA = 1.6; // the first blur of each halving, in its pixels
    static const double SIGMA_INPUT = 0.5; // what a sharp picture is taken to have
    static const float CONTRAST_MIN = 2.55f; // grey levels; faint, for a drawing's shading
    static const float EDGE_RATIO = 10.0f; // a place on a line can slide along it
    static const int BORDER = 5;
    static const int REFINE_STEPS = 5;
    static const int SIDE_MIN = 16; // of the smallest halving

    static const int DIRECTION_BINS = 36;
    static const float DIRECTION_SIGMA = 1.5f; // times the keypoint's size
    static const float DIRECTION_PEAK = 0.8f; // another direction nearly as strong gives a keypoint of its own
    static const int CELLS = 4, CELL_BINS = 8; // the description: 4 x 4 cells of 8 directions
    static const int SUMS = CELLS * CELLS * CELL_BINS;
    static const float CELL_WIDTH = 3.0f; // times the keypoint's size
    static const float PI = 3.14159265f;

    // How many rows up or down from where an extremum was seen its exact
    // place is looked for, and what that and a description reach around it.
    static const int LOCATE_ROWS = 5;
    static const int DESCRIBE_ROWS = 45;

    // The parts of the picture the keypoints are dealt out over.
    static const int SPREAD_CELLS = 16; // along the longer side

    //-------------------------------------------------------------------------
    bool HasAvx2()
    {
        int info[4];
        __cpuid(info, 0);
        if (info[0] < 7)
            return false;
        __cpuid(info, 1);
        const bool osSaves = (info[2] & (1 << 27)) != 0, avx = (info[2] & (1 << 28)) != 0;
        if (!osSaves || !avx || (_xgetbv(0) & 6) != 6)
            return false;
        __cpuidex(info, 7, 0);
        return (info[1] & (1 << 5)) != 0;
    }
    //-------------------------------------------------------------------------
    // The last rows of a plane, as many as a power of two.
    struct TRows
    {
        int width, stride, mask;
        std::vector<float> data;

        TRows() : width(0), stride(0), mask(0) {}
        void Resize(int w, int rows)
        {
            width = w;
            // Not a whole number of memory pages: the rows a blur reads
            // together would share their places in the processor's cache.
            stride = ((w + 15) & ~15) + 16;
            int kept = 1;
            while (kept < rows)
                kept *= 2;
            mask = kept - 1;
            data.resize(size_t(stride) * kept);
        }
        float * Row(int y) { return data.data() + size_t(y & mask) * stride; }
        const float * Row(int y) const { return data.data() + size_t(y & mask) * stride; }
    };

    // Half of a symmetric kernel: the middle weight first.
    static void GaussianKernel(double sigma, std::vector<float> & kernel)
    {
        const int radius = std::max(1, int(ceil(4 * sigma)));
        std::vector<double> weights(radius + 1);
        double sum = 0;
        for (int i = 0; i <= radius; ++i)
        {
            weights[i] = exp(-0.5 * i * i / (sigma * sigma));
            sum += i ? 2 * weights[i] : weights[i];
        }
        kernel.resize(radius + 1);
        for (int i = 0; i <= radius; ++i)
            kernel[i] = float(weights[i] / sum);
    }

    // out[x] = kernel[0] * middle[x] + the sum of kernel[i] * (before[i][x] + after[i][x])
    static void Filter(const float * const * before, const float * const * after, const std::vector<float> & kernel,
        float * out, int width, bool avx2)
    {
        const int taps = int(kernel.size());
        const float * middle = before[0];
        int x = 0;
        if (avx2)
        {
            for (; x + 8 <= width; x += 8)
            {
                __m256 sum = _mm256_mul_ps(_mm256_set1_ps(kernel[0]), _mm256_loadu_ps(middle + x));
                for (int i = 1; i < taps; ++i)
                    sum = _mm256_add_ps(sum, _mm256_mul_ps(_mm256_broadcast_ss(&kernel[i]),
                        _mm256_add_ps(_mm256_loadu_ps(before[i] + x), _mm256_loadu_ps(after[i] + x))));
                _mm256_storeu_ps(out + x, sum);
            }
        }
        for (; x < width; ++x)
        {
            float sum = kernel[0] * middle[x];
            for (int i = 1; i < taps; ++i)
                sum += kernel[i] * (before[i][x] + after[i][x]);
            out[x] = sum;
        }
    }

    //-------------------------------------------------------------------------
    // Where something stands out, before its directions are known.
    struct TExtremum
    {
        int octave, x, y, layer; // in its halving's pixels
        float px, py, size; // the place, in the same pixels, and the blur it stands out at
        float strength;
        int rank; // among its part of the picture's, the strongest 0
    };

    // Whether a value is the highest or the lowest of its 26 neighbours in
    // three differences, eight places at a time: a bit for each of the
    // eight from x.
    static int ExtremaAvx2(const float * const * rows, int x, __m256 least)
    {
        // rows: the three rows around the place in each of the three
        // differences, the middle difference's middle row at 4.
        const __m256 v = _mm256_loadu_ps(rows[4] + x);
        const __m256 size = _mm256_andnot_ps(_mm256_set1_ps(-0.0f), v);
        const __m256 strong = _mm256_cmp_ps(size, least, _CMP_GT_OQ);
        if (_mm256_testz_ps(strong, strong))
            return 0;
        __m256 high = _mm256_max_ps(_mm256_loadu_ps(rows[4] + x - 1), _mm256_loadu_ps(rows[4] + x + 1));
        __m256 low = _mm256_min_ps(_mm256_loadu_ps(rows[4] + x - 1), _mm256_loadu_ps(rows[4] + x + 1));
        for (int r = 0; r < 9; ++r)
        {
            if (r == 4)
                continue;
            for (int d = -1; d <= 1; ++d)
            {
                const __m256 n = _mm256_loadu_ps(rows[r] + x + d);
                high = _mm256_max_ps(high, n);
                low = _mm256_min_ps(low, n);
            }
        }
        const __m256 zero = _mm256_setzero_ps();
        const __m256 top = _mm256_and_ps(_mm256_cmp_ps(v, zero, _CMP_GT_OQ), _mm256_cmp_ps(v, high, _CMP_GE_OQ));
        const __m256 bottom = _mm256_and_ps(_mm256_cmp_ps(v, zero, _CMP_LT_OQ), _mm256_cmp_ps(v, low, _CMP_LE_OQ));
        return _mm256_movemask_ps(_mm256_and_ps(strong, _mm256_or_ps(top, bottom)));
    }

    static bool Extremum(const float * const * rows, int x, float least)
    {
        const float v = rows[4][x];
        if (fabs(v) <= least)
            return false;
        for (int r = 0; r < 9; ++r)
            for (int d = -1; d <= 1; ++d)
                if (v > 0 ? rows[r][x + d] > v : rows[r][x + d] < v)
                    return false;
        return true;
    }

    // The extremum's place to a fraction of a pixel, by the parabola through
    // its neighbours; false where it is faint, or a place on a line.
    static bool Locate(const TRows * differences, int width, int height, int x, int y, int layer, TExtremum & e)
    {
        float ox = 0, oy = 0, os = 0, gx = 0, gy = 0, gs = 0;
        const int seen = y;
        int step = 0;
        for (;; ++step)
        {
            if (step == REFINE_STEPS)
                return false;
            const TRows & below = differences[layer - 1], & here = differences[layer], & above = differences[layer + 1];
            const float * p = here.Row(y) + x, * up = here.Row(y - 1) + x, * down = here.Row(y + 1) + x;
            const float * b = below.Row(y) + x, * a = above.Row(y) + x;
            gx = (p[1] - p[-1]) * 0.5f;
            gy = (down[0] - up[0]) * 0.5f;
            gs = (a[0] - b[0]) * 0.5f;
            const float twice = 2 * p[0];
            const float xx = p[1] + p[-1] - twice, yy = down[0] + up[0] - twice, ss = a[0] + b[0] - twice;
            const float xy = (down[1] - down[-1] - up[1] + up[-1]) * 0.25f;
            const float xs = (a[1] - a[-1] - b[1] + b[-1]) * 0.25f;
            const float ys = ((above.Row(y + 1) + x)[0] - (above.Row(y - 1) + x)[0] -
                (below.Row(y + 1) + x)[0] + (below.Row(y - 1) + x)[0]) * 0.25f;
            const float det = xx * (yy * ss - ys * ys) - xy * (xy * ss - ys * xs) + xs * (xy * ys - yy * xs);
            if (det == 0)
                return false;
            ox = -(gx * (yy * ss - ys * ys) - xy * (gy * ss - ys * gs) + xs * (gy * ys - yy * gs)) / det;
            oy = -(xx * (gy * ss - ys * gs) - gx * (xy * ss - ys * xs) + xs * (xy * gs - gy * xs)) / det;
            os = -(xx * (yy * gs - gy * ys) - xy * (xy * gs - gy * xs) + gx * (xy * ys - yy * xs)) / det;
            if (fabs(ox) < 0.5f && fabs(oy) < 0.5f && fabs(os) < 0.5f)
            {
                const float value = p[0] + 0.5f * (gx * ox + gy * oy + gs * os);
                if (fabs(value) * LAYERS < CONTRAST_MIN)
                    return false;
                const float trace = xx + yy, area = xx * yy - xy * xy;
                if (area <= 0 || trace * trace * EDGE_RATIO >= (EDGE_RATIO + 1) * (EDGE_RATIO + 1) * area)
                    return false;
                e.strength = float(fabs(value));
                break;
            }
            if (fabs(ox) > 1e6f || fabs(oy) > 1e6f || fabs(os) > 1e6f)
                return false;
            x += int(floor(ox + 0.5f));
            y += int(floor(oy + 0.5f));
            layer += int(floor(os + 0.5f));
            if (layer < 1 || layer > LAYERS || x < BORDER || x >= width - BORDER || y < BORDER || y >= height - BORDER ||
                abs(y - seen) > LOCATE_ROWS)
                return false;
        }
        e.x = x;
        e.y = y;
        e.layer = layer;
        e.px = x + ox;
        e.py = y + oy;
        e.size = float(SIGMA * pow(2.0, (layer + os) / LAYERS));
        return true;
    }
    //-------------------------------------------------------------------------
    // atan2 to a thousandth of a radian or so, from 0 to 2 pi.
    static float Angle(float y, float x)
    {
        const float ax = fabs(x), ay = fabs(y), most = std::max(ax, ay);
        if (most == 0)
            return 0;
        const float c = std::min(ax, ay) / most, c2 = c * c;
        float a = (((-0.0464964749f * c2 + 0.15931422f) * c2 - 0.327622764f) * c2 + 1) * c;
        if (ay > ax)
            a = PI / 2 - a;
        if (x < 0)
            a = PI - a;
        return y < 0 ? 2 * PI - a : a;
    }

    // exp(-t) for the weights, by a table.
    struct TFalloff
    {
        static const int STEPS = 64, MOST = 12;
        float values[STEPS * MOST + 1];

        TFalloff()
        {
            for (int i = 0; i <= STEPS * MOST; ++i)
                values[i] = float(exp(-double(i) / STEPS));
        }
        float operator()(float t) const
        {
            return values[std::min(STEPS * MOST, int(t * STEPS + 0.5f))];
        }
    };

    // The directions the brightness rises in most around an extremum.
    static void Directions(const TRows & blurred, int height, const TExtremum & e, const TFalloff & falloff, std::vector<float> & directions)
    {
        directions.clear();
        const float sigma = DIRECTION_SIGMA * e.size;
        const int radius = int(3 * sigma + 0.5f), w = blurred.width;
        float sums[DIRECTION_BINS] = { 0 };
        for (int dy = -radius; dy <= radius; ++dy)
        {
            const int y = e.y + dy;
            if (y <= 0 || y >= height - 1)
                continue;
            const float * p = blurred.Row(y), * up = blurred.Row(y - 1), * down = blurred.Row(y + 1);
            for (int x = std::max(1, e.x - radius), last = std::min(w - 2, e.x + radius); x <= last; ++x)
            {
                const int dx = x - e.x;
                const float gx = p[x + 1] - p[x - 1], gy = down[x] - up[x];
                const float weight = falloff((dx * dx + dy * dy) / (2 * sigma * sigma));
                const int bin = int(Angle(gy, gx) * (DIRECTION_BINS / (2 * PI)) + 0.5f);
                sums[bin >= DIRECTION_BINS ? bin - DIRECTION_BINS : bin] += weight * sqrt(gx * gx + gy * gy);
            }
        }
        float smooth[DIRECTION_BINS], highest = 0;
        for (int i = 0; i < DIRECTION_BINS; ++i)
        {
            const int n = DIRECTION_BINS;
            smooth[i] = (sums[(i + n - 2) % n] + sums[(i + 2) % n]) * (1 / 16.0f) +
                (sums[(i + n - 1) % n] + sums[(i + 1) % n]) * (4 / 16.0f) + sums[i] * (6 / 16.0f);
            highest = std::max(highest, smooth[i]);
        }
        for (int i = 0; i < DIRECTION_BINS; ++i)
        {
            const float before = smooth[(i + DIRECTION_BINS - 1) % DIRECTION_BINS], after = smooth[(i + 1) % DIRECTION_BINS];
            const float here = smooth[i];
            if (here <= before || here <= after || here < highest * DIRECTION_PEAK)
                continue;
            float at = i + 0.5f * (before - after) / (before - 2 * here + after);
            if (at < 0)
                at += DIRECTION_BINS;
            directions.push_back(at * (2 * PI / DIRECTION_BINS));
        }
    }

    // Which bit a gradient sum becomes: steps of 37 through the 128, so that
    // any run of bits (an index's key) mixes cells and directions.
    static int Bit(int sum)
    {
        return (sum * 37) % SUMS;
    }

    static void Describe(const TRows & blurred, int height, const TExtremum & e, float direction, const TFalloff & falloff, uint64_t * bits)
    {
        const float width = CELL_WIDTH * e.size;
        const int w = blurred.width;
        const int radius = std::min(int(width * sqrt(2.0f) * (CELLS + 1) * 0.5f + 0.5f), int(sqrt(float(w) * w + float(height) * height)));
        const float c = cos(direction) / width, s = sin(direction) / width;
        // A cell more on every side takes what is shared past the edge.
        float sums[CELLS + 2][CELLS + 2][CELL_BINS + 1];
        memset(sums, 0, sizeof(sums));
        const float half = CELLS / 2 - 0.5f, turns = CELL_BINS / (2 * PI);
        for (int dy = -radius; dy <= radius; ++dy)
        {
            const int y = e.y + dy;
            if (y <= 0 || y >= height - 1)
                continue;
            const float * p = blurred.Row(y), * up = blurred.Row(y - 1), * down = blurred.Row(y + 1);
            for (int dx = std::max(-radius, 1 - e.x), last = std::min(radius, w - 2 - e.x); dx <= last; ++dx)
            {
                // Along and across the direction, in cells.
                const float u = c * dx + s * dy, v = c * dy - s * dx;
                const float column = u + half, row = v + half;
                if (column <= -1 || column >= CELLS || row <= -1 || row >= CELLS)
                    continue;
                const int x = e.x + dx;
                const float gx = p[x + 1] - p[x - 1], gy = down[x] - up[x];
                const float size = sqrt(gx * gx + gy * gy) * falloff((u * u + v * v) / (CELLS * CELLS * 0.5f));
                float turn = (Angle(gy, gx) - direction) * turns;
                if (turn < 0)
                    turn += CELL_BINS;
                const int i = int(column + 1), j = int(row + 1), k = std::min(int(turn), CELL_BINS - 1);
                const float fu = column + 1 - i, fv = row + 1 - j, fk = turn - k;
                const float below = size * (1 - fv), above = size * fv;
                const float a = below * (1 - fu), b = below * fu, g = above * (1 - fu), h = above * fu;
                sums[j][i][k] += a * (1 - fk);
                sums[j][i][k + 1] += a * fk;
                sums[j][i + 1][k] += b * (1 - fk);
                sums[j][i + 1][k + 1] += b * fk;
                sums[j + 1][i][k] += g * (1 - fk);
                sums[j + 1][i][k + 1] += g * fk;
                sums[j + 1][i + 1][k] += h * (1 - fk);
                sums[j + 1][i + 1][k + 1] += h * fk;
            }
        }
        float values[SUMS], sorted[SUMS];
        for (int j = 0; j < CELLS; ++j)
            for (int i = 0; i < CELLS; ++i)
            {
                float * cell = sums[j + 1][i + 1];
                cell[0] += cell[CELL_BINS];
                memcpy(values + (j * CELLS + i) * CELL_BINS, cell, CELL_BINS * sizeof(float));
            }
        memcpy(sorted, values, sizeof(values));
        std::nth_element(sorted, sorted + SUMS / 2 - 1, sorted + SUMS);
        const float median = sorted[SUMS / 2 - 1];
        bits[0] = bits[1] = 0;
        for (int i = 0; i < SUMS; ++i)
            if (values[i] > median)
                bits[Bit(i) >> 6] |= uint64_t(1) << (Bit(i) & 63);
    }

    // Mirrored, what lay to one side of the direction lies to the other, and
    // gradients that turned one way from it turn the other.
    void MirrorDescription(const uint64_t * bits, uint64_t * mirrored)
    {
        struct TOther
        {
            uint8_t bit[SUMS];
            TOther()
            {
                for (int j = 0; j < CELLS; ++j)
                    for (int i = 0; i < CELLS; ++i)
                        for (int k = 0; k < CELL_BINS; ++k)
                            bit[Bit((j * CELLS + i) * CELL_BINS + k)] =
                                uint8_t(Bit(((CELLS - 1 - j) * CELLS + i) * CELL_BINS + (CELL_BINS - k) % CELL_BINS));
            }
        };
        static const TOther other;
        uint64_t out[KEYPOINT_WORDS] = { 0, 0 };
        for (int i = 0; i < SUMS; ++i)
            out[other.bit[i] >> 6] |= (bits[i >> 6] >> (i & 63) & 1) << (other.bit[i] & 63);
        mirrored[0] = out[0];
        mirrored[1] = out[1];
    }
    //-------------------------------------------------------------------------
    // The picture's halvings. Halving 0 is the picture at twice its size,
    // which finds what is only a pixel or two large; each next one is every
    // other pixel of the last's blur at twice its first.
    class TScaleSpace
    {
    public:
        TScaleSpace(const uint8_t * gray, int width, int height, ptrdiff_t stride)
            : m_gray(gray), m_width(width), m_height(height), m_stride(stride), m_avx2(HasAvx2())
        {
            for (int w = width * 2, h = height * 2; std::min(w, h) >= SIDE_MIN; w = (w + 1) / 2, h = (h + 1) / 2)
                m_sizes.push_back(std::make_pair(w, h));
            m_first.resize(m_sizes.size());
            GaussianKernel(sqrt(SIGMA * SIGMA - 4 * SIGMA_INPUT * SIGMA_INPUT), m_kernels[0]);
            for (int i = 1; i < BLURS; ++i)
            {
                const double before = SIGMA * pow(2.0, double(i - 1) / LAYERS), step = pow(2.0, 1.0 / LAYERS);
                GaussianKernel(before * sqrt(step * step - 1), m_kernels[i]);
            }
        }

        int Octaves() const { return int(m_sizes.size()); }
        int Width(int octave) const { return m_sizes[octave].first; }
        int Height(int octave) const { return m_sizes[octave].second; }
        bool Avx2() const { return m_avx2; }
        const std::vector<float> & Kernel(int blur) const { return m_kernels[blur]; }

        // A row of the doubled picture.
        void Doubled(int y, float * out) const
        {
            // A doubled pixel's centre lies a quarter of a pixel from the nearest one's.
            const int sy = (y + 1) / 2 - 1;
            const float fy = y & 1 ? 0.25f : 0.75f;
            const uint8_t * p = m_gray + std::max(0, sy) * m_stride;
            const uint8_t * q = m_gray + std::min(m_height - 1, sy + 1) * m_stride;
            float last = p[0] + fy * (q[0] - p[0]);
            for (int x = 0; x < m_width; ++x)
            {
                const int right = std::min(m_width - 1, x + 1);
                const float here = p[x] + fy * (q[x] - p[x]), next = p[right] + fy * (q[right] - p[right]);
                out[2 * x] = 0.25f * last + 0.75f * here;
                out[2 * x + 1] = 0.75f * here + 0.25f * next;
                last = here;
            }
        }

        // A halving's first blur, but the doubled picture's.
        const float * First(int octave, int y) const { return m_first[octave].data() + size_t(y) * Width(octave); }

        // Keeps every other pixel of a row of a halving's blur at twice its
        // first, for the next halving.
        void Halve(int octave, int y, const float * row)
        {
            if (octave + 1 >= Octaves() || (y & 1))
                return;
            std::vector<float> & next = m_first[octave + 1];
            const int w = Width(octave + 1);
            next.resize(size_t(w) * Height(octave + 1));
            float * q = next.data() + size_t(y / 2) * w;
            for (int x = 0; x < w; ++x)
                q[x] = row[2 * x];
        }

    private:
        const uint8_t * m_gray;
        int m_width, m_height;
        ptrdiff_t m_stride;
        bool m_avx2;
        std::vector<std::pair<int, int>> m_sizes;
        std::vector<std::vector<float>> m_first; // of each halving but the doubled picture
        std::vector<float> m_kernels[BLURS];
    };

    // A halving's blurs, each made from the one before, row by row down the
    // picture: only the rows that the next blur or a reader still needs are
    // kept, a few hundred in all, where every blur whole would take
    // hundreds of megabytes a thread and the time to move them.
    class TBlurs
    {
    public:
        // reach: the rows a reader needs at once of any blur.
        TBlurs(TScaleSpace & space, int octave, int blurs, int reach, bool halve)
            : m_space(space), m_octave(octave), m_width(space.Width(octave)), m_height(space.Height(octave)), m_halve(halve)
        {
            for (int i = 0; i < blurs; ++i)
            {
                m_done[i] = 0;
                // What the later blurs are behind by.
                int behind = 0;
                for (int k = i + 1; k < blurs; ++k)
                    behind += Radius(k);
                if (i || !octave)
                    m_rows[i].Resize(m_width, std::max(i + 1 < blurs ? 2 * Radius(i + 1) + 1 : 1, reach ? reach + behind : 0));
            }
            if (octave == 0)
                m_doubled.Resize(m_width, 2 * Radius(0) + 1);
            m_doubledDone = 0;
            m_line.resize(size_t(m_width) + 2 * Radius(BLURS - 1));
        }

        const TRows & Rows(int blur) const { return m_rows[blur]; }
        const float * Row(int blur, int y) const { return blur || !m_octave ? m_rows[blur].Row(y) : m_space.First(m_octave, y); }

        // Makes a blur's rows down to one, and those before it that they take.
        void Need(int blur, int row)
        {
            for (row = std::min(row, m_height - 1); m_done[blur] <= row; ++m_done[blur])
                Make(blur, m_done[blur]);
        }

    private:
        TScaleSpace & m_space;
        int m_octave, m_width, m_height;
        bool m_halve;
        TRows m_rows[BLURS], m_doubled;
        int m_done[BLURS], m_doubledDone;
        std::vector<float> m_line;

        int Radius(int blur) const { return int(m_space.Kernel(blur).size()) - 1; }

        void Make(int blur, int y)
        {
            if (blur == 0 && m_octave)
                return;
            const std::vector<float> & kernel = m_space.Kernel(blur);
            const int radius = int(kernel.size()) - 1;
            if (blur == 0)
                for (; m_doubledDone <= std::min(m_height - 1, y + radius); ++m_doubledDone)
                    m_space.Doubled(m_doubledDone, m_doubled.Row(m_doubledDone));
            else
                Need(blur - 1, y + radius);
            const float * before[64], * after[64];
            for (int i = 0; i <= radius; ++i)
            {
                const int up = std::max(0, y - i), down = std::min(m_height - 1, y + i);
                before[i] = blur ? Row(blur - 1, up) : m_doubled.Row(up);
                after[i] = blur ? Row(blur - 1, down) : m_doubled.Row(down);
            }
            float * middle = m_line.data() + radius;
            Filter(before, after, kernel, middle, m_width, m_space.Avx2());
            for (int i = 1; i <= radius; ++i)
            {
                middle[-i] = middle[0];
                middle[m_width - 1 + i] = middle[m_width - 1];
            }
            for (int i = 0; i <= radius; ++i)
            {
                before[i] = middle - i;
                after[i] = middle + i;
            }
            float * out = m_rows[blur].Row(y);
            Filter(before, after, kernel, out, m_width, m_space.Avx2());
            if (blur == LAYERS && m_halve)
                m_space.Halve(m_octave, y, out);
        }
    };

    static void FindExtrema(TScaleSpace & space, std::vector<TExtremum> & extrema)
    {
        const float least = 0.5f * CONTRAST_MIN / LAYERS;
        const int reach = LOCATE_ROWS + 1;
        for (int octave = 0; octave < space.Octaves(); ++octave)
        {
            const int width = space.Width(octave), height = space.Height(octave);
            TBlurs blurs(space, octave, BLURS, 2 * reach + 1, true);
            TRows differences[BLURS - 1];
            int done[BLURS - 1];
            for (int i = 0; i + 1 < BLURS; ++i)
            {
                differences[i].Resize(width, 2 * reach + 1);
                done[i] = 0;
            }
            for (int y = 0; y < height; ++y)
            {
                blurs.Need(BLURS - 1, y + reach);
                for (int i = 0; i + 1 < BLURS; ++i)
                    for (; done[i] <= std::min(height - 1, y + reach); ++done[i])
                    {
                        const float * less = blurs.Row(i, done[i]), * more = blurs.Row(i + 1, done[i]);
                        float * d = differences[i].Row(done[i]);
                        for (int x = 0; x < width; ++x)
                            d[x] = more[x] - less[x];
                    }
                if (y < BORDER || y >= height - BORDER)
                    continue;
                for (int layer = 1; layer <= LAYERS; ++layer)
                {
                    const float * rows[9];
                    for (int d = 0; d < 3; ++d)
                        for (int r = 0; r < 3; ++r)
                            rows[d * 3 + r] = differences[layer - 1 + d].Row(y - 1 + r);
                    TExtremum e;
                    e.octave = octave;
                    e.rank = 0;
                    int x = BORDER;
                    if (space.Avx2())
                    {
                        const __m256 limit = _mm256_set1_ps(least);
                        for (; x + 8 <= width - BORDER; x += 8)
                            for (int mask = ExtremaAvx2(rows, x, limit), i = 0; mask; mask >>= 1, ++i)
                                if ((mask & 1) && Locate(differences, width, height, x + i, y, layer, e))
                                    extrema.push_back(e);
                    }
                    for (; x < width - BORDER; ++x)
                        if (Extremum(rows, x, least) && Locate(differences, width, height, x, y, layer, e))
                            extrema.push_back(e);
                }
            }
        }
    }

    // The place in the picture's own pixels, where 0 is the middle of the
    // first: the doubled picture's first pixel is the first's upper left
    // quarter, and a halving keeps the first pixel's middle.
    static float Place(float at, int octave)
    {
        return (at * (1 << octave) + 0.5f) * 0.5f - 0.5f;
    }

    // Keeps the strongest of every part of the picture, then the second
    // strongest, and so on until there are maxCount, in that order.
    static void Spread(std::vector<TExtremum> & extrema, size_t width, size_t height, size_t maxCount)
    {
        const float side = std::max(1.0f, float(std::max(width, height)) / SPREAD_CELLS);
        const int columns = int(width / side) + 1;
        auto part = [&](const TExtremum & e)
        {
            return int(std::max(0.0f, Place(e.py, e.octave)) / side) * columns + int(std::max(0.0f, Place(e.px, e.octave)) / side);
        };
        std::sort(extrema.begin(), extrema.end(), [](const TExtremum & a, const TExtremum & b)
        {
            return a.strength != b.strength ? a.strength > b.strength : a.octave != b.octave ? a.octave < b.octave :
                a.y != b.y ? a.y < b.y : a.x != b.x ? a.x < b.x : a.layer < b.layer;
        });
        // A place two neighbours were both moved to counts once.
        extrema.erase(std::unique(extrema.begin(), extrema.end(), [](const TExtremum & a, const TExtremum & b)
            { return a.octave == b.octave && a.y == b.y && a.x == b.x && a.layer == b.layer; }), extrema.end());
        std::vector<int> counts(size_t(columns) * (int(height / side) + 2), 0);
        for (TExtremum & e : extrema)
            e.rank = counts[part(e)]++;
        std::stable_sort(extrema.begin(), extrema.end(), [](const TExtremum & a, const TExtremum & b) { return a.rank < b.rank; });
        if (extrema.size() > maxCount)
            extrema.resize(maxCount);
    }

    struct TDescribed
    {
        size_t order;
        float x, y, size, direction;
        uint64_t bits[KEYPOINT_WORDS];
    };

    static void DescribeExtrema(TScaleSpace & space, const std::vector<TExtremum> & extrema, std::vector<TDescribed> & found)
    {
        static const TFalloff falloff;
        // By halving and row, as the bands come.
        std::vector<size_t> order(extrema.size());
        std::iota(order.begin(), order.end(), size_t(0));
        std::sort(order.begin(), order.end(), [&](size_t a, size_t b)
        {
            return extrema[a].octave != extrema[b].octave ? extrema[a].octave < extrema[b].octave :
                extrema[a].y != extrema[b].y ? extrema[a].y < extrema[b].y : a < b;
        });
        std::vector<float> directions;
        for (size_t i = 0; i < order.size();)
        {
            const int octave = extrema[order[i]].octave, height = space.Height(octave);
            TBlurs blurs(space, octave, LAYERS + 1, 2 * DESCRIBE_ROWS + 1, false);
            for (; i < order.size() && extrema[order[i]].octave == octave; ++i)
            {
                const TExtremum & e = extrema[order[i]];
                blurs.Need(LAYERS, e.y + DESCRIBE_ROWS);
                const TRows & blurred = blurs.Rows(e.layer);
                Directions(blurred, height, e, falloff, directions);
                for (const float direction : directions)
                {
                    TDescribed d;
                    d.order = order[i];
                    d.x = Place(e.px, octave);
                    d.y = Place(e.py, octave);
                    d.size = e.size * (1 << octave) * 0.5f;
                    d.direction = direction;
                    Describe(blurred, height, e, direction, falloff, d.bits);
                    found.push_back(d);
                }
            }
        }
        std::stable_sort(found.begin(), found.end(), [](const TDescribed & a, const TDescribed & b) { return a.order < b.order; });
    }

    void FindKeypoints(const uint8_t * gray, size_t width, size_t height, ptrdiff_t stride,
        size_t maxCount, TKeypoints & keypoints)
    {
        keypoints.width = width;
        keypoints.height = height;
        keypoints.unit = float(std::max<size_t>(std::max(width, height), 1)) / 65535;

        std::vector<TExtremum> extrema;
        std::vector<TDescribed> found;
        TScaleSpace space(gray, int(width), int(height), stride);
        FindExtrema(space, extrema);
        Spread(extrema, width, height, maxCount);
        DescribeExtrema(space, extrema, found);
        if (found.size() > maxCount)
            found.resize(maxCount);

        const size_t count = found.size();
        keypoints.x.resize(count);
        keypoints.y.resize(count);
        keypoints.size.resize(count);
        keypoints.direction.resize(count);
        std::vector<uint64_t> bits(count * KEYPOINT_WORDS);
        for (size_t i = 0; i < count; ++i)
        {
            const TDescribed & d = found[i];
            auto place = [&](float at, size_t side) { return uint16_t(std::min(std::max(0.0f, at + 0.5f), float(side)) / keypoints.unit + 0.5f); };
            keypoints.x[i] = place(d.x, width);
            keypoints.y[i] = place(d.y, height);
            keypoints.size[i] = uint8_t(std::min(255.0, std::max(0.0, (log2(d.size) + 1) * 16 + 0.5)));
            keypoints.direction[i] = uint8_t(int(d.direction * (256 / (2 * PI)) + 0.5f) & 255);
            memcpy(bits.data() + i * KEYPOINT_WORDS, d.bits, sizeof(d.bits));
        }
        keypoints.SetDescriptions(bits);
    }
    //-------------------------------------------------------------------------
    // A description's 32-bit word w is the low (even w) or high half of its
    // 64-bit word w / 2, as both lie in memory on a little-endian machine.
    void TKeypoints::Description(size_t i, uint64_t * bits) const
    {
        const uint32_t * block = words.data() + (i / KEYPOINT_BLOCK) * KEYPOINT_BLOCK * 2 * KEYPOINT_WORDS;
        const size_t lane = i % KEYPOINT_BLOCK;
        for (size_t k = 0; k < KEYPOINT_WORDS; ++k)
            bits[k] = uint64_t(block[(2 * k) * KEYPOINT_BLOCK + lane]) |
                uint64_t(block[(2 * k + 1) * KEYPOINT_BLOCK + lane]) << 32;
    }

    void TKeypoints::SetDescriptions(const std::vector<uint64_t> & bits)
    {
        const size_t count = bits.size() / KEYPOINT_WORDS;
        const size_t blocks = (count + KEYPOINT_BLOCK - 1) / KEYPOINT_BLOCK;
        words.assign(blocks * KEYPOINT_BLOCK * 2 * KEYPOINT_WORDS, 0);
        for (size_t i = 0; i < count; ++i)
        {
            uint32_t * block = words.data() + (i / KEYPOINT_BLOCK) * KEYPOINT_BLOCK * 2 * KEYPOINT_WORDS;
            const size_t lane = i % KEYPOINT_BLOCK;
            for (size_t k = 0; k < KEYPOINT_WORDS; ++k)
            {
                block[(2 * k) * KEYPOINT_BLOCK + lane] = uint32_t(bits[i * KEYPOINT_WORDS + k]);
                block[(2 * k + 1) * KEYPOINT_BLOCK + lane] = uint32_t(bits[i * KEYPOINT_WORDS + k] >> 32);
            }
        }
    }
    //-------------------------------------------------------------------------
}
