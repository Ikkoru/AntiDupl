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
#ifndef __adJpegTrace_h__
#define __adJpegTrace_h__

#include <cstddef>

namespace ad
{
	// The IJG quality of the strongest JPEG compression an image went
	// through, read from its pixels whatever its format now: a PNG saved
	// from a q60 JPEG, or a q90 JPEG re-saved from a q50 one, shows 60 or
	// 50. 0 when no JPEG trace shows.
	//
	// A JPEG rounds each 8x8 block's DCT coefficients to multiples of its
	// quantisation steps; decoding, and even re-saving at finer steps, keeps
	// them near those multiples (Fan and de Queiroz, "Identification of
	// bitmap compression history", 2003). On a central crop of the luma: the
	// block grid is where the jumps between neighbouring pixels peak every 8
	// pixels (a crop shifts it); per low-frequency coefficient position, the
	// largest step the coefficients cluster on; then the IJG quality whose
	// table has those steps. A q95 or q100 save leaves too fine a trace.
	//
	// For a JPEG, ownTable is its own luminance table (natural order): its
	// own save leaves a trace too, which says nothing, and only steps
	// clearly coarser than its own are an earlier save. Comparing with the
	// file's table, not with an IJG quality, keeps a program's own table
	// (cameras, Photoshop), shaped unlike IJG's, from reading as one.
	int GetJpegTrace(const unsigned char * gray, size_t width, size_t height, size_t stride, const int * ownTable = 0);
}

#endif//__adJpegTrace_h__
