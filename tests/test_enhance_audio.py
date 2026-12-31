import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from enhance_audio import validate_model_directory


class DeepFilterNetIntegrationTests(unittest.TestCase):
    def test_accepts_project_local_model_layout(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "config.ini").write_text("[model]\n", encoding="utf-8")
            checkpoint = root / "checkpoints"
            checkpoint.mkdir()
            (checkpoint / "model_120.ckpt.best").write_bytes(b"checkpoint")
            validate_model_directory(root)

    def test_rejects_incomplete_model_layout(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(FileNotFoundError, "model is incomplete"):
                validate_model_directory(Path(directory))


if __name__ == "__main__":
    unittest.main()
