import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_keyframe_contact_sheet import build_contact_sheet


class KeyframeContactSheetTests(unittest.TestCase):
    def test_builds_html_contact_sheet(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "frame.jpg").write_bytes(b"fake-jpeg")
            manifest = folder / "keyframes.json"
            manifest.write_text(json.dumps({
                "source_file": "source.mp4",
                "duration_seconds": 4,
                "keyframes": [{"scene": 1, "timestamp": 2.0, "file": "frame.jpg"}],
            }), encoding="utf-8")
            output = folder / "contact_sheet.html"
            count = build_contact_sheet(manifest, output)
            self.assertEqual(count, 1)
            content = output.read_text(encoding="utf-8")
            self.assertIn("Scene 1", content)
            self.assertIn("2.000s", content)
            self.assertIn('src="frame.jpg"', content)

    def test_rejects_missing_image(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            manifest = folder / "keyframes.json"
            manifest.write_text(json.dumps({
                "keyframes": [{"scene": 1, "timestamp": 1, "file": "missing.jpg"}],
            }), encoding="utf-8")
            with self.assertRaises(ValueError):
                build_contact_sheet(manifest, folder / "out.html")

    def test_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            manifest = folder / "keyframes.json"
            manifest.write_text(json.dumps({
                "keyframes": [{"scene": 1, "timestamp": 1, "file": "../outside.jpg"}],
            }), encoding="utf-8")
            for unsafe_name in ("../outside.jpg", r"..\\outside.jpg", r"C:\\outside.jpg"):
                manifest.write_text(json.dumps({
                    "keyframes": [{"scene": 1, "timestamp": 1, "file": unsafe_name}],
                }), encoding="utf-8")
                with self.subTest(filename=unsafe_name), self.assertRaises(ValueError):
                    build_contact_sheet(manifest, folder / "out.html")

    def test_rejects_non_finite_timestamp(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "frame.jpg").write_bytes(b"jpeg")
            manifest = folder / "keyframes.json"
            manifest.write_text(json.dumps({
                "keyframes": [{"scene": 1, "timestamp": float("nan"), "file": "frame.jpg"}],
            }), encoding="utf-8")
            with self.assertRaises(ValueError):
                build_contact_sheet(manifest, folder / "out.html")


    def test_rejects_boolean_and_non_integer_columns(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "frame.jpg").write_bytes(b"jpeg")
            manifest = folder / "keyframes.json"
            manifest.write_text(json.dumps({
                "keyframes": [{"scene": 1, "timestamp": 1, "file": "frame.jpg"}],
            }), encoding="utf-8")
            for columns in (True, False, 2.5):
                with self.subTest(columns=columns), self.assertRaises(ValueError):
                    build_contact_sheet(manifest, folder / "out.html", columns)

    def test_rejects_boolean_and_oversized_numeric_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "frame.jpg").write_bytes(b"jpeg")
            manifest = folder / "keyframes.json"
            for field, value in (("scene", True), ("timestamp", False),
                                 ("timestamp", 10 ** 1000), ("scene", 10 ** 1000)):
                entry = {"scene": 1, "timestamp": 1, "file": "frame.jpg"}
                entry[field] = value
                manifest.write_text(json.dumps({"keyframes": [entry]}), encoding="utf-8")
                with self.subTest(field=field, value=str(value)[:20]), self.assertRaises(ValueError):
                    build_contact_sheet(manifest, folder / "out.html")

    def test_rejects_invalid_column_count(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "frame.jpg").write_bytes(b"jpeg")
            manifest = folder / "keyframes.json"
            manifest.write_text(json.dumps({
                "keyframes": [{"scene": 1, "timestamp": 1, "file": "frame.jpg"}],
            }), encoding="utf-8")
            with self.assertRaises(ValueError):
                build_contact_sheet(manifest, folder / "out.html", 0)


if __name__ == "__main__":
    unittest.main()
