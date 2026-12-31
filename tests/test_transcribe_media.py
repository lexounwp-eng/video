import sys
from types import SimpleNamespace
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from transcribe_media import srt_time, load_whisper_model


class TranscriptionTests(unittest.TestCase):
    def test_load_whisper_model_uses_workspace_model_directory(self):
        calls = []
        fake_whisper = SimpleNamespace(load_model=lambda name, download_root: calls.append((name, download_root)) or "model")
        workspace = Path("workspace-root")
        self.assertEqual(load_whisper_model(fake_whisper, "small", workspace), "model")
        self.assertEqual(calls, [("small", str(workspace / "models" / "whisper"))])

    def test_srt_time_formats_hours_minutes_seconds_and_milliseconds(self):
        self.assertEqual(srt_time(3661.234), "01:01:01,234")

    def test_srt_time_rounds_milliseconds(self):
        self.assertEqual(srt_time(1.9996), "00:00:02,000")

    def test_srt_time_rejects_negative_and_non_finite_values(self):
        for value in (-2, float("nan"), float("inf"), -float("inf"), True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                srt_time(value)


if __name__ == "__main__":
    unittest.main()
