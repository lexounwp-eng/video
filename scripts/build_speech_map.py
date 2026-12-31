#!/usr/bin/env python3
"""Build a transcript-aligned speech/pause review map from Whisper and FFmpeg reports."""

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


def read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read JSON file {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object in {path}.")
    return data


def build_speech_map(transcript: dict, audio: dict, duration: float,
                     merge_gap: float = 0.25, pause_min: float = 0.3) -> dict:
    duration = _finite_number(duration)
    merge_gap = _finite_number(merge_gap)
    pause_min = _finite_number(pause_min)
    if duration is None or duration <= 0:
        raise ValueError("Duration must be finite and positive.")
    if merge_gap is None or merge_gap < 0:
        raise ValueError("merge_gap must be finite and non-negative.")
    if pause_min is None or pause_min <= 0:
        raise ValueError("pause_min must be finite and positive.")
    if not isinstance(transcript, dict):
        raise ValueError("Transcript report must be a JSON object.")
    if not isinstance(audio, dict):
        raise ValueError("Audio report must be a JSON object.")
    cues = transcript.get("segments")
    if not isinstance(cues, list):
        raise ValueError("Transcript must contain a segments list.")
    has_audio = audio.get("has_audio", True)
    if not isinstance(has_audio, bool):
        raise ValueError("Audio report has_audio must be a boolean.")
    audio_duration = audio.get("duration_seconds")
    if audio_duration is not None:
        audio_duration = _finite_number(audio_duration)
        if audio_duration is None:
            raise ValueError("Audio report duration is invalid.")
        if abs(audio_duration - duration) > 0.1:
            raise ValueError("Audio report duration does not match source duration.")
    if not isinstance(audio.get("silence_intervals", []), list):
        raise ValueError("Audio silence_intervals must be a list.")

    normalized = []
    seen_cue_ids = set()
    for index, cue in enumerate(cues, start=1):
        if not isinstance(cue, dict):
            raise ValueError(f"Transcript cue {index} must be an object.")
        cue_id = cue.get("id", index)
        if (isinstance(cue_id, bool)
                or not isinstance(cue_id, (int, str))
                or (isinstance(cue_id, int) and cue_id < 0)
                or (isinstance(cue_id, str) and not cue_id.strip())):
            raise ValueError(f"Transcript cue {index} has an invalid segment ID.")
        id_key = (type(cue_id).__name__, cue_id)
        if id_key in seen_cue_ids:
            raise ValueError("Transcript segment IDs must be unique.")
        seen_cue_ids.add(id_key)
        start = _finite_number(cue.get("start"))
        end = _finite_number(cue.get("end"))
        if start is None or end is None:
            raise ValueError(f"Transcript cue {index} has invalid timing.")
        if start < 0 or end <= start or end > duration + 0.05:
            raise ValueError(f"Transcript cue {index} is outside source duration.")
        cue_text = cue.get("text", "")
        if not isinstance(cue_text, str):
            raise ValueError(f"Transcript cue {index} has invalid text; expected a string.")
        normalized.append({"start": max(0.0, start), "end": min(duration, end),
                           "text": cue_text.strip(), "id": cue_id})
    normalized.sort(key=lambda item: (item["start"], item["end"]))

    speech = []
    for cue in normalized:
        if speech and cue["start"] <= speech[-1]["end"] + merge_gap:
            speech[-1]["end"] = max(speech[-1]["end"], cue["end"])
            speech[-1]["cue_ids"].append(cue["id"])
            speech[-1]["text"] = " ".join(filter(None, [speech[-1]["text"], cue["text"]]))
        else:
            speech.append({"start": cue["start"], "end": cue["end"],
                           "cue_ids": [cue["id"]], "text": cue["text"]})

    pauses = []
    cursor = 0.0
    for interval in speech:
        gap = interval["start"] - cursor
        if gap >= pause_min:
            pauses.append({"start": round(cursor, 3), "end": round(interval["start"], 3),
                           "duration": round(gap, 3), "kind": "leading" if cursor == 0 else "between_cues"})
        cursor = max(cursor, interval["end"])
    if duration - cursor >= pause_min:
        pauses.append({"start": round(cursor, 3), "end": round(duration, 3),
                       "duration": round(duration - cursor, 3), "kind": "trailing"})

    silence_intervals = audio.get("silence_intervals", [])
    if not has_audio and silence_intervals:
        raise ValueError("Audio-free reports must not contain silence intervals.")
    normalized_silences = []
    previous_end = 0.0
    for index, item in enumerate(silence_intervals, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Audio silence interval {index} must be an object.")
        start = _finite_number(item.get("start"))
        end = _finite_number(item.get("end"))
        if start is None or end is None:
            raise ValueError(f"Audio silence interval {index} has invalid timing.")
        if (start < 0 or start < previous_end - 0.001
                or end <= start or end > duration + 0.05):
            raise ValueError(f"Audio silence interval {index} has invalid or overlapping timing.")
        clipped_start = min(start, duration)
        clipped_end = min(end, duration)
        if clipped_end > clipped_start:
            normalized_silences.append((clipped_start, clipped_end))
        previous_end = end

    for pause in pauses:
        overlaps = []
        for start, end in normalized_silences:
            left, right = max(start, pause["start"]), min(end, pause["end"])
            if right > left:
                overlaps.append({"start": round(left, 3), "end": round(right, 3),
                                 "duration": round(right - left, 3)})
        pause["detected_audio_silence"] = overlaps
        pause["silence_overlap_seconds"] = round(sum(x["duration"] for x in overlaps), 3)
        pause["review_hint"] = "Check whether this pause is intentional; do not auto-cut."

    return {
        "schema_version": 1,
        "source_file": transcript.get("source_file"),
        "duration_seconds": round(duration, 3),
        "has_audio": has_audio,
        "method": "Whisper timestamp intervals aligned with FFmpeg silence detection; not a neural VAD.",
        "speech_intervals": [
            {"start": round(x["start"], 3), "end": round(x["end"], 3),
             "duration": round(x["end"] - x["start"], 3),
             "transcript_cue_ids": x["cue_ids"], "text": x["text"]}
            for x in speech
        ],
        "pause_candidates": pauses,
        "speech_coverage_seconds": round(sum(x["end"] - x["start"] for x in speech), 3),
        "pause_candidate_count": len(pauses),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transcript", type=Path, required=True)
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--duration", type=float, required=True)
    parser.add_argument("--merge-gap", type=float, default=0.25)
    parser.add_argument("--pause-min", type=float, default=0.3)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = build_speech_map(read_json(args.transcript), read_json(args.audio),
                                  args.duration, args.merge_gap, args.pause_min)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"Speech/pause review map: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
