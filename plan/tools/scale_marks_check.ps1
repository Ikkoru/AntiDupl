<#
Checks the scale marks' rules (T68, T70) in ScaleMarks of a built checkout,
without the GUI: made-up scale checks of pairs (line detail, resdet's
confidence across and down) stored for made-up image infos, each mark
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
function Check($lineDetail, $x, $y) {
    $c = New-Object 'AntiDupl.NET.Core.CoreLib+ScaleCheckResult'
    $c.LineDetail = $lineDetail; $c.NamedX = $x; $c.NamedY = $y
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
$cases = @(
    @('softer lines, resdet nothing', 0.70, 0, 0, $UP, $NONE),
    @('sharp lines, resdet nothing', 0.95, 0, 0, $NONE, $DOWN),
    @('sharp lines, resdet across and down', 0.95, 0.70, 0.65, $UP, $SOURCE),
    @('softer lines, resdet across and down', 0.70, 0.70, 0.65, $UP, $SOURCE),
    @('sharp lines, resdet across only', 0.95, 0.70, 0.30, $NONE, $LIKELY),
    @('softer lines, resdet down only', 0.70, 0, 0.61, $UP, $LIKELY),
    @('resdet just under the bar', 0.95, 0.59, 0.59, $NONE, $DOWN),
    @('not measurable (NaN)', [double]::NaN, 0.9, 0.9, $NONE, $NONE)
)
$i = 0
foreach ($c in $cases) {
    $i++
    $small = Image "small$i" 500 400; $large = Image "large$i" 1000 800
    $marks.Store($small, $large, (Check $c[1] $c[2] $c[3]))
    Expect "$($c[0]): larger" $large $small $c[4]
    Expect "$($c[0]): smaller" $small $large $c[5]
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
ExpectTip 'UP from line detail and resdet' $UP $large (Check 0.70 0.71 0.66) @('0.70', '0.71', '0.66', [Environment]::NewLine)
ExpectTip 'UP from line detail only' $UP $large (Check 0.70 0 0) @('0.70')
ExpectTip 'DOWN' $DOWN $small (Check 0.95 0 0) @('0.95')
ExpectTip 'SOURCE, both axes' $SOURCE $small (Check 0.95 0.70 0.65) @('0.70', '0.65')
ExpectTip 'SOURCE, two copies' $SOURCE (Image 'groupSmall' 500 400) (Check 0.95 0.70 0) @('0.70', ' 2 ')
ExpectTip 'LIKELY' $LIKELY $small (Check 0.95 0.70 0) @('0.70', '0.00')

$core.Dispose()
exit [int]($bad -gt 0)
