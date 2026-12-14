<#
Checks the scale marks' rules (T68, T70) in ScaleMarks of a built checkout,
without the GUI: made-up scale checks of pairs (line detail, resdet's
confidence and the JPEG grid's strength across and down, whether resdet's
size lay on a block echo) stored for made-up image infos, each mark
against what it should be, ok/WRONG per check. Exit 1 on a difference.

The core is loaded (ScaleMarks needs its adScaleCheck export to be on) with
a new scratch folder as its user folder; nothing is decoded or measured.

    pwsh -File scale_marks_check.ps1 <checkout> <new scratch folder>
#>
param([Parameter(Mandatory)][string]$Checkout, [Parameter(Mandatory)][string]$Scratch)
$ErrorActionPreference = 'Stop'
$bin = Join-Path $Checkout 'bin\Release'
New-Item -ItemType Directory -Force $Scratch | Out-Null
# CoreDll loads "AntiDupl.dll" by name, which finds a module already loaded.
[void][System.Runtime.InteropServices.NativeLibrary]::Load((Join-Path $bin 'AntiDupl.dll'))
Add-Type -AssemblyName System.Windows.Forms
Add-Type -Path (Join-Path $bin 'AntiDupl.NET.Core.dll')
Add-Type -Path (Join-Path $bin 'AntiDupl.NET.WinForms.dll')

$core = New-Object AntiDupl.NET.Core.CoreLib -ArgumentList $Scratch
$options = New-Object AntiDupl.NET.WinForms.ResultsOptions
$options.ShowScaleMarks = $true
$marks = New-Object AntiDupl.NET.WinForms.ScaleMarks -ArgumentList $core, $options, (New-Object System.Windows.Forms.Control)
if (-not $marks.Enabled) { 'the core has no adScaleCheck'; exit 1 }

function Image($name, $w, $h) {
    $s = New-Object 'AntiDupl.NET.Core.Original.CoreDll+adImageInfoW'
    $s.path = $name; $s.width = $w; $s.height = $h; $s.size = 1000
    New-Object AntiDupl.NET.Core.CoreImageInfo -ArgumentList ([ref]$s)
}
function Check($lineDetail, $x, $y, $gridX = 0, $gridY = 0, $echoX = $false, $echoY = $false) {
    $c = New-Object 'AntiDupl.NET.Core.CoreLib+ScaleCheckResult'
    $c.LineDetail = $lineDetail; $c.NamedX = $x; $c.NamedY = $y
    $c.GridX = $gridX; $c.GridY = $gridY; $c.EchoX = $echoX; $c.EchoY = $echoY
    $c
}
$UP = [AntiDupl.NET.WinForms.ScaleMarks]::UP; $DOWN = [AntiDupl.NET.WinForms.ScaleMarks]::DOWN
$SOURCE = [AntiDupl.NET.WinForms.ScaleMarks]::SOURCE; $LIKELY = [AntiDupl.NET.WinForms.ScaleMarks]::LIKELY
$NONE = [char]0
$bad = 0
function Expect($label, $image, $other, $want) {
    $check = New-Object 'AntiDupl.NET.Core.CoreLib+ScaleCheckResult'
    $got = $marks.Mark($image, $other, $false, [ref]$check)
    $ok = $got -eq $want
    # Names, not the glyphs: a console in a legacy code page garbles them.
    $show = { param($c) switch ($c) { $UP { 'UP' } $DOWN { 'DOWN' } $SOURCE { 'SOURCE' } $LIKELY { 'LIKELY' } default { 'none' } } }
    '{0,-52} {1,-7} {2}' -f $label, (& $show $got), ($(if ($ok) { 'ok' } else { "WRONG, expected $(& $show $want)" }))
    if (-not $ok) { $script:bad++ }
}

# One pair per case: a smaller image and a larger one twice its size.
# Line detail, resdet across and down, the JPEG grid across and down.
$cases = @(
    @('softer lines, resdet nothing', 0.70, 0, 0, 0, 0, $UP, $NONE),
    @('sharp lines, resdet nothing', 0.95, 0, 0, 0, 0, $NONE, $DOWN),
    @('sharp lines, resdet across and down', 0.95, 0.70, 0.65, 0, 0, $UP, $SOURCE),
    @('softer lines, resdet across and down', 0.70, 0.70, 0.65, 0, 0, $UP, $SOURCE),
    @('sharp lines, resdet across only', 0.95, 0.70, 0.30, 0, 0, $NONE, $LIKELY),
    @('softer lines, resdet down only', 0.70, 0, 0.61, 0, 0, $UP, $LIKELY),
    @('resdet just under the bar', 0.95, 0.59, 0.59, 0, 0, $NONE, $DOWN),
    @('not measurable (NaN)', [double]::NaN, 0.9, 0.9, 9, 9, $NONE, $NONE),
    @('sharp lines, grid across and down', 0.95, 0, 0, 6.0, 5.5, $UP, $SOURCE),
    @('sharp lines, resdet across, grid down', 0.95, 0.65, 0, 0, 5.2, $UP, $SOURCE),
    @('sharp lines, grid across only', 0.95, 0, 0, 7.0, 1.0, $NONE, $LIKELY),
    @('grid just under the bar', 0.95, 0, 0, 4.9, 4.9, $NONE, $DOWN)
)
$i = 0
foreach ($c in $cases) {
    $i++
    $small = Image "small$i" 500 400; $large = Image "large$i" 1000 800
    $marks.Store($small, $large, (Check $c[1] $c[2] $c[3] $c[4] $c[5]))
    Expect "$($c[0]): larger" $large $small $c[6]
    Expect "$($c[0]): smaller" $small $large $c[7]
}

# The size looked for (the whole larger at the smaller's scale) tells a
# crop from a reduction: DOWN only where the larger has 1.21 times its
# area or more. Sharp lines, nothing named.
$scales = @(
    @('crop at the same scale', 1000, 800, $NONE),
    @('crop, larger 1.1 times the area', 953, 763, $NONE),
    @('crop, larger 1.23 times the area', 900, 720, $DOWN),
    @('reduction to half', 500, 400, $DOWN),
    @('crop at a larger scale than the larger', 1500, 1200, $NONE)
)
foreach ($c in $scales) {
    $i++
    $small = Image "small$i" 500 400; $large = Image "large$i" 1000 800
    $check = Check 0.95 0 0
    $check.SourceWidth = $c[1]; $check.SourceHeight = $c[2]
    $marks.Store($small, $large, $check)
    Expect "$($c[0]): larger" $large $small $NONE
    Expect "$($c[0]): smaller" $small $large $c[3]
}

# A group: one smaller image, two larger copies of it, each named on one
# axis: the smaller is a source in both pairs once both are measured.
$small = Image 'groupSmall' 500 400
$a = Image 'groupA' 1000 800; $b = Image 'groupB' 750 600
$marks.Store($small, $a, (Check 0.95 0.70 0))
Expect 'group, one copy measured: smaller' $small $a $LIKELY
$marks.Store($b, $small, (Check 0.95 0 0.62))
Expect 'group, two copies measured: smaller against A' $small $a $SOURCE
Expect 'group, two copies measured: smaller against B' $small $b $SOURCE
# The same larger copy measured again counts once.
$c2 = Image 'groupC' 1000 800
$solo = Image 'soloSmall' 500 400
$marks.Store($solo, $c2, (Check 0.95 0.70 0))
$marks.Store($c2, $solo, (Check 0.95 0.70 0))
Expect 'one copy stored twice: smaller' $solo $c2 $LIKELY

# Each mark's tooltip gives the values it rests on (English strings). The
# English strings are added to the program's list by hand: its Initialize
# would also write the string files beside the running program (pwsh).
$stringsType = [AntiDupl.NET.WinForms.Resources+Strings]
$list = $stringsType.GetField('m_strings', [Reflection.BindingFlags]'NonPublic, Static').GetValue($null)
[void]$list.Add([AntiDupl.NET.WinForms.StringsDefaultEnglish]::Get())
[void]$stringsType::SetCurrent(0)
function ExpectTip($label, $mark, $image, $check, [string[]]$parts) {
    $tip = $marks.ToolTip($mark, $image, $check)
    $missing = @($parts | Where-Object { -not $tip -or -not $tip.Contains($_) })
    '{0,-52} {1}' -f "tooltip: $label", ($(if ($missing.Count -eq 0) { 'ok' } else { "WRONG, no '$($missing -join "', '")' in: $tip" }))
    if ($missing.Count) { $script:bad++ }
}
ExpectTip 'UP from line detail and resdet' $UP $large (Check 0.70 0.71 0.66) @('0.70', '0.71', '0.66', "`n")
ExpectTip 'UP from line detail only' $UP $large (Check 0.70 0 0) @('0.70')
$tip = $marks.ToolTip($UP, $large, (Check 0.95 0.71 0.66))
'{0,-52} {1}' -f 'tooltip: UP from resdet only opens with its reason', $(if ($tip.StartsWith('Most likely') -and $tip.Contains('0.71')) { 'ok' } else { "WRONG: $tip"; $bad++ })
ExpectTip 'DOWN' $DOWN $small (Check 0.95 0 0) @('0.95')
ExpectTip 'SOURCE, both axes' $SOURCE $small (Check 0.95 0.70 0.65) @('0.70', '0.65')
ExpectTip 'SOURCE, two copies' $SOURCE (Image 'groupSmall' 500 400) (Check 0.95 0.70 0) @('0.70', '2 of them')
ExpectTip 'LIKELY' $LIKELY $small (Check 0.95 0.70 0) @('0.70', '0.00')
ExpectTip 'SOURCE from the grid' $SOURCE $small (Check 0.95 0 0 6.0 5.5) @('6.0', '5.5', 'blocks of a JPEG')
ExpectTip 'SOURCE on a block echo' $SOURCE $small (Check 0.95 0.76 0.80 0 0 $true $false) @('0.76', '0.80', 'own 8-pixel blocks', 'from 0.75')
ExpectTip 'no echo note when not named' $SOURCE $small (Check 0.95 0.72 0.75 0 0 $false $false) @('0.72')
$sized = Check 0.95 0.72 0.75
$sized.SourceWidth = 812.4; $sized.SourceHeight = 600
ExpectTip 'size looked for' $SOURCE $small $sized @("812 $([char]0xD7) 600")
$tip = $marks.ToolTip($SOURCE, $small, (Check 0.95 0.72 0.75 0 0 $false $false))
if ($tip.Contains('own 8-pixel blocks')) { 'tooltip: echo note shown without an echo         WRONG'; $bad++ }
else { '{0,-52} ok' -f 'tooltip: no echo note without an echo' }

# Broken into short lines, a list item's later lines indented under it:
# a tooltip is as wide as its longest line.
$all = Check 0.70 0.76 0.80 6.0 5.5 $true $true
$all.SourceWidth = 812.4; $all.SourceHeight = 600
$tips = @($marks.ToolTip($UP, $large, $all), $marks.ToolTip($DOWN, $small, (Check 0.95 0 0)),
    $marks.ToolTip($SOURCE, $small, $all), $marks.ToolTip($LIKELY, $small, (Check 0.95 0.70 0)),
    [AntiDupl.NET.WinForms.Resources+Strings]::Current.ImagePreviewPanel_Quality_ToolTip_Text)
$long = @($tips | ForEach-Object { $_ -split "`n" } | Where-Object { $_.Length -gt 76 })
'{0,-52} {1}' -f 'tooltip: no line over 76 characters', $(if ($long.Count -eq 0) { 'ok' } else { "WRONG: $($long -join ' | ')" })
if ($long.Count) { $bad++ }
$indented = $marks.ToolTip($SOURCE, $small, $all).Contains("`n  (the whole larger picture")
'{0,-52} {1}' -f 'tooltip: a list item continued indented', $(if ($indented) { 'ok' } else { 'WRONG'; $bad++ })

# The whole results list measured in the background, with its progress: a
# real pair (a drawing and its half-size copy, written to the scratch
# folder), a pair of one size (never measured) and a pair measured before.
Add-Type -AssemblyName System.Drawing
function Drawing($path, $w, $h) {
    $bmp = New-Object System.Drawing.Bitmap $w, $h
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.Clear([System.Drawing.Color]::White)
    $pen = New-Object System.Drawing.Pen ([System.Drawing.Color]::Black), ([float]($w / 200))
    for ($i = 1; $i -lt 12; $i++) { $g.DrawLine($pen, $i * $w / 12, 0, $w - $i * $w / 24, $h) }
    $g.Dispose(); $bmp.Save($path, [System.Drawing.Imaging.ImageFormat]::Png); $bmp.Dispose()
    $path
}
function Result($first, $second) {
    $r = [System.Runtime.CompilerServices.RuntimeHelpers]::GetUninitializedObject([AntiDupl.NET.Core.CoreResult])
    $r.type = [AntiDupl.NET.Core.Original.CoreDll+ResultType]::DuplImagePair
    $r.first = $first; $r.second = $second
    $r
}
$bigPath = Drawing (Join-Path $Scratch 'queue-big.png') 2400 1800
$halfPath = Drawing (Join-Path $Scratch 'queue-half.png') 1200 900
$qBig = Image $bigPath 2400 1800; $qHalf = Image $halfPath 1200 900
$qSame1 = Image 'same1' 800 600; $qSame2 = Image 'same2' 800 600
$qDone1 = Image 'done1' 500 400; $qDone2 = Image 'done2' 1000 800
$marks.Store($qDone1, $qDone2, (Check 0.95 0 0))
[AntiDupl.NET.Core.CoreResult[]]$list = @((Result $qBig $qHalf), (Result $qSame1 $qSame2), (Result $qDone1 $qDone2))
$marks.Queue($list)
$text = $marks.ProgressCounts()
$pending = $marks.Pending($qBig, $qHalf)
'{0,-52} {1}' -f 'queue: progress while measuring', $(if ($text -and $text.StartsWith('1 of 2 ') -and $marks.ProgressText($false) -eq '50 %' -and $pending) { 'ok' } else { "WRONG: '$text', pending $pending"; $bad++ })
# The list queued again (as after a deletion) while its pair is measured.
$marks.Queue($list)
$text = $marks.ProgressCounts()
$pending = $marks.Pending($qBig, $qHalf)
'{0,-52} {1}' -f 'queue: queued again while measuring', $(if ($text -and $text.StartsWith('1 of 2 ') -and $pending) { 'ok' } else { "WRONG: '$text', pending $pending"; $bad++ })
$deadline = (Get-Date).AddSeconds(30)
$d = 0; $t = 0; $left = $null
while ($marks.Progress([ref]$d, [ref]$t, [ref]$left) -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 100 }
$measured = New-Object 'AntiDupl.NET.Core.CoreLib+ScaleCheckResult'
$got = $marks.TryGet($qBig, $qHalf, [ref]$measured)
$ok = $got -and -not [double]::IsNaN($measured.LineDetail) -and $d -eq 2 -and $t -eq 2 -and -not $marks.Pending($qBig, $qHalf) -and $null -eq $marks.ProgressText($false)
'{0,-52} {1}' -f 'queue: the list measured, progress gone', $(if ($ok) { "ok (line detail $([Math]::Round($measured.LineDetail, 2)))" } else { "WRONG: measured $got, $d of $t, text '$($marks.ProgressText($false))'"; $bad++ })
$marks.Queue([AntiDupl.NET.Core.CoreResult[]]@())
'{0,-52} {1}' -f 'queue: an empty list shows no progress', $(if ($null -eq $marks.ProgressText($true)) { 'ok' } else { 'WRONG'; $bad++ })

$core.Dispose()
exit [int]($bad -gt 0)
