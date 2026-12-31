import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from export_review_edl import build_edl, frames_to_timecode, parse_rate


class ReviewEdlTests(unittest.TestCase):
    def setUp(self):
        self.plan = {
            "source_file": "source.mp4",
            "source_duration": 4.0,
            "segments": [
                {"source_in": 0, "source_out": 2, "decision": "REVIEW",
                 "requires_human_review": True},
                {"source_in": 2, "source_out": 4, "decision": "REVIEW",
                 "requires_human_review": True},
            ],
        }

    def test_exports_contiguous_review_events(self):
        edl = build_edl(self.plan, 25)
        self.assertIn("FCM: NON-DROP FRAME", edl)
        self.assertIn("001  AX       V     C", edl)
        self.assertIn("00:00:00:00 00:00:02:00", edl)
        self.assertIn("00:00:02:00 00:00:04:00", edl)
        self.assertEqual(edl.count("* REVIEW REQUIRED: YES"), 2)

    def test_formats_timecode(self):
        self.assertEqual(frames_to_timecode(90061, 25), "01:00:02:11")

    def test_parses_fractional_probe_rate(self):
        self.assertAlmostEqual(parse_rate("30000/1001"), 29.97002997, places=5)

    def test_exports_2997_drop_frame_timecode(self):
        self.assertEqual(frames_to_timecode(1800, 30000 / 1001), "00:01:00:02")
        self.assertEqual(frames_to_timecode(17982, 30000 / 1001), "00:10:00:00")
        self.assertEqual(frames_to_timecode(107892, 30000 / 1001), "01:00:00:00")

    def test_exports_5994_drop_frame_timecode(self):
        self.assertEqual(frames_to_timecode(3600, 60000 / 1001), "00:01:00:04")

    def test_exports_23976_non_drop_timecode(self):
        self.assertEqual(frames_to_timecode(24000, 24000 / 1001), "00:16:40:00")

    def test_builds_drop_frame_edl(self):
        plan = {**self.plan, "source_duration": 60.06, "segments": [
            {"source_in": 0, "source_out": 60.06, "decision": "REVIEW",
             "requires_human_review": True},
        ]}
        edl = build_edl(plan, 30000 / 1001)
        self.assertIn("FCM: DROP FRAME", edl)
        self.assertIn("00:01:00:02", edl)


    def test_rejects_frame_precision_gap_smaller_than_old_tolerance(self):
        plan = {**self.plan, "segments": [
            self.plan["segments"][0],
            {**self.plan["segments"][1], "source_in": 2.021},
        ]}
        with self.assertRaisesRegex(ValueError, "frame precision"):
            build_edl(plan, 25)

    def test_rejects_nonzero_first_source_frame(self):
        plan = {**self.plan, "segments": [
            {**self.plan["segments"][0], "source_in": 0.021},
            self.plan["segments"][1],
        ]}
        with self.assertRaisesRegex(ValueError, "frame zero"):
            build_edl(plan, 25)

    def test_requires_finite_source_duration(self):
        for duration in (None, float("nan"), float("inf"), 0):
            plan = {**self.plan, "source_duration": duration}
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                build_edl(plan, 25)

    def test_rejects_segment_beyond_source_duration(self):
        plan = {**self.plan, "segments": [
            {**self.plan["segments"][0], "source_out": 4.2},
            self.plan["segments"][1],
        ]}
        with self.assertRaises(ValueError):
            build_edl(plan, 25)

    def test_rejects_sub_frame_duration_mismatch(self):
        plan = {**self.plan, "source_duration": 4.04}
        with self.assertRaisesRegex(ValueError, "complete source duration"):
            build_edl(plan, 25)

    def test_rejects_rates_near_but_not_equal_to_supported_standards(self):
        for rate in (29.98, 59.95, 23.99):
            with self.subTest(rate=rate), self.assertRaisesRegex(ValueError, "Unsupported fractional"):
                build_edl(self.plan, rate)

    def test_drop_frame_minute_and_ten_minute_boundaries(self):
        rate = 30000 / 1001
        self.assertEqual(frames_to_timecode(1799, rate), "00:00:59:29")
        self.assertEqual(frames_to_timecode(1800, rate), "00:01:00:02")
        self.assertEqual(frames_to_timecode(17981, rate), "00:09:59:29")
        self.assertEqual(frames_to_timecode(17982, rate), "00:10:00:00")
        self.assertEqual(frames_to_timecode(107891, rate), "00:59:59:29")
        self.assertEqual(frames_to_timecode(107892, rate), "01:00:00:00")

    def test_5994_drop_frame_ten_minute_boundary(self):
        rate = 60000 / 1001
        self.assertEqual(frames_to_timecode(35964, rate), "00:10:00:00")
        self.assertEqual(frames_to_timecode(215784, rate), "01:00:00:00")

    def test_rejects_unsupported_fractional_rate(self):
        with self.assertRaises(ValueError):
            build_edl(self.plan, 25.5)

    def test_rejects_source_gap(self):
        plan = {**self.plan, "segments": [
            self.plan["segments"][0],
            {**self.plan["segments"][1], "source_in": 2.2},
        ]}
        with self.assertRaises(ValueError):
            build_edl(plan, 25)

    def test_rejects_unreviewed_segment(self):
        plan = {**self.plan, "segments": [
            {**self.plan["segments"][0], "requires_human_review": False},
        ]}
        with self.assertRaises(ValueError):
            build_edl(plan, 25)

    def test_rejects_incomplete_source_coverage(self):
        plan = {**self.plan, "segments": [self.plan["segments"][0]]}
        with self.assertRaises(ValueError):
            build_edl(plan, 25)


if __name__ == "__main__":
    unittest.main()
