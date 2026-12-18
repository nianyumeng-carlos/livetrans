@echo off
setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo [livetrans] Python 3.10+ not found in PATH.
    echo Download it from https://www.python.org/downloads/ and tick "Add to PATH".
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [livetrans] creating virtual environment .venv ...
    python -m venv .venv
    if errorlevel 1 (
        pause
        exit /b 1
    )
)

echo [livetrans] installing dependencies...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    pause
    exit /b 1
)

where nvidia-smi >nul 2>nul
if not errorlevel 1 (
    echo [livetrans] NVIDIA GPU detected, installing CUDA runtime...
    ".venv\Scripts\python.exe" -m pip install -r requirements-cuda.txt
)

if not exist config.toml (
    copy config.example.toml config.toml >nul
    echo [livetrans] created config.toml
)

echo.
echo [livetrans] setup complete. Start it with:  run.bat
pause
