import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from render_draft import build_subtitle_style, ffmpeg_filter_path, validate_render


class RenderDraftTests(unittest.TestCase):
    def test_filter_path_uses_forward_slashes(self):
        rendered = ffmpeg_filter_path(Path("C:/Media/subtitles.srt"))
        self.assertNotIn(chr(92), rendered.replace(chr(92) + ":", ""))
        self.assertTrue(rendered.endswith("Media/subtitles.srt"))

    def test_filter_path_escapes_drive_colon(self):
        rendered = ffmpeg_filter_path(Path("D:/folder/file.srt"))
        self.assertIn("D" + chr(92) + ":", rendered)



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


if __name__ == "__main__":
    unittest.main()
