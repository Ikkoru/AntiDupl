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
#ifndef __adResdet_h__
#define __adResdet_h__

#include "adConfig.h"

namespace ad
{
	// A confidence at or over this, on an axis, names the size asked about.
	// On test pictures never resampled (drawn, photographed and old web
	// art), asked about sizes 1.25 to 4 times smaller than their own, it
	// named the size asked about on one axis or both about 0.7-1 % of the
	// time and on both 0.3-0.5 %; on kernel upscales of them it named the
	// source on both axes for about 80 % of those kept as PNG and 35 % of
	// those saved as JPEG afterwards.
	const float RESDET_NAMED = 0.6f;

	// A JPEG's 8-pixel blocks leave resdet traces at k/8 of its own size, so
	// a detection within 0.5 % of one counts only at this or over, where
	// false hits are about as rare as elsewhere at RESDET_NAMED. On test
	// JPEGs never resampled, asked about such a size on both axes, resdet's
	// confidence there was mostly 0.52-0.54, and with the grid it named the
	// size on both axes for 2.3 % at 0.7, 1.0 % at 0.75 and 0.5 % at 0.8;
	// of JPEGs blown up by such a factor, for 57 %, 42 % and 26 %.
	const float RESDET_ECHO_NAMED = 0.75f;

	// A grid strength at or over this, on an axis, names the size asked
	// about (TUpscaleEvidence::gridX). On the same test pictures never
	// resampled it named it on both axes for under 0.5 %. On kernel upscales
	// it named the source on both axes for 35-53 % of those blown up from a
	// JPEG under quality 70, 27-36 % at quality 70-84 and 10-14 % above,
	// whether saved as JPEG or PNG afterwards, and 1-12 % of those blown up
	// from a picture kept lossless.
	const float GRID_NAMED = 5.0f;

	// What a single picture tells of having been blown up from a given size.
	struct TUpscaleEvidence
	{
		// resdet's confidence (github.com/0x09/resdet, libresdet) that the
		// picture was blown up from width across and from height down: its
		// strongest detection within 2 % of each, 0 for none. resdet finds
		// the sizes whose spectrum a resize left a trace at, from the zero
		// crossings in the DCT of the picture's rows and columns; it reports
		// nothing under about 0.55.
		float namedX, namedY;
		// The detection named lies on a JPEG block trace (RESDET_ECHO_NAMED).
		bool echoX, echoY;
		// How strongly the 8-pixel blocks of a JPEG at width x height show in
		// the picture, across and down: a JPEG blown up by f repeats its
		// block edges every 8f pixels, a spacing the picture's own blocks
		// never have. The spectrum of the mean absolute second difference
		// between neighbouring columns (rows) at 1/(8f) and its next two
		// harmonics, over the median of the spectrum around each, those
		// harmonics left out that fall on the picture's own 8-pixel blocks.
		float gridX, gridY;
	};

	// The evidence for bgra having been blown up from width x height.
	//
	// jpeg: the file is a JPEG, whose detections on its own block traces
	// count only from RESDET_ECHO_NAMED. Its luma for resdet is BT.601's, as
	// a JPEG stores it; other files take the mean of their colour channels.
	// Both as resdet's own program reads them, with which RESDET_NAMED was
	// measured. The grid is measured on BT.601 luma.
	//
	// Takes 8 bytes per pixel of the picture: its luma and resdet's
	// coefficients, as floats.
	void UpscaleSource(const TView & bgra, bool jpeg, double width, double height, TUpscaleEvidence & evidence);

	// libresdet's version, for the About window.
	const char * ResdetVersion();
}

#endif//__adResdet_h__
