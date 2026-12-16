@echo off
if not exist "%~dp0READY.txt" (
    call "%~dp0Bootstrap.cmd"
    if not exist "%~dp0READY.txt" exit /b 1
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Start-Tracker.ps1" %*
if errorlevel 1 pause
