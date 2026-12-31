import json
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_timeline_project import build_timeline_project, update_review_status, review_decisions_payload
from export_premiere_review_decisions import build_review_markers, write_sidecars


class PremiereReviewDecisionExportTests(unittest.TestCase):
    def setUp(self):
        self.source = Path("interview.mp4")
        self.plan = {
            "source_file": "interview.mp4", "source_duration": 4.0,
            "segments": [
                {"source_in": 0, "source_out": 2, "decision": "REVIEW",
                 "requires_human_review": True, "speech_pause_candidates": [
                     {"start": 0.5, "end": 1.0, "review_hint": "مکث گفتار را بررسی کن"}]},
                {"source_in": 2, "source_out": 4, "decision": "REVIEW",
                 "requires_human_review": True, "speech_pause_candidates": []},
            ],
        }
        self.media = {
            "rate": Fraction(25, 1), "duration": 4.0, "width": 1920, "height": 1080,
            "has_audio": True, "audio_channels": 2, "audio_sample_rate": 48000,
        }

    def test_exports_review_status_and_pause_markers_without_cuts(self):
        project = build_timeline_project(self.plan, self.source, self.media)
        update_review_status(project, "V1", "scene-0001", "approved", "تأیید شد")
        report = build_review_markers(project)
        self.assertEqual(report["marker_count"], 3)
        self.assertEqual(report["automatic_edits_applied"], 0)
        scene = next(item for item in report["markers"] if item["clip_id"] == "scene-0001")
        self.assertEqual(scene["review_status"], "approved")
        self.assertIn("تأیید شده", scene["name"])
        self.assertIn("تأیید شد", scene["comments"])
        pause = next(item for item in report["markers"] if item["track_id"] == "M1")
        self.assertEqual(pause["review_status"], "pending")
        self.assertAlmostEqual(pause["time"], 0.52)
        self.assertFalse(project["tracks"][0]["clips"][0]["applied"])

    def test_rejects_missing_video_coverage(self):
        project = build_timeline_project(self.plan, self.source, self.media)
        project["tracks"][0]["clips"].pop()
        with self.assertRaisesRegex(ValueError, "complete source duration"):
            build_review_markers(project)

    def test_rejects_invalid_review_status_and_timing(self):
        project = build_timeline_project(self.plan, self.source, self.media)
        project["tracks"][0]["clips"][0]["review_status"] = "apply"
        with self.assertRaisesRegex(ValueError, "review status"):
            build_review_markers(project)
        project["tracks"][0]["clips"][0]["review_status"] = "pending"
        project["tracks"][0]["clips"][0]["timeline_out_frame"] = 1000
        with self.assertRaisesRegex(ValueError, "continuous source coverage"):
            build_review_markers(project)

    def test_writes_matching_json_and_tsv_sidecars(self):
        project = build_timeline_project(self.plan, self.source, self.media)
        report = build_review_markers(project)
        with tempfile.TemporaryDirectory() as directory:
            tsv_path = Path(directory) / "premiere_review_decisions.tsv"
            json_path = write_sidecars(report, tsv_path)
            saved = json.loads(json_path.read_text(encoding="utf-8"))
            lines = tsv_path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(saved, report)
        self.assertEqual(len(lines), report["marker_count"])
        self.assertTrue(all(len(line.split("\t")) == 4 for line in lines))

    def test_decision_sidecar_restores_review_state_before_export(self):
        project = build_timeline_project(self.plan, self.source, self.media)
        update_review_status(project, "V1", "scene-0002", "rejected", "نما نامناسب است")
        payload = review_decisions_payload(project)
        rebuilt = build_timeline_project(self.plan, self.source, self.media)
        from build_timeline_project import apply_review_decisions
        apply_review_decisions(rebuilt, payload)
        report = build_review_markers(rebuilt)
        scene = next(item for item in report["markers"] if item["clip_id"] == "scene-0002")
        self.assertEqual(scene["review_status"], "rejected")
        self.assertIn("نما نامناسب است", scene["comments"])


if __name__ == "__main__":
    unittest.main()
