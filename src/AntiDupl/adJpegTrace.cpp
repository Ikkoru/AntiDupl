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
* OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
* THE SOFTWARE.
*/
#include <algorithm>
#include <cmath>
#include <vector>

#include "adJpegTrace.h"

namespace ad
{
	namespace
	{
		const size_t CROP = 1536;      // central crop's side: enough blocks, bounded time
		const int STEP_MAX = 120;      // the largest step tried
		const size_t COUNT_MIN = 30;   // coefficients a step needs to be judged
		const double CLUSTER = 0.6;    // mean cos(2 pi d / step) that counts as clustered
		const size_t POSITIONS_MIN = 3; // positions with a step for a trace
		const double BIN = 1.0 / 32;   // |coefficient| bins: a step's half is a bin edge
		const double EARLIER = 1.2;    // steps this much coarser than a JPEG's own: an earlier save

		// The low-frequency AC positions (row, column), in zigzag order: the
		// ones JPEG quantises coarsely enough to leave a trace and that still
		// hold enough non-zero coefficients.
		const int POSITIONS[][2] = { {0, 1}, {1, 0}, {2, 0}, {1, 1}, {0, 2}, {0, 3}, {1, 2},
			{2, 1}, {3, 0}, {4, 0}, {3, 1}, {2, 2}, {1, 3}, {0, 4} };
		const size_t POSITION_COUNT = sizeof(POSITIONS) / sizeof(POSITIONS[0]);

		// The IJG standard luminance table, in natural order.
		const int STD_LUMA[64] =
		{
			16, 11, 10, 16, 24, 40, 51, 61,
			12, 12, 14, 19, 26, 58, 60, 55,
			14, 13, 16, 24, 40, 57, 69, 56,
			14, 17, 22, 29, 51, 87, 80, 62,
			18, 22, 37, 56, 68, 109, 103, 77,
			24, 35, 55, 64, 81, 104, 113, 92,
			49, 64, 78, 87, 103, 121, 120, 101,
			72, 92, 95, 98, 112, 100, 103, 99
		};

		// The block grid's offset along one axis: the residue (0-7) of the
		// pixel whose jump from the previous one is largest on average.
		size_t GridOffset(const unsigned char * p, size_t w, size_t h, size_t stride, bool horizontal)
		{
			double sum[8] = { 0 };
			size_t count[8] = { 0 };
			for (size_t y = horizontal ? 0 : 1; y < h; ++y)
			{
				for (size_t x = horizontal ? 1 : 0; x < w; ++x)
				{
					int a = p[y * stride + x];
					int b = horizontal ? p[y * stride + x - 1] : p[(y - 1) * stride + x];
					size_t c = (horizontal ? x : y) % 8;
					sum[c] += std::abs(a - b);
					count[c]++;
				}
			}
			size_t best = 0;
			for (size_t c = 1; c < 8; ++c)
				if (count[c] && count[best] && sum[c] / count[c] > sum[best] / count[best])
					best = c;
			return best;
		}

		double Median(std::vector<double> values)
		{
			std::sort(values.begin(), values.end());
			size_t m = values.size() / 2;
			return values.size() % 2 ? values[m] : (values[m - 1] + values[m]) / 2;
		}

		double IjgQualityOfScale(double scale)
		{
			double q = scale > 100 ? 5000 / scale : (200 - scale) / 2;
			return q < 1 ? 1 : (q > 100 ? 100 : q);
		}
	}

	int GetJpegTrace(const unsigned char * gray, size_t width, size_t height, size_t stride, const int * ownTable)
	{
		if (gray == NULL || width < 64 || height < 64)
			return 0;
		const size_t w = std::min(width, CROP), h = std::min(height, CROP);
		const unsigned char * p = gray + (height - h) / 2 * stride + (width - w) / 2;
		const size_t ox = GridOffset(p, w, h, stride, true), oy = GridOffset(p, w, h, stride, false);
		const size_t nx = (w - ox) / 8, ny = (h - oy) / 8;

		// The orthonormal DCT's basis for each position, as scipy's
		// dctn(norm="ortho") computes it.
		const double PI = 3.14159265358979323846;
		double basis[POSITION_COUNT][64];
		for (size_t k = 0; k < POSITION_COUNT; ++k)
		{
			int r = POSITIONS[k][0], c = POSITIONS[k][1];
			double ar = r ? 0.5 : std::sqrt(0.125), ac = c ? 0.5 : std::sqrt(0.125);
			for (int i = 0; i < 8; ++i)
				for (int j = 0; j < 8; ++j)
					basis[k][i * 8 + j] = ar * ac * std::cos((2 * i + 1) * r * PI / 16) * std::cos((2 * j + 1) * c * PI / 16);
		}

		// Each position's |coefficient| over the blocks, binned: per bin the
		// count and the sum, so the step test below takes a bin's mean.
		std::vector<std::vector<double> > sums(POSITION_COUNT), counts(POSITION_COUNT);
		double block[64];
		for (size_t by = 0; by < ny; ++by)
		{
			for (size_t bx = 0; bx < nx; ++bx)
			{
				const unsigned char * b = p + (oy + by * 8) * stride + ox + bx * 8;
				int lo = 255, hi = 0;
				for (int i = 0; i < 8; ++i)
					for (int j = 0; j < 8; ++j)
					{
						int v = b[i * stride + j];
						lo = std::min(lo, v);
						hi = std::max(hi, v);
						block[i * 8 + j] = v;
					}
				// A clipped pixel (pure white or black) breaks the relation
				// of the coefficients to the steps.
				if (lo <= 2 || hi >= 253)
					continue;
				for (size_t k = 0; k < POSITION_COUNT; ++k)
				{
					double d = 0;
					for (int i = 0; i < 64; ++i)
						d += block[i] * basis[k][i];
					d = std::fabs(d);
					size_t bin = (size_t)(d / BIN);
					if (bin >= sums[k].size())
					{
						sums[k].resize(bin + 1, 0.0);
						counts[k].resize(bin + 1, 0.0);
					}
					sums[k][bin] += d;
					counts[k][bin] += 1;
				}
			}
		}

		std::vector<double> scales, ratios;
		for (size_t k = 0; k < POSITION_COUNT; ++k)
		{
			const std::vector<double> & sum = sums[k], & count = counts[k];
			int best = 0;
			for (int step = 2; step <= STEP_MAX; ++step)
			{
				// The coefficients at least half a step from zero: rounded to
				// a multiple of the step, they would be multiples of it.
				size_t from = (size_t)(step / 2.0 / BIN);
				double n = 0, c = 0;
				for (size_t bin = from; bin < count.size(); ++bin)
				{
					if (count[bin] == 0)
						continue;
					n += count[bin];
					c += count[bin] * std::cos(2 * PI * (sum[bin] / count[bin]) / step);
				}
				if (n < COUNT_MIN)
					break;
				if (c / n >= CLUSTER)
					best = step;
			}
			if (best)
			{
				int position = POSITIONS[k][0] * 8 + POSITIONS[k][1];
				scales.push_back(100.0 * best / STD_LUMA[position]);
				if (ownTable && ownTable[position] > 0)
					ratios.push_back((double)best / ownTable[position]);
			}
		}
		if (scales.size() < POSITIONS_MIN)
			return 0;
		if (ownTable && (ratios.size() < POSITIONS_MIN || Median(ratios) < EARLIER))
			return 0;
		return (int)std::floor(IjgQualityOfScale(Median(scales)) + 0.5);
	}
}
