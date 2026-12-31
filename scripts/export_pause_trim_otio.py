#!/usr/bin/env python3
"""Export a separate, human-review-only OTIO proposal that omits flagged pause ranges."""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

from export_review_otio import probe_frame_rate, rational_time, seconds_to_frames


def _finite_number(value, error_message: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(error_message)
    try:
        number = float(value)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError(error_message) from exc
    if not math.isfinite(number):
        raise ValueError(error_message)
    return number


def collect_trim_ranges(plan: dict) -> list[dict]:
    if not isinstance(plan, dict):
        raise ValueError("Edit plan must be a JSON object.")
    duration = _finite_number(plan.get("source_duration", 0), "Edit plan source_duration must be finite and positive.")
    if duration <= 0:
        raise ValueError("Edit plan source_duration must be finite and positive.")
    segments = plan.get("segments")
    if not isinstance(segments, list) or not segments:
        raise ValueError("Edit plan must contain segments.")
    ranges = []
    expected_source_cursor = 0.0
    for index, segment in enumerate(segments, start=1):
        if not isinstance(segment, dict):
            raise ValueError(f"Segment {index} must be an object.")
        if segment.get("requires_human_review") is not True:
            raise ValueError(f"Segment {index} is not marked for human review.")
        try:
            source_in = _finite_number(segment["source_in"], f"Segment {index} has invalid source coverage.")
            source_out = _finite_number(segment["source_out"], f"Segment {index} has invalid source coverage.")
        except KeyError as exc:
            raise ValueError(f"Segment {index} has invalid source coverage.") from exc
        if (not math.isfinite(source_in) or not math.isfinite(source_out)
                or abs(source_in - expected_source_cursor) > 0.05
                or source_out <= source_in or source_out > duration + 0.05):
            raise ValueError(f"Segment {index} creates a gap, overlap, or invalid source range.")
        expected_source_cursor = source_out
        for field in ("pause_review_candidates", "speech_pause_candidates"):
            candidates = segment.get(field, [])
            if not isinstance(candidates, list):
                raise ValueError(f"Segment {index} {field} must be a list.")
            for candidate in candidates:
                if not isinstance(candidate, dict):
                    raise ValueError("Pause candidate must be an object.")
                if candidate.get("suggested_action") != "REVIEW_POSSIBLE_TRIM":
                    continue
                try:
                    start = _finite_number(candidate["start"], "Trim candidate has invalid timing.")
                    end = _finite_number(candidate["end"], "Trim candidate has invalid timing.")
                except KeyError as exc:
                    raise ValueError("Trim candidate has invalid timing.") from exc
                if (start < 0 or end <= start or end > duration + 0.001
                        or candidate.get("requires_human_review") is not True):
                    raise ValueError("Trim candidate timing or review flag is invalid.")
                ranges.append({
                    "start": max(0.0, start), "end": min(duration, end),
                    "reason": str(candidate.get("reason") or candidate.get("review_hint") or "Silence-backed pause candidate."),
                    "source": field,
                })
    if abs(expected_source_cursor - duration) > 0.05:
        raise ValueError("Edit plan segments do not cover the complete source duration.")
    ranges.sort(key=lambda item: (item["start"], item["end"]))
    merged = []
    for item in ranges:
        if merged and item["start"] < merged[-1]["end"] - 0.001:
            raise ValueError("Trim candidates overlap; refusing ambiguous proposal.")
        if merged and abs(item["start"] - merged[-1]["end"]) <= 0.001:
            merged[-1]["end"] = item["end"]
            merged[-1]["reason"] += " | " + item["reason"]
            merged[-1]["source"] += "+" + item["source"]
        else:
            merged.append(dict(item))
    return merged


def build_proposal_timeline(plan: dict, rate: Fraction, source_path: Path) -> dict:
    if not isinstance(rate, Fraction) or rate <= 0 or rate > 120:
        raise ValueError("A valid frame rate is required.")
    trims = collect_trim_ranges(plan)
    duration = _finite_number(plan["source_duration"], "Edit plan source_duration must be finite and positive.")
    total_frames = seconds_to_frames(duration, rate)
    if total_frames <= 0:
        raise ValueError("Source duration is shorter than one frame.")
    source_file = str(plan.get("source_file") or source_path.name)
    source_uri = source_path.resolve().as_uri()
    trim_frames = []
    for item in trims:
        start = seconds_to_frames(item["start"], rate)
        end = seconds_to_frames(item["end"], rate)
        if end > start:
            trim_frames.append({**item, "start_frame": start, "end_frame": end})
    clips, cursor = [], 0
    kept_ranges = []
    for trim in trim_frames:
        if trim["start_frame"] < cursor or trim["end_frame"] > total_frames:
            raise ValueError("Trim proposal is overlapping or outside the source timeline.")
        if trim["start_frame"] > cursor:
            kept_ranges.append((cursor, trim["start_frame"]))
        cursor = trim["end_frame"]
    if cursor < total_frames:
        kept_ranges.append((cursor, total_frames))
    if not kept_ranges:
        raise ValueError("Pause proposals would remove the entire source; refusing export.")

    for index, (start, end) in enumerate(kept_ranges, start=1):
        clips.append({
            "OTIO_SCHEMA": "Clip.2",
            "name": f"PROPOSAL {index:03d} - {Path(source_file).name}",
            "source_range": {
                "OTIO_SCHEMA": "TimeRange.1",
                "start_time": rational_time(start, rate),
                "duration": rational_time(end - start, rate),
            },
            "media_reference": {
                "OTIO_SCHEMA": "ExternalReference.1",
                "name": Path(source_file).name,
                "target_url": source_uri,
                "available_range": {
                    "OTIO_SCHEMA": "TimeRange.1",
                    "start_time": rational_time(0, rate),
                    "duration": rational_time(total_frames, rate),
                },
                "metadata": {},
            },
            "metadata": {"review": {
                "decision": "PROPOSED_KEEP",
                "requires_human_review": True,
                "proposal_only": True,
                "source_range_frames": [start, end],
            }},
        })
    removed = [{
        "source_start_frame": item["start_frame"],
        "source_end_frame": item["end_frame"],
        "duration_frames": item["end_frame"] - item["start_frame"],
        "reason": item["reason"], "candidate_source": item["source"],
        "requires_human_review": True,
        "decision": "PROPOSED_REMOVE_ONLY_AFTER_APPROVAL",
    } for item in trim_frames]
    return {
        "OTIO_SCHEMA": "Timeline.1",
        "name": f"{Path(source_file).stem} - Pause Trim Proposal (REVIEW)",
        "tracks": {"OTIO_SCHEMA": "Stack.1", "name": "Tracks", "children": [{
            "OTIO_SCHEMA": "Track.1", "name": "Proposed Assembly - Review Required",
            "kind": "Video", "children": clips,
            "metadata": {"review": {"proposal_only": True, "all_clips_require_human_review": True}},
        }], "metadata": {}},
        "global_start_time": rational_time(0, rate),
        "metadata": {"proposal": {
            "source_file": source_file,
            "frame_rate_numerator": rate.numerator,
            "frame_rate_denominator": rate.denominator,
            "source_duration_frames": total_frames,
            "proposed_removed_ranges": removed,
            "proposed_removed_frame_count": sum(x["duration_frames"] for x in removed),
            "preserves_source_file": True,
            "automatic_cuts_applied": False,
            "approval_required_before_use": True,
            "note": "Separate review proposal only. Original edit plan and source media are unchanged.",
        }},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not shutil.which("ffprobe"):
        print("ffprobe must be available on PATH.", file=sys.stderr)
        return 2
    if not args.input.is_file():
        print(f"Source video not found: {args.input}", file=sys.stderr)
        return 2
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
        timeline = build_proposal_timeline(plan, probe_frame_rate(args.input), args.input)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"Pause-trim review proposal: {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
