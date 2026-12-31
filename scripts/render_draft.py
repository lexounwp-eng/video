#!/usr/bin/env python3
"""Render a conservative first-pass vertical draft with burned-in Persian subtitles."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from validate_subtitles import validate_srt_file


def find_source(folder: Path) -> Path:
    extensions = {".mp4", ".mov", ".m4v", ".mxf", ".avi", ".mkv", ".webm", ".mpg", ".mpeg"}
    files = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in extensions)
    if not files:
        raise FileNotFoundError(f"No source video found in {folder}")
    return files[0]


def ffmpeg_filter_path(path: Path) -> str:
    # FFmpeg filter syntax needs forward slashes and escaped drive-letter colons.
    return path.resolve().as_posix().replace(":", r"\:")


def probe_media(path: Path) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration,size:stream=codec_type,width,height,codec_name",
         "-of", "json", str(path)],
        capture_output=True, text=True, encoding="utf-8",
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"ffprobe failed for {path}")
    return json.loads(result.stdout)


def validate_render(source: dict, rendered: dict, width: int, height: int) -> list[str]:
    errors = []
    source_duration = float(source.get("format", {}).get("duration", 0))
    render_duration = float(rendered.get("format", {}).get("duration", 0))
    video = next((s for s in rendered.get("streams", []) if s.get("codec_type") == "video"), None)
    source_has_audio = any(s.get("codec_type") == "audio" for s in source.get("streams", []))
    render_has_audio = any(s.get("codec_type") == "audio" for s in rendered.get("streams", []))
    if not video:
        errors.append("Rendered file has no video stream.")
    elif (video.get("width"), video.get("height")) != (width, height):
        errors.append(f"Unexpected video dimensions: {video.get('width')}x{video.get('height')}; expected {width}x{height}.")
    if source_duration <= 0 or render_duration <= 0:
        errors.append("Could not determine source or rendered duration.")
    elif abs(source_duration - render_duration) > 1.0:
        errors.append(f"Duration mismatch: source {source_duration:.2f}s, render {render_duration:.2f}s.")
    if source_has_audio and not render_has_audio:
        errors.append("Source has audio, but rendered file has no audio stream.")
    if int(rendered.get("format", {}).get("size", 0) or 0) <= 0:
        errors.append("Rendered file is empty.")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--subtitle", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--width", type=int, default=1080)
    parser.add_argument("--height", type=int, default=1920)
    parser.add_argument("--font", default="Arial")
    parser.add_argument("--font-size", type=int, default=54)
    args = parser.parse_args()

    workspace = Path(__file__).resolve().parents[1]
    analysis = workspace / "Out" / "Analysis"
    transcript_dir = analysis / "transcript"
    source = args.input.resolve() if args.input else find_source(workspace / "خام")
    subtitle = args.subtitle.resolve() if args.subtitle else transcript_dir / f"{source.stem}.srt"
    output = args.output.resolve() if args.output else workspace / "Out" / "Drafts" / f"{source.stem}_draft.mp4"

    if not source.is_file():
        print(f"Input video not found: {source}", file=sys.stderr)
        return 2
    if not subtitle.is_file():
        print(f"Subtitle file not found: {subtitle}", file=sys.stderr)
        print("Run scripts/transcribe_media.py first, then review the SRT.", file=sys.stderr)
        return 2
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        print("FFmpeg and ffprobe must both be available on PATH.", file=sys.stderr)
        return 2
    if args.width <= 0 or args.height <= 0 or args.font_size <= 0:
        print("Width, height, and font size must be positive.", file=sys.stderr)
        return 2

    try:
        source_metadata = probe_media(source)
    except (RuntimeError, json.JSONDecodeError) as error:
        print(f"Could not inspect source media: {error}", file=sys.stderr)
        return 2

    source_duration = float(source_metadata.get("format", {}).get("duration", 0))
    subtitle_errors = validate_srt_file(subtitle, source_duration)
    if subtitle_errors:
        print("Subtitle validation failed; render was not started:", file=sys.stderr)
        for error in subtitle_errors:
            print(f"- {error}", file=sys.stderr)
        return 2

    output.parent.mkdir(parents=True, exist_ok=True)
    subtitle_path = ffmpeg_filter_path(subtitle)
    style = (
        f"FontName={args.font},FontSize={args.font_size},"
        "PrimaryColour=&H00FFFFFF,OutlineColour=&H00101010,"
        "BorderStyle=1,Outline=3,Shadow=1,Alignment=2,MarginV=115,"
        "Bold=1,WrapStyle=2"
    )
    video_filter = (
        f"scale={args.width}:{args.height}:force_original_aspect_ratio=increase,"
        f"crop={args.width}:{args.height},"
        f"subtitles='{subtitle_path}':force_style='{style}'"
    )
    command = [
        "ffmpeg", "-hide_banner", "-y", "-i", str(source),
        "-map", "0:v:0", "-map", "0:a?",
        "-vf", video_filter,
        "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart", str(output),
    ]
    print("Rendering a full-length vertical draft. Source media will not be changed.")
    result = subprocess.run(command)
    if result.returncode:
        print("FFmpeg render failed. Check that this FFmpeg build includes libass.", file=sys.stderr)
        return result.returncode

    try:
        metadata = probe_media(output)
    except (RuntimeError, json.JSONDecodeError) as error:
        print(f"Draft rendered, but output verification failed: {error}", file=sys.stderr)
        return 1

    errors = validate_render(source_metadata, metadata, args.width, args.height)
    if errors:
        print("Draft failed verification:", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1

    report = output.with_suffix(".json")
    report.write_text(json.dumps({
        "source": str(source),
        "subtitle": str(subtitle),
        "output": str(output),
        "source_probe": source_metadata,
        "render": metadata,
        "validation": {"passed": True, "checks": ["video_stream", "dimensions", "duration", "audio_preservation", "non_empty_output"]},
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Draft: {output}")
    print(f"Report: {report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
