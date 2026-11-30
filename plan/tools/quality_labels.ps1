<#
Checks the Quality column's labels and the red-marking rule of a built
checkout (T68), in CoreImageInfo, without the GUI: image infos built
from the C# struct, each label against what it should read.
Exit 1 on a difference.

    pwsh -File quality_labels.ps1 <checkout>
#>
param([Parameter(Mandatory)][string]$Checkout)
$ErrorActionPreference = 'Stop'
Add-Type -Path (Join-Path $Checkout 'bin\Release\AntiDupl.NET.Core.dll')
$T = [AntiDupl.NET.Core.Original.CoreDll+CompressionType]
function Make($c, $q, $std, $trace) {
    $s = New-Object 'AntiDupl.NET.Core.Original.CoreDll+adImageInfoW'
    $s.compression = $c; $s.jpegQuality = $q; $s.jpegQualityStandard = $std; $s.jpegTrace = $trace
    $s.path = 'x'
    New-Object AntiDupl.NET.Core.CoreImageInfo -ArgumentList ([ref]$s)
}
$bad = 0
$labels = @(
    @('JPEG q85', $T::Jpeg, 85, 1, 0, 'q85*'),
    @('JPEG, own table', $T::Jpeg, 90, 0, 0, '~q90*'),
    @('JPEG re-saved from q50', $T::Jpeg, 90, 1, 50, 'q50 in q90*'),
    @('JPEG, trace within margin', $T::Jpeg, 90, 1, 88, 'q90*'),
    @('lossless', $T::Lossless, 0, 0, 0, 'lossless'),
    @('lossless, not looked for', $T::Lossless, 0, 0, -1, 'lossless'),
    @('lossless from a q60 JPEG', $T::Lossless, 0, 0, 60, 'q60 in LL*'),
    @('palette', $T::Palette, 0, 0, -1, 'palette'),
    @('lossy, quality unknown', $T::Lossy, 0, 0, -1, 'lossy?')
)
foreach ($c in $labels) {
    $got = (Make $c[1] $c[2] $c[3] $c[4]).GetQualityString()
    $ok = $got -ceq $c[5]
    '{0,-28} {1,-14} {2}' -f $c[0], $got, ($(if ($ok) { 'ok' } else { "WRONG, expected $($c[5])" }))
    if (-not $ok) { $bad++ }
}
# Which image of a pair is red: 1, 2, or 0 for neither.
$pairs = @(
    @('q60 in LL vs q75', (Make $T::Lossless 0 0 60), (Make $T::Jpeg 75 1 0), 1),
    @('lossless vs q95', (Make $T::Lossless 0 0 0), (Make $T::Jpeg 95 1 0), 2),
    @('q50 in q90 vs q75', (Make $T::Jpeg 90 1 50), (Make $T::Jpeg 75 1 0), 1),
    @('palette vs q50', (Make $T::Palette 0 0 -1), (Make $T::Jpeg 50 1 0), 0),
    @('lossy? vs q50', (Make $T::Lossy 0 0 -1), (Make $T::Jpeg 50 1 0), 0),
    @('lossy? vs lossless', (Make $T::Lossy 0 0 -1), (Make $T::Lossless 0 0 0), 1),
    @('q85 vs q85', (Make $T::Jpeg 85 1 0), (Make $T::Jpeg 85 1 0), 0)
)
foreach ($p in $pairs) {
    $got = [AntiDupl.NET.Core.CoreImageInfo]::WorseQuality($p[1], $p[2])
    $ok = $got -eq $p[3]
    '{0,-28} red {1,-10} {2}' -f $p[0], $got, ($(if ($ok) { 'ok' } else { "WRONG, expected $($p[3])" }))
    if (-not $ok) { $bad++ }
}
exit [int]($bad -gt 0)
