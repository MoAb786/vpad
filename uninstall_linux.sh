#!/usr/bin/env bash
# ==============================================================================
# Vpad Linux Uninstaller
# Removes on-demand launcher, desktop entry, GNOME keybinding, and .venv.
# Preserves your .env, SQLite database, and dictionary unless deleted manually.
# ==============================================================================

set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "Uninstalling Vpad desktop components on Linux..."

# Stop any running Vpad instance
pkill -f "apps\.desktop\.main" 2>/dev/null || true

# Remove on-demand launcher & desktop entries
rm -f "$HOME/.local/bin/vpad-toggle"
rm -f "$HOME/.local/share/applications/vpad.desktop"
rm -f "$HOME/.config/autostart/vpad.desktop"

# Disable legacy systemd user service if present
if command -v systemctl >/dev/null 2>&1; then
  systemctl --user stop vpad.service 2>/dev/null || true
  systemctl --user disable vpad.service 2>/dev/null || true
fi

# Remove GNOME custom keybinding if set
if command -v gsettings >/dev/null 2>&1; then
  KEY_PATH="/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/vpad/"
  SCHEMA="org.gnome.settings-daemon.plugins.media-keys"
  EXISTING="$(gsettings get "$SCHEMA" custom-keybindings 2>/dev/null || echo '[]')"
  if [[ "$EXISTING" == *"$KEY_PATH"* ]]; then
    UPDATED="$(python3 -c "
import ast, sys
items = ast.literal_eval(sys.argv[1].replace('@as ', ''))
items = [i for i in items if i != sys.argv[2]]
print(items)
" "$EXISTING" "$KEY_PATH" 2>/dev/null || echo '[]')"
    gsettings set "$SCHEMA" custom-keybindings "$UPDATED" 2>/dev/null || true
  fi
fi

# Remove virtual environment
if [[ -d "$PROJECT_DIR/.venv" ]]; then
  rm -rf "$PROJECT_DIR/.venv"
  echo "[OK] Removed $PROJECT_DIR/.venv"
fi

echo "[OK] Vpad desktop agent uninstalled."
echo "Note: User data (~/.local/share/vpad) and .env were preserved."
