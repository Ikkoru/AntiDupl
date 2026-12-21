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
#ifndef __adCompression_h__
#define __adCompression_h__

#include <cstddef>

#include "AntiDupl.h"

namespace ad
{
	// How a file stores its image, read from its header without decoding:
	// lossless; lossless with a palette (GIF, 8-bit PNG and BMP, indexed
	// TIFF), which may have reduced a picture's colours or be how it was
	// made (pixel art); JPEG, with the quality it was saved at; or another
	// lossy coding, with its own format's quality where that can be read.
	struct TCompression
	{
		adCompressionType type;
		// For a JPEG, the IJG quality (1-100, as libjpeg's -quality and
		// most programs' quality setting) whose scaled standard luminance
		// table is the file's. For another lossy file, the quality on its
		// own format's scale (adCodecQuality.h). 0 otherwise.
		int quality;
		// The file's table is that IJG table entry for entry. Otherwise the
		// file was saved with a table of its own (some cameras, Photoshop,
		// mozjpeg) and the quality is the IJG quality it comes nearest:
		// what mozjpeg's files were measured to be worth for its table, the
		// nearest by coarseness for any other.
		bool standard;
		// A JPEG's luminance quantisation table, in natural order: what a
		// JPEG trace in its pixels is compared with (adJpegTrace.h).
		int table[64];
		// A JPEG: how many luminance samples it holds for one of
		// chrominance, across * 10 + down: 11 is 4:4:4, 21 4:2:2, 12 4:4:0,
		// 22 4:2:0, 41 4:1:1; 10 for a JPEG of one component and where the
		// frame header was not found, and for a lossy WebP, AVIF or HEIC
		// file, whose quality was looked for. -1 for any other file.
		int chroma;
		// For a lossy AVIF or JPEG XL file, what its headers show beside
		// the number (adCodecKind in AntiDupl.h); 0 otherwise.
		int kind;

		TCompression() : type(AD_COMPRESSION_NONE), quality(0), standard(false), table(), chroma(-1), kind(0) {}
	};

	TCompression GetCompression(adImageType type, const unsigned char * data, size_t size);

	// The quality from a JPEG's luminance table alone; quality 0 when the
	// data holds none before the first scan.
	TCompression GetJpegQuality(const unsigned char * data, size_t size);
}

#endif//__adCompression_h__
