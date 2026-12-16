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
#include <vector>

#include "adExplain.h"
#include "adDataCollector.h"

namespace ad
{
    namespace
    {
        const size_t KERNEL = EXPLAIN_KERNEL, RADIUS = KERNEL / 2, TAPS = KERNEL * KERNEL;
        // The centre tap is not fitted: it is 1 less the others, so that the
        // kernel's sum is 1 and it explains no change of level. That is the
        // colour fit's, which has bounds.
        const size_t CENTRE = TAPS / 2, UNKNOWNS = TAPS - 1;

        inline TUInt8 ToByte(double value)
        {
            const long rounded = lrint(value);
            return TUInt8(rounded < 0 ? 0 : rounded > 255 ? 255 : rounded);
        }

        const float * LinearLight()
        {
            static const std::vector<float> lut = []
            {
                std::vector<float> lut(256);
                for (int i = 0; i < 256; ++i)
                {
                    const double c = i / 255.0;
                    lut[i] = float(c <= 0.04045 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4));
                }
                return lut;
            }();
            return lut.data();
        }

        // One axis of a Lanczos resize: for each output position the first
        // input position it reads and its weights, width of them stored.
        struct TAxis
        {
            size_t width;
            std::vector<size_t> first, count;
            std::vector<float> weights;
        };

        double Lanczos3(double x)
        {
            if (x < -3.0 || x >= 3.0)
                return 0;
            if (x == 0)
                return 1;
            const double a = x * 3.14159265358979323846;
            return sin(a) / a * (sin(a / 3) / (a / 3));
        }

        // The filter widens with the reduction, so that it averages what
        // the output can't hold instead of skipping it.
        void LanczosAxis(size_t in, size_t out, TAxis & axis)
        {
            const double scale = double(in) / out, filterScale = std::max(scale, 1.0), support = 3.0 * filterScale;
            axis.width = size_t(ceil(support)) * 2 + 1;
            axis.first.resize(out);
            axis.count.resize(out);
            axis.weights.assign(out * axis.width, 0.0f);
            std::vector<double> taps(axis.width);
            for (size_t i = 0; i < out; ++i)
            {
                const double centre = (i + 0.5) * scale;
                const size_t low = size_t(std::max(0.0, centre - support + 0.5));
                const size_t high = std::min(in, size_t(centre + support + 0.5));
                double sum = 0;
                for (size_t x = low; x < high; ++x)
                    sum += taps[x - low] = Lanczos3((x - centre + 0.5) / filterScale);
                for (size_t x = low; x < high; ++x)
                    axis.weights[i * axis.width + x - low] = float(sum != 0 ? taps[x - low] / sum : 0);
                axis.first[i] = low;
                axis.count[i] = high - low;
            }
        }

        // src at dst's size by a Lanczos filter, across and then down, on
        // sRGB levels or on light. On levels, the values are whole levels of
        // 0 to 255 after each step, as in a program that resizes bytes.
        void LanczosReduce(const TView & src, TView & dst, bool linearLight)
        {
            const size_t w = src.width, h = src.height, outW = dst.width, outH = dst.height;
            TAxis across, down;
            LanczosAxis(w, outW, across);
            LanczosAxis(h, outH, down);
            float values[256];
            for (int i = 0; i < 256; ++i)
                values[i] = linearLight ? LinearLight()[i] : float(i);

            std::vector<float> middle(outW * h * 3);
            for (size_t y = 0; y < h; ++y)
            {
                const TUInt8 * in = src.data + y * src.stride;
                float * out = &middle[y * outW * 3];
                for (size_t x = 0; x < outW; ++x)
                {
                    const float * weights = &across.weights[x * across.width];
                    const TUInt8 * p = in + across.first[x] * 3;
                    float b = 0, g = 0, r = 0;
                    for (size_t k = 0; k < across.count[x]; ++k, p += 3)
                    {
                        b += weights[k] * values[p[0]];
                        g += weights[k] * values[p[1]];
                        r += weights[k] * values[p[2]];
                    }
                    out[x * 3] = b;
                    out[x * 3 + 1] = g;
                    out[x * 3 + 2] = r;
                }
                if (!linearLight)
                {
                    for (size_t x = 0; x < outW * 3; ++x)
                        out[x] = ToByte(out[x]);
                }
            }

            std::vector<float> row(outW * 3);
            for (size_t y = 0; y < outH; ++y)
            {
                std::fill(row.begin(), row.end(), 0.0f);
                const float * weights = &down.weights[y * down.width];
                for (size_t k = 0; k < down.count[y]; ++k)
                {
                    const float weight = weights[k];
                    const float * in = &middle[(down.first[y] + k) * outW * 3];
                    for (size_t x = 0; x < outW * 3; ++x)
                        row[x] += weight * in[x];
                }
                TUInt8 * q = dst.data + y * dst.stride;
                for (size_t x = 0; x < outW * 3; ++x)
                {
                    if (linearLight)
                    {
                        const double c = std::min(1.0, std::max(0.0, double(row[x])));
                        q[x] = ToByte(255 * (c <= 0.0031308 ? c * 12.92 : 1.055 * pow(c, 1 / 2.4) - 0.055));
                    }
                    else
                        q[x] = ToByte(row[x]);
                }
            }
        }

        // The position in a side of in pixels that output position i of out
        // reads, and the pixel after it with its weight.
        struct TPosition
        {
            size_t first, second;
            double weight;
        };

        TPosition Position(size_t i, size_t in, size_t out)
        {
            const double at = std::min(double(in - 1), std::max(0.0, (i + 0.5) * in / out - 0.5));
            TPosition position;
            position.first = size_t(at);
            position.second = std::min(in - 1, position.first + 1);
            position.weight = at - position.first;
            return position;
        }

        // Samples drawn the same way for the same picture size, so that a
        // pair always gets the same fit.
        struct TRandom
        {
            TUInt64 state;
            TUInt64 Next()
            {
                state += 0x9E3779B97F4A7C15ull;
                TUInt64 z = state;
                z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
                z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
                return z ^ (z >> 31);
            }
        };

        // A plane with RADIUS more pixels on every side, each a copy of the
        // nearest pixel of the edge.
        struct TPadded
        {
            size_t stride;
            std::vector<float> data;
            const float * Row(size_t y) const { return &data[y * stride]; }
        };

        void Pad(const std::vector<float> & plane, size_t w, size_t h, TPadded & padded)
        {
            padded.stride = w + 2 * RADIUS;
            padded.data.resize(padded.stride * (h + 2 * RADIUS));
            for (size_t y = 0; y < h + 2 * RADIUS; ++y)
            {
                const float * in = &plane[std::min(h - 1, y < RADIUS ? 0 : y - RADIUS) * w];
                float * out = &padded.data[y * padded.stride];
                for (size_t x = 0; x < RADIUS; ++x)
                {
                    out[x] = in[0];
                    out[RADIUS + w + x] = in[w - 1];
                }
                std::copy(in, in + w, out + RADIUS);
            }
        }

        // Luma and the two chroma planes, in levels; count of them.
        void ToYcc(const TView & bgr, std::vector<float> * planes, size_t count)
        {
            const size_t w = bgr.width, h = bgr.height;
            for (size_t c = 0; c < count; ++c)
                planes[c].resize(w * h);
            for (size_t y = 0; y < h; ++y)
            {
                const TUInt8 * p = bgr.data + y * bgr.stride;
                for (size_t x = 0; x < w; ++x, p += 3)
                {
                    const float b = p[0], g = p[1], r = p[2];
                    planes[0][y * w + x] = 0.299f * r + 0.587f * g + 0.114f * b;
                    if (count > 1)
                    {
                        planes[1][y * w + x] = -0.168736f * r - 0.331264f * g + 0.5f * b;
                        planes[2][y * w + x] = 0.5f * r - 0.418688f * g - 0.081312f * b;
                    }
                }
            }
        }

        // Solves m * x = b for a symmetric positive definite m of n rows,
        // both changed in place; x is left in b.
        void Solve(std::vector<double> & m, std::vector<double> & b, size_t n)
        {
            for (size_t j = 0; j < n; ++j)
            {
                double diagonal = m[j * n + j];
                for (size_t k = 0; k < j; ++k)
                    diagonal -= m[j * n + k] * m[j * n + k];
                diagonal = sqrt(std::max(diagonal, 1e-12));
                m[j * n + j] = diagonal;
                for (size_t i = j + 1; i < n; ++i)
                {
                    double value = m[i * n + j];
                    for (size_t k = 0; k < j; ++k)
                        value -= m[i * n + k] * m[j * n + k];
                    m[i * n + j] = value / diagonal;
                }
            }
            for (size_t i = 0; i < n; ++i)
            {
                double value = b[i];
                for (size_t k = 0; k < i; ++k)
                    value -= m[i * n + k] * b[k];
                b[i] = value / m[i * n + i];
            }
            for (size_t i = n; i-- > 0;)
            {
                double value = b[i];
                for (size_t k = i + 1; k < n; ++k)
                    value -= m[k * n + i] * b[k];
                b[i] = value / m[i * n + i];
            }
        }

        // The kernel that takes the padded plane nearest dst, and its error
        // on the sample, in levels. Fitted twice: the second time without the
        // EXPLAIN_TRIM share of the sample it fits worst, so that a part of
        // the picture that was changed does not bend the filter of the rest.
        double FitKernel(const TPadded & src, const std::vector<float> & dst, size_t w, size_t h, TRandom & random,
            float * kernel)
        {
            const size_t pixels = w * h, n = std::min(EXPLAIN_SAMPLES, pixels);
            std::vector<float> rows(n * UNKNOWNS), target(n);
            for (size_t i = 0; i < n; ++i)
            {
                const size_t index = n < pixels ? size_t(random.Next() % pixels) : i;
                const size_t y = index / w, x = index % w;
                const float centre = src.Row(y + RADIUS)[x + RADIUS];
                float * row = &rows[i * UNKNOWNS];
                for (size_t dy = 0, k = 0; dy < KERNEL; ++dy)
                {
                    const float * p = src.Row(y + dy) + x;
                    for (size_t dx = 0; dx < KERNEL; ++dx)
                    {
                        if (dy * KERNEL + dx != CENTRE)
                            row[k++] = p[dx] - centre;
                    }
                }
                target[i] = dst[index] - centre;
            }

            // The upper half of rows' * rows, and rows' * target.
            std::vector<double> gram(UNKNOWNS * UNKNOWNS, 0.0), moment(UNKNOWNS, 0.0);
            const auto add = [&](size_t i, double sign)
            {
                double row[UNKNOWNS];
                for (size_t a = 0; a < UNKNOWNS; ++a)
                    row[a] = rows[i * UNKNOWNS + a];
                for (size_t a = 0; a < UNKNOWNS; ++a)
                {
                    const double value = sign * row[a];
                    moment[a] += value * target[i];
                    double * out = &gram[a * UNKNOWNS];
                    for (size_t b = a; b < UNKNOWNS; ++b)
                        out[b] += value * row[b];
                }
            };
            std::vector<double> weights, matrix;
            const auto solve = [&]
            {
                matrix.resize(UNKNOWNS * UNKNOWNS);
                double trace = 0;
                for (size_t a = 0; a < UNKNOWNS; ++a)
                {
                    trace += gram[a * UNKNOWNS + a];
                    for (size_t b = a; b < UNKNOWNS; ++b)
                        matrix[a * UNKNOWNS + b] = matrix[b * UNKNOWNS + a] = gram[a * UNKNOWNS + b];
                }
                // Keeps the fit defined where the plane is flat.
                const double ridge = EXPLAIN_RIDGE * trace / UNKNOWNS + 1e-6;
                for (size_t a = 0; a < UNKNOWNS; ++a)
                    matrix[a * UNKNOWNS + a] += ridge;
                weights = moment;
                Solve(matrix, weights, UNKNOWNS);
            };
            const auto residual = [&](size_t i)
            {
                double value = -target[i];
                for (size_t a = 0; a < UNKNOWNS; ++a)
                    value += rows[i * UNKNOWNS + a] * weights[a];
                return value;
            };

            for (size_t i = 0; i < n; ++i)
                add(i, 1);
            solve();

            std::vector<float> errors(n);
            for (size_t i = 0; i < n; ++i)
                errors[i] = float(fabs(residual(i)));
            std::vector<float> sorted(errors);
            std::sort(sorted.begin(), sorted.end());
            const double at = (n - 1) * (1.0 - EXPLAIN_TRIM);
            const size_t below = size_t(at);
            const double limit = sorted[below] + (at - below) * (sorted[std::min(n - 1, below + 1)] - sorted[below]);
            for (size_t i = 0; i < n; ++i)
            {
                if (errors[i] > limit)
                    add(i, -1);
            }
            solve();

            double sum = 0, total = 0;
            size_t kept = 0;
            for (size_t i = 0; i < n; ++i)
            {
                if (errors[i] <= limit)
                {
                    sum += Simd::Square(residual(i));
                    ++kept;
                }
            }
            for (size_t a = 0; a < UNKNOWNS; ++a)
                total += weights[a];
            for (size_t t = 0, k = 0; t < TAPS; ++t)
                kernel[t] = float(t == CENTRE ? 1 - total : weights[k++]);
            return kept ? sqrt(sum / kept) : 0;
        }

        void Correlate(const TPadded & src, const float * kernel, size_t w, size_t h, std::vector<float> & out)
        {
            out.assign(w * h, 0.0f);
            for (size_t y = 0; y < h; ++y)
            {
                float * q = &out[y * w];
                for (size_t dy = 0; dy < KERNEL; ++dy)
                {
                    const float * p = src.Row(y + dy);
                    for (size_t dx = 0; dx < KERNEL; ++dx)
                    {
                        const float weight = kernel[dy * KERNEL + dx];
                        for (size_t x = 0; x < w; ++x)
                            q[x] += weight * p[x + dx];
                    }
                }
            }
        }
    }
    //-------------------------------------------------------------------------
    void Reduce(const TView & src, TView & dst, TReduceFilter filter)
    {
        const size_t w = src.width, h = src.height;
        switch (filter)
        {
        case REDUCE_AREA:
            AreaResize(src, dst);
            break;
        case REDUCE_LANCZOS:
        case REDUCE_LINEAR_LIGHT:
            LanczosReduce(src, dst, filter == REDUCE_LINEAR_LIGHT);
            break;
        case REDUCE_NEAREST:
        case REDUCE_NEAREST_CORNER:
            for (size_t y = 0; y < dst.height; ++y)
            {
                const double at = filter == REDUCE_NEAREST ? 0.5 : 0.0;
                const TUInt8 * in = src.data + std::min(h - 1, size_t((y + at) * h / dst.height)) * src.stride;
                TUInt8 * q = dst.data + y * dst.stride;
                for (size_t x = 0; x < dst.width; ++x, q += 3)
                {
                    const TUInt8 * p = in + std::min(w - 1, size_t((x + at) * w / dst.width)) * 3;
                    q[0] = p[0];
                    q[1] = p[1];
                    q[2] = p[2];
                }
            }
            break;
        default:
            for (size_t y = 0; y < dst.height; ++y)
            {
                const TPosition down = Position(y, h, dst.height);
                const TUInt8 * in0 = src.data + down.first * src.stride, * in1 = src.data + down.second * src.stride;
                TUInt8 * q = dst.data + y * dst.stride;
                for (size_t x = 0; x < dst.width; ++x, q += 3)
                {
                    const TPosition across = Position(x, w, dst.width);
                    for (size_t c = 0; c < 3; ++c)
                    {
                        const double top = in0[across.first * 3 + c] + across.weight * (in0[across.second * 3 + c] - in0[across.first * 3 + c]);
                        const double bottom = in1[across.first * 3 + c] + across.weight * (in1[across.second * 3 + c] - in1[across.first * 3 + c]);
                        q[c] = ToByte(top + down.weight * (bottom - top));
                    }
                }
            }
            break;
        }
    }

    bool FitColour(const TView & src, const TView & dst, TColourFit & fit)
    {
        // Fitted on the means of blocks: what the pictures show at large,
        // not their detail, which the kernels are for.
        const size_t BLOCK = 16;
        const size_t across = src.width / BLOCK, down = src.height / BLOCK;
        if (across < 2 || down < 2)
            return false;

        // The normal equations of dst = m * (src, 1), one right side for
        // each output channel.
        double left[4][4] = {}, right[4][3] = {};
        for (size_t by = 0; by < down; ++by)
        {
            for (size_t bx = 0; bx < across; ++bx)
            {
                double from[4] = { 0, 0, 0, 1 }, to[3] = { 0, 0, 0 };
                for (size_t y = 0; y < BLOCK; ++y)
                {
                    const TUInt8 * p = src.data + (by * BLOCK + y) * src.stride + bx * BLOCK * 3;
                    const TUInt8 * q = dst.data + (by * BLOCK + y) * dst.stride + bx * BLOCK * 3;
                    for (size_t x = 0; x < BLOCK * 3; ++x)
                    {
                        from[x % 3] += p[x];
                        to[x % 3] += q[x];
                    }
                }
                for (size_t c = 0; c < 3; ++c)
                {
                    from[c] /= BLOCK * BLOCK;
                    to[c] /= BLOCK * BLOCK;
                }
                for (size_t i = 0; i < 4; ++i)
                {
                    for (size_t j = 0; j < 4; ++j)
                        left[i][j] += from[i] * from[j];
                    for (size_t c = 0; c < 3; ++c)
                        right[i][c] += from[i] * to[c];
                }
            }
        }

        for (size_t i = 0; i < 4; ++i)
        {
            size_t pivot = i;
            for (size_t k = i + 1; k < 4; ++k)
            {
                if (fabs(left[k][i]) > fabs(left[pivot][i]))
                    pivot = k;
            }
            // A picture of one colour, or of shades of one: no colour
            // change can be told from another on it.
            if (fabs(left[pivot][i]) < 1e-6)
                return false;
            std::swap_ranges(left[i], left[i] + 4, left[pivot]);
            std::swap_ranges(right[i], right[i] + 3, right[pivot]);
            for (size_t k = 0; k < 4; ++k)
            {
                if (k == i)
                    continue;
                const double factor = left[k][i] / left[i][i];
                for (size_t j = 0; j < 4; ++j)
                    left[k][j] -= factor * left[i][j];
                for (size_t c = 0; c < 3; ++c)
                    right[k][c] -= factor * right[i][c];
            }
        }
        for (size_t c = 0; c < 3; ++c)
        {
            for (size_t i = 0; i < 4; ++i)
                fit.m[c][i] = right[i][c] / left[i][i];
        }

        for (size_t c = 0; c < 3; ++c)
        {
            for (size_t i = 0; i < 3; ++i)
            {
                if (i == c ? fit.m[c][i] < EXPLAIN_COLOUR_GAIN_MIN || fit.m[c][i] > EXPLAIN_COLOUR_GAIN_MAX :
                    fabs(fit.m[c][i]) > EXPLAIN_COLOUR_MIX_MAX)
                    return false;
            }
            if (fabs(fit.m[c][3]) > EXPLAIN_COLOUR_OFFSET_MAX)
                return false;
        }
        return true;
    }

    void ApplyColour(const TView & src, const TColourFit & fit, TView & dst)
    {
        dst.Recreate(src.width, src.height, TView::Bgr24);
        for (size_t y = 0; y < src.height; ++y)
        {
            const TUInt8 * p = src.data + y * src.stride;
            TUInt8 * q = dst.data + y * dst.stride;
            for (size_t x = 0; x < src.width; ++x, p += 3, q += 3)
            {
                for (size_t c = 0; c < 3; ++c)
                    q[c] = ToByte(fit.m[c][0] * p[0] + fit.m[c][1] * p[1] + fit.m[c][2] * p[2] + fit.m[c][3]);
            }
        }
    }

    double FitFilters(const TView & src, const TView & dst, TView * pFiltered)
    {
        const size_t w = dst.width, h = dst.height, planes = pFiltered ? 3 : 1;
        const bool rim = src.width == w + 2 * RADIUS && src.height == h + 2 * RADIUS;
        std::vector<float> from[3], to[3], filtered[3];
        ToYcc(src, from, planes);
        ToYcc(dst, to, planes);
        TRandom random = { TUInt64(w * 31 + h) };
        double error = 0;
        for (size_t c = 0; c < planes; ++c)
        {
            TPadded padded;
            if (rim)
            {
                padded.stride = src.width;
                padded.data.swap(from[c]);
            }
            else
                Pad(from[c], w, h, padded);
            float kernel[TAPS];
            const double planeError = FitKernel(padded, to[c], w, h, random, kernel);
            if (c == 0)
                error = planeError;
            if (pFiltered)
                Correlate(padded, kernel, w, h, filtered[c]);
        }
        if (pFiltered)
        {
            pFiltered->Recreate(w, h, TView::Bgr24);
            for (size_t y = 0; y < h; ++y)
            {
                TUInt8 * q = pFiltered->data + y * pFiltered->stride;
                const float * luma = &filtered[0][y * w], * cb = &filtered[1][y * w], * cr = &filtered[2][y * w];
                for (size_t x = 0; x < w; ++x, q += 3)
                {
                    q[0] = ToByte(luma[x] + 1.772 * cb[x]);
                    q[1] = ToByte(luma[x] - 0.344136 * cb[x] - 0.714136 * cr[x]);
                    q[2] = ToByte(luma[x] + 1.402 * cr[x]);
                }
            }
        }
        return error;
    }
    //-------------------------------------------------------------------------
}
