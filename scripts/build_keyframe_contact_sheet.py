#!/usr/bin/env python3
"""Build a local browser-viewable contact sheet from extracted scene keyframes."""

from __future__ import annotations

import argparse
import html
import json
import math
import sys
from pathlib import Path


def _finite_number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Expected a finite number.")
    try:
        number = float(value)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError("Expected a finite number.") from exc
    if not math.isfinite(number):
        raise ValueError("Expected a finite number.")
    return number


def build_contact_sheet(manifest_path: Path, output_path: Path, columns: int = 3) -> int:
    if isinstance(columns, bool) or not isinstance(columns, int) or columns < 1 or columns > 8:
        raise ValueError("Columns must be between 1 and 8.")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read keyframe manifest: {exc}") from exc
    if not isinstance(manifest, dict) or not isinstance(manifest.get("keyframes"), list):
        raise ValueError("Keyframe manifest must contain a keyframes list.")
    entries = manifest["keyframes"]
    if not entries:
        raise ValueError("Keyframe manifest contains no images.")

    cards = []
    base_dir = manifest_path.resolve().parent
    for index, item in enumerate(entries, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Keyframe entry {index} must be an object.")
        filename = item.get("file")
        if (not isinstance(filename, str) or not filename or filename in {".", ".."}
                or "/" in filename or "\\" in filename or Path(filename).name != filename):
            raise ValueError(f"Keyframe entry {index} has an unsafe filename.")
        image_path = (base_dir / filename).resolve()
        if image_path.parent != base_dir or image_path.suffix.lower() not in {".jpg", ".jpeg"}:
            raise ValueError(f"Keyframe entry {index} points outside the keyframe folder.")
        if not image_path.is_file() or image_path.stat().st_size == 0:
            raise ValueError(f"Keyframe image is missing or empty: {filename}")
        try:
            if isinstance(item["scene"], bool):
                raise ValueError("Scene must be an integer.")
            scene_number = _finite_number(item["scene"])
            if not scene_number.is_integer():
                raise ValueError("Scene must be an integer.")
            scene = int(scene_number)
            timestamp = _finite_number(item["timestamp"])
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"Keyframe entry {index} has invalid scene metadata.") from exc
        if scene < 1 or timestamp < 0:
            raise ValueError(f"Keyframe entry {index} has invalid scene metadata.")
        cards.append(
            '<article class="card">'
            f'<img loading="lazy" src="{html.escape(filename, quote=True)}" '
            f'alt="Scene {scene} at {timestamp:.3f} seconds">'
            f'<div class="caption"><strong>Scene {scene}</strong>'
            f'<span>{timestamp:.3f}s</span></div></article>'
        )

    title = html.escape(str(manifest.get("source_file") or "Scene keyframes"))
    duration = html.escape(str(manifest.get("duration_seconds", "")))
    document = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Keyframes — {title}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;padding:24px;background:#eef1f5;color:#202936;
font:15px/1.5 Arial,sans-serif}}header{{max-width:1500px;margin:0 auto 20px}}
h1{{font-size:22px;margin:0 0 4px}}.meta{{color:#657184}}
.grid{{max-width:1500px;margin:auto;display:grid;grid-template-columns:repeat({columns},minmax(0,1fr));gap:16px}}
.card{{min-width:0;background:#fff;border:1px solid #dce2e9;border-radius:10px;overflow:hidden}}
.card img{{display:block;width:100%;height:220px;object-fit:contain;background:#161b22}}
.caption{{display:flex;justify-content:space-between;gap:12px;padding:10px 12px}}
@media(max-width:900px){{.grid{{grid-template-columns:repeat(2,minmax(0,1fr))}}}}
@media(max-width:560px){{body{{padding:12px}}.grid{{grid-template-columns:1fr}}}}
</style>
</head>
<body>
<header><h1>Scene keyframes</h1><div class="meta">{title} · {len(cards)} scenes · {duration}s</div></header>
<main class="grid">{''.join(cards)}</main>
</body>
</html>
"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(document, encoding="utf-8")
    return len(cards)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--columns", type=int, default=3)
    args = parser.parse_args()
    output = args.output or args.manifest.parent / "contact_sheet.html"
    try:
        count = build_contact_sheet(args.manifest, output, args.columns)
    except (OSError, UnicodeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"Contact sheet: {output.resolve()} ({count} frames)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
