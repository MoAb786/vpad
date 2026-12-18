"""
hotkey.py — Non-blocking global hotkey listener supporting toggle, hold (PTT),
hybrid (tap=toggle, hold=push-to-talk), and Esc-to-cancel.
"""
from __future__ import annotations

import os
import sys
import threading
import time
from collections.abc import Callable

from typing import Any

from apps.desktop.config import config

_MODIFIER_ALIASES = {
    "ctrl": "ctrl",
    "control": "ctrl",
    "ctrl_l": "ctrl",
    "ctrl_r": "ctrl",
    "alt": "alt",
    "alt_l": "alt",
    "alt_r": "alt",
    "alt_gr": "alt",
    "option": "alt",
    "opt": "alt",
    "shift": "shift",
    "shift_l": "shift",
    "shift_r": "shift",
    "cmd": "super",
    "command": "super",
    "super": "super",
    "win": "super",
    "cmd_l": "super",
    "cmd_r": "super",
}


def parse_hotkey(hotkey_str: str) -> set[str]:
    tokens = [t.strip().strip("<>").lower() for t in hotkey_str.split("+") if t.strip()]
    return {_MODIFIER_ALIASES.get(t, t) for t in tokens}


def _normalize_pynput_key(key: Any) -> str | None:
    # Check Key enum-like object (.name) vs KeyCode (.char / .vk) without requiring X11 import
    name = getattr(key, "name", None)
    if isinstance(name, str) and name:
        norm = name.lower()
        return _MODIFIER_ALIASES.get(norm, norm)

    char = getattr(key, "char", None)
    if isinstance(char, str) and char:
        # Handle Ctrl+<letter> control codes (\x01..\x1a)
        code = ord(char)
        if 1 <= code <= 26:
            return chr(code + 96)
        return char.lower()

    vk = getattr(key, "vk", None)
    if isinstance(vk, int) and 65 <= vk <= 90:
        return chr(vk).lower()
    return None


class HotkeyStateMachine:
    """
    Pure state machine for toggle / hold / hybrid hotkey modes + Esc cancel.
    """

    def __init__(
        self,
        combo: set[str],
        mode: str = "hybrid",
        hold_threshold_ms: int = 320,
    ) -> None:
        self.combo = set(combo)
        self.mode = mode if mode in {"toggle", "hold", "hybrid"} else "hybrid"
        self.hold_threshold_s = max(0.1, hold_threshold_ms / 1000.0)
        self.pressed: set[str] = set()
        self.combo_active = False
        self.recording = False
        self._press_time = 0.0
        self._latched_toggle = False

    def sync_recording_state(self, is_recording: bool) -> None:
        self.recording = is_recording
        if not is_recording:
            self._latched_toggle = False

    def on_key_press(self, token: str | None, now: float | None = None) -> str | None:
        """Process key press token; returns event ('start'|'stop'|'cancel') or None."""
        if not token:
            return None
        ts = time.monotonic() if now is None else now
        self.pressed.add(token)

        if token == "esc" and self.recording:
            self.recording = False
            self._latched_toggle = False
            self.combo_active = False
            return "cancel"

        if self.combo.issubset(self.pressed) and not self.combo_active:
            self.combo_active = True
            self._press_time = ts

            if self.mode == "toggle":
                self.recording = not self.recording
                return "start" if self.recording else "stop"

            if self.mode == "hold":
                if not self.recording:
                    self.recording = True
                    return "start"
                return None

            # hybrid mode
            if not self.recording:
                self.recording = True
                self._latched_toggle = False
                return "start"
            else:
                self.recording = False
                self._latched_toggle = False
                return "stop"

        return None

    def on_key_release(self, token: str | None, now: float | None = None) -> str | None:
        """Process key release token; returns event ('stop') or None."""
        if not token:
            return None
        ts = time.monotonic() if now is None else now
        self.pressed.discard(token)

        was_combo_active = self.combo_active
        if token in self.combo:
            self.combo_active = False

        if not was_combo_active or not self.recording:
            return None

        if self.mode == "hold":
            self.recording = False
            return "stop"

        if self.mode == "hybrid" and not self._latched_toggle:
            held_for = ts - self._press_time
            if held_for >= self.hold_threshold_s:
                self.recording = False
                return "stop"
            # Short tap -> latch into hands-free toggle mode
            self._latched_toggle = True

        return None


class HotkeyController:
    def __init__(self) -> None:
        self._listener: Any = None
        self._callback: Callable[[str], None] | None = None
        self._combo = parse_hotkey(config.hotkey)
        self._sm = HotkeyStateMachine(
            combo=self._combo,
            mode=config.hotkey_mode,
            hold_threshold_ms=config.hold_threshold_ms,
        )
        self._prompt_combo = parse_hotkey(config.prompt_hotkey) if config.prompt_hotkey else set()
        self._prompt_sm = (
            HotkeyStateMachine(
                combo=self._prompt_combo,
                mode=config.hotkey_mode,
                hold_threshold_ms=config.hold_threshold_ms,
            )
            if self._prompt_combo and self._prompt_combo != self._combo
            else None
        )
        self._lock = threading.Lock()

        if os.getenv("XDG_SESSION_TYPE", "").lower() == "wayland":
            print(
                "[hotkey] WARNING: Wayland detected. "
                "pynput global hotkeys may require XWayland or compositor bindings.",
                file=sys.stderr,
                flush=True,
            )

    def start(self, callback: Callable[[str], None]) -> None:
        """
        Register the hotkey listener (non-blocking).
        `callback(event)` receives 'start', 'stop', or 'cancel'.
        """
        from pynput import keyboard

        self._callback = callback
        self._listener = keyboard.Listener(
            on_press=self._on_press,
            on_release=self._on_release,
        )
        self._listener.start()

        if sys.platform == "darwin":
            is_trusted = getattr(self._listener, "IS_TRUSTED", True)
            if is_trusted is False:
                print(
                    "[hotkey] WARNING: macOS Input Monitoring / Accessibility permission not granted.\n"
                    "  Open System Settings -> Privacy & Security -> Input Monitoring & Accessibility,\n"
                    "  enable the app running Vpad (Terminal, iTerm, VS Code, or Python), then restart Vpad.",
                    file=sys.stderr,
                    flush=True,
                )

        prompt_hint = f" | Prompt mode: '{config.prompt_hotkey}'" if self._prompt_sm else ""
        print(
            f"[hotkey] Listening for '{config.hotkey}' (mode={config.hotkey_mode}){prompt_hint}. "
            "Tap to toggle or hold for push-to-talk; Esc cancels.",
            flush=True,
        )

    def sync_recording_state(self, is_recording: bool) -> None:
        with self._lock:
            self._sm.sync_recording_state(is_recording)
            if self._prompt_sm:
                self._prompt_sm.sync_recording_state(is_recording)

    def wait_for_modifiers_released(self, timeout: float = 0.35) -> None:
        """Wait briefly until Ctrl/Alt/Shift/Super are released before pasting."""
        deadline = time.monotonic() + timeout
        mods = {"ctrl", "alt", "shift", "super"}
        while time.monotonic() < deadline:
            with self._lock:
                if not (self._sm.pressed & mods):
                    return
            time.sleep(0.02)

    def _on_press(self, key: Any) -> None:
        token = _normalize_pynput_key(key)
        event: str | None = None
        prompt_event: str | None = None
        with self._lock:
            if self._prompt_sm is not None:
                would_match_prompt = (
                    token is not None
                    and self._prompt_sm.combo.issubset(self._prompt_sm.pressed | {token})
                )
                if would_match_prompt:
                    prompt_event = self._prompt_sm.on_key_press(token)
                    if token:
                        self._sm.pressed.add(token)
                else:
                    event = self._sm.on_key_press(token)
                    if token:
                        self._prompt_sm.pressed.add(token)
            else:
                event = self._sm.on_key_press(token)
        if prompt_event and self._callback:
            mapped = "cancel" if prompt_event == "cancel" else f"{prompt_event}_prompt"
            self._callback(mapped)
        elif event and self._callback:
            self._callback(event)

    def _on_release(self, key: Any) -> None:
        token = _normalize_pynput_key(key)
        event: str | None = None
        prompt_event: str | None = None
        with self._lock:
            if self._prompt_sm is not None:
                if self._prompt_sm.recording or self._prompt_sm.combo_active:
                    prompt_event = self._prompt_sm.on_key_release(token)
                    if token:
                        self._sm.pressed.discard(token)
                else:
                    event = self._sm.on_key_release(token)
                    if token:
                        self._prompt_sm.pressed.discard(token)
            else:
                event = self._sm.on_key_release(token)
        if prompt_event and self._callback:
            self._callback(f"{prompt_event}_prompt")
        elif event and self._callback:
            self._callback(event)

    def stop(self) -> None:
        if self._listener:
            self._listener.stop()
            self._listener = None
