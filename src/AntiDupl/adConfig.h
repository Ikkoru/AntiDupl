/*
* AntiDupl.NET Program (http://ermig1979.github.io/AntiDupl).
*
* Copyright (c) 2002-2023 Yermalayeu Ihar.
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
#ifndef __adConfig_h__
#define __adConfig_h__

#include "AntiDupl.h"

#include <windows.h>
#include <tchar.h>
#include <math.h>
#include <memory.h>

#include <vector>
#include <map>
#include <set>
#include <list>
#include <queue>
#include <string>
#include <sstream>
#include <iostream>
#include <exception>
#include <algorithm>
#include <limits>

//#define AD_PERFORMANCE_TEST_ENABLE
//#define AD_LOGGER_ENABLE
//#define AD_DUMP_ENABLE
#define AD_TURBO_JPEG_ENABLE

#include "adSimd.h"

namespace ad
{
    //-------------------------------------------------------------------------

    typedef adInt8 TInt8;
    typedef adInt16 TInt16;
    typedef adInt32 TInt32;
    typedef adInt64 TInt64;

    typedef adUInt8 TUInt8;
    typedef adUInt16 TUInt16;
    typedef adUInt32 TUInt32;
    typedef adUInt64 TUInt64;

    typedef adChar TChar;
    typedef adSize TSize;

    typedef adStateType TStateType;
    typedef adImageType TImageType;
    typedef adResultType TResultType;
    typedef adDefectType TDefectType;
    typedef adTransformType TTransformType;
    typedef adHintType THintType; 
    typedef adSortType TSortType;
    typedef adThreadType TThreadType;

	typedef std::basic_stringstream<adChar, std::char_traits<adChar>, std::allocator<adChar> > TStringStream;

    typedef Simd::View<Simd::Allocator> TView;
	typedef Simd::Point<ptrdiff_t> TPoint;

    //-------------------------------------------------------------------------

    const TUInt32 DENOMINATOR = 100;
    const TUInt32 PIXEL_MAX_DIFFERENCE = 0xFF;
    const TUInt32 FAST_IMAGE_SIZE = 4;
    const size_t FAST_DATA_SIZE = FAST_IMAGE_SIZE*FAST_IMAGE_SIZE;
    const int SHIFT_COARSE_FACTOR = 6;               //admissible threshold excess at the coarse stage of the shift compensation search
    const TUInt8 JPEG_FILE_MARKER = 0xFF;
    const TUInt8 JPEG_FILE_MARKER_END = 0xD9;
    const TInt32 RATIO_THRESHOLD_DIFFERENCE = 1;
    const TUInt32 AUTO_DELETE_DIFFERENCE_FACTOR = 2;
    const TUInt32 AUTO_DELETE_DIFFERENCE_MAX = TUInt32(DENOMINATOR*0.050);
    const double ADDITIONAL_DIFFERENCE_FOR_DIFFERENT_CRC32 = 0.000001;
    // The least difference of images whose decoded pixels differ: their
    // reduced images can be equal, which would give 0.
    const double MIN_DIFFERENCE_OF_DIFFERENT_PIXELS = 0.0001;
    // Two names of one file: below every real difference, so the pair sorts
    // first. The program shows it as HL (DifferenceFormat).
    const double HARD_LINK_DIFFERENCE = -1;
    const TUInt32 D0_SEARCHED_FILE_NUMBER_MAX = 1000;
    const TUInt32 D1_SEARCHED_FILE_NUMBER_MAX = 10000;
    const TUInt32 D3_THRESHOLD_DIFFERENCE_MAX = TUInt32(DENOMINATOR*0.100);
    const TUInt32 D3_MAX_RANGES_STEP = TUInt32(DENOMINATOR*0.010);
    const TUInt32 INITIAL_REDUCED_IMAGE_SIZE = 256;
    const TUInt32 REDUCED_IMAGE_SIZE_MIN = 16;
    // The colour thumbnail the local colour comparer reads: COLOR_IMAGE_SIZE
    // square, B, G, R bytes, compared in COLOR_BLOCK_SIZE square blocks.
    const size_t COLOR_IMAGE_SIZE = 64;
    const size_t COLOR_BLOCK_SIZE = 4;
    const size_t COLOR_DATA_SIZE = COLOR_IMAGE_SIZE*COLOR_IMAGE_SIZE*3;
    // Butteraugli scores only the pairs whose local colour difference is
    // within this many percent. Wide on purpose: a copy reduced to a
    // quarter or less of a small picture is over 10 % on the 64 px
    // thumbnail and still a copy to Butteraugli, while pictures that are
    // not the same one are rarely within 20 %.
    const double BUTTERAUGLI_CANDIDATE_THRESHOLD = 20.0;
    // Within that threshold a blank page still sits next to a pale sketch on
    // paper of its colour, which is no copy of it. Butteraugli scores no
    // pair of a picture of one colour (every channel of its colour
    // thumbnail within BLANK_COLOR_RANGE_MAX levels) and a picture that
    // clearly is not (some channel spread over more than
    // DRAWN_COLOR_RANGE_MIN levels). The gap between the two keeps the
    // pairs of two nearly blank pictures: a copy's thumbnail differs from
    // its original's by a few levels, never by the gap.
    const int BLANK_COLOR_RANGE_MAX = 4;
    const int DRAWN_COLOR_RANGE_MIN = 16;
    const TInt32 BUTTERAUGLI_SIZE_DEFAULT = 768;
    const TInt32 BUTTERAUGLI_SIZE_MIN = 128;
    const TInt32 BUTTERAUGLI_SIZE_MAX = 2048;
    // The brightness of white, in nits, Butteraugli judges a pair as seen at.
    // At libjxl's default, 80 (sRGB's reference), the eye it models hardly
    // tells near-black shades apart, so two different dark pictures score
    // like copies of one. At 400, a bright monitor, copies and other pictures
    // separate well on pairs judged by hand, dark ones included.
    const float BUTTERAUGLI_INTENSITY_TARGET = 400.0f;
    // Images decoded at the working size are kept during a search, up to
    // ButteraugliCachePercent of the memory free when it starts and, when
    // ButteraugliCacheSize isn't 0, at most that many MB: an image compared
    // with many others is decoded once while they fit.
    const TInt32 BUTTERAUGLI_CACHE_SIZE_DEFAULT = 0; // no limit in MB
    // The share of the free physical memory at the search's start the
    // images may take, in percent (the advanced option
    // ButteraugliCachePercent).
    const TInt32 BUTTERAUGLI_CACHE_PERCENT_DEFAULT = 50;
    const TInt32 BUTTERAUGLI_CACHE_PERCENT_MIN = 1;
    const TInt32 BUTTERAUGLI_CACHE_PERCENT_MAX = 90;
    // When Windows doesn't say how much memory is free.
    const TInt32 BUTTERAUGLI_CACHE_SIZE_DEFAULT_FALLBACK = 512;
    // Whatever the limits, the images give way while the free physical
    // memory is under the smaller of these: others need it more.
    const TUInt64 BUTTERAUGLI_FREE_MEMORY_MIN = TUInt64(1) << 30;
    const TUInt64 BUTTERAUGLI_FREE_MEMORY_SHARE = 10; // percent of all
    const TInt32 BUTTERAUGLI_CACHE_SIZE_MIN = 0;
    const TInt32 BUTTERAUGLI_CACHE_SIZE_MAX = 99999;
    // Part of the stored scores' key: a change to how a score is computed
    // (the working images, the metric) makes the stored ones stale.
    const TUInt32 BUTTERAUGLI_SCORE_VERSION = 3;
    // The aligned search (adAlign.h), at one of these levels: keypoints are
    // found on a grey copy of about area pixels, whatever the shape (a long
    // strip keeps a width to find them in, which a limit on the longest
    // side wouldn't leave), up to keypointsMax of them. A higher level finds
    // smaller crops: a crop covers more pixels of a larger copy, and so more
    // keypoints. Every image's keypoints and their index stay in memory for
    // the whole search, so each level takes more of it per image; the
    // setting's Auto picks the highest that fits that and the time limit
    // (TButteraugliStore::ChooseLevel).
    struct TAlignLevel
    {
        size_t area, keypointsMax;
    };
    const TAlignLevel ALIGN_LEVELS[] = {
        { 2048*1536, 1000 },
        { 2048*1536, 2000 },
        { 2048*1536, 4000 },
        { 2048*1536, 8000 },
    };
    const size_t ALIGN_LEVEL_COUNT = sizeof(ALIGN_LEVELS) / sizeof(ALIGN_LEVELS[0]);
    // The aligned search's time limit by default, in minutes.
    const TInt32 ALIGN_TIME_LIMIT_MINUTES = 15;
    // For the estimate of the time. One image's own work before the
    // aligning, in seconds of one thread, as measured on a 24-thread machine
    // (an i9-12900KF): finding the keypoints is nearly all of it, and takes
    // the same however many are kept.
    const double ALIGN_IMAGE_SECONDS = 1.4;
    // And what a pair of images takes on average, in times of matching all
    // their keypoints: most pairs share nothing in the index, a few are
    // aligned.
    const double ALIGN_PAIR_WORK = 0.015;
    // Aligned scores are kept by their level's place in ALIGN_LEVELS: a
    // change to a level's values takes a new ALIGNED_SCORE_VERSION.
    // What else the search holds per image beside its keypoints: the
    // keypoints' own structure and the maps that find them.
    const size_t ALIGN_IMAGE_OVERHEAD_BYTES = 320;
    // Auto leaves this much of the memory free at the search's start to
    // everything else, whichever is more: some programs fail rather than
    // wait once Windows starts moving memory to the page file.
    const size_t ALIGN_MEMORY_RESERVE_BYTES = size_t(1) << 30;
    const double ALIGN_MEMORY_RESERVE_SHARE = 0.1; // of all the memory
    // The decoded images' cache takes a share of the memory free, but gives
    // it back when memory runs low (TButteraugliStore's MemoryLow): Auto
    // leaves it no more than this, and the keypoints the rest. Counted
    // whole, its default half of the memory free left the keypoints none.
    const size_t ALIGN_CACHE_FLOOR_BYTES = size_t(512) << 20;
    // The line detail's own alignment of a pair (adLineDetail.cpp), apart
    // from the aligned search's levels: keypoints on a grey copy of about
    // this many pixels, up to this many.
    const size_t ALIGN_IMAGE_AREA = 512*384;
    const size_t ALIGN_KEYPOINTS_MAX = 500;
    // The keypoints a key of the index may hold before it says too little
    // about any of them. More find the crops of a picture a folder has many
    // copies of, and pass more unrelated pairs on to be aligned.
    const size_t ALIGN_INDEX_KEY_ENTRIES_MAX = 255;
    // Pairs that align however much they differ
    // (adCompareOptions::alignedPairs): the keypoints that must agree, and
    // the share of the overlap they must spread over. More than an alignment
    // itself takes, since no score confirms these. Two pictures that share a
    // logo, a panel or a frame still pass: the lines of the two must also
    // be alike over the whole overlap (TButteraugliStore::AlignedLikeness).
    const size_t ALIGN_PAIR_INLIERS_MIN = 10;
    const double ALIGN_PAIR_SPREAD_MIN = 0.1;
    const double ALIGN_PAIR_LIKENESS_MIN = 0.2;
    // A pair local colour lets through scores under this without needing
    // alignment: what alignment gains is worth a second score only above it.
    const double ALIGN_PLAIN_SCORE_MIN = 7.5;
    // Pairs share at least this share of the smaller image...
    const double ALIGN_OVERLAP_MIN = 0.5;
    // ...and a box at least this wide and high at the working size.
    const size_t ALIGN_BOX_SIDE_MIN = 32;
    // Above this scale the larger image is area-reduced before it is warped:
    // bicubic sampling alone aliases as it shrinks.
    const double ALIGN_REDUCE_SCALE = 1.02;
    // Two working images of one size whose fit moves no corner by this many
    // pixels are laid over each other as they are.
    const double ALIGN_IN_PLACE = 0.05;
    // Where a pair's marks are read, its transform is fitted again on the
    // files' pixels: so many times at most, until a step moves no corner by
    // a hundredth of a pixel; a step of more than a few pixels is a misfit.
    // A transform within the last of whole pixels is tried as whole pixels.
    const int ALIGN_FILE_PASSES = 4;
    const double ALIGN_FILE_STEP = 0.01;
    const double ALIGN_FILE_REACH = 8;
    const double ALIGN_FILE_WHOLE = 0.5;
    // Pixels at the working size a plain resize may be off by for the
    // highlighting not to bother aligning.
    const double ALIGN_STRETCH_TOLERANCE = 0.25;
    // Part of an aligned score's key, as BUTTERAUGLI_SCORE_VERSION is of all.
    const TInt32 ALIGNED_SCORE_VERSION = 4;
    // Part of the stored keypoints' file: a change to how keypoints are
    // found (ALIGN_LEVELS' values, the detector, the descriptions' layout)
    // makes the stored ones stale. They are kept by level's place in
    // ALIGN_LEVELS.
    const TUInt32 ALIGN_KEYPOINTS_VERSION = 3;
    // Stored scores and keypoints not used for this many days are dropped
    // when they are saved: those of files gone, or of folders not searched
    // since, so that the files don't grow without end.
    const TUInt32 BUTTERAUGLI_STORE_DAYS = 365;
    // A pair whose score is over the threshold, up to this many times it,
    // is scored again with one image made to look like the other by what
    // saving a copy does (adExplain.h): a copy reduced with another filter,
    // sharpened, or a little off in colour scores high for that alone.
    // Further above the threshold an explanation hardly ever brings a pair
    // under it, and each one costs several comparisons.
    const double BUTTERAUGLI_EXPLAIN_CAP = 3.0;
    // Part of an explained score's key, as BUTTERAUGLI_SCORE_VERSION is of
    // the file: a change to the explanation makes the stored ones stale.
    const TInt32 BUTTERAUGLI_EXPLAINED_VERSION = 2;
    // A pair in the results by its plain or its explained score also gets a
    // reading of where its difference sits (TButteraugliStore::Peak). A
    // pair whose plain score is at or under this gets none: a mark takes a
    // largest value further than this above the rest of the map, and of
    // the measured pairs none so low had one.
    const double BUTTERAUGLI_PEAK_FLOOR = 2.0;
    // Part of a reading's key, as BUTTERAUGLI_EXPLAINED_VERSION is of an
    // explained score's; both stay under 0x40, the bits over it tell the
    // kinds apart.
    const TInt32 BUTTERAUGLI_PEAK_VERSION = 2;
    // What two images of one size share bit for bit (adTiles.h): the tile's
    // side; its blocks' side, and the levels of brightness one of them spans
    // in a tile that counts, as a plain area is the same in any two files.
    const size_t TILE_SIZE = 64;
    const size_t TILE_BLOCK_SIZE = 8;
    const int TILE_DETAIL_RANGE = 16;
    // From this share of their tiles on, a pair in the results also gets
    // its largest difference read, which takes decoding both files: half the
    // picture untouched and a pixel clearly changed is an edit of a part.
    const double TILE_LARGEST_SHARE_MIN = 0.5;
    // Images that share this much of their tiles are a pair whatever their
    // difference (adCompareOptions::tilePairs).
    const double TILE_PAIR_SHARE_MIN = 0.2;
    // The filter fitted between two images: its side, the pixels it is
    // fitted on at most, the share of them left out of its second fit, and
    // what keeps the fit defined on a flat picture.
    const size_t EXPLAIN_KERNEL = 7;
    const size_t EXPLAIN_RIM = EXPLAIN_KERNEL / 2;
    const size_t EXPLAIN_SAMPLES = 60000;
    const double EXPLAIN_TRIM = 0.05;
    const double EXPLAIN_RIDGE = 1e-3;
    // The colour change a copy may have: each channel's gain, what it takes
    // from another channel, and its shift in levels. A copy 5 % brighter or
    // 15 % more saturated is within them, a change of hue is not.
    const double EXPLAIN_COLOUR_GAIN_MIN = 0.80;
    const double EXPLAIN_COLOUR_GAIN_MAX = 1.25;
    const double EXPLAIN_COLOUR_MIX_MAX = 0.15;
    const double EXPLAIN_COLOUR_OFFSET_MAX = 20.0;
    // Transparency shown: when could an opaque image be a copy of one with
    // transparency, its transparent area filled with one colour
    // (TImageComparer::UniformFill). Pixels of the colour thumbnail count as
    // transparent below UNIFORM_FILL_COVERAGE_PERCENT coverage and as opaque
    // above 100 minus it. The transparent ones must make
    // UNIFORM_FILL_AREA_PERCENT of the thumbnail at least, and so must the
    // visible ones: the opaque pixels, or, where those are too few (thin
    // lines, a picture transparent all over), all that are not transparent.
    // The opaque image under the transparent pixels may deviate from its mean
    // colour by UNIFORM_FILL_DEVIATION_MAX levels (RMS, each of B, G, R), and
    // the visible pixels, of the transparent image laid over that colour and
    // of the opaque one at the same places, must differ from it by
    // UNIFORM_FILL_CONTRAST_MIN levels on average. A 4x4 cell of the opaque
    // image may differ by UNIFORM_FILL_FAST_DIFFERENCE_MAX levels from the
    // other laid over the best grey, a loose look before the colour thumbnail.
    const size_t UNIFORM_FILL_COVERAGE_PERCENT = 5;
    const size_t UNIFORM_FILL_AREA_PERCENT = 2;
    const double UNIFORM_FILL_DEVIATION_MAX = 12;
    const double UNIFORM_FILL_CONTRAST_MIN = 16;
    const double UNIFORM_FILL_FAST_DIFFERENCE_MAX = 48;
    // Transparent areas ignored (TImageComparer::MaskedDifference): a pair
    // is compared only where each image with transparency is opaque (above
    // 100 minus UNIFORM_FILL_COVERAGE_PERCENT coverage). Those pixels must
    // make MASKED_AREA_PERCENT of the thumbnail and, when both images have
    // transparency, MASKED_OVERLAP_PERCENT of the smaller opaque part, or two
    // drawings in different places would compare on a few pixels. The
    // opaque part of each image with transparency must vary by
    // MASKED_DEVIATION_MIN grey levels (RMS), or a drawing in one colour
    // would match any picture showing that colour where the drawing is.
    const size_t MASKED_AREA_PERCENT = 2;
    const size_t MASKED_OVERLAP_PERCENT = 50;
    const double MASKED_DEVIATION_MIN = 16;
    const TUInt32 COLLECT_THREAD_QUEUE_SIZE_MAX = 16;
    const TUInt32 DEAFAULT_THREAD_SLEEP_INTERVAL = 10;
    const TUInt32 LARGE_IMAGE_COLLECTION_SIZE_MIN = 100000;

	const size_t IMAGE_DATA_FILE_SIZE_MAX = 0x10000;
	// Version 5: images decoded by TurboJPEG had red and blue swapped before,
	// so their cached pixel data, blockiness and blurring are recomputed.
	// Version 6: the image database stores a hash of the decoded pixels;
	// images from an older database are decoded again for it.
	// Version 7: the reduced image is area-averaged instead of bilinear, and
	// the database stores a colour thumbnail; older records are decoded again.
	// Version 8: each record says whether its thumbnails show transparency
	// (TPixelData::asShown) and, for an image with transparent pixels, holds
	// a second set over black; older records of formats that can hold
	// transparency are decoded again.
	// Version 9: each record holds how its file stores the image, lossless,
	// with a palette, lossy, or JPEG with its quality (adCompression.h), and
	// the JPEG save its pixels show, for a lossless file or a JPEG (adJpegTrace.h);
	// older records are read again for it.
	// Version 10: the pixel hash of a file of several frames (an animation, a
	// TIFF of several pages) covers every frame and the timing; older
	// records of the formats that can hold several are decoded again.
	// Upstream has the two in the other order (its 9 is this 10): when both
	// are there, a database of this branch's version 9 must not be read as
	// upstream's 9, which has no compression fields.
	// Version 11: a JPEG's record holds its chroma layout
	// (TImageInfo::jpegChroma); an older record gets it from the file's
	// header, without decoding the image again.
	// Version 12: a result holds the pair's difference without the
	// explanation that lowered it (TResult::plainDifference).
	// Version 13: a result holds how far the pair's difference sits in one
	// place (TResult::peak). An older record of a TGA is decoded again (its
	// pixels were read wrongly), and so is one of a file that could not be
	// read (animated WebP and some TGA files could not).
	// Version 14: a lossless file's record holds whether its pixels show a
	// lossy WebP or AVIF save (TImageInfo::lossyTrace); older records of
	// lossless files are decoded again for it.
	// Version 15: an image's record holds the hashes of its tiles
	// (TImageData::tiles); an older one is decoded again for them. A result
	// holds how much of them the pair shares and its largest difference
	// (TResult::sharedTiles, largestDifference).
	// Version 16: a result holds whether its difference is of what both
	// pictures show, laid over each other (TResult::aligned).
	// Version 17: an image's record holds what a lossy AVIF's or JPEG XL's
	// headers show beside the quality number (TImageInfo::codecKind) and what
	// a JPEG is worth restored (TImageInfo::restoredQuality); an
	// older record of an AVIF, a JPEG XL or a JPEG gets them from the file,
	// without decoding the image again.
	// Version 18: an image's record holds what a JPEG is worth as it is
	// (TImageInfo::ownQuality) and the bounds of what it is worth restored
	// (restoredLow, restoredHigh), and the worths come from other trees: an
	// older record of a JPEG gets them from the file, without decoding it.
	// Version 19: a JPEG's number for a table that is not libjpeg's comes
	// from another rule, a JPEG XL's headers are read further (a file once
	// taken for lossless can be lossy), and the worths come from other
	// trees: an older record of a JPEG or a JPEG XL gets all of it from the
	// file, without decoding it (TImageInfo::storageStale).
	// Version 20: a lossless file's lossy trace can be the proof its colours
	// give (LOSSY_TRACE_PROVEN), and a JPEG whose colour is stored whole and
	// whose table is not libjpeg's has worths of its own trees: older
	// records of lossless files are decoded again, those of such JPEGs get
	// the worths from the file, without decoding it.
	const TUInt32 FILE_VERSION = 20;
	const size_t SIZE_CHECK_LIMIT = 2147483646; //string.max_size()

	const size_t BLOCKINESS_SIZE = 8;
	const static size_t HISTOGRAM_SIZE = 256;

    //-------------------------------------------------------------------------
}

#endif/*__adConfig_h__*/
