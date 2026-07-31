#!/bin/bash
set -euo pipefail

cd "$(dirname "$0")"

echo "========================================"
echo " AutoMarket - Intel Mac Installer"
echo "========================================"

ARCH="$(uname -m)"
if [[ "$ARCH" != "x86_64" ]]; then
  echo "Warning: detected architecture '$ARCH'."
  echo "This migration package is prepared for Intel Mac (x86_64)."
fi

PYTHON_CMD=""
for candidate in python3.13 python3.12 python3.11 python3; do
  if command -v "$candidate" >/dev/null 2>&1; then
    if "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1; then
      PYTHON_CMD="$candidate"
      break
    fi
  fi
done

if [[ -z "$PYTHON_CMD" ]]; then
  echo
  echo "Python 3.11 or newer was not found."
  echo "Recommended Intel Mac command:"
  echo "  brew install python@3.12"
  echo
  echo "After installing Python, run this installer again."
  exit 1
fi

echo "Using: $($PYTHON_CMD --version)"

if [[ ! -x ".venv-mac/bin/python" ]]; then
  echo "[1/5] Creating macOS virtual environment..."
  "$PYTHON_CMD" -m venv .venv-mac
else
  echo "[1/5] Existing macOS virtual environment found."
fi

source ".venv-mac/bin/activate"

echo "[2/5] Updating pip tools..."
python -m pip install --upgrade pip setuptools wheel

echo "[3/5] Installing required dependencies..."
python -m pip install --prefer-binary -r requirements.txt

echo "[4/5] Installing optional OCR support..."
if [[ -f "requirements-ocr.txt" ]]; then
  if ! python -m pip install --prefer-binary -r requirements-ocr.txt; then
    echo "Warning: OCR dependency could not be installed."
    echo "The main system will still run; only image OCR will be unavailable."
  fi
fi

echo "[5/5] Preparing local folders and validating imports..."
mkdir -p \
  data/production/uploads/_unmatched_asin \
  data/production/cache_inbox \
  data/production/outputs \
  data/production/category_reports \
  data/production/database_backups

python -c "import fastapi, uvicorn, pandas, openpyxl; print('Core dependencies: OK')"
python init_master.py

chmod +x install_mac.command start_mac.command stop_mac.command AutoMarket_Mac.command 2>/dev/null || true

echo
echo "Installation completed."
echo "Run ./AutoMarket_Mac.command or ./start_mac.command"
