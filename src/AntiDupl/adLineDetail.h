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
#ifndef __adLineDetail_h__
#define __adLineDetail_h__

#include "adConfig.h"

namespace ad
{
	// Line detail below this: the larger image was blown up from a picture
	// about the size of the smaller (genuine larger copies of the study's
	// illustrations: 0.94 and up; their bilinear, bicubic and Lanczos
	// upscales: 0.48-0.78).
	const double LINE_DETAIL_UPSCALED = 0.865;

	// How much of the smaller image's sharpness the larger keeps on the
	// picture's strongest lines, both at the smaller's size: the mean
	// absolute Laplacian on the strongest 3 % of the smaller's edges, the
	// larger's over the smaller's. A genuine larger image reduced keeps about
	// what the smaller has; one blown up from something like the smaller
	// comes back softer, its edges widened before the reduction. Measured on
	// the lines alone, compression noise elsewhere doesn't count as detail.
	//
	// The two are laid over each other first by their keypoints, so a crop or
	// a new canvas compares only what both show; *pAligned says whether they
	// were (the whole images are compared otherwise). Two images at about the
	// same scale get 1: one can't be an upscale of the other. So does a pair
	// with next to no lines to judge by. Either image may be the smaller: the
	// one with fewer pixels is.
	//
	// *pSourceWidth and *pSourceHeight, if given, get the size the whole
	// larger image would have had at the smaller's scale: the size it was
	// blown up from if it was (the smaller's own size when they weren't laid
	// over each other).
	double LineDetail(const TView & first, const TView & second, bool * pAligned,
		double * pSourceWidth = NULL, double * pSourceHeight = NULL);
}

#endif//__adLineDetail_h__
