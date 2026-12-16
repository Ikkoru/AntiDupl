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
#ifndef __adTiles_h__
#define __adTiles_h__

#include <memory>
#include <vector>

#include "adConfig.h"

namespace ad
{
    struct TImageData;
    struct TOptions;
    class TImage;
    typedef TImageData* TImageDataPtr;
    //-------------------------------------------------------------------------
    // What two files of one pixel size share bit for bit. Two pictures of one
    // export (a drawing with and without a layer, frames of an animation, a
    // batch of JPEGs saved alike) are identical wherever the drawing is the
    // same; a picture saved again is identical nowhere, but for a JPEG saved
    // again at its own settings. So a pair that shares a good part of its
    // tiles and not all is a pair of variants, however low it scores.

    // How many tiles an image of this size has: TILE_SIZE square ones from
    // its top left corner; the rest at the right and at the bottom is left
    // out.
    inline size_t TileCount(size_t width, size_t height)
    {
        return (width/TILE_SIZE)*(height/TILE_SIZE);
    }

    // The image's table, row by row: a hash of each tile's pixels, its lowest
    // bit set when the tile has detail (TILE_DETAIL_RANGE). The same for the
    // same pixels whatever the decoder's channel order. shown is the image as
    // shown over white: the colour under a transparent pixel doesn't count.
    // For a pixel format that isn't read here, tiles without detail.
    typedef std::vector<TUInt64> TTiles;
    void FillTiles(const TView & shown, TTiles & tiles);

    // Of the tiles with detail in either image, the share that is the same in
    // both; 0 when none has any, or the tables are of different sizes.
    double SharedTiles(const TTiles & first, const TTiles & second);

    // The reading of a pair in the results; both 0 without one.
    struct TTileReading
    {
        double shared; // SharedTiles
        TInt32 largest; // the largest difference of one channel in one pixel, read from TILE_LARGEST_SHARE_MIN up
        TTileReading() : shared(0), largest(0) {}
    };

    // Reads pairs for one compare thread. The largest difference takes both
    // images decoded at full size; the first one is kept, as a thread's pairs
    // come in runs with the same one.
    class TTileReader
    {
    public:
        TTileReader(const TOptions * pOptions);
        ~TTileReader();

        // For two images neither of which is turned. None for two with the
        // same pixels.
        TTileReading Read(TImageDataPtr pFirst, TImageDataPtr pSecond);

        // Lets the kept image go.
        void Free();

    private:
        struct TShown;
        std::unique_ptr<TShown> Load(TImageDataPtr pImageData) const;

        const TOptions * m_pOptions;
        TImageDataPtr m_pKept;
        std::unique_ptr<TShown> m_pKeptShown;
    };
    //-------------------------------------------------------------------------
}

#endif//__adTiles_h__
