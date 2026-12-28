#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

echo "=== KISSMatrix One-Time Setup ==="

if ! command -v python3 >/dev/null 2>&1; then
  echo "[ERROR] python3 was not found. Install Python 3.10+ first."
  exit 1
fi

python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip --quiet
.venv/bin/python -m pip install -r requirements.txt

OS_NAME="$(uname -s)"
if [ "$OS_NAME" = "Linux" ] && ! command -v xdotool >/dev/null 2>&1; then
  echo
  echo "[NOTE] 'xdotool' was not found. Install it for X11 hotkeys & media keys:"
  echo "  Debian/Ubuntu: sudo apt install xdotool"
  echo "  Fedora:        sudo dnf install xdotool"
  echo "  Arch:          sudo pacman -S xdotool"
elif [ "$OS_NAME" = "Darwin" ]; then
  echo
  echo "[NOTE] On macOS, grant your terminal Accessibility permission in:"
  echo "  System Settings -> Privacy & Security -> Accessibility"
fi

echo
echo "[OK] Setup complete! Run ./start.sh to launch KISSMatrix."
