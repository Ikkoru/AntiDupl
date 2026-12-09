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

	// resdet's confidence (github.com/0x09/resdet, libresdet) that a
	// picture was blown up from width across and from height down: its
	// strongest detection within 2 % of each, 0 for none. resdet finds the
	// sizes whose spectrum a resize left a trace at, from the zero crossings
	// in the DCT of the picture's rows and columns; it reports nothing under
	// about 0.55.
	//
	// jpeg: the file is a JPEG, whose 8-pixel blocks leave traces at k/8 of
	// its own size; detections within 0.5 % of those are dropped, so a JPEG
	// can't be named blown up by exactly 8/7, 4/3, 8/5, 2, 8/3, 4 or 8. Its
	// luma is BT.601's, as a JPEG stores it; other files take the mean of
	// their colour channels. Both as resdet's own program reads them, with
	// which RESDET_NAMED was measured.
	//
	// Takes 8 bytes per pixel of the picture: its luma and resdet's
	// coefficients, as floats.
	void UpscaleSource(const TView & bgra, bool jpeg, double width, double height, float & namedX, float & namedY);

	// libresdet's version, for the About window.
	const char * ResdetVersion();
}

#endif//__adResdet_h__
