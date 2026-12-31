#!/usr/bin/env python3
"""Transcribe the first source video locally with OpenAI Whisper.

Source videos and extracted transcripts stay on this computer. No media is uploaded.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from runtime_paths import configure_project_runtime, resolve_project_python

VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".mxf", ".avi", ".mkv", ".webm", ".mpg", ".mpeg"}


def srt_time(seconds: float) -> str:
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        raise ValueError("SRT timestamp must be a finite non-negative number.")
    try:
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError("SRT timestamp must be a finite non-negative number.")
        milliseconds = round(seconds * 1000)
    except (OverflowError, ValueError) as exc:
        raise ValueError("SRT timestamp must be a finite non-negative number.") from exc
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{millis:03}"


def load_whisper_model(whisper_module: Any, model_name: str, workspace: Path) -> Any:
    model_folder = workspace / "models" / "whisper"
    model_folder.mkdir(parents=True, exist_ok=True)
    return whisper_module.load_model(model_name, download_root=str(model_folder))


def main() -> int:
    parser = argparse.ArgumentParser(description="Transcribe a source video locally.")
    parser.add_argument("--model", default="small", help="Whisper model (default: small)")
    parser.add_argument("--language", default="fa", help="Speech language code (default: fa)")
    parser.add_argument("--input", type=Path, help="Optional source video path")
    parser.add_argument("--no-word-timestamps", action="store_true", help="Disable word-level timing (not recommended for highlighted captions)")
    args = parser.parse_args()

    workspace = Path(__file__).resolve().parents[1]
    configure_project_runtime(workspace)
    project_python = resolve_project_python(workspace, sys.executable)
    if os.path.normcase(str(Path(project_python).resolve())) != os.path.normcase(str(Path(sys.executable).resolve())):
        return subprocess.run(
            [project_python, str(Path(__file__).resolve()), *sys.argv[1:]],
            env=os.environ.copy(),
            check=False,
        ).returncode

    source_folder = workspace / "خام"
    output_folder = workspace / "Out" / "Analysis" / "transcript"
    output_folder.mkdir(parents=True, exist_ok=True)

    source = args.input
    if source is None:
        candidates = sorted(
            p for p in source_folder.iterdir()
            if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS
        ) if source_folder.exists() else []
        if not candidates:
            print(f"No source video found in: {source_folder}", file=sys.stderr)
            return 2
        source = candidates[0]

    source = source.resolve()
    if not source.is_file():
        print(f"Input video not found: {source}", file=sys.stderr)
        return 2
    if not shutil.which("ffmpeg"):
        print("FFmpeg is missing from PATH.", file=sys.stderr)
        return 2

    try:
        import whisper
    except ImportError:
        print("Whisper is not installed. Run: python -m pip install -U openai-whisper", file=sys.stderr)
        return 2

    print(f"Loading Whisper model: {args.model}")
    model = load_whisper_model(whisper, args.model, workspace)
    print(f"Transcribing locally: {source.name}")
    result: dict[str, Any] = model.transcribe(
        str(source),
        language=args.language,
        task="transcribe",
        fp16=False,
        verbose=False,
        word_timestamps=not args.no_word_timestamps,
    )

    stem = source.stem
    payload = {
        "source_file": source.name,
        "language": result.get("language", args.language),
        "model": args.model,
        "text": result.get("text", "").strip(),
        "segments": [
            {
                "id": int(segment.get("id", index)),
                "start": round(float(segment["start"]), 3),
                "end": round(float(segment["end"]), 3),
                "text": str(segment.get("text", "")).strip(),
                "words": [
                    {
                        "start": round(float(word["start"]), 3),
                        "end": round(float(word["end"]), 3),
                        "word": str(word.get("word", "")),
                        "probability": round(float(word.get("probability", 0.0)), 4),
                    }
                    for word in segment.get("words", [])
                    if "start" in word and "end" in word
                ],
            }
            for index, segment in enumerate(result.get("segments", []), start=1)
        ],
    }

    json_path = output_folder / f"{stem}.json"
    txt_path = output_folder / f"{stem}.txt"
    srt_path = output_folder / f"{stem}.srt"

    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    txt_path.write_text(payload["text"] + "\n", encoding="utf-8")

    srt_lines = []
    for index, segment in enumerate(payload["segments"], start=1):
        srt_lines.extend([
            str(index),
            f"{srt_time(segment['start'])} --> {srt_time(segment['end'])}",
            segment["text"],
            "",
        ])
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8-sig")

    print(f"Segments: {len(payload['segments'])}")
    print(f"JSON: {json_path}")
    print(f"SRT:  {srt_path}")
    print(f"TXT:  {txt_path}")
    print("Review the Persian transcript before using it for final cuts.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
