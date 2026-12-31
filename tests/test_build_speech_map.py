import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_speech_map import build_speech_map


class SpeechMapTests(unittest.TestCase):
    def setUp(self):
        self.transcript = {"source_file": "source.mp4", "segments": [
            {"id": 1, "start": 1.0, "end": 2.0, "text": "سلام"},
            {"id": 2, "start": 2.1, "end": 3.0, "text": "دنیا"},
            {"id": 3, "start": 4.0, "end": 5.0, "text": "خوبی"},
        ]}
        self.audio = {"duration_seconds": 7.0, "silence_intervals": [
            {"start": 0.0, "end": 0.8},
            {"start": 3.1, "end": 3.8},
            {"start": 5.2, "end": 7.0},
        ]}

    def test_merges_adjacent_transcript_cues_and_finds_pauses(self):
        report = build_speech_map(self.transcript, self.audio, 7.0)
        self.assertEqual(len(report["speech_intervals"]), 2)
        self.assertEqual(report["speech_intervals"][0]["transcript_cue_ids"], [1, 2])
        self.assertEqual(len(report["pause_candidates"]), 3)
        self.assertEqual(report["pause_candidates"][1]["silence_overlap_seconds"], 0.7)
        self.assertIn("not a neural VAD", report["method"])

    def test_keeps_separate_cues_when_gap_exceeds_merge_threshold(self):
        report = build_speech_map(self.transcript, self.audio, 7.0, merge_gap=0.05)
        self.assertEqual(len(report["speech_intervals"]), 3)

    def test_rejects_mismatched_audio_duration(self):
        with self.assertRaises(ValueError):
            build_speech_map(self.transcript, {**self.audio, "duration_seconds": 8}, 7)

    def test_rejects_invalid_cue_timing(self):
        bad = {"segments": [{"start": 2, "end": 1}]}
        with self.assertRaises(ValueError):
            build_speech_map(bad, self.audio, 7)

    def test_rejects_invalid_or_duplicate_transcript_segment_ids(self):
        for invalid_id in (-1, True, [], "  "):
            with self.subTest(invalid_id=invalid_id):
                bad = {"segments": [{**self.transcript["segments"][0], "id": invalid_id}]}
                with self.assertRaisesRegex(ValueError, "invalid segment ID"):
                    build_speech_map(bad, self.audio, 7)
        bad = {"segments": [
            self.transcript["segments"][0],
            {**self.transcript["segments"][1], "id": 1},
        ]}
        with self.assertRaisesRegex(ValueError, "must be unique"):
            build_speech_map(bad, self.audio, 7)

    def test_accepts_zero_based_and_string_transcript_ids(self):
        transcript = {"segments": [
            {**self.transcript["segments"][0], "id": 0},
            {**self.transcript["segments"][1], "id": "custom-cue"},
        ]}
        report = build_speech_map(transcript, self.audio, 7)
        self.assertEqual(report["speech_intervals"][0]["transcript_cue_ids"],
                         [0, "custom-cue"])

    def test_rejects_non_string_transcript_text(self):
        for value in (None, 123, [], {}):
            with self.subTest(value=value):
                transcript = {"segments": [{**self.transcript["segments"][0], "text": value}]}
                with self.assertRaisesRegex(ValueError, "invalid text"):
                    build_speech_map(transcript, self.audio, 7)

    def test_accepts_missing_transcript_text_as_empty(self):
        transcript = {"segments": [{"start": 1.0, "end": 2.0}]}
        report = build_speech_map(transcript, self.audio, 7)
        self.assertEqual(report["speech_intervals"][0]["text"], "")

    def test_clips_rounding_tolerance_at_source_end_without_reversed_intervals(self):
        audio = {**self.audio, "silence_intervals": [
            {"start": 7.02, "end": 7.04}
        ]}
        report = build_speech_map(self.transcript, audio, 7.0)
        self.assertTrue(all(
            overlap["end"] > overlap["start"]
            for pause in report["pause_candidates"]
            for overlap in pause["detected_audio_silence"]
        ))
        self.assertTrue(all(
            overlap["start"] >= 0 and overlap["end"] <= 7.0
            for pause in report["pause_candidates"]
            for overlap in pause["detected_audio_silence"]
        ))

    def test_rejects_overlapping_silence_intervals(self):
        audio = {**self.audio, "silence_intervals": [
            {"start": 1, "end": 2}, {"start": 1.5, "end": 3}
        ]}
        with self.assertRaises(ValueError):
            build_speech_map(self.transcript, audio, 7)

    def test_rejects_boolean_and_oversized_numeric_inputs(self):
        for value in (True, 10 ** 1000):
            with self.subTest(value_type=type(value).__name__), self.assertRaises(ValueError):
                build_speech_map(self.transcript, self.audio, value)
        transcript = {"segments": [{"start": 10 ** 1000, "end": 2}]}
        with self.assertRaisesRegex(ValueError, "invalid timing"):
            build_speech_map(transcript, self.audio, 7.0)
        audio = {**self.audio, "silence_intervals": [
            {"start": 1, "end": 10 ** 1000}]}
        with self.assertRaisesRegex(ValueError, "invalid timing"):
            build_speech_map(self.transcript, audio, 7.0)


    def test_rejects_boolean_and_oversized_thresholds(self):
        for field in ("merge_gap", "pause_min"):
            for value in (True, False, 10 ** 1000):
                kwargs = {field: value}
                with self.subTest(field=field, value_type=type(value).__name__), self.assertRaisesRegex(ValueError, field):
                    build_speech_map(self.transcript, self.audio, 7.0, **kwargs)

    def test_rejects_non_finite_duration(self):
        with self.assertRaises(ValueError):
            build_speech_map(self.transcript, self.audio, float("nan"))

    def test_reports_audio_free_source_without_claiming_silence_detection(self):
        audio = {"duration_seconds": 7.0, "has_audio": False, "silence_intervals": []}
        report = build_speech_map(self.transcript, audio, 7.0)
        self.assertFalse(report["has_audio"])
        self.assertTrue(all(pause["silence_overlap_seconds"] == 0 for pause in report["pause_candidates"]))

    def test_rejects_non_boolean_audio_presence(self):
        audio = {**self.audio, "has_audio": "false"}
        with self.assertRaisesRegex(ValueError, "has_audio must be a boolean"):
            build_speech_map(self.transcript, audio, 7.0)

    def test_rejects_silence_intervals_in_audio_free_report(self):
        audio = {"duration_seconds": 7.0, "has_audio": False,
                 "silence_intervals": [{"start": 1.0, "end": 2.0}]}
        with self.assertRaisesRegex(ValueError, "Audio-free reports"):
            build_speech_map(self.transcript, audio, 7.0)

    def test_rejects_non_object_reports(self):
        with self.assertRaisesRegex(ValueError, "Transcript report"):
            build_speech_map([], self.audio, 7.0)
        with self.assertRaisesRegex(ValueError, "Audio report"):
            build_speech_map(self.transcript, [], 7.0)


if __name__ == "__main__":
    unittest.main()
