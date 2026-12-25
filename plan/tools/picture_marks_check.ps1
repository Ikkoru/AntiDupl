<#
Checks the marks an image has by itself (PictureMarks: o, AI, AI?) of a
built checkout, without the program's window (PowerShell 7). ok or WRONG
per check, exit 1 on a difference:

  the rules, on made-up scores: each limit from both sides, the two
    options one by one, AI before o, o left out beside the scale mark for a
    blown-up picture, no mark for a picture under one patch or too large,
    the tooltips;
  with -Folder and -Python, real readings: every picture of the folder
    read in the background as a results list, each score beside the Python
    detector's (at most 0.01 apart for o, and for AI 0.3 on the graphics
    card, whose half precision shifts it a little, 0.1 on the processor),
    and the same mark, where the score isn't that near a limit,
    the list's progress, a picture asked for moved to the front, the
    network let go of once the list is read, the time it takes, and
    closing while it works.

-Python is a tab-separated table with the columns file, original and ai:
the means "history_detector.py score" gives with --task upscale --method
hand-gbm and with --task ai-upscale --method dino-mlp. -Processor makes the
network run on the processor, as it does without a usable card.

    pwsh -File picture_marks_check.ps1 <checkout> <new scratch folder> [-Folder <pictures> -Python <tsv>] [-Processor]
#>
param([Parameter(Mandatory)][string]$Checkout, [Parameter(Mandatory)][string]$Scratch, [string]$Folder, [string]$Python, [switch]$Processor)
$ErrorActionPreference = 'Stop'
$bin = (Resolve-Path -LiteralPath (Join-Path $Checkout 'bin\Release')).Path.TrimEnd('\') + '\'
New-Item -ItemType Directory -Force $Scratch | Out-Null
# The program finds its networks and the runtime next to itself; here the
# process is PowerShell's.
[AppContext]::SetData('APP_CONTEXT_BASE_DIRECTORY', $bin)
[void][System.Runtime.InteropServices.NativeLibrary]::Load($bin + 'AntiDupl.dll')
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
foreach ($name in 'Microsoft.ML.OnnxRuntime', 'AntiDupl.NET.Core', 'AntiDupl.NET.WinForms') { [void][Reflection.Assembly]::LoadFrom($bin + $name + '.dll') }

$PM = [AntiDupl.NET.WinForms.PictureMarks]; $SM = [AntiDupl.NET.WinForms.ScaleMarks]
$private = [Reflection.BindingFlags]'NonPublic, Instance'
$core = New-Object AntiDupl.NET.Core.CoreLib -ArgumentList $Scratch
$owner = New-Object System.Windows.Forms.Form
[void]$owner.Handle
$options = New-Object AntiDupl.NET.WinForms.ResultsOptions
$marks = New-Object AntiDupl.NET.WinForms.PictureMarks -ArgumentList $core, $options, $owner
$scale = New-Object AntiDupl.NET.WinForms.ScaleMarks -ArgumentList $core, $options, $owner
$stringsType = [AntiDupl.NET.WinForms.Resources+Strings]
$stringsList = $stringsType.GetField('m_strings', [Reflection.BindingFlags]'NonPublic, Static').GetValue($null)
[void]$stringsList.Add([AntiDupl.NET.WinForms.StringsDefaultEnglish]::Get())
[void]$stringsType::SetCurrent(0)

$bad = 0
function Say($label, [bool]$ok, $detail = '') {
    '{0,-62} {1}{2}' -f $label, $(if ($ok) { 'ok' } else { 'WRONG' }), $(if ($detail) { "  $detail" })
    if (-not $ok) { $script:bad++ }
}
function Image($path, $w, $h, $size = 1000) {
    $s = New-Object 'AntiDupl.NET.Core.Original.CoreDll+adImageInfoW'
    $s.path = $path; $s.width = $w; $s.height = $h; $s.size = $size
    New-Object AntiDupl.NET.Core.CoreImageInfo -ArgumentList ([ref]$s)
}
function Result($first, $second) {
    $r = [System.Runtime.CompilerServices.RuntimeHelpers]::GetUninitializedObject([AntiDupl.NET.Core.CoreResult])
    $r.type = [AntiDupl.NET.Core.Original.CoreDll+ResultType]::DuplImagePair
    $r.first = $first; $r.second = $second
    $r
}
# A made-up reading, stored as a worker stores one.
$readings = $PM.GetField('m_read', $private).GetValue($marks)
$key = $PM.GetMethod('Key', [Reflection.BindingFlags]'NonPublic, Static')
$readingType = $PM.GetNestedType('Reading', 'NonPublic')
function Store($image, $original, $ai) {
    $r = [Activator]::CreateInstance($readingType, $true)
    if ($null -ne $original) { $readingType.GetField('original').SetValue($r, [double]$original) }
    if ($null -ne $ai) { $readingType.GetField('ai').SetValue($r, [double]$ai) }
    $readings[$key.Invoke($null, [object[]]@($image.PSObject.BaseObject))] = $r
}
function Mark($image) { $tip = $null; $marks.Mark($image, $false, [ref]$tip) }

Say 'both options are off in fresh settings' (-not $options.ShowOriginalMarks -and -not $options.ShowAiMarks -and -not $marks.Enabled)
Say 'the network is there' $marks.AiAvailable
$copy = New-Object AntiDupl.NET.WinForms.ResultsOptions
$copy.ShowOriginalMarks = $true; $copy.ShowAiMarks = $true
$copy = $copy.Clone()
Say 'a copy of the options keeps both' ($copy.ShowOriginalMarks -and $copy.ShowAiMarks)

$NaN = [double]::NaN
# Scores o and AI; the mark with both options on, with o alone, with AI alone.
$cases = @(
    @('at the limit of o', -1.828, 0, 'o', 'o', ''),
    @('just over the limit of o', -1.827, 0, '', '', ''),
    @('at the limit of AI?', 0, 5.51, '', '', ''),
    @('just over the limit of AI?', 0, 5.52, 'AI?', '', 'AI?'),
    @('at the limit of AI', 0, 12.18, 'AI?', '', 'AI?'),
    @('just over the limit of AI', 0, 12.19, 'AI', '', 'AI'),
    @('o and AI', -3, 20, 'AI', 'o', 'AI'),
    @('o and AI?', -3, 6, 'AI?', 'o', 'AI?'),
    @('neither can be told', $NaN, $NaN, '', '', '')
)
$i = 0
foreach ($c in $cases) {
    $image = Image "case$((++$i))" 1000 800
    Store $image $c[1] $c[2]
    $got = foreach ($on in @($true, $true), @($true, $false), @($false, $true)) {
        $options.ShowOriginalMarks = $on[0]; $options.ShowAiMarks = $on[1]
        "$(Mark $image)"
    }
    Say "$($c[0]): both on, o, AI" (($got -join '|') -ceq ($c[3..5] -join '|')) "'$($got -join "' '")'"
}
$options.ShowOriginalMarks = $false; $options.ShowAiMarks = $false
Store $image -5 20
Say 'both off: no mark' ($null -eq (Mark $image))
$options.ShowOriginalMarks = $true; $options.ShowAiMarks = $true
foreach ($size in @(223, 1000), @(1000, 223), @(9000, 9000)) {
    $image = Image "size$($size -join 'x')" $size[0] $size[1]
    Store $image -5 20
    Say "a picture of $($size -join ' x ') px: no mark" ($null -eq (Mark $image))
}
$image = Image 'smallest' 224 224
Store $image -5 0
Say 'a picture of 224 x 224 px: a mark' ((Mark $image) -ceq 'o')
$image = Image 'halfread' 1000 800
Store $image -5 $null
Say 'read for o only, both options on: no mark yet' ($null -eq (Mark $image))

# Beside a scale mark: UP takes o away and leaves AI.
function Check($lineDetail, $named) {
    $c = New-Object 'AntiDupl.NET.Core.CoreLib+ScaleCheckResult'
    $c.LineDetail = $lineDetail; $c.NamedX = $named; $c.NamedY = $named; $c
}
function Beside($image, $other) { @($PM::Beside($scale, $marks, $image, $other, $false) | ForEach-Object Text) -join ' ' }
$beside = @(
    @('the larger blown up', 0.70, 0, -3, 0, "$($SM::UP)", 'o'),
    @('the larger blown up by AI', 0.95, 0.7, -3, 20, "$($SM::UP) AI", "$($SM::SOURCE) o"),
    @('the larger holds more', 0.95, 0, -3, 0, 'o', "$($SM::DOWN) o")
)
foreach ($c in $beside) {
    $i++
    $small = Image "small$i" 500 400; $large = Image "large$i" 1000 800
    $scale.Store($small, $large, (Check $c[1] $c[2]))
    Store $large $c[3] $c[4]; Store $small -3 0
    Say "beside a scale mark: $($c[0])" ((Beside $large $small) -ceq $c[5] -and (Beside $small $large) -ceq $c[6])
}

$tips = foreach ($t in @(-2.5, 0, 'o', '-2.50'), @(0, 6.24, 'AI?', '6.2'), @(0, 13, 'AI', '13.0')) {
    $image = Image "tip$($t[3])" 1000 800
    Store $image $t[0] $t[1]
    $tip = $null
    $mark = $marks.Mark($image, $false, [ref]$tip)
    , @($tip, ($mark -ceq $t[2] -and $tip.Contains("Score $($t[3]) ")), $t[2])
}
foreach ($t in $tips) { Say "tooltip of $($t[2]): gives its score" $t[1] }
$long = @($tips | ForEach-Object { $_[0] -split "`n" } | Where-Object { $_.Length -gt 76 })
Say 'tooltips: no line over 76 characters' ($long.Count -eq 0) ($long -join ' | ')

if ($Folder) {
    $want = @{}
    Import-Csv -LiteralPath $Python -Delimiter "`t" | ForEach-Object { $want[[IO.Path]::GetFileName($_.file)] = $_ }
    $images = @(Get-ChildItem -LiteralPath $Folder -File | Where-Object { $want.ContainsKey($_.Name) } | ForEach-Object {
        $stream = [IO.File]::OpenRead($_.FullName)
        $bitmap = [System.Drawing.Image]::FromStream($stream, $false, $false)
        Image $_.FullName $bitmap.Width $bitmap.Height $_.Length
        $bitmap.Dispose(); $stream.Dispose()
    })
    if ($images.Count -lt 4) { throw 'give a folder of at least four pictures of the table' }
    $list = [AntiDupl.NET.Core.CoreResult[]]@(for ($n = 0; $n -lt $images.Count; $n += 2) { Result $images[$n] $images[[Math]::Min($n + 1, $images.Count - 1)] })
    $detector = $PM.GetField('m_detector', $private).GetValue($marks)
    $field = { param($name) $detector.GetType().GetField($name, $private) }
    if ($Processor) { (& $field 'm_onProcessor').SetValue($detector, $true) }
    $stack = $PM.GetField('m_stack', $private).GetValue($marks)
    $tip = $null
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $marks.Queue($list)
    $counts = $marks.ProgressCounts()
    Say 'the list waits to be read, with its progress' ($counts.Contains(" $($images.Count) ") -and $marks.ProgressText($false) -match '^\d+ %') "$counts, $($marks.ProgressText($false))"
    Say 'a picture still waiting shows the placeholder' ($marks.Mark($images[-1], $true, [ref]$tip) -ceq $PM::PENDING)
    while ($marks.ProgressText($false) -and $clock.Elapsed.TotalSeconds -lt 600) { [Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 5 }
    $seconds = $clock.Elapsed.TotalSeconds
    $onProcessor = (& $field 'm_onProcessor').GetValue($detector)
    Say 'the whole list read, its progress gone' ($null -eq $marks.ProgressText($false)) ('{0:F1} s for {1} pictures, on the {2}' -f $seconds, $images.Count, $(if ($onProcessor) { 'processor' } else { 'graphics card' }))
    Say 'the network ran where it was meant to' ($onProcessor -eq [bool]$Processor)
    # The runtime's file next to the program is another build of it; loaded
    # too, it changes the results without an error.
    $loaded = @((Get-Process -Id $PID).Modules | Where-Object ModuleName -eq 'onnxruntime.dll' | ForEach-Object FileName)
    Say 'one copy of the network runtime' ($loaded.Count -eq 1 -and $loaded[0] -like '*\onnxruntime-directml\*') (($loaded | ForEach-Object { $_.Substring($bin.Length) }) -join ', ')
    $clock.Restart()
    while ($null -ne (& $field 'm_session').GetValue($detector) -and $clock.Elapsed.TotalSeconds -lt 10) { Start-Sleep -Milliseconds 20 }
    Say 'the network is let go of' ($null -eq (& $field 'm_session').GetValue($detector))
    # Doubles from the start: beside an integer 0, [Math]::Max takes integers.
    $farOriginal = $farAi = 0.0; $other = @(); $seen = @{}
    $tolerance = if ($Processor) { 0.1 } else { 0.3 }
    foreach ($image in $images) {
        $name = [IO.Path]::GetFileName($image.path); $row = $want[$name]
        $o = $a = $null
        [void]$marks.TryGet($image, [ref]$o, [ref]$a)
        if ($null -eq $o -or $null -eq $a -or [double]::IsNaN($o) -or [double]::IsNaN($a)) { $other += "$name not read"; continue }
        $po = [double]::Parse($row.original, [cultureinfo]::InvariantCulture); $pa = [double]::Parse($row.ai, [cultureinfo]::InvariantCulture)
        $farOriginal = [Math]::Max($farOriginal, [Math]::Abs($o - $po)); $farAi = [Math]::Max($farAi, [Math]::Abs($a - $pa))
        $expected = if ($pa -gt 12.18) { 'AI' } elseif ($pa -gt 5.51) { 'AI?' } elseif ($po -le -1.828) { 'o' } else { 'none' }
        $got = Mark $image
        if (-not $got) { $got = 'none' }
        $seen[$expected]++
        $near = [Math]::Min([Math]::Abs($pa - 5.51), [Math]::Abs($pa - 12.18)) -le $tolerance
        if ($got -cne $expected -and -not $near) { $other += "$name $got, Python $expected ($pa, $po)" }
    }
    Say 'o: the scores are the Python detector''s' ($farOriginal -le 0.01) ('at most {0:F4} apart' -f $farOriginal)
    Say 'AI: the scores are the Python detector''s' ($farAi -le $tolerance) ('at most {0:F3} apart' -f $farAi)
    Say 'the same marks' ($other.Count -eq 0) $(if ($other.Count) { $other -join '; ' } else { ($seen.GetEnumerator() | Sort-Object Name | ForEach-Object { "$($_.Name) $($_.Value)" }) -join ', ' })

    # A long list, and a picture from its end asked for: it is next. The
    # same files again under other sizes in bytes, which makes them new.
    $readings.Clear()
    $again = { param($number) $of = $images[$number % $images.Count]; Image $of.path $of.width $of.height (1000000000 + $number) }
    $many = [AntiDupl.NET.Core.CoreResult[]]@(for ($n = 0; $n -lt 300; $n++) { Result (& $again (2 * $n)) (& $again (2 * $n + 1)) })
    $marks.Queue($many)
    [void]$marks.Mark($many[299].first, $true, [ref]$tip)
    $waiting = $stack.ToArray()
    $place = -1
    for ($n = $waiting.Count - 1; $n -ge 0; $n--) { if ($waiting[$n].Item2.size -eq $many[299].first.size) { $place = $waiting.Count - 1 - $n; break } }
    Say 'a picture asked for moves up to be next' ($waiting.Count -gt 500 -and $place -le 4) "$($waiting.Count) waiting, $(if ($place -ge 0) { "$place before it" } else { 'it is taken' })"
    $until = [DateTime]::UtcNow.AddSeconds(1)
    while ([DateTime]::UtcNow -lt $until) { [Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 20 }
    $clock.Restart()
    $marks.Dispose()
    Say 'closing while it works' ($stack.Count -gt 100 -and $clock.Elapsed.TotalSeconds -lt 5) ('{0:F2} s, {1} left unread' -f $clock.Elapsed.TotalSeconds, $stack.Count)
}
else { $marks.Dispose() }
$core.Dispose()
$(if ($bad) { "FAIL: $bad" } else { 'PASS' })
exit [int]($bad -gt 0)
