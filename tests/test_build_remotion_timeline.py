import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_remotion_timeline import build_props


class BuildRemotionTimelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.source = Path(self.temp.name) / "source.mp4"
        self.source.write_bytes(b"placeholder")
        self.plan = {
            "source_duration": 4.0,
            "segments": [
                {"source_in": 0, "source_out": 2, "sequence_in": 0,
                 "sequence_out": 2, "transcript_text": "شروع"},
                {"source_in": 2, "source_out": 4, "sequence_in": 2,
                 "sequence_out": 4, "transcript_text": "پایان"},
            ],
        }

    def tearDown(self):
        self.temp.cleanup()

    def test_builds_source_preserving_remotion_props(self):
        result = build_props(self.plan, self.source)
        self.assertEqual(result["fps"], 50)
        self.assertEqual(result["durationInFrames"], 200)
        self.assertTrue(result["preservesAllSourceFootage"])
        self.assertEqual(result["automaticCutsApplied"], 0)
        self.assertEqual(result["clips"][1]["sequenceInFrame"], 100)
        self.assertEqual(result["clips"][1]["sourceInFrame"], 100)

    def test_rejects_source_gaps_that_would_drop_footage(self):
        plan = dict(self.plan)
        plan["segments"] = [dict(self.plan["segments"][0]),
                            dict(self.plan["segments"][1], source_in=2.2)]
        with self.assertRaisesRegex(ValueError, "breaks source coverage"):
            build_props(plan, self.source)

    def test_rejects_sequence_gaps(self):
        plan = dict(self.plan)
        plan["segments"] = [dict(self.plan["segments"][0]),
                            dict(self.plan["segments"][1], sequence_in=2.2, sequence_out=4.2)]
        with self.assertRaisesRegex(ValueError, "gap or overlap"):
            build_props(plan, self.source)

    def test_rejects_duration_changes(self):
        plan = dict(self.plan)
        plan["segments"] = [dict(self.plan["segments"][0], sequence_out=1.5),
                            dict(self.plan["segments"][1], sequence_in=1.5, sequence_out=3.5)]
        with self.assertRaisesRegex(ValueError, "changes playback duration"):
            build_props(plan, self.source)

    def test_exports_reference_pacing_benchmarks_and_review_cues(self):
        review = {
            "summary": {
                "reference_shot_duration_benchmark": {
                    "q1_seconds": 1.0, "median_seconds": 2.0, "q3_seconds": 3.0
                }
            },
            "scenes": [{
                "source_scene": 1,
                "pacing_category": "longer_than_reference_typical",
                "pacing_review_hint": "Review this long shot.",
                "closest_reference_scenes": [],
                "speech_pause_candidates": [{
                    "start": 0.5, "end": 0.8, "suggested_action": "REVIEW_POSSIBLE_TRIM"
                }],
                "audio_silence_intervals": [{"start": 1.0, "end": 1.2}],
            }],
        }
        result = build_props(self.plan, self.source, reference_review=review)
        clip = result["clips"][0]
        self.assertEqual(clip["referenceShotDurationMedianSeconds"], 2.0)
        self.assertEqual(clip["referenceShotDurationQ1Seconds"], 1.0)
        self.assertEqual(len(clip["reviewCues"]), 2)
        self.assertEqual(clip["reviewCues"][0]["type"], "speech_pause")
        self.assertTrue(clip["reviewCues"][0]["requiresHumanReview"])

    def test_exports_review_priority_metadata_to_each_timeline_clip(self):
        review = {
            "summary": {"reference_shot_duration_benchmark": {}},
            "scenes": [
                {"source_scene": 1, "review_priority_score": 75,
                 "review_priority_level": "high",
                 "review_priority_reasons": ["long_shot", "speech_pause"]},
                {"source_scene": 2, "review_priority_score": 10,
                 "review_priority_level": "low", "review_priority_reasons": []},
            ],
        }
        result = build_props(self.plan, self.source, reference_review=review)
        self.assertEqual(result["clips"][0]["reviewPriorityScore"], 75)
        self.assertEqual(result["clips"][0]["reviewPriorityLevel"], "high")
        self.assertEqual(result["clips"][0]["reviewPriorityReasons"], ["long_shot", "speech_pause"])
        self.assertEqual(result["clips"][1]["reviewPriorityLevel"], "low")

    def test_rejects_invalid_review_priority_metadata(self):
        for row in (
            {"source_scene": 1, "review_priority_score": 101},
            {"source_scene": 1, "review_priority_level": "urgent"},
            {"source_scene": 1, "review_priority_reasons": ["valid", 3]},
        ):
            review = {"summary": {"reference_shot_duration_benchmark": {}}, "scenes": [row]}
            with self.subTest(row=row), self.assertRaises(ValueError):
                build_props(self.plan, self.source, reference_review=review)

    def test_rejects_review_cues_outside_their_source_scene(self):
        review = {
            "summary": {"reference_shot_duration_benchmark": {}},
            "scenes": [{
                "source_scene": 1,
                "speech_pause_candidates": [{"start": 2.5, "end": 2.8}],
            }],
        }
        with self.assertRaisesRegex(ValueError, "falls outside its source interval"):
            build_props(self.plan, self.source, reference_review=review)

    def test_rejects_unordered_reference_pacing_benchmarks(self):
        review = {
            "summary": {"reference_shot_duration_benchmark": {
                "q1_seconds": 3.0, "median_seconds": 2.0, "q3_seconds": 4.0
            }},
            "scenes": [],
        }
        with self.assertRaisesRegex(ValueError, "must be ordered"):
            build_props(self.plan, self.source, reference_review=review)

    def test_includes_reference_match_and_pacing_metadata(self):
        review = {
            "scenes": [{
                "source_scene": 1,
                "pacing_category": "slower_than_reference",
                "pacing_review_hint": "Review the shot duration.",
                "closest_reference_scenes": [{
                    "reference_scene": 3,
                    "reference_timestamp": 7.25,
                    "visual_similarity": 0.87,
                }],
            }],
        }
        result = build_props(self.plan, self.source, reference_review=review)
        clip = result["clips"][0]
        self.assertEqual(clip["referenceScene"], 3)
        self.assertEqual(clip["referenceTimestampSeconds"], 7.25)
        self.assertEqual(clip["referenceSimilarity"], 0.87)
        self.assertEqual(clip["pacingCategory"], "slower_than_reference")

    def test_rejects_invalid_reference_similarity(self):
        review = {
            "scenes": [{
                "source_scene": 1,
                "closest_reference_scenes": [{
                    "reference_scene": 1,
                    "reference_timestamp": 1.0,
                    "visual_similarity": 1.5,
                }],
            }],
        }
        with self.assertRaisesRegex(ValueError, "between 0 and 1"):
            build_props(self.plan, self.source, reference_review=review)

    def test_exports_conservative_reference_color_adjustments(self):
        visual_style = {
            "matches": [
                {"source_scene": 1, "color_match": {
                    "brightness": 1.1, "saturation": 0.9, "warmth_delta": 0.05,
                    "visual_similarity": 0.82, "applicable": True,
                }},
                {"source_scene": 2, "color_match": {
                    "brightness": 1.0, "saturation": 1.0, "warmth_delta": 0.0,
                    "visual_similarity": 0.42, "applicable": False,
                }},
            ]
        }
        result = build_props(self.plan, self.source, visual_style=visual_style)
        self.assertEqual(result["clips"][0]["colorAdjustment"]["brightness"], 1.1)
        self.assertEqual(result["clips"][0]["colorAdjustment"]["saturation"], 0.9)
        self.assertEqual(result["clips"][0]["colorAdjustment"]["warmthDelta"], 0.05)
        self.assertTrue(result["clips"][0]["colorAdjustment"]["requiresHumanReview"])
        self.assertNotIn("colorAdjustment", result["clips"][1])

    def test_rejects_unsafe_reference_color_adjustments(self):
        visual_style = {"matches": [{
            "source_scene": 1, "color_match": {
                "brightness": 2.0, "saturation": 1.0, "warmth_delta": 0.0,
                "visual_similarity": 0.9, "applicable": True,
            },
        }]}
        with self.assertRaisesRegex(ValueError, "outside safe limits"):
            build_props(self.plan, self.source, visual_style=visual_style)

    def test_maps_confident_reference_text_geometry_to_matching_scene(self):
        review = {
            "summary": {"reference_shot_duration_benchmark": {}},
            "scenes": [{
                "source_scene": 1,
                "closest_reference_scenes": [{
                    "reference_scene": 1, "visual_similarity": 0.9,
                    "reference_timestamp": 1.0,
                }],
            }],
        }
        reference_motion = {"visual": {"text_motion_tracks": [{
            "first_seen_seconds": 0.5, "last_seen_seconds": 1.5,
            "last_x": 0.5, "last_y": 0.82, "width_ratio": 0.4,
            "height_ratio": 0.08, "average_ocr_confidence": 88.0,
            "samples": 4, "estimated_motion": "moves_up",
        }]}}
        result = build_props(
            self.plan, self.source, reference_review=review,
            reference_motion=reference_motion,
        )
        style = result["clips"][0]["referenceTextStyle"]
        self.assertEqual(style["x"], 0.5)
        self.assertEqual(style["y"], 0.82)
        self.assertEqual(style["widthRatio"], 0.4)
        self.assertEqual(style["heightRatio"], 0.08)
        self.assertEqual(style["motion"], "moves_up")
        self.assertTrue(style["requiresHumanReview"])

    def test_ignores_low_confidence_reference_text_tracks(self):
        review = {
            "summary": {"reference_shot_duration_benchmark": {}},
            "scenes": [{
                "source_scene": 1,
                "closest_reference_scenes": [{
                    "reference_scene": 1, "visual_similarity": 0.9,
                    "reference_timestamp": 1.0,
                }],
            }],
        }
        reference_motion = {"visual": {"text_motion_tracks": [{
            "first_seen_seconds": 0.5, "last_seen_seconds": 1.5,
            "last_x": 0.5, "last_y": 0.82, "width_ratio": 0.4,
            "height_ratio": 0.08, "average_ocr_confidence": 30.0,
            "samples": 4, "estimated_motion": "moves_up",
        }]}}
        result = build_props(
            self.plan, self.source, reference_review=review,
            reference_motion=reference_motion,
        )
        self.assertNotIn("referenceTextStyle", result["clips"][0])

    def test_rejects_invalid_reference_text_geometry(self):
        reference_motion = {"visual": {"text_motion_tracks": [{
            "first_seen_seconds": 0.5, "last_seen_seconds": 1.5,
            "last_x": 1.5, "last_y": 0.82, "width_ratio": 0.4,
            "height_ratio": 0.08, "average_ocr_confidence": 88.0,
            "samples": 4, "estimated_motion": "moves_up",
        }]}}
        with self.assertRaisesRegex(ValueError, "invalid geometry or timing"):
            build_props(self.plan, self.source, reference_motion=reference_motion)

    def test_exports_srt_captions_with_reference_layout_and_clip_relative_timing(self):
        review = {
            "summary": {"reference_shot_duration_benchmark": {}},
            "scenes": [{
                "source_scene": 1,
                "closest_reference_scenes": [{
                    "reference_scene": 1, "visual_similarity": 0.9,
                    "reference_timestamp": 1.0,
                }],
            }],
        }
        reference_motion = {"visual": {"text_motion_tracks": [{
            "first_seen_seconds": 0.5, "last_seen_seconds": 1.5,
            "last_x": 0.5, "last_y": 0.78, "width_ratio": 0.55,
            "height_ratio": 0.09, "average_ocr_confidence": 91.0,
            "text_color": "#F5F5F5",
            "samples": 5, "estimated_motion": "moves_up",
        }]}}
        subtitles = [
            {"index": 1, "start": 1.0, "end": 3.0, "text": "متن زمان‌بندی‌شده"},
            {"index": 2, "start": 3.5, "end": 4.5, "text": "پایان"},
        ]
        result = build_props(
            self.plan, self.source, reference_review=review,
            reference_motion=reference_motion, subtitle_cues=subtitles,
        )
        first = result["clips"][0]["captions"]
        second = result["clips"][1]["captions"]
        self.assertEqual(first[0]["startFrame"], 50)
        self.assertEqual(first[0]["durationInFrames"], 50)
        self.assertEqual(first[0]["text"], "متن زمان‌بندی‌شده")
        self.assertEqual(first[0]["style"]["y"], 0.78)
        self.assertEqual(first[0]["style"]["motion"], "moves_up")
        self.assertEqual(first[0]["style"]["textColor"], "#F5F5F5")
        self.assertEqual(second[0]["startFrame"], 0)
        self.assertEqual(second[0]["durationInFrames"], 50)
        self.assertEqual(second[1]["startFrame"], 75)
        self.assertEqual(second[1]["durationInFrames"], 25)
        self.assertEqual(second[1]["text"], "پایان")

    def test_rejects_invalid_subtitle_cue_timing(self):
        with self.assertRaisesRegex(ValueError, "invalid timing or text"):
            build_props(
                self.plan, self.source,
                subtitle_cues=[{"start": 2, "end": 1, "text": "نامعتبر"}],
            )

    def test_rejects_missing_source(self):
        with self.assertRaisesRegex(ValueError, "does not exist"):
            build_props(self.plan, self.source.with_name("missing.mp4"))

    def test_rejects_invalid_dimensions_and_fps(self):
        for kwargs in ({"fps": 0}, {"width": 1919}, {"height": -2}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                build_props(self.plan, self.source, **kwargs)


if __name__ == "__main__":
    unittest.main()
