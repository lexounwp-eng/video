#!/usr/bin/env python3
"""Export a full-source FCPXML timeline that can be imported into Adobe Premiere Pro."""

from __future__ import annotations

import argparse
import json
import math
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
    if isinstance(value, int):
        number = value
    elif isinstance(value, str) and value.isdecimal():
        try:
            number = int(value)
        except ValueError as exc:
            raise ValueError(message) from exc
    else:
        raise ValueError(message)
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


def frame_time(frames: int, rate: Fraction) -> str:
    if frames < 0 or rate <= 0:
        raise ValueError("Frame count and rate must be non-negative and positive.")
    value = Fraction(frames * rate.denominator, rate.numerator)
    return f"{value.numerator}/{value.denominator}s"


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
        video = next((
            item for item in streams
            if item.get("codec_type") == "video"
            and not (item.get("disposition") or {}).get("attached_pic", 0)
        ), None)
        if not video:
            raise ValueError("Source has no usable video stream.")
        audio = next((item for item in streams if item.get("codec_type") == "audio"), None)

        rate_text = video.get("avg_frame_rate")
        if not rate_text or rate_text == "0/0":
            rate_text = video.get("r_frame_rate")
        rate = parse_rate(rate_text)

        format_data = data.get("format")
        if not isinstance(format_data, dict):
            format_data = {}
        duration_value = video.get("duration")
        try:
            duration = _finite_float(duration_value, "Source duration is missing or invalid.")
        except ValueError:
            duration = _finite_float(
                format_data.get("duration"), "Source duration is missing or invalid."
            )
        width = _positive_int(video.get("width"), "Source video dimensions are invalid.")
        height = _positive_int(video.get("height"), "Source video dimensions are invalid.")
        if duration <= 0:
            raise ValueError("Source media metadata is invalid.")

        audio_rate, audio_channels = 48000, 2
        if audio is not None:
            try:
                audio_rate = _positive_int(audio.get("sample_rate", 48000), "Source audio metadata is invalid.")
                audio_channels = _positive_int(audio.get("channels", 2), "Source audio metadata is invalid.")
            except (TypeError, ValueError) as exc:
                raise ValueError("Source audio metadata is invalid.") from exc
            if audio_rate <= 0 or audio_channels <= 0:
                raise ValueError("Source audio metadata must be positive.")

        return {
            "rate": rate,
            "duration": duration,
            "width": width,
            "height": height,
            "has_audio": audio is not None,
            "audio_rate": audio_rate,
            "audio_channels": audio_channels,
        }
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read source media metadata: {exc}") from exc


def audio_rate_label(sample_rate: int) -> str:
    labels = {44100: "44.1kHz", 48000: "48kHz", 88200: "88.2kHz",
              96000: "96kHz", 176400: "176.4kHz", 192000: "192kHz"}
    if sample_rate not in labels:
        raise ValueError(f"Unsupported FCPXML audio sample rate: {sample_rate}")
    return labels[sample_rate]


def audio_layout(channels: int) -> str:
    if channels == 1:
        return "mono"
    if channels == 2:
        return "stereo"
    if channels > 2:
        return "surround"
    raise ValueError("Audio channel count must be positive.")


def build_fcpxml(plan: dict, source_path: Path, media: dict) -> str:
    if not isinstance(plan, dict):
        raise ValueError("Edit plan must be a JSON object.")
    rate = media.get("rate")
    if not isinstance(rate, Fraction) or rate <= 0 or rate > 120:
        raise ValueError("A valid source frame rate is required.")
    duration = _finite_float(media.get("duration", 0), "Source media metadata is invalid.")
    width = _positive_int(media.get("width", 0), "Source media metadata is invalid.")
    height = _positive_int(media.get("height", 0), "Source media metadata is invalid.")
    has_audio = media.get("has_audio") is True
    audio_rate = _positive_int(media.get("audio_rate", 48000), "Source audio metadata is invalid.")
    audio_channels = _positive_int(media.get("audio_channels", 2), "Source audio metadata is invalid.")
    if duration <= 0:
        raise ValueError("Source media metadata is invalid.")
    segments = plan.get("segments")
    if not isinstance(segments, list) or not segments:
        raise ValueError("Edit plan must contain a non-empty segments list.")
    try:
        plan_duration = _finite_float(
            plan["source_duration"], "Edit plan must include a valid source_duration."
        )
    except (KeyError, ValueError) as exc:
        raise ValueError("Edit plan must include a valid source_duration.") from exc
    if plan_duration <= 0:
        raise ValueError("Edit plan source_duration must be finite and positive.")

    expected_frames = seconds_to_frames(duration, rate)
    plan_frames = seconds_to_frames(plan_duration, rate)
    if expected_frames <= 0 or plan_frames != expected_frames:
        raise ValueError("Edit plan duration does not match the source media at frame precision.")

    source_file = str(plan.get("source_file") or source_path.name)
    asset_name = Path(source_file).name
    source_uri = source_path.resolve().as_uri()
    spine = ET.Element("spine")
    timeline_cursor = 0
    previous_source_end = 0

    for index, segment in enumerate(segments, start=1):
        if not isinstance(segment, dict):
            raise ValueError(f"Segment {index} must be an object.")
        if segment.get("decision") != "REVIEW" or segment.get("requires_human_review") is not True:
            raise ValueError(f"Segment {index} is not marked for mandatory human review.")
        try:
            source_in = _finite_float(segment["source_in"], f"Segment {index} has invalid source timing.")
            source_out = _finite_float(segment["source_out"], f"Segment {index} has invalid source timing.")
        except (KeyError, ValueError) as exc:
            raise ValueError(f"Segment {index} has invalid source timing.") from exc
        if source_in < 0 or source_out <= source_in:
            raise ValueError(f"Segment {index} has invalid source timing.")
        start_frame, end_frame = seconds_to_frames(source_in, rate), seconds_to_frames(source_out, rate)
        if start_frame != previous_source_end:
            if index == 1:
                raise ValueError("Edit plan does not begin at source frame zero.")
            raise ValueError(f"Edit plan contains a frame gap or overlap before segment {index}.")
        if end_frame <= start_frame or end_frame > expected_frames:
            raise ValueError(f"Segment {index} is empty or extends beyond the source.")
        clip_duration = end_frame - start_frame
        ET.SubElement(spine, "asset-clip", {
            "name": f"REVIEW {index:03d} - {asset_name}",
            "ref": "r2",
            "offset": frame_time(timeline_cursor, rate),
            "start": frame_time(start_frame, rate),
            "duration": frame_time(clip_duration, rate),
            "tcFormat": "NDF",
        })
        timeline_cursor += clip_duration
        previous_source_end = end_frame

    if previous_source_end != expected_frames or timeline_cursor != expected_frames:
        raise ValueError("Timeline does not cover the complete source duration at frame precision.")

    root = ET.Element("fcpxml", {"version": "1.10"})
    resources = ET.SubElement(root, "resources")
    ET.SubElement(resources, "format", {
        "id": "r1", "name": f"Custom {width}x{height} {rate.numerator}/{rate.denominator}",
        "frameDuration": frame_time(1, rate), "width": str(width), "height": str(height),
    })
    asset_attrs = {
        "id": "r2", "name": asset_name, "src": source_uri,
        "start": "0s", "duration": frame_time(expected_frames, rate),
        "hasVideo": "1", "hasAudio": "1" if media.get("has_audio") else "0",
        "format": "r1",
    }
    if has_audio:
        asset_attrs["audioSources"] = "1"
        asset_attrs["audioChannels"] = str(audio_channels)
        asset_attrs["audioRate"] = audio_rate_label(audio_rate)
    ET.SubElement(resources, "asset", asset_attrs)

    library = ET.SubElement(root, "library")
    event = ET.SubElement(library, "event", {"name": "AI Video Editing - Review"})
    project = ET.SubElement(event, "project", {"name": f"{Path(asset_name).stem} - Review"})
    sequence = ET.SubElement(project, "sequence", {
        "format": "r1", "duration": frame_time(expected_frames, rate),
        "tcStart": "0s", "tcFormat": "NDF",
        "audioLayout": audio_layout(audio_channels) if has_audio else "stereo",
        "audioRate": audio_rate_label(audio_rate),
    })
    sequence.append(ET.Element("spine", spine.attrib))
    sequence[-1].extend(list(spine))
    ET.indent(root, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not shutil.which("ffprobe"):
        print("ffprobe must be available on PATH.", file=sys.stderr)
        return 2
    if not args.input.is_file():
        print(f"Source video not found: {args.input}", file=sys.stderr)
        return 2
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
        media = probe_media(args.input)
        xml = build_fcpxml(plan, args.input, media)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(xml, encoding="utf-8")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"Premiere-compatible FCPXML review timeline: {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
