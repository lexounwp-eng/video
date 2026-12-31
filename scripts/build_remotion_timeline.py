#!/usr/bin/env python3
"""Export a source-preserving scene timeline as Remotion input props."""

from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path

from validate_subtitles import parse_srt


def finite_number(value, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number.")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{label} must be finite.")
    return number


def build_props(plan: dict, source: Path, fps: int = 50,
                width: int = 1080, height: int = 1920,
                reference_review: dict | None = None,
                visual_style: dict | None = None,
                reference_motion: dict | None = None,
                subtitle_cues: list[dict] | None = None) -> dict:
    if not isinstance(plan, dict):
        raise ValueError("Edit plan must be a JSON object.")
    if not source.is_file():
        raise ValueError(f"Source video does not exist: {source}")
    if isinstance(fps, bool) or not isinstance(fps, int) or not 1 <= fps <= 120:
        raise ValueError("FPS must be an integer between 1 and 120.")
    for label, value in (("width", width), ("height", height)):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0 or value % 2:
            raise ValueError(f"{label} must be a positive even integer.")

    duration = finite_number(plan.get("source_duration"), "Source duration")
    segments = plan.get("segments")
    if duration <= 0 or not isinstance(segments, list) or not segments:
        raise ValueError("Edit plan must contain a positive duration and non-empty segments.")

    reference_by_scene = {}
    reference_benchmark = {}
    if reference_review is not None:
        if not isinstance(reference_review, dict) or not isinstance(reference_review.get("scenes"), list):
            raise ValueError("Reference review must contain a scenes list.")
        summary = reference_review.get("summary", {})
        if not isinstance(summary, dict):
            raise ValueError("Reference review summary must be an object.")
        benchmark = summary.get("reference_shot_duration_benchmark", {})
        if not isinstance(benchmark, dict):
            raise ValueError("Reference shot-duration benchmark must be an object.")
        for key in ("q1_seconds", "median_seconds", "q3_seconds"):
            value = benchmark.get(key)
            if value is not None:
                value = finite_number(value, f"Reference {key}")
                if value <= 0:
                    raise ValueError(f"Reference {key} must be positive.")
                reference_benchmark[key] = value
        known = [reference_benchmark.get(k) for k in ("q1_seconds", "median_seconds", "q3_seconds")]
        known = [v for v in known if v is not None]
        if known != sorted(known):
            raise ValueError("Reference shot-duration benchmarks must be ordered q1, median, q3.")
        for row in reference_review["scenes"]:
            if not isinstance(row, dict):
                raise ValueError("Reference review contains an invalid scene row.")
            scene_id = row.get("source_scene")
            if isinstance(scene_id, bool) or not isinstance(scene_id, int) or scene_id < 1 or scene_id in reference_by_scene:
                raise ValueError("Reference review contains an invalid or duplicate source scene.")
            candidates = row.get("closest_reference_scenes", [])
            if not isinstance(candidates, list):
                raise ValueError(f"Reference candidates for source scene {scene_id} must be a list.")
            match = candidates[0] if candidates else None
            if match is not None:
                if not isinstance(match, dict):
                    raise ValueError(f"Reference match for source scene {scene_id} must be an object.")
                ref_scene = match.get("reference_scene")
                if isinstance(ref_scene, bool) or not isinstance(ref_scene, int) or ref_scene < 1:
                    raise ValueError(f"Reference match for source scene {scene_id} has an invalid scene ID.")
                similarity = match.get("visual_similarity")
                if similarity is not None:
                    similarity = finite_number(similarity, f"Reference similarity for source scene {scene_id}")
                    if not 0 <= similarity <= 1:
                        raise ValueError(f"Reference similarity for source scene {scene_id} must be between 0 and 1.")
                timestamp = finite_number(match.get("reference_timestamp"), f"Reference timestamp for source scene {scene_id}")
                if timestamp < 0:
                    raise ValueError(f"Reference timestamp for source scene {scene_id} cannot be negative.")
            else:
                ref_scene, similarity, timestamp = None, None, None
            pacing = row.get("pacing_category")
            hint = row.get("pacing_review_hint", "")
            if pacing is not None and (not isinstance(pacing, str) or not pacing.strip()):
                raise ValueError(f"Pacing category for source scene {scene_id} is invalid.")
            if not isinstance(hint, str):
                raise ValueError(f"Pacing review hint for source scene {scene_id} must be a string.")
            raw_pauses = row.get("speech_pause_candidates", [])
            raw_silences = row.get("audio_silence_intervals", [])
            if not isinstance(raw_pauses, list) or not isinstance(raw_silences, list):
                raise ValueError(f"Review timing cues for source scene {scene_id} must be lists.")
            cues = []
            for cue_type, items in (("speech_pause", raw_pauses), ("audio_silence", raw_silences)):
                previous_end = -1.0
                for cue in items:
                    if not isinstance(cue, dict):
                        raise ValueError(f"Review cue for source scene {scene_id} must be an object.")
                    cue_start = finite_number(cue.get("start"), f"{cue_type} start")
                    cue_end = finite_number(cue.get("end"), f"{cue_type} end")
                    if cue_start < 0 or cue_end <= cue_start or cue_start < previous_end - 0.001:
                        raise ValueError(f"Review cue for source scene {scene_id} has invalid timing.")
                    previous_end = cue_end
                    cues.append({
                        "type": cue_type,
                        "startSeconds": round(cue_start, 3),
                        "endSeconds": round(cue_end, 3),
                        "durationSeconds": round(cue_end - cue_start, 3),
                        "suggestedAction": cue.get("suggested_action", "REVIEW"),
                        "requiresHumanReview": True,
                    })
            priority_score = row.get("review_priority_score", 0)
            priority_score = finite_number(priority_score, f"Review priority score for source scene {scene_id}")
            if not 0 <= priority_score <= 100:
                raise ValueError(f"Review priority score for source scene {scene_id} must be between 0 and 100.")
            priority_level = row.get("review_priority_level", "low")
            if priority_level not in {"low", "medium", "high"}:
                raise ValueError(f"Review priority level for source scene {scene_id} is invalid.")
            priority_reasons = row.get("review_priority_reasons", [])
            if (not isinstance(priority_reasons, list)
                    or any(not isinstance(reason, str) or not reason.strip() for reason in priority_reasons)):
                raise ValueError(f"Review priority reasons for source scene {scene_id} must be non-empty strings.")
            reference_by_scene[scene_id] = {
                "reviewPriorityScore": round(priority_score, 1),
                "reviewPriorityLevel": priority_level,
                "reviewPriorityReasons": priority_reasons,
                "referenceScene": ref_scene,
                "referenceSimilarity": similarity,
                "referenceTimestampSeconds": timestamp,
                "pacingCategory": pacing,
                "pacingHint": hint,
                "referenceShotDurationQ1Seconds": reference_benchmark.get("q1_seconds"),
                "referenceShotDurationMedianSeconds": reference_benchmark.get("median_seconds"),
                "referenceShotDurationQ3Seconds": reference_benchmark.get("q3_seconds"),
                "reviewCues": cues,
            }


    color_by_scene = {}
    if visual_style is not None:
        if not isinstance(visual_style, dict) or not isinstance(visual_style.get("matches"), list):
            raise ValueError("Visual-style report must contain a matches list.")
        for row in visual_style["matches"]:
            if not isinstance(row, dict):
                raise ValueError("Visual-style report contains an invalid scene row.")
            scene_id = row.get("source_scene")
            if (isinstance(scene_id, bool) or not isinstance(scene_id, int)
                    or scene_id < 1 or scene_id in color_by_scene):
                raise ValueError("Visual-style report contains an invalid or duplicate source scene.")
            match = row.get("color_match")
            if match is None:
                color_by_scene[scene_id] = None
                continue
            if not isinstance(match, dict):
                raise ValueError(f"Color match for source scene {scene_id} must be an object.")
            similarity = finite_number(match.get("visual_similarity"), "Color-match similarity")
            brightness = finite_number(match.get("brightness"), "Color-match brightness")
            saturation = finite_number(match.get("saturation"), "Color-match saturation")
            warmth_delta = finite_number(match.get("warmth_delta"), "Color-match warmth delta")
            if (not 0 <= similarity <= 1 or not 0.8 <= brightness <= 1.25
                    or not 0.7 <= saturation <= 1.3 or not -0.25 <= warmth_delta <= 0.25
                    or not isinstance(match.get("applicable"), bool)):
                raise ValueError(f"Color match for source scene {scene_id} is outside safe limits.")
            color_by_scene[scene_id] = (
                {"brightness": brightness, "saturation": saturation,
                 "warmthDelta": warmth_delta, "visualSimilarity": similarity,
                 "requiresHumanReview": True}
                if match["applicable"] and similarity >= 0.5 else None
            )

    text_tracks = []
    if reference_motion is not None:
        visual = reference_motion.get("visual") if isinstance(reference_motion, dict) else None
        if not isinstance(visual, dict) or not isinstance(visual.get("text_motion_tracks"), list):
            raise ValueError("Reference-motion report must contain visual.text_motion_tracks.")
        for track in visual["text_motion_tracks"]:
            if not isinstance(track, dict):
                raise ValueError("Reference-motion report contains an invalid text track.")
            first_seen = finite_number(track.get("first_seen_seconds"), "Text track start")
            last_seen = finite_number(track.get("last_seen_seconds"), "Text track end")
            x = finite_number(track.get("last_x"), "Text track horizontal position")
            y = finite_number(track.get("last_y"), "Text track vertical position")
            width_ratio = finite_number(track.get("width_ratio"), "Text track width")
            height_ratio = finite_number(track.get("height_ratio"), "Text track height")
            confidence = finite_number(track.get("average_ocr_confidence"), "Text OCR confidence")
            samples = track.get("samples")
            motion = track.get("estimated_motion")
            if (first_seen < 0 or last_seen < first_seen or not 0 <= x <= 1 or not 0 <= y <= 1
                    or not 0 < width_ratio <= 1 or not 0 < height_ratio <= 1
                    or not 0 <= confidence <= 100 or isinstance(samples, bool)
                    or not isinstance(samples, int) or samples < 1
                    or motion not in {"moves_up", "moves_down", "mostly_static"}):
                raise ValueError("Reference-motion text track contains invalid geometry or timing.")
            if samples >= 2 and confidence >= 50:
                text_tracks.append({
                    "startSeconds": round(first_seen, 3),
                    "endSeconds": round(last_seen, 3),
                    "x": round(x, 4), "y": round(y, 4),
                    "widthRatio": round(width_ratio, 4),
                    "heightRatio": round(height_ratio, 4),
                    "motion": motion,
                    **({"textColor": track["text_color"].upper()}
                       if isinstance(track.get("text_color"), str)
                       and re.fullmatch(r"#[0-9A-Fa-f]{6}", track["text_color"])
                       else {}),
                    "confidence": round(confidence, 1),
                    "samples": samples,
                    "requiresHumanReview": True,
                })

    clips = []
    sequence_cursor = 0.0
    source_cursor = 0.0
    for index, segment in enumerate(segments, start=1):
        if not isinstance(segment, dict):
            raise ValueError(f"Segment {index} must be an object.")
        source_in = finite_number(segment.get("source_in"), f"Segment {index} source_in")
        source_out = finite_number(segment.get("source_out"), f"Segment {index} source_out")
        sequence_in = finite_number(segment.get("sequence_in"), f"Segment {index} sequence_in")
        sequence_out = finite_number(segment.get("sequence_out"), f"Segment {index} sequence_out")
        if source_in < 0 or source_out <= source_in or source_out > duration + 0.05:
            raise ValueError(f"Segment {index} has source timing outside the source duration.")
        if abs(source_in - source_cursor) > 0.05:
            raise ValueError(f"Segment {index} breaks source coverage; refusing to omit footage.")
        if abs(sequence_in - sequence_cursor) > 0.05:
            raise ValueError(f"Segment {index} has a gap or overlap in the output sequence.")
        source_length = source_out - source_in
        sequence_length = sequence_out - sequence_in
        if abs(source_length - sequence_length) > 0.05:
            raise ValueError(f"Segment {index} changes playback duration; only source-preserving timelines are accepted.")
        start_frame = round(source_in * fps)
        end_frame = round(source_out * fps)
        sequence_frame = round(sequence_in * fps)
        frame_length = end_frame - start_frame
        if frame_length < 1:
            raise ValueError(f"Segment {index} is shorter than one output frame.")
        transcript = segment.get("transcript_text", "")
        if not isinstance(transcript, str):
            raise ValueError(f"Segment {index} transcript_text must be a string.")
        reference_data = reference_by_scene.get(index, {})
        color_adjustment = color_by_scene.get(index)
        text_style = None
        reference_timestamp = reference_data.get("referenceTimestampSeconds")
        if reference_timestamp is not None and text_tracks:
            nearest_track = min(
                text_tracks,
                key=lambda track: max(
                    track["startSeconds"] - reference_timestamp,
                    reference_timestamp - track["endSeconds"], 0
                ),
            )
            distance = max(
                nearest_track["startSeconds"] - reference_timestamp,
                reference_timestamp - nearest_track["endSeconds"], 0
            )
            if distance <= 1.5:
                text_style = nearest_track
        for cue in reference_data.get("reviewCues", []):
            if (cue["startSeconds"] < source_in - 0.05
                    or cue["endSeconds"] > source_out + 0.05):
                raise ValueError(f"Review cue in segment {index} falls outside its source interval.")

        captions = []
        for cue_index, cue in enumerate(subtitle_cues or [], start=1):
            if not isinstance(cue, dict):
                raise ValueError(f"Subtitle cue {cue_index} must be an object.")
            cue_start = finite_number(cue.get("start"), f"Subtitle cue {cue_index} start")
            cue_end = finite_number(cue.get("end"), f"Subtitle cue {cue_index} end")
            cue_text = cue.get("text")
            if cue_start < 0 or cue_end <= cue_start or not isinstance(cue_text, str) or not cue_text.strip():
                raise ValueError(f"Subtitle cue {cue_index} has invalid timing or text.")
            overlap_start = max(cue_start, source_in)
            overlap_end = min(cue_end, source_out)
            if overlap_end <= overlap_start:
                continue
            local_start = round((overlap_start - source_in) * fps)
            local_end = round((overlap_end - source_in) * fps)
            if local_end <= local_start:
                continue
            captions.append({
                "startFrame": local_start,
                "durationInFrames": local_end - local_start,
                "text": cue_text.strip(),
                "style": text_style or {
                    "x": 0.5, "y": 0.86, "widthRatio": 0.9,
                    "heightRatio": 0.08, "motion": "mostly_static",
                    "requiresHumanReview": True,
                },
            })
        clips.append({
            "id": index,
            "sequenceInFrame": sequence_frame,
            "durationInFrames": frame_length,
            "sourceInFrame": start_frame,
            "sourceOutFrame": end_frame,
            "sourceInSeconds": round(source_in, 3),
            "sourceOutSeconds": round(source_out, 3),
            "transcriptText": transcript,
            "captions": captions,
            **({"colorAdjustment": color_adjustment} if color_adjustment is not None else {}),
            **({"referenceTextStyle": text_style} if text_style is not None else {}),
            **reference_data,
        })
        source_cursor = source_out
        sequence_cursor = sequence_out

    if abs(source_cursor - duration) > 0.05:
        raise ValueError("Timeline does not preserve the complete source duration.")
    duration_frames = round(sequence_cursor * fps)
    if duration_frames < 1:
        raise ValueError("Timeline duration is shorter than one output frame.")

    return {
        "schemaVersion": 1,
        "sourcePath": str(source.resolve()),
        "fps": fps,
        "width": width,
        "height": height,
        "durationInFrames": duration_frames,
        "sourceDurationSeconds": round(duration, 3),
        "preservesAllSourceFootage": True,
        "automaticCutsApplied": 0,
        "clips": clips,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--fps", type=int, default=50)
    parser.add_argument("--width", type=int, default=1080)
    parser.add_argument("--height", type=int, default=1920)
    parser.add_argument("--reference-review", type=Path,
                        help="Optional consolidated source/reference review JSON")
    parser.add_argument("--visual-style", type=Path,
                        help="Optional visual-style comparison JSON for conservative per-scene color matching")
    parser.add_argument("--reference-motion", type=Path,
                        help="Optional OCR text geometry and motion analysis from the reference video")
    parser.add_argument("--subtitles", type=Path,
                        help="Optional timed SRT captions for editable Remotion text overlays")
    args = parser.parse_args()
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
        review = (json.loads(args.reference_review.read_text(encoding="utf-8-sig"))
                  if args.reference_review else None)
        visual_style = (json.loads(args.visual_style.read_text(encoding="utf-8-sig"))
                        if args.visual_style else None)
        reference_motion = (json.loads(args.reference_motion.read_text(encoding="utf-8-sig"))
                            if args.reference_motion else None)
        subtitle_cues = (parse_srt(args.subtitles.read_text(encoding="utf-8-sig"))
                         if args.subtitles else None)
        props = build_props(plan, args.input.resolve(), args.fps, args.width,
                            args.height, review, visual_style, reference_motion, subtitle_cues)
        output = args.output.resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(props, ensure_ascii=False, indent=2), encoding="utf-8")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(str(exc))
        return 2
    print(f"Remotion timeline props: {output}")
    print(f"Scenes: {len(props['clips'])}; duration: {props['sourceDurationSeconds']:.2f}s; source footage preserved.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
