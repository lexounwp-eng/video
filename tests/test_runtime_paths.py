import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.runtime_paths import configure_project_runtime, resolve_project_python, resolve_project_tool


class ProjectRuntimePathTests(unittest.TestCase):
    def test_project_python_is_preferred_when_present(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            python = workspace / "tools" / "python310" / "python.exe"
            python.parent.mkdir(parents=True)
            python.touch()
            self.assertEqual(resolve_project_python(workspace), str(python.resolve()))

    def test_active_python_is_fallback_when_project_python_is_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            self.assertEqual(resolve_project_python(workspace, "system-python"), "system-python")

    def test_project_ffmpeg_is_preferred(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            suffix = ".exe" if os.name == "nt" else ""
            ffmpeg = workspace / "tools" / "ffmpeg" / "bin" / f"ffmpeg{suffix}"
            ffmpeg.parent.mkdir(parents=True)
            ffmpeg.touch()
            self.assertEqual(resolve_project_tool(workspace, "ffmpeg"), str(ffmpeg.resolve()))

    def test_project_ffmpeg_directory_is_prepended_once(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            ffmpeg_bin = workspace / "tools" / "ffmpeg" / "bin"
            ffmpeg_bin.mkdir(parents=True)
            with patch.dict(os.environ, {"PATH": "system-path"}, clear=False):
                configure_project_runtime(workspace)
                expected = str(ffmpeg_bin.resolve())
                self.assertEqual(os.environ["PATH"].split(os.pathsep)[0], expected)
                configure_project_runtime(workspace)
                self.assertEqual(os.environ["PATH"].split(os.pathsep).count(expected), 1)


if __name__ == "__main__":
    unittest.main()
