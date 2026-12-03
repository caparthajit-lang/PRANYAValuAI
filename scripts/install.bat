@echo off
REM PRANYAValuAI – create virtual environment and install pinned dependencies
cd /d "%~dp0\.."
where python >nul 2>nul || (echo Python 3.11+ is required on PATH & exit /b 1)
if not exist .venv (python -m venv .venv || exit /b 1)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements.txt || exit /b 1
if not exist .env copy .env.example .env >nul
if not exist sample_data\demo_financial_statements.xlsx python scripts\generate_sample_data.py
echo.
echo Installation complete. Run scripts\run_web.bat or scripts\run_desktop.bat
