@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo   KISSMatrix - One-Time Setup
echo ============================================

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Python 3 was not found in PATH.
    echo Install Python 3.10+ from https://www.python.org/downloads/ and check "Add Python to PATH".
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/2] Creating isolated virtual environment in .venv ...
    python -m venv .venv
    if %errorlevel% neq 0 (
        echo [ERROR] Failed to create .venv
        pause
        exit /b 1
    )
) else (
    echo [1/2] Existing .venv found.
)

echo [2/2] Installing lightweight dependencies (aiohttp, segno)...
".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo [ERROR] Dependency installation failed.
    pause
    exit /b 1
)

echo.
echo [OK] Setup complete! Double-click start.bat to launch KISSMatrix.
if /I not "%~1"=="--no-pause" pause
