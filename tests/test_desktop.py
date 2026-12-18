from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from apps.desktop.context import AppContext, classify_app
from apps.desktop.database import Database
from apps.desktop.dictionary import PersonalDictionary
from apps.desktop.hotkey import HotkeyStateMachine, parse_hotkey
from apps.desktop.injector import inject
from apps.desktop.processor import deterministic_process, process_with_mode
from apps.desktop.recorder import Recorder
from apps.desktop.sync import SyncWorker
from apps.desktop.transcriber import _is_hallucination, normalize_speech_audio


class TestContext(unittest.TestCase):
    def test_classify_terminal_and_code_and_web(self):
        self.assertEqual(classify_app("Gnome-terminal", "bash"), "terminal")
        self.assertEqual(classify_app("kitty", "nvim"), "terminal")
        self.assertEqual(classify_app("Code", "main.py - vpad"), "code")
        self.assertEqual(classify_app("google-chrome", "Inbox - Gmail"), "email")
        self.assertEqual(classify_app("google-chrome", "General - Slack"), "chat")
        self.assertEqual(classify_app("google-chrome", "Product Spec - Notion"), "notes")

    def test_classify_windows_and_macos_apps(self):
        self.assertEqual(classify_app("WindowsTerminal", "PowerShell"), "terminal")
        self.assertEqual(classify_app("notepad", "notes.txt - Notepad"), "notes")
        self.assertEqual(classify_app("notepad++", "script.py"), "code")
        self.assertEqual(classify_app("msedge", "GitHub - MoAb786/vpad"), "code")
        self.assertEqual(classify_app("Terminal com.apple.terminal", ""), "terminal")
        self.assertEqual(classify_app("iTerm2 com.googlecode.iterm2", ""), "terminal")
        self.assertEqual(classify_app("TextEdit com.apple.textedit", ""), "notes")
        self.assertEqual(classify_app("Safari com.apple.safari", ""), "browser")
        self.assertEqual(classify_app("Xcode com.apple.dt.xcode", ""), "code")


class TestDictionaryAndProcessor(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dict_path = Path(self._tmp.name) / "dictionary.json"
        self.dict_path.write_text(
            json.dumps(
                {
                    "vocabulary": ["Vpad", "Supabase", "FastAPI", "Wispr Flow"],
                    "replacements": {
                        "v pad": "Vpad",
                        "super base": "Supabase",
                        "whisper flow": "Wispr Flow",
                    },
                    "snippets": {
                        "my email": "abdullah@example.com",
                    },
                }
            ),
            encoding="utf-8",
        )
        self.dic = PersonalDictionary(path=self.dict_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_filler_and_stutter_removal(self):
        out = deterministic_process(
            "um, I I think we should, uh, ship the the v pad update today",
            dictionary=self.dic,
        )
        self.assertEqual(out, "I think we should ship the Vpad update today")

    def test_backtracking_scratch_that(self):
        out = deterministic_process(
            "Let's meet at 2pm. Scratch that, let's meet at 3pm.",
            dictionary=self.dic,
        )
        self.assertEqual(out, "Let's meet at 3pm.")

    def test_backtracking_inline_correction(self):
        out = deterministic_process(
            "Send the report to John, wait no, Sarah",
            dictionary=self.dic,
        )
        self.assertEqual(out, "Send the report to Sarah")

    def test_spoken_commands_and_snippets(self):
        out = deterministic_process(
            "hello world new line bullet point check super base question mark",
            dictionary=self.dic,
        )
        self.assertEqual(out, "Hello world\n- check Supabase?")

        snip = deterministic_process("my email.", dictionary=self.dic)
        self.assertEqual(snip, "abdullah@example.com")

    def test_terminal_context_preserves_cli_command(self):
        ctx = AppContext(app_name="Alacritty", category="terminal")
        out = deterministic_process("git status.", context=ctx, dictionary=self.dic)
        self.assertEqual(out, "git status")

    def test_process_with_mode_falls_back_cleanly_to_local(self):
        with patch("apps.desktop.processor._ai_cleanup", return_value=None):
            text, mode = process_with_mode("um hello world")
        self.assertEqual(mode, "local")
        self.assertTrue(text.startswith("Hello world"))


class TestHotkeyStateMachine(unittest.TestCase):
    def test_parse_hotkey(self):
        self.assertEqual(parse_hotkey("<ctrl>+<space>"), {"ctrl", "space"})
        self.assertEqual(parse_hotkey("ctrl+alt+v"), {"ctrl", "alt", "v"})
        self.assertEqual(parse_hotkey("option+space"), {"alt", "space"})
        self.assertEqual(parse_hotkey("command+shift+space"), {"super", "shift", "space"})

    def test_hybrid_tap_toggles_and_esc_cancels(self):
        sm = HotkeyStateMachine({"ctrl", "space"}, mode="hybrid", hold_threshold_ms=300)
        # Press & quick release (100ms) -> stays recording (latched toggle)
        self.assertIsNone(sm.on_key_press("ctrl", now=1.00))
        self.assertEqual(sm.on_key_press("space", now=1.02), "start")
        self.assertIsNone(sm.on_key_release("space", now=1.12))
        self.assertIsNone(sm.on_key_release("ctrl", now=1.14))
        self.assertTrue(sm.recording)

        # Esc cancels while recording
        self.assertEqual(sm.on_key_press("esc", now=1.50), "cancel")
        self.assertFalse(sm.recording)

    def test_hybrid_hold_stops_on_release(self):
        sm = HotkeyStateMachine({"ctrl", "space"}, mode="hybrid", hold_threshold_ms=300)
        self.assertIsNone(sm.on_key_press("ctrl", now=1.00))
        self.assertEqual(sm.on_key_press("space", now=1.01), "start")
        # Held 600ms >= 300ms -> release emits stop
        self.assertEqual(sm.on_key_release("space", now=1.65), "stop")
        self.assertFalse(sm.recording)


class TestRecorderAndTranscriberHelpers(unittest.TestCase):
    def test_recorder_non_destructive_peek_preserves_order(self):
        rec = Recorder()
        rec.is_recording = True
        c1 = np.ones((512, 1), dtype=np.float32) * 0.1
        c2 = np.ones((512, 1), dtype=np.float32) * 0.2
        c3 = np.ones((512, 1), dtype=np.float32) * 0.3
        rec._callback(c1, 512, None, None)
        rec._callback(c2, 512, None, None)
        snap = rec.peek_audio()
        self.assertEqual(snap.size, 1024)
        self.assertAlmostEqual(float(snap[0]), 0.1, places=4)
        self.assertAlmostEqual(float(snap[-1]), 0.2, places=4)

        rec._callback(c3, 512, None, None)
        tail = rec.peek_audio(last_seconds=512 / 16000)
        self.assertEqual(tail.size, 512)
        self.assertAlmostEqual(float(tail[0]), 0.3, places=4)

        full = rec.stop()
        self.assertEqual(full.size, 1536)
        self.assertAlmostEqual(float(full[0]), 0.1, places=4)
        self.assertAlmostEqual(float(full[-1]), 0.3, places=4)

    def test_normalize_speech_noise_gate(self):
        silence = np.ones(1600, dtype=np.float32) * 0.0005
        _, has_speech = normalize_speech_audio(silence)
        self.assertFalse(has_speech)

        quiet_speech = np.sin(np.linspace(0, 40, 1600, dtype=np.float32)) * 0.02
        norm, has_speech2 = normalize_speech_audio(quiet_speech)
        self.assertTrue(has_speech2)
        self.assertLessEqual(float(np.max(np.abs(norm))), 0.96)
        self.assertTrue(_is_hallucination("Thank you.", 0.005))
        self.assertFalse(_is_hallucination("Deploy the API", 0.05))


class TestDatabaseThreadSafety(unittest.TestCase):
    def test_concurrent_writes_and_remote_upsert(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "test.db")
            errors: list[Exception] = []

            def writer(idx: int) -> None:
                try:
                    for j in range(10):
                        db.save_transcription(f"note {idx}-{j}", language="en", processing_mode="ai-cleaned")
                except Exception as exc:
                    errors.append(exc)

            threads = [threading.Thread(target=writer, args=(i,)) for i in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            self.assertEqual(errors, [])
            rows = db.recent(limit=50)
            self.assertEqual(len(rows), 40)
            self.assertEqual(rows[0]["processing_mode"], "ai-cleaned")

            inserted = db.upsert_remote_transcription(
                row_id="11111111-1111-1111-1111-111111111111",
                text="Remote note",
                language="en",
                created_at="2026-10-10T00:00:00+00:00",
                updated_at="2026-10-10T00:00:00+00:00",
            )
            self.assertTrue(inserted)
            db.close()


class TestInjector(unittest.TestCase):
    def test_clipboard_injection_restores_clipboard_and_uses_terminal_chord(self):
        ctx = AppContext(app_name="kitty", category="terminal")
        written: list[str] = []
        pasted: list[bool] = []

        with (
            patch("apps.desktop.injector._read_clipboard", return_value=("prev", True)),
            patch("apps.desktop.injector._write_clipboard", side_effect=lambda t: written.append(t) or True),
            patch("apps.desktop.injector._trigger_paste", side_effect=lambda term: pasted.append(term) or True),
        ):
            inject("git status ", context=ctx)

        self.assertEqual(written, ["git status ", "prev"])
        self.assertEqual(pasted, [True])


class TestCloudflareKVSync(unittest.TestCase):
    def test_sync_cloudflare_kv_pushes_and_reconciles(self):
        import io

        class _FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "sync.db")
            local_id = db.save_transcription("Hello Cloudflare KV", language="en", processing_mode="local")
            worker = SyncWorker(db)

            remote_payload = {
                "transcriptions": [
                    {
                        "id": local_id,
                        "text": "Hello Cloudflare KV",
                        "language": "en",
                        "created_at": "2026-11-26T00:00:00+00:00",
                        "updated_at": "2026-11-26T00:00:00+00:00",
                    },
                    {
                        "id": "22222222-2222-2222-2222-222222222222",
                        "text": "From remote KV",
                        "language": "en",
                        "created_at": "2026-11-26T00:01:00+00:00",
                        "updated_at": "2026-11-26T00:01:00+00:00",
                    },
                ],
                "deleted_ids": [],
            }

            with (
                patch("apps.desktop.sync.config.cloud_url", "https://example.workers.dev"),
                patch("apps.desktop.sync.config.sync_token", "secret-token"),
                patch("urllib.request.urlopen", return_value=_FakeResp(json.dumps(remote_payload).encode("utf-8"))),
            ):
                worker._sync_cloudflare_kv()

            self.assertEqual(db.get_pending(), [])
            rows = db.recent(limit=10)
            self.assertEqual(len(rows), 2)
            texts = {r["text"] for r in rows}
            self.assertEqual(texts, {"Hello Cloudflare KV", "From remote KV"})
            db.close()


class TestCrossPlatformHelpers(unittest.TestCase):
    def test_default_hotkey_per_platform(self):
        from apps.desktop.config import _default_hotkey

        with patch("apps.desktop.config.sys.platform", "darwin"):
            self.assertEqual(_default_hotkey(), "ctrl+shift+space")
        with patch("apps.desktop.config.sys.platform", "win32"):
            self.assertEqual(_default_hotkey(), "ctrl+space")
        with patch("apps.desktop.config.sys.platform", "linux"):
            self.assertEqual(_default_hotkey(), "ctrl+space")

    def test_safe_migration_preserves_legacy_and_existing_target(self):
        from apps.desktop.config import _migrate_if_needed

        with tempfile.TemporaryDirectory() as tmp:
            legacy = Path(tmp) / "legacy" / "vpad.db"
            target = Path(tmp) / "target" / "vpad.db"
            legacy.parent.mkdir(parents=True)
            legacy.write_text("legacy-data", encoding="utf-8")

            chosen = _migrate_if_needed(legacy, target)
            self.assertEqual(chosen, target)
            self.assertEqual(target.read_text(encoding="utf-8"), "legacy-data")
            self.assertTrue(legacy.exists())

            # Existing target is never overwritten
            legacy.write_text("newer-legacy", encoding="utf-8")
            target.write_text("existing-target", encoding="utf-8")
            _migrate_if_needed(legacy, target)
            self.assertEqual(target.read_text(encoding="utf-8"), "existing-target")

    def test_single_instance_lock_prevents_duplicate(self):
        from apps.desktop.main import (
            _acquire_single_instance_lock,
            _release_single_instance_lock,
            _signal_running_instance,
        )

        with tempfile.TemporaryDirectory() as tmp:
            db_file = Path(tmp) / "vpad.db"
            with patch("apps.desktop.main.config.db_path", db_file):
                fp1 = _acquire_single_instance_lock()
                self.assertIsNotNone(fp1)
                fp2 = _acquire_single_instance_lock()
                self.assertIsNone(fp2)
                _release_single_instance_lock(fp1)

                # After release, lock can be acquired again
                fp3 = _acquire_single_instance_lock()
                self.assertIsNotNone(fp3)
                _release_single_instance_lock(fp3)

                # Missing SIGUSR1 returns False cleanly (Windows behavior)
                with patch("apps.desktop.main.hasattr", return_value=False):
                    self.assertFalse(_signal_running_instance())

    def test_macos_and_windows_paste_modifiers(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from apps.desktop.injector import _trigger_paste

        fake_kb = MagicMock()
        fake_kb.pressed.return_value.__enter__ = lambda s: None
        fake_kb.pressed.return_value.__exit__ = lambda s, *a: None
        fake_key = SimpleNamespace(cmd="CMD", ctrl="CTRL", shift="SHIFT")

        with (
            patch("apps.desktop.injector.sys.platform", "darwin"),
            patch("apps.desktop.injector._get_keyboard", return_value=fake_kb),
            patch.dict("sys.modules", {"pynput.keyboard": SimpleNamespace(Key=fake_key)}),
        ):
            self.assertTrue(_trigger_paste(is_terminal=True))
            fake_kb.pressed.assert_called_with("CMD")

        fake_kb.reset_mock()
        with (
            patch("apps.desktop.injector.sys.platform", "win32"),
            patch("apps.desktop.injector.os.name", "nt"),
            patch("apps.desktop.injector._get_keyboard", return_value=fake_kb),
            patch.dict("sys.modules", {"pynput.keyboard": SimpleNamespace(Key=fake_key)}),
        ):
            self.assertTrue(_trigger_paste(is_terminal=False))
            fake_kb.pressed.assert_called_with("CTRL")

    def test_convert_to_prompt_local_and_fallback(self):
        from apps.desktop.processor import convert_to_prompt

        out, mode = convert_to_prompt(
            "um hey can you build a python script to parse csv files. Keep it fast. Add unit tests.",
            use_ai=False,
        )
        self.assertEqual(mode, "local-prompt")
        self.assertIn("Task: Build a python script to parse csv files.", out)
        self.assertIn("Requirements:", out)
        self.assertIn("- Keep it fast", out)
        self.assertIn("- Add unit tests", out)


if __name__ == "__main__":
    unittest.main()
