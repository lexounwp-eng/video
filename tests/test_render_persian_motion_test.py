import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from render_persian_motion_test import ass_text, ts


class PersianMotionTest(unittest.TestCase):
    def test_ass_time(self):
        self.assertEqual(ts(8.25), "0:00:08.25")

    def test_contains_persian_copy_and_font(self):
        result = ass_text(1920, 1080, 8)
        self.assertIn("از ایده تا حرکت", result)
        self.assertIn("هر جزئیات، یک روایت", result)
        self.assertIn("دقیق‌تر ببین", result)
        self.assertIn(r"\fnDanaFaNum Bold", result)

    def test_contains_distinct_motion_phases(self):
        result = ass_text(1920, 1080, 8)
        self.assertIn(r"\move(", result)
        self.assertIn(r"\t(0,620,2,", result)
        self.assertIn("&H00E7C35A&", result)

    def test_scales_to_source_dimensions(self):
        result = ass_text(1080, 1920, 8)
        self.assertIn("PlayResX: 1080", result)
        self.assertIn("PlayResY: 1920", result)


if __name__ == "__main__":
    unittest.main()
