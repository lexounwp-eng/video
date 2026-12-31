import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_reference_caption_ass import build_caption_ass, choose_emphasis_word


SRT = """1
00:00:01,000 --> 00:00:02,500
این یک نمونه برای نمایش کیفیت محصولات است

2
00:00:03,000 --> 00:00:04,200
ما تولید را با دستگاه انجام می‌دهیم
"""


class ReferenceCaptionAssTests(unittest.TestCase):
    def test_builds_complete_portrait_caption_track(self):
        ass, report = build_caption_ass(SRT)
        self.assertIn("PlayResX: 1080", ass)
        self.assertIn("PlayResY: 1920", ass)
        self.assertEqual(ass.count("Dialogue:"), 2)
        self.assertIn("&H00FFFFFF", ass)
        self.assertIn("&H00000000", ass)
        self.assertIn(r"{\c&H0000D7FF&}", ass)
        self.assertEqual(report["caption_count"], 2)
        self.assertEqual(report["style"]["animation"], "none; timed caption cuts only")

    def test_preserves_all_words_and_original_timing(self):
        ass, report = build_caption_ass(SRT)
        self.assertIn("این یک نمونه", ass)
        self.assertIn("ما تولید را", ass)
        self.assertIn("0:00:01.00,0:00:02.50", ass)
        self.assertIn("0:00:03.00,0:00:04.20", ass)
        self.assertEqual(report["source"], "cleaned SRT; wording and timing are not rewritten")

    def test_emphasis_is_deterministic_and_avoids_stop_words(self):
        self.assertEqual(choose_emphasis_word("این یک نمونه برای محصولات صنعتی"), "محصولات")
        self.assertIsNone(choose_emphasis_word("این و آن را به ما بده"))

    def test_rejects_landscape_canvas_and_invalid_srt(self):
        with self.assertRaisesRegex(ValueError, "portrait"):
            build_caption_ass(SRT, 1920, 1080)
        with self.assertRaisesRegex(ValueError, "invalid"):
            build_caption_ass("not an srt")


if __name__ == "__main__":
    unittest.main()
