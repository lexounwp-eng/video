import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_word_highlight_ass import ass_time, build_ass


class WordHighlightAssTests(unittest.TestCase):
    def setUp(self):
        self.payload = {"segments": [{"words": [
            {"start": 0.0, "end": 0.4, "word": " سلام"},
            {"start": 0.4, "end": 0.9, "word": " دنیا"},
        ]}]}

    def test_ass_time_uses_centiseconds(self):
        self.assertEqual(ass_time(1.239), "0:00:01.24")

    def test_builds_one_dialogue_per_word_with_highlight_color(self):
        output = build_ass(self.payload)
        self.assertEqual(output.count("Dialogue:"), 2)
        self.assertIn(r"{\c&H000000FF}", output)
        self.assertIn("Vazirmatn", output)
        self.assertIn("WrapStyle: 0", output)

    def test_rejects_missing_word_timestamps(self):
        with self.assertRaisesRegex(ValueError, "No word-level"):
            build_ass({"segments": [{"text": "hello"}]})

    def test_rejects_invalid_word_timing(self):
        payload = {"segments": [{"words": [{"start": 1, "end": 0, "word": "x"}]}]}
        with self.assertRaises(ValueError):
            build_ass(payload)


if __name__ == "__main__":
    unittest.main()
