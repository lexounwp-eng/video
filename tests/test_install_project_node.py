import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from install_project_node import safe_archive_target, sha256_file


class ProjectNodeInstallerTests(unittest.TestCase):
    def test_archive_entries_resolve_inside_staging_folder(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = safe_archive_target(
                "node-v22.24.0-win-x64/node.exe", root
            )
            self.assertEqual(
                target,
                root / "node-v22.24.0-win-x64" / "node.exe",
            )

    def test_rejects_archive_path_traversal_and_drive_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for entry in ("../outside.exe", "C:/Windows/system32/file", "/absolute/file"):
                with self.subTest(entry=entry), self.assertRaises(ValueError):
                    safe_archive_target(entry, root)

    def test_sha256_file_matches_known_digest(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "payload.bin"
            path.write_bytes(b"abc")
            self.assertEqual(
                sha256_file(path),
                "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
            )


if __name__ == "__main__":
    unittest.main()
