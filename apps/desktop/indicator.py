"""
indicator.py — Sleek, floating non-focus-stealing desktop HUD pill for Vpad.

Shows visual status:
- 🔴 Recording (pulsing red dot)
- ⏳ Transcribing
- ✅ Transcribed (brief preview + auto-dismiss)
- ⚠️ Warning / Error (auto-dismiss)

Runs Tkinter on a background daemon thread, accepting thread-safe status updates.
"""
from __future__ import annotations

import queue
import threading
import time
import tkinter as tk
from typing import Literal

IndicatorState = Literal["idle", "recording", "transcribing", "success", "error"]


class IndicatorHUD:
    def __init__(self) -> None:
        self._cmd_queue: queue.Queue[tuple[str, str]] = queue.Queue()
        self._thread = threading.Thread(target=self._run_ui, daemon=True, name="vpad-hud")
        self._thread.start()

    def show_recording(self) -> None:
        self._cmd_queue.put(("state", "recording"))

    def show_live_partial(self, partial_text: str) -> None:
        """Display live transcribing text in real-time as user speaks."""
        self._cmd_queue.put(("partial", partial_text))

    def show_transcribing(self) -> None:
        self._cmd_queue.put(("state", "transcribing"))

    def show_success(self, text: str = "") -> None:
        self._cmd_queue.put(("success", text))

    def show_error(self, message: str = "") -> None:
        self._cmd_queue.put(("error", message))

    def hide(self) -> None:
        self._cmd_queue.put(("state", "idle"))

    def _run_ui(self) -> None:
        try:
            self._root = tk.Tk()
        except Exception as exc:
            print(f"[indicator] GUI display not available: {exc}", flush=True)
            return

        self._root.title("Vpad Dictation Indicator")
        self._root.overrideredirect(True)       # Frameless, no window manager chrome
        self._root.attributes("-topmost", True) # Always on top
        self._root.config(bg="#0f172a")

        # Container frame with border
        self._frame = tk.Frame(
            self._root,
            bg="#0f172a",
            highlightthickness=2,
            highlightbackground="#ef4444",
            padx=16,
            pady=8,
        )
        self._frame.pack(fill="both", expand=True)

        self._dot_label = tk.Label(
            self._frame,
            text="●",
            font=("DejaVu Sans", 14, "bold"),
            fg="#ef4444",
            bg="#0f172a",
        )
        self._dot_label.pack(side="left", padx=(0, 8))

        self._text_label = tk.Label(
            self._frame,
            text="Recording...",
            font=("DejaVu Sans", 10, "bold"),
            fg="#f8fafc",
            bg="#0f172a",
        )
        self._text_label.pack(side="left")

        # Initially hidden
        self._root.withdraw()
        self._is_visible = False
        self._pulse_count = 0
        self._auto_hide_timer: str | None = None

        # Center horizontally, near the bottom of screen (above dock/taskbar)
        self._root.update_idletasks()
        screen_w = self._root.winfo_screenwidth()
        screen_h = self._root.winfo_screenheight()
        width = 300
        height = 48
        x = (screen_w - width) // 2
        y = screen_h - 120
        self._root.geometry(f"{width}x{height}+{x}+{y}")

        # Start poll loop
        self._root.after(50, self._poll_queue)
        self._root.after(400, self._pulse_animation)
        self._root.mainloop()

    def _poll_queue(self) -> None:
        while not self._cmd_queue.empty():
            action, val = self._cmd_queue.get_nowait()
            if self._auto_hide_timer:
                self._root.after_cancel(self._auto_hide_timer)
                self._auto_hide_timer = None

            if action == "state":
                if val == "recording":
                    self._frame.config(highlightbackground="#ef4444")
                    self._dot_label.config(text="●", fg="#ef4444")
                    self._text_label.config(text="Recording… (Ctrl+Space to finish)", fg="#f8fafc")
                    self._show_window()
                elif val == "transcribing":
                    self._frame.config(highlightbackground="#6366f1")
                    self._dot_label.config(text="⏳", fg="#a5b4fc")
                    self._text_label.config(text="Finalizing…", fg="#e0e7ff")
                    self._show_window()
                elif val == "idle":
                    self._hide_window()

            elif action == "partial":
                preview = val.strip()
                if len(preview) > 42:
                    preview = "…" + preview[-40:]
                display_str = f'"{preview}"' if preview else "Listening…"
                self._frame.config(highlightbackground="#f59e0b")
                self._dot_label.config(text="🎙", fg="#f59e0b")
                self._text_label.config(text=display_str, fg="#fef3c7")
                self._show_window()

            elif action == "success":
                preview = val.strip()
                if len(preview) > 30:
                    preview = preview[:27] + "…"
                text = f'Done: "{preview}"' if preview else "Done!"
                self._frame.config(highlightbackground="#10b981")
                self._dot_label.config(text="✓", fg="#10b981")
                self._text_label.config(text=text, fg="#ecfdf5")
                self._show_window()
                self._auto_hide_timer = self._root.after(1400, self._hide_window)

            elif action == "error":
                msg = val or "No speech detected"
                self._frame.config(highlightbackground="#f59e0b")
                self._dot_label.config(text="⚠", fg="#f59e0b")
                self._text_label.config(text=msg, fg="#fef3c7")
                self._show_window()
                self._auto_hide_timer = self._root.after(1600, self._hide_window)

        self._root.after(50, self._poll_queue)

    def _show_window(self) -> None:
        self._root.update_idletasks()
        req_w = max(360, self._frame.winfo_reqwidth() + 24)
        req_h = max(48, self._frame.winfo_reqheight() + 6)
        screen_w = self._root.winfo_screenwidth()
        screen_h = self._root.winfo_screenheight()
        x = (screen_w - req_w) // 2
        y = screen_h - 120
        self._root.geometry(f"{req_w}x{req_h}+{x}+{y}")

        if not self._is_visible:
            self._root.deiconify()
            self._root.lift()
            self._root.attributes("-topmost", True)
            self._is_visible = True

    def _hide_window(self) -> None:
        if self._is_visible:
            self._root.withdraw()
            self._is_visible = False

    def _pulse_animation(self) -> None:
        """Subtle blinking dot during recording."""
        if self._is_visible and self._dot_label.cget("text") == "●":
            self._pulse_count += 1
            if self._pulse_count % 2 == 0:
                self._dot_label.config(fg="#ef4444")
            else:
                self._dot_label.config(fg="#7f1d1d")
        self._root.after(450, self._pulse_animation)
