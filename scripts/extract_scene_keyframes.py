#!/usr/bin/env python3
"""Extract one representative local thumbnail from the midpoint of each scene."""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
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


def scene_midpoints(report: dict) -> list[dict]:
    scenes = report.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise ValueError("Scene report contains no scenes.")
    duration = _finite_number(report.get("duration_seconds"))
    if duration is None or duration <= 0:
        raise ValueError("Scene report duration must be finite and positive.")
    samples = []
    previous_end = 0.0
    for index, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            raise ValueError(f"Scene {index} must be an object.")
        start = _finite_number(scene.get("start"))
        end = _finite_number(scene.get("end"))
        if (start is None or end is None or start < 0 or end <= start
                or end > duration + 0.05 or abs(start - previous_end) > 0.05):
            raise ValueError(f"Scene {index} has invalid or discontinuous timing.")
        samples.append({
            "scene": index,
            "start": round(start, 3),
            "end": round(end, 3),
            "timestamp": round((start + end) / 2, 3),
        })
        previous_end = end
    if abs(samples[0]["start"]) > 0.05 or abs(previous_end - duration) > 0.05:
        raise ValueError("Scene report does not cover the complete source duration.")
    return samples


def extract_keyframes(source: Path, report: dict, output_dir: Path) -> dict:
    samples = scene_midpoints(report)
    output_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for sample in samples:
        filename = f"scene_{sample['scene']:03d}_{sample['timestamp']:09.3f}s.jpg"
        destination = output_dir / filename
        command = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-ss", str(sample["timestamp"]), "-i", str(source),
            "-frames:v", "1", "-vf", "scale=640:-2",
            "-q:v", "3", str(destination),
        ]
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
        if result.returncode or not destination.is_file() or destination.stat().st_size == 0:
            raise RuntimeError(
                f"Could not extract keyframe for scene {sample['scene']}: "
                f"{result.stderr.strip() or 'empty image output'}"
            )
        results.append({
            **sample,
            "file": filename,
            "path": str(destination.resolve()),
            "size_bytes": destination.stat().st_size,
        })
    return {
        "schema_version": 1,
        "source_file": report.get("source_file"),
        "duration_seconds": report.get("duration_seconds"),
        "sampling": "One midpoint frame per detected scene",
        "keyframes": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--scenes", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    missing = [tool for tool in ("ffmpeg",) if not shutil.which(tool)]
    if missing:
        print("Missing required command(s): " + ", ".join(missing), file=sys.stderr)
        return 2
    source = args.input.resolve()
    if not source.is_file():
        print(f"Source video not found: {source}", file=sys.stderr)
        return 2
    try:
        report = json.loads(args.scenes.read_text(encoding="utf-8-sig"))
        if not isinstance(report, dict):
            raise ValueError("Scene report must be a JSON object.")
        result = extract_keyframes(source, report, args.output_dir.resolve())
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2

    manifest = args.output_dir.resolve() / "keyframes.json"
    manifest.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Extracted {len(result['keyframes'])} scene keyframe(s).")
    print(f"Keyframe manifest: {manifest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
