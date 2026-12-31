import json
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from export_premiere_xml import (build_xmeml, parse_field_dominance, parse_pixel_aspect_ratio,
                                    probe_media, seconds_to_frames, xmeml_rate)
from build_timeline_project import build_timeline_project, move_timeline_clip
from validate_premiere_xml import (probe_source_audio_info, probe_source_has_audio,
                                   probe_source_rotation, validate_audio_format,
                                   validate_audio_presence, validate_xmeml)


class PremiereXmemlTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "source.mp4"
        self.source.write_bytes(b"placeholder")
        self.media = {"rate": Fraction(25, 1), "duration": 4.0,
                      "width": 1920, "height": 1080,
                      "has_audio": True, "audio_channels": 2, "audio_rate": 44100}
        self.plan = {"source_file": "source.mp4", "source_duration": 4.0,
                     "segments": [
                         {"source_in": 0, "source_out": 2, "decision": "REVIEW",
                          "requires_human_review": True},
                         {"source_in": 2, "source_out": 4, "decision": "REVIEW",
                          "requires_human_review": True},
                     ]}
        self.output = self.root / "timeline.xml"

    def tearDown(self):
        self.temp.cleanup()

    def test_seconds_to_frames_rejects_boolean_and_overflow_values(self):
        for value in (True, False, 10 ** 1000, float("inf"), float("nan")):
            with self.subTest(value_type=type(value).__name__), self.assertRaises(ValueError):
                seconds_to_frames(value, Fraction(25, 1))

    def test_build_xmeml_rejects_boolean_and_oversized_segment_times(self):
        for field, value in (("source_in", True), ("source_out", 10 ** 1000)):
            plan = {**self.plan, "segments": [
                {**self.plan["segments"][0], field: value},
                self.plan["segments"][1],
            ]}
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "invalid source timing"):
                build_xmeml(plan, self.source, self.media)

    def test_build_xmeml_rejects_invalid_dimensions(self):
        for field, value in (("width", True), ("height", 10 ** 1000),
                             ("width", 1920.5), ("height", "1080px")):
            with self.subTest(field=field, value_type=type(value).__name__), self.assertRaisesRegex(
                    ValueError, "dimensions"):
                build_xmeml(self.plan, self.source, {**self.media, field: value})

    def test_probe_audio_media_reads_audio_only_source_metadata(self):
        from export_premiere_xml import probe_audio_media
        payload = (
            '{"streams":[{"codec_type":"audio","channels":2,"sample_rate":"48000",'
            '"duration":"3.5"}],"format":{"duration":"3.5"}}'
        )
        result = SimpleNamespace(returncode=0, stdout=payload, stderr="")
        with patch("export_premiere_xml.subprocess.run", return_value=result):
            info = probe_audio_media(self.source)
        self.assertEqual(info, {"duration": 3.5, "channels": 2, "sample_rate": 48000})

    def test_probe_audio_media_rejects_multiple_audio_streams(self):
        from export_premiere_xml import probe_audio_media
        payload = (
            '{"streams":[{"codec_type":"audio","channels":2,"sample_rate":"48000",'
            '"duration":"3.5"},{"codec_type":"audio","channels":1,"sample_rate":"44100",'
            '"duration":"3.5"}],"format":{"duration":"3.5"}}'
        )
        result = SimpleNamespace(returncode=0, stdout=payload, stderr="")
        with patch("export_premiere_xml.subprocess.run", return_value=result):
            with self.assertRaisesRegex(ValueError, "exactly one audio stream"):
                probe_audio_media(self.source)

    def test_probe_media_rejects_invalid_dimensions_without_overflow(self):
        for width in (True, 1920.5, 10 ** 1000):
            payload = (
                '{"streams":[{"codec_type":"video","avg_frame_rate":"25/1",'
                '"duration":"4.0","width":' + json.dumps(width) +
                ',"height":1080,"sample_aspect_ratio":"1:1","field_order":"progressive"}],'
                '"format":{"duration":"4.0"}}'
            )
            result = SimpleNamespace(returncode=0, stdout=payload, stderr="")
            with self.subTest(width_type=type(width).__name__), patch(
                    "export_premiere_xml.subprocess.run", return_value=result):
                with self.assertRaisesRegex(ValueError, "dimensions"):
                    probe_media(self.source)

    def test_probe_media_falls_back_to_format_duration_when_stream_duration_overflows(self):
        payload = (
            '{"streams":[{"codec_type":"video","avg_frame_rate":"25/1",'
            '"duration":' + str(10 ** 1000) +
            ',"width":1920,"height":1080,"sample_aspect_ratio":"1:1",'
            '"field_order":"progressive"}],"format":{"duration":"4.0"}}'
        )
        result = SimpleNamespace(returncode=0, stdout=payload, stderr="")
        with patch("export_premiere_xml.subprocess.run", return_value=result):
            media = probe_media(self.source)
        self.assertEqual(media["duration"], 4.0)

    def test_probe_media_preserves_pixel_aspect_and_field_order(self):
        payload = (
            '{"streams":[{"codec_type":"video","avg_frame_rate":"25/1",'
            '"duration":"4.0","width":720,"height":576,'
            '"sample_aspect_ratio":"16:15","field_order":"bb"},'
            '{"codec_type":"audio","channels":2,"sample_rate":"48000"}],'
            '"format":{"duration":"4.0"}}'
        )
        result = SimpleNamespace(returncode=0, stdout=payload, stderr="")
        with patch("export_premiere_xml.subprocess.run", return_value=result):
            media = probe_media(self.source)
        self.assertEqual(media["field_dominance"], "lower")
        self.assertEqual(media["pixel_aspect_ratio"], "PAL-CCIR-601")
        self.assertTrue(media["anamorphic"])

    def test_probe_media_uses_supported_nominal_rate_when_average_is_unrepresentable(self):
        payload = (
            '{"streams":[{"codec_type":"video","avg_frame_rate":"2246000/74861",'
            '"r_frame_rate":"30/1","duration":"37.4305","width":3840,"height":2160,'
            '"sample_aspect_ratio":"1:1","field_order":"progressive"}],'
            '"format":{"duration":"37.4305"}}'
        )
        result = SimpleNamespace(returncode=0, stdout=payload, stderr="")
        with patch("export_premiere_xml.subprocess.run", return_value=result):
            media = probe_media(self.source)
        self.assertEqual(media["rate"], Fraction(30, 1))

    def test_probe_media_detects_progressive_when_ffprobe_field_order_is_unknown(self):
        payload = (
            '{"streams":[{"codec_type":"video","avg_frame_rate":"30/1",'
            '"duration":"4.0","width":1920,"height":1080,'
            '"sample_aspect_ratio":"1:1","field_order":"unknown"}],'
            '"format":{"duration":"4.0"}}'
        )
        probe = SimpleNamespace(returncode=0, stdout=payload, stderr="")
        idet = SimpleNamespace(
            returncode=0, stdout="",
            stderr="[Parsed_idet_0] Multi frame detection: TFF: 0 BFF: 0 Progressive: 1000 Undetermined: 0",
        )
        with patch("export_premiere_xml.shutil.which", return_value="ffmpeg"), patch(
                "export_premiere_xml.subprocess.run", side_effect=[probe, idet]) as run:
            media = probe_media(self.source)
        self.assertEqual(media["field_dominance"], "none")
        self.assertEqual(run.call_count, 2)
        self.assertIn("idet", run.call_args.args[0])

    def test_probe_media_rejects_inconclusive_unknown_field_order(self):
        payload = (
            '{"streams":[{"codec_type":"video","avg_frame_rate":"30/1",'
            '"duration":"4.0","width":1920,"height":1080,'
            '"sample_aspect_ratio":"1:1","field_order":"unknown"}],'
            '"format":{"duration":"4.0"}}'
        )
        probe = SimpleNamespace(returncode=0, stdout=payload, stderr="")
        idet = SimpleNamespace(
            returncode=0, stdout="",
            stderr="[Parsed_idet_0] Multi frame detection: TFF: 0 BFF: 0 Progressive: 0 Undetermined: 1000",
        )
        with patch("export_premiere_xml.shutil.which", return_value="ffmpeg"), patch(
                "export_premiere_xml.subprocess.run", side_effect=[probe, idet]):
            with self.assertRaisesRegex(ValueError, "mixed or inconclusive"):
                probe_media(self.source)

    def test_probe_media_rejects_multiple_audio_streams(self):
        payload = (
            '{"streams":[{"codec_type":"video","avg_frame_rate":"25/1",'
            '"duration":"4.0","width":1920,"height":1080,'
            '"sample_aspect_ratio":"1:1","field_order":"progressive"},'
            '{"codec_type":"audio","channels":2,"sample_rate":"48000"},'
            '{"codec_type":"audio","channels":2,"sample_rate":"44100"}],'
            '"format":{"duration":"4.0"}}'
        )
        result = SimpleNamespace(returncode=0, stdout=payload, stderr="")
        with patch("export_premiere_xml.subprocess.run", return_value=result):
            with self.assertRaisesRegex(ValueError, "Multiple source audio streams"):
                probe_media(self.source)

    def test_probe_media_rejects_unrepresentable_source_pixel_aspect(self):
        payload = (
            '{"streams":[{"codec_type":"video","avg_frame_rate":"25/1",'
            '"duration":"4.0","width":1920,"height":1080,'
            '"sample_aspect_ratio":"40:33","field_order":"progressive"}],'
            '"format":{"duration":"4.0"}}'
        )
        result = SimpleNamespace(returncode=0, stdout=payload, stderr="")
        with patch("export_premiere_xml.subprocess.run", return_value=result):
            with self.assertRaisesRegex(ValueError, "Unsupported source pixel aspect ratio"):
                probe_media(self.source)

    def test_pixel_aspect_ratio_parser_normalizes_supported_ratios(self):
        self.assertEqual(parse_pixel_aspect_ratio("1:1"), ("square", False))
        self.assertEqual(parse_pixel_aspect_ratio("10:11"), ("NTSC-CCIR-601", True))
        self.assertEqual(parse_pixel_aspect_ratio("16/15"), ("PAL-CCIR-601", True))
        with self.assertRaisesRegex(ValueError, "Unsupported source pixel aspect ratio"):
            parse_pixel_aspect_ratio("12:11")
        with self.assertRaisesRegex(ValueError, "Unsupported source pixel aspect ratio"):
            parse_pixel_aspect_ratio("40:33")
        with self.assertRaisesRegex(ValueError, "Unsupported source pixel aspect ratio"):
            parse_pixel_aspect_ratio("7:5")

    def test_field_order_parser_preserves_scan_dominance(self):
        self.assertEqual(parse_field_dominance("progressive"), "none")
        self.assertEqual(parse_field_dominance("tt"), "upper")
        self.assertEqual(parse_field_dominance("tb"), "upper")
        self.assertEqual(parse_field_dominance("bb"), "lower")
        self.assertEqual(parse_field_dominance("bt"), "lower")
        for unknown in ("unknown", "unspecified", "n/a", "", None, "interlaced-unknown"):
            with self.subTest(unknown=unknown):
                with self.assertRaisesRegex(ValueError, "field order"):
                    parse_field_dominance(unknown)

    def test_fractional_rates_use_xmeml_ntsc_flag(self):
        self.assertEqual(xmeml_rate(Fraction(30000, 1001)), (30, True))
        self.assertEqual(xmeml_rate(Fraction(25, 1)), (25, False))
        with self.assertRaises(ValueError):
            xmeml_rate(Fraction(25000, 1001))

    def test_timecode_uses_drop_frame_only_for_2997_and_5994(self):
        for rate, expected_format, expected_string in (
            (Fraction(30000, 1001), "DF", "00:00:00;00"),
            (Fraction(60000, 1001), "DF", "00:00:00;00"),
            (Fraction(24000, 1001), "NDF", "00:00:00:00"),
            (Fraction(25, 1), "NDF", "00:00:00:00"),
        ):
            with self.subTest(rate=rate):
                root = ET.fromstring(build_xmeml(
                    self.plan, self.source, {**self.media, "rate": rate}
                ))
                self.assertEqual(root.findtext("./sequence/timecode/displayformat"), expected_format)
                self.assertEqual(root.findtext("./sequence/timecode/string"), expected_string)

    def test_exports_fcp7_xmeml_video_audio_tracks(self):
        root = ET.fromstring(build_xmeml(self.plan, self.source, self.media))
        self.assertEqual(root.tag, "xmeml")
        self.assertEqual(root.get("version"), "5")
        self.assertEqual(len(root.findall("./sequence/media/video/track/clipitem")), 2)
        self.assertEqual(len(root.findall("./sequence/media/audio/track")), 2)
        self.assertEqual(len(root.findall("./sequence/media/audio/track[1]/clipitem")), 2)
        self.assertEqual(len(root.findall("./sequence/media/audio/track[2]/clipitem")), 2)
        self.assertEqual(root.findtext("./sequence/media/audio/track[1]/clipitem[1]/sourcetrack/trackindex"), "1")
        self.assertEqual(root.findtext("./sequence/media/audio/track[2]/clipitem[1]/sourcetrack/trackindex"), "2")
        self.assertEqual(root.findtext("./sequence/media/audio/outputs/group/numchannels"), "2")
        self.assertEqual(len(root.findall("./sequence/media/video/track/clipitem[1]/link")), 3)
        self.assertEqual(root.findtext("./sequence/media/video/track/clipitem[1]/link[1]/mediatype"), "video")
        self.assertEqual(root.findtext("./sequence/media/video/track/clipitem[1]/link[2]/trackindex"), "1")
        self.assertEqual(root.findtext("./sequence/media/video/track/clipitem[1]/link[3]/trackindex"), "2")
        self.assertEqual(root.findtext("./sequence/duration"), "100")
        self.assertEqual(root.findtext("./sequence/media/video/track/clipitem[2]/in"), "50")

    def test_source_media_is_declared_once_and_referenced_by_all_clips(self):
        root = ET.fromstring(build_xmeml(self.plan, self.source, self.media))
        video_clips = root.findall("./sequence/media/video/track/clipitem")
        self.assertEqual(sum(bool(item.findtext("file/pathurl")) for item in video_clips), 1)
        self.assertEqual({item.find("file").get("id") for item in video_clips}, {"file-source"})

    def test_clip_items_have_one_duration_element(self):
        root = ET.fromstring(build_xmeml(self.plan, self.source, self.media))
        for clip in root.findall(".//clipitem"):
            self.assertEqual(len(clip.findall("duration")), 1)

    def test_audio_output_channel_count_is_preserved(self):
        root = ET.fromstring(build_xmeml(self.plan, self.source, self.media))
        self.assertEqual(root.findtext("./sequence/media/audio/numOutputChannels"), "2")
        self.assertEqual(root.findtext("./sequence/media/audio/format/samplecharacteristics/samplerate"), "44100")


    def test_preflight_rejects_non_decimal_dimensions_and_invalid_rate_flags(self):
        mutations = (
            ("./sequence/media/video/format/samplecharacteristics/width", "1_920", "dimensions"),
            ("./sequence/media/video/format/samplecharacteristics/height", "1080.0", "dimensions"),
            ("./sequence/rate/timebase", "25.0", "frame rate"),
            ("./sequence/rate/ntsc", "MAYBE", "frame rate"),
        )
        for target, value, message in mutations:
            with self.subTest(target=target, value=value):
                self.output.write_text(build_xmeml(self.plan, self.source, self.media), encoding="utf-8")
                tree = ET.parse(self.output)
                node = tree.find(target)
                if node is None:
                    self.fail(f"Missing expected XML node: {target}")
                node.text = value
                tree.write(self.output, encoding="utf-8", xml_declaration=True)
                with self.assertRaisesRegex(ValueError, message):
                    validate_xmeml(self.output)

    def test_preflight_rejects_unlinked_audio_channel(self):
        self.output.write_text(build_xmeml(self.plan, self.source, self.media), encoding="utf-8")
        tree = ET.parse(self.output)
        video_clip = tree.find("./sequence/media/video/track/clipitem[1]")
        video_clip.remove(video_clip.findall("link")[-1])
        tree.write(self.output, encoding="utf-8", xml_declaration=True)
        with self.assertRaisesRegex(ValueError, "not linked to its matching audio channel"):
            validate_xmeml(self.output)

    def test_preflight_rejects_wrong_audio_source_channel_mapping(self):
        self.output.write_text(build_xmeml(self.plan, self.source, self.media), encoding="utf-8")
        tree = ET.parse(self.output)
        tree.find("./sequence/media/audio/track[2]/clipitem[1]/sourcetrack/trackindex").text = "1"
        tree.write(self.output, encoding="utf-8", xml_declaration=True)
        with self.assertRaisesRegex(ValueError, "does not map to source channel 2"):
            validate_xmeml(self.output)

    def test_preflight_rejects_missing_audio_channel_track(self):
        self.output.write_text(build_xmeml(self.plan, self.source, self.media), encoding="utf-8")
        tree = ET.parse(self.output)
        audio = tree.find("./sequence/media/audio")
        audio.remove(audio.findall("track")[-1])
        tree.write(self.output, encoding="utf-8", xml_declaration=True)
        with self.assertRaisesRegex(ValueError, "one audio track for each source channel"):
            validate_xmeml(self.output)

    def test_preflight_rejects_invalid_output_channel_map(self):
        self.output.write_text(build_xmeml(self.plan, self.source, self.media), encoding="utf-8")
        tree = ET.parse(self.output)
        tree.find("./sequence/media/audio/outputs/group/channel[2]/index").text = "1"
        tree.write(self.output, encoding="utf-8", xml_declaration=True)
        with self.assertRaisesRegex(ValueError, "does not cover each source channel"):
            validate_xmeml(self.output)

    def test_preflight_rejects_audio_video_timing_mismatch(self):
        self.output.write_text(build_xmeml(self.plan, self.source, self.media), encoding="utf-8")
        tree = ET.parse(self.output)
        tree.find("./sequence/media/audio/track/clipitem[2]/start").text = "51"
        tree.write(self.output, encoding="utf-8", xml_declaration=True)
        with self.assertRaisesRegex(ValueError, "does not match its corresponding video clip timing"):
            validate_xmeml(self.output)

    def test_preflight_rejects_missing_audio_clip(self):
        self.output.write_text(build_xmeml(self.plan, self.source, self.media), encoding="utf-8")
        tree = ET.parse(self.output)
        track = tree.find("./sequence/media/audio/track")
        track.remove(track.findall("clipitem")[-1])
        tree.write(self.output, encoding="utf-8", xml_declaration=True)
        with self.assertRaisesRegex(ValueError, "same number of clips"):
            validate_xmeml(self.output)

    def test_preflight_rejects_invalid_audio_output_channels(self):
        self.output.write_text(build_xmeml(self.plan, self.source, self.media), encoding="utf-8")
        tree = ET.parse(self.output)
        tree.find("./sequence/media/audio/numOutputChannels").text = "0"
        tree.write(self.output, encoding="utf-8", xml_declaration=True)
        with self.assertRaisesRegex(ValueError, "channel counts must be positive"):
            validate_xmeml(self.output)

    def test_preflight_rejects_missing_xml_audio_track_when_source_has_audio(self):
        with self.assertRaisesRegex(ValueError, "Source media contains audio"):
            validate_audio_presence({"has_audio_track": False}, True)

    def test_preflight_rejects_xml_audio_track_when_source_has_no_audio(self):
        with self.assertRaisesRegex(ValueError, "source media has no audio"):
            validate_audio_presence({"has_audio_track": True}, False)

    def test_audio_presence_matches_source_when_consistent(self):
        validate_audio_presence({"has_audio_track": True}, True)
        validate_audio_presence({"has_audio_track": False}, False)

    def test_probe_source_rotation_reads_display_matrix_rotation(self):
        result = SimpleNamespace(
            returncode=0,
            stdout='{"streams":[{"side_data_list":[{"rotation":-90}]}]}',
            stderr="",
        )
        with patch("validate_premiere_xml.subprocess.run", return_value=result) as run:
            self.assertEqual(probe_source_rotation(self.source), 270)
        self.assertIn("-select_streams", run.call_args.args[0])
        self.assertIn("v:0", run.call_args.args[0])

    def test_probe_source_rotation_reads_legacy_rotate_tag(self):
        result = SimpleNamespace(
            returncode=0,
            stdout='{"streams":[{"tags":{"rotate":"90"}}]}',
            stderr="",
        )
        with patch("validate_premiere_xml.subprocess.run", return_value=result):
            self.assertEqual(probe_source_rotation(self.source), 90)

    def test_probe_source_rotation_defaults_to_zero_without_metadata(self):
        result = SimpleNamespace(returncode=0, stdout='{"streams":[{}]}', stderr="")
        with patch("validate_premiere_xml.subprocess.run", return_value=result):
            self.assertEqual(probe_source_rotation(self.source), 0)

    def test_probe_source_rotation_rejects_non_quadrant_values(self):
        result = SimpleNamespace(
            returncode=0, stdout='{"streams":[{"tags":{"rotate":"37"}}]}', stderr=""
        )
        with patch("validate_premiere_xml.subprocess.run", return_value=result):
            with self.assertRaisesRegex(ValueError, "non-right-angle"):
                probe_source_rotation(self.source)

    def test_probe_source_audio_reads_all_stream_types(self):
        result = SimpleNamespace(returncode=0, stdout='{"streams":[{"codec_type":"audio","index":1,"channels":2,"sample_rate":"44100"}]}', stderr="")
        with patch("validate_premiere_xml.subprocess.run", return_value=result) as run:
            self.assertEqual(probe_source_audio_info(self.source),
                             {"channels": 2, "sample_rate": 44100})
        self.assertNotIn("-select_streams", run.call_args.args[0])
        self.assertIn("stream=codec_type,index,channels,sample_rate", run.call_args.args[0])

    def test_probe_source_audio_rejects_multiple_audio_streams(self):
        payload = '{"streams":[{"codec_type":"audio","index":1,"channels":2,"sample_rate":"48000"},{"codec_type":"audio","index":2,"channels":2,"sample_rate":"44100"}]}'
        result = SimpleNamespace(returncode=0, stdout=payload, stderr="")
        with patch("validate_premiere_xml.subprocess.run", return_value=result):
            with self.assertRaisesRegex(ValueError, "Multiple source audio streams"):
                probe_source_audio_info(self.source)

    def test_probe_source_audio_reports_ffprobe_failure(self):
        result = SimpleNamespace(returncode=1, stdout="", stderr="probe failed")
        with patch("validate_premiere_xml.subprocess.run", return_value=result):
            with self.assertRaisesRegex(ValueError, "probe failed"):
                probe_source_has_audio(self.source)

    def test_probe_source_audio_returns_none_without_audio_stream(self):
        result = SimpleNamespace(returncode=0, stdout='{"streams":[]}', stderr="")
        with patch("validate_premiere_xml.subprocess.run", return_value=result):
            self.assertIsNone(probe_source_audio_info(self.source))

    def test_preflight_rejects_source_audio_metadata_mismatch(self):
        report = {"audio_output_channels": 2, "audio_sample_rate": 48000}
        with self.assertRaisesRegex(ValueError, "channel count"):
            validate_audio_format(report, {"channels": 1, "sample_rate": 48000})
        with self.assertRaisesRegex(ValueError, "sample rate"):
            validate_audio_format(report, {"channels": 2, "sample_rate": 44100})

    def test_exports_mono_and_multichannel_sources_without_dropping_channels(self):
        for channels in (1, 6):
            with self.subTest(channels=channels):
                media = {**self.media, "audio_channels": channels}
                xml = build_xmeml(self.plan, self.source, media)
                root = ET.fromstring(xml)
                self.output.write_text(xml, encoding="utf-8")
                self.assertEqual(len(root.findall("./sequence/media/audio/track")), channels)
                self.assertEqual(
                    [root.findtext(f"./sequence/media/audio/track[{i}]/clipitem[1]/sourcetrack/trackindex")
                     for i in range(1, channels + 1)],
                    [str(i) for i in range(1, channels + 1)],
                )
                self.assertEqual(
                    len(root.findall("./sequence/media/video/track/clipitem[1]/link")),
                    channels + 1,
                )
                report = validate_xmeml(self.output, self.source)
                self.assertEqual(report["audio_output_channels"], channels)
                self.assertEqual(report["audio_track_count"], channels)

    def test_export_preserves_anamorphic_pixel_aspect_and_interlacing(self):
        media = {
            **self.media,
            "pixel_aspect_ratio": "NTSC-CCIR-601",
            "anamorphic": True,
            "field_dominance": "upper",
        }
        root = ET.fromstring(build_xmeml(self.plan, self.source, media))
        sequence_sample = root.find("./sequence/media/video/format/samplecharacteristics")
        source_sample = root.find("./sequence/media/video/track/clipitem[1]/file/media/video/samplecharacteristics")
        for sample in (sequence_sample, source_sample):
            self.assertEqual(sample.findtext("pixelaspectratio"), "NTSC-CCIR-601")
            self.assertEqual(sample.findtext("anamorphic"), "TRUE")
            self.assertEqual(sample.findtext("fielddominance"), "upper")
        self.output.write_text(ET.tostring(root, encoding="unicode"), encoding="utf-8")
        report = validate_xmeml(self.output, self.source)
        self.assertEqual(report["video_characteristics"]["field_dominance"], "upper")
        self.assertTrue(report["video_characteristics"]["anamorphic"])

    def test_export_rejects_unsupported_pixel_aspect_and_field_dominance(self):
        for changes in (
            {"pixel_aspect_ratio": "custom-1.23", "anamorphic": True},
            {"pixel_aspect_ratio": "NTSC-CCIR-601", "anamorphic": False},
            {"field_dominance": "diagonal"},
            {"anamorphic": "yes"},
        ):
            with self.subTest(changes=changes):
                with self.assertRaisesRegex(ValueError, "pixel|field|anamorphic"):
                    build_xmeml(self.plan, self.source, {**self.media, **changes})

    def test_preflight_rejects_sequence_source_pixel_aspect_mismatch(self):
        self.output.write_text(build_xmeml(self.plan, self.source, {
            **self.media, "pixel_aspect_ratio": "NTSC-CCIR-601", "anamorphic": True,
        }), encoding="utf-8")
        tree = ET.parse(self.output)
        tree.find("./sequence/media/video/format/samplecharacteristics/pixelaspectratio").text = "square"
        tree.find("./sequence/media/video/format/samplecharacteristics/anamorphic").text = "FALSE"
        tree.write(self.output, encoding="utf-8", xml_declaration=True)
        with self.assertRaisesRegex(ValueError, "do not match linked source-file metadata"):
            validate_xmeml(self.output)

    def test_export_records_source_audio_channel_layout(self):
        root = ET.fromstring(build_xmeml(self.plan, self.source, self.media))
        self.assertEqual(root.findtext("./sequence/media/video/track/clipitem[1]/file/media/audio/channelcount"), "2")
        self.assertEqual(root.findtext("./sequence/media/video/track/clipitem[1]/file/media/audio/layout"), "stereo")

    def test_export_rejects_missing_or_invalid_audio_metadata(self):
        for changes in (
            {"audio_channels": 0},
            {"audio_rate": 0},
            {"audio_channels": True},
            {"has_audio": "yes"},
        ):
            with self.subTest(changes=changes):
                with self.assertRaisesRegex(ValueError, "audio"):
                    build_xmeml(self.plan, self.source, {**self.media, **changes})

    def test_export_without_audio_has_no_audio_track(self):
        media = {**self.media, "has_audio": False, "audio_channels": 0, "audio_rate": 0}
        root = ET.fromstring(build_xmeml(self.plan, self.source, media))
        self.assertIsNone(root.find("./sequence/media/audio"))

    def test_generated_xml_passes_independent_preflight(self):
        self.output.write_text(build_xmeml(self.plan, self.source, self.media), encoding="utf-8")
        result = validate_xmeml(self.output, self.source)
        self.assertTrue(result["valid"])
        self.assertEqual(result["clip_count"], 2)
        self.assertEqual(result["sequence_duration_seconds"], 4.0)
        self.assertEqual(result["audio_output_channels"], 2)
        self.assertEqual(result["audio_track_count"], 2)
        self.assertEqual(result["audio_clip_count"], 4)
        self.assertEqual(result["audio_sample_rate"], 44100)

    def test_rejects_source_gap(self):
        plan = {**self.plan, "segments": [
            self.plan["segments"][0],
            {**self.plan["segments"][1], "source_in": 2.04},
        ]}
        with self.assertRaises(ValueError):
            build_xmeml(plan, self.source, self.media)

    def test_rejects_unreviewed_segment(self):
        plan = {**self.plan, "segments": [
            {**self.plan["segments"][0], "decision": "CUT"},
            self.plan["segments"][1],
        ]}
        with self.assertRaises(ValueError):
            build_xmeml(plan, self.source, self.media)

    def test_preflight_rejects_gap_in_timeline(self):
        self.output.write_text(build_xmeml(self.plan, self.source, self.media), encoding="utf-8")
        tree = ET.parse(self.output)
        tree.find("./sequence/media/video/track/clipitem[2]/start").text = "51"
        tree.write(self.output, encoding="utf-8", xml_declaration=True)
        with self.assertRaisesRegex(ValueError, "gap, overlap"):
            validate_xmeml(self.output)

    def test_preflight_rejects_missing_media(self):
        self.output.write_text(build_xmeml(self.plan, self.source, self.media), encoding="utf-8")
        self.source.unlink()
        with self.assertRaisesRegex(ValueError, "does not exist"):
            validate_xmeml(self.output)


    def test_premiere_import_helper_normalizes_single_windows_path_separators(self):
        helper = (Path(__file__).resolve().parents[1] / "adobe" /
                  "import_fcp7_xml_to_prproj.jsx").read_text(encoding="utf-8")
        self.assertIn('String(value).replace(/\\\\/g, "/").toLowerCase()', helper)
        self.assertIn("var actualStart = Number(marker.start.seconds);", helper)
        self.assertIn("var actualEnd = Number(marker.end.seconds);", helper)
        self.assertIn("Premiere did not preserve marker row", helper)
        self.assertIn("expectedA2ClipCount", helper)
        self.assertIn("sequence.audioTracks.numTracks", helper)


    def test_builds_and_validates_premiere_xml_from_reordered_internal_timeline(self):
        timeline_media = {
            "rate": self.media["rate"], "duration": self.media["duration"],
            "width": self.media["width"], "height": self.media["height"],
            "has_audio": True, "audio_channels": self.media["audio_channels"],
            "audio_sample_rate": self.media["audio_rate"],
        }
        plan = {"source_file": "source.mp4", "source_duration": 4.0, "segments": [
            {"source_in": 0, "source_out": 2, "decision": "REVIEW", "requires_human_review": True},
            {"source_in": 2, "source_out": 4, "decision": "REVIEW", "requires_human_review": True},
        ]}
        timeline = build_timeline_project(plan, self.source, timeline_media)
        move_timeline_clip(timeline, "scene-0002", "up")
        xml = build_xmeml(None, self.source, self.media, timeline_project=timeline)
        self.output.write_text(xml, encoding="utf-8")
        report = validate_xmeml(self.output, self.source)
        clips = ET.parse(self.output).getroot().findall("sequence/media/video/track/clipitem")
        self.assertEqual(report["clip_count"], 2)
        self.assertEqual(
            [(int(item.findtext("in")), int(item.findtext("out")),
              int(item.findtext("start")), int(item.findtext("end"))) for item in clips],
            [(50, 100, 0, 50), (0, 50, 50, 100)],
        )

    def test_internal_timeline_exports_independent_overlapping_a2_audio_lanes(self):
        timeline_media = {
            "rate": self.media["rate"], "duration": self.media["duration"],
            "width": self.media["width"], "height": self.media["height"],
            "has_audio": True, "audio_channels": self.media["audio_channels"],
            "audio_sample_rate": self.media["audio_rate"],
        }
        timeline = build_timeline_project(self.plan, self.source, timeline_media)
        audio_source = self.root / "music.wav"
        audio_source.write_bytes(b"audio-placeholder")
        timeline["sources"].append({
            "id": "music-source", "path": str(audio_source.resolve()), "kind": "audio"
        })
        a2 = next(track for track in timeline["tracks"] if track["id"] == "A2")
        a2["clips"] = [
            {"id": "music-1", "source_ref": "music-source", "role": "music",
             "source_in_frame": 0, "source_out_frame": 75,
             "timeline_in_frame": 0, "timeline_out_frame": 75,
             "gain_db": -9, "fade_in_frames": 10, "fade_out_frames": 12,
             "enabled": True, "muted": False, "ducking": True},
            {"id": "sfx-1", "source_ref": "music-source", "role": "sfx",
             "source_in_frame": 25, "source_out_frame": 50,
             "timeline_in_frame": 50, "timeline_out_frame": 75,
             "gain_db": -3, "fade_in_frames": 0, "fade_out_frames": 0,
             "enabled": True, "muted": False, "ducking": False},
        ]
        with patch("export_premiere_xml.probe_audio_media",
                   return_value={"duration": 4.0, "channels": 2, "sample_rate": 48000}):
            xml = build_xmeml(None, self.source, self.media, timeline_project=timeline)
        root = ET.fromstring(xml)
        self.assertEqual(len(root.findall("./sequence/media/audio/track")), 4)
        self.assertEqual(root.findtext("./sequence/media/audio/track[3]/clipitem/name"),
                         "A2 Music - music.wav")
        self.assertEqual(root.findtext("./sequence/media/audio/track[4]/clipitem/name"),
                         "A2 SFX - music.wav")
        first_a2_file = root.find("./sequence/media/audio/track[3]/clipitem/file")
        second_a2_file = root.find("./sequence/media/audio/track[4]/clipitem/file")
        self.assertEqual(first_a2_file.get("id"), second_a2_file.get("id"))
        self.assertTrue(first_a2_file.findtext("pathurl"))
        self.assertIsNone(second_a2_file.findtext("pathurl"))
        self.assertEqual(root.findtext("./sequence/media/audio/track[3]/clipitem/start"), "0")
        self.assertEqual(root.findtext("./sequence/media/audio/track[4]/clipitem/start"), "50")
        self.assertEqual(
            root.findtext("./sequence/media/audio/track[3]/clipitem/logginginfo/description"),
            "Kaveh A2 role=music; gain_db=-9.0; fade_in_frames=10; fade_out_frames=12; ducking=true",
        )
        music_level = root.find(
            "./sequence/media/audio/track[3]/clipitem/filter/effect/parameter"
        )
        self.assertEqual(music_level.findtext("parameterid"), "level")
        music_keys = music_level.findall("keyframe")
        self.assertEqual([item.findtext("when") for item in music_keys],
                         ["0", "10", "63", "75"])
        self.assertAlmostEqual(float(music_keys[0].findtext("value")), 0.0)
        self.assertAlmostEqual(float(music_keys[1].findtext("value")), 10 ** (-9 / 20))
        self.assertAlmostEqual(float(music_keys[-1].findtext("value")), 0.0)
        sfx_level = root.find(
            "./sequence/media/audio/track[4]/clipitem/filter/effect/parameter"
        )
        self.assertAlmostEqual(float(sfx_level.findtext("value")), 10 ** (-3 / 20))
        self.output.write_text(xml, encoding="utf-8")
        report = validate_xmeml(self.output, self.source)
        self.assertEqual(report["a2_clip_count"], 2)
        self.assertEqual(report["a2_track_count"], 2)
        self.assertEqual(report["audio_track_count"], 2)

    def test_internal_timeline_exports_a2_when_original_video_has_no_audio(self):
        timeline_media = {
            "rate": self.media["rate"], "duration": self.media["duration"],
            "width": self.media["width"], "height": self.media["height"],
            "has_audio": False, "audio_channels": 0, "audio_sample_rate": 0,
        }
        timeline = build_timeline_project(self.plan, self.source, timeline_media)
        audio_source = self.root / "silent-music.wav"
        audio_source.write_bytes(b"audio-placeholder")
        timeline["sources"].append({
            "id": "music-source", "path": str(audio_source.resolve()), "kind": "audio"
        })
        next(track for track in timeline["tracks"] if track["id"] == "A2")["clips"] = [{
            "id": "music-1", "source_ref": "music-source", "role": "music",
            "source_in_frame": 0, "source_out_frame": 100,
            "timeline_in_frame": 0, "timeline_out_frame": 100,
            "gain_db": 0, "fade_in_frames": 0, "fade_out_frames": 0,
            "enabled": True, "muted": False, "ducking": True,
        }]
        media = {**self.media, "has_audio": False, "audio_channels": 0, "audio_rate": 0}
        with patch("export_premiere_xml.probe_audio_media",
                   return_value={"duration": 4.0, "channels": 1, "sample_rate": 44100}):
            xml = build_xmeml(None, self.source, media, timeline_project=timeline)
        self.output.write_text(xml, encoding="utf-8")
        report = validate_xmeml(self.output, self.source)
        self.assertFalse(report["has_audio_track"])
        self.assertEqual(report["a2_clip_count"], 1)
        self.assertEqual(report["a2_track_count"], 1)

    def test_timeline_premiere_export_rejects_source_identity_mismatch(self):
        timeline_media = {
            "rate": self.media["rate"], "duration": self.media["duration"],
            "width": self.media["width"], "height": self.media["height"],
            "has_audio": True, "audio_channels": self.media["audio_channels"],
            "audio_sample_rate": self.media["audio_rate"],
        }
        plan = {"source_file": "source.mp4", "source_duration": 4.0, "segments": [
            {"source_in": 0, "source_out": 4, "decision": "REVIEW", "requires_human_review": True},
        ]}
        timeline = build_timeline_project(plan, self.source, timeline_media)
        timeline["project"]["source_uri"] = (self.root / "other.mp4").as_uri()
        with self.assertRaisesRegex(ValueError, "different source"):
            build_xmeml(None, self.source, self.media, timeline_project=timeline)



if __name__ == "__main__":
    unittest.main()
