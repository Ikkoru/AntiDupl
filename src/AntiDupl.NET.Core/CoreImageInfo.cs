/*
* AntiDupl.NET Program (http://ermig1979.github.io/AntiDupl).
*
* Copyright (c) 2002-2018 Yermalayeu Ihar, 2013-2018 Borisov Dmitry.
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
    public class CoreImageInfo
    {
        public ulong id;
        public string path;
        public ulong size;
        public ulong time;
        public uint hash;
        public CoreDll.ImageType type;
        public uint width;
        public uint height;
        public double blockiness;
        public double blurring;
        /// <summary>How the file stores the image: lossless, with a palette, JPEG (see jpegQuality) or other lossy.</summary>
        public CoreDll.CompressionType compression;
        /// <summary>
        /// The IJG quality of a JPEG's own quantisation table, 1-100. For another lossy file, its quality on
        /// the scale of its format's usual encoder (a WebP's is cwebp's), or 0 when the file could not be read for it.
        /// </summary>
        public int jpegQuality;
        /// <summary>Whether that table is the IJG table of that quality, rather than one it is nearest to.</summary>
        public bool jpegQualityStandard;
        /// <summary>The IJG quality of the strongest JPEG save the pixels show, whatever the format now; 0 when none.</summary>
        public int jpegTrace;
        /// <summary>
        /// A JPEG's chroma layout: luminance samples for one of chrominance, across * 10 + down
        /// (11 is 4:4:4, 22 is 4:2:0); 10 when the file has one component or states none, -1 when not read
        /// or not a JPEG.
        /// </summary>
        public int jpegChroma;
        /// <summary>
        /// How strongly a lossless file's pixels show a lossy WebP or AVIF save: 100 times a learned
        /// detector's score where it is over the detector's limit; LOSSY_TRACE_PROVEN where the colours prove a
        /// WebP save; 0 when it is not, -1 when not looked for.
        /// </summary>
        public int lossyTrace;
        /// <summary>
        /// What a lossy AVIF's or JPEG XL's headers show beside the quality number (AntiDupl.h, adCodecKind):
        /// an AVIF's AVIF_MATRIX and AVIF_BLOCKS added up, a JPEG XL's JXL_DISTANCE, JXL_DISTANCE_ABOUT,
        /// JXL_JPEG or JXL_UNDECIDED; 0 for another file, -1 when not read.
        /// </summary>
        public int codecKind;
        /// <summary>
        /// What a JPEG is worth once a restorer has undone what it can of the compression's damage: the
        /// quality of a plain 4:4:4 JPEG as close to the original, as the core estimates it from the file;
        /// 0 for a JPEG it does not read, -1 when not estimated.
        /// </summary>
        public int restoredQuality;
        public int ownQuality;
        /// <summary>
        /// The bounds restoredQuality lies between for nine files in ten, by
        /// the core's estimate: how far the figure can be trusted for this
        /// file. 0 and -1 as restoredQuality's.
        /// </summary>
        public int restoredLow;
        public int restoredHigh;
        public CoreDll.adImageExifW exifInfo;
        //TODO: jpegPeaks -> New feature for Net.Core from WPF branch, not jet fully implemented
        public uint jpegPeaks;
        public CoreImageInfo(ref CoreDll.adImageInfoW imageInfo)
        {
            id = (ulong)imageInfo.id;
            path = imageInfo.path;
            size = imageInfo.size;
            time = imageInfo.time;
            hash = imageInfo.hash;
            type = imageInfo.type;
            width = imageInfo.width;
            height = imageInfo.height;
            blockiness = imageInfo.blockiness;
            blurring = imageInfo.blurring;
            compression = imageInfo.compression;
            jpegQuality = imageInfo.jpegQuality;
            jpegQualityStandard = imageInfo.jpegQualityStandard != CoreDll.FALSE;
            jpegTrace = imageInfo.jpegTrace;
            jpegChroma = imageInfo.jpegChroma;
            lossyTrace = imageInfo.lossyTrace;
            codecKind = imageInfo.codecKind;
            restoredQuality = imageInfo.restoredQuality;
            ownQuality = imageInfo.ownQuality;
            restoredLow = imageInfo.restoredLow;
            restoredHigh = imageInfo.restoredHigh;
            exifInfo = imageInfo.exifInfo;
        }

        public string GetImageSizeString()
        {
            StringBuilder builder = new StringBuilder();
            builder.Append(width);
            builder.Append(" x ");
            builder.Append(height);
            return builder.ToString();
        }

        public string GetImageTypeString()
        {
            StringBuilder builder = new StringBuilder();
            switch (type)
            {
                case CoreDll.ImageType.None:
                    builder.Append("");
                    break;
                case CoreDll.ImageType.Bmp:
                    builder.Append("BMP");
                    break;
                case CoreDll.ImageType.Gif:
                    builder.Append("GIF");
                    break;
                case CoreDll.ImageType.Jpeg:
                    builder.Append("JPG");
                    break;
                case CoreDll.ImageType.Png:
                    builder.Append("PNG");
                    break;
                case CoreDll.ImageType.Tiff:
                    builder.Append("TIFF");
                    break;
                case CoreDll.ImageType.Emf:
                    builder.Append("EMF");
                    break;
                case CoreDll.ImageType.Wmf:
                    builder.Append("WMF");
                    break;
                case CoreDll.ImageType.Exif:
                    builder.Append("EXIF");
                    break;
                case CoreDll.ImageType.Icon:
                    builder.Append("ICON");
                    break;
                case CoreDll.ImageType.Jp2:
                    builder.Append("JP2");
                    break;
                case CoreDll.ImageType.Psd:
                    builder.Append("PSD");
                    break;
                case CoreDll.ImageType.Dds:
                    builder.Append("DDS");
                    break;
                case CoreDll.ImageType.Webp:
                    builder.Append("WEBP");
                    break;
                case CoreDll.ImageType.Heif:
                    builder.Append("HEIF");
                    break;
                case CoreDll.ImageType.Avif:
                    builder.Append("AVIF");
                    break;
                case CoreDll.ImageType.Jxl:
                    builder.Append("JXL");
                    break;
            }
            return builder.ToString();
        }

        public string GetBlockinessString()
        {
            return blockiness.ToString("F2");
        }
        
        public string GetBlurringString()
        {
            return blurring.ToString("F2");
        }

        /// <summary>
        /// "lossless", "palette", a JPEG's "q85" ("~q85" when its table is not
        /// the IJG one), "WebP q80", "AVIF q60", "HEIC q70" or "JXL q90" on that
        /// format's own scale ("JXL ~q90" where the encoder's curve is not the
        /// one read by), or "lossy?" for another lossy file, whose quality is
        /// not read; with an earlier JPEG save its pixels show, "q50 in q90" or
        /// "q60 in LL" (a lossless file); "WebP in LL" for a lossless file whose
        /// pixels show a lossy WebP or AVIF save, "WebP? in LL" where the
        /// detector is less sure. A JPEG XL file that holds a JPEG's own
        /// coefficients is that JPEG: "q85 in JXL", or "~q85 in JXL" where only
        /// the first steps of its tables could be read ("JPEG in JXL" where they
        /// fit no quality). Beside another JPEG with another chroma layout, the
        /// layout follows ("q90 4:2:0"): it is then part of which file is worse,
        /// and where it changes what the file counts as, that follows too
        /// ("q90 4:2:0\u2248q78", LayoutWorth), kept short for the column.
        /// </summary>
        public string GetQualityString(CoreImageInfo other = null)
        {
            switch (compression)
            {
                case CoreDll.CompressionType.Lossless:
                    if (jpegTrace > 0)
                        return "q" + jpegTrace.ToString() + " in LL";
                    if (lossyTrace > 0)
                        return lossyTrace >= LOSSY_TRACE_SURE ? "WebP in LL" : "WebP? in LL";
                    return "lossless";
                case CoreDll.CompressionType.Palette: return "palette";
                case CoreDll.CompressionType.Jpeg:
                    string own = (jpegQualityStandard ? "q" : "~q") + jpegQuality.ToString();
                    if (jpegTrace > 0 && jpegTrace <= jpegQuality - JPEG_TRACE_MARGIN)
                        own = "q" + jpegTrace.ToString() + " in " + own;
                    if (type == CoreDll.ImageType.Jxl)
                        own += " in JXL";
                    if (other != null && other.compression == CoreDll.CompressionType.Jpeg &&
                        jpegChroma > 10 && other.jpegChroma > 10 && jpegChroma != other.jpegChroma)
                    {
                        own += " " + GetChromaString();
                        if (LayoutsCount(this, other) && LayoutWorth() != EffectiveJpegQuality())
                            own += "\u2248q" + LayoutWorth().ToString();
                    }
                    return own;
                case CoreDll.CompressionType.Lossy:
                    if (type == CoreDll.ImageType.Jxl && codecKind == JXL_JPEG)
                        return jpegQuality > 0 ? "~q" + jpegQuality.ToString() + " in JXL" : "JPEG in JXL";
                    if (jpegQuality <= 0)
                        return "lossy?";
                    switch (type)
                    {
                        case CoreDll.ImageType.Webp: return "WebP q" + jpegQuality.ToString();
                        case CoreDll.ImageType.Avif: return "AVIF q" + jpegQuality.ToString();
                        case CoreDll.ImageType.Heif: return "HEIC q" + jpegQuality.ToString();
                        case CoreDll.ImageType.Jxl:
                            return (codecKind == JXL_DISTANCE ? "JXL q" : "JXL ~q") + jpegQuality.ToString();
                        default: return "lossy?";
                    }
                default: return string.Empty;
            }
        }

        /// <summary>A JPEG's chroma layout as it is usually written, "4:2:0"; empty when there is none to name.</summary>
        public string GetChromaString()
        {
            switch (jpegChroma)
            {
                case 11: return "4:4:4";
                case 21: return "4:2:2";
                case 12: return "4:4:0";
                case 22: return "4:2:0";
                case 41: return "4:1:1";
                case 42: return "4:1:0";
                default: return jpegChroma > 10 ?(jpegChroma / 10).ToString() + "x" + (jpegChroma % 10).ToString() : string.Empty;
            }
        }

        /// <summary>
        /// What a JPEG's chroma layout costs in points of quality against
        /// another JPEG: 3 with half the chrominance samples, 6 with a quarter
        /// or fewer; a file like that looks like a 4:4:4 file saved about that
        /// much lower. Middle values for drawings: a photograph loses less, a
        /// small picture with hard colour edges far more.
        /// </summary>
        /// <remarks>
        /// Less than 0 when the file does not say: no JPEG, no layout read, or
        /// a JPEG re-saved from a stronger one (its trace counts) whose own
        /// layout is not the coarsest. The earlier save may have had fewer
        /// chrominance samples than the file has now, and saving it again
        /// with more brings nothing back: only the coarsest layout is then
        /// sure to be the worst the picture went through.
        /// </remarks>
        public int ChromaPenalty()
        {
            bool jpegInJxl = compression == CoreDll.CompressionType.Lossy && type == CoreDll.ImageType.Jxl && codecKind == JXL_JPEG;
            if ((compression != CoreDll.CompressionType.Jpeg && !jpegInJxl) || jpegChroma < 11)
                return -1;
            int samples = (jpegChroma / 10) * (jpegChroma % 10);
            int penalty = samples >= 4 ? CHROMA_PENALTY_QUARTER : samples >= 2 ? CHROMA_PENALTY_HALF : 0;
            bool resaved = jpegTrace > 0 && jpegTrace <= jpegQuality - JPEG_TRACE_MARGIN;
            return resaved && penalty < CHROMA_PENALTY_QUARTER ? -1 : penalty;
        }

        private const int CHROMA_PENALTY_HALF = 3, CHROMA_PENALTY_QUARTER = 6;

        /// <summary>
        /// Whether two images are JPEGs whose chroma layouts differ and both
        /// say what the picture went through (ChromaPenalty): each then
        /// counts as its LayoutWorth, not as its number.
        /// </summary>
        private static bool LayoutsCount(CoreImageInfo first, CoreImageInfo second)
        {
            return first.EffectiveJpegQuality() > 0 && second.EffectiveJpegQuality() > 0 &&
                first.ChromaPenalty() >= 0 && second.ChromaPenalty() >= 0 && first.jpegChroma != second.jpegChroma;
        }

        /// <summary>
        /// What a JPEG counts as beside a JPEG with another chroma layout:
        /// the quality of the 4:4:4 JPEG about as far from its original: the
        /// core's estimate from the file (ownQuality), which follows how
        /// much that picture's colour suffered; without one (the estimate
        /// was not asked for, a file whose layout has every colour sample
        /// and whose table is libjpeg's, so that its number says it, or a
        /// file re-saved from a stronger one, whose trace is the number that
        /// counts), the number less the layout's middle cost (ChromaPenalty).
        /// </summary>
        private int LayoutWorth()
        {
            int quality = EffectiveJpegQuality();
            if (compression == CoreDll.CompressionType.Jpeg && quality == jpegQuality && ownQuality > 0)
                return ownQuality;
            return Math.Max(1, quality - Math.Max(0, ChromaPenalty()));
        }

        /// <summary>
        /// Which of two images is the worse by how they are stored: 1, 2, or 0
        /// when that says nothing. Only a lossy file against a lossless one, or
        /// two lossy files of different quality: a palette file may be the picture
        /// as it was made (pixel art) or a copy with its colours reduced, and a
        /// lossy file of unknown quality ranks against no other. Two files other
        /// than JPEGs whose numbers are on one scale (OwnScale) are ranked by
        /// them, beyond the error these are read with (OWN_QUALITY_MARGIN); any
        /// other two by the JPEG quality each equals, beyond the error of that
        /// estimate (JPEG_EQUIVALENT_MARGIN). Between two
        /// JPEGs whose chroma layouts differ and both say what the picture went
        /// through, each counts as what its layout leaves of its number
        /// (LayoutWorth); two of one layout are ranked by their numbers, which
        /// are then on one scale. Not against a lossless file with a JPEG
        /// trace, whose trace says nothing of the layout it was saved with. A
        /// lossless file whose pixels
        /// surely show a WebP or AVIF save (lossyTrace from LOSSY_TRACE_SURE)
        /// ranks against nothing: the detector's word is a hint, enough to
        /// doubt that the file is the better one and not enough to call it the
        /// worse. A guessed trace changes nothing here: a guess is wrong too
        /// often to take a mark away, and the label's question mark is all it
        /// says. One whose colours prove the save (LOSSY_TRACE_PROVEN) is a
        /// lossy picture of unknown quality, worse than a lossless one.
        /// </summary>
        public static int WorseQuality(CoreImageInfo first, CoreImageInfo second)
        {
            int q1 = first.EffectiveJpegQuality(), q2 = second.EffectiveJpegQuality();
            if (LayoutsCount(first, second))
            {
                q1 = first.LayoutWorth();
                q2 = second.LayoutWorth();
            }
            bool lossy1 = q1 > 0 || first.KnownLossy();
            bool lossy2 = q2 > 0 || second.KnownLossy();
            bool lossless1 = first.compression == CoreDll.CompressionType.Lossless && q1 == 0 && first.lossyTrace < LOSSY_TRACE_SURE;
            bool lossless2 = second.compression == CoreDll.CompressionType.Lossless && q2 == 0 && second.lossyTrace < LOSSY_TRACE_SURE;
            if (lossy1 && lossless2)
                return 1;
            if (lossy2 && lossless1)
                return 2;
            if (q1 > 0 && q2 > 0)
                return q1 == q2 ? 0 : q1 < q2 ? 1 : 2;
            bool oneFormat = q1 == 0 && q2 == 0 && first.OwnScale() != 0 && first.OwnScale() == second.OwnScale();
            int margin = oneFormat ? OWN_QUALITY_MARGIN : JPEG_EQUIVALENT_MARGIN;
            double e1 = oneFormat ? first.OwnQuality() : first.JpegEquivalent();
            double e2 = oneFormat ? second.OwnQuality() : second.JpegEquivalent();
            if (e1 > 0 && e2 > 0 && Math.Abs(e1 - e2) >= margin)
                return e1 < e2 ? 1 : 2;
            return 0;
        }

        /// <summary>
        /// What a JPEG is worth once a restorer has undone what it can of its
        /// compression's damage, as the quality of a plain 4:4:4 JPEG as close
        /// to the original: the core's estimate from the file (restoredQuality).
        /// It can lie under the file's own number: a 4:2:0 file whose colour
        /// edges suffered is worth less than its number says, restored or not.
        /// 0 when there is none: not a JPEG, not estimated, or a JPEG re-saved
        /// from a stronger one, whose earlier damage a restorer kept to the
        /// file's own tables leaves.
        /// </summary>
        public int RestoredWorth()
        {
            if (compression != CoreDll.CompressionType.Jpeg || restoredQuality <= 0)
                return 0;
            return jpegTrace > 0 && jpegTrace <= jpegQuality - JPEG_TRACE_MARGIN ? 0 : restoredQuality;
        }

        /// <summary>
        /// The Restore column's text: "q83" for a JPEG worth that much
        /// restored, "q83?" where the estimate's bounds lie far apart
        /// (RESTORED_UNSURE), empty without an estimate.
        /// </summary>
        public string GetRestoreString()
        {
            int worth = RestoredWorth();
            if (worth <= 0)
                return string.Empty;
            return "q" + worth.ToString() + (RestoredHigh() - RestoredLow() >= RESTORED_UNSURE ? "?" : string.Empty);
        }

        // From this width of the bounds an estimate is often far off, and
        // rarely under it (restorable.py fit prints the rate per width).
        private const int RESTORED_UNSURE = 25;
        // A file without an estimate is compared by the JPEG quality it
        // equals, which a single picture misses by this much either way.
        private const int JPEG_EQUIVALENT_SPREAD = 10;

        /// <summary>
        /// The bounds of what the file is worth beside a restored JPEG: the
        /// core's for a JPEG with an estimate (a record without them: the
        /// estimate itself); round the JPEG quality it equals as it is for
        /// any other file; 0 where it has neither.
        /// </summary>
        private double RestoredLow()
        {
            int worth = RestoredWorth();
            if (worth > 0)
                return restoredLow > 0 ? Math.Min(restoredLow, worth) : worth;
            double equal = JpegEquivalent();
            return equal > 0 ? equal - JPEG_EQUIVALENT_SPREAD : 0;
        }

        private double RestoredHigh()
        {
            int worth = RestoredWorth();
            if (worth > 0)
                return restoredHigh > 0 ? Math.Max(restoredHigh, worth) : worth;
            double equal = JpegEquivalent();
            return equal > 0 ? equal + JPEG_EQUIVALENT_SPREAD : 0;
        }

        /// <summary>
        /// The Restore column's text beside the pair's other image: a file
        /// without an estimate of its own shows, where the other has one, the
        /// JPEG quality it equals as it is ("~q63": nothing restores it), the
        /// figure the other's is compared with.
        /// </summary>
        public string GetRestoreString(CoreImageInfo other)
        {
            if (RestoredWorth() > 0 || other == null || other.RestoredWorth() == 0)
                return GetRestoreString();
            double equal = JpegEquivalent();
            return equal > 0 ? "~q" + ((int)Math.Round(equal)).ToString() : string.Empty;
        }

        /// <summary>
        /// Which image of a pair is the worse once the JPEGs among them are
        /// restored: 1, 2, or 0 when neither has an estimate or the two are
        /// too close to tell. A restored JPEG stays under a lossless file.
        /// Against any other file the bounds are compared, not the figures:
        /// the worse is the one whose upper bound lies under the other's
        /// lower bound, so a file whose estimate is unsure is marked, or has
        /// the other marked, only from further apart.
        /// </summary>
        public static int WorseRestored(CoreImageInfo first, CoreImageInfo second)
        {
            int w1 = first.RestoredWorth(), w2 = second.RestoredWorth();
            if (w1 == 0 && w2 == 0)
                return 0;
            bool lossless1 = first.compression == CoreDll.CompressionType.Lossless && first.EffectiveJpegQuality() == 0 && first.lossyTrace < LOSSY_TRACE_SURE;
            bool lossless2 = second.compression == CoreDll.CompressionType.Lossless && second.EffectiveJpegQuality() == 0 && second.lossyTrace < LOSSY_TRACE_SURE;
            if (lossless2)
                return 1;
            if (lossless1)
                return 2;
            double low1 = first.RestoredLow(), low2 = second.RestoredLow();
            if (low1 <= 0 || low2 <= 0)
                return 0;
            if (first.RestoredHigh() < low2)
                return 1;
            if (second.RestoredHigh() < low1)
                return 2;
            return 0;
        }

        // A WebP's number is read within 1 or 2 of the quality set.
        private const int OWN_QUALITY_MARGIN = 3;
        // How far apart the estimates must be for their order to be right in
        // nearly every picture.
        private const int JPEG_EQUIVALENT_MARGIN = 15;

        /// <summary>
        /// A lossy file, and not a JPEG XL that may as well be lossless (libjxl writes both kinds alike at its
        /// fastest efforts): marking that one as the worse beside a lossless file could cost the better copy.
        /// </summary>
        private bool KnownLossy()
        {
            if (compression == CoreDll.CompressionType.Lossless)
                return lossyTrace >= LOSSY_TRACE_PROVEN;
            return compression == CoreDll.CompressionType.Lossy && !(type == CoreDll.ImageType.Jxl && codecKind == JXL_UNDECIDED);
        }

        /// <summary>A WebP's, an AVIF's, an HEIC's or a JPEG XL's quality on its own format's scale; 0 for another file.</summary>
        private int OwnQuality()
        {
            return compression == CoreDll.CompressionType.Lossy && jpegQuality > 0 ? jpegQuality : 0;
        }

        // adCodecKind in AntiDupl.h.
        private const int AVIF_MATRIX = 1, AVIF_BLOCKS = 2, JXL_DISTANCE = 1, JXL_DISTANCE_ABOUT = 2, JXL_JPEG = 3, JXL_UNDECIDED = 4;

        /// <summary>
        /// The scale a lossy file's own number is on; 0 when the number is on
        /// none that another file's could share. Encoders set an AV1 picture's
        /// steps by more than the quantiser the number is read from, so an
        /// AVIF's number means the same only among files of one kind
        /// (codecKind). A JPEG XL's is cjxl's quality where the distance was
        /// read exactly; one read about, or a JPEG's inside a JPEG XL file,
        /// shares a scale with nothing.
        /// </summary>
        private int OwnScale()
        {
            if (OwnQuality() == 0)
                return 0;
            switch (type)
            {
                case CoreDll.ImageType.Webp: return 1;
                case CoreDll.ImageType.Heif: return 2;
                case CoreDll.ImageType.Jxl: return codecKind == JXL_DISTANCE ? 3 : 0;
                case CoreDll.ImageType.Avif: return codecKind < 0 ? 0 : 10 + codecKind;
                default: return 0;
            }
        }

        /// <summary>
        /// The quality of the 4:4:4 JPEG about as far from its original as this
        /// file: what a JPEG's chroma layout leaves of its own (LayoutWorth; so
        /// too for a JPEG inside a JPEG XL file); for a WebP, an AVIF, an HEIC or a lossy
        /// JPEG XL the median over many pictures, which single pictures miss by
        /// ten points and more either way. 0 when the file does not say.
        /// </summary>
        public double JpegEquivalent()
        {
            int quality = EffectiveJpegQuality();
            if (quality > 0)
                return LayoutWorth();
            quality = OwnQuality();
            if (quality == 0)
                return 0;
            switch (type)
            {
                case CoreDll.ImageType.Webp: return Along(WEBP_AS_JPEG, quality);
                case CoreDll.ImageType.Avif:
                    return Along(codecKind < 0 || (codecKind & AVIF_MATRIX) != 0 ? AVIF_AS_JPEG :
                        (codecKind & AVIF_BLOCKS) != 0 ? AVIF_BLOCKS_AS_JPEG : AVIF_FLAT_AS_JPEG, quality);
                case CoreDll.ImageType.Heif: return Along(HEIC_AS_JPEG, quality);
                case CoreDll.ImageType.Jxl:
                    return codecKind == JXL_JPEG ? Math.Max(1, quality - Math.Max(0, ChromaPenalty())) : Along(JXL_AS_JPEG, quality);
                default: return 0;
            }
        }

        // Own quality and the JPEG quality it equals, measured by
        // plan/tools/codec_quality.py (SSIMULACRA2 against the original). An
        // AVIF's are for 4:2:0; a 4:4:4 one is a few points better.
        // AVIF_AS_JPEG is for a file whose steps follow a quantiser matrix,
        // as libaom's still-picture tuning writes them. The two after it are
        // for files without one, with every block at the header's quantiser
        // (FLAT) or not (BLOCKS), from plan/tools/codec_other_encoders.py;
        // their encoders were not measured under the first number of each,
        // and from 85 or 90 up a number is worth the same whoever wrote it.
        // JXL_AS_JPEG is over cjxl's quality, from plan/tools/jxl_check.py
        // curve.
        private static readonly int[] WEBP_AS_JPEG = { 20, 25, 30, 32, 41, 39, 50, 46, 60, 52, 70, 59, 75, 63, 80, 71, 85, 76, 90, 83, 95, 88, 100, 91 };
        private static readonly int[] AVIF_AS_JPEG = { 20, 23, 30, 31, 40, 45, 50, 64, 60, 75, 70, 82, 75, 84, 80, 87, 85, 88, 90, 91, 95, 92, 100, 94 };
        private static readonly int[] AVIF_FLAT_AS_JPEG = { 48, 31, 58, 52, 67, 71, 84, 85, 90, 91, 95, 92, 100, 94 };
        private static readonly int[] AVIF_BLOCKS_AS_JPEG = { 56, 31, 61, 40, 66, 57, 73, 74, 85, 88, 90, 91, 95, 92, 100, 94 };
        private static readonly int[] HEIC_AS_JPEG = { 20, 19, 28, 29, 34, 39, 40, 57, 44, 65, 48, 72, 52, 78, 56, 82, 60, 85, 64, 88, 68, 90, 76, 93, 84, 94 };
        private static readonly int[] JXL_AS_JPEG = { 1, 10, 5, 12, 10, 14, 15, 16, 18, 18, 23, 24, 30, 30, 46, 36, 57, 45, 68, 60, 73, 68, 79, 76, 84, 83, 90, 90, 93, 94, 96, 96, 98, 99 };

        /// <summary>Along the points (x, y, x, y...) in order of x, level beyond their ends.</summary>
        private static double Along(int[] points, int x)
        {
            if (x <= points[0])
                return points[1];
            for (int i = 2; i < points.Length; i += 2)
                if (x <= points[i])
                    return points[i - 1] + (points[i + 1] - points[i - 1]) * (double)(x - points[i - 2]) / (points[i] - points[i - 2]);
            return points[points.Length - 1];
        }

        /// <summary>
        /// The JPEG quality in effect, 0 when the image shows none: a JPEG's own,
        /// or its trace when that is at least JPEG_TRACE_MARGIN lower (beyond the
        /// trace's error; a JPEG re-saved from a stronger one); a lossless
        /// file's trace (one made from a JPEG). As the core's sort does it
        /// (adResult.cpp, QualityKey).
        /// </summary>
        public int EffectiveJpegQuality()
        {
            if (compression == CoreDll.CompressionType.Lossless)
                return jpegTrace > 0 ? jpegTrace : 0;  // -1: not looked for
            if (compression != CoreDll.CompressionType.Jpeg)
                return 0;
            return jpegTrace > 0 && jpegTrace <= jpegQuality - JPEG_TRACE_MARGIN ? jpegTrace : jpegQuality;
        }

        private const int JPEG_TRACE_MARGIN = 5;

        // The lossyTrace from which the trace is told without a question
        // mark: the core's LOSSY_TRACE_SCORE_SURE (adLossyTrace.h), times 100
        // and rounded as the core rounds the trace.
        private const int LOSSY_TRACE_SURE = 316;
        // adLossyTrace.h: more than any score comes to.
        private const int LOSSY_TRACE_PROVEN = 1000000;

        public string GetFileTimeString()
        {
            return DateTime.FromFileTime((long)time).ToString();
        }

        public string GetFileSizeString()
        {
            StringBuilder builder = new StringBuilder();
            string str = (Math.Ceiling(size / 1024.0)).ToString();
            int start = str.Length % 3;
            switch (start)
            {
                case 0:
                    break;
                case 1:
                    builder.Append(str[0]);
                    builder.Append(" ");
                    break;
                case 2:
                    builder.Append(str[0]);
                    builder.Append(str[1]);
                    builder.Append(" ");
                    break;
            }
            for (int i = start; i < str.Length; i += 3)
            {
                builder.Append(str[i + 0]);
                builder.Append(str[i + 1]);
                builder.Append(str[i + 2]);
                builder.Append(" ");
            }
            builder.Append("KB");
            return builder.ToString();
        }

        public string GetDirectoryString()
        {
            int i = path.Length - 1;
            while (i >= 0 && path[i] != '\\') i--;
            if (i < 0)
                return "";
            else
                return path.Substring(0, i);
        }

        public string GetFileNameWithoutExtensionString()
        {
            return System.IO.Path.GetFileNameWithoutExtension(path);
        }
    }
}
