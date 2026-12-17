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
* OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
* THE SOFTWARE.
*/
#include <algorithm>
#include <cmath>
#include <csetjmp>
#include <cstdio>
#include <cstring>

#include "adJpegRestore.h"

#include "jpeglib.h"

namespace ad
{
	namespace
	{
		// libjpeg ends the program on an error unless its handler doesn't
		// return. The jump back crosses libjpeg's frames only: nothing that
		// needs destroying lives in the functions that call setjmp.
		struct TErrors
		{
			jpeg_error_mgr manager;
			jmp_buf back;
		};

		void Fail(j_common_ptr info)
		{
			longjmp(((TErrors*)info->err)->back, 1);
		}

		void Silent(j_common_ptr)
		{
		}

		void SetErrors(jpeg_decompress_struct & info, TErrors & errors)
		{
			info.err = jpeg_std_error(&errors.manager);
			errors.manager.error_exit = Fail;
			errors.manager.output_message = Silent;
		}

		// The coefficients, into component arrays that have their sizes.
		bool ReadValues(const unsigned char * data, size_t size, TJpegCoefficients & jpeg)
		{
			jpeg_decompress_struct info;
			TErrors errors;
			memset(&info, 0, sizeof(info));
			SetErrors(info, errors);
			if (setjmp(errors.back))
			{
				jpeg_destroy_decompress(&info);
				return false;
			}
			jpeg_create_decompress(&info);
			jpeg_mem_src(&info, data, (unsigned long)size);
			jpeg_read_header(&info, TRUE);
			jvirt_barray_ptr * arrays = jpeg_read_coefficients(&info);
			for (size_t c = 0; c < jpeg.components.size(); ++c)
			{
				TJpegCoefficients::TComponent & component = jpeg.components[c];
				const JQUANT_TBL * table = info.comp_info[c].quant_table;
				if (!table)
					Fail((j_common_ptr)&info);
				for (size_t i = 0; i < 64; ++i)
					component.steps[i] = table->quantval[i];
				for (size_t y = 0; y < component.blocksHigh; ++y)
				{
					JBLOCKARRAY rows = info.mem->access_virt_barray((j_common_ptr)&info, arrays[c], (JDIMENSION)y, 1, FALSE);
					memcpy(component.values.data() + y * component.blocksWide * 64, rows[0], component.blocksWide * 64 * sizeof(short));
				}
			}
			jpeg_finish_decompress(&info);
			jpeg_destroy_decompress(&info);
			return true;
		}

		struct TShape
		{
			size_t width, height, count;
			size_t wide[4], high[4], spanX[4], spanY[4];
		};

		// The picture's size and each component's; count 0 for a file of
		// another kind than ReadCoefficients takes.
		bool ReadShape(const unsigned char * data, size_t size, TShape & shape)
		{
			jpeg_decompress_struct info;
			TErrors errors;
			memset(&info, 0, sizeof(info));
			memset(&shape, 0, sizeof(shape));
			SetErrors(info, errors);
			if (setjmp(errors.back))
			{
				jpeg_destroy_decompress(&info);
				return false;
			}
			jpeg_create_decompress(&info);
			jpeg_mem_src(&info, data, (unsigned long)size);
			jpeg_read_header(&info, TRUE);
			shape.width = info.image_width;
			shape.height = info.image_height;
			const bool taken = info.data_precision == 8 &&
				((info.jpeg_color_space == JCS_GRAYSCALE && info.num_components == 1) ||
				(info.jpeg_color_space == JCS_YCbCr && info.num_components == 3));
			if (taken)
			{
				shape.count = info.num_components;
				for (int c = 0; c < info.num_components; ++c)
				{
					const jpeg_component_info & component = info.comp_info[c];
					const int h = component.h_samp_factor, v = component.v_samp_factor;
					shape.wide[c] = component.width_in_blocks;
					shape.high[c] = component.height_in_blocks;
					if (info.max_h_samp_factor % h || info.max_v_samp_factor % v)
						shape.count = 0;
					shape.spanX[c] = info.max_h_samp_factor / h;
					shape.spanY[c] = info.max_v_samp_factor / v;
					if (shape.count == 0)
						break;
				}
				if (shape.spanX[0] != 1 || shape.spanY[0] != 1)
					shape.count = 0;
			}
			jpeg_destroy_decompress(&info);
			return shape.count > 0;
		}

		bool Decode(const unsigned char * data, size_t size, size_t width, size_t height, unsigned char * rgb)
		{
			jpeg_decompress_struct info;
			TErrors errors;
			memset(&info, 0, sizeof(info));
			SetErrors(info, errors);
			if (setjmp(errors.back))
			{
				jpeg_destroy_decompress(&info);
				return false;
			}
			jpeg_create_decompress(&info);
			jpeg_mem_src(&info, data, (unsigned long)size);
			jpeg_read_header(&info, TRUE);
			info.out_color_space = JCS_RGB;
			jpeg_start_decompress(&info);
			const bool expected = info.output_width == width && info.output_height == height && info.output_components == 3;
			while (expected && info.output_scanline < info.output_height)
			{
				JSAMPROW row = rgb + info.output_scanline * width * 3;
				jpeg_read_scanlines(&info, &row, 1);
			}
			jpeg_abort_decompress(&info);
			jpeg_destroy_decompress(&info);
			return expected;
		}

		// The 8-point DCT as JPEG scales it, row f the cosine of frequency f.
		struct TCosines
		{
			double c[8][8];

			TCosines()
			{
				for (int f = 0; f < 8; ++f)
					for (int x = 0; x < 8; ++x)
						c[f][x] = (f ? 0.5 : sqrt(0.125)) * cos((2 * x + 1) * f * 3.14159265358979323846 / 16);
			}
		};
		const TCosines cosines;

		void Forward(const double * samples, double * frequencies)
		{
			double half[64];
			for (int y = 0; y < 8; ++y)
				for (int f = 0; f < 8; ++f)
				{
					double sum = 0;
					for (int x = 0; x < 8; ++x)
						sum += samples[y * 8 + x] * cosines.c[f][x];
					half[y * 8 + f] = sum;
				}
			for (int g = 0; g < 8; ++g)
				for (int f = 0; f < 8; ++f)
				{
					double sum = 0;
					for (int y = 0; y < 8; ++y)
						sum += half[y * 8 + f] * cosines.c[g][y];
					frequencies[g * 8 + f] = sum;
				}
		}

		void Inverse(const double * frequencies, double * samples)
		{
			double half[64];
			for (int g = 0; g < 8; ++g)
				for (int x = 0; x < 8; ++x)
				{
					double sum = 0;
					for (int f = 0; f < 8; ++f)
						sum += frequencies[g * 8 + f] * cosines.c[f][x];
					half[g * 8 + x] = sum;
				}
			for (int y = 0; y < 8; ++y)
				for (int x = 0; x < 8; ++x)
				{
					double sum = 0;
					for (int g = 0; g < 8; ++g)
						sum += half[g * 8 + x] * cosines.c[g][y];
					samples[y * 8 + x] = sum;
				}
		}

		// Moves a full-resolution plane into the file's intervals. The
		// intervals are narrowed by up to a level at each end: a frequency
		// left on the very edge is pushed out again by the rounding to 8
		// bits about half the time.
		void Hold(const TJpegCoefficients::TComponent & component, size_t width, size_t height, std::vector<float> & plane)
		{
			const size_t spanX = component.spanX, spanY = component.spanY;
			for (size_t by = 0; by < component.blocksHigh; ++by)
				for (size_t bx = 0; bx < component.blocksWide; ++bx)
				{
					// Past the picture's edge its last row and column repeat,
					// as an encoder pads.
					double samples[64], frequencies[64], moved[64];
					for (size_t y = 0; y < 8; ++y)
						for (size_t x = 0; x < 8; ++x)
						{
							double sum = 0;
							for (size_t j = 0; j < spanY; ++j)
							{
								const float * row = plane.data() + std::min((by * 8 + y) * spanY + j, height - 1) * width;
								for (size_t i = 0; i < spanX; ++i)
									sum += row[std::min((bx * 8 + x) * spanX + i, width - 1)];
							}
							samples[y * 8 + x] = sum / double(spanX * spanY) - 128;
						}
					Forward(samples, frequencies);
					const short * stored = component.values.data() + (by * component.blocksWide + bx) * 64;
					for (int i = 0; i < 64; ++i)
					{
						const double q = component.steps[i], margin = std::min(1.0, q / 4);
						const double low = (stored[i] - 0.5) * q + margin, high = (stored[i] + 0.5) * q - margin;
						frequencies[i] = std::min(std::max(frequencies[i], low), high);
					}
					Inverse(frequencies, moved);
					for (size_t y = by * 8 * spanY; y < std::min((by + 1) * 8 * spanY, height); ++y)
						for (size_t x = bx * 8 * spanX; x < std::min((bx + 1) * 8 * spanX, width); ++x)
						{
							const size_t i = (y / spanY - by * 8) * 8 + x / spanX - bx * 8;
							plane[y * width + x] += float(moved[i] - samples[i]);
						}
				}
		}

		unsigned char Byte(double value)
		{
			return (unsigned char)nearbyint(std::min(std::max(value, 0.0), 255.0));
		}

		// The standard's luma table, row by row: quality 50 of the scale
		// most programs save by.
		const int STANDARD_LUMA[64] = {
			16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55,
			14, 13, 16, 24, 40, 57, 69, 56, 14, 17, 22, 29, 51, 87, 80, 62,
			18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92,
			49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99 };
	}

	bool ReadCoefficients(const unsigned char * data, size_t size, TJpegCoefficients & jpeg)
	{
		TShape shape;
		if (!ReadShape(data, size, shape))
			return false;
		jpeg.width = shape.width;
		jpeg.height = shape.height;
		jpeg.components.resize(shape.count);
		for (size_t c = 0; c < shape.count; ++c)
		{
			TJpegCoefficients::TComponent & component = jpeg.components[c];
			component.blocksWide = shape.wide[c];
			component.blocksHigh = shape.high[c];
			component.spanX = shape.spanX[c];
			component.spanY = shape.spanY[c];
			component.values.resize(component.blocksWide * component.blocksHigh * 64);
		}
		return ReadValues(data, size, jpeg);
	}

	bool DecodeRgb(const unsigned char * data, size_t size, size_t width, size_t height, unsigned char * rgb)
	{
		return Decode(data, size, width, height, rgb);
	}

	int NearestQuality(const TJpegCoefficients & jpeg)
	{
		int nearest = 0;
		double least = 0;
		for (int quality = 1; quality <= 100; ++quality)
		{
			const int scale = quality < 50 ? 5000 / quality : 200 - 2 * quality;
			double sum = 0;
			for (int i = 0; i < 64; ++i)
			{
				const int step = std::min(std::max((STANDARD_LUMA[i] * scale + 50) / 100, 1), 255);
				sum += fabs(log(step / jpeg.components[0].steps[i]));
			}
			if (nearest == 0 || sum < least)
			{
				nearest = quality;
				least = sum;
			}
		}
		return nearest;
	}

	void LumaPlane(const TJpegCoefficients & jpeg, unsigned char * luma)
	{
		const TJpegCoefficients::TComponent & component = jpeg.components[0];
		for (size_t by = 0; by < component.blocksHigh; ++by)
			for (size_t bx = 0; bx < component.blocksWide; ++bx)
			{
				const short * stored = component.values.data() + (by * component.blocksWide + bx) * 64;
				double frequencies[64], samples[64];
				for (int i = 0; i < 64; ++i)
					frequencies[i] = stored[i] * component.steps[i];
				Inverse(frequencies, samples);
				for (size_t y = by * 8; y < std::min(by * 8 + 8, jpeg.height); ++y)
					for (size_t x = bx * 8; x < std::min(bx * 8 + 8, jpeg.width); ++x)
						luma[y * jpeg.width + x] = Byte(samples[(y - by * 8) * 8 + x - bx * 8] + 128);
			}
	}

	void RestoredPicture(const TJpegCoefficients & jpeg, const float * luma, const float * rgb, bool hold,
		unsigned char * bgra, size_t stride)
	{
		const size_t width = jpeg.width, height = jpeg.height, pixels = width * height;
		const bool colour = jpeg.components.size() == 3;
		std::vector<float> planes[3];
		for (size_t c = 0; c < jpeg.components.size(); ++c)
			planes[c].resize(pixels);
		for (size_t i = 0; i < pixels; ++i)
		{
			const double y = luma[i] * 255.0;
			if (!colour)
			{
				planes[0][i] = float(std::min(std::max(y, 0.0), 255.0));
				continue;
			}
			// The two networks' parts put together, limited to colours a
			// screen shows, and taken apart again.
			double r = rgb[i] * 255.0, g = rgb[pixels + i] * 255.0, b = rgb[2 * pixels + i] * 255.0;
			const double cb = -0.168735892 * r - 0.331264108 * g + 0.5 * b, cr = 0.5 * r - 0.418687589 * g - 0.081312411 * b;
			r = std::min(std::max(y + 1.402 * cr, 0.0), 255.0);
			g = std::min(std::max(y - 0.344136286 * cb - 0.714136286 * cr, 0.0), 255.0);
			b = std::min(std::max(y + 1.772 * cb, 0.0), 255.0);
			planes[0][i] = float(0.299 * r + 0.587 * g + 0.114 * b);
			planes[1][i] = float(-0.168735892 * r - 0.331264108 * g + 0.5 * b + 128);
			planes[2][i] = float(0.5 * r - 0.418687589 * g - 0.081312411 * b + 128);
		}
		if (hold)
			for (size_t c = 0; c < jpeg.components.size(); ++c)
				Hold(jpeg.components[c], width, height, planes[c]);
		for (size_t y = 0; y < height; ++y)
			for (size_t x = 0; x < width; ++x)
			{
				const size_t i = y * width + x;
				const double l = planes[0][i], cb = colour ? planes[1][i] - 128.0 : 0, cr = colour ? planes[2][i] - 128.0 : 0;
				unsigned char * pixel = bgra + y * stride + x * 4;
				pixel[0] = Byte(l + 1.772 * cb);
				pixel[1] = Byte(l - 0.344136286 * cb - 0.714136286 * cr);
				pixel[2] = Byte(l + 1.402 * cr);
				pixel[3] = 255;
			}
	}
}
