#!/usr/bin/env python3
"""Compare shot cadence in source and reference scene-boundary reports."""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from pathlib import Path


def _finite_number(value, message: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(message)
    try:
        number = float(value)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError(message) from exc
    if not math.isfinite(number):
        raise ValueError(message)
    return number


def summarize(report: dict, label: str) -> dict:
    if not isinstance(report, dict):
        raise ValueError(f"{label} report must be an object.")
    duration_value = report.get("duration_seconds")
    scenes = report.get("scenes")
    duration = _finite_number(duration_value, f"{label} report must have finite positive duration.")
    if duration <= 0 or not isinstance(scenes, list) or not scenes:
        raise ValueError(f"{label} report must have finite positive duration and at least one scene.")

    lengths = []
    previous_end = 0.0
    for index, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            raise ValueError(f"{label} scene {index} must be an object.")
        start_value, end_value = scene.get("start"), scene.get("end")
        start = _finite_number(start_value, f"{label} scene {index} timing must be finite numeric values.")
        end = _finite_number(end_value, f"{label} scene {index} timing must be finite numeric values.")
        if start < 0 or end <= start or end > duration + 0.05:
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


def percentile(values: list[float], fraction: float) -> float:
    """Return a linearly interpolated percentile for a non-empty finite numeric list."""
    normalized_fraction = _finite_number(
        fraction, "Percentile fraction must be finite and between zero and one."
    )
    if not values or normalized_fraction < 0 or normalized_fraction > 1:
        raise ValueError("Percentile requires values and a fraction between zero and one.")
    ordered = sorted(
        _finite_number(value, "Percentile values must be finite numeric values.")
        for value in values
    )
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def build_pacing_guidance(source_report: dict, reference_report: dict) -> dict:
    source = summarize(source_report, "source")
    reference = summarize(reference_report, "reference")
    reference_lengths = [
        _finite_number(scene["end"], "Reference scene timing must be finite.") -
        _finite_number(scene["start"], "Reference scene timing must be finite.")
        for scene in reference_report["scenes"]
    ]
    lower = percentile(reference_lengths, 0.25)
    upper = percentile(reference_lengths, 0.75)
    median = percentile(reference_lengths, 0.50)
    guidance = []
    for index, scene in enumerate(source_report["scenes"], start=1):
        start = _finite_number(scene["start"], "Source scene timing must be finite.")
        end = _finite_number(scene["end"], "Source scene timing must be finite.")
        length = end - start
        if length > upper:
            category = "longer_than_reference_typical"
            action = "Review whether this long shot needs a deliberate hold, a cutaway, or a tighter edit."
        elif length < lower:
            category = "shorter_than_reference_typical"
            action = "Review whether this brief shot is intentional or makes the sequence feel rushed."
        else:
            category = "within_reference_middle_range"
            action = "Shot duration is within the reference interquartile range; review visual content and speech before deciding."
        guidance.append({
            "source_scene": index,
            "source_in": round(start, 3),
            "source_out": round(end, 3),
            "duration_seconds": round(length, 3),
            "reference_duration_category": category,
            "review_hint": action,
            "decision": "REVIEW",
            "requires_human_review": True,
        })
    return {
        "method": "Compare each source shot duration with the reference shot-duration interquartile range (linear percentile interpolation).",
        "reference_shot_duration_seconds": {
            "q1": round(lower, 3),
            "median": round(median, 3),
            "q3": round(upper, 3),
        },
        "source_scene_guidance": guidance,
        "automatic_cuts_applied": 0,
        "requires_human_review": True,
        "limitations": [
            "Duration similarity does not establish semantic, visual, or speech alignment.",
            "A long or short shot may be intentional; guidance is a review prompt, not an edit instruction.",
            "Scene detection can mistake motion or lighting changes for cuts and can miss subtle edits.",
        ],
    }


def compare_rhythm(source_report: dict, reference_report: dict) -> dict:
    source = summarize(source_report, "source")
    reference = summarize(reference_report, "reference")
    pacing_guidance = build_pacing_guidance(source_report, reference_report)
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
        "pacing_guidance": pacing_guidance,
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
