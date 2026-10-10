"""
main.py — Orchestrates Vpad desktop agent startup and shutdown.

Lifecycle:
  1. Load Config (already done at import time by config.py)
  2. Init Database (creates SQLite schema if needed)
  3. Start Transcriber (loads Whisper model in bg thread)
  4. Start SyncWorker daemon thread
  5. Create Recorder and Injector
  6. Register HotkeyController → callback toggles recording
  7. Block on main thread (KeyboardInterrupt / signal triggers shutdown)
  8. Shutdown: stop hotkey → stop recorder (if mid-recording) → stop sync → close DB

State machine (simplified):
  IDLE ──[hotkey]──► RECORDING ──[hotkey]──► TRANSCRIBING ──► INJECTING ──► IDLE
                                                                    └──────────► SAVING
"""
from __future__ import annotations

import signal
import sys
import time

from apps.desktop.config import config
from apps.desktop.database import Database
from apps.desktop.hotkey import HotkeyController
from apps.desktop.indicator import IndicatorHUD
from apps.desktop.injector import inject
from apps.desktop.processor import process
from apps.desktop.recorder import Recorder
from apps.desktop.sync import SyncWorker
from apps.desktop.transcriber import Transcriber


class Agent:
    def __init__(self) -> None:
        self._recording = False
        self._db = Database()
        self._transcriber = Transcriber()
        self._recorder = Recorder()
        self._sync = SyncWorker(self._db)
        self._hotkey = HotkeyController()
        self._indicator = IndicatorHUD()

    def _on_hotkey(self) -> None:
        """Called from pynput listener thread — must be short."""
        if not self._recording:
            print("🔴 Recording…", flush=True)
            self._indicator.show_recording()
            self._recorder.start()
            self._recording = True
        else:
            self._recording = False
            print("⏳ Transcribing…", flush=True)
            self._indicator.show_transcribing()
            audio = self._recorder.stop()

            if audio.size == 0:
                print("⚠️  No audio captured.", flush=True)
                self._indicator.show_error("No audio captured")
                return

            try:
                text, language = self._transcriber.transcribe(audio)
            except Exception as exc:
                print(f"❌ Transcription error: {exc}", flush=True)
                self._indicator.show_error("Transcription error")
                return

            if not text:
                print("⚠️  Empty transcription.", flush=True)
                self._indicator.show_error("No speech detected")
                return

            processed = process(text)
            print(f'✅ "{processed.strip()}" ({language})', flush=True)
            self._indicator.show_success(processed.strip())

            # Inject into focused app
            try:
                inject(processed)
            except Exception as exc:
                print(f"❌ Injection error: {exc}", flush=True)
                # Continue — still save locally even if injection fails

            # Persist locally and trigger instant sync
            self._db.save_transcription(text=text, language=language, user_id=config.user_id)
            self._sync.sync_now()

    def start(self) -> None:
        print("🚀 Vpad starting…", flush=True)
        self._sync.start()
        self._transcriber.wait_until_ready()   # blocks until model ready
        self._hotkey.start(callback=self._on_hotkey)

    def stop(self) -> None:
        print("\n🛑 Shutting down…", flush=True)
        self._hotkey.stop()
        if self._recorder.is_recording:
            self._recorder.stop()
        self._sync.stop()
        self._db.close()
        print("👋 Goodbye.", flush=True)


def main() -> None:
    agent = Agent()

    def _sigterm(_signum, _frame):
        agent.stop()
        sys.exit(0)

    signal.signal(signal.SIGTERM, _sigterm)

    agent.start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        agent.stop()


if __name__ == "__main__":
    main()
