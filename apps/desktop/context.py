"""
context.py — Detect active window / application context on Linux (X11 / Wayland).

Used by:
1. injector.py — Choose Ctrl+Shift+V for terminals vs Ctrl+V for GUI apps.
2. processor.py / transcriber.py — Adapt formatting, casing, and Whisper prompt hints
   to the target application (terminal, code editor, chat, email/docs, browser, general).
"""
from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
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
}

_EMAIL_IDS = {
    "thunderbird",
    "geary",
    "evolution",
    "mailspring",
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
}

_BROWSER_IDS = {
    "google-chrome",
    "chromium",
    "firefox",
    "brave",
    "vivaldi",
    "opera",
    "microsoft-edge",
    "zen",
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


def get_active_context() -> AppContext:
    """
    Inspect the currently focused window (non-throwing, bounded timeout).
    Works on X11 via xprop. Returns default AppContext on Wayland or headless.
    """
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
