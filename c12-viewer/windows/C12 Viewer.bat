@echo off
rem Starts C12 Viewer without a console window. Run Install.bat once first.
cd /d "%~dp0.."
if not exist ".venv\Scripts\pythonw.exe" (
  echo C12 Viewer is not installed yet - run windows\Install.bat first.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" app.py
