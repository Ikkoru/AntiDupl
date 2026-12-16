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
#ifndef __adExplain_h__
#define __adExplain_h__

#include "adConfig.h"

namespace ad
{
    // Making one image of a pair look like the other by what a program
    // that saves a copy does to a picture: reducing it with some filter,
    // blurring or sharpening it, shifting its colours a little. What is
    // left of the difference after that is not explained by copying.
    // Every view is B, G, R bytes.
    //-------------------------------------------------------------------------
    // The filters a larger copy may have been reduced with.
    enum TReduceFilter
    {
        REDUCE_AREA, // each pixel the mean of what it covers
        REDUCE_LANCZOS,
        REDUCE_NEAREST, // the pixel under each output pixel's centre
        REDUCE_NEAREST_CORNER, // the pixel under its top left corner
        REDUCE_POINT, // bilinear between the four nearest pixels, nothing averaged first
        REDUCE_LINEAR_LIGHT, // Lanczos on light instead of on sRGB values
        REDUCE_FILTER_COUNT
    };

    // src at dst's size.
    void Reduce(const TView & src, TView & dst, TReduceFilter filter);

    // out = m * (b, g, r, 1)
    struct TColourFit
    {
        double m[3][4];
    };

    // The colour change that takes src nearest dst, of the same size; false
    // when the images are too small to fit one, or the fit is further from
    // no change than a copy's is (EXPLAIN_COLOUR_* in adConfig.h): a change
    // of hue or a tint is a difference to keep.
    bool FitColour(const TView & src, const TView & dst, TColourFit & fit);
    void ApplyColour(const TView & src, const TColourFit & fit, TView & dst);

    // src through the filter that takes it nearest dst, of the same size:
    // one EXPLAIN_KERNEL square kernel of sum 1 for each of the luma and
    // the two chroma planes, fitted by least squares. Returns the luma
    // fit's error in levels; with pFiltered NULL only that is computed.
    // src may hold EXPLAIN_RIM more pixels than dst on every side, what the
    // picture shows around it, which the kernels then read; without them
    // its edge pixels repeat.
    double FitFilters(const TView & src, const TView & dst, TView * pFiltered);
    //-------------------------------------------------------------------------
}
#endif//__adExplain_h__
