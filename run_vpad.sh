#!/usr/bin/env bash
# ==============================================================================
# Vpad Launcher (macOS / Linux)
# Runs Vpad inside the project's .venv with the correct working directory.
# ==============================================================================

set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_PY="$PROJECT_DIR/.venv/bin/python"

if [[ ! -x "$VENV_PY" ]]; then
  echo "[ERROR] Virtual environment not found at: $VENV_PY" >&2
  echo "Run ./install_macos.sh first (or python3 -m venv .venv && .venv/bin/pip install -e .)." >&2
  exit 1
fi

cd "$PROJECT_DIR"
exec "$VENV_PY" -m apps.desktop.main "$@"
