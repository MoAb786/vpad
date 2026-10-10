"""
hotkey.py — Register a global hotkey using pynput.

The hotkey string comes from config (default: "ctrl+space").
Pressing the hotkey calls the registered callback. The callback is
called from the pynput listener thread, so keep it short — just toggle
a flag and signal the main thread.

NOTE: On Linux Wayland, pynput global hotkeys may not work without a
      compositor plugin. The agent will start but the hotkey will be silent.
      Detected via $XDG_SESSION_TYPE at startup.
"""
from __future__ import annotations

import os
import sys
from collections.abc import Callable

from pynput import keyboard

from apps.desktop.config import config


class HotkeyController:
    def __init__(self) -> None:
        self._listener: keyboard.GlobalHotKeys | None = None
        self._callback: Callable[[], None] | None = None

        if os.getenv("XDG_SESSION_TYPE", "").lower() == "wayland":
            print(
                "[hotkey] WARNING: Wayland detected. "
                "pynput global hotkeys may not function. "
                "Consider switching to an X11 session for full hotkey support.",
                file=sys.stderr,
                flush=True,
            )

    def start(self, callback: Callable[[], None]) -> None:
        """Register the hotkey and start the listener thread (non-blocking)."""
        self._callback = callback
        # pynput GlobalHotKeys format: "<ctrl>+<space>"
        hotkey_str = f"<{config.hotkey.replace('+', '>+<')}>"
        self._listener = keyboard.GlobalHotKeys({hotkey_str: self._on_activate})
        self._listener.start()
        print(
            f"[hotkey] Listening for '{config.hotkey}'. "
            "Press it to toggle recording. Ctrl+C to quit.",
            flush=True,
        )

    def _on_activate(self) -> None:
        if self._callback:
            self._callback()

    def stop(self) -> None:
        if self._listener:
            self._listener.stop()
            self._listener = None
