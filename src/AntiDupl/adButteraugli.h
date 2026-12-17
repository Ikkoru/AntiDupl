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
#ifndef __adButteraugli_h__
#define __adButteraugli_h__

#include <atomic>
#include <chrono>
#include <list>
#include <memory>
#include <condition_variable>
#include <mutex>
#include <set>
#include <unordered_map>

#include "adAlign.h"
#include "adConfig.h"
#include "adPixelData.h"
#include "adStrings.h"

namespace ad
{
    struct TImageData;
    struct TOptions;
    class TEngine;
    typedef TImageData* TImageDataPtr;
    //-------------------------------------------------------------------------
    // How one picture lies on another, by their keypoints.
    struct TAlignment
    {
        // How the first picture is turned and mirrored (AD_TRANSFORM_*) to
        // show the scene upright to the second.
        adTransformType turn;
        // The sizes the keypoints were found at, the first's so turned, and
        // the transform from the second's pixels to the first's there.
        size_t firstWidth, firstHeight, secondWidth, secondHeight;
        TAffine transform;
        TAgreement agreement;
    };

    // Two images that align, in the order the store keeps scores in.
    struct TAlignedPair
    {
        TImageDataPtr pFirst, pSecond;
        TAlignment alignment;

        // How one of the two is turned to show the scene as the other does.
        adTransformType Turn(TImageDataPtr pImageData) const;
    };
    //-------------------------------------------------------------------------
    // What the Butteraugli comparers of one search share: the images decoded
    // at the working size, and the scores of pairs, kept in the user folder
    // from one search to the next. The compare threads call Score at once.
    // The aligned search adds each image's keypoints and their index.
    class TButteraugliStore
    {
    public:
        TButteraugliStore(TEngine *pEngine, size_t imageCount);
        ~TButteraugliStore(); // saves the scores

        // Butteraugli's score for the pair, the first image turned as
        // TImageComparer::Accept turns its reduced images; negative when
        // either file can't be decoded. The same for (a, b, t) and
        // (b, a, inverse of t).
        double Score(TImageDataPtr pFirst, TImageDataPtr pSecond, adTransformType transform, const TBackground & background);

        // The same with transparent areas ignored (adCompareOptions::
        // ignoreTransparent): the two at the size of the one with fewer
        // pixels, each laid over the other, so that where one is
        // transparent both show the same, and where both are, white. Not
        // kept in the scores' file.
        double MaskedScore(TImageDataPtr pFirst, TImageDataPtr pSecond, adTransformType transform);

        // Whether this search wants every image's keypoints, which takes
        // decoding the images the image database would otherwise spare.
        bool NeedsKeypoints() const { return m_pIndex != NULL; }

        // The aligned search's level, chosen when the store is made, and
        // the memory and time behind the choice; all 0 in other searches.
        const adAlignedSearch & AlignedSearch() const { return m_alignedSearch; }
        // The aligning's progress so far, into the report's fields for it.
        void AlignedProgress(adAlignedSearch & report) const;

        // An image's keypoints, from its grey pixels at full size.
        void SetKeypoints(TImageDataPtr pImageData, const TView & gray);

        // Takes an image's keypoints at the search's level from an earlier
        // search, kept in the keypoints' file; false when there are none,
        // and then they take decoding the image (SetKeypoints).
        bool StoredKeypoints(TImageDataPtr pImageData);

        // The aligned search's candidates, in three steps, so that they don't
        // depend on the order images arrive in: each compare thread joins
        // (its comparer, when made) and queues its images for the keypoint
        // index as they come; when its queue is done, it waits in Gather
        // until every thread has come, and the last one builds the index in
        // path order; then each looks its own images up in the whole index.
        // Candidates are those after the image in path order, as it is or
        // mirrored, so that each pair comes up at one of its images only;
        // hits is room kept between calls. Claim is for a pair that may
        // reach the results another way too: true for whoever asks first.
        void Join();
        void Queue(TImageDataPtr pImageData);
        // False when the search was stopped while waiting.
        bool Gather();
        void Candidates(TImageDataPtr pImageData, bool mirrored, std::vector<TImageDataPtr> & candidates,
            std::vector<TKeypointIndex::THit> & hits) const;
        bool Claim(TImageDataPtr pFirst, TImageDataPtr pSecond);
        // An image aligned with all its candidates, for the progress.
        void Aligned() { ++m_alignedImages; }

        // Lays two images over each other by their keypoints, the one as it
        // is or mirrored. False when they don't align or share too little.
        bool Align(TImageDataPtr pFirst, TImageDataPtr pSecond, bool mirrored, TAlignedPair & pair);

        // Butteraugli's score for what both images show; negative when a
        // file can't be decoded or too little is left. alike: whether the
        // two are near enough there for the score to be a copy's at all
        // (BUTTERAUGLI_CANDIDATE_THRESHOLD, on that part).
        double AlignedScore(const TAlignedPair & pair, const TBackground & background, bool & alike);

        // How far the two show the same lines where they overlap, -1 to 1:
        // near 0 for two pictures that share a part, a logo or a frame,
        // which is enough to align them; high for one picture recoloured,
        // marked or redrawn in places.
        double AlignedLikeness(const TAlignedPair & pair, const TBackground & background);

        // Explained and Peak, below, for two images laid over each other:
        // on what both show, aligned being their AlignedScore.
        double AlignedExplained(const TAlignedPair & pair, const TBackground & background, double aligned);
        double AlignedPeak(const TAlignedPair & pair, const TBackground & background, double aligned);

        // The lowest score the pair gets with one image made to look like
        // the other by what saving a copy does to a picture (adExplain.h);
        // plain, the pair's Score over that background, when nothing
        // explains any of it.
        double Explained(TImageDataPtr pFirst, TImageDataPtr pSecond, adTransformType transform,
            const TBackground & background, double plain);

        // How far the pair's difference sits in one place: the largest
        // value of its difference map, after a fitted filter has taken off
        // what a resize or sharpening leaves, less the map's 99th
        // percentile. 0 for a pair whose plain score is too low for a mark
        // (BUTTERAUGLI_PEAK_FLOOR) or that can't be decoded.
        double Peak(TImageDataPtr pFirst, TImageDataPtr pSecond, adTransformType transform,
            const TBackground & background, double plain);

    private:
        // B, G, R bytes, the longest side at most the working size. An image
        // with transparency, when it is shown, is kept laid over white in bgr
        // and over black in bgrBlack; any other background is a blend of the
        // two (Shown).
        struct TWorkImage
        {
            std::once_flag decoded;
            std::unique_ptr<TView> bgr; // NULL when the file didn't decode
            std::unique_ptr<TView> bgrBlack; // NULL without transparency
            bool counted = false; // its bytes are in m_imageBytes
            size_t Bytes() const;
        };
        typedef std::shared_ptr<TWorkImage> TWorkImagePtr;
        struct TCached
        {
            TWorkImagePtr image;
            std::list<TImageDataPtr>::iterator use;
        };

        // A pair's identity on disk: both files' content and size, and what
        // else the score depends on. No padding: written to the file as it is.
        struct TKey
        {
            TUInt64 firstSize, secondSize;
            TUInt32 firstCrc, secondCrc;
            TInt32 transform, workingSize, frame, reserved;
            bool operator==(const TKey & key) const;
        };
        struct TKeyHash
        {
            size_t operator()(const TKey & key) const;
        };

        TWorkImagePtr Image(TImageDataPtr pImageData);
        static const TView & Shown(const TWorkImage & image, const TBackground & background, TView & blend);
        TKey Key(TImageDataPtr pFirst, TImageDataPtr pSecond, adTransformType transform, TInt32 version, const TBackground & background) const;
        struct TStoredScore
        {
            double score;
            TUInt32 day; // last used, in days since 1601
        };
        // A file's keypoints in the keypoints' file: by its checksum and
        // size, whether they are of the picture as shown over white, and
        // the level's place in ALIGN_LEVELS.
        struct TKeypointKey
        {
            TUInt32 crc, shown;
            TUInt64 size;
            TUInt32 level;
            bool operator==(const TKeypointKey & key) const
            {
                return crc == key.crc && shown == key.shown && size == key.size && level == key.level;
            }
        };
        struct TKeypointKeyHash
        {
            size_t operator()(const TKeypointKey & key) const
            {
                return size_t(key.crc) ^ (size_t(key.size) << 1) ^ key.shown ^ (size_t(key.level) << 40);
            }
        };
        struct TStoredKeypoints
        {
            std::shared_ptr<const TKeypoints> keypoints;
            TUInt32 day;
        };
        TKeypointKey KeypointKey(TImageDataPtr pImageData) const;
        bool Fresh(TUInt32 day) const { return day >= m_today || m_today - day <= BUTTERAUGLI_STORE_DAYS; }
        void LoadKeypoints(TEngine *pEngine);
        void SaveKeypoints() const;
        static size_t CacheBytes(const TOptions * pOptions);
        void Decode(TImageDataPtr pImageData, TWorkImage & image, bool working) const;
        std::unique_ptr<TView> ToWorkImage(const TView & view, bool working) const;
        double Compute(const TView & first, const TView & second, adTransformType transform) const;
        double ComputeExplained(TImageDataPtr pFirst, TImageDataPtr pSecond, const TView & first, const TView & second,
            adTransformType transform, const TBackground & background, double plain, bool colour, double & peak) const;
        double AlignedReading(const TAlignedPair & pair, const TBackground & background,
            double aligned, bool colour, double & peak);
        double ComputeAlignedReading(const TAlignedPair & pair, const TBackground & background,
            double aligned, bool colour, double & peak);
        static bool Keyed(TImageDataPtr pFirst, TImageDataPtr pSecond, const TBackground & background);
        bool Stored(const TKey & key, double & score);
        double ComputeAligned(const TView & first, const TView & second, const TAffine & transform, bool & alike) const;
        TInt32 Level() const { return m_pLevel ? TInt32(m_pLevel - ALIGN_LEVELS) : 0; }
        std::shared_ptr<const TKeypoints> Keypoints(TImageDataPtr pImageData) const;
        // The setting's level, or for Auto the highest whose keypoints for
        // so many images fit in the memory free now, less a reserve and
        // the decoded images' cache, and whose search fits in the time
        // limit; the lowest when none does.
        void ChooseLevel(size_t imageCount);
        // The whole search's estimated time at a level: the keypoints of the
        // pairs the index passes on matched, at the pace measured on this
        // machine as the search starts, and each image's own work.
        void Load();
        void Save() const;

        const TOptions *m_pOptions;
        TString m_path;
        std::mutex m_mutex;
        std::unordered_map<TImageDataPtr, TCached> m_images;
        std::list<TImageDataPtr> m_uses; // the most recently used first
        size_t m_imageBytes;
        const size_t m_cacheBytes;
        std::unordered_map<TKey, TStoredScore, TKeyHash> m_scores;
        bool m_changed;
        TString m_keypointPath;
        TUInt32 m_today;

        mutable std::mutex m_keypointMutex;
        std::unordered_map<TImageDataPtr, std::shared_ptr<const TKeypoints>> m_keypoints;
        // The keypoints' file's entries at this search's level for its
        // images (by size, read once), and those found in it; written back
        // when it ends.
        std::unordered_map<TKeypointKey, TStoredKeypoints, TKeypointKeyHash> m_storedKeypoints;
        TEngine *m_pEngine;
        adAlignedSearch m_alignedSearch;
        const TAlignLevel *m_pLevel; // NULL but in the aligned search
        std::mutex m_indexMutex;
        std::condition_variable m_gathered;
        size_t m_participants, m_arrived;
        bool m_indexBuilt;
        std::unique_ptr<TKeypointIndex> m_pIndex; // NULL but in the aligned search
        std::vector<TImageDataPtr> m_indexed; // by the index's image numbers, in path order once built
        std::unordered_map<TImageDataPtr, uint32_t> m_number; // the index's number of each image
        std::set<std::pair<TImageDataPtr, TImageDataPtr>> m_claimed; // the lesser pointer first
        std::atomic<uint64_t> m_alignedImages; // aligned with all their candidates
        std::atomic<long long> m_alignStart; // steady_clock ticks when the index was built; 0 before
    };
    //-------------------------------------------------------------------------
    // Butteraugli's difference map of two pictures (B, G, R, A bytes), both
    // area-resized to width x height, the one with more pixels taken as the
    // reference as in a search: one value per pixel, row by row, into pMap.
    // For the preview's highlighting of the differences the eye sees.
    void DifferenceMap(const TView & first, const TView & second, size_t width, size_t height, float * pMap);

    // The same, B, G, R, A pictures, for two framed differently: they are
    // laid over each other at the sizes given, and each gets its own map, 0
    // where the other doesn't show the picture. False, with the maps left
    // alone, when they don't align or a plain stretch fits them as well.
    bool AlignedDifferenceMaps(const TView & first, const TView & second, size_t firstWidth, size_t firstHeight, float * pFirstMap,
        size_t secondWidth, size_t secondHeight, float * pSecondMap);
    //-------------------------------------------------------------------------
}
#endif//__adButteraugli_h__
