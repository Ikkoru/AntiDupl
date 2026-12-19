# T12's check in the running program. Options dialog: choose Butteraugli,
# read its threshold list and working sizes, change the size and watch the
# default threshold follow, picture the dialog, OK. Then the saved profile,
# and after a restart the tool bar's lists.
#   pwsh -File ui_butteraugli_check.ps1 -Exe <bin\Release\AntiDupl.NET.WinForms.exe> -s <new scratch folder> -Shot <png>
# Expected: thresholds 12 / 9 / 13 / 7.5 for 768 / 512 / 1024 / 384 px,
# 37 thresholds from 0 to 50 without a unit, the profile saving
# Butteraugli / 13 / 1024, and the tool bar showing them after a restart.
# Prints ok/FAIL per check and PASS or FAIL at the end.
param([string]$Exe, [string]$s, [string]$Shot)
. (Join-Path $PSScriptRoot 'ui_automation.ps1')
$script:failures = 0
function Check([string]$what, [string]$got, [string]$expected) {
    $ok = $got -eq $expected
    if (-not $ok) { $script:failures++ }
    "$(if ($ok) { 'ok  ' } else { 'FAIL' }) ${what}: '$got'$(if (-not $ok) { ", expected '$expected'" })"
}

try {
$p, $main = Start-AdBuild $Exe $s
$dialog = Open-AdOptions $p $main
$algorithm = $null; $threshold = $null; $size = $null
foreach ($c in Get-AdLists $dialog) {
    $names = Get-AdListItems $c
    if ($names -contains 'SSIM') { $algorithm = $c }
    elseif ($names -contains '768 px') { $size = $c }
    # In percent, or in Butteraugli's scale when the profile starts with it.
    elseif (($names -contains '1 %' -or $names -contains '8.5') -and -not $threshold) { $threshold = $c }
}
"algorithms: $((Get-AdListItems $algorithm) -join ' | ')"
"start: $(Get-AdListValue $algorithm), threshold $(Get-AdListValue $threshold), size $(Get-AdListValue $size), size list enabled $($size.Current.IsEnabled)"
Select-AdListItem $algorithm 'Perceptual (Butteraugli)'
$t = Get-AdListItems $threshold
"items: $($t[0..4] -join ' | ') ... $($t[-3..-1] -join ' | ')"
Check 'chose Butteraugli: threshold' (Get-AdListValue $threshold) '12'
Check 'thresholds: how many, first, last' "$($t.Count) $($t[0]) $($t[-1])" '37 0 50'
Check 'thresholds with a unit' @($t | Where-Object { $_ -match '%' }).Count '0'
Check 'the size list is enabled' $size.Current.IsEnabled 'True'
foreach ($n in @(@('512 px', '9'), @('1024 px', '13'), @('384 px', '7.5'), @('768 px', '12'))) {
    Select-AdListItem $size $n[0]
    Check "chose $($n[0]): threshold" (Get-AdListValue $threshold) $n[1]
}
Select-AdListItem $threshold '7.5'
Select-AdListItem $size '1024 px'
Check 'chose 7.5, then 1024 px: threshold' (Get-AdListValue $threshold) '13'
if ($Shot) { Save-AdWindowPicture $dialog $Shot }
Send-AdButton $dialog 'OK'
Wait-AdEnabled $main
Stop-AdBuild $p $main
$saved = Read-AdProfile $s
Check 'saved: algorithm, threshold, size' "$($saved.algorithmComparing) $($saved.thresholdDifference) $($saved.butteraugliSize)" 'Butteraugli 13 1024'

$p, $main = Start-AdBuild $Exe $s
Expand-AdWindow $main
$lists = Get-AdLists $main
$tbAlgorithm = $lists | Where-Object { (Get-AdListItems $_) -contains 'SSIM' } | Select-Object -First 1
$tbThreshold = $lists | Where-Object { $_ -ne $tbAlgorithm } | Select-Object -First 1
Check 'tool bar after a restart' "$($tbAlgorithm.Current.Name), $($tbThreshold.Current.Name)" 'Perceptual (Butteraugli), 13'
Select-AdListItem $tbAlgorithm 'Local colour difference'
Check 'tool bar, local colour difference: threshold' $tbThreshold.Current.Name '4 %'
Select-AdListItem $tbAlgorithm 'Perceptual (Butteraugli)'
Check 'tool bar, back to Butteraugli: threshold' $tbThreshold.Current.Name '13'
Stop-AdBuild $p $main
} finally { Stop-AdStrays }
"$(if ($script:failures) { "FAIL: $script:failures" } else { 'PASS' })"
