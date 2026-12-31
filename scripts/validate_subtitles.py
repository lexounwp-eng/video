#!/usr/bin/env python3
"""Parse and validate SubRip subtitle files before rendering."""

from __future__ import annotations

import math
import re
import sys
from pathlib import Path

TIMESTAMP = re.compile(
    r"^([0-9]{2,}):([0-9]{2}):([0-9]{2}),([0-9]{3})$"
)


def timestamp_seconds(value: str) -> float:
    match = TIMESTAMP.fullmatch(value.strip())
    if not match:
        raise ValueError(f"Invalid SRT timestamp: {value!r}")
    hours, minutes, seconds, milliseconds = map(int, match.groups())
    if minutes >= 60 or seconds >= 60:
        raise ValueError(f"Out-of-range SRT timestamp: {value!r}")
    try:
        total = hours * 3600 + minutes * 60 + seconds + milliseconds / 1000
        total = float(total)
    except OverflowError as exc:
        raise ValueError(f"Out-of-range SRT timestamp: {value!r}") from exc
    if not math.isfinite(total):
        raise ValueError(f"Out-of-range SRT timestamp: {value!r}")
    return total


def parse_srt(content: str) -> list[dict]:
    normalized = content.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n\s*\n", normalized.strip()) if normalized.strip() else []
    cues = []
    for block_index, block in enumerate(blocks, start=1):
        lines = block.splitlines()
        if len(lines) < 3:
            raise ValueError(f"Malformed SRT block {block_index}: missing numeric cue index or text")
        index_text = lines[0].strip()
        max_index = str(sys.maxsize)
        if (not index_text.isascii() or not index_text.isdecimal()
                or index_text.startswith("0")
                or len(index_text) > len(max_index)
                or (len(index_text) == len(max_index) and index_text > max_index)):
            raise ValueError(f"Malformed SRT block {block_index}: cue index must be a positive ASCII integer")
        timing = lines[1].split("-->")
        if len(timing) != 2:
            raise ValueError(f"Malformed SRT block {block_index}: invalid timing line")
        start = timestamp_seconds(timing[0])
        end = timestamp_seconds(timing[1])
        text = "\n".join(lines[2:]).strip()
        if end <= start:
            raise ValueError(f"Cue {lines[0].strip()} has a non-positive duration")
        if not text:
            raise ValueError(f"Cue {lines[0].strip()} has no subtitle text")
        cues.append({
            "index": int(index_text),
            "start": start,
            "end": end,
            "text": text,
        })
    return cues


def validate_srt(content: str, media_duration: float | None = None) -> list[str]:
    normalized_duration = None
    if media_duration is not None:
        if isinstance(media_duration, bool) or not isinstance(media_duration, (int, float)):
            return ["Media duration must be a finite positive number."]
        try:
            normalized_duration = float(media_duration)
        except (OverflowError, TypeError, ValueError):
            return ["Media duration must be a finite positive number."]
        if not math.isfinite(normalized_duration) or normalized_duration <= 0:
            return ["Media duration must be a finite positive number."]
    try:
        cues = parse_srt(content)
    except ValueError as exc:
        return [str(exc)]
    errors = []
    if not cues:
        errors.append("Subtitle file contains no cues.")
        return errors
    seen_indices = set()
    for cue in cues:
        if cue["index"] in seen_indices:
            errors.append("Duplicate subtitle cue index {}.".format(cue["index"]))
        seen_indices.add(cue["index"])
    previous = None
    for cue in cues:
        if previous is not None:
            if cue["start"] < previous["start"]:
                errors.append("Cue {} is out of chronological order.".format(cue["index"]))
            if cue["start"] < previous["end"]:
                errors.append("Cue {} overlaps the previous cue.".format(cue["index"]))
        if normalized_duration is not None and cue["end"] > normalized_duration + 0.05:
            errors.append("Cue {} ends at {:.3f}s, after media duration {:.3f}s.".format(
                cue["index"], cue["end"], normalized_duration
            ))
        previous = cue
    return errors


def validate_srt_file(path: Path, media_duration: float | None = None) -> list[str]:
    try:
        content = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        return [f"Could not read subtitle file: {exc}"]
    return validate_srt(content, media_duration)
