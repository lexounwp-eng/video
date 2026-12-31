import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from analyze_audio import parse_audio_log


class AudioAnalysisTests(unittest.TestCase):
    def test_parses_silence_and_non_silent_ranges(self):
        log = """[silencedetect] silence_start: 1.000
[silencedetect] silence_end: 2.500 | silence_duration: 1.500
[Parsed_volumedetect] mean_volume: -22.4 dB
[Parsed_volumedetect] max_volume: -1.2 dB
"""
        report = parse_audio_log(log, 5.0)
        self.assertEqual(report["silence_intervals"], [
            {"start": 1.0, "end": 2.5, "duration": 1.5}
        ])
        self.assertEqual(report["non_silent_intervals"], [
            {"start": 0.0, "end": 1.0, "duration": 1.0},
            {"start": 2.5, "end": 5.0, "duration": 2.5},
        ])
        self.assertEqual(report["mean_volume_db"], "-22.4")
        self.assertEqual(report["max_volume_db"], "-1.2")

    def test_handles_leading_and_trailing_silence(self):
        log = """silence_start: 0
silence_end: 1.0
silence_start: 4.0
"""
        report = parse_audio_log(log, 5.0)
        self.assertEqual(report["silence_intervals"][0]["start"], 0)
        self.assertEqual(report["silence_intervals"][1]["end"], 5)
        self.assertEqual(report["non_silent_intervals"], [
            {"start": 1.0, "end": 4.0, "duration": 3.0}
        ])

    def test_handles_no_detected_silence(self):
        report = parse_audio_log("mean_volume: -18.0 dB", 3.0)
        self.assertEqual(report["silence_intervals"], [])
        self.assertEqual(report["non_silent_intervals"], [
            {"start": 0.0, "end": 3.0, "duration": 3.0}
        ])

    def test_rejects_invalid_duration(self):
        with self.assertRaises(ValueError):
            parse_audio_log("", 0)

    def test_rejects_nested_silence_start(self):
        with self.assertRaises(ValueError):
            parse_audio_log("silence_start: 1.0\\nsilence_start: 2.0", 5.0)

    def test_rejects_out_of_order_silence_events(self):
        with self.assertRaises(ValueError):
            parse_audio_log("silence_start: 2.0\\nsilence_end: 1.0", 5.0)

    def test_rejects_non_finite_duration(self):
        with self.assertRaises(ValueError):
            parse_audio_log("", float("nan"))


if __name__ == "__main__":
    unittest.main()
