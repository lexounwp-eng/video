#!/usr/bin/env python3
"""Validate the structure and local media link of an exported Premiere FCPXML file."""

from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname


def parse_time(value: str) -> Fraction:
    if not isinstance(value, str) or not value.endswith("s"):
        raise ValueError(f"Invalid FCPXML rational time: {value!r}")
    raw = value[:-1]
    try:
        result = Fraction(raw)
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError(f"Invalid FCPXML rational time: {value!r}") from exc
    if result < 0:
        raise ValueError("FCPXML times cannot be negative.")
    return result

def _positive_xml_int(value: str | None, label: str) -> int:
    if not isinstance(value, str) or not value.isascii() or not value.isdecimal():
        raise ValueError(f"{label} must be a positive integer.")
    try:
        number = int(value)
    except (ValueError, OverflowError) as exc:
        raise ValueError(f"{label} must be a positive integer.") from exc
    if number <= 0 or number > sys.maxsize:
        raise ValueError(f"{label} must be a positive integer.")
    return number



def validate_fcpxml(path: Path, expected_media: Path | None = None) -> dict:
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as exc:
        raise ValueError(f"Could not parse FCPXML: {exc}") from exc
    if root.tag != "fcpxml" or root.get("version") != "1.10":
        raise ValueError("Expected an FCPXML 1.10 document.")
    resources = root.find("resources")
    if resources is None:
        raise ValueError("FCPXML resources section is missing.")
    formats = {item.get("id"): item for item in resources.findall("format")}
    assets = {item.get("id"): item for item in resources.findall("asset")}
    if len(formats) != len(resources.findall("format")) or len(assets) != len(resources.findall("asset")):
        raise ValueError("Resource IDs must be unique.")
    if not formats or not assets:
        raise ValueError("FCPXML must define a format and a media asset.")
    resource_ids = [item.get("id") for item in resources]
    if any(not item for item in resource_ids) or len(resource_ids) != len(set(resource_ids)):
        raise ValueError("All FCPXML resource IDs must be present and globally unique.")
    for fmt in formats.values():
        frame_duration = parse_time(fmt.get("frameDuration", ""))
        if frame_duration <= 0:
            raise ValueError("Format frameDuration must be positive.")
        _positive_xml_int(fmt.get("width"), "Format width")
        _positive_xml_int(fmt.get("height"), "Format height")
    for asset in assets.values():
        if asset.get("format") not in formats:
            raise ValueError("An asset references an unknown format.")
        if asset.get("hasVideo") != "1":
            raise ValueError("The source asset must contain video.")
    projects = root.findall("./library/event/project")
    if len(projects) != 1:
        raise ValueError("Expected exactly one project inside the library.")
    sequences = projects[0].findall("sequence")
    if len(sequences) != 1:
        raise ValueError("Expected exactly one sequence.")
    sequence = sequences[0]
    sequence_format_id = sequence.get("format")
    if sequence_format_id not in formats:
        raise ValueError("Sequence references an unknown format.")
    sequence_format = formats[sequence_format_id]
    frame_duration = parse_time(sequence_format.get("frameDuration", ""))
    if frame_duration <= 0:
        raise ValueError("Sequence frameDuration must be positive.")
    spine = sequence.find("spine")
    if spine is None:
        raise ValueError("Sequence spine is missing.")
    clips = spine.findall("asset-clip")
    if not clips:
        raise ValueError("Sequence contains no asset clips.")

    asset_by_id = assets
    timeline_cursor = Fraction(0)
    source_cursor = Fraction(0)
    for number, clip in enumerate(clips, 1):
        ref = clip.get("ref")
        if ref not in asset_by_id:
            raise ValueError(f"Clip {number} references an unknown asset.")
        if ref != next(iter(assets)):
            raise ValueError("All review clips must reference the single source-media asset.")
        offset = parse_time(clip.get("offset", ""))
        start = parse_time(clip.get("start", ""))
        duration = parse_time(clip.get("duration", ""))
        if duration <= 0 or offset != timeline_cursor or start != source_cursor:
            raise ValueError(f"Clip {number} has a gap, overlap, or invalid duration.")
        if any(value % frame_duration for value in (offset, start, duration)):
            raise ValueError(f"Clip {number} timing is not aligned to the sequence frame duration.")
        timeline_cursor += duration
        source_cursor += duration

    sequence_duration = parse_time(sequence.get("duration", ""))
    if timeline_cursor != sequence_duration:
        raise ValueError("Clip durations do not exactly cover the sequence.")

    if len(assets) != 1:
        raise ValueError("Expected one external source-media asset.")
    asset = next(iter(assets.values()))
    if asset.get("format") != sequence_format_id:
        raise ValueError("Source asset and sequence must use the same video format.")
    asset_start = parse_time(asset.get("start", ""))
    if asset_start != 0:
        raise ValueError("Source asset must begin at zero for contiguous review clips.")
    asset_duration = parse_time(asset.get("duration", ""))
    if asset_duration % frame_duration:
        raise ValueError("Source asset duration is not aligned to the sequence frame duration.")
    if asset_duration != source_cursor:
        raise ValueError("Clip source ranges do not exactly cover the source asset duration.")
    uri = asset.get("src", "")
    parsed = urlparse(uri)
    if parsed.scheme != "file":
        raise ValueError("Source media must use a local file:// URI.")
    media_path = Path(url2pathname(parsed.path))
    if parsed.netloc and parsed.netloc not in ("", "localhost"):
        media_path = Path(f"//{parsed.netloc}{url2pathname(parsed.path)}")
    if not media_path.is_file():
        raise ValueError(f"Referenced source media does not exist: {media_path}")
    if expected_media is not None and media_path.resolve() != expected_media.resolve():
        raise ValueError("FCPXML references a different source media file.")

    return {
        "valid": True,
        "version": root.get("version"),
        "clip_count": len(clips),
        "sequence_duration_seconds": float(sequence_duration),
        "source_duration_seconds": float(asset_duration),
        "media_path": str(media_path.resolve()),
        "checks": [
            "FCPXML XML structure and version",
            "unique and resolvable resource references",
            "valid video format and positive frame dimensions",
            "contiguous source and timeline clip ranges",
            "exact source asset and sequence coverage",
            "existing local source-media reference",
            "frame-aligned clip timing and matching sequence/source formats",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fcpxml", type=Path, required=True)
    parser.add_argument("--input", type=Path, help="Optional expected source media path")
    args = parser.parse_args()
    try:
        report = validate_fcpxml(args.fcpxml, args.input)
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"FCPXML validation passed: {report['clip_count']} clips, "
          f"{report['sequence_duration_seconds']:.3f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
