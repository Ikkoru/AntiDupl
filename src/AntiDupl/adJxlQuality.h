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
    // frame's header and table of contents, and of the first frame that is
    // shown the start of its sections: a VarDCT frame's quantiser, a
    // modular frame's trees and transforms. What is told is about that
    // frame.
    //
    // plan/tools/jxl_header.py is the same reader in Python, and names what
    // each figure was measured on.
    struct TJxlQuality
    {
        // Jpeg: a JPEG's own coefficients, recompressed without further
        // loss. Lossy: XYB colour, a VarDCT frame, a frame or one of its
        // extra channels stored smaller than the picture, or a modular
        // frame whose trees divide values or whose palette holds
        // differences. Lossless: a modular frame without XYB that shows
        // none of these; pixels changed before coding would not show, nor
        // does libjxl's lossy mode without squeeze at its fastest efforts.
        // Unknown: not XYB, and no frame header was reached, the frame's
        // trees could not all be read, or its channels are squeezed under
        // a tree that treats them all alike, which libjxl's fastest efforts
        // write for lossy files and for lossless progressive ones.
        enum TStorage { Unknown, Lossless, Lossy, Jpeg };
        TStorage storage;
        // The frame is modular.
        bool modular;
        // A lossy frame: the distance the encoder was asked for (cjxl -d),
        // worked back from a VarDCT frame's quantiser, or from the numbers
        // a modular frame's trees multiply by and the units of its LF
        // weights; 0 when it was not read or there is none (noDistance).
        double distance;
        // The distance is the encoder's setting, to its rounding: the
        // quantiser's global scale gives it on its own, as libjxl sets it
        // where it does not search for the quantisation; or the global
        // scale is at its cap, or a modular frame's largest multiplier
        // allows it, and one round setting lies in the range that leaves.
        // Otherwise the distance comes from the LF quantiser through each
        // curve a libjxl version is known to use that fits the frame, and
        // is their geometric mean, each weighted by how well it fits.
        bool exact;
        double distanceLow, distanceHigh;
        // A modular frame with a distance: the distance of a VarDCT frame
        // that measures the same, which is what compares with other files'
        // distances; 0 where none is known (a frame without squeeze).
        double vardctDistance;
        // Why a lossy VarDCT frame whose quantiser was read has no
        // distance: the distance is libjxl's scale for XYB pictures, so a
        // frame without XYB has none, nor has one no libjxl would have
        // written.
        enum TNoDistance { NoReason, NotXyb, NotLibjxl };
        TNoDistance noDistance;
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
