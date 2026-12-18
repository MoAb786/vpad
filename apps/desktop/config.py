"""
config.py — Load and expose typed configuration from .env / environment variables.

All other modules import `config` from here. Never read os.environ directly in other modules.
"""
from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

# Load .env from repo root when running from source, or OS-native config dir when frozen
_ROOT = Path(__file__).resolve().parents[2]


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _default_config_file_early(filename: str) -> Path:
    legacy = (Path.home() / ".config" / "vpad" / filename).resolve()
    if sys.platform == "darwin":
        return (Path.home() / "Library" / "Application Support" / "vpad" / filename).resolve()
    if os.name == "nt":
        base = Path(os.getenv("APPDATA") or (Path.home() / "AppData" / "Roaming"))
        return (base / "Vpad" / filename).resolve()
    return legacy


def get_env_file_path() -> Path:
    repo_env = _ROOT / ".env"
    if not is_frozen() and (_ROOT / "apps").is_dir():
        return repo_env
    return _default_config_file_early(".env")


load_dotenv(get_env_file_path(), override=False)


def _default_hotkey() -> str:
    # Control+Space is reserved for Input Source switching on macOS,
    # and Option+Space inserts a non-breaking space in text fields.
    if sys.platform == "darwin":
        return "ctrl+shift+space"
    return "ctrl+space"


def _default_prompt_hotkey() -> str:
    # F9 is conflict-free across Linux (X11/Wayland/GNOME), Windows, and macOS,
    # never emits terminal escape codes, and avoids Input Source / Spotlight shortcuts.
    return "f9"


def _migrate_if_needed(legacy_path: Path, target_path: Path) -> Path:
    """Safely copy legacy Linux-style file to OS-native location if target is absent."""
    try:
        if target_path != legacy_path and not target_path.exists() and legacy_path.exists():
            target_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(legacy_path, target_path)
    except Exception:
        return legacy_path
    return target_path


def _default_config_file(filename: str) -> Path:
    legacy = (Path.home() / ".config" / "vpad" / filename).resolve()
    if sys.platform == "darwin":
        target = (Path.home() / "Library" / "Application Support" / "vpad" / filename).resolve()
        return _migrate_if_needed(legacy, target)
    if os.name == "nt":
        base = Path(os.getenv("APPDATA") or (Path.home() / "AppData" / "Roaming"))
        target = (base / "Vpad" / filename).resolve()
        return _migrate_if_needed(legacy, target)
    return legacy


def _default_data_file(filename: str) -> Path:
    legacy = (Path.home() / ".local" / "share" / "vpad" / filename).resolve()
    if sys.platform == "darwin":
        target = (Path.home() / "Library" / "Application Support" / "vpad" / filename).resolve()
        return _migrate_if_needed(legacy, target)
    if os.name == "nt":
        base = Path(os.getenv("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        target = (base / "Vpad" / filename).resolve()
        return _migrate_if_needed(legacy, target)
    return legacy


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw.strip())
    except ValueError:
        return default


def _env_str(primary: str, fallback: str | None = None, default: str = "") -> str:
    val = os.getenv(primary)
    if val is not None and val.strip():
        return val.strip()
    if fallback:
        fb = os.getenv(fallback)
        if fb is not None and fb.strip():
            return fb.strip()
    return default


@dataclass
class Config:
    # ── Speech-to-Text (STT) ────────────────────────────────────────────────
    # Local faster-whisper model: tiny.en | base.en | small.en | distil-small.en | base | small
    model: str = field(default_factory=lambda: _env_str("VPAD_MODEL", "VOICEFLOW_MODEL", "base.en"))
    # STT provider: local | groq | openai | auto (auto uses Groq/OpenAI Whisper if key set, else local)
    stt_provider: str = field(default_factory=lambda: _env_str("VPAD_STT_PROVIDER", default="local").lower())
    # Whisper inference settings
    device: str = field(default_factory=lambda: _env_str("VPAD_DEVICE", default="cpu"))
    compute_type: str = field(default_factory=lambda: _env_str("VPAD_COMPUTE_TYPE", default="int8"))
    cpu_threads: int = field(default_factory=lambda: _env_int("VPAD_CPU_THREADS", 2))
    beam_size: int = field(default_factory=lambda: _env_int("VPAD_BEAM_SIZE", 1))
    # Language: "auto" lets Whisper detect; else BCP-47 tag like "en", "fr"
    language: str = field(default_factory=lambda: _env_str("VPAD_LANGUAGE", "VOICEFLOW_LANGUAGE", "auto"))

    # ── Hotkey & Interaction ────────────────────────────────────────────────
    # Hotkey (e.g. "ctrl+space", "ctrl+shift+space", "alt+space")
    hotkey: str = field(default_factory=lambda: _env_str("VPAD_HOTKEY", "VOICEFLOW_HOTKEY", _default_hotkey()))
    # Prompt-conversion hotkey (speaks rough thoughts -> structured AI prompt)
    prompt_hotkey: str = field(default_factory=lambda: _env_str("VPAD_PROMPT_HOTKEY", default=_default_prompt_hotkey()))
    # Hotkey mode:
    #   hybrid — quick tap (< threshold) toggles hands-free; hold >= threshold records while held
    #   toggle — press to start, press again to stop
    #   hold   — push-to-talk (hold to record, release to transcribe)
    hotkey_mode: str = field(default_factory=lambda: _env_str("VPAD_HOTKEY_MODE", default="hybrid").lower())
    hold_threshold_ms: int = field(default_factory=lambda: _env_int("VPAD_HOLD_THRESHOLD_MS", 320))
    live_preview: bool = field(default_factory=lambda: _env_bool("VPAD_LIVE_PREVIEW", True))
    live_interval_s: float = field(default_factory=lambda: _env_float("VPAD_LIVE_INTERVAL", 1.6))
    sound_cues: bool = field(default_factory=lambda: _env_bool("VPAD_SOUND_CUES", True))

    # ── Audio Device ────────────────────────────────────────────────────────
    audio_device: int | None = field(default_factory=lambda: (
        int(raw) if (raw := _env_str("VPAD_AUDIO_DEVICE", "VOICEFLOW_AUDIO_DEVICE", "")) else None
    ))

    # ── Post-Processing & AI Rewrite ────────────────────────────────────────
    # Deterministic cleanup: off | light | medium
    cleanup_level: str = field(default_factory=lambda: _env_str("VPAD_CLEANUP_LEVEL", default="medium").lower())
    trailing_space: bool = field(default_factory=lambda: _env_bool("VPAD_TRAILING_SPACE", True))
    # Optional AI cleanup: none | auto | groq | openai | gemini | ollama
    ai_provider: str = field(default_factory=lambda: _env_str("VPAD_AI_PROVIDER", default="auto").lower())
    ai_timeout_s: float = field(default_factory=lambda: _env_float("VPAD_AI_TIMEOUT", 3.0))
    groq_api_key: str = field(default_factory=lambda: _env_str("GROQ_API_KEY", default=""))
    groq_stt_model: str = field(default_factory=lambda: _env_str("VPAD_GROQ_STT_MODEL", default="whisper-large-v3-turbo"))
    groq_llm_model: str = field(default_factory=lambda: _env_str("VPAD_GROQ_LLM_MODEL", default="llama-3.1-8b-instant"))
    openai_api_key: str = field(default_factory=lambda: _env_str("OPENAI_API_KEY", default=""))
    openai_llm_model: str = field(default_factory=lambda: _env_str("VPAD_OPENAI_LLM_MODEL", default="gpt-4o-mini"))
    gemini_api_key: str = field(default_factory=lambda: _env_str("GEMINI_API_KEY", "GOOGLE_API_KEY", ""))
    gemini_llm_model: str = field(default_factory=lambda: _env_str("VPAD_GEMINI_LLM_MODEL", default="gemini-2.5-flash"))
    ollama_url: str = field(default_factory=lambda: _env_str("VPAD_OLLAMA_URL", default=""))
    ollama_model: str = field(default_factory=lambda: _env_str("VPAD_OLLAMA_MODEL", default="llama3.2:3b"))

    # Personal dictionary & snippets JSON path
    dictionary_path: Path = field(default_factory=lambda: (
        Path(raw).expanduser().resolve()
        if (raw := _env_str("VPAD_DICTIONARY_PATH", default=""))
        else _default_config_file("dictionary.json")
    ))

    # ── Injection ───────────────────────────────────────────────────────────
    # auto (clipboard paste + restore, fallback to typing) | clipboard | type
    inject_mode: str = field(default_factory=lambda: _env_str("VPAD_INJECT_MODE", default="auto").lower())

    # ── Storage & Sync ──────────────────────────────────────────────────────
    db_path: Path = field(default_factory=lambda: (
        Path(raw).expanduser().resolve()
        if (raw := _env_str("VPAD_DB_PATH", "VOICEFLOW_DB_PATH", ""))
        else _default_data_file("vpad.db")
    ))
    sync_interval: int = field(default_factory=lambda: _env_int("VPAD_SYNC_INTERVAL", 30))

    # Primary: Cloudflare Workers KV endpoint (e.g. https://vpad.moab.workers.dev or http://127.0.0.1:8787)
    cloud_url: str = field(default_factory=lambda: _env_str("VPAD_CLOUD_URL", default="").rstrip("/"))
    sync_token: str = field(default_factory=lambda: _env_str("VPAD_SYNC_TOKEN", default=""))

    # Legacy optional Supabase fallback
    supabase_url: str = field(default_factory=lambda: _env_str("SUPABASE_URL", "PUBLIC_SUPABASE_URL", ""))
    supabase_anon_key: str = field(default_factory=lambda: _env_str("SUPABASE_ANON_KEY", "PUBLIC_SUPABASE_ANON_KEY", ""))
    supabase_service_role_key: str = field(default_factory=lambda: _env_str("SUPABASE_SERVICE_ROLE_KEY", default=""))
    user_id: str | None = field(default_factory=lambda: _env_str("VPAD_USER_ID", default="") or None)

    @property
    def kv_sync_enabled(self) -> bool:
        return bool(self.cloud_url)

    @property
    def supabase_enabled(self) -> bool:
        return bool(self.supabase_url and (self.supabase_anon_key or self.supabase_service_role_key))

    @property
    def cloud_enabled(self) -> bool:
        return self.kv_sync_enabled or self.supabase_enabled

    @property
    def effective_language(self) -> str | None:
        """Return explicit language code, inferring 'en' for English-only *.en models."""
        if self.language and self.language.lower() != "auto":
            return self.language.lower()
        if self.model.endswith(".en"):
            return "en"
        return None


# Module-level singleton — import this everywhere
config = Config()
