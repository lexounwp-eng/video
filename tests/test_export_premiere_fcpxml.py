import sys
import unittest
import json
from types import SimpleNamespace
from unittest.mock import patch
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from export_premiere_fcpxml import build_fcpxml, frame_time, parse_rate, probe_media, seconds_to_frames
from validate_premiere_fcpxml import validate_fcpxml


class PremiereFcpXmlTests(unittest.TestCase):
    def setUp(self):
        self.plan = {
            "source_file": "source.mp4",
            "source_duration": 4.0,
            "segments": [
                {"source_in": 0, "source_out": 2, "decision": "REVIEW", "requires_human_review": True},
                {"source_in": 2, "source_out": 4, "decision": "REVIEW", "requires_human_review": True},
            ],
        }
        self.source = Path("source.mp4")
        self.media = {
            "rate": Fraction(25, 1), "duration": 4.0, "width": 1920, "height": 1080,
            "has_audio": True, "audio_rate": 48000, "audio_channels": 2,
        }

    def test_frame_time_is_exact_rational_seconds(self):
        self.assertEqual(frame_time(30, Fraction(30000, 1001)), "1001/1000s")

    def test_exports_xml_with_two_review_clips_and_external_media(self):
        xml = build_fcpxml(self.plan, self.source, self.media)
        root = ET.fromstring(xml)
        self.assertEqual(root.attrib["version"], "1.10")
        asset = root.find("./resources/asset")
        self.assertTrue(asset.attrib["src"].startswith("file:"))
        self.assertEqual(asset.attrib["hasAudio"], "1")
        clips = root.findall(".//spine/asset-clip")
        self.assertEqual(len(clips), 2)
        self.assertEqual(clips[0].attrib["start"], "0/1s")
        self.assertEqual(clips[1].attrib["start"], "2/1s")
        self.assertEqual(clips[1].attrib["offset"], "2/1s")
        self.assertEqual(root.find(".//sequence").attrib["duration"], "4/1s")

    def test_exported_fcpxml_passes_independent_preflight(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.mp4"
            source.write_bytes(b"test media placeholder")
            output = Path(directory) / "timeline.fcpxml"
            output.write_text(build_fcpxml(self.plan, source, self.media), encoding="utf-8")
            report = validate_fcpxml(output, source)
            self.assertTrue(report["valid"])
            self.assertEqual(report["clip_count"], 2)
            self.assertEqual(report["source_duration_seconds"], 4.0)

    def test_supports_fractional_frame_rate(self):
        media = {**self.media, "rate": Fraction(30000, 1001), "duration": 4.004}
        plan = {**self.plan, "source_duration": 4.004, "segments": [
            {"source_in": 0, "source_out": 4.004, "decision": "REVIEW", "requires_human_review": True}
        ]}
        root = ET.fromstring(build_fcpxml(plan, self.source, media))
        fmt = root.find("./resources/format")
        self.assertEqual(fmt.attrib["frameDuration"], "1001/30000s")

    def test_rejects_frame_gap(self):
        plan = {**self.plan, "segments": [
            self.plan["segments"][0],
            {**self.plan["segments"][1], "source_in": 2.04},
        ]}
        with self.assertRaises(ValueError):
            build_fcpxml(plan, self.source, self.media)

    def test_rejects_incomplete_coverage(self):
        with self.assertRaises(ValueError):
            build_fcpxml({**self.plan, "segments": [self.plan["segments"][0]]}, self.source, self.media)

    def test_rejects_clip_without_review_flag(self):
        plan = {**self.plan, "segments": [
            {**self.plan["segments"][0], "requires_human_review": False},
            self.plan["segments"][1],
        ]}
        with self.assertRaises(ValueError):
            build_fcpxml(plan, self.source, self.media)

    def test_rejects_media_duration_mismatch(self):
        with self.assertRaises(ValueError):
            build_fcpxml({**self.plan, "source_duration": 3.9}, self.source, self.media)

    @patch("export_premiere_fcpxml.subprocess.run")
    def test_probe_media_falls_back_to_format_duration(self, run):
        run.return_value = SimpleNamespace(
            returncode=0,
            stdout=json.dumps({
                "streams": [
                    {"codec_type": "video", "avg_frame_rate": "25/1",
                     "r_frame_rate": "25/1", "duration": "N/A",
                     "width": 1920, "height": 1080},
                    {"codec_type": "audio", "sample_rate": "48000", "channels": 2},
                ],
                "format": {"duration": "12.5"},
            }),
            stderr="",
        )
        media = probe_media(Path("source.mp4"))
        self.assertEqual(media["duration"], 12.5)
        self.assertEqual(media["rate"], Fraction(25, 1))
        self.assertTrue(media["has_audio"])

    @patch("export_premiere_fcpxml.subprocess.run")
    def test_probe_media_ignores_attached_cover_art(self, run):
        run.return_value = SimpleNamespace(
            returncode=0,
            stdout=json.dumps({
                "streams": [
                    {"codec_type": "video", "disposition": {"attached_pic": 1},
                     "avg_frame_rate": "1/1", "width": 600, "height": 600},
                    {"codec_type": "video", "avg_frame_rate": "30000/1001",
                     "r_frame_rate": "30000/1001", "duration": "4.004",
                     "width": 1920, "height": 1080},
                ],
                "format": {"duration": "4.004"},
            }),
            stderr="",
        )
        media = probe_media(Path("source.mp4"))
        self.assertEqual(media["width"], 1920)
        self.assertEqual(media["rate"], Fraction(30000, 1001))
        self.assertFalse(media["has_audio"])

    @patch("export_premiere_fcpxml.subprocess.run")
    def test_probe_media_rejects_invalid_audio_metadata(self, run):
        run.return_value = SimpleNamespace(
            returncode=0,
            stdout=json.dumps({
                "streams": [
                    {"codec_type": "video", "avg_frame_rate": "25/1",
                     "duration": "4", "width": 1920, "height": 1080},
                    {"codec_type": "audio", "sample_rate": "unknown", "channels": 2},
                ],
                "format": {"duration": "4"},
            }),
            stderr="",
        )
        with self.assertRaisesRegex(ValueError, "audio metadata"):
            probe_media(Path("source.mp4"))

    @patch("export_premiere_fcpxml.subprocess.run")
    def test_probe_media_rejects_missing_usable_video_stream(self, run):
        run.return_value = SimpleNamespace(
            returncode=0,
            stdout=json.dumps({
                "streams": [
                    {"codec_type": "video", "disposition": {"attached_pic": 1},
                     "avg_frame_rate": "1/1", "width": 600, "height": 600},
                ],
                "format": {"duration": "4"},
            }),
            stderr="",
        )
        with self.assertRaisesRegex(ValueError, "usable video stream"):
            probe_media(Path("source.mp4"))

    def test_rejects_duration_and_segment_timing_float_overflow(self):
        with self.assertRaisesRegex(ValueError, "source_duration"):
            build_fcpxml({**self.plan, "source_duration": 10**400}, self.source, self.media)
        with self.assertRaisesRegex(ValueError, "Source media metadata"):
            build_fcpxml(self.plan, self.source, {**self.media, "duration": 10**400})
        for field in ("source_in", "source_out"):
            segment = {**self.plan["segments"][0], field: 10**400}
            plan = {**self.plan, "segments": [segment, self.plan["segments"][1]]}
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "source timing"):
                build_fcpxml(plan, self.source, self.media)

    def test_seconds_to_frames_rejects_overflow_and_boolean_values(self):
        for value in (10**400, True, float("inf")):
            with self.subTest(value=type(value).__name__), self.assertRaises(ValueError):
                seconds_to_frames(value, Fraction(25, 1))

    def test_rejects_invalid_dimensions(self):
        with self.assertRaises(ValueError):
            build_fcpxml(self.plan, self.source, {**self.media, "width": 0})

    def test_rejects_boolean_and_non_integer_media_metadata(self):
        for field, value in (("width", True), ("height", 1080.5), ("audio_rate", True),
                             ("audio_channels", 2.5)):
            media = {**self.media, field: value}
            with self.subTest(field=field), self.assertRaises(ValueError):
                build_fcpxml(self.plan, self.source, media)

    @patch("export_premiere_fcpxml.subprocess.run")
    def test_probe_media_rejects_boolean_and_fractional_dimensions(self, run):
        for width in (True, 1920.5):
            payload = {
                "streams": [{"codec_type": "video", "avg_frame_rate": "25/1",
                             "duration": "4", "width": width, "height": 1080}],
                "format": {"duration": "4"},
            }
            run.return_value = SimpleNamespace(returncode=0, stdout=json.dumps(payload), stderr="")
            with self.subTest(width=width), self.assertRaisesRegex(ValueError, "dimensions"):
                probe_media(Path("source.mp4"))


if __name__ == "__main__":
    unittest.main()
