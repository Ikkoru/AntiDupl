# "Show JPEGs restored" in the running program, in a new scratch settings
# folder (PowerShell 7). -Pictures is a folder of pictures, at least four,
# of 620 x 620 px or more: pairs are made of them (a JPEG and a stronger one;
# a JPEG and a PNG; two grey JPEGs; two large JPEGs; two with an edit). What a panel shows is
# judged by finding a picture in a capture of the window pixel for pixel:
# all pairs but the large one are small enough to be drawn unscaled. The restored
# pictures looked for are those JpegRestorer makes in this process (checked
# against Python's by jpeg_restorer_check.ps1). One line per check, PASS or
# FAIL:
# (0) the pictures looked for were made with one copy of the network runtime;
# (1) off at first: the files as they are, no word of restoring;
# (2) Ctrl+R: both panels show the restored pictures and say so;
# (3) the next pair: its JPEG restored, its PNG as it is;
# (4) the grey pair;
# (5) the large pair says it is being restored, and can be left at once:
#     the pair before it is shown restored again;
# (6) the tool bar's button turns it off: the files again;
# (7) the choice is kept over a restart, and the program closes at once
#     while a large picture is being worked on;
# (8) a file being restored can be deleted;
# (9) with the differences highlighted, an edited pair's frames are in the
#     same places over the restored pictures as over the files;
# (10) without the networks' files: no button, the menu item is grey, the key
#     does nothing.
#   ui_restore_check.ps1 -Bin <bin\Release> -s <new scratch folder> -Pictures <folder> [-Picture <png>]
param([string]$Bin, [string]$s, [string]$Pictures, [string]$Picture)
. (Join-Path $PSScriptRoot 'ui_automation.ps1')
$Bin = (Resolve-Path -LiteralPath $Bin).Path.TrimEnd('\') + '\'
$Exe = $Bin + 'AntiDupl.NET.WinForms.exe'
[AppContext]::SetData('APP_CONTEXT_BASE_DIRECTORY', $Bin)
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type -ErrorAction Stop -ReferencedAssemblies System.Drawing.Common, System.Drawing.Primitives, System.Runtime, System.Memory, System.Collections, System.Private.Windows.GdiPlus, System.Private.Windows.Core -TypeDefinition @"
using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
public static class AdFind {
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, IntPtr p);
    [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
    [DllImport("user32.dll")] static extern bool AttachThreadInput(uint a, uint b, bool attach);
    [DllImport("user32.dll")] static extern bool GetKeyboardState(byte[] s);
    [DllImport("user32.dll")] static extern bool SetKeyboardState(byte[] s);
    [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
    // A key with Ctrl held: a posted message alone carries no modifier.
    public static void Control(IntPtr h, int key) {
        uint own = GetCurrentThreadId(), other = GetWindowThreadProcessId(h, IntPtr.Zero);
        if (!AttachThreadInput(own, other, true)) throw new InvalidOperationException("no shared input");
        byte[] state = new byte[256];
        try {
            GetKeyboardState(state);
            byte before = state[0x11];
            state[0x11] = 0x80; SetKeyboardState(state);
            SendMessage(h, 0x0100, (IntPtr)0x11, (IntPtr)1);
            SendMessage(h, 0x0100, (IntPtr)key, (IntPtr)1);
            SendMessage(h, 0x0101, (IntPtr)key, (IntPtr)1);
            state[0x11] = before; SetKeyboardState(state);
            SendMessage(h, 0x0101, (IntPtr)0x11, (IntPtr)1);
        } finally { AttachThreadInput(own, other, false); }
    }
    static int[] Pixels(Bitmap b) {
        BitmapData d = b.LockBits(new Rectangle(0, 0, b.Width, b.Height), ImageLockMode.ReadOnly, PixelFormat.Format32bppRgb);
        int[] p = new int[b.Width * b.Height];
        Marshal.Copy(d.Scan0, p, 0, p.Length);
        b.UnlockBits(d);
        for (int i = 0; i < p.Length; i++) p[i] &= 0xFFFFFF;
        return p;
    }
    // The red frames: where rows of at least 20 red pixels are, as "x,y,length".
    public static string[] RedRows(string path) {
        using (Bitmap b = new Bitmap(path)) {
            int[] p = Pixels(b);
            var rows = new System.Collections.Generic.List<string>();
            for (int y = 0; y < b.Height; y++)
                for (int x = 0, run = 0; x <= b.Width; x++) {
                    if (x < b.Width && p[y * b.Width + x] == 0xFF0000) { run++; continue; }
                    if (run >= 20) rows.Add((x - run) + "," + y + "," + run);
                    run = 0;
                }
            return rows.ToArray();
        }
    }
    // Whether part is in whole, unscaled and pixel for pixel. Windows gives
    // one colour, (13, 11, 12), as transparent black in a capture of any
    // window, so a picture with a single such pixel would never be found:
    // that colour counts as black in both.
    public static bool Contains(Bitmap whole, Bitmap part) {
        int[] w = Pixels(whole), p = Pixels(part);
        foreach (int[] a in new[] { w, p })
            for (int i = 0; i < a.Length; i++) if (a[i] == 0x0D0B0C) a[i] = 0;
        for (int y = 0; y <= whole.Height - part.Height; y++)
            for (int x = 0; x <= whole.Width - part.Width; x++) {
                if (w[y * whole.Width + x] != p[0] || w[(y + part.Height - 1) * whole.Width + x + part.Width - 1] != p[p.Length - 1]) continue;
                bool same = true;
                for (int i = 0; same && i < part.Height; i++)
                    same = new ReadOnlySpan<int>(w, (y + i) * whole.Width + x, part.Width).SequenceEqual(new ReadOnlySpan<int>(p, i * part.Width, part.Width));
                if (same) return true;
            }
        return false;
    }
}
"@

function Say([bool]$ok, [string]$text) { "{0} {1}" -f $(if ($ok) { 'PASS' } else { 'FAIL' }), $text }

# --- the pairs
function Save-Jpeg($bitmap, [string]$path, [int]$quality) {
    $codec = [Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() | Where-Object MimeType -eq 'image/jpeg'
    $options = New-Object Drawing.Imaging.EncoderParameters 1
    $options.Param[0] = New-Object Drawing.Imaging.EncoderParameter ([Drawing.Imaging.Encoder]::Quality), ([long]$quality)
    $bitmap.Save($path, $codec, $options)
}
function Part([string]$path, [int]$width, [int]$height, [int]$times = 1) {
    $source = New-Object Drawing.Bitmap $path
    $bitmap = New-Object Drawing.Bitmap ($width * $times), ($height * $times)
    $g = [Drawing.Graphics]::FromImage($bitmap)
    $g.InterpolationMode = 'HighQualityBicubic'
    $g.DrawImage($source, (New-Object Drawing.Rectangle 0, 0, $bitmap.Width, $bitmap.Height), (New-Object Drawing.Rectangle 10, 10, (2 * $width), (2 * $height)), 'Pixel')
    $g.Dispose(); $source.Dispose()
    $bitmap
}

# --- the program
function Get-Main($p) { @(Get-AdWindows $p) | Where-Object { $_.FindFirst($TS::Children, (New-AdCondition $AE::ControlTypeProperty $CT::ToolBar)) } | Select-Object -First 1 }
function Read-Log { @(Get-Content -LiteralPath (Join-Path $s 'decisions.jsonl') -Encoding utf8 -ErrorAction SilentlyContinue | ForEach-Object { $_ | ConvertFrom-Json }) }
function Start-Search {
    $script:p, $script:main, $null = Start-AdSearch $Exe $s $images
    Expand-AdWindow $main
    $script:grid = $main.FindFirst($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::DataGrid))
    $script:h = [IntPtr]$grid.Current.NativeWindowHandle
}
# The words on the panels; the pair shown is told by the files' names.
function Get-Words { @($main.FindAll($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::Text)) | ForEach-Object { $_.Current.Name }) }
function Get-Restoring { @(Get-Words | Where-Object { $_ -match '^(restored|restoring \d+ %|as it is)$' }) }
# Once no picture is being restored; the words themselves can come late.
function Wait-Restored([int]$Seconds = 40) {
    $clock = [Diagnostics.Stopwatch]::StartNew()
    do { Start-Sleep -Milliseconds 150; $words = Get-Restoring } while ($clock.Elapsed.TotalSeconds -lt $(if ($words.Count) { $Seconds } else { 3 }) -and (-not $words.Count -or $words -match 'restoring'))
    Start-Sleep -Milliseconds 300
    , (Get-Restoring)
}
# The words once they say a picture is being restored.
function Wait-Restoring { Wait-AdUntil { $words = Get-Restoring; if ($words -match 'restoring') { , $words } } 3 50 }
function Show-Pair([string]$name) {
    [AdUiNative]::PostMessage($h, 0x0100, [IntPtr]0x24, [IntPtr]1) | Out-Null # Home
    for ($i = 1; $i -lt 10; $i++) {
        # The status bar counts the rows from 1.
        if (-not (Wait-AdUntil { $main.FindFirst($TS::Descendants, (New-AdCondition $AE::NameProperty "Current: $i")) } 3 50)) { break }
        Start-Sleep -Milliseconds 100
        if (@(Get-Words | Where-Object { $_ -like "*\$name*" }).Count) { Start-Sleep -Milliseconds 300; return }
        [AdUiNative]::PostMessage($h, 0x0100, [IntPtr]0x28, [IntPtr]1) | Out-Null # Down
    }
    throw "no pair '$name' in the list"
}
$script:shots = 0
function Shown($pictures) {
    $script:shots++
    $path = Join-Path $s "shot$($script:shots).png"
    Save-AdWindowPicture $main $path
    $whole = New-Object Drawing.Bitmap $path
    $found = @($pictures | ForEach-Object { [AdFind]::Contains($whole, $_) })
    $whole.Dispose()
    , $found
}
# The preview's tool bar stands upright, and one of its buttons stays pressed.
function Get-RestoreButton {
    foreach ($bar in @($main.FindAll($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::ToolBar)))) {
        $box = $bar.Current.BoundingRectangle
        if ($box.Height -le $box.Width) { continue }
        $button = $bar.FindFirst($TS::Children, (New-AdCondition $AE::ControlTypeProperty $CT::CheckBox))
        if ($button) { return [pscustomobject]@{ Bar = $bar; Button = $button } }
    }
}

$colour = $Bin + 'models\fbcnn_color.onnx'
$aside = $Bin + 'models\fbcnn_color.aside'
try {
    New-Item -ItemType Directory -Path $s | Out-Null
    $images = (New-Item -ItemType Directory -Path (Join-Path $s 'images')).FullName
    $sources = @(Get-ChildItem -LiteralPath $Pictures -File | Sort-Object Name | Select-Object -First 4)
    $one = Part $sources[0].FullName 300 280; Save-Jpeg $one "$images\one a.jpg" 60; Save-Jpeg $one "$images\one b.jpg" 25
    $two = Part $sources[1].FullName 290 270; Save-Jpeg $two "$images\two a.jpg" 35; $two.Save("$images\two b.png")
    $three = Part $sources[2].FullName 300 260
    $grey = $three.Clone((New-Object Drawing.Rectangle 0, 0, 300, 260), 'Format24bppRgb')
    foreach ($q in 50, 20) {
        $name = if ($q -eq 50) { 'three a.jpg' } else { 'three b.jpg' }
        # GDI+ writes no one-component JPEG: ImageSharp isn't here, so WPF's encoder does.
        Add-Type -AssemblyName PresentationCore, WindowsBase
        $grey.Save("$s\grey.png")
        $frame = [Windows.Media.Imaging.BitmapFrame]::Create([uri]"$s\grey.png", 'None', 'OnLoad')
        $converted = New-Object Windows.Media.Imaging.FormatConvertedBitmap $frame, ([Windows.Media.PixelFormats]::Gray8), $null, 0
        $encoder = New-Object Windows.Media.Imaging.JpegBitmapEncoder; $encoder.QualityLevel = $q
        $encoder.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($converted))
        $stream = [IO.File]::Create("$images\$name"); $encoder.Save($stream); $stream.Dispose()
    }
    $four = Part $sources[3].FullName 300 290 15; Save-Jpeg $four "$images\four a.jpg" 70; Save-Jpeg $four "$images\four b.jpg" 40

    $five = Part $sources[0].FullName 280 290; $five.RotateFlip('RotateNoneFlipXY'); Save-Jpeg $five "$images\five a.jpg" 80
    $g = [Drawing.Graphics]::FromImage($five); $g.FillRectangle([Drawing.Brushes]::Green, 90, 100, 60, 50); $g.Dispose(); Save-Jpeg $five "$images\five b.jpg" 80

    # The restored pictures to look for.
    [void][System.Runtime.InteropServices.NativeLibrary]::Load($Bin + 'AntiDupl.dll')
    foreach ($name in 'Microsoft.ML.OnnxRuntime', 'AntiDupl.NET.Core', 'AntiDupl.NET.WinForms') { [void][Reflection.Assembly]::LoadFrom($Bin + $name + '.dll') }
    $owner = New-Object Windows.Forms.Form; [void]$owner.Handle
    $core = New-Object AntiDupl.NET.Core.CoreLib $s
    $restorer = New-Object AntiDupl.NET.WinForms.JpegRestorer $core, $owner
    $plain, $restored = @{}, @{}
    foreach ($name in 'one a.jpg', 'one b.jpg', 'two a.jpg', 'two b.png', 'three a.jpg', 'three b.jpg') {
        $bitmap = New-Object Drawing.Bitmap "$images\$name"
        $plain[$name] = $bitmap
        if ($name -like '*.jpg') {
            $image = [System.Runtime.CompilerServices.RuntimeHelpers]::GetUninitializedObject([AntiDupl.NET.Core.CoreImageInfo])
            $image.path = "$images\$name"; $image.type = 'Jpeg'
            $item = $restorer.Want([AntiDupl.NET.Core.CoreImageInfo[]]@($image))[0]
            while ("$($item.State)" -in 'Waiting', 'Working') { [Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 5 }
            if ("$($item.State)" -ne 'Restored') { throw "$name was not restored: $($item.State) $($item.Error)" }
            $restored[$name] = $item.Bitmap.Clone()
        }
    }
    $restorer.Dispose(); $core.Dispose(); $owner.Dispose()
    # The runtime's file next to the program is another build of it; loaded
    # too, it changes the results without an error.
    $loaded = @((Get-Process -Id $PID).Modules | Where-Object ModuleName -eq 'onnxruntime.dll' | ForEach-Object FileName)
    Say ($loaded.Count -eq 1 -and $loaded[0] -like '*\onnxruntime-directml\*') "(0) one copy of the network runtime: $(($loaded | ForEach-Object { $_.Substring($Bin.Length) }) -join ', ')"

    Initialize-AdSettings $Exe $s
    Copy-AdFreshSettings $Exe $s
    $profile = Get-ChildItem -LiteralPath $s -Recurse -Filter default.xml | Select-Object -First 1
    $x = [xml](Get-Content -LiteralPath $profile.FullName -Raw -Encoding utf8)
    foreach ($name in 'algorithmComparing', 'AlgorithmComparing') { $x.SelectSingleNode("//compareOptions/$name").InnerText = 'SSIM' }
    foreach ($name in 'thresholdDifference', 'ThresholdDifference') { $x.SelectSingleNode("//compareOptions/$name").InnerText = '40' }
    $x.Save($profile.FullName)
    $options = Join-Path $s 'options.xml'
    $x = [xml](Get-Content -LiteralPath $options -Raw -Encoding utf8)
    foreach ($node in @($x.SelectNodes('//*[translate(local-name(), "ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")="stretchsmallimages" or translate(local-name(), "ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")="proportionalimagesize"]'))) { $node.InnerText = 'false' }
    # On in new settings, where its frames would cover the pictures looked
    # for; (9) turns it on.
    foreach ($node in @($x.SelectNodes('//HighlightDifference'))) { $node.InnerText = 'false' }
    # Room for the pictures beside the list.
    foreach ($name in 'splitterDistanceVerticalMaximized', 'splitterDistanceVerticalNormal') { $x.SelectSingleNode("//$name").InnerText = '1000' }
    $x.Save($options)

    Start-Search
    Show-Pair 'one a.jpg'
    $files = $plain['one a.jpg'], $plain['one b.jpg']; $clean = $restored['one a.jpg'], $restored['one b.jpg']
    $a = Shown ($files + $clean)
    $words = Get-Restoring
    Say (($a -join ' ') -eq 'True True False False' -and -not $words.Count) "(1) off: files shown $($a[0..1] -join ', '), restored shown $($a[2..3] -join ', '), words '$($words -join ', ')'"

    [AdFind]::Control($h, 0x52)
    $words = Wait-Restored
    $a = Shown ($files + $clean)
    if ($Picture) { Save-AdWindowPicture $main $Picture }
    Say (($a -join ' ') -eq 'False False True True' -and ($words -join ' ') -eq 'restored restored') "(2) Ctrl+R: files shown $($a[0..1] -join ', '), restored shown $($a[2..3] -join ', '), words '$($words -join ', ')'"

    Show-Pair 'two a.jpg'
    $words = Wait-Restored
    $a = Shown ($plain['two a.jpg'], $restored['two a.jpg'], $plain['two b.png'])
    Say (($a -join ' ') -eq 'False True True' -and ($words | Sort-Object | Join-String -Separator ' ') -eq 'as it is restored') "(3) JPEG and PNG: the JPEG as it is $($a[0]), restored $($a[1]), the PNG $($a[2]), words '$($words -join ', ')'"

    Show-Pair 'three a.jpg'
    $words = Wait-Restored
    $a = Shown ($restored['three a.jpg'], $restored['three b.jpg'])
    Say (($a -join ' ') -eq 'True True' -and ($words -join ' ') -eq 'restored restored') "(4) grey: restored shown $($a -join ', '), words '$($words -join ', ')'"

    Show-Pair 'four a.jpg'
    $words = @(Wait-Restoring)
    Show-Pair 'one a.jpg'
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $then = Wait-Restored
    $a = Shown $clean
    Say ($words -match 'restoring' -and ($a -join ' ') -eq 'True True' -and $clock.Elapsed.TotalSeconds -lt 5) "(5) the large pair: '$($words -join ', ')'; back to the first: '$($then -join ', ')', shown $($a -join ', ') after $([int]$clock.ElapsedMilliseconds) ms"

    $button = Get-RestoreButton
    if ($button) { Send-AdClick $button.Button $button.Bar; Start-Sleep -Seconds 1 }
    $a = Shown ($files + $clean)
    Say ($button -and ($a -join ' ') -eq 'True True False False' -and -not (Get-Restoring).Count) "(6) the button (found: $([bool]$button)): files shown $($a[0..1] -join ', '), restored shown $($a[2..3] -join ', ')"

    [AdFind]::Control($h, 0x52)
    Start-Sleep -Milliseconds 500
    Stop-AdBuild $p $main
    Start-Search
    Show-Pair 'four a.jpg'
    $words = @(Wait-Restoring)
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $closed = Stop-AdBuild $p $main
    Say ($words -match 'restoring' -and -not $closed -and $p.ExitCode -eq 0 -and $clock.Elapsed.TotalSeconds -lt 8) "(7) started again: '$($words -join ', ')'; closed in $([int]$clock.ElapsedMilliseconds) ms, exit code $($p.ExitCode) $closed"

    Start-Search
    Show-Pair 'four a.jpg'
    $words = @(Wait-Restoring)
    $gone = try { [IO.File]::Delete("$images\four a.jpg"); -not (Test-Path -LiteralPath "$images\four a.jpg") } catch { $_.Exception.Message }
    $after = Wait-Restored
    Say ($words -match 'restoring' -and $gone -eq $true -and -not $p.HasExited) "(8) deleted while '$($words -join ', ')': $gone; then '$($after -join ', ')'"
    Stop-AdBuild $p $main

    $x = [xml](Get-Content -LiteralPath $options -Raw -Encoding utf8)
    foreach ($node in @($x.SelectNodes('//HighlightDifference'))) { $node.InnerText = 'true' }
    $x.Save($options)
    Start-Search
    Show-Pair 'five a.jpg'
    $words = Wait-Restored
    Start-Sleep -Seconds 1
    [void](Shown @()); $over = [AdFind]::RedRows((Join-Path $s "shot$($script:shots).png"))
    [AdFind]::Control($h, 0x52)
    Start-Sleep -Seconds 1
    [void](Shown @()); $plainly = [AdFind]::RedRows((Join-Path $s "shot$($script:shots).png"))
    $same = ($over -join ' ') -eq ($plainly -join ' ')
    Say (($words -join ' ') -eq 'restored restored' -and $plainly.Count -ge 4 -and $same) "(9) frames: $($plainly.Count) red rows over the files, $($over.Count) over the restored pictures, in the same places: $same"
    Stop-AdBuild $p $main

    # Off again: the frames would cover the files looked for.
    $x = [xml](Get-Content -LiteralPath $options -Raw -Encoding utf8)
    foreach ($node in @($x.SelectNodes('//HighlightDifference'))) { $node.InnerText = 'false' }
    $x.Save($options)
    Move-Item -LiteralPath $colour -Destination $aside
    Start-Search
    Show-Pair 'one a.jpg'
    $button = Get-RestoreButton
    [AdFind]::Control($h, 0x52)
    Start-Sleep -Seconds 1
    $a = Shown $files
    $menu = $main.FindFirst($TS::Descendants, (New-Object Windows.Automation.AndCondition((New-AdCondition $AE::ControlTypeProperty $CT::MenuItem), (New-AdCondition $AE::NameProperty 'View'))))
    # Opened again when the entry doesn't show: in a program that isn't in
    # front a menu often closes on its own.
    foreach ($try in 1..5) {
        $menu.GetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern).Expand()
        $entry = Wait-AdUntil {
            @(Get-AdWindows $p | ForEach-Object { $_.FindAll($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::MenuItem)) }) |
                Where-Object { $_.Current.Name -like 'Show JPEGs restored*' } | Select-Object -First 1
        } 2
        if ($entry) { break }
    }
    Say (-not $button -and $entry -and -not $entry.Current.IsEnabled -and ($a -join ' ') -eq 'True True' -and -not (Get-Restoring).Count) "(10) no networks: button $([bool]$button), menu '$($entry.Current.Name)' enabled $($entry.Current.IsEnabled), files shown $($a -join ', ')"
    $menu.GetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern).Collapse()
    Stop-AdBuild $p $main
} finally {
    if (Test-Path -LiteralPath $aside) { Move-Item -LiteralPath $aside -Destination $colour }
    Stop-AdStrays
}
