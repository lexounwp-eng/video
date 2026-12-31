import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from analyze_reference_motion import _fraction, _safe_mean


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


if __name__ == "__main__":
    unittest.main()
