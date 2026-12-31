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

    def test_rejects_invalid_or_duplicate_transcript_segment_ids(self):
        for invalid_id in (-1, True, [], "  "):
            with self.subTest(invalid_id=invalid_id):
                transcript = {**self.transcript, "segments": [
                    {**self.transcript["segments"][0], "id": invalid_id}
                ]}
                with self.assertRaisesRegex(ValueError, "Transcript segment ID"):
                    build_edit_plan(self.scenes, transcript)
        transcript = {**self.transcript, "segments": [
            self.transcript["segments"][0],
            {**self.transcript["segments"][1], "id": 1},
        ]}
        with self.assertRaisesRegex(ValueError, "must be unique"):
            build_edit_plan(self.scenes, transcript)

    def test_accepts_zero_based_and_string_transcript_segment_ids(self):
        transcript = {**self.transcript, "segments": [
            {**self.transcript["segments"][0], "id": 0},
            {**self.transcript["segments"][1], "id": "custom-cue"},
        ]}
        plan = build_edit_plan(self.scenes, transcript)
        self.assertEqual(plan["segments"][0]["transcript_segment_ids"], [0])
        self.assertEqual(plan["segments"][1]["transcript_segment_ids"], ["custom-cue"])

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

    def test_flags_long_silence_outside_transcript_for_manual_review(self):
        audio = {"has_audio": True, "silence_intervals": [
            {"start": 2.0, "end": 3.0},
            {"start": 4.8, "end": 5.8},
            {"start": 8.0, "end": 9.0},
        ]}
        plan = build_edit_plan(self.scenes, self.transcript, audio)
        first = plan["segments"][0]["pause_review_candidates"]
        second = plan["segments"][1]["pause_review_candidates"]
        self.assertEqual(len(first), 1)
        self.assertEqual((first[0]["start"], first[0]["end"]), (2.0, 3.0))
        self.assertEqual(first[0]["suggested_action"], "REVIEW_POSSIBLE_TRIM")
        self.assertTrue(first[0]["requires_human_review"])
        self.assertEqual(len(second), 1)
        self.assertEqual((second[0]["start"], second[0]["end"]), (8.0, 9.0))

    def test_summarizes_possible_trim_candidates_without_applying_cuts(self):
        audio = {"has_audio": True, "silence_intervals": [
            {"start": 2.0, "end": 3.0},
            {"start": 8.0, "end": 9.5},
        ]}
        plan = build_edit_plan(self.scenes, self.transcript, audio)
        summary = plan["review_summary"]
        self.assertEqual(summary["scene_count"], 2)
        self.assertEqual(summary["segments_requiring_human_review"], 2)
        self.assertEqual(summary["possible_trim_candidate_count"], 2)
        self.assertEqual(summary["possible_trim_candidate_duration_seconds"], 2.5)
        self.assertEqual(summary["automatic_cuts_applied"], 0)
        self.assertTrue(summary["source_coverage_preserved"])
        self.assertEqual(plan["sequence_duration"], plan["source_duration"])

    def test_does_not_flag_short_silence_or_silence_overlapping_speech(self):
        audio = {"has_audio": True, "silence_intervals": [
            {"start": 0.2, "end": 0.7},
            {"start": 1.2, "end": 1.8},
        ]}
        plan = build_edit_plan(self.scenes, self.transcript, audio)
        self.assertEqual(plan["segments"][0]["pause_review_candidates"], [])

    def test_validates_silence_review_threshold(self):
        for threshold in (0, -1, float("nan"), float("inf")):
            with self.subTest(threshold=threshold), self.assertRaisesRegex(ValueError, "silence_review_min"):
                build_edit_plan(self.scenes, self.transcript, None, threshold)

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

    def test_maps_speech_pause_candidates_into_scene_intervals(self):
        speech_map = {
            "duration_seconds": 10.0,
            "pause_candidates": [
                {"start": 0.0, "end": 1.0, "kind": "leading",
                 "silence_overlap_seconds": 0.8, "review_hint": "Review opening."},
                {"start": 3.0, "end": 5.0, "kind": "between_cues",
                 "silence_overlap_seconds": 1.5},
                {"start": 9.0, "end": 10.0, "kind": "trailing"},
            ],
        }
        plan = build_edit_plan(self.scenes, self.transcript, speech_map_data=speech_map)
        self.assertTrue(plan["speech_map_included"])
        self.assertEqual(plan["review_summary"]["speech_pause_candidate_count"], 4)
        self.assertEqual(plan["segments"][0]["speech_pause_candidates"][0]["kind"], "leading")
        self.assertEqual(
            (plan["segments"][0]["speech_pause_candidates"][1]["start"],
             plan["segments"][0]["speech_pause_candidates"][1]["end"]),
            (3.0, 4.0),
        )
        self.assertEqual(
            (plan["segments"][1]["speech_pause_candidates"][0]["start"],
             plan["segments"][1]["speech_pause_candidates"][0]["end"]),
            (4.0, 5.0),
        )
        self.assertEqual(plan["review_summary"]["speech_pause_candidate_duration_seconds"], 4.0)

    def test_marks_only_long_silence_backed_pauses_as_trim_review(self):
        speech_map = {"duration_seconds": 10.0, "pause_candidates": [
            {"start": 0, "end": 1, "kind": "leading", "silence_overlap_seconds": 0.8},
            {"start": 3, "end": 5, "kind": "between_cues", "silence_overlap_seconds": 0.4},
            {"start": 9, "end": 10, "kind": "trailing", "silence_overlap_seconds": 0.9},
        ]}
        plan = build_edit_plan(self.scenes, self.transcript, speech_map_data=speech_map)
        pauses = [p for segment in plan["segments"] for p in segment["speech_pause_candidates"]]
        self.assertEqual(pauses[0]["suggested_action"], "REVIEW_POSSIBLE_TRIM")
        self.assertEqual(pauses[1]["suggested_action"], "KEEP_OR_REVIEW")
        self.assertEqual(pauses[2]["suggested_action"], "KEEP_OR_REVIEW")
        self.assertEqual(pauses[3]["suggested_action"], "REVIEW_POSSIBLE_TRIM")
        self.assertTrue(all(p["requires_human_review"] for p in pauses))

    def test_validates_speech_pause_proposal_thresholds(self):
        for value in (0, -1, float("nan"), float("inf")):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "speech_pause_review_min"):
                build_edit_plan(self.scenes, self.transcript, speech_pause_review_min=value)
        for value in (-0.1, 1.1, float("nan")):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "silence_overlap_ratio"):
                build_edit_plan(self.scenes, self.transcript, silence_overlap_ratio=value)

    def test_rejects_speech_map_duration_mismatch(self):
        with self.assertRaisesRegex(ValueError, "Speech map duration"):
            build_edit_plan(self.scenes, self.transcript,
                            speech_map_data={"duration_seconds": 9, "pause_candidates": []})

    def test_rejects_overlapping_speech_map_pauses(self):
        speech_map = {"duration_seconds": 10, "pause_candidates": [
            {"start": 1, "end": 3}, {"start": 2, "end": 4}
        ]}
        with self.assertRaisesRegex(ValueError, "overlapping timing"):
            build_edit_plan(self.scenes, self.transcript, speech_map_data=speech_map)

    def test_rejects_non_string_speech_pause_metadata(self):
        for field, value, message in (
            ("kind", [], "invalid kind"),
            ("kind", "  ", "invalid kind"),
            ("review_hint", {}, "invalid review hint"),
            ("review_hint", "", "invalid review hint"),
        ):
            with self.subTest(field=field, value=value):
                speech_map = {"duration_seconds": 10, "pause_candidates": [
                    {"start": 1, "end": 2, field: value}
                ]}
                with self.assertRaisesRegex(ValueError, message):
                    build_edit_plan(self.scenes, self.transcript, speech_map_data=speech_map)

    def test_rejects_non_string_transcript_text(self):
        for value in (None, 123, [], {}):
            with self.subTest(value=value):
                transcript = {**self.transcript, "segments": [
                    {**self.transcript["segments"][0], "text": value}
                ]}
                with self.assertRaisesRegex(ValueError, "text must be a string"):
                    build_edit_plan(self.scenes, transcript)

    def test_accepts_missing_transcript_text_as_empty(self):
        transcript = {"segments": [{"start": 1.0, "end": 2.0}]}
        plan = build_edit_plan(self.scenes, transcript)
        self.assertEqual(plan["segments"][0]["transcript_text"], "")

    def test_rejects_non_list_transcript_segments(self):
        transcript = {**self.transcript, "segments": {}}
        with self.assertRaises(ValueError):
            build_edit_plan(self.scenes, transcript)

    def test_rejects_boolean_and_oversized_timing_values(self):
        for value in (True, 10 ** 1000):
            with self.subTest(value_type=type(value).__name__), self.assertRaises(ValueError):
                build_edit_plan({**self.scenes, "duration_seconds": value}, self.transcript)
        bad_audio = {"has_audio": True, "silence_intervals": [
            {"start": 1, "end": 10 ** 1000}]}
        with self.assertRaisesRegex(ValueError, "invalid timing"):
            build_edit_plan(self.scenes, self.transcript, bad_audio)
        bad_speech = {"duration_seconds": 10, "pause_candidates": [
            {"start": True, "end": 2}]}
        with self.assertRaisesRegex(ValueError, "invalid timing"):
            build_edit_plan(self.scenes, self.transcript, speech_map_data=bad_speech)
        bad_transcript = {"segments": [{"start": 10 ** 1000, "end": 2}]}
        with self.assertRaisesRegex(ValueError, "invalid segment"):
            build_edit_plan(self.scenes, bad_transcript)

    def test_rejects_silence_intervals_in_audio_free_report(self):
        audio = {"has_audio": False, "silence_intervals": [{"start": 1.0, "end": 2.0}]}
        with self.assertRaisesRegex(ValueError, "Audio-free reports"):
            build_edit_plan(self.scenes, self.transcript, audio)

    def test_rejects_non_object_scene_and_transcript_records(self):
        scenes = {**self.scenes, "scenes": [None, self.scenes["scenes"][1]]}
        with self.assertRaisesRegex(ValueError, "must be an object"):
            build_edit_plan(scenes, self.transcript)
        transcript = {"segments": [None]}
        with self.assertRaisesRegex(ValueError, "invalid segment"):
            build_edit_plan(self.scenes, transcript)


    def test_rejects_boolean_and_oversized_numeric_thresholds(self):
        invalid_cases = (
            ({"silence_review_min": True}, "silence_review_min"),
            ({"silence_review_min": 10 ** 1000}, "silence_review_min"),
            ({"speech_pause_review_min": False}, "speech_pause_review_min"),
            ({"speech_pause_review_min": 10 ** 1000}, "speech_pause_review_min"),
            ({"silence_overlap_ratio": True}, "silence_overlap_ratio"),
            ({"silence_overlap_ratio": 10 ** 1000}, "silence_overlap_ratio"),
        )
        for kwargs, message in invalid_cases:
            with self.subTest(kwargs=kwargs):
                with self.assertRaisesRegex(ValueError, message):
                    build_edit_plan(self.scenes, self.transcript, **kwargs)

    def test_rejects_boolean_and_oversized_numbers_in_all_report_inputs(self):
        invalid_inputs = (
            ("scene timing", lambda: build_edit_plan(
                {**self.scenes, "scenes": [
                    {"start": True, "end": 4.0},
                    {"start": 4.0, "end": 10.0},
                ]}, self.transcript)),
            ("transcript timing", lambda: build_edit_plan(
                self.scenes, {"segments": [{"start": 10 ** 1000, "end": 2}]})),
            ("audio duration", lambda: build_edit_plan(
                self.scenes, self.transcript, {"duration_seconds": True})),
            ("audio silence timing", lambda: build_edit_plan(
                self.scenes, self.transcript, {"silence_intervals": [
                    {"start": 1, "end": 10 ** 1000}
                ]})),
            ("speech map duration", lambda: build_edit_plan(
                self.scenes, self.transcript, speech_map_data={
                    "duration_seconds": 10 ** 1000, "pause_candidates": []
                })),
            ("speech pause overlap", lambda: build_edit_plan(
                self.scenes, self.transcript, speech_map_data={
                    "duration_seconds": 10,
                    "pause_candidates": [{
                        "start": 1, "end": 2, "silence_overlap_seconds": True
                    }],
                })),
        )
        for label, build in invalid_inputs:
            with self.subTest(label=label), self.assertRaises(ValueError):
                build()


if __name__ == "__main__":
    unittest.main()
