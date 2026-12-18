#!/usr/bin/env bash
# ==============================================================================
# Vpad Linux Installer
# Supports X11 and Wayland (Ubuntu, Debian, Fedora, Arch, etc.).
# Creates a project-local .venv, installs Vpad, verifies dependencies, and
# optionally configures GNOME on-demand Ctrl+Space shortcut (0% idle CPU).
# ==============================================================================

set -euo pipefail

if [[ "$(uname -s)" != "Linux" ]]; then
  echo "[ERROR] This installer is for Linux only." >&2
  exit 1
fi

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

HOST_ARCH="$(uname -m)"
SESSION_TYPE="${XDG_SESSION_TYPE:-unknown}"

echo ""
echo "========================================================"
echo "  Vpad Desktop Installer (Linux)"
echo "========================================================"
echo "Project directory : $PROJECT_DIR"
echo "CPU architecture  : $HOST_ARCH"
echo "Display session   : $SESSION_TYPE"
echo ""

# 1. Check Git
if ! command -v git >/dev/null 2>&1; then
  echo "[ERROR] Git is not installed." >&2
  echo "Install it via your package manager (e.g. sudo apt install git)." >&2
  exit 1
fi

# 2. Find a supported Python (3.10 - 3.13)
PYTHON_BIN=""
for candidate in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$candidate" >/dev/null 2>&1; then
    if "$candidate" -c "import sys; raise SystemExit(0 if (3, 10) <= sys.version_info[:2] < (3, 14) else 1)" 2>/dev/null; then
      PYTHON_BIN="$(command -v "$candidate")"
      break
    fi
  fi
done

if [[ -z "$PYTHON_BIN" ]]; then
  echo "[ERROR] Supported Python (3.10 - 3.13) was not found." >&2
  echo "Install Python 3.10 - 3.13 via your package manager (e.g. sudo apt install python3 python3-venv)." >&2
  exit 1
fi

PY_VER="$("$PYTHON_BIN" -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')")"
echo "[OK] Python $PY_VER ($PYTHON_BIN)"

# Check venv module
if ! "$PYTHON_BIN" -m venv --help >/dev/null 2>&1; then
  echo "[ERROR] Python venv module is missing." >&2
  echo "On Ubuntu/Debian: sudo apt install python3-venv" >&2
  exit 1
fi

# Check Tkinter availability (needed for the floating HUD)
if ! "$PYTHON_BIN" -c "import tkinter" 2>/dev/null; then
  echo "[WARNING] Tkinter is not available in $PYTHON_BIN." >&2
  echo "Vpad can still dictate, but the floating HUD will be disabled until Tkinter is installed." >&2
  echo "  Ubuntu/Debian: sudo apt install python3-tk" >&2
  echo "  Fedora:        sudo dnf install python3-tkinter" >&2
  echo "  Arch:          sudo pacman -S tk" >&2
else
  echo "[OK] Tkinter is available."
fi

# Check clipboard / paste tools
if [[ "$SESSION_TYPE" == "wayland" ]]; then
  if ! command -v wl-copy >/dev/null 2>&1; then
    echo "[WARNING] wl-copy not found. Install wl-clipboard for Wayland clipboard pasting." >&2
  fi
  if ! command -v ydotool >/dev/null 2>&1; then
    echo "[WARNING] ydotool not found. Install ydotool for Wayland auto-paste." >&2
  fi
else
  if ! command -v xclip >/dev/null 2>&1 && ! command -v xsel >/dev/null 2>&1; then
    echo "[WARNING] Neither xclip nor xsel found. Install xclip for X11 clipboard pasting." >&2
  fi
  if ! command -v xdotool >/dev/null 2>&1; then
    echo "[WARNING] xdotool not found. Install xdotool for X11 auto-paste." >&2
  fi
fi

# 3. Create project-local .venv
if [[ ! -x "$PROJECT_DIR/.venv/bin/python" ]]; then
  echo "Creating virtual environment in .venv..."
  "$PYTHON_BIN" -m venv "$PROJECT_DIR/.venv"
else
  echo "[OK] Reusing existing .venv virtual environment."
fi

VENV_PY="$PROJECT_DIR/.venv/bin/python"
VENV_VPAD="$PROJECT_DIR/.venv/bin/vpad"

# 4. Upgrade pip, setuptools, wheel and install Vpad
echo "Upgrading pip, setuptools, and wheel..."
"$VENV_PY" -m pip install --upgrade pip setuptools wheel

echo "Installing Vpad and dependencies..."
"$VENV_PY" -m pip install -e "$PROJECT_DIR"

# 5. Verify compilation, CLI, and imports
echo "Running syntax check (compileall)..."
"$VENV_PY" -m compileall -q "$PROJECT_DIR/apps"

echo "Verifying vpad CLI..."
"$VENV_VPAD" --help >/dev/null

echo "Verifying required Python packages..."
if ! "$VENV_PY" -c "import sounddevice, numpy, pynput, pyperclip, faster_whisper; print('[OK] Core packages imported successfully.')"; then
  echo "[ERROR] One or more core packages failed to import." >&2
  echo "If sounddevice reports PortAudio missing:" >&2
  echo "  Ubuntu/Debian: sudo apt install libportaudio2" >&2
  echo "  Fedora:        sudo dnf install portaudio" >&2
  echo "  Arch:          sudo pacman -S portaudio" >&2
  exit 1
fi

# 6. Create .env from .env.example if missing (never overwrite existing .env)
if [[ ! -f "$PROJECT_DIR/.env" && -f "$PROJECT_DIR/.env.example" ]]; then
  cp "$PROJECT_DIR/.env.example" "$PROJECT_DIR/.env"
  echo "[OK] Created .env from .env.example"
else
  echo "[OK] Preserved existing .env configuration."
fi

chmod +x "$PROJECT_DIR/run_vpad.sh" "$PROJECT_DIR/setup.sh" "$PROJECT_DIR/uninstall_linux.sh" 2>/dev/null || true

# 7. Optional GNOME On-Demand Ctrl+Space setup (skip prompt if --non-interactive)
if [[ "${1:-}" != "--non-interactive" ]]; then
  echo ""
  read -r -p "Bind Ctrl+Space on-demand shortcut in GNOME (0% idle CPU)? [y/N] " BIND_GNOME
  if [[ "$BIND_GNOME" =~ ^[Yy]$ ]]; then
    "$PROJECT_DIR/setup.sh"
  fi
fi

echo ""
echo "========================================================"
echo "  Vpad Linux Installation Complete!"
echo "========================================================"
echo ""
echo "Launch Vpad:"
echo "  ./run_vpad.sh"
echo ""
echo "Dictation hotkey   : Ctrl + Space (Esc cancels)"
echo "Prompt Mode hotkey : F9 (converts rough speech to structured prompt)"
echo "Multi-language tip : Set VPAD_MODEL=base (or small) in .env for 99+ languages"
echo ""
echo "Or bind Ctrl+Space & F9 on-demand in GNOME anytime (0% idle CPU):"
echo "  ./setup.sh"
echo ""
