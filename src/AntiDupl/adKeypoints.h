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
* OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
* SOFTWARE.
*/
#ifndef __adKeypoints_h__
#define __adKeypoints_h__

#include <cstddef>
#include <cstdint>
#include <vector>

// Finding places in a picture that another copy of it shows again whatever
// its size and turn, and describing what is around them. Depends on nothing
// else in the core: a plain byte plane in.
namespace ad
{
    const size_t KEYPOINT_WORDS = 2; // 128 bits describe a keypoint
    const size_t KEYPOINT_BLOCK = 8; // keypoints whose descriptions are stored together

    //-------------------------------------------------------------------------
    struct TKeypoints
    {
        size_t width, height; // of the picture they were found on
        // Positions in steps of unit, from the picture's corner (-0.5 in
        // pixel centres): an image keeps its keypoints for the whole
        // search, and 16 bits hold them to a sixteenth of a pixel on any
        // copy up to 4096 pixels long, coarser on longer ones only.
        std::vector<uint16_t> x, y;
        float unit;
        // How large what a keypoint marks is, in steps of a sixteenth of a
        // doubling from half a pixel, and which way its brightness rises,
        // in 256ths of a turn from x towards y: two matched keypoints give
        // the scale and the turn between their pictures by themselves.
        std::vector<uint8_t> size, direction;
        // The descriptions in blocks of KEYPOINT_BLOCK keypoints: for each
        // of a description's four 32-bit words, that word of the block's
        // keypoints side by side, so that matching compares one
        // description with a whole block at once. The last block is padded.
        std::vector<uint32_t> words;

        TKeypoints() : width(0), height(0), unit(1) {}
        size_t Size() const { return x.size(); }
        float X(size_t i) const { return x[i] * unit - 0.5f; }
        float Y(size_t i) const { return y[i] * unit - 0.5f; }
        // Keypoint i's description as KEYPOINT_WORDS 64-bit words.
        void Description(size_t i, uint64_t * bits) const;
        // Stores descriptions given as KEYPOINT_WORDS words each, one per
        // keypoint, in the blocks.
        void SetDescriptions(const std::vector<uint64_t> & bits);

        // The memory each keypoint takes, for estimates.
        static const size_t BYTES_PER_POINT = 2 * sizeof(uint16_t) + 2 * sizeof(uint8_t) + KEYPOINT_WORDS * sizeof(uint64_t);
    };
    //-------------------------------------------------------------------------
    // Up to maxCount keypoints, dealt out over the picture: the strongest of
    // each part of it first, so that a crop of a quiet corner has some too.
    void FindKeypoints(const uint8_t * gray, size_t width, size_t height, ptrdiff_t stride,
        size_t maxCount, TKeypoints & keypoints);

    // The description a keypoint gets in the picture mirrored left to right.
    void MirrorDescription(const uint64_t * bits, uint64_t * mirrored);

    // Whether the processor and Windows let a program use AVX2.
    bool HasAvx2();
    //-------------------------------------------------------------------------
}
#endif//__adKeypoints_h__
