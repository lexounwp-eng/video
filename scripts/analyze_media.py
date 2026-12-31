#!/usr/bin/env python3
"""Inspect source/reference videos and create metadata plus contact sheets."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

VIDEO_EXTENSIONS = {
    ".mp4", ".mov", ".m4v", ".mxf", ".avi", ".mkv", ".webm", ".mpg", ".mpeg"
}


def run_json(command: list[str]) -> dict[str, Any]:
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Command failed")
    return json.loads(result.stdout)


def inspect_video(path: Path) -> dict[str, Any]:
    data = run_json([
        "ffprobe", "-v", "error", "-show_format", "-show_streams",
        "-of", "json", str(path)
    ])
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    fmt = data.get("format", {})
    return {
        "file": path.name,
        "path": str(path),
        "format": fmt.get("format_name"),
        "duration_seconds": _number(fmt.get("duration")),
        "size_bytes": _integer(fmt.get("size")),
        "video": {
            "codec": video.get("codec_name"),
            "width": video.get("width"),
            "height": video.get("height"),
            "frame_rate": video.get("avg_frame_rate") or video.get("r_frame_rate"),
            "rotation": _rotation(video),
        },
        "audio": [
            {
                "codec": stream.get("codec_name"),
                "sample_rate": stream.get("sample_rate"),
                "channels": stream.get("channels"),
                "channel_layout": stream.get("channel_layout"),
            }
            for stream in audio
        ],
    }


def _number(value: Any) -> float | None:
    try:
        return round(float(value), 3)
    except (TypeError, ValueError):
        return None


def _integer(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _rotation(stream: dict[str, Any]) -> int | None:
    for item in stream.get("side_data_list", []):
        if "rotation" in item:
            return item["rotation"]
    return None


def create_contact_sheet(source: Path, destination: Path, duration: float) -> None:
    # Sample up to 16 evenly distributed frames across the full clip.
    fps = min(1.0, 16.0 / max(duration, 1.0))
    vf = f"fps={fps:.8f},scale=480:-1,tile=4x4"
    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(source), "-vf", vf, "-frames:v", "1", "-update", "1",
        str(destination)
    ], check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="Optional explicit source video")
    args = parser.parse_args()

    workspace = Path(__file__).resolve().parents[1]
    output = workspace / "Out" / "Analysis"
    output.mkdir(parents=True, exist_ok=True)

    missing = [tool for tool in ("ffmpeg", "ffprobe") if not shutil.which(tool)]
    if missing:
        print("Missing required command(s): " + ", ".join(missing), file=sys.stderr)
        print("Install FFmpeg and make sure its bin folder is on PATH.", file=sys.stderr)
        return 2

    folders = {
        "source": workspace / "خام",
        "reference": workspace / "رفرنس",
    }
    manifest: dict[str, Any] = {"workspace": str(workspace), "groups": {}}
    found = 0

    for group, folder in folders.items():
        items = []
        if group == "source" and args.input is not None:
            explicit_source = args.input.resolve()
            if not explicit_source.is_file() or explicit_source.suffix.lower() not in VIDEO_EXTENSIONS:
                print(f"Invalid source video: {explicit_source}", file=sys.stderr)
                return 2
            videos = [explicit_source]
        elif folder.exists():
            videos = sorted(
                p for p in folder.iterdir()
                if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS
            )
        else:
            videos = []

        for video_path in videos:
            found += 1
            print(f"[{group}] Inspecting: {video_path.name}")
            try:
                info = inspect_video(video_path)
                duration = info["duration_seconds"] or 0.0
                sheet_name = f"{group}_{video_path.stem}_contact.jpg"
                sheet_path = output / sheet_name
                if duration > 0:
                    create_contact_sheet(video_path, sheet_path, duration)
                    info["contact_sheet"] = str(sheet_path)
                items.append(info)
            except (RuntimeError, subprocess.CalledProcessError, json.JSONDecodeError) as exc:
                items.append({"file": video_path.name, "error": str(exc)})
                print(f"  ERROR: {exc}", file=sys.stderr)

        manifest["groups"][group] = items

    manifest_path = output / "media_inventory.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    print(f"\nFound {found} video(s).")
    print(f"Inventory: {manifest_path}")
    if not found:
        print("Add videos to the خام and رفرنس folders, then run again.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
