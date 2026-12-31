import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_phrase_pop_ass import build_ass, select_phrases


class PhrasePopTests(unittest.TestCase):
    def setUp(self):
        self.payload = {"segments": [
            {"start": 1.0, "end": 3.2, "text": "کیفیت بالای محصولات صنعتی",
             "words": [{"probability": 0.9} for _ in range(4)]},
            {"start": 4.0, "end": 4.7, "text": "این یک جمله معمولی است",
             "words": [{"probability": 0.98} for _ in range(5)]},
            {"start": 12.0, "end": 14.0, "text": "بسته بندی مقاوم و استاندارد",
             "words": [{"probability": 0.88} for _ in range(4)]},
        ]}

    def test_selects_only_confident_content_phrases(self):
        result = select_phrases(self.payload)
        self.assertEqual([x["text"] for x in result],
                         ["کیفیت بالای محصولات صنعتی", "بسته بندی مقاوم و استاندارد"])

    def test_phrase_spacing_limits_repetition(self):
        payload = {"segments": [
            {"start": 1.0, "end": 3.0, "text": "کیفیت بالای محصولات صنعتی",
             "words": [{"probability": 0.9} for _ in range(4)]},
            {"start": 5.0, "end": 7.0, "text": "بسته بندی مقاوم و استاندارد",
             "words": [{"probability": 0.95} for _ in range(4)]},
        ]}
        self.assertEqual(len(select_phrases(payload, min_gap=7.0)), 1)

    def test_builds_large_slide_up_phrase_overlay(self):
        phrase = {"start": 1.0, "end": 3.0, "text": "کیفیت محصولات صنعتی",
                  "emphasis_word": "محصولات"}
        output = build_ass([phrase])
        self.assertIn(r"\move(960,1056,960,910,0,340)", output)
        self.assertIn(r"{\fnSegoe UI Symbol\c&H0000D7FF&}✦", output)
        self.assertIn(r"\fscx82\fscy82\t(0,340,\fscx100\fscy100)", output)
        self.assertIn(r"{\c&H0000D7FF&}محصولات", output)
        self.assertEqual(output.count("Dialogue:"), 1)

    def test_empty_selection_produces_valid_empty_overlay(self):
        self.assertIn("[Events]", build_ass([]))
        self.assertNotIn("Dialogue:", build_ass([]))

    def test_rejects_malformed_transcript(self):
        with self.assertRaisesRegex(ValueError, "segments list"):
            select_phrases({"segments": None})


if __name__ == "__main__":
    unittest.main()
