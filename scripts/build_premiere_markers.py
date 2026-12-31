#!/usr/bin/env python3
"""Build Premiere sequence-marker sidecar data from a review-only edit plan."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path


def _finite_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except (OverflowError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _safe_text(value: object, limit: int) -> str:
    raw = str(value if value is not None else "")
    bidi_controls = {0x061C, 0x200E, 0x200F} | set(range(0x202A, 0x202F)) | set(range(0x2066, 0x206A))
    raw = "".join(
        char for char in raw
        if ord(char) >= 32 and not 127 <= ord(char) <= 159 and ord(char) not in bidi_controls
    )
    text = " ".join(raw.split())
    return text[:limit]
def build_markers(plan: dict, *, max_markers: int = 500, reference_review: dict | None = None) -> dict:
    if not isinstance(plan, dict):
        raise ValueError("Edit plan must be a JSON object.")
    duration = _finite_number(plan.get("source_duration"))
    if duration is None or duration <= 0:
        raise ValueError("Edit plan source_duration must be finite and positive.")
    segments = plan.get("segments")
    if not isinstance(segments, list) or not segments:
        raise ValueError("Edit plan must contain segments.")
    if (isinstance(max_markers, bool) or not isinstance(max_markers, int)
            or max_markers < 1 or max_markers > 500):
        raise ValueError("max_markers must be an integer between 1 and 500.")

    review_by_scene = {}
    if reference_review is not None:
        if not isinstance(reference_review, dict) or not isinstance(reference_review.get("scenes"), list):
            raise ValueError("Reference review must contain a scenes list.")
        for row in reference_review["scenes"]:
            if not isinstance(row, dict):
                raise ValueError("Reference review scene must be an object.")
            scene_id = row.get("source_scene")
            if isinstance(scene_id, bool) or not isinstance(scene_id, int) or scene_id < 1 or scene_id in review_by_scene:
                raise ValueError("Reference review contains an invalid or duplicate source scene.")
            score = _finite_number(row.get("review_priority_score", 0))
            level = row.get("review_priority_level", "low")
            reasons = row.get("review_priority_reasons", [])
            if (score is None or not 0 <= score <= 100 or not isinstance(level, str)
                    or level not in {"low", "medium", "high"}):
                raise ValueError(f"Reference review priority for scene {scene_id} is invalid.")
            if not isinstance(reasons, list) or any(not isinstance(item, str) for item in reasons):
                raise ValueError(f"Reference review reasons for scene {scene_id} are invalid.")
            alternates = row.get("alternate_shot_proposals", [])
            if not isinstance(alternates, list) or any(not isinstance(item, dict) for item in alternates):
                raise ValueError(f"Reference alternate shots for scene {scene_id} are invalid.")
            normalized_alternates = []
            seen_alternate_scenes = set()
            for alternate in alternates:
                alternate_scene = alternate.get("source_scene")
                risk = alternate.get("continuity_risk")
                rank = _finite_number(alternate.get("review_rank_score"))
                similarity = _finite_number(alternate.get("visual_similarity"))
                if (isinstance(alternate_scene, bool) or not isinstance(alternate_scene, int)
                        or alternate_scene < 1 or alternate_scene > len(segments)
                        or alternate_scene == scene_id or not isinstance(risk, str)
                        or risk not in {"low", "medium", "high"} or rank is None or not 0 <= rank <= 100
                        or similarity is None or not 0 <= similarity <= 1
                        or alternate.get("requires_human_approval") is not True
                        or alternate.get("applied") is not False):
                    raise ValueError(f"Reference alternate shot for scene {scene_id} has invalid review metadata.")
                if alternate_scene in seen_alternate_scenes:
                    raise ValueError(f"Reference alternate shots for scene {scene_id} contain duplicate source scenes.")
                seen_alternate_scenes.add(alternate_scene)
                normalized_alternates.append({"source_scene": alternate_scene, "continuity_risk": risk,
                                               "review_rank_score": rank, "visual_similarity": similarity})
            normalized_alternates.sort(key=lambda item: (-item["review_rank_score"], -item["visual_similarity"], item["source_scene"]))
            review_by_scene[scene_id] = {"score": score, "level": level, "reasons": reasons, "alternates": normalized_alternates}

    markers = []
    previous_out = 0.0
    for index, segment in enumerate(segments, start=1):
        if not isinstance(segment, dict):
            raise ValueError(f"Edit segment {index} must be an object.")
        start = _finite_number(segment.get("source_in"))
        end = _finite_number(segment.get("source_out"))
        if (start is None or end is None or start < 0 or end <= start
                or end > duration + 0.05 or abs(start - previous_out) > 0.05):
            raise ValueError(f"Edit segment {index} has invalid or discontinuous source timing.")
        if segment.get("decision") != "REVIEW" or segment.get("requires_human_review") is not True:
            raise ValueError(f"Edit segment {index} is not marked for mandatory human review.")

        transcript = _safe_text(segment.get("transcript_text"), 180)
        label = f"Scene {index}"
        if transcript:
            label += ": " + transcript[:70]
        review = review_by_scene.get(index)
        review_note = ""
        if review is not None:
            alternate_note = ""
            if review["alternates"]:
                best_alternate = review["alternates"][0]
                alternate_scene = best_alternate.get("source_scene")
                risk = best_alternate.get("continuity_risk", "unspecified")
                rank = best_alternate.get("review_rank_score")
                if isinstance(alternate_scene, int) and not isinstance(alternate_scene, bool):
                    alternate_note = f" Best alternate: scene {alternate_scene} (continuity {risk}"
                    if isinstance(rank, (int, float)) and not isinstance(rank, bool) and math.isfinite(rank):
                        alternate_note += f", rank {rank:.1f}/100"
                    alternate_note += "). Human review only."
            review_note = (
                f" Priority {review['level'].upper()} ({review['score']:.1f}/100)."
                f" Reasons: {', '.join(review['reasons']) or 'general review'}."
                f" Alternate-shot options: {len(review['alternates'])}."
                f"{alternate_note}"
            )
        markers.append({
            "time": round(float(start), 3),
            "duration": 0.0,
            "name": _safe_text(label, 90),
            "comments": _safe_text(
                f"Scene boundary. Source {start:.3f}-{end:.3f}s. Review framing, continuity and edit decision manually.{review_note}",
                400,
            ),
            "kind": "scene",
        })
        if len(markers) > max_markers:
            raise ValueError(f"Marker count exceeds the safety limit of {max_markers}.")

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
                mark_start = _finite_number(candidate.get("start"))
                mark_end = _finite_number(candidate.get("end"))
                if (mark_start is None or mark_end is None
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
    if review_by_scene and set(review_by_scene) != set(range(1, len(segments) + 1)):
        raise ValueError("Reference review scene coverage must exactly match the edit plan.")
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
    parser.add_argument("--reference-review", type=Path, help="Optional consolidated source/reference review JSON")
    args = parser.parse_args()
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
        review = (json.loads(args.reference_review.read_text(encoding="utf-8-sig")) if args.reference_review else None)
        result = build_markers(plan, max_markers=args.max_markers, reference_review=review)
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
