import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_premiere_markers import build_markers, write_tsv


class PremiereMarkerTests(unittest.TestCase):
    def setUp(self):
        self.plan = {
            "source_duration": 5.0,
            "segments": [
                {
                    "segment": 1, "source_in": 0.0, "source_out": 2.5,
                    "transcript_text": "Opening statement",
                    "decision": "REVIEW", "requires_human_review": True,
                    "pause_review_candidates": [{
                        "start": 1.0, "end": 1.8, "suggested_action": "REVIEW_POSSIBLE_TRIM",
                        "requires_human_review": True, "reason": "Detected silence"
                    }],
                    "speech_pause_candidates": [{
                        "start": 2.0, "end": 2.4, "suggested_action": "KEEP_OR_REVIEW",
                        "requires_human_review": True, "review_hint": "Natural pause"
                    }],
                },
                {
                    "segment": 2, "source_in": 2.5, "source_out": 5.0,
                    "transcript_text": "Closing statement",
                    "decision": "REVIEW", "requires_human_review": True,
                    "pause_review_candidates": [],
                    "speech_pause_candidates": [{
                        "start": 3.0, "end": 4.0, "suggested_action": "REVIEW_POSSIBLE_TRIM",
                        "requires_human_review": True, "review_hint": "Long pause"
                    }],
                },
            ],
        }

    def test_exports_scene_and_only_approved_for_review_candidates(self):
        result = build_markers(self.plan)
        self.assertEqual(result["marker_count"], 4)
        self.assertEqual(result["automatic_edits_applied"], 0)
        self.assertEqual([m["kind"] for m in result["markers"]],
                         ["scene", "silence", "scene", "speech_pause"])
        self.assertEqual(result["markers"][1]["duration"], 0.8)
        self.assertIn("NOT approved", result["markers"][1]["comments"])

    def test_marker_text_removes_bidi_controls_but_preserves_persian_joiner(self):
        text = "متن" + chr(0x202E) + "فارسی" + chr(0x200C) + "درست"
        plan = {**self.plan, "segments": [{**self.plan["segments"][0], "transcript_text": text}, self.plan["segments"][1]]}
        scene = next(item for item in build_markers(plan)["markers"] if item["kind"] == "scene")
        self.assertNotIn(chr(0x202E), scene["name"])
        self.assertIn(chr(0x200C), scene["name"])
    def test_marker_text_removes_control_characters_and_preserves_unicode(self):
        plan = {**self.plan, "segments": [
            {**self.plan["segments"][0], "transcript_text": "سلام" + chr(0) + "دنیا" + chr(27)},
            self.plan["segments"][1],
        ]}
        result = build_markers(plan)
        scene = next(item for item in result["markers"] if item["kind"] == "scene")
        self.assertIn("سلامدنیا", scene["name"])
        self.assertNotIn(chr(0), scene["name"])
        self.assertNotIn(chr(27), scene["name"])
    def test_writes_real_tsv_records(self):
        result = build_markers(self.plan)
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "markers.tsv"
            write_tsv(result, output)
            rows = output.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(rows), 4)
        self.assertEqual(len(rows[0].split("\t")), 4)

    def test_rejects_gap_and_incomplete_coverage(self):
        plan = {**self.plan, "segments": [
            self.plan["segments"][0],
            {**self.plan["segments"][1], "source_in": 2.6},
        ]}
        with self.assertRaisesRegex(ValueError, "discontinuous"):
            build_markers(plan)

    def test_rejects_unreviewed_segment(self):
        plan = {**self.plan, "segments": [
            {**self.plan["segments"][0], "requires_human_review": False},
            self.plan["segments"][1],
        ]}
        with self.assertRaisesRegex(ValueError, "mandatory human review"):
            build_markers(plan)

    def test_rejects_candidate_outside_its_scene(self):
        plan = {**self.plan, "segments": [
            {**self.plan["segments"][0], "pause_review_candidates": [{
                "start": 2.2, "end": 2.8, "suggested_action": "REVIEW_POSSIBLE_TRIM",
                "requires_human_review": True
            }]},
            self.plan["segments"][1],
        ]}
        with self.assertRaisesRegex(ValueError, "outside its scene"):
            build_markers(plan)

    def test_rejects_oversized_integer_timing_without_overflow(self):
        for field in ("source_duration",):
            plan = {**self.plan, field: 10 ** 1000}
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "source_duration"):
                build_markers(plan)
        plan = {**self.plan, "segments": [
            {**self.plan["segments"][0], "source_in": 10 ** 1000},
            self.plan["segments"][1],
        ]}
        with self.assertRaisesRegex(ValueError, "source timing"):
            build_markers(plan)
        plan = {**self.plan, "segments": [
            {**self.plan["segments"][0], "pause_review_candidates": [{
                "start": 10 ** 1000, "end": 10 ** 1000,
                "suggested_action": "REVIEW_POSSIBLE_TRIM",
                "requires_human_review": True,
            }]},
            self.plan["segments"][1],
        ]}
        with self.assertRaisesRegex(ValueError, "outside its scene"):
            build_markers(plan)

    def test_rejects_non_finite_timing(self):
        plan = {**self.plan, "segments": [
            {**self.plan["segments"][0], "source_in": float("nan")},
            self.plan["segments"][1],
        ]}
        with self.assertRaises(ValueError):
            build_markers(plan)

    def test_rejects_marker_limit_above_importer_cap(self):
        with self.assertRaisesRegex(ValueError, "between 1 and 500"):
            build_markers(self.plan, max_markers=501)

    def test_rejects_boolean_marker_limit(self):
        with self.assertRaisesRegex(ValueError, "between 1 and 500"):
            build_markers(self.plan, max_markers=True)

    def test_enforces_marker_limit(self):
        with self.assertRaisesRegex(ValueError, "safety limit"):
            build_markers(self.plan, max_markers=2)

    def test_stops_when_scene_markers_alone_exceed_the_limit(self):
        segments = []
        for index in range(501):
            segments.append({
                "source_in": float(index), "source_out": float(index + 1),
                "decision": "REVIEW", "requires_human_review": True,
                "transcript_text": "",
            })
        plan = {"source_duration": 501.0, "segments": segments}
        with self.assertRaisesRegex(ValueError, "safety limit of 500"):
            build_markers(plan)

    def test_includes_reference_priority_in_scene_markers(self):
        review = {"scenes": [
            {"source_scene": 1, "review_priority_score": 72, "review_priority_level": "high", "review_priority_reasons": ["long_shot"], "alternate_shot_proposals": [{"source_scene": 2, "continuity_risk": "low", "review_rank_score": 88.0, "visual_similarity": 0.88, "requires_human_approval": True, "applied": False}]},
            {"source_scene": 2, "review_priority_score": 10, "review_priority_level": "low", "review_priority_reasons": [], "alternate_shot_proposals": []},
        ]}
        result = build_markers(self.plan, reference_review=review)
        scene = next(item for item in result["markers"] if item["kind"] == "scene")
        self.assertIn("HIGH (72.0/100)", scene["comments"])
        self.assertIn("Alternate-shot options: 1", scene["comments"])
        self.assertIn("Best alternate: scene 2", scene["comments"])

    def test_rejects_incomplete_reference_review_coverage(self):
        review = {"scenes": [{"source_scene": 1, "review_priority_score": 20, "review_priority_level": "low", "review_priority_reasons": [], "alternate_shot_proposals": []}]}
        with self.assertRaisesRegex(ValueError, "coverage"):
            build_markers(self.plan, reference_review=review)

    def test_rejects_invalid_reference_priority(self):
        review = {"scenes": [{"source_scene": 1, "review_priority_score": 120, "review_priority_level": "high", "review_priority_reasons": [], "alternate_shot_proposals": []}]}
        with self.assertRaisesRegex(ValueError, "priority"):
            build_markers(self.plan, reference_review=review)

    def test_rejects_unhashable_review_levels_and_continuity_risks(self):
        review = {"scenes": [
            {"source_scene": 1, "review_priority_score": 72, "review_priority_level": [], "review_priority_reasons": [], "alternate_shot_proposals": []},
            {"source_scene": 2, "review_priority_score": 10, "review_priority_level": "low", "review_priority_reasons": [], "alternate_shot_proposals": []},
        ]}
        with self.assertRaisesRegex(ValueError, "priority"):
            build_markers(self.plan, reference_review=review)
        review["scenes"][0]["review_priority_level"] = "high"
        review["scenes"][0]["alternate_shot_proposals"] = [{"source_scene": 2, "continuity_risk": [], "review_rank_score": 80, "visual_similarity": 0.8, "requires_human_approval": True, "applied": False}]
        with self.assertRaisesRegex(ValueError, "alternate shot"):
            build_markers(self.plan, reference_review=review)
    def test_rejects_duplicate_alternate_source_scenes(self):
        alternate = {
            "source_scene": 2, "continuity_risk": "low", "review_rank_score": 80,
            "visual_similarity": 0.8, "requires_human_approval": True, "applied": False,
        }
        review = {"scenes": [
            {"source_scene": 1, "review_priority_score": 72, "review_priority_level": "high",
             "review_priority_reasons": [], "alternate_shot_proposals": [alternate, dict(alternate)]},
            {"source_scene": 2, "review_priority_score": 10, "review_priority_level": "low",
             "review_priority_reasons": [], "alternate_shot_proposals": []},
        ]}
        with self.assertRaisesRegex(ValueError, "duplicate source scenes"):
            build_markers(self.plan, reference_review=review)

    def test_rejects_invalid_alternate_shot_metadata(self):
        invalid_alternates = [
            {"source_scene": 2, "continuity_risk": "unknown", "review_rank_score": 80, "visual_similarity": 0.8, "requires_human_approval": True, "applied": False},
            {"source_scene": 2, "continuity_risk": "low", "review_rank_score": 10 ** 1000, "visual_similarity": 0.8, "requires_human_approval": True, "applied": False},
            {"source_scene": 1, "continuity_risk": "low", "review_rank_score": 80, "visual_similarity": 0.8, "requires_human_approval": True, "applied": False},
        ]
        for alternate in invalid_alternates:
            review = {"scenes": [
                {"source_scene": 1, "review_priority_score": 72, "review_priority_level": "high", "review_priority_reasons": [], "alternate_shot_proposals": [alternate]},
                {"source_scene": 2, "review_priority_score": 10, "review_priority_level": "low", "review_priority_reasons": [], "alternate_shot_proposals": []},
            ]}
            with self.subTest(alternate=alternate), self.assertRaisesRegex(ValueError, "alternate shot"):
                build_markers(self.plan, reference_review=review)

if __name__ == "__main__":
    unittest.main()
