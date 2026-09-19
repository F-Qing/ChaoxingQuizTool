@echo off
title Build single exe - Chaoxing Quiz Extractor
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 goto no_python

echo [1/4] Checking dependencies (pinned to tested versions)...
python -m pip install "requests==2.34.2"
python -m pip install "DrissionPage==4.1.1.4"
python -m pip show pyinstaller >nul 2>nul
if errorlevel 1 python -m pip install pyinstaller

echo [2/4] Building exe (1-3 minutes, keep this window open)...
python -m PyInstaller -F -w -n ChaoxingQuizTool --noconfirm --exclude-module cryptography --collect-all DrissionPage --collect-data tldextract --distpath output_exe --workpath build_tmp --specpath build_tmp chaoxing_extractor_simple.py
if errorlevel 1 goto fail

echo [3/4] BUILD SUCCESS!
echo.
echo Output file:
echo   %~dp0output_exe\ChaoxingQuizTool.exe
echo.
echo Tip: you may rename the exe, e.g. "ChaoxingQuizTool.exe" -^> "learning-tool.exe"
echo The customer PC does NOT need Python installed.
echo [4/4] Opening output folder...
explorer "%~dp0output_exe"
echo.
pause
exit /b 0

:no_python
echo.
echo [ERROR] Python was not found on this PC.
echo Please install it from  https://www.python.org/downloads/
echo IMPORTANT: tick "Add Python to PATH" during install.
echo Then run this file again.
echo.
pause
exit /b 1

:fail
echo.
echo [BUILD FAILED] Something went wrong during packaging.
echo Please screenshot the red error text above and send it to the developer.
echo.
pause
exit /b 1
