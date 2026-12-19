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
# The helpers wait for a condition (Wait-AdUntil), not for a fixed time, so
# a check is as fast as the machine allows and still waits for a slow one.
# In a check, wait for what the step changes; where nothing is to change,
# a condition holds at once and proves nothing, and a fixed wait stays.
# With AD_UI_TIMING set, they print how long each start, search, close and
# settings set took.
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
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] public static extern bool IsWindowEnabled(IntPtr h);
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
    // Drags with the left button inside a window, in its own coordinates.
    // All three messages are queued at once: capturing the mouse, the
    // window gets a move from the real pointer, which in a gap before the
    // button-up would end the drag wherever that pointer is.
    public static void Drag(IntPtr h, int fromX, int toX, int y) {
        IntPtr from = (IntPtr)((y << 16) | (fromX & 0xFFFF)), to = (IntPtr)((y << 16) | (toX & 0xFFFF));
        PostMessage(h, 0x201, (IntPtr)1, from);      // WM_LBUTTONDOWN
        PostMessage(h, 0x200, (IntPtr)1, to);        // WM_MOUSEMOVE
        PostMessage(h, 0x202, IntPtr.Zero, to);      // WM_LBUTTONUP
    }
    [StructLayout(LayoutKind.Sequential)] public struct POINT { public int X, Y; }
    [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
}
"@
$script:AE = [Windows.Automation.AutomationElement]
$script:CT = [Windows.Automation.ControlType]
$script:TS = [Windows.Automation.TreeScope]

# Through Write-Host: some callers read what a helper returns.
function Write-AdTiming([string]$what, $clock) {
    if ($env:AD_UI_TIMING) { Write-Host ('timing: {0,6:N1} s  {1}' -f $clock.Elapsed.TotalSeconds, $what) }
}

# Runs the condition again and again until it gives something true, and
# returns that; $null once the seconds are over. A condition that throws
# (UI Automation on a window that is just closing, a log line half
# written) doesn't hold yet. The odd names keep the condition's own
# variables, looked up through this function, from being hidden.
function Wait-AdUntil([scriptblock]$AdCondition, [double]$AdSeconds = 10, [int]$AdPoll = 100) {
    $adClock = [Diagnostics.Stopwatch]::StartNew()
    while ($true) {
        try { $adValue = & $AdCondition; if ($adValue) { return $adValue } } catch {}
        if ($adClock.Elapsed.TotalSeconds -ge $AdSeconds) { return $null }
        Start-Sleep -Milliseconds $AdPoll
    }
}

# Reads a value until it is the one expected, or the seconds are over, and
# returns the last one read. For a value the step changes: one that was
# right before the step is right at once.
function Wait-AdValue([scriptblock]$AdRead, [string]$AdExpected, [double]$AdWithin = 5) {
    $adLast = @{}
    Wait-AdUntil { $adLast.Value = [string](& $AdRead); $adLast.Value -eq $AdExpected } $AdWithin | Out-Null
    $adLast.Value
}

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

# The settings folder a build leaves after a first start on an empty one
# (options.xml, profiles\default.xml), made once per build and kept in TEMP:
# the build is started and closed only when its files changed. The profile
# names the build's own folder, so the key holds its path too.
function Get-AdFreshSettings([string]$Exe) {
    $dir = Split-Path ([IO.Path]::GetFullPath($Exe))
    $key = $dir + (-join ('AntiDupl.NET.WinForms.exe', 'AntiDupl.NET.WinForms.dll', 'AntiDupl.NET.Core.dll', 'AntiDupl.dll' | ForEach-Object {
        $f = Get-Item -LiteralPath (Join-Path $dir $_) -ErrorAction SilentlyContinue
        "|$_ $($f.Length) $($f.LastWriteTimeUtc.Ticks)"
    }))
    $hash = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($key))).Substring(0, 16)
    $cache = Join-Path ([IO.Path]::GetTempPath()) 'antidupl-fresh-settings'
    $fresh = Join-Path $cache $hash
    if (Test-Path -LiteralPath $fresh) { return $fresh }
    New-Item -ItemType Directory -Force -Path $cache | Out-Null
    [IO.File]::WriteAllText((Join-Path $cache 'CACHEDIR.TAG'),
        "Signature: 8a477f597d28d172789f06886806bc55`r`n# The settings a build writes on its first start, per build (ui_automation.ps1)`r`n", [Text.Encoding]::ASCII)
    $making = "$fresh-$PID"
    New-Item -ItemType Directory -Force -Path $making | Out-Null
    $p, $main = Start-AdBuild $Exe $making -NoSettings
    Stop-AdBuild $p $main | Out-Host
    # Ended by its process id, it may not have written everything.
    if ($p.ExitCode -ne 0) { throw "the build's first start did not close by itself (exit code $($p.ExitCode))" }
    Move-Item -LiteralPath $making -Destination $fresh
    $fresh
}

# Gives a settings folder the two files a first start would leave, for a
# check that edits them before its own first start. Keeps what is there.
function Copy-AdFreshSettings([string]$Exe, [string]$s) {
    $profilePath = Join-Path $s 'profiles\default.xml'
    $options = Join-Path $s 'options.xml'
    if ((Test-Path -LiteralPath $profilePath) -and (Test-Path -LiteralPath $options)) { return }
    $fresh = Get-AdFreshSettings $Exe
    New-Item -ItemType Directory -Force -Path (Split-Path $profilePath) | Out-Null
    if (-not (Test-Path -LiteralPath $profilePath)) { Copy-Item -LiteralPath (Join-Path $fresh 'profiles\default.xml') -Destination $profilePath }
    if (-not (Test-Path -LiteralPath $options)) {
        # options.xml names its folder's own profile by its whole path.
        $text = [IO.File]::ReadAllText((Join-Path $fresh 'options.xml'))
        $own = [Security.SecurityElement]::Escape([IO.Path]::GetFullPath($profilePath)).Replace('$', '$$')
        [IO.File]::WriteAllText($options, ($text -creplace '<coreOptionsFileName>[^<]*<', "<coreOptionsFileName>$own<"))
    }
}

# Puts a settings set into a settings folder, once: settings-set.txt in the
# folder records it, so a check's own edits between two starts are kept
# (-Again applies it anyway). A set that resets empties the folder's
# settings, results and mistakes list; one with values applies them onto
# the profile the build writes on its first start (Copy-AdFreshSettings
# when the folder has none), since an option missing from the profile
# would read as 0 or false, not as the build's default.
function Initialize-AdSettings([string]$Exe, [string]$s, [string]$Set = $script:AdSettings, [switch]$Again) {
    $file = Join-Path $PSScriptRoot "settings\$Set.json"
    if (-not (Test-Path -LiteralPath $file)) { throw "no settings set '$Set' ($file)" }
    $marker = Join-Path $s 'settings-set.txt'
    if (-not $Again -and (Test-Path -LiteralPath $marker)) { return }
    $clock = [Diagnostics.Stopwatch]::StartNew()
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
        Copy-AdFreshSettings $Exe $s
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
    Write-AdTiming 'settings set' $clock
}

# The build's main window, the one with a tool bar; nothing while only its
# start window shows.
function Find-AdMain($p) {
    @(Get-AdWindows $p) | Where-Object { $_.FindFirst($TS::Children, (New-AdCondition $AE::ControlTypeProperty $CT::ToolBar)) } |
        Select-Object -First 1
}

# The main window once it shows and has stopped moving: as it is shown it
# takes its saved place and size, and a click aimed before that misses.
function Wait-AdMain($p, [int]$TimeoutSeconds = 40) {
    $seen = @{}
    $found = Wait-AdUntil {
        if ($p.HasExited) { return 'exited' }
        $window = Find-AdMain $p
        $place = if ($window) { [string]$window.Current.BoundingRectangle }
        $same = $place -and $seen.Place -eq $place
        $seen.Place = $place
        if ($same) { $window }
    } $TimeoutSeconds 150
    if ($found -isnot [string]) { $found }
}

# Turns the update check off in a settings folder's options.xml, or writes
# one with only that: what it leaves out keeps the build's default. The
# program checks at each start, on a thread that keeps the process alive
# after its windows have closed until the web server has answered, 20 s
# and more when a connection attempt is lost.
function Disable-AdUpdateCheck([string]$s) {
    $options = Join-Path $s 'options.xml'
    if (Test-Path -LiteralPath $options) {
        $text = [IO.File]::ReadAllText($options)
        $off = $text -creplace '<checkingForUpdates>true<', '<checkingForUpdates>false<'
        if ($off -cne $text) { [IO.File]::WriteAllText($options, $off) }
    } else {
        [IO.File]::WriteAllText($options, "<?xml version=`"1.0`" encoding=`"utf-8`"?>`r`n<Options>`r`n  <checkingForUpdates>false</checkingForUpdates>`r`n</Options>`r`n")
    }
}

# Starts the build with a scratch settings folder and waits for its main
# window (the one with a tool bar). Returns @(process, main window). The
# folder gets the check's settings set first (Initialize-AdSettings).
function Start-AdBuild([string]$Exe, [string]$s, [int]$TimeoutSeconds = 40, [switch]$NoSettings) {
    if (-not (Test-Path -LiteralPath $s -PathType Container)) { throw "no settings folder: $s" }
    if (-not $NoSettings) { Initialize-AdSettings $Exe $s; Disable-AdUpdateCheck $s }
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $p = Start-Process -FilePath $Exe -ArgumentList '-s', "`"$s`"" -PassThru
    $script:AdStarted.Add($p)
    $main = Wait-AdMain $p $TimeoutSeconds
    if (-not $main) { if (-not $p.HasExited) { Stop-Process -Id $p.Id }; throw "main window not found" }
    Write-AdTiming 'start to main window' $clock
    return @($p, $main)
}

# The decision log's lines, those of one event only when it is given.
function Read-AdLog([string]$s, [string]$Event) {
    $log = Join-Path $s 'decisions.jsonl'
    if (-not (Test-Path -LiteralPath $log)) { return }
    Get-Content -LiteralPath $log -Encoding utf8 | Where-Object { -not $Event -or $_.Contains("`"event`":`"$Event`"") } |
        ForEach-Object { $_ | ConvertFrom-Json }
}

# Starts the build with a search of the folder, and waits until the search
# is over and its results show. Returns @(process, main window, the
# search's line of the decision log). The line is written before the list
# fills; with pairs found, the list then shows the first one, which the
# log records as a view; the progress window, modal, has gone once the
# main window is enabled again.
function Start-AdSearch([string]$Exe, [string]$s, [string]$Folder, [int]$TimeoutSeconds = 300) {
    if (-not (Test-Path -LiteralPath $s -PathType Container)) { throw "no settings folder: $s" }
    Initialize-AdSettings $Exe $s
    Disable-AdUpdateCheck $s
    $before = @(Read-AdLog $s 'search').Count
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $p = Start-Process -FilePath $Exe -ArgumentList '-s', "`"$s`"", '-search', "`"$Folder`"", '-start' -PassThru
    $script:AdStarted.Add($p)
    $search = Wait-AdUntil {
        if ($p.HasExited) { return 'exited' }
        $lines = @(Read-AdLog $s 'search')
        if ($lines.Count -gt $before) { $lines[-1] }
    } $TimeoutSeconds 150
    if (-not $search -or $search -is [string]) { throw "the search did not finish$(if ($search) { ': the build ended' })" }
    Write-AdTiming 'start to the search''s end' $clock
    $main = Wait-AdUntil {
        $events = @(Read-AdLog $s | ForEach-Object { $_.event })
        $shown = $search.pairs -eq 0 -or [Array]::LastIndexOf($events, 'view') -gt [Array]::LastIndexOf($events, 'search')
        $window = if ($shown) { Wait-AdMain $p 2 }
        if ($window -and [AdUiNative]::IsWindowEnabled([IntPtr]$window.Current.NativeWindowHandle)) { $window }
    } 40
    if (-not $main) { throw 'the search''s results did not show' }
    Write-AdTiming 'start to the results' $clock
    return @($p, $main, $search)
}

# Waits until a window takes input again: until the dialog or message over
# it has closed.
function Wait-AdEnabled($window, [double]$Seconds = 10) {
    $handle = [IntPtr]$window.Current.NativeWindowHandle
    Wait-AdUntil { [AdUiNative]::IsWindowEnabled($handle) } $Seconds | Out-Null
    Start-Sleep -Milliseconds 150
}

# Maximizes a window. A tool bar too narrow for its items moves the last
# ones into its overflow menu, where UI Automation doesn't see them: at a
# fresh settings folder's window size the main tool bar's algorithm list
# is one of them.
function Expand-AdWindow($window) {
    $window.GetCurrentPattern([Windows.Automation.WindowPattern]::Pattern).SetWindowVisualState(
        [Windows.Automation.WindowVisualState]::Maximized)
    $seen = @{}
    Wait-AdUntil {
        $place = [string]$window.Current.BoundingRectangle
        $same = $seen.Place -eq $place -and
            $window.GetCurrentPattern([Windows.Automation.WindowPattern]::Pattern).Current.WindowVisualState -eq 'Maximized'
        $seen.Place = $place
        $same
    } 5 150 | Out-Null
}

# Waits until a window's picture has stayed the same for a while: for what
# is drawn with nothing else to tell that it is (a list filling, pictures
# loading). Not for a window that keeps moving (an animation), and not
# alone for work that draws nothing while it runs.
function Wait-AdStill($element, [double]$Seconds = 10, [int]$StillMilliseconds = 600) {
    $seen = @{ Clock = [Diagnostics.Stopwatch]::StartNew() }
    Wait-AdUntil {
        $bmp = Get-AdWindowBitmap $element
        $data = $bmp.LockBits((New-Object Drawing.Rectangle 0, 0, $bmp.Width, $bmp.Height), 'ReadOnly', 'Format32bppRgb')
        $bytes = New-Object byte[] ($data.Stride * $data.Height)
        [Runtime.InteropServices.Marshal]::Copy($data.Scan0, $bytes, 0, $bytes.Length)
        $bmp.UnlockBits($data); $bmp.Dispose()
        $hash = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes))
        if ($hash -ne $seen.Hash) { $seen.Hash = $hash; $seen.Clock.Restart() }
        $seen.Clock.ElapsedMilliseconds -ge $StillMilliseconds
    } $Seconds | Out-Null
}

# Closes the program as the user would; ends it by its process id if it
# doesn't close within the timeout, and says so.
function Stop-AdBuild($p, $main, [int]$TimeoutSeconds = 45) {
    # A WM_CLOSE right after a list was used is sometimes lost (seen after
    # choosing in the tool bar's list), so it goes again, each 2 s, while
    # the main window is there and enabled: closing, the program shows its
    # finish window over it, and a second WM_CLOSE then would close it
    # twice. The process can take over 20 s to exit after its windows have
    # gone: a shorter wait kills it while it still writes its files.
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $h = [IntPtr]$main.Current.NativeWindowHandle
    $sent = $false
    do {
        if ([AdUiNative]::IsWindowVisible($h) -and [AdUiNative]::IsWindowEnabled($h) -or -not $sent) {
            if ($sent) { Write-AdTiming 'WM_CLOSE again' $clock }
            [AdUiNative]::PostMessage($h, 0x0010, [IntPtr]0, [IntPtr]0) | Out-Null # WM_CLOSE
            $sent = $true
        }
    } while (-not $p.WaitForExit(2000) -and $clock.Elapsed.TotalSeconds -lt $TimeoutSeconds)
    if (-not $p.HasExited) {
        # The window may be gone already, the process still exiting.
        if ($env:AD_UI_STUCK_PICTURE) { try { Save-AdWindowPicture $main $env:AD_UI_STUCK_PICTURE } catch {} }
        Stop-Process -Id $p.Id; "did not close; ended by process id"
    }
    Write-AdTiming 'close to exit' $clock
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
    $seen = @{}
    # The dialog is a window inside the main window in UI Automation's
    # tree; ready once it has stopped moving.
    $find = {
        $dialog = @($main.FindAll($TS::Children, $isWindow)) | Where-Object { $_.Current.Name -eq $Title } | Select-Object -First 1
        $place = if ($dialog) { [string]$dialog.Current.BoundingRectangle }
        $same = $place -and $seen.Place -eq $place
        $seen.Place = $place
        if ($same) { $dialog }
    }
    # A click right after the main menu was opened and closed is sometimes
    # lost, so it goes again once; a second click while the dialog is
    # opening goes nowhere, since the dialog is modal.
    $found = Wait-AdUntil $find 5 150
    if (-not $found) { Send-AdClick $button $toolbar; $found = Wait-AdUntil $find ($TimeoutSeconds - 5) 150 }
    if ($found) { return $found }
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
    Show-AdTab $item $parent
}

# Brings a tab page forward by a click on its tab, again once if the click
# went nowhere. The page's controls are made as it shows, before the
# program answers again; the short wait is for what it puts off.
function Show-AdTab($item, $tab) {
    foreach ($try in 1, 2) {
        Send-AdClick $item $tab
        if (Wait-AdUntil { $item.GetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern).Current.IsSelected } 3 50) { break }
    }
    Start-Sleep -Milliseconds 150
}

function Get-AdLists($root) {
    $isCombo = New-AdCondition $AE::ControlTypeProperty $CT::ComboBox
    $tab = $root.FindFirst($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::Tab))
    if (-not $tab) { return @($root.FindAll($TS::Descendants, $isCombo)) }
    $lists = @()
    $items = @($tab.FindAll($TS::Children, (New-AdCondition $AE::ControlTypeProperty $CT::TabItem)))
    foreach ($item in $items) {
        Show-AdTab $item $tab
        $lists += @($root.FindAll($TS::Descendants, $isCombo)) | Where-Object { $lists -notcontains $_ }
    }
    if ($items.Count) { Show-AdTab $items[0] $tab }
    $lists
}

# An opened drop-down list's items, once they are there: on a busy machine
# the list fills later than a fixed wait allows, and an empty read looks
# exactly like a missing item.
function Wait-AdListItems($combo) {
    $seen = @{}
    # Twice the same number: not one read while the list still fills.
    Wait-AdUntil {
        $items = @($combo.FindAll($TS::Descendants, (New-AdCondition $AE::ControlTypeProperty $CT::ListItem)))
        $same = $items.Count -and $seen.Count -eq $items.Count
        $seen.Count = $items.Count
        if ($same) { , $items }
    } 8 50 | ForEach-Object { $_ }
}

# Closes a drop-down list and waits until it has.
function Close-AdList($ec) {
    try { $ec.Collapse() } catch {}
    Wait-AdUntil { $ec.Current.ExpandCollapseState -eq 'Collapsed' } 3 50 | Out-Null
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
        Close-AdList $ec
        Start-Sleep -Milliseconds 500
        $ec.Expand()
        $names = @(Wait-AdListItems $combo | ForEach-Object { $_.Current.Name })
    }
    Close-AdList $ec
    $names
}

# What the choice changes elsewhere follows before the program answers
# again; the short wait is for what it puts off.
function Select-AdListItem($combo, [string]$Name) {
    Show-AdElement $combo
    $ec = $combo.GetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern)
    $ec.Expand()
    $items = @(Wait-AdListItems $combo)
    $item = $items | Where-Object { $_.Current.Name -eq $Name } | Select-Object -First 1
    if (-not $item) { try { $ec.Collapse() } catch {}; throw "no item '$Name' among $($items.Count): $(($items | ForEach-Object { $_.Current.Name }) -join ' | ')" }
    $item.GetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern).Select()
    Close-AdList $ec
    Wait-AdUntil { (Get-AdListValue $combo) -eq $Name } 3 50 | Out-Null
    Start-Sleep -Milliseconds 200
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
function Get-AdWindowBitmap($element) {
    $h = [IntPtr]$element.Current.NativeWindowHandle
    $r = New-Object AdUiNative+RECT
    [AdUiNative]::GetWindowRect($h, [ref]$r) | Out-Null
    $bmp = New-Object System.Drawing.Bitmap ($r.R - $r.L), ($r.B - $r.T)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $dc = $g.GetHdc(); [AdUiNative]::PrintWindow($h, $dc, 2) | Out-Null; $g.ReleaseHdc($dc); $g.Dispose()
    $bmp
}
function Save-AdWindowPicture($element, [string]$Path) {
    $bmp = Get-AdWindowBitmap $element
    $bmp.Save($Path)
    $bmp.Dispose()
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
