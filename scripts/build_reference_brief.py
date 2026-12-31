#!/usr/bin/env python3
"""Build a human/AI-readable editorial brief from every analyzed reference video."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def _pct(value: Any) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{value * 100:.1f}%"
    return "نامشخص"


def build_reference_brief(report_dir: Path, reference_folder: Path | None = None) -> dict[str, Any]:
    reports = sorted(report_dir.glob("*_motion_analysis.json"))
    if reference_folder is not None:
        from analyze_reference_motion import VIDEO_EXTENSIONS
        expected = {path.stem for path in reference_folder.iterdir()
                    if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS}
        reports = [path for path in reports
                   if path.name.removesuffix("_motion_analysis.json") in expected]
    if not reports:
        raise ValueError(f"No reference motion reports found in {report_dir}")

    references = []
    for path in reports:
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            references.append({"file": path.name, "status": "unreadable", "error": str(exc)})
            continue
        metadata = payload.get("metadata") or {}
        visual = payload.get("visual") or {}
        tracks = visual.get("text_motion_tracks") or []
        observations = visual.get("on_screen_text_observations") or []
        text_tracks = []
        for track in tracks:
            text_tracks.append({
                "examples": track.get("text_examples", []),
                "first_seen_seconds": track.get("first_seen_seconds"),
                "last_seen_seconds": track.get("last_seen_seconds"),
                "center_x_ratio": track.get("first_x"),
                "center_y_ratio": track.get("first_y"),
                "width_ratio": track.get("width_ratio"),
                "height_ratio": track.get("height_ratio"),
                "estimated_motion": track.get("estimated_motion", "unknown"),
                "estimated_color": track.get("text_color"),
                "ocr_confidence": track.get("average_ocr_confidence"),
                "samples": track.get("samples", 0),
            })
        references.append({
            "file": metadata.get("file") or path.name.removesuffix("_motion_analysis.json"),
            "status": payload.get("status", "unknown"),
            "duration_seconds": metadata.get("duration_seconds"),
            "frame_size": [metadata.get("width"), metadata.get("height")],
            "fps": metadata.get("fps"),
            "cut_count_estimate": visual.get("estimated_cut_count"),
            "cuts_per_minute_estimate": visual.get("estimated_cuts_per_minute"),
            "average_motion_magnitude": visual.get("average_optical_flow_magnitude"),
            "average_brightness": visual.get("average_brightness"),
            "average_contrast": visual.get("average_contrast"),
            "ocr_available": visual.get("ocr_available", False),
            "text_observation_count": len(observations),
            "text_tracks": text_tracks,
            "limitations": visual.get("limitations", []),
        })

    brief = {
        "schema_version": 1,
        "purpose": "Reference analysis for an AI video editor. Treat measured visual properties as evidence; do not copy OCR text as new captions.",
        "reference_count": len(references),
        "references": references,
        "editorial_instructions": [
            "Analyze every listed reference independently; do not silently ignore a file.",
            "Infer the intended role of each reference from its actual frames and content. If roles conflict or remain ambiguous, request clarification instead of guessing.",
            "Use reference typography, placement, scale, color, outline/shadow, animation, timing, shot rhythm, camera movement, transitions, and color treatment as separate style dimensions.",
            "OCR examples are evidence of text presence only. Never use reference OCR words as the new video's captions; captions must come from the source video's own transcript.",
            "Normalized x/y/width/height values are ratios of the reference frame, not pixels.",
            "Do not claim a font family, weight, outline, transition, or animation type unless directly measurable or visually verified. Mark uncertain properties as unknown and request visual review.",
            "Compare the generated edit against the reference and report which style properties were applied, not merely which analyses were run."
        ],
        "known_analysis_limits": [
            "OCR may miss Persian text or misread glyphs; use sampled frames/contact sheets for visual confirmation.",
            "Estimated text tracks can merge separate captions or split one animated caption.",
            "Optical flow is not a semantic understanding of camera movement or subject action.",
            "This report describes measurable evidence; a vision-language model or human visual review is still needed for nuanced style interpretation."
        ],
    }
    return brief


def render_markdown(brief: dict[str, Any]) -> str:
    lines = [
        "# گزارش تحلیل رفرنس تدوین",
        "",
        f"تعداد فایل‌های تحلیل‌شده: **{brief['reference_count']}**",
        "",
        "> این گزارش برای فهم سبک تدوین و انتقال آن به مدل هوش مصنوعی است. متن OCR رفرنس نباید به‌عنوان زیرنویس ویدئوی اصلی استفاده شود.",
        "",
    ]
    for index, ref in enumerate(brief["references"], 1):
        lines.extend([
            f"## {index}. {ref['file']}",
            "",
            f"- وضعیت تحلیل: {ref['status']}",
            f"- مدت: {ref.get('duration_seconds', 'نامشخص')} ثانیه",
            f"- ابعاد: {ref.get('frame_size', 'نامشخص')}",
            f"- تعداد کات تخمینی: {ref.get('cut_count_estimate', 'نامشخص')}",
            f"- ریتم کات تخمینی: {ref.get('cuts_per_minute_estimate', 'نامشخص')} کات در دقیقه",
            f"- OCR فعال: {ref.get('ocr_available', False)}",
            f"- مشاهده‌های متنی: {ref.get('text_observation_count', 0)}",
            "",
            "### نوشته‌ها و زیرنویس‌های شناسایی‌شده",
            "",
        ])
        if not ref.get("text_tracks"):
            lines.append("متن قابل‌ردیابی شناسایی نشد؛ این به معنی نبود نوشته در تصویر نیست.")
        for track_index, track in enumerate(ref.get("text_tracks", []), 1):
            examples = " / ".join(track.get("examples") or []) or "متن OCR نشده"
            lines.extend([
                f"**ردیابی {track_index}:** {examples}",
                f"- مرکز تقریبی: x={_pct(track.get('center_x_ratio'))}، y={_pct(track.get('center_y_ratio'))}",
                f"- اندازه نسبت به کادر: عرض {_pct(track.get('width_ratio'))}، ارتفاع {_pct(track.get('height_ratio'))}",
                f"- رنگ تخمینی: {track.get('estimated_color') or 'نامشخص'}",
                f"- حرکت تخمینی: {track.get('estimated_motion', 'نامشخص')}",
                f"- بازه مشاهده: {track.get('first_seen_seconds')} تا {track.get('last_seen_seconds')} ثانیه",
                f"- اطمینان OCR: {track.get('ocr_confidence', 'نامشخص')}",
                "",
            ])
        lines.extend(["### محدودیت‌ها", ""])
        for item in ref.get("limitations", []):
            lines.append(f"- {item}")
        lines.append("")
    lines.extend(["## دستورالعمل استفاده توسط مدل تدوین", ""])
    for instruction in brief["editorial_instructions"]:
        lines.append(f"- {instruction}")
    lines.extend(["", "## محدودیت‌های کلی تحلیل", ""])
    for item in brief["known_analysis_limits"]:
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report-dir", type=Path, required=True)
    parser.add_argument("--reference-folder", type=Path)
    parser.add_argument("--json-output", type=Path, required=True)
    parser.add_argument("--markdown-output", type=Path, required=True)
    args = parser.parse_args()
    try:
        brief = build_reference_brief(args.report_dir.resolve(), args.reference_folder.resolve() if args.reference_folder else None)
        json_output = args.json_output.resolve()
        markdown_output = args.markdown_output.resolve()
        json_output.parent.mkdir(parents=True, exist_ok=True)
        markdown_output.parent.mkdir(parents=True, exist_ok=True)
        json_output.write_text(json.dumps(brief, ensure_ascii=False, indent=2), encoding="utf-8")
        markdown_output.write_text(render_markdown(brief), encoding="utf-8")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Reference brief JSON: {json_output}")
    print(f"Reference brief Markdown: {markdown_output}")
    print(f"References included: {brief['reference_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
