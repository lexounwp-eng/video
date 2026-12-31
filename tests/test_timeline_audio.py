import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from timeline_audio import build_audio_track_filters, resolve_audio_track


class TimelineAudioTests(unittest.TestCase):
    def setUp(self):
        self.project = {
            "schema": "kaveh-video-timeline", "schema_version": 1,
            "project": {"duration_frames": 250, "frame_rate": {"numerator": 25, "denominator": 1}},
            "sources": [
                {"id": "music-1", "kind": "audio", "path": "music.wav"},
                {"id": "sfx-1", "kind": "audio", "path": "hit.wav"},
            ],
            "tracks": [{"id": "A2", "clips": [
                {"id": "music-a", "source_ref": "music-1", "role": "music",
                 "source_in_frame": 25, "source_out_frame": 225,
                 "timeline_in_frame": 0, "timeline_out_frame": 200,
                 "gain_db": -8, "fade_in_frames": 25, "fade_out_frames": 25},
                {"id": "sfx-a", "source_ref": "sfx-1", "role": "sfx",
                 "source_in_frame": 0, "source_out_frame": 50,
                 "timeline_in_frame": 75, "timeline_out_frame": 125,
                 "gain_db": -3, "fade_in_frames": 5, "fade_out_frames": 0},
            ]}],
        }

    def test_resolves_multiple_overlapping_audio_clips_at_exact_frame_rate(self):
        result = resolve_audio_track(self.project)
        self.assertEqual(result["frame_rate"], Fraction(25, 1))
        self.assertEqual(len(result["clips"]), 2)
        self.assertEqual(result["clips"][0]["source_in_seconds"], Fraction(1, 1))
        self.assertEqual(result["clips"][1]["timeline_in_seconds"], Fraction(3, 1))
        self.assertEqual(result["clips"][0]["duration_frames"], 200)

    def test_builds_separate_music_and_sfx_filters_with_gain_fades_and_delay(self):
        resolved = resolve_audio_track(self.project)
        graph, output = build_audio_track_filters(
            resolved, {"music.wav": 1, "hit.wav": 2}, speech_label="speech"
        )
        self.assertEqual(output, "[a2mix]")
        self.assertIn("volume=-8.000000dB", graph)
        self.assertIn("adelay=delays=3000:all=1", graph)
        self.assertIn("sidechaincompress", graph)
        self.assertIn("amix=inputs=2:duration=longest", graph)

    def test_empty_a2_remains_backward_compatible(self):
        self.project["tracks"][0]["clips"] = []
        result = resolve_audio_track(self.project)
        self.assertEqual(result["clips"], [])
        self.assertEqual(build_audio_track_filters(result, {}) , ("", None))

    def test_disabled_or_muted_clips_are_not_mixed(self):
        self.project["tracks"][0]["clips"][0]["muted"] = True
        self.project["tracks"][0]["clips"][1]["enabled"] = False
        resolved = resolve_audio_track(self.project)
        self.assertEqual(build_audio_track_filters(resolved, {}), ("", None))

    def test_rejects_audio_clip_outside_timeline_or_inconsistent_duration(self):
        self.project["tracks"][0]["clips"][0]["timeline_out_frame"] = 201
        with self.assertRaisesRegex(ValueError, "frame timing"):
            resolve_audio_track(self.project)

    def test_rejects_unknown_video_source_for_audio_clip(self):
        self.project["sources"][0]["kind"] = "video"
        with self.assertRaisesRegex(ValueError, "valid audio source"):
            resolve_audio_track(self.project)

    def test_rejects_invalid_gain_and_fade_values(self):
        self.project["tracks"][0]["clips"][0]["gain_db"] = 20
        with self.assertRaisesRegex(ValueError, "gain"):
            resolve_audio_track(self.project)
        self.project["tracks"][0]["clips"][0]["gain_db"] = 0
        self.project["tracks"][0]["clips"][0]["fade_in_frames"] = 201
        with self.assertRaisesRegex(ValueError, "fades"):
            resolve_audio_track(self.project)

    def test_rejects_duplicate_clip_ids_and_invalid_flags(self):
        clips = self.project["tracks"][0]["clips"]
        clips[1]["id"] = clips[0]["id"]
        with self.assertRaisesRegex(ValueError, "unique"):
            resolve_audio_track(self.project)
        clips[1]["id"] = "sfx-a"
        clips[0]["muted"] = "false"
        with self.assertRaisesRegex(ValueError, "flags"):
            resolve_audio_track(self.project)


if __name__ == "__main__":
    unittest.main()
