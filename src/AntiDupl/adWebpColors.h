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
#ifndef __adWebpColors_h__
#define __adWebpColors_h__

#include <cstddef>

namespace ad
{
	// Whether an image consists of the colours a lossy WebP decodes to: a
	// PNG converted from a WebP, its pixels untouched since.
	//
	// A lossy WebP stores 8-bit video-range Y, U and V, and libwebp, the
	// decoder browsers and nearly all programs use, turns them into RGB
	// with integer arithmetic of its own. Its 16.7 million possible inputs
	// give less than a fifth of all RGB values (of the 256 greys, 220), so
	// a picture that never was a WebP soon shows a colour outside them,
	// while a decoded WebP shows none. Unlike the learned detector's score
	// (adLossyTrace.h) this is proof; but any later change of the pixels
	// (a resize, a filter, a colour conversion) destroys it.
	//
	// Pixels that aren't opaque are left out, and so are those with a
	// channel at 0 or 255, where the decoder clips. A picture with a few
	// pixels changed (a signature, a mended spot) still counts:
	// WEBP_COLORS_PIXELS of the pixels and WEBP_COLORS_DISTINCT of the
	// distinct colours must be the decoder's. False too for a picture of
	// so few colours that chance could give them all.
	//
	// data: 3 or 4 bytes a pixel (pixelSize), blue or red first, the
	// fourth byte the opacity.
	bool HasWebpColors(const unsigned char * data, size_t width, size_t height, size_t stride,
		size_t pixelSize, bool blueFirst);

	const double WEBP_COLORS_PIXELS = 0.99;
	const double WEBP_COLORS_DISTINCT = 0.9;
}

#endif//__adWebpColors_h__
