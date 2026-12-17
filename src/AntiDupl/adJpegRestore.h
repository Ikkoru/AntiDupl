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
#ifndef __adJpegRestore_h__
#define __adJpegRestore_h__

#include <vector>

namespace ad
{
	// What a network that removes JPEG artifacts needs of the file beyond
	// its picture, and what its output is checked against: a JPEG stores
	// each 8 x 8 block's frequencies as whole numbers of its tables' steps,
	// so each lay within half a step of what is stored.
	struct TJpegCoefficients
	{
		struct TComponent
		{
			size_t blocksWide, blocksHigh; // of 8 x 8 stored samples
			size_t spanX, spanY;           // picture pixels a stored sample spans
			double steps[64];              // row by row, the lowest frequency first
			std::vector<short> values;     // blocks row by row, 64 each, in the steps' order
		};
		size_t width, height;
		std::vector<TComponent> components; // Y, or Y, Cb and Cr
	};

	// The coefficients of a grey or YCbCr JPEG whose brightness is stored at
	// full resolution; false for any other file, or an unreadable one.
	bool ReadCoefficients(const unsigned char * data, size_t size, TJpegCoefficients & jpeg);

	// The picture as libjpeg decodes it, 3 bytes a pixel (R, G, B), width *
	// height of them.
	bool DecodeRgb(const unsigned char * data, size_t size, size_t width, size_t height, unsigned char * rgb);

	// The quality whose standard luma table is nearest to the file's.
	int NearestQuality(const TJpegCoefficients & jpeg);

	// The file's brightness as a decoder's grey output, width * height bytes.
	void LumaPlane(const TJpegCoefficients & jpeg, unsigned char * luma);

	// The picture a network restored, as B, G, R, 255 bytes: its brightness
	// from luma (0 to 1), its colour from rgb (the colour network's R, G and
	// B planes one after the other, 0 to 1), whose own brightness is dropped.
	// A grey file takes luma alone, and rgb may be NULL.
	//
	// hold moves the picture to the nearest one an encoder would turn into
	// the file's coefficients: each plane is taken at the resolution the file
	// stores, its frequencies are clamped to within half a step of the stored
	// ones, and the change is spread over the pixels each sample spans. So
	// colour detail finer than the file stores stays as the network gave it.
	void RestoredPicture(const TJpegCoefficients & jpeg, const float * luma, const float * rgb, bool hold,
		unsigned char * bgra, size_t stride);
}

#endif//__adJpegRestore_h__
