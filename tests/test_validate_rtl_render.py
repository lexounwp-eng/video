import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from validate_rtl_render import filter_path, resolve_smoke_font, run_rtl_smoke_test, supports_subtitles


class SmokeFontSelectionTests(unittest.TestCase):
    def test_prefers_local_dana_bold_font(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            folder = workspace / "assets" / "fonts"
            folder.mkdir(parents=True)
            (folder / "DanaFaNum-Bold.ttf").write_bytes(b"font")
            font_name, font_folder = resolve_smoke_font(workspace)
            self.assertEqual(font_name, "DanaFaNum Bold")
            self.assertEqual(font_folder, folder)

    def test_falls_back_when_dana_font_is_not_present(self):
        with tempfile.TemporaryDirectory() as directory:
            font_name, font_folder = resolve_smoke_font(Path(directory))
            self.assertEqual(font_name, "Arial")
            self.assertIsNone(font_folder)


class PersianSubtitleSmokeTests(unittest.TestCase):
    def test_filter_path_escapes_ffmpeg_special_characters(self):
        path = Path("folder name/a:b,c[d].ass")
        escaped = filter_path(path)
        self.assertIn(r"\:", escaped)
        self.assertIn(r"\,", escaped)
        self.assertIn(r"\[", escaped)
        self.assertIn(r"\]", escaped)

    @unittest.skipUnless(shutil.which("ffmpeg") and supports_subtitles(),
                         "FFmpeg with the subtitles/libass filter is not installed")
    def test_persian_ass_rasterizes_visible_glyph_pixels(self):
        result = run_rtl_smoke_test()
        self.assertEqual(result["status"], "passed")
        self.assertTrue(result["visible_glyph_pixels"])
        self.assertTrue(result["rtl_word_order_verified"])
        self.assertTrue(result["graphics_fade_rendered"])
        self.assertTrue(result["graphics_animation_rendered"])
        self.assertTrue(result["graphics_exit_animation_rendered"])
        self.assertTrue(result["graphics_scale_animation_rendered"])
        self.assertFalse(result["bidi_and_shaping_visually_verified"])


if __name__ == "__main__":
    unittest.main()
