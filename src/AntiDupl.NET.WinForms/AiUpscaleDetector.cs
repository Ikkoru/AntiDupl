using System;
using System.Linq;
using System.Threading;

using Microsoft.ML.OnnxRuntime;

using AntiDupl.NET.Core;

namespace AntiDupl.NET.WinForms
{
    /// <summary>
    /// Whether an AI upscaler enlarged a picture, told by a neural network
    /// from the picture alone: such an upscaler draws lines anew, clean where
    /// the source had noise, and leaves no resampling for the scale marks'
    /// other tests to find. The network is DINOv2's small one with heads
    /// trained on pictures enlarged by waifu2x, Real-ESRGAN and Real-CUGAN;
    /// plan/tools/ai_upscale_onnx.py makes its file. It reads the patches the
    /// core gives it (AntiDupl.h, adUpscalePatches), and a picture's score is
    /// the mean of theirs.
    ///
    /// Safe on any thread; one picture is read at a time.
    /// </summary>
    public class AiUpscaleDetector : IDisposable
    {
        public const string MODEL = "ai_upscale.onnx";

        /// <summary>
        /// The scores 1 in 100 and 1 in 1000 of the test pictures that were
        /// never enlarged exceed; 84 and 54 in 100 of the AI upscales do.
        /// </summary>
        public const double SCORE_LIKELY = 5.51, SCORE_SURE = 12.18;

        // The network's fixed input.
        private const int PATCHES = 16, VALUES = 3 * CoreLib.UpscalePatchSide * CoreLib.UpscalePatchSide;

        private readonly object m_lock = new object();
        private InferenceSession m_session;
        private RunOptions m_run;
        private float[] m_patches, m_scores;
        private OrtValue[] m_inputs, m_outputs;
        private bool m_onProcessor, m_failed;
        static private readonly string[] INPUTS = { "patches" }, OUTPUTS = { "scores" };

        static public bool Available { get { return NetworkRuntime.Has(MODEL); } }

        /// <summary>
        /// The picture's score from its patches (CoreLib.UpscalePatches); NaN
        /// for one without any, where stop says to end, or where the network
        /// can't run at all.
        /// </summary>
        public double Score(float[] patches, Func<bool> stop)
        {
            int count = patches == null ? 0 : patches.Length / VALUES;
            if (count == 0)
                return double.NaN;
            lock (m_lock)
            {
                while (!m_failed)
                {
                    try
                    {
                        if (m_session == null)
                            Load();
                        double sum = 0;
                        for (int first = 0; first < count; first += PATCHES)
                        {
                            if (stop())
                                return double.NaN;
                            // A last lot that isn't full keeps the one before
                            // it in its other places, whose scores go unread.
                            int lot = Math.Min(PATCHES, count - first);
                            Array.Copy(patches, (long)first * VALUES, m_patches, 0, (long)lot * VALUES);
                            m_session.Run(m_run, INPUTS, m_inputs, OUTPUTS, m_outputs);
                            sum += m_scores.Take(lot).Sum(s => (double)s);
                        }
                        return sum / count;
                    }
                    catch (Exception)
                    {
                        // No usable graphics card, or it was lost on the way:
                        // the processor, and where that fails too, nothing.
                        Unload();
                        m_failed = m_onProcessor;
                        m_onProcessor = true;
                    }
                }
                return double.NaN;
            }
        }

        private void Load()
        {
            m_session = NetworkRuntime.Open(MODEL, m_onProcessor);
            m_run = new RunOptions();
            m_patches = new float[PATCHES * VALUES];
            m_scores = new float[PATCHES];
            m_inputs = new OrtValue[] { OrtValue.CreateTensorValueFromMemory(m_patches,
                new long[] { PATCHES, 3, CoreLib.UpscalePatchSide, CoreLib.UpscalePatchSide }) };
            m_outputs = new OrtValue[] { OrtValue.CreateTensorValueFromMemory(m_scores, new long[] { PATCHES }) };
        }

        /// <summary>Frees the network and the card's memory it holds; the next Score loads it again.</summary>
        public void Unload()
        {
            lock (m_lock)
            {
                foreach (OrtValue value in (m_inputs ?? new OrtValue[0]).Concat(m_outputs ?? new OrtValue[0]))
                    value.Dispose();
                m_inputs = m_outputs = null;
                if (m_run != null)
                    m_run.Dispose();
                m_run = null;
                if (m_session != null)
                    m_session.Dispose();
                m_session = null;
            }
        }

        public void Dispose()
        {
            Unload();
        }
    }
}
