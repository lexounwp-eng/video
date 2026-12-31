import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from scripts.validate_premiere_fcpxml import validate_fcpxml


class ValidatePremiereFCPXMLTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.media = self.root / "source.mp4"
        self.media.write_bytes(b"placeholder")
        self.xml = self.root / "timeline.fcpxml"
        self.write_xml()

    def tearDown(self):
        self.temp.cleanup()

    def write_xml(self, second_offset="1s", media_uri=None):
        uri = media_uri or self.media.resolve().as_uri()
        root = ET.Element("fcpxml", {"version": "1.10"})
        resources = ET.SubElement(root, "resources")
        ET.SubElement(resources, "format", {"id": "r1", "name": "Test", "frameDuration": "1/25s", "width": "1920", "height": "1080"})
        ET.SubElement(resources, "asset", {"id": "r2", "name": "source.mp4", "src": uri, "start": "0s", "duration": "2s", "hasVideo": "1", "hasAudio": "0", "format": "r1"})
        library = ET.SubElement(root, "library")
        event = ET.SubElement(library, "event", {"name": "Test"})
        project = ET.SubElement(event, "project", {"name": "Test"})
        sequence = ET.SubElement(project, "sequence", {"format": "r1", "duration": "2s", "tcStart": "0s", "tcFormat": "NDF", "audioLayout": "stereo", "audioRate": "48kHz"})
        spine = ET.SubElement(sequence, "spine")
        ET.SubElement(spine, "asset-clip", {"name": "Clip 1", "ref": "r2", "offset": "0s", "start": "0s", "duration": "1s"})
        ET.SubElement(spine, "asset-clip", {"name": "Clip 2", "ref": "r2", "offset": second_offset, "start": "1s", "duration": "1s"})
        ET.ElementTree(root).write(self.xml, encoding="utf-8", xml_declaration=True)

    def test_valid_timeline_and_existing_media_pass(self):
        report = validate_fcpxml(self.xml, self.media)
        self.assertTrue(report["valid"])
        self.assertEqual(report["clip_count"], 2)
        self.assertEqual(report["sequence_duration_seconds"], 2.0)

    def test_invalid_or_oversized_format_dimensions_are_rejected(self):
        for value in ("1920.5", "+1920", "0", str(10**400)):
            with self.subTest(value=value):
                tree = ET.parse(self.xml)
                tree.find("./resources/format").set("width", value)
                tree.write(self.xml, encoding="utf-8", xml_declaration=True)
                with self.assertRaisesRegex(ValueError, "Format width"):
                    validate_fcpxml(self.xml)
                self.write_xml()

    def test_gap_or_overlap_is_rejected(self):
        self.write_xml(second_offset="3/2s")
        with self.assertRaisesRegex(ValueError, "gap, overlap"):
            validate_fcpxml(self.xml)

    def test_missing_media_is_rejected(self):
        self.write_xml(media_uri=(self.root / "missing.mp4").resolve().as_uri())
        with self.assertRaisesRegex(ValueError, "does not exist"):
            validate_fcpxml(self.xml)

    def test_different_expected_media_is_rejected(self):
        other = self.root / "other.mp4"
        other.write_bytes(b"other")
        with self.assertRaisesRegex(ValueError, "different source"):
            validate_fcpxml(self.xml, other)

    def test_unknown_clip_reference_is_rejected(self):
        tree = ET.parse(self.xml)
        tree.find(".//asset-clip").set("ref", "missing")
        tree.write(self.xml, encoding="utf-8", xml_declaration=True)
        with self.assertRaisesRegex(ValueError, "unknown asset"):
            validate_fcpxml(self.xml)


    def test_non_frame_aligned_clip_timing_is_rejected(self):
        tree = ET.parse(self.xml)
        root = tree.getroot()
        root.find(".//asset").set("duration", "2001/1000s")
        root.find(".//sequence").set("duration", "2001/1000s")
        clips = root.findall(".//asset-clip")
        clips[0].set("duration", "1001/1000s")
        clips[1].set("offset", "1001/1000s")
        clips[1].set("start", "1001/1000s")
        clips[1].set("duration", "1s")
        tree.write(self.xml, encoding="utf-8", xml_declaration=True)
        with self.assertRaisesRegex(ValueError, "not aligned"):
            validate_fcpxml(self.xml)

    def test_duplicate_resource_ids_across_types_are_rejected(self):
        tree = ET.parse(self.xml)
        tree.find("./resources/asset").set("id", "r1")
        tree.write(self.xml, encoding="utf-8", xml_declaration=True)
        with self.assertRaisesRegex(ValueError, "globally unique"):
            validate_fcpxml(self.xml)

    def test_nonzero_source_asset_start_is_rejected(self):
        tree = ET.parse(self.xml)
        tree.find("./resources/asset").set("start", "1/25s")
        tree.write(self.xml, encoding="utf-8", xml_declaration=True)
        with self.assertRaisesRegex(ValueError, "must begin at zero"):
            validate_fcpxml(self.xml)

    def test_asset_and_sequence_format_must_match(self):
        tree = ET.parse(self.xml)
        resources = tree.find("./resources")
        ET.SubElement(resources, "format", {
            "id": "r3", "name": "Other", "frameDuration": "1/25s",
            "width": "1280", "height": "720",
        })
        tree.find(".//sequence").set("format", "r3")
        tree.write(self.xml, encoding="utf-8", xml_declaration=True)
        with self.assertRaisesRegex(ValueError, "same video format"):
            validate_fcpxml(self.xml)

    def test_sequence_duration_must_match_clip_coverage(self):
        tree = ET.parse(self.xml)
        tree.find(".//sequence").set("duration", "3s")
        tree.write(self.xml, encoding="utf-8", xml_declaration=True)
        with self.assertRaisesRegex(ValueError, "exactly cover"):
            validate_fcpxml(self.xml)


if __name__ == "__main__":
    unittest.main()
