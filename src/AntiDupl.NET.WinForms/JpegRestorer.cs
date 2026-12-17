using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

using Microsoft.ML.OnnxRuntime;

using AntiDupl.NET.Core;
using AntiDupl.NET.Core.Original;

namespace AntiDupl.NET.WinForms
{
    /// <summary>
    /// Pictures of JPEG files without the damage the compression did, for the
    /// preview; the files stay as they are. Two networks of FBCNN (Jiang,
    /// Zhang and Timofte, 2021) do it: the one for grey pictures trained on
    /// JPEGs saved twice restores the file's brightness, the one for colour
    /// pictures its colour. Each first reads from the picture what quality it
    /// looks saved at. The result is held to what the file stores (AntiDupl.h,
    /// adJpegRestored), unless the picture looks much worse than its tables
    /// can make it: it was saved before at a lower quality, and the file
    /// stores that save's damage as if it were picture.
    ///
    /// plan/tools/restore_compare.py does the same in Python, and
    /// plan/tools/fbcnn_onnx.py makes the networks' files.
    ///
    /// The work is done by one thread, on the graphics card through DirectML
    /// or, where that fails, on the processor, which is many times slower.
    /// </summary>
    public class JpegRestorer : IDisposable
    {
        public enum State
        {
            Waiting,
            Working,
            Restored,
            /// <summary>Not a JPEG, or one the networks can't take.</summary>
            AsItIs,
            Failed
        }

        /// <summary>A file's restored picture, or how far it is.</summary>
        public class Item
        {
            internal string key;
            internal string path;
            internal long used;

            public State State { get; internal set; }
            public int Percent { get; internal set; }
            public Bitmap Bitmap { get; internal set; }
            /// <summary>The quality the picture looks saved at, and the one its tables are nearest to.</summary>
            public int QualityRead { get; internal set; }
            public int QualitySaved { get; internal set; }
            public bool Held { get; internal set; }
            public bool OnProcessor { get; internal set; }
            public string Error { get; internal set; }
        }

        private const string COLOUR_MODEL = "fbcnn_color.onnx", GREY_MODEL = "fbcnn_gray_double.onnx";
        // The DirectML build of ONNX Runtime; the file of the same name next
        // to the program is the CUDA build, which the WPF program uses.
        private const string RUNTIME_FOLDER = "onnxruntime-directml";

        /// <summary>Three floats a pixel for each network's output: larger pictures would take gigabytes.</summary>
        public const int MAX_MEGAPIXELS = 40;
        private const long CACHE_BYTES = 512L << 20;
        // How far below the tables' quality a picture reads when it was saved
        // before: files saved once read within a few of theirs.
        private const int SAVED_BEFORE = 10;
        private const int OVERLAP = 64;
        // The networks hold over a gigabyte of the card's memory: idle this
        // long, they are unloaded.
        private const int IDLE_MILLISECONDS = 120000;

        private readonly CoreLib m_core;
        private readonly Control m_owner;

        private readonly object m_lock = new object();
        private readonly Dictionary<string, Item> m_items = new Dictionary<string, Item>();
        private List<Item> m_wanted = new List<Item>();
        private Thread m_thread;
        private bool m_stop;
        private long m_clock;
        private int m_notifyPending;

        // The worker thread's own.
        private Network m_colour, m_grey;
        private volatile bool m_onProcessor;

        /// <summary>An item wanted has moved on; raised on the UI thread.</summary>
        public event Action Changed;

        static JpegRestorer()
        {
            try
            {
                NativeLibrary.SetDllImportResolver(typeof(InferenceSession).Assembly, LoadRuntime);
            }
            catch (InvalidOperationException) // the library has set one itself
            {
                NativeLibrary.Load(Path.Combine(AppContext.BaseDirectory, RUNTIME_FOLDER, "onnxruntime.dll"));
            }
        }

        static private IntPtr LoadRuntime(string name, Assembly assembly, DllImportSearchPath? search)
        {
            if (!name.StartsWith("onnxruntime", StringComparison.OrdinalIgnoreCase))
                return IntPtr.Zero;
            return NativeLibrary.Load(Path.Combine(AppContext.BaseDirectory, RUNTIME_FOLDER, "onnxruntime.dll"));
        }

        /// <param name="owner">A control of the UI thread that lives as long as this.</param>
        public JpegRestorer(CoreLib core, Control owner)
        {
            m_core = core;
            m_owner = owner;
        }

        static public string ModelsFolder { get { return Path.Combine(AppContext.BaseDirectory, "models"); } }

        private bool? m_available;
        /// <summary>The networks' files are there, and the core can do its part.</summary>
        public bool Available
        {
            get
            {
                if (m_available == null)
                    m_available = m_core.SupportsJpegRestore && File.Exists(Path.Combine(ModelsFolder, COLOUR_MODEL)) &&
                        File.Exists(Path.Combine(ModelsFolder, GREY_MODEL));
                return m_available.Value;
            }
        }

        /// <summary>Whether the pairs after the one shown are worth restoring ahead: not on the processor.</summary>
        public bool RestoresAhead { get { return !m_onProcessor; } }

        static private string Key(CoreImageInfo image)
        {
            return image.path + "|" + image.size + "|" + image.time;
        }

        /// <summary>
        /// Sets which files to restore, the most urgent first, in place of
        /// those asked for before; work on a file no longer asked for ends
        /// at its next tile. Returns their items in the same order.
        /// </summary>
        public List<Item> Want(IEnumerable<CoreImageInfo> images)
        {
            lock (m_lock)
            {
                List<Item> wanted = new List<Item>();
                foreach (CoreImageInfo image in images)
                {
                    Item item;
                    string key = Key(image);
                    if (!m_items.TryGetValue(key, out item))
                    {
                        item = new Item { key = key, path = image.path,
                            State = image.type == CoreDll.ImageType.Jpeg ? State.Waiting : State.AsItIs };
                        m_items.Add(key, item);
                    }
                    item.used = ++m_clock;
                    wanted.Add(item);
                }
                m_wanted = wanted;
                Forget();
                if (m_thread == null && !m_stop && wanted.Any(i => i.State == State.Waiting))
                {
                    m_thread = new Thread(Work) { IsBackground = true, Name = "Restore JPEGs", Priority = ThreadPriority.BelowNormal };
                    m_thread.Start();
                }
                Monitor.PulseAll(m_lock);
                return wanted;
            }
        }

        // The pictures used longest ago, beyond what the cache may hold. On
        // the UI thread, which also draws them: a picture no longer wanted
        // is on no panel.
        private void Forget()
        {
            long bytes = 0;
            foreach (Item item in m_items.Values.OrderByDescending(i => i.used).ToList())
            {
                if (item.Bitmap != null)
                    bytes += 4L * item.Bitmap.Width * item.Bitmap.Height;
                if ((bytes > CACHE_BYTES || item.State == State.Waiting || item.State == State.Failed) && !m_wanted.Contains(item))
                {
                    m_items.Remove(item.key);
                    if (item.Bitmap != null)
                        item.Bitmap.Dispose();
                }
            }
        }

        /// <summary>Ends the work, and returns once it has: the core must not go before.</summary>
        public void Dispose()
        {
            Thread thread;
            lock (m_lock)
            {
                m_stop = true;
                m_wanted = new List<Item>();
                thread = m_thread;
                Monitor.PulseAll(m_lock);
            }
            if (thread != null)
                thread.Join();
        }

        private class NotWantedException : Exception
        {
        }

        private void Work()
        {
            while (true)
            {
                Item item = null;
                lock (m_lock)
                {
                    while (!m_stop && (item = m_wanted.FirstOrDefault(i => i.State == State.Waiting)) == null)
                    {
                        if (!Monitor.Wait(m_lock, IDLE_MILLISECONDS) && m_colour != null)
                            Unload();
                    }
                    if (m_stop)
                        break;
                    item.State = State.Working;
                    item.Percent = 0;
                }
                Notify();
                State state = State.Failed;
                string error = null;
                try
                {
                    state = Restore(item);
                }
                catch (NotWantedException)
                {
                    state = State.Waiting;
                }
                catch (Exception e)
                {
                    error = e.Message;
                }
                lock (m_lock)
                {
                    item.State = state;
                    item.Error = error;
                }
                Notify();
            }
            Unload();
        }

        private void Unload()
        {
            if (m_colour != null)
                m_colour.Dispose();
            if (m_grey != null)
                m_grey.Dispose();
            m_colour = m_grey = null;
        }

        // A file open here can still be deleted or renamed by the person
        // deciding on it.
        static private byte[] ReadFile(string path)
        {
            using (FileStream stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
            {
                byte[] data = new byte[stream.Length];
                stream.ReadExactly(data);
                return data;
            }
        }

        private State Restore(Item item)
        {
            byte[] file = ReadFile(item.path);
            CoreLib.JpegPicture jpeg = m_core.JpegRead(file, MAX_MEGAPIXELS * 1000000L);
            if (jpeg == null)
                return State.AsItIs;
            float[] luma, rgb;
            float read;
            while (true)
            {
                try
                {
                    if (m_colour == null)
                    {
                        m_colour = new Network(Path.Combine(ModelsFolder, COLOUR_MODEL), m_onProcessor);
                        m_grey = new Network(Path.Combine(ModelsFolder, GREY_MODEL), m_onProcessor);
                    }
                    // A grey file's colours need no network; how it was saved
                    // is still read by the one for colour, whose readings the
                    // rule for files saved before was measured on.
                    int tiles = m_colour.TileCount(jpeg.Width, jpeg.Height), done = 0, all = jpeg.Components == 1 ? tiles : 2 * tiles;
                    Action step = () =>
                    {
                        Step(item, 100 * ++done / all);
                    };
                    read = m_colour.ReadQuality(jpeg.Rgb, jpeg.Width, jpeg.Height);
                    rgb = jpeg.Components == 1 ? null : m_colour.Restore(jpeg.Rgb, jpeg.Width, jpeg.Height, read, step);
                    luma = m_grey.Restore(jpeg.Luma, jpeg.Width, jpeg.Height, m_grey.ReadQuality(jpeg.Luma, jpeg.Width, jpeg.Height), step);
                    break;
                }
                catch (Exception e) when (!(e is NotWantedException) && !m_onProcessor)
                {
                    // No usable graphics card, or it was lost on the way.
                    Unload();
                    m_onProcessor = true;
                }
            }
            double quality = 100 * (1 - read);
            item.QualityRead = (int)Math.Round(quality);
            item.QualitySaved = jpeg.Quality;
            item.Held = quality >= jpeg.Quality - SAVED_BEFORE;
            item.OnProcessor = m_onProcessor;

            Bitmap bitmap = new Bitmap(jpeg.Width, jpeg.Height, PixelFormat.Format32bppRgb);
            BitmapData data = bitmap.LockBits(new Rectangle(0, 0, jpeg.Width, jpeg.Height), ImageLockMode.WriteOnly, PixelFormat.Format32bppRgb);
            bool restored;
            try
            {
                restored = m_core.JpegRestored(file, luma, rgb, item.Held, jpeg.Width, jpeg.Height, data.Scan0, data.Stride);
            }
            finally
            {
                bitmap.UnlockBits(data);
            }
            if (!restored)
            {
                bitmap.Dispose();
                return State.AsItIs;
            }
            item.Bitmap = bitmap;
            return State.Restored;
        }

        private void Step(Item item, int percent)
        {
            lock (m_lock)
            {
                if (m_stop || !m_wanted.Contains(item))
                    throw new NotWantedException();
            }
            if (percent / 5 != item.Percent / 5)
            {
                item.Percent = percent;
                Notify();
            }
        }

        // One Changed for whatever came in meanwhile.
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
                        Changed?.Invoke();
                    }));
                    return;
                }
            }
            catch (InvalidOperationException) // the window is closing
            {
            }
            Interlocked.Exchange(ref m_notifyPending, 0);
        }

        /// <summary>
        /// One of the two networks, run over a picture in overlapping tiles.
        /// The tiles' corners sit on a grid of 16 pixels, so each sees the
        /// JPEG's blocks where a whole picture would have them, and their
        /// overlaps are cross-faded.
        /// </summary>
        private sealed class Network : IDisposable
        {
            private readonly InferenceSession m_session;
            private readonly RunOptions m_run = new RunOptions();
            private readonly int m_channels, m_tile;
            private readonly float[] m_picture, m_quality = new float[1], m_restored, m_read = new float[1];
            private readonly OrtValue[] m_inputs, m_outputs;
            static private readonly string[] INPUTS = { "picture", "quality" }, OUTPUTS = { "restored", "read" };

            public Network(string path, bool onProcessor)
            {
                using (SessionOptions options = new SessionOptions())
                {
                    if (onProcessor)
                        options.IntraOpNumThreads = Math.Max(1, Environment.ProcessorCount / 2);
                    else
                    {
                        // What DirectML asks for.
                        options.EnableMemoryPattern = false;
                        options.ExecutionMode = ExecutionMode.ORT_SEQUENTIAL;
                        options.AppendExecutionProvider_DML(0);
                    }
                    m_session = new InferenceSession(path, options);
                }
                int[] size = m_session.InputMetadata["picture"].Dimensions;
                m_channels = size[1];
                m_tile = size[2];
                m_picture = new float[m_channels * m_tile * m_tile];
                m_restored = new float[m_picture.Length];
                long[] shape = { 1, m_channels, m_tile, m_tile }, one = { 1, 1 };
                m_inputs = new OrtValue[] { OrtValue.CreateTensorValueFromMemory(m_picture, shape), OrtValue.CreateTensorValueFromMemory(m_quality, one) };
                m_outputs = new OrtValue[] { OrtValue.CreateTensorValueFromMemory(m_restored, shape), OrtValue.CreateTensorValueFromMemory(m_read, one) };
            }

            public void Dispose()
            {
                foreach (OrtValue value in m_inputs.Concat(m_outputs))
                    value.Dispose();
                m_run.Dispose();
                m_session.Dispose();
            }

            private int[] Starts(int length)
            {
                List<int> starts = new List<int>();
                for (int start = 0; start < length - m_tile; start += m_tile - OVERLAP)
                    starts.Add(start);
                starts.Add(length <= m_tile ? 0 : (length - m_tile + 15) / 16 * 16);
                return starts.ToArray();
            }

            public int TileCount(int width, int height)
            {
                return Starts(width).Length * Starts(height).Length;
            }

            // Which columns, or rows, of the picture a tile shows. Where it
            // reaches past the picture it shows it mirrored at the end of the
            // last block, which keeps the blocks in step: with the last column
            // repeated instead, the network reads the quality of a small
            // picture from mostly empty tile.
            private int[] Shown(int start, int length)
            {
                int[] shown = new int[m_tile];
                int blocks = (length + 7) / 8 * 8;
                for (int i = 0; i < m_tile; i++)
                {
                    int at = (start + i) % (2 * blocks);
                    shown[i] = Math.Min(at < blocks ? at : 2 * blocks - 1 - at, length - 1);
                }
                return shown;
            }

            // pixels: m_channels bytes a pixel.
            private void Run(byte[] pixels, int width, int height, int left, int top)
            {
                int[] columns = Shown(left, width), rows = Shown(top, height);
                for (int c = 0, i = 0; c < m_channels; c++)
                    for (int y = 0; y < m_tile; y++)
                    {
                        int row = rows[y] * width;
                        for (int x = 0; x < m_tile; x++, i++)
                            m_picture[i] = pixels[(row + columns[x]) * m_channels + c] / 255f;
                    }
                m_session.Run(m_run, INPUTS, m_inputs, OUTPUTS, m_outputs);
            }

            /// <summary>
            /// The quality the picture looks saved at, on the network's scale
            /// from 0, the best, to 1: the median of the first, the middle
            /// and the last tile's, since each tile would read its own.
            /// </summary>
            public float ReadQuality(byte[] pixels, int width, int height)
            {
                int[] lefts = Starts(width), tops = Starts(height);
                int count = lefts.Length * tops.Length;
                List<float> read = new List<float>();
                foreach (int tile in new int[] { 0, count / 2, count - 1 }.Distinct())
                {
                    Run(pixels, width, height, lefts[tile % lefts.Length], tops[tile / lefts.Length]);
                    read.Add(m_read[0]);
                }
                read.Sort();
                return read.Count == 2 ? (read[0] + read[1]) / 2 : read[read.Count / 2];
            }

            // How much a tile counts along one side: less and less over the
            // overlap where it has a neighbour.
            private float[] Ramp(int length, bool before, bool after)
            {
                float[] ramp = new float[length];
                for (int i = 0; i < length; i++)
                {
                    ramp[i] = before && i < OVERLAP ? (i + 1f) / (OVERLAP + 1) : 1;
                    if (after && length - i <= OVERLAP)
                        ramp[i] = Math.Min(ramp[i], (length - i) / (OVERLAP + 1f));
                }
                return ramp;
            }

            /// <summary>The restored picture, 0 to 1, one plane after the other. step is called after every tile.</summary>
            public float[] Restore(byte[] pixels, int width, int height, float quality, Action step)
            {
                m_quality[0] = quality;
                int[] lefts = Starts(width), tops = Starts(height);
                float[][] across = lefts.Select(left => Ramp(Math.Min(m_tile, width - left), left > 0, left + m_tile < width)).ToArray();
                float[][] down = tops.Select(top => Ramp(Math.Min(m_tile, height - top), top > 0, top + m_tile < height)).ToArray();
                float[] sumAcross = Sum(across, lefts, width), sumDown = Sum(down, tops, height);
                float[] result = new float[m_channels * width * height];
                for (int j = 0; j < tops.Length; j++)
                    for (int i = 0; i < lefts.Length; i++)
                    {
                        Run(pixels, width, height, lefts[i], tops[j]);
                        for (int c = 0; c < m_channels; c++)
                            for (int y = 0; y < down[j].Length; y++)
                            {
                                int from = (c * m_tile + y) * m_tile, to = (c * height + tops[j] + y) * width + lefts[i];
                                float share = down[j][y] / sumDown[tops[j] + y];
                                for (int x = 0; x < across[i].Length; x++)
                                    result[to + x] += m_restored[from + x] * share * across[i][x] / sumAcross[lefts[i] + x];
                            }
                        step();
                    }
                for (int i = 0; i < result.Length; i++)
                    result[i] = Math.Min(Math.Max(result[i], 0), 1);
                return result;
            }

            static private float[] Sum(float[][] ramps, int[] starts, int length)
            {
                float[] sum = new float[length];
                for (int r = 0; r < ramps.Length; r++)
                    for (int i = 0; i < ramps[r].Length; i++)
                        sum[starts[r] + i] += ramps[r][i];
                return sum;
            }
        }
    }
}
