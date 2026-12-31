import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_timeline_project import (
    adjust_timeline_cut, apply_review_decisions, build_timeline_project, parse_srt,
    move_timeline_clip, review_decisions_payload, save_review_decisions, update_review_status,
)


class TimelineProjectTests(unittest.TestCase):
    def setUp(self):
        self.source = Path("source.mp4")
        self.plan = {
            "source_file": "source.mp4",
            "source_duration": 4.0,
            "segments": [
                {"source_in": 0, "source_out": 2, "decision": "REVIEW",
                 "requires_human_review": True,
                 "speech_pause_candidates": [{"start": 0.5, "end": 1.0,
                                               "review_hint": "مکث را بررسی کن"}]},
                {"source_in": 2, "source_out": 4, "decision": "REVIEW",
                 "requires_human_review": True, "speech_pause_candidates": []},
            ],
        }
        self.media = {
            "rate": Fraction(25, 1), "duration": 4.0, "width": 1920, "height": 1080,
            "has_audio": True, "audio_channels": 2, "audio_sample_rate": 48000,
        }

    def test_builds_versioned_multitrack_project_with_linked_audio_and_markers(self):
        project = build_timeline_project(self.plan, self.source, self.media)
        self.assertEqual(project["schema"], "kaveh-video-timeline")
        self.assertEqual(project["schema_version"], 1)
        self.assertEqual([track["id"] for track in project["tracks"]],
                         ["V1", "A1", "T1", "M1", "T2", "A2"])
        self.assertEqual(len(project["tracks"][0]["clips"]), 2)
        audio_clip = project["tracks"][1]["clips"][0]
        self.assertEqual(audio_clip["linked_video_id"], "scene-0001")
        self.assertEqual(audio_clip["source_in_frame"], 0)
        self.assertEqual(project["tracks"][3]["clips"][0]["timeline_in_frame"], 13)
        self.assertFalse(project["tracks"][3]["clips"][0]["applied"])
        self.assertEqual(project["tracks"][0]["clips"][0]["review_status"], "pending")
        self.assertIsNone(project["tracks"][0]["clips"][0]["reviewed_at"])
        self.assertEqual(project["project"]["frame_rate"], {"numerator": 25, "denominator": 1})
        self.assertTrue(project["editorial_policy"]["human_approval_required"])

    def test_records_human_approval_without_applying_edits(self):
        project = build_timeline_project(self.plan, self.source, self.media)
        updated = update_review_status(project, "V1", "scene-0001", "approved", "تأیید شد")
        clip = updated["tracks"][0]["clips"][0]
        self.assertEqual(clip["review_status"], "approved")
        self.assertEqual(clip["review_note"], "تأیید شد")
        self.assertIsNotNone(clip["reviewed_at"])
        self.assertFalse(clip["applied"])
        self.assertEqual(clip["source_in_frame"], 0)
        self.assertEqual(clip["source_out_frame"], 50)

    def test_can_reset_review_and_reject_invalid_status(self):
        project = build_timeline_project(self.plan, self.source, self.media)
        update_review_status(project, "V1", "scene-0001", "approved")
        update_review_status(project, "V1", "scene-0001", "pending")
        clip = project["tracks"][0]["clips"][0]
        self.assertIsNone(clip["reviewed_at"])
        self.assertEqual(clip["review_note"], "")
        with self.assertRaisesRegex(ValueError, "Review status"):
            update_review_status(project, "V1", "scene-0001", "apply")

    def test_review_status_rejects_unknown_or_nonreviewable_clip(self):
        project = build_timeline_project(self.plan, self.source, self.media)
        with self.assertRaisesRegex(ValueError, "not found"):
            update_review_status(project, "V1", "missing", "approved")
        project["tracks"][0]["clips"][0]["requires_human_review"] = False
        with self.assertRaisesRegex(ValueError, "not marked"):
            update_review_status(project, "V1", "scene-0001", "approved")

    def test_review_decisions_survive_timeline_rebuild_via_sidecar(self):
        project = build_timeline_project(self.plan, self.source, self.media)
        update_review_status(project, "V1", "scene-0001", "approved", "تأیید نهایی")
        with tempfile.TemporaryDirectory() as directory:
            sidecar = Path(directory) / "timeline.reviews.json"
            save_review_decisions(sidecar, project)
            payload = __import__("json").loads(sidecar.read_text(encoding="utf-8"))
        rebuilt = build_timeline_project(self.plan, self.source, self.media)
        apply_review_decisions(rebuilt, payload)
        clip = rebuilt["tracks"][0]["clips"][0]
        self.assertEqual(clip["review_status"], "approved")
        self.assertEqual(clip["review_note"], "تأیید نهایی")
        self.assertFalse(clip["applied"])

    def test_review_sidecar_rejects_different_source_identity(self):
        project = build_timeline_project(self.plan, self.source, self.media)
        payload = review_decisions_payload(project)
        payload["source_uri"] = "file:///different/source.mp4"
        with self.assertRaisesRegex(ValueError, "different source"):
            apply_review_decisions(project, payload)

    def test_review_sidecar_rejects_removed_timeline_items(self):
        project = build_timeline_project(self.plan, self.source, self.media)
        payload = review_decisions_payload(project)
        payload["decisions"][0]["clip_id"] = "removed-scene"
        with self.assertRaisesRegex(ValueError, "no longer exist"):
            apply_review_decisions(project, payload)

    def test_review_sidecar_rejects_changed_clip_frame_ranges(self):
        project = build_timeline_project(self.plan, self.source, self.media)
        payload = review_decisions_payload(project)
        payload["decisions"][0]["source_out_frame"] = 49
        with self.assertRaisesRegex(ValueError, "no longer matches"):
            apply_review_decisions(project, payload)

    def test_review_sidecar_rejects_duplicate_and_invalid_entries(self):
        project = build_timeline_project(self.plan, self.source, self.media)
        payload = review_decisions_payload(project)
        payload["decisions"].append(dict(payload["decisions"][0]))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            apply_review_decisions(project, payload)
        payload["decisions"] = [{"track_id": "V1", "clip_id": "scene-0001",
                                 "status": "approved", "reviewed_at": None, "note": ""}]
        with self.assertRaisesRegex(ValueError, "requires a timestamp"):
            apply_review_decisions(project, payload)

    def test_rejects_source_gap_and_overlap(self):
        invalid = {**self.plan, "segments": [
            self.plan["segments"][0],
            {**self.plan["segments"][1], "source_in": 2.04},
        ]}
        with self.assertRaisesRegex(ValueError, "gap, overlap"):
            build_timeline_project(invalid, self.source, self.media)

    def test_rejects_unreviewed_or_automatically_applied_decision(self):
        invalid = {**self.plan, "segments": [
            {**self.plan["segments"][0], "requires_human_review": False},
            self.plan["segments"][1],
        ]}
        with self.assertRaisesRegex(ValueError, "human review"):
            build_timeline_project(invalid, self.source, self.media)

    def test_rejects_source_duration_mismatch(self):
        with self.assertRaisesRegex(ValueError, "does not match"):
            build_timeline_project({**self.plan, "source_duration": 3.9},
                                   self.source, self.media)

    def test_parses_clean_persian_srt_to_integer_frames(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "captions.srt"
            path.write_text("1\n00:00:00,400 --> 00:00:01,200\nسلام دنیا\n",
                            encoding="utf-8")
            cues = parse_srt(path, Fraction(25, 1), 100)
        self.assertEqual(len(cues), 1)
        self.assertEqual(cues[0]["timeline_in_frame"], 10)
        self.assertEqual(cues[0]["timeline_out_frame"], 30)
        self.assertEqual(cues[0]["text"], "سلام دنیا")

    def test_rejects_malformed_subtitle_frame_values(self):
        invalid_subtitle = {"timeline_in_frame": "10", "timeline_out_frame": 20, "text": "متن"}
        with self.assertRaisesRegex(ValueError, "invalid timeline"):
            build_timeline_project(self.plan, self.source, self.media, [invalid_subtitle])

    def test_rejects_subtitle_outside_source(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "captions.srt"
            path.write_text("1\n00:00:03,900 --> 00:00:04,200\nمتن\n",
                            encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "outside"):
                parse_srt(path, Fraction(25, 1), 100)


    def test_reorders_scenes_and_keeps_linked_audio_subtitles_and_markers_aligned(self):
        project = build_timeline_project(
            self.plan, self.source, self.media,
            [{"timeline_in_frame": 10, "timeline_out_frame": 20, "text": "زیرنویس"}],
        )
        move_timeline_clip(project, "scene-0002", "up")
        video = project["tracks"][0]["clips"]
        audio = project["tracks"][1]["clips"]
        self.assertEqual([clip["id"] for clip in video], ["scene-0002", "scene-0001"])
        self.assertEqual([(clip["timeline_in_frame"], clip["timeline_out_frame"]) for clip in video],
                         [(0, 50), (50, 100)])
        self.assertEqual([(clip["timeline_in_frame"], clip["timeline_out_frame"]) for clip in audio],
                         [(50, 100), (0, 50)])
        self.assertEqual(project["tracks"][2]["clips"][0]["timeline_in_frame"], 60)
        self.assertEqual(project["tracks"][3]["clips"][0]["timeline_in_frame"], 63)
        self.assertTrue(project["editorial_policy"]["timeline_reordered"])
        self.assertFalse(video[0]["applied"])

    def test_reordering_rejects_subtitle_crossing_scene_boundary_without_mutation(self):
        project = build_timeline_project(self.plan, self.source, self.media)
        project["tracks"][2]["clips"] = [
            {"id": "crossing", "timeline_in_frame": 40, "timeline_out_frame": 60, "text": "متن"}
        ]
        before = __import__("copy").deepcopy(project)
        with self.assertRaisesRegex(ValueError, "crosses a scene boundary"):
            move_timeline_clip(project, "scene-0002", "up")
        self.assertEqual(project, before)

    def test_reordering_rejects_unsupported_graphics_track(self):
        project = build_timeline_project(self.plan, self.source, self.media)
        project["tracks"][4]["clips"].append({"id": "graphic"})
        with self.assertRaisesRegex(ValueError, "T2"):
            move_timeline_clip(project, "scene-0002", "up")

    def test_reordering_rejects_invalid_direction_and_missing_scene(self):
        project = build_timeline_project(self.plan, self.source, self.media)
        with self.assertRaisesRegex(ValueError, "Direction"):
            move_timeline_clip(project, "scene-0001", "left")
        with self.assertRaisesRegex(ValueError, "not found"):
            move_timeline_clip(project, "missing", "up")


    def test_adjusts_scene_cut_by_frames_and_keeps_linked_tracks_synchronized(self):
        project = build_timeline_project(
            self.plan, self.source, self.media,
            [{"timeline_in_frame": 10, "timeline_out_frame": 20, "text": "زیرنویس"}],
        )
        adjust_timeline_cut(project, "scene-0002", "start", 5)
        video = project["tracks"][0]["clips"]
        audio = project["tracks"][1]["clips"]
        self.assertEqual(
            [(clip["source_in_frame"], clip["source_out_frame"],
              clip["timeline_in_frame"], clip["timeline_out_frame"], clip["duration_frames"])
             for clip in video],
            [(0, 55, 0, 55, 55), (55, 100, 55, 100, 45)],
        )
        self.assertEqual(
            [(clip["source_in_frame"], clip["source_out_frame"],
              clip["timeline_in_frame"], clip["timeline_out_frame"])
             for clip in audio],
            [(0, 55, 0, 55), (55, 100, 55, 100)],
        )
        self.assertEqual(project["tracks"][2]["clips"][0]["timeline_in_frame"], 10)
        self.assertEqual(project["tracks"][3]["clips"][0]["timeline_in_frame"], 13)
        self.assertTrue(project["editorial_policy"]["timeline_cut_adjusted"])

    def test_cut_adjustment_is_atomic_when_subtitle_would_be_trimmed(self):
        project = build_timeline_project(
            self.plan, self.source, self.media,
            [{"timeline_in_frame": 50, "timeline_out_frame": 52, "text": "مرز"}],
        )
        before = __import__("copy").deepcopy(project)
        with self.assertRaisesRegex(ValueError, "outside its scene"):
            adjust_timeline_cut(project, "scene-0002", "start", 5)
        self.assertEqual(project, before)

    def test_cut_adjustment_rejects_non_adjacent_source_scenes_and_invalid_frames(self):
        project = build_timeline_project(self.plan, self.source, self.media)
        move_timeline_clip(project, "scene-0002", "up")
        with self.assertRaisesRegex(ValueError, "original source order"):
            adjust_timeline_cut(project, "scene-0002", "end", 1)
        with self.assertRaisesRegex(ValueError, "non-zero integer"):
            adjust_timeline_cut(project, "scene-0001", "end", 0)


    def test_cut_adjustment_rejects_invalid_global_timeline_coverage_atomically(self):
        project = build_timeline_project(self.plan, self.source, self.media)
        project["tracks"][0]["clips"][1]["source_in_frame"] = 49
        project["tracks"][0]["clips"][1]["source_out_frame"] = 99
        before = __import__("copy").deepcopy(project)
        with self.assertRaisesRegex(ValueError, "source coverage"):
            adjust_timeline_cut(project, "scene-0002", "start", 1)
        self.assertEqual(project, before)

    def test_cut_adjustment_rejects_unlinked_original_audio_atomically(self):
        project = build_timeline_project(self.plan, self.source, self.media)
        project["tracks"][1]["clips"].pop()
        before = __import__("copy").deepcopy(project)
        with self.assertRaisesRegex(ValueError, "exactly one linked clip"):
            adjust_timeline_cut(project, "scene-0002", "start", 1)
        self.assertEqual(project, before)

    def test_cut_adjustment_rejects_future_graphics_or_music_tracks(self):
        project = build_timeline_project(self.plan, self.source, self.media)
        project["tracks"][4]["clips"].append({"id": "title"})
        with self.assertRaisesRegex(ValueError, "T2"):
            adjust_timeline_cut(project, "scene-0002", "start", 1)


if __name__ == "__main__":
    unittest.main()
