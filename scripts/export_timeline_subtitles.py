#!/usr/bin/env python3
"""Export the editable T1 subtitle track from a Kaveh timeline project as SRT."""

from __future__ import annotations

import argparse
import json
import math
import sys
from fractions import Fraction
from pathlib import Path


def _integer(value: object, message: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(message)
    return value


def _timestamp(milliseconds: int) -> str:
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, millis = divmod(remainder, 1_000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def build_srt(project: dict) -> str:
    """Validate T1 and serialize timeline-relative subtitle cues to UTF-8 SRT."""
    if not isinstance(project, dict) or project.get("schema") != "kaveh-video-timeline":
        raise ValueError("Unsupported timeline project.")
    if project.get("schema_version") != 1:
        raise ValueError("Unsupported timeline schema version.")

    settings = project.get("project")
    if not isinstance(settings, dict):
        raise ValueError("Timeline project metadata is missing.")
    duration = _integer(settings.get("duration_frames"), "Timeline duration is invalid.")
    rate = settings.get("frame_rate")
    if duration <= 0 or not isinstance(rate, dict):
        raise ValueError("Timeline duration or frame rate is invalid.")
    numerator = _integer(rate.get("numerator"), "Timeline frame rate is invalid.")
    denominator = _integer(rate.get("denominator"), "Timeline frame rate is invalid.")
    if numerator <= 0 or denominator <= 0:
        raise ValueError("Timeline frame rate is invalid.")
    frame_rate = Fraction(numerator, denominator)

    tracks = project.get("tracks")
    if not isinstance(tracks, list):
        raise ValueError("Timeline tracks are invalid.")
    subtitle_tracks = [
        track for track in tracks
        if isinstance(track, dict) and track.get("id") == "T1"
    ]
    if len(subtitle_tracks) > 1:
        raise ValueError("Timeline contains duplicate T1 subtitle tracks.")
    if not subtitle_tracks:
        return ""
    cues = subtitle_tracks[0].get("clips")
    if not isinstance(cues, list):
        raise ValueError("T1 subtitle clips are invalid.")

    normalized = []
    seen_ids = set()
    for index, cue in enumerate(cues, 1):
        if not isinstance(cue, dict):
            raise ValueError(f"Subtitle cue {index} is invalid.")
        cue_id = cue.get("id")
        if not isinstance(cue_id, str) or not cue_id or cue_id in seen_ids:
            raise ValueError("Subtitle cue IDs must be unique non-empty strings.")
        seen_ids.add(cue_id)
        start = _integer(cue.get("timeline_in_frame"), f"Subtitle cue {index} start is invalid.")
        end = _integer(cue.get("timeline_out_frame"), f"Subtitle cue {index} end is invalid.")
        text = cue.get("text")
        if start < 0 or end <= start or end > duration:
            raise ValueError(f"Subtitle cue {index} is outside the timeline.")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"Subtitle cue {index} text is empty or invalid.")
        clean_text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
        start_ms = round(Fraction(start * 1000, 1) / frame_rate)
        end_ms = round(Fraction(end * 1000, 1) / frame_rate)
        if end_ms <= start_ms:
            raise ValueError(f"Subtitle cue {index} is shorter than SRT millisecond precision.")
        normalized.append((start_ms, end_ms, clean_text, cue_id))

    normalized.sort(key=lambda item: (item[0], item[1], item[3]))
    blocks = []
    for number, (start_ms, end_ms, text, _cue_id) in enumerate(normalized, 1):
        blocks.append(
            f"{number}\n{_timestamp(start_ms)} --> {_timestamp(end_ms)}\n{text}"
        )
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeline", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        project = json.loads(args.timeline.read_text(encoding="utf-8-sig"))
        content = build_srt(project)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.output.with_name(args.output.name + ".tmp")
        temporary.write_text(content, encoding="utf-8", newline="\n")
        temporary.replace(args.output)
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    print(f"Created {args.output.resolve()} ({content.count(' --> ')} subtitle cues)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
