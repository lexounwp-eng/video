import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from analyze_media import list_video_files


class VideoSelectionTests(unittest.TestCase):
    def test_lists_supported_video_files_only(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "clip.mp4").touch()
            (folder / "notes.txt").touch()
            (folder / "second.MOV").touch()
            self.assertEqual(
                [p.name for p in list_video_files(folder)],
                ["clip.mp4", "second.MOV"],
            )

    def test_explicit_source_overrides_folder_contents(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root / "default"
            folder.mkdir()
            (folder / "default.mp4").touch()
            external = root / "chosen.mp4"
            external.touch()
            self.assertEqual(list_video_files(folder, external), [external.resolve()])

    def test_rejects_missing_explicit_source(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):
                list_video_files(Path(temp), Path(temp) / "missing.mp4")

    def test_rejects_non_video_explicit_source(self):
        with tempfile.TemporaryDirectory() as temp:
            file = Path(temp) / "notes.txt"
            file.touch()
            with self.assertRaises(ValueError):
                list_video_files(Path(temp), file)


if __name__ == "__main__":
    unittest.main()
