import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from validate_rtl_render import filter_path, run_rtl_smoke_test, supports_subtitles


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
