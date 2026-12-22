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
#include <cstdlib>

#include <cstring>

#include "adCodecQuality.h"
#include "adCompression.h"
#include "adJxlQuality.h"

namespace ad
{
	namespace
	{
		// The IJG standard luminance table (ITU-T T.81, Annex K), in
		// natural (row by row) order.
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

		// Natural position of each entry of a DQT segment, which lists a
		// table in zigzag order.
		const int ZIGZAG[64] =
		{
			0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5,
			12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28,
			35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51,
			58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63
		};

		// libjpeg's jpeg_quality_scaling() and jpeg_add_quant_table(): a
		// step is kept to 255 with force_baseline, as cjpeg -quality sets
		// it, and to 32767 without.
		int ScaledEntry(int entry, int quality, int top = 255)
		{
			int scale = quality < 50 ? 5000 / quality : 200 - quality * 2;
			int value = (entry * scale + 50) / 100;
			return value < 1 ? 1 : (value > top ? top : value);
		}

		// mozjpeg's default luminance table, in natural order: its cjpeg
		// scales it as libjpeg scales the standard one, without
		// force_baseline.
		const int MOZ_LUMA[64] =
		{
			16, 16, 16, 18, 25, 37, 56, 85,
			16, 17, 20, 27, 34, 40, 53, 75,
			16, 20, 24, 31, 43, 62, 91, 135,
			18, 27, 31, 40, 53, 74, 106, 156,
			25, 34, 43, 53, 69, 94, 131, 189,
			37, 40, 62, 74, 94, 124, 169, 238,
			56, 53, 91, 106, 131, 169, 226, 311,
			85, 75, 135, 156, 189, 238, 311, 418
		};

		// The libjpeg quality a 4:4:4 file is worth that mozjpeg wrote with
		// that table at its qualities MOZ_FIRST, MOZ_FIRST + MOZ_STEP ...:
		// the median over the files jpeg_encoders.py makes, each placed on
		// its picture's libjpeg curve (plan/tools/jpeg_number.py holds the
		// same and says how to measure it again). mozjpeg's table is finer
		// where a picture has most to store and coarser elsewhere, and its
		// encoder drops small coefficients, so neither its own quality nor
		// the table's coarseness is that number.
		const int MOZ_FIRST = 20, MOZ_STEP = 5;
		const int MOZ_WORTH[] = { 18, 20, 25, 30, 34, 36, 43, 46, 51, 57, 63, 71, 75, 80, 87, 92 };
		const int MOZ_COUNT = sizeof(MOZ_WORTH) / sizeof(MOZ_WORTH[0]);

		int MozWorth(int quality)
		{
			const int last = MOZ_FIRST + MOZ_STEP * (MOZ_COUNT - 1);
			if (quality <= MOZ_FIRST)
				return std::max(1, quality - (MOZ_FIRST - MOZ_WORTH[0]));
			if (quality >= last)
				return MOZ_WORTH[MOZ_COUNT - 1] + ((100 - MOZ_WORTH[MOZ_COUNT - 1]) * (quality - last) + (100 - last) / 2) / (100 - last);
			const int i = (quality - MOZ_FIRST) / MOZ_STEP, part = quality - MOZ_FIRST - i * MOZ_STEP;
			return MOZ_WORTH[i] + ((MOZ_WORTH[i + 1] - MOZ_WORTH[i]) * part + MOZ_STEP / 2) / MOZ_STEP;
		}

		// Reads the luminance table (Tq 0) from the DQT segments before the
		// first scan, in natural order. False when there is none or the
		// markers are malformed.
		bool ReadLumaTable(const unsigned char * data, size_t size, int table[64])
		{
			if (size < 4 || data[0] != 0xFF || data[1] != 0xD8)
				return false;
			size_t pos = 2;
			while (pos + 4 <= size)
			{
				if (data[pos] != 0xFF)
					return false;
				unsigned char marker = data[pos + 1];
				if (marker == 0xFF) // fill byte
				{
					pos++;
					continue;
				}
				if (marker == 0xD8 || marker == 0x01 || (marker >= 0xD0 && marker <= 0xD7))
				{
					pos += 2; // no length
					continue;
				}
				if (marker == 0xDA || marker == 0xD9) // start of scan, end of image
					return false;
				size_t length = (size_t(data[pos + 2]) << 8) | data[pos + 3];
				if (length < 2 || pos + 2 + length > size)
					return false;
				if (marker == 0xDB)
				{
					size_t p = pos + 4, end = pos + 2 + length;
					while (p < end)
					{
						int precision = data[p] >> 4, id = data[p] & 0x0F;
						size_t bytes = precision ? 128 : 64;
						if (p + 1 + bytes > end)
							return false;
						if (id == 0)
						{
							for (int k = 0; k < 64; ++k)
								table[ZIGZAG[k]] = precision ? (data[p + 1 + 2 * k] << 8) | data[p + 2 + 2 * k] : data[p + 1 + k];
							return true;
						}
						p += 1 + bytes;
					}
				}
				pos += 2 + length;
			}
			return false;
		}

		// A JPEG of one component, or one whose frame header was not found;
		// and a file of another format whose header was asked for its
		// quality. Not 0: plan/tools/core_search.py tells this build's result
		// structure from an older one's by the chroma field never being 0
		// or 1, the two values of the field that follows it there.
		const int NO_CHROMA = 10;

		// TCompression::chroma, from the sampling factors of the frame
		// header's first two components: luminance and the first of
		// chrominance (an RGB or CMYK JPEG has the same factors for all).
		int ReadChroma(const unsigned char * data, size_t size)
		{
			if (size < 4 || data[0] != 0xFF || data[1] != 0xD8)
				return NO_CHROMA;
			size_t pos = 2;
			while (pos + 4 <= size)
			{
				if (data[pos] != 0xFF)
					return NO_CHROMA;
				unsigned char marker = data[pos + 1];
				if (marker == 0xFF) // fill byte
				{
					pos++;
					continue;
				}
				if (marker == 0xD8 || marker == 0x01 || (marker >= 0xD0 && marker <= 0xD7))
				{
					pos += 2; // no length
					continue;
				}
				if (marker == 0xDA || marker == 0xD9) // start of scan, end of image
					return NO_CHROMA;
				size_t length = (size_t(data[pos + 2]) << 8) | data[pos + 3];
				if (length < 2 || pos + 2 + length > size)
					return NO_CHROMA;
				// A start of frame: 0xC0 to 0xCF without the Huffman and
				// arithmetic tables and the reserved JPG marker.
				if (marker >= 0xC0 && marker <= 0xCF && marker != 0xC4 && marker != 0xC8 && marker != 0xCC)
				{
					// length, precision, height, width, component count,
					// then id, factors, table for each component.
					if (length < 8 + 3 * 2 || data[pos + 9] < 2)
						return NO_CHROMA;
					int luma = data[pos + 11], other = data[pos + 14];
					int lumaH = luma >> 4, lumaV = luma & 0x0F, otherH = other >> 4, otherV = other & 0x0F;
					if (otherH == 0 || otherV == 0 || lumaH % otherH != 0 || lumaV % otherV != 0)
						return NO_CHROMA;
					return lumaH / otherH * 10 + lumaV / otherV;
				}
				pos += 2 + length;
			}
			return NO_CHROMA;
		}

		unsigned int Le16(const unsigned char * p) { return p[0] | (p[1] << 8); }
		unsigned int Le32(const unsigned char * p) { return p[0] | (p[1] << 8) | (p[2] << 16) | ((unsigned int)p[3] << 24); }
		unsigned int Be16(const unsigned char * p) { return (p[0] << 8) | p[1]; }
		unsigned int Be32(const unsigned char * p) { return ((unsigned int)p[0] << 24) | (p[1] << 16) | (p[2] << 8) | p[3]; }

		// PNG: the IHDR chunk's colour type, 3 for indexed colour.
		adCompressionType Png(const unsigned char * data, size_t size)
		{
			if (size >= 26 && std::memcmp(data + 12, "IHDR", 4) == 0 && data[25] == 3)
				return AD_COMPRESSION_PALETTE;
			return AD_COMPRESSION_LOSSLESS;
		}

		// BMP: bits per pixel of the DIB header; 8 or fewer use a palette.
		adCompressionType Bmp(const unsigned char * data, size_t size)
		{
			if (size >= 30 && Le16(data + 28) <= 8)
				return AD_COMPRESSION_PALETTE;
			return AD_COMPRESSION_LOSSLESS;
		}

		// WebP: the first image chunk, VP8L lossless or VP8 lossy, at the
		// top level or in the first frame of an animation (ANMF, whose
		// image chunks follow a 16-byte frame header). A lossy one's place
		// and length go to frame and frameLength.
		adCompressionType WebpChunks(const unsigned char * data, size_t pos, size_t end, int depth, size_t & frame, size_t & frameLength)
		{
			while (pos + 8 <= end)
			{
				size_t length = Le32(data + pos + 4);
				if (std::memcmp(data + pos, "VP8L", 4) == 0)
					return AD_COMPRESSION_LOSSLESS;
				if (std::memcmp(data + pos, "VP8 ", 4) == 0)
				{
					frame = pos + 8;
					frameLength = length < end - frame ? length : end - frame;
					return AD_COMPRESSION_LOSSY;
				}
				if (depth == 0 && std::memcmp(data + pos, "ANMF", 4) == 0 && pos + 24 <= end)
				{
					size_t frameEnd = pos + 8 + length < end ? pos + 8 + length : end;
					return WebpChunks(data, pos + 24, frameEnd, 1, frame, frameLength);
				}
				pos += 8 + length + (length & 1);
			}
			return AD_COMPRESSION_LOSSY;
		}

		// TIFF: the first image's Compression (JPEG in its old and new
		// forms, JPEG 2000 and lossy JPEG are lossy) and Photometric
		// Interpretation (3, palette) tags. A JPEG-compressed TIFF (7) keeps
		// its quantisation tables in JPEGTables (347), or else in the first
		// strip's or tile's own JPEG stream: its quality is read from there.
		TCompression Tiff(const unsigned char * data, size_t size)
		{
			TCompression result;
			result.type = AD_COMPRESSION_LOSSLESS;
			if (size < 8)
				return result;
			bool little = data[0] == 'I';
			unsigned int (*u16)(const unsigned char *) = little ? Le16 : Be16;
			unsigned int (*u32)(const unsigned char *) = little ? Le32 : Be32;
			size_t ifd = u32(data + 4);
			if (ifd + 2 > size)
				return result;
			size_t count = u16(data + ifd);
			unsigned int compression = 1, photometric = 0;
			size_t tables = 0, tablesSize = 0, firstStrip = 0;
			for (size_t i = 0; i < count && ifd + 2 + 12 * (i + 1) <= size; ++i)
			{
				const unsigned char * entry = data + ifd + 2 + 12 * i;
				unsigned int tag = u16(entry), type = u16(entry + 2);
				size_t n = u32(entry + 4);
				// A SHORT value sits in the first two bytes of the value field.
				unsigned int value = type == 3 ? u16(entry + 8) : u32(entry + 8);
				if (tag == 259)
					compression = value;
				else if (tag == 262)
					photometric = value;
				else if (tag == 347 && n > 4)
				{
					tables = value;
					tablesSize = n;
				}
				else if ((tag == 273 || tag == 324) && firstStrip == 0)
				{
					// StripOffsets or TileOffsets: one value in the entry, or
					// the offset of a list whose first value is the first strip.
					size_t width = type == 3 ? 2 : 4;
					size_t at = n * width <= 4 ? 0 : value;
					if (at == 0)
						firstStrip = value;
					else if (at + width <= size)
						firstStrip = width == 2 ? u16(data + at) : u32(data + at);
				}
			}
			if (compression == 7)
			{
				if (tables && tables < size && tablesSize <= size - tables)
					result = GetJpegQuality(data + tables, tablesSize);
				if (result.type != AD_COMPRESSION_JPEG && firstStrip && firstStrip < size)
					result = GetJpegQuality(data + firstStrip, size - firstStrip);
				return result;
			}
			if (compression == 6 || compression == 34712 || compression == 34892)
				result.type = AD_COMPRESSION_LOSSY;
			else if (photometric == 3)
				result.type = AD_COMPRESSION_PALETTE;
			return result;
		}

		// PSD: the colour mode in the header, 2 for indexed colour.
		adCompressionType Psd(const unsigned char * data, size_t size)
		{
			if (size >= 26 && Be16(data + 24) == 2)
				return AD_COMPRESSION_PALETTE;
			return AD_COMPRESSION_LOSSLESS;
		}

		// TGA: image types 1 and 9 are colour-mapped (9 run-length coded).
		adCompressionType Tga(const unsigned char * data, size_t size)
		{
			if (size >= 3 && (data[2] == 1 || data[2] == 9))
				return AD_COMPRESSION_PALETTE;
			return AD_COMPRESSION_LOSSLESS;
		}

		// DDS: a pixel format with a FourCC code is block-compressed (DXT,
		// BC1-7: lossy), unless it is a DX10 header naming an uncompressed
		// DXGI format; one without a FourCC holds plain pixels.
		adCompressionType Dds(const unsigned char * data, size_t size)
		{
			const size_t format = 4 + 72; // the DDS_PIXELFORMAT after the magic and the header's first fields
			if (size < format + 12 || (Le32(data + format + 4) & 0x4) == 0)
				return AD_COMPRESSION_LOSSLESS;
			if (std::memcmp(data + format + 8, "DX10", 4) == 0 && size >= 4 + 124 + 4)
			{
				unsigned int dxgi = Le32(data + 4 + 124);
				bool block = (dxgi >= 70 && dxgi <= 84) || (dxgi >= 94 && dxgi <= 99);
				return block ? AD_COMPRESSION_LOSSY : AD_COMPRESSION_LOSSLESS;
			}
			return AD_COMPRESSION_LOSSY;
		}

		// JPEG 2000: the codestream's COD marker segment names the wavelet,
		// 1 for the reversible 5/3 one that lossless files use.
		adCompressionType Jp2(const unsigned char * data, size_t size)
		{
			// The codestream starts with SOC and SIZ (FF4F FF51), inside the
			// jp2c box of a .jp2 file or at the start of a bare .j2k one;
			// the main header's COD follows. Bytes before it are not markers.
			const size_t limit = size < 65536 ? size : 65536;
			size_t pos = 0;
			while (pos + 4 <= limit && !(data[pos] == 0xFF && data[pos + 1] == 0x4F && data[pos + 2] == 0xFF && data[pos + 3] == 0x51))
				++pos;
			pos += 2;  // past SOC, which has no length; each segment after it has one
			while (pos + 4 <= limit && data[pos] == 0xFF)
			{
				if (data[pos + 1] == 0x52)  // COD: transform at offset 13
					return pos + 14 <= limit && data[pos + 13] == 1 ? AD_COMPRESSION_LOSSLESS : AD_COMPRESSION_LOSSY;
				if (data[pos + 1] == 0x90)  // first tile: the main header has ended
					break;
				pos += 2 + Be16(data + pos + 2);
			}
			return AD_COMPRESSION_LOSSY;
		}

		// A lossy WebP, AVIF or HEIC file, with the quality its headers give.
		TCompression Codec(adImageType type, const unsigned char * data, size_t size)
		{
			TCompression result;
			bool lossless = false;
			result.quality = GetCodecQuality(type, data, size, lossless, result.kind);
			result.type = lossless ? AD_COMPRESSION_LOSSLESS : AD_COMPRESSION_LOSSY;
			if (lossless)
				result.quality = 0;
			result.chroma = NO_CHROMA;
			return result;
		}

		// cjxl's --quality for a distance: libjxl's
		// JxlEncoderDistanceFromQuality, backwards.
		double JxlQuality(double distance)
		{
			if (distance <= 6.4)
				return std::min(100 - (distance - 0.1) / 0.09, 100.0);
			const double a = 53.0 / 3000, b = -23.0 / 20, c = 25 - distance;
			return b * b < 4 * a * c ? 0 : std::max((-b - sqrt(b * b - 4 * a * c)) / (2 * a), 0.0);
		}

		// The libjpeg quality whose luminance table starts with a step
		// nearest this one, the middle one where several do.
		int JpegQualityOfDcStep(int step)
		{
			int best = 1 << 20, from = 0, to = 0;
			for (int quality = 1; quality <= 100; ++quality)
			{
				const int error = std::abs(ScaledEntry(STD_LUMA[0], quality) - step);
				if (error < best)
					best = error, from = quality;
				if (error == best)
					to = quality;
			}
			return (from + to) / 2;
		}

		// A JPEG XL file, by what its headers show (adJxlQuality.h). One the
		// reader can't follow stays lossy without a number, though it may
		// lose nothing: lossless is said only of a file that shows it.
		TCompression Jxl(const unsigned char * data, size_t size)
		{
			TCompression result;
			result.type = AD_COMPRESSION_LOSSY;
			result.chroma = NO_CHROMA;
			const TJxlQuality jxl = GetJxlQuality(data, size);
			if (jxl.storage == TJxlQuality::Lossless)
				result.type = AD_COMPRESSION_LOSSLESS;
			else if (jxl.storage == TJxlQuality::Unknown)
				result.kind = AD_JXL_UNDECIDED;
			else if (jxl.storage == TJxlQuality::Jpeg)
			{
				// The first steps of the JPEG's tables are all the headers
				// hold of them: a range of qualities where the tables are
				// libjpeg's, a guess from the luminance step where not.
				result.kind = AD_JXL_JPEG;
				result.quality = jxl.jpegQualityLow > 0 ? (jxl.jpegQualityLow + jxl.jpegQualityHigh) / 2 :
					jxl.jpegLumaStep > 0 ? JpegQualityOfDcStep(jxl.jpegLumaStep) : 0;
				result.chroma = std::max(NO_CHROMA, jxl.chroma);
			}
			else if (jxl.storage == TJxlQuality::Lossy && jxl.upsampling <= 2)
			{
				// A modular frame's distance counts as the VarDCT distance
				// that measures the same, where the reader knows one, and
				// is never exact: that distance is a fit.
				double distance = jxl.modular ? jxl.vardctDistance : jxl.distance;
				const bool half = jxl.upsampling == 2;
				if (distance > 0)
				{
					// A picture stored at half its size was coded at a
					// quarter of the distance asked and a quarter more,
					// where cjxl halved it unasked. Halved by request at a
					// small distance, it is still no better than its size
					// allows: what it measures as follows 6 + 2 * its
					// distance.
					if (half)
						distance = std::max(4 * distance - 1, 6 + 2 * distance);
					result.quality = std::max(1, int(JxlQuality(distance) + 0.5));
					result.kind = jxl.exact && !half && !jxl.modular ? AD_JXL_DISTANCE : AD_JXL_DISTANCE_ABOUT;
				}
			}
			return result;
		}
	}

	TCompression GetCompression(adImageType type, const unsigned char * data, size_t size)
	{
		TCompression result;
		if (data == NULL)
			return result;
		switch (type)
		{
		case AD_IMAGE_JPEG:
			result = GetJpegQuality(data, size);
			break;
		case AD_IMAGE_PNG:
			result.type = Png(data, size);
			break;
		case AD_IMAGE_GIF:
			result.type = AD_COMPRESSION_PALETTE;
			break;
		case AD_IMAGE_BMP:
			result.type = Bmp(data, size);
			break;
		case AD_IMAGE_WEBP:
			{
				size_t frame = 0, length = 0;
				result.type = size >= 12 ? WebpChunks(data, 12, size, 0, frame, length) : AD_COMPRESSION_LOSSY;
				if (result.type == AD_COMPRESSION_LOSSY)
					result = Codec(type, data + frame, length);
			}
			break;
		case AD_IMAGE_TIFF:
			result = Tiff(data, size);
			break;
		case AD_IMAGE_JP2:
			result.type = Jp2(data, size);
			break;
		case AD_IMAGE_PSD:
			result.type = Psd(data, size);
			break;
		case AD_IMAGE_TGA:
			result.type = Tga(data, size);
			break;
		case AD_IMAGE_DDS:
			result.type = Dds(data, size);
			break;
		case AD_IMAGE_HEIF:
		case AD_IMAGE_AVIF:
			result = Codec(type, data, size);
			break;
		case AD_IMAGE_JXL:
			result = Jxl(data, size);
			break;
		case AD_IMAGE_NONE:
		case AD_IMAGE_UNDEFINE:
			break;
		default:  // icons, EMF, WMF
			result.type = AD_COMPRESSION_LOSSLESS;
			break;
		}
		return result;
	}

	TCompression GetJpegQuality(const unsigned char * data, size_t size)
	{
		TCompression result;
		result.type = AD_COMPRESSION_LOSSY;  // no table to read: quality unknown
		int * table = result.table;
		if (data == NULL || !ReadLumaTable(data, size, table))
			return result;
		result.type = AD_COMPRESSION_JPEG;
		result.chroma = ReadChroma(data, size);

		// An IJG table matches one quality entry for entry. Neighbouring
		// qualities near 100 can share a coarseness, so the exact match is
		// looked for first, not after the nearest.
		for (int quality = 1; quality <= 100; ++quality)
		{
			bool exact = true;
			for (int i = 0; i < 64 && exact; ++i)
				exact = ScaledEntry(STD_LUMA[i], quality) == table[i];
			if (exact)
			{
				result.quality = quality;
				result.standard = true;
				return result;
			}
		}
		// mozjpeg's table at one of its qualities, kept to either top.
		for (int quality = 1; quality <= 100; ++quality)
		{
			bool whole = true, baseline = true;
			for (int i = 0; i < 64 && (whole || baseline); ++i)
			{
				whole = whole && ScaledEntry(MOZ_LUMA[i], quality, 32767) == table[i];
				baseline = baseline && ScaledEntry(MOZ_LUMA[i], quality) == table[i];
			}
			if (whole || baseline)
			{
				result.quality = MozWorth(quality);
				return result;
			}
		}
		// Any other table of a program's own is placed by its coarseness:
		// the quality whose IJG table has the same sum of steps, each
		// counted against the standard table's step at its place. Counted
		// so, a table that is coarse only where the standard one is too
		// (the fine detail) reads higher than one that is coarse in the
		// steps a picture's content mostly lies in; a plain sum of steps,
		// which the fine detail's large steps dominate, read ffmpeg's and
		// mozjpeg-like tables several points off what their files are
		// worth. In whole numbers, so that jpeg_number.py computes the same.
		long long total = 0, bestError = -1;
		for (int i = 0; i < 64; ++i)
			total += (long long)table[i] * (((1 << 20) + STD_LUMA[i] / 2) / STD_LUMA[i]);
		for (int quality = 1; quality <= 100; ++quality)
		{
			long long sum = 0;
			for (int i = 0; i < 64; ++i)
				sum += (long long)ScaledEntry(STD_LUMA[i], quality) * (((1 << 20) + STD_LUMA[i] / 2) / STD_LUMA[i]);
			const long long error = sum > total ? sum - total : total - sum;
			if (bestError < 0 || error < bestError)
			{
				bestError = error;
				result.quality = quality;
			}
		}
		return result;
	}
}
