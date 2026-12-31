import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_reference_edit_review import build_html, build_review


class ReferenceEditReviewTests(unittest.TestCase):
    def setUp(self):
        self.plan = {
            "source_file": "source.mp4",
            "source_duration": 4,
            "segments": [
                {"segment": 1, "source_in": 0, "source_out": 2,
                 "transcript_text": "متن فارسی <script>",
                 "transcript_segment_ids": [1],
                 "speech_pause_candidates": [{"start": 1, "end": 1.5, "suggested_action": "KEEP_OR_REVIEW"}],
                 "audio_silence_intervals": [],
                 "decision": "REVIEW", "requires_human_review": True},
                {"segment": 2, "source_in": 2, "source_out": 4,
                 "transcript_text": "ادامه متن", "transcript_segment_ids": [2],
                 "speech_pause_candidates": [], "audio_silence_intervals": [],
                 "decision": "REVIEW", "requires_human_review": True},
            ],
        }
        self.rhythm = {"difference": {"cuts_per_minute": 1.25, "average_shot_seconds": -0.2, "median_shot_seconds": 0.1},
            "pacing_guidance": {"reference_shot_duration_seconds": {"q1": 1.0, "median": 2.0, "q3": 3.0},
                "source_scene_guidance": [
            {"source_scene": 1, "reference_duration_category": "within_reference_middle_range",
             "review_hint": "Review the shot."},
            {"source_scene": 2, "reference_duration_category": "longer_than_reference_typical",
             "review_hint": "Review the long shot."},
        ]}}
        self.visual = {
            "matches": [
                {"source_scene": 1, "closest_reference_scenes": [
                    {"reference_scene": 3, "reference_timestamp": 1.2, "distance": 0.1,
                     "visual_similarity": 0.9, "distance_breakdown": {"histogram": 0.1, "brightness": 0.2}, "reference_file": "ref.jpg"}]},
                {"source_scene": 2, "closest_reference_scenes": []},
            ],
            "sequence_alignment": {"path": [
                {"source_scene": 1, "reference_scene": 1, "alignment_distance": 0.12,
                 "visual_distance": 0.1, "relative_duration_distance": 0.2},
                {"source_scene": 2, "reference_scene": 2, "alignment_distance": 0.2,
                 "visual_distance": 0.18, "relative_duration_distance": 0.3},
            ],
                "duration_aware": True,
                "path_length": 2,
                "source_scene_coverage": 1.0,
                "reference_scene_coverage": 0.5,
            },
        }

    def test_combines_visual_pacing_transcript_and_pause_context(self):
        report = build_review(self.plan, self.rhythm, self.visual)
        self.assertEqual(report["scene_count"], 2)
        self.assertEqual(report["summary"]["scenes_with_visual_matches"], 1)
        self.assertEqual(report["summary"]["visual_candidate_count"], 1)
        self.assertEqual(report["summary"]["average_best_visual_similarity"], 0.9)
        self.assertEqual(report["summary"]["mean_sequence_alignment_distance"], 0.16)
        self.assertEqual(report["summary"]["sequence_alignment"]["duration_aware"], True)
        self.assertEqual(report["summary"]["sequence_alignment"]["path_length"], 2)
        self.assertEqual(report["summary"]["sequence_alignment"]["source_scene_coverage"], 1.0)
        self.assertEqual(report["summary"]["sequence_alignment"]["reference_scene_coverage"], 0.5)
        self.assertEqual(report["summary"]["speech_pause_candidate_count"], 1)
        self.assertEqual(report["summary"]["rhythm_difference"]["cuts_per_minute_delta"], 1.25)
        self.assertEqual(report["summary"]["reference_shot_duration_benchmark"]["median_seconds"], 2.0)
        first = report["scenes"][0]
        self.assertEqual(first["transcript_text"], "متن فارسی <script>")
        self.assertEqual(first["closest_reference_scenes"][0]["reference_scene"], 3)
        self.assertEqual(first["sequence_alignment"][0]["reference_scene"], 1)
        self.assertEqual(first["pacing_category"], "within_reference_middle_range")
        self.assertEqual(first["speech_pause_candidates"][0]["suggested_action"], "KEEP_OR_REVIEW")
        self.assertEqual(report["automatic_edits_applied"], 0)
        self.assertTrue(report["requires_human_review"])

    def test_emits_unapplied_trim_proposal_only_for_explicit_review_pause(self):
        plan = {**self.plan, "segments": [
            {**self.plan["segments"][0], "speech_pause_candidates": [
                {"start": 1.0, "end": 1.5, "suggested_action": "REVIEW_POSSIBLE_TRIM",
                 "silence_overlap_ratio": 0.8, "review_hint": "Check the pause."}
            ]},
            self.plan["segments"][1],
        ]}
        report = build_review(plan, self.rhythm, self.visual)
        proposal = report["scenes"][0]["edit_proposals"][0]
        self.assertEqual((proposal["source_in"], proposal["source_out"]), (1.0, 1.5))
        self.assertEqual(proposal["duration_seconds"], 0.5)
        self.assertGreaterEqual(proposal["confidence"], 0.25)
        self.assertTrue(proposal["requires_human_approval"])
        self.assertFalse(proposal["applied"])
        self.assertEqual(report["automatic_edits_applied"], 0)
        rendered = build_html(report, Path("review.html"))
        self.assertIn("Non-destructive edit proposals", rendered)
        self.assertIn("Candidate removal", rendered)

    def test_does_not_propose_trim_for_keep_or_review_pause(self):
        report = build_review(self.plan, self.rhythm, self.visual)
        self.assertEqual(report["scenes"][0]["edit_proposals"], [])

    def test_alternate_shot_ranking_accounts_for_source_continuity_and_speech(self):
        visual = {**self.visual, "matches": [
            {**self.visual["matches"][0], "closest_reference_scenes": [
                {**self.visual["matches"][0]["closest_reference_scenes"][0], "visual_similarity": 0.5}
            ]},
            {"source_scene": 2, "closest_reference_scenes": [
                {"reference_scene": 3, "reference_timestamp": 1.2, "distance": 0.02,
                 "visual_similarity": 0.98, "distance_breakdown": None, "reference_file": "ref.jpg"}
            ]},
        ]}
        report = build_review(self.plan, self.rhythm, visual)
        proposal = report["scenes"][0]["alternate_shot_proposals"][0]
        self.assertEqual(proposal["source_scene_distance"], 1)
        self.assertEqual(proposal["continuity_risk"], "low")
        self.assertEqual(proposal["review_rank_score"], 98.0)
        self.assertEqual(proposal["target_transcript_excerpt"], "متن فارسی <script>")
        self.assertEqual(proposal["candidate_transcript_excerpt"], "ادامه متن")
        self.assertIn("Visual similarity alone", proposal["reason"])
        page = build_html(report, Path("review.html"))
        self.assertIn("continuity low", page)
        self.assertIn("target speech:", page)
        self.assertIn("&lt;script&gt;", page)

    def test_suggests_stronger_alternate_source_shot_without_reordering(self):
        visual = {**self.visual, "matches": [
            self.visual["matches"][0],
            {"source_scene": 2, "closest_reference_scenes": [
                {"reference_scene": 3, "reference_timestamp": 1.2, "distance": 0.02,
                 "visual_similarity": 0.98, "distance_breakdown": None, "reference_file": "ref.jpg"}
            ]},
        ]}
        report = build_review(self.plan, self.rhythm, visual)
        proposals = report["scenes"][0]["alternate_shot_proposals"]
        self.assertEqual(len(proposals), 1)
        self.assertEqual(proposals[0]["source_scene"], 2)
        self.assertEqual(proposals[0]["reference_scene"], 3)
        self.assertTrue(proposals[0]["requires_human_approval"])
        self.assertFalse(proposals[0]["applied"])
        self.assertTrue(proposals[0]["preserves_source_order"])
        self.assertEqual([row["source_scene"] for row in report["scenes"]], [1, 2])
        rendered = build_html(report, Path("review.html"))
        self.assertIn("Alternative source shots", rendered)
        self.assertIn("Source scene 2", rendered)

    def test_summary_exposes_deterministic_priority_queue(self):
        report = build_review(self.plan, self.rhythm, self.visual)
        queue = report["summary"]["review_queue"]
        self.assertEqual(len(queue), len(report["scenes"]))
        scores = [item["priority_score"] for item in queue]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertEqual(report["summary"]["high_priority_scene_count"],
                         sum(item["priority_level"] == "high" for item in queue))
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "review.html"
            rendered = build_html(report, output)
            self.assertIn("Prioritized review queue", rendered)
            self.assertIn('href="#scene-', rendered)

    def test_prioritizes_scenes_with_multiple_editorial_review_signals(self):
        plan = {**self.plan, "segments": [
            {**self.plan["segments"][0],
             "speech_pause_candidates": [
                 {"start": 0.5, "end": 1.0, "suggested_action": "REVIEW_POSSIBLE_TRIM"}
             ],
             "audio_silence_intervals": [
                 {"start": 1.1, "end": 2.0, "duration": 0.9}
             ]},
            self.plan["segments"][1],
        ]}
        rhythm = {**self.rhythm, "pacing_guidance": {
            **self.rhythm["pacing_guidance"],
            "source_scene_guidance": [
                {"source_scene": 1, "reference_duration_category": "longer_than_reference_typical",
                 "review_hint": "Review this long shot."},
                {"source_scene": 2, "reference_duration_category": "within_reference_middle_range",
                 "review_hint": "Looks typical."},
            ],
        }}
        report = build_review(plan, rhythm, self.visual)
        first, second = report["scenes"]
        self.assertGreater(first["review_priority_score"], second["review_priority_score"])
        self.assertEqual(first["review_priority_level"], "medium")
        self.assertIn("speech_pause_candidates", first["review_priority_reasons"])
        self.assertEqual(report["automatic_edits_applied"], 0)
        self.assertEqual([row["source_scene"] for row in report["scenes"]], [1, 2])

    def test_review_priority_is_bounded_and_explained(self):
        report = build_review(self.plan, self.rhythm, self.visual)
        for row in report["scenes"]:
            self.assertGreaterEqual(row["review_priority_score"], 0)
            self.assertLessEqual(row["review_priority_score"], 100)
            self.assertIn(row["review_priority_level"], {"low", "medium", "high"})
            self.assertIsInstance(row["review_priority_reasons"], list)

    def test_html_escapes_transcript_and_displays_review_sections(self):
        report = build_review(self.plan, self.rhythm, self.visual)
        page = build_html(report, Path("review.html"))
        self.assertIn("&lt;script&gt;", page)
        self.assertNotIn("<script>", page)
        self.assertIn("Review summary", page)
        self.assertIn("Average best-match similarity", page)
        self.assertIn("Reference shot-duration range", page)
        self.assertIn("duration-aware", page)
        self.assertIn("Source scene coverage: 100.0%", page)
        self.assertIn("Reference scene coverage: 50.0%", page)
        self.assertIn("+1.250", page)
        self.assertIn("Difference in average shot duration", page)
        self.assertIn("-0.200s", page)
        self.assertIn("Difference in median shot duration", page)
        self.assertIn("+0.100s", page)
        self.assertIn("Closest visual references", page)
        self.assertIn("visual 0.1000", page)
        self.assertIn("relative duration 0.2000", page)
        self.assertIn("Speech pauses for review", page)
        self.assertIn("no automatic cuts", page)



    def test_html_scene_navigation_links_to_each_scene_anchor(self):
        report = build_review(self.plan, self.rhythm, self.visual)
        page = build_html(report, Path("review.html"))
        self.assertIn('href="#scene-1">Scene 1', page)
        self.assertIn('id="scene-1"', page)
        self.assertIn('aria-label="Scene navigation"', page)

    def test_accepts_reference_scene_ids_that_do_not_start_at_one(self):
        visual = {**self.visual, "sequence_alignment": {
            **self.visual["sequence_alignment"],
            "path": [
                {"source_scene": 1, "reference_scene": 4, "alignment_distance": 0.1, "visual_distance": 0.1, "relative_duration_distance": 0.2},
                {"source_scene": 2, "reference_scene": 5, "alignment_distance": 0.2, "visual_distance": 0.1, "relative_duration_distance": 0.2},
            ],
            "path_length": 2,
            "source_scene_coverage": 1.0,
            "reference_scene_coverage": 1.0,
        }}
        report = build_review(self.plan, self.rhythm, visual)
        self.assertEqual(report["scenes"][0]["sequence_alignment"][0]["reference_scene"], 4)
        self.assertEqual(report["scenes"][1]["sequence_alignment"][0]["reference_scene"], 5)

    def test_preserves_repeated_source_scene_steps_in_dtw_path(self):
        visual = {**self.visual, "sequence_alignment": {
            **self.visual["sequence_alignment"],
            "path": [
                {"source_scene": 1, "reference_scene": 1, "alignment_distance": 0.1, "visual_distance": 0.1, "relative_duration_distance": 0.2},
                {"source_scene": 1, "reference_scene": 2, "alignment_distance": 0.2, "visual_distance": 0.1, "relative_duration_distance": 0.2},
                {"source_scene": 2, "reference_scene": 3, "alignment_distance": 0.3, "visual_distance": 0.1, "relative_duration_distance": 0.2},
            ],
            "path_length": 3,
            "source_scene_coverage": 1.0,
            "reference_scene_coverage": 0.75,
        }}
        report = build_review(self.plan, self.rhythm, visual)
        self.assertEqual(len(report["scenes"][0]["sequence_alignment"]), 2)
        self.assertEqual(report["scenes"][0]["sequence_alignment"][1]["reference_scene"], 2)
        self.assertAlmostEqual(report["summary"]["mean_sequence_alignment_distance"], 0.2)
        self.assertEqual(report["summary"]["sequence_alignment"]["path_length"], 3)

    def test_rejects_non_monotonic_reference_alignment_path(self):
        visual = {**self.visual, "sequence_alignment": {
            **self.visual["sequence_alignment"],
            "path": [
                {"source_scene": 1, "reference_scene": 2, "alignment_distance": 0.1, "visual_distance": 0.1, "relative_duration_distance": 0.2},
                {"source_scene": 2, "reference_scene": 1, "alignment_distance": 0.2, "visual_distance": 0.1, "relative_duration_distance": 0.2},
            ],
        }}
        with self.assertRaisesRegex(ValueError, "preserve source and reference scene order"):
            build_review(self.plan, self.rhythm, visual)

    def test_rejects_out_of_order_source_alignment_path(self):
        visual = {**self.visual, "sequence_alignment": {
            **self.visual["sequence_alignment"],
            "path": [
                {"source_scene": 2, "reference_scene": 1, "alignment_distance": 0.1, "visual_distance": 0.1, "relative_duration_distance": 0.2},
                {"source_scene": 1, "reference_scene": 2, "alignment_distance": 0.2, "visual_distance": 0.1, "relative_duration_distance": 0.2},
            ],
        }}
        with self.assertRaisesRegex(ValueError, "preserve source and reference scene order"):
            build_review(self.plan, self.rhythm, visual)

    def test_rejects_sequence_alignment_path_length_mismatch(self):
        visual = {**self.visual, "sequence_alignment": {
            **self.visual["sequence_alignment"], "path_length": 99,
        }}
        with self.assertRaisesRegex(ValueError, "path_length must match"):
            build_review(self.plan, self.rhythm, visual)

    def test_rejects_out_of_range_sequence_alignment_coverage(self):
        visual = {**self.visual, "sequence_alignment": {
            **self.visual["sequence_alignment"], "source_scene_coverage": 1.1,
        }}
        with self.assertRaisesRegex(ValueError, "coverage must be between"):
            build_review(self.plan, self.rhythm, visual)

    def test_rejects_non_boolean_duration_aware_metadata(self):
        visual = {**self.visual, "sequence_alignment": {
            **self.visual["sequence_alignment"], "duration_aware": "yes",
        }}
        with self.assertRaisesRegex(ValueError, "duration_aware must be boolean"):
            build_review(self.plan, self.rhythm, visual)

    def test_rejects_non_finite_rhythm_summary_metric(self):
        rhythm = {**self.rhythm, "difference": {"cuts_per_minute": float("nan")}}
        with self.assertRaisesRegex(ValueError, "finite number"):
            build_review(self.plan, rhythm, self.visual)

    def test_rejects_negative_reference_duration_benchmark(self):
        rhythm = {**self.rhythm, "pacing_guidance": {
            **self.rhythm["pacing_guidance"],
            "reference_shot_duration_seconds": {"q1": -1, "median": 2, "q3": 3},
        }}
        with self.assertRaisesRegex(ValueError, "cannot be negative"):
            build_review(self.plan, rhythm, self.visual)

    def test_rejects_out_of_range_visual_similarity(self):
        visual = {**self.visual, "matches": [
            {**self.visual["matches"][0], "closest_reference_scenes": [
                {**self.visual["matches"][0]["closest_reference_scenes"][0], "visual_similarity": 1.2}
            ]},
            self.visual["matches"][1],
        ]}
        with self.assertRaisesRegex(ValueError, "invalid similarity"):
            build_review(self.plan, self.rhythm, visual)

    def test_rejects_invalid_visual_distance_breakdown(self):
        visual = {**self.visual, "matches": [
            {**self.visual["matches"][0], "closest_reference_scenes": [
                {**self.visual["matches"][0]["closest_reference_scenes"][0],
                 "distance_breakdown": {"histogram": float("nan")}}
            ]},
            self.visual["matches"][1],
        ]}
        with self.assertRaisesRegex(ValueError, "invalid distance breakdown"):
            build_review(self.plan, self.rhythm, visual)


    def test_rejects_invalid_alignment_distance(self):
        visual = {**self.visual, "sequence_alignment": {"path": [
            {**self.visual["sequence_alignment"]["path"][0], "alignment_distance": float("inf")},
            self.visual["sequence_alignment"]["path"][1],
        ]}}
        with self.assertRaisesRegex(ValueError, "invalid distance"):
            build_review(self.plan, self.rhythm, visual)



    def test_rejects_non_object_nested_report_sections(self):
        cases = (
            ("rhythm pacing", self.rhythm, {"pacing_guidance": []}, self.visual, "pacing_guidance"),
            ("visual alignment", self.rhythm, {}, {**self.visual, "sequence_alignment": []}, "sequence_alignment"),
            ("rhythm difference", {**self.rhythm, "difference": []}, None, self.visual, "difference"),
            ("reference stats", self.rhythm, None, self.visual, "Reference shot-duration statistics"),
        )
        for label, rhythm, override, visual, message in cases:
            with self.subTest(label=label):
                if override is not None:
                    rhythm = {**rhythm, **override}
                elif label == "reference stats":
                    rhythm = {**rhythm, "pacing_guidance": {
                        **rhythm["pacing_guidance"], "reference_shot_duration_seconds": []
                    }}
                with self.assertRaisesRegex(ValueError, message):
                    build_review(self.plan, rhythm, visual)

    def test_rejects_non_object_top_level_reports(self):
        for label, plan, rhythm, visual in (
            ("edit", [], self.rhythm, self.visual),
            ("rhythm", self.plan, [], self.visual),
            ("visual", self.plan, self.rhythm, []),
        ):
            with self.subTest(label=label):
                with self.assertRaisesRegex(ValueError, "must be a JSON object"):
                    build_review(plan, rhythm, visual)


    def test_rejects_non_string_transcript_text(self):
        for value in (None, 123, [], {}):
            with self.subTest(value=value):
                plan = {**self.plan, "segments": [
                    {**self.plan["segments"][0], "transcript_text": value},
                    self.plan["segments"][1],
                ]}
                with self.assertRaisesRegex(ValueError, "Transcript text .* must be a string"):
                    build_review(plan, self.rhythm, self.visual)

    def test_rejects_malformed_transcript_segment_ids(self):
        for value in (None, "1", [True], ["  "], [-1], [1, 1]):
            with self.subTest(value=value):
                plan = {**self.plan, "segments": [
                    {**self.plan["segments"][0], "transcript_segment_ids": value},
                    self.plan["segments"][1],
                ]}
                with self.assertRaisesRegex(ValueError, "Transcript segment IDs"):
                    build_review(plan, self.rhythm, self.visual)

    def test_rejects_invalid_audio_silence_intervals(self):
        invalid = (
            [{"start": 0.5, "end": 1.0, "duration": 0.4}],
            [{"start": 0.5, "end": 2.5, "duration": 2.0}],
            [{"start": 1.0, "end": 1.5, "duration": 0.5},
             {"start": 1.4, "end": 1.8, "duration": 0.4}],
            [None],
        )
        for intervals in invalid:
            with self.subTest(intervals=intervals):
                plan = {**self.plan, "segments": [
                    {**self.plan["segments"][0], "audio_silence_intervals": intervals},
                    self.plan["segments"][1],
                ]}
                with self.assertRaisesRegex(ValueError, "Audio silence interval"):
                    build_review(plan, self.rhythm, self.visual)

    def test_preserves_valid_audio_silence_intervals(self):
        plan = {**self.plan, "segments": [
            {**self.plan["segments"][0], "audio_silence_intervals": [
                {"start": 0.5, "end": 1.0, "duration": 0.5}
            ]},
            self.plan["segments"][1],
        ]}
        report = build_review(plan, self.rhythm, self.visual)
        self.assertEqual(report["scenes"][0]["audio_silence_intervals"], [
            {"start": 0.5, "end": 1.0, "duration": 0.5}
        ])

    def test_rejects_alignment_distances_outside_unit_interval(self):
        for field, value in (("visual_distance", 1.01),
                             ("relative_duration_distance", -0.01),
                             ("alignment_distance", 1.5)):
            with self.subTest(field=field, value=value):
                visual = {**self.visual, "sequence_alignment": {
                    **self.visual["sequence_alignment"],
                    "path": [
                        {**self.visual["sequence_alignment"]["path"][0], field: value},
                        self.visual["sequence_alignment"]["path"][1],
                    ],
                }}
                with self.assertRaisesRegex(ValueError, "invalid distance"):
                    build_review(self.plan, self.rhythm, visual)

    def test_summary_handles_missing_visual_candidates(self):
        visual = {**self.visual, "matches": [
            {"source_scene": 1, "closest_reference_scenes": []},
            {"source_scene": 2, "closest_reference_scenes": []},
        ]}
        report = build_review(self.plan, self.rhythm, visual)
        self.assertIsNone(report["summary"]["average_best_visual_similarity"])
        self.assertEqual(report["summary"]["visual_candidate_count"], 0)

    def test_rejects_missing_scene_coverage(self):
        visual = {**self.visual, "matches": self.visual["matches"][:1]}
        with self.assertRaisesRegex(ValueError, "do not cover"):
            build_review(self.plan, self.rhythm, visual)

    def test_rejects_duplicate_scene_ids(self):
        visual = {**self.visual, "matches": [
            self.visual["matches"][0], self.visual["matches"][0]
        ]}
        with self.assertRaisesRegex(ValueError, "duplicate"):
            build_review(self.plan, self.rhythm, visual)

    def test_rejects_oversized_integer_numeric_values_without_overflow(self):
        with self.assertRaisesRegex(ValueError, "Source duration must be a finite number"):
            build_review({**self.plan, "source_duration": 10 ** 1000}, self.rhythm, self.visual)
        plan = {**self.plan, "segments": [
            {**self.plan["segments"][0], "source_in": 10 ** 1000},
            self.plan["segments"][1],
        ]}
        with self.assertRaisesRegex(ValueError, "Segment source_in must be a finite number"):
            build_review(plan, self.rhythm, self.visual)

    def test_rejects_string_or_boolean_source_duration(self):
        for value in ("4", True):
            with self.subTest(value=value):
                plan = {**self.plan, "source_duration": value}
                with self.assertRaisesRegex(ValueError, "Source duration must be a finite number"):
                    build_review(plan, self.rhythm, self.visual)

    def test_rejects_string_or_boolean_segment_timing(self):
        for value in ("0", True):
            with self.subTest(value=value):
                plan = {**self.plan, "segments": [
                    {**self.plan["segments"][0], "source_in": value},
                    self.plan["segments"][1],
                ]}
                with self.assertRaisesRegex(ValueError, "invalid timing"):
                    build_review(plan, self.rhythm, self.visual)

    def test_rejects_coerced_visual_candidate_metadata(self):
        for field, value in (("distance", "0.1"), ("reference_timestamp", True),
                             ("reference_scene", "3"), ("reference_scene", True)):
            with self.subTest(field=field, value=value):
                candidate = {**self.visual["matches"][0]["closest_reference_scenes"][0],
                             field: value}
                visual = {**self.visual, "matches": [
                    {**self.visual["matches"][0], "closest_reference_scenes": [candidate]},
                    self.visual["matches"][1],
                ]}
                with self.assertRaisesRegex(ValueError, "invalid metadata"):
                    build_review(self.plan, self.rhythm, visual)

    def test_rejects_string_or_boolean_speech_pause_timing(self):
        for value in ("1", True):
            with self.subTest(value=value):
                segment = {**self.plan["segments"][0], "speech_pause_candidates": [
                    {"start": value, "end": 1.5},
                ]}
                plan = {**self.plan, "segments": [segment, self.plan["segments"][1]]}
                with self.assertRaisesRegex(ValueError, "invalid timing"):
                    build_review(plan, self.rhythm, self.visual)

    def test_rejects_invalid_speech_pause_review_metadata(self):
        invalid_updates = (
            {"kind": []},
            {"review_hint": 12},
            {"suggested_action": "AUTO_TRIM"},
            {"suggested_action": []},
            {"suggested_action": {}},
            {"requires_human_review": False},
        )
        for update in invalid_updates:
            with self.subTest(update=update):
                pauses = [
                    {**self.plan["segments"][0]["speech_pause_candidates"][0], **update}
                ]
                segment = {**self.plan["segments"][0], "speech_pause_candidates": pauses}
                plan = {**self.plan, "segments": [segment, self.plan["segments"][1]]}
                with self.assertRaisesRegex(ValueError, "Speech pause .* (invalid|must remain)"):
                    build_review(plan, self.rhythm, self.visual)

    def test_rejects_invalid_segment_timing(self):
        plan = {**self.plan, "segments": [
            self.plan["segments"][0],
            {**self.plan["segments"][1], "source_in": 1.5},
        ]}
        with self.assertRaisesRegex(ValueError, "overlapping"):
            build_review(plan, self.rhythm, self.visual)

    def test_rejects_source_timeline_gap(self):
        plan = {**self.plan, "segments": [
            self.plan["segments"][0],
            {**self.plan["segments"][1], "source_in": 2.2},
        ]}
        with self.assertRaisesRegex(ValueError, "gapped"):
            build_review(plan, self.rhythm, self.visual)

    def test_rejects_incomplete_source_coverage(self):
        plan = {**self.plan, "segments": [
            {**self.plan["segments"][0], "source_out": 1.8},
            {**self.plan["segments"][1], "source_in": 1.8, "source_out": 3.8},
        ]}
        with self.assertRaisesRegex(ValueError, "complete source duration"):
            build_review(plan, self.rhythm, self.visual)

    def test_rejects_missing_alignment_pair(self):
        visual = {**self.visual, "sequence_alignment": {"path": self.visual["sequence_alignment"]["path"][:1]}}
        with self.assertRaisesRegex(ValueError, "do not cover"):
            build_review(self.plan, self.rhythm, visual)


if __name__ == "__main__":
    unittest.main()
