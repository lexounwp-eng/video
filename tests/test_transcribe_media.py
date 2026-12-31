import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from transcribe_media import srt_time


class TranscriptionTests(unittest.TestCase):
    def test_srt_time_formats_hours_minutes_seconds_and_milliseconds(self):
        self.assertEqual(srt_time(3661.234), "01:01:01,234")

    def test_srt_time_rounds_milliseconds(self):
        self.assertEqual(srt_time(1.9996), "00:00:02,000")

    def test_srt_time_clamps_negative_values(self):
        self.assertEqual(srt_time(-2), "00:00:00,000")


if __name__ == "__main__":
    unittest.main()
