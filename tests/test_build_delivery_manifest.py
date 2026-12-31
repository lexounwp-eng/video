import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_delivery_manifest import build_manifest, render_html


class DeliveryManifestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "source.mp4"
        self.source.write_bytes(b"source")
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def touch(self, relative):
        path = self.workspace / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"ok":0}' if path.suffix.lower() == ".json" else "artifact", encoding="utf-8")
        return path

    def test_manifest_reports_missing_required_and_optional_artifacts(self):
        manifest = build_manifest(self.workspace, self.source, skip_scenes=True,
                                  skip_analysis=True, skip_render=True)
        self.assertFalse(manifest["ready"])
        self.assertIn("Whisper transcript (JSON)", manifest["required_missing"])
        statuses = {item["name"]: item["status"] for item in manifest["artifacts"]}
        self.assertEqual(statuses["Source scene boundaries"], "not_requested")
        self.assertEqual(statuses["CMX 3600 review EDL"], "not_requested")
        self.assertEqual(statuses["Rendered draft MP4"], "not_requested")
        self.assertEqual(statuses["Word-highlight subtitles"], "missing")
        timeline = next(item for item in manifest["artifacts"]
                       if item["name"] == "Kaveh Video Studio multitrack timeline project")
        self.assertEqual(timeline["path"],
                         "Out/Analysis/edit_plan/source_timeline_project.json")
        self.assertEqual(timeline["status"], "not_requested")

    def test_manifest_marks_present_artifacts_and_source_is_not_copied(self):
        self.touch("Out/Analysis/transcript/source.json")
        self.touch("Out/Analysis/transcript/source.srt")
        self.touch("Out/Analysis/transcript/source.txt")
        self.touch("Out/Analysis/transcript/source_clean.srt")
        self.touch("Out/Analysis/transcript/source_clean.json")
        manifest = build_manifest(self.workspace, self.source, skip_scenes=True,
                                  skip_analysis=True, skip_render=True)
        self.assertEqual(manifest["source"]["copied_into_delivery"], False)
        self.assertEqual(manifest["summary"]["available"], 5)
        self.assertTrue(all(item["size_bytes"] == 8 for item in manifest["artifacts"]
                            if item["status"] == "available"))

    def test_ready_means_every_requested_required_artifact_exists(self):
        options = dict(skip_scenes=True, skip_analysis=True, skip_render=True)
        initial = build_manifest(self.workspace, self.source, **options)
        for item in initial["artifacts"]:
            if item["required"]:
                self.touch(item["path"])
        complete = build_manifest(self.workspace, self.source, **options)
        self.assertTrue(complete["ready"])
        self.assertEqual(complete["required_missing"], [])
        self.assertGreater(complete["summary"]["missing"], 0)

    def test_premiere_marker_sidecars_are_tracked_with_scene_exports(self):
        manifest = build_manifest(self.workspace, self.source, skip_analysis=True,
                                  skip_render=True)
        artifacts = {item["name"]: item for item in manifest["artifacts"]}
        self.assertEqual(
            artifacts["Premiere review marker sidecar (TSV)"]["path"],
            "Out/Analysis/edit_plan/source_premiere_markers.tsv",
        )
        self.assertEqual(
            artifacts["Premiere review marker report (JSON)"]["path"],
            "Out/Analysis/edit_plan/source_premiere_markers.json",
        )
        self.assertEqual(artifacts["Premiere review marker sidecar (TSV)"]["status"], "missing")
        self.assertTrue(artifacts["Premiere review marker sidecar (TSV)"]["required"])
        self.assertTrue(artifacts["Premiere review marker report (JSON)"]["required"])
        self.assertIn("Premiere review marker sidecar (TSV)", manifest["required_missing"])
        self.assertIn("Premiere review marker report (JSON)", manifest["required_missing"])

    def test_graphics_are_not_requested_when_render_is_skipped(self):
        manifest = build_manifest(
            self.workspace, self.source, skip_scenes=True,
            skip_analysis=True, skip_render=True, has_graphics=True,
        )
        artifact = next(item for item in manifest["artifacts"]
                        if item["name"] == "Graphics overlay ASS")
        self.assertEqual(artifact["status"], "not_requested")
        self.assertFalse(artifact["required"])

    def test_html_escapes_artifact_names_and_paths(self):
        manifest = build_manifest(self.workspace, self.source, skip_scenes=True,
                                  skip_analysis=True, skip_render=True)
        manifest["artifacts"][0]["name"] = "<script>alert(1)</script>"
        page = render_html(manifest)
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)

    def test_reference_artifacts_use_the_selected_reference_stem(self):
        reference = self.root / "selected_reference.mov"
        reference.write_bytes(b"reference")
        manifest = build_manifest(self.workspace, self.source, has_reference=True,
                                  reference=reference, skip_analysis=True,
                                  skip_scenes=False, skip_render=True)
        artifacts = {item["name"]: item for item in manifest["artifacts"]}
        self.assertEqual(
            artifacts["Reference scene boundaries"]["path"],
            "Out/Analysis/reference/selected_reference_scenes.json",
        )
        self.assertEqual(
            artifacts["Reference keyframe manifest"]["path"],
            "Out/Analysis/keyframes/selected_reference_reference/keyframes.json",
        )
        self.assertEqual(artifacts["Reference scene boundaries"]["status"], "missing")

    def test_rejects_reference_inventory_without_valid_reference(self):
        with self.assertRaisesRegex(ValueError, "reference path is required"):
            build_manifest(self.workspace, self.source, has_reference=True)
        with self.assertRaisesRegex(ValueError, "Reference media does not exist"):
            build_manifest(self.workspace, self.source, reference=self.root / "missing.mov")

    def test_rejects_source_as_reference_in_manifest(self):
        with self.assertRaisesRegex(ValueError, "must be different files"):
            build_manifest(self.workspace, self.source, has_reference=True,
                           reference=self.source)

    def test_rejects_hard_link_as_reference_in_manifest(self):
        alias = self.root / "source_alias.mov"
        try:
            alias.hardlink_to(self.source)
        except (OSError, NotImplementedError):
            self.skipTest("Hard links are unavailable in this environment.")
        with self.assertRaisesRegex(ValueError, "must be different files"):
            build_manifest(self.workspace, self.source, reference=alias)

    def test_stale_required_artifact_does_not_make_delivery_ready(self):
        self.touch("Out/Analysis/transcript/source.json")
        manifest = build_manifest(
            self.workspace, self.source, skip_scenes=True,
            skip_analysis=True, skip_render=True,
            run_started_at=self.source.stat().st_mtime + 10,
        )
        artifact = next(item for item in manifest["artifacts"]
                        if item["name"] == "Whisper transcript (JSON)")
        self.assertEqual(artifact["status"], "stale")
        self.assertIn("Whisper transcript (JSON)", manifest["required_missing"])
        self.assertEqual(manifest["summary"]["stale"], 1)
        self.assertFalse(manifest["ready"])

    def test_invalid_json_artifact_does_not_make_delivery_ready(self):
        path = self.touch("Out/Analysis/transcript/source.json")
        path.write_text("{broken", encoding="utf-8")
        manifest = build_manifest(
            self.workspace, self.source, skip_scenes=True,
            skip_analysis=True, skip_render=True,
        )
        artifact = next(item for item in manifest["artifacts"]
                        if item["name"] == "Whisper transcript (JSON)")
        self.assertEqual(artifact["status"], "invalid")
        self.assertIn("Whisper transcript (JSON)", manifest["required_missing"])
        self.assertEqual(manifest["summary"]["invalid"], 1)
        self.assertFalse(manifest["ready"])

    def test_empty_required_artifact_is_not_available(self):
        path = self.touch("Out/Analysis/transcript/source.json")
        path.write_bytes(b"")
        manifest = build_manifest(
            self.workspace, self.source, skip_scenes=True,
            skip_analysis=True, skip_render=True,
        )
        artifact = next(item for item in manifest["artifacts"]
                        if item["name"] == "Whisper transcript (JSON)")
        self.assertEqual(artifact["status"], "empty")
        self.assertIn("Whisper transcript (JSON)", manifest["required_missing"])
        self.assertEqual(manifest["summary"]["empty"], 1)
        self.assertFalse(manifest["ready"])

    def test_rejects_invalid_run_start_timestamp(self):
        for value in (float("nan"), float("inf"), 0, True, "123", 10 ** 1000):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "Run start timestamp"):
                    build_manifest(self.workspace, self.source, run_started_at=value)

    def test_manifest_records_editorial_profile_and_output_dimensions(self):
        manifest = build_manifest(
            self.workspace, self.source, skip_scenes=True,
            skip_analysis=True, skip_render=True,
            profile="clinic", width=1080, height=1920,
        )
        self.assertEqual(
            manifest["output"],
            {"profile": "clinic", "width": 1080, "height": 1920},
        )
        page = render_html(manifest)
        self.assertIn("clinic", page)
        self.assertIn("1080×1920", page)

    def test_manifest_rejects_invalid_output_dimensions_or_profile(self):
        for kwargs in (
            {"profile": "unknown"},
            {"width": 0},
            {"height": 1081},
            {"width": True},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                build_manifest(
                    self.workspace, self.source, skip_scenes=True,
                    skip_analysis=True, skip_render=True, **kwargs,
                )

    def test_optional_after_effects_subtitle_script_is_tracked(self):
        manifest = build_manifest(
            self.workspace, self.source, skip_scenes=True,
            skip_analysis=True, skip_render=True,
        )
        artifact = next(
            item for item in manifest["artifacts"]
            if item["name"] == "Editable After Effects subtitle JSX"
        )
        self.assertEqual(
            artifact["path"],
            "Out/Delivery/source_after_effects_subtitles.jsx",
        )
        self.assertFalse(artifact["required"])
        self.assertEqual(artifact["status"], "missing")
        self.assertNotIn("Editable After Effects subtitle JSX", manifest["required_missing"])
        native = next(
            item for item in manifest["artifacts"]
            if item["name"] == "After Effects native subtitle project"
        )
        self.assertEqual(native["path"], "Out/Delivery/source_AfterEffects_Subtitles.aep")
        self.assertFalse(native["required"])

    def test_manifest_discloses_premiere_interchange_limitations(self):
        manifest = build_manifest(
            self.workspace, self.source, skip_scenes=True,
            skip_analysis=True, skip_render=True,
        )
        limitations = " ".join(manifest["limitations"])
        self.assertIn("one audio stream", limitations)
        self.assertIn("rotation", limitations)
        self.assertIn("field-order", limitations)
        self.assertIn("not a native Premiere .prproj", limitations)

    def test_html_report_displays_premiere_interchange_limitations(self):
        manifest = build_manifest(
            self.workspace, self.source, skip_scenes=True,
            skip_analysis=True, skip_render=True,
        )
        page = render_html(manifest)
        self.assertIn("one audio stream", page)
        self.assertIn("rotation", page)
        self.assertIn("Unknown or missing source field-order", page)
        self.assertIn("not a native Premiere .prproj", page)
        self.assertIn("bidirectional ordering and glyph shaping", page)
        self.assertIn("does not identify semantic subjects", page)

    def test_html_report_links_available_html_artifacts_with_relative_urls(self):
        self.touch("Out/Analysis/keyframes/source/contact_sheet.html")
        self.touch("Out/Analysis/edit_plan/source_reference_edit_review.html")
        manifest = build_manifest(
            self.workspace, self.source, skip_analysis=True,
            skip_scenes=True, skip_render=True,
        )
        # Make one HTML artifact available to isolate link rendering.
        item = next(item for item in manifest["artifacts"]
                    if item["name"] == "Source contact sheet")
        item["status"] = "available"
        page = render_html(manifest)
        self.assertIn('href="../Analysis/keyframes/source/contact_sheet.html"', page)
        self.assertIn('target="_blank" rel="noopener noreferrer"', page)

    def test_html_report_skips_external_absolute_html_paths_on_all_platforms(self):
        manifest = build_manifest(
            self.workspace, self.source, skip_analysis=True,
            skip_scenes=True, skip_render=True,
        )
        item = next(item for item in manifest["artifacts"]
                    if item["name"] == "Source contact sheet")
        item["status"] = "available"
        item["path"] = r"C:\\external\\reports\\contact.html"
        page = render_html(manifest)
        self.assertNotIn("Open report", page)
        self.assertNotIn("Quick review links", page)

    def test_html_report_skips_posix_absolute_html_paths(self):
        manifest = build_manifest(
            self.workspace, self.source, skip_analysis=True,
            skip_scenes=True, skip_render=True,
        )
        item = next(item for item in manifest["artifacts"]
                    if item["name"] == "Source contact sheet")
        item["status"] = "available"
        item["path"] = "/external/reports/contact.html"
        page = render_html(manifest)
        self.assertNotIn("Open report", page)
        self.assertNotIn("Quick review links", page)

    def test_html_report_does_not_link_missing_html_artifacts(self):
        manifest = build_manifest(
            self.workspace, self.source, skip_analysis=True,
            skip_scenes=True, skip_render=True,
        )
        page = render_html(manifest)
        self.assertNotIn('href="../Analysis/keyframes/source/contact_sheet.html"', page)

    def test_html_report_has_quick_links_to_available_review_pages(self):
        for relative in (
            "Out/Analysis/keyframes/source/contact_sheet.html",
            "Out/Analysis/keyframes/reference_reference/contact_sheet.html",
            "Out/Analysis/edit_plan/source_visual_style_comparison.html",
            "Out/Analysis/edit_plan/source_reference_edit_review.html",
        ):
            self.touch(relative)
        manifest = build_manifest(
            self.workspace, self.source, skip_analysis=True,
            skip_scenes=True, skip_render=True,
        )
        names = {
            "Source contact sheet",
            "Reference contact sheet",
            "Visual-style comparison (HTML)",
            "Reference edit review (HTML)",
        }
        for item in manifest["artifacts"]:
            if item["name"] in names:
                item["status"] = "available"
        page = render_html(manifest)
        self.assertIn("Quick review links", page)
        self.assertIn("../Analysis/keyframes/source/contact_sheet.html", page)
        self.assertIn("../Analysis/edit_plan/source_reference_edit_review.html", page)

    def test_html_report_omits_quick_links_when_no_review_pages_are_available(self):
        manifest = build_manifest(
            self.workspace, self.source, skip_analysis=True,
            skip_scenes=True, skip_render=True,
        )
        page = render_html(manifest)
        self.assertNotIn("Quick review links", page)

    def test_rejects_missing_source(self):
        with self.assertRaisesRegex(ValueError, "Source media does not exist"):
            build_manifest(self.workspace, self.root / "missing.mp4")


if __name__ == "__main__":
    unittest.main()
