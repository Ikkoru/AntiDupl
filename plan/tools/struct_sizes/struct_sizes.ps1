<#
Checks that the C# mirrors of the core's exported structs have the
core's sizes. The GUI reads results as an array with the C# struct's
size: a field one side has and the other lacks shifts every result
after the first (garbage values, or an OverflowException in CoreResult),
and only shows at run time, as the GUI's first search.

Compiles sizes.cpp against the checkout's AntiDupl.h (toolset v143), and
loads the checkout's built AntiDupl.NET.Core.dll (build it first).
Exit 1 on a mismatch.

    pwsh -File struct_sizes.ps1 <checkout> [<folder holding AntiDupl.h>]

The second argument, a folder with an edited copy of AntiDupl.h, is
for proving the check fails.
#>
param([Parameter(Mandatory)][string]$Checkout, [string]$HeaderDir)
$ErrorActionPreference = 'Stop'
if (-not $HeaderDir) { $HeaderDir = Join-Path $Checkout 'src\AntiDupl' }
# The compiler runs in another folder: a relative path would not reach it.
$Checkout = (Resolve-Path -LiteralPath $Checkout).Path
$HeaderDir = (Resolve-Path -LiteralPath $HeaderDir).Path
$work = Join-Path ([IO.Path]::GetTempPath()) "struct_sizes_$PID"
New-Item -ItemType Directory -Force $work | Out-Null
try {
    $vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
    $vs = & $vswhere -latest -products * -property installationPath
    $cmd = @"
@echo off
call "$vs\VC\Auxiliary\Build\vcvars64.bat" -vcvars_ver=14.44 >nul
cd /d "$work"
cl /nologo /EHsc /I "$HeaderDir" "$PSScriptRoot\sizes.cpp" /Fe:sizes.exe >nul || exit /b 1
"$work\sizes.exe"
"@
    $bat = Join-Path $work 'run.cmd'
    [IO.File]::WriteAllText($bat, ($cmd -replace "`r?`n", "`r`n"))
    $native = (& $bat 2>$null) | Where-Object { $_ -match '^\w+ \d+$' }
    if (-not $native) { throw "sizes.cpp did not compile or run" }
    Add-Type -Path (Join-Path $Checkout 'bin\Release\AntiDupl.NET.Core.dll')
    $bad = 0
    foreach ($line in $native) {
        $name, $size = $line -split ' '
        $managed = [Runtime.InteropServices.Marshal]::SizeOf([type]"AntiDupl.NET.Core.Original.CoreDll+$name")
        $ok = [int]$size -eq $managed
        "{0,-16} core {1,8}  C# {2,8}  {3}" -f $name, $size, $managed, ($(if ($ok) { 'ok' } else { 'MISMATCH' }))
        if (-not $ok) { $bad++ }
    }
    exit [int]($bad -gt 0)
}
finally {
    Remove-Item -Recurse -Force -LiteralPath $work -ErrorAction SilentlyContinue
}
