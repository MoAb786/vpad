#!/usr/bin/env bash
# ==============================================================================
# Vpad Automatic Desktop Setup & Service Installer
# Installs systemd user service, autostart, and application launcher.
# ==============================================================================

set -e

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVICE_DIR="$HOME/.config/systemd/user"
AUTOSTART_DIR="$HOME/.config/autostart"
APPS_DIR="$HOME/.local/share/applications"

echo "🎙️  Installing Vpad Desktop Agent..."

# 1. Ensure target directories exist
mkdir -p "$SERVICE_DIR"
mkdir -p "$AUTOSTART_DIR"
mkdir -p "$APPS_DIR"

# 2. Determine active display
CURRENT_DISPLAY="${DISPLAY:-:1}"

# 3. Generate resolved service file with absolute project directory
cat <<EOF > "$SERVICE_DIR/vpad.service"
[Unit]
Description=Vpad Local-First Voice Dictation & HUD Agent
PartOf=graphical-session.target
After=graphical-session.target

[Service]
Type=simple
WorkingDirectory=$PROJECT_DIR
Environment="DISPLAY=$CURRENT_DISPLAY"
Environment="PYTHONUNBUFFERED=1"
ExecStart=/usr/bin/python3 -m apps.desktop.main
Restart=on-failure
RestartSec=3

[Install]
WantedBy=default.target
EOF

# 4. Generate resolved desktop launcher & autostart entry
cat <<EOF > "$APPS_DIR/vpad.desktop"
[Desktop Entry]
Type=Application
Name=Vpad Voice Dictation
GenericName=Voice Dictation Agent
Comment=Local-first voice dictation agent that types anywhere with Ctrl+Space
Exec=/usr/bin/python3 -m apps.desktop.main
Path=$PROJECT_DIR
Icon=audio-input-microphone
Terminal=false
Categories=Utility;Audio;Office;
StartupNotify=false
X-GNOME-Autostart-enabled=true
EOF

# Remove legacy XDG autostart duplicate if present (systemd manages background startup)
rm -f "$AUTOSTART_DIR/vpad.desktop"

# 5. Reload, enable, and restart systemd user service
systemctl --user daemon-reload
systemctl --user enable vpad.service
systemctl --user restart vpad.service

echo "✅ Vpad installed and started successfully!"
echo "✨ Status: Running in the background."
echo "💡 Press 'Ctrl + Space' anywhere on your desktop to dictate!"
