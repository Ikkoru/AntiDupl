# Checks the aligned search's pairs over the threshold in the running
# program, in a new scratch settings folder (PowerShell 7). -Search holds a
# picture and a recoloured crop of it, and nothing else: a pair that lines
# up and scores far over any threshold.
# (1) Options has the check box, and a profile without the setting leaves
#     the pair out of the aligned search's results;
# (2) with the setting on, the search's line in the decision log says so
#     and the pair is there;
# (3) its Difference cell holds the mark (~) before a number over the
#     threshold;
# (4) the line a decision on the pair writes says it lines up over the
#     threshold ("aligned":"Over").
# Prints one line per check, PASS or FAIL.
#   ui_aligned_pairs_check.ps1 -Exe <exe> -s <new scratch folder> -Search <folder> [-Threshold 12]
param([string]$Exe, [string]$s, [string]$Search, [string]$Threshold = '12')
. (Join-Path $PSScriptRoot 'ui_automation.ps1')
function Show-Check([bool]$ok, [string]$text) { '{0} {1}' -f $(if ($ok) { 'PASS' } else { 'FAIL' }), $text }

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
    $box = $boxes | Where-Object { $_.Current.Name -like '*line up over the threshold*' } | Select-Object -First 1
    Show-Check ([bool]$box) "(1) the option's check box: $(if ($box) { "'$($box.Current.Name)'" } else { 'not found' })"
    Send-AdButton $dialog 'Cancel'
    Wait-AdEnabled $main
    Stop-AdBuild $p $main

    $profile = Get-ChildItem -LiteralPath $s -Recurse -Filter default.xml | Select-Object -First 1
    # The profile holds each setting twice (field and property); both.
    function Set-AdCompare([string]$field, [string]$value) {
        $x = [xml](Get-Content -LiteralPath $profile.FullName -Raw -Encoding utf8)
        foreach ($name in $field, ($field.Substring(0, 1).ToUpper() + $field.Substring(1))) {
            $x.SelectSingleNode("//compareOptions/$name").InnerText = $value
        }
        $x.Save($profile.FullName)
    }
    Set-AdCompare 'algorithmComparing' 'ButteraugliAligned'
    # A crop seldom has the whole picture's proportions.
    Set-AdCompare 'ratioControl' 'false'
    Set-AdCompare 'thresholdDifference' $Threshold

    Set-AdCompare 'alignedPairs' 'false'
    $p, $main, $event = Start-AdSearch $Exe $s $Search
    Show-Check ($event.settings.alignedPairs -eq $false -and $event.pairs -eq 0) "(1) without the setting: alignedPairs $($event.settings.alignedPairs), $($event.pairs) pairs of $($event.images) images"
    Stop-AdBuild $p $main

    Set-AdCompare 'alignedPairs' 'true'
    $p, $main, $event = Start-AdSearch $Exe $s $Search
    Show-Check ($event.settings.alignedPairs -eq $true -and $event.pairs -eq 1) "(2) with it: alignedPairs $($event.settings.alignedPairs), $($event.pairs) pairs, schema $($event.schema)"
    $grid = $main.FindFirst($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::DataGrid))

    # (3) The cells' texts: a difference is a number with two decimals.
    $differences = @(Get-AdCellTexts $main | Where-Object { $_ -match '^([!#=~]+ )?\d+\.\d\d\*?$' })
    $marked = @($differences | Where-Object { $_ -match '^[!#=]*~ ' -and [double]($_ -replace '^\S+ ', '' -replace '\*$', '') -gt [double]$Threshold })
    Show-Check ($differences.Count -eq 1 -and $marked.Count -eq 1) "(3) Difference cells: $($differences -join ' | ')"

    # A decision on the pair (the mistake hot key), for its line in the log.
    [AdUiNative]::PostMessage([IntPtr]$grid.Current.NativeWindowHandle, 0x0100, [IntPtr]0x65, [IntPtr]1) | Out-Null
    Wait-AdUntil { @(Read-AdLog $s 'action').Count } 5 | Out-Null
    Wait-AdEnabled $main
    Stop-AdBuild $p $main
} finally { Stop-AdStrays }

$line = Get-Content -LiteralPath (Join-Path $s 'decisions.jsonl') -Encoding utf8 | Where-Object { $_ -match '"event":"action"' } | Select-Object -Last 1
$aligned = if ($line -match '"aligned":"(\w+)"') { $Matches[1] } else { 'absent' }
$difference = if ($line -match '"difference":([0-9.]+)') { [double]$Matches[1] } else { -1 }
Show-Check ($line -and $aligned -eq 'Over' -and $difference -gt [double]$Threshold) "(4) the decision's line: aligned $aligned, difference $difference"
