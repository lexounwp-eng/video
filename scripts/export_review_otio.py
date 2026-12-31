#!/usr/bin/env python3
"""Export a full-preservation OpenTimelineIO JSON timeline for human review."""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from fractions import Fraction
from pathlib import Path
from urllib.parse import quote


def parse_rate(value: str) -> Fraction:
    try:
        rate = Fraction(value)
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError(f"Invalid frame rate: {value}") from exc
    if rate <= 0 or rate > 120:
        raise ValueError(f"Unsupported frame rate: {value}")
    return rate


def probe_frame_rate(source: Path) -> Fraction:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=avg_frame_rate,r_frame_rate",
         "-of", "json", str(source)],
        capture_output=True, text=True, encoding="utf-8",
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "ffprobe frame-rate query failed.")
    try:
        streams = json.loads(result.stdout).get("streams", [])
        if not streams:
            raise ValueError("No video stream found.")
        stream = streams[0]
        value = stream.get("avg_frame_rate") or stream.get("r_frame_rate")
        if not value or value == "0/0":
            value = stream.get("r_frame_rate")
        return parse_rate(value)
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("Could not read source frame rate.") from exc


def seconds_to_frames(seconds: float, rate: Fraction) -> int:
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("Timeline times must be finite and non-negative.")
    return int(round(seconds * float(rate)))


def rational_time(frames: int, rate: Fraction) -> dict:
    return {"OTIO_SCHEMA": "RationalTime.1", "value": frames, "rate": float(rate)}


def build_timeline(plan: dict, rate: Fraction, source_path: Path) -> dict:
    if not isinstance(plan, dict):
        raise ValueError("Edit plan must be a JSON object.")
    segments = plan.get("segments")
    if not isinstance(segments, list) or not segments:
        raise ValueError("Edit plan must contain a non-empty segments list.")
    source_file = str(plan.get("source_file") or source_path.name)
    source_uri = source_path.resolve().as_uri()
    source_duration = plan.get("source_duration")
    expected_frames = seconds_to_frames(float(source_duration), rate) if source_duration is not None else None

    clips = []
    cursor = 0
    previous_source_out = None
    for index, segment in enumerate(segments, start=1):
        if not isinstance(segment, dict):
            raise ValueError(f"Segment {index} must be an object.")
        if segment.get("decision") != "REVIEW" or segment.get("requires_human_review") is not True:
            raise ValueError(f"Segment {index} is not marked for mandatory human review.")
        try:
            source_in = float(segment["source_in"])
            source_out = float(segment["source_out"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Segment {index} has invalid source timing.") from exc
        if not math.isfinite(source_in) or not math.isfinite(source_out) or source_in < 0 or source_out <= source_in:
            raise ValueError(f"Segment {index} has invalid source timing.")
        if previous_source_out is None and source_in > 0.05:
            raise ValueError("Edit plan does not begin at the start of the source.")
        if previous_source_out is not None and abs(source_in - previous_source_out) > 0.05:
            raise ValueError("Edit plan contains a source gap or overlap.")
        start_frame = seconds_to_frames(source_in, rate)
        end_frame = seconds_to_frames(source_out, rate)
        duration_frames = end_frame - start_frame
        if duration_frames <= 0:
            raise ValueError(f"Segment {index} is shorter than one frame.")
        clip = {
            "OTIO_SCHEMA": "Clip.2",
            "name": f"REVIEW {index:03d} - {Path(source_file).name}",
            "source_range": {
                "OTIO_SCHEMA": "TimeRange.1",
                "start_time": rational_time(start_frame, rate),
                "duration": rational_time(duration_frames, rate),
            },
            "media_reference": {
                "OTIO_SCHEMA": "ExternalReference.1",
                "name": Path(source_file).name,
                "target_url": source_uri,
                "available_range": {
                    "OTIO_SCHEMA": "TimeRange.1",
                    "start_time": rational_time(0, rate),
                    "duration": rational_time(expected_frames, rate) if expected_frames is not None
                                else rational_time(end_frame, rate),
                },
                "metadata": {},
            },
            "metadata": {
                "review": {
                    "decision": "REVIEW",
                    "requires_human_review": True,
                    "source_segment": index,
                    "reason": str(segment.get("reason") or "Human review required."),
                    "transcript_text": str(segment.get("transcript_text") or ""),
                }
            },
        }
        clips.append(clip)
        cursor += duration_frames
        previous_source_out = source_out

    if expected_frames is not None and abs(cursor - expected_frames) > max(1, round(float(rate) * 0.05)):
        raise ValueError("Timeline duration does not match the complete source duration.")

    track = {
        "OTIO_SCHEMA": "Track.1",
        "name": "Video - Review Required",
        "kind": "Video",
        "children": clips,
        "metadata": {"review": {"all_clips_require_human_review": True}},
    }
    return {
        "OTIO_SCHEMA": "Timeline.1",
        "name": f"{Path(source_file).stem} - Review",
        "tracks": {
            "OTIO_SCHEMA": "Stack.1",
            "name": "Tracks",
            "children": [track],
            "metadata": {},
        },
        "global_start_time": rational_time(0, rate),
        "metadata": {
            "project": {
                "source_file": source_file,
                "frame_rate_numerator": rate.numerator,
                "frame_rate_denominator": rate.denominator,
                "preserves_full_source": True,
                "human_review_required": True,
            }
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not shutil_which_ffprobe():
        print("ffprobe must be available on PATH.", file=sys.stderr)
        return 2
    if not args.input.is_file():
        print(f"Source video not found: {args.input}", file=sys.stderr)
        return 2
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
        rate = probe_frame_rate(args.input)
        timeline = build_timeline(plan, rate, args.input)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"OpenTimelineIO review timeline: {args.output.resolve()} ({rate.numerator}/{rate.denominator} fps)")
    return 0


def shutil_which_ffprobe() -> bool:
    import shutil
    return shutil.which("ffprobe") is not None


if __name__ == "__main__":
    raise SystemExit(main())
