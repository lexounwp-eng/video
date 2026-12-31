import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from render_draft import ffmpeg_filter_path


class RenderDraftTests(unittest.TestCase):
    def test_filter_path_uses_forward_slashes(self):
        rendered = ffmpeg_filter_path(Path("C:/Media/subtitles.srt"))
        self.assertNotIn(chr(92), rendered.replace(chr(92) + ":", ""))
        self.assertTrue(rendered.endswith("Media/subtitles.srt"))

    def test_filter_path_escapes_drive_colon(self):
        rendered = ffmpeg_filter_path(Path("D:/folder/file.srt"))
        self.assertIn("D" + chr(92) + ":", rendered)


if __name__ == "__main__":
    unittest.main()
