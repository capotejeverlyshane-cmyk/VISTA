@echo off
cd /d "%~dp0"
"backend\Scripts\python.exe" "backend\setup_railway_gmail.py"
if errorlevel 1 pause
