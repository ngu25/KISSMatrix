#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

echo "=== KISSMatrix One-Time Setup ==="
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip --quiet
.venv/bin/python -m pip install -r requirements.txt
echo "[OK] Setup complete! Run ./start.sh to launch KISSMatrix."
