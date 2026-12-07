"""
transcriber.py — Thread-safe Speech-to-Text engine (local faster-whisper + optional fast cloud STT).

Fixes & upgrades over v1:
- Single-flight `_infer_lock` prevents live preview from contending with final transcription.
- `transcribe_preview()` uses non-blocking lock acquisition so preview never stalls final decode.
- RMS-based loudness normalization with noise gate (prevents amplifying silent room hum 500x).
- Explicit language inference for `*.en` models + custom vocabulary `initial_prompt`.
- Hallucination guard for silent/near-silent clips.
- Optional Groq / OpenAI Whisper API (`VPAD_STT_PROVIDER=auto|groq|openai`) with instant local fallback.
"""
from __future__ import annotations

import io
import json
import os
import threading
import urllib.error
import urllib.request
import uuid
import wave

import numpy as np
from faster_whisper import WhisperModel

from apps.desktop.config import config

SAMPLE_RATE = 16_000

# Common Whisper hallucinations on silence / short ambient noise
_SILENCE_HALLUCINATIONS = {
    "thank you",
    "thank you.",
    "thanks for watching",
    "thanks for watching.",
    "thank you for watching",
    "thank you for watching.",
    "you",
    "bye.",
    "bye",
    "subscribe",
    "subtitles by",
    "[blank_audio]",
    "(upbeat music)",
    "(music)",
}


def normalize_speech_audio(audio: np.ndarray) -> tuple[np.ndarray, bool]:
    """
    Normalize speech audio using RMS targeting + soft limiter, with a noise gate.
    Returns `(normalized_audio, has_speech_energy)`.
    """
    if audio.size == 0:
        return audio, False

    audio = np.asarray(audio, dtype=np.float32).flatten()
    max_abs = float(np.max(np.abs(audio)))
    rms = float(np.sqrt(np.mean(audio * audio)))

    # Pure silence / tiny electrical floor
    if rms < 0.0018 and max_abs < 0.012:
        return audio, False

    # Target RMS ~0.085, capped at 12x gain so quiet room noise isn't blown up to 0.95
    if rms > 1e-6:
        gain = min(12.0, 0.085 / rms)
        scaled = audio * gain
        # Soft clip peaks cleanly above 0.95
        peak = float(np.max(np.abs(scaled)))
        if peak > 0.95:
            scaled = np.tanh(scaled) * 0.95
        return scaled.astype(np.float32), True

    return audio, False


def _is_hallucination(text: str, rms: float) -> bool:
    clean = text.strip().lower()
    if not clean:
        return True
    if clean in _SILENCE_HALLUCINATIONS and rms < 0.025:
        return True
    return False


def _encode_wav_bytes(audio: np.ndarray, sample_rate: int = SAMPLE_RATE) -> bytes:
    pcm16 = (np.clip(audio, -1.0, 1.0) * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())
    return buf.getvalue()


class Transcriber:
    def __init__(self) -> None:
        self._model: WhisperModel | None = None
        self._ready = threading.Event()
        self._infer_lock = threading.Lock()
        threading.Thread(target=self._load, daemon=True, name="model-loader").start()

    def _load(self) -> None:
        print(f"[transcriber] Loading model '{config.model}'…", flush=True)
        try:
            threads = max(1, min(config.cpu_threads, os.cpu_count() or 2))
            try:
                self._model = WhisperModel(
                    config.model,
                    device=config.device,
                    compute_type=config.compute_type,
                    cpu_threads=threads,
                    num_workers=1,
                    local_files_only=True,
                )
            except Exception:
                self._model = WhisperModel(
                    config.model,
                    device=config.device,
                    compute_type=config.compute_type,
                    cpu_threads=threads,
                    num_workers=1,
                )
            self._ready.set()
            print(
                f"[transcriber] Model '{config.model}' loaded ({threads} CPU threads, "
                f"mode={config.hotkey_mode}). Press '{config.hotkey}' to dictate.",
                flush=True,
            )
        except Exception as exc:
            print(f"[transcriber] Error loading model '{config.model}': {exc}", flush=True)
            self._ready.set()

    def wait_until_ready(self, timeout: float = 300.0) -> None:
        if not self._ready.wait(timeout=timeout):
            raise RuntimeError("Transcriber model failed to load within timeout.")
        if self._model is None:
            raise RuntimeError("Transcriber model could not be initialized.")

    def _select_cloud_stt(self) -> str | None:
        pref = config.stt_provider
        if pref == "local":
            return None
        if pref == "groq" and config.groq_api_key:
            return "groq"
        if pref == "openai" and config.openai_api_key:
            return "openai"
        if pref == "auto":
            if config.groq_api_key:
                return "groq"
            if config.openai_api_key:
                return "openai"
        return None

    def _transcribe_cloud(self, provider: str, audio: np.ndarray, initial_prompt: str) -> tuple[str, str] | None:
        wav_bytes = _encode_wav_bytes(audio)
        boundary = uuid.uuid4().hex

        if provider == "groq":
            url = "https://api.groq.com/openai/v1/audio/transcriptions"
            api_key = config.groq_api_key
            model = config.groq_stt_model
        else:
            url = "https://api.openai.com/v1/audio/transcriptions"
            api_key = config.openai_api_key
            model = "whisper-1"

        fields: list[tuple[str, str]] = [
            ("model", model),
            ("response_format", "verbose_json"),
            ("temperature", "0"),
        ]
        if config.effective_language:
            fields.append(("language", config.effective_language))
        if initial_prompt:
            fields.append(("prompt", initial_prompt[:400]))

        parts: list[bytes] = []
        for name, val in fields:
            parts.append(
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
                f"{val}\r\n".encode("utf-8")
            )
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="audio.wav"\r\n'
            f"Content-Type: audio/wav\r\n\r\n".encode("utf-8")
            + wav_bytes
            + f"\r\n--{boundary}--\r\n".encode("utf-8")
        )
        body = b"".join(parts)

        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=6.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            text = (data.get("text") or "").strip()
            lang = data.get("language") or (config.effective_language or "en")
            return text, lang
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError):
            return None
        except Exception:
            return None

    def transcribe_preview(self, audio: np.ndarray, initial_prompt: str = "") -> str | None:
        """
        Non-blocking live preview pass. Returns None if model isn't ready, audio
        is silent, or another inference pass is already running.
        """
        if self._model is None or audio.size < int(SAMPLE_RATE * 0.6):
            return None

        raw_rms = float(np.sqrt(np.mean(audio * audio)))
        norm_audio, has_speech = normalize_speech_audio(audio)
        if not has_speech:
            return None

        if not self._infer_lock.acquire(blocking=False):
            return None
        try:
            segments, _ = self._model.transcribe(
                norm_audio,
                language=config.effective_language,
                initial_prompt=initial_prompt or None,
                beam_size=1,
                best_of=1,
                temperature=0.0,
                condition_on_previous_text=False,
                vad_filter=False,
            )
            text = " ".join(seg.text for seg in segments).strip()
            if _is_hallucination(text, raw_rms):
                return ""
            return text
        except Exception:
            return None
        finally:
            self._infer_lock.release()

    def transcribe(self, audio: np.ndarray, initial_prompt: str = "") -> tuple[str, str]:
        """
        Final high-quality transcription of the full audio buffer.
        Returns `(text, detected_language)`.
        """
        if self._model is None:
            raise RuntimeError("Model not loaded yet — call wait_until_ready() first.")

        if audio.size == 0:
            return "", "unknown"

        raw_rms = float(np.sqrt(np.mean(audio * audio)))
        norm_audio, has_speech = normalize_speech_audio(audio)
        if not has_speech:
            return "", config.effective_language or "unknown"

        # Try optional fast cloud STT first if enabled
        cloud_provider = self._select_cloud_stt()
        if cloud_provider:
            cloud_res = self._transcribe_cloud(cloud_provider, norm_audio, initial_prompt)
            if cloud_res is not None:
                c_text, c_lang = cloud_res
                if _is_hallucination(c_text, raw_rms):
                    return "", c_lang
                return c_text, c_lang

        with self._infer_lock:
            beam = max(1, min(5, config.beam_size))
            segments, info = self._model.transcribe(
                norm_audio,
                language=config.effective_language,
                initial_prompt=initial_prompt or None,
                beam_size=beam,
                best_of=1,
                temperature=0.0,
                condition_on_previous_text=False,
                repetition_penalty=1.08,
                vad_filter=True,
                vad_parameters={
                    "threshold": 0.45,
                    "min_silence_duration_ms": 300,
                    "speech_pad_ms": 150,
                },
            )
            text = " ".join(seg.text for seg in segments).strip()
            detected = info.language if info else (config.effective_language or "unknown")

        if _is_hallucination(text, raw_rms):
            return "", detected
        return text, detected
