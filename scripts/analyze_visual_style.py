#!/usr/bin/env python3
"""Compare source/reference scene keyframes using lightweight visual-style descriptors.

This is a color/tonality similarity aid only; it does not recognize subjects or meaning.
"""
from __future__ import annotations

import argparse
import json
import math
import html
import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

WIDTH = 32
HEIGHT = 32
PIXELS = WIDTH * HEIGHT
WEIGHTS = {"histogram": 0.55, "brightness": 0.15, "saturation": 0.10, "warmth": 0.10, "edge": 0.10}


def _finite_number(value: object, message: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(message)
    try:
        number = float(value)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError(message) from exc
    if not math.isfinite(number):
        raise ValueError(message)
    return number


def describe_rgb(data: bytes) -> dict:
    if len(data) != PIXELS * 3:
        raise ValueError(f"Expected exactly {PIXELS * 3} RGB bytes.")
    histogram = [0] * 24
    luminance = []
    saturations = []
    warmth = []
    for offset in range(0, len(data), 3):
        red, green, blue = data[offset:offset + 3]
        histogram[red // 32] += 1
        histogram[8 + green // 32] += 1
        histogram[16 + blue // 32] += 1
        luminance.append(0.2126 * red + 0.7152 * green + 0.0722 * blue)
        saturations.append(max(red, green, blue) - min(red, green, blue))
        warmth.append(red - blue)
    histogram = [value / PIXELS for value in histogram]
    edge_total = 0.0
    edge_count = 0
    for y in range(HEIGHT):
        for x in range(WIDTH):
            current = luminance[y * WIDTH + x]
            if x + 1 < WIDTH:
                edge_total += abs(current - luminance[y * WIDTH + x + 1])
                edge_count += 1
            if y + 1 < HEIGHT:
                edge_total += abs(current - luminance[(y + 1) * WIDTH + x])
                edge_count += 1
    return {
        "histogram": histogram,
        "brightness": sum(luminance) / PIXELS / 255,
        "saturation": sum(saturations) / PIXELS / 255,
        "warmth": (sum(warmth) / PIXELS + 255) / 510,
        "edge": (edge_total / max(1, edge_count)) / 255,
    }


def validate_descriptor(descriptor: dict, label: str = "descriptor") -> None:
    if not isinstance(descriptor, dict):
        raise ValueError(f"{label} must be an object.")
    histogram = descriptor.get("histogram")
    if not isinstance(histogram, list) or len(histogram) != 24:
        raise ValueError(f"{label} histogram must contain exactly 24 values.")
    values = [*histogram]
    for key in ("brightness", "saturation", "warmth", "edge"):
        values.append(descriptor.get(key))
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{label} contains a non-numeric descriptor value.")
        try:
            normalized = float(value)
        except (OverflowError, TypeError, ValueError) as exc:
            raise ValueError(f"{label} values must be finite and within [0, 1].") from exc
        if not math.isfinite(normalized) or not 0 <= normalized <= 1:
            raise ValueError(f"{label} values must be finite and within [0, 1].")


def descriptor_distance_breakdown(left: dict, right: dict) -> dict:
    validate_descriptor(left, "Left visual descriptor")
    validate_descriptor(right, "Right visual descriptor")
    histogram = sum(abs(a - b) for a, b in zip(left["histogram"], right["histogram"])) / 6
    return {
        "histogram": min(1.0, histogram),
        "brightness": min(1.0, abs(left["brightness"] - right["brightness"])),
        "saturation": min(1.0, abs(left["saturation"] - right["saturation"])),
        "warmth": min(1.0, abs(left["warmth"] - right["warmth"])),
        "edge": min(1.0, abs(left["edge"] - right["edge"])),
    }


def descriptor_distance(left: dict, right: dict) -> float:
    distances = descriptor_distance_breakdown(left, right)
    return sum(WEIGHTS[key] * value for key, value in distances.items())


def align_visual_sequences(source_items: list[dict], reference_items: list[dict],
                           source_descriptors: list[dict], reference_descriptors: list[dict]) -> dict:
    """Monotonic dynamic-time-warping alignment of two shot sequences."""
    if not source_items or not reference_items:
        raise ValueError("Sequence alignment requires non-empty source and reference shots.")
    if len(source_items) != len(source_descriptors) or len(reference_items) != len(reference_descriptors):
        raise ValueError("Sequence alignment descriptors do not match shot counts.")

    for label, items in (("Source", source_items), ("Reference", reference_items)):
        previous_scene = 0
        previous_timestamp = -1.0
        for index, item in enumerate(items, 1):
            if not isinstance(item, dict):
                raise ValueError(f"{label} shot {index} must be an object.")
            scene = item.get("scene")
            timestamp = item.get("timestamp")
            if isinstance(scene, bool) or not isinstance(scene, int) or scene <= previous_scene:
                raise ValueError(f"{label} scene numbers must be positive and strictly increasing.")
            timestamp = _finite_number(
                timestamp, f"{label} timestamps must be finite, non-negative, and non-decreasing."
            )
            if timestamp < 0 or timestamp < previous_timestamp:
                raise ValueError(f"{label} timestamps must be finite, non-negative, and non-decreasing.")
            previous_scene, previous_timestamp = scene, timestamp
    for index, descriptor in enumerate(source_descriptors, 1):
        validate_descriptor(descriptor, f"Source descriptor {index}")
    for index, descriptor in enumerate(reference_descriptors, 1):
        validate_descriptor(descriptor, f"Reference descriptor {index}")

    def duration_profile(items: list[dict]) -> list[float] | None:
        has_any_interval = any("start" in item or "end" in item for item in items)
        has_all_intervals = all("start" in item and "end" in item for item in items)
        if has_any_interval and not has_all_intervals:
            raise ValueError("Shot duration metadata must include start and end for every shot.")
        if not has_all_intervals:
            return None
        durations = []
        previous_end = None
        for index, item in enumerate(items, 1):
            start_value, end_value = item.get("start"), item.get("end")
            start = _finite_number(start_value, f"Shot {index} duration metadata must be numeric and finite.")
            end = _finite_number(end_value, f"Shot {index} duration metadata must be numeric and finite.")
            timestamp = _finite_number(
                item["timestamp"], f"Shot {index} timestamp must be finite."
            )
            if start < 0 or end <= start:
                raise ValueError(f"Shot {index} has invalid finite duration metadata.")
            if previous_end is not None and abs(start - previous_end) > 0.06:
                raise ValueError("Scene intervals must be chronological and contiguous.")
            if abs((start + end) / 2 - timestamp) > 0.06:
                raise ValueError(f"Shot {index} timestamp does not match its interval midpoint.")
            durations.append(end - start)
            previous_end = end
        median_duration = sorted(durations)[len(durations) // 2]
        if len(durations) % 2 == 0:
            median_duration = (sorted(durations)[len(durations) // 2 - 1] + median_duration) / 2
        return [value / median_duration for value in durations]

    source_duration_profile = duration_profile(source_items)
    reference_duration_profile = duration_profile(reference_items)
    use_duration = source_duration_profile is not None and reference_duration_profile is not None

    rows, columns = len(source_items), len(reference_items)
    costs = []
    visual_costs = []
    duration_costs = []
    for i in range(rows):
        row = []
        visual_row = []
        duration_row = []
        for j in range(columns):
            visual = descriptor_distance(source_descriptors[i], reference_descriptors[j])
            duration = (
                min(1.0, abs(math.log(source_duration_profile[i] / reference_duration_profile[j])) / math.log(8))
                if use_duration else 0.0
            )
            combined = 0.85 * visual + 0.15 * duration if use_duration else visual
            row.append(combined)
            visual_row.append(visual)
            duration_row.append(duration)
        costs.append(row)
        visual_costs.append(visual_row)
        duration_costs.append(duration_row)

    dp = [[float("inf")] * columns for _ in range(rows)]
    previous = [[None] * columns for _ in range(rows)]
    dp[0][0] = costs[0][0]
    for i in range(rows):
        for j in range(columns):
            if i == 0 and j == 0:
                continue
            options = []
            if i > 0 and j > 0:
                options.append((dp[i - 1][j - 1], i - 1, j - 1))
            if i > 0:
                options.append((dp[i - 1][j], i - 1, j))
            if j > 0:
                options.append((dp[i][j - 1], i, j - 1))
            best, pi, pj = min(options, key=lambda value: value[0])
            dp[i][j] = best + costs[i][j]
            previous[i][j] = (pi, pj)

    path = []
    i, j = rows - 1, columns - 1
    while True:
        path.append({
            "source_scene": source_items[i]["scene"],
            "reference_scene": reference_items[j]["scene"],
            "alignment_distance": round(costs[i][j], 4),
            "visual_distance": round(visual_costs[i][j], 4),
            "relative_duration_distance": round(duration_costs[i][j], 4) if use_duration else None,
        })
        if i == 0 and j == 0:
            break
        i, j = previous[i][j]
    path.reverse()
    return {
        "method": ("Monotonic dynamic time warping over visual descriptors (85%) and within-video relative shot duration (15%); sequence order is preserved."
                   if use_duration else
                   "Monotonic dynamic time warping over per-shot visual descriptors; duration metadata unavailable, so alignment is visual-only."),
        "path": path,
        "mean_alignment_distance": round(sum(item["alignment_distance"] for item in path) / len(path), 4),
        "mean_visual_distance": round(sum(item["visual_distance"] for item in path) / len(path), 4),
        "duration_aware": use_duration,
        "path_length": len(path),
        "source_scene_coverage": round(len({item["source_scene"] for item in path}) / rows, 4),
        "reference_scene_coverage": round(len({item["reference_scene"] for item in path}) / columns, 4),
        "requires_human_review": True,
        "automatic_edits_applied": 0,
        "limitations": [
            "Alignment uses broad color and tonal descriptors only; it does not recognize subjects, speech, or editorial meaning.",
            "Repeated path entries and skipped shots are possible; inspect the actual footage before using the alignment.",
        ],
    }


def read_manifest(path: Path) -> list[dict]:
    try:
        manifest = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read keyframe manifest {path}: {exc}") from exc
    if not isinstance(manifest, dict) or not isinstance(manifest.get("keyframes"), list) or not manifest["keyframes"]:
        raise ValueError(f"Keyframe manifest must contain a non-empty keyframes list: {path}")
    base = path.resolve().parent
    result = []
    previous_scene = 0
    previous_timestamp = -1.0
    previous_end = None
    interval_mode = any(
        isinstance(item, dict) and ("start" in item or "end" in item)
        for item in manifest["keyframes"]
    )
    if interval_mode and any(
        not isinstance(item, dict) or "start" not in item or "end" not in item
        for item in manifest["keyframes"]
    ):
        raise ValueError("Keyframe manifest must provide start and end for every scene interval.")
    for index, item in enumerate(manifest["keyframes"], 1):
        if not isinstance(item, dict):
            raise ValueError(f"Manifest entry {index} must be an object.")
        filename = item.get("file")
        if not isinstance(filename, str) or Path(filename).name != filename:
            raise ValueError(f"Manifest entry {index} has an unsafe filename.")
        image = (base / filename).resolve()
        if image.parent != base or image.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
            raise ValueError(f"Manifest entry {index} points outside its folder or has an unsupported image type.")
        if not image.is_file() or image.stat().st_size == 0:
            raise ValueError(f"Keyframe image is missing or empty: {image}")
        try:
            raw_scene = item["scene"]
            raw_timestamp = item["timestamp"]
            if (isinstance(raw_scene, bool) or not isinstance(raw_scene, (int, float))
                    or not math.isfinite(raw_scene) or int(raw_scene) != raw_scene):
                raise ValueError
            scene = int(raw_scene)
            if (isinstance(raw_timestamp, bool)
                    or not isinstance(raw_timestamp, (int, float))):
                raise ValueError
            timestamp = float(raw_timestamp)
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"Manifest entry {index} scene and timestamp must be numeric and finite.") from exc
        if (scene <= previous_scene or not math.isfinite(timestamp)
                or timestamp < 0 or timestamp <= previous_timestamp):
            raise ValueError(f"Manifest entry {index} has invalid or out-of-order scene metadata.")
        previous_scene, previous_timestamp = scene, timestamp
        entry = {"scene": scene, "timestamp": timestamp, "file": filename, "path": image}
        if "start" in item or "end" in item:
            start_value, end_value = item.get("start"), item.get("end")
            start = _finite_number(
                start_value, f"Manifest entry {index} scene interval values must be numeric and finite."
            )
            end = _finite_number(
                end_value, f"Manifest entry {index} scene interval values must be numeric and finite."
            )
            if (start < 0 or end <= start
                    or abs((start + end) / 2 - timestamp) > 0.06):
                raise ValueError(f"Manifest entry {index} has invalid scene interval.")
            if previous_end is not None and abs(start - previous_end) > 0.06:
                raise ValueError("Keyframe scene intervals must be chronological and contiguous.")
            previous_end = end
            entry.update({"start": start, "end": end})
        result.append(entry)
    if interval_mode and abs(result[0]["start"]) > 0.06:
        raise ValueError("Keyframe scene intervals must start at zero.")
    manifest_duration = manifest.get("duration_seconds")
    if interval_mode and manifest_duration is not None:
        manifest_duration = _finite_number(
            manifest_duration, "Keyframe manifest duration must be numeric and finite, and positive."
        )
        if (manifest_duration <= 0
                or abs(result[-1]["end"] - manifest_duration) > 0.06):
            raise ValueError("Keyframe scene intervals must cover the manifest duration.")
    return result


def extract_descriptor(image: Path, ffmpeg: str = "ffmpeg") -> dict:
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(image),
        "-frames:v", "1", "-vf", f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2:black",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ]
    result = subprocess.run(command, capture_output=True)
    if result.returncode:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"FFmpeg could not decode keyframe {image}: {detail}")
    return describe_rgb(result.stdout)


def analyze_visual_style(source_manifest: Path, reference_manifest: Path, ffmpeg: str = "ffmpeg") -> dict:
    source_items = read_manifest(source_manifest)
    reference_items = read_manifest(reference_manifest)
    reference_descriptors = [extract_descriptor(item["path"], ffmpeg) for item in reference_items]
    source_descriptors = [extract_descriptor(item["path"], ffmpeg) for item in source_items]
    sequence_alignment = align_visual_sequences(
        source_items, reference_items, source_descriptors, reference_descriptors
    )
    source_results = []
    for source, descriptor in zip(source_items, source_descriptors):
        matches = []
        for reference, reference_descriptor in zip(reference_items, reference_descriptors):
            breakdown = descriptor_distance_breakdown(descriptor, reference_descriptor)
            distance = sum(WEIGHTS[key] * value for key, value in breakdown.items())
            matches.append({
                "reference_scene": reference["scene"],
                "reference_timestamp": round(reference["timestamp"], 3),
                "visual_similarity": round(max(0.0, 1.0 - distance), 4),
                "distance": round(distance, 4),
                "distance_breakdown": {key: round(value, 4) for key, value in breakdown.items()},
            })
        matches.sort(key=lambda item: (item["distance"], item["reference_scene"]))
        best_match = matches[0]
        best_reference_index = next(
            index for index, item in enumerate(reference_items)
            if item["scene"] == best_match["reference_scene"]
        )
        best_reference_descriptor = reference_descriptors[best_reference_index]
        source_brightness = descriptor["brightness"]
        source_saturation = descriptor["saturation"]
        reference_brightness = best_reference_descriptor["brightness"]
        reference_saturation = best_reference_descriptor["saturation"]
        color_match = {
            "reference_scene": best_match["reference_scene"],
            "visual_similarity": best_match["visual_similarity"],
            "brightness": round(
                min(1.25, max(0.8, reference_brightness / source_brightness))
                if source_brightness > 0.02 else 1.0, 4
            ),
            "saturation": round(
                min(1.3, max(0.7, reference_saturation / source_saturation))
                if source_saturation > 0.02 else 1.0, 4
            ),
            "warmth_delta": round(
                max(-0.25, min(0.25, best_reference_descriptor["warmth"] - descriptor["warmth"])), 4
            ),
            "applicable": best_match["visual_similarity"] >= 0.5,
            "requires_human_review": True,
        }
        source_results.append({
            "source_scene": source["scene"],
            "source_timestamp": round(source["timestamp"], 3),
            "source_file": source["file"],
            "color_match": color_match,
            "closest_reference_scenes": [
                {**match, "reference_file": next(item["file"] for item in reference_items if item["scene"] == match["reference_scene"])}
                for match in matches[:min(3, len(matches))]
            ],
            "decision": "REVIEW",
            "requires_human_review": True,
        })
    return {
        "schema_version": 1,
        "method": "32x32 RGB histogram, brightness, saturation, red-blue warmth, and luminance edge-density comparison.",
        "source_keyframe_count": len(source_items),
        "reference_keyframe_count": len(reference_items),
        "matches": source_results,
        "sequence_alignment": sequence_alignment,
        "automatic_edits_applied": 0,
        "limitations": [
            "Visual similarity measures broad color and tonal properties, not people, objects, actions, speech, or semantic meaning.",
            "Different shots can have similar colors; the nearest match is not proof that two shots serve the same editorial purpose.",
            "Compare the actual frames and reference context before making any edit decision.",
        ],
    }


def build_html_report(report: dict, source_manifest: Path, reference_manifest: Path, output_path: Path) -> str:
    source_items = {item["scene"]: item for item in read_manifest(source_manifest)}
    reference_items = {item["scene"]: item for item in read_manifest(reference_manifest)}

    def image_url(image_path: Path) -> str:
        relative = os.path.relpath(image_path, output_path.resolve().parent)
        return quote(relative.replace("\\", "/"), safe="/")

    rows = []
    for match in report["matches"]:
        source = source_items[match["source_scene"]]
        source_url = image_url(source["path"])
        candidates = []
        for candidate in match["closest_reference_scenes"]:
            reference = reference_items[candidate["reference_scene"]]
            reference_url = image_url(reference["path"])
            candidates.append(
                '<div class="candidate">'
                f'<img src="{html.escape(reference_url, quote=True)}" alt="Reference scene {candidate["reference_scene"]}">'
                f'<div><strong>Reference scene {candidate["reference_scene"]}</strong>'
                f'<br>{candidate["visual_similarity"]:.1%} broad visual similarity'
                f'<br><small>{candidate["reference_timestamp"]:.2f}s</small>'
                f'<br><small>Color {candidate["distance_breakdown"]["histogram"]:.2f} · '
                f'Light {candidate["distance_breakdown"]["brightness"]:.2f} · '
                f'Saturation {candidate["distance_breakdown"]["saturation"]:.2f} · '
                f'Warmth {candidate["distance_breakdown"]["warmth"]:.2f} · '
                f'Edges {candidate["distance_breakdown"]["edge"]:.2f}</small></div></div>'
            )
        rows.append(
            '<section class="match">'
            f'<div class="source"><img src="{html.escape(source_url, quote=True)}" alt="Source scene {match["source_scene"]}">'
            f'<div><strong>Source scene {match["source_scene"]}</strong><br><small>{match["source_timestamp"]:.2f}s</small></div></div>'
            f'<div class="candidates">{"".join(candidates)}</div></section>'
        )
    alignment = report.get("sequence_alignment", {})
    alignment_path = alignment.get("path", [])
    alignment_rows = "".join(
        f'<tr><td>{item["source_scene"]}</td><td>{item["reference_scene"]}</td>'
        f'<td>{item["visual_distance"]:.4f}</td>'
        f'<td>{item["relative_duration_distance"] if item["relative_duration_distance"] is not None else "n/a"}</td>'
        f'<td>{item["alignment_distance"]:.4f}</td></tr>'
        for item in alignment_path
    )
    alignment_html = (
        '<h2>Monotonic sequence alignment</h2>'
        f'<p>{html.escape(alignment.get("method", "Sequence alignment review"))}</p>'
        f'<p>Mean alignment distance: {alignment.get("mean_alignment_distance", "n/a")} · '
        f'Mean visual distance: {alignment.get("mean_visual_distance", "n/a")}</p>'
        f'<p>Path length: {alignment.get("path_length", len(alignment_path))} · '
        f'Source scene coverage: {alignment.get("source_scene_coverage", 0):.1%} · '
        f'Reference scene coverage: {alignment.get("reference_scene_coverage", 0):.1%} · '
        f'Duration-aware: {"yes" if alignment.get("duration_aware") else "no"}</p>'
        '<table><thead><tr><th>Source scene</th><th>Reference scene</th><th>Visual distance</th>'
        '<th>Relative duration distance</th><th>Combined distance</th></tr></thead>'
        f'<tbody>{alignment_rows}</tbody></table>'
    ) if alignment_path else ""
    limitations = "".join(f"<li>{html.escape(item)}</li>" for item in report["limitations"])
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Source / Reference Visual Style Review</title>
<style>
body{{font-family:Arial,sans-serif;margin:24px;background:#f4f6f8;color:#202833}}
h1{{font-size:24px}} .notice{{padding:14px;background:#fff4d6;border-radius:8px;line-height:1.5}}
.match{{display:grid;grid-template-columns:minmax(180px,1fr) 3fr;gap:16px;padding:16px;margin:14px 0;background:white;border:1px solid #dce2e8;border-radius:10px}}
.source,.candidate{{display:flex;gap:12px;align-items:center;min-width:0}}
.source img{{width:180px;max-width:42%;height:auto;object-fit:contain;background:#111}}
.candidates{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}}
.candidate{{display:block}} .candidate img{{width:100%;height:auto;max-height:180px;object-fit:contain;background:#111}}
small{{color:#687586}} ul{{line-height:1.6}} table{{border-collapse:collapse;background:white;width:100%;max-width:680px}} th,td{{padding:8px 12px;border:1px solid #dce2e8;text-align:left}}
@media(max-width:720px){{.match{{grid-template-columns:1fr}}.candidates{{grid-template-columns:1fr}}.source img{{width:120px}}}}
</style></head><body>
<h1>Source / Reference Visual Style Review</h1>
<p class="notice">Similarity is based only on broad color and tonal descriptors. It does not identify subjects or editorial meaning. Treat every match as a manual review suggestion; no edits were applied.</p>
<p>Source keyframes: {report["source_keyframe_count"]} · Reference keyframes: {report["reference_keyframe_count"]}</p>
{"".join(rows)}
{alignment_html}
<h2>Limitations</h2><ul>{limitations}</ul>
</body></html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-manifest", type=Path, required=True)
    parser.add_argument("--reference-manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--html-output", type=Path, help="Optional browser-viewable visual comparison report")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    args = parser.parse_args()
    if not shutil.which(args.ffmpeg):
        print(f"FFmpeg not found: {args.ffmpeg}", file=sys.stderr)
        return 2
    try:
        report = analyze_visual_style(args.source_manifest, args.reference_manifest, args.ffmpeg)
        output = args.output.resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        if args.html_output is not None:
            html_output = args.html_output.resolve()
            html_output.parent.mkdir(parents=True, exist_ok=True)
            html_output.write_text(build_html_report(report, args.source_manifest, args.reference_manifest, html_output), encoding="utf-8")
    except (OSError, UnicodeError, ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"Visual style comparison: {output}")
    print(f"Compared {report['source_keyframe_count']} source and {report['reference_keyframe_count']} reference keyframes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
