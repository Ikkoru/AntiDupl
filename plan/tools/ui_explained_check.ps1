# The explained score (T73) or, with -Reading peak, the mark for a
# difference that sits in one place (T78), in the running program, in a
# new scratch settings folder (PowerShell 7). The profile asks for
# Butteraugli, or the aligned search with -Algorithm ButteraugliAligned
# (the pair is then one of the folder cut that peak_cases.py makes), at
# -Threshold; -Search holds one pair: for the explained
# score, one that scores over the threshold and that the explanation
# brings under it (a case folder of explained_cases.py, such as
# cases\copy-sharpened); for the peak, an edit that scores under it (one
# of peak_cases.py, such as cases\edit-shape-010). Prints one line per
# check, PASS or FAIL:
# (1) the Options dialog has the option's check box, ticked;
# (2) the pair is in the list with the mark in its Difference cell (* after
#     the number: explained; ! before it: peak);
# (3) the search's line in the decision log says the option was on;
# (4) the line a decision on the pair writes holds its plain score, over
#     its difference, or its peak, over the mark's limit.
# A search started from the command line keeps no results file, so the
# file's round trip is explained_cases.py --record's to check.
#   ui_explained_check.ps1 -Exe <exe> -s <new scratch folder> -Search <folder> [-Threshold 8] [-Reading peak] [-Algorithm ButteraugliAligned]
param([string]$Exe, [string]$s, [string]$Search, [string]$Threshold = '8',
    [ValidateSet('explained', 'peak')][string]$Reading = 'explained',
    [ValidateSet('Butteraugli', 'ButteraugliAligned')][string]$Algorithm = 'Butteraugli')
. (Join-Path $PSScriptRoot 'ui_automation.ps1')
$peak = $Reading -eq 'peak'
$boxText = if ($peak) { '*difference sits in one place*' } else { '*score a pair over the threshold again*' }
$mark = if ($peak) { '!' } else { '*' }
$setting = if ($peak) { 'butteraugliPeak' } else { 'butteraugliExplained' }

# The texts of the result list's cells.
function Get-AdCellTexts($main) {
    $grid = $main.FindFirst($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::DataGrid))
    $values = @()
    foreach ($e in @($grid.FindAll($TS::Descendants, [Windows.Automation.Condition]::TrueCondition))) {
        $pattern = $null
        if ($e.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern, [ref]$pattern)) { $values += $pattern.Current.Value }
    }
    return $values
}

try {
    # First start: writes the scratch profile; the dialog is read there.
    $p, $main = Start-AdBuild $Exe $s
    $dialog = Open-AdOptions $p $main
    $boxes = @($dialog.FindAll($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::CheckBox)))
    $box = $boxes | Where-Object { $_.Current.Name -like $boxText } | Select-Object -First 1
    $on = $box -and $box.GetCurrentPattern([Windows.Automation.TogglePattern]::Pattern).Current.ToggleState -eq 'On'
    "{0} (1) the option's check box: {1}" -f $(if ($on) { 'PASS' } else { 'FAIL' }), $(if ($box) { "'$($box.Current.Name)', ticked: $on" } else { 'not found' })
    Send-AdButton $dialog 'Cancel'
    Stop-AdBuild $p $main

    $profile = Get-ChildItem -LiteralPath $s -Recurse -Filter default.xml | Select-Object -First 1
    $x = [xml](Get-Content -LiteralPath $profile.FullName -Raw -Encoding utf8)
    # The profile holds each setting twice (field and property); both.
    foreach ($name in 'algorithmComparing', 'AlgorithmComparing') { $x.SelectSingleNode("//compareOptions/$name").InnerText = $Algorithm }
    # A crop seldom has the whole picture's proportions.
    if ($Algorithm -eq 'ButteraugliAligned') { foreach ($name in 'ratioControl', 'RatioControl') { $x.SelectSingleNode("//compareOptions/$name").InnerText = 'false' } }
    foreach ($name in 'thresholdDifference', 'ThresholdDifference') { $x.SelectSingleNode("//compareOptions/$name").InnerText = $Threshold }
    $x.Save($profile.FullName)
    $logFile = Join-Path $s 'decisions.jsonl'
    $searchesBefore = @(Get-Content -LiteralPath $logFile -Encoding utf8 | Where-Object { $_ -match '"event":"search"' }).Count

    $p = Start-Process -FilePath $Exe -ArgumentList '-s', "`"$s`"", '-search', "`"$Search`"", '-start' -PassThru
    $script:AdStarted.Add($p)
    # The search is over once its line is in the log.
    for ($i = 0; $i -lt 300; $i++) {
        Start-Sleep -Seconds 1
        $n = @(Get-Content -LiteralPath $logFile -Encoding utf8 | Where-Object { $_ -match '"event":"search"' }).Count
        if ($n -gt $searchesBefore) { break }
    }
    if ($n -le $searchesBefore) { throw 'the search did not finish' }
    Start-Sleep -Seconds 4
    $main = $null
    for ($i = 0; $i -lt 30 -and -not $main; $i++) {
        try {
            $main = @(Get-AdWindows $p) | Where-Object { $_.FindFirst($TS::Children, (New-AdCondition $AE::ControlTypeProperty $CT::ToolBar)) } | Select-Object -First 1
        } catch { Start-Sleep -Seconds 1 }
    }
    $grid = $main.FindFirst($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::DataGrid))

    # (2) The cells' texts: a difference is a number with two decimals.
    $differences = @(Get-AdCellTexts $main | Where-Object { $_ -match '^([!#=]+ )?\d+\.\d\d\*?$' })
    $marked = @($differences | Where-Object { $_.Contains($mark) })
    "{0} (2) Difference cells: {1}" -f $(if ($differences.Count -eq 1 -and $marked.Count -eq 1) { 'PASS' } else { 'FAIL' }), ($differences -join ' | ')

    # A decision on the pair (the mistake hot key), for its line in the log.
    [AdUiNative]::PostMessage([IntPtr]$grid.Current.NativeWindowHandle, 0x0100, [IntPtr]0x65, [IntPtr]1) | Out-Null
    Start-Sleep -Seconds 2
    Stop-AdBuild $p $main
} finally { Stop-AdStrays }

$events = Get-Content -LiteralPath (Join-Path $s 'decisions.jsonl') -Encoding utf8 | ForEach-Object { $_ | ConvertFrom-Json }
$searchEvent = @($events | Where-Object { $_.event -eq 'search' })[-1]
"{0} (3) the search's settings: {3} {1}, schema {2}" -f $(if ($searchEvent.settings.$setting -eq $true) { 'PASS' } else { 'FAIL' }), $searchEvent.settings.$setting, $searchEvent.schema, $setting
$line = Get-Content -LiteralPath (Join-Path $s 'decisions.jsonl') -Encoding utf8 | Where-Object { $_ -match '"event":"action"' } | Select-Object -Last 1
$plain = if ($line -match '"plain":([0-9.]+)') { [double]$Matches[1] } else { 0 }
$difference = if ($line -match '"difference":([0-9.]+)') { [double]$Matches[1] } else { -1 }
$read = if ($line -match '"peak":([0-9.]+)') { [double]$Matches[1] } else { 0 }
if ($peak) {
    # ResultMarks.PEAK_LIMIT, and PEAK_LOW_LIMIT up to PEAK_LOW_DIFFERENCE
    $limit = if ($difference -le 5) { 1.4 } else { 2 }
    "{0} (4) the decision's line: difference {1}, peak {2}" -f $(if ($line -and $read -gt $limit -and $difference -ge 0) { 'PASS' } else { 'FAIL' }), $difference, $read
} else {
    "{0} (4) the decision's line: difference {1}, plain {2}" -f $(if ($line -and $plain -gt $difference -and $difference -ge 0) { 'PASS' } else { 'FAIL' }), $difference, $plain
}
