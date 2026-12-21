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
#ifndef __adCodecQuality_h__
#define __adCodecQuality_h__

#include <cstddef>

#include "AntiDupl.h"

namespace ad
{
    // The quality a lossy WebP, AVIF or HEIC file was saved with, on the
    // scale of the format's usual encoder: cwebp's -q, avifenc's, and for
    // HEIC libheif's, whose quality is 100 less twice the HEVC QP. Read from
    // the quantiser in the file's headers, without decoding: a picture made
    // of tiles gives their mean, an animation its first picture. 1-100; 0
    // where the headers can't be followed. lossless: an AVIF file that
    // loses nothing. kind: for a lossy AVIF, AD_AVIF_MATRIX and
    // AD_AVIF_BLOCKS as its key frame's header has them; 0 otherwise.
    int GetCodecQuality(adImageType type, const unsigned char * data, size_t size, bool & lossless, int & kind);
}

#endif//__adCodecQuality_h__
