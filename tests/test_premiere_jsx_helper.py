from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "adobe" / "import_fcp7_xml_to_prproj.jsx"


class PremiereProjectHelperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SCRIPT.read_text(encoding="utf-8")

    def test_selects_legacy_fcp7_xml_not_modern_fcpxml(self):
        self.assertIn("/\\.xml$/i", self.source)
        self.assertNotIn("/\\.fcpxml$/i", self.source)

    def test_validates_fcp7_xmeml_version_before_opening_project(self):
        self.assertIn('fcp7XmlFile.encoding = "UTF-8"', self.source)
        self.assertIn('var xmlText = fcp7XmlFile.read()', self.source)
        self.assertIn('<xmeml\\b', self.source)
        self.assertIn('version\\s*=', self.source)
        self.assertIn('["', self.source)
        self.assertIn("']5", self.source)
        self.assertIn('>/i.test(xmlText)', self.source)
        self.assertIn('Modern FCPXML and unrelated XML files are not accepted', self.source)

    def test_uses_documented_premiere_fcpxml_api(self):
        self.assertIn("app.openFCPXML(fcp7XmlFile.fsName, projectFile.fsName)", self.source)

    def test_checks_api_availability_before_use(self):
        self.assertIn('typeof app === "undefined" || !app.openFCPXML', self.source)

    def test_refuses_to_overwrite_existing_project(self):
        self.assertIn("if (projectFile.exists)", self.source)
        self.assertIn("this tool never overwrites an existing project", self.source)

    def test_verifies_created_project_is_nonempty(self):
        self.assertIn("!projectFile.exists || projectFile.length <= 0", self.source)

    def test_verifies_active_project_path_matches_destination(self):
        self.assertIn("app.project.path", self.source)
        self.assertIn("normalizePath(app.project.path) !== normalizePath(projectFile.fsName)", self.source)

    def test_requires_at_least_one_imported_sequence(self):
        self.assertIn("app.project.sequences.numSequences", self.source)
        self.assertIn("app.project.sequences.numSequences < 1", self.source)

    def test_requires_at_least_one_video_clip_in_imported_sequence(self):
        self.assertIn("sequence.videoTracks.numTracks", self.source)
        self.assertIn("videoTrack.clips.numItems", self.source)
        self.assertIn("videoClipCount < 1", self.source)
        self.assertIn("Video clips verified: " + '" + videoClipCount', self.source)

    def test_optionally_imports_review_marker_tsv(self):
        self.assertIn('Optionally select the generated review markers TSV', self.source)
        self.assertIn('sequence.markers.createMarker(markerData.time)', self.source)
        self.assertIn('marker.name = markerData.name', self.source)
        self.assertIn('marker.comments = markerData.comments', self.source)
        self.assertIn('marker.end = markerData.time + markerData.duration', self.source)
        self.assertNotIn("if (markerData.duration > 0)", self.source)
        self.assertIn('Review markers imported: ', self.source)
        self.assertIn('sequence.markers.numMarkers - markerCountBefore !== markerCount', self.source)

    def test_rolls_back_partially_created_markers_on_import_failure(self):
        self.assertIn("var createdMarkers = []", self.source)
        self.assertIn("sequence.markers.deleteMarker(createdMarkers[rollbackIndex])", self.source)
        self.assertIn("markerCount = 0", self.source)
        self.assertIn("sequence.markers.deleteMarker(createdMarkers[rollbackIndex]) === false", self.source)
        self.assertIn("sequence.markers.numMarkers === markerCountBefore", self.source)
        self.assertIn("All newly created markers were removed", self.source)
        self.assertIn("marker rollback could not be fully verified", self.source)

    def test_marker_import_can_be_skipped(self):
        self.assertIn('if (markerFile)', self.source)
        self.assertIn('Review markers imported: " + markerCount', self.source)

    def test_validates_marker_sidecar_rows_and_times(self):
        self.assertIn('fields.length !== 4', self.source)
        self.assertIn('parsedMarkers.length >= 500', self.source)
        self.assertIn('markerFile.encoding = "UTF-8"', self.source)
        self.assertIn('!isFinite(markerTime)', self.source)
        self.assertIn('!isFinite(markerDuration)', self.source)
        self.assertIn('var sequenceEndTicks = Number(sequence.end)', self.source)
        self.assertIn('var ticksPerSecond = 254016000000', self.source)
        self.assertIn('sequenceDurationSeconds = sequenceEndTicks / ticksPerSecond', self.source)
        self.assertIn('markerTime > sequenceDurationSeconds + 0.001', self.source)
        self.assertIn('markerEnd > sequenceDurationSeconds + 0.001', self.source)
        self.assertIn('falls outside the sequence duration', self.source)
        self.assertIn('markerTime < 0 || markerDuration < 0', self.source)

    def test_does_not_quit_premiere_or_delete_user_files(self):
        self.assertNotIn("app.quit(", self.source)
        self.assertNotIn(".remove(", self.source)
        self.assertNotIn("Folder.remove(", self.source)


if __name__ == "__main__":
    unittest.main()
