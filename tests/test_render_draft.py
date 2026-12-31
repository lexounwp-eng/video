import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from render_draft import ffmpeg_filter_path


class RenderDraftTests(unittest.TestCase):
    def test_filter_path_uses_forward_slashes(self):
        path = Path("C:/Media/subtitles.srt")
        self.assertEqual(ffmpeg_filter_path(path), r"C\:/Media/subtitles.srt")

    def test_filter_path_escapes_drive_colon(self):
        path = Path("D:/folder/file.srt")
        self.assertIn(r"D\:", ffmpeg_filter_path(path))


if __name__ == "__main__":
    unittest.main()
