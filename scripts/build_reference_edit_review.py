#!/usr/bin/env python3
"""Combine visual, pacing, and speech annotations into one reference-edit review."""

from __future__ import annotations

import argparse
import html
import json
import math
import sys
from pathlib import Path


def load_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read JSON report {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"Report must be a JSON object: {path}")
    return value


def index_unique(items: list, key: str, label: str) -> dict:
    result = {}
    for item in items:
        if not isinstance(item, dict) or key not in item:
            raise ValueError(f"{label} contains an invalid entry.")
        value = item[key]
        if isinstance(value, bool) or not isinstance(value, int) or value < 1 or value in result:
            raise ValueError(f"{label} contains invalid or duplicate {key}.")
        result[value] = item
    return result


def strict_number(value, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a finite number.")
    try:
        number = float(value)
    except (OverflowError, TypeError, ValueError):
        raise ValueError(f"{label} must be a finite number.") from None
    if not math.isfinite(number):
        raise ValueError(f"{label} must be a finite number.")
    return number


def require_object(value, label: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object.")
    return value


def build_review(edit_plan: dict, rhythm: dict, visual: dict) -> dict:
    edit_plan = require_object(edit_plan, "Edit plan")
    rhythm = require_object(rhythm, "Rhythm report")
    visual = require_object(visual, "Visual report")
    pacing_guidance = require_object(rhythm.get("pacing_guidance"), "Rhythm pacing_guidance")
    sequence_metadata = require_object(visual.get("sequence_alignment"), "Visual sequence_alignment")
    rhythm_difference = require_object(rhythm.get("difference", {}), "Rhythm difference")
    reference_stats = require_object(
        pacing_guidance.get("reference_shot_duration_seconds", {}),
        "Reference shot-duration statistics",
    )
    segments = edit_plan.get("segments")
    visual_matches = visual.get("matches")
    pacing = pacing_guidance.get("source_scene_guidance")
    alignment = sequence_metadata.get("path")
    if not isinstance(segments, list) or not segments:
        raise ValueError("Edit plan must contain a non-empty segments list.")
    if not isinstance(visual_matches, list) or not isinstance(pacing, list) or not isinstance(alignment, list):
        raise ValueError("Visual and rhythm reports are missing required review lists.")

    visual_by_scene = index_unique(visual_matches, "source_scene", "Visual matches")
    pacing_by_scene = index_unique(pacing, "source_scene", "Pacing guidance")
    alignment_by_scene = {}
    previous_source_scene = 0
    previous_reference_scene = 0
    for pair_index, pair in enumerate(alignment):
        if not isinstance(pair, dict):
            raise ValueError("Sequence alignment contains an invalid pair.")
        scene = pair.get("source_scene")
        if isinstance(scene, bool) or not isinstance(scene, int) or scene < 1:
            raise ValueError("Sequence alignment contains an invalid source scene.")
        try:
            alignment_distance = strict_number(pair["alignment_distance"], "Alignment distance")
            visual_distance = strict_number(pair["visual_distance"], "Visual alignment distance")
            raw_duration_distance = pair["relative_duration_distance"]
            duration_distance = (
                strict_number(raw_duration_distance, "Relative-duration alignment distance")
                if raw_duration_distance is not None else None
            )
            reference_scene = pair["reference_scene"]
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Sequence alignment contains invalid distance or reference scene.") from exc
        if (any(not math.isfinite(value) or not 0 <= value <= 1
                   for value in (alignment_distance, visual_distance))
                or (duration_distance is not None
                    and (not math.isfinite(duration_distance) or not 0 <= duration_distance <= 1))
                or isinstance(reference_scene, bool) or not isinstance(reference_scene, int)
                or reference_scene < 1):
            raise ValueError("Sequence alignment contains invalid distance or reference scene.")
        if pair_index == 0:
            valid_step = scene == 1
        else:
            source_step = scene - previous_source_scene
            reference_step = reference_scene - previous_reference_scene
            valid_step = (source_step in (0, 1) and reference_step in (0, 1)
                          and (source_step != 0 or reference_step != 0))
        if not valid_step:
            raise ValueError("Sequence alignment path must preserve source and reference scene order.")
        alignment_by_scene.setdefault(scene, []).append(pair)
        previous_source_scene = scene
        previous_reference_scene = reference_scene

    try:
        raw_source_duration = edit_plan["source_duration"]
    except KeyError as exc:
        raise ValueError("Edit plan must include a valid source_duration.") from exc
    source_duration = strict_number(raw_source_duration, "Source duration")
    if not math.isfinite(source_duration) or source_duration <= 0:
        raise ValueError("Edit-plan source_duration must be finite and positive.")

    rows = []
    previous_end = 0.0
    for index, segment in enumerate(segments, 1):
        if not isinstance(segment, dict):
            raise ValueError(f"Edit-plan segment {index} must be an object.")
        scene = segment.get("segment", index)
        if isinstance(scene, bool) or not isinstance(scene, int) or scene != index:
            raise ValueError("Edit-plan segment numbers must be sequential from one.")
        try:
            start = strict_number(segment["source_in"], "Segment source_in")
            end = strict_number(segment["source_out"], "Segment source_out")
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Edit-plan segment {index} has invalid timing: {exc}") from exc
        if (not math.isfinite(start) or not math.isfinite(end) or
                abs(start - previous_end) > 0.05 or end <= start or end > source_duration + 0.05):
            raise ValueError(f"Edit-plan segment {index} has invalid, gapped, or overlapping timing.")
        previous_end = end
        visual_row = visual_by_scene.get(scene)
        pacing_row = pacing_by_scene.get(scene)
        alignment_row = alignment_by_scene.get(scene)
        if visual_row is None or pacing_row is None or alignment_row is None:
            raise ValueError(f"Review reports do not cover source scene {scene}.")
        candidates = visual_row.get("closest_reference_scenes", [])
        if not isinstance(candidates, list):
            raise ValueError(f"Visual matches for scene {scene} are malformed.")
        candidate_rows = []
        for candidate in candidates:
            if not isinstance(candidate, dict):
                raise ValueError(f"Visual candidate for scene {scene} is malformed.")
            try:
                distance = strict_number(candidate["distance"], "Visual distance")
                reference_scene = candidate["reference_scene"]
                timestamp = strict_number(candidate["reference_timestamp"], "Reference timestamp")
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"Visual candidate for scene {scene} has invalid metadata.") from exc
            if (distance < 0 or timestamp < 0 or isinstance(reference_scene, bool)
                    or not isinstance(reference_scene, int) or reference_scene < 1):
                raise ValueError(f"Visual candidate for scene {scene} has invalid metadata.")
            similarity = candidate.get("visual_similarity")
            if similarity is not None:
                if isinstance(similarity, bool) or not isinstance(similarity, (int, float)) or not math.isfinite(similarity) or not 0 <= similarity <= 1:
                    raise ValueError(f"Visual candidate for scene {scene} has invalid similarity.")
            breakdown = candidate.get("distance_breakdown")
            if breakdown is not None:
                if not isinstance(breakdown, dict):
                    raise ValueError(f"Visual candidate for scene {scene} has invalid distance breakdown.")
                normalized_breakdown = {}
                for key, value in breakdown.items():
                    if (key not in {"histogram", "brightness", "saturation", "warmth", "edge"}
                            or isinstance(value, bool) or not isinstance(value, (int, float))
                            or not math.isfinite(value) or not 0 <= value <= 1):
                        raise ValueError(f"Visual candidate for scene {scene} has invalid distance breakdown.")
                    normalized_breakdown[key] = round(value, 4)
            else:
                normalized_breakdown = None
            candidate_rows.append({
                "reference_scene": reference_scene,
                "reference_timestamp": round(timestamp, 3),
                "distance": round(distance, 4),
                "visual_similarity": round(similarity, 4) if similarity is not None else None,
                "distance_breakdown": normalized_breakdown,
                "reference_file": str(candidate.get("reference_file", "")),
            })
        transcript_text = segment.get("transcript_text", "")
        if not isinstance(transcript_text, str):
            raise ValueError(f"Transcript text for scene {scene} must be a string.")
        transcript_ids = segment.get("transcript_segment_ids", [])
        if (not isinstance(transcript_ids, list)
                or any(isinstance(item, bool) or not isinstance(item, (int, str))
                       or (isinstance(item, int) and item < 0)
                       or (isinstance(item, str) and not item.strip())
                       for item in transcript_ids)
                or len({(type(item).__name__, item) for item in transcript_ids
                        if isinstance(item, (int, str)) and not isinstance(item, bool)}) != len(transcript_ids)):
            raise ValueError(f"Transcript segment IDs for scene {scene} are malformed.")
        raw_silences = segment.get("audio_silence_intervals", [])
        if not isinstance(raw_silences, list):
            raise ValueError(f"Audio silence intervals for scene {scene} are malformed.")
        normalized_silences = []
        previous_silence_end = start
        for silence_index, silence in enumerate(raw_silences, 1):
            if not isinstance(silence, dict):
                raise ValueError(f"Audio silence interval {silence_index} in scene {scene} must be an object.")
            try:
                silence_start = strict_number(silence["start"], "Audio-silence start")
                silence_end = strict_number(silence["end"], "Audio-silence end")
                silence_duration = strict_number(silence["duration"], "Audio-silence duration")
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"Audio silence interval {silence_index} in scene {scene} has invalid timing.") from exc
            if (silence_start < start - 0.05 or silence_end > end + 0.05
                    or silence_start < previous_silence_end - 0.001
                    or silence_end <= silence_start
                    or abs(silence_duration - (silence_end - silence_start)) > 0.01):
                raise ValueError(f"Audio silence interval {silence_index} in scene {scene} has invalid or overlapping timing.")
            normalized_silences.append({
                "start": round(silence_start, 3),
                "end": round(silence_end, 3),
                "duration": round(silence_end - silence_start, 3),
            })
            previous_silence_end = silence_end
        pauses = segment.get("speech_pause_candidates", [])
        if not isinstance(pauses, list):
            raise ValueError(f"Speech pause candidates for scene {scene} are malformed.")
        normalized_pauses = []
        previous_pause_end = start
        for pause_index, pause in enumerate(pauses, 1):
            if not isinstance(pause, dict):
                raise ValueError(f"Speech pause {pause_index} in scene {scene} must be an object.")
            try:
                pause_start = strict_number(pause["start"], "Speech-pause start")
                pause_end = strict_number(pause["end"], "Speech-pause end")
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"Speech pause {pause_index} in scene {scene} has invalid timing.") from exc
            if (not math.isfinite(pause_start) or not math.isfinite(pause_end)
                    or pause_start < start - 0.05 or pause_end > end + 0.05
                    or pause_start < previous_pause_end - 0.001 or pause_end <= pause_start):
                raise ValueError(f"Speech pause {pause_index} in scene {scene} has invalid or overlapping timing.")
            pause_kind = pause.get("kind")
            review_hint = pause.get("review_hint")
            suggested_action = pause.get("suggested_action")
            if pause_kind is not None and (not isinstance(pause_kind, str) or not pause_kind.strip()):
                raise ValueError(f"Speech pause {pause_index} in scene {scene} has invalid kind.")
            if review_hint is not None and (not isinstance(review_hint, str) or not review_hint.strip()):
                raise ValueError(f"Speech pause {pause_index} in scene {scene} has invalid review hint.")
            if suggested_action is not None and (
                    not isinstance(suggested_action, str)
                    or suggested_action not in {"KEEP_OR_REVIEW", "REVIEW_POSSIBLE_TRIM"}):
                raise ValueError(f"Speech pause {pause_index} in scene {scene} has invalid suggested action.")
            if "requires_human_review" in pause and pause["requires_human_review"] is not True:
                raise ValueError(f"Speech pause {pause_index} in scene {scene} must remain marked for human review.")
            normalized_pauses.append({
                **pause, "start": round(pause_start, 3), "end": round(pause_end, 3),
                "duration": round(pause_end - pause_start, 3),
                "requires_human_review": True,
            })
            previous_pause_end = pause_end
        if segment.get("decision") != "REVIEW" or segment.get("requires_human_review") is not True:
            raise ValueError(f"Edit-plan segment {scene} must remain marked for human review.")
        # Convert only explicitly flagged pauses into review-only trim proposals.
        # The source interval is preserved; confidence is a heuristic, not approval.
        trim_proposals = []
        for pause in normalized_pauses:
            if pause.get("suggested_action") != "REVIEW_POSSIBLE_TRIM":
                continue
            overlap = pause.get("silence_overlap_ratio")
            confidence = round(min(0.95, max(0.25, 0.35 + 0.6 * overlap)), 2) if (
                isinstance(overlap, (int, float)) and not isinstance(overlap, bool)
                and math.isfinite(overlap) and 0 <= overlap <= 1
            ) else 0.35
            trim_proposals.append({
                "proposal_type": "pause_trim_review",
                "source_in": round(pause["start"], 3),
                "source_out": round(pause["end"], 3),
                "duration_seconds": round(pause["end"] - pause["start"], 3),
                "confidence": confidence,
                "confidence_basis": "Measured silence overlap; heuristic only.",
                "reason": pause.get("review_hint") or "Potential pause; verify speech, breath, and visual continuity.",
                "requires_human_approval": True,
                "applied": False,
            })
        # Transparent review prioritization: this never changes source order or applies an edit.
        best_similarity = candidate_rows[0]["visual_similarity"] if candidate_rows else None
        priority_score = 0.0
        priority_reasons = []
        if pacing_row.get("reference_duration_category") == "longer_than_reference_typical":
            priority_score += 30.0
            priority_reasons.append("shot_longer_than_reference_typical")
        elif pacing_row.get("reference_duration_category") == "shorter_than_reference_typical":
            priority_score += 12.0
            priority_reasons.append("shot_shorter_than_reference_typical")
        trim_pauses = sum(
            1 for pause in normalized_pauses
            if pause.get("suggested_action") == "REVIEW_POSSIBLE_TRIM"
        )
        if trim_pauses:
            priority_score += min(30.0, trim_pauses * 15.0)
            priority_reasons.append("speech_pause_candidates")
        long_silences = sum(1 for silence in normalized_silences if silence["duration"] >= 0.8)
        if long_silences:
            priority_score += min(20.0, long_silences * 10.0)
            priority_reasons.append("long_silence_candidates")
        if best_similarity is not None and best_similarity < 0.55:
            priority_score += 20.0
            priority_reasons.append("weak_visual_reference_match")
        elif best_similarity is None:
            priority_score += 10.0
            priority_reasons.append("no_visual_reference_match")
        priority_score = round(min(100.0, priority_score), 1)
        priority_level = "high" if priority_score >= 60 else "medium" if priority_score >= 30 else "low"
        rows.append({
            "source_scene": scene,
            "source_in": round(start, 3),
            "source_out": round(end, 3),
            "duration_seconds": round(end - start, 3),
            "transcript_text": transcript_text,
            "transcript_segment_ids": transcript_ids,
            "speech_pause_candidates": normalized_pauses,
            "audio_silence_intervals": normalized_silences,
            "pacing_category": pacing_row.get("reference_duration_category"),
            "pacing_review_hint": pacing_row.get("review_hint", ""),
            "sequence_alignment": alignment_row,
            "closest_reference_scenes": candidate_rows,
            "review_priority_score": priority_score,
            "review_priority_level": priority_level,
            "review_priority_reasons": priority_reasons,
            "edit_proposals": trim_proposals,
            "decision": "REVIEW",
            "requires_human_review": True,
        })
    if abs(previous_end - source_duration) > 0.05:
        raise ValueError("Edit-plan segments do not cover the complete source duration.")
    # Suggest alternate source shots only when another source scene matches
    # the same reference scene more strongly. This is review metadata, not a reorder.
    candidates_by_reference = {}
    for source_row in rows:
        for candidate in source_row["closest_reference_scenes"]:
            similarity = candidate.get("visual_similarity")
            if similarity is None:
                continue
            candidates_by_reference.setdefault(candidate["reference_scene"], []).append({
                "source_scene": source_row["source_scene"],
                "source_in": source_row["source_in"],
                "source_out": source_row["source_out"],
                "visual_similarity": similarity,
            })
    for source_row in rows:
        best = source_row["closest_reference_scenes"][0] if source_row["closest_reference_scenes"] else None
        alternatives = []
        if best is not None and best.get("visual_similarity") is not None:
            for candidate in candidates_by_reference.get(best["reference_scene"], []):
                if (candidate["source_scene"] != source_row["source_scene"]
                        and candidate["visual_similarity"] > best["visual_similarity"]):
                    scene_distance = abs(candidate["source_scene"] - source_row["source_scene"])
                    continuity_risk = "low" if scene_distance == 1 else "medium" if scene_distance <= 3 else "high"
                    continuity_penalty = {"low": 0.0, "medium": 10.0, "high": 20.0}[continuity_risk]
                    candidate_row = rows[candidate["source_scene"] - 1]
                    alternatives.append({
                        **candidate,
                        "proposal_type": "alternate_source_shot_review",
                        "reference_scene": best["reference_scene"],
                        "confidence": round(min(0.99, candidate["visual_similarity"]), 2),
                        "review_rank_score": round(max(0.0, candidate["visual_similarity"] * 100 - continuity_penalty), 2),
                        "source_scene_distance": scene_distance,
                        "continuity_risk": continuity_risk,
                        "continuity_note": (
                            "Adjacent source scene; continuity is easier to verify."
                            if continuity_risk == "low" else
                            "Non-adjacent source scene; check motion, lighting, camera angle, and narrative before substitution."
                        ),
                        "target_transcript_excerpt": source_row["transcript_text"][:180],
                        "candidate_transcript_excerpt": candidate_row["transcript_text"][:180],
                        "reason": "Stronger visual match to the same reference scene. Visual similarity alone does not establish narrative equivalence.",
                        "requires_human_approval": True,
                        "applied": False,
                        "preserves_source_order": True,
                    })
        source_row["alternate_shot_proposals"] = sorted(
            alternatives, key=lambda item: (-item["review_rank_score"], -item["visual_similarity"], item["source_scene"])
        )

    expected = set(range(1, len(segments) + 1))
    if set(visual_by_scene) != expected or set(pacing_by_scene) != expected or set(alignment_by_scene) != expected:
        raise ValueError("Review report scene coverage does not exactly match the edit plan.")
    def optional_metric(container: dict, key: str, label: str):
        value = container.get(key)
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"{label} must be a finite number.")
        return round(float(value), 3)
    rhythm_summary = {
        "cuts_per_minute_delta": optional_metric(rhythm_difference, "cuts_per_minute", "Cuts-per-minute difference"),
        "average_shot_seconds_delta": optional_metric(rhythm_difference, "average_shot_seconds", "Average-shot difference"),
        "median_shot_seconds_delta": optional_metric(rhythm_difference, "median_shot_seconds", "Median-shot difference"),
    }
    reference_benchmark = {
        "q1_seconds": optional_metric(reference_stats, "q1", "Reference Q1"),
        "median_seconds": optional_metric(reference_stats, "median", "Reference median"),
        "q3_seconds": optional_metric(reference_stats, "q3", "Reference Q3"),
    }
    if any(value is not None and value < 0 for value in reference_benchmark.values()):
        raise ValueError("Reference shot-duration benchmarks cannot be negative.")
    duration_aware = sequence_metadata.get("duration_aware")
    if duration_aware is not None and not isinstance(duration_aware, bool):
        raise ValueError("Sequence-alignment duration_aware must be boolean.")
    raw_path_length = sequence_metadata.get("path_length", len(alignment))
    if (isinstance(raw_path_length, bool) or not isinstance(raw_path_length, int)
            or raw_path_length < 1):
        raise ValueError("Sequence-alignment path_length must be a positive integer.")
    if raw_path_length != len(alignment):
        raise ValueError("Sequence-alignment path_length must match the actual alignment path.")
    source_coverage = optional_metric(
        sequence_metadata, "source_scene_coverage", "Source scene coverage"
    )
    reference_coverage = optional_metric(
        sequence_metadata, "reference_scene_coverage", "Reference scene coverage"
    )
    if any(value is not None and not 0 <= value <= 1
           for value in (source_coverage, reference_coverage)):
        raise ValueError("Sequence-alignment scene coverage must be between zero and one.")
    alignment_summary = {
        "duration_aware": duration_aware,
        "path_length": raw_path_length,
        "source_scene_coverage": source_coverage if source_coverage is not None else 1.0,
        "reference_scene_coverage": reference_coverage,
    }
    similarities = [
        row["closest_reference_scenes"][0]["visual_similarity"]
        for row in rows
        if row["closest_reference_scenes"]
        and row["closest_reference_scenes"][0]["visual_similarity"] is not None
    ]
    alignment_distances = [pair["alignment_distance"] for pair in alignment]
    visual_candidate_count = sum(len(row["closest_reference_scenes"]) for row in rows)
    review_queue = sorted(rows, key=lambda row: (-row.get("review_priority_score", 0), row["source_scene"]))
    summary = {
        "scene_count": len(rows),
        "review_queue": [
            {"source_scene": row["source_scene"],
             "priority_score": row.get("review_priority_score", 0),
             "priority_level": row.get("review_priority_level", "low"),
             "reasons": row.get("review_priority_reasons", [])}
            for row in review_queue
        ],
        "high_priority_scene_count": sum(row.get("review_priority_level") == "high" for row in rows),
        "scenes_with_visual_matches": sum(bool(row["closest_reference_scenes"]) for row in rows),
        "visual_candidate_count": visual_candidate_count,
        "average_best_visual_similarity": round(sum(similarities) / len(similarities), 4) if similarities else None,
        "mean_sequence_alignment_distance": round(sum(alignment_distances) / len(alignment_distances), 4),
        "sequence_alignment": alignment_summary,
        "speech_pause_candidate_count": sum(len(row["speech_pause_candidates"]) for row in rows),
        "human_review_required": True,
        "rhythm_difference": rhythm_summary,
        "reference_shot_duration_benchmark": reference_benchmark,
    }
    return {
        "schema_version": 1,
        "summary": summary,
        "source_file": edit_plan.get("source_file"),
        "source_duration": edit_plan.get("source_duration"),
        "method": "Consolidated visual-neighbor, monotonic sequence-alignment, reference shot-duration, transcript, and pause review.",
        "scene_count": len(rows),
        "scenes": rows,
        "automatic_edits_applied": 0,
        "requires_human_review": True,
        "limitations": [
            "Visual descriptors do not identify subjects, actions, or semantic meaning.",
            "Transcript text is speech-recognition output and must be checked against the original audio.",
            "Reference similarity and pacing are review evidence, not automatic cut or replacement instructions.",
            "Every source interval is retained; no footage is removed or rearranged.",
        ],
    }


def build_html(report: dict, output_path: Path) -> str:
    rows = []
    for scene in report["scenes"]:
        candidates = "".join(
            f'<li>Reference scene {item["reference_scene"]} · {item["reference_timestamp"]:.2f}s'
            f' · distance {item["distance"]:.4f}'
            + (f' · similarity {item["visual_similarity"]:.1%}' if item.get("visual_similarity") is not None else '')
            + (f'<small> · ' + html.escape(" / ".join(f"{key}: {value:.3f}" for key, value in item["distance_breakdown"].items())) + '</small>' if item.get("distance_breakdown") else '')
            + '</li>'
            for item in scene["closest_reference_scenes"]
        ) or "<li>No visual candidates</li>"
        proposals = "".join(
            f'<li>Candidate removal {item["source_in"]:.2f}–{item["source_out"]:.2f}s'
            f' · {item["duration_seconds"]:.2f}s · confidence {item["confidence"]:.0%}'
            f' · {html.escape(item["reason"])}</li>'
            for item in scene.get("edit_proposals", [])
        ) or "<li>No trim proposals; retain source interval.</li>"
        alternate_shots = "".join(
            f'<li>Source scene {item["source_scene"]} · {item["source_in"]:.2f}–{item["source_out"]:.2f}s'
            f' · reference scene {item["reference_scene"]}'
            f' · similarity {item["visual_similarity"]:.1%}'
            f' · confidence {item["confidence"]:.0%} · continuity {html.escape(item["continuity_risk"])}'
            f' · review rank {item["review_rank_score"]:.1f}'
            f' · {html.escape(item["continuity_note"])}'
            f' · target speech: {html.escape(item["target_transcript_excerpt"])}'
            f' · alternative speech: {html.escape(item["candidate_transcript_excerpt"])}'
            f' · {html.escape(item["reason"])}</li>'
            for item in scene.get("alternate_shot_proposals", [])
        ) or "<li>No stronger same-reference alternative found.</li>"
        pauses = "".join(
            f'<li>{float(pause["start"]):.2f}–{float(pause["end"]):.2f}s'
            f' · {html.escape(str(pause.get("suggested_action", "REVIEW")))}</li>'
            for pause in scene["speech_pause_candidates"]
        ) or "<li>No transcript-aligned pause candidates</li>"
        rows.append(
            f'<article class="scene" id="scene-{scene["source_scene"]}">'
            f'<h2>Source scene {scene["source_scene"]} · {scene["source_in"]:.2f}–{scene["source_out"]:.2f}s'
            f' ({scene["duration_seconds"]:.2f}s)</h2>'
            f'<p class="speech">{html.escape(scene["transcript_text"]) or "No recognized speech in this scene."}</p>'
            f'<p><b>Reference pacing:</b> {html.escape(str(scene["pacing_category"]))}</p>'
            f'<p>{html.escape(str(scene["pacing_review_hint"]))}</p>'
            f'<p><b>Sequence alignment:</b> ' + " · ".join(
                f'reference scene {pair["reference_scene"]} · combined {pair["alignment_distance"]:.4f}'
                f' · visual {pair["visual_distance"]:.4f}'
                f' · relative duration {pair["relative_duration_distance"]:.4f}'
                if pair["relative_duration_distance"] is not None
                else f'reference scene {pair["reference_scene"]} · combined {pair["alignment_distance"]:.4f}'
                f' · visual {pair["visual_distance"]:.4f} · duration n/a'
                for pair in scene["sequence_alignment"]
            ) + '</p>' + 
            f'<div class="columns"><section><b>Closest visual references</b><ol>{candidates}</ol></section>' +
            f'<section><b>Speech pauses for review</b><ul>{pauses}</ul><b>Non-destructive edit proposals</b><ul>{proposals}</ul><b>Alternative source shots</b><ul>{alternate_shots}</ul></section></div>' +
            '</article>'
        )
    limitations = "".join(f"<li>{html.escape(item)}</li>" for item in report["limitations"])
    queue_html = "".join(
        f'<li><a href="#scene-{item["source_scene"]}">Scene {item["source_scene"]}</a>'
        f' · {item["priority_level"].upper()} · score {item["priority_score"]:.1f}'
        f' · {html.escape(", ".join(item["reasons"]) or "general review")}</li>'
        for item in report["summary"].get("review_queue", [])
    ) or "<li>No prioritized scenes</li>"
    scene_navigation = "".join(
        f'<a href="#scene-{scene["source_scene"]}">Scene {scene["source_scene"]} · {scene["source_in"]:.1f}s</a>'
        for scene in report["scenes"]
    )
    return f"""<!doctype html>
<html lang="fa" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Reference Edit Review</title><style>
body{{font:15px/1.55 Arial,sans-serif;margin:24px auto;padding:0 16px;max-width:1100px;background:#f3f5f7;color:#202833}}
.notice,.scene{{background:#fff;border:1px solid #dce2e8;border-radius:10px;padding:16px;margin:14px 0}}
.notice{{background:#fff4d6}}h1{{font-size:25px}}h2{{font-size:18px;margin:0 0 10px}}
 .speech{{white-space:pre-wrap;background:#f5f7f9;padding:10px;border-radius:6px;direction:rtl;text-align:right}}
 .scene-nav{{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0}}.scene-nav a{{display:inline-block;padding:6px 10px;border:1px solid #cbd5df;border-radius:6px;background:#fff;color:#24527a;text-decoration:none}}.columns{{display:grid;grid-template-columns:1fr 1fr;gap:20px}}small{{color:#647184}}
@media(max-width:650px){{.columns{{grid-template-columns:1fr}}}}
</style></head><body><h1>Reference Edit Review</h1>
<p class="notice">Review-only report. All source footage is preserved; no automatic cuts, replacements, or rearrangements were applied.</p>
<section class="notice"><b>Prioritized review queue</b><p>{report["summary"].get("high_priority_scene_count", 0)} high-priority scene(s)</p><ol>{queue_html}</ol></section>
<p>Source: {html.escape(str(report.get("source_file") or "Unknown"))} · Scenes: {report["scene_count"]}</p>
<section class="notice"><b>Review summary</b><ul>
<li>Scenes with visual matches: {report["summary"]["scenes_with_visual_matches"]} / {report["summary"]["scene_count"]}</li>
<li>Visual candidates inspected: {report["summary"]["visual_candidate_count"]}</li>
<li>Average best-match similarity: {f'{report["summary"]["average_best_visual_similarity"]:.1%}' if report["summary"]["average_best_visual_similarity"] is not None else 'Not available'}</li>
<li>Mean sequence-alignment distance: {report["summary"]["mean_sequence_alignment_distance"]:.4f}</li>
<li>Sequence alignment: {"duration-aware" if report["summary"]["sequence_alignment"]["duration_aware"] else "visual-only" if report["summary"]["sequence_alignment"]["duration_aware"] is False else "duration metadata unavailable"}</li>
<li>Alignment path length: {report["summary"]["sequence_alignment"]["path_length"]}</li>
<li>Source scene coverage: {report["summary"]["sequence_alignment"]["source_scene_coverage"]:.1%}</li>
<li>Reference scene coverage: {f'{report["summary"]["sequence_alignment"]["reference_scene_coverage"]:.1%}' if report["summary"]["sequence_alignment"]["reference_scene_coverage"] is not None else "Not available"}</li>
<li>Speech-pause candidates: {report["summary"]["speech_pause_candidate_count"]}</li>
<li>Difference in cuts/minute (source − reference): {f'{report["summary"]["rhythm_difference"]["cuts_per_minute_delta"]:+.3f}' if report["summary"]["rhythm_difference"]["cuts_per_minute_delta"] is not None else 'Not available'}</li>
<li>Difference in average shot duration (source − reference): {f'{report["summary"]["rhythm_difference"]["average_shot_seconds_delta"]:+.3f}s' if report["summary"]["rhythm_difference"]["average_shot_seconds_delta"] is not None else 'Not available'}</li>
<li>Difference in median shot duration (source − reference): {f'{report["summary"]["rhythm_difference"]["median_shot_seconds_delta"]:+.3f}s' if report["summary"]["rhythm_difference"]["median_shot_seconds_delta"] is not None else 'Not available'}</li>
<li>Reference shot-duration range (Q1–median–Q3): {" – ".join(f'{report["summary"]["reference_shot_duration_benchmark"][key]:.2f}s' for key in ("q1_seconds", "median_seconds", "q3_seconds")) if all(report["summary"]["reference_shot_duration_benchmark"][key] is not None for key in ("q1_seconds", "median_seconds", "q3_seconds")) else 'Not available'}</li>
</ul></section>
<nav class="scene-nav" aria-label="Scene navigation">{scene_navigation}</nav>{"".join(rows)}<h2>Limitations</h2><ul>{limitations}</ul></body></html>"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edit-plan", type=Path, required=True)
    parser.add_argument("--rhythm", type=Path, required=True)
    parser.add_argument("--visual", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--html-output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = build_review(load_json(args.edit_plan), load_json(args.rhythm), load_json(args.visual))
        output = args.output.resolve()
        html_output = args.html_output.resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        html_output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        html_output.write_text(build_html(report, html_output), encoding="utf-8")
    except (OSError, UnicodeError, ValueError, TypeError, KeyError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"Reference edit review: {output}")
    print(f"HTML review: {html_output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
