@echo off
REM PRANYAValuAI – desktop launcher (local server + default browser window)
cd /d "%~dp0\.."
if not exist .venv\Scripts\python.exe (echo Run scripts\install.bat first & exit /b 1)
.venv\Scripts\python.exe main.py
