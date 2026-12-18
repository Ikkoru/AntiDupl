# Whether the two animations of a pair play in step in the running program:
# the pair of make_animation_pair.py (a small and a large GIF of the same
# frames, each frame's middle a colour of its own) is searched, and the main
# window is pictured again and again (PrintWindow, both panels in one
# picture); each picture gives the frame each panel shows, by that colour.
# Passes when both panels show the same frame in at least -MinShare of the
# pictures and the animation went through at least half its frames.
# Prints the share of each frame offset (second panel's frame minus the
# first's), then PASS or FAIL.
#   pwsh -File ui_animation_sync_check.ps1 -Exe <bin\Release\AntiDupl.NET.WinForms.exe> -s <new scratch folder> -Folder <the pair's folder>
# Pairs worth checking (make_animation_pair.py):
# * --small 1500 --large 3000 --frames 60 --block 12 --delay 20: large files
#   with fast frames, on which a build that plays each picture on its own
#   clock drifts apart;
# * --large 2000: frames decoded in advance, the second panel painted a
#   moment after the first unless the two are painted as one picture;
# * --large 4000 --delay 200: too large to keep decoded, so each frame is
#   selected in the picture while it plays.
# -PrintFlags 0 asks the program to paint into the picture (WM_PRINT): what
# its panels hold, rather than what the screen shows (2, the default).
# -Shot saves one picture of the window, taken before the counting.
param([string]$Exe, [string]$s, [string]$Folder, [int]$Seconds = 8, [int]$Frames = 12,
    [double]$MinShare = 0.9, [int]$SettleSeconds = 10, [string]$Shot, [uint32]$PrintFlags = 2)
. (Join-Path $PSScriptRoot 'ui_automation.ps1')
Add-Type -ErrorAction Stop -ReferencedAssemblies System.Drawing.Common, System.Drawing.Primitives, System.Private.Windows.GdiPlus, System.Private.Windows.Core, System.Collections, System.Runtime.InteropServices -TypeDefinition @"
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
public static class AdAnimationSample {
    [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr h, IntPtr dc, uint f);
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out RECT r);
    [StructLayout(LayoutKind.Sequential)] struct RECT { public int L, T, R, B; }
    // The colour index shown by the first (left or top) and the second
    // panel, -1 where none is found. Colours are matched within 6 per
    // channel: the patch's edges blend with the noise when scaled.
    public static int[] Sample(IntPtr h, int[] colours, uint flags) {
        RECT r; GetWindowRect(h, out r);
        using (Bitmap bmp = new Bitmap(r.R - r.L, r.B - r.T, PixelFormat.Format32bppArgb)) {
            using (Graphics g = Graphics.FromImage(bmp)) {
                IntPtr dc = g.GetHdc(); PrintWindow(h, dc, flags); g.ReleaseHdc(dc);
            }
            BitmapData d = bmp.LockBits(new Rectangle(0, 0, bmp.Width, bmp.Height), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
            int[] px = new int[d.Stride / 4 * bmp.Height];
            Marshal.Copy(d.Scan0, px, 0, px.Length);
            bmp.UnlockBits(d);
            int w = d.Stride / 4;
            var hits = new List<int[]>();
            int x0 = int.MaxValue, y0 = int.MaxValue, x1 = -1, y1 = -1;
            for (int y = 0; y < bmp.Height; y += 2)
                for (int x = 0; x < bmp.Width; x += 2) {
                    int p = px[y * w + x];
                    int cr = (p >> 16) & 255, cg = (p >> 8) & 255, cb = p & 255;
                    for (int k = 0; k < colours.Length; k++) {
                        int c = colours[k];
                        if (Math.Abs(cr - ((c >> 16) & 255)) <= 6 && Math.Abs(cg - ((c >> 8) & 255)) <= 6 && Math.Abs(cb - (c & 255)) <= 6) {
                            hits.Add(new int[] { x, y, k });
                            x0 = Math.Min(x0, x); y0 = Math.Min(y0, y); x1 = Math.Max(x1, x); y1 = Math.Max(y1, y);
                            break;
                        }
                    }
                }
            int[] result = { -1, -1 };
            if (hits.Count == 0) return result;
            bool across = x1 - x0 >= y1 - y0;
            int middle = across ? (x0 + x1) / 2 : (y0 + y1) / 2;
            var counts = new int[2, colours.Length];
            foreach (int[] hit in hits) counts[(across ? hit[0] : hit[1]) <= middle ? 0 : 1, hit[2]]++;
            for (int half = 0; half < 2; half++) {
                int best = 0;
                for (int k = 0; k < colours.Length; k++)
                    if (counts[half, k] > best) { best = counts[half, k]; result[half] = k; }
                if (best < 20) result[half] = -1;
            }
            return result;
        }
    }
}
"@
# make_animation_pair.py's COLOURS, as 0xRRGGBB.
$colours = [int[]]@(0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00, 0xFF00FF, 0x00FFFF,
    0xFF8000, 0x8000FF, 0x00FF80, 0xFF0080, 0x80FF00, 0x0080FF)[0..($Frames - 1)]

try {
    # A first start writes the settings: the pictures side by side, each
    # stretched to its panel, so that both colour squares are large.
    $p, $main = Start-AdBuild $Exe $s
    Stop-AdBuild $p $main
    $options = Join-Path $s 'options.xml'
    $x = [IO.File]::ReadAllText($options)
    foreach ($k in @{ viewMode = 'HorizontalPairTable'; ProportionalImageSize = 'false'; StretchSmallImages = 'true' }.GetEnumerator()) {
        if ($x -cnotmatch "<$($k.Key)>") { throw "no <$($k.Key)> in $options" }
        $x = $x -creplace "<$($k.Key)>[^<]*</$($k.Key)>", "<$($k.Key)>$($k.Value)</$($k.Key)>"
    }
    [IO.File]::WriteAllText($options, $x)
    $p = Start-Process -FilePath $Exe -ArgumentList '-s', "`"$s`"", '-search', "`"$Folder`"", '-start' -PassThru
    $script:AdStarted.Add($p)
    $deadline = (Get-Date).AddSeconds(40); $main = $null
    while (-not $main -and (Get-Date) -lt $deadline) {
        Start-Sleep -Seconds 1
        try {
            $main = @(Get-AdWindows $p) |
                Where-Object { $_.FindFirst($TS::Children, (New-AdCondition $AE::ControlTypeProperty $CT::ToolBar)) } | Select-Object -First 1
        } catch {}
    }
    if (-not $main) { throw "main window not found" }
    $h = [IntPtr]$main.Current.NativeWindowHandle
    # The window can't be maximized while the search's progress window is up.
    $deadline = (Get-Date).AddSeconds(40)
    while ($true) {
        try { Expand-AdWindow $main; break } catch { if ((Get-Date) -gt $deadline) { throw } Start-Sleep -Seconds 1 }
    }
    Start-Sleep -Seconds $SettleSeconds
    if ($Shot) { Save-AdWindowPicture $main $Shot }

    $offsets = @{}; $seen = @{}; $n = 0; $missing = 0
    $watch = [Diagnostics.Stopwatch]::StartNew()
    while ($watch.Elapsed.TotalSeconds -lt $Seconds) {
        $r = [AdAnimationSample]::Sample($h, $colours, $PrintFlags)
        $n++
        if ($r[0] -lt 0 -or $r[1] -lt 0) { $missing++; continue }
        $d = (($r[1] - $r[0]) % $Frames + $Frames) % $Frames
        if ($d -gt $Frames / 2) { $d -= $Frames }
        $offsets[$d] = 1 + [int]$offsets[$d]
        $seen[$r[0]] = $true
    }
    $found = $n - $missing
    "$n pictures, $missing without both panels' frame, frames seen in the first panel: $($seen.Count) of $Frames"
    foreach ($d in $offsets.Keys | Sort-Object) { "offset {0,3}: {1:P0}" -f $d, ($offsets[$d] / [Math]::Max(1, $found)) }
    $share = [int]$offsets[0] / [Math]::Max(1, $found)
    $ok = $found -ge 0.9 * $n -and $seen.Count -ge $Frames / 2 -and $share -ge $MinShare
    Stop-AdBuild $p $main
    if ($ok) { 'PASS' } else { 'FAIL' }
} finally {
    Stop-AdStrays
}
