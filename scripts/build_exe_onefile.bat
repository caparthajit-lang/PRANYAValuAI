@echo off
REM PRANYAValuAI – build a single, shareable Windows EXE with PyInstaller (output: dist\PRANYAValuAI.exe)
cd /d "%~dp0\.."
if not exist .venv\Scripts\python.exe (echo Run scripts\install.bat first & exit /b 1)
.venv\Scripts\python.exe -m pip install "pyinstaller>=6.10" || exit /b 1
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --workpath build\onefile desktop\pranyavaluai_onefile.spec || exit /b 1
echo.
echo Built: dist\PRANYAValuAI.exe  (share this single file; a "data" folder is created next to it on first run)
