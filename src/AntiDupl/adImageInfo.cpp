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
#include "adIO.h"
#include "adImageInfo.h"

namespace ad
{
    void TImageInfo::Init()
    {
        size = 0;
        time = 0;
        hash = 0;
        _actual = AD_UNDEFINED;

        type = AD_IMAGE_UNDEFINE;
        width = 0;
        height = 0;
		blockiness = -1.0;
		blurring = -1.0;
		compression = AD_COMPRESSION_UNDEFINED;
		jpegQuality = 0;
		jpegQualityStandard = false;
		jpegTrace = -1;
		jpegChroma = -1;
		lossyTrace = -1;
		codecKind = -1;
		restoredQuality = -1;
		ownQuality = -1;
		restoredLow = -1;
		restoredHigh = -1;
		storageStale = false;
		imageExif;

        index = AD_UNDEFINED;
        group = AD_UNDEFINED;
        links = 0;
        removed = false;
		selected = false;
    }

    TImageInfo::TImageInfo() 
    { 
        Init(); 
    }

    TImageInfo::TImageInfo(const TString& path_)
    {
        Init();
        WIN32_FILE_ATTRIBUTE_DATA fileAttributeData;
        if (GetFileAttributesEx(path_.c_str(), GetFileExInfoStandard,
            &fileAttributeData))
        {
            path = path_;
            size = TUInt64(fileAttributeData.nFileSizeLow) +
                TUInt64(fileAttributeData.nFileSizeHigh) * 0x100000000;
            time = *(TUInt64*)&fileAttributeData.ftLastWriteTime;
            hash = path.GetCrc32();
            _actual = 1;
        }
        else
        {
            _actual = 0;
        }
    }

    TImageInfo::TImageInfo(const TString& path_, TUInt64 size_, TUInt64 time_)
    { 
        Init(); 
        path = path_;
        size = size_;
        time = time_;
        hash = path.GetCrc32();
    }

    TImageInfo::TImageInfo(const TImageInfo& imageInfo)
    {
        *this = imageInfo;
    }
    
    TImageInfo::~TImageInfo()
    {
    }

    TImageInfo& TImageInfo::operator = (const TImageInfo& imageInfo)
    {
        path = imageInfo.path;
        size = imageInfo.size;
        time = imageInfo.time;
        hash = imageInfo.hash;
        _actual = imageInfo._actual;

        type = imageInfo.type;
        width = imageInfo.width;
        height = imageInfo.height;
		blockiness = imageInfo.blockiness;
		blurring = imageInfo.blurring;
		compression = imageInfo.compression;
		jpegQuality = imageInfo.jpegQuality;
		jpegQualityStandard = imageInfo.jpegQualityStandard;
		jpegTrace = imageInfo.jpegTrace;
		jpegChroma = imageInfo.jpegChroma;
		lossyTrace = imageInfo.lossyTrace;
		codecKind = imageInfo.codecKind;
		restoredQuality = imageInfo.restoredQuality;
		ownQuality = imageInfo.ownQuality;
		restoredLow = imageInfo.restoredLow;
		restoredHigh = imageInfo.restoredHigh;
		storageStale = imageInfo.storageStale;
		imageExif = imageInfo.imageExif;

        index = imageInfo.index;
        group = imageInfo.group;
        links = imageInfo.links;
        removed = imageInfo.removed;

        return *this;
    }

    bool TImageInfo::operator==(const TImageInfo& imageInfo) const
    {
        return
            hash == imageInfo.hash &&
            TPath::EqualByPath(path, imageInfo.path) &&
            size == imageInfo.size &&
            time == imageInfo.time;
    }

    bool TImageInfo::Actual(bool update)
    {
        if (update || _actual == AD_UNDEFINED)
        {
            _actual = (*this == TImageInfo(path.Original())) ? 1 : 0;
        }
        return _actual > 0;
    }

    void TImageInfo::Rename(const TString& newPath)
    {
        path = newPath;
        hash = path.GetCrc32();
    }

    bool TImageInfo::Export(adImageInfoPtrA pImageInfo) const
    {
        if(pImageInfo == NULL)
            return false;

        pImageInfo->id = (size_t)this;
        path.Original().CopyTo(pImageInfo->path, MAX_PATH);
        pImageInfo->size = size;
        pImageInfo->time = time;
        pImageInfo->hash = hash;
        pImageInfo->type = type;
        pImageInfo->width = width;
        pImageInfo->height = height;
		pImageInfo->blockiness = blockiness;
		pImageInfo->blurring = blurring;
		pImageInfo->compression = compression;
		pImageInfo->jpegQuality = jpegQuality;
		pImageInfo->jpegQualityStandard = jpegQualityStandard ? TRUE : FALSE;
		pImageInfo->jpegTrace = jpegTrace;
		pImageInfo->jpegChroma = jpegChroma;
		pImageInfo->lossyTrace = lossyTrace;
		pImageInfo->codecKind = codecKind;
		pImageInfo->restoredQuality = restoredQuality;
		pImageInfo->ownQuality = ownQuality;
		pImageInfo->restoredLow = restoredLow;
		pImageInfo->restoredHigh = restoredHigh;
		imageExif.Export(&pImageInfo->exifInfo);

        return true;
    }

    bool TImageInfo::Export(adImageInfoPtrW pImageInfo) const
    {
        if(pImageInfo == NULL)
            return false;

        pImageInfo->id = (size_t)this;
        path.Original().CopyTo(pImageInfo->path, MAX_PATH_EX);
        pImageInfo->size = size;
        pImageInfo->time = time;
        pImageInfo->hash = hash;
        pImageInfo->type = type;
        pImageInfo->width = width;
        pImageInfo->height = height;
		pImageInfo->blockiness = blockiness;
		pImageInfo->blurring = blurring;
		pImageInfo->compression = compression;
		pImageInfo->jpegQuality = jpegQuality;
		pImageInfo->jpegQualityStandard = jpegQualityStandard ? TRUE : FALSE;
		pImageInfo->jpegTrace = jpegTrace;
		pImageInfo->jpegChroma = jpegChroma;
		pImageInfo->lossyTrace = lossyTrace;
		pImageInfo->codecKind = codecKind;
		pImageInfo->restoredQuality = restoredQuality;
		pImageInfo->ownQuality = ownQuality;
		pImageInfo->restoredLow = restoredLow;
		pImageInfo->restoredHigh = restoredHigh;
		imageExif.Export(&pImageInfo->exifInfo);

        return true;
    }
}

