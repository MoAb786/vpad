#!/usr/bin/env bash
# ==============================================================================
# Vpad macOS Installer
# Supports Apple Silicon (arm64) and Intel (x86_64) Macs.
# Creates a project-local .venv, installs Vpad, verifies dependencies, and
# optionally configures a per-user LaunchAgent for login startup.
# ==============================================================================

set -euo pipefail

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "[ERROR] This installer is for macOS only." >&2
  exit 1
fi

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

HOST_ARCH="$(uname -m)"
MACOS_VER="$(sw_vers -productVersion 2>/dev/null || echo 'unknown')"

echo ""
echo "========================================================"
echo "  Vpad Desktop Installer (macOS)"
echo "========================================================"
echo "Project directory : $PROJECT_DIR"
echo "macOS version     : $MACOS_VER"
echo "CPU architecture  : $HOST_ARCH"
echo ""

# 1. Check Git
if ! command -v git >/dev/null 2>&1; then
  echo "[ERROR] Git is not installed." >&2
  echo "Install Xcode Command Line Tools with: xcode-select --install" >&2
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
  echo "Recommended: download the universal2 installer from https://www.python.org/downloads/macos/" >&2
  echo "Or with Homebrew: brew install python@3.13" >&2
  exit 1
fi

PY_VER="$("$PYTHON_BIN" -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')")"
PY_MM="$("$PYTHON_BIN" -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")"
PY_ARCH="$("$PYTHON_BIN" -c "import platform; print(platform.machine())")"

echo "[OK] Python $PY_VER ($PYTHON_BIN, arch=$PY_ARCH)"

if [[ "$HOST_ARCH" == "arm64" && "$PY_ARCH" == "x86_64" ]]; then
  echo "[WARNING] You are on Apple Silicon (arm64) but this Python is running under Rosetta (x86_64)." >&2
  echo "For best performance, use a native arm64 / universal2 Python build." >&2
fi

# 3. Check Tkinter availability (needed for the floating HUD)
if ! "$PYTHON_BIN" -c "import tkinter" 2>/dev/null; then
  echo "[WARNING] Tkinter is not available in $PYTHON_BIN." >&2
  echo "Vpad can still dictate, but the floating HUD will be disabled until Tkinter is installed." >&2
  echo "If using Homebrew Python: brew install python-tk@${PY_MM}" >&2
  echo "Or use the official Python.org macOS universal2 installer (includes Tcl/Tk)." >&2
else
  echo "[OK] Tkinter is available."
fi

# 4. Create project-local .venv
if [[ ! -x "$PROJECT_DIR/.venv/bin/python" ]]; then
  echo "Creating virtual environment in .venv..."
  "$PYTHON_BIN" -m venv "$PROJECT_DIR/.venv"
else
  echo "[OK] Reusing existing .venv virtual environment."
fi

VENV_PY="$PROJECT_DIR/.venv/bin/python"
VENV_VPAD="$PROJECT_DIR/.venv/bin/vpad"

# 5. Upgrade pip, setuptools, wheel and install Vpad
echo "Upgrading pip, setuptools, and wheel..."
"$VENV_PY" -m pip install --upgrade pip setuptools wheel

echo "Installing Vpad and dependencies (sounddevice bundles PortAudio automatically)..."
"$VENV_PY" -m pip install -e "$PROJECT_DIR"

# 6. Verify compilation, CLI, and imports
echo "Running syntax check (compileall)..."
"$VENV_PY" -m compileall -q "$PROJECT_DIR/apps"

echo "Verifying vpad CLI..."
"$VENV_VPAD" --help >/dev/null

echo "Verifying core imports..."
"$VENV_PY" -c "import sounddevice, numpy, pynput, pyperclip, faster_whisper; print('[OK] Core modules imported successfully.')"

# 7. Create .env from .env.example if absent (never overwrite)
if [[ ! -f "$PROJECT_DIR/.env" && -f "$PROJECT_DIR/.env.example" ]]; then
  cp "$PROJECT_DIR/.env.example" "$PROJECT_DIR/.env"
  echo "[OK] Created .env from .env.example (existing user settings never overwritten)."
elif [[ -f "$PROJECT_DIR/.env" ]]; then
  echo "[OK] Existing .env preserved."
fi

chmod +x "$PROJECT_DIR/run_vpad.sh" "$PROJECT_DIR/uninstall_macos.sh" 2>/dev/null || true

# 8. Optional LaunchAgent for login startup
echo ""
read -r -p "Enable Vpad automatic startup on macOS login (LaunchAgent)? [y/N]: " ADD_LAUNCH
if [[ "${ADD_LAUNCH:-n}" =~ ^[Yy]$ ]]; then
  LAUNCH_DIR="$HOME/Library/LaunchAgents"
  PLIST_PATH="$LAUNCH_DIR/com.vpad.agent.plist"
  LOG_DIR="$HOME/Library/Logs/vpad"
  mkdir -p "$LAUNCH_DIR" "$LOG_DIR"

  cat > "$PLIST_PATH" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.vpad.agent</string>
  <key>ProgramArguments</key>
  <array>
    <string>$VENV_PY</string>
    <string>-m</string>
    <string>apps.desktop.main</string>
  </array>
  <key>WorkingDirectory</key>
  <string>$PROJECT_DIR</string>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <false/>
  <key>StandardOutPath</key>
  <string>$LOG_DIR/vpad.out.log</string>
  <key>StandardErrorPath</key>
  <string>$LOG_DIR/vpad.err.log</string>
</dict>
</plist>
EOF

  launchctl unload "$PLIST_PATH" 2>/dev/null || true
  launchctl load "$PLIST_PATH"
  echo "[OK] LaunchAgent installed: $PLIST_PATH"
  echo "Note: macOS permissions (Microphone, Input Monitoring, Accessibility) must be granted"
  echo "for the Python binary in .venv when launched via LaunchAgent."
fi

echo ""
echo "========================================================"
echo "  Vpad macOS installation complete!"
echo "========================================================"
echo ""
echo "1. Grant macOS permissions in System Settings -> Privacy & Security:"
echo "   - Microphone        : enable your terminal app (Terminal / iTerm / VS Code)"
echo "   - Input Monitoring  : enable your terminal app (for global hotkey)"
echo "   - Accessibility     : enable your terminal app (for Cmd+V text insertion)"
echo "   (Restart Vpad after granting permissions.)"
echo ""
echo "2. Launch Vpad:"
echo "   ./run_vpad.sh"
echo ""
echo "Default macOS hotkey : Ctrl + Shift + Space (Esc cancels)"
echo "Prompt Mode hotkey   : F9 (converts rough speech to structured prompt)"
echo "Multi-language tip   : Set VPAD_MODEL=base (or small) in .env for 99+ languages"
echo "List microphones     : ./.venv/bin/vpad --list-devices"
echo ""
