from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "adobe" / "import_fcpxml_to_prproj.jsx"


class PremiereProjectHelperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SCRIPT.read_text(encoding="utf-8")

    def test_selects_legacy_fcp7_xml_not_modern_fcpxml(self):
        self.assertIn("/\\.xml$/i", self.source)
        self.assertNotIn("/\\.fcpxml$/i", self.source)

    def test_uses_documented_premiere_fcpxml_api(self):
        self.assertIn("app.openFCPXML(fcpxmlFile.fsName, projectFile.fsName)", self.source)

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

    def test_does_not_quit_premiere_or_delete_user_files(self):
        self.assertNotIn("app.quit(", self.source)
        self.assertNotIn(".remove(", self.source)
        self.assertNotIn("Folder.remove(", self.source)


if __name__ == "__main__":
    unittest.main()
