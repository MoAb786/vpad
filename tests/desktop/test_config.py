import unittest
import os
from apps.desktop.config import Config


class TestConfig(unittest.TestCase):
    def test_defaults(self):
        orig = {k: os.environ.pop(k, None) for k in ("VPAD_MODEL", "VOICEFLOW_MODEL", "VPAD_HOTKEY", "VOICEFLOW_HOTKEY")}
        try:
            cfg = Config()
            self.assertEqual(cfg.model, "tiny.en")
            self.assertEqual(cfg.hotkey, "ctrl+space")
            self.assertEqual(cfg.language, "auto")
            self.assertIsNone(cfg.audio_device)
            self.assertEqual(cfg.sync_interval, 30)
        finally:
            for k, v in orig.items():
                if v is not None:
                    os.environ[k] = v

    def test_cloud_enabled_false(self):
        cfg = Config()
        cfg.supabase_url = ""
        cfg.supabase_anon_key = ""
        self.assertFalse(cfg.cloud_enabled)

    def test_cloud_enabled_true(self):
        cfg = Config()
        cfg.supabase_url = "https://example.supabase.co"
        cfg.supabase_anon_key = "test-key"
        self.assertTrue(cfg.cloud_enabled)

    def test_env_override(self):
        orig_model = os.environ.get("VPAD_MODEL")
        orig_hotkey = os.environ.get("VPAD_HOTKEY")
        try:
            os.environ["VPAD_MODEL"] = "base"
            os.environ["VPAD_HOTKEY"] = "ctrl+alt+v"
            cfg = Config()
            self.assertEqual(cfg.model, "base")
            self.assertEqual(cfg.hotkey, "ctrl+alt+v")
        finally:
            if orig_model is not None:
                os.environ["VPAD_MODEL"] = orig_model
            else:
                os.environ.pop("VPAD_MODEL", None)
            if orig_hotkey is not None:
                os.environ["VPAD_HOTKEY"] = orig_hotkey
            else:
                os.environ.pop("VPAD_HOTKEY", None)


if __name__ == "__main__":
    unittest.main()
