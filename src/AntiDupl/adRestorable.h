/*
* AntiDupl.NET Program (http://ermig1979.github.io/AntiDupl).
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
* OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
* SOFTWARE.
*/
#ifndef __adRestorable_h__
#define __adRestorable_h__

#include <cstddef>

namespace ad
{
	// What a JPEG is worth once a restorer has undone what it can of the
	// compression's damage: the quality of a plain 4:4:4 JPEG of the same
	// picture that is as close to the original, 1 to 100. Estimated from
	// the file's stored coefficients, without decoding it, by models fitted
	// on files that were restored and measured: sets of decision trees and a
	// small network, their answers averaged (plan/tools/restorable.py).
	// It can be less than quality, the file's own number, for a file that
	// is worth less than its number to begin with: one with fewer colour
	// samples, or one whose table is not libjpeg's.
	//
	// standard: the brightness table is libjpeg's for that quality
	// (adCompression.h). With another, quality is only the number whose
	// table lies nearest, and says little of the picture where the encoder
	// spreads the loss its own way (jpegli, guetzli).
	//
	// own: what the file is worth as it is, on the same scale: quality
	// where the colour is stored whole and the table is libjpeg's or the
	// picture grey, an estimate of its own with another table or with a
	// half or a quarter of the colour samples, 0 for any other layout. The
	// worth restored is never under it.
	//
	// low, high: the bounds the worth restored lies between for nine files
	// in ten, by models fitted to the measured worths' 5th and 95th
	// percentiles. They say how far the estimate can be trusted
	// for this file: a mark that compares two worths compares the bounds.
	// low is never over the estimate or under own, high never under the
	// estimate.
	//
	// 0, and 0 for own, low and high, for a file the estimate does not
	// read: not a grey or YCbCr JPEG of 8 bits with its brightness at full
	// size, or damaged.
	int GetRestoredQuality(const unsigned char * data, size_t size, int quality, bool standard, int & own, int & low, int & high);

	// The models' inputs for the file, RESTORABLE_FEATURES of them, in the
	// order of restorable.py's FEATURES; false as GetRestoredQuality's 0.
	const int RESTORABLE_FEATURES = 30;
	bool GetRestorableFeatures(const unsigned char * data, size_t size, double * features);
}

#endif//__adRestorable_h__
