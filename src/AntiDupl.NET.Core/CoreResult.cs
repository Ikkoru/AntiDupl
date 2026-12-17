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
using System;
using System.Collections.Generic;
using System.Text;
using AntiDupl.NET.Core.Original;

namespace AntiDupl.NET.Core
{
    public class CoreResult
    {
        public CoreDll.ResultType type;
        public CoreImageInfo first;
        public CoreImageInfo second;
        public CoreDll.DefectType defect;
        public double difference;
        public CoreDll.TransformType transform;
        public int group;
        public int groupSize;
        public CoreDll.HintType hint;
        /// <summary>
        /// What the pair scores without the explanation that brought it
        /// under the threshold; 0 when its difference is its plain score.
        /// </summary>
        public double plainDifference;
        /// <summary>
        /// How far the largest value of the pair's difference map stands
        /// above the rest of the map (Butteraugli): high for a difference
        /// in one place, as a small edit is; 0 without a reading.
        /// </summary>
        public double peak;
        /// <summary>
        /// Of the square tiles with detail in either image, the share that
        /// is the same bit for bit in both; 0 for images of two sizes, for
        /// one turned or mirrored, for two with the same pixels, and
        /// without a reading.
        /// </summary>
        public double sharedTiles;
        /// <summary>
        /// The largest difference of one colour channel in one pixel, read
        /// when half the tiles are shared; 0 without a reading.
        /// </summary>
        public int largestDifference;
        /// <summary>
        /// Whether the difference is of the two files as they stand or of
        /// what both show, laid over each other (the aligned search): Laid
        /// within the threshold, Over in the results because the two align,
        /// whatever they differ by (CoreCompareOptions.alignedPairs).
        /// </summary>
        public CoreDll.AlignedType aligned;

        public CoreResult(ref CoreDll.adResultW result)
        {
            type = result.type;
            first = new CoreImageInfo(ref result.first);
            second = new CoreImageInfo(ref result.second);
            defect = result.defect;
            difference = result.difference;
            transform = result.transform;
            group = result.group.ToInt32();
            groupSize = result.groupSize.ToInt32();
            hint = result.hint;
            plainDifference = result.plainDifference;
            peak = result.peak;
            sharedTiles = result.sharedTiles;
            largestDifference = result.largestDifference;
            aligned = result.aligned;
        }
    }
}
