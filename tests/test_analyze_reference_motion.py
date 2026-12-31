import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from analyze_reference_motion import _fraction, _safe_mean, estimate_text_color, group_ocr_words


class ReferenceMotionAnalyzerTests(unittest.TestCase):
    def test_fraction_parses_video_frame_rate(self):
        self.assertAlmostEqual(_fraction("30000/1001"), 29.97002997, places=6)

    def test_fraction_handles_invalid_and_zero_denominator(self):
        self.assertEqual(_fraction("0/0"), 0.0)
        self.assertEqual(_fraction("unknown"), 0.0)

    def test_safe_mean_returns_rounded_average(self):
        self.assertEqual(_safe_mean([1.0, 2.0, 2.0]), 1.6667)

    def test_safe_mean_handles_empty_values(self):
        self.assertEqual(_safe_mean([]), 0.0)

    def test_estimates_high_contrast_reference_text_color(self):
        frame = [[[0, 0, 0] for _ in range(90)] for _ in range(40)]
        for row in range(12, 28):
            for column in range(18, 72):
                frame[row][column] = [245, 245, 245]
        color = estimate_text_color(frame, {
            "x": 10, "y": 5, "width": 70, "height": 30,
        })
        self.assertEqual(color, "#F5F5F5")

    def test_ignores_low_contrast_reference_text_color(self):
        frame = [[[120, 120, 120] for _ in range(90)] for _ in range(40)]
        for row in range(12, 28):
            for column in range(18, 72):
                frame[row][column] = [145, 145, 145]
        color = estimate_text_color(frame, {
            "x": 10, "y": 5, "width": 70, "height": 30,
        })
        self.assertIsNone(color)

    def test_groups_word_boxes_into_one_line_geometry(self):
        data = {
            "text": ["سلام", "دنیا", "کم‌اطمینان"],
            "conf": ["90", "80", "12"],
            "left": [100, 180, 300],
            "top": [40, 42, 42],
            "width": [70, 60, 50],
            "height": [24, 22, 20],
            "block_num": [1, 1, 1],
            "par_num": [1, 1, 1],
            "line_num": [1, 1, 1],
        }
        boxes = group_ocr_words(data, 640, 360)
        self.assertEqual(len(boxes), 1)
        self.assertEqual(boxes[0]["x"], 100)
        self.assertEqual(boxes[0]["y"], 40)
        self.assertEqual(boxes[0]["width"], 140)
        self.assertEqual(boxes[0]["height"], 24)
        self.assertEqual(boxes[0]["frame_width"], 640)
        self.assertAlmostEqual(boxes[0]["confidence"], 85.0)


if __name__ == "__main__":
    unittest.main()
