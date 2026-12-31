#!/usr/bin/env python3
"""Detect visual scene changes and create a local scene-boundary report."""

from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".mxf", ".avi", ".mkv", ".webm", ".mpg", ".mpeg"}
PTS_PATTERN = re.compile(r"pts_time:([0-9]+(?:\.[0-9]+)?)")


def _finite_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except (OverflowError, ValueError):
        return None
    return number if math.isfinite(number) else None


def find_source(folder: Path) -> Path:
    files = sorted(
        p for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS
    ) if folder.exists() else []
    if not files:
        raise FileNotFoundError(f"No source video found in {folder}")
    return files[0]


def parse_scene_timestamps(log: str, duration: float, min_gap: float = 0.8) -> list[float]:
    duration = _finite_number(duration)
    min_gap = _finite_number(min_gap)
    if duration is None or duration <= 0:
        raise ValueError("Media duration must be finite and positive.")
    if min_gap is None or min_gap < 0:
        raise ValueError("Minimum boundary gap must be finite and non-negative.")
    candidates_set: set[float] = set()
    for match in PTS_PATTERN.finditer(log):
        try:
            timestamp = float(match.group(1))
        except (OverflowError, ValueError):
            continue
        if math.isfinite(timestamp) and 0 < timestamp < duration:
            candidates_set.add(timestamp)
    candidates = sorted(candidates_set)
    selected: list[float] = []
    for timestamp in candidates:
        if not selected or timestamp - selected[-1] >= min_gap:
            selected.append(timestamp)
    return selected


def build_scenes(duration: float, boundaries: list[float]) -> list[dict]:
    duration = _finite_number(duration)
    if duration is None or duration <= 0:
        raise ValueError("Media duration must be finite and positive.")
    normalized = [_finite_number(value) for value in boundaries]
    if any(value is None or value <= 0 or value >= duration for value in normalized):
        raise ValueError("Scene boundaries must be finite and strictly inside the media duration.")
    points = [0.0, *sorted(set(normalized)), duration]
    return [
        {
            "scene": index,
            "start": round(start, 3),
            "end": round(end, 3),
            "duration": round(end - start, 3),
        }
        for index, (start, end) in enumerate(zip(points, points[1:]), start=1)
        if end > start
    ]


def probe_duration(source: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(source)],
        capture_output=True, text=True, encoding="utf-8",
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "ffprobe failed")
    try:
        duration = float(result.stdout.strip())
    except ValueError as exc:
        raise RuntimeError("ffprobe returned an invalid duration") from exc
    if not math.isfinite(duration) or duration <= 0:
        raise RuntimeError("Source duration must be finite and positive")
    return duration


def detect_scenes(source: Path, threshold: float, min_gap: float) -> dict:
    duration = probe_duration(source)
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "info", "-i", str(source),
        "-an", "-vf", f"select='gt(scene,{threshold})',showinfo",
        "-f", "null", "-",
    ]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(result.stderr.strip()[-3000:] or "FFmpeg scene detection failed")
    boundaries = parse_scene_timestamps(result.stderr, duration, min_gap)
    scenes = build_scenes(duration, boundaries)
    return {
        "source_file": source.name,
        "duration_seconds": round(duration, 3),
        "method": "FFmpeg select scene score with showinfo timestamps",
        "threshold": threshold,
        "minimum_boundary_gap_seconds": min_gap,
        "cut_count": len(boundaries),
        "boundaries_seconds": [round(value, 3) for value in boundaries],
        "scenes": scenes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--threshold", type=float, default=0.35)
    parser.add_argument("--min-gap", type=float, default=0.8)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    if (not math.isfinite(args.threshold) or not 0 < args.threshold <= 1
            or not math.isfinite(args.min_gap) or args.min_gap < 0):
        print("Threshold must be finite and in (0, 1]; min-gap must be finite and non-negative.", file=sys.stderr)
        return 2
    missing = [tool for tool in ("ffmpeg", "ffprobe") if not shutil.which(tool)]
    if missing:
        print("Missing required command(s): " + ", ".join(missing), file=sys.stderr)
        return 2

    workspace = Path(__file__).resolve().parents[1]
    try:
        source = args.input.resolve() if args.input else find_source(workspace / "خام")
        if not source.is_file() or source.suffix.lower() not in VIDEO_EXTENSIONS:
            raise FileNotFoundError(f"Invalid source video: {source}")
        report = detect_scenes(source, args.threshold, args.min_gap)
    except (FileNotFoundError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2

    output = args.output or workspace / "Out" / "Analysis" / "scenes" / f"{source.stem}_scenes.json"
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Detected {report['cut_count']} scene change(s) across {len(report['scenes'])} scene(s).")
    print(f"Scene report: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
