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
#include <math.h>
#include <algorithm>
#include <chrono>
#include <fstream>
#include <future>
#include <unordered_set>
#include <intrin.h>

// libjxl's Butteraugli, compiled into the static jxl.lib, with headers the
// overlay port src/ports/libjxl installs. Its headers turn their debug
// checks on unless NDEBUG is defined, which this project's release builds
// don't define: the inline functions compiled here would then differ from
// the ones in vcpkg's release jxl.lib. NDEBUG follows the runtime library,
// as vcpkg's choice between its debug and release libraries does.
#if !defined(_DEBUG) && !defined(NDEBUG)
#define NDEBUG
#define AD_JXL_NDEBUG
#endif
#include "lib/jxl/butteraugli/butteraugli.h"
#include "lib/jxl/memory_manager_internal.h"
#ifdef AD_JXL_NDEBUG
#undef NDEBUG
#undef AD_JXL_NDEBUG
#endif

#include "adButteraugli.h"
#include "adDataCollector.h"
#include "adEngine.h"
#include "adExplain.h"
#include "adImage.h"
#include "adImageData.h"
#include "adOptions.h"
#include "adStatus.h"

namespace ad
{
    // The stored scores' file: this signature, the format and score
    // versions, the record count, then TKey, score and day records (the
    // day the score was last used; format 1 had none).
    static const TUInt32 SCORE_FILE_SIGNATURE = 0x53424441; // "ADBS"
    static const TUInt32 SCORE_FILE_FORMAT = 2;
    // What the low byte of a key's last field holds for an explained
    // score; a plain one's has 0, an aligned one's ALIGNED_SCORE_VERSION.
    static const TInt32 EXPLAINED_KIND = 0x80 | BUTTERAUGLI_EXPLAINED_VERSION;
    // And for a pair's reading of where its difference sits, kept in the
    // score's place.
    static const TInt32 PEAK_KIND = 0xC0 | BUTTERAUGLI_PEAK_VERSION;
    // Added to either for a pair laid over each other, whose third byte
    // holds the level, as its score's does.
    static const TInt32 OVERLAY_KIND = 1 << 24;
    // For a pair whose keypoints don't align, with the level; its transform
    // says whether one was mirrored.
    static const TInt32 UNALIGNED_KIND = (2 << 24) | ALIGNED_SCORE_VERSION;
    // For how alike two laid over each other are (AlignedLikeness).
    static const TInt32 LIKENESS_KIND = (3 << 24) | ALIGNED_SCORE_VERSION;
    // The stored keypoints' file: this signature, the format and
    // ALIGN_KEYPOINTS_VERSION, then per file and level a TKeypointRecord,
    // its points' x and y (16 bits each, in steps of the record's unit),
    // sizes and directions (8 bits each) and their descriptions in blocks
    // (TKeypoints::words), to the end.
    static const TUInt32 KEYPOINT_FILE_SIGNATURE = 0x4B424441; // "ADBK"
    static const TUInt32 KEYPOINT_FILE_FORMAT = 3;

    // The description words of so many keypoints, the last block padded.
    static size_t DescriptionWords(size_t count)
    {
        return (count + KEYPOINT_BLOCK - 1) / KEYPOINT_BLOCK * KEYPOINT_BLOCK * 2 * KEYPOINT_WORDS;
    }

    static size_t KeypointBytes(size_t count)
    {
        return count * (2 * sizeof(uint16_t) + 2 * sizeof(uint8_t)) + DescriptionWords(count) * sizeof(uint32_t);
    }

    // Days since 1601, by the system clock.
    static TUInt32 Today()
    {
        FILETIME time;
        ::GetSystemTimeAsFileTime(&time);
        ULARGE_INTEGER t;
        t.LowPart = time.dwLowDateTime;
        t.HighPart = time.dwHighDateTime;
        return TUInt32(t.QuadPart / 864000000000ULL);
    }

    // Butteraugli wants linear light, 1.0 for white, which it takes to be
    // shown at BUTTERAUGLI_INTENSITY_TARGET.
    static const float * LinearLut()
    {
        static const std::vector<float> lut = []
        {
            std::vector<float> lut(256);
            for (int i = 0; i < 256; ++i)
            {
                const double c = i / 255.0;
                lut[i] = float(c <= 0.04045 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4));
            }
            return lut;
        }();
        return lut.data();
    }

    // libjxl's default allocator; its images take one.
    static JxlMemoryManager * MemoryManager()
    {
        static JxlMemoryManager manager = []
        {
            JxlMemoryManager manager;
            if (!jxl::MemoryManagerInit(&manager, nullptr))
                manager = JxlMemoryManager{};
            return manager;
        }();
        return &manager;
    }

    // The turn TImageComparer::Accept gives its reduced images: a mirror
    // (TPixelData::Mirror) for the MIRROR_ ones, then a quarter turn
    // counterclockwise (TPixelData::Turn) per 90 degrees.
    static void Transform(const TView & src, TView & dst, adTransformType transform)
    {
        const bool mirror = transform >= AD_TRANSFORM_MIRROR_TURN_0;
        const int turns = int(transform) % 4;
        const size_t w = src.width, h = src.height;
        dst.Recreate(turns % 2 ? h : w, turns % 2 ? w : h, TView::Bgr24);
        for (size_t y = 0; y < h; ++y)
        {
            const TUInt8 * p = src.data + y * src.stride;
            for (size_t x = 0; x < w; ++x, p += 3)
            {
                size_t tx = mirror ? w - 1 - x : x, ty = y, tw = w, th = h;
                for (int i = 0; i < turns; ++i)
                {
                    const size_t nx = ty, ny = tw - 1 - tx;
                    tx = nx; ty = ny;
                    std::swap(tw, th);
                }
                TUInt8 * q = dst.data + ty * dst.stride + tx * 3;
                q[0] = p[0]; q[1] = p[1]; q[2] = p[2];
            }
        }
    }

    static adTransformType Inverse(adTransformType transform)
    {
        if (transform == AD_TRANSFORM_TURN_90)
            return AD_TRANSFORM_TURN_270;
        if (transform == AD_TRANSFORM_TURN_270)
            return AD_TRANSFORM_TURN_90;
        return transform; // a half turn, and every mirrored one, undo themselves
    }

    // The order a pair is scored in, whichever image the search met first.
    static bool Before(const TImageData * a, const TImageData * b)
    {
        if (a->crc32c != b->crc32c)
            return a->crc32c < b->crc32c;
        return a->size < b->size;
    }

    static void ToLinear(const TView & bgr, jxl::Image3F & rgb)
    {
        const float * lut = LinearLut();
        for (size_t y = 0; y < bgr.height; ++y)
        {
            const TUInt8 * p = bgr.data + y * bgr.stride;
            float * r = rgb.PlaneRow(0, y), * g = rgb.PlaneRow(1, y), * b = rgb.PlaneRow(2, y);
            for (size_t x = 0; x < bgr.width; ++x, p += 3)
            {
                b[x] = lut[p[0]];
                g[x] = lut[p[1]];
                r[x] = lut[p[2]];
            }
        }
    }

    // Butteraugli's map of two B, G, R views of the same size, the first
    // taken as the reference; fails only when memory runs out.
    static jxl::Status Diffmap(const TView & first, const TView & second, jxl::ImageF & diffmap)
    {
        JXL_ASSIGN_OR_RETURN(jxl::Image3F rgb0, jxl::Image3F::Create(MemoryManager(), first.width, first.height));
        JXL_ASSIGN_OR_RETURN(jxl::Image3F rgb1, jxl::Image3F::Create(MemoryManager(), second.width, second.height));
        ToLinear(first, rgb0);
        ToLinear(second, rgb1);
        jxl::ButteraugliParams params;
        params.intensity_target = BUTTERAUGLI_INTENSITY_TARGET;
        return jxl::ButteraugliDiffmap(rgb0, rgb1, params, diffmap);
    }

    // The higher of Butteraugli's two scores of two views of one size, each
    // taken as the reference in turn; negative when memory runs out.
    // With pPeak, also two numbers of the map that takes the lower of the
    // two ways at each pixel (a difference counts there only where neither
    // picture's own detail masks it): its largest value and its 99th
    // percentile.
    static double HigherScore(const TView & first, const TView & second, double * pPeak = NULL)
    {
        jxl::ImageF forward, backward;
        if (!Diffmap(first, second, forward))
            return -1;
        const double score = jxl::ButteraugliScoreFromDiffmap(forward);
        if (!Diffmap(second, first, backward))
            return -1;
        if (pPeak)
        {
            const size_t w = forward.xsize(), h = forward.ysize();
            std::vector<float> lower(w * h);
            for (size_t y = 0; y < h; ++y)
            {
                const float * f = forward.ConstRow(y), * b = backward.ConstRow(y);
                float * q = lower.data() + y * w;
                for (size_t x = 0; x < w; ++x)
                    q[x] = std::min(f[x], b[x]);
            }
            pPeak[0] = pPeak[1] = 0;
            if (!lower.empty())
            {
                const auto nth = lower.begin() + ptrdiff_t(0.99 * double(lower.size() - 1));
                std::nth_element(lower.begin(), nth, lower.end());
                pPeak[1] = *nth;
                pPeak[0] = *std::max_element(nth, lower.end());
            }
        }
        return std::max(score, double(jxl::ButteraugliScoreFromDiffmap(backward)));
    }

    // The view without the share of its width and height that Ignore frame
    // width takes off each side.
    static TView WithoutFrame(const TView & view, const TOptions * pOptions)
    {
        const double frame = pOptions->advanced.ignoreFrameWidth / double(DENOMINATOR);
        const size_t w = view.width, h = view.height;
        size_t fx = (size_t)ceil(w * frame), fy = (size_t)ceil(h * frame);
        if (2 * fx >= w)
            fx = 0;
        if (2 * fy >= h)
            fy = 0;
        return view.Region(fx, fy, w - fx, h - fy);
    }

    // Keypoints from a picture's grey pixels at full size, on a copy of
    // about the level's area.
    static void ImageKeypoints(const TView & gray, const TAlignLevel & level, TKeypoints & keypoints)
    {
        const double scale = std::min(1.0, sqrt(double(level.area) / (double(gray.width) * gray.height)));
        const size_t w = std::max<size_t>(1, size_t(gray.width * scale + 0.5));
        const size_t h = std::max<size_t>(1, size_t(gray.height * scale + 0.5));
        TView copy(w, h, TView::Gray8);
        AreaResize(gray, copy);
        FindKeypoints(copy.data, w, h, copy.stride, level.keypointsMax, keypoints);
    }

    // The most memory the keypoints of so many images take at a level,
    // with their index.
    static size_t LevelBytes(const TAlignLevel & level, size_t imageCount)
    {
        return imageCount * (ALIGN_IMAGE_OVERHEAD_BYTES + level.keypointsMax * TKeypoints::BYTES_PER_POINT) +
            TKeypointIndex::Bytes(imageCount, level.keypointsMax);
    }

    // From a picture's pixels to those it has when turned as Transform does.
    static TAffine TurnPixels(size_t width, size_t height, adTransformType transform)
    {
        TAffine t = { 1, 0, 0, 0, 1, 0 };
        if (transform >= AD_TRANSFORM_MIRROR_TURN_0)
        {
            const TAffine mirror = { -1, 0, double(width) - 1, 0, 1, 0 };
            t = mirror;
        }
        for (int i = 0; i < int(transform) % 4; ++i)
        {
            const TAffine turn = { 0, 1, 0, -1, 0, double(width) - 1 };
            t = turn.After(t);
            std::swap(width, height);
        }
        return t;
    }

    // How the first picture lies on the second, by their keypoints, as it
    // is or mirrored. False when they don't align, or share too little of
    // the smaller one to compare.
    static bool AlignPictures(const TKeypoints & first, const TKeypoints & second, bool mirrored, TAlignment & alignment)
    {
        TAffine transform;
        if (!FindTransform(second, first, mirrored, transform, &alignment.agreement))
            return false;
        // Of the four ways to turn it, the one that leaves the least turn.
        double upright = 0;
        for (int i = 0; i < 4; ++i)
        {
            const adTransformType turn = adTransformType((mirrored ? AD_TRANSFORM_MIRROR_TURN_0 : AD_TRANSFORM_TURN_0) + i);
            const TAffine turned = TurnPixels(first.width, first.height, turn).After(transform);
            if (i > 0 && turned.a + turned.e <= upright)
                continue;
            upright = turned.a + turned.e;
            alignment.turn = turn;
            alignment.transform = turned;
            alignment.firstWidth = i % 2 ? first.height : first.width;
            alignment.firstHeight = i % 2 ? first.width : first.height;
        }
        alignment.secondWidth = second.width;
        alignment.secondHeight = second.height;

        const TBox box = OverlapBox(alignment.transform, second.width, second.height, alignment.firstWidth, alignment.firstHeight);
        const double area = double(box.Width()) * box.Height();
        const double secondShare = area / (double(second.width) * second.height);
        const double firstShare = area * Simd::Square(transform.Scale()) / (double(first.width) * first.height);
        return std::max(firstShare, secondShare) >= ALIGN_OVERLAP_MIN;
    }

    adTransformType TAlignedPair::Turn(TImageDataPtr pImageData) const
    {
        return pImageData == pFirst ? alignment.turn : Inverse(alignment.turn);
    }
    //-------------------------------------------------------------------------
    bool TButteraugliStore::TKey::operator==(const TKey & key) const
    {
        return memcmp(this, &key, sizeof(TKey)) == 0;
    }

    size_t TButteraugliStore::TKeyHash::operator()(const TKey & key) const
    {
        const TUInt32 * p = (const TUInt32 *)&key;
        size_t hash = 0;
        for (size_t i = 0; i < sizeof(TKey) / sizeof(TUInt32); ++i)
            hash = hash * 0x9E3779B1u + p[i];
        return hash;
    }
    //-------------------------------------------------------------------------
    TButteraugliStore::TButteraugliStore(TEngine *pEngine, size_t imageCount)
        : m_pOptions(pEngine->Options())
        , m_pEngine(pEngine)
        , m_alignedSearch()
        , m_pLevel(NULL)
        , m_participants(0)
        , m_arrived(0)
        , m_indexBuilt(false)
        , m_path(pEngine->UserPath() + TEXT("\\butteraugli.adp"))
        , m_imageBytes(0)
        , m_cacheBytes(CacheBytes(pEngine->Options()))
        , m_changed(false)
        , m_keypointPath(pEngine->UserPath() + TEXT("\\keypoints.adk"))
        , m_today(Today())
        , m_alignedImages(0)
        , m_alignStart(0)
    {
        static_assert(sizeof(TKey) == 40, "TKey is written to the file as it is");
        if (m_pOptions->compare.algorithmComparing == AD_COMPARING_BUTTERAUGLI_ALIGNED)
        {
            // Builds before the index kept the pairs that don't align in a
            // file of their own, which can be large; nothing reads it.
            ::DeleteFile((pEngine->UserPath() + TEXT("\\aligned-failed.adp")).c_str());
            ChooseLevel(imageCount);
            m_pIndex.reset(new TKeypointIndex(ALIGN_INDEX_KEY_ENTRIES_MAX));
        }
        Load();
        if (m_pIndex)
            LoadKeypoints(pEngine);
    }

    void TButteraugliStore::ChooseLevel(size_t imageCount)
    {
        MEMORYSTATUSEX status = { sizeof(status) };
        size_t room = 0;
        if (::GlobalMemoryStatusEx(&status))
        {
            const size_t reserve = std::max(ALIGN_MEMORY_RESERVE_BYTES,
                size_t(double(status.ullTotalPhys) * ALIGN_MEMORY_RESERVE_SHARE));
            const size_t taken = reserve + std::min(m_cacheBytes, ALIGN_CACHE_FLOOR_BYTES);
            // Memory is allocated against the commit limit (the memory and
            // the page file together), which other programs can have taken
            // more of than they use: what is free there can be less.
            const size_t free = size_t(std::min(status.ullAvailPhys, status.ullAvailPageFile));
            room = free > taken ? free - taken : 0;
        }
        // The compare threads the aligned search runs (TCompareManager).
        size_t threads = size_t(std::max(m_pOptions->advanced.compareThreadCount, 0));
        if (threads == 0)
        {
            SYSTEM_INFO info;
            ::GetSystemInfo(&info);
            threads = std::max<size_t>(info.dwNumberOfProcessors, 1);
        }
        // The aligning's time, which the level decides; what comes before it
        // takes the same at any, so that no limit would shorten it.
        const double work = 0.5 * double(imageCount) * (double(imageCount) - 1) * ALIGN_PAIR_WORK;
        double seconds[ALIGN_LEVEL_COUNT];
        for (size_t i = 0; i < ALIGN_LEVEL_COUNT; ++i)
            seconds[i] = work * MatchingSeconds(ALIGN_LEVELS[i].keypointsMax, threads);
        const double limit = 60.0 * std::max(m_pOptions->compare.alignedTimeLimit, 0);

        size_t memoryLevel = ALIGN_LEVEL_COUNT, timeLevel = ALIGN_LEVEL_COUNT;
        while (memoryLevel > 1 && LevelBytes(ALIGN_LEVELS[memoryLevel - 1], imageCount) > room)
            --memoryLevel;
        while (limit > 0 && timeLevel > 1 && seconds[timeLevel - 1] > limit)
            --timeLevel;
        // Auto wants what the time limit, which the user sets, allows, and
        // takes less only when memory falls short of it.
        const TInt32 setting = m_pOptions->compare.alignedLevel;
        const size_t wanted = setting >= 1 && size_t(setting) <= ALIGN_LEVEL_COUNT ? size_t(setting) : timeLevel;
        const size_t used = setting == 0 ? std::min(memoryLevel, timeLevel) : wanted;
        m_pLevel = &ALIGN_LEVELS[used - 1];
        m_alignedSearch.wanted = adInt32(wanted);
        m_alignedSearch.used = adInt32(used);
        m_alignedSearch.memoryLevel = adInt32(memoryLevel);
        m_alignedSearch.timeLevel = adInt32(timeLevel);
        m_alignedSearch.wantedBytes = LevelBytes(ALIGN_LEVELS[wanted - 1], imageCount);
        m_alignedSearch.usedBytes = LevelBytes(*m_pLevel, imageCount);
        m_alignedSearch.freeBytes = room;
        m_alignedSearch.wantedSeconds = adUInt64(seconds[wanted - 1] + 0.5);
        m_alignedSearch.usedSeconds = adUInt64(seconds[used - 1] + 0.5);
        m_alignedSearch.topSeconds = adUInt64(seconds[ALIGN_LEVEL_COUNT - 1] + 0.5);
        m_alignedSearch.limitSeconds = adUInt64(limit);
        m_alignedSearch.loadSeconds = adUInt64(imageCount * ALIGN_IMAGE_SECONDS / threads + 0.5);
        m_alignedSearch.imageCount = imageCount;
    }

    void TButteraugliStore::AlignedProgress(adAlignedSearch & report) const
    {
        const long long start = m_alignStart.load();
        if (start == 0)
            return;
        const long long now = std::chrono::steady_clock::now().time_since_epoch().count();
        report.alignedImages = m_alignedImages.load();
        report.alignedSeconds = adUInt64(double(now - start) * std::chrono::steady_clock::period::num /
            std::chrono::steady_clock::period::den);
    }

    TButteraugliStore::~TButteraugliStore()
    {
        if (m_changed)
            Save();
        if (m_pLevel)
            SaveKeypoints();
    }

    size_t TButteraugliStore::TWorkImage::Bytes() const
    {
        return (bgr ? bgr->stride * bgr->height : 0) + (bgrBlack ? bgrBlack->stride * bgrBlack->height : 0);
    }

    // A pair's key. The last field holds the kind of score (version: 0, or
    // the aligned one's version and level) and, above its two bytes, the
    // background (TBackground::TKind): a score of an image with transparency
    // over white is not the same as over black, or with the colour under it
    // counted. A fill colour's score isn't kept.
    TButteraugliStore::TKey TButteraugliStore::Key(TImageDataPtr pFirst, TImageDataPtr pSecond, adTransformType transform,
        TInt32 version, const TBackground & background) const
    {
        TKey key = { pFirst->size, pSecond->size, pFirst->crc32c, pSecond->crc32c, transform,
            m_pOptions->compare.butteraugliSize, m_pOptions->advanced.ignoreFrameWidth, version | (TInt32(background.kind) << 16) };
        return key;
    }

    // The image over the background: an image without transparency is the
    // same over any; over colour c a pixel is black + (white - black) * c / 255.
    const TView & TButteraugliStore::Shown(const TWorkImage & image, const TBackground & background, TView & blend)
    {
        if (!image.bgrBlack || background.kind == TBackground::AS_STORED || background.kind == TBackground::WHITE)
            return *image.bgr;
        if (background.kind == TBackground::BLACK)
            return *image.bgrBlack;
        const TView & white = *image.bgr, & black = *image.bgrBlack;
        blend.Recreate(white.width, white.height, TView::Bgr24);
        for (size_t y = 0; y < white.height; ++y)
        {
            const TUInt8 * w = white.data + y * white.stride, * b = black.data + y * black.stride;
            TUInt8 * q = blend.data + y * blend.stride;
            for (size_t x = 0; x < 3 * white.width; ++x)
                q[x] = TUInt8(b[x] + ((int(w[x]) - b[x]) * background.bgr[x % 3] + 127) / 255);
        }
        return blend;
    }

    double TButteraugliStore::Score(TImageDataPtr pFirst, TImageDataPtr pSecond, adTransformType transform, const TBackground & background)
    {
        if (Before(pSecond, pFirst))
        {
            std::swap(pFirst, pSecond);
            transform = Inverse(transform);
        }
        const TKey key = Key(pFirst, pSecond, transform, 0, background);
        const bool keyed = Keyed(pFirst, pSecond, background);
        double score;
        if (keyed && Stored(key, score))
            return score;

        TWorkImagePtr first = Image(pFirst), second = Image(pSecond);
        if (!first->bgr || !second->bgr)
            return -1;
        TView firstBlend, secondBlend;
        score = Compute(Shown(*first, background, firstBlend), Shown(*second, background, secondBlend), transform);

        if (keyed && score >= 0)
        {
            std::lock_guard<std::mutex> lock(m_mutex);
            m_scores[key] = TStoredScore{ score, m_today };
            m_changed = true;
        }
        return score;
    }

    double TButteraugliStore::Explained(TImageDataPtr pFirst, TImageDataPtr pSecond, adTransformType transform,
        const TBackground & background, double plain)
    {
        if (Before(pSecond, pFirst))
        {
            std::swap(pFirst, pSecond);
            transform = Inverse(transform);
        }
        const TKey key = Key(pFirst, pSecond, transform, EXPLAINED_KIND, background);
        const bool keyed = Keyed(pFirst, pSecond, background);
        double score;
        if (keyed && Stored(key, score))
            return score;

        TWorkImagePtr first = Image(pFirst), second = Image(pSecond);
        if (!first->bgr || !second->bgr)
            return plain;
        TView firstBlend, secondBlend;
        double peak;
        score = ComputeExplained(pFirst, pSecond, Shown(*first, background, firstBlend),
            Shown(*second, background, secondBlend), transform, background, plain, true, peak);

        if (keyed)
        {
            // The reading came with the explanation: kept, so that Peak
            // need not compute it again.
            std::lock_guard<std::mutex> lock(m_mutex);
            m_scores[key] = TStoredScore{ score, m_today };
            m_scores[Key(pFirst, pSecond, transform, PEAK_KIND, background)] = TStoredScore{ peak, m_today };
            m_changed = true;
        }
        return score;
    }

    double TButteraugliStore::Peak(TImageDataPtr pFirst, TImageDataPtr pSecond, adTransformType transform,
        const TBackground & background, double plain)
    {
        if (plain <= BUTTERAUGLI_PEAK_FLOOR)
            return 0;
        if (Before(pSecond, pFirst))
        {
            std::swap(pFirst, pSecond);
            transform = Inverse(transform);
        }
        const TKey key = Key(pFirst, pSecond, transform, PEAK_KIND, background);
        const bool keyed = Keyed(pFirst, pSecond, background);
        double peak;
        if (keyed && Stored(key, peak))
            return peak;

        TWorkImagePtr first = Image(pFirst), second = Image(pSecond);
        if (!first->bgr || !second->bgr)
            return 0;
        TView firstBlend, secondBlend;
        ComputeExplained(pFirst, pSecond, Shown(*first, background, firstBlend),
            Shown(*second, background, secondBlend), transform, background, plain, false, peak);

        if (keyed)
        {
            std::lock_guard<std::mutex> lock(m_mutex);
            m_scores[key] = TStoredScore{ peak, m_today };
            m_changed = true;
        }
        return peak;
    }

    // Whether the pair's scores are kept: 0 is a CRC not computed, and -1
    // one the file couldn't be read for; a fill colour belongs to the pair
    // of pictures it was found for, not to the key.
    bool TButteraugliStore::Keyed(TImageDataPtr pFirst, TImageDataPtr pSecond, const TBackground & background)
    {
        return pFirst->crc32c != 0 && pFirst->crc32c != TUInt32(-1) &&
            pSecond->crc32c != 0 && pSecond->crc32c != TUInt32(-1) && background.kind != TBackground::FILL;
    }

    // A stored score, marked as used today.
    bool TButteraugliStore::Stored(const TKey & key, double & score)
    {
        std::lock_guard<std::mutex> lock(m_mutex);
        auto it = m_scores.find(key);
        if (it == m_scores.end())
            return false;
        it->second.day = m_today;
        m_changed = true;
        score = it->second.score;
        return true;
    }

    double TButteraugliStore::MaskedScore(TImageDataPtr pFirst, TImageDataPtr pSecond, adTransformType transform)
    {
        TWorkImagePtr first = Image(pFirst), second = Image(pSecond);
        if (!first->bgr || !second->bgr)
            return -1;
        // Over white and over black, the first turned; an opaque image is
        // the same over both.
        TView views[4];
        const TView * sources[4] = { first->bgr.get(), first->bgrBlack ? first->bgrBlack.get() : first->bgr.get(),
            second->bgr.get(), second->bgrBlack ? second->bgrBlack.get() : second->bgr.get() };
        const TView * pictures[4];
        for (int i = 0; i < 4; ++i)
        {
            pictures[i] = sources[i];
            if (i < 2 && transform != AD_TRANSFORM_TURN_0)
            {
                Transform(*sources[i], views[i], transform);
                pictures[i] = &views[i];
            }
        }
        const bool firstSmaller = pictures[0]->width * pictures[0]->height <= pictures[2]->width * pictures[2]->height;
        const size_t w = firstSmaller ? pictures[0]->width : pictures[2]->width;
        const size_t h = firstSmaller ? pictures[0]->height : pictures[2]->height;
        TView resized[4];
        for (int i = 0; i < 4; ++i)
        {
            if (pictures[i]->width == w && pictures[i]->height == h)
                continue;
            resized[i].Recreate(w, h, TView::Bgr24);
            AreaResize(*pictures[i], resized[i]);
            pictures[i] = &resized[i];
        }
        // Over a picture c a pixel is black + (white - black) * c / 255,
        // c the other one over white.
        TView a(w, h, TView::Bgr24), b(w, h, TView::Bgr24);
        for (size_t y = 0; y < h; ++y)
        {
            const TUInt8 * fw = pictures[0]->data + y * pictures[0]->stride, * fb = pictures[1]->data + y * pictures[1]->stride;
            const TUInt8 * sw = pictures[2]->data + y * pictures[2]->stride, * sb = pictures[3]->data + y * pictures[3]->stride;
            TUInt8 * qa = a.data + y * a.stride, * qb = b.data + y * b.stride;
            for (size_t x = 0; x < 3 * w; ++x)
            {
                qa[x] = TUInt8(fb[x] + ((int(fw[x]) - fb[x]) * sw[x] + 127) / 255);
                qb[x] = TUInt8(sb[x] + ((int(sw[x]) - sb[x]) * fw[x] + 127) / 255);
            }
        }
        return Compute(a, b, AD_TRANSFORM_TURN_0);
    }

    void TButteraugliStore::SetKeypoints(TImageDataPtr pImageData, const TView & gray)
    {
        std::shared_ptr<TKeypoints> keypoints = std::make_shared<TKeypoints>();
        ImageKeypoints(gray, *m_pLevel, *keypoints);
        std::lock_guard<std::mutex> lock(m_keypointMutex);
        m_keypoints[pImageData] = keypoints;
        if (pImageData->crc32c != 0 && pImageData->crc32c != TUInt32(-1))
            m_storedKeypoints[KeypointKey(pImageData)] = TStoredKeypoints{ keypoints, m_today };
    }

    bool TButteraugliStore::StoredKeypoints(TImageDataPtr pImageData)
    {
        // 0 is a CRC not computed, and -1 one the file couldn't be read for.
        if (pImageData->crc32c == 0 || pImageData->crc32c == TUInt32(-1))
            return false;
        std::lock_guard<std::mutex> lock(m_keypointMutex);
        auto it = m_storedKeypoints.find(KeypointKey(pImageData));
        if (it == m_storedKeypoints.end())
            return false;
        it->second.day = m_today;
        m_keypoints[pImageData] = it->second.keypoints;
        return true;
    }

    TButteraugliStore::TKeypointKey TButteraugliStore::KeypointKey(TImageDataPtr pImageData) const
    {
        TKeypointKey key;
        key.crc = pImageData->crc32c;
        key.shown = m_pOptions->compare.transparentAsShown == TRUE ? 1 : 0;
        key.size = pImageData->size;
        key.level = TUInt32(m_pLevel ? m_pLevel - ALIGN_LEVELS : 0);
        return key;
    }

    std::shared_ptr<const TKeypoints> TButteraugliStore::Keypoints(TImageDataPtr pImageData) const
    {
        std::lock_guard<std::mutex> lock(m_keypointMutex);
        auto it = m_keypoints.find(pImageData);
        return it != m_keypoints.end() ? it->second : NULL;
    }

    void TButteraugliStore::Join()
    {
        std::lock_guard<std::mutex> lock(m_indexMutex);
        ++m_participants;
    }

    void TButteraugliStore::Queue(TImageDataPtr pImageData)
    {
        const std::shared_ptr<const TKeypoints> keypoints = Keypoints(pImageData);
        if (!keypoints || keypoints->Size() == 0 || !m_pIndex)
            return;
        std::lock_guard<std::mutex> lock(m_indexMutex);
        m_indexed.push_back(pImageData);
    }

    bool TButteraugliStore::Gather()
    {
        std::unique_lock<std::mutex> lock(m_indexMutex);
        if (!m_pIndex)
            return false;
        if (++m_arrived == m_participants)
        {
            // An image finds those numbered after it: the numbers must
            // not depend on the threads.
            std::sort(m_indexed.begin(), m_indexed.end(), [](TImageDataPtr a, TImageDataPtr b)
                { return TPath::LesserByPath(a->path, b->path); });
            std::vector<std::shared_ptr<const TKeypoints>> keypoints(m_indexed.size());
            for (size_t i = 0; i < m_indexed.size(); ++i)
            {
                keypoints[i] = Keypoints(m_indexed[i]);
                m_number[m_indexed[i]] = uint32_t(i);
            }
            m_pIndex->Build(keypoints, m_pLevel->keypointsMax);
            m_indexBuilt = true;
            m_alignStart = std::max<long long>(1, std::chrono::steady_clock::now().time_since_epoch().count());
            m_gathered.notify_all();
            return true;
        }
        while (!m_indexBuilt)
        {
            if (m_pEngine->Status()->Stopped())
                return false;
            m_gathered.wait_for(lock, std::chrono::milliseconds(200));
        }
        return true;
    }

    // Once Gather has returned, nothing changes the index: no lock.
    void TButteraugliStore::Candidates(TImageDataPtr pImageData, bool mirrored, std::vector<TImageDataPtr> & candidates,
        std::vector<TKeypointIndex::THit> & hits) const
    {
        candidates.clear();
        auto self = m_number.find(pImageData);
        if (!m_indexBuilt || self == m_number.end())
            return;
        std::vector<uint32_t> found;
        m_pIndex->Find(self->second, mirrored, found, hits);
        for (const uint32_t image : found)
            candidates.push_back(m_indexed[image]);
    }

    bool TButteraugliStore::Claim(TImageDataPtr pFirst, TImageDataPtr pSecond)
    {
        std::lock_guard<std::mutex> lock(m_indexMutex);
        return m_claimed.insert(std::minmax(pFirst, pSecond)).second;
    }

    // From pixels of a picture of one size to those of another: pixel
    // centres correspond, not pixel corners.
    static TAffine Rescale(size_t fromWidth, size_t fromHeight, size_t toWidth, size_t toHeight)
    {
        const double sx = double(toWidth) / fromWidth, sy = double(toHeight) / fromHeight;
        TAffine t = { sx, 0, 0.5 * sx - 0.5, 0, sy, 0.5 * sy - 0.5 };
        return t;
    }

    bool TButteraugliStore::Align(TImageDataPtr pFirst, TImageDataPtr pSecond, bool mirrored, TAlignedPair & pair)
    {
        if (Before(pSecond, pFirst))
            std::swap(pFirst, pSecond);
        pair.pFirst = pFirst;
        pair.pSecond = pSecond;
        // A pair that doesn't align is kept under the score of one that
        // can't be compared: most candidates are such pairs. Each level's
        // keypoints align others; the level goes above the background's
        // bits (Key).
        const TBackground asStored = TBackground();
        const TKey key = Key(pFirst, pSecond, mirrored ? AD_TRANSFORM_MIRROR_TURN_0 : AD_TRANSFORM_TURN_0,
            UNALIGNED_KIND | (Level() << 16), asStored);
        const bool keyed = Keyed(pFirst, pSecond, asStored);
        double stored;
        if (keyed && Stored(key, stored))
            return false;

        const std::shared_ptr<const TKeypoints> firstKeypoints = Keypoints(pFirst), secondKeypoints = Keypoints(pSecond);
        if (!firstKeypoints || !secondKeypoints)
            return false;
        if (AlignPictures(*firstKeypoints, *secondKeypoints, mirrored, pair.alignment))
            return true;
        if (keyed)
        {
            std::lock_guard<std::mutex> lock(m_mutex);
            m_scores[key] = TStoredScore{ -1, m_today };
            m_changed = true;
        }
        return false;
    }

    // The transform between two pictures of an aligned pair, of any size,
    // the first turned.
    static TAffine AtSizes(const TAlignment & alignment, const TView & first, const TView & second)
    {
        return Rescale(alignment.firstWidth, alignment.firstHeight, first.width, first.height).After(alignment.transform).After(
            Rescale(second.width, second.height, alignment.secondWidth, alignment.secondHeight));
    }

    // A picture turned, or itself: turned holds what is made.
    static const TView & Turned(const TView & view, adTransformType turn, TView & turned)
    {
        if (turn == AD_TRANSFORM_TURN_0)
            return view;
        Transform(view, turned, turn);
        return turned;
    }

    double TButteraugliStore::AlignedScore(const TAlignedPair & pair, const TBackground & background, bool & alike)
    {
        // A score of two that aren't alike is kept as -2 less itself.
        const TKey key = Key(pair.pFirst, pair.pSecond, pair.alignment.turn, ALIGNED_SCORE_VERSION | (Level() << 16), background);
        const bool keyed = Keyed(pair.pFirst, pair.pSecond, background);
        double score;
        if (keyed && Stored(key, score))
        {
            alike = score >= 0;
            return score <= -2 ? -2 - score : score;
        }

        alike = false;
        TWorkImagePtr first = Image(pair.pFirst), second = Image(pair.pSecond);
        if (!first->bgr || !second->bgr)
            return -1;
        TView firstBlend, secondBlend, firstTurned;
        const TView & a = Turned(Shown(*first, background, firstBlend), pair.alignment.turn, firstTurned);
        const TView & b = Shown(*second, background, secondBlend);
        score = ComputeAligned(a, b, AtSizes(pair.alignment, a, b), alike);

        if (keyed)
        {
            std::lock_guard<std::mutex> lock(m_mutex);
            m_scores[key] = TStoredScore{ alike || score < 0 ? score : -2 - score, m_today };
            m_changed = true;
        }
        return score;
    }

    // Two pictures laid over each other.
    struct TOverlay
    {
        const TView * pOther; // the one that stays as it is
        TView warped; // the other one, on its pixels
        bool firstIsLarger; // first shows the picture larger: other is second
        bool reduced; // the larger one was area-reduced before the warp: the two differ in scale
        TAffine toLarger; // other's pixels to the unreduced larger image's
        TBox box; // what both show, in other's pixels
    };
    static bool Overlay(const TView & first, const TView & second, const TAffine & transform, double frame, TOverlay & overlay);
    static double CornersApart(const TAffine & first, const TAffine & second, size_t width, size_t height);

    // A picture's lines: the Laplacian of its grey values, blurred a little
    // first, so that neither fine grain nor a hair's misplacement counts.
    static void Lines(const TView & bgr, std::vector<float> & lines)
    {
        static const float KERNEL[] = { 0.2659f, 0.2129f, 0.1093f, 0.0360f, 0.0076f }; // a Gaussian of 1.5 pixels
        const ptrdiff_t reach = sizeof(KERNEL) / sizeof(KERNEL[0]) - 1;
        const ptrdiff_t w = bgr.width, h = bgr.height;
        TView gray(w, h, TView::Gray8);
        Simd::BgrToGray(bgr, gray);
        std::vector<float> across(w * h), blurred(w * h);
        const auto inside = [](ptrdiff_t i, ptrdiff_t n) { return std::min(n - 1, std::max<ptrdiff_t>(0, i)); };
        for (ptrdiff_t y = 0; y < h; ++y)
        {
            const TUInt8 * p = gray.data + y * gray.stride;
            for (ptrdiff_t x = 0; x < w; ++x)
            {
                float sum = KERNEL[0] * p[x];
                for (ptrdiff_t k = 1; k <= reach; ++k)
                    sum += KERNEL[k] * (p[inside(x - k, w)] + p[inside(x + k, w)]);
                across[y * w + x] = sum;
            }
        }
        for (ptrdiff_t y = 0; y < h; ++y)
        {
            for (ptrdiff_t x = 0; x < w; ++x)
            {
                float sum = KERNEL[0] * across[y * w + x];
                for (ptrdiff_t k = 1; k <= reach; ++k)
                    sum += KERNEL[k] * (across[inside(y - k, h) * w + x] + across[inside(y + k, h) * w + x]);
                blurred[y * w + x] = sum;
            }
        }
        lines.resize(w * h);
        for (ptrdiff_t y = 0; y < h; ++y)
            for (ptrdiff_t x = 0; x < w; ++x)
                lines[y * w + x] = blurred[inside(y - 1, h) * w + x] + blurred[inside(y + 1, h) * w + x] +
                    blurred[y * w + inside(x - 1, w)] + blurred[y * w + inside(x + 1, w)] - 4 * blurred[y * w + x];
    }

    static double Correlation(const std::vector<float> & a, const std::vector<float> & b)
    {
        double sa = 0, sb = 0, saa = 0, sbb = 0, sab = 0;
        const double n = double(a.size());
        for (size_t i = 0; i < a.size(); ++i)
        {
            sa += a[i];
            sb += b[i];
            saa += double(a[i]) * a[i];
            sbb += double(b[i]) * b[i];
            sab += double(a[i]) * b[i];
        }
        const double va = saa - sa * sa / n, vb = sbb - sb * sb / n;
        return va > 0 && vb > 0 ? (sab - sa * sb / n) / sqrt(va * vb) : 0;
    }

    double TButteraugliStore::AlignedLikeness(const TAlignedPair & pair, const TBackground & background)
    {
        const TKey key = Key(pair.pFirst, pair.pSecond, pair.alignment.turn, LIKENESS_KIND | (Level() << 16), background);
        const bool keyed = Keyed(pair.pFirst, pair.pSecond, background);
        double likeness = 0;
        if (keyed && Stored(key, likeness))
            return likeness;

        TWorkImagePtr first = Image(pair.pFirst), second = Image(pair.pSecond);
        if (!first->bgr || !second->bgr)
            return 0;
        TView firstBlend, secondBlend, firstTurned;
        const TView & a = Turned(Shown(*first, background, firstBlend), pair.alignment.turn, firstTurned);
        const TView & b = Shown(*second, background, secondBlend);
        TOverlay overlay;
        if (Overlay(a, b, AtSizes(pair.alignment, a, b), m_pOptions->advanced.ignoreFrameWidth / double(DENOMINATOR), overlay))
        {
            const TBox & box = overlay.box;
            std::vector<float> lines[2];
            Lines(overlay.warped.Region(box.left, box.top, box.right, box.bottom), lines[0]);
            Lines(overlay.pOther->Region(box.left, box.top, box.right, box.bottom), lines[1]);
            likeness = Correlation(lines[0], lines[1]);
        }
        if (keyed)
        {
            std::lock_guard<std::mutex> lock(m_mutex);
            m_scores[key] = TStoredScore{ likeness, m_today };
            m_changed = true;
        }
        return likeness;
    }

    double TButteraugliStore::AlignedExplained(const TAlignedPair & pair, const TBackground & background, double aligned)
    {
        double peak;
        return AlignedReading(pair, background, aligned, true, peak);
    }

    double TButteraugliStore::AlignedPeak(const TAlignedPair & pair, const TBackground & background, double aligned)
    {
        if (aligned <= BUTTERAUGLI_PEAK_FLOOR)
            return 0;
        double peak;
        AlignedReading(pair, background, aligned, false, peak);
        return peak;
    }

    // The explained score with colour, which brings the reading with it;
    // without, only the reading.
    double TButteraugliStore::AlignedReading(const TAlignedPair & pair, const TBackground & background,
        double aligned, bool colour, double & peak)
    {
        const TInt32 overlay = OVERLAY_KIND | (Level() << 16);
        const TKey scoreKey = Key(pair.pFirst, pair.pSecond, pair.alignment.turn, EXPLAINED_KIND | overlay, background);
        const TKey peakKey = Key(pair.pFirst, pair.pSecond, pair.alignment.turn, PEAK_KIND | overlay, background);
        const bool keyed = Keyed(pair.pFirst, pair.pSecond, background);
        double score = aligned;
        peak = 0;
        if (keyed && Stored(peakKey, peak) && (!colour || Stored(scoreKey, score)))
            return score;
        score = ComputeAlignedReading(pair, background, aligned, colour, peak);

        if (keyed)
        {
            std::lock_guard<std::mutex> lock(m_mutex);
            m_scores[peakKey] = TStoredScore{ peak, m_today };
            if (colour)
                m_scores[scoreKey] = TStoredScore{ score, m_today };
            m_changed = true;
        }
        return score;
    }

    // Whether Windows is short of physical memory: free under the smaller
    // of BUTTERAUGLI_FREE_MEMORY_MIN and BUTTERAUGLI_FREE_MEMORY_SHARE of all.
    static bool MemoryLow()
    {
        MEMORYSTATUSEX status;
        status.dwLength = sizeof(status);
        if (!::GlobalMemoryStatusEx(&status))
            return false;
        const TUInt64 floor = std::min<TUInt64>(BUTTERAUGLI_FREE_MEMORY_MIN, status.ullTotalPhys / 100 * BUTTERAUGLI_FREE_MEMORY_SHARE);
        return status.ullAvailPhys < floor;
    }

    // The memory the images may take in this search: a share of the memory
    // free now, and at most the limit in MB when there is one.
    size_t TButteraugliStore::CacheBytes(const TOptions * pOptions)
    {
        MEMORYSTATUSEX status;
        status.dwLength = sizeof(status);
        TUInt64 bytes = TUInt64(BUTTERAUGLI_CACHE_SIZE_DEFAULT_FALLBACK) << 20;
        if (::GlobalMemoryStatusEx(&status))
            bytes = status.ullAvailPhys / 100 * pOptions->advanced.butteraugliCachePercent;
        if (pOptions->advanced.butteraugliCacheSize > 0)
            bytes = std::min<TUInt64>(bytes, TUInt64(pOptions->advanced.butteraugliCacheSize) << 20);
        return size_t(bytes);
    }

    TButteraugliStore::TWorkImagePtr TButteraugliStore::Image(TImageDataPtr pImageData)
    {
        TWorkImagePtr image;
        {
            std::lock_guard<std::mutex> lock(m_mutex);
            auto it = m_images.find(pImageData);
            if (it != m_images.end())
            {
                image = it->second.image;
                m_uses.splice(m_uses.begin(), m_uses, it->second.use);
            }
            else
            {
                image = std::make_shared<TWorkImage>();
                m_uses.push_front(pImageData);
                m_images[pImageData] = TCached{ image, m_uses.begin() };
            }
        }

        // Another thread asking for the same image waits for this decode.
        std::call_once(image->decoded, [&] { Decode(pImageData, *image, true); });

        std::lock_guard<std::mutex> lock(m_mutex);
        auto it = m_images.find(pImageData);
        if (image->bgr && !image->counted && it != m_images.end() && it->second.image == image)
        {
            image->counted = true;
            m_imageBytes += image->Bytes();
        }
        // The two images of the pair being scored stay; the shared pointers
        // keep an evicted image alive while a thread still scores with it.
        while ((m_imageBytes > m_cacheBytes || MemoryLow()) && m_uses.size() > 2)
        {
            auto victim = m_images.find(m_uses.back());
            if (victim->second.image->counted)
                m_imageBytes -= victim->second.image->Bytes();
            m_images.erase(victim);
            m_uses.pop_back();
        }
        return image;
    }

    // The file's picture into image, at the working size or, for a score
    // that needs every pixel, as the file has it; image.bgr stays empty
    // when the file doesn't decode.
    void TButteraugliStore::Decode(TImageDataPtr pImageData, TWorkImage & image, bool working) const
    {
        std::unique_ptr<TImage> pImage(TImage::Load(pImageData->path.Original().c_str(), m_pOptions));
        if (!pImage || !pImage->View())
            return;
        const TView & view = *pImage->View();
        if (view.format != TView::Bgra32 && view.format != TView::Rgba32 && view.format != TView::Rgb24 &&
            view.format != TView::Bgr24 && view.format != TView::Gray8)
            return;

        // With transparency shown, an image with transparent pixels is laid
        // over white and over black at full size, before it is reduced: the
        // colour under a transparent pixel would otherwise bleed into the
        // reduced picture's edges.
        if (m_pOptions->compare.transparentAsShown == TRUE && HasTransparency(view))
        {
            TView white, black;
            LayOver(view, 0xFF, white);
            LayOver(view, 0, black);
            image.bgr = ToWorkImage(white, working);
            image.bgrBlack = ToWorkImage(black, working);
        }
        else
            image.bgr = ToWorkImage(view, working);
    }

    // The picture as B, G, R bytes, reduced to the working size when
    // working is set.
    std::unique_ptr<TView> TButteraugliStore::ToWorkImage(const TView & view, bool working) const
    {
        size_t w = view.width, h = view.height;
        const size_t side = (size_t)m_pOptions->compare.butteraugliSize;
        TView reduced;
        const TView * pSrc = &view;
        if (working && std::max(w, h) > side)
        {
            const double scale = double(side) / std::max(w, h);
            w = std::max<size_t>(1, size_t(w * scale + 0.5));
            h = std::max<size_t>(1, size_t(h * scale + 0.5));
            reduced.Recreate(w, h, view.format);
            AreaResize(view, reduced);
            pSrc = &reduced;
        }

        std::unique_ptr<TView> work(new TView(w, h, TView::Bgr24));
        TView & bgr = *work;
        const TView & src = *pSrc;
        switch (src.format)
        {
        case TView::Bgra32:
            SimdBgraToBgr(src.data, w, h, src.stride, bgr.data, bgr.stride);
            break;
        case TView::Rgba32:
            SimdBgraToRgb(src.data, w, h, src.stride, bgr.data, bgr.stride); // swaps red and blue
            break;
        case TView::Rgb24:
            SimdBgrToRgb(src.data, w, h, src.stride, bgr.data, bgr.stride); // swaps red and blue
            break;
        case TView::Bgr24:
            Simd::Copy(src, bgr);
            break;
        default:
            SimdGrayToBgr(src.data, w, h, src.stride, bgr.data, bgr.stride);
            break;
        }
        return work;
    }

    // Both images at the size of the one with fewer pixels, the other one
    // area-resized to it and taken as the reference, and both cut to what
    // Ignore frame width leaves: compared without the frame, not only
    // scored without it, since Butteraugli's wide filters carry a change in
    // the frame well into the picture. The score is the largest value of
    // the difference map. Two images of one working size have no reference
    // by size, and Butteraugli hides a difference where the reference has
    // detail, so its two directions give two scores: the higher is taken.
    // One direction alone would have to be picked by something that says
    // nothing about the pictures, such as the order of the files, and an
    // edited picture could get the lower of its two scores.
    double TButteraugliStore::Compute(const TView & first, const TView & second, adTransformType transform) const
    {
        TView turned;
        const TView * pFirst = &first;
        if (transform != AD_TRANSFORM_TURN_0)
        {
            Transform(first, turned, transform);
            pFirst = &turned;
        }
        const bool firstIsReference = pFirst->width * pFirst->height >= second.width * second.height;
        const TView & reference = firstIsReference ? *pFirst : second;
        const TView & other = firstIsReference ? second : *pFirst;
        const size_t w = other.width, h = other.height;

        TView resized;
        const TView * pReference = &reference;
        if (reference.width != w || reference.height != h)
        {
            resized.Recreate(w, h, TView::Bgr24);
            AreaResize(reference, resized);
            pReference = &resized;
        }

        const TView a = WithoutFrame(*pReference, m_pOptions);
        const TView b = WithoutFrame(other, m_pOptions);
        if (pReference == &reference)
            return HigherScore(a, b);
        jxl::ImageF diffmap;
        if (!Diffmap(a, b, diffmap))
            return -1;
        return jxl::ButteraugliScoreFromDiffmap(diffmap);
    }

    // One of two pictures laid over each other, with EXPLAIN_RIM more
    // pixels on every side than the part they share: its own where it goes
    // on there, its edge's repeated where it ends. cut: on which sides
    // (left, top, right, bottom) it ends while the other goes on. The other
    // may be filtered from pixels this one never had there.
    struct TSurrounded
    {
        TView view;
        bool cut[4];
    };

    // The four ways ComputeExplained scores a pair in, on the two pictures
    // made ready for them, of one size: start, the larger image reduced by
    // the filter that suits best; target, the smaller one; and back, what
    // target is taken towards. With pAround, start and target as they go
    // on around what is compared: the filters read that, and where a
    // picture was cut, the pixels no filter of it can tell are left out.
    static double ScoreExplained(const TView & start, const TView & target, const TView & back, double plain,
        bool colour, double & peak, const TSurrounded * pAround = NULL)
    {
        double score = plain, lowest = -1;
        peak = 0;
        const auto explain = [&](const TView & from, const TView & to, const TSurrounded * pFrom)
        {
            const size_t w = to.width, h = to.height;
            const auto higher = [&](const TView & filtered, double * pMap)
            {
                if (!pFrom)
                    return HigherScore(filtered, to, pMap);
                const ptrdiff_t left = pFrom->cut[0] ? EXPLAIN_RIM : 0, top = pFrom->cut[1] ? EXPLAIN_RIM : 0;
                const ptrdiff_t right = w - (pFrom->cut[2] ? EXPLAIN_RIM : 0), bottom = h - (pFrom->cut[3] ? EXPLAIN_RIM : 0);
                return HigherScore(filtered.Region(left, top, right, bottom), to.Region(left, top, right, bottom), pMap);
            };
            const TView & around = pFrom ? pFrom->view : from;
            TView filtered, coloured;
            double map[2];
            FitFilters(around, to, &filtered);
            double explained = higher(filtered, map);
            if (explained >= 0)
            {
                score = std::min(score, explained);
                if (lowest < 0 || map[0] < lowest)
                {
                    lowest = map[0];
                    peak = std::max(map[0] - map[1], 0.0);
                }
            }
            TColourFit fit;
            if (colour && FitColour(from, to, fit))
            {
                ApplyColour(around, fit, coloured);
                FitFilters(coloured, to, &filtered);
                explained = higher(filtered, NULL);
                if (explained >= 0)
                    score = std::min(score, explained);
            }
        };
        explain(start, target, pAround);
        explain(target, back, pAround ? pAround + 1 : NULL);
        return score;
    }

    // The pair scored with one image put through what would have made the
    // other from it, in four ways: either image as the one that was saved
    // again, each with a fitted filter alone and with a fitted colour change
    // before it. A larger image is first reduced to the smaller one's size,
    // by the filter whose result a fitted filter takes nearest the smaller
    // image; where its working image is itself a reduction, it is reduced
    // from the file instead, since what a nearest neighbour or a bilinear
    // reduction picks from the full picture is no longer in the working
    // image. Each way is scored with either image as Butteraugli's reference
    // and by the higher of the two, as Compute scores two images of one
    // size: an edit must not pass for a copy by the direction that hides it.
    // The lowest of the four counts, and plain when none is under it.
    // Without colour, only the two ways with a filter alone are scored.
    //
    // peak gets how far the difference sits in one place: of the two ways
    // with a filter alone, the one whose map (the lower of Butteraugli's
    // two directions at each pixel) has the lower largest value, and how
    // far that value stands above the map's 99th percentile. What saving
    // a copy leaves is spread over the picture, so its largest value is
    // little above that percentile; a small edit is a peak on a quiet map.
    // The colour fit is left out of it on purpose: the reading must be the
    // same whether or not the pair was explained.
    double TButteraugliStore::ComputeExplained(TImageDataPtr pFirst, TImageDataPtr pSecond, const TView & first,
        const TView & second, adTransformType transform, const TBackground & background, double plain,
        bool colour, double & peak) const
    {
        TView turned;
        const TView * pTurned = &first;
        if (transform != AD_TRANSFORM_TURN_0)
        {
            Transform(first, turned, transform);
            pTurned = &turned;
        }
        // The larger picture: by the working images, and where those are
        // reductions to one size, by the files.
        const size_t firstArea = pTurned->width * pTurned->height, secondArea = second.width * second.height;
        const size_t firstFile = size_t(pFirst->width) * pFirst->height, secondFile = size_t(pSecond->width) * pSecond->height;
        const bool firstIsLarger = firstArea != secondArea ? firstArea > secondArea : firstFile >= secondFile;
        const TView & larger = firstIsLarger ? *pTurned : second;
        const TView & smaller = firstIsLarger ? second : *pTurned;
        const size_t w = smaller.width, h = smaller.height;
        const TView target = WithoutFrame(smaller, m_pOptions);
        TImageDataPtr pLarger = firstIsLarger ? pFirst : pSecond, pSmaller = firstIsLarger ? pSecond : pFirst;
        const size_t largerFile = firstIsLarger ? firstFile : secondFile;
        // The smaller file's own size, as the comparison holds the picture
        // (the first image is the turned one).
        size_t fileW = pSmaller->width, fileH = pSmaller->height;
        if (!firstIsLarger && (transform & 1))
            std::swap(fileW, fileH);

        TView reduced[REDUCE_FILTER_COUNT];
        TView start = WithoutFrame(larger, m_pOptions), back = start;
        if (larger.width != w || larger.height != h || largerFile > fileW * fileH)
        {
            // The file's picture over the same background as the working
            // images; it stays out of the decoded images' cache, being
            // needed for this pair alone.
            TWorkImage file;
            TView fileBlend, fileTurned;
            const TView * pSource = &larger;
            if (largerFile > larger.width * larger.height)
                Decode(pLarger, file, false);
            if (file.bgr)
            {
                pSource = &Shown(file, background, fileBlend);
                if (firstIsLarger && transform != AD_TRANSFORM_TURN_0)
                {
                    Transform(*pSource, fileTurned, transform);
                    pSource = &fileTurned;
                }
            }
            // Where the smaller file is itself larger than its working
            // image, the copy was made at the file's size: the larger
            // picture is reduced to that size by the filter, and from
            // there to the working size as the smaller one was. Reduced
            // straight to the working size it would lack what the area
            // average of the smaller file left in the working image,
            // which no one filter explains, and a copy in another size
            // would read as changed in places.
            const bool viaFile = (fileW > w || fileH > h) && fileW >= w && fileH >= h &&
                pSource->width >= fileW && pSource->height >= fileH && pSource->width * pSource->height > fileW * fileH;
            double least = -1;
            for (int filter = 0; filter < REDUCE_FILTER_COUNT; ++filter)
            {
                reduced[filter].Recreate(w, h, TView::Bgr24);
                if (viaFile)
                {
                    TView sized(fileW, fileH, TView::Bgr24);
                    Reduce(*pSource, sized, TReduceFilter(filter));
                    AreaResize(sized, reduced[filter]);
                }
                else
                    Reduce(*pSource, reduced[filter], TReduceFilter(filter));
                const TView candidate = WithoutFrame(reduced[filter], m_pOptions);
                const double error = FitFilters(candidate, target, NULL);
                if (least < 0 || error < least)
                {
                    least = error;
                    start = candidate;
                }
            }
            // What the smaller image is taken towards: a reduction that
            // keeps the larger image's detail, for the filter to explain.
            back = WithoutFrame(reduced[REDUCE_LANCZOS], m_pOptions);
        }
        return ScoreExplained(start, target, back, plain, colour, peak);
    }

    // The local colour difference of two views, of any size, in percent: as
    // TImageComparer_LocalColor on thumbnails made from them.
    static double LocalColor(const TView & first, const TView & second)
    {
        const size_t n = COLOR_IMAGE_SIZE, block = COLOR_BLOCK_SIZE;
        TView a(n, n, TView::Bgr24), b(n, n, TView::Bgr24);
        AreaResize(first, a);
        AreaResize(second, b);
        uint64_t worst = 0;
        for (size_t by = 0; by < n; by += block)
        {
            for (size_t bx = 0; bx < n; bx += block)
            {
                uint64_t sum = 0;
                for (size_t y = by; y < by + block; ++y)
                {
                    const TUInt8 * p = a.data + y * a.stride + bx * 3, * q = b.data + y * b.stride + bx * 3;
                    for (size_t i = 0; i < block * 3; ++i)
                    {
                        const int d = int(p[i]) - int(q[i]);
                        sum += uint64_t(d * d);
                    }
                }
                worst = std::max(worst, sum);
            }
        }
        return sqrt(double(worst) / (block * block * 3)) * DENOMINATOR / PIXEL_MAX_DIFFERENCE;
    }

    // The image that shows the picture smaller stays as it is and the other
    // is reduced and laid over it, as in Compute: blowing an image up blurs
    // it, which Butteraugli would score. That isn't always the one with fewer
    // pixels: a crop can have as many as the whole. Transform: second's
    // pixels to first's; frame: the share of each edge to leave out. False
    // when too little is left.
    static bool Overlay(const TView & first, const TView & second, const TAffine & transform, double frame, TOverlay & overlay)
    {
        const bool firstIsLarger = transform.Scale() >= 1;
        const TView & larger = firstIsLarger ? first : second;
        const TView & other = firstIsLarger ? second : first;
        overlay.pOther = &other;
        TAffine t = firstIsLarger ? transform : transform.Inverse();

        TView reduced;
        const TView * pReference = &larger;
        const double scale = t.Scale();
        overlay.reduced = scale > ALIGN_REDUCE_SCALE;
        if (overlay.reduced)
        {
            const size_t w = std::max<size_t>(8, size_t(larger.width / scale + 0.5));
            const size_t h = std::max<size_t>(8, size_t(larger.height / scale + 0.5));
            reduced.Recreate(w, h, TView::Bgr24);
            AreaResize(larger, reduced);
            t = Rescale(larger.width, larger.height, w, h).After(t);
            pReference = &reduced;
        }
        const TView & reference = *pReference;

        TView otherGray(other.width, other.height, TView::Gray8), referenceGray(reference.width, reference.height, TView::Gray8);
        Simd::BgrToGray(other, otherGray);
        Simd::BgrToGray(reference, referenceGray);
        RefineTransform(otherGray.data, other.width, other.height, otherGray.stride,
            referenceGray.data, reference.width, reference.height, referenceGray.stride, t);
        // Two pictures of one size that fit this near to each other's place
        // lie in place: the fit is no finer than that, and a hundredth of
        // a pixel either way decides which edge row the overlap keeps,
        // which moves a bordered copy's score by a third; in place, the
        // pair scores the same whatever fit found it.
        const TAffine inPlace = { 1, 0, 0, 0, 1, 0 };
        if (other.width == reference.width && other.height == reference.height &&
            CornersApart(t, inPlace, other.width, other.height) < ALIGN_IN_PLACE)
            t = inPlace;
        overlay.toLarger = Rescale(reference.width, reference.height, larger.width, larger.height).After(t);

        TBox & box = overlay.box;
        box = OverlapBox(t, other.width, other.height, reference.width, reference.height);
        const ptrdiff_t fx = (ptrdiff_t)ceil(other.width * frame), fy = (ptrdiff_t)ceil(other.height * frame);
        box.left = std::max(box.left, fx);
        box.top = std::max(box.top, fy);
        box.right = std::min(box.right, ptrdiff_t(other.width) - fx);
        box.bottom = std::min(box.bottom, ptrdiff_t(other.height) - fy);
        if (box.Width() < ptrdiff_t(ALIGN_BOX_SIDE_MIN) || box.Height() < ptrdiff_t(ALIGN_BOX_SIDE_MIN))
            return false;

        overlay.warped.Recreate(other.width, other.height, TView::Bgr24);
        WarpBicubic(reference.data, reference.width, reference.height, reference.stride, 3, t,
            overlay.warped.data, overlay.warped.width, overlay.warped.height, overlay.warped.stride);
        return true;
    }

    double TButteraugliStore::ComputeAligned(const TView & first, const TView & second, const TAffine & transform, bool & alike) const
    {
        alike = false;
        TOverlay overlay;
        if (!Overlay(first, second, transform, m_pOptions->advanced.ignoreFrameWidth / double(DENOMINATOR), overlay))
            return -1;
        const TBox & box = overlay.box;
        const TView a = overlay.warped.Region(box.left, box.top, box.right, box.bottom);
        const TView b = overlay.pOther->Region(box.left, box.top, box.right, box.bottom);
        alike = LocalColor(a, b) <= BUTTERAUGLI_CANDIDATE_THRESHOLD;
        // Two pictures at one scale have no reference by size, and which
        // of them was warped hangs on a scale a hair over or under 1: the
        // higher of the two directions, as Compute scores two images of
        // one working size. A larger one that was reduced is the
        // reference, as there.
        if (!overlay.reduced)
            return HigherScore(a, b);
        jxl::ImageF diffmap;
        if (!Diffmap(a, b, diffmap))
            return -1;
        return jxl::ButteraugliScoreFromDiffmap(diffmap);
    }

    // The part of a picture at (left, top) of its w x h pixels, with
    // EXPLAIN_RIM more on every side. view holds it at width x height
    // pixels, which w x h reduces, and more pixels around those; the rim is
    // their area average on the same grid, as part itself is. Where view
    // ends, its edge repeats.
    static void Surround(const TView & view, size_t more, size_t width, size_t height, size_t w, size_t h,
        const TView & part, ptrdiff_t left, ptrdiff_t top, TView & surrounded)
    {
        const ptrdiff_t rim = EXPLAIN_RIM, pw = part.width, ph = part.height;
        surrounded.Recreate(pw + 2 * rim, ph + 2 * rim, TView::Bgr24);
        const double stepX = double(width) / w, stepY = double(height) / h;
        for (ptrdiff_t y = -rim; y < ph + rim; ++y)
        {
            TUInt8 * q = surrounded.data + (y + rim) * surrounded.stride;
            const bool inside = y >= 0 && y < ph;
            if (inside)
                memcpy(q + rim * 3, part.data + y * part.stride, pw * 3);
            for (ptrdiff_t x = -rim; x < pw + rim; ++x)
            {
                if (inside && x == 0)
                    x = pw;
                // What the pixel covers of view's.
                const double x0 = (left + x) * stepX + more, x1 = x0 + stepX, y0 = (top + y) * stepY + more, y1 = y0 + stepY;
                double sum[3] = { 0, 0, 0 }, total = 0;
                for (ptrdiff_t v = ptrdiff_t(floor(y0)); v < y1 - 1e-9; ++v)
                {
                    const double high = std::min(y1, v + 1.0) - std::max(y0, double(v));
                    const TUInt8 * row = view.data + std::min(ptrdiff_t(view.height) - 1, std::max<ptrdiff_t>(0, v)) * view.stride;
                    for (ptrdiff_t u = ptrdiff_t(floor(x0)); u < x1 - 1e-9; ++u)
                    {
                        const double share = high * (std::min(x1, u + 1.0) - std::max(x0, double(u)));
                        const TUInt8 * p = row + std::min(ptrdiff_t(view.width) - 1, std::max<ptrdiff_t>(0, u)) * 3;
                        for (int c = 0; c < 3; ++c)
                            sum[c] += share * p[c];
                        total += share;
                    }
                }
                for (int c = 0; c < 3; ++c)
                    q[(x + rim) * 3 + c] = TUInt8(std::min(255.0, std::max(0.0, total > 0 ? sum[c] / total + 0.5 : 0)));
            }
        }
    }

    // The furthest any corner of a picture goes from one transform to
    // another.
    static double CornersApart(const TAffine & first, const TAffine & second, size_t width, size_t height)
    {
        double furthest = 0;
        for (int corner = 0; corner < 4; ++corner)
        {
            const double x = corner & 1 ? double(width) : 0, y = corner & 2 ? double(height) : 0;
            const double dx = (first.a - second.a) * x + (first.b - second.b) * y + first.c - second.c;
            const double dy = (first.d - second.d) * x + (first.e - second.e) * y + first.f - second.f;
            furthest = std::max(furthest, sqrt(dx * dx + dy * dy));
        }
        return furthest;
    }

    // A transform fitted on the working images, made exact on the files'
    // own pixels: measure(t, error) lays the pair out by t and says how the
    // two still lie apart. A hundredth of a pixel matters here: what a
    // fraction of one leaves along every line is as strong as a faint
    // edit. A crop cut out without resizing lies on whole pixels, and laid
    // so it is the original's bytes.
    template<class TMeasure> static TAffine RefineOnFiles(TMeasure measure, const TAffine & fitted, size_t width, size_t height)
    {
        TAffine best = fitted;
        double least;
        TAffine shift = measure(best, least);
        if (least < 0)
            return fitted;
        for (int pass = 0; pass < ALIGN_FILE_PASSES; ++pass)
        {
            const TAffine next = best.After(shift);
            const double moved = CornersApart(next, best, width, height);
            if (moved > ALIGN_FILE_REACH)
                break;
            double error;
            const TAffine further = measure(next, error);
            if (error < 0 || error >= least)
                break;
            best = next;
            least = error;
            shift = further;
            if (moved < ALIGN_FILE_STEP)
                break;
        }
        const TAffine whole = { 1, 0, floor(best.c + 0.5), 0, 1, floor(best.f + 0.5) };
        if (CornersApart(whole, best, width, height) < ALIGN_FILE_WHOLE)
        {
            double error;
            measure(whole, error);
            if (error >= 0 && error <= least)
                best = whole;
        }
        return best;
    }

    // ComputeExplained's scores for two pictures laid over each other, on
    // what they share. A crop's own program cut and reduced the picture at
    // the files' sizes, while the working images are two area averages on
    // grids of their own, which differ from place to place by what no
    // single filter takes off. So the files are laid over each other: the
    // one that shows the picture larger is reduced to the other's scale by
    // each filter and laid on the other's own pixels, and only then are
    // both brought to the scale the aligned score is taken at, by one area
    // average on one grid.
    double TButteraugliStore::ComputeAlignedReading(const TAlignedPair & pair, const TBackground & background,
        double aligned, bool colour, double & peak)
    {
        peak = 0;
        TWorkImagePtr images[2] = { Image(pair.pFirst), Image(pair.pSecond) };
        if (!images[0]->bgr || !images[1]->bgr)
            return aligned;
        // The first turned as the second lies, here and as its file has it.
        const adTransformType turns[2] = { pair.alignment.turn, AD_TRANSFORM_TURN_0 };
        TView blends[2], workTurned;
        const TView * work[2] = { &Turned(Shown(*images[0], background, blends[0]), turns[0], workTurned),
            &Shown(*images[1], background, blends[1]) };
        TOverlay overlay;
        if (!Overlay(*work[0], *work[1], AtSizes(pair.alignment, *work[0], *work[1]),
            m_pOptions->advanced.ignoreFrameWidth / double(DENOMINATOR), overlay))
            return aligned;

        // Each picture as its file has it.
        const TImageDataPtr data[2] = { pair.pFirst, pair.pSecond };
        TWorkImage decoded[2];
        TView fileBlends[2], fileTurned;
        const TView * files[2] = { work[0], work[1] };
        for (int i = 0; i < 2; ++i)
        {
            if (size_t(data[i]->width) * data[i]->height <= work[i]->width * work[i]->height)
                continue;
            Decode(data[i], decoded[i], false);
            if (decoded[i].bgr)
                files[i] = &Turned(Shown(decoded[i], background, fileBlends[i]), turns[i], fileTurned);
        }

        // From the other's pixels to the larger's, as files; then from the
        // file that shows the picture smaller to the one that shows it
        // larger, which needn't be the same way round.
        const int larger = overlay.firstIsLarger ? 0 : 1;
        const TAffine toFile = Rescale(work[larger]->width, work[larger]->height, files[larger]->width, files[larger]->height)
            .After(overlay.toLarger).After(Rescale(files[1 - larger]->width, files[1 - larger]->height,
                work[1 - larger]->width, work[1 - larger]->height));
        const bool same = toFile.Scale() >= 1;
        const int fine = same ? larger : 1 - larger, coarse = 1 - fine;
        const TAffine toFine = same ? toFile : toFile.Inverse();
        const TView & source = *files[fine], & copy = *files[coarse];

        // The size the coarser file is brought to: the scale of the working
        // image that shows the picture smallest.
        const double fineScale = toFine.Scale();
        const double ratio = std::min(1.0, std::min(double(work[coarse]->width) / copy.width,
            fineScale * work[fine]->width / source.width));
        const size_t w = std::max<size_t>(1, size_t(copy.width * ratio + 0.5));
        const size_t h = std::max<size_t>(1, size_t(copy.height * ratio + 0.5));

        // What the aligned score is taken on, on that size's pixels.
        const TAffine toOther = Rescale(copy.width, copy.height, work[coarse]->width, work[coarse]->height)
            .After(Rescale(w, h, copy.width, copy.height));
        const TAffine toBox = coarse == 1 - larger ? toOther : overlay.toLarger.Inverse().After(toOther);
        const TAffine fromBox = toBox.Inverse();
        double left = 0, top = 0, right = double(w), bottom = double(h);
        for (int i = 0; i < 2; ++i)
        {
            const double y = (i ? overlay.box.bottom : overlay.box.top) - 0.5, x = (i ? overlay.box.right : overlay.box.left) - 0.5;
            const double y2 = (i ? overlay.box.top : overlay.box.bottom) - 0.5, x2 = (i ? overlay.box.left : overlay.box.right) - 0.5;
            for (int k = 0; k < 2; ++k)
            {
                const double px = fromBox.a * x + fromBox.b * (k ? y2 : y) + fromBox.c + 0.5;
                const double py = fromBox.d * (k ? x2 : x) + fromBox.e * y + fromBox.f + 0.5;
                if (i)
                    right = std::min(right, px), bottom = std::min(bottom, py);
                else
                    left = std::max(left, px), top = std::max(top, py);
            }
        }
        const double slack = 1e-6; // a box on the pixels' own borders stays whole
        const ptrdiff_t x0 = ptrdiff_t(ceil(left - slack)), y0 = ptrdiff_t(ceil(top - slack));
        const ptrdiff_t x1 = ptrdiff_t(floor(right + slack)), y1 = ptrdiff_t(floor(bottom + slack));
        if (x1 - x0 < ptrdiff_t(ALIGN_BOX_SIDE_MIN) || y1 - y0 < ptrdiff_t(ALIGN_BOX_SIDE_MIN))
            return aligned;

        const auto toSize = [&](const TView & view, TView & sized)
        {
            if (view.width == w && view.height == h)
                return view.Region(x0, y0, x1, y1);
            sized.Recreate(w, h, TView::Bgr24);
            AreaResize(view, sized);
            return sized.Region(x0, y0, x1, y1);
        };
        TView copySized;
        const TView target = toSize(copy, copySized);

        const bool reduce = fineScale > ALIGN_REDUCE_SCALE;
        const auto reduceBy = [&](int filter, TView & reduced)
        {
            reduced.Recreate(std::max<size_t>(8, size_t(source.width / fineScale + 0.5)),
                std::max<size_t>(8, size_t(source.height / fineScale + 0.5)), TView::Bgr24);
            Reduce(source, reduced, TReduceFilter(filter));
        };
        // The finer file, reduced or as it is, on the coarser one's pixels
        // by t, then at the size wanted; held is what the result points at.
        const auto lay = [&](const TView & from, const TAffine & t, TView & held)
        {
            TView warped(copy.width, copy.height, TView::Bgr24);
            WarpBicubic(from.data, from.width, from.height, from.stride, 3,
                Rescale(source.width, source.height, from.width, from.height).After(t),
                warped.data, warped.width, warped.height, warped.stride);
            TView region = toSize(warped, held);
            if (held.data == NULL)
                held.Swap(warped);
            return region;
        };

        TView lanczos; // the reduction most programs' is nearest to
        const TAffine refined = RefineOnFiles([&](const TAffine & t, double & error)
            {
                TView held;
                if (reduce && lanczos.data == NULL)
                    reduceBy(REDUCE_LANCZOS, lanczos);
                const TView region = lay(reduce ? lanczos : source, t, held);
                TAffine shift;
                error = ResidualShift(region.data, region.stride, target.data, target.stride, region.width, region.height,
                    double(x0), double(y0), shift);
                const TAffine toFull = Rescale(w, h, copy.width, copy.height);
                return toFull.After(shift).After(toFull.Inverse());
            }, toFine, copy.width, copy.height);

        TView laid[REDUCE_FILTER_COUNT];
        TView start, back;
        double least = -1;
        int suited = REDUCE_AREA;
        for (int filter = 0; filter < (reduce ? REDUCE_FILTER_COUNT : 1); ++filter)
        {
            TView reduced;
            const TView * pReduced = reduce ? &reduced : &source;
            if (reduce && filter == REDUCE_LANCZOS)
                pReduced = &lanczos;
            else if (reduce)
                reduceBy(filter, reduced);
            TView candidate = lay(*pReduced, refined, laid[filter]);
            const double error = reduce ? FitFilters(candidate, target, NULL) : 0;
            if (least < 0 || error < least)
            {
                least = error;
                start = candidate;
                suited = filter;
            }
            if (filter == (reduce ? REDUCE_LANCZOS : 0))
                back = candidate;
        }

        // What either picture shows around the part they share.
        TSurrounded around[2];
        {
            TView reduced;
            if (reduce && suited != REDUCE_LANCZOS)
                reduceBy(suited, reduced);
            const TView & from = !reduce ? source : suited == REDUCE_LANCZOS ? lanczos : reduced;
            // The finer file on the coarser one's pixels again, and on as
            // many around them as the rim takes.
            const size_t more = size_t(ceil(EXPLAIN_RIM * std::max(double(copy.width) / w, double(copy.height) / h))) + 1;
            TView wide(copy.width + 2 * more, copy.height + 2 * more, TView::Bgr24);
            const TAffine inner = { 1, 0, -double(more), 0, 1, -double(more) };
            WarpBicubic(from.data, from.width, from.height, from.stride, 3,
                Rescale(source.width, source.height, from.width, from.height).After(refined).After(inner),
                wide.data, wide.width, wide.height, wide.stride);
            Surround(wide, more, copy.width, copy.height, w, h, start, x0, y0, around[0].view);
        }
        Surround(copy, 0, copy.width, copy.height, w, h, target, x0, y0, around[1].view);
        const TAffine toSource = refined.After(Rescale(w, h, copy.width, copy.height));
        for (int side = 0; side < 4; ++side)
        {
            // The middle of the rim beyond this side.
            const double beyond = (EXPLAIN_RIM + 1) / 2.0;
            const double x = side == 0 ? x0 - beyond : side == 2 ? x1 - 1 + beyond : (x0 + x1 - 1) / 2.0;
            const double y = side == 1 ? y0 - beyond : side == 3 ? y1 - 1 + beyond : (y0 + y1 - 1) / 2.0;
            const double sx = toSource.a * x + toSource.b * y + toSource.c, sy = toSource.d * x + toSource.e * y + toSource.f;
            const bool sourceGoesOn = sx >= 0 && sy >= 0 && sx <= source.width - 1.0 && sy <= source.height - 1.0;
            const bool copyGoesOn = x >= 0 && y >= 0 && x <= w - 1.0 && y <= h - 1.0;
            around[0].cut[side] = !sourceGoesOn && copyGoesOn;
            around[1].cut[side] = sourceGoesOn && !copyGoesOn;
        }
        return ScoreExplained(start, target, back, aligned, colour, peak, around);
    }

    void TButteraugliStore::Load()
    {
        std::ifstream file(m_path.c_str(), std::ios::binary);
        if (!file)
            return;
        TUInt32 header[3] = { 0 };
        TUInt64 count = 0;
        file.read((char*)header, sizeof(header));
        file.read((char*)&count, sizeof(count));
        if (!file || header[0] != SCORE_FILE_SIGNATURE || (header[1] != 1 && header[1] != SCORE_FILE_FORMAT) ||
            header[2] != BUTTERAUGLI_SCORE_VERSION)
            return;
        m_scores.reserve((size_t)count);
        for (TUInt64 i = 0; i < count; ++i)
        {
            TKey key;
            TStoredScore stored = { 0, m_today }; // format 1: as if used today
            file.read((char*)&key, sizeof(key));
            file.read((char*)&stored.score, sizeof(stored.score));
            if (header[1] == SCORE_FILE_FORMAT)
                file.read((char*)&stored.day, sizeof(stored.day));
            if (!file)
                break;
            m_scores[key] = stored;
        }
    }

    // To a temporary file first, which then replaces the old one: a search
    // stopped while saving keeps the scores saved before.
    void TButteraugliStore::Save() const
    {
        const TString temporary = m_path + TEXT(".tmp");
        {
            std::ofstream file(temporary.c_str(), std::ios::binary | std::ios::trunc);
            if (!file)
                return;
            const TUInt32 header[3] = { SCORE_FILE_SIGNATURE, SCORE_FILE_FORMAT, BUTTERAUGLI_SCORE_VERSION };
            TUInt64 count = 0;
            for (auto & entry : m_scores)
                count += Fresh(entry.second.day) ? 1 : 0;
            file.write((const char*)header, sizeof(header));
            file.write((const char*)&count, sizeof(count));
            for (auto & entry : m_scores)
            {
                if (!Fresh(entry.second.day))
                    continue;
                file.write((const char*)&entry.first, sizeof(entry.first));
                file.write((const char*)&entry.second.score, sizeof(entry.second.score));
                file.write((const char*)&entry.second.day, sizeof(entry.second.day));
            }
            if (!file)
                return;
        }
        ::MoveFileEx(temporary.c_str(), m_path.c_str(), MOVEFILE_REPLACE_EXISTING);
    }

    // One file's keypoints at one level in the keypoints' file, before its
    // points.
    struct TKeypointRecord
    {
        TUInt32 crc, shown;
        TUInt64 size;
        TUInt32 day, width, height, count, level;
        float unit;
    };
    static_assert(sizeof(TKeypointRecord) == 40, "TKeypointRecord is written to the file as it is");

    // Only the entries at this search's level of files the size of one of its
    // images: the file holds every image searched within
    // BUTTERAUGLI_STORE_DAYS, at each level it was searched at.
    void TButteraugliStore::LoadKeypoints(TEngine *pEngine)
    {
        std::unordered_set<TUInt64> sizes;
        for (TImageDataPtr pImageData : *pEngine->ImageDataPtrs())
            sizes.insert(pImageData->size);
        const TUInt32 level = TUInt32(m_pLevel - ALIGN_LEVELS);
        std::ifstream file(m_keypointPath.c_str(), std::ios::binary);
        if (!file)
            return;
        TUInt32 header[3] = { 0 };
        file.read((char*)header, sizeof(header));
        if (!file || header[0] != KEYPOINT_FILE_SIGNATURE || header[1] != KEYPOINT_FILE_FORMAT ||
            header[2] != ALIGN_KEYPOINTS_VERSION)
            return;
        TKeypointRecord record;
        while (file.read((char*)&record, sizeof(record)))
        {
            const size_t n = record.count;
            if (record.level != level || sizes.count(record.size) == 0)
            {
                file.seekg(std::streamoff(KeypointBytes(n)), std::ios::cur);
                continue;
            }
            std::shared_ptr<TKeypoints> keypoints = std::make_shared<TKeypoints>();
            keypoints->width = record.width;
            keypoints->height = record.height;
            keypoints->unit = record.unit;
            keypoints->x.resize(n);
            keypoints->y.resize(n);
            keypoints->size.resize(n);
            keypoints->direction.resize(n);
            keypoints->words.resize(DescriptionWords(n));
            file.read((char*)keypoints->x.data(), n * sizeof(uint16_t));
            file.read((char*)keypoints->y.data(), n * sizeof(uint16_t));
            file.read((char*)keypoints->size.data(), n);
            file.read((char*)keypoints->direction.data(), n);
            file.read((char*)keypoints->words.data(), keypoints->words.size() * sizeof(uint32_t));
            if (!file)
                break;
            const TKeypointKey key = { record.crc, record.shown, record.size, record.level };
            m_storedKeypoints[key] = TStoredKeypoints{ keypoints, record.day };
        }

        // The images known already take next to no time.
        sizes.clear();
        for (const auto & entry : m_storedKeypoints)
            sizes.insert(entry.first.size);
        size_t known = 0;
        for (TImageDataPtr pImageData : *pEngine->ImageDataPtrs())
            known += sizes.count(pImageData->size);
        if (m_alignedSearch.imageCount > 0)
            m_alignedSearch.loadSeconds = adUInt64(double(m_alignedSearch.loadSeconds) *
                (1 - std::min(1.0, double(known) / double(m_alignedSearch.imageCount))));
    }

    // The old file's entries of other images while fresh, then this search's,
    // to a temporary file that then replaces the old one.
    void TButteraugliStore::SaveKeypoints() const
    {
        const TString temporary = m_keypointPath + TEXT(".tmp");
        {
            std::ofstream out(temporary.c_str(), std::ios::binary | std::ios::trunc);
            if (!out)
                return;
            const TUInt32 header[3] = { KEYPOINT_FILE_SIGNATURE, KEYPOINT_FILE_FORMAT, ALIGN_KEYPOINTS_VERSION };
            out.write((const char*)header, sizeof(header));
            std::ifstream in(m_keypointPath.c_str(), std::ios::binary);
            TUInt32 old[3] = { 0 };
            if (in && in.read((char*)old, sizeof(old)) && old[0] == KEYPOINT_FILE_SIGNATURE &&
                old[1] == KEYPOINT_FILE_FORMAT && old[2] == ALIGN_KEYPOINTS_VERSION)
            {
                TKeypointRecord record;
                std::vector<char> points;
                while (in.read((char*)&record, sizeof(record)))
                {
                    points.resize(KeypointBytes(record.count));
                    if (!in.read(points.data(), points.size()))
                        break;
                    const TKeypointKey key = { record.crc, record.shown, record.size, record.level };
                    if (m_storedKeypoints.count(key) || !Fresh(record.day))
                        continue;
                    out.write((const char*)&record, sizeof(record));
                    out.write(points.data(), points.size());
                }
            }
            for (auto & entry : m_storedKeypoints)
            {
                if (!Fresh(entry.second.day))
                    continue;
                const TKeypoints & k = *entry.second.keypoints;
                const TKeypointRecord record = { entry.first.crc, entry.first.shown, entry.first.size,
                    entry.second.day, TUInt32(k.width), TUInt32(k.height), TUInt32(k.Size()), entry.first.level, k.unit };
                out.write((const char*)&record, sizeof(record));
                out.write((const char*)k.x.data(), k.Size() * sizeof(uint16_t));
                out.write((const char*)k.y.data(), k.Size() * sizeof(uint16_t));
                out.write((const char*)k.size.data(), k.Size());
                out.write((const char*)k.direction.data(), k.Size());
                out.write((const char*)k.words.data(), k.words.size() * sizeof(uint32_t));
            }
            if (!out)
                return;
        }
        ::MoveFileEx(temporary.c_str(), m_keypointPath.c_str(), MOVEFILE_REPLACE_EXISTING);
    }

    //-------------------------------------------------------------------------
    void DifferenceMap(const TView & first, const TView & second, size_t width, size_t height, float * pMap)
    {
        const bool firstIsReference = first.width * first.height >= second.width * second.height;
        const TView * pictures[2] = { firstIsReference ? &first : &second, firstIsReference ? &second : &first };
        TView bgr[2];
        for (int i = 0; i < 2; ++i)
        {
            TView resized(width, height, TView::Bgra32);
            AreaResize(*pictures[i], resized);
            bgr[i].Recreate(width, height, TView::Bgr24);
            SimdBgraToBgr(resized.data, width, height, resized.stride, bgr[i].data, bgr[i].stride);
        }
        jxl::ImageF diffmap;
        if (!Diffmap(bgr[0], bgr[1], diffmap))
            throw std::bad_alloc();
        for (size_t y = 0; y < height; ++y)
            memcpy(pMap + y * width, diffmap.ConstRow(y), width * sizeof(float));
    }
    //-------------------------------------------------------------------------
    static void ToWorkImage(const TView & bgra, size_t width, size_t height, TView & bgr)
    {
        TView resized(width, height, TView::Bgra32);
        AreaResize(bgra, resized);
        bgr.Recreate(width, height, TView::Bgr24);
        SimdBgraToBgr(resized.data, width, height, resized.stride, bgr.data, bgr.stride);
    }

    // Whether simply stretching one picture over the other, as DifferenceMap
    // does, lands every corner where the transform puts it. Butteraugli marks
    // edges that lie a fraction of a pixel apart, so nearly isn't enough.
    static bool StretchFits(const TAffine & t, const TView & from, const TView & to)
    {
        const TAffine stretch = Rescale(from.width, from.height, to.width, to.height);
        for (int i = 0; i < 4; ++i)
        {
            const double x = (i & 1) ? double(from.width) : 0, y = (i & 2) ? double(from.height) : 0;
            if (hypot(t.a * x + t.b * y + t.c - (stretch.a * x + stretch.c),
                t.d * x + t.e * y + t.f - (stretch.e * y + stretch.f)) >= ALIGN_STRETCH_TOLERANCE)
                return false;
        }
        return true;
    }

    bool AlignedDifferenceMaps(const TView & first, const TView & second, size_t firstWidth, size_t firstHeight, float * pFirstMap,
        size_t secondWidth, size_t secondHeight, float * pSecondMap)
    {
        // The highest level, whatever the search ran at: it is one pair.
        const auto keypointsOf = [](const TView & bgra)
        {
            TView gray(bgra.width, bgra.height, TView::Gray8);
            Simd::BgraToGray(bgra, gray);
            TKeypoints keypoints;
            ImageKeypoints(gray, ALIGN_LEVELS[ALIGN_LEVEL_COUNT - 1], keypoints);
            return keypoints;
        };
        std::future<TKeypoints> ofSecond = std::async(std::launch::async, [&]() { return keypointsOf(second); });
        const TKeypoints a = keypointsOf(first), b = ofSecond.get();
        // As they are, and mirrored only where that fails: a symmetrical
        // picture aligns both ways.
        TAlignment alignment;
        if (!AlignPictures(a, b, false, alignment) && !AlignPictures(a, b, true, alignment))
            return false;

        TView firstAsIs, firstTurned, secondImage;
        ToWorkImage(first, firstWidth, firstHeight, firstAsIs);
        ToWorkImage(second, secondWidth, secondHeight, secondImage);
        const TView & firstImage = Turned(firstAsIs, alignment.turn, firstTurned);
        TOverlay overlay;
        if (!Overlay(firstImage, secondImage, AtSizes(alignment, firstImage, secondImage), 0, overlay))
            return false;
        const TView & other = *overlay.pOther, & larger = overlay.firstIsLarger ? firstImage : secondImage;
        if (alignment.turn == AD_TRANSFORM_TURN_0 && StretchFits(overlay.toLarger, other, larger))
            return false;

        const TBox & box = overlay.box;
        jxl::ImageF diffmap;
        if (!Diffmap(overlay.warped.Region(box.left, box.top, box.right, box.bottom),
            other.Region(box.left, box.top, box.right, box.bottom), diffmap))
            throw std::bad_alloc();

        std::fill(pFirstMap, pFirstMap + firstWidth * firstHeight, 0.0f);
        std::fill(pSecondMap, pSecondMap + secondWidth * secondHeight, 0.0f);
        // The first's map is made as the picture was turned, then put back.
        std::vector<float> turnedMap(alignment.turn == AD_TRANSFORM_TURN_0 ? 0 : firstWidth * firstHeight, 0.0f);
        float * pFirstLaid = turnedMap.empty() ? pFirstMap : turnedMap.data();
        float * pOtherMap = overlay.firstIsLarger ? pSecondMap : pFirstLaid;
        float * pLargerMap = overlay.firstIsLarger ? pFirstLaid : pSecondMap;
        for (ptrdiff_t y = box.top; y < box.bottom; ++y)
            memcpy(pOtherMap + y * other.width + box.left, diffmap.Row(y - box.top), box.Width() * sizeof(float));
        const TAffine back = overlay.toLarger.Inverse();
        for (size_t y = 0; y < larger.height; ++y)
        {
            for (size_t x = 0; x < larger.width; ++x)
            {
                const ptrdiff_t ox = ptrdiff_t(floor(back.a * x + back.b * y + back.c + 0.5));
                const ptrdiff_t oy = ptrdiff_t(floor(back.d * x + back.e * y + back.f + 0.5));
                if (ox >= box.left && ox < box.right && oy >= box.top && oy < box.bottom)
                    pLargerMap[y * larger.width + x] = diffmap.Row(oy - box.top)[ox - box.left];
            }
        }
        if (!turnedMap.empty())
        {
            const TAffine turn = TurnPixels(firstWidth, firstHeight, alignment.turn);
            for (size_t y = 0; y < firstHeight; ++y)
            {
                for (size_t x = 0; x < firstWidth; ++x)
                {
                    const size_t tx = size_t(turn.a * x + turn.b * y + turn.c), ty = size_t(turn.d * x + turn.e * y + turn.f);
                    pFirstMap[y * firstWidth + x] = turnedMap[ty * firstImage.width + tx];
                }
            }
        }
        return true;
    }
}
