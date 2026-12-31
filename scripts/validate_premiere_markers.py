#!/usr/bin/env python3
"""Validate Premiere marker JSON/TSV sidecars before delivery or import."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path


ALLOWED_KINDS = {"scene", "silence", "speech_pause"}

def _finite_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except (OverflowError, ValueError):
        return None
    return number if math.isfinite(number) else None


def validate_marker_sidecars(report_path: Path, tsv_path: Path,
                             expected_duration: float | None = None) -> dict:
    try:
        report = json.loads(report_path.read_text(encoding="utf-8-sig"))
        raw_tsv = tsv_path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read Premiere marker sidecars: {exc}") from exc
    if (not isinstance(report, dict)
            or isinstance(report.get("schema_version"), bool)
            or report.get("schema_version") != 1):
        raise ValueError("Premiere marker report has an unsupported schema.")
    duration = _finite_number(report.get("source_duration"))
    if duration is None or duration <= 0:
        raise ValueError("Marker source duration must be finite and positive.")
    if expected_duration is not None:
        expected_duration = _finite_number(expected_duration)
        if expected_duration is None or expected_duration <= 0:
            raise ValueError("Expected source duration must be finite and positive.")
        if abs(duration - expected_duration) > 0.05:
            raise ValueError("Marker duration does not match the source media duration.")
    automatic_edits = report.get("automatic_edits_applied")
    if (isinstance(automatic_edits, bool)
            or not isinstance(automatic_edits, int) or automatic_edits != 0):
        raise ValueError("Premiere markers must remain review-only; automatic edits are forbidden.")
    markers = report.get("markers")
    count = report.get("marker_count")
    if (not isinstance(markers, list) or isinstance(count, bool)
            or not isinstance(count, int) or count != len(markers) or count > 500):
        raise ValueError("Marker report count is invalid or exceeds the 500-marker safety limit.")

    previous_key = None
    normalized_rows = []
    for index, marker in enumerate(markers, 1):
        if not isinstance(marker, dict):
            raise ValueError(f"Marker {index} must be an object.")
        time_value = _finite_number(marker.get("time"))
        marker_duration = _finite_number(marker.get("duration"))
        if (time_value is None or marker_duration is None
                or time_value < 0 or marker_duration < 0
                or time_value + marker_duration > duration + 0.001):
            raise ValueError(f"Marker {index} has invalid timing or exceeds source duration.")
        kind = marker.get("kind")
        name, comments = marker.get("name"), marker.get("comments")
        if (not isinstance(kind, str) or kind not in ALLOWED_KINDS
                or not isinstance(name, str) or not name.strip()
                or not isinstance(comments, str) or not comments.strip()):
            raise ValueError(f"Marker {index} has invalid kind, name, or comments.")
        if any(ord(char) < 32 for char in name + comments):
            raise ValueError(f"Marker {index} contains unsafe TSV control characters.")
        key = (float(time_value), kind, name)
        if previous_key is not None and key < previous_key:
            raise ValueError("Marker report is not sorted by time, kind, and name.")
        previous_key = key
        normalized_rows.append((f"{time_value:.3f}", f"{marker_duration:.3f}", name, comments))

    tsv_lines = raw_tsv.splitlines()
    if len(tsv_lines) != count:
        raise ValueError("Marker TSV row count does not match the JSON report.")
    for index, (line, expected) in enumerate(zip(tsv_lines, normalized_rows), 1):
        fields = line.split("\t")
        if len(fields) != 4:
            raise ValueError(f"Marker TSV row {index} must contain exactly four fields.")
        try:
            tsv_time, tsv_duration = float(fields[0]), float(fields[1])
        except ValueError as exc:
            raise ValueError(f"Marker TSV row {index} has invalid numeric timing.") from exc
        if (not math.isfinite(tsv_time) or not math.isfinite(tsv_duration)
                or tsv_time < 0 or tsv_duration < 0
                or tsv_time + tsv_duration > duration + 0.001):
            raise ValueError(f"Marker TSV row {index} has invalid timing.")
        if fields != list(expected):
            raise ValueError(f"Marker TSV row {index} does not match its JSON record.")

    return {"valid": True, "marker_count": count, "source_duration": duration,
            "automatic_edits_applied": 0}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, required=True, dest="report")
    parser.add_argument("--tsv", type=Path, required=True)
    parser.add_argument("--duration", type=float, required=True)
    args = parser.parse_args()
    try:
        result = validate_marker_sidecars(args.report, args.tsv, args.duration)
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"Premiere marker validation passed: {result['marker_count']} markers")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
