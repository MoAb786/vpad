#!/usr/bin/env bash
# ==============================================================================
# Vpad On-Demand Desktop Setup
# Installs an on-demand toggle launcher and binds Ctrl+Space natively in GNOME
# so Vpad works on Wayland & X11 across reboots with zero background CPU/RAM load.
# ==============================================================================

set -e

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="$HOME/.local/share/applications"
AUTOSTART_DIR="$HOME/.config/autostart"
TOGGLE_CMD="$BIN_DIR/vpad-toggle"

echo "🎙️  Installing Vpad On-Demand Desktop Agent..."

mkdir -p "$BIN_DIR"
mkdir -p "$APPS_DIR"

# 1. Disable always-on background systemd service & legacy autostart so nothing
#    runs in the background when idle.
if command -v systemctl >/dev/null 2>&1; then
  systemctl --user stop vpad.service 2>/dev/null || true
  systemctl --user disable vpad.service 2>/dev/null || true
fi
rm -f "$AUTOSTART_DIR/vpad.desktop"

# 2. Create on-demand toggle wrapper script (logs to ~/.local/share/vpad/vpad.log)
PY_EXEC="$PROJECT_DIR/.venv/bin/python"
if [[ ! -x "$PY_EXEC" ]]; then
  PY_EXEC="$(command -v python3)"
fi
cat <<EOF > "$TOGGLE_CMD"
#!/usr/bin/env bash
mkdir -p "\$HOME/.local/share/vpad"
cd "$PROJECT_DIR"
exec "$PY_EXEC" -m apps.desktop.main --toggle "\$@" >> "\$HOME/.local/share/vpad/vpad.log" 2>&1
EOF
chmod +x "$TOGGLE_CMD"

# 3. Create desktop launcher (no autostart)
cat <<EOF > "$APPS_DIR/vpad.desktop"
[Desktop Entry]
Type=Application
Name=Vpad Voice Dictation
GenericName=Voice Dictation Agent
Comment=On-demand voice dictation (press Ctrl+Space to start/stop)
Exec=$TOGGLE_CMD
Path=$PROJECT_DIR
Icon=audio-input-microphone
Terminal=false
Categories=Utility;Audio;Office;
StartupNotify=false
X-GNOME-Autostart-enabled=false
EOF

# 4. Bind Ctrl+Space natively in GNOME (persists across reboots, works on Wayland)
if command -v gsettings >/dev/null 2>&1; then
  KEY_PATH="/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/vpad/"
  SCHEMA="org.gnome.settings-daemon.plugins.media-keys"
  KEY_SCHEMA="org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:$KEY_PATH"

  EXISTING="$(gsettings get "$SCHEMA" custom-keybindings)"
  if [[ "$EXISTING" != *"$KEY_PATH"* ]]; then
    if [[ "$EXISTING" == "@as []" || "$EXISTING" == "[]" ]]; then
      gsettings set "$SCHEMA" custom-keybindings "['$KEY_PATH']"
    else
      UPDATED="${EXISTING%]}, '$KEY_PATH']"
      gsettings set "$SCHEMA" custom-keybindings "$UPDATED"
    fi
  fi

  gsettings set "$KEY_SCHEMA" name "Vpad Voice Dictation"
  gsettings set "$KEY_SCHEMA" command "$TOGGLE_CMD"
  gsettings set "$KEY_SCHEMA" binding "<Control>space"

  PROMPT_KEY_PATH="/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/vpad-prompt/"
  PROMPT_KEY_SCHEMA="org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:$PROMPT_KEY_PATH"
  EXISTING="$(gsettings get "$SCHEMA" custom-keybindings)"
  if [[ "$EXISTING" != *"$PROMPT_KEY_PATH"* ]]; then
    UPDATED="${EXISTING%]}, '$PROMPT_KEY_PATH']"
    gsettings set "$SCHEMA" custom-keybindings "$UPDATED"
  fi
  gsettings set "$PROMPT_KEY_SCHEMA" name "Vpad Prompt Mode"
  gsettings set "$PROMPT_KEY_SCHEMA" command "$TOGGLE_CMD --prompt"
  gsettings set "$PROMPT_KEY_SCHEMA" binding "<Control><Shift>space"
fi

echo "✅ Vpad on-demand setup complete!"
echo "✨ Zero background load when idle; persists permanently across reboots."
echo "💡 Press 'Ctrl + Space' anywhere to start recording, and press 'Ctrl + Space' again to transcribe & paste!"
