import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from render_motion_test import ass_time, build_ass


class MotionTestOverlayTests(unittest.TestCase):
    def test_ass_time(self):
        self.assertEqual(ass_time(62.5), "0:01:02.50")

    def test_builds_multiple_animated_typography_layers(self):
        result = build_ass(1920, 1080, 8)
        self.assertIn("MAKE IT", result)
        self.assertIn("MOVE.", result)
        self.assertIn("IDEAS IN MOTION", result)
        self.assertIn(r"\move(", result)
        self.assertIn(r"\t(0,520,", result)
        self.assertIn("&H0056D9FF&", result)
        self.assertIn("PlayResX: 1920", result)

    def test_scales_layout_for_vertical_video(self):
        result = build_ass(1080, 1920, 8)
        self.assertIn("PlayResX: 1080", result)
        self.assertIn("PlayResY: 1920", result)
        self.assertIn(r"\fs", result)

    def test_clips_events_to_requested_duration(self):
        result = build_ass(1920, 1080, 3)
        self.assertNotIn("0:00:03.01", result)
        self.assertIn("0:00:03.00", result)


if __tests__name__ == "__main__":
    unittest.main()
