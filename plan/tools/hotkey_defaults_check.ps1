# The keys a build's hot keys start with (HotKeyOptions.cs), without its
# window (PowerShell 7): in a new settings folder, after *Set default*, and
# when settings with fewer actions, or with keys of the user's own, are read.
#   hotkey_defaults_check.ps1 -Bin <bin\Release>
param([string]$Bin)
$ErrorActionPreference = 'Stop'
$Bin = (Resolve-Path -LiteralPath $Bin).Path.TrimEnd('\') + '\'
Add-Type -AssemblyName System.Windows.Forms
foreach ($name in 'AntiDupl.NET.Core', 'AntiDupl.NET.WinForms') { [void][Reflection.Assembly]::LoadFrom($Bin + $name + '.dll') }
$type = [AntiDupl.NET.WinForms.HotKeyOptions]
$action = $type.GetNestedType('Action')
$size = [int][Enum]::Parse($action, 'Size')
$script:failed = 0

function Key($options, [string]$name) { $options.keys[[int][Enum]::Parse($action, $name)] }
function Test([string]$what, [bool]$ok, $options) {
    if (-not $ok) { $script:failed++ }
    "{0} {1}" -f $(if ($ok) { 'ok  ' } else { 'FAIL' }), $what
    if (-not $ok) { '     ' + ((0..($size - 1) | ForEach-Object { "$([Enum]::GetName($action, $_)) $($options.keys[$_])" }) -join ', ') }
}
# Settings that held only these keys, as an earlier version wrote them.
function Read-Keys([Windows.Forms.Keys[]]$keys) {
    $options = $type::new()
    $options.keys = $keys
    $options.Check()
    $options
}
function All-Set($options) { @($options.keys | Where-Object { $_ -eq 'None' }).Count -eq 0 }

$new = $type::new()
Test 'new settings, and Set default in the dialog: every action has a key' (All-Set $new) $new
Test 'new settings: deleting a defect and the first picture are both NumPad1' ((Key $new CurrentDefectDelete) -eq 'NumPad1' -and (Key $new CurrentDuplPairDeleteFirst) -eq 'NumPad1') $new
Test 'new settings: the dialog accepts them' $new.Valid() $new
$set = $type::new()
$set.SetDefault()
Test 'new settings: the same as SetDefault gives' $new.Equals($set) $new

$old = Read-Keys 'NumPad1', 'NumPad1', 'NumPad2', 'NumPad3', 'NumPad4', 'NumPad6', 'NumPad5'
Test 'settings with the first seven actions only: the others get theirs' ((All-Set $old) -and $old.Valid()) $old

# Keys of the user's own: a default that another action of the same kind of
# result has must stay out.
$own = Read-Keys 'None', 'None', 'NumPad1', 'None', 'None', 'None', 'NumPad5'
Test 'NumPad1 on the second picture: the first gets none, the defect NumPad1' ((Key $own CurrentDuplPairDeleteFirst) -eq 'None' -and (Key $own CurrentDefectDelete) -eq 'NumPad1' -and $own.Valid()) $own
$own = Read-Keys 'None', 'None', 'NumPad2', 'None', 'None', 'None', 'NumPad1'
Test 'NumPad1 on the mistake: neither the first picture nor the defect gets it' ((Key $own CurrentDuplPairDeleteFirst) -eq 'None' -and (Key $own CurrentDefectDelete) -eq 'None' -and $own.Valid()) $own
$own = Read-Keys 'NumPad5', 'NumPad1', 'NumPad2', 'NumPad3', 'NumPad4', 'NumPad6', 'None'
Test 'NumPad5 on the defect: the mistake gets none' ((Key $own CurrentMistake) -eq 'None' -and $own.Valid()) $own

# A key switched off in settings of this version's size stays off.
$off = $type::new()
$off.keys[[int][Enum]::Parse($action, 'CurrentDuplPairDeleteFirst')] = 'None'
$copy = $type::new($off)
Test 'a key switched off stays off' ((Key $copy CurrentDuplPairDeleteFirst) -eq 'None') $copy
"$($script:failed) failed"
exit [int]($script:failed -gt 0)
