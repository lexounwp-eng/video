import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from analyze_media import inspect_video, list_video_files, _number, _integer, _rotation


class NumericMetadataTests(unittest.TestCase):
    def test_number_rejects_boolean_values(self):
        self.assertIsNone(_number(True))
        self.assertIsNone(_number(False))

    def test_integer_rejects_boolean_values(self):
        self.assertIsNone(_integer(True))
        self.assertIsNone(_integer(False))

    def test_rotation_rejects_boolean_values(self):
        self.assertIsNone(_rotation({"side_data_list": [{"rotation": True}]}))


class VideoInspectionTests(unittest.TestCase):
    @patch("analyze_media.run_json")
    def test_rejects_media_without_video_stream(self, run_json):
        run_json.return_value = {"streams": [{"codec_type": "audio"}], "format": {"duration": "4"}}
        with self.assertRaisesRegex(ValueError, "no video stream"):
            inspect_video(Path("audio-only.mp4"))

    @patch("analyze_media.run_json")
    def test_rejects_invalid_video_dimensions(self, run_json):
        for dimensions in ({"width": 0, "height": 1080}, {"width": 1920, "height": -1},
                           {"width": True, "height": 1080}, {"height": 1080}):
            with self.subTest(dimensions=dimensions):
                run_json.return_value = {
                    "streams": [{"codec_type": "video", **dimensions}],
                    "format": {"duration": "4"},
                }
                with self.assertRaisesRegex(ValueError, "dimensions must be positive integers"):
                    inspect_video(Path("invalid-dimensions.mp4"))

    @patch("analyze_media.run_json")
    def test_ignores_malformed_rotation_side_data(self, run_json):
        run_json.return_value = {
            "streams": [{"codec_type": "video", "width": 1920, "height": 1080,
                         "side_data_list": [None, "invalid"]}],
            "format": {"duration": "4"},
        }
        self.assertIsNone(inspect_video(Path("malformed-rotation.mp4"))["video"]["rotation"])

    @patch("analyze_media.run_json")
    def test_rejects_non_finite_duration(self, run_json):
        run_json.return_value = {"streams": [{"codec_type": "video", "width": 1920, "height": 1080}], "format": {"duration": "nan"}}
        with self.assertRaisesRegex(ValueError, "finite positive"):
            inspect_video(Path("invalid.mp4"))

    @patch("analyze_media.run_json")
    def test_rejects_zero_duration(self, run_json):
        run_json.return_value = {"streams": [{"codec_type": "video", "width": 1920, "height": 1080}], "format": {"duration": "0"}}
        with self.assertRaisesRegex(ValueError, "finite positive"):
            inspect_video(Path("empty.mp4"))

    @patch("analyze_media.run_json")
    def test_rejects_non_object_probe_response(self, run_json):
        run_json.return_value = []
        with self.assertRaisesRegex(ValueError, "invalid media report"):
            inspect_video(Path("invalid.mp4"))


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
