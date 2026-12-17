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
#ifndef __adAlign_h__
#define __adAlign_h__

#include <cstddef>
#include <cstdint>
#include <memory>
#include <vector>

#include "adKeypoints.h"

// Finding the same picture in two images whatever their framing: a crop, a
// wider canvas, another scale, a mirrored or turned copy. Keypoints
// (adKeypoints.h) give a rough transform, patches compared between the two
// images make it exact to a fraction of a pixel. Depends on nothing else in
// the core: plain byte planes in and out.
namespace ad
{
    // x' = a*x + b*y + c, y' = d*x + e*y + f
    struct TAffine
    {
        double a, b, c, d, e, f;

        // This one after other: x -> this(other(x)).
        TAffine After(const TAffine & other) const;
        TAffine Inverse() const;
        double Scale() const; // the square root of the area's change
        bool Mirrors() const { return a * e - b * d < 0; }
    };

    struct TBox
    {
        ptrdiff_t left, top, right, bottom;

        ptrdiff_t Width() const { return right - left; }
        ptrdiff_t Height() const { return bottom - top; }
    };
    //-------------------------------------------------------------------------
    // Picks the images worth aligning with one, without looking at every
    // pair: the keypoints of all images are filed under bits of their
    // descriptions, in a few tables, each under other bits. Two images are
    // candidates when some keypoints filed together have nearly the same
    // whole description and agree on one scale, turn and shift between the
    // images, over more than a spot of either (a logo or a signature).
    // Built once from all the images, numbered in the order given; safe to
    // search from many threads then.
    class TKeypointIndex
    {
    public:
        typedef std::shared_ptr<const TKeypoints> TKeypointsPtr;

        struct THit
        {
            uint32_t image;
            uint16_t own, other; // the keypoint of the image searched for, and of this one
        };

        // A key more than entriesPerKey keypoints share says nothing about
        // any of them, and counts for none.
        TKeypointIndex(size_t entriesPerKey) : m_entriesPerKey(entriesPerKey), m_keyBits(0), m_numberBits(0) {}

        // images: of no more keypoints than maxCount each.
        void Build(const std::vector<TKeypointsPtr> & images, size_t maxCount);

        // The candidates for an image among those numbered after it, as it
        // is or mirrored: each pair is found once, from its first image.
        // hits is room kept between calls.
        void Find(size_t image, bool mirrored, std::vector<uint32_t> & images, std::vector<THit> & hits) const;

        // The most memory an index of so many images, with up to so many
        // keypoints each, takes once built.
        static size_t Bytes(size_t images, size_t keypointsPerImage);

    private:
        static size_t KeyBits(size_t keypoints);
        size_t Key(const uint64_t * bits, size_t table) const;

        size_t m_entriesPerKey, m_keyBits, m_numberBits;
        std::vector<TKeypointsPtr> m_images;
        // A key's entries are m_entries[m_starts[key]] up to the next key's
        // start, in the images' order: an image's number above its
        // keypoint's, which takes m_numberBits.
        std::vector<uint64_t> m_starts; // per table and key, plus one
        std::vector<uint32_t> m_entries;
    };

    // The transform from one set's picture to the other's: scale, turn and
    // shift, with mirrored a mirroring before them. False when too few
    // matched keypoints agree on one. pAgreement, which may be NULL, gets
    // how many do and the share of the overlap they spread over.
    struct TAgreement
    {
        size_t inliers;
        double spread;
    };
    bool FindTransform(const TKeypoints & from, const TKeypoints & to, bool mirrored, TAffine & transform, TAgreement * pAgreement);

    // Which of the eight ways to turn and mirror a picture a transform is
    // nearest to, and how far from it it turns, in radians: quarter turns
    // clockwise, after a mirroring left to right.
    void NearestTurn(const TAffine & transform, int & quarters, bool & mirrored, double & rest);

    // The seconds FindTransform takes on a pair of so many keypoints each,
    // per pair, with threads pairs matched at once on as many threads: its
    // time depends on the counts alone, so random descriptions measure it.
    double MatchingSeconds(size_t keypoints, size_t threads);

    // Makes a transform from fixed's pixels to moving's exact: patches with
    // texture in fixed are sought in moving, and those that agree give the
    // correction, so what differs between the two doesn't pull it aside.
    void RefineTransform(const uint8_t * fixed, size_t fixedWidth, size_t fixedHeight, ptrdiff_t fixedStride,
        const uint8_t * moving, size_t movingWidth, size_t movingHeight, ptrdiff_t movingStride, TAffine & transform);

    // The largest box of fixedWidth x fixedHeight pixels the transform takes
    // inside movingWidth x movingHeight; empty when there's none.
    TBox OverlapBox(const TAffine & transform, size_t fixedWidth, size_t fixedHeight,
        size_t movingWidth, size_t movingHeight);

    // Each pixel (x, y) of dst takes moving's value at transform(x, y),
    // bicubic: bilinear sampling blurs, and Butteraugli sees that as a
    // difference. Byte channels, interleaved; the edges repeat.
    void WarpBicubic(const uint8_t * moving, size_t movingWidth, size_t movingHeight, ptrdiff_t movingStride,
        size_t channels, const TAffine & transform, uint8_t * dst, size_t dstWidth, size_t dstHeight, ptrdiff_t dstStride);

    // How two pictures of one size, laid over each other up to a fraction
    // of a pixel, still lie apart: fixed(x, y) is nearest laid(shift(x, y)),
    // x and y counted from (left, top). BGR bytes. A least-squares step over
    // every pixel, a change of brightness and contrast taken off with it
    // and large differences, an edit's, held back: far finer than the
    // patches of RefineTransform. Returns the mean difference of the two as
    // they lie, brightness and contrast taken off, in grey levels; negative
    // where the pictures hold too little to tell.
    double ResidualShift(const uint8_t * laid, ptrdiff_t laidStride, const uint8_t * fixed, ptrdiff_t fixedStride,
        size_t width, size_t height, double left, double top, TAffine & shift);
    //-------------------------------------------------------------------------
}
#endif//__adAlign_h__
