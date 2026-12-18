"""
injector.py — Fast, lossless text insertion into the currently focused application.

Upgrades over v1:
- Clipboard-first (`auto` default) on X11 & Wayland: writes text via xsel/xclip/wl-copy,
  pastes with Ctrl+Shift+V (terminals) or Ctrl+V (GUI), then restores prior clipboard.
  This is instant, supports full UTF-8/Unicode/newlines, and never drops characters
  like `xdotool type --delay 0` does in Electron/GTK/Chromium apps.
- Automatic fallback to `xdotool type --clearmodifiers --delay 4` (X11) or
  `ydotool` / `wtype` (Wayland) if clipboard tools are unavailable or `VPAD_INJECT_MODE=type`.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time

from typing import Any

import pyperclip

from apps.desktop.config import config
from apps.desktop.context import AppContext, get_active_context

_keyboard: Any = None


def _get_keyboard():
    global _keyboard
    if _keyboard is None:
        from pynput.keyboard import Controller as KeyboardController

        _keyboard = KeyboardController()
    return _keyboard


def _is_wayland() -> bool:
    return os.getenv("XDG_SESSION_TYPE", "").lower() == "wayland"


def _read_clipboard() -> tuple[str | None, bool]:
    """Read current clipboard text safely. Returns `(text, ok)`."""
    if sys.platform == "darwin":
        if shutil.which("pbpaste"):
            try:
                res = subprocess.run(
                    ["pbpaste"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=0.35,
                )
                if res.returncode == 0:
                    return res.stdout, True
            except Exception:
                pass
        try:
            return pyperclip.paste(), True
        except Exception:
            return None, False

    if os.name == "nt":
        try:
            return pyperclip.paste(), True
        except Exception:
            return None, False

    if _is_wayland() and shutil.which("wl-paste"):
        try:
            res = subprocess.run(
                ["wl-paste", "--no-newline"],
                capture_output=True,
                text=True,
                timeout=0.35,
            )
            if res.returncode == 0:
                return res.stdout, True
        except Exception:
            pass

    if shutil.which("xsel"):
        try:
            res = subprocess.run(
                ["xsel", "-b", "-o"],
                capture_output=True,
                text=True,
                timeout=0.35,
            )
            if res.returncode == 0:
                return res.stdout, True
        except Exception:
            pass

    if shutil.which("xclip"):
        try:
            res = subprocess.run(
                ["xclip", "-selection", "clipboard", "-o"],
                capture_output=True,
                text=True,
                timeout=0.35,
            )
            if res.returncode == 0:
                return res.stdout, True
        except Exception:
            pass

    try:
        return pyperclip.paste(), True
    except Exception:
        return None, False


def _write_clipboard(text: str) -> bool:
    """Write text to system clipboard without hanging."""
    if sys.platform == "darwin":
        if shutil.which("pbcopy"):
            try:
                subprocess.run(
                    ["pbcopy"],
                    input=text,
                    text=True,
                    encoding="utf-8",
                    check=True,
                    timeout=0.5,
                )
                return True
            except Exception:
                pass
        try:
            pyperclip.copy(text)
            return True
        except Exception:
            return False

    if os.name == "nt":
        try:
            pyperclip.copy(text)
            return True
        except Exception:
            return False

    if _is_wayland() and shutil.which("wl-copy"):
        try:
            subprocess.run(["wl-copy", "--", text], check=True, timeout=0.5)
            return True
        except Exception:
            pass

    if shutil.which("xsel"):
        try:
            subprocess.run(["xsel", "-b", "-i"], input=text, text=True, check=True, timeout=0.5)
            return True
        except Exception:
            pass

    if shutil.which("xclip"):
        try:
            # Note: xclip forks to serve selection; capture_output=False or timeout protects against hang
            proc = subprocess.Popen(
                ["xclip", "-selection", "clipboard", "-i"],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            assert proc.stdin is not None
            proc.stdin.write(text.encode("utf-8"))
            proc.stdin.close()
            proc.wait(timeout=0.5)
            if proc.returncode == 0:
                return True
        except Exception:
            pass

    try:
        pyperclip.copy(text)
        return True
    except Exception:
        return False


_last_paste_verified = True


def _trigger_paste(is_terminal: bool) -> bool:
    """
    Send the OS-native paste shortcut:
    - macOS: Cmd+V (works in both GUI apps and Terminal/iTerm2)
    - Windows: Ctrl+V
    - Linux: Ctrl+Shift+V (terminal) or Ctrl+V (GUI) via ydotool/xdotool/pynput
    """
    global _last_paste_verified
    if sys.platform == "darwin":
        try:
            from pynput.keyboard import Key

            kb = _get_keyboard()
            with kb.pressed(Key.cmd):
                kb.press("v")
                kb.release("v")
            _last_paste_verified = True
            return True
        except Exception:
            _last_paste_verified = False
            return False

    if os.name == "nt":
        try:
            from pynput.keyboard import Key

            kb = _get_keyboard()
            with kb.pressed(Key.ctrl):
                kb.press("v")
                kb.release("v")
            _last_paste_verified = True
            return True
        except Exception:
            _last_paste_verified = False
            return False

    if _is_wayland() and shutil.which("ydotool"):
        # ydotool key codes: 29=LCtrl, 42=LShift, 47=V
        try:
            if is_terminal:
                cmd = ["ydotool", "key", "29:1", "42:1", "47:1", "47:0", "42:0", "29:0"]
            else:
                cmd = ["ydotool", "key", "29:1", "47:1", "47:0", "29:0"]
            subprocess.run(cmd, check=True, timeout=2.0, capture_output=True)
            _last_paste_verified = True
            return True
        except Exception:
            pass

    if shutil.which("xdotool"):
        chord = "ctrl+shift+v" if is_terminal else "ctrl+v"
        try:
            subprocess.run(
                ["xdotool", "key", "--clearmodifiers", chord],
                check=True,
                timeout=2.0,
                capture_output=True,
            )
            _last_paste_verified = not _is_wayland()
            return True
        except Exception:
            pass

    try:
        from pynput.keyboard import Key

        kb = _get_keyboard()
        if is_terminal:
            with kb.pressed(Key.ctrl):
                with kb.pressed(Key.shift):
                    kb.press("v")
                    kb.release("v")
        else:
            with kb.pressed(Key.ctrl):
                kb.press("v")
                kb.release("v")
        _last_paste_verified = not _is_wayland()
        return True
    except Exception:
        _last_paste_verified = False
        return False


def _inject_clipboard(text: str, is_terminal: bool) -> bool:
    global _last_paste_verified
    original, had_original = _read_clipboard()
    if not _write_clipboard(text):
        return False

    _last_paste_verified = True
    time.sleep(0.05)  # allow X11/Wayland clipboard selection ownership to settle
    pasted = _trigger_paste(is_terminal)
    if not pasted:
        return False

    # On Wayland without ydotool/wtype, X11 paste only works in XWayland windows;
    # keep the text in the clipboard so native Wayland windows can still Ctrl+V.
    if _last_paste_verified and had_original and original is not None:
        time.sleep(0.16)  # allow target app to read clipboard before restoring
        _write_clipboard(original)
    return True


def _inject_type(text: str) -> None:
    if _is_wayland():
        if shutil.which("wtype"):
            subprocess.run(["wtype", "--", text], check=True, timeout=10, capture_output=True, text=True)
            return
        if shutil.which("ydotool"):
            subprocess.run(["ydotool", "type", "--", text], check=True, timeout=10, capture_output=True, text=True)
            return

    if shutil.which("xdotool"):
        # Use --delay 4 (not 0) so Electron/GTK/terminals don't drop characters
        subprocess.run(
            ["xdotool", "type", "--clearmodifiers", "--delay", "4", "--", text],
            check=True,
            timeout=10,
            capture_output=True,
            text=True,
        )
        return

    _get_keyboard().type(text)


def inject(text: str, context: AppContext | None = None) -> None:
    """
    Insert text at the current cursor position in the focused application.
    Raises RuntimeError if all injection strategies fail.
    """
    if not text:
        return

    ctx = context or get_active_context()
    mode = config.inject_mode

    if mode in ("auto", "clipboard"):
        if _inject_clipboard(text, is_terminal=ctx.is_terminal):
            return
        if mode == "clipboard":
            hint = (
                " Grant Accessibility permission in System Settings -> Privacy & Security -> Accessibility."
                if sys.platform == "darwin"
                else ""
            )
            raise RuntimeError(f"Clipboard injection failed.{hint}")

    try:
        _inject_type(text)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"Text injection failed: {exc.stderr}") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Text injection timed out.") from exc
    except Exception as exc:
        hint = (
            " (Check System Settings -> Privacy & Security -> Accessibility)"
            if sys.platform == "darwin"
            else ""
        )
        raise RuntimeError(f"Text injection failed: {exc}{hint}") from exc
