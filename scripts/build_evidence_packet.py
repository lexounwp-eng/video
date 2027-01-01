#!/usr/bin/env python3
"""Build a reviewable, lightweight evidence packet from a local video.

The source video never leaves the computer. FFmpeg creates sampled frames and
short MP3 excerpts; the existing motion analyzer records optical-flow metrics.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Sequence

VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".mxf", ".avi", ".mkv", ".webm", ".mpg", ".mpeg"}


def run(command: Sequence[str]) -> None:
    result = subprocess.run(list(command), capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode:
        raise RuntimeError(result.stderr.strip()[-4000:] or "Media command failed.")


def probe_duration(video: Path, ffprobe: str) -> float:
    result = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(video)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "ffprobe failed.")
    duration = float(result.stdout.strip())
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Video duration must be finite and positive.")
    return duration


def safe_stem(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("._")
    return cleaned[:80] or "video"


def contact_sheet_page_count(frame_count: int, frames_per_page: int = 16) -> int:
    if frame_count < 0 or frames_per_page <= 0:
        raise ValueError("frame_count must be non-negative and frames_per_page positive.")
    return math.ceil(frame_count / frames_per_page)


def build_packet(video: Path, output: Path, ffmpeg: str, ffprobe: str,
                 frame_rate: float = 2.0, audio_chunk: float = 12.0) -> dict:
    if not video.is_file() or video.suffix.lower() not in VIDEO_EXTENSIONS:
        raise ValueError(f"Video not found or unsupported: {video}")
    if not math.isfinite(frame_rate) or not 0.2 <= frame_rate <= 4:
        raise ValueError("frame_rate must be between 0.2 and 4 fps.")
    if not math.isfinite(audio_chunk) or not 5 <= audio_chunk <= 30:
        raise ValueError("audio_chunk must be between 5 and 30 seconds.")

    duration = probe_duration(video, ffprobe)
    stem = safe_stem(video.stem)
    frames_dir = output / "frames"
    audio_dir = output / "audio"
    frames_dir.mkdir(parents=True, exist_ok=True)
    audio_dir.mkdir(parents=True, exist_ok=True)

    # Remove outputs from an earlier run so shorter/reprocessed clips cannot
    # leave stale frames, audio excerpts, or analysis files in the new packet.
    for stale in frames_dir.glob("frame_*.jpg"):
        stale.unlink()
    for stale in audio_dir.glob("speech_*.mp3"):
        stale.unlink()
    for stale in output.glob("contact_sheet*.jpg"):
        stale.unlink()
    for stale in (output / "motion_analysis.json", output / f"{video.stem}_motion_analysis.json"):
        if stale.exists():
            stale.unlink()

    frame_pattern = frames_dir / "frame_%05d.jpg"
    run([
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(video),
        "-vf", f"fps={frame_rate:.4f},scale=960:-2",
        "-q:v", "4", str(frame_pattern),
    ])
    frame_files = sorted(frames_dir.glob("frame_*.jpg"))
    frame_records = [
        {"file": f"frames/{p.name}", "timestamp_seconds": round(i / frame_rate, 3)}
        for i, p in enumerate(frame_files)
    ]

    # Create one contact-sheet page for every 16 frames; never silently drop later frames.
    for stale in output.glob("contact_sheet_*.jpg"):
        stale.unlink()
    contact_pattern = output / "contact_sheet_%03d.jpg"
    if frame_files:
        run([
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-framerate", "1", "-start_number", "1",
            "-i", str(frames_dir / "frame_%05d.jpg"),
            "-vf", "scale=360:-2,tile=4x4:padding=12:margin=12",
            "-q:v", "3", str(contact_pattern),
        ])
    contact_pages = sorted(output.glob("contact_sheet_[0-9][0-9][0-9].jpg"))
    contact = output / "contact_sheet.jpg"
    if contact_pages:
        shutil.copy2(contact_pages[0], contact)

    audio_chunks = []
    if _has_audio(video, ffprobe):
        run([
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(video),
            "-vn", "-ac", "1", "-ar", "16000", "-b:a", "48k",
            "-f", "segment", "-segment_time", str(audio_chunk),
            "-reset_timestamps", "1", str(audio_dir / "speech_%03d.mp3"),
        ])
        for index, path in enumerate(sorted(audio_dir.glob("speech_*.mp3"))):
            start = index * audio_chunk
            audio_chunks.append({
                "file": f"audio/{path.name}",
                "start_seconds": round(start, 3),
                "end_seconds": round(min(duration, start + audio_chunk), 3),
                "duration_seconds": round(min(audio_chunk, max(0, duration - start)), 3),
            })

    motion_report = output / "motion_analysis.json"
    workspace = Path(__file__).resolve().parents[1]
    analyzer = workspace / "scripts" / "analyze_reference_motion.py"
    if analyzer.is_file():
        run([
            sys.executable, str(analyzer), "--video", str(video),
            "--output-dir", str(output), "--sample-fps", "8",
        ])
        generated = output / f"{video.stem}_motion_analysis.json"
        if generated.exists() and generated != motion_report:
            generated.replace(motion_report)

    manifest = {
        "schema_version": 1,
        "source_file": video.name,
        "source_video_uploaded": False,
        "duration_seconds": round(duration, 3),
        "frame_sampling_fps": frame_rate,
        "frames_per_contact_sheet": 16,
        "contact_sheet_pages": [p.name for p in contact_pages],
        "motion_analysis_sampling_fps": 8,
        "frame_count": len(frame_records),
        "frames": frame_records,
        "contact_sheet": contact.name if contact.exists() else None,
        "audio_available": bool(audio_chunks),
        "audio_format": "mono MP3, 16 kHz, 48 kbps",
        "audio_chunks": audio_chunks,
        "review_notes": [
            "Frames are sampled evidence, not a substitute for playing the original video.",
            "Optical-flow magnitude is a motion estimate; it does not identify camera versus subject movement by itself.",
            "Listen to each audio excerpt before correcting Persian speech; uncertain words must remain marked uncertain.",
        ],
    }
    (output / "evidence_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest


def _has_audio(video: Path, ffprobe: str) -> bool:
    result = subprocess.run(
        [ffprobe, "-v", "error", "-select_streams", "a:0",
         "-show_entries", "stream=index", "-of", "csv=p=0", str(video)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Could not inspect audio streams.")
    return bool(result.stdout.strip())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, required=True, help="Local reference/source video")
    parser.add_argument("--output-dir", type=Path, help="Defaults to Out/Analysis/evidence_packet/<video>")
    parser.add_argument("--frame-fps", type=float, default=2.0, help="Saved review frames per second (0.2-4)")
    parser.add_argument("--audio-chunk", type=float, default=12.0, help="Audio excerpt length in seconds (5-30)")
    args = parser.parse_args()

    workspace = Path(__file__).resolve().parents[1]
    video = args.video.resolve()
    output = args.output_dir.resolve() if args.output_dir else (
        workspace / "Out" / "Analysis" / "evidence_packet" / safe_stem(video.stem)
    )
    ffmpeg_bin = workspace / "tools" / "ffmpeg" / "bin"
    ffmpeg_name = "ffmpeg.exe" if __import__("os").name == "nt" else "ffmpeg"
    ffprobe_name = "ffprobe.exe" if __import__("os").name == "nt" else "ffprobe"
    ffmpeg = str(ffmpeg_bin / ffmpeg_name) if (ffmpeg_bin / ffmpeg_name).is_file() else shutil.which("ffmpeg")
    ffprobe = str(ffmpeg_bin / ffprobe_name) if (ffmpeg_bin / ffprobe_name).is_file() else shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        print("FFmpeg/ffprobe not found in project tools or PATH.", file=sys.stderr)
        return 2
    try:
        manifest = build_packet(video, output, ffmpeg, ffprobe, args.frame_fps, args.audio_chunk)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        print(f"Evidence packet failed: {exc}", file=sys.stderr)
        return 2
    print(f"Evidence packet: {output}")
    print(f"Frames: {manifest['frame_count']}; audio excerpts: {len(manifest['audio_chunks'])}")
    print(f"Manifest: {output / 'evidence_manifest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
