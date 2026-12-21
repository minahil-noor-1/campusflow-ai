@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Run setup_windows.bat first.
    exit /b 1
)
set "PYTHONPATH=%CD%\backend"
".venv\Scripts\python.exe" -m campusflow.verify
exit /b %errorlevel%
