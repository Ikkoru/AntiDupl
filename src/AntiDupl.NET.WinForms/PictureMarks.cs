using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Threading;
using System.Windows.Forms;

using AntiDupl.NET.Core;
using AntiDupl.NET.Core.Enums;
using AntiDupl.NET.Core.Original;

namespace AntiDupl.NET.WinForms
{
    /// <summary>
    /// The marks beside an image's size that come from the image alone, not
    /// from its pair as the scale marks do (ScaleMarks), each with an option
    /// of its own:
    ///
    /// AI, or AI? where it is less sure: an AI upscaler enlarged it
    /// (AiUpscaleDetector). ORIGINAL: it was not blown up, by the core's
    /// detector (AntiDupl.h, adUpscaleScore); no mark says nothing, since
    /// that detector recognises only about half of the genuine pictures.
    /// Where both would stand, AI does.
    ///
    /// Each image of the results list is read once, in the background: the
    /// rows on screen and the pair in the preview first. Measured is raised
    /// on the UI thread once results are in.
    /// </summary>
    public class PictureMarks : IDisposable
    {
        public const string ORIGINAL = "o", AI = "AI", AI_LIKELY = "AI?", PENDING = "…";

        // Each worker holds a picture decoded at full size, so few of them,
        // and larger pictures are left out.
        private const int WORKERS = 2;
        private const double MAX_PIXELS = 64e6;

        // What was read of an image: null where it was not asked, NaN where
        // it can't be told.
        private class Reading
        {
            public double? original, ai;
        }

        private readonly CoreLib m_core;
        private readonly ResultsOptions m_options;
        private readonly Control m_owner;
        private readonly AiUpscaleDetector m_detector = new AiUpscaleDetector();
        private readonly bool m_detectorAvailable = AiUpscaleDetector.Available;

        private readonly object m_lock = new object();
        private readonly Dictionary<string, Reading> m_read = new Dictionary<string, Reading>();
        // Last in, first out: the rows painted last are the ones on screen.
        private readonly List<(string key, CoreImageInfo image)> m_stack = new List<(string, CoreImageInfo)>();
        private readonly HashSet<string> m_waiting = new HashSet<string>();
        private readonly List<Thread> m_workers = new List<Thread>();
        private volatile bool m_stop;
        private int m_notifyPending;

        // The results list's images, how many of them are read, and since
        // when the workers have read how many: for the time left.
        private readonly HashSet<string> m_listKeys = new HashSet<string>();
        private int m_listDone, m_readSinceStart;
        private long m_start;
        private const double RATE_MIN = 5; // seconds of it before a time is given

        public event Action Measured;

        public PictureMarks(CoreLib core, ResultsOptions options, Control owner)
        {
            m_core = core;
            m_options = options;
            m_owner = owner;
        }

        /// <summary>The network's file is there, and the core can do its part.</summary>
        public bool AiAvailable => m_detectorAvailable && m_core.SupportsUpscaleScore;
        private bool OriginalOn => m_options.ShowOriginalMarks && m_core.SupportsUpscaleScore;
        private bool AiOn => m_options.ShowAiMarks && AiAvailable;
        public bool Enabled => OriginalOn || AiOn;

        // A file changed on disk is a new key.
        static private string Key(CoreImageInfo image) =>
            image.path + "|" + image.size + "|" + image.time + "|" + image.width + "x" + image.height;

        static private bool Readable(CoreImageInfo image) =>
            image != null && Math.Min(image.width, image.height) >= CoreLib.UpscalePatchSide &&
            (double)image.width * image.height <= MAX_PIXELS;

        // Under m_lock.
        private bool Done(string key)
        {
            Reading r;
            return m_read.TryGetValue(key, out r) && (!OriginalOn || r.original.HasValue) && (!AiOn || r.ai.HasValue);
        }

        /// <summary>
        /// The image's mark (ORIGINAL, AI, AI_LIKELY, PENDING while it is
        /// being read or waits to be, or null for none) with its tooltip;
        /// measure asks for a reading if there is none yet.
        /// </summary>
        public string Mark(CoreImageInfo image, bool measure, out string toolTip)
        {
            toolTip = null;
            if (!Enabled || !Readable(image))
                return null;
            Strings s = Resources.Strings.Current;
            string key = Key(image);
            lock (m_lock)
            {
                if (!Done(key))
                {
                    if (measure)
                        Push(key, image);
                    if (!m_waiting.Contains(key))
                        return null;
                    toolTip = s.ImagePreviewPanel_ScalePending_ToolTip_Text;
                    return PENDING;
                }
                Reading r = m_read[key];
                if (AiOn && r.ai.Value > AiUpscaleDetector.SCORE_LIKELY)
                {
                    bool sure = r.ai.Value > AiUpscaleDetector.SCORE_SURE;
                    toolTip = string.Format(sure ? s.ImagePreviewPanel_AiUpscaled_ToolTip_Text : s.ImagePreviewPanel_AiUpscaledLikely_ToolTip_Text, r.ai.Value);
                    return sure ? AI : AI_LIKELY;
                }
                if (OriginalOn && r.original.Value <= CoreLib.UpscaleScoreOriginal)
                {
                    toolTip = string.Format(s.ImagePreviewPanel_Original_ToolTip_Text, r.original.Value);
                    return ORIGINAL;
                }
                return null;
            }
        }

        /// <summary>What was read of the image by the options now on: false where it wasn't yet.</summary>
        public bool TryGet(CoreImageInfo image, out double? original, out double? ai)
        {
            original = ai = null;
            if (!Enabled)
                return false;
            Reading r;
            lock (m_lock)
            {
                if (!m_read.TryGetValue(Key(image), out r))
                    return false;
                original = OriginalOn ? r.original : null;
                ai = AiOn ? r.ai : null;
                return true;
            }
        }

        /// <summary>The colour a mark is drawn in.</summary>
        static public Color ColorOf(string mark)
        {
            switch (mark)
            {
                case ORIGINAL: return ThemeColors.Better;
                case AI: return ThemeColors.Worse;
                case AI_LIKELY: return ThemeColors.Unsure;
                default: return ThemeColors.Remark;
            }
        }

        /// <summary>One mark beside an image's size.</summary>
        public struct SizeMark
        {
            public string Text, ToolTip;
            public Color Color;
        }

        /// <summary>In the place of marks still to come.</summary>
        static public SizeMark PendingMark => new SizeMark { Text = PENDING, Color = ColorOf(PENDING),
            ToolTip = Resources.Strings.Current.ImagePreviewPanel_ScalePending_ToolTip_Text };

        /// <summary>
        /// Every mark beside image's size, against other: the pair's scale
        /// mark, then the image's own. ORIGINAL is left out on the picture
        /// that the scale mark says was blown up: the pair shows it, while
        /// the picture alone only seldom does.
        /// </summary>
        static public List<SizeMark> Beside(ScaleMarks pairMarks, PictureMarks pictureMarks, CoreImageInfo image, CoreImageInfo other, bool measure)
        {
            List<SizeMark> marks = new List<SizeMark>();
            char scale = '\0';
            if (pairMarks != null)
            {
                CoreLib.ScaleCheckResult check;
                scale = pairMarks.Mark(image, other, measure, out check);
                if (scale != '\0')
                    marks.Add(new SizeMark { Text = scale.ToString(), Color = ScaleMarks.ColorOf(scale), ToolTip = pairMarks.ToolTip(scale, image, check) });
            }
            if (pictureMarks != null)
            {
                string toolTip, own = pictureMarks.Mark(image, measure, out toolTip);
                if (own != null && !(own == ORIGINAL && scale == ScaleMarks.UP))
                    marks.Add(new SizeMark { Text = own, Color = ColorOf(own), ToolTip = toolTip });
            }
            return marks;
        }

        /// <summary>
        /// Every image of results to be read, from the first row down, those
        /// already read kept: for a list shown or changed, or an option
        /// switched. Rows painted afterwards still go first.
        /// </summary>
        public void Queue(CoreResult[] results)
        {
            lock (m_lock)
            {
                // Images a worker has taken stay in m_waiting until read.
                foreach (var item in m_stack)
                    m_waiting.Remove(item.key);
                m_stack.Clear();
                m_listKeys.Clear();
                m_listDone = 0;
                if (Enabled)
                {
                    for (int i = results.Length - 1; i >= 0; i--)
                    {
                        if (results[i].type != CoreDll.ResultType.DuplImagePair)
                            continue;
                        foreach (CoreImageInfo image in new CoreImageInfo[] { results[i].second, results[i].first })
                        {
                            if (!Readable(image))
                                continue;
                            string key = Key(image);
                            if (!m_listKeys.Add(key))
                                continue;
                            if (Done(key))
                                m_listDone++;
                            else
                                Push(key, image);
                        }
                    }
                }
            }
            Notify();
        }

        /// <summary>How far the list is, as the status bar and the preview's bar show it; null once all of it is read or the marks are off.</summary>
        public string ProgressText(bool compact)
        {
            int done, total;
            TimeSpan? left = null;
            lock (m_lock)
            {
                done = m_listDone;
                total = m_listKeys.Count;
                if (!Enabled || done >= total)
                    return null;
                double seconds = (DateTime.UtcNow.Ticks - m_start) / (double)TimeSpan.TicksPerSecond;
                if (seconds >= RATE_MIN && m_readSinceStart > 0)
                    left = TimeSpan.FromSeconds((total - done) * seconds / m_readSinceStart);
            }
            return ScaleMarks.ProgressText(done, total, left, compact);
        }

        public string ProgressCounts()
        {
            lock (m_lock)
                return string.Format(Resources.Strings.Current.PictureMarks_Counts_Text, m_listDone, m_listKeys.Count);
        }

        // Under m_lock. An image that waits already moves up to be next.
        private void Push(string key, CoreImageInfo image)
        {
            if (m_stop)
                return;
            if (!m_waiting.Add(key))
            {
                ScaleMarks.Raise(m_stack, m_stack.FindLastIndex(waiting => waiting.key == key));
                return;
            }
            m_stack.Add((key, image));
            if (m_workers.Count == 0)
            {
                m_start = DateTime.UtcNow.Ticks;
                m_readSinceStart = 0;
            }
            if (m_workers.Count < WORKERS)
            {
                Thread worker = new Thread(Work);
                worker.IsBackground = true;
                worker.Priority = ThreadPriority.BelowNormal;
                worker.Name = "Picture marks";
                m_workers.Add(worker);
                worker.Start();
            }
        }

        private void Work()
        {
            while (true)
            {
                (string key, CoreImageInfo image) item;
                bool original, ai;
                lock (m_lock)
                {
                    if (m_stop || m_stack.Count == 0)
                    {
                        m_workers.Remove(Thread.CurrentThread);
                        break;
                    }
                    item = m_stack[m_stack.Count - 1];
                    m_stack.RemoveAt(m_stack.Count - 1);
                    Reading r;
                    m_read.TryGetValue(item.key, out r);
                    original = OriginalOn && (r == null || !r.original.HasValue);
                    ai = AiOn && (r == null || !r.ai.HasValue);
                }
                // What fails is kept as "can't be told", so that it isn't
                // tried again.
                double originalScore = double.NaN, aiScore = double.NaN;
                try
                {
                    byte[] pixels = original || ai ? ScaleMarks.Decode(m_core, item.image) : null;
                    int width = (int)item.image.width, height = (int)item.image.height;
                    if (pixels != null && original)
                        originalScore = m_core.UpscaleScore(pixels, width, height);
                    if (pixels != null && ai)
                        aiScore = m_detector.Score(m_core.UpscalePatches(pixels, width, height), () => m_stop);
                }
                catch (Exception)
                {
                    // Out of memory or a file gone: no mark for this image.
                }
                lock (m_lock)
                {
                    m_waiting.Remove(item.key);
                    Reading r;
                    if (!m_read.TryGetValue(item.key, out r))
                        m_read.Add(item.key, r = new Reading());
                    if (original)
                        r.original = originalScore;
                    if (ai)
                        r.ai = aiScore;
                    m_readSinceStart++;
                    if (m_listKeys.Contains(item.key) && Done(item.key))
                        m_listDone++;
                }
                Notify();
            }
            bool idle;
            lock (m_lock)
                idle = m_workers.Count == 0;
            if (idle)
                m_detector.Unload();
        }

        // One Measured for any number of results that came in meanwhile.
        private void Notify()
        {
            if (Interlocked.Exchange(ref m_notifyPending, 1) == 1)
                return;
            try
            {
                if (m_owner.IsHandleCreated && !m_owner.IsDisposed)
                {
                    m_owner.BeginInvoke((Action)(() =>
                    {
                        Interlocked.Exchange(ref m_notifyPending, 0);
                        Measured?.Invoke();
                    }));
                    return;
                }
            }
            catch (InvalidOperationException) // the window is closing
            {
            }
            Interlocked.Exchange(ref m_notifyPending, 0);
        }

        /// <summary>Ends the work, and returns once it has: the core must not go before.</summary>
        public void Dispose()
        {
            Thread[] workers;
            lock (m_lock)
            {
                m_stop = true;
                workers = m_workers.ToArray();
            }
            foreach (Thread worker in workers)
                worker.Join();
            m_detector.Dispose();
        }
    }
}
