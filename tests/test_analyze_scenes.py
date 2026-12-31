import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from analyze_scenes import build_scenes, parse_scene_timestamps


class SceneAnalysisTests(unittest.TestCase):
    def test_parses_and_filters_scene_timestamps(self):
        log = "pts_time:1.000 pts_time:1.400 pts_time:3.250 pts_time:9.000"
        self.assertEqual(parse_scene_timestamps(log, duration=8.0, min_gap=0.8), [1.0, 3.25])

    def test_ignores_zero_negative_and_out_of_range_timestamps(self):
        log = "pts_time:0.000 pts_time:-1.000 pts_time:4.000 pts_time:12.000"
        self.assertEqual(parse_scene_timestamps(log, duration=10.0), [4.0])

    def test_builds_contiguous_scene_ranges(self):
        scenes = build_scenes(10.0, [2.5, 6.0])
        self.assertEqual(
            [(scene["start"], scene["end"]) for scene in scenes],
            [(0.0, 2.5), (2.5, 6.0), (6.0, 10.0)],
        )
        self.assertEqual([scene["duration"] for scene in scenes], [2.5, 3.5, 4.0])

    def test_no_detected_cuts_returns_one_full_length_scene(self):
        self.assertEqual(build_scenes(5.0, []), [
            {"scene": 1, "start": 0.0, "end": 5.0, "duration": 5.0}
        ])

    def test_rejects_non_finite_duration_and_gap(self):
        for duration in (float("nan"), float("inf"), float("-inf"), 0):
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                parse_scene_timestamps("", duration)
        with self.assertRaises(ValueError):
            parse_scene_timestamps("", 5, float("nan"))

    def test_rejects_non_finite_or_out_of_range_boundaries(self):
        for boundary in (float("nan"), float("inf"), -1, 5):
            with self.subTest(boundary=boundary), self.assertRaises(ValueError):
                build_scenes(5, [boundary])

    def test_ignores_timestamp_values_that_overflow_float_conversion(self):
        log = "pts_time:" + ("9" * 1000) + "\npts_time:1.25"
        self.assertEqual(parse_scene_timestamps(log, 5, 0), [1.25])

    def test_rejects_boolean_and_oversized_integer_timing(self):
        for duration in (True, 10 ** 1000):
            with self.subTest(duration_type=type(duration).__name__), self.assertRaises(ValueError):
                parse_scene_timestamps("", duration)
        for gap in (False, 10 ** 1000):
            with self.subTest(gap_type=type(gap).__name__), self.assertRaises(ValueError):
                parse_scene_timestamps("", 5, gap)
        for duration in (True, 10 ** 1000):
            with self.subTest(duration_type=type(duration).__name__), self.assertRaises(ValueError):
                build_scenes(duration, [])
        for boundary in (True, 10 ** 1000):
            with self.subTest(boundary_type=type(boundary).__name__), self.assertRaises(ValueError):
                build_scenes(5, [boundary])

    def test_rejects_non_finite_scene_duration(self):
        for duration in (float("nan"), float("inf")):
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                build_scenes(duration, [])



if __name__ == "__main__":
    unittest.main()
