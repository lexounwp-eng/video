import unittest
from pathlib import Path


class WindowsEnvironmentCheckTests(unittest.TestCase):
    def test_preflight_checks_required_python_and_media_dependencies(self):
        script = (Path(__file__).resolve().parents[1] / "scripts" / "check_environment.ps1").read_text(encoding="utf-8")
        for expected in (
            "Get-PreferredCommandPath",
            'tools\\python310\\python.exe',
            'tools\\ffmpeg\\bin',
            "sys.version_info >= (3,10)",
            "import whisper",
            "FFmpeg subtitle support",
            "subtitles",
            "Project-local runtimes are preferred",
            "exit 1",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, script)

    def test_adobe_applications_are_reported_as_optional(self):
        script = (Path(__file__).resolve().parents[1] / "scripts" / "check_environment.ps1").read_text(encoding="utf-8")
        self.assertIn("Adobe application paths (optional)", script)
        self.assertIn("Adobe applications are optional", script)


if __name__ == "__main__":
    unittest.main()
