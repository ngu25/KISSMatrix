@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo First run detected - running one-time setup...
    call "%~dp0setup.bat" --no-pause
    if not exist ".venv\Scripts\python.exe" exit /b 1
)

".venv\Scripts\python.exe" "%~dp0kissmatrix.py" %*
if %errorlevel% neq 0 (
    echo.
    echo KISSMatrix exited with error code %errorlevel%.
    pause
)
