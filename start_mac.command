#!/bin/bash
set -euo pipefail

cd "$(dirname "$0")"

PYTHON=".venv-mac/bin/python"
PID_FILE=".automarket.pid"
URL="http://127.0.0.1:8000"

if [[ ! -x "$PYTHON" ]]; then
  echo "The macOS environment is not installed."
  echo "Run: bash install_mac.command"
  exit 1
fi

if command -v lsof >/dev/null 2>&1 && lsof -ti tcp:8000 >/dev/null 2>&1; then
  echo "Port 8000 is already in use. Opening the existing service..."
  open "$URL"
  exit 0
fi

export ENV_FILE=".env.production"

CHILD_PID=""
cleanup() {
  if [[ -n "$CHILD_PID" ]] && kill -0 "$CHILD_PID" >/dev/null 2>&1; then
    kill "$CHILD_PID" >/dev/null 2>&1 || true
  fi
  rm -f "$PID_FILE"
}
trap cleanup EXIT INT TERM

echo "Starting AutoMarket at $URL"
"$PYTHON" start_prod.py &
CHILD_PID=$!
echo "$CHILD_PID" > "$PID_FILE"

sleep 3
if ! kill -0 "$CHILD_PID" >/dev/null 2>&1; then
  echo "AutoMarket failed to start."
  wait "$CHILD_PID"
  exit 1
fi

open "$URL"
echo "AutoMarket is running. Keep this window open."
echo "Press Ctrl+C to stop."
wait "$CHILD_PID"
