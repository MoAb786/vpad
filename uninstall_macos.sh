#!/usr/bin/env bash
# ==============================================================================
# Vpad macOS Uninstaller
# Unloads and removes the per-user LaunchAgent and optionally removes .venv.
# Preserves .env and ~/Library/Application Support/vpad by default.
# ==============================================================================

set -euo pipefail

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "[ERROR] This script is for macOS only." >&2
  exit 1
fi

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLIST_PATH="$HOME/Library/LaunchAgents/com.vpad.agent.plist"

if [[ -f "$PLIST_PATH" ]]; then
  launchctl unload "$PLIST_PATH" 2>/dev/null || true
  rm -f "$PLIST_PATH"
  echo "[OK] Removed LaunchAgent: $PLIST_PATH"
else
  echo "[INFO] No LaunchAgent found at $PLIST_PATH"
fi

if [[ -d "$PROJECT_DIR/.venv" ]]; then
  read -r -p "Remove virtual environment (.venv)? [y/N]: " REMOVE_VENV
  if [[ "${REMOVE_VENV:-n}" =~ ^[Yy]$ ]]; then
    rm -rf "$PROJECT_DIR/.venv"
    echo "[OK] Removed .venv"
  else
    echo "[INFO] Kept .venv"
  fi
fi

echo ""
echo "[DONE] Vpad LaunchAgent disabled. Your .env and local database were preserved."
echo "To remove local data manually: rm -rf \"$HOME/Library/Application Support/vpad\""
