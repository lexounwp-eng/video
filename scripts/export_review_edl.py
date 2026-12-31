#!/usr/bin/env python3
"""Export a conservative CMX 3600 EDL from a human-review edit plan."""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path


def parse_rate(value: str) -> float:
    try:
        if "/" in value:
            numerator, denominator = value.split("/", 1)
            rate = float(numerator) / float(denominator)
        else:
            rate = float(value)
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError(f"Invalid frame rate: {value}") from exc
    if not math.isfinite(rate) or rate <= 0 or rate > 120:
        raise ValueError(f"Unsupported frame rate: {value}")
    return rate


def probe_frame_rate(source: Path) -> float:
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


def timecode_parameters(fps: float) -> tuple[int, int]:
    if abs(fps - 24000 / 1001) < 0.001:
        return 24, 0
    if abs(fps - 30000 / 1001) < 0.001:
        return 30, 2
    if abs(fps - 60000 / 1001) < 0.001:
        return 60, 4
    nominal = round(fps)
    if abs(fps - nominal) > 0.001:
        raise ValueError("Unsupported fractional frame rate; use 23.976, 29.97, 59.94, or an integer rate.")
    return nominal, 0


def frames_to_timecode(frame_number: int, fps: float) -> str:
    nominal, drop_frames = timecode_parameters(fps)
    if frame_number < 0:
        raise ValueError("Frame number must be non-negative.")
    numbered_frame = frame_number
    if drop_frames:
        frames_per_10_minutes = nominal * 60 * 10 - drop_frames * 9
        frames_per_minute = nominal * 60 - drop_frames
        ten_minute_blocks, remainder = divmod(frame_number, frames_per_10_minutes)
        dropped = drop_frames * 9 * ten_minute_blocks
        if remainder >= drop_frames:
            dropped += drop_frames * ((remainder - drop_frames) // frames_per_minute)
        numbered_frame += dropped
    total_seconds, frames = divmod(numbered_frame, nominal)
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}:{frames:02d}"


def seconds_to_frames(seconds: float, fps: float) -> int:
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("Timeline times must be finite and non-negative.")
    return int(round(seconds * fps))


def build_edl(plan: dict, fps: float, reel: str = "AX") -> str:
    if not math.isfinite(fps) or fps <= 0 or fps > 120:
        raise ValueError("EDL frame rate must be between 1 and 120 fps.")
    nominal, drop_frames = timecode_parameters(fps)
    segments = plan.get("segments")
    if not isinstance(segments, list) or not segments:
        raise ValueError("Edit plan must contain a non-empty segments list.")
    source_file = str(plan.get("source_file") or "SOURCE")
    reel_name = "".join(ch for ch in reel.upper() if ch.isalnum() or ch == "_")[:8] or "AX"
    lines = [
        f"TITLE: {Path(source_file).stem[:60]} REVIEW EDIT",
        "FCM: DROP FRAME" if drop_frames else "FCM: NON-DROP FRAME",
        "",
    ]
    expected_duration = plan.get("source_duration")
    if expected_duration is None:
        raise ValueError("Edit plan must include source_duration for full-source EDL validation.")
    try:
        expected_duration = float(expected_duration)
    except (TypeError, ValueError) as exc:
        raise ValueError("Edit plan source_duration is invalid.") from exc
    if not math.isfinite(expected_duration) or expected_duration <= 0:
        raise ValueError("Edit plan source_duration must be finite and positive.")
    expected_frames = seconds_to_frames(expected_duration, fps)
    if expected_frames <= 0:
        raise ValueError("Source duration is shorter than one frame.")

    record_cursor = 0
    previous_source_end = 0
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
        if (not math.isfinite(source_in) or not math.isfinite(source_out)
                or source_in < 0 or source_out <= source_in):
            raise ValueError(f"Segment {index} has invalid source timing.")
        source_start = seconds_to_frames(source_in, fps)
        source_end = seconds_to_frames(source_out, fps)
        if source_start != previous_source_end:
            if index == 1:
                raise ValueError("Edit plan does not begin at source frame zero.")
            raise ValueError("Edit plan contains a source gap or overlap at frame precision.")
        if source_end <= source_start:
            raise ValueError(f"Segment {index} is shorter than one frame.")
        if source_end > expected_frames:
            raise ValueError(f"Segment {index} exceeds the source duration.")
        record_start = record_cursor
        record_end = record_start + (source_end - source_start)
        lines.append(
            f"{index:03d}  {reel_name:<8} V     C        "
            f"{frames_to_timecode(source_start, fps)} "
            f"{frames_to_timecode(source_end, fps)} "
            f"{frames_to_timecode(record_start, fps)} "
            f"{frames_to_timecode(record_end, fps)}"
        )
        lines.append(f"* FROM CLIP NAME: {Path(source_file).name}")
        lines.append(f"* REVIEW REQUIRED: YES | SOURCE SEGMENT: {index}")
        lines.append("")
        record_cursor = record_end
        previous_source_end = source_end

    if previous_source_end != expected_frames or record_cursor != expected_frames:
        raise ValueError("EDL does not cover the complete source duration at frame precision.")
    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reel", default="AX")
    args = parser.parse_args()
    if not shutil.which("ffprobe"):
        print("ffprobe must be available on PATH.", file=sys.stderr)
        return 2
    if not args.input.is_file():
        print(f"Source video not found: {args.input}", file=sys.stderr)
        return 2
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
        if not isinstance(plan, dict):
            raise ValueError("Edit plan must be a JSON object.")
        fps = probe_frame_rate(args.input)
        edl = build_edl(plan, fps, args.reel)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(edl, encoding="utf-8")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"CMX 3600 review EDL: {args.output.resolve()} ({fps:g} fps)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
