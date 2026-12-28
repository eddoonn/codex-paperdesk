@echo off
setlocal
cd /d "%~dp0"
if exist "%USERPROFILE%\.local\bin\rtk.exe" (
  "%USERPROFILE%\.local\bin\rtk.exe" proxy python -B desk.py --open
) else (
  python -B desk.py --open
)
if errorlevel 1 pause
