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

    def test_ass_time_rejects_non_finite_and_unrepresentable_values(self):
        for value in (float("nan"), float("inf"), -float("inf"), 1e308, 10**400, True, "1.0"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                ass_time(value)

    def test_builds_one_dialogue_per_word_with_highlight_color(self):
        output = build_ass(self.payload)
        self.assertEqual(output.count("Dialogue:"), 2)
        slash = chr(92)
        self.assertIn("{" + slash + "c&H000000FF}", output)
        dialogues = [line for line in output.splitlines() if line.startswith("Dialogue:")]
        self.assertIn("{" + slash + "c&H000000FF}سلام", dialogues[0])
        self.assertIn("{" + slash + "c&H00FFFFFF}دنیا", dialogues[0])
        self.assertIn("{" + slash + "c&H00FFFFFF}سلام", dialogues[1])
        self.assertIn("{" + slash + "c&H000000FF}دنیا", dialogues[1])
        self.assertIn("DanaFaNum Bold", output)
        self.assertIn("Language: fa", output)
        self.assertIn("Style: Default,DanaFaNum Bold,58,&H00FFFFFF,&H000000FF,&H00101010,&H80000000,-1,0,1,3,1,2,50,50,115,-1", output)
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

    def test_preserves_persian_word_order_and_spacing_in_ass_events(self):
        payload = {"segments": [{"words": [
            {"start": 0.0, "end": 0.3, "word": " سلام"},
            {"start": 0.3, "end": 0.7, "word": " دنیا"},
            {"start": 0.7, "end": 1.0, "word": "!"}
        ]}]}
        output = build_ass(payload)
        dialogues = [line for line in output.splitlines() if line.startswith("Dialogue:")]
        self.assertEqual(len(dialogues), 3)
        self.assertIn("سلام", dialogues[0])
        self.assertIn("دنیا", dialogues[0])
        self.assertIn("سلام", dialogues[1])
        self.assertIn("دنیا", dialogues[1])
        self.assertIn("!", dialogues[2])

    def test_escapes_ass_override_characters_in_persian_word_text(self):
        payload = {"segments": [{"words": [
            {"start": 0.0, "end": 0.5, "word": " متن{آزمایشی}"},
            {"start": 0.5, "end": 1.0, "word": " \u0641\u0627\u0631\u0633\u06cc"}
        ]}]}
        output = build_ass(payload)
        self.assertIn(r"\{آزمایشی\}", output)
        self.assertIn("فارسی", output)

    def test_rejects_invalid_word_objects_and_data_types(self):
        for bad_segment in (None, [], {"words": [None]}):
            with self.subTest(value=bad_segment), self.assertRaises(ValueError):
                build_ass({"segments": [bad_segment]})
        for field, value in (("start", True), ("end", "0.9"), ("word", 123),
                             ("word", None)):
            with self.subTest(field=field, value=value):
                word = {"start": 0.0, "end": 0.5, "word": " سلام"}
                word[field] = value
                with self.assertRaises(ValueError):
                    build_ass({"segments": [{"words": [word]}]})

    def test_rejects_out_of_order_or_overlapping_word_timestamps(self):
        payload = {"segments": [{"words": [
            {"start": 0.4, "end": 0.8, "word": " first"},
            {"start": 0.2, "end": 0.5, "word": " second"},
        ]}]}
        with self.assertRaisesRegex(ValueError, "overlap or are out of order"):
            build_ass(payload)

    def test_rejects_boolean_or_non_integer_style_values(self):
        for field, value in (("font_size", True), ("outline_width", False),
                             ("margin_v", True), ("font_size", 58.5)):
            kwargs = {field: value}
            with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, "style values"):
                build_ass(self.payload, **kwargs)

    def test_rejects_boolean_maximum_line_length(self):
        with self.assertRaisesRegex(ValueError, "Maximum subtitle line length"):
            build_ass(self.payload, max_chars=True)

    def test_rejects_too_small_maximum_line_length(self):
        with self.assertRaisesRegex(ValueError, "at least 8"):
            build_ass(self.payload, max_chars=4)

    def test_rejects_missing_word_timestamps(self):
        with self.assertRaisesRegex(ValueError, "No word-level"):
            build_ass({"segments": [{"text": "hello"}]})

    def test_rejects_word_timestamps_that_overflow_float_conversion(self):
        for field in ("start", "end"):
            word = {"start": 0.0, "end": 0.5, "word": " سلام"}
            word[field] = 10**400
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "Invalid word timing"):
                build_ass({"segments": [{"words": [word]}]})

    def test_rejects_invalid_word_timing(self):
        payload = {"segments": [{"words": [{"start": 1, "end": 0, "word": "x"}]}]}
        with self.assertRaises(ValueError):
            build_ass(payload)


if __name__ == "__main__":
    unittest.main()
