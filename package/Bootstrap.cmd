@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Bootstrap.ps1" %*
if errorlevel 1 (pause) else (echo Ready. Open Start-Tracker.cmd & pause)
