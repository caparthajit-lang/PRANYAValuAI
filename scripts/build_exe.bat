@echo off
REM PRANYAValuAI – build the Windows executable with PyInstaller (output: dist\PRANYAValuAI\PRANYAValuAI.exe)
cd /d "%~dp0\.."
if not exist .venv\Scripts\python.exe (echo Run scripts\install.bat first & exit /b 1)
.venv\Scripts\python.exe -m pip install "pyinstaller>=6.10" || exit /b 1
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean desktop\pranyavaluai.spec || exit /b 1
echo.
echo Built: dist\PRANYAValuAI\PRANYAValuAI.exe  (data folder is created next to the EXE on first run)
