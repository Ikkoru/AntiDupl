<#
Checks the Quality column's labels and the red-marking rule of a built
checkout (T68, and the chroma layout of T76), in CoreImageInfo, without
the GUI: image infos built from the C# struct, each label against what it
should read.
Exit 1 on a difference.

    pwsh -File quality_labels.ps1 <checkout>
#>
param([Parameter(Mandatory)][string]$Checkout)
$ErrorActionPreference = 'Stop'
Add-Type -Path (Join-Path $Checkout 'bin\Release\AntiDupl.NET.Core.dll')
$T = [AntiDupl.NET.Core.Original.CoreDll+CompressionType]
function Make($c, $q, $std, $trace, $chroma = -1, $lossy = -1) {
    $s = New-Object 'AntiDupl.NET.Core.Original.CoreDll+adImageInfoW'
    $s.compression = $c; $s.jpegQuality = $q; $s.jpegQualityStandard = $std; $s.jpegTrace = $trace
    $s.jpegChroma = $chroma; $s.lossyTrace = $lossy
    $s.path = 'x'
    New-Object AntiDupl.NET.Core.CoreImageInfo -ArgumentList ([ref]$s)
}
$bad = 0
$labels = @(
    @('JPEG q85', $T::Jpeg, 85, 1, 0, 'q85'),
    @('JPEG, own table', $T::Jpeg, 90, 0, 0, '~q90'),
    @('JPEG re-saved from q50', $T::Jpeg, 90, 1, 50, 'q50 in q90'),
    @('JPEG, trace within margin', $T::Jpeg, 90, 1, 88, 'q90'),
    @('lossless', $T::Lossless, 0, 0, 0, 'lossless'),
    @('lossless, not looked for', $T::Lossless, 0, 0, -1, 'lossless'),
    @('lossless from a q60 JPEG', $T::Lossless, 0, 0, 60, 'q60 in LL'),
    @('palette', $T::Palette, 0, 0, -1, 'palette'),
    @('lossy, quality unknown', $T::Lossy, 0, 0, -1, 'lossy?')
)
# A lossless file's lossy trace (100 times the detector's score): told as
# sure from 316, as a guess under it; a JPEG trace is named before it.
$lossyLabels = @(
    @('lossless, no lossy trace', (Make $T::Lossless 0 0 0 -1 0), 'lossless'),
    @('lossless, a lossy trace', (Make $T::Lossless 0 0 0 -1 400), 'WebP in LL'),
    @('lossless, at the sure limit', (Make $T::Lossless 0 0 0 -1 316), 'WebP in LL'),
    @('lossless, a guessed trace', (Make $T::Lossless 0 0 0 -1 315), 'WebP? in LL'),
    @('lossless, both traces', (Make $T::Lossless 0 0 60 -1 400), 'q60 in LL'),
    @('JPEG, the field set', (Make $T::Jpeg 85 1 0 -1 400), 'q85')
)
foreach ($c in $lossyLabels) {
    $got = $c[1].GetQualityString()
    $ok = $got -ceq $c[2]
    '{0,-28} {1,-14} {2}' -f $c[0], $got, ($(if ($ok) { 'ok' } else { "WRONG, expected $($c[2])" }))
    if (-not $ok) { $bad++ }
}
foreach ($c in $labels) {
    $got = (Make $c[1] $c[2] $c[3] $c[4]).GetQualityString()
    $ok = $got -ceq $c[5]
    '{0,-28} {1,-14} {2}' -f $c[0], $got, ($(if ($ok) { 'ok' } else { "WRONG, expected $($c[5])" }))
    if (-not $ok) { $bad++ }
}
# The label beside a neighbour: the chroma layout is named only where both
# are JPEGs that state one and the two differ.
$beside = @(
    @('4:2:0 beside 4:4:4', (Make $T::Jpeg 90 1 0 22), (Make $T::Jpeg 88 1 0 11), 'q90 4:2:0'),
    @('4:4:4 beside 4:2:0', (Make $T::Jpeg 88 1 0 11), (Make $T::Jpeg 90 1 0 22), 'q88 4:4:4'),
    @('4:2:2 beside 4:2:0, a trace', (Make $T::Jpeg 90 1 50 21), (Make $T::Jpeg 90 1 0 22), 'q50 in q90 4:2:2'),
    @('4:2:0 beside 4:2:0', (Make $T::Jpeg 90 1 0 22), (Make $T::Jpeg 80 1 0 22), 'q90'),
    @('4:2:0 beside one component', (Make $T::Jpeg 90 1 0 22), (Make $T::Jpeg 90 1 0 10), 'q90'),
    @('4:2:0 beside not read', (Make $T::Jpeg 90 1 0 22), (Make $T::Jpeg 90 1 0 -1), 'q90'),
    @('4:2:0 beside lossless', (Make $T::Jpeg 90 1 0 22), (Make $T::Lossless 0 0 0), 'q90')
)
foreach ($c in $beside) {
    $got = $c[1].GetQualityString($c[2])
    $ok = $got -ceq $c[3]
    '{0,-28} {1,-18} {2}' -f $c[0], $got, ($(if ($ok) { 'ok' } else { "WRONG, expected $($c[3])" }))
    if (-not $ok) { $bad++ }
}
# Which image of a pair is red: 1, 2, or 0 for neither. A 4:2:2 JPEG counts
# as 3 points of quality lower, a 4:2:0 or 4:1:1 one as 6.
$pairs = @(
    @('q85 4:2:0 vs q85 4:4:4', (Make $T::Jpeg 85 1 0 22), (Make $T::Jpeg 85 1 0 11), 1),
    @('q90 4:2:0 vs q85 4:4:4', (Make $T::Jpeg 90 1 0 22), (Make $T::Jpeg 85 1 0 11), 1),
    @('q92 4:2:0 vs q85 4:4:4', (Make $T::Jpeg 92 1 0 22), (Make $T::Jpeg 85 1 0 11), 2),
    @('q91 4:2:0 vs q85 4:4:4', (Make $T::Jpeg 91 1 0 22), (Make $T::Jpeg 85 1 0 11), 0),
    @('q88 4:2:2 vs q85 4:4:4', (Make $T::Jpeg 88 1 0 21), (Make $T::Jpeg 85 1 0 11), 0),
    @('q87 4:4:0 vs q85 4:4:4', (Make $T::Jpeg 87 1 0 12), (Make $T::Jpeg 85 1 0 11), 1),
    @('q85 4:1:1 vs q80 4:2:2', (Make $T::Jpeg 85 1 0 41), (Make $T::Jpeg 80 1 0 21), 2),
    @('q83 4:1:1 vs q80 4:2:2', (Make $T::Jpeg 83 1 0 41), (Make $T::Jpeg 80 1 0 21), 0),
    @('q85 4:2:0 vs q85 4:2:0', (Make $T::Jpeg 85 1 0 22), (Make $T::Jpeg 85 1 0 22), 0),
    @('q85 4:2:0 vs q85 not read', (Make $T::Jpeg 85 1 0 22), (Make $T::Jpeg 85 1 0 -1), 0),
    @('q85 4:2:0 vs q85, one component', (Make $T::Jpeg 85 1 0 22), (Make $T::Jpeg 85 1 0 10), 0),
    @('q50 in q90 4:2:0 vs q48 4:4:4', (Make $T::Jpeg 90 1 50 22), (Make $T::Jpeg 48 1 0 11), 1),
    # A re-saved JPEG's fuller layout is not trusted: the earlier save may
    # have been 4:2:0, as here, where the second file was made from the first.
    @('q45 4:2:0 vs q45 in q95 4:4:4', (Make $T::Jpeg 45 1 0 22), (Make $T::Jpeg 95 1 45 11), 0),
    @('q45 4:2:0 vs q45 in q95 4:2:2', (Make $T::Jpeg 45 1 0 22), (Make $T::Jpeg 95 1 45 21), 0),
    @('q50 4:2:0 vs q45 in q95 4:4:4', (Make $T::Jpeg 50 1 0 22), (Make $T::Jpeg 95 1 45 11), 2),
    # A lossless file's trace says nothing of the layout: no penalty against it.
    @('q60 in LL vs q60 4:2:0', (Make $T::Lossless 0 0 60), (Make $T::Jpeg 60 1 0 22), 0),
    @('q60 in LL vs q64 4:2:0', (Make $T::Lossless 0 0 60), (Make $T::Jpeg 64 1 0 22), 1),
    @('q60 in LL vs q75', (Make $T::Lossless 0 0 60), (Make $T::Jpeg 75 1 0), 1),
    @('lossless vs q95', (Make $T::Lossless 0 0 0), (Make $T::Jpeg 95 1 0), 2),
    @('q50 in q90 vs q75', (Make $T::Jpeg 90 1 50), (Make $T::Jpeg 75 1 0), 1),
    @('palette vs q50', (Make $T::Palette 0 0 -1), (Make $T::Jpeg 50 1 0), 0),
    @('lossy? vs q50', (Make $T::Lossy 0 0 -1), (Make $T::Jpeg 50 1 0), 0),
    @('lossy? vs lossless', (Make $T::Lossy 0 0 -1), (Make $T::Lossless 0 0 0), 1),
    @('q85 vs q85', (Make $T::Jpeg 85 1 0), (Make $T::Jpeg 85 1 0), 0),
    # A lossless file with a sure lossy trace is neither the better nor the
    # worse; a guessed trace leaves the file lossless.
    @('WebP in LL vs q95', (Make $T::Lossless 0 0 0 -1 400), (Make $T::Jpeg 95 1 0), 0),
    @('WebP in LL, at the limit, vs q95', (Make $T::Lossless 0 0 0 -1 316), (Make $T::Jpeg 95 1 0), 0),
    @('WebP? in LL vs q95', (Make $T::Lossless 0 0 0 -1 315), (Make $T::Jpeg 95 1 0), 2),
    @('WebP? in LL vs lossy?', (Make $T::Lossless 0 0 0 -1 200), (Make $T::Lossy 0 0 -1), 2),
    @('WebP in LL vs lossless', (Make $T::Lossless 0 0 0 -1 400), (Make $T::Lossless 0 0 0 -1 0), 0),
    @('WebP in LL vs lossy?', (Make $T::Lossless 0 0 0 -1 400), (Make $T::Lossy 0 0 -1), 0),
    @('q60 in LL, a lossy trace too, vs q75', (Make $T::Lossless 0 0 60 -1 400), (Make $T::Jpeg 75 1 0), 1)
)
foreach ($p in $pairs) {
    $got = [AntiDupl.NET.Core.CoreImageInfo]::WorseQuality($p[1], $p[2])
    $ok = $got -eq $p[3]
    '{0,-28} red {1,-10} {2}' -f $p[0], $got, ($(if ($ok) { 'ok' } else { "WRONG, expected $($p[3])" }))
    if (-not $ok) { $bad++ }
}
exit [int]($bad -gt 0)
