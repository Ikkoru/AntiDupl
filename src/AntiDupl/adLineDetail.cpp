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

#include "adLineDetail.h"
#include "adAlign.h"
#include "adDataCollector.h"

namespace ad
{
	namespace
	{
		const double SCALE_MIN = 1.1;        // the larger's overlap at least this much wider and higher
		const double STRONG_SHARE = 0.03;    // the smaller's strongest edges judged by
		const double LAPLACIAN_MIN = 0.5;    // below this mean on either side: next to no lines
		const size_t OVERLAP_SIDE_MIN = 48;  // an overlap smaller than this compares the whole images
		// The keypoints a pair is laid over each other by: found on a grey copy
		// of about this many pixels, fewer than the aligned search takes, since
		// the two are already known to show the same picture.
		const size_t KEYPOINTS_AREA = 512 * 384;
		const size_t KEYPOINTS_MAX = 500;
		const size_t KEYPOINTS_LEVELS = 8;   // scales, each 1.2 times smaller

		TAffine Rescale(size_t fromWidth, size_t fromHeight, size_t toWidth, size_t toHeight)
		{
			const double sx = double(toWidth) / fromWidth, sy = double(toHeight) / fromHeight;
			TAffine t = { sx, 0, 0.5 * sx - 0.5, 0, sy, 0.5 * sy - 0.5 };
			return t;
		}

		void Keypoints(const TView & gray, TKeypoints & keypoints)
		{
			const double scale = std::min(1.0, sqrt(double(KEYPOINTS_AREA) / (double(gray.width) * gray.height)));
			TView copy(std::max<size_t>(1, size_t(gray.width * scale + 0.5)), std::max<size_t>(1, size_t(gray.height * scale + 0.5)), TView::Gray8);
			AreaResize(gray, copy);
			FindKeypoints(copy.data, copy.width, copy.height, copy.stride, KEYPOINTS_MAX, KEYPOINTS_LEVELS, keypoints);
		}

		// The absolute Laplacian at (x, y), the edges mirrored.
		double Laplacian(const std::vector<float> & g, size_t w, size_t h, size_t x, size_t y)
		{
			const size_t l = x ? x - 1 : 0, r = x + 1 < w ? x + 1 : w - 1;
			const size_t u = y ? y - 1 : 0, d = y + 1 < h ? y + 1 : h - 1;
			const float c = g[y * w + x];
			return fabs(g[y * w + l] + g[y * w + r] + g[u * w + x] + g[d * w + x] - 4 * c);
		}

		std::vector<float> Floats(const TView & gray)
		{
			std::vector<float> f(gray.width * gray.height);
			for (size_t y = 0; y < gray.height; ++y)
				for (size_t x = 0; x < gray.width; ++x)
					f[y * gray.width + x] = gray.At<uint8_t>(x, y);
			return f;
		}

		// Per output pixel o in [from, to), the input pixels whose centres
		// fall in its footprint [scale * (o - 0.5) + offset + 0.5,
		// scale * (o + 0.5) + offset + 0.5) (pixel edges), each counted whole
		// and equally: a box filter as Pillow's BOX resize is, which the
		// study's measure and its threshold were set with. An exact area
		// average mixes neighbours at fractional scales (1.25, 1.5) and
		// softens lines by itself: genuine larger copies then read as low as
		// 0.64, under the threshold.
		struct TSpan
		{
			ptrdiff_t first;
			std::vector<double> weights;
		};

		std::vector<TSpan> Spans(double scale, double offset, ptrdiff_t from, ptrdiff_t to, size_t limit)
		{
			std::vector<TSpan> spans;
			for (ptrdiff_t o = from; o < to; ++o)
			{
				const double e0 = scale * (o - 0.5) + offset + 0.5;
				const double e1 = scale * (o + 0.5) + offset + 0.5;
				// Centres i + 0.5 in [e0, e1): i from ceil(e0 - 0.5) to below e1 - 0.5.
				ptrdiff_t first = std::max<ptrdiff_t>(0, ptrdiff_t(ceil(e0 - 0.5)));
				ptrdiff_t last = std::min<ptrdiff_t>(ptrdiff_t(limit), ptrdiff_t(ceil(e1 - 0.5)));
				if (last <= first) // a footprint narrower than a pixel: the nearest
				{
					first = std::min<ptrdiff_t>(ptrdiff_t(limit) - 1, std::max<ptrdiff_t>(0, ptrdiff_t(floor((e0 + e1) / 2))));
					last = first + 1;
				}
				TSpan span;
				span.first = first;
				span.weights.assign(last - first, 1.0 / (last - first));
				spans.push_back(span);
			}
			return spans;
		}

		// The larger's picture over the smaller's box, each pixel the box
		// filter's average of its footprint (Spans). Not cut on whole pixels
		// nor interpolated: a fraction of a pixel off moves the lines from
		// the smaller's edge pixels, and a genuine larger copy would then
		// read as softer. The transform is taken as scale and shift; the
		// keypoints' turn is small and ignored.
		std::vector<float> Reduce(const TView & larger, const TAffine & toLarger, const TBox & box)
		{
			const std::vector<TSpan> xs = Spans(toLarger.a, toLarger.c, box.left, box.right, larger.width);
			const std::vector<TSpan> ys = Spans(toLarger.e, toLarger.f, box.top, box.bottom, larger.height);
			std::vector<float> out(box.Width() * box.Height());
			for (size_t y = 0; y < ys.size(); ++y)
			{
				for (size_t x = 0; x < xs.size(); ++x)
				{
					double sum = 0;
					for (size_t j = 0; j < ys[y].weights.size(); ++j)
					{
						const ptrdiff_t row = std::min<ptrdiff_t>(ys[y].first + j, larger.height - 1);
						double line = 0;
						for (size_t i = 0; i < xs[x].weights.size(); ++i)
						{
							const ptrdiff_t col = std::min<ptrdiff_t>(xs[x].first + i, larger.width - 1);
							line += xs[x].weights[i] * larger.At<uint8_t>(col, row);
						}
						sum += ys[y].weights[j] * line;
					}
					out[y * xs.size() + x] = float(sum);
				}
			}
			return out;
		}

		// The ratio on two images of the same size: the smaller's region and
		// the larger's reduced to it.
		double Ratio(const std::vector<float> & s, const std::vector<float> & r, size_t w, size_t h)
		{
			// The gradient's magnitude, central differences inside and one-
			// sided at the edges (numpy.gradient).
			std::vector<float> gradient(w * h);
			for (size_t y = 0; y < h; ++y)
			{
				for (size_t x = 0; x < w; ++x)
				{
					const size_t l = x ? x - 1 : 0, rr = x + 1 < w ? x + 1 : w - 1;
					const size_t u = y ? y - 1 : 0, d = y + 1 < h ? y + 1 : h - 1;
					const float gx = (s[y * w + rr] - s[y * w + l]) / float(std::max<size_t>(1, rr - l));
					const float gy = (s[d * w + x] - s[u * w + x]) / float(std::max<size_t>(1, d - u));
					gradient[y * w + x] = sqrtf(gx * gx + gy * gy);
				}
			}
			std::vector<float> sorted(gradient);
			const size_t k = size_t((1.0 - STRONG_SHARE) * (sorted.size() - 1));
			std::nth_element(sorted.begin(), sorted.begin() + k, sorted.end());
			const float threshold = sorted[k];
			double kept = 0, own = 0;
			size_t n = 0;
			for (size_t y = 0; y < h; ++y)
			{
				for (size_t x = 0; x < w; ++x)
				{
					if (gradient[y * w + x] < threshold)
						continue;
					kept += Laplacian(r, w, h, x, y);
					own += Laplacian(s, w, h, x, y);
					++n;
				}
			}
			if (n == 0)
				return 1.0;
			kept /= n;
			own /= n;
			return std::min(kept, own) >= LAPLACIAN_MIN ? kept / own : 1.0;
		}
	}

	double LineDetail(const TView & first, const TView & second, bool * pAligned,
		double * pSourceWidth, double * pSourceHeight)
	{
		if (pAligned)
			*pAligned = false;
		const bool firstSmaller = double(first.width) * first.height <= double(second.width) * second.height;
		const TView & smallerBgra = firstSmaller ? first : second, & largerBgra = firstSmaller ? second : first;
		if (pSourceWidth)
			*pSourceWidth = double(smallerBgra.width);
		if (pSourceHeight)
			*pSourceHeight = double(smallerBgra.height);
		TView smaller(smallerBgra.width, smallerBgra.height, TView::Gray8), larger(largerBgra.width, largerBgra.height, TView::Gray8);
		Simd::BgraToGray(smallerBgra, smaller);
		Simd::BgraToGray(largerBgra, larger);

		// The smaller's pixels to the larger's, by keypoints.
		TKeypoints a, b;
		Keypoints(smaller, a);
		Keypoints(larger, b);
		TAffine keypoints;
		if (FindTransform(a, b, keypoints, NULL))
		{
			TAffine toLarge = Rescale(b.width, b.height, larger.width, larger.height).After(keypoints).After(
				Rescale(smaller.width, smaller.height, a.width, a.height));
			// To a fraction of a pixel: the keypoints' transform can be off by
			// a pixel or more across the picture, and a line moved that far
			// reads as lost sharpness.
			RefineTransform(smaller.data, smaller.width, smaller.height, smaller.stride,
				larger.data, larger.width, larger.height, larger.stride, toLarge);
			const double scale = toLarge.Scale();
			const TBox box = OverlapBox(toLarge, smaller.width, smaller.height, larger.width, larger.height);
			if (box.Width() >= ptrdiff_t(OVERLAP_SIDE_MIN) && box.Height() >= ptrdiff_t(OVERLAP_SIDE_MIN))
			{
				if (pAligned)
					*pAligned = true;
				// toLarge's a and e: the larger's pixels per smaller pixel,
				// across and down (its small turn ignored, as in Reduce).
				if (pSourceWidth && toLarge.a > 0)
					*pSourceWidth = larger.width / toLarge.a;
				if (pSourceHeight && toLarge.e > 0)
					*pSourceHeight = larger.height / toLarge.e;
				if (scale < SCALE_MIN)
					return 1.0;
				return Ratio(Floats(smaller.Region(box.left, box.top, box.right, box.bottom)),
					Reduce(larger, toLarge, box), box.Width(), box.Height());
			}
		}

		// Not aligned: the whole images, the larger reduced to the smaller.
		if (double(larger.width) * larger.height < SCALE_MIN * SCALE_MIN * double(smaller.width) * smaller.height)
			return 1.0;
		const TBox whole = { 0, 0, ptrdiff_t(smaller.width), ptrdiff_t(smaller.height) };
		return Ratio(Floats(smaller), Reduce(larger, Rescale(smaller.width, smaller.height, larger.width, larger.height), whole),
			smaller.width, smaller.height);
	}
}
