import sys
import unittest
from unittest.mock import MagicMock, patch
import numpy as np

# Ensure faster_whisper module can be imported in tests even if not installed in env
if "faster_whisper" not in sys.modules:
    mock_fw = MagicMock()
    sys.modules["faster_whisper"] = mock_fw


class TestTranscriber(unittest.TestCase):
    def test_transcribe_joins_segments(self):
        with patch("apps.desktop.transcriber.WhisperModel") as mock_model:
            mock_instance = mock_model.return_value
            seg1, seg2 = MagicMock(text="Hello"), MagicMock(text="world")
            mock_info = MagicMock(language="en")
            mock_instance.transcribe.return_value = ([seg1, seg2], mock_info)

            from apps.desktop.transcriber import Transcriber

            t = Transcriber()
            t._model = mock_instance
            t._ready.set()

            text, lang = t.transcribe(np.zeros(16000, dtype="float32"))
            self.assertEqual(text, "Hello world")
            self.assertEqual(lang, "en")

    def test_transcribe_empty_returns_empty(self):
        with patch("apps.desktop.transcriber.WhisperModel") as mock_model:
            mock_instance = mock_model.return_value
            mock_info = MagicMock(language="en")
            mock_instance.transcribe.return_value = ([], mock_info)

            from apps.desktop.transcriber import Transcriber

            t = Transcriber()
            t._model = mock_instance
            t._ready.set()

            text, _ = t.transcribe(np.zeros(16000, dtype="float32"))
            self.assertEqual(text, "")


if __name__ == "__main__":
    unittest.main()
