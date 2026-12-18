#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DIST_DIR="$ROOT/dist/vpad"
VERSION="${1:-0.1.0}"
ARCH="$(dpkg --print-architecture 2>/dev/null || echo amd64)"
STAGE="$ROOT/dist/deb_stage"

if [[ ! -d "$DIST_DIR" ]]; then
  echo "[ERROR] Missing $DIST_DIR. Run: pyinstaller --noconfirm packaging/vpad.spec" >&2
  exit 1
fi

rm -rf "$STAGE"
mkdir -p "$STAGE/DEBIAN" "$STAGE/opt/vpad" "$STAGE/usr/local/bin" "$STAGE/usr/share/applications" \
  "$STAGE/usr/share/icons/hicolor/512x512/apps" \
  "$STAGE/usr/share/icons/hicolor/256x256/apps" \
  "$STAGE/usr/share/icons/hicolor/scalable/apps"
chmod 755 "$STAGE/DEBIAN"

cp -a "$DIST_DIR/." "$STAGE/opt/vpad/"
cp "$ROOT/packaging/assets/vpad-512.png" "$STAGE/usr/share/icons/hicolor/512x512/apps/vpad.png"
cp "$ROOT/packaging/assets/vpad-256.png" "$STAGE/usr/share/icons/hicolor/256x256/apps/vpad.png"
cp "$ROOT/packaging/assets/vpad.svg" "$STAGE/usr/share/icons/hicolor/scalable/apps/vpad.svg"
chmod 644 \
  "$STAGE/usr/share/icons/hicolor/512x512/apps/vpad.png" \
  "$STAGE/usr/share/icons/hicolor/256x256/apps/vpad.png" \
  "$STAGE/usr/share/icons/hicolor/scalable/apps/vpad.svg"

cat <<'EOF' > "$STAGE/usr/local/bin/vpad"
#!/usr/bin/env bash
exec /opt/vpad/vpad "$@"
EOF
chmod 755 "$STAGE/usr/local/bin/vpad"

cat <<'EOF' > "$STAGE/usr/share/applications/vpad-desktop.desktop"
[Desktop Entry]
Type=Application
Name=Vpad
GenericName=Voice Dictation & Prompt Mode
Comment=Local Whisper dictation (Ctrl+Space) and Prompt Mode (F9)
Exec=/opt/vpad/vpad
Icon=vpad
Terminal=false
StartupWMClass=chrome-127.0.0.1__-Default
Categories=Utility;AudioVideo;
EOF

cat <<'EOF' > "$STAGE/usr/share/applications/vpad-settings.desktop"
[Desktop Entry]
Type=Application
Name=Vpad Settings
GenericName=Configure Vpad Model & Hotkeys
Comment=Configure Whisper model, language, hotkeys, and KV sync key
Exec=/opt/vpad/vpad --settings
Icon=preferences-system
Terminal=false
Categories=Settings;Utility;
EOF

cat <<'EOF' > "$STAGE/DEBIAN/postinst"
#!/usr/bin/env bash
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t /usr/share/icons/hicolor >/dev/null 2>&1 || true
fi
EOF
chmod 755 "$STAGE/DEBIAN/postinst"

cat <<EOF > "$STAGE/DEBIAN/control"
Package: vpad
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: ${ARCH}
Maintainer: Vpad Contributors <https://github.com/MoAb786/vpad>
Depends: libportaudio2, python3-tk
Description: Local-first Whisper voice dictation & Prompt Mode agent
 Offline speech-to-text dictation (Ctrl+Space) and Prompt Mode (F9)
 using faster-whisper with optional KV cloud sync.
EOF
chmod 644 "$STAGE/DEBIAN/control"

dpkg-deb --root-owner-group --build "$STAGE" "$ROOT/dist/vpad_${VERSION}_${ARCH}.deb"
tar -C "$ROOT/dist" -czf "$ROOT/dist/vpad-linux-${ARCH}.tar.gz" vpad

echo "[OK] Built:"
echo "  $ROOT/dist/vpad_${VERSION}_${ARCH}.deb"
echo "  $ROOT/dist/vpad-linux-${ARCH}.tar.gz"
