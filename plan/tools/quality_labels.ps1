<#
Checks the Quality column's labels and the red-marking rule of a built
checkout (the chroma layout, the other formats, an AVIF's kind, JPEG XL),
and the Restore column's figures and mark, in CoreImageInfo, without the
GUI: image infos built from the C# struct,
each label against what it should read.
Exit 1 on a difference.

    pwsh -File quality_labels.ps1 <checkout>
#>
param([Parameter(Mandatory)][string]$Checkout)
$ErrorActionPreference = 'Stop'
Add-Type -Path (Join-Path $Checkout 'bin\Release\AntiDupl.NET.Core.dll')
$T = [AntiDupl.NET.Core.Original.CoreDll+CompressionType]
function Make($c, $q, $std, $trace, $chroma = -1, $lossy = -1, $type = 'None', $kind = 0) {
    $s = New-Object 'AntiDupl.NET.Core.Original.CoreDll+adImageInfoW'
    $s.compression = $c; $s.jpegQuality = $q; $s.jpegQualityStandard = $std; $s.jpegTrace = $trace
    $s.jpegChroma = $chroma; $s.lossyTrace = $lossy; $s.type = $type; $s.codecKind = $kind
    $s.path = 'x'
    New-Object AntiDupl.NET.Core.CoreImageInfo -ArgumentList ([ref]$s)
}
# A JPEG with what the core's estimate says it is worth as it is.
function Own($image, $worth) { $image.ownQuality = $worth; $image }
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
# A lossy file with its number and its kind (adCodecKind): an AVIF is one
# with a quantiser matrix and blocks of their own quantiser (3) unless told
# otherwise, the kind the program's first table is for.
function Codec($type, $q, $kind = $(if ($type -eq 'Avif') { 3 } else { 0 })) { Make $T::Lossy $q 0 -1 10 -1 $type $kind }
# A lossless file's lossy trace (100 times the detector's score): told as
# sure from 316, as a guess under it; a JPEG trace is named before it.
$lossyLabels = @(
    @('lossless, no lossy trace', (Make $T::Lossless 0 0 0 -1 0), 'lossless'),
    @('lossless, a lossy trace', (Make $T::Lossless 0 0 0 -1 400), 'WebP in LL'),
    @('lossless, at the sure limit', (Make $T::Lossless 0 0 0 -1 316), 'WebP in LL'),
    @('lossless, colours prove a WebP', (Make $T::Lossless 0 0 0 -1 1000000), 'WebP in LL'),
    @('lossless, a guessed trace', (Make $T::Lossless 0 0 0 -1 315), 'WebP? in LL'),
    @('lossless, both traces', (Make $T::Lossless 0 0 60 -1 400), 'q60 in LL'),
    @('JPEG, the field set', (Make $T::Jpeg 85 1 0 -1 400), 'q85'),
    @('WebP of quality 75', (Codec Webp 75), 'WebP q75'),
    @('AVIF of quality 60', (Codec Avif 60), 'AVIF q60'),
    @('HEIC of quality 70', (Codec Heif 70), 'HEIC q70'),
    @('WebP, quality not read', (Codec Webp 0), 'lossy?'),
    @('JPEG XL, quality not read', (Codec Jxl 0), 'lossy?'),
    @('JPEG XL, lossy or not not told', (Codec Jxl 0 4), 'lossy?'),
    @('JPEG XL, distance read', (Codec Jxl 90 1), 'JXL q90'),
    @('JPEG XL, distance about', (Codec Jxl 88 2), 'JXL ~q88'),
    @('JPEG XL, a JPEG by its first steps', (Codec Jxl 75 3), '~q75 in JXL'),
    @('JPEG XL, a JPEG of no quality', (Codec Jxl 0 3), 'JPEG in JXL'),
    @('JPEG XL, a JPEG rebuilt', (Make $T::Jpeg 85 1 0 22 -1 Jxl 3), 'q85 in JXL'),
    @('JPEG XL, a rebuilt JPEG, own table', (Make $T::Jpeg 90 0 0 22 -1 Jxl 3), '~q90 in JXL'),
    @('JPEG XL, a rebuilt JPEG re-saved', (Make $T::Jpeg 90 1 50 22 -1 Jxl 3), 'q50 in q90 in JXL')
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
# are JPEGs that state one and the two differ; what the file then counts
# as follows after ≈ where that is not its number: the core's estimate
# for a file with fewer colour samples, the layout's fixed cost without
# one.
$beside = @(
    @('4:2:0 beside 4:4:4', (Make $T::Jpeg 90 1 0 22), (Make $T::Jpeg 88 1 0 11), 'q90 4:2:0≈q84'),
    @('4:2:0 worth q78 beside 4:4:4', (Own (Make $T::Jpeg 90 1 0 22) 78), (Own (Make $T::Jpeg 88 1 0 11) 88), 'q90 4:2:0≈q78'),
    @('4:2:0 worth its number', (Own (Make $T::Jpeg 90 1 0 22) 90), (Make $T::Jpeg 88 1 0 11), 'q90 4:2:0'),
    @('4:2:0, not estimated', (Own (Make $T::Jpeg 90 1 0 22) -1), (Make $T::Jpeg 88 1 0 11), 'q90 4:2:0≈q84'),
    @('4:2:0 worth q78, a trace', (Own (Make $T::Jpeg 90 1 50 22) 78), (Make $T::Jpeg 48 1 0 11), 'q50 in q90 4:2:0≈q44'),
    @('4:1:1 worth q60 beside 4:2:2', (Own (Make $T::Jpeg 85 1 0 41) 60), (Make $T::Jpeg 80 1 0 21), 'q85 4:1:1≈q60'),
    @('4:2:2 worth q84 beside 4:4:4', (Own (Make $T::Jpeg 88 1 0 21) 84), (Make $T::Jpeg 85 1 0 11), 'q88 4:2:2≈q84'),
    @('4:4:0 worth q87 beside 4:4:4', (Own (Make $T::Jpeg 88 1 0 12) 87), (Make $T::Jpeg 85 1 0 11), 'q88 4:4:0≈q87'),
    @('4:2:2 beside 4:4:4', (Make $T::Jpeg 88 1 0 21), (Make $T::Jpeg 85 1 0 11), 'q88 4:2:2≈q85'),
    @('4:2:0 worth q78 beside 4:2:0', (Own (Make $T::Jpeg 90 1 0 22) 78), (Own (Make $T::Jpeg 80 1 0 22) 79), 'q90'),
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
# Which image of a pair is red: 1, 2, or 0 for neither. Beside a JPEG of
# another layout a JPEG with fewer colour samples counts as the core's
# estimate of it; without one a 4:2:0 or 4:1:1 JPEG counts as 6 points of
# quality lower and a 4:2:2 or 4:4:0 one as 3. Two of one layout are
# ranked by their numbers.
$pairs = @(
    @('q90 4:2:0 worth q78 vs q85', (Own (Make $T::Jpeg 90 1 0 22) 78), (Own (Make $T::Jpeg 85 1 0 11) 85), 1),
    @('q90 4:2:0 worth q88 vs q85', (Own (Make $T::Jpeg 90 1 0 22) 88), (Own (Make $T::Jpeg 85 1 0 11) 85), 2),
    @('q90 4:2:0 worth q85 vs q85', (Own (Make $T::Jpeg 90 1 0 22) 85), (Own (Make $T::Jpeg 85 1 0 11) 85), 0),
    @('q90 4:2:0, no estimate, vs q85', (Own (Make $T::Jpeg 90 1 0 22) 0), (Own (Make $T::Jpeg 85 1 0 11) 85), 1),
    @('q90 worth q78 vs q80 worth q79', (Own (Make $T::Jpeg 90 1 0 22) 78), (Own (Make $T::Jpeg 80 1 0 22) 79), 2),
    @('q85 4:1:1 worth q60 vs q80 4:2:2', (Own (Make $T::Jpeg 85 1 0 41) 60), (Make $T::Jpeg 80 1 0 21), 1),
    @('q88 4:2:2 worth q84 vs q85 4:4:4', (Own (Make $T::Jpeg 88 1 0 21) 84), (Own (Make $T::Jpeg 85 1 0 11) 85), 1),
    @('q88 4:2:2 worth q87 vs q85 4:4:4', (Own (Make $T::Jpeg 88 1 0 21) 87), (Own (Make $T::Jpeg 85 1 0 11) 85), 2),
    @('q50 in q90 worth q78 vs q46', (Own (Make $T::Jpeg 90 1 50 22) 78), (Make $T::Jpeg 46 1 0 11), 1),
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
    # One whose colours prove the WebP save is a lossy picture of unknown
    # quality: worse than a lossless one, and ranked against no other.
    @('proven WebP in LL vs lossless', (Make $T::Lossless 0 0 0 -1 1000000), (Make $T::Lossless 0 0 0 -1 0), 1),
    @('lossless vs proven WebP in LL', (Make $T::Lossless 0 0 0 -1 0), (Make $T::Lossless 0 0 0 -1 1000000), 2),
    @('proven WebP in LL vs WebP? in LL', (Make $T::Lossless 0 0 0 -1 1000000), (Make $T::Lossless 0 0 0 -1 200), 1),
    @('proven WebP in LL vs WebP in LL', (Make $T::Lossless 0 0 0 -1 1000000), (Make $T::Lossless 0 0 0 -1 400), 0),
    @('proven WebP in LL vs q50', (Make $T::Lossless 0 0 0 -1 1000000), (Make $T::Jpeg 50 1 0), 0),
    @('proven WebP in LL vs palette', (Make $T::Lossless 0 0 0 -1 1000000), (Make $T::Palette 0 0 -1), 0),
    @('q60 in LL, a lossy trace too, vs q75', (Make $T::Lossless 0 0 60 -1 400), (Make $T::Jpeg 75 1 0), 1),
    # One format by its own numbers, 3 or more apart.
    @('WebP q75 vs WebP q90', (Codec Webp 75), (Codec Webp 90), 1),
    @('WebP q82 vs WebP q80', (Codec Webp 82), (Codec Webp 80), 0),
    @('AVIF q63 vs AVIF q60', (Codec Avif 63), (Codec Avif 60), 2),
    # Two formats by the JPEG quality each equals, 15 or more apart:
    # AVIF q60 is about JPEG q75, WebP q75 about q63, WebP q70 about q59.
    @('WebP q70 vs AVIF q60', (Codec Webp 70), (Codec Avif 60), 1),
    @('WebP q75 vs AVIF q60', (Codec Webp 75), (Codec Avif 60), 0),
    @('WebP q75 vs q90', (Codec Webp 75), (Make $T::Jpeg 90 1 0 11), 1),
    @('WebP q75 vs q60', (Codec Webp 75), (Make $T::Jpeg 60 1 0 11), 0),
    @('AVIF q60 vs q60', (Codec Avif 60), (Make $T::Jpeg 60 1 0 11), 2),
    @('AVIF q80 vs q95', (Codec Avif 80), (Make $T::Jpeg 95 1 0 11), 0),
    @('HEIC q40 vs q90', (Codec Heif 40), (Make $T::Jpeg 90 1 0 11), 1),
    @('HEIC q60 vs AVIF q60', (Codec Heif 60), (Codec Avif 60), 0),
    # The JPEG's chroma layout counts here too: q66 4:2:0 as 60.
    @('AVIF q60 vs q66 4:2:0', (Codec Avif 60), (Make $T::Jpeg 66 1 0 22), 2),
    @('AVIF q60 vs q66 4:2:0 worth q64', (Codec Avif 60), (Own (Make $T::Jpeg 66 1 0 22) 64), 0),
    @('AVIF q60 vs q66 4:4:4', (Codec Avif 60), (Make $T::Jpeg 66 1 0 11), 0),
    @('WebP q50 vs q80 in LL', (Codec Webp 50), (Make $T::Lossless 0 0 80), 1),
    @('WebP q90 vs lossless', (Codec Webp 90), (Make $T::Lossless 0 0 0), 1),
    @('WebP q90 vs palette', (Codec Webp 90), (Make $T::Palette 0 0 -1), 0),
    @('WebP, not read, vs WebP q30', (Codec Webp 0), (Codec Webp 30), 0),
    @('JPEG XL vs q50', (Codec Jxl 0), (Make $T::Jpeg 50 1 0), 0),
    # Two AVIFs of one kind by their numbers; of two kinds by what each
    # kind's number is worth, 15 or more apart: flat q57 is about JPEG q50,
    # flat q58 q52, shaped q50 q64, shaped q62 q76.
    @('AVIF q57 flat vs AVIF q50 flat', (Codec Avif 57 0), (Codec Avif 50 0), 2),
    @('AVIF q57 flat vs AVIF q50 shaped', (Codec Avif 57 0), (Codec Avif 50 3), 0),
    @('AVIF q58 flat vs AVIF q62 shaped', (Codec Avif 58 0), (Codec Avif 62 3), 1),
    @('AVIF q61 blocks vs AVIF q58 flat', (Codec Avif 61 2), (Codec Avif 58 0), 0),
    @('AVIF q56 blocks vs AVIF q62 shaped', (Codec Avif 56 2), (Codec Avif 62 3), 1),
    @('AVIF q63 vs AVIF q60, kind not read', (Codec Avif 63 3), (Codec Avif 60 -1), 0),
    @('AVIF q58 flat vs q75', (Codec Avif 58 0), (Make $T::Jpeg 75 1 0 11), 1),
    # JPEG XL: two exact readings by their numbers; one read about, or a
    # JPEG XL against another format, by the JPEG quality each equals
    # (JXL q68 is about q60, q90 q90, q85 q84).
    @('JXL q90 vs JXL q85', (Codec Jxl 90 1), (Codec Jxl 85 1), 2),
    @('JXL q90 vs JXL ~q85', (Codec Jxl 90 1), (Codec Jxl 85 2), 0),
    @('JXL q90 vs JXL ~q60', (Codec Jxl 90 1), (Codec Jxl 60 2), 2),
    @('JXL q68 vs q80', (Codec Jxl 68 1), (Make $T::Jpeg 80 1 0 11), 1),
    @('JXL q90 vs q85', (Codec Jxl 90 1), (Make $T::Jpeg 85 1 0 11), 0),
    @('JXL q90 vs lossless', (Codec Jxl 90 1), (Make $T::Lossless 0 0 0), 1),
    @('JXL lossy, no number, vs lossless', (Codec Jxl 0), (Make $T::Lossless 0 0 0), 1),
    @('JXL lossy or not not told vs lossless', (Codec Jxl 0 4), (Make $T::Lossless 0 0 0), 0),
    # A JPEG inside a JPEG XL file is that JPEG: rebuilt, to the point;
    # read by its first steps, as another format (4:2:0 costs 6).
    @('q85 in JXL vs q85', (Make $T::Jpeg 85 1 0 22 -1 Jxl 3), (Make $T::Jpeg 85 1 0 22), 0),
    @('q85 in JXL vs q90', (Make $T::Jpeg 85 1 0 22 -1 Jxl 3), (Make $T::Jpeg 90 1 0 22), 1),
    @('~q75 in JXL 4:2:0 vs q90', (Make $T::Lossy 75 0 -1 22 -1 Jxl 3), (Make $T::Jpeg 90 1 0 11), 1),
    @('~q75 in JXL 4:2:0 vs q80', (Make $T::Lossy 75 0 -1 22 -1 Jxl 3), (Make $T::Jpeg 80 1 0 11), 0),
    @('~q75 in JXL vs JXL q75', (Codec Jxl 75 3), (Codec Jxl 75 1), 0)
)
foreach ($p in $pairs) {
    $got = [AntiDupl.NET.Core.CoreImageInfo]::WorseQuality($p[1], $p[2])
    $ok = $got -eq $p[3]
    '{0,-28} red {1,-10} {2}' -f $p[0], $got, ($(if ($ok) { 'ok' } else { "WRONG, expected $($p[3])" }))
    if (-not $ok) { $bad++ }
}
# The Restore column: a JPEG's worth restored as the record holds it; no
# figure for another file, without an estimate, or for a JPEG re-saved from
# a stronger one; a question mark where the estimate's bounds lie 25 or more
# apart. The mark: under a lossless file always; otherwise the file whose
# upper bound lies under the other's lower bound, a file without an estimate
# taking 10 either side of the JPEG quality it equals.
function Restored($image, $worth, $low = $worth, $high = $worth) {
    $image.restoredQuality = $worth; $image.restoredLow = $low; $image.restoredHigh = $high; $image
}
$restore = @(
    @('q70 worth q83', (Restored (Make $T::Jpeg 70 1 0 22) 83), 'q83'),
    @('q70 4:2:0 worth q64', (Restored (Make $T::Jpeg 70 1 0 22) 64), 'q64'),
    @('q70 worth q83, bounds 24 apart', (Restored (Make $T::Jpeg 70 1 0 22) 83 70 94), 'q83'),
    @('q70 worth q83, bounds 25 apart', (Restored (Make $T::Jpeg 70 1 0 22) 83 70 95), 'q83?'),
    @('q70 worth q83, a record without bounds', (Restored (Make $T::Jpeg 70 1 0 22) 83 0 0), 'q83'),
    @('q70, not estimated', (Restored (Make $T::Jpeg 70 1 0 22) -1), ''),
    @('q70, not read by the estimate', (Restored (Make $T::Jpeg 70 1 0 22) 0), ''),
    @('q50 in q90', (Restored (Make $T::Jpeg 90 1 50 22) 95), ''),
    @('q90, trace within margin', (Restored (Make $T::Jpeg 90 1 88 22) 95), 'q95'),
    @('lossless', (Restored (Make $T::Lossless 0 0 0) 90), ''),
    @('WebP q75', (Restored (Codec Webp 75) 90), '')
)
foreach ($c in $restore) {
    $got = $c[1].GetRestoreString()
    $ok = $got -ceq $c[2]
    '{0,-28} {1,-14} {2}' -f $c[0], $got, ($(if ($ok) { 'ok' } else { "WRONG, expected $($c[2])" }))
    if (-not $ok) { $bad++ }
}
$restorePairs = @(
    @('q26 (20-32) vs q37 (30-44)', (Restored (Make $T::Jpeg 30 1 0 22) 26 20 32), (Restored (Make $T::Jpeg 30 1 0 11) 37 30 44), 0),
    @('q26 (20-32) vs q37 (32-44)', (Restored (Make $T::Jpeg 30 1 0 22) 26 20 32), (Restored (Make $T::Jpeg 30 1 0 11) 37 32 44), 0),
    @('q26 (20-32) vs q37 (33-44)', (Restored (Make $T::Jpeg 30 1 0 22) 26 20 32), (Restored (Make $T::Jpeg 30 1 0 11) 37 33 44), 1),
    @('q37 (33-44) vs q26 (20-32)', (Restored (Make $T::Jpeg 30 1 0 11) 37 33 44), (Restored (Make $T::Jpeg 30 1 0 22) 26 20 32), 2),
    @('q26 vs q56 (25-90), far and unsure', (Restored (Make $T::Jpeg 30 1 0 22) 26 22 30), (Restored (Make $T::Jpeg 30 1 0 11) 56 25 90), 0),
    @('restored q85 vs lossless', (Restored (Make $T::Jpeg 70 1 0 11) 85), (Make $T::Lossless 0 0 0), 1),
    @('lossless vs restored q85', (Make $T::Lossless 0 0 0), (Restored (Make $T::Jpeg 70 1 0 11) 85), 2),
    # WebP q75 is about q63, so 53 to 73; WebP q95 about q88, so 78 to 98.
    @('q85 (74-90) vs WebP q75', (Restored (Make $T::Jpeg 70 1 0 11) 85 74 90), (Codec Webp 75), 2),
    @('q85 (73-90) vs WebP q75', (Restored (Make $T::Jpeg 70 1 0 11) 85 73 90), (Codec Webp 75), 0),
    @('q85 without bounds vs WebP q75', (Restored (Make $T::Jpeg 70 1 0 11) 85 0 0), (Codec Webp 75), 2),
    @('q85 (80-90) vs WebP q95', (Restored (Make $T::Jpeg 70 1 0 11) 85 80 90), (Codec Webp 95), 0),
    @('q45 (40-52) vs WebP q75', (Restored (Make $T::Jpeg 40 1 0 11) 45 40 52), (Codec Webp 75), 1),
    @('q45 (40-53) vs WebP q75', (Restored (Make $T::Jpeg 40 1 0 11) 45 40 53), (Codec Webp 75), 0),
    @('q70 not estimated vs WebP q75', (Restored (Make $T::Jpeg 70 1 0 11) -1), (Codec Webp 75), 0),
    @('two files without a figure', (Codec Webp 95), (Codec Webp 50), 0)
)
# Beside a file with a figure, one without shows the JPEG quality it
# equals as it is.
$restoreBeside = @(
    @('WebP q75 beside restored q85', (Codec Webp 75), (Restored (Make $T::Jpeg 70 1 0 11) 85), '~q63'),
    @('restored q85 beside WebP q75', (Restored (Make $T::Jpeg 70 1 0 11) 85), (Codec Webp 75), 'q85'),
    @('q50 in q90 beside restored q85', (Restored (Make $T::Jpeg 90 1 50 11) 95), (Restored (Make $T::Jpeg 70 1 0 11) 85), '~q50'),
    @('WebP q75 beside WebP q95', (Codec Webp 75), (Codec Webp 95), ''),
    @('lossless beside restored q85', (Make $T::Lossless 0 0 0), (Restored (Make $T::Jpeg 70 1 0 11) 85), ''),
    @('lossy? beside restored q85', (Codec Webp 0), (Restored (Make $T::Jpeg 70 1 0 11) 85), '')
)
foreach ($c in $restoreBeside) {
    $got = $c[1].GetRestoreString($c[2])
    $ok = $got -ceq $c[3]
    '{0,-28} {1,-14} {2}' -f $c[0], $got, ($(if ($ok) { 'ok' } else { "WRONG, expected $($c[3])" }))
    if (-not $ok) { $bad++ }
}
foreach ($p in $restorePairs) {
    $got = [AntiDupl.NET.Core.CoreImageInfo]::WorseRestored($p[1], $p[2])
    $ok = $got -eq $p[3]
    '{0,-28} red {1,-10} {2}' -f $p[0], $got, ($(if ($ok) { 'ok' } else { "WRONG, expected $($p[3])" }))
    if (-not $ok) { $bad++ }
}
exit [int]($bad -gt 0)
