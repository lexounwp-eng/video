#!/usr/bin/env python3
"""Run the local first-pass video pipeline: inventory, Persian transcript, draft render."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


def run_step(label: str, command: list[str]) -> int:
    print(f"\n=== {label} ===", flush=True)
    result = subprocess.run(command)
    if result.returncode:
        print(f"FAILED: {label} (exit {result.returncode})", file=sys.stderr)
        return result.returncode
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="small", help="Whisper model (default: small)")
    parser.add_argument("--input", type=Path, help="Optional explicit source video")
    parser.add_argument("--skip-analysis", action="store_true", help="Skip media inventory")
    parser.add_argument("--skip-scenes", action="store_true", help="Skip scene boundary analysis")
    parser.add_argument("--skip-render", action="store_true", help="Only create transcript files")
    args = parser.parse_args()

    workspace = Path(__file__).resolve().parents[1]
    python = sys.executable
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        print("FFmpeg and ffprobe must both be available on PATH.", file=sys.stderr)
        return 2

    source = args.input.resolve() if args.input else None
    if source is not None and not source.is_file():
        print(f"Input video not found: {source}", file=sys.stderr)
        return 2

    if not args.skip_analysis:
        analyze = [python, str(workspace / "scripts" / "analyze_media.py")]
        if source:
            analyze.extend(["--input", str(source)])
        code = run_step("Media inventory", analyze)
        if code:
            return code

    if not args.skip_scenes:
        scene_analysis = [python, str(workspace / "scripts" / "analyze_scenes.py")]
        if source:
            scene_analysis.extend(["--input", str(source)])
        code = run_step("Scene boundary analysis", scene_analysis)
        if code:
            return code

    transcribe = [python, str(workspace / "scripts" / "transcribe_media.py"), "--model", args.model]
    if source:
        transcribe.extend(["--input", str(source)])
    code = run_step("Persian speech transcription", transcribe)
    if code:
        return code

    if not args.skip_render:
        render = [python, str(workspace / "scripts" / "render_draft.py")]
        if source:
            render.extend(["--input", str(source)])
        code = run_step("Vertical draft render", render)
        if code:
            return code

    print("\nPIPELINE COMPLETED. Review the transcript and rendered draft before using them.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
