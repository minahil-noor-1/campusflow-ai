@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Run setup_windows.bat first.
    exit /b 1
)
if not exist "frontend\dist\index.html" (
    echo The frontend build is missing. Run setup_windows.bat --build.
    exit /b 1
)
echo CampusFlow AI is available at http://127.0.0.1:8011/
".venv\Scripts\python.exe" -m uvicorn --app-dir backend campusflow.main:app --host 127.0.0.1 --port 8011
exit /b %errorlevel%
