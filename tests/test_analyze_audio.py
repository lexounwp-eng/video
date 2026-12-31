import sys
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from analyze_audio import analyze_audio, parse_audio_log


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

    def test_rejects_boolean_and_oversized_integer_duration(self):
        for duration in (True, 10 ** 1000):
            with self.subTest(duration_type=type(duration).__name__), self.assertRaises(ValueError):
                parse_audio_log("", duration)

    def test_rejects_boolean_and_oversized_integer_analysis_values(self):
        cases = (
            (True, 0.35, 4.0),
            (-35.0, True, 4.0),
            (-35.0, 0.35, True),
            (10 ** 1000, 0.35, 4.0),
            (-35.0, 10 ** 1000, 4.0),
            (-35.0, 0.35, 10 ** 1000),
        )
        for noise_db, min_silence, duration in cases:
            with self.subTest(noise_db_type=type(noise_db).__name__,
                              min_silence_type=type(min_silence).__name__,
                              duration_type=type(duration).__name__):
                with self.assertRaises(ValueError):
                    analyze_audio(Path("source.mp4"), duration, noise_db, min_silence)

    def test_rejects_non_finite_analysis_thresholds(self):
        for noise_db, min_silence in (
            (float("nan"), 0.35), (float("inf"), 0.35),
            (-35.0, float("nan")), (-35.0, float("inf")),
        ):
            with self.subTest(noise_db=noise_db, min_silence=min_silence):
                with self.assertRaises(ValueError):
                    analyze_audio(Path("source.mp4"), 4.0, noise_db, min_silence)

    def test_rejects_out_of_range_analysis_thresholds(self):
        for noise_db, min_silence in ((1.0, 0.35), (-35.0, 0.0), (-35.0, -1.0)):
            with self.subTest(noise_db=noise_db, min_silence=min_silence):
                with self.assertRaises(ValueError):
                    analyze_audio(Path("source.mp4"), 4.0, noise_db, min_silence)

    @patch("analyze_audio.subprocess.run")
    def test_returns_clean_no_audio_report_when_ffprobe_finds_no_audio_stream(self, run):
        run.return_value = SimpleNamespace(returncode=0, stdout="", stderr="")
        report = analyze_audio(Path("silent.mp4"), 4.0, -35.0, 0.35)
        self.assertFalse(report["has_audio"])
        self.assertEqual(report["duration_seconds"], 4.0)
        self.assertEqual(report["silence_intervals"], [])
        self.assertEqual(report["non_silent_intervals"], [])
        self.assertEqual(run.call_count, 1)
        self.assertIn("-select_streams", run.call_args.args[0])

    @patch("analyze_audio.subprocess.run")
    def test_does_not_hide_ffmpeg_failure_for_media_with_audio(self, run):
        run.side_effect = [
            SimpleNamespace(returncode=0, stdout="1\\n", stderr=""),
            SimpleNamespace(returncode=1, stdout="", stderr="decoder failed"),
        ]
        with self.assertRaisesRegex(RuntimeError, "decoder failed"):
            analyze_audio(Path("broken-audio.mp4"), 4.0, -35.0, 0.35)

    @patch("analyze_audio.subprocess.run")
    def test_rejects_ffprobe_audio_stream_detection_failure(self, run):
        run.return_value = SimpleNamespace(returncode=1, stdout="", stderr="probe failed")
        with self.assertRaisesRegex(RuntimeError, "probe failed"):
            analyze_audio(Path("unreadable.mp4"), 4.0, -35.0, 0.35)


if __name__ == "__main__":
    unittest.main()
