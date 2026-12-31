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
        slash = chr(92)
        self.assertIn("{" + slash + "c&H000000FF}", output)
        dialogues = [line for line in output.splitlines() if line.startswith("Dialogue:")]
        self.assertIn("{" + slash + "c&H000000FF} سلام", dialogues[0])
        self.assertIn("{" + slash + "c&H00FFFFFF} دنیا", dialogues[0])
        self.assertIn("{" + slash + "c&H00FFFFFF} سلام", dialogues[1])
        self.assertIn("{" + slash + "c&H000000FF} دنیا", dialogues[1])
        self.assertIn("Vazirmatn", output)
        self.assertIn("WrapStyle: 0", output)

    def test_wraps_long_segments_into_readable_word_groups(self):
        payload = {"segments": [{"words": [
            {"start": 0.0, "end": 0.2, "word": " one"},
            {"start": 0.2, "end": 0.4, "word": " two"},
            {"start": 0.4, "end": 0.6, "word": " six"},
            {"start": 0.6, "end": 0.8, "word": " ten"},
        ]}]}
        output = build_ass(payload, max_chars=8)
        dialogues = [line for line in output.splitlines() if line.startswith("Dialogue:")]
        self.assertEqual(len(dialogues), 4)
        self.assertIn("one", dialogues[0])
        self.assertIn("two", dialogues[0])
        self.assertNotIn("six", dialogues[0])
        self.assertIn("six", dialogues[2])
        self.assertIn("ten", dialogues[2])

    def test_rejects_out_of_order_or_overlapping_word_timestamps(self):
        payload = {"segments": [{"words": [
            {"start": 0.4, "end": 0.8, "word": " first"},
            {"start": 0.2, "end": 0.5, "word": " second"},
        ]}]}
        with self.assertRaisesRegex(ValueError, "overlap or are out of order"):
            build_ass(payload)

    def test_rejects_too_small_maximum_line_length(self):
        with self.assertRaisesRegex(ValueError, "at least 8"):
            build_ass(self.payload, max_chars=4)

    def test_rejects_missing_word_timestamps(self):
        with self.assertRaisesRegex(ValueError, "No word-level"):
            build_ass({"segments": [{"text": "hello"}]})

    def test_rejects_invalid_word_timing(self):
        payload = {"segments": [{"words": [{"start": 1, "end": 0, "word": "x"}]}]}
        with self.assertRaises(ValueError):
            build_ass(payload)


if __name__ == "__main__":
    unittest.main()
