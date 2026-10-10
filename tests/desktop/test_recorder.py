import unittest
from unittest.mock import patch
import numpy as np
from apps.desktop.recorder import Recorder


class TestRecorder(unittest.TestCase):
    def test_stop_without_start_returns_empty(self):
        rec = Recorder()
        result = rec.stop()
        self.assertEqual(result.size, 0)

    def test_stop_after_start_returns_array(self):
        """Mock sounddevice so no real hardware is needed."""
        with patch("apps.desktop.recorder.sd.InputStream") as mock_stream:
            instance = mock_stream.return_value
            instance.start.return_value = None
            instance.stop.return_value = None
            instance.close.return_value = None

            rec = Recorder()
            rec.start()

            # Simulate audio chunks arriving via callback
            fake_chunk = np.ones((1024, 1), dtype="float32") * 0.1
            rec._callback(fake_chunk, 1024, None, None)
            rec._callback(fake_chunk, 1024, None, None)

            audio = rec.stop()
            self.assertEqual(audio.dtype, np.float32)
            self.assertEqual(audio.size, 1024 * 2)


if __name__ == "__main__":
    unittest.main()
