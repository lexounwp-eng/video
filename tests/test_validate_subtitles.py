import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from validate_subtitles import parse_srt, timestamp_seconds, validate_srt, validate_srt_file


VALID = """1
00:00:00,000 --> 00:00:01,200
سلام

2
00:00:01,300 --> 00:00:02,500
حالت چطوره؟
"""


class SubtitleValidationTests(unittest.TestCase):
    def test_timestamp_parser(self):
        self.assertEqual(timestamp_seconds("01:02:03,450"), 3723.45)

    def test_parses_utf8_bom_and_multiline_cues(self):
        cues = parse_srt("\ufeff" + VALID.replace("\n", "\r\n"))
        self.assertEqual(len(cues), 2)
        self.assertEqual(cues[0]["text"], "سلام")

    def test_accepts_valid_non_overlapping_cues(self):
        self.assertEqual(validate_srt(VALID, media_duration=3.0), [])

    def test_rejects_duplicate_cue_indices(self):
        text = VALID.replace("\n2\n", "\n1\n")
        errors = validate_srt(text)
        self.assertTrue(any("Duplicate subtitle cue index 1" in error for error in errors))

    def test_rejects_overlapping_cues(self):
        text = VALID.replace("00:00:01,300", "00:00:01,000")
        self.assertTrue(any("overlaps" in error for error in validate_srt(text)))

    def test_rejects_out_of_order_cues(self):
        text = VALID.replace("00:00:00,000 --> 00:00:01,200", "00:00:01,000 --> 00:00:01,200")
        text = text.replace("00:00:01,300 --> 00:00:02,500", "00:00:00,500 --> 00:00:02,500")
        errors = validate_srt(text)
        self.assertTrue(any("chronological order" in error for error in errors))

    def test_rejects_invalid_media_duration(self):
        for duration in (float("nan"), float("inf"), -float("inf"), True, False, 0, -1, "3.0", [], 10**400):
            with self.subTest(duration=duration):
                errors = validate_srt(VALID, duration)
                self.assertIn("Media duration must be a finite positive number.", errors)

    def test_rejects_cue_after_media_end(self):
        self.assertTrue(any("after media duration" in error for error in validate_srt(VALID, 2.0)))

    def test_rejects_invalid_timestamp(self):
        text = VALID.replace("00:00:00,000", "00:70:00,000")
        self.assertTrue(any("Out-of-range" in error for error in validate_srt(text)))

    def test_rejects_non_ascii_timestamp_digits(self):
        text = VALID.replace("00:00:00,000", "٠٠:٠٠:٠٠,٠٠٠")
        self.assertTrue(any("Invalid SRT timestamp" in error for error in validate_srt(text)))

    def test_rejects_non_positive_or_non_ascii_cue_indices(self):
        for index in ("0", "٠١", "-1"):
            with self.subTest(index=index):
                text = VALID.replace("\n1\n", "\n" + index + "\n", 1)
                self.assertTrue(any("cue index must be a positive ASCII integer" in error for error in validate_srt(text)))

    def test_rejects_oversized_cue_index(self):
        text = VALID.replace("\n1\n", "\n" + "9" * 400 + "\n", 1)
        self.assertTrue(any("cue index must be a positive ASCII integer" in error for error in validate_srt(text)))

    def test_rejects_timestamp_too_large_for_finite_seconds(self):
        text = VALID.replace("00:00:00,000", "9" * 400 + ":00:00,000")
        errors = validate_srt(text, media_duration=3.0)
        self.assertTrue(any("Out-of-range" in error for error in errors))

    def test_rejects_empty_subtitle(self):
        text = VALID.replace("سلام", "   ")
        self.assertTrue(validate_srt(text))

    def test_rejects_empty_file(self):
        self.assertTrue(validate_srt(""))

    def test_reads_srt_file(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "test.srt"
            path.write_text(VALID, encoding="utf-8-sig")
            self.assertEqual(validate_srt_file(path, 3.0), [])


if __name__ == "__main__":
    unittest.main()
