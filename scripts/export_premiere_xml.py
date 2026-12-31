#!/usr/bin/env python3
"""Export a Premiere-compatible Final Cut Pro 7 XML (XMEML v5) review timeline."""

from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path


def parse_rate(value: str) -> Fraction:
    try:
        rate = Fraction(value)
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError(f"Invalid frame rate: {value}") from exc
    if rate <= 0 or rate > 120:
        raise ValueError(f"Unsupported frame rate: {value}")
    return rate


def xmeml_rate(rate: Fraction) -> tuple[int, bool]:
    fractional = {
        Fraction(24000, 1001): 24,
        Fraction(30000, 1001): 30,
        Fraction(60000, 1001): 60,
    }
    if rate in fractional:
        return fractional[rate], True
    if rate.denominator != 1:
        raise ValueError(f"XMEML cannot safely represent this frame rate: {rate}")
    return rate.numerator, False


def _finite_float(value: object, message: str) -> float:
    if isinstance(value, bool):
        raise ValueError(message)
    try:
        number = float(value)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError(message) from exc
    if not math.isfinite(number):
        raise ValueError(message)
    return number


def _positive_int(value: object, message: str) -> int:
    if isinstance(value, bool):
        raise ValueError(message)
    try:
        if isinstance(value, str):
            if not value.isdecimal():
                raise ValueError(message)
            number = int(value)
        elif isinstance(value, int):
            number = value
        else:
            raise ValueError(message)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError(message) from exc
    if number <= 0 or number > sys.maxsize:
        raise ValueError(message)
    return number


def seconds_to_frames(seconds: float, rate: Fraction) -> int:
    seconds = _finite_float(seconds, "Timeline times must be finite and non-negative.")
    if seconds < 0:
        raise ValueError("Timeline times must be finite and non-negative.")
    try:
        return int(round(seconds * float(rate)))
    except (OverflowError, ValueError) as exc:
        raise ValueError("Timeline time exceeds the supported frame range.") from exc


def add_rate(parent: ET.Element, rate: Fraction) -> None:
    timebase, ntsc = xmeml_rate(rate)
    node = ET.SubElement(parent, "rate")
    ET.SubElement(node, "timebase").text = str(timebase)
    ET.SubElement(node, "ntsc").text = "TRUE" if ntsc else "FALSE"


PIXEL_ASPECT_RATIOS = {
    "1:1": "square",
    "10:11": "NTSC-CCIR-601",
    "16:15": "PAL-CCIR-601",
}


def parse_pixel_aspect_ratio(value: str | None) -> tuple[str, bool]:
    raw = (value or "1:1").strip()
    if raw in ("N/A", "0:1", "0/1", ""):
        raw = "1:1"
    parts = raw.replace("/", ":").split(":")
    if len(parts) != 2:
        raise ValueError(f"Unsupported source pixel aspect ratio: {value}")
    try:
        ratio = Fraction(int(parts[0]), int(parts[1]))
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError(f"Invalid source pixel aspect ratio: {value}") from exc
    if ratio <= 0:
        raise ValueError(f"Invalid source pixel aspect ratio: {value}")
    normalized = f"{ratio.numerator}:{ratio.denominator}"
    label = PIXEL_ASPECT_RATIOS.get(normalized)
    if label is None:
        raise ValueError(f"Unsupported source pixel aspect ratio for safe XMEML export: {value}")
    return label, ratio != 1


def parse_field_dominance(value: str | None) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Unsupported or missing source field order: metadata is required.")
    order = value.strip().lower()
    if order == "progressive":
        return "none"
    if order in ("tt", "tb"):
        return "upper"
    if order in ("bb", "bt"):
        return "lower"
    raise ValueError(f"Unsupported or unknown source field order: {value}")


def detect_field_dominance(source: Path) -> str:
    """Use FFmpeg idet only when ffprobe cannot identify the scan order."""
    if not shutil.which("ffmpeg"):
        raise ValueError("FFmpeg is required to detect unknown source field order.")
    result = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-i", str(source), "-filter:v", "idet",
            "-frames:v", "1000", "-an", "-f", "null", "-",
        ],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    output = (result.stdout or "") + "\\n" + (result.stderr or "")
    matches = re.findall(
        r"Multi frame detection:\s*TFF:\s*(\d+)\s+BFF:\s*(\d+)"
        r"\s+Progressive:\s*(\d+)\s+Undetermined:\s*(\d+)",
        output, re.IGNORECASE,
    )
    if result.returncode and not matches:
        raise ValueError("FFmpeg could not determine source field order.")
    if not matches:
        raise ValueError("FFmpeg field-order detection returned no usable multi-frame result.")
    tff, bff, progressive, undetermined = map(int, matches[-1])
    if undetermined == 0 and progressive > 0 and tff == 0 and bff == 0:
        return "none"
    if undetermined == 0 and tff > 0 and bff == 0 and progressive == 0:
        return "upper"
    if undetermined == 0 and bff > 0 and tff == 0 and progressive == 0:
        return "lower"
    raise ValueError(
        "FFmpeg field-order detection is mixed or inconclusive "
        f"(TFF={tff}, BFF={bff}, Progressive={progressive}, Undetermined={undetermined})."
    )


def probe_audio_media(source: Path, ffprobe_executable: str = "ffprobe") -> dict:
    """Read metadata for an independent audio-only timeline source."""
    if not isinstance(ffprobe_executable, str) or not ffprobe_executable:
        raise ValueError("FFprobe executable path is invalid.")
    result = subprocess.run(
        [ffprobe_executable, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(source)],
        capture_output=True, text=True, encoding="utf-8",
    )
    if result.returncode:
        raise ValueError(result.stderr.strip() or f"Could not inspect audio source: {source}")
    try:
        payload = json.loads(result.stdout)
        streams = payload.get("streams")
        if not isinstance(streams, list):
            raise ValueError("ffprobe returned an invalid audio stream list.")
        audio = [item for item in streams if isinstance(item, dict) and item.get("codec_type") == "audio"]
        if len(audio) != 1:
            raise ValueError(f"Audio source must contain exactly one audio stream: {source}")
        stream = audio[0]
        channels = _positive_int(stream.get("channels"), "Audio source channel count is invalid.")
        sample_rate = _positive_int(stream.get("sample_rate"), "Audio source sample rate is invalid.")
        fmt = payload.get("format") if isinstance(payload.get("format"), dict) else {}
        try:
            duration = _finite_float(stream.get("duration"), "Audio source duration is invalid.")
        except ValueError:
            duration = _finite_float(fmt.get("duration"), "Audio source duration is invalid.")
        if duration <= 0:
            raise ValueError("Audio source duration must be positive.")
        return {"duration": duration, "channels": channels, "sample_rate": sample_rate}
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read audio source metadata for {source}: {exc}") from exc


def add_audio_file_metadata(file_node: ET.Element, source_path: Path,
                            file_id: str, duration_frames: int, rate: Fraction,
                            audio_media: dict) -> None:
    file_node.set("id", file_id)
    ET.SubElement(file_node, "name").text = source_path.name
    ET.SubElement(file_node, "pathurl").text = source_path.resolve().as_uri()
    ET.SubElement(file_node, "duration").text = str(duration_frames)
    add_rate(file_node, rate)
    file_media = ET.SubElement(file_node, "media")
    file_audio = ET.SubElement(file_media, "audio")
    sample = ET.SubElement(file_audio, "samplecharacteristics")
    ET.SubElement(sample, "depth").text = "16"
    ET.SubElement(sample, "samplerate").text = str(audio_media["sample_rate"])
    ET.SubElement(file_audio, "channelcount").text = str(audio_media["channels"])
    if audio_media["channels"] == 1:
        ET.SubElement(file_audio, "layout").text = "mono"
    elif audio_media["channels"] == 2:
        ET.SubElement(file_audio, "layout").text = "stereo"


def add_sample_characteristics(parent: ET.Element, media: dict) -> None:
    sample = ET.SubElement(parent, "samplecharacteristics")
    add_rate(sample, media["rate"])
    ET.SubElement(sample, "width").text = str(media["width"])
    ET.SubElement(sample, "height").text = str(media["height"])
    pixel_aspect_ratio = media.get("pixel_aspect_ratio", "square")
    anamorphic = media.get("anamorphic", pixel_aspect_ratio != "square")
    ET.SubElement(sample, "anamorphic").text = "TRUE" if anamorphic else "FALSE"
    ET.SubElement(sample, "pixelaspectratio").text = pixel_aspect_ratio
    ET.SubElement(sample, "fielddominance").text = media.get("field_dominance", "none")


def probe_media(source: Path) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(source)],
        capture_output=True, text=True, encoding="utf-8",
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "ffprobe media query failed.")
    try:
        data = json.loads(result.stdout)
        if not isinstance(data, dict) or not isinstance(data.get("streams"), list):
            raise ValueError("ffprobe returned an invalid stream list.")
        streams = [item for item in data["streams"] if isinstance(item, dict)]
        video = next((item for item in streams if item.get("codec_type") == "video"
                      and not (item.get("disposition") or {}).get("attached_pic", 0)), None)
        if video is None:
            raise ValueError("Source has no usable video stream.")
        audio_streams = [item for item in streams if item.get("codec_type") == "audio"]
        if len(audio_streams) > 1:
            raise ValueError(
                "Multiple source audio streams are not supported yet; "
                "select or consolidate one audio stream before Premiere XML export."
            )
        audio = audio_streams[0] if audio_streams else None
        rate_text = video.get("avg_frame_rate")
        if not rate_text or rate_text == "0/0":
            rate_text = video.get("r_frame_rate")
        try:
            rate = parse_rate(rate_text)
            xmeml_rate(rate)
        except ValueError:
            # XMEML requires a supported constant timebase. FFprobe's average
            # rate can be a duration-derived fraction even when the stream's
            # nominal rate is a standard integer or NTSC rate.
            fallback_rate = video.get("r_frame_rate")
            if not fallback_rate or fallback_rate == "0/0":
                raise
            rate = parse_rate(fallback_rate)
            xmeml_rate(rate)
        fmt = data.get("format") if isinstance(data.get("format"), dict) else {}
        try:
            duration = _finite_float(video.get("duration"), "Source media duration is invalid.")
        except ValueError:
            duration = _finite_float(fmt.get("duration"), "Source media duration is invalid.")
        width = _positive_int(video.get("width"), "Source media dimensions are invalid.")
        height = _positive_int(video.get("height"), "Source media dimensions are invalid.")
        pixel_aspect_ratio, anamorphic = parse_pixel_aspect_ratio(video.get("sample_aspect_ratio"))
        try:
            field_dominance = parse_field_dominance(video.get("field_order"))
        except ValueError:
            field_order = video.get("field_order")
            if field_order is not None and str(field_order).strip().lower() not in (
                    "unknown", "unspecified", "n/a", ""):
                raise
            field_dominance = detect_field_dominance(source)
        if duration <= 0:
            raise ValueError("Source media metadata is invalid.")
        audio_channels = _positive_int(audio.get("channels"), "Source audio channel count is invalid.") if audio else 0
        audio_rate = _positive_int(audio.get("sample_rate"), "Source audio sample rate is invalid.") if audio else 0
        if audio and (audio_channels <= 0 or audio_rate <= 0):
            raise ValueError("Source audio channel count and sample rate must be positive.")
        return {"rate": rate, "duration": duration, "width": width, "height": height,
                "pixel_aspect_ratio": pixel_aspect_ratio, "anamorphic": anamorphic,
                "field_dominance": field_dominance,
                "has_audio": audio is not None, "audio_channels": audio_channels,
                "audio_rate": audio_rate}
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read source media metadata: {exc}") from exc


def add_audio_levels_filter(clip_node: ET.Element, audio_clip: dict) -> None:
    """Encode clip gain and fades as the standard XMEML Audio Levels effect."""
    length = int(audio_clip["duration_frames"])
    gain = 10 ** (float(audio_clip["gain_db"]) / 20.0)
    fade_in = int(audio_clip["fade_in_frames"])
    fade_out = int(audio_clip["fade_out_frames"])
    if abs(gain - 1.0) < 1e-12 and fade_in == 0 and fade_out == 0:
        return

    def envelope(frame: float) -> float:
        factors = [1.0]
        if fade_in:
            factors.append(max(0.0, min(1.0, frame / fade_in)))
        if fade_out:
            factors.append(max(0.0, min(1.0, (length - frame) / fade_out)))
        return gain * min(factors)

    keyframes = {0.0, float(length)}
    if fade_in:
        keyframes.add(float(fade_in))
    if fade_out:
        keyframes.add(float(length - fade_out))
    if fade_in and fade_out and fade_in + fade_out > length:
        crossing = length * fade_in / (fade_in + fade_out)
        keyframes.add(float(crossing))

    filter_node = ET.SubElement(clip_node, "filter")
    effect = ET.SubElement(filter_node, "effect")
    ET.SubElement(effect, "name").text = "Audio Levels"
    ET.SubElement(effect, "effectid").text = "audiolevels"
    ET.SubElement(effect, "effectcategory").text = "audiolevels"
    ET.SubElement(effect, "effecttype").text = "audiolevels"
    ET.SubElement(effect, "mediatype").text = "audio"
    parameter = ET.SubElement(effect, "parameter")
    ET.SubElement(parameter, "name").text = "Level"
    ET.SubElement(parameter, "parameterid").text = "level"
    ET.SubElement(parameter, "valuemin").text = "0"
    ET.SubElement(parameter, "valuemax").text = "3.98109"
    if not fade_in and not fade_out:
        ET.SubElement(parameter, "value").text = f"{gain:.9f}"
        return
    for frame in sorted(keyframes):
        keyframe = ET.SubElement(parameter, "keyframe")
        ET.SubElement(keyframe, "when").text = f"{frame:.6f}".rstrip("0").rstrip(".")
        ET.SubElement(keyframe, "value").text = f"{envelope(frame):.9f}"


def build_xmeml(plan: dict | None, source_path: Path, media: dict, *, timeline_project: dict | None = None) -> str:
    if timeline_project is None and not isinstance(plan, dict):
        raise ValueError("Edit plan must be a JSON object.")
    rate = media.get("rate")
    if not isinstance(rate, Fraction):
        raise ValueError("A rational source frame rate is required.")
    timebase, ntsc = xmeml_rate(rate)
    duration = _finite_float(media.get("duration", 0), "Source media metadata is invalid.")
    width = _positive_int(media.get("width", 0), "Source media dimensions are invalid.")
    height = _positive_int(media.get("height", 0), "Source media dimensions are invalid.")
    if duration <= 0:
        raise ValueError("Source media metadata is invalid.")
    pixel_aspect_ratio = media.get("pixel_aspect_ratio", "square")
    if not isinstance(pixel_aspect_ratio, str) or pixel_aspect_ratio not in set(PIXEL_ASPECT_RATIOS.values()):
        raise ValueError("Source pixel aspect ratio is not supported for XMEML export.")
    anamorphic = media.get("anamorphic", pixel_aspect_ratio != "square")
    field_dominance = media.get("field_dominance", "none")
    if (not isinstance(anamorphic, bool)
            or anamorphic != (pixel_aspect_ratio != "square")
            or field_dominance not in ("none", "upper", "lower")):
        raise ValueError("Source pixel or field-dominance metadata is invalid.")
    has_audio = media.get("has_audio")
    if not isinstance(has_audio, bool):
        raise ValueError("Source audio presence metadata must be boolean.")
    if has_audio:
        audio_channels = media.get("audio_channels")
        audio_rate = media.get("audio_rate")
        if (isinstance(audio_channels, bool) or not isinstance(audio_channels, int)
                or audio_channels <= 0 or isinstance(audio_rate, bool)
                or not isinstance(audio_rate, int) or audio_rate <= 0):
            raise ValueError("Source audio channel count and sample rate must be positive integers.")
    expected_frames = seconds_to_frames(duration, rate)
    clips = []
    a2_clips = []
    a2_media_by_path = {}
    if timeline_project is not None:
        if (not isinstance(timeline_project, dict)
                or timeline_project.get("schema") != "kaveh-video-timeline"
                or timeline_project.get("schema_version") != 1):
            raise ValueError("Unsupported internal timeline project.")
        project_info = timeline_project.get("project")
        if not isinstance(project_info, dict):
            raise ValueError("Internal timeline project metadata is missing.")
        if project_info.get("duration_frames") != expected_frames:
            raise ValueError("Internal timeline duration does not match source media.")
        frame_rate = project_info.get("frame_rate")
        if (not isinstance(frame_rate, dict)
                or frame_rate.get("numerator") != rate.numerator
                or frame_rate.get("denominator") != rate.denominator):
            raise ValueError("Internal timeline frame rate does not match source media.")
        if project_info.get("source_uri") != source_path.resolve().as_uri():
            raise ValueError("Internal timeline references a different source media file.")
        track_map = {
            track.get("id"): track for track in timeline_project.get("tracks", [])
            if isinstance(track, dict)
        }
        video_track = track_map.get("V1")
        video_items = video_track.get("clips") if isinstance(video_track, dict) else None
        if not isinstance(video_items, list) or not video_items:
            raise ValueError("Internal timeline has no V1 video clips.")
        timeline_cursor = 0
        source_ranges = []
        seen_ids = set()
        ordered_items = sorted(video_items, key=lambda row: row.get("timeline_in_frame", -1)
                               if isinstance(row, dict) else -1)
        for number, item in enumerate(ordered_items, 1):
            if not isinstance(item, dict):
                raise ValueError(f"Internal timeline video clip {number} is invalid.")
            start, end = item.get("source_in_frame"), item.get("source_out_frame")
            offset, finish = item.get("timeline_in_frame"), item.get("timeline_out_frame")
            values = (start, end, offset, finish)
            if (any(isinstance(value, bool) or not isinstance(value, int) for value in values)
                    or not isinstance(item.get("id"), str) or item["id"] in seen_ids
                    or start < 0 or end <= start or end > expected_frames
                    or offset != timeline_cursor or finish - offset != end - start
                    or item.get("decision") != "REVIEW"
                    or item.get("requires_human_review") is not True
                    or item.get("applied") is not False):
                raise ValueError(f"Internal timeline video clip {number} has invalid or unreviewed timing.")
            seen_ids.add(item["id"])
            source_ranges.append((start, end))
            clips.append({"number": number, "start": start, "end": end,
                          "timeline_start": offset, "timeline_end": finish})
            timeline_cursor = finish
        if timeline_cursor != expected_frames:
            raise ValueError("Internal timeline clips do not cover the complete sequence duration.")
        source_cursor = 0
        for start, end in sorted(source_ranges):
            if start != source_cursor:
                raise ValueError("Internal timeline must preserve complete, non-overlapping source coverage.")
            source_cursor = end
        if source_cursor != expected_frames:
            raise ValueError("Internal timeline must preserve complete source coverage.")
        audio_track = track_map.get("A1")
        audio_items = audio_track.get("clips", []) if isinstance(audio_track, dict) else []
        if has_audio:
            audio_by_video = {}
            for audio_item in audio_items:
                if not isinstance(audio_item, dict):
                    raise ValueError("Internal timeline original-audio clip is invalid.")
                linked_id = audio_item.get("linked_video_id")
                if linked_id in audio_by_video:
                    raise ValueError("Internal timeline contains duplicate original-audio links.")
                audio_by_video[linked_id] = audio_item
            if set(audio_by_video) != seen_ids:
                raise ValueError("Internal timeline original audio must be linked to every video clip.")
            for video_item in ordered_items:
                audio_item = audio_by_video[video_item["id"]]
                for key in ("source_in_frame", "source_out_frame", "timeline_in_frame", "timeline_out_frame"):
                    if audio_item.get(key) != video_item.get(key):
                        raise ValueError("Internal timeline audio and video clip timing is not synchronized.")
        elif audio_items:
            raise ValueError("Internal timeline has audio clips but the source has no audio stream.")
        try:
            from timeline_audio import resolve_audio_track
            resolved_a2 = resolve_audio_track(timeline_project)
        except ImportError as exc:
            raise ValueError("Timeline A2 audio support is unavailable.") from exc
        a2_clips = resolved_a2["clips"]
        for audio_clip in a2_clips:
            audio_path = Path(audio_clip["source_path"]).expanduser().resolve()
            if not audio_path.is_file():
                raise ValueError(f"A2 audio source does not exist: {audio_path}")
            audio_clip["source_path"] = str(audio_path)
            if str(audio_path) not in a2_media_by_path:
                audio_media = probe_audio_media(audio_path)
                source_frames = seconds_to_frames(audio_media["duration"], rate)
                if audio_clip["source_out_frame"] > source_frames:
                    raise ValueError(
                        f"A2 clip {audio_clip['clip_id']} exceeds its audio source duration."
                    )
                a2_media_by_path[str(audio_path)] = audio_media
        source_name = Path(str(project_info.get("source_file") or source_path.name)).name
    else:
        try:
            plan_duration = _finite_float(plan["source_duration"], "Edit plan must include source_duration.")
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Edit plan must include source_duration.") from exc
        if not math.isfinite(plan_duration) or seconds_to_frames(plan_duration, rate) != expected_frames:
            raise ValueError("Edit plan duration does not match source media at frame precision.")
        segments = plan.get("segments")
        if not isinstance(segments, list) or not segments:
            raise ValueError("Edit plan must contain a non-empty segments list.")
        source_cursor = 0
        timeline_cursor = 0
        for number, segment in enumerate(segments, 1):
            if not isinstance(segment, dict):
                raise ValueError(f"Segment {number} must be an object.")
            if segment.get("decision") != "REVIEW" or segment.get("requires_human_review") is not True:
                raise ValueError(f"Segment {number} is not marked for mandatory human review.")
            try:
                start = seconds_to_frames(segment["source_in"], rate)
                end = seconds_to_frames(segment["source_out"], rate)
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"Segment {number} has invalid source timing.") from exc
            if start != source_cursor or end <= start or end > expected_frames:
                raise ValueError(f"Segment {number} has a gap, overlap, or out-of-range source interval.")
            length = end - start
            clips.append({"number": number, "start": start, "end": end,
                          "timeline_start": timeline_cursor, "timeline_end": timeline_cursor + length})
            source_cursor = end
            timeline_cursor += length
        if source_cursor != expected_frames or timeline_cursor != expected_frames:
            raise ValueError("Review timeline must preserve complete source coverage.")
        source_name = Path(str(plan.get("source_file") or source_path.name)).name
    source_uri = source_path.resolve().as_uri()
    root = ET.Element("xmeml", {"version": "5"})
    sequence = ET.SubElement(root, "sequence", {"id": "sequence-1"})
    ET.SubElement(sequence, "name").text = f"{Path(source_name).stem} - Review"
    ET.SubElement(sequence, "duration").text = str(expected_frames)
    add_rate(sequence, rate)
    timecode = ET.SubElement(sequence, "timecode")
    add_rate(timecode, rate)
    drop_frame = rate in (Fraction(30000, 1001), Fraction(60000, 1001))
    ET.SubElement(timecode, "string").text = "00:00:00;00" if drop_frame else "00:00:00:00"
    ET.SubElement(timecode, "frame").text = "0"
    ET.SubElement(timecode, "displayformat").text = "DF" if drop_frame else "NDF"

    media_node = ET.SubElement(sequence, "media")
    video = ET.SubElement(media_node, "video")
    video_format = ET.SubElement(video, "format")
    add_sample_characteristics(video_format, media)
    video_track = ET.SubElement(video, "track")
    for item in clips:
        clip = ET.SubElement(video_track, "clipitem", {"id": f"clipitem-video-{item['number']}"})
        ET.SubElement(clip, "name").text = f"REVIEW {item['number']:03d} - {source_name}"
        ET.SubElement(clip, "duration").text = str(item["end"] - item["start"])
        add_rate(clip, rate)
        ET.SubElement(clip, "start").text = str(item["timeline_start"])
        ET.SubElement(clip, "end").text = str(item["timeline_end"])
        ET.SubElement(clip, "in").text = str(item["start"])
        ET.SubElement(clip, "out").text = str(item["end"])
        file_node = ET.SubElement(clip, "file", {"id": "file-source"})
        if item["number"] == 1:
            ET.SubElement(file_node, "name").text = source_name
            ET.SubElement(file_node, "pathurl").text = source_uri
            ET.SubElement(file_node, "duration").text = str(expected_frames)
            add_rate(file_node, rate)
            file_media = ET.SubElement(file_node, "media")
            file_video = ET.SubElement(file_media, "video")
            add_sample_characteristics(file_video, media)
            if media.get("has_audio"):
                file_audio = ET.SubElement(file_media, "audio")
                audio_sample = ET.SubElement(file_audio, "samplecharacteristics")
                ET.SubElement(audio_sample, "depth").text = "16"
                ET.SubElement(audio_sample, "samplerate").text = str(media.get("audio_rate", 48000))
                source_channels = int(media.get("audio_channels", 0))
                ET.SubElement(file_audio, "channelcount").text = str(source_channels)
                if source_channels == 1:
                    ET.SubElement(file_audio, "layout").text = "mono"
                elif source_channels == 2:
                    ET.SubElement(file_audio, "layout").text = "stereo"
        sourcetrack = ET.SubElement(clip, "sourcetrack")
        ET.SubElement(sourcetrack, "mediatype").text = "video"
        ET.SubElement(sourcetrack, "trackindex").text = "1"
        if media.get("has_audio"):
            video_link = ET.SubElement(clip, "link")
            ET.SubElement(video_link, "mediatype").text = "video"
            ET.SubElement(video_link, "trackindex").text = "1"
            ET.SubElement(video_link, "clipindex").text = str(item["number"])
            for channel_index in range(1, int(media["audio_channels"]) + 1):
                audio_link = ET.SubElement(clip, "link")
                ET.SubElement(audio_link, "mediatype").text = "audio"
                ET.SubElement(audio_link, "trackindex").text = str(channel_index)
                ET.SubElement(audio_link, "clipindex").text = str(item["number"])
                ET.SubElement(audio_link, "groupindex").text = "1"
        ET.SubElement(clip, "enabled").text = "TRUE"

    if media.get("has_audio"):
        audio_channels = int(media.get("audio_channels", 0))
        audio = ET.SubElement(media_node, "audio")
        ET.SubElement(audio, "numOutputChannels").text = str(audio_channels)
        audio_format = ET.SubElement(audio, "format")
        audio_sample = ET.SubElement(audio_format, "samplecharacteristics")
        ET.SubElement(audio_sample, "depth").text = "16"
        ET.SubElement(audio_sample, "samplerate").text = str(media.get("audio_rate", 48000))
        outputs = ET.SubElement(audio, "outputs")
        group = ET.SubElement(outputs, "group")
        ET.SubElement(group, "index").text = "1"
        ET.SubElement(group, "numchannels").text = str(audio_channels)
        ET.SubElement(group, "downmix").text = "0"
        for channel_index in range(1, audio_channels + 1):
            channel = ET.SubElement(group, "channel")
            ET.SubElement(channel, "index").text = str(channel_index)
        for channel_index in range(1, audio_channels + 1):
            audio_track = ET.SubElement(audio, "track")
            for item in clips:
                clip = ET.SubElement(
                    audio_track, "clipitem",
                    {"id": f"clipitem-audio-{channel_index}-{item['number']}"},
                )
                ET.SubElement(clip, "name").text = (
                    f"REVIEW {item['number']:03d} - {source_name} - Audio {channel_index}"
                )
                ET.SubElement(clip, "duration").text = str(item["end"] - item["start"])
                add_rate(clip, rate)
                ET.SubElement(clip, "start").text = str(item["timeline_start"])
                ET.SubElement(clip, "end").text = str(item["timeline_end"])
                ET.SubElement(clip, "in").text = str(item["start"])
                ET.SubElement(clip, "out").text = str(item["end"])
                ET.SubElement(clip, "file", {"id": "file-source"})
                sourcetrack = ET.SubElement(clip, "sourcetrack")
                ET.SubElement(sourcetrack, "mediatype").text = "audio"
                ET.SubElement(sourcetrack, "trackindex").text = str(channel_index)
                ET.SubElement(clip, "enabled").text = "TRUE"
    # Keep each A2 clip on its own editable Premiere audio lane. This safely
    # preserves overlaps without flattening music and sound effects together.
    audio_node = media_node.find("audio")
    if a2_clips and audio_node is None:
        audio_node = ET.SubElement(media_node, "audio")
        ET.SubElement(audio_node, "numOutputChannels").text = "2"
        audio_format = ET.SubElement(audio_node, "format")
        sample = ET.SubElement(audio_format, "samplecharacteristics")
        ET.SubElement(sample, "depth").text = "16"
        ET.SubElement(sample, "samplerate").text = "48000"
        outputs = ET.SubElement(audio_node, "outputs")
        group = ET.SubElement(outputs, "group")
        ET.SubElement(group, "index").text = "1"
        ET.SubElement(group, "numchannels").text = "2"
        ET.SubElement(group, "downmix").text = "0"
        for channel_index in (1, 2):
            channel = ET.SubElement(group, "channel")
            ET.SubElement(channel, "index").text = str(channel_index)
    a2_file_ids = {}
    for lane_index, audio_clip in enumerate(a2_clips, 1):
        lane = ET.SubElement(audio_node, "track")
        source_path_a2 = Path(audio_clip["source_path"])
        source_key = str(source_path_a2)
        source_meta = a2_media_by_path[source_key]
        source_duration_frames = seconds_to_frames(source_meta["duration"], rate)
        file_id = a2_file_ids.get(source_key)
        declare_file = file_id is None
        if declare_file:
            file_id = f"file-a2-source-{len(a2_file_ids) + 1}"
            a2_file_ids[source_key] = file_id
        clip_node = ET.SubElement(lane, "clipitem", {"id": f"clipitem-a2-{lane_index}"})
        role_label = "Music" if audio_clip["role"] == "music" else "SFX"
        ET.SubElement(clip_node, "name").text = f"A2 {role_label} - {source_path_a2.name}"
        length = audio_clip["duration_frames"]
        ET.SubElement(clip_node, "duration").text = str(length)
        add_rate(clip_node, rate)
        ET.SubElement(clip_node, "start").text = str(audio_clip["timeline_in_frame"])
        ET.SubElement(clip_node, "end").text = str(audio_clip["timeline_out_frame"])
        ET.SubElement(clip_node, "in").text = str(audio_clip["source_in_frame"])
        ET.SubElement(clip_node, "out").text = str(audio_clip["source_out_frame"])
        file_node = ET.SubElement(clip_node, "file")
        if declare_file:
            add_audio_file_metadata(
                file_node, source_path_a2, file_id, source_duration_frames, rate, source_meta
            )
        else:
            file_node.set("id", file_id)
        add_audio_levels_filter(clip_node, audio_clip)
        source_track = ET.SubElement(clip_node, "sourcetrack")
        ET.SubElement(source_track, "mediatype").text = "audio"
        ET.SubElement(source_track, "trackindex").text = "1"
        ET.SubElement(clip_node, "enabled").text = (
            "TRUE" if audio_clip["enabled"] and not audio_clip["muted"] else "FALSE"
        )
        logging = ET.SubElement(clip_node, "logginginfo")
        ET.SubElement(logging, "description").text = (
            f"Kaveh A2 role={audio_clip['role']}; gain_db={audio_clip['gain_db']}; "
            f"fade_in_frames={audio_clip['fade_in_frames']}; "
            f"fade_out_frames={audio_clip['fade_out_frames']}; "
            f"ducking={str(audio_clip['ducking']).lower()}"
        )

    ET.indent(root, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--timeline", type=Path, help="Export an edited internal timeline project")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not shutil.which("ffprobe"):
        print("ffprobe must be available on PATH.", file=sys.stderr)
        return 2
    if not args.input.is_file():
        print(f"Source video not found: {args.input}", file=sys.stderr)
        return 2
    if bool(args.plan) == bool(args.timeline):
        print("Provide exactly one of --plan or --timeline.", file=sys.stderr)
        return 2
    try:
        media = probe_media(args.input)
        if args.timeline:
            timeline_project = json.loads(args.timeline.read_text(encoding="utf-8-sig"))
            xml = build_xmeml(None, args.input, media, timeline_project=timeline_project)
        else:
            plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
            xml = build_xmeml(plan, args.input, media)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(xml, encoding="utf-8")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"Premiere-compatible FCP7 XML review timeline: {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
