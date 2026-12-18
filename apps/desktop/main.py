"""
main.py — Orchestrates Vpad desktop agent startup, worker event loop, and shutdown.

Architecture:
  Hotkey listener thread ──(events: start/stop/cancel)──► _event_queue
  Dedicated Worker thread ──► Recorder / Transcriber / Processor / Injector / DB
  Live preview thread ──► Sliding-window non-blocking peek (joined cleanly before final decode)
"""
from __future__ import annotations

import argparse
import os
import queue
import signal
import sys
import threading
import time
from pathlib import Path

if os.name == "nt":
    import msvcrt
else:
    import fcntl

from apps.desktop.app_window import (
    LoadingSplash,
    open_workspace_window,
    read_active_url,
    write_active_url,
)
from apps.desktop.config import config, get_env_file_path, is_frozen
from apps.desktop.context import AppContext, get_active_context
from apps.desktop.database import Database
from apps.desktop.dictionary import PersonalDictionary
from apps.desktop.hotkey import HotkeyController
from apps.desktop.indicator import IndicatorHUD
from apps.desktop.injector import inject
from apps.desktop.local_server import LocalWorkspaceServer
from apps.desktop.processor import convert_to_prompt, process_with_mode
from apps.desktop.recorder import Recorder, play_cue
from apps.desktop.sync import SyncWorker
from apps.desktop.transcriber import Transcriber


class Agent:
    def __init__(
        self,
        one_shot: bool = False,
        initial_prompt_mode: bool = False,
        open_ui: bool = True,
    ) -> None:
        self._one_shot = one_shot
        self._initial_prompt_mode = initial_prompt_mode
        self._open_ui = open_ui
        self._recording = False
        self._prompt_mode = False
        self._active_context = AppContext()
        self._db = Database()
        self._local_server: LocalWorkspaceServer | None = None
        self._dictionary = PersonalDictionary()
        self._transcriber = Transcriber()
        self._recorder = Recorder()
        self._sync = SyncWorker(self._db)
        self._hotkey = HotkeyController()
        self._indicator = IndicatorHUD(level_provider=lambda: self._recorder.current_level)

        self._event_queue: queue.Queue[str] = queue.Queue()
        self._stop_event = threading.Event()
        self._done_event = threading.Event()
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
        interval = max(1.0, config.live_interval_s)
        while not self._live_stop.wait(timeout=interval):
            if not self._recording or self._live_stop.is_set():
                break
            try:
                audio_window = self._recorder.peek_audio(last_seconds=3.5)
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
                self._handle_start(prompt_mode=False)
            elif event == "start_prompt":
                self._handle_start(prompt_mode=True)
            elif event in ("stop", "stop_prompt"):
                self._handle_stop()
            elif event == "cancel":
                self._handle_cancel()

    def _stop_live_thread(self) -> None:
        self._live_stop.set()
        if self._live_thread and self._live_thread.is_alive():
            self._live_thread.join(timeout=1.5)
        self._live_thread = None

    def _handle_start(self, prompt_mode: bool = False) -> None:
        if self._recording:
            return

        self._active_context = get_active_context()
        self._prompt_mode = prompt_mode
        ctx_label = "prompt" if prompt_mode else self._active_context.category
        prompt = self._dictionary.build_whisper_prompt(self._active_context.prompt_hint)

        try:
            self._recorder.start()
        except Exception as exc:
            hint = ""
            if sys.platform == "darwin":
                hint = " (Check System Settings -> Privacy & Security -> Microphone)"
            elif os.name == "nt":
                hint = " (Check Windows Settings -> Privacy & security -> Microphone)"
            print(f"❌ Microphone error: {exc}{hint}", flush=True)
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
        self._prompt_mode = False
        self._hotkey.sync_recording_state(False)
        self._stop_live_thread()
        self._recorder.cancel()
        play_cue("cancel")
        self._indicator.show_cancelled()
        print("🚫 Recording cancelled.", flush=True)
        if self._one_shot:
            time.sleep(0.6)
            self._done_event.set()

    def _finish_one_shot(self, delay_s: float = 1.3) -> None:
        if self._one_shot:
            time.sleep(delay_s)
            self._done_event.set()

    def _handle_stop(self) -> None:
        if not self._recording:
            return

        is_prompt_mode = self._prompt_mode
        self._recording = False
        self._prompt_mode = False
        self._hotkey.sync_recording_state(False)
        self._stop_live_thread()
        audio = self._recorder.stop()
        play_cue("stop")

        ctx = self._active_context
        ctx_label = "prompt" if is_prompt_mode else ctx.category

        if audio.size == 0:
            print("⚠️  No audio captured.", flush=True)
            self._indicator.show_error("No audio captured")
            self._finish_one_shot(1.0)
            return

        print("⏳ Transcribing final…", flush=True)
        self._indicator.show_transcribing(context_label=ctx_label)

        self._transcriber.wait_until_ready()
        prompt = self._dictionary.build_whisper_prompt(ctx.prompt_hint)
        t0 = time.perf_counter()
        try:
            text, language = self._transcriber.transcribe(audio, initial_prompt=prompt)
        except Exception as exc:
            print(f"❌ Transcription error: {exc}", flush=True)
            self._indicator.show_error("Transcription error")
            self._finish_one_shot(1.2)
            return

        if not text:
            print("⚠️  No speech detected.", flush=True)
            self._indicator.show_error("No speech detected")
            self._finish_one_shot(1.0)
            return

        if is_prompt_mode:
            processed, proc_mode = convert_to_prompt(text, context=ctx)
            mode_badge = "PROMPT"
        else:
            processed, proc_mode = process_with_mode(text, context=ctx)
            mode_badge = "AI" if proc_mode == "ai-cleaned" else "LOCAL"
        elapsed = time.perf_counter() - t0
        print(
            f'✅ "{processed.strip()}" ({language}, {proc_mode}, {elapsed:.2f}s)',
            flush=True,
        )

        # Ensure hotkey modifiers are released before simulating paste/typing
        if self._one_shot:
            time.sleep(0.15)
        else:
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
        self._finish_one_shot(1.3)

    def toggle(self, prompt_mode: bool = False) -> None:
        """Toggle recording on/off (used by OS-level shortcut signals)."""
        if self._recording:
            self._event_queue.put("stop")
        else:
            self._event_queue.put("start_prompt" if prompt_mode else "start")

    def start(self) -> None:
        print("🚀 Vpad starting…", flush=True)
        self._sync.start()
        if self._one_shot:
            self._worker_thread.start()
            self._event_queue.put("start_prompt" if self._initial_prompt_mode else "start")
            return

        splash: LoadingSplash | None = None
        if self._open_ui:
            splash = LoadingSplash()
            splash.start("Starting local SQLite workspace…")

        self._local_server = LocalWorkspaceServer(self._db)
        local_url = self._local_server.start()
        write_active_url(config.db_path.parent, local_url)
        print(f"🌐 Local workspace ready at {local_url}", flush=True)

        if splash is not None:
            splash.update(f"Loading Whisper model ({config.model})…")
        self._transcriber.wait_until_ready()

        self._worker_thread.start()
        self._hotkey.start(callback=self._on_hotkey_event)

        if splash is not None:
            splash.update("Ready!")
            splash.close()
        self._indicator.show_ready(config.hotkey, config.prompt_hotkey)
        if self._open_ui:
            open_workspace_window(local_url)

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
        if self._local_server is not None:
            self._local_server.stop()
            self._local_server = None
        try:
            (config.db_path.parent / "vpad.url").unlink(missing_ok=True)
        except Exception:
            pass
        self._sync.stop()
        self._db.close()
        print("👋 Goodbye.", flush=True)


def _acquire_single_instance_lock():
    """Prevent multiple Vpad desktop agents from running simultaneously."""
    lock_path = config.db_path.parent / "vpad.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.touch(exist_ok=True)

    fp = open(lock_path, "r+b")
    try:
        if os.name == "nt":
            fp.seek(0, os.SEEK_END)
            if fp.tell() == 0:
                fp.write(b"\0")
                fp.flush()
            fp.seek(0)
            msvcrt.locking(fp.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fp.close()
        return None

    fp.seek(0)
    fp.write(f"{os.getpid()}\n".encode("ascii"))
    fp.truncate()
    fp.flush()
    return fp


def _release_single_instance_lock(fp) -> None:
    """Release the single-instance lock file cleanly across platforms."""
    if fp is None:
        return
    try:
        if os.name == "nt":
            fp.seek(0)
            msvcrt.locking(fp.fileno(), msvcrt.LK_UNLCK, 1)
    except OSError:
        pass
    try:
        fp.close()
    except OSError:
        pass


def _signal_running_instance(prompt_mode: bool = False) -> bool:
    """Send SIGUSR1 (or SIGUSR2 for Prompt Mode) to an already-running Vpad instance via its PID file (Unix only)."""
    sig = getattr(signal, "SIGUSR2" if prompt_mode else "SIGUSR1", None)
    if sig is None:
        return False
    pid_path = config.db_path.parent / "vpad.pid"
    try:
        pid = int(pid_path.read_text(encoding="utf-8").strip())
        os.kill(pid, sig)
        return True
    except Exception:
        return False


def _print_audio_devices() -> None:
    """Print available audio input devices for troubleshooting VPAD_AUDIO_DEVICE."""
    try:
        import sounddevice as sd

        devices = sd.query_devices()
        default_in = sd.default.device[0] if sd.default.device else None
        print("Available audio input devices:")
        for idx, dev in enumerate(devices):
            if dev.get("max_input_channels", 0) > 0:
                marker = " (default)" if idx == default_in else ""
                print(f"  [{idx}] {dev['name']} (inputs={dev['max_input_channels']}){marker}")
    except Exception as exc:
        print(f"❌ Could not query audio devices: {exc}", file=sys.stderr)
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Vpad desktop voice dictation agent")
    parser.add_argument(
        "--toggle",
        action="store_true",
        help="On-demand mode: start recording and exit after injection, or toggle an active instance (Unix SIGUSR1).",
    )
    parser.add_argument(
        "--prompt",
        action="store_true",
        help="Use Prompt Mode (convert spoken request into a structured AI prompt).",
    )
    parser.add_argument(
        "--list-devices",
        action="store_true",
        help="List available microphone input devices and exit.",
    )
    parser.add_argument(
        "--settings",
        action="store_true",
        help="Open the Vpad Setup & Settings window before starting.",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Start the local server and dictation agent without opening the workspace window.",
    )
    args = parser.parse_args()

    if args.list_devices:
        _print_audio_devices()
        return

    env_path = get_env_file_path()
    restarted_from_settings = False
    if args.settings or (is_frozen() and not env_path.exists()):
        from apps.desktop.settings_ui import show_settings_dialog

        if not show_settings_dialog(first_run=not env_path.exists()):
            return
        restarted_from_settings = True

    lock_fp = _acquire_single_instance_lock()
    if lock_fp is None and restarted_from_settings:
        # Restart any already-running background instance so new settings take effect immediately.
        pid_file = config.db_path.parent / "vpad.pid"
        try:
            old_pid = int(pid_file.read_text(encoding="utf-8").strip())
            os.kill(old_pid, getattr(signal, "SIGTERM", 15))
            for _ in range(20):
                time.sleep(0.15)
                lock_fp = _acquire_single_instance_lock()
                if lock_fp is not None:
                    break
        except Exception:
            pass
    if lock_fp is None:
        if args.toggle and _signal_running_instance(prompt_mode=args.prompt):
            sys.exit(0)
        active_url = read_active_url(config.db_path.parent)
        if active_url and not args.headless and not args.toggle:
            open_workspace_window(active_url)
            sys.exit(0)
        print(
            "⚠️  Another Vpad desktop agent is already running. Exiting duplicate instance.",
            file=sys.stderr,
            flush=True,
        )
        sys.exit(0)

    pid_path = config.db_path.parent / "vpad.pid"
    agent: Agent | None = None

    def _sigterm(_signum, _frame):
        if agent is not None:
            agent.stop()
        pid_path.unlink(missing_ok=True)
        _release_single_instance_lock(lock_fp)
        sys.exit(0)

    def _sigusr1(_signum, _frame):
        if agent is not None:
            agent.toggle(prompt_mode=False)

    def _sigusr2(_signum, _frame):
        if agent is not None:
            agent.toggle(prompt_mode=True)

    # Register signal handlers BEFORE writing vpad.pid or loading Whisper so an early
    # GNOME/on-demand toggle never kills the process with default SIGUSR1/SIGUSR2 action.
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _sigterm)
    if hasattr(signal, "SIGUSR1"):
        signal.signal(signal.SIGUSR1, _sigusr1)
    if hasattr(signal, "SIGUSR2"):
        signal.signal(signal.SIGUSR2, _sigusr2)

    pid_path.write_text(str(os.getpid()), encoding="utf-8")
    agent = Agent(
        one_shot=args.toggle,
        initial_prompt_mode=args.prompt,
        open_ui=not args.headless,
    )
    agent.start()

    try:
        if args.toggle:
            while not agent._done_event.wait(timeout=0.5):
                pass
        else:
            while True:
                time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        agent.stop()
        pid_path.unlink(missing_ok=True)
        _release_single_instance_lock(lock_fp)


if __name__ == "__main__":
    main()
