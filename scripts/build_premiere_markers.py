#!/usr/bin/env python3
"""Build Premiere sequence-marker sidecar data from a review-only edit plan."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path


def _safe_text(value: object, limit: int) -> str:
    text = " ".join(str(value or "").replace("\t", " ").replace("\r", " ").replace("\n", " ").split())
    return text[:limit]


def build_markers(plan: dict, *, max_markers: int = 500) -> dict:
    if not isinstance(plan, dict):
        raise ValueError("Edit plan must be a JSON object.")
    duration = plan.get("source_duration")
    if isinstance(duration, bool) or not isinstance(duration, (int, float)):
        raise ValueError("Edit plan source_duration must be numeric.")
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Edit plan source_duration must be finite and positive.")
    segments = plan.get("segments")
    if not isinstance(segments, list) or not segments:
        raise ValueError("Edit plan must contain segments.")
    if (isinstance(max_markers, bool) or not isinstance(max_markers, int)
            or max_markers < 1 or max_markers > 500):
        raise ValueError("max_markers must be an integer between 1 and 500.")

    markers = []
    previous_out = 0.0
    for index, segment in enumerate(segments, start=1):
        if not isinstance(segment, dict):
            raise ValueError(f"Edit segment {index} must be an object.")
        start, end = segment.get("source_in"), segment.get("source_out")
        if (isinstance(start, bool) or isinstance(end, bool)
                or not isinstance(start, (int, float)) or not isinstance(end, (int, float))
                or not math.isfinite(start) or not math.isfinite(end)
                or start < 0 or end <= start or end > duration + 0.05
                or abs(start - previous_out) > 0.05):
            raise ValueError(f"Edit segment {index} has invalid or discontinuous source timing.")
        if segment.get("decision") != "REVIEW" or segment.get("requires_human_review") is not True:
            raise ValueError(f"Edit segment {index} is not marked for mandatory human review.")

        transcript = _safe_text(segment.get("transcript_text"), 180)
        label = f"Scene {index}"
        if transcript:
            label += ": " + transcript[:70]
        markers.append({
            "time": round(float(start), 3),
            "duration": 0.0,
            "name": _safe_text(label, 90),
            "comments": _safe_text(
                f"Scene boundary. Source {start:.3f}-{end:.3f}s. Review framing, continuity and edit decision manually.",
                400,
            ),
            "kind": "scene",
        })

        for key, kind in (("pause_review_candidates", "silence"),
                          ("speech_pause_candidates", "speech_pause")):
            candidates = segment.get(key, [])
            if not isinstance(candidates, list):
                raise ValueError(f"Edit segment {index} {key} must be a list.")
            for candidate_index, candidate in enumerate(candidates, start=1):
                if not isinstance(candidate, dict):
                    raise ValueError(f"Edit segment {index} {key} item {candidate_index} must be an object.")
                if candidate.get("suggested_action") != "REVIEW_POSSIBLE_TRIM":
                    continue
                if candidate.get("requires_human_review") is not True:
                    raise ValueError("Every trim-candidate marker must require human review.")
                mark_start, mark_end = candidate.get("start"), candidate.get("end")
                if (isinstance(mark_start, bool) or isinstance(mark_end, bool)
                        or not isinstance(mark_start, (int, float))
                        or not isinstance(mark_end, (int, float))
                        or not math.isfinite(mark_start) or not math.isfinite(mark_end)
                        or mark_start < start - 0.05 or mark_end <= mark_start
                        or mark_end > end + 0.05):
                    raise ValueError("Trim-candidate marker timing is outside its scene.")
                title = "Silence trim review" if kind == "silence" else "Speech pause trim review"
                detail = _safe_text(candidate.get("review_hint") or candidate.get("reason"), 240)
                markers.append({
                    "time": round(float(mark_start), 3),
                    "duration": round(float(mark_end - mark_start), 3),
                    "name": title,
                    "comments": _safe_text(
                        f"Possible trim only; NOT approved. {detail} Review audio and visual continuity before any edit.",
                        400,
                    ),
                    "kind": kind,
                })
                if len(markers) > max_markers:
                    raise ValueError(f"Marker count exceeds the safety limit of {max_markers}.")
        previous_out = float(end)

    if abs(previous_out - duration) > 0.05:
        raise ValueError("Edit plan segments do not cover the complete source duration.")
    if len(markers) > max_markers:
        raise ValueError(f"Marker count exceeds the safety limit of {max_markers}.")
    markers.sort(key=lambda item: (item["time"], item["kind"], item["name"]))
    return {
        "schema_version": 1,
        "source_duration": round(float(duration), 3),
        "marker_count": len(markers),
        "automatic_edits_applied": 0,
        "markers": markers,
    }


def write_tsv(data: dict, path: Path) -> None:
    lines = []
    for item in data["markers"]:
        fields = (f'{item["time"]:.3f}', f'{item["duration"]:.3f}',
                  item["name"], item["comments"])
        lines.append("\t".join(_safe_text(value, 400) for value in fields))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--max-markers", type=int, default=500)
    args = parser.parse_args()
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
        result = build_markers(plan, max_markers=args.max_markers)
        write_tsv(result, args.output)
        report = args.output.with_suffix(".json")
        report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, TypeError) as exc:
        parser.exit(2, f"Error: {exc}\n")
    print(f"Created {result['marker_count']} review markers: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
