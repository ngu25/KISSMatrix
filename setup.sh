#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

echo "=== KISSMatrix One-Time Setup ==="

has_valid_python() {
  command -v python3 >/dev/null 2>&1 \
    && python3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" 2>/dev/null \
    && python3 -m venv --help >/dev/null 2>&1
}

if has_valid_python; then
  if [ ! -x ".venv/bin/python" ]; then
    echo "[1/2] Creating isolated virtual environment in .venv ..."
    python3 -m venv .venv
  else
    echo "[1/2] Existing .venv found."
  fi
  echo "[2/2] Installing lightweight dependencies (aiohttp, segno)..."
  .venv/bin/python -m pip install -r requirements.txt --quiet
else
  echo "[INFO] Python 3.10+ (with venv) not found — bootstrapping isolated Python 3.12 via uv (no sudo needed)..."
  UV_BIN="$(command -v uv || true)"
  if [ -z "$UV_BIN" ] && [ -x "$HOME/.local/bin/uv" ]; then
    UV_BIN="$HOME/.local/bin/uv"
  fi
  if [ -z "$UV_BIN" ]; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
    UV_BIN="$(command -v uv || echo "$HOME/.local/bin/uv")"
  fi
  "$UV_BIN" venv --python 3.12 .venv
  "$UV_BIN" pip install --python .venv/bin/python -r requirements.txt
fi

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
