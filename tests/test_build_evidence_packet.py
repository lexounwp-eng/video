import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_evidence_packet import build_packet, contact_sheet_page_count, safe_stem


class EvidencePacketTests(unittest.TestCase):
    def test_safe_stem_removes_unsafe_characters(self):
        self.assertEqual(safe_stem("جلسه مدیر / نسخه ۲"), "video")
        self.assertEqual(safe_stem("reference-video_01"), "reference-video_01")

    def test_contact_sheet_pages_include_all_frames(self):\n        self.assertEqual(contact_sheet_page_count(0), 0)\n        self.assertEqual(contact_sheet_page_count(1), 1)\n        self.assertEqual(contact_sheet_page_count(16), 1)\n        self.assertEqual(contact_sheet_page_count(17), 2)\n        self.assertEqual(contact_sheet_page_count(33), 3)\n\n    def test_contact_sheet_page_count_rejects_invalid_inputs(self):\n        with self.assertRaises(ValueError):\n            contact_sheet_page_count(-1)\n        with self.assertRaises(ValueError):\n            contact_sheet_page_count(10, 0)\n\n    def test_safe_stem_limits_length(self):
        self.assertEqual(len(safe_stem("a" * 120)), 80)

    def test_rejects_missing_video(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.mp4"
            with self.assertRaises(ValueError):
                build_packet(missing, Path(directory) / "out", "ffmpeg", "ffprobe")

    def test_rejects_frame_rate_outside_supported_range(self):
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "sample.mp4"
            video.write_bytes(b"placeholder")
            with self.assertRaises(ValueError):
                build_packet(video, Path(directory) / "out", "ffmpeg", "ffprobe", frame_rate=8)


if __name__ == "__main__":
    unittest.main()
