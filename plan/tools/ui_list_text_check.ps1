# Whether the results list draws its text as sharply as the rest of the
# window in the vertical view, where each cell holds both files' values.
# Highlighting the differing part of a name must not change how the cells
# drawn after it render their text: with ClearType on, text has coloured
# fringes, while text that fell back to plain anti-aliasing is grey only
# and looks blurred. The check searches -Folder (two pairs of copies, each
# pair named differently, all in one folder, so the folder column is the
# same for both files), pictures the window, and counts, in the "In folder"
# column's unselected rows, the share of the text's pixels that are
# coloured. Prints that share and PASS when it is at least -MinShare.
# Needs ClearType on (Windows' default); without it the check says so.
#   pwsh -File ui_list_text_check.ps1 -Exe <bin\Release\AntiDupl.NET.WinForms.exe> -s <new scratch folder> -Folder <images> [-Shot <png>]
# make_list_text_pairs.py <folder> writes such a folder.
param([string]$Exe, [string]$s, [string]$Folder, [double]$MinShare = 0.2, [string]$Shot,
    [string]$Column = 'In folder')
. (Join-Path $PSScriptRoot 'ui_automation.ps1')

$smoothing = (Get-ItemProperty -Path 'HKCU:\Control Panel\Desktop' -Name FontSmoothingType -ErrorAction SilentlyContinue).FontSmoothingType
if ($smoothing -ne 2) { "ClearType is off (FontSmoothingType $smoothing): nothing to tell apart"; exit 2 }

try {
    $p, $main = Start-AdBuild $Exe $s
    Stop-AdBuild $p $main
    $options = Join-Path $s 'options.xml'
    $x = [IO.File]::ReadAllText($options)
    if ($x -cnotmatch '<viewMode>') { throw "no <viewMode> in $options" }
    [IO.File]::WriteAllText($options, ($x -creplace '<viewMode>[^<]*</viewMode>', '<viewMode>VerticalPairTable</viewMode>'))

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
    Start-Sleep -Seconds 6
    $header = $main.FindFirst($TS::Descendants, (New-AdCondition $AE::NameProperty $Column))
    if (-not $header) { throw "no column '$Column'" }
    $hr = $header.Current.BoundingRectangle
    $h = [IntPtr]$main.Current.NativeWindowHandle
    $wr = New-Object AdUiNative+RECT
    [AdUiNative]::GetWindowRect($h, [ref]$wr) | Out-Null
    $bmp = New-Object System.Drawing.Bitmap ($wr.R - $wr.L), ($wr.B - $wr.T)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $dc = $g.GetHdc(); [AdUiNative]::PrintWindow($h, $dc, 2) | Out-Null; $g.ReleaseHdc($dc); $g.Dispose()
    if ($Shot) { $bmp.Save($Shot) }

    # The column's cells below its header, in window coordinates; a pixel
    # row counts when the cell's left edge there is white (no selection).
    $x0 = [int]($hr.X - $wr.L) + 2; $x1 = [int]($hr.X + $hr.Width - $wr.L) - 2
    $y0 = [int]($hr.Y + $hr.Height - $wr.T) + 1; $y1 = [Math]::Min($bmp.Height - 1, $y0 + 200)
    $text = 0; $coloured = 0
    for ($y = $y0; $y -le $y1; $y++) {
        $edge = $bmp.GetPixel($x0, $y)
        if ($edge.R -lt 245 -or $edge.G -lt 245 -or $edge.B -lt 245) { continue }
        for ($xx = $x0; $xx -le $x1; $xx++) {
            $c = $bmp.GetPixel($xx, $y)
            $lo = [Math]::Min($c.R, [Math]::Min($c.G, $c.B)); $hi = [Math]::Max($c.R, [Math]::Max($c.G, $c.B))
            if ($lo -gt 200) { continue }
            $text++
            if ($hi - $lo -gt 30) { $coloured++ }
        }
    }
    Stop-AdBuild $p $main
    $share = $coloured / [Math]::Max(1, $text)
    "text pixels in '$Column' (unselected rows): $text, coloured: $coloured ({0:P0})" -f $share
    if ($text -lt 50) { 'FAIL: too little text found' }
    elseif ($share -ge $MinShare) { 'PASS' } else { 'FAIL' }
} finally {
    Stop-AdStrays
}
