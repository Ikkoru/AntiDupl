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

#include "adWebpColors.h"

namespace ad
{
	namespace
	{
		// A set of 24-bit colours, a bit each.
		class TColorSet
		{
		public:
			TColorSet() : m_bits(1 << 19) {}

			// True when the colour was not in the set yet.
			bool Add(unsigned int color)
			{
				unsigned int & word = m_bits[color >> 5];
				const unsigned int bit = 1u << (color & 31);
				const bool added = (word & bit) == 0;
				word |= bit;
				return added;
			}

			bool Has(unsigned int color) const
			{
				return (m_bits[color >> 5] >> (color & 31)) & 1;
			}

		private:
			std::vector<unsigned int> m_bits;
		};

		inline int Clip(int value)
		{
			return value < 0 ? 0 : value >= (256 << 6) ? 255 : value >> 6;
		}

		// Every colour libwebp's decoder can give: its conversion
		// (VP8YuvToRgb, src/dsp/yuv.h) of every Y, U and V.
		struct TDecoded
		{
			TColorSet colors;
			double share, shareOfGreys;

			TDecoded()
			{
				size_t count = 0, greys = 0;
				for (int y = 0; y < 256; ++y)
				{
					const int luma = (y * 19077) >> 8;
					for (int u = 0; u < 256; ++u)
					{
						const int greenOfU = luma - ((u * 6419) >> 8) + 8708;
						const unsigned int blue = Clip(luma + ((u * 33050) >> 8) - 17685);
						for (int v = 0; v < 256; ++v)
						{
							const unsigned int red = Clip(luma + ((v * 26149) >> 8) - 14234);
							const unsigned int green = Clip(greenOfU - ((v * 13320) >> 8));
							if (colors.Add(red << 16 | green << 8 | blue))
							{
								++count;
								greys += red == green && green == blue;
							}
						}
					}
				}
				share = double(count) / (1 << 24);
				shareOfGreys = double(greys) / 256;
			}
		};

		const TDecoded & Decoded()
		{
			static const TDecoded decoded;
			return decoded;
		}

		// How unlikely chance must make a picture's colours to be all the
		// decoder's, as a natural logarithm: 18 colours reach it, or
		// nearly 200 greys, most of which the decoder can give.
		const double EVIDENCE_MIN = 30;
	}

	bool HasWebpColors(const unsigned char * data, size_t width, size_t height, size_t stride,
		size_t pixelSize, bool blueFirst)
	{
		const TDecoded & decoded = Decoded();
		// Once this many pixels are of other colours, too few can be the
		// decoder's, however the rest looks: most pictures end here within
		// their first rows.
		const size_t othersMax = size_t((1 - WEBP_COLORS_PIXELS) * double(width) * double(height));
		TColorSet seen;
		size_t pixels = 0, others = 0, distinct = 0, distinctOthers = 0, distinctGreys = 0;
		for (size_t y = 0; y < height; ++y)
		{
			const unsigned char * pixel = data + y * stride;
			for (size_t x = 0; x < width; ++x, pixel += pixelSize)
			{
				const unsigned int red = pixel[blueFirst ? 2 : 0], green = pixel[1], blue = pixel[blueFirst ? 0 : 2];
				if ((pixelSize == 4 && pixel[3] != 255) ||
					std::min(std::min(red, green), blue) == 0 || std::max(std::max(red, green), blue) == 255)
					continue;
				const unsigned int color = red << 16 | green << 8 | blue;
				const bool other = !decoded.colors.Has(color);
				++pixels;
				others += other;
				if (seen.Add(color))
				{
					++distinct;
					distinctOthers += other;
					distinctGreys += red == green && green == blue;
				}
			}
			if (others > othersMax)
				return false;
		}
		if (pixels == 0 || double(pixels - others) < WEBP_COLORS_PIXELS * double(pixels) ||
			double(distinct - distinctOthers) < WEBP_COLORS_DISTINCT * double(distinct))
			return false;
		return -log(decoded.share) * double(distinct - distinctGreys) - log(decoded.shareOfGreys) * double(distinctGreys) >= EVIDENCE_MIN;
	}
}
