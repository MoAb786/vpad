# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec for Vpad standalone desktop binaries (Windows, Linux, macOS).
Build with: pyinstaller --noconfirm packaging/vpad.spec
"""
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

block_cipher = None
ROOT = Path(SPECPATH).resolve().parent

datas = []
WEB_DIST = ROOT / "apps" / "web" / "dist"
if WEB_DIST.is_dir():
    datas.append((str(WEB_DIST), "apps/web/dist"))

binaries = []
hiddenimports = [
    "apps.desktop.settings_ui",
    "apps.desktop.local_server",
    "apps.desktop.app_window",
    "tkinter",
    "tkinter.ttk",
]

pkgs = ["faster_whisper", "ctranslate2", "av", "onnxruntime", "sounddevice", "pynput", "supabase"]
if sys.platform.startswith("linux"):
    pkgs += ["Xlib", "evdev"]

for pkg in pkgs:
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    [str(ROOT / "apps" / "desktop" / "main.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["torch", "tensorflow", "matplotlib", "scipy", "pandas"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="vpad",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=(sys.platform != "win32" and sys.platform != "darwin"),
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "packaging" / "assets" / "vpad.ico") if sys.platform == "win32" else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="vpad",
)

if sys.platform == "darwin":
    icns_path = ROOT / "packaging" / "assets" / "vpad.icns"
    png_path = ROOT / "packaging" / "assets" / "vpad-512.png"
    mac_icon = str(icns_path) if icns_path.is_file() else (str(png_path) if png_path.is_file() else None)
    app = BUNDLE(
        coll,
        name="Vpad.app",
        icon=mac_icon,
        bundle_identifier="app.vpad.desktop",
        info_plist={
            "NSMicrophoneUsageDescription": "Vpad needs microphone access for local Whisper voice dictation.",
            "LSUIElement": False,
        },
    )
