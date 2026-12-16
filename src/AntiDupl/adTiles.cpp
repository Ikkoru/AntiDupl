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
#include <algorithm>
#include <climits>
#include <cstdlib>
#include <cstring>
#include <vector>

#include <xxhash.h>

#include "adDataCollector.h"
#include "adImage.h"
#include "adImageData.h"
#include "adOptions.h"
#include "adTiles.h"

namespace ad
{
    static bool Readable(const TView & view)
    {
        return view.format == TView::Bgra32 || view.format == TView::Rgba32 || view.format == TView::Rgb24 ||
            view.format == TView::Bgr24 || view.format == TView::Gray8;
    }

    // One row of the image as B, G, R bytes.
    static void BgrRow(const TView & view, size_t y, TUInt8 * bgr)
    {
        const TUInt8 * src = view.data + y*view.stride;
        switch (view.format)
        {
        case TView::Bgra32:
            SimdBgraToBgr(src, view.width, 1, view.stride, bgr, view.width*3);
            break;
        case TView::Rgba32:
            SimdBgraToRgb(src, view.width, 1, view.stride, bgr, view.width*3); // swaps red and blue
            break;
        case TView::Rgb24:
            SimdBgrToRgb(src, view.width, 1, view.stride, bgr, view.width*3); // swaps red and blue
            break;
        case TView::Bgr24:
            memcpy(bgr, src, view.width*3);
            break;
        default:
            SimdGrayToBgr(src, view.width, 1, view.stride, bgr, view.width*3);
            break;
        }
    }

    // Whether a tile, B, G, R bytes without gaps, has a block whose
    // brightness spans TILE_DETAIL_RANGE levels.
    static bool HasDetail(const TUInt8 * tile)
    {
        const int range = TILE_DETAIL_RANGE*1000;
        for (size_t by = 0; by < TILE_SIZE; by += TILE_BLOCK_SIZE)
        {
            for (size_t bx = 0; bx < TILE_SIZE; bx += TILE_BLOCK_SIZE)
            {
                int low = INT_MAX, high = 0;
                for (size_t y = by; y < by + TILE_BLOCK_SIZE; ++y)
                {
                    const TUInt8 * p = tile + 3*(y*TILE_SIZE + bx);
                    for (size_t x = 0; x < TILE_BLOCK_SIZE; ++x, p += 3)
                    {
                        const int luma = 114*p[0] + 587*p[1] + 299*p[2];
                        low = std::min(low, luma);
                        high = std::max(high, luma);
                    }
                }
                if (high - low >= range)
                    return true;
            }
        }
        return false;
    }

    void FillTiles(const TView & shown, TTiles & tiles)
    {
        tiles.clear();
        if (!Readable(shown))
        {
            tiles.resize(TileCount(shown.width, shown.height), 0);
            return;
        }
        const size_t across = shown.width/TILE_SIZE, down = shown.height/TILE_SIZE;
        tiles.reserve(across*down);
        const size_t tileRow = TILE_SIZE*3, rowSize = shown.width*3;
        std::vector<TUInt8> rows(TILE_SIZE*rowSize), tile(TILE_SIZE*tileRow);
        for (size_t ty = 0; ty < down && across > 0; ++ty)
        {
            for (size_t y = 0; y < TILE_SIZE; ++y)
                BgrRow(shown, ty*TILE_SIZE + y, rows.data() + y*rowSize);
            for (size_t tx = 0; tx < across; ++tx)
            {
                for (size_t y = 0; y < TILE_SIZE; ++y)
                    memcpy(tile.data() + y*tileRow, rows.data() + y*rowSize + tx*tileRow, tileRow);
                const TUInt64 hash = XXH3_64bits(tile.data(), tile.size());
                tiles.push_back((hash & ~TUInt64(1)) | TUInt64(HasDetail(tile.data()) ? 1 : 0));
            }
        }
    }

    double SharedTiles(const TTiles & first, const TTiles & second)
    {
        if (first.size() != second.size())
            return 0;
        size_t detail = 0, shared = 0;
        const TUInt64 * a = first.data(), * b = second.data();
        for (size_t i = 0, n = first.size(); i < n; ++i)
        {
            // The same pixels have the same detail, so the lowest bit of
            // either says it all for an equal tile.
            const TUInt64 busy = (a[i] | b[i]) & 1;
            detail += size_t(busy);
            shared += size_t(busy) & size_t(a[i] == b[i]);
        }
        return detail == 0 ? 0 : double(shared)/double(detail);
    }
    //-------------------------------------------------------------------------
    struct TTileReader::TShown
    {
        std::unique_ptr<TImage> image;
        TView white; // the image over white when it has transparent pixels
        const TView * view;
    };

    TTileReader::TTileReader(const TOptions * pOptions)
        :m_pOptions(pOptions),
        m_pKept(NULL)
    {
    }

    TTileReader::~TTileReader()
    {
    }

    void TTileReader::Free()
    {
        m_pKept = NULL;
        m_pKeptShown.reset();
    }

    // The image as FillTiles got it; NULL when it can't be decoded or is not
    // the one whose table was made any more.
    std::unique_ptr<TTileReader::TShown> TTileReader::Load(TImageDataPtr pImageData) const
    {
        std::unique_ptr<TShown> shown(new TShown);
        shown->image.reset(TImage::Load(pImageData->path.Original().c_str(), m_pOptions));
        if (!shown->image || !shown->image->View())
            return nullptr;
        shown->view = shown->image->View();
        if (!Readable(*shown->view) || shown->view->width != pImageData->width || shown->view->height != pImageData->height)
            return nullptr;
        if (m_pOptions->compare.transparentAsShown == TRUE && HasTransparency(*shown->view))
        {
            LayOver(*shown->view, 0xFF, shown->white);
            shown->view = &shown->white;
        }
        return shown;
    }

    TTileReading TTileReader::Read(TImageDataPtr pFirst, TImageDataPtr pSecond)
    {
        TTileReading reading;
        if (!pFirst->tiled || !pSecond->tiled || pFirst->width != pSecond->width || pFirst->height != pSecond->height)
            return reading;
        if (pFirst->data->pixelHash != 0 && pFirst->data->pixelHash == pSecond->data->pixelHash)
            return reading;
        reading.shared = SharedTiles(pFirst->tiles, pSecond->tiles);
        if (reading.shared < TILE_LARGEST_SHARE_MIN)
            return reading;

        if (m_pKept != pFirst)
        {
            Free();
            m_pKeptShown = Load(pFirst);
            m_pKept = pFirst;
        }
        const std::unique_ptr<TShown> second = m_pKeptShown ? Load(pSecond) : nullptr;
        if (!second)
            return reading;
        const TView & a = *m_pKeptShown->view, & b = *second->view;
        const size_t rowSize = a.width*3;
        std::vector<TUInt8> rowA(rowSize), rowB(rowSize);
        int largest = 0;
        for (size_t y = 0; y < a.height && largest < 0xFF; ++y)
        {
            BgrRow(a, y, rowA.data());
            BgrRow(b, y, rowB.data());
            for (size_t i = 0; i < rowSize; ++i)
                largest = std::max(largest, abs(int(rowA[i]) - int(rowB[i])));
        }
        reading.largest = largest;
        return reading;
    }
    //-------------------------------------------------------------------------
}
