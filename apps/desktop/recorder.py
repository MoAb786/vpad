"""
recorder.py — Thread-safe microphone capture & audio cues using sounddevice.

Design rules:
- The sounddevice callback MUST be short and lock-free/minimal-lock.
- Chunks are stored in an append-only list protected by a mutex so peek_audio()
  never reorders or corrupts the stream.
- Tracks smoothed RMS amplitude for live HUD waveform visualization.
"""
from __future__ import annotations

import threading

import numpy as np
import sounddevice as sd

from apps.desktop.config import config

SAMPLE_RATE = 16_000   # Hz — Whisper native rate
CHANNELS = 1
DTYPE = "float32"
BLOCK_SIZE = 512       # ~32ms per block for responsive level metering


def play_cue(kind: str) -> None:
    """
    Play a subtle, non-blocking audio cue ('start' | 'stop' | 'cancel').
    Silently no-ops if disabled or no output device is available.
    """
    if not config.sound_cues:
        return

    def _play() -> None:
        try:
            sr = 22050
            dur = 0.065
            t = np.linspace(0, dur, int(sr * dur), endpoint=False, dtype=np.float32)
            env = np.sin(np.pi * t / dur) ** 2  # smooth bell envelope (no clicks)
            if kind == "start":
                tone = 0.10 * env * np.sin(2 * np.pi * 587.33 * t)  # D5
            elif kind == "stop":
                tone = 0.09 * env * np.sin(2 * np.pi * 440.0 * t)   # A4
            else:
                tone = 0.08 * env * np.sin(2 * np.pi * 311.13 * t)  # Eb4
            sd.play(tone, samplerate=sr, blocking=False)
        except Exception:
            pass

    threading.Thread(target=_play, daemon=True, name="audio-cue").start()


class Recorder:
    def __init__(self) -> None:
        self._chunks: list[np.ndarray] = []
        self._total_samples: int = 0
        self._stream: sd.InputStream | None = None
        self._lock = threading.Lock()
        self.is_recording = False
        self._rms_level: float = 0.0

    @property
    def current_level(self) -> float:
        """Normalized mic RMS level in [0.0, 1.0] for HUD visualization."""
        with self._lock:
            return self._rms_level

    @property
    def duration_seconds(self) -> float:
        with self._lock:
            return self._total_samples / SAMPLE_RATE

    def _callback(self, indata: np.ndarray, frames: int, time_info, status) -> None:
        """sounddevice callback — called from C audio thread."""
        if status:
            print(f"[recorder] sounddevice status: {status}", flush=True)
        chunk = indata[:, 0].copy() if indata.ndim > 1 else indata.flatten().copy()
        rms = float(np.sqrt(np.mean(chunk * chunk))) if chunk.size else 0.0
        # Map typical mic speech RMS (~0.005 to ~0.25) smoothly into [0.0, 1.0]
        norm = min(1.0, max(0.0, rms * 6.5))
        with self._lock:
            if not self.is_recording:
                return
            self._chunks.append(chunk)
            self._total_samples += chunk.size
            self._rms_level = 0.65 * norm + 0.35 * self._rms_level

    def start(self) -> None:
        with self._lock:
            if self.is_recording:
                return
            self._chunks = []
            self._total_samples = 0
            self._rms_level = 0.0
            self._stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=CHANNELS,
                dtype=DTYPE,
                blocksize=BLOCK_SIZE,
                device=config.audio_device,
                callback=self._callback,
            )
            self.is_recording = True
        try:
            self._stream.start()
        except Exception:
            with self._lock:
                self.is_recording = False
                self._stream = None
            raise

    def peek_audio(self, last_seconds: float | None = None) -> np.ndarray:
        """
        Return a non-destructive snapshot of captured audio without disturbing
        the recording buffer. If `last_seconds` is set, returns only the trailing
        window to keep live preview CPU usage bounded.
        """
        with self._lock:
            if not self.is_recording or not self._chunks:
                return np.array([], dtype=DTYPE)
            if last_seconds is None:
                chunks = list(self._chunks)
            else:
                needed = int(last_seconds * SAMPLE_RATE)
                acc = 0
                selected: list[np.ndarray] = []
                for c in reversed(self._chunks):
                    selected.append(c)
                    acc += c.size
                    if acc >= needed:
                        break
                selected.reverse()
                chunks = selected

        audio = np.concatenate(chunks, axis=0)
        if last_seconds is not None:
            max_samples = int(last_seconds * SAMPLE_RATE)
            if audio.size > max_samples:
                audio = audio[-max_samples:]
        return audio

    def cancel(self) -> None:
        """Stop recording and discard captured audio."""
        stream = None
        with self._lock:
            stream = self._stream
            self._stream = None
            self.is_recording = False
            self._chunks = []
            self._total_samples = 0
            self._rms_level = 0.0
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

    def stop(self) -> np.ndarray:
        """Stop recording and return the full audio buffer as float32 1-D array."""
        stream = None
        with self._lock:
            if not self.is_recording and self._stream is None:
                return np.array([], dtype=DTYPE)
            stream = self._stream
            self._stream = None
            self.is_recording = False
            chunks = list(self._chunks)
            self._chunks = []
            self._total_samples = 0
            self._rms_level = 0.0

        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

        if not chunks:
            return np.array([], dtype=DTYPE)
        return np.concatenate(chunks, axis=0)
