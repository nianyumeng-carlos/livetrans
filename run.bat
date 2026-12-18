@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [livetrans] first run, setting up the environment...
    call setup.bat
    if errorlevel 1 exit /b 1
)

set PYTHONIOENCODING=utf-8
".venv\Scripts\python.exe" -m livetrans %*
set RC=%ERRORLEVEL%
if not "%RC%"=="0" pause
exit /b %RC%
