#!/usr/bin/env python3
"""Build a conservative, review-required edit plan from scenes and transcript."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def load_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read valid JSON from {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return data


def build_edit_plan(scenes_data: dict, transcript_data: dict, audio_data: dict | None = None) -> dict:
    duration = float(scenes_data.get("duration_seconds", 0))
    scenes = scenes_data.get("scenes", [])
    cues = transcript_data.get("segments", [])
    if duration <= 0 or not isinstance(scenes, list) or not scenes:
        raise ValueError("Scene report must contain a positive duration and at least one scene.")

    normalized_cues = []
    for cue in cues:
        try:
            start = float(cue["start"])
            end = float(cue["end"])
            text = str(cue.get("text", "")).strip()
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Transcript contains an invalid segment.") from exc
        if start < 0 or end <= start or end > duration + 0.05:
            raise ValueError("Transcript contains a segment outside the source duration.")
        normalized_cues.append({**cue, "start": start, "end": end, "text": text})

    plan_segments = []
    sequence_cursor = 0.0
    for index, scene in enumerate(scenes, start=1):
        try:
            source_in = float(scene["start"])
            source_out = float(scene["end"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Scene {index} has invalid in/out points.") from exc
        if source_in < 0 or source_out <= source_in or source_out > duration + 0.05:
            raise ValueError(f"Scene {index} has invalid timing.")
        overlapping = [
            cue for cue in normalized_cues
            if cue["start"] < source_out and cue["end"] > source_in
        ]
        segment_duration = source_out - source_in
        audio_silences = []
        if audio_data and audio_data.get("has_audio", True):
            for silence in audio_data.get("silence_intervals", []):
                silence_start = max(source_in, float(silence["start"]))
                silence_end = min(source_out, float(silence["end"]))
                if silence_end > silence_start:
                    audio_silences.append({
                        "start": round(silence_start, 3),
                        "end": round(silence_end, 3),
                        "duration": round(silence_end - silence_start, 3),
                    })
        silence_duration = sum(item["duration"] for item in audio_silences)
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
            "decision": "REVIEW",
            "reason": "Visual scene boundary only; no automatic removal or cut decision is made.",
            "requires_human_review": True,
        })
        sequence_cursor += segment_duration

    return {
        "schema_version": 1,
        "source_file": scenes_data.get("source_file") or transcript_data.get("source_file"),
        "source_duration": round(duration, 3),
        "sequence_duration": round(sequence_cursor, 3),
        "decision_policy": "Conservative: preserve all source intervals; require human review.",
        "audio_analysis_included": audio_data is not None,
        "segments": plan_segments,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenes", type=Path, required=True)
    parser.add_argument("--transcript", type=Path, required=True)
    parser.add_argument("--audio", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    try:
        audio_data = load_json(args.audio) if args.audio else None
        plan = build_edit_plan(load_json(args.scenes), load_json(args.transcript), audio_data)
    except (ValueError, TypeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Edit plan: {args.output}")
    print(f"Segments: {len(plan['segments'])}; human review required for every segment.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
