# The program's own restoring of JPEGs (JpegRestorer.cs), without its window,
# against the pictures restore_folder.py --with fbcnn made of the same files
# (PowerShell 7). Prints for each JPEG of the folder how it went, how long it
# took and how far the two pictures are apart, in levels of 0 to 255; the
# program's networks run in half precision. FAIL where the mean is over -Mean
# or the share of pixels further apart than two levels over -Share; a picture
# with a side under 150 px may be four times as far, since the program fills
# up its tile with the picture mirrored, which Python doesn't need. Then,
# unless -Processor:
#   a file asked for and at once no longer wanted must stop before it is done,
#   and come when asked for again.
# -Processor makes it use the processor, as it does without a usable card.
# -Out keeps the program's pictures as PNGs.
#   jpeg_restorer_check.ps1 -Bin <bin\Release> -Folder <JPEGs> -Against <PNGs>
#       -Scratch <folder for the core's files> [-Out <folder>] [-Processor]
param([string]$Bin, [string]$Folder, [string]$Against, [string]$Scratch, [string]$Out, [switch]$Processor,
    [double]$Mean = 0.25, [double]$Share = 0.025)
$ErrorActionPreference = 'Stop'
$Bin = (Resolve-Path -LiteralPath $Bin).Path.TrimEnd('\') + '\'
# The program finds its networks and the runtime next to itself; here the
# process is PowerShell's.
[AppContext]::SetData('APP_CONTEXT_BASE_DIRECTORY', $Bin)
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
[void][System.Runtime.InteropServices.NativeLibrary]::Load($Bin + 'AntiDupl.dll')
foreach ($name in 'Microsoft.ML.OnnxRuntime', 'AntiDupl.NET.Core', 'AntiDupl.NET.WinForms') { [void][Reflection.Assembly]::LoadFrom($Bin + $name + '.dll') }
Add-Type -ReferencedAssemblies System.Drawing.Common, System.Drawing.Primitives, System.Runtime, System.Private.Windows.GdiPlus -TypeDefinition @"
using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
public static class RestoredPixels {
    static byte[] Pixels(Bitmap b, out int stride) {
        BitmapData d = b.LockBits(new Rectangle(0, 0, b.Width, b.Height), ImageLockMode.ReadOnly, PixelFormat.Format32bppRgb);
        stride = d.Stride;
        byte[] p = new byte[(long)d.Stride * d.Height];
        Marshal.Copy(d.Scan0, p, 0, p.Length);
        b.UnlockBits(d);
        return p;
    }
    // Mean and largest difference, and the share of pixels over two levels.
    public static double[] Compare(Bitmap a, Bitmap b) {
        if (a.Size != b.Size) return new double[] { 999, 999, 1 };
        int stride;
        byte[] p = Pixels(a, out stride), q = Pixels(b, out stride);
        double sum = 0; int most = 0, over = 0;
        for (int i = 0; i < p.Length; i += 4) {
            int far = 0;
            for (int c = 0; c < 3; c++) { int d = Math.Abs(p[i + c] - q[i + c]); sum += d; far = Math.Max(far, d); }
            most = Math.Max(most, far); if (far > 2) over++;
        }
        return new double[] { sum / (p.Length / 4 * 3), most, over / (p.Length / 4.0) };
    }
}
"@

function Image([string]$path) {
    $file = Get-Item -LiteralPath $path
    $image = [System.Runtime.CompilerServices.RuntimeHelpers]::GetUninitializedObject([AntiDupl.NET.Core.CoreImageInfo])
    $image.path = $file.FullName; $image.size = $file.Length; $image.time = $file.LastWriteTimeUtc.Ticks
    $image.type = 'Jpeg'
    $image
}
function Want([string[]]$paths) { , $restorer.Want([AntiDupl.NET.Core.CoreImageInfo[]]@($paths | ForEach-Object { Image $_ })) }
function Wait-Item($item, [int]$Seconds = 600) {
    $clock = [Diagnostics.Stopwatch]::StartNew()
    while ("$($item.State)" -in 'Waiting', 'Working' -and $clock.Elapsed.TotalSeconds -lt $Seconds) { [Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 5 }
    $clock.Elapsed.TotalSeconds
}

# The runtime's file next to the program is another build of it; loaded too,
# it changes the results without an error.
function Test-OneRuntime {
    $loaded = @((Get-Process -Id $PID).Modules | Where-Object ModuleName -eq 'onnxruntime.dll' | ForEach-Object FileName)
    $loaded.Count -eq 1 -and $loaded[0] -like '*\onnxruntime-directml\*'
}

$owner = New-Object Windows.Forms.Form
[void]$owner.Handle
$core = New-Object AntiDupl.NET.Core.CoreLib $Scratch
$restorer = New-Object AntiDupl.NET.WinForms.JpegRestorer $core, $owner
$script:failed = 0
try {
    if (-not $restorer.Available) { "FAIL not available: no networks in $([AntiDupl.NET.WinForms.NetworkRuntime]::ModelsFolder), or an older core"; exit 1 }
    if ($Processor) { $restorer.GetType().GetField('m_onProcessor', 'NonPublic,Instance').SetValue($restorer, $true) }
    $files = @(Get-ChildItem -LiteralPath $Folder -File | Where-Object Extension -in '.jpg', '.jpeg', '.jfif', '.jpe')
    foreach ($file in $files) {
        $item = (Want $file.FullName)[0]
        $seconds = Wait-Item $item
        $line = '{0} ({1:F2} s{2}): {3}' -f $file.Name, $seconds, $(if ($item.OnProcessor) { ', processor' }), $item.State
        $png = Join-Path $Against ($file.BaseName + '.png')
        if ("$($item.State)" -ne 'Restored') {
            $ok = -not (Test-Path -LiteralPath $png)
            $line += " $($item.Error)"
        } else {
            $largest = @($file, $largest) | Where-Object { $_ } | Sort-Object Length | Select-Object -Last 1
            if ($Out) { $item.Bitmap.Save((Join-Path $Out ($file.BaseName + '.png'))) }
            $line += ", looks like $($item.QualityRead), saved at $($item.QualitySaved), " + $(if ($item.Held) { 'held' } else { 'not held' })
            if (Test-Path -LiteralPath $png) {
                $other = New-Object Drawing.Bitmap $png
                $far = [RestoredPixels]::Compare($item.Bitmap, $other)
                $other.Dispose()
                $times = if ([Math]::Min($item.Bitmap.Width, $item.Bitmap.Height) -lt 150) { 4 } else { 1 }
                $ok = $far[0] -le $times * $Mean -and $far[2] -le $times * $Share
                $line += '; apart {0:F3} on average, {1} at most, over two levels {2:P2} of the pixels' -f [object[]]$far
            } else { $ok = $false; $line += '; no picture to compare with' }
        }
        if (-not $ok) { $script:failed++ }
        '{0} {1}' -f $(if ($ok) { 'ok  ' } else { 'FAIL' }), $line
    }
    if (-not (Test-OneRuntime)) { $script:failed++; 'FAIL another copy of the network runtime is loaded' }
    if (-not $Processor -and $largest) {
        # The largest one again, as a new file to the restorer, dropped once it works.
        $copy = Join-Path $Scratch 'dropped.jpg'
        Copy-Item -LiteralPath $largest.FullName $copy
        $item = (Want $copy)[0]
        while ("$($item.State)" -eq 'Waiting') { Start-Sleep -Milliseconds 1 }
        $start = $item.State
        [void](Want @())
        $seconds = Wait-Item $item 1
        $dropped = $item.State
        $again = (Want $copy)[0]
        [void](Wait-Item $again)
        $ok = "$start" -eq 'Working' -and "$dropped" -eq 'Waiting' -and "$($again.State)" -eq 'Restored'
        if (-not $ok) { $script:failed++ }
        "{0} dropped while {1}: {2}; asked for again: {3}" -f $(if ($ok) { 'ok  ' } else { 'FAIL' }), $start, $dropped, $again.State
    }
} finally {
    $restorer.Dispose(); $core.Dispose(); $owner.Dispose()
}
"$($script:failed) failed"
exit [int]($script:failed -gt 0)
