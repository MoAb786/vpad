"""
main.py — Orchestrates Vpad desktop agent startup, worker event loop, and shutdown.

Architecture:
  Hotkey listener thread ──(events: start/stop/cancel)──► _event_queue
  Dedicated Worker thread ──► Recorder / Transcriber / Processor / Injector / DB
  Live preview thread ──► Sliding-window non-blocking peek (joined cleanly before final decode)
"""
from __future__ import annotations

import fcntl
import queue
import signal
import sys
import threading
import time
from pathlib import Path

from apps.desktop.config import config
from apps.desktop.context import AppContext, get_active_context
from apps.desktop.database import Database
from apps.desktop.dictionary import PersonalDictionary
from apps.desktop.hotkey import HotkeyController
from apps.desktop.indicator import IndicatorHUD
from apps.desktop.injector import inject
from apps.desktop.processor import process_with_mode
from apps.desktop.recorder import Recorder, play_cue
from apps.desktop.sync import SyncWorker
from apps.desktop.transcriber import Transcriber


class Agent:
    def __init__(self) -> None:
        self._recording = False
        self._active_context = AppContext()
        self._db = Database()
        self._dictionary = PersonalDictionary()
        self._transcriber = Transcriber()
        self._recorder = Recorder()
        self._sync = SyncWorker(self._db)
        self._hotkey = HotkeyController()
        self._indicator = IndicatorHUD(level_provider=lambda: self._recorder.current_level)

        self._event_queue: queue.Queue[str] = queue.Queue()
        self._stop_event = threading.Event()
        self._worker_thread = threading.Thread(
            target=self._worker_loop, daemon=True, name="vpad-worker"
        )

        self._live_thread: threading.Thread | None = None
        self._live_stop = threading.Event()

    def _live_stream_loop(self, prompt: str, ctx_label: str) -> None:
        """
        Throttled sliding-window live preview.
        Uses non-blocking `transcribe_preview()` and a bounded 6s tail window so
        CPU never gets bogged down during longer dictations.
        """
        if not config.live_preview:
            return

        last_text = ""
        interval = max(0.6, config.live_interval_s)
        while not self._live_stop.wait(timeout=interval):
            if not self._recording or self._live_stop.is_set():
                break
            try:
                audio_window = self._recorder.peek_audio(last_seconds=6.0)
                partial_text = self._transcriber.transcribe_preview(
                    audio_window, initial_prompt=prompt
                )
                if partial_text and partial_text != last_text and not self._live_stop.is_set():
                    last_text = partial_text
                    self._indicator.show_live_partial(partial_text, context_label=ctx_label)
            except Exception:
                pass

    def _on_hotkey_event(self, event: str) -> None:
        """Called from pynput listener thread — returns immediately."""
        self._event_queue.put(event)

    def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                event = self._event_queue.get(timeout=0.25)
            except queue.Empty:
                continue

            if event == "quit":
                break
            elif event == "start":
                self._handle_start()
            elif event == "stop":
                self._handle_stop()
            elif event == "cancel":
                self._handle_cancel()

    def _stop_live_thread(self) -> None:
        self._live_stop.set()
        if self._live_thread and self._live_thread.is_alive():
            self._live_thread.join(timeout=1.5)
        self._live_thread = None

    def _handle_start(self) -> None:
        if self._recording:
            return

        self._active_context = get_active_context()
        ctx_label = self._active_context.category
        prompt = self._dictionary.build_whisper_prompt(self._active_context.prompt_hint)

        try:
            self._recorder.start()
        except Exception as exc:
            print(f"❌ Microphone error: {exc}", flush=True)
            self._indicator.show_error("Microphone unavailable")
            self._hotkey.sync_recording_state(False)
            return

        self._recording = True
        self._hotkey.sync_recording_state(True)
        play_cue("start")
        print(f"🔴 Recording… (context={ctx_label})", flush=True)
        self._indicator.show_recording(context_label=ctx_label)

        if config.live_preview:
            self._live_stop.clear()
            self._live_thread = threading.Thread(
                target=self._live_stream_loop,
                args=(prompt, ctx_label),
                daemon=True,
                name="live-stream",
            )
            self._live_thread.start()

    def _handle_cancel(self) -> None:
        if not self._recording:
            return
        self._recording = False
        self._hotkey.sync_recording_state(False)
        self._stop_live_thread()
        self._recorder.cancel()
        play_cue("cancel")
        self._indicator.show_cancelled()
        print("🚫 Recording cancelled.", flush=True)

    def _handle_stop(self) -> None:
        if not self._recording:
            return

        self._recording = False
        self._hotkey.sync_recording_state(False)
        self._stop_live_thread()
        audio = self._recorder.stop()
        play_cue("stop")

        ctx = self._active_context
        ctx_label = ctx.category

        if audio.size == 0:
            print("⚠️  No audio captured.", flush=True)
            self._indicator.show_error("No audio captured")
            return

        print("⏳ Transcribing final…", flush=True)
        self._indicator.show_transcribing(context_label=ctx_label)

        prompt = self._dictionary.build_whisper_prompt(ctx.prompt_hint)
        t0 = time.perf_counter()
        try:
            text, language = self._transcriber.transcribe(audio, initial_prompt=prompt)
        except Exception as exc:
            print(f"❌ Transcription error: {exc}", flush=True)
            self._indicator.show_error("Transcription error")
            return

        if not text:
            print("⚠️  No speech detected.", flush=True)
            self._indicator.show_error("No speech detected")
            return

        processed, proc_mode = process_with_mode(text, context=ctx)
        elapsed = time.perf_counter() - t0
        mode_badge = "AI" if proc_mode == "ai-cleaned" else "LOCAL"
        print(
            f'✅ "{processed.strip()}" ({language}, {proc_mode}, {elapsed:.2f}s)',
            flush=True,
        )

        # Ensure hotkey modifiers are released before simulating paste/typing
        self._hotkey.wait_for_modifiers_released(timeout=0.35)

        try:
            inject(processed, context=ctx)
            self._indicator.show_success(processed.strip(), mode_label=mode_badge)
        except Exception as exc:
            print(f"❌ Injection error: {exc}", flush=True)
            self._indicator.show_error("Injection failed (saved)")

        # Persist cleaned text & mode locally and trigger instant sync
        self._db.save_transcription(
            text=processed.strip(),
            language=language,
            processing_mode=proc_mode,
            user_id=config.user_id,
        )
        self._sync.sync_now()

    def start(self) -> None:
        print("🚀 Vpad starting…", flush=True)
        self._sync.start()
        self._transcriber.wait_until_ready()
        self._worker_thread.start()
        self._hotkey.start(callback=self._on_hotkey_event)

    def stop(self) -> None:
        print("\n🛑 Shutting down…", flush=True)
        self._stop_event.set()
        self._hotkey.stop()
        self._stop_live_thread()
        if self._recorder.is_recording:
            self._recorder.cancel()
        self._event_queue.put("quit")
        if self._worker_thread.is_alive():
            self._worker_thread.join(timeout=2.0)
        self._sync.stop()
        self._db.close()
        print("👋 Goodbye.", flush=True)


def _acquire_single_instance_lock():
    """Prevent multiple Vpad desktop agents from running simultaneously."""
    lock_path = config.db_path.parent / "vpad.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fp = open(lock_path, "w")
    try:
        fcntl.flock(fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fp.close()
        return None
    fp.write(str(os.getpid()) if "os" in globals() else "")
    fp.flush()
    return fp


def main() -> None:
    lock_fp = _acquire_single_instance_lock()
    if lock_fp is None:
        print(
            "⚠️  Another Vpad desktop agent is already running. Exiting duplicate instance.",
            file=sys.stderr,
            flush=True,
        )
        sys.exit(0)

    agent = Agent()

    def _sigterm(_signum, _frame):
        agent.stop()
        lock_fp.close()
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
        lock_fp.close()


if __name__ == "__main__":
    main()
