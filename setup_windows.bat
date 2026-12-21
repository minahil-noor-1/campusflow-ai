@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -3.13 -m venv .venv
    if errorlevel 1 goto :failed
)
".venv\Scripts\python.exe" -m pip install -r backend\requirements.txt
if errorlevel 1 goto :failed
if /i "%~1"=="--build" (
    call npm.cmd --prefix frontend ci --no-audit --no-fund
    if errorlevel 1 goto :failed
    call npm.cmd --prefix frontend run build
    if errorlevel 1 goto :failed
)
if not exist "frontend\dist\index.html" (
    echo Frontend build missing. Run setup_windows.bat --build.
    exit /b 1
)
echo Setup complete. Run verify_windows.bat, then run_windows.bat.
exit /b 0
:failed
echo Setup failed. Read the command error above.
exit /b 1
