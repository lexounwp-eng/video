import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from analyze_visual_style import PIXELS, align_visual_sequences, analyze_visual_style, build_html_report, descriptor_distance, describe_rgb, read_manifest


class VisualStyleTests(unittest.TestCase):
    def test_descriptor_and_identical_distance(self):
        frame = bytes([120, 90, 60]) * PIXELS
        descriptor = describe_rgb(frame)
        self.assertEqual(len(descriptor["histogram"]), 24)
        self.assertEqual(descriptor_distance(descriptor, descriptor), 0.0)

    def test_rejects_wrong_rgb_buffer_size(self):
        with self.assertRaises(ValueError):
            describe_rgb(b"short")

    def test_distance_is_bounded_and_detects_color_difference(self):
        warm = describe_rgb(bytes([220, 100, 40]) * PIXELS)
        cool = describe_rgb(bytes([30, 100, 220]) * PIXELS)
        distance = descriptor_distance(warm, cool)
        self.assertGreater(distance, 0)
        self.assertLessEqual(distance, 1)

    def test_distance_breakdown_is_bounded_and_exposes_each_visual_dimension(self):
        from analyze_visual_style import descriptor_distance_breakdown

        warm = describe_rgb(bytes([220, 100, 40]) * PIXELS)
        cool = describe_rgb(bytes([30, 100, 220]) * PIXELS)
        breakdown = descriptor_distance_breakdown(warm, cool)
        self.assertEqual(set(breakdown), {"histogram", "brightness", "saturation", "warmth", "edge"})
        self.assertTrue(all(0 <= value <= 1 for value in breakdown.values()))
        self.assertGreater(breakdown["histogram"], 0)

    def test_sequence_alignment_is_monotonic_and_review_only(self):
        items_source = [
            {"scene": 1, "timestamp": 1.0},
            {"scene": 2, "timestamp": 2.0},
        ]
        items_reference = [
            {"scene": 4, "timestamp": 1.0},
            {"scene": 5, "timestamp": 2.0},
            {"scene": 6, "timestamp": 3.0},
        ]
        first = describe_rgb(bytes([40, 80, 120]) * PIXELS)
        second = describe_rgb(bytes([180, 120, 60]) * PIXELS)
        result = align_visual_sequences(
            items_source, items_reference, [first, second], [first, second, first]
        )
        path = result["path"]
        self.assertEqual(path[0]["source_scene"], 1)
        self.assertEqual(path[-1]["source_scene"], 2)
        self.assertEqual(path[0]["reference_scene"], 4)
        self.assertEqual(path[-1]["reference_scene"], 6)
        self.assertTrue(all(
            later["source_scene"] >= earlier["source_scene"]
            and later["reference_scene"] >= earlier["reference_scene"]
            for earlier, later in zip(path, path[1:])
        ))
        self.assertTrue(result["requires_human_review"])
        self.assertEqual(result["automatic_edits_applied"], 0)

    def test_sequence_alignment_uses_relative_shot_duration_when_available(self):
        source = [
            {"scene": 1, "timestamp": 1.0, "start": 0.0, "end": 2.0},
            {"scene": 2, "timestamp": 4.0, "start": 2.0, "end": 6.0},
        ]
        reference = [
            {"scene": 1, "timestamp": 0.5, "start": 0.0, "end": 1.0},
            {"scene": 2, "timestamp": 2.0, "start": 1.0, "end": 3.0},
        ]
        descriptor = describe_rgb(bytes([90, 110, 130]) * PIXELS)
        result = align_visual_sequences(source, reference, [descriptor, descriptor], [descriptor, descriptor])
        self.assertTrue(result["duration_aware"])
        self.assertIn("relative shot duration", result["method"])
        self.assertIn("relative_duration_distance", result["path"][0])
        self.assertEqual(result["path"][0]["relative_duration_distance"], 0.0)

    def test_sequence_alignment_falls_back_when_duration_metadata_is_missing(self):
        items = [{"scene": 1, "timestamp": 0.5}]
        descriptor = describe_rgb(bytes([90, 110, 130]) * PIXELS)
        result = align_visual_sequences(items, items, [descriptor], [descriptor])
        self.assertFalse(result["duration_aware"])
        self.assertIsNone(result["path"][0]["relative_duration_distance"])

    def test_sequence_alignment_rejects_invalid_scene_interval_midpoint(self):
        source = [{"scene": 1, "timestamp": 0.7, "start": 0.0, "end": 1.0}]
        descriptor = describe_rgb(bytes([90, 110, 130]) * PIXELS)
        with self.assertRaisesRegex(ValueError, "midpoint"):
            align_visual_sequences(source, source, [descriptor], [descriptor])

    def test_sequence_alignment_reports_scene_coverage(self):
        items = [{"scene": 1, "timestamp": 0.5}, {"scene": 2, "timestamp": 1.5}]
        descriptor = describe_rgb(bytes([80, 100, 120]) * PIXELS)
        result = align_visual_sequences(items, items, [descriptor, descriptor], [descriptor, descriptor])
        self.assertEqual(result["path_length"], 2)
        self.assertEqual(result["source_scene_coverage"], 1.0)
        self.assertEqual(result["reference_scene_coverage"], 1.0)

    def test_sequence_alignment_rejects_non_monotonic_scene_metadata(self):
        items = [{"scene": 2, "timestamp": 0.5}, {"scene": 1, "timestamp": 1.5}]
        descriptor = describe_rgb(bytes([80, 100, 120]) * PIXELS)
        with self.assertRaisesRegex(ValueError, "strictly increasing"):
            align_visual_sequences(items, items, [descriptor, descriptor], [descriptor, descriptor])

    def test_sequence_alignment_rejects_timestamps_that_overflow_float(self):
        descriptor = describe_rgb(bytes([80, 100, 120]) * PIXELS)
        items = [{"scene": 1, "timestamp": 10**400}]
        with self.assertRaisesRegex(ValueError, "timestamps"):
            align_visual_sequences(items, items, [descriptor], [descriptor])

    def test_sequence_alignment_rejects_duration_values_that_overflow_float(self):
        descriptor = describe_rgb(bytes([80, 100, 120]) * PIXELS)
        items = [{"scene": 1, "timestamp": 0.5, "start": 0, "end": 10**400}]
        with self.assertRaisesRegex(ValueError, "duration metadata"):
            align_visual_sequences(items, items, [descriptor], [descriptor])

    def test_sequence_alignment_rejects_invalid_timestamps(self):
        items = [{"scene": 1, "timestamp": 0.5}, {"scene": 2, "timestamp": float("nan")}]
        descriptor = describe_rgb(bytes([80, 100, 120]) * PIXELS)
        with self.assertRaisesRegex(ValueError, "timestamps"):
            align_visual_sequences(items, items, [descriptor, descriptor], [descriptor, descriptor])

    def test_sequence_alignment_rejects_malformed_descriptors(self):
        items = [{"scene": 1, "timestamp": 0.5}]
        malformed = {"histogram": [0.5], "brightness": 0.5, "saturation": 0.5, "warmth": 0.5, "edge": 0.5}
        with self.assertRaisesRegex(ValueError, "24 values"):
            align_visual_sequences(items, items, [malformed], [malformed])

    def test_descriptor_distance_rejects_values_that_overflow_float(self):
        descriptor = describe_rgb(bytes([80, 100, 120]) * PIXELS)
        invalid = dict(descriptor)
        invalid["brightness"] = 10**400
        with self.assertRaisesRegex(ValueError, "finite"):
            descriptor_distance(descriptor, invalid)

    def test_descriptor_distance_rejects_non_finite_values(self):
        descriptor = describe_rgb(bytes([80, 100, 120]) * PIXELS)
        invalid = dict(descriptor)
        invalid["brightness"] = float("inf")
        with self.assertRaisesRegex(ValueError, "finite"):
            descriptor_distance(descriptor, invalid)

    def test_sequence_alignment_rejects_boolean_or_string_duration_metadata(self):
        descriptor = describe_rgb(bytes([90, 110, 130]) * PIXELS)
        for start, end in ((False, 1.0), (0.0, "1.0")):
            items = [{"scene": 1, "timestamp": 0.5, "start": start, "end": end}]
            with self.subTest(start=start, end=end), self.assertRaisesRegex(ValueError, "numeric and finite"):
                align_visual_sequences(items, items, [descriptor], [descriptor])

    def test_sequence_alignment_rejects_partial_duration_metadata(self):
        source = [
            {"scene": 1, "timestamp": 0.5, "start": 0.0, "end": 1.0},
            {"scene": 2, "timestamp": 1.5, "start": 1.0},
        ]
        descriptor = describe_rgb(bytes([90, 110, 130]) * PIXELS)
        with self.assertRaisesRegex(ValueError, "every shot"):
            align_visual_sequences(source, source, [descriptor, descriptor], [descriptor, descriptor])

    def test_sequence_alignment_rejects_non_contiguous_intervals(self):
        items = [
            {"scene": 1, "timestamp": 0.5, "start": 0.0, "end": 1.0},
            {"scene": 2, "timestamp": 1.6, "start": 1.2, "end": 2.0},
        ]
        descriptor = describe_rgb(bytes([90, 110, 130]) * PIXELS)
        with self.assertRaisesRegex(ValueError, "contiguous"):
            align_visual_sequences(items, items, [descriptor, descriptor], [descriptor, descriptor])

    def test_manifest_rejects_out_of_order_scene_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "a.jpg").write_bytes(b"image")
            (folder / "b.jpg").write_bytes(b"image")
            manifest = folder / "keyframes.json"
            manifest.write_text(json.dumps({"keyframes": [
                {"scene": 2, "timestamp": 0.5, "file": "a.jpg"},
                {"scene": 1, "timestamp": 1.5, "file": "b.jpg"},
            ]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "out-of-order"):
                read_manifest(manifest)

    def test_manifest_rejects_boolean_or_string_scene_and_timestamp(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "a.jpg").write_bytes(b"image")
            manifest = folder / "keyframes.json"
            invalid_metadata = ((True, 0.5), (1, "0.5"), ("1", 0.5))
            for scene, timestamp in invalid_metadata:
                with self.subTest(scene=scene, timestamp=timestamp):
                    manifest.write_text(json.dumps({"keyframes": [
                        {"scene": scene, "timestamp": timestamp, "file": "a.jpg"}
                    ]}), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "numeric and finite"):
                        read_manifest(manifest)

    def test_manifest_rejects_partial_scene_intervals(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "a.jpg").write_bytes(b"image")
            (folder / "b.jpg").write_bytes(b"image")
            manifest = folder / "keyframes.json"
            manifest.write_text(json.dumps({"keyframes": [
                {"scene": 1, "timestamp": 0.5, "start": 0, "end": 1, "file": "a.jpg"},
                {"scene": 2, "timestamp": 1.5, "file": "b.jpg"},
            ]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "start and end"):
                read_manifest(manifest)

    def test_manifest_rejects_interval_gap_and_incomplete_coverage(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            for name in ("a.jpg", "b.jpg"):
                (folder / name).write_bytes(b"image")
            manifest = folder / "keyframes.json"
            manifest.write_text(json.dumps({"duration_seconds": 2.0, "keyframes": [
                {"scene": 1, "timestamp": 0.5, "start": 0, "end": 1, "file": "a.jpg"},
                {"scene": 2, "timestamp": 1.6, "start": 1.2, "end": 2, "file": "b.jpg"},
            ]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "contiguous"):
                read_manifest(manifest)
            manifest.write_text(json.dumps({"duration_seconds": 2.5, "keyframes": [
                {"scene": 1, "timestamp": 0.5, "start": 0, "end": 1, "file": "a.jpg"},
                {"scene": 2, "timestamp": 1.5, "start": 1, "end": 2, "file": "b.jpg"},
            ]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "cover the manifest duration"):
                read_manifest(manifest)

    def test_manifest_rejects_boolean_or_string_interval_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "a.jpg").write_bytes(b"image")
            manifest = folder / "keyframes.json"
            invalid_intervals = ((False, 1.0), (0.0, "1.0"))
            for start, end in invalid_intervals:
                with self.subTest(start=start, end=end):
                    manifest.write_text(json.dumps({"keyframes": [
                        {"scene": 1, "timestamp": 0.5, "start": start, "end": end, "file": "a.jpg"}
                    ]}), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "numeric and finite"):
                        read_manifest(manifest)

    def test_manifest_rejects_oversized_interval_and_duration_values(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "a.jpg").write_bytes(b"image")
            manifest = folder / "keyframes.json"
            for payload in (
                {"keyframes": [{"scene": 1, "timestamp": 0.5,
                                "start": 0, "end": 10**400, "file": "a.jpg"}]},
                {"duration_seconds": 10**400,
                 "keyframes": [{"scene": 1, "timestamp": 0.5,
                                "start": 0, "end": 1, "file": "a.jpg"}]},
            ):
                manifest.write_text(json.dumps(payload), encoding="utf-8")
                with self.subTest(payload=payload), self.assertRaises(ValueError):
                    read_manifest(manifest)

    def test_manifest_rejects_boolean_or_string_duration(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "a.jpg").write_bytes(b"image")
            manifest = folder / "keyframes.json"
            for duration in (True, "1.0"):
                with self.subTest(duration=duration):
                    manifest.write_text(json.dumps({"duration_seconds": duration, "keyframes": [
                        {"scene": 1, "timestamp": 0.5, "start": 0.0, "end": 1.0, "file": "a.jpg"}
                    ]}), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "numeric and finite"):
                        read_manifest(manifest)

    def test_manifest_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            manifest = folder / "keyframes.json"
            manifest.write_text(json.dumps({"keyframes": [
                {"scene": 1, "timestamp": 0.5, "file": "../outside.jpg"}
            ]}), encoding="utf-8")
            with self.assertRaises(ValueError):
                read_manifest(manifest)

    def test_report_ranks_nearest_visual_reference_and_never_edits(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            for name in ("s.jpg", "r1.jpg", "r2.jpg"):
                (folder / name).write_bytes(b"image")
            source = folder / "source.json"
            reference = folder / "reference.json"
            source.write_text(json.dumps({"keyframes": [
                {"scene": 1, "timestamp": 1, "file": "s.jpg"}
            ]}), encoding="utf-8")
            reference.write_text(json.dumps({"keyframes": [
                {"scene": 1, "timestamp": 2, "file": "r1.jpg"},
                {"scene": 2, "timestamp": 4, "file": "r2.jpg"}
            ]}), encoding="utf-8")
            identical = describe_rgb(bytes([100, 120, 140]) * PIXELS)
            different = describe_rgb(bytes([220, 40, 20]) * PIXELS)
            with patch("analyze_visual_style.extract_descriptor", side_effect=[
                identical, different, identical
            ]):
                report = analyze_visual_style(source, reference)
            self.assertEqual(report["matches"][0]["closest_reference_scenes"][0]["reference_scene"], 2)
            color_match = report["matches"][0]["color_match"]
            self.assertEqual(color_match["reference_scene"], 2)
            self.assertEqual(color_match["brightness"], 1.0)
            self.assertEqual(color_match["saturation"], 1.0)
            self.assertTrue(color_match["applicable"])
            self.assertTrue(color_match["requires_human_review"])
            self.assertEqual(report["automatic_edits_applied"], 0)
            self.assertTrue(report["matches"][0]["requires_human_review"])
            self.assertIn("semantic meaning", report["limitations"][0])
            self.assertEqual(report["matches"][0]["source_file"], "s.jpg")
            self.assertEqual(report["matches"][0]["closest_reference_scenes"][0]["reference_file"], "r1.jpg")
            html_path = folder / "review.html"
            page = build_html_report(report, source, reference, html_path)
            self.assertIn("Source scene 1", page)
            self.assertIn("Reference scene 1", page)
            self.assertIn("s.jpg", page)
            self.assertIn("no edits were applied", page)
            self.assertIn("Source scene coverage: 100.0%", page)
            self.assertIn("Reference scene coverage: 100.0%", page)
            self.assertIn("Duration-aware: no", page)
            self.assertIn("Warmth ", page)
            self.assertIn("Edges ", page)


if __name__ == "__main__":
    unittest.main()
