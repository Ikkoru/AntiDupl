using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

using AntiDupl.NET.Core;
using AntiDupl.NET.Core.Enums;
using AntiDupl.NET.Core.Original;

namespace AntiDupl.NET.WinForms
{
    /// <summary>
    /// The scale marks of a pair of different sizes, from the core's line
    /// detail (CoreLib.LineDetail): UP after the larger image's size when it
    /// was most likely blown up from about the smaller's size, DOWN after the
    /// smaller's when the larger holds detail of its own. Each pair is
    /// measured once, in the background, when a row or the preview asks for
    /// it; Measured is raised on the UI thread once results are in.
    /// </summary>
    public class ScaleMarks
    {
        public const char UP = '\u25B2', DOWN = '\u25BC';

        // 1.1 times as wide and high: below that, one can't be told an
        // upscale of the other.
        private const double MIN_AREA_RATIO = 1.21;
        // Each worker holds two pictures decoded at full size, so few of
        // them, and pairs over this many pixels are left to the preview,
        // which has decoded them anyway.
        private const int WORKERS = 3;
        private const double MAX_PAIR_PIXELS = 64e6;

        private readonly CoreLib m_core;
        private readonly ResultsOptions m_options;
        private readonly Control m_owner;
        private readonly object m_lock = new object();
        private readonly Dictionary<string, double> m_measured = new Dictionary<string, double>();
        private readonly HashSet<string> m_waiting = new HashSet<string>();
        // Last in, first out: the rows painted last are the ones on screen.
        private readonly List<(string key, CoreImageInfo first, CoreImageInfo second)> m_stack =
            new List<(string, CoreImageInfo, CoreImageInfo)>();
        private int m_workers;
        private int m_notifyPending;

        public event Action Measured;

        public ScaleMarks(CoreLib core, ResultsOptions options, Control owner)
        {
            m_core = core;
            m_options = options;
            m_owner = owner;
        }

        public bool Enabled => m_options.ShowScaleMarks && m_core.SupportsLineDetail;

        static private double Area(CoreImageInfo image) => (double)image.width * image.height;

        static public bool Measurable(CoreImageInfo first, CoreImageInfo second)
        {
            double a = Area(first), b = Area(second);
            return Math.Min(a, b) > 0 && Math.Max(a, b) >= MIN_AREA_RATIO * Math.Min(a, b);
        }

        // The same for both orders of a pair; a file changed on disk is a
        // new key.
        static private string Key(CoreImageInfo first, CoreImageInfo second)
        {
            string a = Id(first), b = Id(second);
            return string.CompareOrdinal(a, b) < 0 ? a + "\n" + b : b + "\n" + a;
        }

        static private string Id(CoreImageInfo image) =>
            image.path + "|" + image.size + "|" + image.time + "|" + image.width + "x" + image.height;

        /// <summary>
        /// The mark after image's size against other (UP, DOWN, or '\0' for
        /// none, also while the pair is being measured), with the line detail
        /// it rests on; measure asks for a measurement if there is none yet.
        /// </summary>
        public char Mark(CoreImageInfo image, CoreImageInfo other, bool measure, out double lineDetail)
        {
            lineDetail = double.NaN;
            if (!Enabled || image == null || other == null || !Measurable(image, other))
                return '\0';
            string key = Key(image, other);
            lock (m_lock)
            {
                if (!m_measured.TryGetValue(key, out lineDetail))
                {
                    lineDetail = double.NaN;
                    if (measure && Area(image) + Area(other) <= MAX_PAIR_PIXELS)
                        Push(key, image, other);
                    return '\0';
                }
            }
            return MarkOf(Area(image) > Area(other), lineDetail);
        }

        /// <summary>True once the pair is measured (lineDetail NaN if it couldn't be).</summary>
        public bool TryGet(CoreImageInfo first, CoreImageInfo second, out double lineDetail)
        {
            lock (m_lock)
                return m_measured.TryGetValue(Key(first, second), out lineDetail);
        }

        static public char MarkOf(bool larger, double lineDetail)
        {
            if (double.IsNaN(lineDetail))
                return '\0';
            if (larger)
                return lineDetail < CoreLib.LineDetailUpscaled ? UP : '\0';
            return lineDetail >= CoreLib.LineDetailUpscaled ? DOWN : '\0';
        }

        /// <summary>A measurement made elsewhere (the preview, on the pictures it shows).</summary>
        public void Store(CoreImageInfo first, CoreImageInfo second, double lineDetail)
        {
            if (double.IsNaN(lineDetail))
                return;
            lock (m_lock)
                m_measured[Key(first, second)] = lineDetail;
            Notify();
        }

        /// <summary>Drops the pairs waiting to be measured (the results were replaced).</summary>
        public void ClearWaiting()
        {
            lock (m_lock)
            {
                m_stack.Clear();
                m_waiting.Clear();
            }
        }

        private void Push(string key, CoreImageInfo first, CoreImageInfo second)
        {
            if (!m_waiting.Add(key))
                return;
            m_stack.Add((key, first, second));
            if (m_workers < WORKERS)
            {
                m_workers++;
                Task.Run(Work);
            }
        }

        private void Work()
        {
            while (true)
            {
                (string key, CoreImageInfo first, CoreImageInfo second) item;
                lock (m_lock)
                {
                    if (m_stack.Count == 0)
                    {
                        m_workers--;
                        return;
                    }
                    item = m_stack[m_stack.Count - 1];
                    m_stack.RemoveAt(m_stack.Count - 1);
                }
                double lineDetail = double.NaN;
                try
                {
                    byte[] a = Decode(item.first), b = Decode(item.second);
                    if (a != null && b != null)
                        lineDetail = m_core.LineDetail(a, (int)item.first.width, (int)item.first.height,
                            b, (int)item.second.width, (int)item.second.height);
                }
                catch (Exception)
                {
                    // Out of memory or a file gone: no mark for this pair.
                }
                lock (m_lock)
                {
                    m_waiting.Remove(item.key);
                    // NaN is kept too, so a pair that can't be measured isn't tried again.
                    m_measured[item.key] = lineDetail;
                }
                Notify();
            }
        }

        // The picture at full size as ARGB32 rows without padding.
        private byte[] Decode(CoreImageInfo image)
        {
            byte[] pixels = new byte[(long)image.width * image.height * 4];
            GCHandle h = GCHandle.Alloc(pixels, GCHandleType.Pinned);
            try
            {
                AdBitmap[] bitmap = new AdBitmap[1];
                bitmap[0].width = image.width;
                bitmap[0].height = image.height;
                bitmap[0].stride = (int)image.width * 4;
                bitmap[0].format = PixelFormatType.Argb32;
                bitmap[0].data = h.AddrOfPinnedObject();
                return m_core.LoadBitmap(image.path, bitmap) == Error.Ok ? pixels : null;
            }
            finally
            {
                h.Free();
            }
        }

        // One Measured for any number of results that came in meanwhile.
        private void Notify()
        {
            if (Interlocked.Exchange(ref m_notifyPending, 1) == 1)
                return;
            try
            {
                if (m_owner.IsHandleCreated && !m_owner.IsDisposed)
                    m_owner.BeginInvoke((Action)(() =>
                    {
                        Interlocked.Exchange(ref m_notifyPending, 0);
                        Measured?.Invoke();
                    }));
                else
                    Interlocked.Exchange(ref m_notifyPending, 0);
            }
            catch (InvalidOperationException)
            {
                Interlocked.Exchange(ref m_notifyPending, 0);
            }
        }
    }
}
