import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from extract_scene_keyframes import scene_midpoints


class SceneKeyframeTests(unittest.TestCase):
    def test_samples_midpoint_of_each_scene(self):
        report = {
            "duration_seconds": 10,
            "scenes": [
                {"start": 0, "end": 4},
                {"start": 4, "end": 10},
            ],
        }
        samples = scene_midpoints(report)
        self.assertEqual([item["timestamp"] for item in samples], [2.0, 7.0])

    def test_preserves_scene_bounds(self):
        report = {"duration_seconds": 5, "scenes": [
            {"start": 0, "end": 3}, {"start": 3, "end": 5}]}
        sample = scene_midpoints(report)[0]
        self.assertEqual((sample["start"], sample["end"]), (0.0, 3.0))

    def test_rejects_empty_scenes(self):
        with self.assertRaises(ValueError):
            scene_midpoints({"duration_seconds": 5, "scenes": []})

    def test_rejects_invalid_scene_timing(self):
        with self.assertRaises(ValueError):
            scene_midpoints({
                "duration_seconds": 5,
                "scenes": [{"start": 3, "end": 2}],
            })

    def test_rejects_scene_beyond_media_duration(self):
        with self.assertRaises(ValueError):
            scene_midpoints({
                "duration_seconds": 5,
                "scenes": [{"start": 1, "end": 6}],
            })

    def test_rejects_non_object_scene_and_incomplete_or_discontinuous_coverage(self):
        invalid_reports = [
            {"duration_seconds": 5, "scenes": [None]},
            {"duration_seconds": 5, "scenes": [{"start": 0, "end": 4}]},
            {"duration_seconds": 5, "scenes": [
                {"start": 0, "end": 2}, {"start": 2.2, "end": 5}]},
            {"duration_seconds": 5, "scenes": [
                {"start": 0.2, "end": 5}]},
        ]
        for report in invalid_reports:
            with self.subTest(report=report), self.assertRaises(ValueError):
                scene_midpoints(report)

    def test_rejects_boolean_and_oversized_integer_timing(self):
        invalid_reports = [
            {"duration_seconds": True, "scenes": [{"start": 0, "end": 1}]},
            {"duration_seconds": 5, "scenes": [{"start": False, "end": 1}]},
            {"duration_seconds": 5, "scenes": [{"start": 0, "end": 10 ** 1000}]},
            {"duration_seconds": 10 ** 1000, "scenes": [{"start": 0, "end": 1}]},
        ]
        for report in invalid_reports:
            with self.subTest(report_keys=list(report)), self.assertRaises(ValueError):
                scene_midpoints(report)

    def test_rejects_non_finite_duration_and_scene_times(self):
        for duration in (float("nan"), float("inf")):
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                scene_midpoints({"duration_seconds": duration, "scenes": [{"start": 0, "end": 1}]})
        for start, end in ((float("nan"), 2), (0, float("inf"))):
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                scene_midpoints({"duration_seconds": 5, "scenes": [{"start": start, "end": end}]})



if __name__ == "__main__":
    unittest.main()
