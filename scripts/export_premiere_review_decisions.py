#!/usr/bin/env python3
"""Export human timeline decisions as Premiere-importable review markers (no cuts)."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

from build_timeline_project import apply_review_decisions


VALID_STATUSES = {"pending", "approved", "rejected"}
VALID_KINDS = {"scene", "silence", "speech_pause"}


def _safe_text(value: object, limit: int = 400) -> str:
    raw = str(value if value is not None else "")
    bidi = {0x061C, 0x200E, 0x200F} | set(range(0x202A, 0x202F)) | set(range(0x2066, 0x206A))
    raw = "".join(ch for ch in raw if ord(ch) >= 32 and not 127 <= ord(ch) <= 159 and ord(ch) not in bidi)
    return " ".join(raw.split())[:limit]


def _frame(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{label} must be a non-negative integer frame.")
    return value


def build_review_markers(project: dict) -> dict:
    if not isinstance(project, dict) or project.get("schema") != "kaveh-video-timeline" or project.get("schema_version") != 1:
        raise ValueError("Unsupported Kaveh Video Studio timeline project.")
    metadata = project.get("project")
    if not isinstance(metadata, dict):
        raise ValueError("Timeline project metadata is missing.")
    duration_frames = _frame(metadata.get("duration_frames"), "Timeline duration")
    rate = metadata.get("frame_rate")
    if not isinstance(rate, dict):
        raise ValueError("Timeline frame rate is missing.")
    numerator, denominator = rate.get("numerator"), rate.get("denominator")
    if (isinstance(numerator, bool) or not isinstance(numerator, int) or numerator <= 0
            or isinstance(denominator, bool) or not isinstance(denominator, int) or denominator <= 0):
        raise ValueError("Timeline frame rate is invalid.")
    fps = numerator / denominator
    if not math.isfinite(fps) or fps <= 0 or fps > 120:
        raise ValueError("Timeline frame rate is outside the supported range.")

    tracks = project.get("tracks")
    if not isinstance(tracks, list):
        raise ValueError("Timeline tracks are missing.")
    video_track = next((t for t in tracks if isinstance(t, dict) and t.get("id") == "V1"), None)
    marker_track = next((t for t in tracks if isinstance(t, dict) and t.get("id") == "M1"), None)
    if not isinstance(video_track, dict) or not isinstance(video_track.get("clips"), list):
        raise ValueError("Timeline video track V1 is missing.")
    if marker_track is not None and not isinstance(marker_track.get("clips"), list):
        raise ValueError("Timeline marker track M1 is invalid.")

    markers = []
    previous_end = 0
    for index, clip in enumerate(video_track["clips"], 1):
        if not isinstance(clip, dict) or clip.get("requires_human_review") is not True:
            raise ValueError(f"Video review clip {index} is invalid.")
        start = _frame(clip.get("timeline_in_frame"), f"Video clip {index} start")
        end = _frame(clip.get("timeline_out_frame"), f"Video clip {index} end")
        source_start = _frame(clip.get("source_in_frame"), f"Video clip {index} source in")
        source_end = _frame(clip.get("source_out_frame"), f"Video clip {index} source out")
        if start != previous_end or end <= start or source_end <= source_start or end - start != source_end - source_start or end > duration_frames:
            raise ValueError("Video review clips must preserve continuous source coverage and exact frame durations.")
        status = clip.get("review_status", "pending")
        if status not in VALID_STATUSES:
            raise ValueError(f"Video clip {index} has an invalid review status.")
        note = _safe_text(clip.get("review_note", ""), 220)
        status_label = {"pending": "در انتظار بررسی", "approved": "تأیید شده", "rejected": "رد شده"}[status]
        comments = (
            f"وضعیت بازبینی: {status_label}. "
            f"Source frames: {source_start}-{source_end}; timeline frames: {start}-{end}. "
            "این نشانگر فقط وضعیت بازبینی را منتقل می‌کند؛ هیچ برشی اعمال نشده است."
        )
        if note:
            comments += f" یادداشت: {note}"
        markers.append({
            "time": round(start / fps, 6), "duration": 0.0,
            "name": _safe_text(f"Scene {index:03d} — {status_label}", 90),
            "comments": _safe_text(comments), "kind": "scene",
            "review_status": status, "track_id": "V1", "clip_id": str(clip.get("id", "")),
            "source_in_frame": source_start, "source_out_frame": source_end,
            "timeline_in_frame": start, "timeline_out_frame": end,
        })
        previous_end = end
    if previous_end != duration_frames:
        raise ValueError("Video review track does not cover the complete source duration.")

    for index, clip in enumerate(marker_track.get("clips", []) if marker_track else [], 1):
        if not isinstance(clip, dict) or clip.get("requires_human_review") is not True:
            raise ValueError(f"Review marker {index} is invalid.")
        start = _frame(clip.get("timeline_in_frame"), f"Review marker {index} start")
        end = _frame(clip.get("timeline_out_frame"), f"Review marker {index} end")
        if end <= start or end > duration_frames:
            raise ValueError(f"Review marker {index} exceeds the timeline.")
        label = _safe_text(clip.get("label") or "Review marker", 80)
        note = _safe_text(clip.get("note", ""), 220)
        kind = "speech_pause" if "مکث" in label else "silence"
        markers.append({
            "time": round(start / fps, 6), "duration": round((end - start) / fps, 6),
            "name": label, "comments": _safe_text(
                f"پیشنهاد بازبینی؛ برش تأیید یا اعمال نشده است. {note}"
            ),
            "kind": kind, "review_status": "pending", "track_id": "M1",
            "clip_id": str(clip.get("id", "")),
            "timeline_in_frame": start, "timeline_out_frame": end,
        })
    markers.sort(key=lambda item: (item["time"], item["kind"], item["name"]))
    if len(markers) > 500:
        raise ValueError("Review marker count exceeds the 500-marker safety limit.")
    return {
        "schema_version": 1,
        "source_file": _safe_text(metadata.get("source_file", ""), 240),
        "frame_rate": {"numerator": numerator, "denominator": denominator},
        "source_duration": round(duration_frames / fps, 6),
        "marker_count": len(markers),
        "automatic_edits_applied": 0,
        "decision_source": "timeline_project_and_validated_review_sidecar",
        "markers": markers,
    }


def write_sidecars(report: dict, tsv_path: Path) -> Path:
    report_path = tsv_path.with_suffix(".json")
    tsv_path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for marker in report["markers"]:
        rows.append("\t".join((
            f'{marker["time"]:.3f}', f'{marker["duration"]:.3f}',
            _safe_text(marker["name"]), _safe_text(marker["comments"]),
        )))
    tsv = "\n".join(rows) + ("\n" if rows else "")
    for path, content in (
        (tsv_path, tsv),
        (report_path, json.dumps(report, ensure_ascii=False, indent=2) + "\n"),
    ):
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_text(content, encoding="utf-8")
        temporary.replace(path)
    return report_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeline", type=Path, required=True)
    parser.add_argument("--decisions", type=Path, help="Optional review sidecar; defaults to <timeline>.reviews.json")
    parser.add_argument("--output", type=Path, required=True, help="Output TSV path; JSON is written beside it.")
    args = parser.parse_args()
    try:
        project = json.loads(args.timeline.read_text(encoding="utf-8-sig"))
        decisions_path = args.decisions or args.timeline.with_suffix(".reviews.json")
        if decisions_path.is_file():
            payload = json.loads(decisions_path.read_text(encoding="utf-8-sig"))
            apply_review_decisions(project, payload)
        report = build_review_markers(project)
        report_path = write_sidecars(report, args.output)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, TypeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"Created {report['marker_count']} review markers: {args.output} and {report_path}")
    print("No source cuts or media edits were applied.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
