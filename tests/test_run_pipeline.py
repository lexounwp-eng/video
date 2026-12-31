import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import subprocess
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import run_pipeline
from run_pipeline import find_media_folder, find_reference, find_source, list_video_files, get_media_duration, validate_graphics_config, validate_source_video


class PipelineProgressClassificationTests(unittest.TestCase):
    def test_reference_analysis_steps_map_to_reference_stage(self):
        self.assertEqual(run_pipeline._stage_index_for_label("Source/reference visual style comparison"), 3)
        self.assertEqual(run_pipeline._stage_index_for_label("Reference scene boundary analysis"), 1)

    def test_transcription_and_subtitle_steps_use_separate_stages(self):
        self.assertEqual(run_pipeline._stage_index_for_label("Persian speech transcription"), 4)
        self.assertEqual(run_pipeline._stage_index_for_label("Persian subtitle cleanup and formatting"), 5)
        self.assertEqual(run_pipeline._stage_index_for_label("Editable After Effects Persian subtitle composition script"), 5)

    def test_remotion_and_edit_decision_steps_map_to_their_stages(self):
        self.assertEqual(run_pipeline._stage_index_for_label("Reference-aware Remotion timeline export"), 7)
        self.assertEqual(run_pipeline._stage_index_for_label("Selective animated Persian phrase overlays"), 5)
        self.assertEqual(run_pipeline._stage_index_for_label("DeepFilterNet3 speech denoising"), 7)
        self.assertEqual(run_pipeline._stage_index_for_label("Editorial decision packet"), 6)
        self.assertEqual(run_pipeline._stage_index_for_label("Draft render"), 8)


class PipelineProgressEventTests(unittest.TestCase):
    def test_run_step_emits_stage_start_and_completion_events(self):
        completed = subprocess.CompletedProcess(args=["fake"], returncode=0)
        with patch("run_pipeline.subprocess.run", return_value=completed):
            with patch("sys.stdout") as output:
                result = run_pipeline.run_step("Persian subtitle cleanup and formatting", ["fake"])
        self.assertEqual(result, 0)
        emitted = "".join(call.args[0] for call in output.write.call_args_list)
        self.assertIn('"event": "stage_start"', emitted)
        self.assertIn('"event": "stage_complete"', emitted)
        self.assertIn('"stage": 5', emitted)

    def test_failed_step_emits_failure_event(self):
        completed = subprocess.CompletedProcess(args=["fake"], returncode=7)
        with patch("run_pipeline.subprocess.run", return_value=completed):
            with patch("sys.stdout") as output, patch("sys.stderr"):
                result = run_pipeline.run_step("Draft render", ["fake"])
        self.assertEqual(result, 7)
        emitted = "".join(call.args[0] for call in output.write.call_args_list)
        self.assertIn('"event": "stage_failed"', emitted)
        self.assertIn('"stage": 8', emitted)


class PipelineGraphicsPreflightTests(unittest.TestCase):
    def test_validates_graphics_config_before_render(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "graphics.json"
            config.write_text('{"callouts":[{"start":1,"end":2,"title":"عنوان","body":"توضیح"}]}', encoding="utf-8")
            validate_graphics_config(config, 10)

    def test_rejects_invalid_callout_timing_during_preflight(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "graphics.json"
            config.write_text('{"callouts":[{"start":8,"end":12,"title":"عنوان","body":"توضیح"}]}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Invalid graphics config"):
                validate_graphics_config(config, 10)

    def test_rejects_malformed_json_during_preflight(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "graphics.json"
            config.write_text("{broken", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Invalid graphics config"):
                validate_graphics_config(config, 10)


class PipelineSourceValidationTests(unittest.TestCase):
    def test_accepts_supported_video_extension_case_insensitively(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "clip.MOV"
            source.write_bytes(b"video")
            self.assertEqual(validate_source_video(source), source.resolve())

    def test_rejects_existing_non_video_file(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "notes.txt"
            source.write_text("not a video", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Invalid input video"):
                validate_source_video(source)

    def test_rejects_missing_source(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "missing.mp4"
            with self.assertRaisesRegex(ValueError, "Invalid input video"):
                validate_source_video(source)


class PipelineMediaFolderTests(unittest.TestCase):
    def test_prefers_populated_persian_folder_when_english_folder_is_empty(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            (workspace / "raw").mkdir()
            persian = workspace / "خام"
            persian.mkdir()
            (persian / "clip.mp4").write_bytes(b"video")
            self.assertEqual(find_media_folder(workspace, ("خام", "raw")), persian)

    def test_keeps_english_folder_when_it_contains_media(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            english = workspace / "reference"
            english.mkdir()
            (english / "ref.mp4").write_bytes(b"video")
            (workspace / "رفرنس").mkdir()
            self.assertEqual(find_media_folder(workspace, ("رفرنس", "reference")), english)


class PipelineReferenceTests(unittest.TestCase):
    def test_explicit_reference_overrides_folder_candidates(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory) / "refs"
            folder.mkdir()
            (folder / "a.mp4").write_bytes(b"")
            chosen = Path(directory) / "chosen.mov"
            chosen.write_bytes(b"")
            self.assertEqual(find_reference(folder, chosen), chosen.resolve())

    def test_explicit_reference_must_exist_and_be_video(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory) / "refs"
            folder.mkdir()
            with self.assertRaisesRegex(ValueError, "Invalid reference video"):
                find_reference(folder, Path(directory) / "missing.mp4")
            invalid = Path(directory) / "notes.txt"
            invalid.write_text("not video")
            with self.assertRaisesRegex(ValueError, "Invalid reference video"):
                find_reference(folder, invalid)

    def test_single_reference_is_selected_automatically(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "ref.mov").write_bytes(b"")
            (folder / "ignore.txt").write_text("x")
            self.assertEqual(find_reference(folder), folder / "ref.mov")

    def test_multiple_references_require_an_explicit_choice(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "b.mov").write_bytes(b"")
            (folder / "a.mp4").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "Multiple reference videos"):
                find_reference(folder)


class PipelineReferenceColorHandoffTests(unittest.TestCase):
    def test_remotion_export_receives_visual_style_report_when_reference_exists(self):
        source = (Path(__file__).resolve().parents[1] / "scripts" / "run_pipeline.py").read_text(encoding="utf-8")
        remotion_block = source[source.index("remotion_props = ["):source.index('code = run_step("Reference-aware Remotion timeline export"')]
        self.assertIn('"--visual-style"', remotion_block)
        self.assertIn('f"{stem}_visual_style_comparison.json"', remotion_block)
        self.assertIn('"--reference-motion"', remotion_block)
        self.assertIn('"--reference-motion"', remotion_block)
        self.assertIn('f"{reference.stem}_motion_analysis.json"', source)
        self.assertIn('"--reference-review"', remotion_block)
        self.assertIn('"--subtitles"', remotion_block)
        internal_block = source[source.index("internal_timeline = ["):source.index('code = run_step("Internal editable multitrack timeline project"')]
        self.assertNotIn('"--subtitles"', internal_block)
        motion_block = source[source.index("reference_motion = ["):source.index('code = run_step("Analyze every reference video for typography and motion"')]
        self.assertIn('"--folder"', motion_block)
        self.assertIn('"--reference-folder"', source)
        self.assertIn('"build_reference_brief.py"', source)
        self.assertIn("reference_motion_available", source)


class PipelineReferenceValidationTests(unittest.TestCase):
    def test_rejects_source_as_its_own_reference(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "same.mp4"
            source.write_bytes(b"video")
            with self.assertRaisesRegex(ValueError, "must be different files"):
                run_pipeline.validate_distinct_media(source, source)

    def test_rejects_reference_symlink_to_source(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.mp4"
            source.write_bytes(b"video")
            alias = Path(directory) / "alias.mp4"
            try:
                alias.symlink_to(source)
            except (OSError, NotImplementedError):
                self.skipTest("Symlinks are unavailable in this environment.")
            with self.assertRaisesRegex(ValueError, "must be different files"):
                run_pipeline.validate_distinct_media(source, alias)

    def test_rejects_hard_link_to_source(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.mp4"
            source.write_bytes(b"video")
            alias = Path(directory) / "hardlink.mp4"
            try:
                alias.hardlink_to(source)
            except (OSError, NotImplementedError):
                self.skipTest("Hard links are unavailable in this environment.")
            with self.assertRaisesRegex(ValueError, "must be different files"):
                run_pipeline.validate_distinct_media(source, alias)

    def test_accepts_distinct_source_and_reference(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.mp4"
            reference = Path(directory) / "reference.mp4"
            source.write_bytes(b"source")
            reference.write_bytes(b"reference")
            run_pipeline.validate_distinct_media(source, reference)


class PipelinePreflightOrderTests(unittest.TestCase):
    def test_graphics_config_path_is_validated_before_analysis(self):
        source = (Path(__file__).resolve().parents[1] / "scripts" / "run_pipeline.py").read_text(encoding="utf-8")
        graphics_check = source.index('if graphics_config is not None and not graphics_config.is_file():')
        inventory = source.index('run_step("Media inventory", analyze)')
        self.assertLess(graphics_check, inventory)

    def test_source_is_selected_before_graphics_duration_preflight(self):
        source = (Path(__file__).resolve().parents[1] / "scripts" / "run_pipeline.py").read_text(encoding="utf-8")
        source_selection = source.index("source = find_source(source_folder, args.input)")
        graphics_duration_check = source.index("validate_graphics_config(graphics_config, get_media_duration(source, ffprobe))")
        self.assertLess(source_selection, graphics_duration_check)

    def test_auto_discovered_source_is_used_for_graphics_preflight(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            scripts = workspace / "scripts"
            scripts.mkdir()
            source_folder = workspace / "raw"
            source_folder.mkdir()
            source = source_folder / "source.mp4"
            source.write_bytes(b"video")
            config = workspace / "graphics.json"
            config.write_text(
                '{"callouts":[{"start":8,"end":12,"title":"عنوان","body":"توضیح"}]}',
                encoding="utf-8",
            )
            with (
                patch("run_pipeline.__file__", str(scripts / "run_pipeline.py")),
                patch("run_pipeline.sys.argv", ["run_pipeline.py", "--graphics-config", str(config)]),
                patch("run_pipeline.shutil.which", side_effect=["ffmpeg", "ffprobe"]),
                patch("run_pipeline.get_media_duration", return_value=10) as get_duration,
                patch("run_pipeline.run_step") as run_step,
            ):
                self.assertEqual(run_pipeline.main(), 2)
                get_duration.assert_called_once_with(source, "ffprobe")
                run_step.assert_not_called()

    def test_reference_is_validated_before_any_analysis_stage(self):
        source = (Path(__file__).resolve().parents[1] / "scripts" / "run_pipeline.py").read_text(encoding="utf-8")
        reference_check = source.index('reference_folder = find_media_folder(workspace, ("رفرنس", "reference"))')
        inventory = source.index('run_step("Media inventory", analyze)')
        scenes = source.index('run_step("Scene boundary analysis", scene_analysis)')
        self.assertLess(reference_check, inventory)
        self.assertLess(reference_check, scenes)


class PipelineAudioEnhancementTests(unittest.TestCase):
    def test_pipeline_runs_deepfilternet_before_audio_mix_and_uses_override(self):
        source = (Path(__file__).resolve().parents[1] / "scripts" / "run_pipeline.py").read_text(encoding="utf-8")
        denoise = source.index('"enhance_audio.py"')
        mix = source.index('"mix_audio.py"', denoise)
        self.assertLess(denoise, mix)
        self.assertIn('mix_command.extend(["--voice-override", str(denoised_voice)])', source)
        self.assertIn('DeepFilterNet3 speech denoising', source)


class PipelineEditorialProfileTests(unittest.TestCase):
    def test_pipeline_exposes_editorial_profile_presets_and_applies_them(self):
        source = (Path(__file__).resolve().parents[1] / "scripts" / "run_pipeline.py").read_text(encoding="utf-8")
        self.assertIn('choices=("industrial_documentary", "clinic", "advertising")', source)
        self.assertIn('"industrial_documentary": 52', source)
        self.assertIn('"clinic": 50', source)
        self.assertIn('"advertising": 58', source)
        self.assertIn('"--font-size", str({"industrial_documentary": 58', source)

class PipelineReferenceCaptionTests(unittest.TestCase):
    def test_pipeline_builds_complete_reference_style_caption_track(self):
        source = (Path(__file__).resolve().parents[1] / "scripts" / "run_pipeline.py").read_text(encoding="utf-8")
        self.assertIn('"build_reference_caption_ass.py"', source)
        self.assertIn('Build complete reference-style Persian captions', source)
        self.assertIn('"--caption-ass"', source)
        self.assertIn('reference_caption_ass', source)
        self.assertNotIn('"build_phrase_pop_ass.py"', source)
        self.assertNotIn('render.extend(["--ass", str(phrase_subtitle)])', source)


class PipelinePremiereMarkerTests(unittest.TestCase):
    def test_pipeline_builds_premiere_marker_sidecar_after_edit_plan(self):
        source = (Path(__file__).resolve().parents[1] / "scripts" / "run_pipeline.py").read_text(encoding="utf-8")
        self.assertIn('"build_premiere_markers.py"', source)
        self.assertIn('f"{stem}_premiere_markers.tsv"', source)
        self.assertIn('Premiere sequence review marker export', source)
        self.assertIn('"validate_premiere_markers.py"', source)
        self.assertIn('Premiere review marker sidecar validation', source)
        self.assertIn('f"{stem}_premiere_markers.json"', source)


class PipelineDurationTests(unittest.TestCase):
    @patch("run_pipeline.subprocess.run")
    def test_reads_duration_from_ffprobe(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, stdout="37.431\n", stderr="")
        self.assertEqual(get_media_duration(Path("source.mp4"), "ffprobe"), 37.431)
        command = run.call_args.args[0]
        self.assertIn("format=duration", command)
        self.assertEqual(command[-1], "source.mp4")

    @patch("run_pipeline.subprocess.run")
    def test_rejects_ffprobe_failure(self, run):
        run.return_value = subprocess.CompletedProcess([], 1, stdout="", stderr="probe failed")
        with self.assertRaisesRegex(ValueError, "Could not read source duration"):
            get_media_duration(Path("source.mp4"), "ffprobe")

    @patch("run_pipeline.subprocess.run")
    def test_rejects_invalid_or_non_positive_duration(self, run):
        for value in ("unknown", "0", "-2", "nan", "inf"):
            with self.subTest(value=value):
                run.return_value = subprocess.CompletedProcess([], 0, stdout=value, stderr="")
                with self.assertRaises(ValueError):
                    get_media_duration(Path("source.mp4"), "ffprobe")


class PipelineVideoDiscoveryTests(unittest.TestCase):
    def test_lists_only_supported_video_files_in_stable_order(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "z.mov").write_bytes(b"")
            (folder / "a.MP4").write_bytes(b"")
            (folder / "notes.txt").write_text("ignore")
            self.assertEqual(
                [path.name for path in list_video_files(folder)],
                ["a.MP4", "z.mov"],
            )

    def test_missing_folder_returns_no_candidates(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(list_video_files(Path(directory) / "missing"), [])

class PipelineSourceDiscoveryTests(unittest.TestCase):
    def test_selects_the_only_source_video_automatically(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            source = folder / "only.mp4"
            source.write_bytes(b"video")
            self.assertEqual(find_source(folder), source)

    def test_multiple_source_videos_require_an_explicit_choice(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "a.mp4").write_bytes(b"")
            (folder / "b.mov").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "Multiple source videos"):
                find_source(folder)

    def test_explicit_source_overrides_folder_candidates(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "a.mp4").write_bytes(b"")
            (folder / "b.mov").write_bytes(b"")
            selected = folder / "chosen.mkv"
            selected.write_bytes(b"")
            self.assertEqual(find_source(folder, selected), selected)


if __name__ == "__main__":
    unittest.main()

