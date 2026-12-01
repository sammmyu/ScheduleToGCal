@echo off
rem Copy the schedule text first, then double-click this file.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Setup has not been run on this PC yet. Double-click setup.bat first.
    echo.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" main.py %*
echo.
pause
