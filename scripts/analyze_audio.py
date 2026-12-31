#!/usr/bin/env python3
"""Analyze source audio levels and silence intervals with FFmpeg."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

SILENCE_START = re.compile(r"silence_start:\s*([0-9]+(?:\.[0-9]+)?)")
SILENCE_END = re.compile(r"silence_end:\s*([0-9]+(?:\.[0-9]+)?)")
MEAN_VOLUME = re.compile(r"mean_volume:\s*(-?(?:[0-9]+(?:\.[0-9]*)?|inf))\s*dB", re.I)
MAX_VOLUME = re.compile(r"max_volume:\s*(-?(?:[0-9]+(?:\.[0-9]*)?|inf))\s*dB", re.I)


def parse_audio_log(log: str, duration: float) -> dict:
    if duration <= 0:
        raise ValueError("Audio analysis duration must be positive.")
    starts = [float(m.group(1)) for m in SILENCE_START.finditer(log)]
    ends = [float(m.group(1)) for m in SILENCE_END.finditer(log)]
    intervals = []
    open_start = None
    end_index = 0
    for start in starts:
        if not 0 <= start < duration:
            continue
        while end_index < len(ends) and ends[end_index] < start:
            end_index += 1
        if end_index < len(ends):
            end = min(duration, max(start, ends[end_index]))
            end_index += 1
        else:
            end = duration
        if open_start is None:
            intervals.append({"start": round(start, 3), "end": round(end, 3),
                              "duration": round(end - start, 3)})
    active = []
    cursor = 0.0
    for silence in intervals:
        if silence["start"] > cursor:
            active.append({"start": round(cursor, 3), "end": silence["start"],
                           "duration": round(silence["start"] - cursor, 3)})
        cursor = max(cursor, silence["end"])
    if cursor < duration:
        active.append({"start": round(cursor, 3), "end": round(duration, 3),
                       "duration": round(duration - cursor, 3)})

    mean_match = MEAN_VOLUME.search(log)
    max_match = MAX_VOLUME.search(log)
    return {
        "duration_seconds": round(duration, 3),
        "silence_intervals": intervals,
        "non_silent_intervals": active,
        "mean_volume_db": mean_match.group(1) if mean_match else None,
        "max_volume_db": max_match.group(1) if max_match else None,
    }


def probe_duration(source: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(source)],
        capture_output=True, text=True, encoding="utf-8",
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "ffprobe failed")
    try:
        value = float(result.stdout.strip())
    except ValueError as exc:
        raise RuntimeError("ffprobe returned an invalid duration.") from exc
    if value <= 0:
        raise RuntimeError("Source duration must be positive.")
    return value


def analyze_audio(source: Path, duration: float, noise_db: float, min_silence: float) -> dict:
    command = [
        "ffmpeg", "-hide_banner", "-nostats", "-i", str(source), "-vn",
        "-af", f"silencedetect=noise={noise_db}dB:d={min_silence},volumedetect",
        "-f", "null", "-",
    ]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    log = result.stderr
    if result.returncode:
        if "does not contain any stream" in log or "matches no streams" in log:
            return {"duration_seconds": round(duration, 3), "has_audio": False,
                    "silence_intervals": [], "non_silent_intervals": [],
                    "mean_volume_db": None, "max_volume_db": None}
        raise RuntimeError(log.strip()[-3000:] or "FFmpeg audio analysis failed.")
    report = parse_audio_log(log, duration)
    report["has_audio"] = True
    report["noise_threshold_db"] = noise_db
    report["minimum_silence_seconds"] = min_silence
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--noise-db", type=float, default=-35.0)
    parser.add_argument("--min-silence", type=float, default=0.35)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.noise_db > 0 or args.min_silence <= 0:
        print("noise-db must be <= 0 and min-silence must be positive.", file=sys.stderr)
        return 2
    missing = [tool for tool in ("ffmpeg", "ffprobe") if not shutil.which(tool)]
    if missing:
        print("Missing required command(s): " + ", ".join(missing), file=sys.stderr)
        return 2
    source = args.input.resolve()
    if not source.is_file():
        print(f"Source video not found: {source}", file=sys.stderr)
        return 2
    try:
        report = analyze_audio(source, probe_duration(source), args.noise_db, args.min_silence)
    except (RuntimeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    report["source_file"] = source.name
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Audio analysis: {output}")
    print(f"Silence intervals: {len(report['silence_intervals'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
