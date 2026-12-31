import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from analyze_edit_rhythm import compare_rhythm, percentile, summarize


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

    def test_reference_pacing_guidance_is_review_only(self):
        result = compare_rhythm(self.source, self.reference)["pacing_guidance"]
        self.assertEqual(result["reference_shot_duration_seconds"]["q1"], 1.0)
        self.assertEqual(result["reference_shot_duration_seconds"]["q3"], 2.0)
        guidance = result["source_scene_guidance"]
        self.assertEqual(guidance[2]["reference_duration_category"], "longer_than_reference_typical")
        self.assertEqual(guidance[2]["decision"], "REVIEW")
        self.assertTrue(guidance[2]["requires_human_review"])
        self.assertEqual(result["automatic_cuts_applied"], 0)

    def test_percentile_uses_linear_interpolation(self):
        self.assertEqual(percentile([1, 2, 3, 4], 0.25), 1.75)
        self.assertEqual(percentile([4], 0.75), 4)
        with self.assertRaises(ValueError):
            percentile([], 0.5)

    def test_percentile_rejects_invalid_fraction(self):
        for fraction in (True, float("nan"), float("inf"), -0.1, 1.1, "0.5", 10**400):
            with self.subTest(fraction=fraction), self.assertRaises(ValueError):
                percentile([1, 2, 3], fraction)

    def test_percentile_rejects_non_finite_or_non_numeric_values(self):
        for value in (True, float("nan"), float("inf"), "2", 10**400):
            with self.subTest(value=value), self.assertRaises(ValueError):
                percentile([1, value, 3], 0.5)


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

    def test_rejects_non_finite_duration(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(duration=value), self.assertRaises(ValueError):
                summarize({**self.source, "duration_seconds": value}, "source")

    def test_rejects_boolean_or_string_duration(self):
        for value in (True, "8"):
            with self.subTest(duration=value), self.assertRaises(ValueError):
                summarize({**self.source, "duration_seconds": value}, "source")

    def test_rejects_boolean_or_string_scene_boundaries(self):
        for start, end in ((False, 2), (0, "3")):
            bad = {**self.source, "scenes": [{"start": start, "end": end}]}
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                summarize(bad, "source")

    def test_rejects_numeric_values_that_overflow_float_conversion(self):
        for field, value in (("duration_seconds", 10**400),):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "finite positive duration"):
                summarize({**self.source, field: value}, "source")
        for field in ("start", "end"):
            scene = {"start": 0, "end": 8}
            scene[field] = 10**400
            bad = {**self.source, "scenes": [scene]}
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "finite numeric"):
                summarize(bad, "source")

    def test_rejects_non_object_scene(self):
        bad = {**self.source, "scenes": [None]}
        with self.assertRaisesRegex(ValueError, "must be an object"):
            summarize(bad, "source")

    def test_rejects_non_finite_scene_boundaries(self):
        for start, end in ((float("nan"), 2), (0, float("inf")), (float("-inf"), 2)):
            bad = {**self.source, "scenes": [{"start": start, "end": end}]}
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                summarize(bad, "source")



if __name__ == "__main__":
    unittest.main()
