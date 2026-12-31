#!/usr/bin/env python3
"""Compare shot cadence in source and reference scene-boundary reports."""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from pathlib import Path


def summarize(report: dict, label: str) -> dict:
    try:
        duration = float(report["duration_seconds"])
        scenes = report["scenes"]
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"{label} report is missing valid duration or scenes.") from exc
    if not math.isfinite(duration) or duration <= 0 or not isinstance(scenes, list) or not scenes:
        raise ValueError(f"{label} report must have finite positive duration and at least one scene.")

    lengths = []
    previous_end = 0.0
    for index, scene in enumerate(scenes, start=1):
        try:
            start = float(scene["start"])
            end = float(scene["end"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"{label} scene {index} has invalid timing.") from exc
        if not math.isfinite(start) or not math.isfinite(end) or start < 0 or end <= start or end > duration + 0.05:
            raise ValueError(f"{label} scene {index} has invalid finite timing.")
        if index == 1 and abs(start) > 0.05:
            raise ValueError(f"{label} scenes do not start at zero.")
        if abs(start - previous_end) > 0.05:
            raise ValueError(f"{label} scene timeline has a gap or overlap before scene {index}.")
        lengths.append(end - start)
        previous_end = end
    if abs(previous_end - duration) > 0.05:
        raise ValueError(f"{label} scenes do not cover the complete media duration.")

    sorted_lengths = sorted(lengths)
    median = statistics.median(lengths)
    return {
        "label": label,
        "source_file": report.get("source_file"),
        "duration_seconds": round(duration, 3),
        "scene_count": len(lengths),
        "cuts_per_minute": round(max(0, len(lengths) - 1) / duration * 60, 3),
        "average_shot_seconds": round(statistics.mean(lengths), 3),
        "median_shot_seconds": round(median, 3),
        "shortest_shot_seconds": round(min(lengths), 3),
        "longest_shot_seconds": round(max(lengths), 3),
        "shot_length_buckets": {
            "under_1s": sum(value < 1 for value in lengths),
            "1_to_2s": sum(1 <= value < 2 for value in lengths),
            "2_to_4s": sum(2 <= value < 4 for value in lengths),
            "4_to_8s": sum(4 <= value < 8 for value in lengths),
            "8s_or_more": sum(value >= 8 for value in lengths),
        },
    }


def compare_rhythm(source_report: dict, reference_report: dict) -> dict:
    source = summarize(source_report, "source")
    reference = summarize(reference_report, "reference")
    return {
        "schema_version": 1,
        "method": "Descriptive comparison of detected scene intervals; not an automatic edit decision.",
        "source": source,
        "reference": reference,
        "difference": {
            "cuts_per_minute": round(source["cuts_per_minute"] - reference["cuts_per_minute"], 3),
            "average_shot_seconds": round(source["average_shot_seconds"] - reference["average_shot_seconds"], 3),
            "median_shot_seconds": round(source["median_shot_seconds"] - reference["median_shot_seconds"], 3),
        },
        "limitations": [
            "FFmpeg scene thresholds may miss subtle edits or detect motion/lighting changes.",
            "Cadence statistics do not describe framing, subject motion, graphics, or semantic emphasis.",
            "Use this report as a review aid; do not automatically force source cuts to match these values.",
        ],
    }


def read_report(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read scene report {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"Scene report must be a JSON object: {path}")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-scenes", type=Path, required=True)
    parser.add_argument("--reference-scenes", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = compare_rhythm(read_report(args.source_scenes), read_report(args.reference_scenes))
        output = args.output.resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"Rhythm comparison: {output}")
    print(f"Source cuts/min: {report['source']['cuts_per_minute']}; "
          f"reference cuts/min: {report['reference']['cuts_per_minute']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
