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


def _inject_clipboard(text: str) -> None:
    """
    Copy text to clipboard and simulate Ctrl+V.
    Wait briefly before pasting to ensure the focused window is ready.
    """
    original = ""
    try:
        original = pyperclip.paste()
    except Exception:
        pass

    pyperclip.copy(text)
    time.sleep(0.05)   # 50 ms — let clipboard settle

    with _keyboard.pressed(Key.ctrl):
        _keyboard.press("v")
        _keyboard.release("v")

    time.sleep(0.1)    # 100 ms — let paste complete before restoring clipboard

    try:
        pyperclip.copy(original)
    except Exception:
        pass
