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

#include "adFileStream.h"
#include "adPath.h"
#include "adImageInfo.h"
#include "adImageData.h"
#include "adFileUtils.h"
#include "adResult.h"

namespace ad
{
	TFileStream::TFileStream(const TChar * fileName, const char * format)
		: m_fileName(fileName)
		, m_format(format)
		, m_hFile(INVALID_HANDLE_VALUE)
		, m_version(FILE_VERSION)
	{
	}

	TFileStream::~TFileStream()
	{
		if(m_hFile != INVALID_HANDLE_VALUE)
			::CloseHandle(m_hFile);
	}

	//-------------------------------------------------------------------------

	TInputFileStream::TInputFileStream(const TChar * fileName, const char * format_)
		:TFileStream(fileName, format_)
	{
		if(!IsFileExists(fileName))
			throw TException(AD_ERROR_FILE_IS_NOT_EXIST);

		m_hFile = CreateFile(m_fileName.c_str(), GENERIC_READ, 0, NULL, OPEN_EXISTING, 0, NULL);
		if (m_hFile == INVALID_HANDLE_VALUE)
			throw TException(AD_ERROR_CANT_OPEN_FILE);

		try
		{
			std::string format = m_format;
			Load((void*)format.c_str(), m_format.size());
			if(format != m_format)
				throw TException(AD_ERROR_INVALID_FILE_FORMAT);

			m_version = LoadChecked<TUInt32>(1, FILE_VERSION);
		}
		catch (TException e)
		{
			::CloseHandle(m_hFile);
			throw TException(e.Error);
		}
	}

	size_t TInputFileStream::LoadSize() const 
	{ 
		return (size_t)Load<TUInt64>(); 
	}

	void TInputFileStream::LoadSize(size_t & size) const 
	{ 
		size = LoadSize(); 
	}

	size_t TInputFileStream::LoadSizeChecked(size_t sizeMax) const
	{
		return (size_t)LoadChecked<TUInt64>(0, sizeMax); 
	}

	void TInputFileStream::LoadSizeChecked(size_t & size, size_t sizeMax) const
	{
		size = LoadSizeChecked(sizeMax); 
	}

	void TInputFileStream::Load(void * buffer, size_t size) const
	{
		DWORD byte_was_read; 
		BOOL result = ReadFile(m_hFile, buffer, (DWORD)size, &byte_was_read, NULL); 
		if(result != TRUE || byte_was_read < (DWORD)size) 
			throw TException(AD_ERROR_CANT_READ_FILE);
	}

	void TInputFileStream::Load(TString & string) const
	{
		size_t size = LoadSizeChecked(SIZE_CHECK_LIMIT);
		string.resize(size, 0);
		Load((void*)string.c_str(), size*sizeof(TChar));
	}

	void TInputFileStream::Load(TPath & path) const
	{
		TString string;
		Load(string);
		if(!TPath::Valid(string.size()))
			throw TException(AD_ERROR_INVALID_FILE_FORMAT);
		path = string;
	}

	void TInputFileStream::Load(TImageInfo & imageInfo) const
	{
		imageInfo = TImageInfo();
		Load(imageInfo.path);
		Load(imageInfo.size);
		Load(imageInfo.time);
		Load(imageInfo.hash);
		if (imageInfo.hash != imageInfo.path.GetCrc32())
			throw TException(AD_ERROR_INVALID_FILE_FORMAT);
		Load(imageInfo.type);
		Load(imageInfo.width);
		Load(imageInfo.height);
		if(m_version > 1)
			Load(imageInfo.blockiness); 
		if(m_version > 2)
			Load(imageInfo.blurring); 
		if(m_version > 3)
			Load(imageInfo.imageExif);
		if(m_version > 8)
		{
			Load(imageInfo.compression);
			Load(imageInfo.jpegQuality);
			Load(imageInfo.jpegQualityStandard);
			Load(imageInfo.jpegTrace);
		}
		if(m_version > 10)
			Load(imageInfo.jpegChroma);
		if(m_version > 13)
			Load(imageInfo.lossyTrace);
		if(m_version > 16)
		{
			Load(imageInfo.codecKind);
			Load(imageInfo.restoredQuality);
			if(m_version > 17)
			{
				Load(imageInfo.ownQuality);
				Load(imageInfo.restoredLow);
				Load(imageInfo.restoredHigh);
			}
			if(m_version < 19)
			{
				// Estimates of an earlier model: the file is read for
				// them again (HeaderReadingNeed).
				imageInfo.restoredQuality = -1;
				imageInfo.ownQuality = -1;
				imageInfo.restoredLow = -1;
				imageInfo.restoredHigh = -1;
			}
		}
		else if(!(imageInfo.compression == AD_COMPRESSION_LOSSY &&
			(imageInfo.type == AD_IMAGE_AVIF || imageInfo.type == AD_IMAGE_JXL)))
		{
			// A record without the kind: only a lossy AVIF or JPEG XL has
			// one to read from its header (HeaderReadingNeed); any other
			// file's is none, as a fresh reading gives it.
			imageInfo.codecKind = 0;
		}
		if(m_version < 20)
		{
			// A lossless file's pixels were not asked for a WebP's colours,
			// which can prove what the detector only guesses: it is decoded
			// again (PixelDataFillingNeed).
			if(imageInfo.compression == AD_COMPRESSION_LOSSLESS)
				imageInfo.lossyTrace = -1;
			// What a JPEG with a table other than libjpeg's is worth came
			// from its number: the file is read again (HeaderReadingNeed).
			if(imageInfo.compression == AD_COMPRESSION_JPEG && !imageInfo.jpegQualityStandard)
			{
				imageInfo.restoredQuality = -1;
				imageInfo.ownQuality = -1;
				imageInfo.restoredLow = -1;
				imageInfo.restoredHigh = -1;
			}
		}
		// What a build before version 19 read of a JPEG whose table is not
		// libjpeg's, or of a JPEG XL, can be another class or number by
		// now: the file's storage is read again (HeaderReadingNeed).
		imageInfo.storageStale = m_version > 8 && m_version < 19 && (imageInfo.type == AD_IMAGE_JXL ||
			(imageInfo.compression == AD_COMPRESSION_JPEG && !imageInfo.jpegQualityStandard));
	}

	void TInputFileStream::Load(TPixelData & pixelData) const
	{
		size_t side = LoadSize();
		if(side != pixelData.side)
			throw TException(AD_ERROR_INVALID_FILE_FORMAT);
		Load(pixelData.main, pixelData.size);
		if(m_version > 3)
		{
			Load(pixelData.average);
			Load(pixelData.varianceSquare);
		}
		if(m_version > 5)
			Load(pixelData.pixelHash);
		if(m_version > 6)
			Load(pixelData.color, COLOR_DATA_SIZE);
		// The image database loads every record into the same object: a
		// record without the over-black thumbnails must not keep the last.
		bool alpha = false;
		pixelData.asShown = false;
		if(m_version > 7)
		{
			Load(pixelData.asShown);
			Load(alpha);
		}
		pixelData.SetAlpha(alpha);
		if(alpha)
		{
			Load(pixelData.mainBlack, pixelData.size);
			Load(pixelData.colorBlack, COLOR_DATA_SIZE);
		}
	}

	void TInputFileStream::Load(TImageData & imageData) const
	{
		Load((TImageInfo&)imageData);
		Load(imageData.defect);
		Load(imageData.crc32c);
		Load(imageData.data->filled);
		// The image database loads every record into the same object: a record
		// without pixel data must not keep the previous record's hash.
		imageData.data->pixelHash = 0;
		if(imageData.data->filled)
			Load(*imageData.data);
		imageData.tiled = false;
		imageData.tiles.clear();
		if(m_version > 14)
		{
			Load(imageData.tiled);
			if(imageData.tiled)
			{
				const size_t count = LoadSize();
				if(count != TileCount(imageData.width, imageData.height))
					throw TException(AD_ERROR_INVALID_FILE_FORMAT);
				imageData.tiles.resize(count);
				if(count > 0)
					Load(imageData.tiles.data(), count*sizeof(TUInt64));
			}
		}
		if(m_version < 5)
		{
			// Before version 5 TurboJPEG decoded with red and blue swapped:
			// the reduced image and the values computed from it are wrong for
			// those files. Keep the record (type, size, CRC, defect) and let
			// PixelDataFillingNeed() schedule a recomputation.
			imageData.data->filled = false;
			imageData.blockiness = -1;
			imageData.blurring = -1;
		}
		else if(m_version < 7)
		{
			// Version 5 has no hash of the decoded pixels, which the
			// comparers need to tell pixel-identical images from merely
			// similar ones; version 6 has a bilinear reduced image and no
			// colour thumbnail. The image is decoded again.
			imageData.data->filled = false;
		}
		else if(m_version < 10 && (imageData.type == AD_IMAGE_GIF || imageData.type == AD_IMAGE_PNG ||
			imageData.type == AD_IMAGE_TIFF || imageData.type == AD_IMAGE_AVIF || imageData.type == AD_IMAGE_JXL))
		{
			// Before version 10 the pixel hash covered one frame only: an
			// animation had the hash of a still picture of that frame. The
			// formats whose loaders read several frames are decoded again.
			imageData.data->filled = false;
		}
		if(m_version < 13 && imageData.type == AD_IMAGE_TGA)
		{
			// Before version 13 a TGA's pixels were read wrongly (red and
			// blue swapped, run-length runs left black): the reduced image
			// and the values computed from it are those of another picture.
			imageData.data->filled = false;
			imageData.blockiness = -1;
			imageData.blurring = -1;
		}
		else if(m_version < 13 && imageData.type == AD_IMAGE_NONE)
		{
			// A file a build before version 13 could not read may be one
			// this build reads (an animated WebP, a TGA stored from its top
			// row). A record of type NONE is never decoded again, so it
			// starts over as a file not yet seen.
			imageData.type = AD_IMAGE_UNDEFINE;
			imageData.defect = AD_DEFECT_UNDEFINE;
			imageData.data->filled = false;
		}
	}

	void TInputFileStream::Load(TResult & result) const
	{
		Load(result.type);
		result.first = (TImageInfoPtr)LoadSize();
		result.second = (TImageInfoPtr)LoadSize();
		Load(result.defect);
		Load(result.difference);
		Load(result.transform);
		LoadSizeChecked(result.group, SIZE_CHECK_LIMIT);
		Load(result.groupSize);
		Load(result.hint);
		if(m_version > 11)
			Load(result.plainDifference);
		if(m_version > 12)
			Load(result.peak);
		if(m_version > 14)
		{
			Load(result.sharedTiles);
			Load(result.largestDifference);
		}
		if(m_version > 15)
			Load(result.aligned);
	}

	// Загружаем Exif
	void TInputFileStream::Load(TImageExif & imageExif) const
	{
		Load(imageExif.isEmpty);
		Load(imageExif.imageDescription);
		Load(imageExif.equipMake);
		Load(imageExif.equipModel);
		Load(imageExif.softwareUsed);
		Load(imageExif.dateTime);
		Load(imageExif.artist);
		Load(imageExif.userComment);
	}

	//-------------------------------------------------------------------------

	TOutputFileStream::TOutputFileStream(const TChar * fileName, const char * format)
		:TFileStream(fileName, format)
	{
		m_hFile = CreateFile(m_fileName.c_str(), GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, 0, NULL);
		if (m_hFile == INVALID_HANDLE_VALUE)
			throw TException(AD_ERROR_CANT_CREATE_FILE);

		try
		{
			Save(m_format.c_str(), m_format.size());

			Save(m_version);
		}
		catch (TException e)
		{
			::CloseHandle(m_hFile);
			throw TException(e.Error);
		}
	}

	void TOutputFileStream::SaveSize(size_t size) const 
	{ 
		Save<TUInt64>(size); 
	}

	// Сохраняем Exif
	void TOutputFileStream::Save(const TImageExif & imageExif) const
	{
		Save(imageExif.isEmpty);
		Save(imageExif.imageDescription);
		Save(imageExif.equipMake);
		Save(imageExif.equipModel);
		Save(imageExif.softwareUsed);
		Save(imageExif.dateTime);
		Save(imageExif.artist);
		Save(imageExif.userComment);
	}

	// Записываем данные любого типа заданого размера
	void TOutputFileStream::Save(const void * buffer, size_t size) const
	{
		DWORD byte_was_write; 
		BOOL result = WriteFile(m_hFile, buffer, (DWORD)size, &byte_was_write, NULL); 
		if(result != TRUE || byte_was_write < (DWORD)size) 
			throw TException(AD_ERROR_CANT_WRITE_FILE);
	}

	void TOutputFileStream::Save(const TString & string) const
	{
		SaveSize(string.size());
		Save(string.c_str(), sizeof(TChar)*string.size());
	}

	void TOutputFileStream::Save(const TPath & path) const
	{
		Save(path.Original());
	}

	void TOutputFileStream::Save(const TImageInfo & imageInfo) const
	{
		Save(imageInfo.path);
		Save(imageInfo.size);
		Save(imageInfo.time);
		Save(imageInfo.hash);
		Save(imageInfo.type);
		Save(imageInfo.width);
		Save(imageInfo.height);
		Save(imageInfo.blockiness); 
		Save(imageInfo.blurring); 
		Save(imageInfo.imageExif);
		Save(imageInfo.compression);
		Save(imageInfo.jpegQuality);
		Save(imageInfo.jpegQualityStandard);
		Save(imageInfo.jpegTrace);
		Save(imageInfo.jpegChroma);
		Save(imageInfo.lossyTrace);
		Save(imageInfo.codecKind);
		Save(imageInfo.restoredQuality);
		Save(imageInfo.ownQuality);
		Save(imageInfo.restoredLow);
		Save(imageInfo.restoredHigh);
	}

	// Сохраняем пиксели изображения
	void TOutputFileStream::Save(const TPixelData & pixelData) const
	{
		// сначала сохраняем размер сторны квадрата эскиза
		SaveSize(pixelData.side);
		// записываем эскиз
		Save(pixelData.main, pixelData.size);
		Save(pixelData.average);
		Save(pixelData.varianceSquare);
		Save(pixelData.pixelHash);
		Save(pixelData.color, COLOR_DATA_SIZE);
		Save(pixelData.asShown);
		Save(pixelData.alpha);
		if(pixelData.alpha)
		{
			Save(pixelData.mainBlack, pixelData.size);
			Save(pixelData.colorBlack, COLOR_DATA_SIZE);
		}
	}

	// Сохранение в потоке изображения
	void TOutputFileStream::Save(const TImageData & imageData) const
	{
		Save((const TImageInfo&)imageData);
		Save(imageData.defect);
		Save(imageData.crc32c);
		Save(imageData.data->filled);
		if(imageData.data->filled)
			Save(*imageData.data);
		Save(imageData.tiled);
		if(imageData.tiled)
		{
			SaveSize(imageData.tiles.size());
			if(!imageData.tiles.empty())
				Save(imageData.tiles.data(), imageData.tiles.size()*sizeof(TUInt64));
		}
	}

	void TOutputFileStream::Save(const TResult & result) const
	{
		Save(result.type);
		SaveSize(result.first->index);
		SaveSize(result.second->index);
		Save(result.defect);
		Save(result.difference);
		Save(result.transform);
		SaveSize(result.group);
		Save(result.groupSize);
		Save(result.hint);
		Save(result.plainDifference);
		Save(result.peak);
		Save(result.sharedTiles);
		Save(result.largestDifference);
		Save(result.aligned);
	}
}