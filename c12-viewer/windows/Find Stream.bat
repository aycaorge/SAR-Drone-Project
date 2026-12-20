@echo off
rem Scans the camera network and writes stream_probe.txt (run on the SkydroidLink Wi-Fi).
cd /d "%~dp0.."
".venv\Scripts\python.exe" tools\find_stream.py
echo.
echo Done. You can close this window.
pause
