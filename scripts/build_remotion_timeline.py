#!/usr/bin/env python3
"""Export a source-preserving scene timeline as Remotion input props."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path


def finite_number(value, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number.")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{label} must be finite.")
    return number


def build_props(plan: dict, source: Path, fps: int = 50,
                width: int = 1920, height: int = 1080) -> dict:
    if not isinstance(plan, dict):
        raise ValueError("Edit plan must be a JSON object.")
    if not source.is_file():
        raise ValueError(f"Source video does not exist: {source}")
    if isinstance(fps, bool) or not isinstance(fps, int) or not 1 <= fps <= 120:
        raise ValueError("FPS must be an integer between 1 and 120.")
    for label, value in (("width", width), ("height", height)):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0 or value % 2:
            raise ValueError(f"{label} must be a positive even integer.")

    duration = finite_number(plan.get("source_duration"), "Source duration")
    segments = plan.get("segments")
    if duration <= 0 or not isinstance(segments, list) or not segments:
        raise ValueError("Edit plan must contain a positive duration and non-empty segments.")

    clips = []
    sequence_cursor = 0.0
    source_cursor = 0.0
    for index, segment in enumerate(segments, start=1):
        if not isinstance(segment, dict):
            raise ValueError(f"Segment {index} must be an object.")
        source_in = finite_number(segment.get("source_in"), f"Segment {index} source_in")
        source_out = finite_number(segment.get("source_out"), f"Segment {index} source_out")
        sequence_in = finite_number(segment.get("sequence_in"), f"Segment {index} sequence_in")
        sequence_out = finite_number(segment.get("sequence_out"), f"Segment {index} sequence_out")
        if source_in < 0 or source_out <= source_in or source_out > duration + 0.05:
            raise ValueError(f"Segment {index} has source timing outside the source duration.")
        if abs(source_in - source_cursor) > 0.05:
            raise ValueError(f"Segment {index} breaks source coverage; refusing to omit footage.")
        if abs(sequence_in - sequence_cursor) > 0.05:
            raise ValueError(f"Segment {index} has a gap or overlap in the output sequence.")
        source_length = source_out - source_in
        sequence_length = sequence_out - sequence_in
        if abs(source_length - sequence_length) > 0.05:
            raise ValueError(f"Segment {index} changes playback duration; only source-preserving timelines are accepted.")
        start_frame = round(source_in * fps)
        end_frame = round(source_out * fps)
        sequence_frame = round(sequence_in * fps)
        frame_length = end_frame - start_frame
        if frame_length < 1:
            raise ValueError(f"Segment {index} is shorter than one output frame.")
        transcript = segment.get("transcript_text", "")
        if not isinstance(transcript, str):
            raise ValueError(f"Segment {index} transcript_text must be a string.")
        clips.append({
            "id": index,
            "sequenceInFrame": sequence_frame,
            "durationInFrames": frame_length,
            "sourceInFrame": start_frame,
            "sourceOutFrame": end_frame,
            "sourceInSeconds": round(source_in, 3),
            "sourceOutSeconds": round(source_out, 3),
            "transcriptText": transcript,
        })
        source_cursor = source_out
        sequence_cursor = sequence_out

    if abs(source_cursor - duration) > 0.05:
        raise ValueError("Timeline does not preserve the complete source duration.")
    duration_frames = round(sequence_cursor * fps)
    if duration_frames < 1:
        raise ValueError("Timeline duration is shorter than one output frame.")

    return {
        "schemaVersion": 1,
        "sourcePath": str(source.resolve()),
        "fps": fps,
        "width": width,
        "height": height,
        "durationInFrames": duration_frames,
        "sourceDurationSeconds": round(duration, 3),
        "preservesAllSourceFootage": True,
        "automaticCutsApplied": 0,
        "clips": clips,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--fps", type=int, default=50)
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    args = parser.parse_args()
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
        props = build_props(plan, args.input.resolve(), args.fps, args.width, args.height)
        output = args.output.resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(props, ensure_ascii=False, indent=2), encoding="utf-8")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(str(exc))
        return 2
    print(f"Remotion timeline props: {output}")
    print(f"Scenes: {len(props['clips'])}; duration: {props['sourceDurationSeconds']:.2f}s; source footage preserved.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
