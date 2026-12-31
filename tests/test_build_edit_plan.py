import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_edit_plan import build_edit_plan


class EditPlanTests(unittest.TestCase):
    def setUp(self):
        self.scenes = {
            "source_file": "source.mp4",
            "duration_seconds": 10.0,
            "scenes": [
                {"scene": 1, "start": 0.0, "end": 4.0, "duration": 4.0},
                {"scene": 2, "start": 4.0, "end": 10.0, "duration": 6.0},
            ],
        }
        self.transcript = {
            "source_file": "source.mp4",
            "segments": [
                {"id": 1, "start": 1.0, "end": 2.0, "text": "سلام"},
                {"id": 2, "start": 4.5, "end": 5.5, "text": "خوبی؟"},
            ],
        }

    def test_maps_transcript_segments_to_scene_intervals(self):
        plan = build_edit_plan(self.scenes, self.transcript)
        self.assertEqual(len(plan["segments"]), 2)
        self.assertEqual(plan["segments"][0]["transcript_text"], "سلام")
        self.assertEqual(plan["segments"][1]["transcript_segment_ids"], [2])

    def test_preserves_full_source_timeline(self):
        plan = build_edit_plan(self.scenes, self.transcript)
        self.assertEqual(plan["sequence_duration"], 10.0)
        self.assertEqual(plan["segments"][1]["sequence_in"], 4.0)
        self.assertEqual(plan["segments"][1]["sequence_out"], 10.0)

    def test_every_decision_requires_human_review(self):
        plan = build_edit_plan(self.scenes, self.transcript)
        self.assertTrue(all(item["requires_human_review"] for item in plan["segments"]))
        self.assertTrue(all(item["decision"] == "REVIEW" for item in plan["segments"]))

    def test_rejects_invalid_scene_timing(self):
        self.scenes["scenes"][0]["end"] = 0
        with self.assertRaises(ValueError):
            build_edit_plan(self.scenes, self.transcript)

    def test_rejects_transcript_outside_source(self):
        self.transcript["segments"][0]["end"] = 11
        with self.assertRaises(ValueError):
            build_edit_plan(self.scenes, self.transcript)

    def test_handles_scenes_without_transcript(self):
        self.transcript["segments"] = []
        plan = build_edit_plan(self.scenes, self.transcript)
        self.assertEqual(plan["segments"][0]["transcript_text"], "")
        self.assertEqual(plan["segments"][0]["transcript_segment_ids"], [])

    def test_maps_audio_silence_into_scene_intervals(self):
        audio = {
            "has_audio": True,
            "silence_intervals": [
                {"start": 2.0, "end": 5.0, "duration": 3.0},
                {"start": 8.0, "end": 9.0, "duration": 1.0},
            ],
        }
        plan = build_edit_plan(self.scenes, self.transcript, audio)
        self.assertEqual(plan["segments"][0]["audio_silence_duration"], 2.0)
        self.assertEqual(plan["segments"][1]["audio_silence_duration"], 2.0)
        self.assertTrue(plan["audio_analysis_included"])

    def test_handles_source_without_audio(self):
        plan = build_edit_plan(self.scenes, self.transcript, {"has_audio": False})
        self.assertEqual(plan["segments"][0]["audio_silence_intervals"], [])

    def test_rejects_audio_silence_missing_end(self):
        audio = {"has_audio": True, "silence_intervals": [{"start": 1.0}]}
        with self.assertRaises(ValueError):
            build_edit_plan(self.scenes, self.transcript, audio)

    def test_rejects_overlapping_audio_silences(self):
        audio = {"has_audio": True, "silence_intervals": [
            {"start": 1.0, "end": 3.0},
            {"start": 2.0, "end": 4.0},
        ]}
        with self.assertRaises(ValueError):
            build_edit_plan(self.scenes, self.transcript, audio)

    def test_rejects_audio_duration_mismatch(self):
        audio = {"duration_seconds": 9.0, "has_audio": False}
        with self.assertRaises(ValueError):
            build_edit_plan(self.scenes, self.transcript, audio)

    def test_rejects_scene_timeline_gap(self):
        scenes = {**self.scenes, "scenes": [
            {"start": 0.0, "end": 3.0},
            {"start": 4.0, "end": 10.0},
        ]}
        with self.assertRaises(ValueError):
            build_edit_plan(scenes, self.transcript)

    def test_rejects_non_finite_scene_timing(self):
        scenes = {**self.scenes, "scenes": [
            {"start": 0.0, "end": float("nan")},
            {"start": 4.0, "end": 10.0},
        ]}
        with self.assertRaises(ValueError):
            build_edit_plan(scenes, self.transcript)

    def test_rejects_non_list_transcript_segments(self):
        transcript = {**self.transcript, "segments": {}}
        with self.assertRaises(ValueError):
            build_edit_plan(self.scenes, transcript)


if __name__ == "__main__":
    unittest.main()
