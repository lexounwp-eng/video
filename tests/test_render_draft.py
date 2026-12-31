import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from render_draft import build_audio_filter, build_video_filter, build_subtitle_style, build_two_pass_audio_filter, ffmpeg_filter_path, measure_loudnorm, parse_ass_time, parse_loudnorm_measurements, validate_ass_file, validate_graphics_ass_file, validate_output_path, validate_render


class RenderDraftTests(unittest.TestCase):
    def test_filter_path_uses_forward_slashes(self):
        rendered = ffmpeg_filter_path(Path("C:/Media/subtitles.srt"))
        self.assertNotIn(chr(92), rendered.replace(chr(92) + ":", ""))
        self.assertTrue(rendered.endswith("Media/subtitles.srt"))

    def test_filter_path_escapes_drive_colon(self):
        rendered = ffmpeg_filter_path(Path("D:/folder/file.srt"))
        self.assertIn("D" + chr(92) + ":", rendered)




class AssSubtitleValidationTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(__file__).resolve().parent / "_test_word_highlight.ass"
        self.content = """[Script Info]
ScriptType: v4.00+
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:00.40,Default,,0,0,0,,Hello
Dialogue: 0,0:00:00.40,0:00:00.90,Default,,0,0,0,,World
"""

    def tearDown(self):
        if self.path.exists():
            self.path.unlink()

    def test_parses_ass_time(self):
        self.assertEqual(parse_ass_time("0:01:02.50"), 62.5)

    def test_accepts_valid_non_overlapping_events(self):
        self.path.write_text(self.content, encoding="utf-8")
        self.assertEqual(validate_ass_file(self.path, 1.0), [])

    def test_rejects_overlapping_events(self):
        self.path.write_text(self.content.replace("0:00:00.40,0:00:00.90", "0:00:00.30,0:00:00.90"), encoding="utf-8")
        self.assertTrue(any("overlap" in error for error in validate_ass_file(self.path, 1.0)))

    def test_rejects_events_after_source_duration(self):
        self.path.write_text(self.content, encoding="utf-8")
        self.assertTrue(any("after the source duration" in error for error in validate_ass_file(self.path, 0.5)))

    def test_rejects_empty_ass_file(self):
        self.path.write_text("[Events]\\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\\n", encoding="utf-8")
        self.assertTrue(any("no Dialogue" in error for error in validate_ass_file(self.path, 1.0)))



class GraphicsOverlayValidationTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(__file__).resolve().parent / "_test_graphics_overlay.ass"
        self.content = """[Script Info]
ScriptType: v4.00+
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,m 0 0 l 10 0 10 10 0 10
Dialogue: 2,0:00:00.00,0:00:01.00,Default,,0,0,0,,Callout
"""

    def tearDown(self):
        if self.path.exists():
            self.path.unlink()

    def test_accepts_intentionally_overlapping_graphics_layers(self):
        self.path.write_text(self.content, encoding="utf-8")
        self.assertEqual(validate_graphics_ass_file(self.path, 2.0), [])

    def test_rejects_graphics_events_after_source_duration(self):
        self.path.write_text(self.content, encoding="utf-8")
        self.assertTrue(any("outside the source duration" in error
                            for error in validate_graphics_ass_file(self.path, 0.5)))

    def test_rejects_graphics_ass_without_events(self):
        self.path.write_text("[Events]\\n", encoding="utf-8")
        self.assertTrue(any("no Dialogue" in error
                            for error in validate_graphics_ass_file(self.path, 2.0)))


class AudioNormalizationTests(unittest.TestCase):
    MEASUREMENTS = {
        "input_i": -20.0, "input_tp": -2.0, "input_lra": 4.0,
        "input_thresh": -30.0, "target_offset": 0.2,
    }

    def test_builds_default_loudnorm_filter(self):
        self.assertEqual(build_audio_filter(), "loudnorm=I=-16:TP=-1.5:LRA=11")

    def test_can_disable_normalization(self):
        self.assertIsNone(build_audio_filter("off"))

    def test_supports_custom_loudness_targets(self):
        self.assertEqual(build_audio_filter("loudnorm", -18, -2), "loudnorm=I=-18:TP=-2:LRA=11")

    def test_builds_two_pass_filter_from_measured_values(self):
        result = build_two_pass_audio_filter(-16, -1.5, self.MEASUREMENTS)
        self.assertIn("measured_I=-20", result)
        self.assertIn("measured_TP=-2", result)
        self.assertIn("linear=true", result)
        self.assertIn("print_format=summary", result)

    def test_parses_loudnorm_json_from_ffmpeg_log(self):
        log = "noise before\n{\n" + ",\n".join(
            f'  "{key}": "{value}"' for key, value in self.MEASUREMENTS.items()
        ) + "\n}\nnoise after"
        self.assertEqual(parse_loudnorm_measurements(log), self.MEASUREMENTS)

    def test_rejects_missing_or_non_finite_measurements(self):
        with self.assertRaises(ValueError):
            parse_loudnorm_measurements('{"input_i":"-20"}')
        invalid = dict(self.MEASUREMENTS, input_tp="inf")
        with self.assertRaises(ValueError):
            build_two_pass_audio_filter(-16, -1.5, invalid)

    def test_rejects_invalid_targets_and_modes(self):
        for args in (("other", -16, -1.5), ("loudnorm", -40, -1.5),
                     ("loudnorm", -16, 1), ("loudnorm", float("nan"), -1.5)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                build_audio_filter(*args)


class SubtitleStyleTests(unittest.TestCase):
    def test_builds_reference_friendly_white_bold_style(self):
        style = build_subtitle_style()
        self.assertIn("PrimaryColour=&H00FFFFFF", style)
        self.assertIn("Bold=1", style)
        self.assertIn("Alignment=2", style)

    def test_supports_custom_color_position_and_weight(self):
        style = build_subtitle_style(primary_color="&H0000FFFF", alignment=8,
                                     margin_v=80, bold=False)
        self.assertIn("PrimaryColour=&H0000FFFF", style)
        self.assertIn("Alignment=8", style)
        self.assertIn("MarginV=80", style)
        self.assertIn("Bold=0", style)

    def test_rejects_invalid_color(self):
        with self.assertRaises(ValueError):
            build_subtitle_style(primary_color="red")

    def test_rejects_invalid_font_size(self):
        with self.assertRaises(ValueError):
            build_subtitle_style(font_size=4)

    def test_rejects_font_injection_characters(self):
        with self.assertRaises(ValueError):
            build_subtitle_style(font="Arial,PrimaryColour=&H00FFFFFF")



class VideoFramingTests(unittest.TestCase):
    def test_crop_mode_fills_frame(self):
        value = build_video_filter(1920, 1080, "subtitles='captions.ass'", fit_mode="crop")
        self.assertIn("force_original_aspect_ratio=increase", value)
        self.assertIn("crop=1920:1080", value)

    def test_pad_mode_preserves_full_frame(self):
        value = build_video_filter(1920, 1080, "subtitles='captions.ass'", fit_mode="pad")
        self.assertIn("force_original_aspect_ratio=decrease", value)
        self.assertIn("pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=black", value)

    def test_graphics_overlay_is_applied_after_subtitles(self):
        value = build_video_filter(1080, 1920, "subtitles='captions.ass'",
                                   "subtitles='graphics.ass'", "crop")
        self.assertLess(value.index("captions.ass"), value.index("graphics.ass"))

    def test_rejects_invalid_dimensions_and_fit_mode(self):
        with self.assertRaises(ValueError):
            build_video_filter(0, 1080, "subtitles='captions.ass'")
        with self.assertRaisesRegex(ValueError, "even"):
            build_video_filter(1081, 1920, "subtitles='captions.ass'")
        with self.assertRaisesRegex(ValueError, "even"):
            build_video_filter(1080, 1921, "subtitles='captions.ass'")
        with self.assertRaises(ValueError):
            build_video_filter(1080, 1920, "subtitles='captions.ass'", fit_mode="stretch")


class OutputPathSafetyTests(unittest.TestCase):
    def test_rejects_output_equal_to_source(self):
        source = Path("original.mp4")
        with self.assertRaisesRegex(ValueError, "refusing to overwrite"):
            validate_output_path(source, source)

    def test_accepts_separate_output_path(self):
        validate_output_path(Path("original.mp4"), Path("draft.mp4"))


class RenderValidationTests(unittest.TestCase):
    def setUp(self):
        self.source = {
            "format": {"duration": "37.4"},
            "streams": [{"codec_type": "video"}, {"codec_type": "audio"}],
        }
        self.rendered = {
            "format": {"duration": "37.4", "size": "123456"},
            "streams": [
                {"codec_type": "video", "width": 1080, "height": 1920},
                {"codec_type": "audio"},
            ],
        }

    def test_accepts_valid_vertical_render(self):
        self.assertEqual(validate_render(self.source, self.rendered, 1080, 1920), [])

    def test_rejects_wrong_dimensions(self):
        self.rendered["streams"][0]["width"] = 720
        self.assertTrue(any("dimensions" in e for e in validate_render(self.source, self.rendered, 1080, 1920)))

    def test_rejects_duration_mismatch(self):
        self.rendered["format"]["duration"] = "30.0"
        self.assertTrue(any("Duration mismatch" in e for e in validate_render(self.source, self.rendered, 1080, 1920)))

    def test_rejects_missing_audio(self):
        self.rendered["streams"] = [self.rendered["streams"][0]]
        self.assertTrue(any("no audio" in e for e in validate_render(self.source, self.rendered, 1080, 1920)))

    def test_rejects_empty_output(self):
        self.rendered["format"]["size"] = "0"
        self.assertTrue(any("empty" in e for e in validate_render(self.source, self.rendered, 1080, 1920)))

    def test_rejects_non_finite_durations(self):
        self.rendered["format"]["duration"] = "nan"
        self.assertTrue(any("finite positive" in e for e in validate_render(self.source, self.rendered, 1080, 1920)))

    def test_rejects_malformed_duration_and_size(self):
        self.rendered["format"]["duration"] = "not-a-number"
        self.rendered["format"]["size"] = "unknown"
        errors = validate_render(self.source, self.rendered, 1080, 1920)
        self.assertTrue(any("finite positive" in e for e in errors))
        self.assertTrue(any("invalid reported size" in e for e in errors))

    def test_handles_malformed_stream_collection(self):
        self.rendered["streams"] = None
        errors = validate_render(self.source, self.rendered, 1080, 1920)
        self.assertTrue(any("no video stream" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
