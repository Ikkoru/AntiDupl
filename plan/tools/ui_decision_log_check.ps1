# Checks a build's decision log and hot-key focus in a new scratch settings
# folder (PowerShell 7; it types a real Ctrl+Z, so the program comes to the
# front): (1) after the tool bar's threshold list opens and closes, the
# focus is back on the results list; (2) Ctrl+Z typed after a mistake by
# hot key writes an "undo" line; (3) a search that finds pairs writes its
# search line and no result lines. The profile asks for SSIM at 50 %. Prints
# one line per check, PASS or FAIL; a build before these fixes fails all three.
#   ui_decision_log_check.ps1 -Exe <exe> -s <new scratch folder> -Search <folder>
# -Search holds a few copies of one picture.
param([string]$Exe, [string]$s, [string]$Search)
. (Join-Path $PSScriptRoot 'ui_automation.ps1')
Add-Type -AssemblyName Microsoft.VisualBasic
Add-Type -Namespace AdLogCheck -Name Kb -MemberDefinition @'
[DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint flags, System.UIntPtr extra);
[DllImport("user32.dll")] public static extern System.IntPtr GetForegroundWindow();
'@
# Brings the program to the front with the focus on its list. Windows can
# refuse AppActivate while another program is in use; UI Automation's
# SetFocus then still does it. Without it, the list opens in a program that
# is only coming forward and the focus goes another way, and the real keys
# would go to whatever is in front.
function Show-Front {
    $h = [IntPtr]$main.Current.NativeWindowHandle
    $front = Wait-AdUntil {
        if ([AdLogCheck.Kb]::GetForegroundWindow() -eq $h -and (Test-OnGrid)) { return $true }
        try { [Microsoft.VisualBasic.Interaction]::AppActivate($p.Id) } catch {}
        $grid.SetFocus()
        $false
    } 10 300
    if (-not $front) { throw 'the program did not come to the front' }
}
function Send-CtrlZ {
    [AdLogCheck.Kb]::keybd_event(0x11, 0, 0, [UIntPtr]::Zero)   # Ctrl down
    [AdLogCheck.Kb]::keybd_event(0x5A, 0, 0, [UIntPtr]::Zero)   # Z down
    [AdLogCheck.Kb]::keybd_event(0x5A, 0, 2, [UIntPtr]::Zero)   # Z up
    [AdLogCheck.Kb]::keybd_event(0x11, 0, 2, [UIntPtr]::Zero)   # Ctrl up
}
try {
    Initialize-AdSettings $Exe $s
    Copy-AdFreshSettings $Exe $s
    $profile = Get-ChildItem -LiteralPath $s -Recurse -Filter default.xml | Select-Object -First 1
    $x = [xml](Get-Content -LiteralPath $profile.FullName -Raw -Encoding utf8)
    # The profile holds each setting twice (field and property); both.
    foreach ($name in 'algorithmComparing', 'AlgorithmComparing') { $x.SelectSingleNode("//compareOptions/$name").InnerText = 'SSIM' }
    foreach ($name in 'thresholdDifference', 'ThresholdDifference') { $x.SelectSingleNode("//compareOptions/$name").InnerText = '50' }
    $x.Save($profile.FullName)

    $p, $main, $null = Start-AdSearch $Exe $s $Search
    $grid = $main.FindFirst($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::DataGrid))
    $toolbar = $main.FindFirst($TS::Children, (New-AdCondition $AE::ControlTypeProperty $CT::ToolBar))
    $combo = @($toolbar.FindAll($TS::Children, (New-AdCondition $AE::ControlTypeProperty $CT::ComboBox)))[0]

    # (1) Focus after the threshold list opens and closes.
    $ec = $combo.GetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern)
    $walker = [Windows.Automation.TreeWalker]::RawViewWalker
    function Test-OnGrid {
        $e = [Windows.Automation.AutomationElement]::FocusedElement
        for ($i = 0; $i -lt 6 -and $e; $i++) { if ($e.Current.ControlType -eq $CT::DataGrid) { return $true }; $e = $walker.GetParent($e) }
        $false
    }
    Show-Front
    $ec.Expand()
    $taken = Wait-AdUntil { $ec.Current.ExpandCollapseState -eq 'Expanded' -and -not (Test-OnGrid) } 3
    Start-Sleep -Milliseconds 300
    $ec.Collapse()
    Start-Sleep -Milliseconds 300 # a focus the list is about to take is no pass
    Wait-AdUntil { Test-OnGrid } 3 | Out-Null
    Start-Sleep -Milliseconds 300 # and it has to stay there
    $focused = [Windows.Automation.AutomationElement]::FocusedElement
    $onGrid = Test-OnGrid
    "{0} (1) focus after the threshold list closed: {1} '{2}'{3}" -f $(if ($onGrid -and $taken) { 'PASS' } else { 'FAIL' }), $focused.Current.ControlType.ProgrammaticName, $focused.Current.ClassName, $(if (-not $taken) { '; the open list never had the focus' })

    # (2) A mistake by hot key, then a real Ctrl+Z.
    [AdUiNative]::PostMessage([IntPtr]$grid.Current.NativeWindowHandle, 0x0100, [IntPtr]0x65, [IntPtr]1) | Out-Null
    Wait-AdUntil { @(Read-AdLog $s 'action').Count } 5 | Out-Null
    Wait-AdEnabled $main
    Show-Front
    Send-CtrlZ
    Wait-AdUntil { @(Read-AdLog $s 'undo').Count } 5 | Out-Null
    Wait-AdEnabled $main
    Stop-AdBuild $p $main
} finally { Stop-AdStrays }

$events = Get-Content -LiteralPath (Join-Path $s 'decisions.jsonl') -Encoding utf8 | Where-Object { $_ -notmatch '"event":"result"' } | ForEach-Object { $_ | ConvertFrom-Json }
$tail = @($events | Where-Object { $_.event -in 'action', 'undo', 'key' } | Select-Object -Last 4)
$undo = @($events | Where-Object { $_.event -eq 'undo' }).Count
"{0} (2) after the mistake and Ctrl+Z: {1}" -f $(if ($undo -ge 1) { 'PASS' } else { 'FAIL' }), (($tail | ForEach-Object { if ($_.event -eq 'key') { "key $($_.hotKey)" } elseif ($_.event -eq 'action') { "action $($_.action)" } else { $_.event } }) -join ', ')

$searchEvent = @($events | Where-Object { $_.event -eq 'search' })[-1]
$resultCount = @(Get-Content -LiteralPath (Join-Path $s 'decisions.jsonl') -Encoding utf8 | Where-Object { $_ -match '"event":"result"' }).Count
$ok = ($searchEvent.pairs -gt 0) -and ($resultCount -eq 0)
"{0} (3) search pairs {1}, result lines written {2}" -f $(if ($ok) { 'PASS' } else { 'FAIL' }), $searchEvent.pairs, $resultCount
