import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from timeline_preview import (
    build_preview_proxy_arguments, build_sequence_proxy_arguments, resolve_preview_clip,
    resolve_preview_frame, resolve_preview_sequence,
)


class TimelinePreviewTests(unittest.TestCase):
    def setUp(self):
        self.project = {
            "schema": "kaveh-video-timeline",
            "schema_version": 1,
            "project": {
                "duration_frames": 250,
                "frame_rate": {"numerator": 25, "denominator": 1},
            },
            "tracks": [{
                "id": "V1",
                "clips": [{
                    "id": "scene-1",
                    "source_in_frame": 100,
                    "source_out_frame": 150,
                    "timeline_in_frame": 80,
                    "timeline_out_frame": 130,
                    "duration_frames": 50,
                }],
            }],
        }

    def test_resolves_clip_offset_to_exact_source_and_timeline_frame(self):
        result = resolve_preview_frame(self.project, "scene-1", 24)
        self.assertEqual(result["source_frame"], 124)
        self.assertEqual(result["timeline_frame"], 104)
        self.assertEqual(result["timestamp_seconds"], Fraction(124, 25))
        self.assertEqual(result["frame_rate"], Fraction(25, 1))

    def test_rejects_offset_outside_clip(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            resolve_preview_frame(self.project, "scene-1", 50)

    def test_rejects_invalid_frame_rate_and_duplicate_clip_ids(self):
        invalid = __import__("copy").deepcopy(self.project)
        invalid["project"]["frame_rate"]["numerator"] = 0
        with self.assertRaisesRegex(ValueError, "frame rate"):
            resolve_preview_frame(invalid, "scene-1", 0)
        duplicate = __import__("copy").deepcopy(self.project)
        duplicate["tracks"][0]["clips"].append(dict(duplicate["tracks"][0]["clips"][0]))
        with self.assertRaisesRegex(ValueError, "missing or duplicated"):
            resolve_preview_frame(duplicate, "scene-1", 0)

    def test_resolves_exact_clip_proxy_source_and_duration(self):
        result = resolve_preview_clip(self.project, "scene-1")
        self.assertEqual(result["source_start_frame"], 100)
        self.assertEqual(result["duration_frames"], 50)
        self.assertEqual(result["source_start_seconds"], Fraction(4, 1))
        self.assertEqual(result["duration_seconds"], Fraction(2, 1))

    def test_proxy_range_uses_rational_frame_rate(self):
        self.project["project"]["frame_rate"] = {"numerator": 24000, "denominator": 1001}
        result = resolve_preview_clip(self.project, "scene-1")
        self.assertEqual(result["source_start_seconds"], Fraction(1001, 240))
        self.assertEqual(result["duration_seconds"], Fraction(1001 * 50, 24000))

    def test_rejects_timeline_clip_past_project_end(self):
        invalid = __import__("copy").deepcopy(self.project)
        invalid["tracks"][0]["clips"][0]["timeline_in_frame"] = 220
        invalid["tracks"][0]["clips"][0]["timeline_out_frame"] = 270
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            resolve_preview_frame(invalid, "scene-1", 0)

    def test_preview_proxy_keeps_optional_source_audio(self):
        args = build_preview_proxy_arguments(
            "source.mp4", "proxy.mp4", Fraction(3, 2), Fraction(5, 2)
        )
        self.assertEqual(args[args.index("-map") + 1], "0:v:0")
        audio_map = args.index("-map", args.index("-map") + 1)
        self.assertEqual(args[audio_map + 1], "0:a:0?")
        self.assertEqual(args[args.index("-c:a") + 1], "aac")
        self.assertEqual(args[args.index("-ss") + 1], "1.500000000")
        self.assertEqual(args[args.index("-t") + 1], "2.500000000")

    def test_preview_proxy_rejects_invalid_timing(self):
        with self.assertRaises(ValueError):
            build_preview_proxy_arguments("source.mp4", "proxy.mp4", Fraction(0), Fraction(0))


    def test_resolves_complete_sequence_in_timeline_order_and_linked_audio(self):
        project = {
            "schema": "kaveh-video-timeline", "schema_version": 1,
            "project": {"duration_frames": 100,
                        "frame_rate": {"numerator": 25, "denominator": 1}},
            "sources": [{"id": "source-1", "kind": "video", "path": "raw.mp4"}],
            "tracks": [
                {"id": "V1", "clips": [
                    {"id": "b", "source_ref": "source-1", "source_in_frame": 50,
                     "source_out_frame": 100, "timeline_in_frame": 50,
                     "timeline_out_frame": 100, "duration_frames": 50},
                    {"id": "a", "source_ref": "source-1", "source_in_frame": 0,
                     "source_out_frame": 50, "timeline_in_frame": 0,
                     "timeline_out_frame": 50, "duration_frames": 50},
                ]},
                {"id": "A1", "clips": [
                    {"id": "audio-a", "source_ref": "source-1", "linked_video_id": "a",
                     "source_in_frame": 0, "source_out_frame": 50,
                     "timeline_in_frame": 0, "timeline_out_frame": 50,
                     "duration_frames": 50, "gain_db": -3.0,
                     "fade_in_frames": 0, "fade_out_frames": 0},
                    {"id": "audio-b", "source_ref": "source-1", "linked_video_id": "b",
                     "source_in_frame": 50, "source_out_frame": 100,
                     "timeline_in_frame": 50, "timeline_out_frame": 100,
                     "duration_frames": 50, "gain_db": 0.0,
                     "fade_in_frames": 0, "fade_out_frames": 0},
                ]},
            ],
        }
        result = resolve_preview_sequence(project)
        self.assertEqual([item["clip_id"] for item in result["segments"]], ["a", "b"])
        self.assertEqual(result["duration_seconds"], Fraction(4, 1))
        self.assertTrue(result["has_audio"])
        self.assertEqual(result["segments"][0]["gain_db"], -3.0)

    def test_sequence_rejects_gaps_and_unlinked_audio(self):
        import copy
        project = {
            "schema": "kaveh-video-timeline", "schema_version": 1,
            "project": {"duration_frames": 100,
                        "frame_rate": {"numerator": 25, "denominator": 1}},
            "sources": [{"id": "source-1", "kind": "video", "path": "raw.mp4"}],
            "tracks": [{"id": "V1", "clips": [
                {"id": "a", "source_ref": "source-1", "source_in_frame": 0,
                 "source_out_frame": 50, "timeline_in_frame": 0,
                 "timeline_out_frame": 50, "duration_frames": 50},
                {"id": "b", "source_ref": "source-1", "source_in_frame": 50,
                 "source_out_frame": 100, "timeline_in_frame": 50,
                 "timeline_out_frame": 100, "duration_frames": 50},
            ]}, {"id": "A1", "clips": []}],
        }
        broken = copy.deepcopy(project)
        broken["tracks"][0]["clips"][1]["timeline_in_frame"] = 51
        with self.assertRaisesRegex(ValueError, "continuous"):
            resolve_preview_sequence(broken)
        broken_audio = copy.deepcopy(project)
        broken_audio["tracks"][1]["clips"] = [{
            "id": "bad-audio", "linked_video_id": "missing",
        }]
        with self.assertRaisesRegex(ValueError, "valid audio link"):
            resolve_preview_sequence(broken_audio)

    def test_rejects_inconsistent_clip_duration(self):
        invalid = __import__("copy").deepcopy(self.project)
        invalid["tracks"][0]["clips"][0]["duration_frames"] = 49
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            resolve_preview_frame(invalid, "scene-1", 0)


if __name__ == "__main__":
    unittest.main()
