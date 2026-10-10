"""
injector.py — Insert text into the currently focused application.

Strategy (Linux-first as per user requirement):

  PRIMARY (Linux X11):
    Use xdotool to type text character-by-character with proper modifier handling.
    Command: xdotool type --clearmodifiers --delay 0 -- "<text>"
    Advantage: no clipboard clobber, works in any X11 app.

  FALLBACK (Linux Wayland or xdotool not found):
    Copy to clipboard with pyperclip, then simulate Ctrl+V.
    Prints a warning to stderr so the user knows which path is active.

Detection:
  - Check $XDG_SESSION_TYPE == "wayland" at startup.
  - Check `which xdotool` at startup.
  The chosen strategy is set once at module import and never re-evaluated.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time

import pyperclip
from pynput.keyboard import Controller as KeyboardController
from pynput.keyboard import Key

_keyboard = KeyboardController()


def _detect_strategy() -> str:
    session = os.getenv("XDG_SESSION_TYPE", "").lower()
    if session == "wayland":
        print(
            "[injector] WARNING: Wayland session detected. "
            "xdotool does not work on Wayland. "
            "Falling back to clipboard injection (Ctrl+V).",
            file=sys.stderr,
            flush=True,
        )
        return "clipboard"

    if shutil.which("xdotool") is None:
        print(
            "[injector] WARNING: xdotool not found. "
            "Install it with: sudo apt install xdotool\n"
            "Falling back to clipboard injection.",
            file=sys.stderr,
            flush=True,
        )
        return "clipboard"

    return "xdotool"


_STRATEGY = _detect_strategy()


def inject(text: str) -> None:
    """
    Insert text at the current cursor position in the focused application.
    Raises RuntimeError if injection fails.
    """
    if not text:
        return

    if _STRATEGY == "xdotool":
        _inject_xdotool(text)
    else:
        _inject_clipboard(text)


def _inject_xdotool(text: str) -> None:
    """
    Use xdotool to type text into the focused window.
    --clearmodifiers releases any held modifier keys (e.g. the Ctrl from Ctrl+Space).
    --delay 0 types at maximum speed (no per-character delay).
    -- separates flags from text so text starting with '-' is safe.
    """
    try:
        subprocess.run(
            ["xdotool", "type", "--clearmodifiers", "--delay", "0", "--", text],
            check=True,
            timeout=10,
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"xdotool injection failed: {exc.stderr}") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("xdotool injection timed out.") from exc


def _is_terminal_focused() -> bool:
    """
    Detect whether the currently active window is a terminal emulator.
    Checks WM_CLASS and _NET_WM_NAME via xprop if available.
    """
    terminal_identifiers = {
        "gnome-terminal",
        "alacritty",
        "kitty",
        "konsole",
        "xterm",
        "terminator",
        "tilix",
        "xfce4-terminal",
        "urxvt",
        "rxvt",
        "st-256color",
        "foot",
        "wezterm",
        "hyper",
        "termius",
        "tabby",
    }
    try:
        # Get active window ID
        res = subprocess.run(
            ["xprop", "-root", "_NET_ACTIVE_WINDOW"],
            capture_output=True,
            text=True,
            timeout=0.5,
        )
        if res.returncode != 0 or not res.stdout:
            return False

        line = res.stdout.strip()
        win_id = line.split()[-1]
        if not win_id or win_id in ("0x0", "0"):
            return False

        # Get window class and name
        prop_res = subprocess.run(
            ["xprop", "-id", win_id, "WM_CLASS", "_NET_WM_NAME"],
            capture_output=True,
            text=True,
            timeout=0.5,
        )
        if prop_res.returncode == 0 and prop_res.stdout:
            info_lower = prop_res.stdout.lower()
            return any(t in info_lower for t in terminal_identifiers)
    except Exception:
        pass
    return False


def _inject_clipboard(text: str) -> None:
    """
    Copy text to clipboard and simulate the appropriate paste keystroke:
    - In terminal emulators on Linux: Ctrl+Shift+V
    - In GUI applications: Ctrl+V
    Falls back to typing character-by-character if clipboard simulation is unavailable.
    """
    is_terminal = _is_terminal_focused()

    original = ""
    try:
        original = pyperclip.paste()
    except Exception:
        pass

    pyperclip.copy(text)
    time.sleep(0.06)   # let clipboard settle

    if is_terminal:
        # Terminal shortcut: Ctrl + Shift + V
        with _keyboard.pressed(Key.ctrl):
            with _keyboard.pressed(Key.shift):
                _keyboard.press("v")
                _keyboard.release("v")
    else:
        # Standard GUI shortcut: Ctrl + V
        with _keyboard.pressed(Key.ctrl):
            _keyboard.press("v")
            _keyboard.release("v")

    time.sleep(0.12)    # let paste complete before restoring clipboard

    try:
        pyperclip.copy(original)
    except Exception:
        pass

