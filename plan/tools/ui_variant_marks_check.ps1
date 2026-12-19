# The variant marks of the Difference column and the list of which pairs
# are shown (all, unmarked, marked), in the running program, in a new
# scratch settings folder (PowerShell 7). -Cases is the cases folder a run
# of tile_cases.py left; the pairs used are copied into the scratch folder.
# The search is SSIM's at 50 %, where every copy and edit is a pair. Prints
# one line per check, PASS or FAIL:
# (1) the Options dialog has the marks' check box, ticked, and the one for
#     the pairs over the threshold, not ticked;
# (2) the list shows a row for each pair, the marks in front of the number,
#     and as many of them as the log's readings give by the marks' rule;
# (3) the tool bar's list counts the unmarked and the marked ones, and each
#     choice shows those rows only;
# (4) the status bar says how many of how many are shown;
# (5) with the unmarked ones shown, selecting all and pressing the tool
#     bar's mistake button takes the unmarked pairs and no marked one;
# (6) with none left to show, the button and the mistake key do nothing;
# (7) undo brings them back, in the filtered list;
# (8) with the marked ones shown, the key takes the pair of the row it was
#     pressed on and no other;
# (9) the log's lines: the filter, all rows' count, the readings.
#   ui_variant_marks_check.ps1 -Exe <exe> -s <new scratch folder> -Cases <folder> [-Picture <png>]
param([string]$Exe, [string]$s, [string]$Cases, [string]$Picture)
. (Join-Path $PSScriptRoot 'ui_automation.ps1')
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class AdKeys {
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, IntPtr p);
    [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
    [DllImport("user32.dll")] static extern bool AttachThreadInput(uint a, uint b, bool attach);
    [DllImport("user32.dll")] static extern bool GetKeyboardState(byte[] s);
    [DllImport("user32.dll")] static extern bool SetKeyboardState(byte[] s);
    [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
    // A key with Ctrl held, as the window's thread sees the keyboard: a
    // posted message alone carries no modifier.
    public static void Control(IntPtr h, int key) {
        uint own = GetCurrentThreadId(), other = GetWindowThreadProcessId(h, IntPtr.Zero);
        if (!AttachThreadInput(own, other, true)) throw new InvalidOperationException("no shared input");
        byte[] state = new byte[256];
        try {
            GetKeyboardState(state);
            byte before = state[0x11];
            state[0x11] = 0x80; SetKeyboardState(state);
            SendMessage(h, 0x0100, (IntPtr)0x11, (IntPtr)1);
            SendMessage(h, 0x0100, (IntPtr)key, (IntPtr)1);
            SendMessage(h, 0x0101, (IntPtr)key, (IntPtr)1);
            state[0x11] = before; SetKeyboardState(state);
            SendMessage(h, 0x0101, (IntPtr)0x11, (IntPtr)1);
        } finally { AttachThreadInput(own, other, false); }
    }
}
"@

function Say([bool]$ok, [string]$text) { "{0} {1}" -f $(if ($ok) { 'PASS' } else { 'FAIL' }), $text }

# The list's rows: each one's cell texts.
function Get-Rows($grid) {
    $rows = @()
    foreach ($row in @($grid.FindAll($TS::Children, [Windows.Automation.Condition]::TrueCondition))) {
        $texts = @()
        foreach ($e in @($row.FindAll($TS::Children, [Windows.Automation.Condition]::TrueCondition))) {
            $pattern = $null
            if ($e.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern, [ref]$pattern)) { $texts += [string]$pattern.Current.Value }
        }
        $difference = @($texts | Where-Object { $_ -match '^([!#=]+ )?\d+\.\d\d\*?$' })
        if ($difference.Count -eq 1) {
            $rows += [pscustomobject]@{ Difference = $difference[0]; Marked = $difference[0] -match '^[!#=]'; Text = $texts -join "`t" }
        }
    }
    return , $rows
}

# ResultMarks' rule, by a log line's pair.
function Test-Marked($pair) {
    ($pair.peak -gt 2) -or ($pair.sharedTiles -ge 0.5 -and $pair.largestDifference -ge 24) -or ($pair.sharedTiles -ge 0.2 -and $pair.sharedTiles -lt 1)
}

function Read-Log { @(Get-Content -LiteralPath (Join-Path $s 'decisions.jsonl') -Encoding utf8 | ForEach-Object { $_ | ConvertFrom-Json }) }

function Get-Filter($main) { Get-AdLists $main | Where-Object { (Get-AdListValue $_) -match '^(All|Unmarked|Marked): ' } | Select-Object -First 1 }

function Select-Filter($main, [string]$Name) {
    $list = Get-Filter $main
    $item = Get-AdListItems $list | Where-Object { $_ -like "${Name}:*" } | Select-Object -First 1
    Select-AdListItem $list $item
    Start-Sleep -Milliseconds 800
}

# Waits until the log has one more line of the event than before the key
# or button, and the action is over: its line is written first, then a
# progress window opens over the main one and closes.
function Get-LogCount([string]$event) { @(Read-AdLog $s $event).Count }
function Wait-Action([string]$event, [int]$before) {
    Wait-AdUntil { (Get-LogCount $event) -gt $before } 10 | Out-Null
    Start-Sleep -Milliseconds 300
    Wait-AdEnabled $main
}

$names = 'copy as jpeg', 'reduced', 'same pixels', 'edit of a part', 'faint edit of a part', 'soft edit of a part', 'edit of most'
try {
    New-Item -ItemType Directory -Path $s | Out-Null
    $images = Join-Path $s 'images'
    foreach ($name in $names) { Copy-Item -LiteralPath (Join-Path $Cases $name) -Destination (Join-Path $images $name) -Recurse }

    $p, $main = Start-AdBuild $Exe $s
    $dialog = Open-AdOptions $p $main
    $boxes = @($dialog.FindAll($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::CheckBox)))
    $state = foreach ($text in '*identical in places but not all over*', '*over the threshold too*') {
        $box = $boxes | Where-Object { $_.Current.Name -like $text } | Select-Object -First 1
        if ($box) { [string]$box.GetCurrentPattern([Windows.Automation.TogglePattern]::Pattern).Current.ToggleState } else { 'missing' }
    }
    Say (($state -join ' ') -eq 'On Off') "(1) the options' check boxes: $($state -join ', ')"
    if ($Picture) { Save-AdWindowPicture $dialog ($Picture -replace '\.png$', '-options.png') }
    Send-AdButton $dialog 'Cancel'
    Wait-AdEnabled $main
    Stop-AdBuild $p $main

    $profile = Get-ChildItem -LiteralPath $s -Recurse -Filter default.xml | Select-Object -First 1
    $x = [xml](Get-Content -LiteralPath $profile.FullName -Raw -Encoding utf8)
    # The profile holds each setting twice (field and property); both.
    foreach ($name in 'algorithmComparing', 'AlgorithmComparing') { $x.SelectSingleNode("//compareOptions/$name").InnerText = 'SSIM' }
    foreach ($name in 'thresholdDifference', 'ThresholdDifference') { $x.SelectSingleNode("//compareOptions/$name").InnerText = '50' }
    $x.Save($profile.FullName)

    $p, $main, $null = Start-AdSearch $Exe $s $images
    Expand-AdWindow $main
    $grid = $main.FindFirst($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::DataGrid))
    $h = [IntPtr]$grid.Current.NativeWindowHandle
    $toolbar = $main.FindFirst($TS::Children, (New-AdCondition $AE::ControlTypeProperty $CT::ToolBar))
    $buttons = @($toolbar.FindAll($TS::Children, (New-AdCondition $AE::ControlTypeProperty $CT::Button)))
    $undo, $mistake = $buttons[6], $buttons[8]
    function Send-Mistake { [AdUiNative]::PostMessage($h, 0x0100, [IntPtr]0x65, [IntPtr]1) | Out-Null } # number pad 5

    # (2)
    $all = Get-Rows $grid
    $marked = @($all | Where-Object Marked)
    if ($Picture) { Save-AdWindowPicture $main $Picture }
    Say ($all.Count -eq $names.Count -and $marked.Count -eq 4) "(2) $($all.Count) rows, $($marked.Count) marked: $(($all.Difference) -join ' | ')"

    # (3), (4)
    $items = @(Get-AdListItems (Get-Filter $main))
    $free = $all.Count - $marked.Count
    $wanted = "All: $($all.Count)", "Unmarked: $free of $($all.Count)", "Marked: $($marked.Count) of $($all.Count)"
    Say (($items -join '|') -eq ($wanted -join '|')) "(3) the list of filters: $($items -join ' | ')"
    Select-Filter $main 'Marked'
    $shown = Get-Rows $grid
    Say ($shown.Count -eq $marked.Count -and -not @($shown | Where-Object { -not $_.Marked }).Count) "(3) marked: $(($shown.Difference) -join ' | ')"
    Select-Filter $main 'Unmarked'
    $shown = Get-Rows $grid
    Say ($shown.Count -eq $free -and -not @($shown | Where-Object Marked).Count) "(3) unmarked: $(($shown.Difference) -join ' | ')"
    $bar = $main.FindFirst($TS::Children, (New-AdCondition $AE::ControlTypeProperty $CT::StatusBar))
    $texts = @($bar.FindAll($TS::Descendants, [Windows.Automation.Condition]::TrueCondition) | ForEach-Object { $_.Current.Name })
    Say ($texts -contains "Total: $free of $($all.Count)") "(4) the status bar: $($texts -join ' | ')"

    # (5) Ctrl+A, then the button.
    [AdKeys]::Control($h, 0x41)
    Start-Sleep -Milliseconds 500
    $texts = @($bar.FindAll($TS::Descendants, [Windows.Automation.Condition]::TrueCondition) | ForEach-Object { $_.Current.Name })
    $taken = Get-LogCount 'action'
    Send-AdClick $mistake $toolbar
    Wait-Action 'action' $taken
    $action = @(Read-Log | Where-Object { $_.event -eq 'action' })[-1]
    Select-Filter $main 'All'
    $left = Get-Rows $grid
    Say (($texts -contains "Selected: $free") -and $action.pairs.Count -eq $free -and -not @($action.pairs | Where-Object { Test-Marked $_ }).Count -and
        $left.Count -eq $marked.Count -and -not @($left | Where-Object { -not $_.Marked }).Count) `
        "(5) all unmarked taken: $($action.pairs.Count) pairs in the log, left: $(($left.Difference) -join ' | ')"

    # (6) An empty filtered list.
    Select-Filter $main 'Unmarked'
    $before = @(Read-Log | Where-Object { $_.event -eq 'action' }).Count
    # Nothing is to happen, so there is nothing to wait for but time.
    Send-Mistake
    Start-Sleep -Seconds 2
    Send-AdClick $mistake $toolbar
    Start-Sleep -Seconds 2
    $after = @(Read-Log | Where-Object { $_.event -eq 'action' }).Count
    $empty = (Get-Rows $grid).Count
    Select-Filter $main 'Marked'
    $still = Get-Rows $grid
    Say ($empty -eq 0 -and $before -eq $after -and $still.Count -eq $marked.Count) "(6) nothing to show: $empty rows, $($after - $before) actions, $($still.Count) marked pairs still there"

    # (7)
    Select-Filter $main 'Unmarked'
    $undone = Get-LogCount 'undo'
    Send-AdClick $undo $toolbar
    Wait-Action 'undo' $undone
    $back = Get-Rows $grid
    Say ($back.Count -eq $free -and -not @($back | Where-Object Marked).Count) "(7) undone: $(($back.Difference) -join ' | ')"

    # (8) One row down, where the list's row and the core's result differ.
    Select-Filter $main 'Marked'
    $rows = Get-Rows $grid
    [AdUiNative]::PostMessage($h, 0x0100, [IntPtr]0x24, [IntPtr]1) | Out-Null # Home
    Start-Sleep -Milliseconds 400
    [AdUiNative]::PostMessage($h, 0x0100, [IntPtr]0x28, [IntPtr]1) | Out-Null # Down
    Start-Sleep -Milliseconds 400
    $taken = Get-LogCount 'action'
    Send-Mistake
    Wait-Action 'action' $taken
    $now = Get-Rows $grid
    $gone = @($rows | Where-Object { $_.Text -notin $now.Text })
    $action = @(Read-Log | Where-Object { $_.event -eq 'action' })[-1]
    # The log takes the pair from the list, the action from the core: the
    # row gone must be the logged pair's, by its mark and its difference.
    $pair = $action.pairs[0]
    $logged = '{0} {1:F2}' -f $(if ($pair.sharedTiles -ge 0.5 -and $pair.largestDifference -ge 24) { '#' } else { '=' }), $pair.difference
    Say ($now.Count -eq $rows.Count - 1 -and $gone.Count -eq 1 -and $gone[0].Text -eq $rows[1].Text -and $gone[0].Difference -eq $logged) `
        "(8) the key on the second marked row ($($rows[1].Difference)) took: $(($gone.Difference) -join ' | ') (logged: $logged)"
    Select-Filter $main 'All'
    $final = Get-Rows $grid
    Say ($final.Count -eq $all.Count - 1 -and @($final | Where-Object { -not $_.Marked }).Count -eq $free) "(8) all of them: $(($final.Difference) -join ' | ')"

    # (9)
    $readings = $action.pairs[0]
    $settings = $action.settings
    Say ($action.schema -eq 11 -and $action.filter -eq 'Marked' -and $action.rows -eq $marked.Count -and $action.rowsAll -eq $all.Count -and
        (Test-Marked $readings) -and $settings.tileMarks -eq $true -and $settings.tilePairs -eq $false) `
        "(9) the log: schema $($action.schema), filter $($action.filter), row $($action.row) of $($action.rows), $($action.rowsAll) in all, sharedTiles $($readings.sharedTiles), largestDifference $($readings.largestDifference)"
    Stop-AdBuild $p $main
} finally { Stop-AdStrays }
