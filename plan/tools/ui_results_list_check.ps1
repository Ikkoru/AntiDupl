# The results list's columns and scrolling in the running program: a column
# follows the mouse while its edge is dragged (not only when the button is
# let go), a right click on a header opens a box for its exact width (the
# column follows the typed digits; Enter keeps the width, Esc puts the old
# one back, and the click does not sort), Shift with the wheel scrolls
# sideways, and the wheel over a tooltip scrolls the list under it; a press
# in a column's middle after an edge was hovered resizes nothing, and the
# box's wheel steps one pixel. Prints
# ok/FAIL per check and PASS or FAIL at the end.
#   pwsh -File ui_results_list_check.ps1 -Exe <bin\Release\AntiDupl.NET.WinForms.exe> -s <new scratch folder> -Folder <images>
# <images>: enough duplicate pairs for the list to scroll (the workspace's
# test-images folder). Messages are posted, so the real mouse and keyboard
# are not used; the box opens at wherever the real pointer is.
param([string]$Exe, [string]$s, [string]$Folder)
. (Join-Path $PSScriptRoot 'ui_automation.ps1')
Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public static class AdListNative {
    private delegate bool EnumProc(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] private static extern bool EnumWindows(EnumProc f, IntPtr l);
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr h, out uint id);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetClassName(IntPtr h, StringBuilder s, int n);
    // Every top-level window of the process whose class name holds the text
    // given (Windows Forms names a tooltip's WindowsForms10.tooltips_class32...),
    // shown or not.
    public static IntPtr[] OfClass(int process, string cls) {
        var found = new System.Collections.Generic.List<IntPtr>();
        EnumWindows((h, l) => {
            uint id; GetWindowThreadProcessId(h, out id);
            var sb = new StringBuilder(128);
            if (id == process && GetClassName(h, sb, 128) > 0 && sb.ToString().Contains(cls)) found.Add(h);
            return true;
        }, IntPtr.Zero);
        return found.ToArray();
    }
}
"@
$script:failures = 0
function Check([string]$what, [string]$got, [string]$expected) {
    $ok = $got -eq $expected
    if (-not $ok) { $script:failures++ }
    "$(if ($ok) { 'ok  ' } else { 'FAIL' }) ${what}: '$got'$(if (-not $ok) { ", expected '$expected'" })"
}
function Lp([int]$x, [int]$y) { [IntPtr](($y -shl 16) -bor ($x -band 0xFFFF)) }
function Post($h, [int]$msg, $w, $l) { [AdUiNative]::PostMessage($h, $msg, [IntPtr]$w, $l) | Out-Null }
# The header cells, in display order, with their screen rectangles.
function Get-Headers($grid) {
    @($grid.FindAll($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::Header))) |
        Where-Object { $_.Current.BoundingRectangle.Width -gt 0 } | Sort-Object { $_.Current.BoundingRectangle.X }
}
function Width-Of($grid, [string]$name) {
    $h = Get-Headers $grid | Where-Object { $_.Current.Name -eq $name } | Select-Object -First 1
    [int]$h.Current.BoundingRectangle.Width
}
# A column's sort state, from the name of its cell in the first row
# ("Difference Row 1, Not sorted.").
function Sort-State($grid, [string]$name) {
    $row = $grid.FindFirst($TS::Children, (New-AdCondition $AE::NameProperty 'Row 1'))
    $cell = @($row.FindAll($TS::Children, [Windows.Automation.Condition]::TrueCondition)) |
        Where-Object { $_.Current.Name.StartsWith("$name Row 1") } | Select-Object -First 1
    if ($cell) { $cell.Current.Name } else { '' }
}
function To-Client($h, $x, $y) {
    $pt = New-Object AdUiNative+POINT; $pt.X = [int]$x; $pt.Y = [int]$y
    [AdUiNative]::ScreenToClient($h, [ref]$pt) | Out-Null
    $pt
}
# The width box: a window of the program holding a spinner; its edit's handle.
function Get-WidthBox($p) {
    foreach ($w in @(Get-AdWindows $p)) {
        $edit = $w.FindFirst($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::Edit))
        if ($edit -and $w.FindFirst($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::Spinner))) {
            return [IntPtr]$edit.Current.NativeWindowHandle
        }
    }
    $null
}
# A second try when the box doesn't show: in a program that isn't in front
# a drop-down can close on its own (seen once in four runs).
function Open-WidthBox($p, $gh, $header) {
    $r = $header.Current.BoundingRectangle
    $pt = To-Client $gh ($r.X + $r.Width / 2) ($r.Y + $r.Height / 2)
    $edit = $null
    foreach ($try in 1, 2) {
        Post $gh 0x204 2 (Lp $pt.X $pt.Y) # WM_RBUTTONDOWN
        Post $gh 0x205 0 (Lp $pt.X $pt.Y) # WM_RBUTTONUP
        $deadline = (Get-Date).AddSeconds(5)
        while (-not $edit -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 300; $edit = Get-WidthBox $p }
        if ($edit) { break }
    }
    $edit
}
function Type-Text($h, [string]$text) {
    foreach ($c in $text.ToCharArray()) { Post $h 0x102 ([int]$c) ([IntPtr]1) } # WM_CHAR
    Start-Sleep -Milliseconds 500
}

try {
    Initialize-AdSettings $Exe $s
    $p = Start-Process -FilePath $Exe -ArgumentList '-s', "`"$s`"", '-search', "`"$Folder`"", '-start' -PassThru
    $script:AdStarted.Add($p)
    $deadline = (Get-Date).AddSeconds(40); $main = $null
    while (-not $main -and (Get-Date) -lt $deadline) {
        Start-Sleep -Seconds 1
        try {
            $main = @(Get-AdWindows $p) |
                Where-Object { $_.FindFirst($TS::Children, (New-AdCondition $AE::ControlTypeProperty $CT::ToolBar)) } | Select-Object -First 1
        } catch {}
    }
    if (-not $main) { throw "main window not found" }
    Start-Sleep -Seconds 8
    $grid = $main.FindFirst($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::Table))
    if (-not $grid) { $grid = $main.FindFirst($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::DataGrid)) }
    if (-not $grid) { throw "results list not found" }
    $gh = [IntPtr]$grid.Current.NativeWindowHandle
    $headers = Get-Headers $grid
    Check 'the list has headers' ([string]($headers.Count -ge 3)) 'True'
    $first = $headers[0]; $name = $first.Current.Name
    $r = $first.Current.BoundingRectangle

    # A drag on the first column's right edge: its width changes before the
    # button is let go.
    $before = Width-Of $grid $name
    $edge = To-Client $gh ($r.X + $r.Width - 1) ($r.Y + $r.Height / 2)
    Post $gh 0x200 0 (Lp $edge.X $edge.Y)        # WM_MOUSEMOVE: the sizing cursor
    Start-Sleep -Milliseconds 300
    Post $gh 0x201 1 (Lp $edge.X $edge.Y)        # WM_LBUTTONDOWN
    Post $gh 0x200 1 (Lp ($edge.X + 40) $edge.Y) # WM_MOUSEMOVE, MK_LBUTTON
    Start-Sleep -Milliseconds 500
    $during = Width-Of $grid $name
    Check 'the column widens while the button is held' ([string]($during -ge $before + 30)) 'True'
    Post $gh 0x202 0 (Lp ($edge.X + 40) $edge.Y) # WM_LBUTTONUP
    Start-Sleep -Milliseconds 500
    $after = Width-Of $grid $name
    Check 'and keeps that width when let go' ([string]($after -ge $before + 30 -and [Math]::Abs($after - $during) -le 1)) 'True'

    # After the pointer has been on an edge, the middle of a column is no
    # edge: a press there and a small move (within the drag threshold, so no
    # column is moved) leave both widths alone.
    $hs = Get-Headers $grid; $r1 = $hs[0].Current.BoundingRectangle; $r2 = $hs[1].Current.BoundingRectangle
    $w1 = Width-Of $grid $hs[0].Current.Name; $w2 = Width-Of $grid $hs[1].Current.Name
    $edge = To-Client $gh ($r1.X + $r1.Width - 1) ($r1.Y + $r1.Height / 2)
    $mid = To-Client $gh ($r2.X + $r2.Width / 2) ($r2.Y + $r2.Height / 2)
    Post $gh 0x200 0 (Lp $edge.X $edge.Y)        # WM_MOUSEMOVE onto the edge
    Start-Sleep -Milliseconds 300
    Post $gh 0x200 0 (Lp $mid.X $mid.Y)          # and on to the next column's middle
    Start-Sleep -Milliseconds 300
    Post $gh 0x201 1 (Lp $mid.X $mid.Y)          # WM_LBUTTONDOWN
    Post $gh 0x200 1 (Lp ($mid.X + 2) $mid.Y)    # WM_MOUSEMOVE, MK_LBUTTON
    Start-Sleep -Milliseconds 500
    $moved = "$((Width-Of $grid $hs[0].Current.Name) - $w1) $((Width-Of $grid $hs[1].Current.Name) - $w2)"
    Post $gh 0x202 0 (Lp ($mid.X + 2) $mid.Y)    # WM_LBUTTONUP (sorts by that column)
    Start-Sleep -Milliseconds 700
    Check 'a press in a column''s middle after an edge resizes nothing (width changes)' $moved '0 0'

    # The width box on the second column: typed digits apply at once; Esc
    # puts the old width back, Enter keeps the new one.
    $second = (Get-Headers $grid)[1]; $name2 = $second.Current.Name
    $old = Width-Of $grid $name2
    $sortBefore = Sort-State $grid $name2
    $edit = Open-WidthBox $p $gh $second
    Check 'a right click on a header opens the width box' ([string][bool]$edit) 'True'
    if ($edit) {
        Type-Text $edit '400'
        $typed = Width-Of $grid $name2
        Check 'the column follows the typed width' ([string]($typed -gt $old + 50)) 'True'
        Post $edit 0x100 0x1B ([IntPtr]1)        # WM_KEYDOWN, VK_ESCAPE
        Start-Sleep -Milliseconds 700
        Check 'Esc closes the box' ([string][bool](Get-WidthBox $p)) 'False'
        Check 'Esc puts the old width back' ([string](Width-Of $grid $name2)) ([string]$old)
    }
    Check 'the right click did not sort' (Sort-State $grid $name2) $sortBefore
    $edit = Open-WidthBox $p $gh (Get-Headers $grid | Where-Object { $_.Current.Name -eq $name2 })
    if ($edit) {
        # UI Automation clips a header to the list's visible part: the width
        # typed stays inside it.
        Type-Text $edit '300'
        Post $edit 0x100 0x0D ([IntPtr]1)        # WM_KEYDOWN, VK_RETURN
        Start-Sleep -Milliseconds 700
        Check 'Enter closes the box' ([string][bool](Get-WidthBox $p)) 'False'
        Check 'Enter keeps the typed width' ([string]((Width-Of $grid $name2) -gt $old + 200)) 'True'
    }
    # The wheel in the box: one pixel per notch.
    $edit = Open-WidthBox $p $gh (Get-Headers $grid | Where-Object { $_.Current.Name -eq $name2 })
    if ($edit) {
        $w0 = Width-Of $grid $name2
        Post $edit 0x20A ((-120) -shl 16) (Lp 0 0)  # WM_MOUSEWHEEL, one notch down
        Start-Sleep -Milliseconds 500
        Check 'a notch of the wheel in the box narrows the column by (px)' ([string]($w0 - (Width-Of $grid $name2))) '1'
        Post $edit 0x100 0x0D ([IntPtr]1)        # WM_KEYDOWN, VK_RETURN
        Start-Sleep -Milliseconds 700
    }

    # Shift with the wheel, down: the list moves left, the widened second
    # column's right edge with it. The wheel's point is in screen coordinates.
    $gr = $grid.Current.BoundingRectangle
    $centre = Lp ([int]($gr.X + $gr.Width / 2)) ([int]($gr.Y + $gr.Height / 2))
    $right = { $r2 = (Get-Headers $grid | Where-Object { $_.Current.Name -eq $name2 }).Current.BoundingRectangle; $r2.X + $r2.Width }
    $x0 = & $right
    Post $gh 0x20A (((-120) -shl 16) -bor 0x4) $centre # WM_MOUSEWHEEL, MK_SHIFT
    Start-Sleep -Milliseconds 700
    $x1 = & $right
    Check 'Shift and the wheel scroll the list sideways' ([string]($x1 -lt $x0)) 'True'
    Post $gh 0x20A (((120) -shl 16) -bor 0x4) $centre  # and back
    Start-Sleep -Milliseconds 500

    # The wheel sent to a tooltip window of the program, at a point over the
    # list: the list scrolls down. A tooltip shows only while the program is
    # in front, so the program's hidden tooltip windows take the message.
    $tips = [AdListNative]::OfClass($p.Id, 'tooltips_class32')
    Check 'the program has a tooltip window' ([string]($tips.Count -gt 0)) 'True'
    # The first row shown: rows scrolled out of view have an infinite top.
    $firstShown = { @($grid.FindAll($TS::Children, [Windows.Automation.Condition]::TrueCondition)) |
        Where-Object { $_.Current.Name -match '^Row \d+$' -and -not [double]::IsInfinity($_.Current.BoundingRectangle.Y) } |
        ForEach-Object { [int]($_.Current.Name -replace '^Row ', '') } | Select-Object -First 1 }
    $r0 = & $firstShown
    foreach ($t in $tips) { Post $t 0x20A ((-120) -shl 16) $centre } # WM_MOUSEWHEEL
    Start-Sleep -Milliseconds 700
    $r1 = & $firstShown
    Check "the wheel over a tooltip scrolls the list (first row shown $r0, then $r1)" ([string]($r1 -gt $r0)) 'True'

    Stop-AdBuild $p $main
} finally { Stop-AdStrays }
"$(if ($script:failures) { "FAIL: $script:failures" } else { 'PASS' })"
