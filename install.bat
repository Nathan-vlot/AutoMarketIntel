@echo off
chcp 65001 >nul
cd /d "%~dp0"
setlocal

echo ========================================
echo  Product Selection System - Install
echo ========================================
echo.

set "PYTHON_CMD="
call :try_python "py -3.14"
if not defined PYTHON_CMD call :try_python "py -3.13"
if not defined PYTHON_CMD call :try_python "py -3.12"
if not defined PYTHON_CMD call :try_python "python"
if not defined PYTHON_CMD call :try_python "py"

if not defined PYTHON_CMD (
  echo ERROR: Could not find Python 3.12 or newer.
  echo Install the latest stable Python from https://www.python.org/downloads/
  pause
  exit /b 1
)

for /f "delims=" %%V in ('%PYTHON_CMD% -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')"') do set "PYTHON_VERSION=%%V"
echo Using Python %PYTHON_VERSION% via: %PYTHON_CMD%

if not exist ".venv-win\Scripts\python.exe" (
  echo [1/4] Creating virtual environment...
  %PYTHON_CMD% -m venv .venv-win
  if errorlevel 1 (
    echo ERROR: Could not create venv. Install Python 3.12+ from python.org
    pause
    exit /b 1
  )
) else (
  echo [1/4] Virtual environment already exists.
  .venv-win\Scripts\python.exe -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)" >nul 2>nul
  if errorlevel 1 (
    echo ERROR: Existing .venv-win uses Python older than 3.12.
    echo Delete the .venv-win folder and run install.bat again.
    pause
    exit /b 1
  )
)

call .venv-win\Scripts\activate.bat

echo [2/4] Upgrading pip...
python -m pip install --upgrade pip setuptools wheel

echo [3/4] Installing dependencies (prefer pre-built wheels)...
pip install --prefer-binary -r requirements.txt
if errorlevel 1 (
  echo.
  echo First install failed. Retrying with binary-only packages...
  pip install --only-binary=:all: pandas openpyxl fastapi "uvicorn[standard]" python-multipart
  if errorlevel 1 (
    echo.
    echo ERROR: Install still failed.
    echo.
    echo Common fix on Windows:
    echo   1. Install Python 3.12 or newer from https://www.python.org/downloads/
    echo   2. Delete folder .venv-win and run this script again
    echo.
    pause
    exit /b 1
  )
)

echo Installing optional OCR dependency...
pip install --prefer-binary -r requirements-ocr.txt
if errorlevel 1 (
  echo WARNING: Optional OCR dependency could not be installed.
  echo The main system can still run; image OCR will report a clear error if used.
)

echo [4/4] Verifying imports...
python -c "import pandas; import fastapi; import openpyxl; print('OK - Python dependencies ready; pandas', pandas.__version__)"
if errorlevel 1 (
  echo ERROR: Dependencies not working.
  pause
  exit /b 1
)

python -c "import rapidocr_onnxruntime; print('OK - OCR dependency importable')" 2>nul
if errorlevel 1 (
  echo WARNING: OCR dependency is not available on this Python/Windows setup.
  echo The main system can still run; image OCR will report a clear error if used.
)

python init_master.py

echo.
echo Install complete. Run start.bat to launch the server.
pause
exit /b 0

:try_python
%~1 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)" >nul 2>nul
if not errorlevel 1 set "PYTHON_CMD=%~1"
exit /b 0
