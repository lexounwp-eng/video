#!/usr/bin/env python3
"""Create a local delivery inventory for the artifacts produced by the pipeline."""

from __future__ import annotations

import argparse
import html
import json
import sys
import math
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
from urllib.parse import quote


def _finite_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except (OverflowError, ValueError):
        return None
    return number if math.isfinite(number) else None


def build_manifest(
    workspace: Path,
    source: Path,
    *,
    has_reference: bool = False,
    reference: Path | None = None,
    skip_analysis: bool = False,
    skip_scenes: bool = False,
    skip_render: bool = False,
    has_graphics: bool = False,
    run_started_at: float | None = None,
    profile: str = "industrial_documentary",
    width: int = 1920,
    height: int = 1080,
) -> dict:
    workspace = workspace.resolve()
    source = source.resolve()
    if profile not in {"industrial_documentary", "clinic", "advertising"}:
        raise ValueError("Unknown editorial profile.")
    for label, dimension in (("width", width), ("height", height)):
        if isinstance(dimension, bool) or not isinstance(dimension, int) or dimension <= 0 or dimension % 2:
            raise ValueError(f"Output {label} must be a positive even integer.")
    if not source.is_file():
        raise ValueError(f"Source media does not exist: {source}")
    if run_started_at is not None:
        run_started_at = _finite_number(run_started_at)
        if run_started_at is None or run_started_at <= 0:
            raise ValueError("Run start timestamp must be finite and positive.")
    if has_reference and reference is None:
        raise ValueError("A reference path is required when reference artifacts are requested.")
    if reference is not None:
        reference = reference.resolve()
        if not reference.is_file():
            raise ValueError(f"Reference media does not exist: {reference}")
        if os.path.samefile(source, reference):
            raise ValueError("Source and reference videos must be different files.")

    stem = source.stem
    analysis = workspace / "Out" / "Analysis"
    transcript = analysis / "transcript"
    audio = analysis / "audio"
    edit = analysis / "edit_plan"
    artifacts = []

    def add(name: str, path: Path, category: str, required: bool = True,
            requested: bool = True, note: str = "") -> None:
        stat = None
        if not requested:
            status = "not_requested"
            size = None
        elif path.is_file():
            stat = path.stat()
            size = stat.st_size
            if size == 0:
                status = "empty"
            elif run_started_at is not None and stat.st_mtime < run_started_at - 2.0:
                status = "stale"
            elif path.suffix.lower() == ".json":
                try:
                    payload = json.loads(path.read_text(encoding="utf-8-sig"))
                    if not isinstance(payload, dict):
                        status = "invalid"
                    else:
                        status = "available"
                except (OSError, UnicodeError, json.JSONDecodeError):
                    status = "invalid"
            else:
                status = "available"
        else:
            status = "missing"
            size = None
        try:
            display_path = path.resolve().relative_to(workspace).as_posix()
        except ValueError:
            display_path = str(path.resolve())
        artifacts.append({
            "name": name,
            "category": category,
            "path": display_path,
            "status": status,
            "required": bool(required and requested),
            "size_bytes": size,
            "modified_timestamp": stat.st_mtime if stat is not None else None,
            "note": note,
        })

    add("Media inventory", analysis / "media_inventory.json", "analysis",
        requested=not skip_analysis)
    add("Source scene boundaries", analysis / "scenes" / f"{stem}_scenes.json",
        "analysis", requested=not skip_scenes)
    add("Source keyframe manifest", analysis / "keyframes" / stem / "keyframes.json",
        "analysis", requested=not skip_scenes)
    add("Source contact sheet", analysis / "keyframes" / stem / "contact_sheet.html",
        "analysis", requested=not skip_scenes)
    add("Audio analysis", audio / f"{stem}_audio.json", "audio",
        requested=not skip_scenes)
    add("Speech and pause map", audio / f"{stem}_speech_map.json", "audio",
        requested=not skip_scenes)

    for ext in ("json", "srt", "txt"):
        add(f"Whisper transcript ({ext.upper()})", transcript / f"{stem}.{ext}",
            "transcript")
    add("Clean Persian subtitles", transcript / f"{stem}_clean.srt", "transcript")
    add("Subtitle preparation report", transcript / f"{stem}_clean.json", "transcript")
    add("Editable After Effects subtitle JSX", workspace / "Out" / "Delivery" / f"{stem}_after_effects_subtitles.jsx",
        "adobe", required=False,
        note="Run inside After Effects to create a native composition with individually editable subtitle text layers.")
    add("After Effects native subtitle project", workspace / "Out" / "Delivery" / f"{stem}_AfterEffects_Subtitles.aep",
        "adobe", required=False,
        note="Created by running the generated JSX inside After Effects; contains the source footage/audio and editable subtitle layers.")
    add("Word-highlight subtitles", transcript / f"{stem}_word_highlight.ass",
        "transcript", required=False, note="Optional; the renderer falls back to clean SRT.")

    add("Reviewable edit plan", edit / f"{stem}_edit_plan.json", "edit",
        requested=not skip_scenes)
    add("FCPXML interchange timeline", edit / f"{stem}_fcpxml.fcpxml", "interchange",
        requested=not skip_scenes,
        note="Modern Final Cut Pro XML interchange; not directly importable by Premiere Pro.")
    add("Premiere FCP7 XML timeline", edit / f"{stem}_premiere.xml", "adobe",
        requested=not skip_scenes,
        note="Legacy Final Cut Pro 7 XML (XMEML v5) for Premiere Pro import; review after import.")
    add("Premiere review marker sidecar (TSV)", edit / f"{stem}_premiere_markers.tsv", "adobe",
        requested=not skip_scenes,
        note="Optional marker import in the Premiere JSX helper; all trim suggestions remain unapproved.")
    add("Premiere review marker report (JSON)", edit / f"{stem}_premiere_markers.json", "adobe",
        requested=not skip_scenes,
        note="Machine-readable source for the Premiere marker sidecar.")
    add("OpenTimelineIO review timeline", edit / f"{stem}_review.otio", "adobe",
        requested=not skip_scenes)
    add("Kaveh Video Studio multitrack timeline project",
        edit / f"{stem}_timeline_project.json", "edit",
        requested=not skip_scenes,
        note="Versioned internal timeline with frame-accurate video/audio/subtitle/marker tracks; all proposed edits require human approval.")
    add("CMX 3600 review EDL", edit / f"{stem}_review.edl", "adobe",
        required=False, requested=not skip_scenes,
        note="Optional when the source frame rate is unsupported by CMX 3600.")
    add("Pause-trim proposal timeline", edit / f"{stem}_pause_trim_proposal.otio",
        "edit", requested=not skip_scenes,
        note="Review-only proposal; no automatic cuts are applied.")

    reference_stem = reference.stem if reference is not None else stem
    add("Reference scene boundaries",
        analysis / "reference" / f"{reference_stem}_scenes.json",
        "reference", requested=has_reference)
    add("Reference keyframe manifest",
        analysis / "keyframes" / f"{reference_stem}_reference" / "keyframes.json",
        "reference", requested=has_reference)
    add("Reference contact sheet",
        analysis / "keyframes" / f"{reference_stem}_reference" / "contact_sheet.html",
        "reference", requested=has_reference)
    add("Shot-rhythm comparison",
        edit / f"{stem}_rhythm_comparison.json", "reference",
        requested=has_reference)
    add("Visual-style comparison (JSON)",
        edit / f"{stem}_visual_style_comparison.json", "reference",
        requested=has_reference)
    add("Visual-style comparison (HTML)",
        edit / f"{stem}_visual_style_comparison.html", "reference",
        requested=has_reference)
    add("Reference edit review (JSON)",
        edit / f"{stem}_reference_edit_review.json", "reference",
        requested=has_reference)
    add("Reference edit review (HTML)",
        edit / f"{stem}_reference_edit_review.html", "reference",
        requested=has_reference)

    add("Graphics overlay ASS", analysis / "graphics" / f"{stem}_graphics.ass",
        "graphics", required=False, requested=has_graphics and not skip_render)
    draft = workspace / "Out" / "Drafts" / f"{stem}_draft.mp4"
    add("Rendered draft MP4", draft, "render", requested=not skip_render)
    add("Rendered draft verification report", draft.with_suffix(".json"),
        "render", requested=not skip_render)

    missing = [item["name"] for item in artifacts
               if item["required"] and item["status"] != "available"]
    return {
        "schema_version": 1,
        "source": {
            "file_name": source.name,
            "path": str(source),
            "size_bytes": source.stat().st_size,
            "copied_into_delivery": False,
        },
        "workspace": str(workspace),
        "output": {"profile": profile, "width": width, "height": height},
        "run_started_at": run_started_at,
        "ready": not missing,
        "required_missing": missing,
        "summary": {
            "available": sum(item["status"] == "available" for item in artifacts),
            "missing": sum(item["status"] == "missing" for item in artifacts),
            "stale": sum(item["status"] == "stale" for item in artifacts),
            "empty": sum(item["status"] == "empty" for item in artifacts),
            "invalid": sum(item["status"] == "invalid" for item in artifacts),
            "not_requested": sum(item["status"] == "not_requested" for item in artifacts),
            "required": sum(item["required"] for item in artifacts),
        },
        "artifacts": artifacts,
        "limitations": [
            "All edit decisions remain subject to human review; no automatic cuts are applied.",
            "FCP7 XML structure, media paths, and source-matched audio metadata are preflighted, but Premiere import must be verified in the installed Premiere version.",
            "The optional JSX conversion helper uses app.openFCPXML with XMEML v5; Adobe's API reference does not explicitly confirm this dialect, so this path is experimental until tested in Premiere.",
            "The XMEML exporter supports one audio stream per source file; multiple language/commentary streams are rejected and must be selected or consolidated first.",
            "Source rotation metadata is reported by preflight, but XMEML does not encode a clip-rotation transform; verify orientation after import in Premiere.",
            "Unknown or missing source field-order metadata is rejected rather than assumed to be progressive.",
            "The source and reference media remain in their original local folders and are not copied into this inventory.",
            "The FCP7 XML export is an interchange file, not a native Premiere .prproj project.",
            "RTL rasterization checks only that glyph pixels are present; Persian bidirectional ordering and glyph shaping must be visually checked in the rendered draft.",
            "Reference visual-style matching uses low-level image descriptors and is heuristic; it does not identify semantic subjects or make automatic edit decisions.",
        ],
    }


def _relative_html_url(artifact_path: str) -> str | None:
    """Return a report-relative URL only for workspace-relative artifact paths."""
    normalized = artifact_path.replace("\\", "/")
    windows_path = PureWindowsPath(artifact_path)
    if (
        Path(normalized).is_absolute()
        or PurePosixPath(normalized).is_absolute()
        or windows_path.is_absolute()
        or bool(windows_path.root)
    ):
        return None
    return quote(os.path.relpath(
        Path(normalized), Path("Out") / "Delivery"
    ).replace(os.sep, "/"), safe="/._-")


def render_html(manifest: dict) -> str:
    rows = []
    for item in manifest["artifacts"]:
        size = "" if item["size_bytes"] is None else f'{item["size_bytes"]:,} bytes'
        note = html.escape(item["note"])
        artifact_path = item["path"]
        path_cell = f"<code>{html.escape(artifact_path)}</code>"
        if item["status"] == "available" and Path(artifact_path.replace("\\\\", "/")).suffix.lower() == ".html":
            relative_url = _relative_html_url(artifact_path)
            if relative_url is not None:
                path_cell = (
                    f'<a href="{html.escape(relative_url)}" '
                    f'target="_blank" rel="noopener noreferrer">Open report</a>'
                    f'<div><code>{html.escape(artifact_path)}</code></div>'
                )
        rows.append(
            "<tr>"
            f"<td>{html.escape(item['name'])}</td>"
            f"<td>{html.escape(item['status'])}</td>"
            f"<td>{path_cell}</td>"
            f"<td>{size}</td>"
            f"<td>{note}</td>"
            "</tr>"
        )
    quick_link_names = {
        "Source contact sheet",
        "Reference contact sheet",
        "Visual-style comparison (HTML)",
        "Reference edit review (HTML)",
    }
    quick_links = []
    for item in manifest["artifacts"]:
        if item["name"] not in quick_link_names or item["status"] != "available":
            continue
        relative_url = _relative_html_url(item["path"])
        if relative_url is None:
            continue
        quick_links.append(
            f'<li><a href="{html.escape(relative_url)}" '
            f'target="_blank" rel="noopener noreferrer">{html.escape(item["name"])}</a></li>'
        )
    quick_links_html = (
        "<nav aria-label=\"Quick review links\"><h2>Quick review links</h2><ul>"
        + "".join(quick_links) + "</ul></nav>"
        if quick_links else ""
    )
    status = "READY FOR REVIEW" if manifest["ready"] else "INCOMPLETE"
    missing = "".join(f"<li>{html.escape(name)}</li>" for name in manifest["required_missing"])
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Video delivery inventory</title>
<style>
body{{font:15px/1.5 system-ui,sans-serif;max-width:1200px;margin:32px auto;padding:0 18px;color:#20242a}}
h1{{font-size:26px}}.status{{padding:12px 16px;border:1px solid #888;border-radius:8px;font-weight:700}}
table{{border-collapse:collapse;width:100%;margin-top:20px}}th,td{{text-align:left;padding:9px;border-bottom:1px solid #ddd;vertical-align:top}}
th{{background:#f3f4f6}}code{{overflow-wrap:anywhere}}.muted{{color:#555}}
</style></head><body>
<h1>Video delivery inventory</h1>
<p class="status">{status}</p>
{quick_links_html}
<p><strong>Source:</strong> {html.escape(manifest['source']['file_name'])}
<span class="muted">({manifest['source']['size_bytes']:,} bytes; original remains in place)</span></p>
<p><strong>Output profile:</strong> {html.escape(manifest['output']['profile'])} |
<strong>Frame:</strong> {manifest['output']['width']}×{manifest['output']['height']}</p>
<p><strong>Available:</strong> {manifest['summary']['available']} |
<strong>Missing:</strong> {manifest['summary']['missing']} |
<strong>Stale:</strong> {manifest['summary'].get('stale', 0)} |
<strong>Empty:</strong> {manifest['summary'].get('empty', 0)} |
<strong>Invalid:</strong> {manifest['summary'].get('invalid', 0)} |
<strong>Not requested:</strong> {manifest['summary']['not_requested']}</p>
{('<h2>Required items missing, empty, stale, or invalid</h2><ul>'+missing+'</ul>') if missing else ''}
<table><thead><tr><th>Artifact</th><th>Status</th><th>Path</th><th>Size</th><th>Notes</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<h2>Limitations</h2><ul>{''.join(f'<li>{html.escape(item)}</li>' for item in manifest['limitations'])}</ul>
</body></html>"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--has-reference", action="store_true")
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--skip-analysis", action="store_true")
    parser.add_argument("--skip-scenes", action="store_true")
    parser.add_argument("--skip-render", action="store_true")
    parser.add_argument("--has-graphics", action="store_true")
    parser.add_argument("--profile", choices=("industrial_documentary", "clinic", "advertising"),
                        default="industrial_documentary")
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--run-started-at", type=float,
                        help="Unix timestamp captured before the pipeline started")
    args = parser.parse_args()

    workspace = args.workspace.resolve()
    try:
        manifest = build_manifest(
            workspace, args.source,
            has_reference=args.has_reference or args.reference is not None,
            reference=args.reference,
            skip_analysis=args.skip_analysis,
            skip_scenes=args.skip_scenes,
            skip_render=args.skip_render,
            has_graphics=args.has_graphics,
            run_started_at=args.run_started_at,
            profile=args.profile, width=args.width, height=args.height,
        )
        output = workspace / "Out" / "Delivery"
        output.mkdir(parents=True, exist_ok=True)
        stem = args.source.stem
        json_path = output / f"{stem}_delivery_manifest.json"
        html_path = output / f"{stem}_delivery_report.html"
        json_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        html_path.write_text(render_html(manifest), encoding="utf-8")
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2

    print(f"Delivery inventory: {json_path}")
    print(f"HTML review report: {html_path}")
    if manifest["summary"]["stale"]:
        print(f"Stale artifacts from an earlier run: {manifest['summary']['stale']}", file=sys.stderr)
    if not manifest["ready"]:
        print("Required delivery artifacts are missing: " +
              ", ".join(manifest["required_missing"]), file=sys.stderr)
        return 1
    print("Delivery inventory is complete; human review is still required.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
