import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from analyze_edit_rhythm import compare_rhythm, summarize


class EditRhythmTests(unittest.TestCase):
    def setUp(self):
        self.source = {
            "source_file": "source.mp4",
            "duration_seconds": 8,
            "scenes": [
                {"start": 0, "end": 1},
                {"start": 1, "end": 3},
                {"start": 3, "end": 8},
            ],
        }
        self.reference = {
            "source_file": "reference.mp4",
            "duration_seconds": 6,
            "scenes": [
                {"start": 0, "end": 2},
                {"start": 2, "end": 3},
                {"start": 3, "end": 4},
                {"start": 4, "end": 6},
            ],
        }

    def test_summarizes_shot_lengths_and_cut_rate(self):
        result = summarize(self.source, "source")
        self.assertEqual(result["scene_count"], 3)
        self.assertEqual(result["cuts_per_minute"], 15.0)
        self.assertEqual(result["average_shot_seconds"], round(8 / 3, 3))
        self.assertEqual(result["shot_length_buckets"]["under_1s"], 0)
        self.assertEqual(result["shot_length_buckets"]["1_to_2s"], 1)

    def test_compares_source_and_reference(self):
        result = compare_rhythm(self.source, self.reference)
        self.assertEqual(result["source"]["scene_count"], 3)
        self.assertEqual(result["reference"]["scene_count"], 4)
        self.assertEqual(result["difference"]["cuts_per_minute"], -15.0)
        self.assertIn("limitations", result)

    def test_rejects_gap(self):
        bad = {**self.source, "scenes": [
            {"start": 0, "end": 2},
            {"start": 3, "end": 8},
        ]}
        with self.assertRaises(ValueError):
            summarize(bad, "source")

    def test_rejects_timeline_not_covering_duration(self):
        bad = {**self.source, "scenes": [{"start": 0, "end": 7}]}
        with self.assertRaises(ValueError):
            summarize(bad, "source")

    def test_rejects_invalid_scene(self):
        bad = {**self.source, "scenes": [{"start": 0, "end": 9}]}
        with self.assertRaises(ValueError):
            summarize(bad, "source")
\n    def test_rejects_non_finite_duration(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(duration=value), self.assertRaises(ValueError):
                summarize({**self.source, "duration_seconds": value}, "source")

    def test_rejects_non_finite_scene_boundaries(self):
        for start, end in ((float("nan"), 2), (0, float("inf")), (float("-inf"), 2)):
            bad = {**self.source, "scenes": [{"start": start, "end": end}]}
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                summarize(bad, "source")



if __name__ == "__main__":
    unittest.main()
