@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist ".venv-win\Scripts\python.exe" (
  echo Virtual environment not found. Running install.bat first...
  call install.bat
  if errorlevel 1 exit /b 1
)

call .venv-win\Scripts\activate.bat

.venv-win\Scripts\python.exe -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)" >nul 2>nul
if errorlevel 1 (
  echo Existing virtual environment uses Python older than 3.12.
  echo Delete the .venv-win folder and run install.bat again.
  pause
  exit /b 1
)

python -c "import pandas, fastapi" 2>nul
if errorlevel 1 (
  echo Dependencies missing. Running install.bat...
  call install.bat
  if errorlevel 1 exit /b 1
)

echo.
echo Starting production server at http://127.0.0.1:8000
echo Local access uses 127.0.0.1 on port 8000.
echo Keep this window open while using the system.
echo.

start "" "http://127.0.0.1:8000"
python start_prod.py
pause
