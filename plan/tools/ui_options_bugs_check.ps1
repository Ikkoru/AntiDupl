# The Options dialog's guards and buttons, and the results limit, in the
# running program (T98's bugs):
# * with only HEIF ticked among the file types, JPEG stays unticked (the
#   guard that keeps one type ticked must count HEIF, AVIF and JXL);
# * OK is greyed while nothing changed (the folder lists compared by
#   content), and a change to "Remember the threshold of each algorithm",
#   to a difftool field or to a highlight setting alone makes it pressable;
# * Cancel leaves the first two as they were; OK keeps a highlight change;
# * a search that reaches "Maximal count of results" says so in a message.
# Prints ok/FAIL per check and PASS or FAIL at the end. -Folder, searched
# with its subfolders, needs at least three duplicate pairs.
#   pwsh -File ui_options_bugs_check.ps1 -Exe <bin\Release\AntiDupl.NET.WinForms.exe> -s <new scratch folder> -Folder <images>
param([string]$Exe, [string]$s, [string]$Folder,
    [string]$RememberLabel = 'Remember the threshold of each algorithm',
    [string]$DiffPathLabel = 'Executable path:', [string]$HighlightLabel = 'Highlight differences')
. (Join-Path $PSScriptRoot 'ui_automation.ps1')
$script:failures = 0
function Check([string]$what, [string]$got, [string]$expected) {
    $ok = $got -eq $expected
    if (-not $ok) { $script:failures++ }
    "$(if ($ok) { 'ok  ' } else { 'FAIL' }) ${what}: '$got'$(if (-not $ok) { ", expected '$expected'" })"
}
function Open-Page($dialog, [string]$Name) {
    $tab = $dialog.FindFirst($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::Tab))
    $item = $tab.FindFirst($TS::Children, (New-Object Windows.Automation.AndCondition(
        (New-AdCondition $AE::NameProperty $Name), (New-AdCondition $AE::ControlTypeProperty $CT::TabItem))))
    Show-AdTab $item $tab
}
function Get-Box($dialog, [string]$Name) {
    $box = $dialog.FindFirst($TS::Descendants, (New-Object Windows.Automation.AndCondition(
        (New-AdCondition $AE::NameProperty $Name), (New-AdCondition $AE::ControlTypeProperty $CT::CheckBox))))
    if (-not $box) { throw "no box '$Name'" }
    $box
}
function Toggled($box) { [string]$box.GetCurrentPattern([Windows.Automation.TogglePattern]::Pattern).Current.ToggleState }
# Waits for the change; a guard that switches the box back shows as none.
function Switch-Box($box) {
    $was = Toggled $box
    $box.GetCurrentPattern([Windows.Automation.TogglePattern]::Pattern).Toggle()
    Wait-AdUntil { (Toggled $box) -ne $was } 1 50 | Out-Null
}
# A labelled box's text field: its panel carries the label's name.
function Get-Edit($dialog, [string]$Label) {
    $panel = $dialog.FindFirst($TS::Descendants, (New-Object Windows.Automation.AndCondition(
        (New-AdCondition $AE::NameProperty $Label), (New-AdCondition $AE::ControlTypeProperty $CT::Pane))))
    if (-not $panel) { throw "no panel '$Label'" }
    $panel.FindFirst($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::Edit))
}
function Get-Text($edit) { $edit.GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern).Current.Value }
function Set-Text($edit, [string]$text) {
    $edit.SetFocus()
    $edit.GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern).SetValue($text)
    Wait-AdValue { Get-Text $edit } $text 2 | Out-Null
}
function Get-OkEnabled($dialog) {
    $ok = $dialog.FindFirst($TS::Descendants, (New-Object Windows.Automation.AndCondition(
        (New-AdCondition $AE::NameProperty 'OK'), (New-AdCondition $AE::ControlTypeProperty $CT::Button))))
    [string]$ok.Current.IsEnabled
}
function Close-Dialog($dialog, [string]$Button) { Send-AdButton $dialog $Button; Wait-AdEnabled $main }

$types = 'BMP', 'GIF', 'JPEG', 'PNG', 'TIFF', 'EMF', 'WMF', 'EXIF', 'ICON', 'JP2', 'PSD', 'DDS', 'TGA', 'WEBP'
try {
    $p, $main = Start-AdBuild $Exe $s

    $dialog = Open-AdOptions $p $main
    Open-Page $dialog 'Search'
    $heif = Get-Box $dialog 'HEIF'
    if ((Toggled $heif) -ne 'On') { Switch-Box $heif }
    foreach ($t in $types) { $box = Get-Box $dialog $t; if ((Toggled $box) -eq 'On') { Switch-Box $box } }
    Start-Sleep -Milliseconds 300 # for a guard that ticks a box a moment later
    Check 'only HEIF ticked: JPEG stays unticked' (Toggled (Get-Box $dialog 'JPEG')) 'Off'
    Close-Dialog $dialog 'Cancel'

    $dialog = Open-AdOptions $p $main
    Open-Page $dialog 'Compare'
    Start-Sleep -Milliseconds 500 # for a change the dialog reports late
    Check 'a dialog just opened: OK greyed' (Get-OkEnabled $dialog) 'False'
    $remember = Toggled (Get-Box $dialog $RememberLabel)
    Switch-Box (Get-Box $dialog $RememberLabel)
    Check 'remember changed alone: OK can be pressed' (Wait-AdValue { Get-OkEnabled $dialog } 'True') 'True'
    Close-Dialog $dialog 'Cancel'

    $dialog = Open-AdOptions $p $main
    Open-Page $dialog 'Compare'
    Check 'Cancel kept remember' (Toggled (Get-Box $dialog $RememberLabel)) $remember
    Open-Page $dialog 'Image Difftool'
    $path = Get-Text (Get-Edit $dialog $DiffPathLabel)
    $edit = Get-Edit $dialog $DiffPathLabel
    Set-Text $edit 'no such tool.exe'
    # A key released in the box, as typing ends: a build whose box reports
    # changes only on a key release then takes the text as typed.
    [AdUiNative]::PostMessage([IntPtr]$edit.Current.NativeWindowHandle, 0x0101, [IntPtr]0x23, [IntPtr]0xC0000001) | Out-Null # WM_KEYUP, End
    Check 'the difftool path took the text' (Get-Text (Get-Edit $dialog $DiffPathLabel)) 'no such tool.exe'
    Check 'difftool path changed alone: OK can be pressed' (Wait-AdValue { Get-OkEnabled $dialog } 'True') 'True'
    Close-Dialog $dialog 'Cancel'

    $dialog = Open-AdOptions $p $main
    Open-Page $dialog 'Image Difftool'
    Check 'Cancel kept the difftool path' (Get-Text (Get-Edit $dialog $DiffPathLabel)) $path
    Open-Page $dialog 'Highlight'
    $highlight = Toggled (Get-Box $dialog $HighlightLabel)
    Switch-Box (Get-Box $dialog $HighlightLabel)
    Check 'highlight switched alone: OK can be pressed' (Wait-AdValue { Get-OkEnabled $dialog } 'True') 'True'
    Close-Dialog $dialog 'OK'

    $dialog = Open-AdOptions $p $main
    Open-Page $dialog 'Highlight'
    Check 'OK kept the highlight switch' (Toggled (Get-Box $dialog $HighlightLabel)) $(if ($highlight -eq 'On') { 'Off' } else { 'On' })
    Close-Dialog $dialog 'Cancel'
    Stop-AdBuild $p $main

    # The limit and the folder go into the profile while the program is closed.
    $profile = Get-ChildItem -LiteralPath $s -Recurse -Filter default.xml | Select-Object -First 1
    $x = [xml](Get-Content -LiteralPath $profile.FullName -Raw)
    # Saved twice, as the field and as the property; loading reads the latter.
    foreach ($name in 'resultCountMax', 'ResultCountMax') { foreach ($n in $x.SelectNodes("//$name")) { $n.InnerText = '2' } }
    $x.SelectSingleNode('//searchPath/CorePathWithSubFolder/path').InnerText = $Folder
    $x.SelectSingleNode('//searchPath/CorePathWithSubFolder/enableSubFolder').InnerText = 'true'
    $x.Save($profile.FullName)

    $p, $main = Start-AdBuild $Exe $s
    $toolbar = $main.FindFirst($TS::Children, (New-AdCondition $AE::ControlTypeProperty $CT::ToolBar))
    Send-AdClick @($toolbar.FindAll($TS::Children, (New-AdCondition $AE::ControlTypeProperty $CT::Button)))[2] $toolbar
    $message = $null
    $deadline = (Get-Date).AddSeconds(90)
    # A message box's text and button are Panes to UI Automation, not Text
    # and Button. Its own window is the one with no search window left.
    $any = [Windows.Automation.Condition]::TrueCondition
    while (-not $message -and (Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 250
        try {
            $message = @(Get-AdWindows $p) | Where-Object { $_.Current.ClassName -eq '#32770' -and
                (@($_.FindAll($TS::Descendants, $any)) | Where-Object { $_.Current.Name -like '*stopped at 2 results*' }) } |
                Select-Object -First 1
        } catch {}
    }
    Check 'a search stopped by the limit says so' ([string][bool]$message) 'True'
    if ($message) {
        Check 'the message comes after the progress window has gone' ([string](@(Get-AdWindows $p) | Where-Object { $_.FindFirst($TS::Descendants, (New-Object Windows.Automation.AndCondition(
            (New-AdCondition $AE::NameProperty 'Stop'), (New-AdCondition $AE::ControlTypeProperty $CT::Button)))) }).Count) '0'
        [AdUiNative]::PostMessage([IntPtr]$message.Current.NativeWindowHandle, 0x0010, [IntPtr]0, [IntPtr]0) | Out-Null # WM_CLOSE
        Wait-AdEnabled $main
    }
    Stop-AdBuild $p $main
} catch { $script:failures++; "FAIL stopped: $_" } finally { Stop-AdStrays }
if ($script:failures) { "FAIL ($($script:failures))" } else { 'PASS' }
