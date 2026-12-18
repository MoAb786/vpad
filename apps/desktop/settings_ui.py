"""
settings_ui.py — Lightweight Tkinter first-run Setup & Settings window for standalone Vpad.
Allows users to configure model, language, hotkeys, and optional KV sync key without a terminal.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from apps.desktop.config import config, get_env_file_path, is_frozen


def _read_env_dict(env_path: Path) -> dict[str, str]:
    data: dict[str, str] = {}
    if not env_path.exists():
        return data
    for line in env_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        data[k.strip()] = v.strip()
    return data


def _write_env_dict(env_path: Path, updates: dict[str, str]) -> None:
    env_path.parent.mkdir(parents=True, exist_ok=True)
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    seen: set[str] = set()
    new_lines: list[str] = []
    for line in lines:
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k = s.split("=", 1)[0].strip()
            if k in updates:
                new_lines.append(f"{k}={updates[k]}")
                seen.add(k)
                continue
        new_lines.append(line)
    for k, v in updates.items():
        if k not in seen:
            new_lines.append(f"{k}={v}")
    env_path.write_text("\n".join(new_lines).rstrip() + "\n", encoding="utf-8")


def show_settings_dialog(first_run: bool = False) -> bool:
    """
    Show Tkinter setup/settings dialog.
    Returns True if user saved/continued, False if closed/cancelled on first run.
    """
    try:
        import tkinter as tk
        from tkinter import ttk
    except Exception:
        return True

    env_path = get_env_file_path()
    current = _read_env_dict(env_path)

    root = tk.Tk()
    root.title("Vpad Setup & Settings" if first_run else "Vpad Settings")
    root.geometry("460x430")
    root.resizable(False, False)
    root.configure(bg="#FBF7EE")

    saved = {"ok": False}

    frame = tk.Frame(root, bg="#FBF7EE", padx=20, pady=16)
    frame.pack(fill="both", expand=True)

    title_lbl = tk.Label(
        frame,
        text="Vpad Desktop Setup" if first_run else "Vpad Desktop Settings",
        font=("TkDefaultFont", 14, "bold"),
        bg="#FBF7EE",
        fg="#1C1B19",
    )
    title_lbl.pack(anchor="w")

    sub_lbl = tk.Label(
        frame,
        text="100% local Whisper dictation. Configure your model, hotkeys & optional sync.",
        font=("TkDefaultFont", 9),
        bg="#FBF7EE",
        fg="#4A4742",
    )
    sub_lbl.pack(anchor="w", pady=(2, 12))

    def add_row(label: str, widget_fn):
        row = tk.Frame(frame, bg="#FBF7EE")
        row.pack(fill="x", pady=5)
        tk.Label(row, text=label, width=18, anchor="w", bg="#FBF7EE", fg="#1C1B19", font=("TkDefaultFont", 9, "bold")).pack(side="left")
        w = widget_fn(row)
        w.pack(side="right", fill="x", expand=True)
        return w

    model_var = tk.StringVar(value=current.get("VPAD_MODEL", config.model))
    lang_var = tk.StringVar(value=current.get("VPAD_LANGUAGE", config.language))
    hotkey_var = tk.StringVar(value=current.get("VPAD_HOTKEY", config.hotkey))
    prompt_hk_var = tk.StringVar(value=current.get("VPAD_PROMPT_HOTKEY", config.prompt_hotkey))
    cloud_var = tk.StringVar(value=current.get("VPAD_CLOUD_URL", config.cloud_url))
    token_var = tk.StringVar(value=current.get("VPAD_SYNC_TOKEN", config.sync_token))

    add_row("Whisper Model:", lambda p: ttk.Combobox(p, textvariable=model_var, values=["base", "small", "base.en", "tiny.en"], state="readonly"))
    add_row("Language:", lambda p: ttk.Combobox(p, textvariable=lang_var, values=["auto", "en", "es", "fr", "de", "hi", "ur", "ar", "pt", "zh", "ja"]))
    add_row("Dictation Hotkey:", lambda p: tk.Entry(p, textvariable=hotkey_var))
    add_row("Prompt Mode Hotkey:", lambda p: tk.Entry(p, textvariable=prompt_hk_var))
    add_row("Cloud URL (Optional):", lambda p: tk.Entry(p, textvariable=cloud_var))
    add_row("KV Sync Key (Optional):", lambda p: tk.Entry(p, textvariable=token_var, show="*"))

    tip = tk.Label(
        frame,
        text="Tip: Use 'base' or 'small' for 99+ languages. Leave Cloud URL/Key blank for 100% local mode.",
        font=("TkDefaultFont", 8),
        bg="#FBF7EE",
        fg="#66625B",
        wraplength=410,
        justify="left",
    )
    tip.pack(anchor="w", pady=(10, 12))

    def on_save():
        updates = {
            "VPAD_MODEL": model_var.get().strip() or "base",
            "VPAD_LANGUAGE": lang_var.get().strip() or "auto",
            "VPAD_HOTKEY": hotkey_var.get().strip() or config.hotkey,
            "VPAD_PROMPT_HOTKEY": prompt_hk_var.get().strip() or "f9",
            "VPAD_CLOUD_URL": cloud_var.get().strip(),
            "VPAD_SYNC_TOKEN": token_var.get().strip(),
        }
        _write_env_dict(env_path, updates)
        for k, v in updates.items():
            os.environ[k] = v
        config.model = updates["VPAD_MODEL"]
        config.language = updates["VPAD_LANGUAGE"]
        config.hotkey = updates["VPAD_HOTKEY"]
        config.prompt_hotkey = updates["VPAD_PROMPT_HOTKEY"]
        config.cloud_url = updates["VPAD_CLOUD_URL"].rstrip("/")
        config.sync_token = updates["VPAD_SYNC_TOKEN"]
        _bind_gnome_wayland_shortcuts_if_applicable()
        saved["ok"] = True
        root.destroy()

    btn_row = tk.Frame(frame, bg="#FBF7EE")
    btn_row.pack(fill="x", pady=(8, 0))

    update_lbl = tk.Label(frame, text="", font=("TkDefaultFont", 8), bg="#FBF7EE", fg="#1C1B19")
    update_lbl.pack(anchor="w", pady=(6, 0))

    def on_check_update():
        from apps.desktop.updater import check_for_update, open_update_page

        update_lbl.config(text="Checking GitHub Releases...")
        root.update_idletasks()
        res = check_for_update()
        if res["available"]:
            update_lbl.config(text=f"Update available: v{res['latest']} (opening browser...)")
            open_update_page(str(res["url"]))
        else:
            update_lbl.config(text=f"You are on the latest version (v{res['current']}).")

    tk.Button(
        btn_row,
        text="Check for Updates",
        command=on_check_update,
        bg="#FFFDF9",
        fg="#1C1B19",
        font=("TkDefaultFont", 9, "bold"),
        padx=10,
        pady=6,
    ).pack(side="left")

    tk.Button(
        btn_row,
        text="Save & Start Vpad",
        command=on_save,
        bg="#FF5E4D",
        fg="white",
        font=("TkDefaultFont", 10, "bold"),
        padx=14,
        pady=6,
    ).pack(side="right")

    root.mainloop()
    return saved["ok"] or not first_run


def _bind_gnome_wayland_shortcuts_if_applicable() -> None:
    """Bind Ctrl+Space and F9 in GNOME so Wayland users get working global hotkeys."""
    if not sys.platform.startswith("linux") or not shutil.which("gsettings"):
        return
    try:
        cmd_base = sys.executable if is_frozen() else (shutil.which("vpad") or f"{sys.executable} -m apps.desktop.main")
        schema = "org.gnome.settings-daemon.plugins.media-keys"
        p1 = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/vpad/"
        p2 = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/vpad-prompt/"
        existing = subprocess.check_output(["gsettings", "get", schema, "custom-keybindings"], text=True).strip()
        import ast
        items = ast.literal_eval(existing.replace("@as ", "")) if existing else []
        if not isinstance(items, list):
            items = []
        for p in (p1, p2):
            if p not in items:
                items.append(p)
        subprocess.run(["gsettings", "set", schema, "custom-keybindings", str(items)], check=False)
        for path, name, cmd, binding in (
            (p1, "Vpad Voice Dictation", f"{cmd_base} --toggle", "<Control>space"),
            (p2, "Vpad Prompt Mode", f"{cmd_base} --toggle --prompt", "F9"),
        ):
            s = f"{schema}.custom-keybinding:{path}"
            subprocess.run(["gsettings", "set", s, "name", name], check=False)
            subprocess.run(["gsettings", "set", s, "command", cmd], check=False)
            subprocess.run(["gsettings", "set", s, "binding", binding], check=False)
    except Exception:
        pass
