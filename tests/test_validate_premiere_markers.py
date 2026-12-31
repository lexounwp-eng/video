import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from validate_premiere_markers import validate_marker_sidecars


class PremiereMarkerValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.report = self.root / "markers.json"
        self.tsv = self.root / "markers.tsv"
        self.data = {
            "schema_version": 1,
            "source_duration": 4.0,
            "marker_count": 2,
            "automatic_edits_applied": 0,
            "markers": [
                {"time": 0.0, "duration": 0.0, "name": "Scene 1",
                 "comments": "Review manually", "kind": "scene"},
                {"time": 1.0, "duration": 0.5, "name": "Silence trim review",
                 "comments": "NOT approved; review first", "kind": "silence"},
            ],
        }
        self.write()

    def tearDown(self):
        self.temp.cleanup()

    def write(self):
        self.report.write_text(json.dumps(self.data), encoding="utf-8")

        def format_time(value):
            try:
                return f"{value:.3f}"
            except (OverflowError, ValueError):
                return "invalid"

        self.tsv.write_text(
            "".join("\t".join((format_time(m["time"]), format_time(m["duration"]),
                                   m["name"], m["comments"])) + "\n"
                    for m in self.data["markers"]),
            encoding="utf-8",
        )

    def test_valid_sidecars(self):
        result = validate_marker_sidecars(self.report, self.tsv, 4.0)
        self.assertTrue(result["valid"])
        self.assertEqual(result["marker_count"], 2)

    def test_rejects_source_duration_mismatch(self):
        with self.assertRaisesRegex(ValueError, "does not match"):
            validate_marker_sidecars(self.report, self.tsv, 5.0)

    def test_rejects_boolean_schema_version(self):
        self.data["schema_version"] = True
        self.write()
        with self.assertRaisesRegex(ValueError, "unsupported schema"):
            validate_marker_sidecars(self.report, self.tsv, 4.0)

    def test_rejects_float_schema_version(self):
        self.data["schema_version"] = 1.0
        self.write()
        with self.assertRaisesRegex(ValueError, "unsupported schema"):
            validate_marker_sidecars(self.report, self.tsv, 4.0)

    def test_rejects_non_integer_automatic_edit_count(self):
        self.data["automatic_edits_applied"] = 0.0
        self.write()
        with self.assertRaisesRegex(ValueError, "automatic edits"):
            validate_marker_sidecars(self.report, self.tsv, 4.0)

    def test_rejects_boolean_automatic_edit_count(self):
        self.data["automatic_edits_applied"] = False
        self.write()
        with self.assertRaisesRegex(ValueError, "automatic edits"):
            validate_marker_sidecars(self.report, self.tsv, 4.0)

    def test_rejects_automatic_edits(self):
        self.data["automatic_edits_applied"] = 1
        self.write()
        with self.assertRaisesRegex(ValueError, "automatic edits"):
            validate_marker_sidecars(self.report, self.tsv, 4.0)

    def test_rejects_report_count_mismatch(self):
        self.data["marker_count"] = 3
        self.write()
        with self.assertRaisesRegex(ValueError, "count is invalid"):
            validate_marker_sidecars(self.report, self.tsv, 4.0)

    def test_rejects_marker_outside_source(self):
        self.data["markers"][1]["time"] = 3.8
        self.write()
        with self.assertRaisesRegex(ValueError, "exceeds source duration"):
            validate_marker_sidecars(self.report, self.tsv, 4.0)

    def test_rejects_unsorted_markers(self):
        self.data["markers"].reverse()
        self.write()
        with self.assertRaisesRegex(ValueError, "not sorted"):
            validate_marker_sidecars(self.report, self.tsv, 4.0)

    def test_rejects_tsv_json_mismatch(self):
        self.tsv.write_text("0.000\t0.000\tWrong\tReview manually\n"
                            "1.000\t0.500\tSilence trim review\tNOT approved; review first\n",
                            encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "does not match"):
            validate_marker_sidecars(self.report, self.tsv, 4.0)

    def test_rejects_malformed_tsv_row(self):
        self.tsv.write_text("0.000\t0.000\tOnly three fields\n"
                            "1.000\t0.500\tSilence trim review\tComments\n",
                            encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "exactly four fields"):
            validate_marker_sidecars(self.report, self.tsv, 4.0)

    def test_rejects_oversized_integer_timing_without_overflow(self):
        for field in ("source_duration",):
            self.data[field] = 10 ** 1000
            self.write()
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "source duration"):
                validate_marker_sidecars(self.report, self.tsv, 4.0)
            self.data[field] = 4.0
        self.data["markers"][0]["time"] = 10 ** 1000
        self.write()
        with self.assertRaisesRegex(ValueError, "invalid timing"):
            validate_marker_sidecars(self.report, self.tsv, 4.0)
        self.data["markers"][0]["time"] = 0.0
        self.write()
        with self.assertRaisesRegex(ValueError, "Expected source duration"):
            validate_marker_sidecars(self.report, self.tsv, 10 ** 1000)

    def test_rejects_boolean_and_non_finite_timing_values(self):
        self.data["source_duration"] = True
        self.write()
        with self.assertRaisesRegex(ValueError, "source duration"):
            validate_marker_sidecars(self.report, self.tsv, 4.0)

        self.data["source_duration"] = 4.0
        self.data["markers"][0]["time"] = False
        self.write()
        with self.assertRaisesRegex(ValueError, "invalid timing"):
            validate_marker_sidecars(self.report, self.tsv, 4.0)

        self.data["markers"][0]["time"] = 0.0
        self.data["markers"][0]["duration"] = float("inf")
        self.write()
        with self.assertRaisesRegex(ValueError, "invalid timing"):
            validate_marker_sidecars(self.report, self.tsv, 4.0)

        self.data["markers"][0]["duration"] = 0.0
        self.write()
        with self.assertRaisesRegex(ValueError, "Expected source duration"):
            validate_marker_sidecars(self.report, self.tsv, True)

    def test_rejects_non_string_marker_kind(self):
        self.data["markers"][0]["kind"] = []
        self.write()
        with self.assertRaisesRegex(ValueError, "invalid kind"):
            validate_marker_sidecars(self.report, self.tsv, 4.0)

    def test_rejects_invalid_marker_kind(self):
        self.data["markers"][0]["kind"] = "cut"
        self.write()
        with self.assertRaisesRegex(ValueError, "invalid kind"):
            validate_marker_sidecars(self.report, self.tsv, 4.0)


if __name__ == "__main__":
    unittest.main()
