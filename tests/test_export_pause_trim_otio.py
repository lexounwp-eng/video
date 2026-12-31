import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from export_pause_trim_otio import build_proposal_timeline, collect_trim_ranges


class PauseTrimProposalTests(unittest.TestCase):
    def setUp(self):
        self.plan = {
            "source_file": "source.mp4",
            "source_duration": 10.0,
            "segments": [
                {"requires_human_review": True, "source_in": 0.0, "source_out": 4.0,
                 "pause_review_candidates": [
                     {"start": 2.0, "end": 3.0, "suggested_action": "REVIEW_POSSIBLE_TRIM",
                      "requires_human_review": True, "reason": "Audio silence"}],
                 "speech_pause_candidates": [
                     {"start": 5.0, "end": 6.0, "suggested_action": "KEEP_OR_REVIEW",
                      "requires_human_review": True}]},
                {"requires_human_review": True, "source_in": 4.0, "source_out": 10.0,
                 "pause_review_candidates": [],
                 "speech_pause_candidates": [
                     {"start": 7.0, "end": 8.0, "suggested_action": "REVIEW_POSSIBLE_TRIM",
                      "requires_human_review": True, "review_hint": "Speech pause"}]},
            ],
        }

    def test_collects_only_explicit_trim_suggestions(self):
        ranges = collect_trim_ranges(self.plan)
        self.assertEqual([(x["start"], x["end"]) for x in ranges], [(2.0, 3.0), (7.0, 8.0)])

    def test_exports_separate_proposal_with_kept_source_ranges(self):
        timeline = build_proposal_timeline(self.plan, Fraction(25, 1), Path("source.mp4"))
        track = timeline["tracks"]["children"][0]
        clips = track["children"]
        self.assertEqual(len(clips), 3)
        self.assertEqual(clips[0]["source_range"]["start_time"]["value"], 0)
        self.assertEqual(clips[0]["source_range"]["duration"]["value"], 50)
        self.assertEqual(clips[1]["source_range"]["start_time"]["value"], 75)
        self.assertEqual(clips[1]["source_range"]["duration"]["value"], 100)
        metadata = timeline["metadata"]["proposal"]
        self.assertFalse(metadata["automatic_cuts_applied"])
        self.assertTrue(metadata["approval_required_before_use"])
        self.assertEqual(metadata["proposed_removed_frame_count"], 50)

    def test_rejects_invalid_source_duration_types_and_overflow(self):
        for value in (True, "10", 10**400, float("inf")):
            bad = dict(self.plan)
            bad["source_duration"] = value
            with self.subTest(value=type(value).__name__), self.assertRaisesRegex(ValueError, "source_duration"):
                collect_trim_ranges(bad)

    def test_rejects_segment_and_candidate_timing_overflow(self):
        bad_segment = {
            "source_duration": 10,
            "segments": [{"requires_human_review": True, "source_in": 0,
                          "source_out": 10**400, "pause_review_candidates": []}],
        }
        with self.assertRaisesRegex(ValueError, "source coverage"):
            collect_trim_ranges(bad_segment)
        bad_candidate = {
            "source_duration": 10,
            "segments": [{"requires_human_review": True, "source_in": 0, "source_out": 10,
                          "pause_review_candidates": [{
                              "start": 10**400, "end": 10**400 + 1,
                              "suggested_action": "REVIEW_POSSIBLE_TRIM",
                              "requires_human_review": True,
                          }]}],
        }
        with self.assertRaisesRegex(ValueError, "Trim candidate"):
            collect_trim_ranges(bad_candidate)

    def test_rejects_boolean_segment_and_candidate_times(self):
        bad_segment = {
            "source_duration": 10,
            "segments": [{"requires_human_review": True, "source_in": False,
                          "source_out": 10, "pause_review_candidates": []}],
        }
        with self.assertRaisesRegex(ValueError, "source coverage"):
            collect_trim_ranges(bad_segment)
        bad_candidate = {
            "source_duration": 10,
            "segments": [{"requires_human_review": True, "source_in": 0, "source_out": 10,
                          "pause_review_candidates": [{
                              "start": True, "end": 2,
                              "suggested_action": "REVIEW_POSSIBLE_TRIM",
                              "requires_human_review": True,
                          }]}],
        }
        with self.assertRaisesRegex(ValueError, "Trim candidate"):
            collect_trim_ranges(bad_candidate)

    def test_rejects_edit_plan_with_incomplete_source_coverage(self):
        bad = {
            "source_duration": 10,
            "segments": [
                {"requires_human_review": True, "source_in": 0, "source_out": 4,
                 "pause_review_candidates": []},
                {"requires_human_review": True, "source_in": 5, "source_out": 10,
                 "pause_review_candidates": []},
            ],
        }
        with self.assertRaisesRegex(ValueError, "gap"):
            collect_trim_ranges(bad)

    def test_rejects_candidate_without_human_review_flag(self):
        bad = {"source_duration": 10, "segments": [{
            "requires_human_review": True, "source_in": 0, "source_out": 10,
            "pause_review_candidates": [{
                "start": 2, "end": 3, "suggested_action": "REVIEW_POSSIBLE_TRIM"
            }]
        }]}
        with self.assertRaises(ValueError):
            collect_trim_ranges(bad)

    def test_rejects_overlapping_candidates(self):
        bad = {"source_duration": 10, "segments": [{
            "requires_human_review": True, "source_in": 0, "source_out": 10,
            "pause_review_candidates": [
                {"start": 2, "end": 4, "suggested_action": "REVIEW_POSSIBLE_TRIM", "requires_human_review": True},
                {"start": 3, "end": 5, "suggested_action": "REVIEW_POSSIBLE_TRIM", "requires_human_review": True},
            ]
        }]}
        with self.assertRaisesRegex(ValueError, "overlap"):
            collect_trim_ranges(bad)

    def test_rejects_proposal_that_would_remove_entire_source(self):
        bad = {"source_duration": 10, "segments": [{
            "requires_human_review": True, "source_in": 0, "source_out": 10,
            "pause_review_candidates": [
                {"start": 0, "end": 10, "suggested_action": "REVIEW_POSSIBLE_TRIM", "requires_human_review": True}
            ]
        }]}
        with self.assertRaisesRegex(ValueError, "entire source"):
            build_proposal_timeline(bad, Fraction(25, 1), Path("source.mp4"))


if __name__ == "__main__":
    unittest.main()
