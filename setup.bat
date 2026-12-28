@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo   KISSMatrix - One-Time Setup
echo ============================================

set "PY_CMD="

where python >nul 2>nul
if %errorlevel% neq 0 goto :check_py_launcher
python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if %errorlevel% equ 0 set "PY_CMD=python"

:check_py_launcher
if not "%PY_CMD%"=="" goto :use_system_python
where py >nul 2>nul
if %errorlevel% neq 0 goto :use_uv
py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if %errorlevel% equ 0 set "PY_CMD=py -3"
if "%PY_CMD%"=="" goto :use_uv

:use_system_python
if exist ".venv\Scripts\python.exe" goto :install_deps
echo [1/2] Creating isolated virtual environment in .venv ...
%PY_CMD% -m venv .venv
if %errorlevel% neq 0 goto :use_uv
goto :install_deps

:install_deps
echo [2/2] Installing lightweight dependencies: aiohttp, segno ...
".venv\Scripts\python.exe" -m pip install -r requirements.txt --quiet
if %errorlevel% neq 0 goto :dep_failed
goto :done

:use_uv
echo [INFO] Python 3.10+ not found - bootstrapping isolated Python 3.12 via uv ...
set "UV_BIN="
where uv >nul 2>nul
if %errorlevel% equ 0 set "UV_BIN=uv"
if "%UV_BIN%"=="" if exist "%USERPROFILE%\.local\bin\uv.exe" set "UV_BIN=%USERPROFILE%\.local\bin\uv.exe"
if "%UV_BIN%"=="" if exist "%USERPROFILE%\.cargo\bin\uv.exe" set "UV_BIN=%USERPROFILE%\.cargo\bin\uv.exe"
if not "%UV_BIN%"=="" goto :run_uv

powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
if exist "%USERPROFILE%\.local\bin\uv.exe" set "UV_BIN=%USERPROFILE%\.local\bin\uv.exe"
if "%UV_BIN%"=="" if exist "%USERPROFILE%\.cargo\bin\uv.exe" set "UV_BIN=%USERPROFILE%\.cargo\bin\uv.exe"
if "%UV_BIN%"=="" set "UV_BIN=uv"

:run_uv
"%UV_BIN%" venv --python 3.12 .venv
if %errorlevel% neq 0 goto :uv_failed
"%UV_BIN%" pip install --python ".venv\Scripts\python.exe" -r requirements.txt
if %errorlevel% neq 0 goto :dep_failed
goto :done

:uv_failed
echo [ERROR] Failed to bootstrap Python 3.12. Install Python 3.10+ from https://www.python.org/downloads/
if /I not "%~1"=="--no-pause" pause
exit /b 1

:dep_failed
echo [ERROR] Dependency installation failed.
if /I not "%~1"=="--no-pause" pause
exit /b 1

:done
echo.
echo [OK] Setup complete! Double-click start.bat to launch KISSMatrix.
if /I not "%~1"=="--no-pause" pause
