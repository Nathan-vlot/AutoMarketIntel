@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Virtual environment not found. Running install.bat first...
  call install.bat
  if errorlevel 1 exit /b 1
)

call .venv\Scripts\activate.bat

python -c "import pandas, fastapi" 2>nul
if errorlevel 1 (
  echo Dependencies missing. Running install.bat...
  call install.bat
  if errorlevel 1 exit /b 1
)

echo.
echo Starting server at http://127.0.0.1:8000
echo Keep this window open while using the system.
echo.

start "" "http://127.0.0.1:8000"
python app.py
pause
