# Helpers for driving a dev build's Windows Forms UI from PowerShell 7
# through UI Automation, for checks that need the running program (see
# README.md). Dot-source it:  . <path>\ui_automation.ps1
#
# Traps these helpers work around:
# * UI Automation's Invoke on a menu item or button that opens a modal
#   dialog returns only when the dialog closes, and calls into the program
#   from any process time out while it is pending. Open-AdOptions posts a
#   mouse click to the tool bar instead.
# * Process.CloseMainWindow can pick a tool tip that is showing (a posted
#   mouse move leaves one up). Stop-AdBuild posts WM_CLOSE to the main
#   window's own handle.
# * The Options dialog's lists offer neither SelectionPattern's selection
#   nor a useful Name: Get-AdListValue reads ValuePattern first.
# * A search of the desktop's windows asks every program on it, and waits
#   for good on one that Windows has suspended (a Settings window left
#   open). Get-AdWindows finds the build's own windows by their handles.
# * The build is always started with -s and a scratch settings folder,
#   never on the user's real settings.
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class AdUiNative {
    [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
    [DllImport("user32.dll")] public static extern bool ScreenToClient(IntPtr h, ref POINT p);
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint f);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
    private delegate bool EnumProc(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] private static extern bool EnumWindows(EnumProc f, IntPtr l);
    [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr h, out uint id);
    public static IntPtr[] WindowsOf(int process) {
        var found = new System.Collections.Generic.List<IntPtr>();
        EnumWindows((h, l) => {
            uint id;
            GetWindowThreadProcessId(h, out id);
            if (id == process && IsWindowVisible(h)) found.Add(h);
            return true;
        }, IntPtr.Zero);
        return found.ToArray();
    }
    [StructLayout(LayoutKind.Sequential)] public struct POINT { public int X, Y; }
    [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
}
"@
$script:AE = [Windows.Automation.AutomationElement]
$script:CT = [Windows.Automation.ControlType]
$script:TS = [Windows.Automation.TreeScope]

function New-AdCondition($property, $value) { New-Object Windows.Automation.PropertyCondition($property, $value) }

# The visible top-level windows of a process.
function Get-AdWindows($p) {
    foreach ($h in [AdUiNative]::WindowsOf($p.Id)) { try { $AE::FromHandle($h) } catch {} }
}

# Every program Start-AdBuild started, for Stop-AdStrays.
$script:AdStarted = New-Object System.Collections.Generic.List[System.Diagnostics.Process]

# Ends, by process id, every build this script started that still runs: for
# a finally block, so a check that throws leaves no program behind.
function Stop-AdStrays() {
    foreach ($p in $script:AdStarted) { if (-not $p.HasExited) { Stop-Process -Id $p.Id; "ended a leftover build ($($p.Id))" } }
}

# The settings set a check runs with (settings\<name>.json): the
# environment's AD_SETTINGS, else expanded. A check that needs another
# assigns $AdSettings after dot-sourcing this file.
$script:AdSettings = if ($env:AD_SETTINGS) { $env:AD_SETTINGS } else { 'expanded' }

# Puts a settings set into a settings folder, once: settings-set.txt in the
# folder records it, so a check's own edits between two starts are kept
# (-Again applies it anyway). A set that resets empties the folder's
# settings, results and mistakes list; one with values applies them onto
# the profile the build writes on its first start, which this starts and
# closes once when the folder has none, since an option missing from the
# profile would read as 0 or false, not as the build's default.
function Initialize-AdSettings([string]$Exe, [string]$s, [string]$Set = $script:AdSettings, [switch]$Again) {
    $file = Join-Path $PSScriptRoot "settings\$Set.json"
    if (-not (Test-Path -LiteralPath $file)) { throw "no settings set '$Set' ($file)" }
    $marker = Join-Path $s 'settings-set.txt'
    if (-not $Again -and (Test-Path -LiteralPath $marker)) { return }
    $spec = Get-Content -LiteralPath $file -Raw | ConvertFrom-Json
    $profilePath = Join-Path $s 'profiles\default.xml'
    if ($spec.reset) {
        $own = (Test-Path -LiteralPath (Join-Path $s 'CACHEDIR.TAG')) -or
            ([IO.Path]::GetFullPath($s).StartsWith([IO.Path]::GetFullPath($env:TEMP), [StringComparison]::OrdinalIgnoreCase))
        $settingsFiles = @('options.xml', 'mistakes.adm', 'profiles\default.xml', 'profiles\default.adr') |
            ForEach-Object { Join-Path $s $_ } | Where-Object { Test-Path -LiteralPath $_ }
        if ($settingsFiles -and -not $own) { throw "refusing to reset $s`: it holds settings and is neither in TEMP nor tagged CACHEDIR.TAG" }
        foreach ($f in $settingsFiles) { Remove-Item -LiteralPath $f }
    }
    $names = @($spec.profile.PSObject.Properties)
    if ($names) {
        if (-not (Test-Path -LiteralPath $profilePath)) {
            $p, $main = Start-AdBuild $Exe $s -NoSettings
            Stop-AdBuild $p $main | Out-Host
        }
        $doc = New-Object Xml.XmlDocument
        $doc.PreserveWhitespace = $true
        $doc.Load($profilePath)
        foreach ($n in $names) {
            $section, $leaf = $n.Name -split '/', 2
            # The profile holds each option twice, as a field and as a
            # property with a capital, and both are read: set every match.
            $hits = @($doc.DocumentElement.ChildNodes | Where-Object { $_.LocalName -ieq $section } |
                ForEach-Object { $_.ChildNodes } | Where-Object { $_.LocalName -ieq $leaf })
            if (-not $hits) { Write-Host "settings: '$($n.Name)' is not in this build's profile"; continue }
            foreach ($h in $hits) { $h.InnerText = [string]$n.Value }
        }
        $w = New-Object Xml.XmlWriterSettings
        $w.Encoding = New-Object Text.UTF8Encoding($false)
        $writer = [Xml.XmlWriter]::Create($profilePath, $w)
        try { $doc.Save($writer) } finally { $writer.Dispose() }
    }
    [IO.File]::WriteAllText($marker, "$Set`r`n")
    Write-Host "settings: $Set"
}

# Starts the build with a scratch settings folder and waits for its main
# window (the one with a tool bar). Returns @(process, main window). The
# folder gets the check's settings set first (Initialize-AdSettings).
function Start-AdBuild([string]$Exe, [string]$s, [int]$TimeoutSeconds = 40, [switch]$NoSettings) {
    if (-not (Test-Path -LiteralPath $s -PathType Container)) { throw "no settings folder: $s" }
    if (-not $NoSettings) { Initialize-AdSettings $Exe $s }
    $p = Start-Process -FilePath $Exe -ArgumentList '-s', "`"$s`"" -PassThru
    $script:AdStarted.Add($p)
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    $main = $null
    while (-not $main -and (Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 700
        try {
            $main = @(Get-AdWindows $p) |
                Where-Object { $_.FindFirst($TS::Children, (New-AdCondition $AE::ControlTypeProperty $CT::ToolBar)) } |
                Select-Object -First 1
        } catch {}
    }
    if (-not $main) { Stop-Process -Id $p.Id; throw "main window not found" }
    return @($p, $main)
}

# Maximizes a window. A tool bar too narrow for its items moves the last
# ones into its overflow menu, where UI Automation doesn't see them: at a
# fresh settings folder's window size the main tool bar's algorithm list
# is one of them.
function Expand-AdWindow($window) {
    $window.GetCurrentPattern([Windows.Automation.WindowPattern]::Pattern).SetWindowVisualState(
        [Windows.Automation.WindowVisualState]::Maximized)
    Start-Sleep -Milliseconds 700
}

# Closes the program as the user would; ends it by its process id if it
# doesn't close within the timeout, and says so.
function Stop-AdBuild($p, $main, [int]$TimeoutSeconds = 40) {
    # A WM_CLOSE right after a list was used is sometimes lost (seen after
    # choosing in the tool bar's list), so it goes again once. A first
    # start can take over 20 s to exit after its window has gone: a
    # shorter wait kills it while it still writes its files.
    $h = [IntPtr]$main.Current.NativeWindowHandle
    [AdUiNative]::PostMessage($h, 0x0010, [IntPtr]0, [IntPtr]0) | Out-Null # WM_CLOSE
    if (-not $p.WaitForExit(5000)) { [AdUiNative]::PostMessage($h, 0x0010, [IntPtr]0, [IntPtr]0) | Out-Null }
    if (-not $p.WaitForExit($TimeoutSeconds * 1000)) {
        # The window may be gone already, the process still exiting.
        if ($env:AD_UI_STUCK_PICTURE) { try { Save-AdWindowPicture $main $env:AD_UI_STUCK_PICTURE } catch {} }
        Stop-Process -Id $p.Id; "did not close; ended by process id"
    }
}

# Posts a left click to the middle of an element in a window of its own
# (a tool bar button: pass the tool bar as $Window).
function Send-AdClick($element, $window) {
    $b = $element.Current.BoundingRectangle
    $pt = New-Object AdUiNative+POINT
    $pt.X = [int]($b.X + $b.Width / 2); $pt.Y = [int]($b.Y + $b.Height / 2)
    $h = [IntPtr]$window.Current.NativeWindowHandle
    [AdUiNative]::ScreenToClient($h, [ref]$pt) | Out-Null
    $lp = [IntPtr](($pt.Y -shl 16) -bor ($pt.X -band 0xFFFF))
    [AdUiNative]::PostMessage($h, 0x200, [IntPtr]0, $lp) | Out-Null # WM_MOUSEMOVE: the item under the pointer
    [AdUiNative]::PostMessage($h, 0x201, [IntPtr]1, $lp) | Out-Null # WM_LBUTTONDOWN
    [AdUiNative]::PostMessage($h, 0x202, [IntPtr]0, $lp) | Out-Null # WM_LBUTTONUP
}

# Opens Search > Options through the tool bar's Options button (its sixth
# button) and returns the dialog, whose title depends on the language.
function Open-AdOptions($p, $main, [int]$TimeoutSeconds = 30, [string]$Title = 'Options') {
    $toolbar = $main.FindFirst($TS::Children, (New-AdCondition $AE::ControlTypeProperty $CT::ToolBar))
    $button = @($toolbar.FindAll($TS::Children, (New-AdCondition $AE::ControlTypeProperty $CT::Button)))[5]
    Send-AdClick $button $toolbar
    $isWindow = New-AdCondition $AE::ControlTypeProperty $CT::Window
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    # A click right after the main menu was opened and closed is sometimes
    # lost, so it goes again once; a second click while the dialog is
    # opening goes nowhere, since the dialog is modal.
    $again = (Get-Date).AddSeconds(5)
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Seconds 1
        if ($again -and (Get-Date) -gt $again) { Send-AdClick $button $toolbar; $again = $null }
        try {
            # The dialog is a window inside the main window in UI Automation's tree.
            $dialog = @($main.FindAll($TS::Children, $isWindow)) | Where-Object { $_.Current.Name -eq $Title } | Select-Object -First 1
            if ($dialog) { return $dialog }
        } catch {}
    }
    throw "options dialog not found"
}

# Presses a dialog button by posting BM_CLICK to it.
function Send-AdButton($dialog, [string]$Name) {
    $button = $dialog.FindFirst($TS::Descendants, (New-Object Windows.Automation.AndCondition(
        (New-AdCondition $AE::NameProperty $Name), (New-AdCondition $AE::ControlTypeProperty $CT::Button))))
    if (-not $button) { throw "no button '$Name'" }
    [AdUiNative]::PostMessage([IntPtr]$button.Current.NativeWindowHandle, 0x00F5, [IntPtr]0, [IntPtr]0) | Out-Null
}

# UI Automation finds nothing on a hidden tab page, and a list there can't
# be opened: the list helpers below bring its page forward first, and
# Get-AdLists visits every page of a dialog's tabs (the dialog is left on
# its first page). So a check need not know which page a setting is on.
function Show-AdElement($element) {
    $walker = [Windows.Automation.TreeWalker]::ControlViewWalker
    $child = $element; $parent = $walker.GetParent($child)
    while ($parent -and $parent.Current.ControlType -ne $CT::Tab) { $child = $parent; $parent = $walker.GetParent($child) }
    if (-not $parent) { return }
    $item = $parent.FindFirst($TS::Children, (New-Object Windows.Automation.AndCondition(
        (New-AdCondition $AE::NameProperty $child.Current.Name), (New-AdCondition $AE::ControlTypeProperty $CT::TabItem))))
    if (-not $item -or $item.GetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern).Current.IsSelected) { return }
    Send-AdClick $item $parent
    Start-Sleep -Milliseconds 600
}

function Get-AdLists($root) {
    $isCombo = New-AdCondition $AE::ControlTypeProperty $CT::ComboBox
    $tab = $root.FindFirst($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::Tab))
    if (-not $tab) { return @($root.FindAll($TS::Descendants, $isCombo)) }
    $lists = @()
    $items = @($tab.FindAll($TS::Children, (New-AdCondition $AE::ControlTypeProperty $CT::TabItem)))
    foreach ($item in $items) {
        Send-AdClick $item $tab
        Start-Sleep -Milliseconds 600
        $lists += @($root.FindAll($TS::Descendants, $isCombo)) | Where-Object { $lists -notcontains $_ }
    }
    if ($items.Count) { Send-AdClick $items[0] $tab; Start-Sleep -Milliseconds 600 }
    $lists
}

# An opened drop-down list's items, once they are there: on a busy machine
# the list fills later than a fixed wait allows, and an empty read looks
# exactly like a missing item.
function Wait-AdListItems($combo) {
    $deadline = (Get-Date).AddSeconds(8)
    do {
        Start-Sleep -Milliseconds 200
        $items = @($combo.FindAll($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::ListItem)))
    } while ($items.Count -eq 0 -and (Get-Date) -lt $deadline)
    $items
}

# The item names of a drop-down list (opened and closed again to read them).
function Get-AdListItems($combo) {
    Show-AdElement $combo
    $ec = $combo.GetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern)
    $ec.Expand()
    $names = @(Wait-AdListItems $combo | ForEach-Object { $_.Current.Name })
    # The first list read right after the dialog opens sometimes shows no
    # items; opened a second time it does.
    if ($names.Count -eq 0) {
        try { $ec.Collapse() } catch {}
        Start-Sleep -Milliseconds 500
        $ec.Expand()
        $names = @(Wait-AdListItems $combo | ForEach-Object { $_.Current.Name })
    }
    try { $ec.Collapse() } catch {}
    Start-Sleep -Milliseconds 300
    $names
}

function Select-AdListItem($combo, [string]$Name) {
    Show-AdElement $combo
    $ec = $combo.GetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern)
    $ec.Expand()
    $items = @(Wait-AdListItems $combo)
    $item = $items | Where-Object { $_.Current.Name -eq $Name } | Select-Object -First 1
    if (-not $item) { try { $ec.Collapse() } catch {}; throw "no item '$Name' among $($items.Count): $(($items | ForEach-Object { $_.Current.Name }) -join ' | ')" }
    $item.GetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern).Select()
    try { $ec.Collapse() } catch {}
    Start-Sleep -Milliseconds 600
}

function Get-AdListValue($combo) {
    Show-AdElement $combo
    $o = $null
    if ($combo.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern, [ref]$o)) { return $o.Current.Value }
    if ($combo.TryGetCurrentPattern([Windows.Automation.SelectionPattern]::Pattern, [ref]$o)) {
        $sel = $o.Current.GetSelection()
        if ($sel.Count) { return $sel[0].Current.Name }
    }
    $combo.Current.Name
}

# A picture of a window as it is drawn (PrintWindow: windows on top don't matter).
function Save-AdWindowPicture($element, [string]$Path) {
    $h = [IntPtr]$element.Current.NativeWindowHandle
    $r = New-Object AdUiNative+RECT
    [AdUiNative]::GetWindowRect($h, [ref]$r) | Out-Null
    $bmp = New-Object System.Drawing.Bitmap ($r.R - $r.L), ($r.B - $r.T)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $dc = $g.GetHdc(); [AdUiNative]::PrintWindow($h, $dc, 2) | Out-Null; $g.ReleaseHdc($dc); $g.Dispose()
    $bmp.Save($Path)
}

# The saved profile's compare options (the scratch folder's default.xml).
function Read-AdProfile([string]$s) {
    Get-ChildItem -LiteralPath $s -Recurse -Filter default.xml | ForEach-Object {
        $x = [xml](Get-Content -LiteralPath $_.FullName -Raw)
        [pscustomobject]@{
            algorithmComparing = $x.SelectSingleNode('//algorithmComparing').InnerText
            thresholdDifference = $x.SelectSingleNode('//thresholdDifference').InnerText
            butteraugliSize = $x.SelectSingleNode('//butteraugliSize').InnerText
        }
    }
}
