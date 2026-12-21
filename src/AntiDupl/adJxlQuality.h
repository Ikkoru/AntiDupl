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
#ifndef __adJxlQuality_h__
#define __adJxlQuality_h__

#include <cstddef>

namespace ad
{
    // How a JPEG XL file stores its picture, read from its headers without
    // decoding a pixel: the container's boxes, the image header, each
    // frame's header and table of contents, and for a VarDCT frame the
    // quantiser at the start of its first section. What is told is about
    // the first frame that is shown.
    //
    // plan/tools/jxl_header.py is the same reader in Python, and names what
    // each figure was measured on.
    struct TJxlQuality
    {
        // Jpeg: a JPEG's own coefficients, recompressed without further
        // loss. Lossy: XYB colour or a VarDCT frame. Lossless: a modular
        // frame without XYB; the headers of a file made with a lossy
        // palette, or from pixels quantised before coding, say the same.
        // Unknown: not XYB, and no frame header was reached.
        enum TStorage { Unknown, Lossless, Lossy, Jpeg };
        TStorage storage;
        // The frame is modular: a lossy one then has no distance.
        bool modular;
        // A lossy VarDCT frame: the distance the encoder was asked for
        // (cjxl -d), worked back from the quantiser; 0 when it was not
        // read.
        double distance;
        // The quantiser's global scale gives the distance on its own, as
        // libjxl sets it where it does not search for the quantisation.
        // Otherwise the distance comes from the LF quantiser through each
        // curve a libjxl version is known to use that fits the frame, and
        // is the geometric mean of the smallest and the largest.
        bool exact;
        double distanceLow, distanceHigh;
        // 1, 2, 4 or 8: the frame holds the picture at 1/n of its size.
        int upsampling;
        // Jpeg: the libjpeg qualities whose tables start with the file's
        // DC steps; 0, 0 when none does or the steps were not read. The
        // other 63 steps of each table are not in the headers.
        int jpegQualityLow, jpegQualityHigh;
        // Jpeg: the DC steps of the luminance and the Cb table; 0 when not
        // read.
        int jpegLumaStep, jpegChromaStep;
        // Jpeg: the chroma layout as TCompression::chroma has it
        // (adCompression.h): 11 for 4:4:4, 21, 12, 22; 10 for a picture of
        // one component and where the frame header was not reached.
        int chroma;
        // The reader got to the end of the last frame without meeting
        // anything it could not follow. Where it is false, what was read
        // before that point still stands.
        bool followed;
    };

    // Never throws and never reads outside data, whatever the bytes.
    TJxlQuality GetJxlQuality(const unsigned char * data, size_t size);
}

#endif//__adJxlQuality_h__
