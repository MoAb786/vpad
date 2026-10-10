"""
recorder.py — Microphone capture using sounddevice.

Design rules:
- The sounddevice callback MUST be short. It only appends to a queue.
- Transcription and all heavy work happen in a different thread.
- Audio is captured as float32 mono at 16 kHz (Whisper's native rate).
"""
from __future__ import annotations

import queue
import threading

import numpy as np
import sounddevice as sd

from apps.desktop.config import config

SAMPLE_RATE = 16_000   # Hz — Whisper expects 16 kHz
CHANNELS = 1
DTYPE = "float32"
BLOCK_SIZE = 1024      # frames per callback — short to keep callback fast


class Recorder:
    def __init__(self) -> None:
        self._audio_queue: queue.Queue[np.ndarray] = queue.Queue()
        self._stream: sd.InputStream | None = None
        self._lock = threading.Lock()
        self.is_recording = False

    def _callback(self, indata: np.ndarray, frames: int, time, status) -> None:
        """sounddevice callback — called from a C thread. Must not block."""
        if status:
            print(f"[recorder] sounddevice status: {status}", flush=True)
        self._audio_queue.put(indata.copy())

    def start(self) -> None:
        with self._lock:
            if self.is_recording:
                return
            self._audio_queue = queue.Queue()   # clear any leftover chunks
            self._stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=CHANNELS,
                dtype=DTYPE,
                blocksize=BLOCK_SIZE,
                device=config.audio_device,
                callback=self._callback,
            )
            self._stream.start()
            self.is_recording = True

    def peek_audio(self) -> np.ndarray:
        """
        Return all audio captured so far without stopping the recording stream.
        Useful for real-time live preview and incremental transcription.
        """
        with self._lock:
            if not self.is_recording or self._stream is None:
                return np.array([], dtype=DTYPE)

        # Snapshot chunks currently in queue
        temp_list: list[np.ndarray] = []
        try:
            # Drain non-blocking and store
            while not self._audio_queue.empty():
                temp_list.append(self._audio_queue.get_nowait())
        except Exception:
            pass

        # Re-queue drained chunks so stop() still has the complete buffer
        for chunk in temp_list:
            self._audio_queue.put(chunk)

        if not temp_list:
            return np.array([], dtype=DTYPE)
        return np.concatenate(temp_list, axis=0).flatten()

    def stop(self) -> np.ndarray:
        """Stop recording and return the full audio buffer as float32 1-D array."""
        with self._lock:
            if not self.is_recording or self._stream is None:
                return np.array([], dtype=DTYPE)
            self._stream.stop()
            self._stream.close()
            self._stream = None
            self.is_recording = False

        # Drain the queue
        chunks: list[np.ndarray] = []
        while not self._audio_queue.empty():
            chunks.append(self._audio_queue.get_nowait())

        if not chunks:
            return np.array([], dtype=DTYPE)
        return np.concatenate(chunks, axis=0).flatten()
