"""
app_window.py — Native loading splash screen & Vpad Desktop Workspace launcher.

Displays a lightweight Tkinter loading splash while the local SQLite HTTP server
and faster-whisper model initialize, then opens the bundled Vpad Web Workspace
in a native WebView (if `pywebview` + OS WebView are available), Chromium `--app=`
window mode, or the system browser.
"""
from __future__ import annotations

import shutil
import subprocess
import threading
import webbrowser
from pathlib import Path
from typing import Any


class LoadingSplash:
    """Thread-safe Tkinter splash screen shown during startup / model loading."""

    def __init__(self) -> None:
        self._thread: threading.Thread | None = None
        self._ready_event = threading.Event()
        self._root: Any = None
        self._status_var: Any = None
        self._progress: Any = None
        self._closed = False

    def start(self, initial_status: str = "Starting Vpad Desktop…") -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._run, args=(initial_status,), daemon=True, name="vpad-splash"
        )
        self._thread.start()
        self._ready_event.wait(timeout=2.0)

    def _run(self, initial_status: str) -> None:
        try:
            import tkinter as tk
            from tkinter import ttk

            root = tk.Tk()
            root.title("Vpad")
            root.overrideredirect(True)
            root.configure(bg="#1E1E1E")

            width, height = 420, 210
            sw = root.winfo_screenwidth()
            sh = root.winfo_screenheight()
            x = max(0, (sw - width) // 2)
            y = max(0, (sh - height) // 2)
            root.geometry(f"{width}x{height}+{x}+{y}")
            try:
                root.attributes("-topmost", True)
            except Exception:
                pass

            card = tk.Frame(root, bg="#FFFDF5", bd=0, highlightthickness=0)
            card.pack(fill="both", expand=True, padx=3, pady=3)

            header = tk.Frame(card, bg="#FFFDF5")
            header.pack(fill="x", padx=24, pady=(24, 8))

            badge = tk.Label(
                header,
                text="VPAD",
                bg="#FF5A36",
                fg="#FFFFFF",
                font=("TkDefaultFont", 11, "bold"),
                padx=10,
                pady=3,
            )
            badge.pack(side="left")

            subtitle = tk.Label(
                header,
                text="LOCAL-FIRST WORKSPACE",
                bg="#FFFDF5",
                fg="#555555",
                font=("TkDefaultFont", 9, "bold"),
            )
            subtitle.pack(side="left", padx=(10, 0))

            title = tk.Label(
                card,
                text="Preparing voice workspace…",
                bg="#FFFDF5",
                fg="#1E1E1E",
                font=("TkDefaultFont", 15, "bold"),
                anchor="w",
            )
            title.pack(fill="x", padx=24, pady=(6, 4))

            status_var = tk.StringVar(value=initial_status)
            status_lbl = tk.Label(
                card,
                textvariable=status_var,
                bg="#FFFDF5",
                fg="#4A4A4A",
                font=("TkDefaultFont", 10),
                anchor="w",
            )
            status_lbl.pack(fill="x", padx=24, pady=(0, 14))

            style = ttk.Style()
            try:
                style.theme_use("clam")
            except Exception:
                pass
            style.configure(
                "Vpad.Horizontal.TProgressbar",
                troughcolor="#EAE5D7",
                background="#FF5A36",
                bordercolor="#1E1E1E",
                lightcolor="#FF5A36",
                darkcolor="#FF5A36",
                thickness=12,
            )
            progress = ttk.Progressbar(
                card,
                style="Vpad.Horizontal.TProgressbar",
                mode="indeterminate",
                length=368,
            )
            progress.pack(padx=24, pady=(0, 18))
            progress.start(14)

            self._root = root
            self._status_var = status_var
            self._progress = progress
            self._ready_event.set()
            root.mainloop()
        except Exception:
            self._ready_event.set()

    def update(self, text: str) -> None:
        if self._closed or self._root is None or self._status_var is None:
            return
        try:
            self._root.after(0, lambda: self._status_var.set(text))
        except Exception:
            pass

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._root is not None:
            try:
                self._root.after(0, self._destroy)
            except Exception:
                pass

    def _destroy(self) -> None:
        try:
            if self._progress is not None:
                self._progress.stop()
            if self._root is not None:
                self._root.destroy()
        except Exception:
            pass
        finally:
            self._root = None


def open_workspace_window(url: str) -> None:
    """
    Open the Vpad workspace URL in the cleanest available desktop container:
    1. Chromium/Chrome/Edge/Brave `--app=` frameless window (non-blocking).
    2. System default browser (`webbrowser.open`).
    """
    import os
    import sys

    candidates: list[str] = []
    for binary in (
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "microsoft-edge",
        "msedge",
        "brave-browser",
    ):
        exe = shutil.which(binary)
        if exe:
            candidates.append(exe)

    if os.name == "nt":
        for root in (
            os.environ.get("ProgramFiles(x86)", ""),
            os.environ.get("ProgramFiles", ""),
            os.environ.get("LocalAppData", ""),
        ):
            if not root:
                continue
            for rel in (
                r"Microsoft\Edge\Application\msedge.exe",
                r"Google\Chrome\Application\chrome.exe",
                r"BraveSoftware\Brave-Browser\Application\brave.exe",
            ):
                p = Path(root) / rel
                if p.is_file():
                    candidates.append(str(p))
    elif sys.platform == "darwin":
        for mac_bin in (
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
        ):
            if Path(mac_bin).is_file():
                candidates.append(mac_bin)

    from apps.desktop.config import config

    profile_dir = config.db_path.parent / "app-profile"
    try:
        profile_dir.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass

    for exe in candidates:
        try:
            cmd = [
                exe,
                f"--app={url}",
                f"--user-data-dir={profile_dir}",
                "--class=vpad-desktop",
                "--name=vpad-desktop",
                "--new-window",
            ]
            env = os.environ.copy()
            if sys.platform.startswith("linux"):
                env["CHROME_DESKTOP"] = "vpad-desktop.desktop"
            kwargs: dict[str, Any] = {
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
                "env": env,
            }
            if os.name != "nt":
                kwargs["start_new_session"] = True
            subprocess.Popen(cmd, **kwargs)
            return
        except Exception:
            continue

    try:
        webbrowser.open(url, new=1, autoraise=True)
    except Exception:
        pass


def write_active_url(lock_dir: Path, url: str) -> None:
    try:
        lock_dir.mkdir(parents=True, exist_ok=True)
        (lock_dir / "vpad.url").write_text(url.strip(), encoding="utf-8")
    except Exception:
        pass


def read_active_url(lock_dir: Path) -> str | None:
    try:
        p = lock_dir / "vpad.url"
        if p.is_file():
            val = p.read_text(encoding="utf-8").strip()
            if val.startswith("http://127.0.0.1:"):
                return val
    except Exception:
        pass
    return None
