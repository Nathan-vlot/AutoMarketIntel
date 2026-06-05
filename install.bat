@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================
echo  Product Selection System - Install
echo ========================================
echo.

if not exist ".venv\Scripts\python.exe" (
  echo [1/4] Creating virtual environment...
  python -m venv .venv
  if errorlevel 1 (
    py -m venv .venv
    if errorlevel 1 (
      echo ERROR: Could not create venv. Install Python 3.10+ from python.org
      pause
      exit /b 1
    )
  )
) else (
  echo [1/4] Virtual environment already exists.
)

call .venv\Scripts\activate.bat

echo [2/4] Upgrading pip...
python -m pip install --upgrade pip setuptools wheel

echo [3/4] Installing dependencies (prefer pre-built wheels)...
pip install --prefer-binary -r requirements.txt
if errorlevel 1 (
  echo.
  echo First install failed. Retrying with binary-only packages...
  pip install --only-binary=:all: pandas openpyxl fastapi "uvicorn[standard]" python-multipart rapidocr-onnxruntime
  if errorlevel 1 (
    echo.
    echo ERROR: Install still failed.
    echo.
    echo Common fix on Windows:
    echo   1. Install Python 3.11 or 3.12 from https://www.python.org/downloads/
    echo   2. Delete folder .venv and run this script again
    echo.
    pause
    exit /b 1
  )
)

echo [4/4] Verifying imports...
python -c "import pandas; import fastapi; import openpyxl; import rapidocr_onnxruntime; print('OK - pandas', pandas.__version__)"
if errorlevel 1 (
  echo ERROR: Dependencies not working.
  pause
  exit /b 1
)

python init_master.py

echo.
echo Install complete. Run start.bat to launch the server.
pause
