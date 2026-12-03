@echo off
REM PRANYAValuAI – start the web application (http://localhost:8501)
cd /d "%~dp0\.."
if not exist .venv\Scripts\python.exe (echo Run scripts\install.bat first & exit /b 1)
.venv\Scripts\python.exe -m streamlit run app.py --server.port 8501 --browser.gatherUsageStats false
