#!/usr/bin/env python3
"""Preflight a Premiere-compatible Final Cut Pro 7 XML (XMEML v5) timeline."""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname


def _positive_xml_int(value: str | None, message: str) -> int:
    if not isinstance(value, str) or not value.isascii() or not value.isdecimal():
        raise ValueError(message)
    try:
        number = int(value)
    except (ValueError, OverflowError) as exc:
        raise ValueError(message) from exc
    if number <= 0 or number > sys.maxsize:
        raise ValueError(message)
    return number


def parse_rate(node: ET.Element) -> Fraction:
    try:
        base = _positive_xml_int(node.findtext("rate/timebase"), "Invalid XMEML frame rate.")
        ntsc_value = node.findtext("rate/ntsc", "FALSE")
        if ntsc_value not in ("TRUE", "FALSE"):
            raise ValueError("Invalid XMEML NTSC flag.")
        ntsc = ntsc_value == "TRUE"
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid XMEML frame rate.") from exc
    return Fraction(base * 1000, 1001) if ntsc else Fraction(base, 1)


def validate_video_characteristics(node: ET.Element, label: str) -> dict:
    sample = node.find("samplecharacteristics")
    if sample is None:
        raise ValueError(f"{label} video sample characteristics are missing.")
    try:
        width = _positive_xml_int(sample.findtext("width"), f"{label} video dimensions are invalid.")
        height = _positive_xml_int(sample.findtext("height"), f"{label} video dimensions are invalid.")
    except ValueError as exc:
        raise ValueError(f"{label} video dimensions must be positive integers.") from exc
    pixel_aspect = sample.findtext("pixelaspectratio", "")
    anamorphic = sample.findtext("anamorphic", "FALSE").upper()
    field = sample.findtext("fielddominance", "")
    supported_aspects = {"square", "NTSC-CCIR-601", "PAL-CCIR-601"}
    if width <= 0 or height <= 0:
        raise ValueError(f"{label} video dimensions must be positive.")
    if pixel_aspect not in supported_aspects or anamorphic not in ("TRUE", "FALSE"):
        raise ValueError(f"{label} pixel aspect ratio metadata is invalid.")
    if (pixel_aspect == "square") != (anamorphic == "FALSE"):
        raise ValueError(f"{label} anamorphic flag does not match pixel aspect ratio.")
    if field not in ("none", "upper", "lower"):
        raise ValueError(f"{label} field dominance is invalid.")
    return {"width": width, "height": height, "pixel_aspect_ratio": pixel_aspect,
            "anamorphic": anamorphic == "TRUE", "field_dominance": field}


def validate_xmeml(path: Path, expected_media: Path | None = None) -> dict:
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as exc:
        raise ValueError(f"Could not parse XMEML: {exc}") from exc
    if root.tag != "xmeml" or root.get("version") != "5":
        raise ValueError("Expected Final Cut Pro 7 XMEML version 5.")
    sequences = root.findall("sequence")
    if len(sequences) != 1:
        raise ValueError("Expected exactly one XMEML sequence.")
    sequence = sequences[0]
    rate = parse_rate(sequence)
    try:
        sequence_duration = int(sequence.findtext("duration", "-1"))
    except ValueError as exc:
        raise ValueError("Invalid sequence duration.") from exc
    if sequence_duration <= 0:
        raise ValueError("Sequence duration must be positive.")
    media = sequence.find("media")
    video_track = media.find("video/track") if media is not None else None
    if video_track is None:
        raise ValueError("Sequence video track is missing.")
    clips = video_track.findall("clipitem")
    if not clips:
        raise ValueError("Sequence contains no video clips.")
    source_ranges = []
    timeline_cursor = 0
    file_ids = set()
    file_definitions = []
    for index, clip in enumerate(clips, 1):
        try:
            start, end = int(clip.findtext("in", "-1")), int(clip.findtext("out", "-1"))
            offset, finish = int(clip.findtext("start", "-1")), int(clip.findtext("end", "-1"))
            duration = int(clip.findtext("duration", "-1"))
        except ValueError as exc:
            raise ValueError(f"Clip {index} has invalid frame timing.") from exc
        if offset != timeline_cursor or start < 0 or end <= start or duration != end - start or finish != offset + duration:
            raise ValueError(f"Clip {index} has a gap, overlap, or inconsistent frame range.")
        file_node = clip.find("file")
        if file_node is None or not file_node.get("id"):
            raise ValueError(f"Clip {index} has no linked media file.")
        file_ids.add(file_node.get("id"))
        if file_node.findtext("pathurl"):
            file_definitions.append(file_node)
        source_ranges.append((start, end))
        timeline_cursor = finish
    if timeline_cursor != sequence_duration:
        raise ValueError("Video clips do not exactly cover sequence duration.")
    if len(file_ids) != 1 or len(file_definitions) != 1:
        raise ValueError("Review timeline must use one shared media ID with exactly one full file declaration.")
    file_node = file_definitions[0]
    sequence_video = media.find("video")
    source_video = file_node.find("media/video")
    if sequence_video is None or source_video is None:
        raise ValueError("Sequence or source-file video metadata is missing.")
    sequence_format = sequence_video.find("format")
    if sequence_format is None:
        raise ValueError("Sequence video format metadata is missing.")
    sequence_characteristics = validate_video_characteristics(sequence_format, "Sequence")
    source_characteristics = validate_video_characteristics(source_video, "Source")
    if sequence_characteristics != source_characteristics:
        raise ValueError("Sequence video characteristics do not match linked source-file metadata.")
    uri = file_node.findtext("pathurl", "")
    parsed = urlparse(uri)
    if parsed.scheme != "file":
        raise ValueError("Source media must use a local file URL.")
    media_path = Path(url2pathname(parsed.path))
    if parsed.netloc and parsed.netloc not in ("", "localhost"):
        media_path = Path(f"//{parsed.netloc}{url2pathname(parsed.path)}")
    if not media_path.is_file():
        raise ValueError(f"Referenced source media does not exist: {media_path}")
    if expected_media is not None and media_path.resolve() != expected_media.resolve():
        raise ValueError("XMEML references a different source media file.")
    file_duration = int(file_node.findtext("duration", "-1"))
    source_cursor = 0
    for source_start, source_end in sorted(source_ranges):
        if source_start != source_cursor:
            raise ValueError("Source clip ranges contain a gap or overlap.")
        source_cursor = source_end
    if file_duration != sequence_duration or source_cursor != file_duration:
        raise ValueError("Source clip ranges do not exactly cover the source media duration.")

    audio_node = media.find("audio")
    audio_clip_count = 0
    audio_output_channels = 0
    audio_track_count = 0
    audio_sample_rate = 0
    file_audio_sample_rate = 0
    a2_clip_count = 0
    a2_track_count = 0
    if audio_node is not None:
        file_audio = file_node.find("media/audio")
        audio_tracks = audio_node.findall("track")
        source_channels = 0
        if file_audio is not None:
            try:
                output_channels = int(audio_node.findtext("numOutputChannels", "0"))
                source_channels = int(file_audio.findtext("channelcount", "0"))
                audio_sample_rate = int(audio_node.findtext("format/samplecharacteristics/samplerate", "0"))
                file_audio_sample_rate = int(file_audio.findtext("samplecharacteristics/samplerate", "0"))
            except (TypeError, ValueError) as exc:
                raise ValueError("Audio channel count or sample rate metadata is invalid.") from exc
            if output_channels <= 0 or source_channels <= 0:
                raise ValueError("Audio output and source channel counts must be positive.")
            if output_channels != source_channels:
                raise ValueError("Sequence audio output channel count does not match linked source-file metadata.")
            if audio_sample_rate <= 0 or file_audio_sample_rate <= 0:
                raise ValueError("Audio and source-file sample rates must be positive.")
            if audio_sample_rate != file_audio_sample_rate:
                raise ValueError("Sequence audio sample rate does not match the linked source-file metadata.")
            audio_output_channels = output_channels
            if len(audio_tracks) < source_channels:
                raise ValueError("Premiere XML must contain one audio track for each source channel.")
            output_indices = [
                int(node.text or "0")
                for node in audio_node.findall("outputs/group/channel/index")
            ]
            if output_indices != list(range(1, source_channels + 1)):
                raise ValueError("Audio output channel mapping does not cover each source channel exactly once.")
            group_channels = int(audio_node.findtext("outputs/group/numchannels", "0"))
            if group_channels != source_channels:
                raise ValueError("Audio output group channel count does not match source media.")
            for channel_index, audio_track in enumerate(audio_tracks[:source_channels], 1):
                audio_clips = audio_track.findall("clipitem")
                if len(audio_clips) != len(clips):
                    raise ValueError("Audio and video tracks must contain the same number of clips.")
                for index, (audio_clip, video_clip) in enumerate(zip(audio_clips, clips), 1):
                    try:
                        audio_timing = tuple(int(audio_clip.findtext(tag, "-1"))
                                             for tag in ("in", "out", "start", "end", "duration"))
                        video_timing = tuple(int(video_clip.findtext(tag, "-1"))
                                             for tag in ("in", "out", "start", "end", "duration"))
                        source_track_index = int(audio_clip.findtext("sourcetrack/trackindex", "0"))
                    except ValueError as exc:
                        raise ValueError(f"Audio clip {index} has invalid frame or source-channel metadata.") from exc
                    if audio_timing != video_timing:
                        raise ValueError(f"Audio clip {index} does not match its corresponding video clip timing.")
                    if audio_clip.findtext("sourcetrack/mediatype") != "audio" or source_track_index != channel_index:
                        raise ValueError(f"Audio clip {index} does not map to source channel {channel_index}.")
                    audio_file = audio_clip.find("file")
                    if audio_file is None or audio_file.get("id") != next(iter(file_ids)):
                        raise ValueError(f"Audio clip {index} does not reference the shared source media.")
                    audio_clip_count += 1
                audio_track_count += 1
            for clip_index, video_clip in enumerate(clips, 1):
                links = video_clip.findall("link")
                expected_links = [("video", 1, clip_index, 0)] + [
                    ("audio", channel_index, clip_index, 1)
                    for channel_index in range(1, source_channels + 1)
                ]
                actual_links = []
                for link in links:
                    try:
                        actual_links.append((
                            link.findtext("mediatype", ""),
                            int(link.findtext("trackindex", "0")),
                            int(link.findtext("clipindex", "0")),
                            int(link.findtext("groupindex", "0")),
                        ))
                    except ValueError as exc:
                        raise ValueError(f"Video clip {clip_index} has invalid audio/video link metadata.") from exc
                if sorted(actual_links) != sorted(expected_links):
                    raise ValueError(f"Video clip {clip_index} is not linked to its matching audio channel clips.")
        else:
            # A2-only timelines route their independent lanes to a stereo sequence output.
            if audio_tracks:
                try:
                    output_channels = int(audio_node.findtext("numOutputChannels", "0"))
                    audio_sample_rate = int(audio_node.findtext("format/samplecharacteristics/samplerate", "0"))
                    output_indices = [
                        int(node.text or "0")
                        for node in audio_node.findall("outputs/group/channel/index")
                    ]
                    group_channels = int(audio_node.findtext("outputs/group/numchannels", "0"))
                except (TypeError, ValueError) as exc:
                    raise ValueError("A2 sequence audio output metadata is invalid.") from exc
                if (output_channels != 2 or group_channels != 2 or output_indices != [1, 2]
                        or audio_sample_rate <= 0):
                    raise ValueError("A2 sequence audio must route to a valid stereo output.")
        a2_file_definitions = {}
        for lane_index, audio_track in enumerate(audio_tracks[source_channels:], 1):
            lane_clips = audio_track.findall("clipitem")
            if len(lane_clips) != 1:
                raise ValueError("Each independent A2 lane must contain exactly one audio clip.")
            clip = lane_clips[0]
            try:
                source_in, source_out, start, finish, duration = (
                    int(clip.findtext(tag, "-1")) for tag in ("in", "out", "start", "end", "duration")
                )
            except ValueError as exc:
                raise ValueError("A2 clip contains invalid frame timing.") from exc
            if (source_in < 0 or source_out <= source_in or start < 0 or finish <= start
                    or duration != source_out - source_in or finish - start != duration
                    or finish > sequence_duration):
                raise ValueError("A2 clip contains invalid or inconsistent frame timing.")
            if clip.findtext("sourcetrack/mediatype") != "audio":
                raise ValueError("A2 clip must reference an audio source track.")
            a2_file = clip.find("file")
            if a2_file is None or not a2_file.get("id"):
                raise ValueError("A2 clip has no linked source audio file.")
            a2_file_id = a2_file.get("id")
            a2_uri = a2_file.findtext("pathurl", "")
            if a2_uri:
                parsed_a2 = urlparse(a2_uri)
                if parsed_a2.scheme != "file":
                    raise ValueError("A2 source media must use a local file URL.")
                a2_path = Path(url2pathname(parsed_a2.path))
                if parsed_a2.netloc and parsed_a2.netloc not in ("", "localhost"):
                    a2_path = Path(f"//{parsed_a2.netloc}{url2pathname(parsed_a2.path)}")
                if not a2_path.is_file():
                    raise ValueError(f"Referenced A2 audio source does not exist: {a2_path}")
                if a2_file.find("media/audio") is None or a2_file.find("media/video") is not None:
                    raise ValueError("A2 source file must contain audio-only media metadata.")
                try:
                    a2_source_duration = int(a2_file.findtext("duration", "-1"))
                    a2_channels = int(a2_file.findtext("media/audio/channelcount", "0"))
                    a2_rate = int(a2_file.findtext("media/audio/samplecharacteristics/samplerate", "0"))
                except (TypeError, ValueError) as exc:
                    raise ValueError("A2 source audio metadata is invalid.") from exc
                if a2_source_duration <= 0 or a2_channels <= 0 or a2_rate <= 0:
                    raise ValueError("A2 source audio metadata must be positive.")
                a2_file_definitions[a2_file_id] = a2_source_duration
            elif a2_file_id not in a2_file_definitions:
                raise ValueError("A2 media reference has no preceding full source declaration.")
            if source_out > a2_file_definitions[a2_file_id]:
                raise ValueError("A2 clip exceeds its declared source media duration.")
            a2_clip_count += 1
            a2_track_count += 1

    if rate <= 0:
        raise ValueError("Invalid sequence frame rate.")
    return {"valid": True, "version": root.get("version"), "clip_count": len(clips),
            "audio_clip_count": audio_clip_count,
            "audio_track_count": audio_track_count,
            "has_audio_track": file_node.find("media/audio") is not None,
            "audio_output_channels": audio_output_channels,
            "audio_sample_rate": audio_sample_rate,
            "a2_clip_count": a2_clip_count,
            "a2_track_count": a2_track_count,
            "video_characteristics": sequence_characteristics,
            "sequence_duration_frames": sequence_duration,
            "sequence_duration_seconds": float(Fraction(sequence_duration, 1) / rate),
            "frame_rate": str(rate), "media_path": str(media_path.resolve())}



def probe_source_audio_info(source: Path) -> dict | None:
    result = subprocess.run(
        ["ffprobe", "-v", "error",
         "-show_entries", "stream=codec_type,index,channels,sample_rate",
         "-of", "json", str(source)],
        capture_output=True, text=True, encoding="utf-8",
    )
    if result.returncode:
        raise ValueError(result.stderr.strip() or "Could not inspect source audio streams.")
    try:
        payload = json.loads(result.stdout)
        streams = payload.get("streams")
        if not isinstance(streams, list):
            raise ValueError("ffprobe returned an invalid stream list.")
        audio_streams = [stream for stream in streams
                         if isinstance(stream, dict) and stream.get("codec_type") == "audio"]
        if len(audio_streams) > 1:
            raise ValueError(
                "Multiple source audio streams are not supported by Premiere XML preflight."
            )
        if not audio_streams:
            return None
        stream = audio_streams[0]
        if not isinstance(stream, dict):
            raise ValueError("ffprobe returned malformed audio stream metadata.")
        channels = int(stream.get("channels", 0))
        sample_rate = int(stream.get("sample_rate", 0))
        if channels <= 0 or sample_rate <= 0:
            raise ValueError("Source audio channel count and sample rate must be positive.")
        return {"channels": channels, "sample_rate": sample_rate}
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        raise ValueError(f"Could not read source audio metadata: {exc}") from exc


def probe_source_has_audio(source: Path) -> bool:
    return probe_source_audio_info(source) is not None


def probe_source_rotation(source: Path) -> int:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=tags:stream_side_data=rotation",
         "-of", "json", str(source)],
        capture_output=True, text=True, encoding="utf-8",
    )
    if result.returncode:
        raise ValueError(result.stderr.strip() or "Could not inspect source video rotation.")
    try:
        payload = json.loads(result.stdout)
        streams = payload.get("streams")
        if not isinstance(streams, list) or not streams or not isinstance(streams[0], dict):
            raise ValueError("ffprobe returned no usable video stream for rotation inspection.")
        stream = streams[0]
        candidates = []
        side_data = stream.get("side_data_list", [])
        if isinstance(side_data, list):
            for item in side_data:
                if isinstance(item, dict) and "rotation" in item:
                    candidates.append(item["rotation"])
        tags = stream.get("tags", {})
        if isinstance(tags, dict) and "rotate" in tags:
            candidates.append(tags["rotate"])
        if not candidates:
            return 0
        try:
            rotation = float(candidates[0])
        except (TypeError, ValueError) as exc:
            raise ValueError("Source video rotation metadata is invalid.") from exc
        if not math.isfinite(rotation):
            raise ValueError("Source video rotation metadata is not finite.")
        nearest_quadrant = int(round(rotation / 90.0) * 90)
        if abs(rotation - nearest_quadrant) > 1.0:
            raise ValueError(f"Unsupported non-right-angle source rotation: {rotation}")
        return nearest_quadrant % 360
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        raise ValueError(f"Could not read source video rotation metadata: {exc}") from exc


def validate_audio_presence(report: dict, source_has_audio: bool) -> None:
    if report.get("has_audio_track") is not source_has_audio:
        if source_has_audio:
            raise ValueError("Source media contains audio, but the Premiere XML has no audio track.")
        raise ValueError("Premiere XML declares an audio track, but the source media has no audio stream.")


def validate_audio_format(report: dict, source_audio: dict | None) -> None:
    if source_audio is None:
        return
    if report.get("audio_output_channels") != source_audio["channels"]:
        raise ValueError("Premiere XML audio output channel count does not match the source media.")
    if report.get("audio_sample_rate") != source_audio["sample_rate"]:
        raise ValueError("Premiere XML audio sample rate does not match the source media.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xml", type=Path, required=True)
    parser.add_argument("--input", type=Path)
    args = parser.parse_args()
    try:
        report = validate_xmeml(args.xml, args.input)
        if args.input is not None:
            source_audio = probe_source_audio_info(args.input)
            validate_audio_presence(report, source_audio is not None)
            validate_audio_format(report, source_audio)
            report["source_rotation_degrees"] = probe_source_rotation(args.input)
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"Premiere XMEML validation passed: {report['clip_count']} clips, "
          f"{report['sequence_duration_seconds']:.3f}s at {report['frame_rate']} fps")
    if report.get("source_rotation_degrees", 0):
        print(
            "WARNING: Source rotation metadata is "
            f"{report['source_rotation_degrees']} degrees. XMEML does not encode "
            "an explicit rotation transform; verify orientation in Premiere.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
