@echo off
REM PRANYAValuAI – run the automated test suite and save a JUnit report
cd /d "%~dp0\.."
.venv\Scripts\python.exe -m pytest -rA --junitxml=documentation\test_results.xml
