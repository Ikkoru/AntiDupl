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

		float Named(const RDResolution * results, size_t count, size_t length, bool jpeg, double target)
		{
			float best = 0;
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
				if (!echo)
					best = std::max(best, results[i].confidence);
			}
			return best;
		}
	}

	void UpscaleSource(const TView & bgra, bool jpeg, double width, double height, float & namedX, float & namedY)
	{
		namedX = 0;
		namedY = 0;
		const size_t w = bgra.width, h = bgra.height;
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
				namedX = Named(across, acrossCount, w, jpeg, width);
				namedY = Named(down, downCount, h, jpeg, height);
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
