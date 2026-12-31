import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from render_draft import ffmpeg_filter_path, validate_render


class RenderDraftTests(unittest.TestCase):
    def test_filter_path_uses_forward_slashes(self):
        rendered = ffmpeg_filter_path(Path("C:/Media/subtitles.srt"))
        self.assertNotIn(chr(92), rendered.replace(chr(92) + ":", ""))
        self.assertTrue(rendered.endswith("Media/subtitles.srt"))

    def test_filter_path_escapes_drive_colon(self):
        rendered = ffmpeg_filter_path(Path("D:/folder/file.srt"))
        self.assertIn("D" + chr(92) + ":", rendered)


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
