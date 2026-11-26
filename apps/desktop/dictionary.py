"""
dictionary.py — Personal vocabulary, canonical word replacements, and voice snippets.

Stored as JSON at `config.dictionary_path` (default: ~/.config/vpad/dictionary.json).
Automatically reloads when the file's mtime changes so users can edit it without
restarting the daemon.

Schema:
{
  "vocabulary": ["Vpad", "Supabase", "PostgreSQL", "FastAPI"],
  "replacements": {
    "v pad": "Vpad",
    "super base": "Supabase",
    "whisper flow": "Wispr Flow"
  },
  "snippets": {
    "my email": "you@example.com",
    "calendly link": "https://cal.com/example"
  }
}
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from apps.desktop.config import config

_DEFAULT_DATA = {
    "vocabulary": [
        "Vpad",
        "Wispr Flow",
        "Supabase",
        "PostgreSQL",
        "faster-whisper",
        "TypeScript",
        "Astro",
    ],
    "replacements": {
        "v pad": "Vpad",
        "v-pad": "Vpad",
        "super base": "Supabase",
        "superbase": "Supabase",
        "whisper flow": "Wispr Flow",
    },
    "snippets": {},
}


@dataclass
class DictionaryData:
    vocabulary: list[str] = field(default_factory=list)
    replacements: dict[str, str] = field(default_factory=dict)
    snippets: dict[str, str] = field(default_factory=dict)


class PersonalDictionary:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path if path is not None else config.dictionary_path
        self._mtime: float = -1.0
        self._data = DictionaryData()
        self._ensure_exists()
        self.reload_if_changed()

    def _ensure_exists(self) -> None:
        try:
            if not self.path.exists():
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps(_DEFAULT_DATA, indent=2) + "\n", encoding="utf-8")
        except Exception:
            pass

    def reload_if_changed(self) -> DictionaryData:
        try:
            stat = self.path.stat()
            if stat.st_mtime != self._mtime:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                self._data = DictionaryData(
                    vocabulary=[str(w).strip() for w in raw.get("vocabulary", []) if str(w).strip()],
                    replacements={
                        str(k).strip(): str(v)
                        for k, v in raw.get("replacements", {}).items()
                        if str(k).strip()
                    },
                    snippets={
                        str(k).strip(): str(v)
                        for k, v in raw.get("snippets", {}).items()
                        if str(k).strip()
                    },
                )
                self._mtime = stat.st_mtime
        except Exception:
            if not self._data.vocabulary and not self._data.replacements:
                self._data = DictionaryData(
                    vocabulary=list(_DEFAULT_DATA["vocabulary"]),
                    replacements=dict(_DEFAULT_DATA["replacements"]),
                    snippets={},
                )
        return self._data

    def build_whisper_prompt(self, app_context_hint: str = "") -> str:
        """
        Build a concise `initial_prompt` for Whisper to bias spelling toward
        the user's vocabulary and current app domain.
        """
        data = self.reload_if_changed()
        parts: list[str] = []
        if data.vocabulary:
            parts.append(", ".join(data.vocabulary[:40]))
        if app_context_hint:
            parts.append(app_context_hint)
        return ". ".join(parts)

    def apply(self, text: str) -> str:
        """
        Apply snippet expansion (exact or trigger-phrase match) and
        case-insensitive word/phrase canonical replacements.
        """
        if not text:
            return text
        data = self.reload_if_changed()

        # 1. Exact snippet match (stripped, ignoring trailing punctuation)
        normalized_whole = re.sub(r"[.!?,;:]+$", "", text.strip()).lower()
        for trigger, expansion in data.snippets.items():
            if normalized_whole == trigger.lower():
                return expansion

        # 2. Inline snippet triggers like "insert <trigger>" or "<trigger>"
        result = text
        for trigger, expansion in sorted(data.snippets.items(), key=lambda kv: -len(kv[0])):
            pattern = re.compile(
                rf"\b(?:insert\s+)?{re.escape(trigger)}\b",
                flags=re.IGNORECASE,
            )
            result = pattern.sub(lambda _m: expansion, result)

        # 3. Canonical replacements (longest match first, word-boundary aware)
        for wrong, right in sorted(data.replacements.items(), key=lambda kv: -len(kv[0])):
            pattern = re.compile(rf"\b{re.escape(wrong)}\b", flags=re.IGNORECASE)
            result = pattern.sub(lambda _m: right, result)

        # 4. Enforce canonical casing for single-token vocabulary words if matched lowercase
        for term in data.vocabulary:
            if " " not in term and any(c.isupper() for c in term):
                pattern = re.compile(rf"\b{re.escape(term)}\b", flags=re.IGNORECASE)
                result = pattern.sub(lambda _m: term, result)

        return result
