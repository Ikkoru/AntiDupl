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
#ifndef __adLossyTrace_h__
#define __adLossyTrace_h__

#include <cstddef>

namespace ad
{
	// Whether an image's pixels look as if they went through a lossy WebP
	// (or, less surely, an AVIF) save, whatever its format now: a PNG
	// converted from a WebP holds the WebP's pixels. A hint, never a
	// measurement: a learned detector's score, which names no quality and
	// is sometimes wrong both ways.
	//
	// The image is cut into 224 px patches from its top left corner; flat
	// ones are left out and of the rest at most TRACE_PATCHES_MAX, evenly
	// spread, are read. Per patch, 68 statistics of the luma and both
	// chroma planes (the steps between neighbouring pixels by position
	// modulo 16, where a codec's block grid shows at any phase; how many
	// steps are small; the residual's spectrum; signs of resampling) go
	// through boosted decision trees trained on copies of pictures with a
	// known history (adLossyTraceModel.inl). The image's score is the mean
	// of its patches' scores.
	//
	// What it does not see: a JPEG history (adJpegTrace.h reads that one),
	// most of a WebP history after a later JPEG save, a codec it was not
	// trained on, an image under one patch.
	//
	// data: 3 or 4 bytes a pixel (pixelSize), blue or red first; a fourth
	// byte is not read, so an image with transparency is passed as it is
	// shown. False when the image holds no patch: score is then untouched.
	bool GetLossyScore(const unsigned char * data, size_t width, size_t height, size_t stride,
		size_t pixelSize, bool blueFirst, double & score);

	// The score as the image's record holds it (TImageInfo::lossyTrace):
	// 100 times the score where it is over LOSSY_TRACE_SCORE_MIN, 0 where
	// it is not or the image holds no patch.
	int GetLossyTrace(const unsigned char * data, size_t width, size_t height, size_t stride,
		size_t pixelSize, bool blueFirst);

	// What the record holds instead where the image's very colours prove
	// the save (adWebpColors.h): more than any score comes to.
	const int LOSSY_TRACE_PROVEN = 1000000;

	// The score over which an image counts as having the trace: on the
	// detector's own test, where every picture was scored by a model that
	// had seen neither it nor its artist, 1 in 100 of the pictures without
	// a WebP or AVIF history scored higher (JPEGs and filtered pictures
	// among them).
	const double LOSSY_TRACE_SCORE_MIN = 1.506;
	// And the one 1 in 1000 of them exceeded: over it the trace is told as
	// sure, under it as a guess (CoreImageInfo, LOSSY_TRACE_SURE).
	const double LOSSY_TRACE_SCORE_SURE = 3.158;

	// The patches an image is read by, as both detectors here take them, and
	// the network that looks for AI upscales outside the core does: from its
	// top left corner, flat ones left out, evenly thinned. patches holds
	// TRACE_PATCHES_MAX; returns how many there are, 0 for an image under
	// one patch.
	const size_t TRACE_PATCH = 224, TRACE_PATCHES_MAX = 64;
	struct TTracePatch
	{
		unsigned int left, top;
	};
	size_t GetTracePatches(const unsigned char * data, size_t width, size_t height, size_t stride,
		size_t pixelSize, bool blueFirst, TTracePatch * patches);

	// Whether an image looks blown up, by itself: other trees over the same
	// statistics, trained on pictures enlarged by kernels and by AI
	// upscalers against ones that never were (adUpscaleTraceModel.inl). A
	// high score says little, since too many genuine pictures reach one; a
	// low one does: UPSCALE_SCORE_ORIGINAL or less is what 1 in 100 of the
	// pictures enlarged 1.4 times or more scored, and half of the genuine
	// ones. It says the picture was not blown up, not that this is the size
	// it was made at: a reduction scores as low.
	bool GetUpscaleScore(const unsigned char * data, size_t width, size_t height, size_t stride,
		size_t pixelSize, bool blueFirst, double & score);

	const double UPSCALE_SCORE_ORIGINAL = -1.828;
}

#endif//__adLossyTrace_h__
