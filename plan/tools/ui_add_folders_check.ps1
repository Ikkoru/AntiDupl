# Paths > Add Folder with two folders chosen at once: each becomes a search
# path of its own (PASS/FAIL). The listed search folder is removed from disk
# before the dialog opens, so that it opens in the program's folder: chosen
# inside a listed folder, the two would be dropped as already covered, and
# the check could not tell that from the dialog returning nothing.
#
#   pwsh -File ui_add_folders_check.ps1 -Exe <bin\Release\AntiDupl.NET.WinForms.exe> -s <new scratch folder>
param([string]$Exe, [string]$s)
. (Join-Path $PSScriptRoot 'ui_automation.ps1')
$gone = Join-Path $s 'listed'
New-Item -ItemType Directory -Force $gone | Out-Null
$failed = $true
try {
    Initialize-AdSettings $Exe $s
    Disable-AdUpdateCheck $s
    $p = Start-Process -FilePath $Exe -ArgumentList '-s', "`"$s`"", '-search', "`"$gone`"" -PassThru
    $script:AdStarted.Add($p)
    $main = Wait-AdMain $p
    if (-not $main) { throw 'main window not found' }
    $toolbar = $main.FindFirst($TS::Children, (New-AdCondition $AE::ControlTypeProperty $CT::ToolBar))
    Send-AdClick @($toolbar.FindAll($TS::Children, (New-AdCondition $AE::ControlTypeProperty $CT::Button)))[4] $toolbar
    $isWindow = New-AdCondition $AE::ControlTypeProperty $CT::Window
    $form = Wait-AdUntil { @($main.FindAll($TS::Children, $isWindow)) | Select-Object -First 1 }
    if (-not $form) { throw 'the folders window did not open' }
    [IO.Directory]::Delete($gone)
    Send-AdButton $form 'Add Folder'
    # Not the desktop's windows: one window not responding there makes
    # each walk over them take seconds.
    $picker = Wait-AdUntil {
        @($form.FindAll($TS::Children, $isWindow)) + @($main.FindAll($TS::Children, $isWindow)) |
            Where-Object { $_.Current.ClassName -eq '#32770' } | Select-Object -First 1
    } 15
    if (-not $picker) { throw 'no folder dialog' }
    # The dialog lists its folder after it shows: until two reads agree.
    $seen = @{}
    $items = @(Wait-AdUntil {
        $now = @($picker.FindAll($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::ListItem)))
        $same = $now.Count -ge 2 -and $seen.Count -eq $now.Count
        $seen.Count = $now.Count
        if ($same) { $now }
    } 10 250)
    if ($items.Count -lt 2) { throw 'the folder dialog lists no two folders' }
    $chosen = $items[0].Current.Name, $items[1].Current.Name
    $items[0].GetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern).Select()
    $items[1].GetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern).AddToSelection()
    Start-Sleep -Milliseconds 700
    # The dialog's own button: AutomationId 1 alone also finds a list item.
    $ok = @($picker.FindAll($TS::Children, [Windows.Automation.Condition]::TrueCondition)) |
        Where-Object { $_.Current.ClassName -eq 'Button' -and $_.Current.AutomationId -eq '1' } | Select-Object -First 1
    [AdUiNative]::PostMessage([IntPtr]$ok.Current.NativeWindowHandle, 0x00F5, [IntPtr]0, [IntPtr]0) | Out-Null
    $missing = $chosen
    Wait-AdUntil {
        $names = @($form.FindAll($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::CheckBox))) | ForEach-Object { $_.Current.Name }
        $script:missing = @($chosen | Where-Object { $name = $_; -not ($names | Where-Object { (Split-Path -Leaf $_) -eq $name }) })
        $script:missing.Count -eq 0
    } 10 | Out-Null
    $failed = $missing.Count -gt 0
    if ($failed) { "FAIL not listed: $($missing -join ', ')" } else { "PASS both listed: $($chosen -join ', ')" }
    Send-AdButton $form 'Cancel'
} finally { Stop-AdStrays }
if ($failed) { exit 1 }
