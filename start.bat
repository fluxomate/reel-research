@echo off
REM ============================================================
REM Reel Research — local launcher
REM Double-click this file (or pin it to your taskbar) to start
REM the app. Close this terminal window to stop it.
REM ============================================================
title Reel Research

cd /d "%~dp0"

REM Kill anything already listening on port 8000 (e.g. a previous run)
for /f "tokens=5" %%a in ('netstat -aon ^| findstr "LISTENING" ^| findstr ":8000"') do (
    taskkill /F /PID %%a >nul 2>&1
)

echo.
echo  Reel Research starting at http://127.0.0.1:8000
echo  Your browser will open in a moment...
echo  Close this window to stop the app.
echo.

".venv\Scripts\python.exe" run_app.py
pause
