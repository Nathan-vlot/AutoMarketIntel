#!/bin/bash
set -euo pipefail

cd "$(dirname "$0")"

if [[ ! -x ".venv-mac/bin/python" ]]; then
  echo "First run detected. Installing the Intel Mac environment..."
  bash install_mac.command
fi

exec bash start_mac.command
