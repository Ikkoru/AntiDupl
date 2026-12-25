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

#include "adLossyTrace.h"

// The trees were trained on statistics computed in single precision, each
// product rounded before the sum. On a grey image both chroma planes are
// nothing but that rounding, and the trees split on it: a fused
// multiply-add here would give them planes they never saw.
#pragma fp_contract(off)

namespace ad
{
	namespace
	{
		struct TLossyTraceNode
		{
			double threshold;
			double value;
			short feature;
			unsigned short left, right;
		};

#include "adLossyTraceModel.inl"
#include "adUpscaleTraceModel.inl"

		// One detector's trees: `models` models of `trees` each.
		struct TTraceModel
		{
			int models, trees;
			const double * baseline;
			const TLossyTraceNode * nodes;
			const int * treeStart;
		};

		const TTraceModel LOSSY_TRACE = { LOSSY_TRACE_MODELS, LOSSY_TRACE_TREES,
			LOSSY_TRACE_BASELINE, LOSSY_TRACE_NODES, LOSSY_TRACE_TREE_START };
		const TTraceModel UPSCALE_TRACE = { UPSCALE_TRACE_MODELS, UPSCALE_TRACE_TREES,
			UPSCALE_TRACE_BASELINE, UPSCALE_TRACE_NODES, UPSCALE_TRACE_TREE_START };

		const size_t PATCH = TRACE_PATCH; // the patch's side
		const size_t PERIOD = 16;       // the block grids looked for repeat within it
		const size_t CELL = 16;         // a patch is flat or not by cells of this side
		const double CELL_DEVIATION_MIN = 4; // luma deviation of a cell that holds something
		const double BUSY_SHARE_MIN = 0.1;   // share of such cells a patch needs
		const size_t PATCHES_MAX = TRACE_PATCHES_MAX; // patches read of one image
		const size_t FEATURES = 68;
		const size_t BANDS = 11;        // radial bands of the spectrum, 0.05 cycles a pixel each
		const double PI = 3.14159265358979323846;

		const float LUMA[3] = { 0.299f, 0.587f, 0.114f };
		const float CHROMA_BLUE[3] = { -0.168736f, -0.331264f, 0.5f };
		const float CHROMA_RED[3] = { 0.5f, -0.418688f, -0.081312f };

		struct TComplex
		{
			double re, im;
		};

		// What depends on the patch size only.
		struct TTables
		{
			std::vector<TComplex> twiddle;   // exp(-2 pi i k / PATCH)
			std::vector<float> window;       // the Hann window
			std::vector<unsigned char> band; // per bin of the unshifted spectrum
			std::vector<unsigned char> high, horizontal, vertical;
			std::vector<double> periodCos, periodSin; // of 2 pi k / PERIOD
			std::vector<double> profileCos, profileSin; // of 2 pi k / (PATCH - 2)

			TTables()
			{
				twiddle.resize(PATCH);
				for (size_t k = 0; k < PATCH; ++k)
				{
					twiddle[k].re = cos(2 * PI * k / PATCH);
					twiddle[k].im = -sin(2 * PI * k / PATCH);
				}
				window.resize(PATCH);
				for (size_t k = 0; k < PATCH; ++k)
					window[k] = float(0.5 + 0.5 * cos(PI * (2.0 * k + 1 - PATCH) / (PATCH - 1)));
				// A bin's frequency along one axis, in cycles a pixel.
				std::vector<double> frequency(PATCH);
				const double unit = 1.0 / PATCH;
				for (size_t k = 0; k < PATCH; ++k)
					frequency[k] = (k < PATCH / 2 ? double(k) : double(k) - double(PATCH)) * unit;
				band.resize(PATCH * PATCH);
				high.resize(PATCH * PATCH);
				horizontal.resize(PATCH * PATCH);
				vertical.resize(PATCH * PATCH);
				for (size_t y = 0; y < PATCH; ++y)
				{
					for (size_t x = 0; x < PATCH; ++x)
					{
						const double radius = hypot(frequency[x], frequency[y]);
						const double angle = fabs(atan2(frequency[y], frequency[x]));
						const size_t i = y * PATCH + x;
						band[i] = (unsigned char)std::min<long long>((long long)(radius / 0.05), BANDS - 1);
						high[i] = radius >= 0.25;
						horizontal[i] = high[i] && (angle < PI / 8 || angle > 7 * PI / 8);
						vertical[i] = high[i] && fabs(angle - PI / 2) < PI / 8;
					}
				}
				Circle(PERIOD, periodCos, periodSin);
				Circle(PATCH - 2, profileCos, profileSin);
			}

			static void Circle(size_t n, std::vector<double> & c, std::vector<double> & s)
			{
				c.resize(n);
				s.resize(n);
				for (size_t k = 0; k < n; ++k)
				{
					c[k] = cos(2 * PI * k / n);
					s[k] = sin(2 * PI * k / n);
				}
			}
		};

		const TTables & Tables()
		{
			static const TTables tables;
			return tables;
		}

		// The buffers one image's patches are read through.
		struct TWork
		{
			std::vector<float> plane[3];
			std::vector<TComplex> rows, spectrum;

			TWork()
				: rows(PATCH * PATCH)
				, spectrum(PATCH * PATCH)
			{
				for (size_t c = 0; c < 3; ++c)
					plane[c].resize(PATCH * PATCH);
			}
		};

		inline float Weighted(const unsigned char * pixel, bool blueFirst, const float * weight)
		{
			const float r = pixel[blueFirst ? 2 : 0], g = pixel[1], b = pixel[blueFirst ? 0 : 2];
			return (r * weight[0] + g * weight[1]) + b * weight[2];
		}

		// The magnitudes |sum x[k] exp(-2 pi i q k / n)| for q from `from`
		// up to `to`, of n real values.
		void Magnitudes(const double * x, size_t n, size_t from, size_t to,
			const std::vector<double> & c, const std::vector<double> & s, double * out)
		{
			for (size_t q = from; q < to; ++q)
			{
				double re = 0, im = 0;
				for (size_t k = 0, phase = 0; k < n; ++k, phase = (phase + q) % n)
				{
					re += x[k] * c[phase];
					im -= x[k] * s[phase];
				}
				out[q - from] = sqrt(re * re + im * im);
			}
		}

		// The transform of n values `stride` apart, n being PATCH or a
		// power of two under it: halves down to 7, which is done directly.
		void Transform(const TComplex * in, size_t stride, TComplex * out, size_t n, const TTables & tables)
		{
			if (n % 2)
			{
				const size_t step = PATCH / n;
				for (size_t q = 0; q < n; ++q)
				{
					double re = 0, im = 0;
					for (size_t k = 0, phase = 0; k < n; ++k, phase = (phase + q) % n)
					{
						const TComplex & w = tables.twiddle[phase * step];
						const TComplex & v = in[k * stride];
						re += v.re * w.re - v.im * w.im;
						im += v.re * w.im + v.im * w.re;
					}
					out[q].re = re;
					out[q].im = im;
				}
				return;
			}
			const size_t half = n / 2, step = PATCH / n;
			Transform(in, stride * 2, out, half, tables);
			Transform(in + stride, stride * 2, out + half, half, tables);
			for (size_t k = 0; k < half; ++k)
			{
				const TComplex & w = tables.twiddle[k * step];
				const TComplex a = out[k], b = out[k + half];
				const double re = b.re * w.re - b.im * w.im, im = b.re * w.im + b.im * w.re;
				out[k].re = a.re + re;
				out[k].im = a.im + im;
				out[k + half].re = a.re - re;
				out[k + half].im = a.im - im;
			}
		}

		// One plane's 16 statistics: the block grid's 8 magnitudes, the 5
		// shares of small steps, and the logarithms of the mean step, of
		// second differences against first, and of the steps' kurtosis.
		void PlaneStatistics(const float * p, float * out)
		{
			const size_t n = PATCH, m = PATCH - 1;
			double across[PATCH - 1] = { 0 }, down[PATCH - 1] = { 0 };
			size_t share[5] = { 0 };
			double signedSum = 0;
			// A step counts by its rounded size, a half going to the even
			// neighbour: 0, 1, 2, 3 to 4, 5 to 8.
#define AD_LOSSY_COUNT(d) \
			if (d <= 0.5f) share[0]++; \
			else if (d < 1.5f) share[1]++; \
			else if (d <= 2.5f) share[2]++; \
			else if (d <= 4.5f) share[3]++; \
			else if (d <= 8.5f) share[4]++;
			for (size_t y = 0; y < n; ++y)
			{
				const float * row = p + y * n;
				for (size_t x = 0; x < m; ++x)
				{
					const float step = row[x + 1] - row[x];
					const float d = fabsf(step);
					across[x] += d;
					signedSum += step;
					AD_LOSSY_COUNT(d)
				}
			}
			for (size_t y = 0; y < m; ++y)
			{
				const float * row = p + y * n;
				double sum = 0;
				for (size_t x = 0; x < n; ++x)
				{
					const float d = fabsf(row[x + n] - row[x]);
					sum += d;
					AD_LOSSY_COUNT(d)
				}
				down[y] = sum;
			}
#undef AD_LOSSY_COUNT

			const TTables & tables = Tables();
			double grid[PERIOD / 2] = { 0 };
			double first = 0;
			for (int axis = 0; axis < 2; ++axis)
			{
				const double * profile = axis ? down : across;
				const size_t periods = m / PERIOD;
				double folded[PERIOD] = { 0 }, total = 0;
				for (size_t k = 0; k < periods * PERIOD; ++k)
					folded[k % PERIOD] += profile[k] / n;
				for (size_t k = 0; k < PERIOD; ++k)
					folded[k] /= periods;
				for (size_t k = 0; k < m; ++k)
					total += profile[k];
				first += total / (double(n) * m);
				double magnitude[PERIOD / 2 + 1];
				Magnitudes(folded, PERIOD, 0, PERIOD / 2 + 1, tables.periodCos, tables.periodSin, magnitude);
				for (size_t q = 1; q <= PERIOD / 2; ++q)
					grid[q - 1] += magnitude[q] / (magnitude[0] + 1e-6);
			}
			for (size_t q = 0; q < PERIOD / 2; ++q)
				out[q] = float(grid[q] / 2);
			const double steps = 2.0 * n * m;
			for (size_t k = 0; k < 5; ++k)
				out[8 + k] = float(share[k] / steps);

			double second = 0;
			{
				double sum = 0;
				for (size_t y = 0; y < n; ++y)
				{
					const float * row = p + y * n;
					for (size_t x = 0; x + 2 < n; ++x)
						sum += fabsf((row[x + 2] - row[x + 1]) - (row[x + 1] - row[x]));
				}
				second += sum / (double(n) * (n - 2));
				sum = 0;
				for (size_t y = 0; y + 2 < n; ++y)
				{
					const float * row = p + y * n;
					for (size_t x = 0; x < n; ++x)
						sum += fabsf((row[x + 2 * n] - row[x + n]) - (row[x + n] - row[x]));
				}
				second += sum / (double(n) * (n - 2));
			}
			const float mean = float(signedSum / (double(n) * m));
			double square = 0, fourth = 0;
			for (size_t y = 0; y < n; ++y)
			{
				const float * row = p + y * n;
				for (size_t x = 0; x < m; ++x)
				{
					const float off = (row[x + 1] - row[x]) - mean;
					const double q = double(off) * off;
					square += q;
					fourth += q * q;
				}
			}
			square /= double(n) * m;
			fourth /= double(n) * m;
			const double kurtosis = fourth / (square * square + 1e-6);
			out[13] = float(log(first + 1e-3));
			out[14] = float(log((second + 1e-3) / (first + 1e-3)));
			out[15] = float(log(kurtosis + 1e-3));
		}

		// The luma's own 20 statistics: the windowed residual's power by
		// radial band (11), the share of the high bands' power near the
		// horizontal and the vertical axis, the total power; per axis the
		// strongest period of the second difference against the median one
		// and where it sits (resampling); the shares of columns and of rows
		// equal to their neighbour (an enlargement by whole pixels).
		void LumaStatistics(const float * p, TWork & work, float * out)
		{
			const TTables & tables = Tables();
			const size_t n = PATCH;
			double sum = 0;
			for (size_t i = 0; i < n * n; ++i)
				sum += p[i];
			const float mean = float(sum / (double(n) * n));
			TComplex * rows = work.rows.data();
			TComplex * spectrum = work.spectrum.data();
			for (size_t y = 0; y < n; ++y)
			{
				for (size_t x = 0; x < n; ++x)
				{
					spectrum[y * n + x].re = (p[y * n + x] - mean) * (tables.window[y] * tables.window[x]);
					spectrum[y * n + x].im = 0;
				}
			}
			for (size_t y = 0; y < n; ++y)
				Transform(spectrum + y * n, 1, rows + y * n, n, tables);
			std::vector<TComplex> column(n);
			double band[BANDS] = { 0 }, total = 0, high = 0, horizontal = 0, vertical = 0;
			for (size_t x = 0; x < n; ++x)
			{
				Transform(rows + x, n, column.data(), n, tables);
				for (size_t y = 0; y < n; ++y)
				{
					const double power = column[y].re * column[y].re + column[y].im * column[y].im;
					const size_t i = y * n + x;
					total += power;
					band[tables.band[i]] += power;
					if (tables.high[i])
						high += power;
					if (tables.horizontal[i])
						horizontal += power;
					if (tables.vertical[i])
						vertical += power;
				}
			}
			total += 1e-6;
			high += 1e-6;
			for (size_t k = 0; k < BANDS; ++k)
				out[k] = float(log(band[k] / total + 1e-9));
			out[11] = float(log(horizontal / high + 1e-9));
			out[12] = float(log(vertical / high + 1e-9));
			out[13] = float(log(total));

			const size_t m = n - 2;
			std::vector<double> profile(m), magnitude(m / 2 + 1 - 2), sorted;
			for (int axis = 0; axis < 2; ++axis)
			{
				std::fill(profile.begin(), profile.end(), 0.0);
				if (axis == 0)
				{
					for (size_t y = 0; y < n; ++y)
					{
						const float * row = p + y * n;
						for (size_t x = 0; x < m; ++x)
							profile[x] += fabsf((row[x + 2] - row[x + 1]) - (row[x + 1] - row[x]));
					}
				}
				else
				{
					for (size_t y = 0; y < m; ++y)
					{
						const float * row = p + y * n;
						for (size_t x = 0; x < n; ++x)
							profile[y] += fabsf((row[x + 2 * n] - row[x + n]) - (row[x + n] - row[x]));
					}
				}
				double level = 0;
				for (size_t k = 0; k < m; ++k)
				{
					profile[k] /= n;
					level += profile[k];
				}
				level /= m;
				for (size_t k = 0; k < m; ++k)
					profile[k] -= level;
				Magnitudes(profile.data(), m, 2, m / 2 + 1, tables.profileCos, tables.profileSin, magnitude.data());
				size_t peak = 0;
				for (size_t k = 1; k < magnitude.size(); ++k)
				{
					if (magnitude[k] > magnitude[peak])
						peak = k;
				}
				sorted = magnitude;
				std::sort(sorted.begin(), sorted.end());
				const double median = (sorted[sorted.size() / 2 - 1] + sorted[sorted.size() / 2]) / 2;
				out[14 + 2 * axis] = float(log(magnitude[peak] / (median + 1e-6) + 1e-6));
				out[15 + 2 * axis] = float(double(peak + 2) / m);
			}

			size_t columns = 0, lines = 0;
			for (size_t x = 0; x + 1 < n; ++x)
			{
				bool same = true;
				for (size_t y = 0; y < n && same; ++y)
					same = p[y * n + x] == p[y * n + x + 1];
				columns += same;
			}
			for (size_t y = 0; y + 1 < n; ++y)
			{
				bool same = true;
				for (size_t x = 0; x < n && same; ++x)
					same = p[y * n + x] == p[y * n + n + x];
				lines += same;
			}
			out[18] = float(double(columns) / (n - 1));
			out[19] = float(double(lines) / (n - 1));
		}

		// The trees' answer to one patch's statistics: the models' mean.
		double Score(const TTraceModel & detector, const float * feature)
		{
			double total = 0;
			for (int model = 0; model < detector.models; ++model)
			{
				double sum = detector.baseline[model];
				for (int t = 0; t < detector.trees; ++t)
				{
					const TLossyTraceNode * tree = detector.nodes + detector.treeStart[model * detector.trees + t];
					const TLossyTraceNode * node = tree;
					while (node->feature >= 0)
						node = tree + (double(feature[node->feature]) <= node->threshold ? node->left : node->right);
					sum += node->value;
				}
				total += sum;
			}
			return total / detector.models;
		}

		// The share of a patch's cells that hold something.
		double BusyShare(const unsigned char * data, size_t stride, size_t pixelSize, bool blueFirst)
		{
			const size_t cells = PATCH / CELL;
			size_t busy = 0;
			for (size_t cy = 0; cy < cells; ++cy)
			{
				for (size_t cx = 0; cx < cells; ++cx)
				{
					double sum = 0, square = 0;
					for (size_t y = 0; y < CELL; ++y)
					{
						const unsigned char * pixel = data + (cy * CELL + y) * stride + cx * CELL * pixelSize;
						for (size_t x = 0; x < CELL; ++x, pixel += pixelSize)
						{
							const double luma = Weighted(pixel, blueFirst, LUMA);
							sum += luma;
							square += luma * luma;
						}
					}
					const double count = double(CELL * CELL), mean = sum / count;
					busy += sqrt(std::max(0.0, square / count - mean * mean)) > CELL_DEVIATION_MIN;
				}
			}
			return double(busy) / (cells * cells);
		}
	}

	void GetLossyStatistics(const unsigned char * data, size_t stride, size_t pixelSize, bool blueFirst, float * out);

	// One patch's 68 statistics, in the order the trees were trained on:
	// 16 per plane (luma, blue chroma, red chroma), then the luma's own 20.
	void GetLossyStatistics(const unsigned char * data, size_t stride, size_t pixelSize, bool blueFirst, float * out)
	{
		TWork work;
		const float * weights[3] = { LUMA, CHROMA_BLUE, CHROMA_RED };
		for (size_t c = 0; c < 3; ++c)
		{
			float * plane = work.plane[c].data();
			for (size_t y = 0; y < PATCH; ++y)
			{
				const unsigned char * pixel = data + y * stride;
				for (size_t x = 0; x < PATCH; ++x, pixel += pixelSize)
					plane[y * PATCH + x] = Weighted(pixel, blueFirst, weights[c]);
			}
			PlaneStatistics(plane, out + 16 * c);
		}
		LumaStatistics(work.plane[0].data(), work, out + 48);
	}

	size_t GetTracePatches(const unsigned char * data, size_t width, size_t height, size_t stride,
		size_t pixelSize, bool blueFirst, TTracePatch * patches)
	{
		const size_t nx = width / PATCH, ny = height / PATCH;
		if (nx == 0 || ny == 0)
			return 0;
		std::vector<double> busy(nx * ny);
		std::vector<size_t> keep;
		size_t busiest = 0;
		for (size_t i = 0; i < nx * ny; ++i)
		{
			busy[i] = BusyShare(data + (i / nx) * PATCH * stride + (i % nx) * PATCH * pixelSize, stride, pixelSize, blueFirst);
			if (busy[i] >= BUSY_SHARE_MIN)
				keep.push_back(i);
			if (busy[i] > busy[busiest])
				busiest = i;
		}
		// A flat patch holds no trace of anything; an image of nothing but
		// flat patches is read by its least flat one.
		if (keep.empty())
			keep.push_back(busiest);
		if (keep.size() > PATCHES_MAX)
		{
			std::vector<size_t> spread(PATCHES_MAX);
			const double step = double(keep.size() - 1) / (PATCHES_MAX - 1);
			for (size_t k = 0; k < PATCHES_MAX; ++k)
				spread[k] = keep[size_t(k * step)];
			spread.back() = keep.back();
			keep.swap(spread);
		}
		for (size_t k = 0; k < keep.size(); ++k)
		{
			patches[k].left = (unsigned int)((keep[k] % nx) * PATCH);
			patches[k].top = (unsigned int)((keep[k] / nx) * PATCH);
		}
		return keep.size();
	}

	namespace
	{
		bool GetScore(const TTraceModel & detector, const unsigned char * data, size_t width, size_t height, size_t stride,
			size_t pixelSize, bool blueFirst, double & score)
		{
			TTracePatch patches[PATCHES_MAX];
			const size_t count = GetTracePatches(data, width, height, stride, pixelSize, blueFirst, patches);
			if (count == 0)
				return false;
			double sum = 0;
			float feature[FEATURES];
			for (size_t k = 0; k < count; ++k)
			{
				GetLossyStatistics(data + patches[k].top * stride + patches[k].left * pixelSize, stride, pixelSize, blueFirst, feature);
				sum += Score(detector, feature);
			}
			score = sum / count;
			return true;
		}
	}

	bool GetLossyScore(const unsigned char * data, size_t width, size_t height, size_t stride,
		size_t pixelSize, bool blueFirst, double & score)
	{
		return GetScore(LOSSY_TRACE, data, width, height, stride, pixelSize, blueFirst, score);
	}

	bool GetUpscaleScore(const unsigned char * data, size_t width, size_t height, size_t stride,
		size_t pixelSize, bool blueFirst, double & score)
	{
		return GetScore(UPSCALE_TRACE, data, width, height, stride, pixelSize, blueFirst, score);
	}

	int GetLossyTrace(const unsigned char * data, size_t width, size_t height, size_t stride,
		size_t pixelSize, bool blueFirst)
	{
		double score;
		if (!GetLossyScore(data, width, height, stride, pixelSize, blueFirst, score) || !(score > LOSSY_TRACE_SCORE_MIN))
			return 0;
		return std::max(1, int(floor(score * 100 + 0.5)));
	}
}
