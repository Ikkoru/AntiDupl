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

#include "adResdet.h"

// resdet.h is C: no linkage block of its own, and C99's restrict, which
// C++ spells __restrict.
#define restrict __restrict
extern "C"
{
#include <resdet.h>
}
#undef restrict

namespace ad
{
	namespace
	{
		const double SIZE_TOLERANCE = 0.02;  // a detection this close to the size asked about names it
		const double ECHO_TOLERANCE = 0.005; // a detection this close to k/8 of a JPEG's size is its blocks'

		float Named(const RDResolution * results, size_t count, size_t length, bool jpeg, double target, bool & echoNamed)
		{
			float best = 0;
			echoNamed = false;
			for (size_t i = 0; i < count; ++i)
			{
				// The list also holds the picture's own size, at -1.
				if (results[i].confidence <= 0)
					continue;
				const double index = double(results[i].index);
				if (fabs(index - target) > SIZE_TOLERANCE * target)
					continue;
				bool echo = false;
				for (int k = 1; jpeg && k < 8 && !echo; ++k)
					echo = fabs(index - length * k / 8.0) <= ECHO_TOLERANCE * length;
				if (echo && results[i].confidence < RESDET_ECHO_NAMED)
					continue;
				if (results[i].confidence > best)
				{
					best = results[i].confidence;
					echoNamed = echo;
				}
			}
			return best;
		}

		const double PI = 3.14159265358979323846;

		// |sum of d[x] e^(-2 pi i phi x)|.
		double Magnitude(const std::vector<double> & d, double phi)
		{
			double re = 0, im = 0;
			const double step = -2 * PI * phi;
			for (size_t x = 0; x < d.size(); ++x)
			{
				re += d[x] * cos(step * x);
				im += d[x] * sin(step * x);
			}
			return sqrt(re * re + im * im);
		}

		// A frequency, in cycles per pixel, clear of the picture's own
		// 8-pixel blocks and their harmonics.
		bool OffBlocks(double phi)
		{
			for (int k = 1; k <= 8; ++k)
				if (fabs(phi - k / 8.0) <= 0.004)
					return false;
			return true;
		}

		// The grid strength (TUpscaleEvidence::gridX) of profile d, of a
		// picture length pixels long, for a JPEG source of size pixels.
		float GridStrength(std::vector<double> d, size_t length, double size)
		{
			// At least four block spacings in the picture.
			if (d.size() < 16 || size < 32 || size >= length)
				return 0;
			double mean = 0;
			for (double v : d)
				mean += v;
			mean /= d.size();
			for (double & v : d)
				v -= mean;
			const double phi0 = size / (8.0 * length);
			double total = 0;
			int used = 0;
			for (int m = 1; m <= 3; ++m)
			{
				const double c = phi0 * m;
				if (c >= 0.5 || !OffBlocks(c))
					continue;
				// The size asked about is known to within the 2 % resdet is
				// given; the peak is looked for across it.
				double peak = 0;
				for (int e = -4; e <= 4; ++e)
					peak = std::max(peak, Magnitude(d, c * (1 + 0.005 * e)));
				std::vector<double> around;
				// 0.6 to 1.4 times the harmonic, by 1 %, but for 5 % on either
				// side of it.
				for (int i = 0; i <= 80; ++i)
				{
					const double p = c * (0.6 + 0.01 * i);
					if (abs(i - 40) > 5 && OffBlocks(p) && p < 0.5)
						around.push_back(Magnitude(d, p));
				}
				if (around.empty())
					continue;
				std::sort(around.begin(), around.end());
				const size_t half = around.size() / 2;
				const double median = around.size() % 2 ? around[half] : (around[half - 1] + around[half]) / 2;
				total += peak / (median + 1e-9);
				++used;
			}
			return used ? float(total / used) : 0;
		}

		// The mean absolute second difference of BT.601 luma between
		// neighbouring columns (profileX, one per column but the outer two)
		// and rows (profileY). The luma is rounded to whole levels as
		// Pillow's conversion to "L" does, with which GRID_NAMED was measured.
		void SecondDifferences(const TView & bgra, std::vector<double> & profileX, std::vector<double> & profileY)
		{
			const size_t w = bgra.width, h = bgra.height;
			profileX.assign(w >= 3 ? w - 2 : 0, 0.0);
			profileY.assign(h >= 3 ? h - 2 : 0, 0.0);
			std::vector<float> rows[3];
			for (auto & r : rows)
				r.resize(w);
			auto luma = [&](size_t y, std::vector<float> & out)
			{
				const uint8_t * p = bgra.data + y * bgra.stride;
				for (size_t x = 0; x < w; ++x, p += 4)
					out[x] = float((p[2] * 19595u + p[1] * 38470u + p[0] * 7471u + 0x8000u) >> 16);
			};
			for (size_t y = 0; y < h; ++y)
			{
				std::vector<float> & cur = rows[y % 3];
				luma(y, cur);
				for (size_t x = 1; x + 1 < w; ++x)
					profileX[x - 1] += fabs(cur[x + 1] - 2 * cur[x] + cur[x - 1]);
				if (y >= 2)
				{
					const std::vector<float> & a = rows[(y - 2) % 3], & b = rows[(y - 1) % 3];
					double sum = 0;
					for (size_t x = 0; x < w; ++x)
						sum += fabs(cur[x] - 2 * b[x] + a[x]);
					profileY[y - 2] = sum / w;
				}
			}
			for (double & v : profileX)
				v /= h;
		}
	}

	void UpscaleSource(const TView & bgra, bool jpeg, double width, double height, TUpscaleEvidence & evidence)
	{
		evidence = TUpscaleEvidence();
		const size_t w = bgra.width, h = bgra.height;
		{
			std::vector<double> profileX, profileY;
			SecondDifferences(bgra, profileX, profileY);
			evidence.gridX = GridStrength(profileX, w, width);
			evidence.gridY = GridStrength(profileY, h, height);
		}
		std::vector<float> luma(w * h);
		for (size_t y = 0; y < h; ++y)
		{
			const uint8_t * row = bgra.data + y * bgra.stride;
			float * out = luma.data() + y * w;
			for (size_t x = 0; x < w; ++x, row += 4)
			{
				const float b = row[0], g = row[1], r = row[2];
				out[x] = jpeg ? (0.299f * r + 0.587f * g + 0.114f * b) / 255.0f : (r + g + b) / (3.0f * 255.0f);
			}
		}

		RDError error = RDEOK;
		RDAnalysis * analysis = resdet_create_analysis(resdet_get_method(NULL), w, h, NULL, &error);
		if (analysis == NULL)
			return;
		if (resdet_analyze_image(analysis, luma.data()) == RDEOK)
		{
			RDResolution * across = NULL, * down = NULL;
			size_t acrossCount = 0, downCount = 0;
			if (resdet_analysis_results(analysis, &across, &acrossCount, &down, &downCount) == RDEOK)
			{
				evidence.namedX = Named(across, acrossCount, w, jpeg, width, evidence.echoX);
				evidence.namedY = Named(down, downCount, h, jpeg, height, evidence.echoY);
			}
			resdet_free(across);
			resdet_free(down);
		}
		resdet_destroy_analysis(analysis);
	}

	const char * ResdetVersion()
	{
		return resdet_libversion();
	}
}
