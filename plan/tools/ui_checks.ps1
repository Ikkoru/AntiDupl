# Runs the UI checks beside it (ui_*_check.ps1) one at a time, each in a
# new settings folder, under one settings set, and prints each check's
# result (PASS, FAIL, SKIP, or ? when it printed no verdict) and seconds,
# then a summary with each failing check's first FAIL line. Exits 1 when a
# check failed.
#
#   pwsh -File ui_checks.ps1 -Scratch <folder> [-Exe <AntiDupl.NET.WinForms.exe>]
#        [-Set expanded|defaults] [-Only <name>[,<name>...]] [-Many <folder>] [-Timing] [-List]
#
# -Exe is this checkout's bin\Release build unless given.
# -Scratch holds inputs\ (the folders the checks search, drawn by
# ui_check_inputs.py on first use and kept; rebuildable, so tagged
# CACHEDIR.TAG), temp\ (TEMP for the checks and the builds they start) and
# runs\<time>-<set>\<check>\ (each check's settings folder, output.txt and
# pictures; summary.txt beside them). -Only takes names as -List prints them,
# wildcards allowed. ui_aligned_level_check runs only when -Many names a
# folder for its tens of thousands of pictures, which many_images.py fills
# on first use (-ManyCount; tagged CACHEDIR.TAG when made here); it pins
# the defaults set whatever -Set says. -Timing sets AD_UI_TIMING, so the
# helpers print how long each start, close and settings set took.
# ui_row_change_timing.ps1 measures rather than checks, and is not run.
param(
    [string]$Exe,
    [string]$Scratch,
    [ValidateSet('expanded', 'defaults')][string]$Set = 'expanded',
    [string[]]$Only,
    [string]$Many,
    [int]$ManyCount = 60000,
    [int]$TimeoutMinutes = 20,
    [switch]$Timing,
    [switch]$List
)
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot

# Name, script, the input it searches (a subfolder of inputs\) and the
# parameter that takes it, extra arguments ({run} is the check's run
# folder), and whether the check wants a settings folder that does not
# exist yet (it makes its own).
$checks = @(
    @{ Name = 'add_folders'; Script = 'ui_add_folders_check' }
    @{ Name = 'aligned'; Script = 'ui_aligned_check'; Input = 'aligned'; Arg = '-Search' }
    @{ Name = 'aligned_pairs'; Script = 'ui_aligned_pairs_check'; Input = 'alignedover'; Arg = '-Search' }
    @{ Name = 'aligned_level'; Script = 'ui_aligned_level_check'; Many = $true; New = $true; More = @('-Shots', '{run}\shots'); Minutes = 60 }
    @{ Name = 'animation_sync'; Script = 'ui_animation_sync_check'; Input = 'anim'; Arg = '-Folder' }
    @{ Name = 'butteraugli'; Script = 'ui_butteraugli_check'; More = @('-Shot', '{run}\options.png') }
    @{ Name = 'decision_log'; Script = 'ui_decision_log_check'; Input = 'declog'; Arg = '-Search' }
    @{ Name = 'explained'; Script = 'ui_explained_check'; Input = 'explained\cases\copy-sharpened'; Arg = '-Search' }
    @{ Name = 'explained_peak'; Script = 'ui_explained_check'; Input = 'peak\cases\edit-shape-010'; Arg = '-Search'; More = @('-Reading', 'peak') }
    @{ Name = 'explained_aligned'; Script = 'ui_explained_check'; Input = 'peak\cut\copy-sharpened'; Arg = '-Search'; More = @('-Algorithm', 'ButteraugliAligned') }
    @{ Name = 'explained_aligned_peak'; Script = 'ui_explained_check'; Input = 'peak\cut\edit-shape-010'; Arg = '-Search'; More = @('-Algorithm', 'ButteraugliAligned', '-Reading', 'peak') }
    @{ Name = 'integer_edit'; Script = 'ui_integer_edit_check' }
    @{ Name = 'list_text'; Script = 'ui_list_text_check'; Input = 'listtext'; Arg = '-Folder'; More = @('-Shot', '{run}\list.png') }
    @{ Name = 'options_bugs'; Script = 'ui_options_bugs_check'; Input = 'optbugs'; Arg = '-Folder' }
    @{ Name = 'picture_marks'; Script = 'ui_picture_marks_check'; Input = 'picmarks'; Arg = '-Search'; More = @('-Shot', '{run}\window.png') }
    @{ Name = 'preview'; Script = 'ui_preview_check'; Input = 'preview'; Arg = '-Folder'; More = @('-Shot', '{run}\shot') }
    @{ Name = 'release_profile'; Script = 'ui_release_profile_check'; Release = $true }
    @{ Name = 'restore'; Script = 'ui_restore_check'; Input = 'restore'; Arg = '-Pictures'; New = $true; Bin = $true }
    @{ Name = 'results_list'; Script = 'ui_results_list_check'; Input = 'results'; Arg = '-Folder' }
    @{ Name = 'scale_marks_option'; Script = 'ui_scale_marks_option_check' }
    @{ Name = 'threshold_hint'; Script = 'ui_threshold_hint_check' }
    @{ Name = 'threshold_memory'; Script = 'ui_threshold_memory_check' }
    @{ Name = 'variant_marks'; Script = 'ui_variant_marks_check'; Input = 'tiles\cases'; Arg = '-Cases'; New = $true; More = @('-Picture', '{run}\list.png') }
)
if ($List) { $checks | ForEach-Object { '{0,-24} {1}{2}' -f $_.Name, $_.Script, $(if ($_.Many) { '  (needs -Many)' }) }; return }
if (-not $Scratch) { throw 'give -Scratch <folder> (or -List)' }
if (-not $Exe) { $Exe = Join-Path $here '..\..\bin\Release\AntiDupl.NET.WinForms.exe' }
$Exe = (Resolve-Path -LiteralPath $Exe).Path
$bin = Split-Path $Exe

$selected = @($checks | Where-Object {
    $c = $_
    -not $Only -or @($Only | ForEach-Object { $_ -split ',' } | Where-Object { $c.Name -like $_ -or $c.Script -like $_ })
})
if (-not $selected) { throw "no check matches -Only $($Only -join ',')" }

function New-Tagged([string]$folder, [string]$what) {
    New-Item -ItemType Directory -Force -Path $folder | Out-Null
    $tag = Join-Path $folder 'CACHEDIR.TAG'
    if (-not (Test-Path -LiteralPath $tag)) {
        [IO.File]::WriteAllText($tag, "Signature: 8a477f597d28d172789f06886806bc55`r`n# $what`r`n", [Text.Encoding]::ASCII)
    }
}

New-Item -ItemType Directory -Force -Path $Scratch | Out-Null
$Scratch = (Resolve-Path -LiteralPath $Scratch).Path
$inputs = Join-Path $Scratch 'inputs'
New-Tagged $inputs 'ui_checks.ps1: inputs drawn by ui_check_inputs.py'
$temp = Join-Path $Scratch 'temp'
New-Tagged $temp 'ui_checks.ps1: TEMP of the checks and the builds they start'

# The inputs the selected checks need that are not there yet.
$missing = @($selected | Where-Object { $_.Input } | ForEach-Object { ($_.Input -split '\\')[0] } | Sort-Object -Unique |
    Where-Object { -not (Test-Path -LiteralPath (Join-Path $inputs $_)) })
if ($missing) {
    "drawing inputs: $($missing -join ', ')"
    & py -3 (Join-Path $here 'ui_check_inputs.py') $inputs --only ($missing -join ',') | Out-Null
    if ($LASTEXITCODE) { throw 'ui_check_inputs.py failed' }
}
if (@($selected | Where-Object Many)) {
    if (-not $Many) {
        $selected = @($selected | Where-Object { -not $_.Many })
        'skipping aligned_level: it needs -Many <folder>'
    } else {
        $made = -not (Test-Path -LiteralPath $Many)
        New-Item -ItemType Directory -Force -Path $Many | Out-Null
        if ($made) { New-Tagged $Many 'ui_checks.ps1: pictures drawn by many_images.py' }
        $have = @(Get-ChildItem -LiteralPath $Many -Filter *.png).Count
        if ($have -lt $ManyCount) {
            "drawing $($ManyCount - $have) pictures into $Many"
            & py -3 (Join-Path $here 'many_images.py') $Many $ManyCount
            if ($LASTEXITCODE) { throw 'many_images.py failed' }
        }
    }
}

$runs = Join-Path $Scratch "runs\$(Get-Date -Format 'yyyyMMdd-HHmmss')-$Set"
New-Item -ItemType Directory -Path $runs | Out-Null
$env:TEMP = $temp; $env:TMP = $temp
$env:AD_SETTINGS = $Set
if ($Timing) { $env:AD_UI_TIMING = '1' } else { Remove-Item Env:AD_UI_TIMING -ErrorAction SilentlyContinue }

# Builds and check scripts still running whose command line names a folder:
# a check that hung, or a build a failing check left behind.
function Stop-Leftovers([string]$folder) {
    foreach ($p in @(Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and $_.CommandLine.Contains($folder) -and $_.ProcessId -ne $PID })) {
        "ended a leftover $($p.Name) ($($p.ProcessId))"
        Stop-Process -Id $p.ProcessId -ErrorAction SilentlyContinue
    }
}

$results = @()
$total = [Diagnostics.Stopwatch]::StartNew()
foreach ($c in $selected) {
    $run = Join-Path $runs $c.Name
    New-Item -ItemType Directory -Path $run | Out-Null
    $s = Join-Path $run 's'
    if (-not $c.New) { New-Item -ItemType Directory -Path $s | Out-Null }
    $argv = if ($c.Bin) { @('-Bin', $bin) } else { @('-Exe', $Exe) }
    if ($c.Release) {
        # A settings folder as the build writes it, for the check to copy.
        $from = Join-Path $run 'from'
        New-Item -ItemType Directory -Path $from | Out-Null
        . (Join-Path $here 'ui_automation.ps1')
        try { Initialize-AdSettings $Exe $from $Set; Copy-AdFreshSettings $Exe $from } finally { Stop-AdStrays }
        $argv += @('-Scratch', (Join-Path $run 'release'), '-From', $from)
    } else {
        $argv += @('-s', $s)
    }
    if ($c.Input) { $argv += @($c.Arg, (Join-Path $inputs $c.Input)) }
    if ($c.Many) { $argv += @('-Many', $Many) }
    $argv += @($c.More | Where-Object { $_ } | ForEach-Object { $_ -replace '\{run\}', $run })
    $log = Join-Path $run 'output.txt'
    "######## $($c.Name)"
    "$($c.Script) $($argv -join ' ')" | Set-Content -LiteralPath $log -Encoding utf8
    $minutes = if ($c.Minutes) { $c.Minutes } else { $TimeoutMinutes }
    $watchdog = Start-ThreadJob -ArgumentList $run, $minutes -ScriptBlock {
        param($folder, $minutes)
        Start-Sleep -Seconds ($minutes * 60)
        foreach ($p in @(Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and $_.CommandLine.Contains($folder) })) {
            Stop-Process -Id $p.ProcessId -ErrorAction SilentlyContinue
        }
    }
    $clock = [Diagnostics.Stopwatch]::StartNew()
    # What the check writes to its error stream: an uncaught error can
    # leave the exit code 0.
    $errors = New-Object Collections.Generic.List[string]
    $out = @(& pwsh -NoProfile -File (Join-Path $here "$($c.Script).ps1") @argv *>&1 |
        ForEach-Object { if ($_ -is [Management.Automation.ErrorRecord]) { $errors.Add("$_") }; "$_" } |
        Tee-Object -FilePath $log -Append)
    $code = $LASTEXITCODE
    $seconds = [int]$clock.Elapsed.TotalSeconds
    $timedOut = $watchdog.State -eq 'Completed'
    Stop-Job $watchdog; Remove-Job $watchdog -Force
    $left = @(Stop-Leftovers $run)
    $left | Tee-Object -FilePath $log -Append

    # Verdict lines start the line: PASS/ok, FAIL, SKIP. A count line such
    # as "FAIL (2)" or "FAIL: 2" repeats the lines before it.
    $fails = @($out | Where-Object { $_ -match '^\s*FAIL\b' -and $_ -notmatch '^\s*FAIL\s*(\(\d+\)|: \d+)\s*$' })
    $passes = @($out | Where-Object { $_ -match '^\s*(PASS|ok)\b' })
    $skips = @($out | Where-Object { $_ -match '^\s*SKIP\b' })
    $result = if ($timedOut) { 'FAIL' }
        elseif ($c.Name -eq 'list_text' -and $code -eq 2) { 'SKIP' }
        elseif ($fails -or $code -or $errors.Count) { 'FAIL' }
        elseif ($passes) { 'PASS' }
        else { '?' }
    $note = if ($timedOut) { "timed out after $minutes min" }
        elseif ($fails) { "$($fails.Count) FAIL: $($fails[0].Trim())" }
        elseif ($code -or $errors.Count) { "exit $code; $(@($errors | ForEach-Object { $_ -replace '\x1b\[[0-9;]*m', '' } | Where-Object { $_ -match '\S' }) -join ' ')" }
        else { '' }
    if ($skips) { $note = ($note + " $($skips.Count) SKIP: $($skips[0].Trim())").Trim() }
    if ($out -match 'did not close; ended by process id') { $note = ($note + ' (a build was ended by process id)').Trim() }
    if ($left) { $note = ($note + " ($($left.Count) leftover process(es) ended)").Trim() }
    "== {0} {1} {2} s {3}" -f $c.Name, $result, $seconds, $note | Tee-Object -FilePath $log -Append
    $results += [pscustomobject]@{ Check = $c.Name; Result = $result; Seconds = $seconds; Note = $note }
}

$summary = @(
    "settings set: $Set; build: $Exe"
    ($results | Format-Table -AutoSize -Wrap | Out-String -Width 200).TrimEnd()
    ("{0} checks in {1} s: {2}" -f $results.Count, [int]$total.Elapsed.TotalSeconds,
        (($results | Group-Object Result | Sort-Object Name | ForEach-Object { "$($_.Count) $($_.Name)" }) -join ', '))
)
$summary | Set-Content -LiteralPath (Join-Path $runs 'summary.txt') -Encoding utf8
''
$summary
if (@($results | Where-Object Result -eq 'FAIL')) { exit 1 }
