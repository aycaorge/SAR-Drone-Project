@echo off
rem Double-click while on the SkydroidLink Wi-Fi (Windows asks for admin rights).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0connect-c12.ps1"
