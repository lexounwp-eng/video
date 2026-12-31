import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_after_effects_subtitles import build_after_effects_script, parse_srt


class AfterEffectsSubtitleTests(unittest.TestCase):
    def test_parses_persian_multiline_srt_and_strips_tags(self):
        cues = parse_srt(
            "1\n00:00:01,000 --> 00:00:02,500\n<b>سلام</b>\nبه آکامپک\n\n"
            "2\n00:00:03.000 --> 00:00:04.000\nتولید فیلم شیرینگ\n",
            duration=5,
        )
        self.assertEqual(len(cues), 2)
        self.assertEqual(cues[0]["text"], "سلام\nبه آکامپک")
        self.assertEqual(cues[1]["start"], 3.0)

    def test_rejects_invalid_and_out_of_range_srt_timing(self):
        with self.assertRaisesRegex(ValueError, "invalid timing"):
            parse_srt("1\n00:00:02,000 --> 00:00:01,000\nمتن")
        with self.assertRaisesRegex(ValueError, "exceeds source duration"):
            parse_srt("1\n00:00:01,000 --> 00:00:03,000\nمتن", duration=2)

    def test_builds_editable_layer_script_with_unicode_and_safe_path(self):
        cues = [{"start": 0.5, "end": 2.0, "text": "متن فارسی\nخط دوم"}]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "Persian_Subtitles.aep"
            script = build_after_effects_script(cues, output)
        self.assertIn("متن فارسی\\nخط دوم", script)
        self.assertIn("app.project.items.addComp", script)
        self.assertIn('comp.layers.addText(cue.text)', script)
        self.assertIn("app.project.save(projectFile)", script)
        self.assertIn("DanaFaNum Bold", script)
        self.assertIn("Required font", script)
        self.assertIn("restart After Effects", script)
        self.assertIn("ParagraphDirection.DIRECTION_RIGHT_TO_LEFT", script)
        self.assertIn("DigitSet.FARSI_DIGITS", script)
        self.assertIn("ComposerEngine.UNIVERSAL_TYPE_ENGINE", script)
        self.assertIn("refusing to overwrite", script)

    def test_includes_original_footage_beneath_editable_text_layers(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.mp4"
            source.write_bytes(b"source video")
            output = Path(directory) / "subtitles.aep"
            script = build_after_effects_script(
                [{"start": 1, "end": 2, "text": "متن"}],
                output,
                source_media=source,
                duration=5,
            )
        self.assertIn("app.project.importFile(new ImportOptions(sourceFile))", script)
        self.assertIn('footageLayer.name = "SOURCE FOOTAGE - " + footage.name', script)
        self.assertIn('comp.layers.addText(cue.text)', script)
        self.assertIn("var compDuration = 5.000", script)

    def test_rejects_subtitle_cue_beyond_composition_duration(self):
        with self.assertRaisesRegex(ValueError, "exceeds the source composition duration"):
            build_after_effects_script(
                [{"start": 1, "end": 3, "text": "متن"}],
                Path("out.aep"),
                duration=2,
            )

    def test_rejects_invalid_cue_order_and_empty_text(self):
        with self.assertRaisesRegex(ValueError, "unordered timing"):
            build_after_effects_script([
                {"start": 2, "end": 3, "text": "دوم"},
                {"start": 1, "end": 2, "text": "اول"},
            ], Path("out.aep"))
        with self.assertRaisesRegex(ValueError, "empty text"):
            build_after_effects_script([{"start": 0, "end": 1, "text": " "}], Path("out.aep"))

    def test_rejects_invalid_composition_settings(self):
        with self.assertRaisesRegex(ValueError, "positive even"):
            build_after_effects_script(
                [{"start": 0, "end": 1, "text": "متن"}], Path("out.aep"), width=1919
            )


if __name__ == "__main__":
    unittest.main()
