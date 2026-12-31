import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from prepare_subtitles import normalize_text, prepare_captions, wrap_caption


class SubtitlePreparationTests(unittest.TestCase):
    def test_normalizes_persian_characters_and_spacing(self):
        self.assertEqual(normalize_text("  كیف  يک   تست ؟"), "کیف یک تست؟")

    def test_normalizes_persian_half_spaces_and_punctuation(self):
        self.assertEqual(normalize_text("مي خواهم كتاب ها را بهتر كنم, واقعا"), "می\u200cخواهم کتاب\u200cها را بهتر\u200cکنم، واقعا")

    def test_normalizes_arabic_yah_and_kaf_without_losing_persian_text(self):
        self.assertEqual(normalize_text("اين كلمه عربي نيست"), "این کلمه عربی نیست")

    def test_wraps_into_two_lines(self):
        lines = wrap_caption("این یک متن فارسی برای آزمایش خوانایی زیرنویس است", 20, 2)
        self.assertTrue(all(len(line.splitlines()) <= 2 for line in lines))
        self.assertTrue(all(len(part) <= 20 for line in lines for part in line.splitlines()))

    def test_preserves_words_and_timing_when_splitting(self):
        source = """1
00:00:00,000 --> 00:00:06,000
این یک متن طولانی فارسی است که باید برای خوانایی به چند بخش کوتاه تقسیم شود

"""
        output, report = prepare_captions(source, 18, 2)
        self.assertGreater(report["output_cues"], 1)
        self.assertEqual(report["input_cues"], 1)
        self.assertIn("خوانایی", output)
        self.assertTrue(output.startswith("1\n"))

    def test_normalizes_and_validates_output(self):
        source = """1
00:00:00,000 --> 00:00:02,000
اين متن با كاف عربي

"""
        output, _ = prepare_captions(source)
        self.assertIn("این متن با کاف عربی", output)


    def test_split_timing_uses_non_whitespace_character_weights(self):
        source = """1
00:00:00,000 --> 00:00:06,000
a b ccccccccc

"""
        output, _ = prepare_captions(source, 10, 1)
        self.assertIn("00:00:00,000 --> 00:00:01,091", output)

    def test_rejects_split_that_cannot_fit_distinct_millisecond_cues(self):
        source = """1
00:00:00,000 --> 00:00:00,001
این متن باید تقسیم شود چون طولانی است

"""
        with self.assertRaisesRegex(ValueError, "too short to split"):
            prepare_captions(source, 10, 1)

    def test_rejects_invalid_width(self):
        with self.assertRaises(ValueError):
            wrap_caption("متن آزمایشی", 5, 2)


if __name__ == "__main__":
    unittest.main()
