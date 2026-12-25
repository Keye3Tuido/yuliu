#!/bin/bash
# Yuliu one-click launcher for macOS. Double-click this file (or run it from a terminal).
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x ".venv/bin/python" ]; then
  echo "[Yuliu] First run: creating a local Python environment and installing dependencies..."
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -e .
fi
exec .venv/bin/python -m yuliu "$@"
