#!/usr/bin/env python3
"""Manage music and sound-effect clips on the editable timeline's A2 track."""

from __future__ import annotations

import argparse
import json
import sys
from fractions import Fraction
from pathlib import Path

from export_premiere_xml import probe_audio_media

AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".wma", ".aiff", ".aif"}


def load_project(path: Path) -> dict:
    project = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(project, dict) or project.get("schema") != "kaveh-video-timeline" or project.get("schema_version") != 1:
        raise ValueError("Unsupported timeline project.")
    settings = project.get("project")
    if not isinstance(settings, dict):
        raise ValueError("Timeline project settings are missing.")
    rate = settings.get("frame_rate", {})
    fps = Fraction(int(rate["numerator"]), int(rate["denominator"]))
    duration = int(settings["duration_frames"])
    if fps <= 0 or duration <= 0:
        raise ValueError("Timeline frame rate or duration is invalid.")
    return project


def get_track(project: dict, create: bool = False) -> dict | None:
    tracks = project.setdefault("tracks", [])
    track = next((item for item in tracks if isinstance(item, dict) and item.get("id") == "A2"), None)
    if track is None and create:
        track = {"id": "A2", "type": "audio", "name": "موسیقی و طراحی صدا", "clips": []}
        tracks.append(track)
    return track


def save_project(path: Path, project: dict) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def find_clip(project: dict, clip_id: str) -> tuple[dict, dict]:
    track = get_track(project)
    if not track:
        raise ValueError("A2 audio track does not exist.")
    clip = next((item for item in track.get("clips", []) if isinstance(item, dict) and item.get("id") == clip_id), None)
    if clip is None:
        raise ValueError(f"Audio clip not found: {clip_id}")
    return track, clip


def add_clip(args, project: dict, project_path: Path, ffprobe: Path) -> None:
    audio = args.audio.resolve()
    if not audio.is_file() or audio.suffix.lower() not in AUDIO_EXTENSIONS:
        raise ValueError(f"Audio file not found or unsupported: {audio}")
    if args.role not in {"music", "sfx"}:
        raise ValueError("Role must be music or sfx.")
    metadata = probe_audio_media(audio, str(ffprobe))
    settings = project["project"]
    fps = Fraction(int(settings["frame_rate"]["numerator"]), int(settings["frame_rate"]["denominator"]))
    total = int(settings["duration_frames"])
    source_frames = round(float(metadata["duration"]) * float(fps))
    length = args.duration if args.duration is not None else min(source_frames, total - args.timeline_in)
    if args.timeline_in < 0 or args.timeline_in >= total:
        raise ValueError("Timeline start is outside the project.")
    if args.source_in < 0 or args.source_in + length > source_frames:
        raise ValueError("Selected audio range exceeds the source file.")
    if length <= 0 or args.timeline_in + length > total:
        raise ValueError("Audio clip duration exceeds the available timeline range.")
    if not (-60.0 <= args.gain_db <= 12.0) or min(args.fade_in, args.fade_out) < 0 or max(args.fade_in, args.fade_out) > length:
        raise ValueError("Gain or fade values are outside supported limits.")
    sources = project.setdefault("sources", [])
    source = next((item for item in sources if isinstance(item, dict) and item.get("kind") == "audio"
                   and Path(str(item.get("path", ""))).resolve() == audio), None)
    if source is None:
        existing_source_ids = {item.get("id") for item in sources if isinstance(item, dict)}
        number = 1
        while f"a2-source-{number}" in existing_source_ids:
            number += 1
        source = {"id": f"a2-source-{number}", "path": str(audio), "kind": "audio", "has_audio": True}
        sources.append(source)
    track = get_track(project, create=True)
    clips = track.setdefault("clips", [])
    existing_ids = {item.get("id") for item in clips if isinstance(item, dict)}
    number = 1
    while f"a2-clip-{number}" in existing_ids:
        number += 1
    clip_id = f"a2-clip-{number}"
    clips.append({
        "id": clip_id, "source_ref": source["id"], "role": args.role,
        "source_in_frame": args.source_in, "source_out_frame": args.source_in + length,
        "timeline_in_frame": args.timeline_in, "timeline_out_frame": args.timeline_in + length,
        "gain_db": args.gain_db, "fade_in_frames": args.fade_in, "fade_out_frames": args.fade_out,
        "enabled": True, "muted": False, "ducking": args.ducking if args.role == "music" else False,
    })
    save_project(project_path, project)
    print(f"Added {clip_id} ({args.role}); {length} frames at timeline frame {args.timeline_in}.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True, help="*_timeline_project.json")
    parser.add_argument("--ffprobe", type=Path, help="Project-local ffprobe.exe; defaults to tools/ffmpeg/bin/ffprobe.exe")
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("add", help="Add music or a sound effect to A2")
    add.add_argument("--audio", type=Path, required=True)
    add.add_argument("--role", choices=("music", "sfx"), required=True)
    add.add_argument("--timeline-in", type=int, default=0)
    add.add_argument("--source-in", type=int, default=0)
    add.add_argument("--duration", type=int)
    add.add_argument("--gain-db", type=float, default=0.0)
    add.add_argument("--fade-in", type=int, default=0)
    add.add_argument("--fade-out", type=int, default=0)
    add.add_argument("--ducking", action=argparse.BooleanOptionalAction, default=True)

    edit = sub.add_parser("edit", help="Change source range, timeline position, gain and fades")
    edit.add_argument("--clip", required=True)
    edit.add_argument("--source-in", type=int)
    edit.add_argument("--timeline-in", type=int)
    edit.add_argument("--duration", type=int)
    edit.add_argument("--gain-db", type=float)
    edit.add_argument("--fade-in", type=int)
    edit.add_argument("--fade-out", type=int)
    edit.add_argument("--ducking", action=argparse.BooleanOptionalAction, default=None)

    for name in ("mute", "unmute", "remove"):
        item = sub.add_parser(name, help=f"{name.capitalize()} an A2 clip")
        item.add_argument("--clip", required=True)

    sub.add_parser("list", help="List A2 clips")
    args = parser.parse_args()
    project_path = args.project.resolve()
    try:
        project = load_project(project_path)
        ffprobe = (args.ffprobe or project_path.parents[3] / "tools" / "ffmpeg" / "bin" / "ffprobe.exe").resolve()
        if args.command == "add":
            if not ffprobe.is_file():
                raise ValueError(f"FFprobe not found: {ffprobe}")
            if min(args.source_in, args.timeline_in, args.fade_in, args.fade_out) < 0:
                raise ValueError("Frame positions and fades cannot be negative.")
            add_clip(args, project, project_path, ffprobe)
        elif args.command == "list":
            track = get_track(project)
            clips = track.get("clips", []) if track else []
            for clip in clips:
                print(f"{clip.get('id')} | {clip.get('role')} | timeline {clip.get('timeline_in_frame')}–{clip.get('timeline_out_frame')} | {clip.get('gain_db', 0)} dB | muted={bool(clip.get('muted', False))} | ducking={bool(clip.get('ducking', False))}")
            if not clips:
                print("A2 is empty.")
        else:
            track, clip = find_clip(project, args.clip)
            if args.command == "mute":
                clip["muted"] = True
            elif args.command == "unmute":
                clip["muted"] = False
            elif args.command == "remove":
                track["clips"] = [item for item in track.get("clips", []) if item.get("id") != args.clip]
                used = {item.get("source_ref") for item in track["clips"] if isinstance(item, dict)}
                used.update(item.get("source_ref") for other in project.get("tracks", [])
                            if isinstance(other, dict) and other.get("id") != "A2"
                            for item in other.get("clips", []) if isinstance(item, dict))
                project["sources"] = [item for item in project.get("sources", [])
                                      if not (isinstance(item, dict) and item.get("kind") == "audio"
                                              and item.get("id") not in used)]
            else:
                source = next(item for item in project.get("sources", [])
                              if isinstance(item, dict) and item.get("id") == clip.get("source_ref"))
                source_path = Path(source["path"]).resolve()
                if not ffprobe.is_file() or not source_path.is_file():
                    raise ValueError("Audio source or FFprobe was not found.")
                metadata = probe_audio_media(source_path, str(ffprobe))
                fps = Fraction(int(project["project"]["frame_rate"]["numerator"]),
                               int(project["project"]["frame_rate"]["denominator"]))
                source_total = round(float(metadata["duration"]) * float(fps))
                timeline_total = int(project["project"]["duration_frames"])
                source_in = args.source_in if args.source_in is not None else int(clip["source_in_frame"])
                timeline_in = args.timeline_in if args.timeline_in is not None else int(clip["timeline_in_frame"])
                old_length = int(clip["source_out_frame"]) - int(clip["source_in_frame"])
                length = args.duration if args.duration is not None else old_length
                gain = args.gain_db if args.gain_db is not None else float(clip.get("gain_db", 0.0))
                fade_in = args.fade_in if args.fade_in is not None else int(clip.get("fade_in_frames", 0))
                fade_out = args.fade_out if args.fade_out is not None else int(clip.get("fade_out_frames", 0))
                if source_in < 0 or length <= 0 or source_in + length > source_total:
                    raise ValueError("Edited audio source range is invalid.")
                if timeline_in < 0 or timeline_in + length > timeline_total:
                    raise ValueError("Edited audio clip exceeds the timeline.")
                if not (-60.0 <= gain <= 12.0) or min(fade_in, fade_out) < 0 or max(fade_in, fade_out) > length:
                    raise ValueError("Gain or fade values are outside supported limits.")
                clip.update({
                    "source_in_frame": source_in, "source_out_frame": source_in + length,
                    "timeline_in_frame": timeline_in, "timeline_out_frame": timeline_in + length,
                    "gain_db": gain, "fade_in_frames": fade_in, "fade_out_frames": fade_out,
                })
                if args.ducking is not None and clip.get("role") == "music":
                    clip["ducking"] = args.ducking
            if args.command != "list":
                save_project(project_path, project)
                print(f"Updated timeline: {project_path}")
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError, ValueError, StopIteration) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
