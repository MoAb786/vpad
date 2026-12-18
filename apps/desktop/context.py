"""
context.py — Detect active window / application context on Linux, Windows, and macOS.

Used by:
1. injector.py — Choose Ctrl+Shift+V (Linux terminals), Ctrl+V (GUI / Windows), or Cmd+V (macOS).
2. processor.py / transcriber.py — Adapt formatting, casing, and Whisper prompt hints
   to the target application (terminal, code editor, chat, email/docs, browser, general).
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

AppCategory = Literal["terminal", "code", "chat", "email", "notes", "browser", "general"]

_TERMINAL_IDS = {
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
    "ghostty",
    "warp",
    "yakuake",
    "guake",
    # Windows
    "windowsterminal",
    "cmd",
    "powershell",
    "pwsh",
    "mintty",
    "conemu",
    "cmder",
    # macOS
    "iterm2",
    "iterm",
    "com.apple.terminal",
    "com.googlecode.iterm2",
}

_CODE_IDS = {
    "code",
    "vscodium",
    "cursor",
    "antigravity",
    "windsurf",
    "zed",
    "jetbrains",
    "pycharm",
    "intellij",
    "webstorm",
    "clion",
    "goland",
    "sublime_text",
    "neovide",
    "gvim",
    "emacs",
    # Windows / macOS
    "devenv",
    "notepad++",
    "xcode",
    "com.apple.dt.xcode",
}

_CHAT_IDS = {
    "slack",
    "discord",
    "telegram",
    "whatsapp",
    "signal",
    "teams",
    "element",
    "mattermost",
    "zulip",
    "com.apple.mobilesms",
}

_EMAIL_IDS = {
    "thunderbird",
    "geary",
    "evolution",
    "mailspring",
    "outlook",
    "com.apple.mail",
    "spark",
    "airmail",
}

_NOTES_IDS = {
    "obsidian",
    "notion",
    "logseq",
    "joplin",
    "libreoffice",
    "soffice",
    "gedit",
    "kate",
    "mousepad",
    "xournal",
    # Windows / macOS
    "notepad",
    "onenote",
    "winword",
    "textedit",
    "com.apple.textedit",
    "com.apple.notes",
    "bear",
    "pages",
}

_BROWSER_IDS = {
    "google-chrome",
    "google chrome",
    "chromium",
    "firefox",
    "brave",
    "vivaldi",
    "opera",
    "microsoft-edge",
    "msedge",
    "zen",
    "chrome",
    "safari",
    "com.apple.safari",
    "arc",
    "company.thebrowser.browser",
}


@dataclass(frozen=True)
class AppContext:
    app_name: str = ""
    window_title: str = ""
    category: AppCategory = "general"

    @property
    def is_terminal(self) -> bool:
        return self.category == "terminal"

    @property
    def prompt_hint(self) -> str:
        if self.category == "code":
            return "Software engineering, code identifiers, APIs, terminal commands."
        if self.category == "terminal":
            return "Linux shell commands, file paths, CLI flags."
        if self.category == "email":
            return "Professional email correspondence."
        if self.category == "chat":
            return "Conversational team messaging."
        return ""


def classify_app(wm_class: str, title: str = "") -> AppCategory:
    combined = f"{wm_class} {title}".lower()
    class_lower = wm_class.lower()
    title_lower = title.lower()

    if any(t in class_lower for t in _TERMINAL_IDS):
        return "terminal"
    if any(c in class_lower for c in _CODE_IDS):
        return "code"
    if any(c in class_lower for c in _CHAT_IDS):
        return "chat"
    if any(e in class_lower for e in _EMAIL_IDS):
        return "email"
    if any(n in class_lower for n in _NOTES_IDS):
        return "notes"
    if any(b in class_lower for b in _BROWSER_IDS):
        # Refine web apps by window title
        if any(k in title_lower for k in ("gmail", "outlook", "proton mail", "fastmail")):
            return "email"
        if any(k in title_lower for k in ("slack", "discord", "telegram", "whatsapp", "teams")):
            return "chat"
        if any(k in title_lower for k in ("notion", "google docs", "vpad", "github", "gitlab")):
            return "notes" if "notion" in title_lower or "docs" in title_lower else "code"
        return "browser"

    if "terminal" in combined:
        return "terminal"
    return "general"


def _get_windows_context() -> AppContext:
    """Detect foreground window app name and title on Windows via Win32 ctypes."""
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return AppContext()

        length = user32.GetWindowTextLengthW(hwnd)
        title = ""
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value

        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        app_name = ""
        if pid.value:
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
            if handle:
                try:
                    exe_buf = ctypes.create_unicode_buffer(512)
                    size = wintypes.DWORD(len(exe_buf))
                    if kernel32.QueryFullProcessImageNameW(handle, 0, exe_buf, ctypes.byref(size)):
                        app_name = Path(exe_buf.value).stem
                finally:
                    kernel32.CloseHandle(handle)

        category = classify_app(app_name, title)
        return AppContext(app_name=app_name, window_title=title, category=category)
    except Exception:
        return AppContext()


def _get_macos_context() -> AppContext:
    """
    Detect frontmost application on macOS via built-in `lsappinfo`.
    Does not require Accessibility or Automation privacy prompts.
    """
    lsappinfo = shutil.which("lsappinfo") or "/usr/bin/lsappinfo"
    if not os.path.exists(lsappinfo):
        return AppContext()

    try:
        front = subprocess.run(
            [lsappinfo, "front"],
            capture_output=True,
            text=True,
            timeout=0.35,
        )
        if front.returncode != 0 or not front.stdout.strip():
            return AppContext()

        asn = front.stdout.strip()
        info = subprocess.run(
            [lsappinfo, "info", "-only", "name", "-only", "bundleID", asn],
            capture_output=True,
            text=True,
            timeout=0.35,
        )
        if info.returncode != 0 or not info.stdout:
            return AppContext()

        app_name = ""
        bundle_id = ""
        name_match = re.search(r'"LSDisplayName"="([^"]*)"', info.stdout)
        if name_match:
            app_name = name_match.group(1)
        bundle_match = re.search(r'"CFBundleIdentifier"="([^"]*)"', info.stdout)
        if bundle_match:
            bundle_id = bundle_match.group(1)

        identifier = f"{app_name} {bundle_id}".strip()
        category = classify_app(identifier, "")
        return AppContext(app_name=app_name or bundle_id, window_title="", category=category)
    except Exception:
        return AppContext()


def _get_linux_context() -> AppContext:
    """Inspect focused window on Linux X11 via xprop. Returns default on Wayland/headless."""
    if os.getenv("XDG_SESSION_TYPE", "").lower() == "wayland":
        return AppContext()
    if shutil.which("xprop") is None:
        return AppContext()

    try:
        res = subprocess.run(
            ["xprop", "-root", "_NET_ACTIVE_WINDOW"],
            capture_output=True,
            text=True,
            timeout=0.35,
        )
        if res.returncode != 0 or not res.stdout:
            return AppContext()

        win_id = res.stdout.strip().split()[-1]
        if not win_id or win_id in ("0x0", "0"):
            return AppContext()

        prop_res = subprocess.run(
            ["xprop", "-id", win_id, "WM_CLASS", "_NET_WM_NAME", "WM_NAME"],
            capture_output=True,
            text=True,
            timeout=0.35,
        )
        if prop_res.returncode != 0 or not prop_res.stdout:
            return AppContext()

        wm_class = ""
        title = ""
        for line in prop_res.stdout.splitlines():
            if line.startswith("WM_CLASS"):
                wm_class = line.split("=", 1)[-1].strip().strip('"')
            elif line.startswith("_NET_WM_NAME") or (not title and line.startswith("WM_NAME")):
                title = line.split("=", 1)[-1].strip().strip('"')

        category = classify_app(wm_class, title)
        return AppContext(app_name=wm_class, window_title=title, category=category)
    except Exception:
        return AppContext()


def get_active_context() -> AppContext:
    """
    Inspect the currently focused window (non-throwing, bounded timeout).
    Supports Linux (X11), Windows (Win32), and macOS (lsappinfo).
    """
    if os.name == "nt":
        return _get_windows_context()
    if sys.platform == "darwin":
        return _get_macos_context()
    return _get_linux_context()
