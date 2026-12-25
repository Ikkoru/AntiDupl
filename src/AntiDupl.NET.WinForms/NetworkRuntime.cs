using System;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;

using Microsoft.ML.OnnxRuntime;

namespace AntiDupl.NET.WinForms
{
    /// <summary>
    /// ONNX Runtime for the program's neural networks (JpegRestorer,
    /// AiUpscaleDetector): on the graphics card through DirectML, which works
    /// on any card, or on the processor. The networks' files lie in
    /// ModelsFolder; the program works without them, less what they do.
    /// Nothing of ONNX Runtime may be made before this class is first used
    /// (a RunOptions in a field's initialiser is enough): the runtime would
    /// come from the file next to the program, and the two copies mixed give
    /// other results without an error.
    /// </summary>
    static public class NetworkRuntime
    {
        // The DirectML build of ONNX Runtime; the file of the same name next
        // to the program is the CUDA build, which the WPF program uses.
        private const string RUNTIME_FOLDER = "onnxruntime-directml";

        static NetworkRuntime()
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

        static public string ModelsFolder { get { return Path.Combine(AppContext.BaseDirectory, "models"); } }

        static public bool Has(string model)
        {
            return File.Exists(Path.Combine(ModelsFolder, model));
        }

        /// <summary>A network of ModelsFolder ready to run. Throws where the runtime, the card or the file can't be used.</summary>
        static public InferenceSession Open(string model, bool onProcessor)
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
                return new InferenceSession(Path.Combine(ModelsFolder, model), options);
            }
        }
    }
}
