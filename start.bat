@echo off
cd /d "%~dp0"
title Prop Finder

python --version >nul 2>nul
if not errorlevel 1 goto haspython

echo Python is not installed on this computer yet.
echo Python is a free program this tool needs to run.
echo.
choice /c YN /m "Install it automatically now"
if errorlevel 2 goto manualpython
winget --version >nul 2>nul
if errorlevel 1 goto manualpython
winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
echo.
echo When the install finishes, CLOSE this window and double-click start.bat again.
pause
exit /b 0

:manualpython
echo.
echo To install Python yourself:
echo 1. Go to https://www.python.org/downloads/ and install it.
echo 2. On the first screen, check the box "Add python.exe to PATH".
echo 3. Then double-click start.bat again.
echo.
pause
exit /b 1

:haspython
if exist .env goto havekey
echo First-time setup.
echo You need a free key from https://the-odds-api.com
echo Sign up there, then copy the key from the email they send.
echo.
set /p KEY=Paste your key here and press Enter: 
if "%KEY%"=="" goto nokey
>.env echo ODDS_API_KEY=%KEY%
goto havekey

:nokey
echo No key entered. Run this again when you have it.
pause
exit /b 1

:havekey
if exist .installed goto run
echo Installing the needed packages. This only happens once...
python -m pip install -r requirements.txt
if errorlevel 1 goto installfailed
echo done>.installed
goto run

:installfailed
echo.
echo The install failed. Check your internet connection and try again.
pause
exit /b 1

:run
python app.py
if errorlevel 1 pause