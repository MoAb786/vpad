"""
processor.py — Lightweight text post-processing.

Runs after transcription, before injection and DB save.
Keeps transformations minimal and deterministic — no network calls here.
AI cleanup is a future opt-in feature, not included at MVP.
"""
from __future__ import annotations

import re


def process(raw: str) -> str:
    """
    Clean up raw Whisper output for insertion into another application.

    Transformations applied (in order):
    1. Strip leading/trailing whitespace.
    2. Collapse multiple internal spaces.
    3. Capitalise the first letter.
    4. Append a trailing space so the cursor is ready for more typing.
    """
    text = raw.strip()
    if not text:
        return ""

    # Collapse internal whitespace runs
    text = re.sub(r" {2,}", " ", text)

    # Capitalise first character
    text = text[0].upper() + text[1:]

    # Add trailing space for seamless inline dictation
    text = text + " "

    return text
