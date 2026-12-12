@echo off
curl -s -X POST -H "Content-Type: application/json" -d "{}" http://127.0.0.1:8000/shutdown >nul 2>nul
if errorlevel 1 goto notrunning
echo Prop Finder stopped.
timeout /t 2 >nul
exit /b 0

:notrunning
echo Prop Finder does not seem to be running.
timeout /t 3 >nul