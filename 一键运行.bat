@echo off
title Chaoxing Quiz Extractor - Launcher
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 goto no_python

rem Dependencies are pinned to the versions this tool was tested with,
rem so a first run cannot pull an untested new release from PyPI.
rem Already-satisfied pins do NOT hit the network, so running this every time is cheap.
python -m pip install "requests==2.34.2"
if errorlevel 1 (
    echo Failed to install requests. Check your internet connection.
    pause
    exit /b 1
)

python -m pip install "DrissionPage==4.1.1.4"
if errorlevel 1 (
    echo Failed to install DrissionPage. Browser mode will be unavailable,
    echo but you can still use the manual URL plus Cookie mode.
)

echo Starting app...
echo.
python chaoxing_extractor_simple.py
echo.
echo App closed. Press any key to exit.
pause >nul
exit /b 0

:no_python
echo.
echo [ERROR] Python was not found on this PC.
echo.
echo How to fix (one time only):
echo   1. Open  https://www.python.org/downloads/
echo   2. Click the yellow "Download Python" button, install it
echo   3. IMPORTANT: tick "Add Python to PATH" on the first page
echo   4. After install, double-click this file again
echo.
pause
exit /b 1
