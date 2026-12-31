import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from export_review_otio import build_timeline, parse_rate, seconds_to_frames


class ReviewOtioTests(unittest.TestCase):
    def setUp(self):
        self.plan = {
            "source_file": "source.mp4",
            "source_duration": 4.0,
            "sequence_duration": 4.0,
            "segments": [
                {"source_in": 0, "source_out": 2, "decision": "REVIEW",
                 "requires_human_review": True, "transcript_text": "سلام"},
                {"source_in": 2, "source_out": 4, "decision": "REVIEW",
                 "requires_human_review": True},
            ],
        }
        self.source = Path("source.mp4")

    def test_parses_exact_rational_rates(self):
        self.assertEqual(parse_rate("30000/1001"), Fraction(30000, 1001))
        self.assertEqual(parse_rate("60000/1001"), Fraction(60000, 1001))

    def test_converts_seconds_to_nearest_frame(self):
        self.assertEqual(seconds_to_frames(1.0, Fraction(30000, 1001)), 30)

    def test_exports_otio_timeline_with_full_source(self):
        timeline = build_timeline(self.plan, Fraction(25, 1), self.source)
        track = timeline["tracks"]["children"][0]
        self.assertEqual(timeline["OTIO_SCHEMA"], "Timeline.1")
        self.assertEqual(len(track["children"]), 2)
        self.assertEqual(track["children"][0]["source_range"]["duration"]["value"], 50)
        self.assertTrue(track["children"][0]["metadata"]["review"]["requires_human_review"])
        self.assertEqual(track["children"][0]["metadata"]["review"]["transcript_text"], "سلام")
        self.assertTrue(timeline["metadata"]["project"]["preserves_full_source"])

    def test_preserves_fractional_frame_rate_metadata(self):
        timeline = build_timeline(self.plan, Fraction(30000, 1001), self.source)
        project = timeline["metadata"]["project"]
        self.assertEqual(project["frame_rate_numerator"], 30000)
        self.assertEqual(project["frame_rate_denominator"], 1001)
        self.assertAlmostEqual(
            timeline["tracks"]["children"][0]["children"][0]["source_range"]["start_time"]["rate"],
            30000 / 1001,
        )

    def test_rejects_source_gap(self):
        plan = {**self.plan, "segments": [
            self.plan["segments"][0],
            {**self.plan["segments"][1], "source_in": 2.2},
        ]}
        with self.assertRaises(ValueError):
            build_timeline(plan, Fraction(25, 1), self.source)

    def test_rejects_frame_gap_even_when_under_previous_time_tolerance(self):
        plan = {**self.plan, "segments": [
            self.plan["segments"][0],
            {**self.plan["segments"][1], "source_in": 2.021},
        ]}
        with self.assertRaises(ValueError):
            build_timeline(plan, Fraction(25, 1), self.source)

    def test_rejects_nonzero_first_frame(self):
        plan = {**self.plan, "segments": [
            {**self.plan["segments"][0], "source_in": 0.04},
            self.plan["segments"][1],
        ]}
        with self.assertRaises(ValueError):
            build_timeline(plan, Fraction(25, 1), self.source)

    def test_rejects_unreviewed_segment(self):
        plan = {**self.plan, "segments": [
            {**self.plan["segments"][0], "requires_human_review": False},
            self.plan["segments"][1],
        ]}
        with self.assertRaises(ValueError):
            build_timeline(plan, Fraction(25, 1), self.source)

    def test_rejects_incomplete_source_coverage(self):
        plan = {**self.plan, "segments": [self.plan["segments"][0]]}
        with self.assertRaises(ValueError):
            build_timeline(plan, Fraction(25, 1), self.source)

    def test_rejects_invalid_source_duration(self):
        for duration in (0, -1, float("nan")):
            with self.subTest(duration=duration):
                plan = {**self.plan, "source_duration": duration}
                with self.assertRaises(ValueError):
                    build_timeline(plan, Fraction(25, 1), self.source)

    def test_rejects_sequence_duration_mismatch(self):
        plan = {**self.plan, "sequence_duration": 3.9}
        with self.assertRaises(ValueError):
            build_timeline(plan, Fraction(25, 1), self.source)

    def test_rejects_invalid_rate(self):
        with self.assertRaises(ValueError):
            parse_rate("0/0")


if __name__ == "__main__":
    unittest.main()
