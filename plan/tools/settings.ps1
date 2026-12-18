# Puts a settings set (settings\<name>.json) into a dev build's settings
# folder, for "Run dev build.cmd" and anything else that starts a build
# outside the UI checks (which do it through Start-AdBuild):
#   pwsh -File settings.ps1 -Set expanded|defaults -Folder <settings folder> -Exe <AntiDupl.NET.WinForms.exe> [-Again]
# -Again applies the set even when the folder already records it.
param([Parameter(Mandatory)][string]$Set, [Parameter(Mandatory)][string]$Folder,
    [Parameter(Mandatory)][string]$Exe, [switch]$Again)
. (Join-Path $PSScriptRoot 'ui_automation.ps1')
try {
    Initialize-AdSettings $Exe $Folder -Set $Set -Again:$Again
} finally {
    Stop-AdStrays
}
