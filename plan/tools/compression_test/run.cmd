@echo off
rem Compiles test.cpp against a checkout's adCompression.cpp, adCodecQuality.cpp and adJxlQuality.cpp (v143)
rem and runs it on the cases make_cases.py wrote.
rem Usage: run.cmd <checkout folder> <cases folder> [<folder the cases' files lie under>]
setlocal
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
set "VS="
for /f "usebackq delims=" %%i in (`"%VSWHERE%" -latest -products * -property installationPath`) do set "VS=%%i"
if not defined VS (
  echo Visual Studio or its Build Tools not found
  exit /b 1
)
call "%VS%\VC\Auxiliary\Build\vcvars64.bat" -vcvars_ver=14.44 >nul || exit /b 1
cd /d "%~2" || exit /b 1
cl /nologo /EHsc /O2 /I "%~1\src\AntiDupl" "%~dp0test.cpp" "%~1\src\AntiDupl\adCompression.cpp" "%~1\src\AntiDupl\adCodecQuality.cpp" "%~1\src\AntiDupl\adJxlQuality.cpp" /Fe:compression_test.exe >nul || exit /b 1
if "%~3"=="" ("%~2\compression_test.exe" "%~2") else ("%~2\compression_test.exe" "%~2" "%~3")
