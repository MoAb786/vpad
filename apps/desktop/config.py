"""
config.py — Load and expose typed configuration from .env / environment variables.

All other modules import Config from here. Never read os.environ directly in other modules.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

# Load .env from repo root (two levels up from this file)
_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(_ROOT / ".env", override=False)


@dataclass
class Config:
    # Whisper
    model: str = field(default_factory=lambda: os.getenv("VPAD_MODEL", os.getenv("VOICEFLOW_MODEL", "tiny.en")))

    # Hotkey (pynput GlobalHotKeys format: "ctrl+space", "ctrl+alt+space", etc.)
    hotkey: str = field(default_factory=lambda: os.getenv("VPAD_HOTKEY", os.getenv("VOICEFLOW_HOTKEY", "ctrl+space")))

    # Language: "auto" lets Whisper detect; else BCP-47 tag like "en", "fr"
    language: str = field(default_factory=lambda: os.getenv("VPAD_LANGUAGE", os.getenv("VOICEFLOW_LANGUAGE", "auto")))

    # sounddevice device index; None = system default
    audio_device: int | None = field(default_factory=lambda: (
        int(os.getenv("VPAD_AUDIO_DEVICE", os.getenv("VOICEFLOW_AUDIO_DEVICE", "")))
        if (os.getenv("VPAD_AUDIO_DEVICE") or os.getenv("VOICEFLOW_AUDIO_DEVICE", "")).strip()
        else None
    ))

    # SQLite path — expand ~ so it works on all Linux users
    db_path: Path = field(default_factory=lambda: Path(
        os.getenv("VPAD_DB_PATH", os.getenv("VOICEFLOW_DB_PATH", "~/.local/share/vpad/vpad.db"))
    ).expanduser().resolve())

    # Background sync interval (seconds)
    sync_interval: int = field(default_factory=lambda: int(
        os.getenv("VPAD_SYNC_INTERVAL", os.getenv("VOICEFLOW_SYNC_INTERVAL", "30"))
    ))

    # Supabase
    supabase_url: str = field(default_factory=lambda: os.getenv("SUPABASE_URL", os.getenv("PUBLIC_SUPABASE_URL", "")))
    supabase_anon_key: str = field(default_factory=lambda: os.getenv("SUPABASE_ANON_KEY", os.getenv("PUBLIC_SUPABASE_ANON_KEY", "")))
    supabase_service_role_key: str = field(default_factory=lambda: os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip())
    user_id: str | None = field(default_factory=lambda: os.getenv("VPAD_USER_ID", "").strip() or None)

    @property
    def cloud_enabled(self) -> bool:
        return bool(self.supabase_url and (self.supabase_anon_key or self.supabase_service_role_key))


# Module-level singleton — import this everywhere
config = Config()
