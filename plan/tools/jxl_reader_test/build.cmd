@echo off
rem Compiles harness.cpp against a checkout's adJxlQuality.cpp (v143).
rem Usage: build.cmd <checkout folder> <harness.exe to write> [asan]
rem asan: built with AddressSanitizer, whose runtime DLL is copied beside the exe.
setlocal
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
set "VS="
for /f "usebackq delims=" %%i in (`"%VSWHERE%" -latest -products * -property installationPath`) do set "VS=%%i"
if not defined VS (
  echo Visual Studio or its Build Tools not found
  exit /b 1
)
call "%VS%\VC\Auxiliary\Build\vcvars64.bat" -vcvars_ver=14.44 >nul 2>nul || exit /b 1
set "FLAGS=/O2"
if /i "%~3"=="asan" set "FLAGS=/O2 /Zi /fsanitize=address"
cl /nologo /utf-8 /EHsc /W4 /permissive- /D_CRT_SECURE_NO_WARNINGS /I "%~1\src\AntiDupl" %FLAGS% "%~dp0harness.cpp" /Fe:"%~2" /Fo:"%~2.obj" || exit /b 1
if /i "%~3"=="asan" copy /y "%VCToolsInstallDir%bin\Hostx64\x64\clang_rt.asan_dynamic-x86_64.dll" "%~dp2" >nul || exit /b 1
