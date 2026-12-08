@echo off
rem Double-click to start PhilPlaysBass Player. Close this window to quit.
cd /d "%~dp0.."
set "PY="

rem 1) Python launcher (python.org installs)
for /f "delims=" %%P in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do if not defined PY set "PY=%%P"

rem 2) python on PATH, ignoring the Microsoft Store placeholder
if not defined PY for /f "delims=" %%P in ('where python 2^>nul ^| findstr /v /i "WindowsApps"') do if not defined PY set "PY=%%P"

rem 3) Usual install folders: python.org, Anaconda, Miniconda
if not defined PY for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do if exist "%%D\python.exe" set "PY=%%D\python.exe"
if not defined PY for %%C in ("%USERPROFILE%\anaconda3\python.exe" "%USERPROFILE%\miniconda3\python.exe" "%LOCALAPPDATA%\anaconda3\python.exe" "%LOCALAPPDATA%\miniconda3\python.exe" "%ProgramData%\anaconda3\python.exe" "%ProgramData%\miniconda3\python.exe") do if not defined PY if exist %%C set "PY=%%~C"

if not defined PY (
  echo Could not find Python on this computer.
  echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH",
  echo then double-click this file again.
  pause
  exit /b 1
)

rem Anaconda's Python needs its own folders on PATH (for SSL / downloads)
for %%F in ("%PY%") do set "PYDIR=%%~dpF"
set "PATH=%PYDIR%;%PYDIR%Scripts;%PYDIR%Library\bin;%PATH%"

echo Using Python: %PY%
"%PY%" -c "import yt_dlp" >nul 2>nul
if errorlevel 1 (
  echo Installing yt-dlp, one time only...
  "%PY%" -m pip install --disable-pip-version-check --no-warn-script-location -U yt-dlp
  if errorlevel 1 "%PY%" -m pip install --disable-pip-version-check --no-warn-script-location --user -U yt-dlp
)
"%PY%" practice_player.py
pause
