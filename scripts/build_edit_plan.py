#!/usr/bin/env python3
"""Build a conservative, review-required edit plan from scenes and transcript."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path


def _finite_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except (OverflowError, ValueError):
        return None
    return number if math.isfinite(number) else None


def load_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read valid JSON from {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return data


def build_edit_plan(scenes_data: dict, transcript_data: dict, audio_data: dict | None = None,
                    silence_review_min: float = 0.6,
                    speech_map_data: dict | None = None,
                    speech_pause_review_min: float = 0.6,
                    silence_overlap_ratio: float = 0.5) -> dict:
    if not isinstance(scenes_data, dict) or not isinstance(transcript_data, dict):
        raise ValueError("Scene and transcript reports must be JSON objects.")
    duration = _finite_number(scenes_data.get("duration_seconds", 0))
    scenes = scenes_data.get("scenes", [])
    cues = transcript_data.get("segments", [])
    if duration is None or duration <= 0 or not isinstance(scenes, list) or not scenes:
        raise ValueError("Scene report must contain a finite positive duration and at least one scene.")
    if not isinstance(cues, list):
        raise ValueError("Transcript segments must be a list.")

    silence_review_min = _finite_number(silence_review_min)
    speech_pause_review_min = _finite_number(speech_pause_review_min)
    silence_overlap_ratio = _finite_number(silence_overlap_ratio)
    if silence_review_min is None or silence_review_min <= 0:
        raise ValueError("silence_review_min must be finite and positive.")
    if speech_pause_review_min is None or speech_pause_review_min <= 0:
        raise ValueError("speech_pause_review_min must be finite and positive.")
    if silence_overlap_ratio is None or silence_overlap_ratio < 0 or silence_overlap_ratio > 1:
        raise ValueError("silence_overlap_ratio must be between 0 and 1.")

    normalized_audio_silences = []
    if audio_data is not None:
        if not isinstance(audio_data, dict):
            raise ValueError("Audio report must be a JSON object.")
        if "has_audio" in audio_data and not isinstance(audio_data["has_audio"], bool):
            raise ValueError("Audio report has_audio must be a boolean.")
        audio_duration = audio_data.get("duration_seconds")
        if audio_duration is not None:
            audio_duration = _finite_number(audio_duration)
            if audio_duration is None:
                raise ValueError("Audio report duration is invalid.")
            if abs(audio_duration - duration) > 0.1:
                raise ValueError("Audio report duration does not match the scene report.")
        silence_intervals = audio_data.get("silence_intervals", [])
        if not isinstance(silence_intervals, list):
            raise ValueError("Audio silence_intervals must be a list.")
        if not audio_data.get("has_audio", True) and silence_intervals:
            raise ValueError("Audio-free reports must not contain silence intervals.")
        if audio_data.get("has_audio", True):
            previous_silence_end = 0.0
            for index, silence in enumerate(silence_intervals, start=1):
                if not isinstance(silence, dict):
                    raise ValueError(f"Audio silence interval {index} must be an object.")
                silence_start = _finite_number(silence.get("start"))
                silence_end = _finite_number(silence.get("end"))
                if silence_start is None or silence_end is None:
                    raise ValueError(f"Audio silence interval {index} has invalid timing.")
                if (silence_start < 0 or silence_end <= silence_start
                        or silence_end > duration + 0.05
                        or silence_start < previous_silence_end - 0.001):
                    raise ValueError(f"Audio silence interval {index} has invalid or overlapping timing.")
                normalized_audio_silences.append({
                    "start": silence_start,
                    "end": min(silence_end, duration),
                })
                previous_silence_end = silence_end

    normalized_speech_pauses = []
    if speech_map_data is not None:
        if not isinstance(speech_map_data, dict):
            raise ValueError("Speech map must be a JSON object.")
        speech_duration = _finite_number(speech_map_data.get("duration_seconds"))
        if speech_duration is None:
            raise ValueError("Speech map duration is invalid.")
        if abs(speech_duration - duration) > 0.1:
            raise ValueError("Speech map duration does not match the scene report.")
        pauses = speech_map_data.get("pause_candidates")
        if not isinstance(pauses, list):
            raise ValueError("Speech map pause_candidates must be a list.")
        previous_pause_end = 0.0
        for index, pause in enumerate(pauses, start=1):
            if not isinstance(pause, dict):
                raise ValueError(f"Speech map pause {index} must be an object.")
            pause_start = _finite_number(pause.get("start"))
            pause_end = _finite_number(pause.get("end"))
            if pause_start is None or pause_end is None:
                raise ValueError(f"Speech map pause {index} has invalid timing.")
            if (pause_start < 0 or pause_end <= pause_start
                    or pause_end > duration + 0.05
                    or pause_start < previous_pause_end - 0.001):
                raise ValueError(f"Speech map pause {index} has invalid or overlapping timing.")
            pause_kind = pause.get("kind", "pause")
            review_hint = pause.get("review_hint", "Review pause; do not auto-cut.")
            if not isinstance(pause_kind, str) or not pause_kind.strip():
                raise ValueError(f"Speech map pause {index} has invalid kind.")
            if not isinstance(review_hint, str) or not review_hint.strip():
                raise ValueError(f"Speech map pause {index} has invalid review hint.")
            silence_overlap = _finite_number(pause.get("silence_overlap_seconds", 0.0))
            if silence_overlap is None:
                raise ValueError(f"Speech map pause {index} has invalid silence overlap.")
            if (silence_overlap < 0
                    or silence_overlap > pause_end - pause_start + 0.05):
                raise ValueError(f"Speech map pause {index} has invalid silence overlap.")
            normalized_speech_pauses.append({
                "start": pause_start, "end": min(pause_end, duration),
                "kind": pause_kind.strip(),
                "silence_overlap_seconds": silence_overlap,
                "review_hint": review_hint.strip(),
            })
            previous_pause_end = pause_end

    normalized_cues = []
    seen_transcript_ids = set()
    for cue_index, cue in enumerate(cues, start=1):
        if not isinstance(cue, dict):
            raise ValueError("Transcript contains an invalid segment.")
        cue_id = cue.get("id", cue_index)
        if (isinstance(cue_id, bool)
                or not isinstance(cue_id, (int, str))
                or (isinstance(cue_id, int) and cue_id < 0)
                or (isinstance(cue_id, str) and not cue_id.strip())):
            raise ValueError("Transcript segment ID must be a non-negative integer or non-empty string.")
        id_key = (type(cue_id).__name__, cue_id)
        if id_key in seen_transcript_ids:
            raise ValueError("Transcript segment IDs must be unique.")
        seen_transcript_ids.add(id_key)
        start = _finite_number(cue.get("start"))
        end = _finite_number(cue.get("end"))
        if start is None or end is None:
            raise ValueError("Transcript contains an invalid segment.")
        cue_text = cue.get("text", "")
        if not isinstance(cue_text, str):
            raise ValueError("Transcript segment text must be a string.")
        text = cue_text.strip()
        if start < 0 or end <= start or end > duration + 0.05:
            raise ValueError("Transcript contains a segment outside the source duration.")
        normalized_cues.append({**cue, "start": start, "end": end, "text": text})

    plan_segments = []
    sequence_cursor = 0.0
    for index, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            raise ValueError(f"Scene {index} must be an object.")
        source_in = _finite_number(scene.get("start"))
        source_out = _finite_number(scene.get("end"))
        if source_in is None or source_out is None:
            raise ValueError(f"Scene {index} has invalid in/out points.")
        if source_in < 0 or source_out <= source_in or source_out > duration + 0.05:
            raise ValueError(f"Scene {index} has invalid timing.")
        expected_start = 0.0 if index == 1 else _finite_number(scenes[index - 2].get("end"))
        if expected_start is None or abs(source_in - expected_start) > 0.05:
            raise ValueError(f"Scene {index} creates a gap or overlap in the source timeline.")
        if index == len(scenes) and abs(source_out - duration) > 0.05:
            raise ValueError("Scene intervals do not cover the complete source duration.")
        overlapping = [
            cue for cue in normalized_cues
            if cue["start"] < source_out and cue["end"] > source_in
        ]
        segment_duration = source_out - source_in
        audio_silences = []
        if audio_data is not None and audio_data.get("has_audio", True):
            for silence in normalized_audio_silences:
                silence_start = max(source_in, silence["start"])
                silence_end = min(source_out, silence["end"])
                if silence_end > silence_start:
                    audio_silences.append({
                        "start": round(silence_start, 3),
                        "end": round(silence_end, 3),
                        "duration": round(silence_end - silence_start, 3),
                    })
        silence_duration = sum(item["duration"] for item in audio_silences)
        pause_review_candidates = []
        for silence in audio_silences:
            if silence["duration"] < silence_review_min:
                continue
            overlaps_speech = any(
                cue["start"] < silence["end"] and cue["end"] > silence["start"]
                for cue in normalized_cues
            )
            if not overlaps_speech:
                pause_review_candidates.append({
                    **silence,
                    "suggested_action": "REVIEW_POSSIBLE_TRIM",
                    "reason": "Detected silence outside Whisper transcript timing; verify audio and visual continuity before any trim.",
                    "requires_human_review": True,
                })
        speech_pauses = []
        for pause in normalized_speech_pauses:
            pause_start = max(source_in, pause["start"])
            pause_end = min(source_out, pause["end"])
            if pause_end > pause_start:
                speech_pauses.append({
                    "start": round(pause_start, 3),
                    "end": round(pause_end, 3),
                    "duration": round(pause_end - pause_start, 3),
                    "kind": pause["kind"],
                    "silence_overlap_seconds": round(
                        pause["silence_overlap_seconds"]
                        * (pause_end - pause_start) / (pause["end"] - pause["start"]), 3
                    ),
                    "review_hint": pause["review_hint"],
                    "silence_overlap_ratio": round(
                        (pause["silence_overlap_seconds"]
                         * (pause_end - pause_start) / (pause["end"] - pause["start"]))
                        / (pause_end - pause_start), 3
                    ),
                    "suggested_action": (
                        "REVIEW_POSSIBLE_TRIM"
                        if (pause_end - pause_start >= speech_pause_review_min
                            and ((pause["silence_overlap_seconds"]
                                  * (pause_end - pause_start) / (pause["end"] - pause["start"]))
                                 / (pause_end - pause_start)) >= silence_overlap_ratio)
                        else "KEEP_OR_REVIEW"
                    ),
                    "requires_human_review": True,
                })
        plan_segments.append({
            "segment": index,
            "source_in": round(source_in, 3),
            "source_out": round(source_out, 3),
            "duration": round(segment_duration, 3),
            "sequence_in": round(sequence_cursor, 3),
            "sequence_out": round(sequence_cursor + segment_duration, 3),
            "transcript_segment_ids": [cue.get("id", cue_index) for cue_index, cue in enumerate(overlapping, start=1)],
            "transcript_text": " ".join(cue["text"] for cue in overlapping if cue["text"]),
            "audio_silence_intervals": audio_silences,
            "audio_silence_duration": round(silence_duration, 3),
            "pause_review_candidates": pause_review_candidates,
            "speech_pause_candidates": speech_pauses,
            "decision": "REVIEW",
            "reason": "Visual scene boundary only; no automatic removal or cut decision is made.",
            "requires_human_review": True,
        })
        sequence_cursor += segment_duration

    all_pause_candidates = [
        candidate
        for segment in plan_segments
        for candidate in segment["pause_review_candidates"]
    ]
    all_speech_pauses = [
        pause for segment in plan_segments for pause in segment["speech_pause_candidates"]
    ]
    review_summary = {
        "scene_count": len(plan_segments),
        "segments_requiring_human_review": sum(
            1 for segment in plan_segments if segment["requires_human_review"]
        ),
        "possible_trim_candidate_count": len(all_pause_candidates),
        "possible_trim_candidate_duration_seconds": round(
            sum(candidate["duration"] for candidate in all_pause_candidates), 3
        ),
        "speech_pause_candidate_count": len(all_speech_pauses),
        "speech_pause_candidate_duration_seconds": round(
            sum(pause["duration"] for pause in all_speech_pauses), 3
        ),
        "automatic_cuts_applied": 0,
        "source_coverage_preserved": True,
    }

    return {
        "schema_version": 1,
        "source_file": scenes_data.get("source_file") or transcript_data.get("source_file"),
        "source_duration": round(duration, 3),
        "sequence_duration": round(sequence_cursor, 3),
        "decision_policy": "Conservative: preserve all source intervals; silence-based trim candidates are advisory and require human review.",
        "silence_review_min_seconds": silence_review_min,
        "audio_analysis_included": audio_data is not None,
        "speech_map_included": speech_map_data is not None,
        "review_summary": review_summary,
        "segments": plan_segments,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenes", type=Path, required=True)
    parser.add_argument("--transcript", type=Path, required=True)
    parser.add_argument("--audio", type=Path)
    parser.add_argument("--speech-map", type=Path,
                        help="Optional transcript-aligned speech/pause map JSON")
    parser.add_argument("--speech-pause-review-min", type=float, default=0.6)
    parser.add_argument("--silence-overlap-ratio", type=float, default=0.5)
    parser.add_argument("--silence-review-min", type=float, default=0.6,
                        help="Minimum silence duration to flag for manual trim review (default: 0.6s)")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    try:
        audio_data = load_json(args.audio) if args.audio else None
        speech_map_data = load_json(args.speech_map) if args.speech_map else None
        plan = build_edit_plan(load_json(args.scenes), load_json(args.transcript), audio_data,
                               args.silence_review_min, speech_map_data,
                               args.speech_pause_review_min, args.silence_overlap_ratio)
    except (ValueError, TypeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Edit plan: {args.output}")
    summary = plan["review_summary"]
    print(f"Segments: {summary['scene_count']}; possible trim candidates: {summary['possible_trim_candidate_count']} "
          f"({summary['possible_trim_candidate_duration_seconds']:.3f}s); no automatic cuts applied.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
