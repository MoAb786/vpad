"""
indicator.py — Editorial floating HUD capsule for Vpad.

Features:
- Non-focus-stealing topmost Tkinter capsule matching Vpad's editorial palette
  (#f6f2e9 warm canvas, #181d26 ink border, coral/yellow/mint/peach accents).
- Live animated 6-bar audio waveform driven by Recorder RMS level.
- Dynamic hotkey hint + active app context pill (TERMINAL / CODE / CHAT / PROSE).
- Smooth live partial transcription preview without flicker or color thrashing.
"""
from __future__ import annotations

import os
import queue
import sys
import threading
from collections.abc import Callable

try:
    import tkinter as tk
except ImportError:
    tk = None  # type: ignore[assignment]

from apps.desktop.config import config


def _ui_fonts() -> tuple[str, str]:
    if os.name == "nt":
        return "Segoe UI", "Consolas"
    if sys.platform == "darwin":
        return "Helvetica Neue", "Menlo"
    return "DejaVu Sans", "DejaVu Sans Mono"


def _format_hotkey_label(hotkey: str) -> str:
    return " + ".join(p.strip().capitalize() for p in hotkey.split("+") if p.strip())


class IndicatorHUD:
    def __init__(self, level_provider: Callable[[], float] | None = None) -> None:
        self._cmd_queue: queue.Queue[tuple[str, str, str]] = queue.Queue()
        self._level_provider = level_provider or (lambda: 0.0)
        self._hotkey_label = _format_hotkey_label(config.hotkey)
        self._thread = threading.Thread(target=self._run_ui, daemon=True, name="vpad-hud")
        self._thread.start()

    def show_recording(self, context_label: str = "") -> None:
        self._cmd_queue.put(("state", "recording", context_label))

    def show_live_partial(self, partial_text: str, context_label: str = "") -> None:
        self._cmd_queue.put(("partial", partial_text, context_label))

    def show_transcribing(self, context_label: str = "") -> None:
        self._cmd_queue.put(("state", "transcribing", context_label))

    def show_success(self, text: str = "", mode_label: str = "") -> None:
        self._cmd_queue.put(("success", text, mode_label))

    def show_error(self, message: str = "") -> None:
        self._cmd_queue.put(("error", message, ""))

    def show_ready(self, hotkey: str, prompt_hotkey: str = "") -> None:
        label = f"Vpad Ready · {hotkey}" + (f" | {prompt_hotkey}" if prompt_hotkey else "")
        self._cmd_queue.put(("ready", label, "READY"))

    def show_cancelled(self) -> None:
        self._cmd_queue.put(("error", "Cancelled", ""))

    def hide(self) -> None:
        self._cmd_queue.put(("state", "idle", ""))

    def _run_ui(self) -> None:
        if tk is None:
            print(
                "[indicator] Tkinter is not installed; floating HUD disabled (dictation still works).",
                flush=True,
            )
            return

        try:
            self._root = tk.Tk()
        except Exception as exc:
            print(f"[indicator] GUI display not available: {exc}", flush=True)
            return

        sans_font, mono_font = _ui_fonts()

        self._root.title("Vpad Dictation Indicator")
        self._root.overrideredirect(True)
        self._root.attributes("-topmost", True)
        if sys.platform == "darwin":
            try:
                self._root.tk.call(
                    "::tk::unsupported::MacWindowStyle",
                    "style",
                    self._root._w,
                    "floating",
                    "noActivates",
                )
            except Exception:
                pass
        self._root.config(bg="#f6f2e9")

        self._frame = tk.Frame(
            self._root,
            bg="#f5e9d4",
            highlightthickness=2,
            highlightbackground="#181d26",
            padx=14,
            pady=8,
        )
        self._frame.pack(fill="both", expand=True)

        # Left status dot / icon
        self._dot_label = tk.Label(
            self._frame,
            text="●",
            font=(sans_font, 13, "bold"),
            fg="#e24329",
            bg="#f5e9d4",
        )
        self._dot_label.pack(side="left", padx=(0, 8))

        # Live 6-bar waveform canvas
        self._wave_canvas = tk.Canvas(
            self._frame,
            width=36,
            height=22,
            bg="#f5e9d4",
            highlightthickness=0,
            bd=0,
        )
        self._bars: list[int] = []
        for i in range(6):
            x0 = 2 + i * 6
            bar = self._wave_canvas.create_rectangle(
                x0, 9, x0 + 3, 13, fill="#181d26", outline=""
            )
            self._bars.append(bar)
        self._wave_canvas.pack(side="left", padx=(0, 10))

        # Main status / partial text
        self._text_label = tk.Label(
            self._frame,
            text=f"Listening… ({self._hotkey_label})",
            font=(sans_font, 10, "bold"),
            fg="#181d26",
            bg="#f5e9d4",
        )
        self._text_label.pack(side="left")

        # Right context / mode pill
        self._badge_label = tk.Label(
            self._frame,
            text="",
            font=(mono_font, 8, "bold"),
            fg="#181d26",
            bg="#f4d35e",
            padx=6,
            pady=2,
            relief="solid",
            bd=1,
        )

        self._root.withdraw()
        self._is_visible = False
        self._is_recording_anim = False
        self._pulse_count = 0
        self._auto_hide_timer: str | None = None

        self._root.update_idletasks()
        self._position_window(380, 48)

        self._root.after(45, self._poll_queue)
        self._root.after(60, self._animate_wave)
        self._root.mainloop()

    def _set_palette(self, bg: str, dot_text: str, dot_fg: str, text: str, badge: str = "", badge_bg: str = "#f4d35e") -> None:
        self._frame.config(bg=bg)
        self._dot_label.config(text=dot_text, fg=dot_fg, bg=bg)
        self._wave_canvas.config(bg=bg)
        self._text_label.config(text=text, fg="#181d26", bg=bg)

        if badge:
            self._badge_label.config(text=badge.upper(), bg=badge_bg, fg="#181d26")
            if not self._badge_label.winfo_ismapped():
                self._badge_label.pack(side="right", padx=(10, 0))
        else:
            if self._badge_label.winfo_ismapped():
                self._badge_label.pack_forget()

    def _poll_queue(self) -> None:
        dirty = False
        while not self._cmd_queue.empty():
            action, val, extra = self._cmd_queue.get_nowait()
            dirty = True
            if self._auto_hide_timer:
                self._root.after_cancel(self._auto_hide_timer)
                self._auto_hide_timer = None

            if action == "state":
                if val == "recording":
                    self._is_recording_anim = True
                    self._wave_canvas.pack(side="left", padx=(0, 10), before=self._text_label)
                    self._set_palette(
                        bg="#f5e9d4",
                        dot_text="●",
                        dot_fg="#e24329",
                        text=f"Listening… ({self._hotkey_label} · Esc cancel)",
                        badge=extra or "REC",
                        badge_bg="#f4d35e",
                    )
                    self._show_window()
                elif val == "transcribing":
                    self._is_recording_anim = False
                    self._wave_canvas.pack_forget()
                    self._set_palette(
                        bg="#f6f2e9",
                        dot_text="⏳",
                        dot_fg="#181d26",
                        text="Refining text…",
                        badge=extra or "ASR",
                        badge_bg="#f4d35e",
                    )
                    self._show_window()
                    self._auto_hide_timer = self._root.after(10000, self._hide_window)
                elif val == "idle":
                    self._is_recording_anim = False
                    self._hide_window()

            elif action == "partial":
                self._is_recording_anim = True
                preview = val.strip()
                if len(preview) > 46:
                    preview = "…" + preview[-44:]
                display_str = f'"{preview}"' if preview else f"Listening… ({self._hotkey_label})"
                self._set_palette(
                    bg="#f5e9d4",
                    dot_text="●",
                    dot_fg="#e24329",
                    text=display_str,
                    badge=extra or "LIVE",
                    badge_bg="#f4d35e",
                )
                self._show_window()

            elif action == "success":
                self._is_recording_anim = False
                self._wave_canvas.pack_forget()
                preview = val.strip()
                if len(preview) > 36:
                    preview = preview[:33] + "…"
                text = f'"{preview}"' if preview else "Inserted!"
                self._set_palette(
                    bg="#a8d8c4",
                    dot_text="✓",
                    dot_fg="#0a2e0e",
                    text=text,
                    badge=extra or "DONE",
                    badge_bg="#f6f2e9",
                )
                self._show_window()
                self._auto_hide_timer = self._root.after(1400, self._hide_window)

            elif action == "ready":
                self._is_recording_anim = False
                self._wave_canvas.pack_forget()
                self._set_palette(
                    bg="#a8d8c4",
                    dot_text="●",
                    dot_fg="#0a2e0e",
                    text=val or "Vpad Ready",
                    badge=extra or "READY",
                    badge_bg="#f4d35e",
                )
                self._show_window()
                self._auto_hide_timer = self._root.after(2600, self._hide_window)

            elif action == "error":
                self._is_recording_anim = False
                self._wave_canvas.pack_forget()
                msg = val or "No speech detected"
                self._set_palette(
                    bg="#fcab79",
                    dot_text="⚠",
                    dot_fg="#aa2d00",
                    text=msg,
                )
                self._show_window()
                self._auto_hide_timer = self._root.after(1500, self._hide_window)

        if dirty and self._is_visible:
            self._show_window()

        self._root.after(45, self._poll_queue)

    def _position_window(self, width: int, height: int) -> None:
        screen_w = self._root.winfo_screenwidth()
        screen_h = self._root.winfo_screenheight()
        x = max(8, (screen_w - width) // 2)
        y = max(8, screen_h - 116)
        self._root.geometry(f"{width}x{height}+{x}+{y}")

    def _show_window(self) -> None:
        self._root.update_idletasks()
        req_w = min(680, max(360, self._frame.winfo_reqwidth() + 20))
        req_h = max(46, self._frame.winfo_reqheight() + 4)
        self._position_window(req_w, req_h)

        if not self._is_visible:
            self._root.deiconify()
            self._root.lift()
            self._root.attributes("-topmost", True)
            self._is_visible = True

    def _hide_window(self) -> None:
        self._is_recording_anim = False
        if self._is_visible:
            self._root.withdraw()
            self._is_visible = False

    def _animate_wave(self) -> None:
        if self._is_visible and self._is_recording_anim:
            self._pulse_count += 1
            level = max(0.05, min(1.0, self._level_provider()))
            # Subtle dot pulse every ~480ms (8 ticks)
            if self._pulse_count % 8 == 0:
                fg = "#e24329" if (self._pulse_count // 8) % 2 == 0 else "#aa2d00"
                self._dot_label.config(fg=fg)

            # Symmetric 6-bar equalizer profile
            weights = (0.45, 0.78, 1.0, 0.92, 0.70, 0.42)
            for idx, (bar, w) in enumerate(zip(self._bars, weights)):
                ripple = 0.8 + 0.2 * ((self._pulse_count + idx) % 3) / 2.0
                bar_h = max(3, min(18, int(3 + level * 16 * w * ripple)))
                y0 = 11 - bar_h // 2
                y1 = y0 + bar_h
                x0 = 2 + idx * 6
                self._wave_canvas.coords(bar, x0, y0, x0 + 3, y1)
                color = "#e24329" if level > 0.55 else "#181d26"
                self._wave_canvas.itemconfig(bar, fill=color)
        self._root.after(60, self._animate_wave)
