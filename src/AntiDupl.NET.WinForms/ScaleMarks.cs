using System;
using System.Collections.Generic;
using System.Drawing;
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
    /// The scale marks of a pair of different sizes, from the core's scale
    /// check (CoreLib.ScaleCheck): the line detail, and resdet and the JPEG
    /// grid asked whether the larger was blown up from the smaller's size;
    /// either names the size on an axis.
    ///
    /// On the larger image, UP when it was most likely blown up: its lines
    /// softer than the smaller's at the smaller's size, or the smaller's
    /// size named across and down. On the smaller, SOURCE when the larger
    /// was likely blown up from it: its size named across and down, or on
    /// one axis in two larger copies of it; LIKELY when on one axis in one;
    /// else DOWN when the larger holds detail of its own and is at a
    /// larger scale (a crop at the larger's scale gets no mark).
    ///
    /// Each pair is measured once, in the background: every pair of the
    /// results list once it is shown (Queue), the rows on screen and the
    /// pair in the preview first; Measured is raised on the UI thread once
    /// results are in. Progress says how far the list is.
    /// </summary>
    public class ScaleMarks
    {
        public const char UP = '▲', DOWN = '▼', SOURCE = '●', LIKELY = '~';
        // In the preview while its pair is being measured.
        public const char PENDING = '…';

        // 1.1 times as wide and high: below that, one can't be told an
        // upscale of the other.
        private const double MIN_AREA_RATIO = 1.21;
        // Each worker holds two pictures decoded at full size, so few of
        // them, and pairs over this many pixels are left to the preview,
        // which has decoded them anyway.
        private const int WORKERS = 3;
        private const double MAX_PAIR_PIXELS = 64e6;
        // Two copies of a picture never resampled, asked about one size, both
        // name it on at least one axis about as rarely as one names it on
        // both axes (test pictures, resdet's bar), while two copies blown up
        // from that size name it far more often than one.
        private const int SOURCE_COPIES = 2;

        private readonly CoreLib m_core;
        private readonly ResultsOptions m_options;
        private readonly Control m_owner;
        private readonly object m_lock = new object();
        private readonly Dictionary<string, CoreLib.ScaleCheckResult> m_measured = new Dictionary<string, CoreLib.ScaleCheckResult>();
        // By an image's Id, the larger copies in which resdet names its size
        // on at least one axis.
        private readonly Dictionary<string, HashSet<string>> m_namedBy = new Dictionary<string, HashSet<string>>();
        private readonly HashSet<string> m_waiting = new HashSet<string>();
        // Last in, first out: the rows painted last are the ones on screen.
        private readonly List<(string key, CoreImageInfo first, CoreImageInfo second)> m_stack =
            new List<(string, CoreImageInfo, CoreImageInfo)>();
        private int m_workers;
        private int m_notifyPending;
        // The results list's pairs the workers measure, and how many of them
        // are measured; with the count's recent history for the time left.
        private readonly HashSet<string> m_listKeys = new HashSet<string>();
        private int m_listDone;
        // The rate counts pairs measured across lists, so that a list changed
        // by a deletion keeps its time left; it restarts when the workers
        // start from idle.
        private long m_listMeasured;
        private readonly Queue<(long ticks, long measured)> m_rate = new Queue<(long, long)>();
        // The rate is taken over this many seconds at most, and given once
        // there are this many seconds of it.
        private const double RATE_WINDOW = 60, RATE_MIN = 5;

        public event Action Measured;

        public ScaleMarks(CoreLib core, ResultsOptions options, Control owner)
        {
            m_core = core;
            m_options = options;
            m_owner = owner;
        }

        public bool Enabled => m_options.ShowScaleMarks && m_core.SupportsScaleCheck;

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

        static private bool IsJpeg(CoreImageInfo image) => image.type == CoreDll.ImageType.Jpeg;

        /// <summary>
        /// The mark after image's size against other (UP, DOWN, SOURCE,
        /// LIKELY, or '\0' for none, also while the pair is being measured),
        /// with the check it rests on; measure asks for a measurement if there
        /// is none yet.
        /// </summary>
        public char Mark(CoreImageInfo image, CoreImageInfo other, bool measure, out CoreLib.ScaleCheckResult check)
        {
            check = CoreLib.ScaleCheckResult.Failed;
            if (!Enabled || image == null || other == null || !Measurable(image, other))
                return '\0';
            string key = Key(image, other);
            lock (m_lock)
            {
                if (!m_measured.TryGetValue(key, out check))
                {
                    check = CoreLib.ScaleCheckResult.Failed;
                    if (measure && Area(image) + Area(other) <= MAX_PAIR_PIXELS)
                        Push(key, image, other);
                    return '\0';
                }
                return MarkOf(image, other, check);
            }
        }

        // Under m_lock.
        private char MarkOf(CoreImageInfo image, CoreImageInfo other, CoreLib.ScaleCheckResult check)
        {
            if (double.IsNaN(check.LineDetail))
                return '\0';
            bool x = check.NamedAcross, y = check.NamedDown;
            if (Area(image) > Area(other))
                return check.LineDetail < CoreLib.LineDetailUpscaled || (x && y) ? UP : '\0';
            if (x && y)
                return SOURCE;
            if (x || y)
                return NamedBy(image) >= SOURCE_COPIES ? SOURCE : LIKELY;
            return check.LineDetail >= CoreLib.LineDetailUpscaled && !SameScale(other, check) ? DOWN : '\0';
        }

        // The smaller is a crop of the larger, not a reduction of it: the
        // whole larger at the smaller's scale is then about its own size.
        // Without a size (a pair not laid over each other gives the
        // smaller's), the scales differ as the sizes do.
        static private bool SameScale(CoreImageInfo larger, CoreLib.ScaleCheckResult check)
        {
            double source = check.SourceWidth * check.SourceHeight;
            return source > 0 && Area(larger) < MIN_AREA_RATIO * source;
        }

        // Under m_lock.
        private int NamedBy(CoreImageInfo image)
        {
            HashSet<string> larger;
            return m_namedBy.TryGetValue(Id(image), out larger) ? larger.Count : 0;
        }

        /// <summary>The colour a mark is drawn in.</summary>
        static public Color ColorOf(char mark)
        {
            if (mark == SOURCE)
                return ThemeColors.Better;
            if (mark == LIKELY)
                return ThemeColors.Unsure;
            if (mark == PENDING)
                return ThemeColors.Remark;
            return ThemeColors.Worse;
        }

        /// <summary>Whether the pair is being measured in the background or waits to be.</summary>
        public bool Pending(CoreImageInfo first, CoreImageInfo second)
        {
            if (!Enabled || first == null || second == null || !Measurable(first, second))
                return false;
            string key = Key(first, second);
            lock (m_lock)
                return !m_measured.ContainsKey(key) && m_waiting.Contains(key);
        }

        /// <summary>
        /// Every pair of results to be measured, from the first row down,
        /// those already measured kept and those of an earlier list dropped:
        /// for a list shown or changed (a search, a load, a deletion). Rows
        /// painted afterwards still go first.
        /// </summary>
        public void Queue(CoreResult[] results)
        {
            lock (m_lock)
            {
                // Pairs a worker has taken stay in m_waiting until measured:
                // they are pending still, and not to be pushed again.
                foreach (var item in m_stack)
                    m_waiting.Remove(item.key);
                m_stack.Clear();
                m_listKeys.Clear();
                m_listDone = 0;
                if (m_workers == 0)
                    m_rate.Clear();
                if (Enabled)
                {
                    for (int i = results.Length - 1; i >= 0; i--)
                    {
                        CoreResult r = results[i];
                        if (r.type != CoreDll.ResultType.DuplImagePair || !Measurable(r.first, r.second) ||
                            Area(r.first) + Area(r.second) > MAX_PAIR_PIXELS)
                            continue;
                        string key = Key(r.first, r.second);
                        if (!m_listKeys.Add(key))
                            continue;
                        if (m_measured.ContainsKey(key))
                            m_listDone++;
                        else
                            Push(key, r.first, r.second);
                    }
                    if (m_rate.Count == 0)
                        m_rate.Enqueue((DateTime.UtcNow.Ticks, m_listMeasured));
                }
            }
            Notify();
        }

        /// <summary>
        /// How far the measuring of the results list is: false once all of it
        /// is measured (or the marks are off); left is null until the rate is
        /// known.
        /// </summary>
        public bool Progress(out int done, out int total, out TimeSpan? left)
        {
            lock (m_lock)
            {
                done = m_listDone;
                total = m_listKeys.Count;
                left = null;
                if (!Enabled || done >= total)
                    return false;
                if (m_rate.Count > 0)
                {
                    var (ticks, then) = m_rate.Peek();
                    double seconds = (DateTime.UtcNow.Ticks - ticks) / (double)TimeSpan.TicksPerSecond;
                    if (seconds >= RATE_MIN && m_listMeasured > then)
                        left = TimeSpan.FromSeconds((total - done) * seconds / (m_listMeasured - then));
                }
                return true;
            }
        }

        /// <summary>The progress as the status bar and the preview's bar show it; null when there is none.</summary>
        public string ProgressText(bool compact)
        {
            int done, total;
            TimeSpan? left;
            return Progress(out done, out total, out left) ? ProgressText(done, total, left, compact) : null;
        }

        static public string ProgressText(int done, int total, TimeSpan? left, bool compact)
        {
            Strings s = Resources.Strings.Current;
            string percent = (int)(100.0 * done / total) + " %";
            if (!left.HasValue)
                return percent;
            int minutes = Math.Max(1, (int)Math.Ceiling(left.Value.TotalMinutes));
            if (compact) // as narrow as the stacked tool bar's other values
                return percent + "\n" + (minutes < 60 ? string.Format(s.ScaleMarks_Minutes_Text, minutes)
                    : string.Format(s.ScaleMarks_HoursShort_Text, Math.Ceiling(minutes / 6.0) / 10));
            if (left.Value.TotalSeconds < 60)
                return percent + ", " + s.ScaleMarks_UnderMinuteLeft_Text;
            string time = minutes < 60 ? string.Format(s.ScaleMarks_Minutes_Text, minutes)
                : string.Format(s.ScaleMarks_Hours_Text, minutes / 60, minutes % 60);
            return percent + ", " + string.Format(s.ScaleMarks_Left_Text, time);
        }

        /// <summary>How many of the list's pairs are measured, for the progress's tooltip; null when there is no progress.</summary>
        public string ProgressCounts()
        {
            int done, total;
            TimeSpan? left;
            if (!Progress(out done, out total, out left))
                return null;
            return string.Format(Resources.Strings.Current.ScaleMarks_Counts_Text, done, total);
        }

        /// <summary>The longest progress text, for room enough to show it.</summary>
        public static string LongestProgressText()
        {
            Strings s = Resources.Strings.Current;
            return "100 %, " + string.Format(s.ScaleMarks_Left_Text, string.Format(s.ScaleMarks_Hours_Text, 99, 59));
        }

        /// <summary>Why image has the mark it has against other, from the check it rests on; null for no mark.</summary>
        public string ToolTip(char mark, CoreImageInfo image, CoreLib.ScaleCheckResult check)
        {
            Strings s = Resources.Strings.Current;
            bool both = check.NamedAcross && check.NamedDown;
            List<string> lines = new List<string>();
            switch (mark)
            {
                case UP:
                    bool softer = check.LineDetail < CoreLib.LineDetailUpscaled;
                    if (softer)
                        lines.Add(string.Format(s.ImagePreviewPanel_Upscaled_ToolTip_Text, check.LineDetail));
                    if (both)
                    {
                        // Without the line detail's lines, this one opens the tooltip.
                        lines.Add(softer ? s.ImagePreviewPanel_UpscaledResdet_ToolTip_Text : s.ImagePreviewPanel_UpscaledResdetOnly_ToolTip_Text);
                        lines.AddRange(Evidence(s, check));
                    }
                    break;
                case DOWN:
                    return string.Format(s.ImagePreviewPanel_Reduced_ToolTip_Text, check.LineDetail);
                case SOURCE:
                    if (both)
                        lines.Add(s.ImagePreviewPanel_Source_ToolTip_Text);
                    else
                    {
                        int copies;
                        lock (m_lock)
                            copies = NamedBy(image);
                        lines.Add(string.Format(s.ImagePreviewPanel_SourceCopies_ToolTip_Text, copies));
                    }
                    lines.AddRange(Evidence(s, check));
                    break;
                case LIKELY:
                    lines.Add(s.ImagePreviewPanel_LikelySource_ToolTip_Text);
                    lines.AddRange(Evidence(s, check));
                    break;
                default:
                    return null;
            }
            // "\n" as within the strings themselves.
            return string.Join("\n", lines);
        }

        // The lines giving what named the smaller's size: the size looked for,
        // resdet, the JPEG grid, and whether resdet's size lay on the
        // larger's own blocks.
        static private IEnumerable<string> Evidence(Strings s, CoreLib.ScaleCheckResult check)
        {
            yield return Item(string.Format(s.ImagePreviewPanel_ScaleSize_ToolTip_Text, check.SourceWidth, check.SourceHeight));
            if (check.NamedX >= CoreLib.ResdetNamed || check.NamedY >= CoreLib.ResdetNamed)
                yield return Item(string.Format(s.ImagePreviewPanel_ScaleResdet_ToolTip_Text, check.NamedX, check.NamedY));
            if ((check.EchoX && check.NamedX >= CoreLib.ResdetNamed) || (check.EchoY && check.NamedY >= CoreLib.ResdetNamed))
                yield return Item(s.ImagePreviewPanel_ScaleEcho_ToolTip_Text);
            if (check.GridX >= CoreLib.GridNamed || check.GridY >= CoreLib.GridNamed)
                yield return Item(string.Format(s.ImagePreviewPanel_ScaleGrid_ToolTip_Text, check.GridX, check.GridY));
        }

        // A list item: its later lines indented under its first.
        static private string Item(string text) => "- " + text.Replace("\n", "\n  ");

        /// <summary>True once the pair is measured (LineDetail NaN if it couldn't be).</summary>
        public bool TryGet(CoreImageInfo first, CoreImageInfo second, out CoreLib.ScaleCheckResult check)
        {
            lock (m_lock)
                return m_measured.TryGetValue(Key(first, second), out check);
        }

        /// <summary>A measurement made elsewhere (the preview, on the pictures it shows).</summary>
        public void Store(CoreImageInfo first, CoreImageInfo second, CoreLib.ScaleCheckResult check)
        {
            if (double.IsNaN(check.LineDetail))
                return;
            lock (m_lock)
                Record(Key(first, second), first, second, check);
            Notify();
        }

        // Under m_lock.
        private void Record(string key, CoreImageInfo first, CoreImageInfo second, CoreLib.ScaleCheckResult check)
        {
            if (!m_measured.ContainsKey(key) && m_listKeys.Contains(key))
            {
                m_listDone++;
                m_listMeasured++;
                long now = DateTime.UtcNow.Ticks;
                m_rate.Enqueue((now, m_listMeasured));
                while (m_rate.Count > 2 && now - m_rate.Peek().ticks > RATE_WINDOW * TimeSpan.TicksPerSecond)
                    m_rate.Dequeue();
            }
            m_measured[key] = check;
            if (!check.NamedAcross && !check.NamedDown)
                return;
            // The larger as the core takes it: more pixels.
            bool firstLarger = Area(first) > Area(second);
            string smaller = Id(firstLarger ? second : first);
            HashSet<string> larger;
            if (!m_namedBy.TryGetValue(smaller, out larger))
                m_namedBy[smaller] = larger = new HashSet<string>();
            larger.Add(Id(firstLarger ? first : second));
        }

        // Under m_lock. A pair that waits already moves up to be next.
        private void Push(string key, CoreImageInfo first, CoreImageInfo second)
        {
            if (!m_waiting.Add(key))
            {
                Raise(m_stack, m_stack.FindLastIndex(waiting => waiting.key == key));
                return;
            }
            m_stack.Add((key, first, second));
            if (m_workers < WORKERS)
            {
                m_workers++;
                // Below normal: a whole list takes minutes, and the preview
                // and the list must stay quick meanwhile.
                Thread worker = new Thread(Work);
                worker.IsBackground = true;
                worker.Priority = ThreadPriority.BelowNormal;
                worker.Name = "Scale marks";
                worker.Start();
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
                CoreLib.ScaleCheckResult check = CoreLib.ScaleCheckResult.Failed;
                try
                {
                    byte[] a = Decode(item.first), b = Decode(item.second);
                    if (a != null && b != null)
                        check = m_core.ScaleCheck(a, (int)item.first.width, (int)item.first.height, IsJpeg(item.first),
                            b, (int)item.second.width, (int)item.second.height, IsJpeg(item.second));
                }
                catch (Exception)
                {
                    // Out of memory or a file gone: no mark for this pair.
                }
                lock (m_lock)
                {
                    m_waiting.Remove(item.key);
                    // A failed check is kept too, so a pair that can't be measured isn't tried again.
                    Record(item.key, item.first, item.second, check);
                }
                Notify();
            }
        }

        /// <summary>The check of a pair on pictures already decoded at full size (ARGB32 rows without padding).</summary>
        public CoreLib.ScaleCheckResult Check(CoreImageInfo first, byte[] firstPixels, CoreImageInfo second, byte[] secondPixels)
        {
            return m_core.ScaleCheck(firstPixels, (int)first.width, (int)first.height, IsJpeg(first),
                secondPixels, (int)second.width, (int)second.height, IsJpeg(second));
        }

        // The last of a stack goes first. Those near it are left where they
        // are: every row on screen asks each time it is built.
        private const int NEXT = 100;

        /// <summary>Moves an item of a stack to where it is taken next; -1 is none (one being worked on).</summary>
        static public void Raise<T>(List<T> stack, int index)
        {
            if (index < 0 || index >= stack.Count - NEXT)
                return;
            T item = stack[index];
            stack.RemoveAt(index);
            stack.Add(item);
        }

        private byte[] Decode(CoreImageInfo image) => Decode(m_core, image);

        /// <summary>The picture at full size as ARGB32 rows without padding; null if it can't be read.</summary>
        static public byte[] Decode(CoreLib core, CoreImageInfo image)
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
                return core.LoadBitmap(image.path, bitmap) == Error.Ok ? pixels : null;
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
