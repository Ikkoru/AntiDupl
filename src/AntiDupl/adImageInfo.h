/*
* AntiDupl.NET Program (http://ermig1979.github.io/AntiDupl).
*
* Copyright (c) 2002-2023 Yermalayeu Ihar,
*               2013-2018 Borisov Dmitry.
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
#ifndef __adImageInfo_h__
#define __adImageInfo_h__

#include "adConfig.h"
#include "adPath.h"
#include "adImageExif.h"

namespace ad
{
    struct TImageInfo
    {
        TPath path;
        TUInt64 size;
        TUInt64 time;
        TUInt32 hash;
        TImageType type;
        TUInt32 width;
        TUInt32 height;
		double blockiness;
		double blurring;
		// How the file stores the image, and for a JPEG the IJG quality of
		// its own quantisation table, 1-100; for another lossy file the
		// quality on its own format's scale, or 0 (adCompression.h).
		adCompressionType compression;
		TInt32 jpegQuality;
		bool jpegQualityStandard;
		// The IJG quality of the strongest JPEG save the pixels show, whatever
		// the format now (adJpegTrace.h); 0 when none shows, -1 when not looked
		// for (the option is off, or the file is neither lossless nor JPEG).
		TInt32 jpegTrace;
		// A JPEG's chroma layout (TCompression::chroma, 10 or more); -1 for
		// another file, and for a JPEG's or another lossy file's record of
		// an older database until the file's header is read for it
		// (TImageData::HeaderReadingNeed).
		TInt32 jpegChroma;
		// How strongly a lossless file's pixels show a lossy WebP or AVIF
		// save (adLossyTrace.h): 100 times the detector's score where that
		// is over its limit, 0 where it is not, -1 when not looked for (the
		// option is off, or the file is not lossless).
		TInt32 lossyTrace;
		// What a lossy AVIF's or JPEG XL's headers show beside the quality
		// number (adCodecKind in AntiDupl.h); 0 for any other file that was
		// asked, -1 for a record of an older database until the file's
		// header is read for it (TImageData::HeaderReadingNeed).
		TInt32 codecKind;
		// What a JPEG is worth restored, as a plain JPEG's quality
		// (adRestorable.h); 0 for a JPEG the estimate does not read, -1
		// where not estimated: another file, the option off, or a record
		// of an older database until the file is read for it.
		TInt32 restoredQuality;
		// What a JPEG is worth as it is, on the same scale: its number
		// with the colour stored whole, less with a half or a quarter of
		// the colour samples, by as much as the picture's colour suffered for it
		// (adRestorable.h); 0 for a JPEG without an estimate of it, -1 as
		// restoredQuality's.
		TInt32 ownQuality;
		// The bounds restoredQuality lies between for nine files in ten
		// (adRestorable.h): what a mark compares; 0 and -1 as its.
		TInt32 restoredLow;
		TInt32 restoredHigh;
		// A record of an older database whose compression, number and kind
		// this build reads otherwise: all of them are taken from the file
		// again, undecoded (TImageData::HeaderReadingNeed). Not stored.
		bool storageStale;
		TImageExif imageExif;

        size_t index;

		size_t group;
        int links;
        bool removed;
		bool selected;
        
        TImageInfo();
        TImageInfo(const TString& path_);
        TImageInfo(const TString& path_, TUInt64 size_, TUInt64 time_);
        TImageInfo(const TImageInfo& imageInfo);
        virtual ~TImageInfo();

        TImageInfo& operator = (const TImageInfo& imageInfo);

        bool operator==(const TImageInfo& imageInfo) const;
        inline bool operator!=(const TImageInfo& imageInfo) const { return !(*this == imageInfo); }
        inline bool operator>(const TImageInfo& imageInfo) const { return TPath::BiggerByPath(path, imageInfo.path); }
        inline bool operator<(const TImageInfo& imageInfo) const { return TPath::LesserByPath(path, imageInfo.path); }

        bool Actual(bool update = false);

        void Rename(const TString& newPath);

        bool Export(adImageInfoPtrA pImageInfo) const;
        bool Export(adImageInfoPtrW pImageInfo) const;

		TUInt32 Area() const {return width*height;}
private:
        int _actual;

        void Init();
    };

    typedef TImageInfo* TImageInfoPtr;
}

#endif/*__adImageInfo_h__*/