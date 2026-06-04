@echo off
REM Double-click me to restart the Windows MIDI service (will prompt for admin).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0reset-midi.ps1"
