import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_reference_brief import build_reference_brief, render_markdown


class ReferenceBriefTests(unittest.TestCase):
    def test_includes_every_report_and_extracts_text_style_evidence(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            payload = {
                "status": "completed",
                "metadata": {"file": "caption_style.mp4", "duration_seconds": 9.5,
                             "width": 720, "height": 1280, "fps": 30},
                "visual": {
                    "estimated_cut_count": 2, "estimated_cuts_per_minute": 12.6,
                    "average_optical_flow_magnitude": 1.2, "average_brightness": 90,
                    "average_contrast": 40, "ocr_available": True,
                    "on_screen_text_observations": [{"time_seconds": 1, "boxes": []}],
                    "text_motion_tracks": [{
                        "text_examples": ["نمونه نوشته"], "first_seen_seconds": 1.0,
                        "last_seen_seconds": 2.0, "first_x": 0.5, "first_y": 0.82,
                        "width_ratio": 0.7, "height_ratio": 0.06,
                        "estimated_motion": "mostly_static", "text_color": "#FFFFFF",
                        "average_ocr_confidence": 82, "samples": 4
                    }],
                    "limitations": ["OCR ممکن است خطا کند"]
                }
            }
            (folder / "caption_style_motion_analysis.json").write_text(
                json.dumps(payload, ensure_ascii=False), encoding="utf-8"
            )
            second = {"status": "completed", "metadata": {"file": "cut_style.mp4"},
                      "visual": {"text_motion_tracks": [], "on_screen_text_observations": []}}
            (folder / "cut_style_motion_analysis.json").write_text(
                json.dumps(second), encoding="utf-8"
            )
            brief = build_reference_brief(folder)
            self.assertEqual(brief["reference_count"], 2)
            first = brief["references"][0]
            self.assertEqual(first["text_tracks"][0]["estimated_color"], "#FFFFFF")
            self.assertEqual(first["text_tracks"][0]["center_y_ratio"], 0.82)
            markdown = render_markdown(brief)
            self.assertIn("caption_style.mp4", markdown)
            self.assertIn("cut_style.mp4", markdown)
            self.assertIn("متن OCR", markdown)

    def test_fails_when_no_reference_reports_exist(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, "No reference motion reports"):
                build_reference_brief(Path(temp))


if __name__ == "__main__":
    unittest.main()
