# The scale marks' switch in Options > Defects, in the running program: it
# shows the setting the View menu's item switches, a change waits for OK
# (Cancel leaves the setting as it was), the View menu's item follows the
# dialog, and the setting outlives a restart. Prints ok/FAIL per check and
# PASS or FAIL at the end.
#   pwsh -File ui_scale_marks_option_check.ps1 -Exe <bin\Release\AntiDupl.NET.WinForms.exe> -s <new scratch folder>
param([string]$Exe, [string]$s)
. (Join-Path $PSScriptRoot 'ui_automation.ps1')
$script:failures = 0
function Check([string]$what, [string]$got, [string]$expected) {
    $ok = $got -eq $expected
    if (-not $ok) { $script:failures++ }
    "$(if ($ok) { 'ok  ' } else { 'FAIL' }) ${what}: '$got'$(if (-not $ok) { ", expected '$expected'" })"
}
$label = 'Mark blown-up copies*'
$named = { param($root, $type) @($root.FindAll($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $type))) | Where-Object { $_.Current.Name -like $label } | Select-Object -First 1 }
function Toggled($element) { [string]$element.GetCurrentPattern([Windows.Automation.TogglePattern]::Pattern).Current.ToggleState }
# The dialog's box, on its Defects page.
function Get-Box($dialog) {
    $tab = $dialog.FindFirst($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::Tab))
    $item = $tab.FindFirst($TS::Children, (New-AdCondition $AE::NameProperty 'Defects'))
    Send-AdClick $item $tab
    Start-Sleep -Milliseconds 700
    & $named $dialog $CT::CheckBox
}
# The View menu item's state, read with the menu open.
function Get-MenuState($p, $main) {
    $menu = $main.FindFirst($TS::Descendants, (New-Object Windows.Automation.AndCondition((New-AdCondition $AE::ControlTypeProperty $CT::MenuItem), (New-AdCondition $AE::NameProperty 'View'))))
    $menu.GetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern).Expand()
    Start-Sleep -Milliseconds 700
    $entry = @(Get-AdWindows $p | ForEach-Object { $_.FindAll($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::MenuItem)) }) |
        Where-Object { $_.Current.Name -like $label } | Select-Object -First 1
    $state = if ($entry) { Toggled $entry } else { 'no item' }
    $menu.GetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern).Collapse()
    Start-Sleep -Milliseconds 400
    $state
}
function Get-OkEnabled($dialog) {
    $ok = $dialog.FindFirst($TS::Descendants, (New-Object Windows.Automation.AndCondition(
        (New-AdCondition $AE::NameProperty 'OK'), (New-AdCondition $AE::ControlTypeProperty $CT::Button))))
    [string]$ok.Current.IsEnabled
}

# The View menu is read last in each run of the program: a dialog opened
# right after the menu was used is sometimes never shown.
try {
    $p, $main = Start-AdBuild $Exe $s
    $dialog = Open-AdOptions $p $main
    $box = Get-Box $dialog
    Check 'Defects has the box' ([string][bool]$box) 'True'
    if ($box) {
        Check 'the box shows the setting' (Toggled $box) 'On'
        $box.GetCurrentPattern([Windows.Automation.TogglePattern]::Pattern).Toggle()
        Start-Sleep -Milliseconds 500
        Check 'OK can be pressed after the box alone changed' (Get-OkEnabled $dialog) 'True'
        Send-AdButton $dialog 'Cancel'
        Start-Sleep -Seconds 1

        $dialog = Open-AdOptions $p $main
        $box = Get-Box $dialog
        Check 'Cancel kept the setting' (Toggled $box) 'On'
        $box.GetCurrentPattern([Windows.Automation.TogglePattern]::Pattern).Toggle()
        Start-Sleep -Milliseconds 500
        Send-AdButton $dialog 'OK'
        Start-Sleep -Seconds 1
    }
    Check 'OK switched the marks off: the View menu follows' (Get-MenuState $p $main) 'Off'
    Stop-AdBuild $p $main

    $p, $main = Start-AdBuild $Exe $s
    $dialog = Open-AdOptions $p $main
    $box = Get-Box $dialog
    Check 'the box after a restart' ([string]$(if ($box) { Toggled $box })) 'Off'
    Send-AdButton $dialog 'Cancel'
    Start-Sleep -Seconds 1
    Check 'the View menu after a restart' (Get-MenuState $p $main) 'Off'
    Stop-AdBuild $p $main
} finally { Stop-AdStrays }
"$(if ($script:failures) { "FAIL: $script:failures" } else { 'PASS' })"
