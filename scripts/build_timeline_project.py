#!/usr/bin/env python3
"""Build a versioned, frame-accurate internal review timeline project."""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path


def _number(value: object, message: str) -> float:
    if isinstance(value, bool):
        raise ValueError(message)
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(message) from exc
    if not math.isfinite(result):
        raise ValueError(message)
    return result


def _frame(seconds: object, rate: Fraction, message: str) -> int:
    value = _number(seconds, message)
    if value < 0:
        raise ValueError(message)
    try:
        return int(math.floor(value * rate.numerator / rate.denominator + 0.5))
    except (OverflowError, ValueError) as exc:
        raise ValueError(message) from exc


def probe(source: Path) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(source)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode:
        raise ValueError(result.stderr.strip() or "ffprobe could not inspect the source.")
    try:
        payload = json.loads(result.stdout)
        streams = payload["streams"]
        video = next(s for s in streams if s.get("codec_type") == "video"
                     and not (s.get("disposition") or {}).get("attached_pic", 0))
        audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
        rate_text = video.get("avg_frame_rate")
        if not rate_text or rate_text == "0/0":
            rate_text = video.get("r_frame_rate")
        rate = Fraction(rate_text)
        if rate <= 0 or rate > 120:
            raise ValueError("Unsupported source frame rate.")
        duration_value = video.get("duration")
        if not duration_value or duration_value == "N/A":
            duration_value = payload.get("format", {}).get("duration")
        duration = _number(duration_value, "Source duration is missing or invalid.")
        width, height = int(video["width"]), int(video["height"])
        if duration <= 0 or width <= 0 or height <= 0:
            raise ValueError("Source media dimensions or duration are invalid.")
        return {
            "rate": rate, "duration": duration, "width": width, "height": height,
            "has_audio": audio is not None,
            "audio_channels": int(audio.get("channels", 2)) if audio else 0,
            "audio_sample_rate": int(audio.get("sample_rate", 48000)) if audio else 0,
        }
    except (KeyError, StopIteration, TypeError, ZeroDivisionError, ValueError) as exc:
        raise ValueError(f"Could not read source media metadata: {exc}") from exc


def parse_srt(path: Path, rate: Fraction, duration_frames: int) -> list[dict]:
    if not path.is_file():
        return []
    content = path.read_text(encoding="utf-8-sig")
    cues = []
    blocks = content.replace("\r\n", "\n").replace("\r", "\n").strip().split("\n\n")
    for index, block in enumerate(blocks, 1):
        lines = [line.strip("\ufeff") for line in block.split("\n") if line.strip()]
        timing_index = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if timing_index is None:
            continue
        left, right = [part.strip().split()[0] for part in lines[timing_index].split("-->", 1)]
        def timestamp(value: str) -> float:
            parts = value.replace(",", ".").split(":")
            if len(parts) != 3:
                raise ValueError(f"Subtitle cue {index} has invalid timecode.")
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        start = _frame(timestamp(left), rate, f"Subtitle cue {index} has invalid start.")
        end = _frame(timestamp(right), rate, f"Subtitle cue {index} has invalid end.")
        if end <= start or end > duration_frames:
            raise ValueError(f"Subtitle cue {index} is outside the source duration.")
        text = "\n".join(lines[timing_index + 1:]).strip()
        if text:
            cues.append({
                "id": f"subtitle-{index:04d}",
                "source_in_frame": start, "source_out_frame": end,
                "timeline_in_frame": start, "timeline_out_frame": end,
                "text": text, "language": "fa",
                "requires_human_review": True,
            })
    return cues


def build_timeline_project(plan: dict, source: Path, media: dict,
                           subtitles: list[dict] | None = None) -> dict:
    if not isinstance(plan, dict) or not isinstance(plan.get("segments"), list) or not plan["segments"]:
        raise ValueError("Edit plan must contain a non-empty segments list.")
    rate = media.get("rate")
    if not isinstance(rate, Fraction) or rate <= 0:
        raise ValueError("A valid rational frame rate is required.")
    duration = _number(media.get("duration"), "Source duration is invalid.")
    duration_frames = _frame(duration, rate, "Source duration is invalid.")
    plan_duration = _number(plan.get("source_duration"), "Edit plan duration is invalid.")
    if _frame(plan_duration, rate, "Edit plan duration is invalid.") != duration_frames:
        raise ValueError("Edit plan duration does not match source duration at frame precision.")
    video_clips, audio_clips, markers = [], [], []
    source_cursor = timeline_cursor = 0
    for index, segment in enumerate(plan["segments"], 1):
        if not isinstance(segment, dict):
            raise ValueError(f"Edit plan segment {index} is invalid.")
        if segment.get("decision") != "REVIEW" or segment.get("requires_human_review") is not True:
            raise ValueError(f"Edit plan segment {index} must require human review.")
        start = _frame(segment.get("source_in"), rate, f"Segment {index} has invalid source in.")
        end = _frame(segment.get("source_out"), rate, f"Segment {index} has invalid source out.")
        if start != source_cursor or end <= start or end > duration_frames:
            raise ValueError(f"Segment {index} has a gap, overlap, or invalid source range.")
        length = end - start
        base = {
            "id": f"scene-{index:04d}", "source_ref": "source-1",
            "source_in_frame": start, "source_out_frame": end,
            "timeline_in_frame": timeline_cursor, "timeline_out_frame": timeline_cursor + length,
            "duration_frames": length, "decision": "REVIEW",
            "requires_human_review": True, "review_status": "pending",
            "reviewed_at": None, "review_note": "", "applied": False,
        }
        video_clips.append({**base, "track": "V1", "role": "picture"})
        if media.get("has_audio"):
            audio_clips.append({
                **base, "id": f"source-audio-{index:04d}", "track": "A1",
                "role": "original_audio", "linked_video_id": base["id"],
                "gain_db": 0.0, "fade_in_frames": 0, "fade_out_frames": 0,
            })
        for pause_index, pause in enumerate(segment.get("speech_pause_candidates", []), 1):
            if not isinstance(pause, dict):
                continue
            pause_start = _frame(pause.get("start"), rate, "Pause marker start is invalid.")
            pause_end = _frame(pause.get("end"), rate, "Pause marker end is invalid.")
            if pause_start < start or pause_end > end or pause_end <= pause_start:
                raise ValueError(f"Pause marker in segment {index} is outside its scene.")
            markers.append({
                "id": f"pause-{index:04d}-{pause_index:02d}", "track": "M1",
                "timeline_in_frame": timeline_cursor + pause_start - start,
                "timeline_out_frame": timeline_cursor + pause_end - start,
                "label": "بازبینی مکث گفتار",
                "note": str(pause.get("review_hint", "بررسی دستی؛ برش خودکار انجام نمی‌شود.")),
                "requires_human_review": True, "applied": False,
            })
        source_cursor, timeline_cursor = end, timeline_cursor + length
    if source_cursor != duration_frames or timeline_cursor != duration_frames:
        raise ValueError("Timeline must preserve complete source coverage.")
    subtitle_items = subtitles or []
    if not isinstance(subtitle_items, list):
        raise ValueError("Subtitle cues must be a list.")
    for cue in subtitle_items:
        if not isinstance(cue, dict):
            raise ValueError("Subtitle cue must be an object.")
        cue_start = cue.get("timeline_in_frame")
        cue_end = cue.get("timeline_out_frame")
        if (isinstance(cue_start, bool) or not isinstance(cue_start, int)
                or isinstance(cue_end, bool) or not isinstance(cue_end, int)
                or cue_start < 0 or cue_end <= cue_start or cue_end > duration_frames
                or not isinstance(cue.get("text"), str)):
            raise ValueError("Subtitle cue contains invalid timeline timing or text.")
    return {
        "schema": "kaveh-video-timeline",
        "schema_version": 1,
        "project": {
            "name": f"{source.stem} - Kaveh Video Studio",
            "source_file": source.name,
            "source_uri": source.resolve().as_uri(),
            "duration_frames": duration_frames,
            "frame_rate": {"numerator": rate.numerator, "denominator": rate.denominator},
            "width": int(media["width"]), "height": int(media["height"]),
            "audio": {
                "present": bool(media.get("has_audio")),
                "channels": int(media.get("audio_channels", 0)),
                "sample_rate": int(media.get("audio_sample_rate", 0)),
            },
        },
        "sources": [{
            "id": "source-1", "path": str(source.resolve()),
            "kind": "video", "has_audio": bool(media.get("has_audio")),
        }],
        "tracks": [
            {"id": "V1", "type": "video", "name": "تصویر اصلی", "clips": video_clips},
            {"id": "A1", "type": "audio", "name": "صدای اصلی", "clips": audio_clips},
            {"id": "T1", "type": "subtitle", "name": "زیرنویس فارسی", "clips": subtitle_items},
            {"id": "M1", "type": "marker", "name": "نشانگرهای بازبینی", "clips": markers},
            {"id": "T2", "type": "graphics", "name": "موشن و نوشته‌های متحرک", "clips": []},
            {"id": "A2", "type": "audio", "name": "موسیقی و طراحی صدا", "clips": []},
        ],
        "editorial_policy": {
            "automatic_cuts_applied": 0,
            "source_coverage_preserved": True,
            "human_approval_required": True,
            "note": "این تایم‌لاین قابل بازبینی و توسعه است؛ هیچ برش پیشنهادی بدون تأیید انسانی اعمال نشده است.",
        },
    }




def move_timeline_clip(project: dict, clip_id: str, direction: str) -> dict:
    """Move one complete V1 scene non-destructively and keep linked tracks aligned."""
    if not isinstance(project, dict) or project.get("schema") != "kaveh-video-timeline" or project.get("schema_version") != 1:
        raise ValueError("Unsupported timeline project.")
    if direction not in {"up", "down"}:
        raise ValueError("Direction must be up or down.")
    tracks = {track.get("id"): track for track in project.get("tracks", []) if isinstance(track, dict)}
    video_track = tracks.get("V1")
    audio_track = tracks.get("A1")
    if not isinstance(video_track, dict) or not isinstance(video_track.get("clips"), list):
        raise ValueError("Video track V1 is missing or invalid.")
    video = sorted(video_track["clips"], key=lambda clip: clip.get("timeline_in_frame", -1)
                   if isinstance(clip, dict) else -1)
    if not video or any(not isinstance(clip, dict) for clip in video):
        raise ValueError("Video track contains invalid clips.")
    duration = project.get("project", {}).get("duration_frames")
    if isinstance(duration, bool) or not isinstance(duration, int) or duration <= 0:
        raise ValueError("Timeline duration is invalid.")
    cursor = 0
    seen_ids = set()
    for clip in video:
        start, end = clip.get("timeline_in_frame"), clip.get("timeline_out_frame")
        source_start, source_end = clip.get("source_in_frame"), clip.get("source_out_frame")
        if (not isinstance(clip.get("id"), str) or clip["id"] in seen_ids
                or any(isinstance(value, bool) or not isinstance(value, int)
                       for value in (start, end, source_start, source_end))
                or start != cursor or end <= start or source_start < 0
                or source_end - source_start != end - start):
            raise ValueError("Video clips must have unique IDs and continuous frame-accurate ranges.")
        seen_ids.add(clip["id"])
        cursor = end
    if cursor != duration:
        raise ValueError("Video track must cover the complete timeline without gaps.")
    current = next((index for index, clip in enumerate(video) if clip["id"] == clip_id), None)
    if current is None:
        raise ValueError("Selected video clip was not found.")
    target = current - 1 if direction == "up" else current + 1
    if target < 0 or target >= len(video):
        return project
    for track_id in ("T2", "A2"):
        track = tracks.get(track_id, {})
        if track.get("clips"):
            raise ValueError(f"Reordering is paused until {track_id} graphics/audio can be source-linked safely.")

    audio = audio_track.get("clips", []) if isinstance(audio_track, dict) else []
    audio_by_video = {}
    for clip in audio:
        if not isinstance(clip, dict):
            raise ValueError("Original audio track contains an invalid clip.")
        linked = clip.get("linked_video_id")
        if linked in audio_by_video:
            raise ValueError("Original audio has duplicate video links.")
        audio_by_video[linked] = clip
    if audio and set(audio_by_video) != seen_ids:
        raise ValueError("Original audio must have exactly one linked clip per video scene.")

    old_ranges = []
    cursor = 0
    for clip in video:
        length = clip["timeline_out_frame"] - clip["timeline_in_frame"]
        old_ranges.append((clip, cursor, cursor + length))
        cursor += length
    remapped_items = []
    for track_id in ("T1", "M1"):
        track = tracks.get(track_id, {})
        clips = track.get("clips", []) if isinstance(track, dict) else []
        for item in clips:
            if not isinstance(item, dict):
                raise ValueError(f"{track_id} contains an invalid timeline item.")
            start, end = item.get("timeline_in_frame"), item.get("timeline_out_frame")
            if (isinstance(start, bool) or not isinstance(start, int)
                    or isinstance(end, bool) or not isinstance(end, int)
                    or start < 0 or end <= start or end > duration):
                raise ValueError(f"{track_id} contains invalid frame timing.")
            owner = [entry for entry in old_ranges if start >= entry[1] and end <= entry[2]]
            if len(owner) != 1:
                raise ValueError(f"{track_id} item crosses a scene boundary; split or review it before reordering.")
            source_clip, old_start, _ = owner[0]
            remapped_items.append((item, source_clip["id"], start - old_start, end - old_start))

    reordered = list(video)
    moved = reordered.pop(current)
    reordered.insert(target, moved)
    new_starts = {}
    cursor = 0
    for clip in reordered:
        length = clip["timeline_out_frame"] - clip["timeline_in_frame"]
        new_starts[clip["id"]] = cursor
        cursor += length

    # Apply only after every track has passed validation, so rejected operations are atomic.
    for clip in reordered:
        start = new_starts[clip["id"]]
        length = clip["source_out_frame"] - clip["source_in_frame"]
        clip["timeline_in_frame"] = start
        clip["timeline_out_frame"] = start + length
    for linked_id, audio_clip in audio_by_video.items():
        video_clip = next(item for item in reordered if item["id"] == linked_id)
        audio_clip["timeline_in_frame"] = video_clip["timeline_in_frame"]
        audio_clip["timeline_out_frame"] = video_clip["timeline_out_frame"]
    for item, owner_id, offset_start, offset_end in remapped_items:
        item["timeline_in_frame"] = new_starts[owner_id] + offset_start
        item["timeline_out_frame"] = new_starts[owner_id] + offset_end

    video_track["clips"] = reordered
    project.setdefault("editorial_policy", {})["timeline_reordered"] = True
    project["editorial_policy"]["note"] = (
        "Scene order was changed manually in the internal timeline. Source frames remain intact; "
        "linked audio, subtitles and review markers were remapped. No source media was overwritten."
    )
    return project


def adjust_timeline_cut(project: dict, clip_id: str, edge: str, delta_frames: int) -> dict:
    """Move a cut by whole frames while preserving full source coverage and linked tracks.

    Positive delta moves a selected clip's start later, or its end later.
    Only source-adjacent scenes in forward source order can share a cut.
    """
    if not isinstance(project, dict) or project.get("schema") != "kaveh-video-timeline" or project.get("schema_version") != 1:
        raise ValueError("Unsupported timeline project.")
    if edge not in {"start", "end"}:
        raise ValueError("Edge must be start or end.")
    if isinstance(delta_frames, bool) or not isinstance(delta_frames, int) or delta_frames == 0:
        raise ValueError("Cut adjustment must be a non-zero integer frame count.")
    tracks = {track.get("id"): track for track in project.get("tracks", []) if isinstance(track, dict)}
    video_track = tracks.get("V1")
    if not isinstance(video_track, dict) or not isinstance(video_track.get("clips"), list):
        raise ValueError("Video track V1 is missing or invalid.")
    video = sorted(video_track["clips"], key=lambda clip: clip.get("timeline_in_frame", -1)
                   if isinstance(clip, dict) else -1)
    if not video or any(not isinstance(clip, dict) for clip in video):
        raise ValueError("Video track contains an invalid clip.")
    project_info = project.get("project")
    duration = project_info.get("duration_frames") if isinstance(project_info, dict) else None
    if isinstance(duration, bool) or not isinstance(duration, int) or duration <= 0:
        raise ValueError("Timeline duration is invalid.")
    cursor = 0
    seen_ids = set()
    source_ranges = []
    for number, clip in enumerate(video, 1):
        clip_id_value = clip.get("id")
        source_start, source_end = clip.get("source_in_frame"), clip.get("source_out_frame")
        timeline_start, timeline_end = clip.get("timeline_in_frame"), clip.get("timeline_out_frame")
        values = (source_start, source_end, timeline_start, timeline_end)
        if (not isinstance(clip_id_value, str) or not clip_id_value or clip_id_value in seen_ids
                or any(isinstance(value, bool) or not isinstance(value, int) for value in values)
                or source_start < 0 or source_end <= source_start or source_end > duration
                or timeline_start != cursor or timeline_end <= timeline_start
                or timeline_end - timeline_start != source_end - source_start
                or clip.get("duration_frames") != source_end - source_start
                or clip.get("requires_human_review") is not True
                or clip.get("applied") is not False):
            raise ValueError(f"Video clip {number} has invalid, unreviewed, or discontinuous frame ranges.")
        seen_ids.add(clip_id_value)
        source_ranges.append((source_start, source_end))
        cursor = timeline_end
    if cursor != duration:
        raise ValueError("Video track must cover the complete timeline without gaps.")
    source_cursor = 0
    for source_start, source_end in sorted(source_ranges):
        if source_start != source_cursor:
            raise ValueError("Video source ranges must preserve complete, non-overlapping source coverage.")
        source_cursor = source_end
    if source_cursor != duration:
        raise ValueError("Video source ranges must preserve complete source coverage.")
    for track_id in ("T2", "A2"):
        track = tracks.get(track_id, {})
        if isinstance(track, dict) and track.get("clips"):
            raise ValueError(f"Cut adjustment is paused until {track_id} items can be source-linked safely.")
    sources = project.get("sources")
    if not isinstance(sources, list) or not sources or not isinstance(sources[0], dict):
        raise ValueError("Timeline source metadata is missing.")
    has_audio = sources[0].get("has_audio") is True
    audio_track = tracks.get("A1", {})
    audio_clips = audio_track.get("clips", []) if isinstance(audio_track, dict) else []
    audio_by_video = {}
    for audio_clip in audio_clips:
        if not isinstance(audio_clip, dict):
            raise ValueError("Original audio track contains an invalid clip.")
        linked_id = audio_clip.get("linked_video_id")
        if not isinstance(linked_id, str) or linked_id in audio_by_video:
            raise ValueError("Original audio has missing or duplicate video links.")
        audio_by_video[linked_id] = audio_clip
    if has_audio and set(audio_by_video) != seen_ids:
        raise ValueError("Original audio must have exactly one linked clip per video scene.")
    if not has_audio and audio_clips:
        raise ValueError("Timeline has original-audio clips but its source has no audio stream.")
    for video_clip in video:
        audio_clip = audio_by_video.get(video_clip["id"])
        if audio_clip is not None:
            for key in ("source_in_frame", "source_out_frame", "timeline_in_frame", "timeline_out_frame", "duration_frames"):
                if audio_clip.get(key) != video_clip.get(key):
                    raise ValueError("Original audio and video timing are not synchronized.")
    selected_index = next((i for i, clip in enumerate(video) if clip.get("id") == clip_id), None)
    if selected_index is None:
        raise ValueError("Selected video clip was not found.")
    neighbor_index = selected_index - 1 if edge == "start" else selected_index + 1
    if neighbor_index < 0 or neighbor_index >= len(video):
        raise ValueError("The selected cut has no adjacent scene to adjust.")
    selected, neighbor = video[selected_index], video[neighbor_index]
    if edge == "start":
        left, right = neighbor, selected
    else:
        left, right = selected, neighbor
    boundary = left.get("source_out_frame")
    if boundary != right.get("source_in_frame"):
        raise ValueError("Cut adjustment requires adjacent scenes in original source order.")
    left_in, right_out = left.get("source_in_frame"), right.get("source_out_frame")
    if any(isinstance(value, bool) or not isinstance(value, int) for value in (boundary, left_in, right_out)):
        raise ValueError("Adjacent source frame ranges are invalid.")
    new_boundary = boundary + delta_frames
    if new_boundary <= left_in or new_boundary >= right_out:
        raise ValueError("Cut adjustment would remove an entire scene or exceed its source range.")

    old_timeline = {
        clip["id"]: (clip["timeline_in_frame"], clip["timeline_out_frame"])
        for clip in video
    }
    if any(
        not isinstance(value, int) or isinstance(value, bool)
        for pair in old_timeline.values() for value in pair
    ):
        raise ValueError("Video timeline frame ranges are invalid.")
    affected_ids = {left["id"], right["id"]}
    remapped_items = []
    for track_id in ("T1", "M1"):
        track = tracks.get(track_id, {})
        items = track.get("clips", []) if isinstance(track, dict) else []
        for item in items:
            if not isinstance(item, dict):
                raise ValueError(f"{track_id} contains an invalid timeline item.")
            start, end = item.get("timeline_in_frame"), item.get("timeline_out_frame")
            if (isinstance(start, bool) or not isinstance(start, int)
                    or isinstance(end, bool) or not isinstance(end, int)
                    or start < 0 or end <= start):
                raise ValueError(f"{track_id} contains invalid frame timing.")
            owners = [
                clip for clip in video
                if start >= old_timeline[clip["id"]][0]
                and end <= old_timeline[clip["id"]][1]
            ]
            if len(owners) != 1:
                raise ValueError(f"{track_id} item crosses a scene boundary.")
            owner = owners[0]
            if owner["id"] not in affected_ids:
                continue
            source_in = owner["source_in_frame"]
            old_start = old_timeline[owner["id"]][0]
            absolute_start = source_in + start - old_start
            absolute_end = source_in + end - old_start
            new_source_in = new_boundary if owner is right else owner["source_in_frame"]
            new_source_out = new_boundary if owner is left else owner["source_out_frame"]
            if absolute_start < new_source_in or absolute_end > new_source_out:
                raise ValueError(f"{track_id} item would fall outside its scene after this cut adjustment.")
            new_timeline_start = (
                old_start if owner is left else old_start + delta_frames
            )
            remapped_items.append((
                item,
                new_timeline_start + absolute_start - new_source_in,
                new_timeline_start + absolute_end - new_source_in,
            ))

    # All constraints are checked; apply the paired cut atomically.
    left["source_out_frame"] = new_boundary
    right["source_in_frame"] = new_boundary
    left_length = new_boundary - left["source_in_frame"]
    right_length = right["source_out_frame"] - new_boundary
    left["duration_frames"] = left_length
    right["duration_frames"] = right_length
    left["timeline_out_frame"] = left["timeline_in_frame"] + left_length
    right["timeline_in_frame"] = left["timeline_out_frame"]
    right["timeline_out_frame"] = right["timeline_in_frame"] + right_length
    for video_clip in (left, right):
        audio_clip = audio_by_video.get(video_clip["id"])
        if audio_clip is not None:
            for key in ("source_in_frame", "source_out_frame", "timeline_in_frame", "timeline_out_frame", "duration_frames"):
                audio_clip[key] = video_clip[key]
    for item, start, end in remapped_items:
        item["timeline_in_frame"] = start
        item["timeline_out_frame"] = end

    policy = project.setdefault("editorial_policy", {})
    policy["timeline_cut_adjusted"] = True
    policy["note"] = (
        "A scene boundary was adjusted manually by whole frames. Source coverage is preserved; "
        "linked original audio, subtitles and review markers remain synchronized."
    )
    return project



def update_review_status(project: dict, track_id: str, clip_id: str,
                         status: str, note: str = "") -> dict:
    """Record a human review decision without applying edits or changing source timing."""
    if status not in {"pending", "approved", "rejected"}:
        raise ValueError("Review status must be pending, approved, or rejected.")
    if not isinstance(note, str) or len(note) > 2000:
        raise ValueError("Review note must be text no longer than 2000 characters.")
    if not isinstance(project, dict) or project.get("schema") != "kaveh-video-timeline":
        raise ValueError("Unsupported timeline project.")
    for track in project.get("tracks", []):
        if not isinstance(track, dict) or track.get("id") != track_id:
            continue
        for clip in track.get("clips", []):
            if isinstance(clip, dict) and clip.get("id") == clip_id:
                if clip.get("requires_human_review") is not True:
                    raise ValueError("This timeline item is not marked for human review.")
                clip["review_status"] = status
                clip["reviewed_at"] = (
                    datetime.now(timezone.utc).isoformat()
                    if status != "pending" else None
                )
                clip["review_note"] = note.strip()
                # Approval is a review decision only; it never applies a cut.
                clip["applied"] = False
                return project
        raise ValueError("Timeline item was not found in the selected track.")
    raise ValueError("Timeline track was not found.")



def review_decisions_payload(project: dict) -> dict:
    """Create a portable sidecar for human review decisions."""
    if not isinstance(project, dict) or project.get("schema") != "kaveh-video-timeline":
        raise ValueError("Unsupported timeline project.")
    metadata = project.get("project", {})
    decisions = []
    for track in project.get("tracks", []):
        for clip in track.get("clips", []):
            if clip.get("requires_human_review") is True:
                decisions.append({
                    "track_id": track.get("id"),
                    "clip_id": clip.get("id"),
                    "status": clip.get("review_status", "pending"),
                    "reviewed_at": clip.get("reviewed_at"),
                    "note": clip.get("review_note", ""),
                    "source_in_frame": clip.get("source_in_frame"),
                    "source_out_frame": clip.get("source_out_frame"),
                    "timeline_in_frame": clip.get("timeline_in_frame"),
                    "timeline_out_frame": clip.get("timeline_out_frame"),
                })
    return {
        "schema": "kaveh-video-review-decisions",
        "schema_version": 1,
        "source_uri": metadata.get("source_uri"),
        "duration_frames": metadata.get("duration_frames"),
        "frame_rate": metadata.get("frame_rate"),
        "decisions": decisions,
    }


def apply_review_decisions(project: dict, payload: dict) -> dict:
    """Restore decisions only when the sidecar belongs to this exact timeline identity."""
    expected = review_decisions_payload(project)
    if (not isinstance(payload, dict)
            or payload.get("schema") != "kaveh-video-review-decisions"
            or payload.get("schema_version") != 1):
        raise ValueError("Unsupported review decisions sidecar.")
    for key in ("source_uri", "duration_frames", "frame_rate"):
        if payload.get(key) != expected.get(key):
            raise ValueError("Review decisions belong to a different source timeline.")
    decisions = payload.get("decisions")
    if not isinstance(decisions, list):
        raise ValueError("Review decisions must be a list.")
    lookup = {}
    for item in decisions:
        if not isinstance(item, dict):
            raise ValueError("Review decision entry is invalid.")
        key = (item.get("track_id"), item.get("clip_id"))
        if key in lookup:
            raise ValueError("Duplicate review decision entry.")
        status = item.get("status")
        note = item.get("note", "")
        reviewed_at = item.get("reviewed_at")
        if status not in {"pending", "approved", "rejected"}:
            raise ValueError("Review decision status is invalid.")
        if not isinstance(note, str) or len(note) > 2000:
            raise ValueError("Review decision note is invalid.")
        if status == "pending":
            if reviewed_at is not None:
                raise ValueError("Pending review decision cannot have a review timestamp.")
        elif not isinstance(reviewed_at, str) or not reviewed_at:
            raise ValueError("Completed review decision requires a timestamp.")
        lookup[key] = item
    matched = set()
    for track in project.get("tracks", []):
        for clip in track.get("clips", []):
            key = (track.get("id"), clip.get("id"))
            item = lookup.get(key)
            if item and clip.get("requires_human_review") is True:
                for timing_key in ("source_in_frame", "source_out_frame",
                                   "timeline_in_frame", "timeline_out_frame"):
                    if item.get(timing_key) != clip.get(timing_key):
                        raise ValueError("Review decision no longer matches the original timeline item.")
                clip["review_status"] = item["status"]
                clip["reviewed_at"] = item["reviewed_at"]
                clip["review_note"] = item["note"].strip()
                clip["applied"] = False
                matched.add(key)
    if matched != set(lookup):
        raise ValueError("Review sidecar contains items that no longer exist in this timeline.")
    return project


def save_review_decisions(path: Path, project: dict) -> None:
    """Atomically persist decisions in a sidecar without modifying the generated timeline."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(review_decisions_payload(project), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--subtitles", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not args.input.is_file():
        print(f"Source video not found: {args.input}", file=sys.stderr)
        return 2
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
        media = probe(args.input)
        rate = media["rate"]
        duration_frames = _frame(media["duration"], rate, "Source duration is invalid.")
        subtitles = parse_srt(args.subtitles, rate, duration_frames) if args.subtitles else []
        project = build_timeline_project(plan, args.input, media, subtitles)
        sidecar = args.output.with_suffix(".reviews.json")
        if sidecar.is_file():
            saved_decisions = json.loads(sidecar.read_text(encoding="utf-8-sig"))
            apply_review_decisions(project, saved_decisions)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.output.with_name(args.output.name + ".tmp")
        temporary.write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(args.output)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"Internal editable timeline project: {args.output.resolve()}")
    print(f"Tracks: 6 | video clips: {len(project['tracks'][0]['clips'])} | subtitles: {len(project['tracks'][2]['clips'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
