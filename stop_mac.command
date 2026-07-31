#!/bin/bash
set -euo pipefail

cd "$(dirname "$0")"

PID_FILE=".automarket.pid"
STOPPED=0

if [[ -f "$PID_FILE" ]]; then
  PID="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [[ "$PID" =~ ^[0-9]+$ ]] && kill -0 "$PID" >/dev/null 2>&1; then
    kill "$PID"
    STOPPED=1
  fi
  rm -f "$PID_FILE"
fi

if [[ "$STOPPED" -eq 0 ]] && command -v lsof >/dev/null 2>&1; then
  PIDS="$(lsof -ti tcp:8000 2>/dev/null || true)"
  if [[ -n "$PIDS" ]]; then
    kill $PIDS
    STOPPED=1
  fi
fi

if [[ "$STOPPED" -eq 1 ]]; then
  echo "AutoMarket has been stopped."
else
  echo "No AutoMarket process was found on port 8000."
fi
