"""
transcriber.py — Wrapper around faster-whisper WhisperModel.

The model is loaded ONCE at startup (heavy — ~150 MB download on first use).
transcribe() is called from the main agent loop after recording stops.
It runs synchronously but is fast enough on CPU with tiny.en (< 3s typical).
"""
from __future__ import annotations

import threading

import numpy as np
from faster_whisper import WhisperModel

from apps.desktop.config import config


class Transcriber:
    def __init__(self) -> None:
        self._model: WhisperModel | None = None
        self._ready = threading.Event()
        # Load model in background so startup is non-blocking
        threading.Thread(target=self._load, daemon=True, name="model-loader").start()

    def _load(self) -> None:
        print(f"[transcriber] Loading model '{config.model}'…", flush=True)
        try:
            self._model = WhisperModel(
                config.model,
                device="cpu",
                compute_type="int8",  # quantised — 2× faster on CPU, minimal quality loss
            )
            self._ready.set()
            print(
                f"[transcriber] Model '{config.model}' loaded. "
                f"Press '{config.hotkey}' to toggle recording.",
                flush=True,
            )
        except Exception as exc:
            print(f"[transcriber] Error loading model '{config.model}': {exc}", flush=True)
            self._ready.set()

    def wait_until_ready(self, timeout: float = 300.0) -> None:
        """Block until the model is loaded. Call from main thread before first use."""
        if not self._ready.wait(timeout=timeout):
            raise RuntimeError("Transcriber model failed to load within timeout.")
        if self._model is None:
            raise RuntimeError("Transcriber model could not be initialized.")

    def transcribe(self, audio: np.ndarray) -> tuple[str, str]:
        """
        Transcribe audio buffer.
        Returns (text, detected_language).
        audio must be float32 mono 16 kHz.
        """
        if self._model is None:
            raise RuntimeError("Model not loaded yet — call wait_until_ready() first.")

        if audio.size == 0:
            return "", "unknown"

        # Normalize audio volume so quiet microphones are recognized accurately
        max_val = np.max(np.abs(audio))
        if max_val > 0.001:
            audio = audio / max_val * 0.95

        language = None if config.language == "auto" else config.language
        segments, info = self._model.transcribe(
            audio,
            language=language,
            beam_size=5,
            best_of=5,
            temperature=0.0,
            condition_on_previous_text=False,  # Stops repetitive hallucination loops
            repetition_penalty=1.2,           # Penalizes repeated phrases like "oh, oh, oh"
            no_repeat_ngram_size=3,            # Forbids 3-word duplicate ngrams
            vad_filter=True,                   # Skips silent noise
            vad_parameters={"min_silence_duration_ms": 300},
        )
        text = " ".join(seg.text for seg in segments).strip()
        detected = info.language if info else "unknown"
        return text, detected
