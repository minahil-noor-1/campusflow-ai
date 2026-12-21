@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Run setup_windows.bat first.
    exit /b 1
)
".venv\Scripts\python.exe" -m pip install -r backend\requirements-semantic.txt
if errorlevel 1 exit /b 1
set "PYTHONPATH=%CD%\backend"
".venv\Scripts\python.exe" -m campusflow.knowledge
exit /b %errorlevel%
