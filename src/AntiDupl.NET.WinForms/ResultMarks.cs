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
using AntiDupl.NET.Core;
using AntiDupl.NET.Core.Original;

namespace AntiDupl.NET.WinForms
{
    /// <summary>Which results the list shows.</summary>
    public enum ResultsFilter
    {
        All,
        /// <summary>Those without a variant mark, defects among them.</summary>
        Unmarked,
        /// <summary>The pairs with a variant mark.</summary>
        Marked
    }

    /// <summary>
    /// The marks of the Difference column, and the rule of each. The
    /// variant marks say that a pair scoring like a copy may be a variant
    /// (a copy to look at twice, whatever its score); they also decide
    /// which pairs the list shows (ResultsFilter). plan/tools/tile_cases.py
    /// has the tile rules a second time, explained_peak.py the peak's.
    /// </summary>
    public static class ResultMarks
    {
        /// <summary>
        /// The difference is the pair's score with what saving a copy does
        /// taken off; the tooltip gives both scores. Not a variant mark.
        /// </summary>
        public const string EXPLAINED = "*";
        /// <summary>The pair's difference sits in one place, as a small edit does.</summary>
        public const string PEAK = "!";
        /// <summary>Half the picture or more is the same bit for bit in both files, and the rest isn't nearly so.</summary>
        public const string PART = "#";
        /// <summary>A fifth of the picture or more is the same bit for bit in both files; given where PART is not.</summary>
        public const string SHARED = "=";
        /// <summary>
        /// The two pictures line up, laid over each other, and differ by
        /// more than the threshold. In the results only with
        /// CoreCompareOptions.alignedPairs.
        /// </summary>
        public const string ALIGNED = "~";

        /// <summary>
        /// CoreResult.peak, measured on copies and versions that score
        /// alike: over it are most versions and few copies, mostly strongly
        /// compressed or small ones. A pair whose shown difference is at
        /// most PEAK_LOW_DIFFERENCE can hardly stand that far above the rest
        /// of its own map, so a lower limit holds for it: it marks more of
        /// the faint variants there, and more copies with them.
        /// </summary>
        public const double PEAK_LIMIT = 2.0;
        public const double PEAK_LOW_LIMIT = 1.4;
        public const double PEAK_LOW_DIFFERENCE = 5.0;
        // CoreResult.sharedTiles and largestDifference. Saving a picture
        // again changes every tile, unless the settings are the same: then
        // what differs, differs by a few levels.
        public const double PART_SHARE_MIN = 0.5;
        public const int PART_LARGEST_MIN = 24;
        public const double SHARED_MIN = 0.2;

        public static bool Explained(CoreResult result)
        {
            return result.plainDifference > result.difference;
        }

        public static bool Peak(CoreResult result)
        {
            return result.peak > (result.difference <= PEAK_LOW_DIFFERENCE ? PEAK_LOW_LIMIT : PEAK_LIMIT);
        }

        public static bool Part(CoreResult result)
        {
            return result.sharedTiles >= PART_SHARE_MIN && result.largestDifference >= PART_LARGEST_MIN;
        }

        public static bool Shared(CoreResult result)
        {
            return !Part(result) && result.sharedTiles >= SHARED_MIN && result.sharedTiles < 1;
        }

        public static bool Aligned(CoreResult result)
        {
            return result.aligned == CoreDll.AlignedType.Over;
        }

        /// <summary>Whether a pair has a variant mark.</summary>
        public static bool Marked(CoreResult result)
        {
            return result.type == CoreDll.ResultType.DuplImagePair && (Peak(result) || Part(result) || Shared(result) || Aligned(result));
        }

        public static bool Shown(CoreResult result, ResultsFilter filter)
        {
            return filter == ResultsFilter.All || Marked(result) == (filter == ResultsFilter.Marked);
        }

        /// <summary>The variant marks of a pair, or an empty string.</summary>
        public static string Variant(CoreResult result)
        {
            return (Peak(result) ? PEAK : "") + (Part(result) ? PART : Shared(result) ? SHARED : "") + (Aligned(result) ? ALIGNED : "");
        }
    }
}
