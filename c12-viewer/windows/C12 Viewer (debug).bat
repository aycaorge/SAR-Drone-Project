@echo off
rem Runs C12 Viewer with a console window, to see error messages.
cd /d "%~dp0.."
".venv\Scripts\python.exe" app.py
pause
