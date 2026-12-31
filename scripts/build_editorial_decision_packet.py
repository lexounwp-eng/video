#!/usr/bin/env python3
"""Build a compact, human-actionable editorial decision packet from a review report."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path


def _number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a finite number.")
    try:
        number = float(value)
    except (OverflowError, TypeError, ValueError):
        raise ValueError(f"{label} must be a finite number.") from None
    if not math.isfinite(number):
        raise ValueError(f"{label} must be a finite number.")
    return number


def build_packet(report: dict) -> dict:
    if not isinstance(report, dict):
        raise ValueError("Reference review must be a JSON object.")
    scenes = report.get("scenes")
    summary = report.get("summary")
    if not isinstance(scenes, list) or not isinstance(summary, dict):
        raise ValueError("Reference review must contain scenes and summary objects.")
    decisions = []
    seen = set()
    for row in scenes:
        if not isinstance(row, dict):
            raise ValueError("Every review scene must be an object.")
        scene = row.get("source_scene")
        if isinstance(scene, bool) or not isinstance(scene, int) or scene < 1 or scene in seen:
            raise ValueError("Review scenes contain an invalid or duplicate source_scene.")
        seen.add(scene)
        start = _number(row.get("source_in"), f"Scene {scene} source_in")
        end = _number(row.get("source_out"), f"Scene {scene} source_out")
        score = _number(row.get("review_priority_score", 0), f"Scene {scene} priority score")
        if start < 0 or end <= start or not 0 <= score <= 100:
            raise ValueError(f"Scene {scene} has invalid source timing or priority score.")
        level = row.get("review_priority_level", "low")
        if not isinstance(level, str) or level not in {"low", "medium", "high"}:
            raise ValueError(f"Scene {scene} has an invalid priority level.")
        reasons = row.get("review_priority_reasons", [])
        if not isinstance(reasons, list) or any(not isinstance(x, str) or not x.strip() for x in reasons):
            raise ValueError(f"Scene {scene} has invalid priority reasons.")
        transcript = row.get("transcript_text", "")
        if not isinstance(transcript, str):
            raise ValueError(f"Scene {scene} transcript must be a string.")
        pacing_category = row.get("pacing_category")
        pacing_hint = row.get("pacing_review_hint", "")
        if pacing_category is not None and not isinstance(pacing_category, str):
            raise ValueError(f"Scene {scene} pacing category must be a string.")
        if not isinstance(pacing_hint, str):
            raise ValueError(f"Scene {scene} pacing review hint must be a string.")
        pauses = row.get("speech_pause_candidates", [])
        silences = row.get("audio_silence_intervals", [])
        trims = row.get("edit_proposals", [])
        alternates = row.get("alternate_shot_proposals", [])
        for value, label in ((pauses, "speech pauses"), (silences, "audio silences"),
                             (trims, "edit proposals"), (alternates, "alternate shots")):
            if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
                raise ValueError(f"Scene {scene} {label} must be a list of objects.")
        for pause_index, pause in enumerate(pauses, start=1):
            pause_start = _number(pause.get("start"), f"Scene {scene} speech pause {pause_index} start")
            pause_end = _number(pause.get("end"), f"Scene {scene} speech pause {pause_index} end")
            if pause_start < start - 0.05 or pause_end <= pause_start or pause_end > end + 0.05:
                raise ValueError(f"Scene {scene} speech pause {pause_index} has invalid timing.")
            if "duration" in pause:
                pause_duration = _number(pause["duration"], f"Scene {scene} speech pause {pause_index} duration")
                if pause_duration <= 0 or abs(pause_duration - (pause_end - pause_start)) > 0.05:
                    raise ValueError(f"Scene {scene} speech pause {pause_index} has inconsistent duration.")
        for silence_index, silence in enumerate(silences, start=1):
            silence_duration = _number(silence.get("duration"), f"Scene {scene} audio silence {silence_index} duration")
            if silence_duration < 0:
                raise ValueError(f"Scene {scene} audio silence {silence_index} has a negative duration.")
            if "start" in silence or "end" in silence:
                silence_start = _number(silence.get("start"), f"Scene {scene} audio silence {silence_index} start")
                silence_end = _number(silence.get("end"), f"Scene {scene} audio silence {silence_index} end")
                if silence_start < start - 0.05 or silence_end <= silence_start or silence_end > end + 0.05:
                    raise ValueError(f"Scene {scene} audio silence {silence_index} has invalid timing.")
                if abs(silence_duration - (silence_end - silence_start)) > 0.05:
                    raise ValueError(f"Scene {scene} audio silence {silence_index} has inconsistent duration.")
        for proposal_index, proposal in enumerate(trims, start=1):
            if proposal.get("proposal_type") != "pause_trim_review" or proposal.get("applied") is not False:
                raise ValueError(f"Scene {scene} edit proposal {proposal_index} must be an unapplied pause review.")
            proposal_start = _number(proposal.get("source_in"), f"Scene {scene} edit proposal {proposal_index} source_in")
            proposal_end = _number(proposal.get("source_out"), f"Scene {scene} edit proposal {proposal_index} source_out")
            confidence = _number(proposal.get("confidence"), f"Scene {scene} edit proposal {proposal_index} confidence")
            if proposal_start < start - 0.05 or proposal_end <= proposal_start or proposal_end > end + 0.05 or not 0 <= confidence <= 1:
                raise ValueError(f"Scene {scene} edit proposal {proposal_index} has invalid timing or confidence.")
            if proposal.get("requires_human_approval") is not True:
                raise ValueError(f"Scene {scene} edit proposal {proposal_index} must require human approval.")
        for alternate_index, alternate in enumerate(alternates, start=1):
            alternate_scene = alternate.get("source_scene")
            similarity = _number(alternate.get("visual_similarity"), f"Scene {scene} alternate {alternate_index} similarity")
            rank = _number(alternate.get("review_rank_score"), f"Scene {scene} alternate {alternate_index} rank")
            risk = alternate.get("continuity_risk")
            if isinstance(alternate_scene, bool) or not isinstance(alternate_scene, int) or alternate_scene < 1 or alternate_scene == scene:
                raise ValueError(f"Scene {scene} alternate {alternate_index} has an invalid source scene.")
            if (not 0 <= similarity <= 1 or not 0 <= rank <= 100
                    or not isinstance(risk, str) or risk not in {"low", "medium", "high"}):
                raise ValueError(f"Scene {scene} alternate {alternate_index} has invalid ranking metadata.")
            if alternate.get("requires_human_approval") is not True or alternate.get("applied") is not False:
                raise ValueError(f"Scene {scene} alternate {alternate_index} must remain unapplied and require human approval.")
        references = row.get("closest_reference_scenes", [])
        if not isinstance(references, list) or any(not isinstance(item, dict) for item in references):
            raise ValueError(f"Scene {scene} reference candidates must be a list of objects.")
        best_reference = references[0] if references else None
        if best_reference is not None:
            reference_scene = best_reference.get("reference_scene")
            if isinstance(reference_scene, bool) or not isinstance(reference_scene, int) or reference_scene < 1:
                raise ValueError(f"Scene {scene} has an invalid best reference scene.")
            similarity = _number(best_reference.get("visual_similarity"), f"Scene {scene} reference similarity")
            timestamp = _number(best_reference.get("reference_timestamp"), f"Scene {scene} reference timestamp")
            if not 0 <= similarity <= 1 or timestamp < 0:
                raise ValueError(f"Scene {scene} has invalid best reference similarity or timestamp.")
        decisions.append({
            "source_scene": scene,
            "source_in": round(start, 3),
            "source_out": round(end, 3),
            "duration_seconds": round(end - start, 3),
            "priority": {"level": level, "score": round(score, 1), "reasons": reasons},
            "transcript": transcript,
            "pacing": {
                "category": pacing_category,
                "review_hint": pacing_hint,
            },
            "best_reference": ({
                "reference_scene": best_reference.get("reference_scene"),
                "visual_similarity": best_reference.get("visual_similarity"),
                "reference_timestamp": best_reference.get("reference_timestamp"),
            } if best_reference else None),
            "alternate_shot_options": alternates,
            "possible_pause_reviews": trims,
            "speech_pause_count": len(pauses),
            "long_silence_count": sum(
                1 for item in silences
                if _number(item.get("duration"), f"Scene {scene} silence duration") >= 0.8
            ),
            "decision": "HUMAN_REVIEW_REQUIRED",
            "automatic_edit_applied": False,
        })
    source_scene_ids = {item["source_scene"] for item in decisions}
    for decision in decisions:
        alternate_ids = [item["source_scene"] for item in decision["alternate_shot_options"]]
        if len(alternate_ids) != len(set(alternate_ids)):
            raise ValueError(f"Scene {decision['source_scene']} contains duplicate alternate source scenes.")
        if any(scene_id not in source_scene_ids for scene_id in alternate_ids):
            raise ValueError(f"Scene {decision['source_scene']} references an alternate source scene that does not exist.")
    decisions.sort(key=lambda item: (-item["priority"]["score"], item["source_scene"]))
    source_file = report.get("source_file")
    if source_file is not None and (not isinstance(source_file, str) or not source_file.strip()):
        raise ValueError("Source file must be a non-empty string when provided.")
    source_duration = report.get("source_duration")
    if source_duration is not None:
        source_duration = _number(source_duration, "Source duration")
        if source_duration <= 0:
            raise ValueError("Source duration must be positive when provided.")
    if source_duration is not None and decisions and max(item["source_out"] for item in decisions) > source_duration + 0.001:
        raise ValueError("Scene timing extends beyond the source duration.")
    return {
        "schema_version": 1,
        "source_file": source_file,
        "source_duration": source_duration,
        "scene_count": len(decisions),
        "summary": {
            "high_priority": sum(x["priority"]["level"] == "high" for x in decisions),
            "medium_priority": sum(x["priority"]["level"] == "medium" for x in decisions),
            "low_priority": sum(x["priority"]["level"] == "low" for x in decisions),
            "alternate_shot_options": sum(len(x["alternate_shot_options"]) for x in decisions),
            "possible_pause_reviews": sum(len(x["possible_pause_reviews"]) for x in decisions),
            "automatic_edits_applied": 0,
            "human_approval_required": True,
        },
        "decisions": decisions,
        "notice": "This packet ranks review work only. It does not cut, replace, reorder, or remove source footage.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = json.loads(args.review.read_text(encoding="utf-8-sig"))
        packet = build_packet(report)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(packet, ensure_ascii=False, indent=2), encoding="utf-8")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, TypeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"Editorial decision packet: {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
