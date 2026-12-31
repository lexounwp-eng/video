import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from unittest.mock import patch
from mix_audio import build_mix_filter, discover_music, load_effects, probe_source, finite_number
from fetch_openverse_audio import (
    allowed_license, append_sfx_config, asset_extension, download_audio,
    safe_slug, search_audio,
)


class AudioMixTests(unittest.TestCase):
    def test_probe_source_parses_ffprobe_duration_string(self):
        result = type("Result", (), {
            "returncode": 0,
            "stdout": json.dumps({"format": {"duration": "37.43"},
                                  "streams": [{"codec_type": "audio"}]}),
            "stderr": "",
        })()
        with patch("mix_audio.subprocess.run", return_value=result):
            self.assertEqual(probe_source(Path("source.mp4")), (37.43, True))

    def test_finite_number_accepts_ffprobe_strings_and_rejects_nan(self):
        self.assertEqual(finite_number("12.5", "duration"), 12.5)
        with self.assertRaises(ValueError):
            finite_number("nan", "duration")

    def test_discovers_single_selected_music_track(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            folder = workspace / "assets" / "audio" / "music" / "selected"
            folder.mkdir(parents=True)
            track = folder / "background.mp3"
            track.write_bytes(b"audio")
            self.assertEqual(discover_music(workspace), track.resolve())

    def test_rejects_multiple_selected_music_tracks(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            folder = workspace / "assets" / "audio" / "music" / "selected"
            folder.mkdir(parents=True)
            (folder / "a.mp3").write_bytes(b"a")
            (folder / "b.wav").write_bytes(b"b")
            with self.assertRaisesRegex(ValueError, "only one music file"):
                discover_music(workspace)

    def test_builds_voice_ducked_music_mix(self):
        graph = build_mix_filter(20, True, 1, [], 0.12, True)
        self.assertIn("[music][original]sidechaincompress", graph)
        self.assertIn("amix=inputs=2:duration=first", graph)
        self.assertIn("volume=0.1200", graph)

    def test_builds_mix_from_project_local_denoised_voice_input(self):
        graph = build_mix_filter(20, True, 2, [], 0.12, True, source_audio_index=1)
        self.assertIn("[1:a]apad=", graph)
        self.assertIn("[music][original]sidechaincompress", graph)

    def test_builds_denoised_voice_mix_without_music_or_effects(self):
        graph = build_mix_filter(20, True, None, [], source_audio_index=1)
        self.assertIn("[1:a]apad=", graph)
        self.assertIn("amix=inputs=1:duration=first", graph)

    def test_builds_sfx_mix_without_source_audio(self):
        effects = [{"input_index": 1, "start": 2.5, "gain": 0.2,
                    "fade_in": 0.05, "duration": None}]
        graph = build_mix_filter(10, False, None, effects)
        self.assertIn("anullsrc=", graph)
        self.assertIn("adelay=delays=2500:all=1", graph)
        self.assertIn("amix=inputs=2:duration=first", graph)

    def test_rejects_invalid_music_gain(self):
        with self.assertRaises(ValueError):
            build_mix_filter(10, True, 1, [], 1.5, True)

    def test_loads_effect_metadata_and_relative_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            sound = workspace / "assets" / "audio" / "sfx" / "hit.wav"
            sound.parent.mkdir(parents=True)
            sound.write_bytes(b"audio")
            config = workspace / "assets" / "audio" / "sfx" / "sfx_config.json"
            config.write_text(json.dumps({"effects": [{
                "file": "assets/audio/sfx/hit.wav", "start": 2.0, "gain": 0.25,
                "creator": "Artist", "license": "CC BY 4.0"
            }]}), encoding="utf-8")
            effects = load_effects(config, workspace, 12)
            self.assertEqual(effects[0]["file"], sound.resolve())
            self.assertEqual(effects[0]["creator"], "Artist")
            self.assertEqual(effects[0]["gain"], 0.25)

    def test_rejects_effect_outside_source_duration(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            sound = workspace / "hit.wav"
            sound.write_bytes(b"audio")
            config = workspace / "sfx.json"
            config.write_text(json.dumps({"effects": [{
                "file": str(sound), "start": 12
            }]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "outside the source duration"):
                load_effects(config, workspace, 10)


class OpenverseLicenseTests(unittest.TestCase):
    def test_only_cc0_and_cc_by_are_allowed(self):
        self.assertTrue(allowed_license("cc0"))
        self.assertTrue(allowed_license("by"))
        self.assertFalse(allowed_license("by-nc"))
        self.assertFalse(allowed_license("by-nd"))
        self.assertFalse(allowed_license("by-sa"))

    def test_search_filters_to_cc0_and_cc_by(self):
        payload = {"results": [
            {"id": "1", "license": "cc0"},
            {"id": "2", "license": "by"},
            {"id": "3", "license": "by-nc"},
        ]}
        with patch("fetch_openverse_audio.request_json", return_value=payload) as request:
            results = search_audio("ambient music", 5)
        self.assertEqual([item["id"] for item in results], ["1", "2"])
        self.assertIn("license=cc0%2Cby", request.call_args.args[0])

    def test_download_requires_license_confirmation(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "Review the original source"):
                download_audio("asset-id", "music", Path(directory), False)

    def test_download_rejects_noncommercial_license(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch("fetch_openverse_audio.request_json", return_value={"license": "by-nc"}):
                with self.assertRaisesRegex(ValueError, "Only CC0 and CC BY"):
                    download_audio("asset-id", "music", Path(directory), True)

    def test_appends_sfx_attribution_to_timeline_config(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            detail = {
                "creator": "Sound Artist", "foreign_landing_url": "https://example.com/audio",
                "license": "by", "license_version": "4.0", "attribution": "Track by Sound Artist",
            }
            append_sfx_config(workspace, "assets/audio/sfx/library/hit.mp3", detail, 3.5, 0.2)
            config = json.loads((workspace / "assets/audio/sfx/sfx_config.json").read_text(encoding="utf-8"))
            self.assertEqual(config["effects"][0]["attribution"], "Track by Sound Artist")
            self.assertEqual(config["effects"][0]["start"], 3.5)

    def test_builds_safe_asset_filename(self):
        self.assertEqual(safe_slug("Factory Ambience / Heavy Machine"), "factory-ambience-heavy-machine")

    def test_accepts_supported_audio_file_types(self):
        self.assertEqual(asset_extension({"filetype": "mp3", "url": "https://example.com/a"}), "mp3")
        self.assertEqual(asset_extension({"filetype": "audio/wav", "url": "https://example.com/a"}), "wav")

    def test_rejects_unknown_audio_file_types(self):
        with self.assertRaises(ValueError):
            asset_extension({"filetype": "exe", "url": "https://example.com/a.exe"})


if __name__ == "__main__":
    unittest.main()
