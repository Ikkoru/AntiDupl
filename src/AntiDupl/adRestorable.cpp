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
#include <algorithm>
#include <cmath>
#include <csetjmp>
#include <cstdio>
#include <cstring>
#include <new>
#include <vector>

#include "adRestorable.h"

#include "jpeglib.h"

namespace ad
{
	namespace
	{
		const size_t LIMIT = 128, GROUP = 4;

		struct TNode
		{
			int feature;      // the input's index; -1 for a leaf
			double threshold; // left where the input, as a float, is not above it
			int left, right;
			double value;     // a leaf's part of the answer
		};

#include "adRestorableModel.inc"

		// Everything the inputs are made of, gathered a row of blocks at a
		// time: the picture's coefficients stay in libjpeg's arrays and its
		// brightness plane is never whole in memory. plan/tools/restorable.py
		// (features_of) computes each input the same way, and its check
		// compares the two: change them together.
		struct TGatherer
		{
			size_t wide;             // blocks in a row
			double blocks;           // blocks read
			double steps[64];        // the brightness table, row by row
			double basis[8][8];      // the inverse transform: [frequency][sample]

			double nonZero, nonZeroHigh, magnitude, level, levelHigh, ones;
			double flat, edge, smooth, busy;
			std::vector<double> energy, counts;

			// The plane's last two rows, for the steps and the curvature
			// across a strip's edge, and the strip of eight being made.
			std::vector<double> strip, above1, above2;
			size_t rows;
			double steps2Count[1024], steps2Mass[1024];
			double stepCount, stepSum, stepFlat, stepMiddle;
			std::vector<double> curveCount;
			double curves;

			void Start(size_t blocksWide, size_t blocksHigh, const unsigned short * table)
			{
				wide = blocksWide;
				blocks = 0;
				for (int i = 0; i < 64; ++i)
					steps[i] = table[i];
				const double pi = 3.14159265358979323846;
				for (int k = 0; k < 8; ++k)
					for (int n = 0; n < 8; ++n)
						basis[k][n] = cos((2 * n + 1) * k * pi / 16) * 0.5 * (k == 0 ? 1 / sqrt(2.0) : 1.0);
				nonZero = nonZeroHigh = magnitude = level = levelHigh = ones = 0;
				flat = edge = smooth = busy = 0;
				energy.clear();
				energy.reserve(wide * std::min(blocksHigh, LIMIT));
				counts.clear();
				counts.reserve(wide * std::min(blocksHigh, LIMIT));
				strip.assign(wide * 8 * 8, 0.0);
				above1.assign(wide * 8, 0.0);
				above2.assign(wide * 8, 0.0);
				rows = 0;
				memset(steps2Count, 0, sizeof(steps2Count));
				memset(steps2Mass, 0, sizeof(steps2Mass));
				stepCount = stepSum = stepFlat = stepMiddle = 0;
				curveCount.assign(4096, 0.0);
				curves = 0;
			}

			// Flat blocks differ by whole eighths of a table step, so steps
			// between neighbours often lie exactly on a limit or a bin's
			// edge, where the last bit of the arithmetic would decide:
			// every limit is moved off them.
			const double OFF = 1e-6;

			void Step(double a, double b)
			{
				const double g = fabs(a - b);
				const int bin = std::min(int(g * 4 + OFF), 1023);
				steps2Count[bin] += 1;
				steps2Mass[bin] += g;
				stepCount += 1;
				stepSum += g;
				if (g < 2 - OFF)
					stepFlat += 1;
				else if (g < 12 - OFF)
					stepMiddle += 1;
			}

			// The rows after this are a band of their own: no step is taken
			// from the last row before it.
			void Band()
			{
				rows = 0;
			}

			// A row of blocks: 64 values each, row by row, the lowest
			// frequency first.
			void Row(const short * values)
			{
				const size_t width = wide * 8;
				blocks += double(wide);
				for (size_t bx = 0; bx < wide; ++bx)
				{
					const short * block = values + bx * 64;
					double squares[64], total = 0, half[8][8];
					int count = 0;
					memset(half, 0, sizeof(half));
					for (int i = 0; i < 64; ++i)
					{
						const double value = block[i] * steps[i];
						if (block[i])
							for (int n = 0; n < 8; ++n)
								half[i / 8][n] += value * basis[i % 8][n];
						squares[i] = 0;
						if (i == 0 || block[i] == 0)
							continue;
						const bool beyond = i / 8 >= 3 || i % 8 >= 3;
						++count;
						nonZero += 1;
						magnitude += abs(block[i]);
						if (block[i] == 1 || block[i] == -1)
							ones += 1;
						level += fabs(value);
						if (beyond)
						{
							nonZeroHigh += 1;
							levelHigh += fabs(value);
						}
						squares[i] = value * value;
						total += squares[i];
					}
					const double own = sqrt(total / 63);
					energy.push_back(own);
					counts.push_back(count);
					if (count == 0)
						flat += 1;
					if (own > 12)
						edge += 1;
					if (own < 2)
						smooth += 1;
					if (count >= 6)
					{
						// Busy all over, rather than one strong edge: its
						// three largest coefficients carry under six tenths
						// of the block's energy.
						std::partial_sort(squares, squares + 3, squares + 64, [](double a, double b) { return a > b; });
						if (total > 0 && (squares[0] + squares[1] + squares[2]) / std::max(total, 1e-9) < 0.6)
							busy += 1;
					}
					for (int y = 0; y < 8; ++y)
					{
						double * out = strip.data() + y * width + bx * 8;
						for (int x = 0; x < 8; ++x)
						{
							double sum = 0;
							for (int k = 0; k < 8; ++k)
								sum += basis[k][y] * half[k][x];
							out[x] = std::min(std::max(sum + 128, 0.0), 255.0);
						}
					}
				}
				for (int y = 0; y < 8; ++y, ++rows)
				{
					const double * row = strip.data() + y * width;
					for (size_t x = 0; x + 1 < width; ++x)
						Step(row[x + 1], row[x]);
					if (rows >= 1)
						for (size_t x = 0; x < width; ++x)
							Step(row[x], above1[x]);
					if (rows >= 2)
						for (size_t x = 1; x + 1 < width; ++x)
						{
							const double curve = fabs(above1[x] * 4 - above2[x] - row[x] - above1[x - 1] - above1[x + 1]);
							curveCount[std::min(int(curve * 4 + OFF), 4095)] += 1;
							curves += 1;
						}
					above2.swap(above1);
					above1.assign(row, row + width);
				}
			}

			double Rank(std::vector<double> & values, size_t percent)
			{
				const size_t at = (values.size() - 1) * percent / 100;
				std::nth_element(values.begin(), values.begin() + at, values.end());
				return values[at];
			}

			void Finish(double chroma, size_t side, double * features)
			{
				double mean = 0;
				for (int i = 0; i < 64; ++i)
					mean += steps[i];
				// The mass of the strongest twentieth of the steps between
				// neighbours; the bin the count ends in is taken at its mean.
				double left = std::max(1.0, floor(stepCount / 20)), top = 0;
				for (int b = 1023; b >= 0; --b)
				{
					if (steps2Count[b] >= left)
					{
						top += steps2Mass[b] / steps2Count[b] * left;
						break;
					}
					top += steps2Mass[b];
					left -= steps2Count[b];
				}
				double curve = 0, seen = 0;
				const double middle = floor((curves - 1) / 2) + 1;
				for (int b = 0; b < 4096 && curves > 0; ++b)
				{
					seen += curveCount[b];
					if (seen >= middle)
					{
						curve = b / 4.0;
						break;
					}
				}
				features[0] = log2(mean / 64);
				features[1] = chroma;
				features[2] = log2(double(side));
				features[3] = 1 - nonZero / (blocks * 63);
				features[4] = flat / blocks;
				features[5] = nonZeroHigh / std::max(1.0, nonZero);
				features[6] = nonZero > 0 ? magnitude / nonZero : 0.0;
				features[7] = levelHigh / std::max(1e-9, level);
				features[8] = edge / blocks;
				features[9] = smooth / blocks;
				features[10] = busy / blocks;
				features[11] = Rank(energy, 50);
				features[12] = Rank(energy, 90);
				features[13] = stepFlat / stepCount;
				features[14] = top / std::max(1e-9, stepSum);
				features[15] = stepSum / stepCount;
				features[16] = curve;
				features[17] = stepMiddle / stepCount;
				features[18] = ones / std::max(1.0, nonZero);
				features[19] = nonZero / blocks;
				features[20] = Rank(counts, 90);
			}
		};

		// A colour component's inputs, from its coefficients alone
		// (restorable.py, colour_of): no plane is made of it.
		struct TColour
		{
			static const int INPUTS = 9;
			double steps[64], zeros[64];
			double blocks, nonZero, flat, strong, sum, squares;
			std::vector<double> energy;

			void Start(const unsigned short * table)
			{
				for (int i = 0; i < 64; ++i)
				{
					steps[i] = table[i];
					zeros[i] = 0;
				}
				blocks = nonZero = flat = strong = sum = squares = 0;
				energy.clear();
			}

			void Row(const short * values, size_t wide)
			{
				blocks += double(wide);
				for (size_t bx = 0; bx < wide; ++bx)
				{
					const short * block = values + bx * 64;
					double total = 0;
					int count = 0;
					for (int i = 1; i < 64; ++i)
					{
						if (block[i] == 0)
						{
							zeros[i] += 1;
							continue;
						}
						const double value = block[i] * steps[i];
						total += value * value;
						++count;
					}
					const double own = sqrt(total / 63);
					energy.push_back(own);
					nonZero += count;
					if (count == 0)
						flat += 1;
					if (own > 6)
						strong += 1;
					sum += block[0];
					squares += double(block[0]) * block[0];
				}
			}

			// Adds the component's inputs to out.
			void Finish(double * out)
			{
				double table = 0;
				for (int i = 0; i < 64; ++i)
					table += steps[i];
				const double mean = sum / blocks;
				const double spread = steps[0] / 8 * sqrt(std::max(0.0, squares / blocks - mean * mean));
				// Each frequency's values taken for a Laplacian whose
				// width the share of zeros gives: the error the table's
				// steps made, and the share of the energy that fell to
				// zero.
				double error = 0, lost = 0, whole = 0;
				for (int i = 1; i < 64; ++i)
				{
					const double t = steps[i];
					const double p = std::min(std::max(zeros[i] / blocks, 1e-6), 1 - 0.5 / blocks);
					const double width = std::min(-t / (2 * log(1 - p)), 64 * t);
					const double a = t / (2 * width);
					const double fallen = width * width * (2 - exp(-a) * (a * a + 2 * a + 2));
					error += fallen + (1 - p) * t * t / 12;
					lost += fallen;
					whole += 2 * width * width;
				}
				const size_t middle = (energy.size() - 1) * 50 / 100, upper = (energy.size() - 1) * 90 / 100;
				std::nth_element(energy.begin(), energy.begin() + middle, energy.end());
				const double median = energy[middle];
				std::nth_element(energy.begin(), energy.begin() + upper, energy.end());
				out[0] += log2(table / 64);
				out[1] += 1 - nonZero / (blocks * 63);
				out[2] += flat / blocks;
				out[3] += median;
				out[4] += energy[upper];
				out[5] += strong / blocks;
				out[6] += spread;
				out[7] += log2(error / 63 + 1e-3);
				out[8] += lost / std::max(1e-9, whole);
			}
		};

		// libjpeg ends the program on an error unless its handler doesn't
		// return. The jump back crosses libjpeg's frames only: nothing that
		// needs destroying lives in the function that calls setjmp.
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

		// The block rows read of a component that many rows high: all of
		// them up to LIMIT, else LIMIT / GROUP bands of GROUP rows, spread
		// evenly from the top to the bottom: what the inputs measure is the
		// same all over most pictures, and reading it all costs a large
		// picture's whole brightness plane.
		template <class TRow> void Bands(size_t high, TRow row)
		{
			const size_t count = high <= LIMIT ? 1 : LIMIT / GROUP;
			for (size_t band = 0; band < count; ++band)
			{
				const size_t first = count == 1 ? 0 : band * (high - GROUP) / (count - 1);
				for (size_t y = first; y < first + (count == 1 ? high : GROUP); ++y)
					row(y, y == first);
			}
		}

		bool Gather(const unsigned char * data, size_t size, TGatherer & gatherer, TColour & colour, double * features)
		{
			jpeg_decompress_struct info;
			TErrors errors;
			memset(&info, 0, sizeof(info));
			info.err = jpeg_std_error(&errors.manager);
			errors.manager.error_exit = Fail;
			errors.manager.output_message = Silent;
			if (setjmp(errors.back))
			{
				jpeg_destroy_decompress(&info);
				return false;
			}
			jpeg_create_decompress(&info);
			jpeg_mem_src(&info, data, (unsigned long)size);
			jpeg_read_header(&info, TRUE);
			bool taken = info.data_precision == 8 &&
				((info.jpeg_color_space == JCS_GRAYSCALE && info.num_components == 1) ||
				(info.jpeg_color_space == JCS_YCbCr && info.num_components == 3));
			for (int c = 0; taken && c < info.num_components; ++c)
				taken = info.comp_info[c].h_samp_factor <= info.comp_info[0].h_samp_factor &&
					info.comp_info[c].v_samp_factor <= info.comp_info[0].v_samp_factor;
			if (taken)
			{
				jvirt_barray_ptr * arrays = jpeg_read_coefficients(&info);
				const jpeg_component_info & luma = info.comp_info[0];
				if (!luma.quant_table || luma.width_in_blocks == 0 || luma.height_in_blocks == 0)
					Fail((j_common_ptr)&info);
				gatherer.Start(luma.width_in_blocks, luma.height_in_blocks, luma.quant_table->quantval);
				Bands(luma.height_in_blocks, [&](size_t y, bool first)
				{
					if (first)
						gatherer.Band();
					JBLOCKARRAY rows = info.mem->access_virt_barray((j_common_ptr)&info, arrays[0], (JDIMENSION)y, 1, FALSE);
					gatherer.Row(rows[0][0]);
				});
				const jpeg_component_info & second = info.comp_info[info.num_components == 3 ? 1 : 0];
				gatherer.Finish(double(second.h_samp_factor * second.v_samp_factor) / (luma.h_samp_factor * luma.v_samp_factor),
					std::min(info.image_width, info.image_height), features);
				// The colour's inputs: the mean of the two components',
				// nothing for a grey picture.
				double * colours = features + RESTORABLE_FEATURES - TColour::INPUTS;
				for (int i = 0; i < TColour::INPUTS; ++i)
					colours[i] = 0;
				for (int c = 1; c < info.num_components; ++c)
				{
					const jpeg_component_info & component = info.comp_info[c];
					if (!component.quant_table || component.width_in_blocks == 0 || component.height_in_blocks == 0)
						Fail((j_common_ptr)&info);
					colour.Start(component.quant_table->quantval);
					Bands(component.height_in_blocks, [&](size_t y, bool)
					{
						JBLOCKARRAY rows = info.mem->access_virt_barray((j_common_ptr)&info, arrays[c], (JDIMENSION)y, 1, FALSE);
						colour.Row(rows[0][0], component.width_in_blocks);
					});
					colour.Finish(colours);
				}
				for (int i = 0; i < TColour::INPUTS; ++i)
					colours[i] /= 2;
				jpeg_finish_decompress(&info);
			}
			jpeg_destroy_decompress(&info);
			return taken;
		}
	}

	bool GetRestorableFeatures(const unsigned char * data, size_t size, double * features)
	{
		try
		{
			TGatherer gatherer;
			TColour colour;
			return Gather(data, size, gatherer, colour, features);
		}
		catch (const std::bad_alloc &)
		{
			return false;
		}
	}

	namespace
	{
		// What the network answers, its outputs in the order of
		// restorable_net.py's PERCENTILES: the trees' answers are averaged
		// with these.
		enum TNetAnswer { NET_OWN, NET_LOW, NET_WORTH, NET_HIGH, NET_ANSWERS };

		// The network's answers for the inputs (restorable_net.py's answers).
		// Each input is held to the range the fitted files span: past it the
		// layers would run on along whatever slope they end with, where the
		// trees stay at their last leaf.
		void NetAnswers(const double * features, double * answers)
		{
			const int layers = int(sizeof(RESTORABLE_NET_SIZES) / sizeof(RESTORABLE_NET_SIZES[0])) - 1;
			std::vector<double> in(RESTORABLE_INPUTS), out;
			for (int i = 0; i < RESTORABLE_INPUTS; ++i)
				in[i] = (std::min(std::max(features[i], RESTORABLE_NET_LEAST[i]), RESTORABLE_NET_MOST[i]) - RESTORABLE_NET_MEAN[i]) / RESTORABLE_NET_SPREAD[i];
			const double * weight = RESTORABLE_NET_WEIGHTS;
			for (int layer = 0; layer < layers; ++layer)
			{
				out.assign(RESTORABLE_NET_SIZES[layer + 1], 0.0);
				for (double & value : out)
				{
					for (double input : in)
						value += input * *weight++;
					value += *weight++;
					if (layer < layers - 1)
						value /= 1 + exp(-value);
				}
				in.swap(out);
			}
			std::copy(in.begin(), in.end(), answers);
		}

		// The trees' answer for the inputs: their base and one leaf of each.
		template <size_t N> double Answer(const TNode * nodes, const int (&roots)[N], double base, const double * features)
		{
			double answer = base;
			for (int root : roots)
			{
				int i = root;
				while (nodes[i].feature >= 0)
					i = double(float(features[nodes[i].feature])) <= nodes[i].threshold ? nodes[i].left : nodes[i].right;
				answer += nodes[i].value;
			}
			return answer;
		}
	}

	int GetRestoredQuality(const unsigned char * data, size_t size, int quality, bool standard, int & own, int & low, int & high)
	{
		static_assert(RESTORABLE_INPUTS == RESTORABLE_FEATURES, "the model's inputs and the features gathered");
		double features[RESTORABLE_FEATURES];
		own = low = high = 0;
		if (quality < 1 || quality > 100 || !GetRestorableFeatures(data, size, features))
			return 0;
		static_assert(sizeof(RESTORABLE_NET_LEAST) / sizeof(double) == RESTORABLE_INPUTS, "the network's inputs and the features gathered");
		static_assert(RESTORABLE_NET_SIZES[sizeof(RESTORABLE_NET_SIZES) / sizeof(int) - 1] == NET_ANSWERS, "the network's outputs and those read");
		double net[NET_ANSWERS];
		NetAnswers(features, net);
		// What the file is worth as it is. Where the colour is stored
		// whole: its number with libjpeg's table, which is what the scale is
		// made of, and for a grey picture (every colour input 0), which no
		// file the trees were fitted on is; those trees' estimate with any
		// other table, as the share of the number it is worth more or less.
		// Where it has a half or a quarter of the samples (4:2:2, 4:4:0,
		// 4:2:0, 4:1:1): the second model's estimate, the share it is worth
		// less. Not estimated for any other layout, which no measured file
		// had.
		const bool whole = features[1] >= 1;
		const bool numbered = whole && (standard || std::all_of(features + RESTORABLE_FEATURES - TColour::INPUTS,
			features + RESTORABLE_FEATURES, [](double input) { return input == 0; }));
		if (numbered)
			own = quality;
		else if (whole)
		{
			const double part = Answer(RESTORABLE_WHOLE_NODES, RESTORABLE_WHOLE_ROOTS, RESTORABLE_WHOLE_BASE, features);
			own = int(floor(std::min(std::max(quality + part * quality, 1.0), 100.0) + 0.5));
		}
		else if (features[1] == 0.25 || features[1] == 0.5)
		{
			const double part = (Answer(RESTORABLE_OWN_NODES, RESTORABLE_OWN_ROOTS, RESTORABLE_OWN_BASE, features) + net[NET_OWN]) / 2;
			own = int(floor(std::min(std::max(quality + part * quality, 1.0), double(quality)) + 0.5));
		}
		// A share of the way from the file's number to 100, as a worth.
		// A file that is worth its number is not worth less restored.
		auto worth = [&](double share)
		{
			if (numbered && share < 0)
				share = 0;
			return int(floor(std::min(std::max(quality + share * (100 - quality), 1.0), 100.0) + 0.5));
		};
		const double share = (Answer(RESTORABLE_NODES, RESTORABLE_ROOTS, RESTORABLE_BASE, features) + net[NET_WORTH]) / 2;
		const double least = (Answer(RESTORABLE_LOW_NODES, RESTORABLE_LOW_ROOTS, RESTORABLE_LOW_BASE, features) + net[NET_LOW]) / 2;
		const double most = (Answer(RESTORABLE_HIGH_NODES, RESTORABLE_HIGH_ROOTS, RESTORABLE_HIGH_BASE, features) + net[NET_HIGH]) / 2;
		// Restoring never leaves a file worth less than it was.
		const int restored = std::max(worth(share), own);
		// The bounds as they were fitted are too narrow for pictures the
		// models never saw: they are put RESTORABLE_WIDER times as far off.
		// Fitted apart from the estimate, they need not lie on either side
		// of it: they are made to.
		low = std::min(std::max(worth(share + RESTORABLE_WIDER * (least - share)), own), restored);
		high = std::max(worth(share + RESTORABLE_WIDER * (most - share)), restored);
		return restored;
	}
}
