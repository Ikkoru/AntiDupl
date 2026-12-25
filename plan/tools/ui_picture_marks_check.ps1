# The marks an image has by itself (o, AI, AI?) in the running program, in a
# new scratch settings folder (PowerShell 7). picture_marks_check.ps1 checks
# the rules and the scores; this one that they reach the window: the View
# menu's two items are off at first and switch them on; after the list is
# read, each image's size in the list and in the preview carries the mark
# its two scores in the decision log call for, and no other; the Options
# dialog's two boxes show and change the same settings; both outlive a
# restart. Prints ok/FAIL per check and PASS or FAIL at the end.
#   pwsh -File ui_picture_marks_check.ps1 -Exe <bin\Release\AntiDupl.NET.WinForms.exe> -s <new scratch folder> -Search <folder> [-Shot <png>]
# -Search holds at least two pairs of copies. -Shot saves a picture of the
# window with the marks on.
param([string]$Exe, [string]$s, [string]$Search, [string]$Shot)
. (Join-Path $PSScriptRoot 'ui_automation.ps1')
$script:failures = 0
function Check([string]$what, [string]$got, [string]$expected) {
    $ok = $got -ceq $expected
    if (-not $ok) { $script:failures++ }
    "$(if ($ok) { 'ok  ' } else { 'FAIL' }) ${what}: '$got'$(if (-not $ok) { ", expected '$expected'" })"
}
$O = 'Mark pictures not blown up*'; $AI = 'Mark AI upscales*'
$toggle = [Windows.Automation.TogglePattern]::Pattern
function State($element) { if ($element) { [string]$element.GetCurrentPattern($toggle).Current.ToggleState } else { 'not there' } }
# Runs the block on an item of the open View menu.
function Use-ViewItem($p, $main, [string]$label, [scriptblock]$use) {
    $menu = $main.FindFirst($TS::Descendants, (New-Object Windows.Automation.AndCondition((New-AdCondition $AE::ControlTypeProperty $CT::MenuItem), (New-AdCondition $AE::NameProperty 'View'))))
    $drop = $menu.GetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern)
    $drop.Expand()
    $entry = Wait-AdUntil {
        @(Get-AdWindows $p | ForEach-Object { $_.FindAll($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::MenuItem)) }) |
            Where-Object { $_.Current.Name -like $label } | Select-Object -First 1
    } 5
    & $use $entry
    try { if ($drop.Current.ExpandCollapseState -eq 'Expanded') { $drop.Collapse() } } catch {}
    Start-Sleep -Milliseconds 400
}
function Get-Box($dialog, [string]$label) {
    $tab = $dialog.FindFirst($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::Tab))
    Show-AdTab $tab.FindFirst($TS::Children, (New-AdCondition $AE::NameProperty 'Defects')) $tab
    @($dialog.FindAll($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::CheckBox))) | Where-Object { $_.Current.Name -like $label } | Select-Object -First 1
}
# Every text in the window that starts or ends as an image's size does.
function Get-Sizes($main) {
    @($main.FindAll($TS::Descendants, [Windows.Automation.Condition]::TrueCondition) | ForEach-Object {
        $texts = @($_.Current.Name)
        $pattern = $null
        if ($_.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern, [ref]$pattern)) { $texts += [string]$pattern.Current.Value }
        $texts | Where-Object { $_ -match '\d+ x \d+' }
    } | Select-Object -Unique)
}
# The image's own mark its scores call for; '' for none.
function Wanted($image) {
    if ($image.aiScore -gt 12.18) { 'AI' } elseif ($image.aiScore -gt 5.51) { 'AI?' } elseif ($null -ne $image.originalScore -and $image.originalScore -le -1.828) { 'o' } else { '' }
}
$words = 'o', 'AI', 'AI?'
# The own mark beside a size, before it or after it; $null where the size isn't shown.
function Shown([string[]]$texts, $image) {
    $size = "$($image.width) x $($image.height)"
    $found = @($texts | ForEach-Object { $_ -split "`n" } | Where-Object { $_ -match "(^|\s)$([regex]::Escape($size))(\s|$)" } | ForEach-Object {
        $line = $_
        (@($line -split '\s+' | Where-Object { $words -ccontains $_ }) -join ' ')
    } | Select-Object -Unique)
    if ($found.Count) { $found -join ' and ' } else { 'not shown' }
}

try {
    $p, $main, $null = Start-AdSearch $Exe $s $Search
    Use-ViewItem $p $main $O { param($e) $script:got = State $e }
    Check 'o is off at first' $got 'Off'
    Use-ViewItem $p $main $AI { param($e) $script:got = "$(State $e), enabled $($e.Current.IsEnabled)" }
    Check 'AI is off at first, and can be chosen' $got 'Off, enabled True'
    foreach ($label in $O, $AI) { Use-ViewItem $p $main $label { param($e) $e.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke() } }

    # Until the status bar's progress and the placeholders have gone.
    $quiet = 0
    Wait-AdUntil {
        $texts = @($main.FindAll($TS::Descendants, [Windows.Automation.Condition]::TrueCondition) | ForEach-Object { $_.Current.Name })
        $busy = @($texts | Where-Object { $_ -match '^(Picture|Scale) marks: ' -or ($_ -match '\d+ x \d+' -and $_.Contains([char]0x2026)) }).Count
        if ($busy) { $script:quiet = 0 } else { $script:quiet++ }
        $script:quiet -ge 3
    } 120 300 | Out-Null
    $grid = $main.FindFirst($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::DataGrid))
    # Down and up again: views written with every score read.
    $before = @(Read-AdLog $s 'view').Count
    foreach ($key in 0x28, 0x26) {
        $grid.SetFocus()
        [AdUiNative]::PostMessage([IntPtr]$grid.Current.NativeWindowHandle, 0x0100, [IntPtr]$key, [IntPtr]1) | Out-Null
        $before++
        Wait-AdUntil { @(Read-AdLog $s 'view').Count -ge $before } 10 | Out-Null
        Start-Sleep -Milliseconds 500
        $view = @(Read-AdLog $s 'view')[-1]
        $texts = Get-Sizes $main
        foreach ($side in 'first', 'second') {
            $image = $view.pair.$side
            if (-not $image) { $image = $view.$side }
            Check "row $($view.row), $side ($($image.width) x $($image.height), o $($image.originalScore), AI $($image.aiScore))" (Shown $texts $image) (Wanted $image)
        }
    }
    if ($Shot) { Save-AdWindowPicture $main $Shot }

    $dialog = Open-AdOptions $p $main
    $box = Get-Box $dialog $O
    Check 'the dialog''s boxes' "$(State $box) $(State (Get-Box $dialog $AI))" 'On On'
    $box.GetCurrentPattern($toggle).Toggle()
    Wait-AdUntil { $dialog.FindFirst($TS::Descendants, (New-Object Windows.Automation.AndCondition((New-AdCondition $AE::NameProperty 'OK'), (New-AdCondition $AE::ControlTypeProperty $CT::Button)))).Current.IsEnabled } 5 | Out-Null
    Send-AdButton $dialog 'OK'
    Wait-AdEnabled $main
    Stop-AdBuild $p $main

    $p, $main = Start-AdBuild $Exe $s
    $dialog = Open-AdOptions $p $main
    Check 'after a restart, o switched off in the dialog and AI still on' "$(State (Get-Box $dialog $O)) $(State (Get-Box $dialog $AI))" 'Off On'
    Send-AdButton $dialog 'Cancel'
    Wait-AdEnabled $main
    Stop-AdBuild $p $main
} finally { Stop-AdStrays }
"$(if ($script:failures) { "FAIL: $script:failures" } else { 'PASS' })"
