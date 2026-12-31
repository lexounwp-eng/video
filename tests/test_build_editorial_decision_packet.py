import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_editorial_decision_packet import build_packet


class EditorialDecisionPacketTests(unittest.TestCase):
    def setUp(self):
        self.report = {
            "source_file": "sample.mp4",
            "source_duration": 5.0,
            "summary": {},
            "scenes": [
                {
                    "source_scene": 1, "source_in": 0, "source_out": 2,
                    "review_priority_score": 25, "review_priority_level": "low",
                    "review_priority_reasons": ["no_visual_reference_match"],
                    "transcript_text": "Opening",
                    "speech_pause_candidates": [], "audio_silence_intervals": [],
                    "edit_proposals": [], "alternate_shot_proposals": [],
                    "closest_reference_scenes": [],
                },
                {
                    "source_scene": 2, "source_in": 2, "source_out": 5,
                    "review_priority_score": 80, "review_priority_level": "high",
                    "review_priority_reasons": ["speech_pause_candidates"],
                    "transcript_text": "Main explanation",
                    "speech_pause_candidates": [{"start": 3, "end": 3.5}],
                    "audio_silence_intervals": [{"duration": 1.0}],
                    "edit_proposals": [{
                        "proposal_type": "pause_trim_review", "source_in": 3.0, "source_out": 3.5,
                        "confidence": 0.7, "requires_human_approval": True, "applied": False,
                    }],
                    "alternate_shot_proposals": [{
                        "source_scene": 1, "visual_similarity": 0.9, "review_rank_score": 85,
                        "continuity_risk": "low", "requires_human_approval": True, "applied": False,
                    }],
                    "closest_reference_scenes": [{
                        "reference_scene": 4, "visual_similarity": 0.91,
                        "reference_timestamp": 12.5,
                    }],
                },
            ],
        }

    def test_builds_ranked_decision_packet_without_applying_edits(self):
        packet = build_packet(self.report)
        self.assertEqual([x["source_scene"] for x in packet["decisions"]], [2, 1])
        first = packet["decisions"][0]
        self.assertEqual(first["best_reference"]["reference_scene"], 4)
        self.assertEqual(first["speech_pause_count"], 1)
        self.assertEqual(first["long_silence_count"], 1)
        self.assertEqual(packet["summary"]["high_priority"], 1)
        self.assertEqual(packet["summary"]["alternate_shot_options"], 1)
        self.assertEqual(packet["summary"]["automatic_edits_applied"], 0)
        self.assertFalse(first["automatic_edit_applied"])

    def test_rejects_duplicate_scene_ids(self):
        self.report["scenes"][1]["source_scene"] = 1
        with self.assertRaisesRegex(ValueError, "duplicate"):
            build_packet(self.report)

    def test_rejects_invalid_timing_and_priority(self):
        for field, value in (("source_out", 0), ("review_priority_score", 101)):
            row = dict(self.report["scenes"][0])
            row[field] = value
            report = {**self.report, "scenes": [row]}
            with self.subTest(field=field), self.assertRaises(ValueError):
                build_packet(report)

    def test_rejects_unhashable_priority_and_non_string_pacing_fields(self):
        row = dict(self.report["scenes"][0], review_priority_level=[])
        with self.assertRaisesRegex(ValueError, "priority level"):
            build_packet({**self.report, "scenes": [row]})
        row = dict(self.report["scenes"][0], pacing_category={})
        with self.assertRaisesRegex(ValueError, "pacing category"):
            build_packet({**self.report, "scenes": [row]})
        row = dict(self.report["scenes"][0], pacing_review_hint=[])
        with self.assertRaisesRegex(ValueError, "pacing review hint"):
            build_packet({**self.report, "scenes": [row]})
    def test_rejects_invalid_best_reference_metadata(self):
        for field, value in (("reference_scene", 0), ("visual_similarity", 1.5), ("reference_timestamp", -1)):
            row = dict(self.report["scenes"][1])
            row["closest_reference_scenes"] = [{
                "reference_scene": 4, "visual_similarity": 0.9, "reference_timestamp": 12.5, field: value,
            }]
            with self.subTest(field=field), self.assertRaises(ValueError):
                build_packet({**self.report, "scenes": [row]})

    def test_rejects_invalid_source_metadata(self):
        with self.assertRaisesRegex(ValueError, "Source file"):
            build_packet({**self.report, "source_file": []})
        with self.assertRaisesRegex(ValueError, "Source duration"):
            build_packet({**self.report, "source_duration": 0})
    def test_rejects_oversized_numeric_values_without_overflow(self):
        with self.assertRaisesRegex(ValueError, "Source duration must be a finite number"):
            build_packet({**self.report, "source_duration": 10 ** 1000})
        scene = {**self.report["scenes"][0], "source_in": 10 ** 1000}
        with self.assertRaisesRegex(ValueError, "source_in must be a finite number"):
            build_packet({**self.report, "scenes": [scene]})

    def test_rejects_scene_outside_source_duration(self):
        with self.assertRaisesRegex(ValueError, "beyond the source duration"):
            build_packet({**self.report, "source_duration": 4.5})
    def test_rejects_malformed_proposal_lists(self):
        row = dict(self.report["scenes"][0], alternate_shot_proposals=[None])
        report = {**self.report, "scenes": [row]}
        with self.assertRaisesRegex(ValueError, "alternate shots"):
            build_packet(report)

    def test_rejects_unknown_or_duplicate_alternate_source_scenes(self):
        row = dict(self.report["scenes"][1])
        valid = {
            "source_scene": 3, "visual_similarity": 0.9, "review_rank_score": 85,
            "continuity_risk": "low", "requires_human_approval": True, "applied": False,
        }
        row["alternate_shot_proposals"] = [valid]
        with self.assertRaisesRegex(ValueError, "does not exist"):
            build_packet({**self.report, "scenes": [row]})
        row["alternate_shot_proposals"] = [valid, dict(valid)]
        with self.assertRaisesRegex(ValueError, "duplicate alternate"):
            build_packet({**self.report, "scenes": [row]})

    def test_rejects_invalid_edit_and_alternate_proposals(self):
        row = dict(self.report["scenes"][1])
        row["edit_proposals"] = [{
            "proposal_type": "pause_trim_review", "source_in": 3.0, "source_out": 3.5,
            "confidence": 1.5, "requires_human_approval": True, "applied": False,
        }]
        with self.assertRaisesRegex(ValueError, "edit proposal"):
            build_packet({**self.report, "scenes": [row]})
        row = dict(self.report["scenes"][1])
        row["alternate_shot_proposals"] = [{
            "source_scene": 2, "visual_similarity": 0.9, "review_rank_score": 85,
            "continuity_risk": [], "requires_human_approval": True, "applied": False,
        }]
        with self.assertRaisesRegex(ValueError, "alternate"):
            build_packet({**self.report, "scenes": [row]})

    def test_rejects_invalid_pause_and_silence_intervals(self):
        row = dict(self.report["scenes"][1])
        row["speech_pause_candidates"] = [{"start": 4.0, "end": 3.5}]
        with self.assertRaisesRegex(ValueError, "speech pause"):
            build_packet({**self.report, "scenes": [row]})
        row = dict(self.report["scenes"][1])
        row["audio_silence_intervals"] = [{"duration": -0.5}]
        with self.assertRaisesRegex(ValueError, "negative duration"):
            build_packet({**self.report, "scenes": [row]})
        row = dict(self.report["scenes"][1])
        row["audio_silence_intervals"] = [{"start": 3.0, "end": 4.0, "duration": 0.5}]
        with self.assertRaisesRegex(ValueError, "inconsistent duration"):
            build_packet({**self.report, "scenes": [row]})


if __name__ == "__main__":
    unittest.main()
