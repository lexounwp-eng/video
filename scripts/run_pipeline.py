#!/usr/bin/env python3
"""Run local media analysis, transcription, subtitle preparation, edit planning, and draft rendering."""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from build_graphics_ass import build_graphics_ass
from runtime_paths import configure_project_runtime, resolve_project_python

VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".mxf", ".avi", ".mkv", ".webm", ".mpg", ".mpeg"}


def find_media_folder(workspace: Path, names: tuple[str, ...]) -> Path:
    """Choose the first media folder containing supported videos, with English/Persian aliases."""
    for name in names:
        folder = workspace / name
        if folder.is_dir() and any(
            path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS
            for path in folder.iterdir()
        ):
            return folder
    for name in names:
        folder = workspace / name
        if folder.is_dir():
            return folder
    return workspace / names[0]


def list_video_files(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted(
        path for path in folder.iterdir()
        if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS
    )


def find_reference(folder: Path, explicit_reference: Path | None = None) -> Path | None:
    if explicit_reference is not None:
        reference = explicit_reference.resolve()
        if not reference.is_file() or reference.suffix.lower() not in VIDEO_EXTENSIONS:
            raise ValueError(f"Invalid reference video: {reference}")
        return reference
    candidates = list_video_files(folder)
    if len(candidates) > 1:
        names = "\n".join(f"  - {path.name}" for path in candidates)
        raise ValueError(
            "Multiple reference videos were found. Choose the intended reference explicitly "
            "with --reference <path>:\\n" + names
        )
    return candidates[0] if candidates else None


def find_source(folder: Path, explicit_source: Path | None = None) -> Path | None:
    if explicit_source is not None:
        return validate_source_video(explicit_source)
    candidates = list_video_files(folder)
    if len(candidates) > 1:
        names = "\n".join(f"  - {path.name}" for path in candidates)
        raise ValueError(
            "Multiple source videos were found. To prevent editing the wrong footage, "
            "choose one explicitly with --input <path>:\\n" + names
        )
    return candidates[0] if candidates else None


def get_media_duration(source: Path, ffprobe: str) -> float:
    result = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(source)],
        capture_output=True, text=True, check=False,
    )
    if result.returncode:
        raise ValueError(f"Could not read source duration: {result.stderr.strip()}")
    try:
        duration = float(result.stdout.strip())
    except ValueError as exc:
        raise ValueError("ffprobe returned an invalid source duration.") from exc
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Source duration must be positive.")
    return duration


def validate_source_video(source: Path) -> Path:
    resolved = source.resolve()
    if not resolved.is_file() or resolved.suffix.lower() not in VIDEO_EXTENSIONS:
        raise ValueError(f"Invalid input video: {resolved}")
    return resolved


def validate_distinct_media(source: Path, reference: Path | None) -> None:
    if reference is not None and os.path.samefile(source, reference):
        raise ValueError("Source and reference videos must be different files.")


def validate_graphics_config(config_path: Path, duration: float) -> None:
    try:
        data = json.loads(config_path.read_text(encoding="utf-8-sig"))
        build_graphics_ass(data, duration)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"Invalid graphics config: {exc}") from exc


def _stage_index_for_label(label: str) -> int:
    text = label.casefold()
    if "inventory" in text:
        return 0
    if "scene boundary" in text or "shot rhythm" in text:
        return 1
    if "keyframe" in text or "contact sheet" in text:
        return 2
    if "visual" in text:
        return 3
    if "phrase overlays" in text:
        return 5
    if "graphics" in text or "remotion" in text or "motion" in text or "denois" in text:
        return 7
    if "speech" in text or "transcrib" in text or "whisper" in text or "audio level" in text:
        return 4
    if "subtitle" in text or "transcript" in text or "persian" in text:
        return 5
    if "edit plan" in text or "decision packet" in text or "reference edit review" in text:
        return 6
    if any(token in text for token in (
        "remotion", "motion", "graphics", "after effects", "premiere",
        "fcpxml", "opentimeline", "edl", "marker", "pause-trim",
        "denois", "music", "sound-effect",
    )):
        return 7
    if "render" in text or "delivery" in text:
        return 8
    if "reference" in text:
        return 3
    return 6

def _emit_progress(event: str, *, stage: int, label: str) -> None:
    payload = {"event": event, "stage": stage, "label": label}
    print("KAVEH_PROGRESS:" + json.dumps(payload, ensure_ascii=False), flush=True)


def run_step(label: str, command: list[str]) -> int:
    stage = _stage_index_for_label(label)
    _emit_progress("stage_start", stage=stage, label=label)
    print(f"\n=== {label} ===", flush=True)
    result = subprocess.run(command)
    if result.returncode:
        print(f"FAILED: {label} (exit {result.returncode})", file=sys.stderr)
        _emit_progress("stage_failed", stage=stage, label=label)
        return result.returncode
    _emit_progress("stage_complete", stage=stage, label=label)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="small", help="Whisper model (default: small)")
    parser.add_argument("--profile", choices=("industrial_documentary", "clinic", "advertising"),
                        default="industrial_documentary", help="Editorial subtitle styling profile")
    parser.add_argument("--input", type=Path, help="Optional explicit source video")
    parser.add_argument("--reference", type=Path, help="Optional explicit reference video; overrides the first video in reference/رفرنس")
    parser.add_argument("--skip-analysis", action="store_true", help="Skip media inventory")
    parser.add_argument("--skip-scenes", action="store_true", help="Skip scene, keyframe, audio, and edit-plan analysis")
    parser.add_argument("--skip-render", action="store_true", help="Run analysis and transcription stages without rendering")
    parser.add_argument("--graphics-config", type=Path, help="Optional JSON file defining timed callout graphics")
    parser.add_argument("--width", type=int, default=1080, help="Draft width in pixels (default: 1080, portrait)")
    parser.add_argument("--height", type=int, default=1920, help="Draft height in pixels (default: 1920, portrait)")
    parser.add_argument("--fit-mode", choices=("crop", "pad"), default="crop",
                        help="Crop to fill the output frame or pad to preserve the full source frame")
    parser.add_argument("--camera-motion", choices=("off", "subtle", "documentary", "dynamic"),
                        default="off", help="Digital camera movement applied to the rendered draft")
    parser.add_argument("--music", type=Path, help="Optional local background music file")
    parser.add_argument("--sfx-config", type=Path, help="Optional JSON file defining timed sound effects")
    parser.add_argument("--music-gain", type=float, default=0.12, help="Background music gain (0.0–1.0)")
    parser.add_argument("--no-music-ducking", action="store_true", help="Disable voice-driven music ducking")
    args = parser.parse_args()

    workspace = Path(__file__).resolve().parents[1]
    configure_project_runtime(workspace)
    run_started_at = time.time()
    python = resolve_project_python(workspace, sys.executable)
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        print("FFmpeg and ffprobe must both be available on PATH.", file=sys.stderr)
        return 2

    source_folder = find_media_folder(workspace, ("خام", "raw"))
    try:
        source = find_source(source_folder, args.input)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    graphics_config = args.graphics_config.resolve() if args.graphics_config is not None else None
    if graphics_config is not None and not graphics_config.is_file():
        print(f"Graphics config not found: {graphics_config}", file=sys.stderr)
        return 2

    if source is None:
        print(f"No source video found in: {source_folder}", file=sys.stderr)
        return 2

    if graphics_config is not None:
        try:
            validate_graphics_config(graphics_config, get_media_duration(source, ffprobe))
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2

    reference = None
    if not args.skip_scenes:
        try:
            reference_folder = find_media_folder(workspace, ("رفرنس", "reference"))
            reference = find_reference(reference_folder, args.reference)
            validate_distinct_media(source, reference)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2

    if not args.skip_analysis:
        analyze = [python, str(workspace / "scripts" / "analyze_media.py"), "--input", str(source)]
        code = run_step("Media inventory", analyze)
        if code:
            return code

    if not args.skip_scenes:
        scene_analysis = [python, str(workspace / "scripts" / "analyze_scenes.py"), "--input", str(source)]
        code = run_step("Scene boundary analysis", scene_analysis)
        if code:
            return code

        if reference is not None:
            reference_motion_report = (
                workspace / "Out" / "Analysis" / "reference_motion" /
                f"{reference.stem}_motion_analysis.json"
            )
            reference_motion_dir = workspace / "Out" / "Analysis" / "reference_motion"
            reference_motion = [
                python, str(workspace / "scripts" / "analyze_reference_motion.py"),
                "--folder", str(reference_folder),
                "--output-dir", str(reference_motion_dir),
            ]
            code = run_step("Analyze every reference video for typography and motion", reference_motion)
            if code:
                print("WARNING: one or more reference analyses failed; inspect references_summary.json.")

            reference_brief_json = workspace / "Out" / "Analysis" / "reference_brief.json"
            reference_brief_markdown = workspace / "Out" / "Analysis" / "reference_brief.md"
            reference_brief_command = [
                python, str(workspace / "scripts" / "build_reference_brief.py"),
                "--report-dir", str(reference_motion_dir),
                "--reference-folder", str(reference_folder),
                "--json-output", str(reference_brief_json),
                "--markdown-output", str(reference_brief_markdown),
            ]
            code = run_step("Build human and AI-readable reference editorial brief", reference_brief_command)
            if code:
                return code

            reference_motion_report = reference_motion_dir / f"{reference.stem}_motion_analysis.json"
            reference_motion_available = False
            if reference_motion_report.is_file():
                try:
                    motion_payload = json.loads(reference_motion_report.read_text(encoding="utf-8-sig"))
                    reference_motion_available = (
                        motion_payload.get("status") == "completed"
                        and isinstance(motion_payload.get("visual"), dict)
                    )
                except (OSError, UnicodeError, json.JSONDecodeError):
                    reference_motion_available = False

            reference_scene_report = workspace / "Out" / "Analysis" / "reference" / f"{reference.stem}_scenes.json"
            reference_scene_analysis = [
                python, str(workspace / "scripts" / "analyze_scenes.py"),
                "--input", str(reference), "--output", str(reference_scene_report),
            ]
            code = run_step("Reference scene boundary analysis", reference_scene_analysis)
            if code:
                return code
            rhythm_report = workspace / "Out" / "Analysis" / "edit_plan" / f"{source.stem}_rhythm_comparison.json"
            rhythm_comparison = [
                python, str(workspace / "scripts" / "analyze_edit_rhythm.py"),
                "--source-scenes", str(workspace / "Out" / "Analysis" / "scenes" / f"{source.stem}_scenes.json"),
                "--reference-scenes", str(reference_scene_report),
                "--output", str(rhythm_report),
            ]
            code = run_step("Source/reference shot rhythm comparison", rhythm_comparison)
            if code:
                return code

            reference_keyframes = [
                python, str(workspace / "scripts" / "extract_scene_keyframes.py"),
                "--input", str(reference),
                "--scenes", str(reference_scene_report),
                "--output-dir", str(workspace / "Out" / "Analysis" / "keyframes" / f"{reference.stem}_reference"),
            ]
            code = run_step("Reference scene keyframe extraction", reference_keyframes)
            if code:
                return code
            reference_contact_sheet = [
                python, str(workspace / "scripts" / "build_keyframe_contact_sheet.py"),
                "--manifest", str(workspace / "Out" / "Analysis" / "keyframes" / f"{reference.stem}_reference" / "keyframes.json"),
            ]
            code = run_step("Reference keyframe contact sheet", reference_contact_sheet)
            if code:
                return code
        else:
            print("\nNo reference video found in the reference folder; cadence comparison skipped.")

        keyframes = [
            python, str(workspace / "scripts" / "extract_scene_keyframes.py"),
            "--input", str(source),
            "--scenes", str(workspace / "Out" / "Analysis" / "scenes" / f"{source.stem}_scenes.json"),
            "--output-dir", str(workspace / "Out" / "Analysis" / "keyframes" / source.stem),
        ]
        code = run_step("Scene keyframe extraction", keyframes)
        if code:
            return code

        contact_sheet = [
            python, str(workspace / "scripts" / "build_keyframe_contact_sheet.py"),
            "--manifest", str(workspace / "Out" / "Analysis" / "keyframes" / source.stem / "keyframes.json"),
        ]
        code = run_step("Scene keyframe contact sheet", contact_sheet)
        if code:
            return code

        if reference is not None:
            reference_manifest = workspace / "Out" / "Analysis" / "keyframes" / f"{reference.stem}_reference" / "keyframes.json"
            visual_comparison = [
                python, str(workspace / "scripts" / "analyze_visual_style.py"),
                "--source-manifest", str(workspace / "Out" / "Analysis" / "keyframes" / source.stem / "keyframes.json"),
                "--reference-manifest", str(reference_manifest),
                "--output", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{source.stem}_visual_style_comparison.json"),
                "--html-output", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{source.stem}_visual_style_comparison.html"),
            ]
            code = run_step("Source/reference visual style comparison", visual_comparison)
            if code:
                return code

        audio_analysis = [
            python, str(workspace / "scripts" / "analyze_audio.py"),
            "--input", str(source),
            "--output", str(workspace / "Out" / "Analysis" / "audio" / f"{source.stem}_audio.json"),
        ]
        code = run_step("Audio level and silence analysis", audio_analysis)
        if code:
            return code

    transcribe = [python, str(workspace / "scripts" / "transcribe_media.py"), "--model", args.model]
    transcribe.extend(["--input", str(source)])
    code = run_step("Persian speech transcription", transcribe)
    if code:
        return code

    if not args.skip_scenes:
        try:
            source_duration = get_media_duration(source, ffprobe)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        speech_map = [
            python, str(workspace / "scripts" / "build_speech_map.py"),
            "--transcript", str(workspace / "Out" / "Analysis" / "transcript" / f"{source.stem}.json"),
            "--audio", str(workspace / "Out" / "Analysis" / "audio" / f"{source.stem}_audio.json"),
            "--duration", str(source_duration),
            "--output", str(workspace / "Out" / "Analysis" / "audio" / f"{source.stem}_speech_map.json"),
        ]
        code = run_step("Transcript-aligned speech and pause map", speech_map)
        if code:
            return code

    prepared_subtitle = workspace / "Out" / "Analysis" / "transcript" / f"{source.stem}_clean.srt"
    prepare = [
        python, str(workspace / "scripts" / "prepare_subtitles.py"),
        "--input", str(workspace / "Out" / "Analysis" / "transcript" / f"{source.stem}.srt"),
        "--output", str(prepared_subtitle),
    ]
    code = run_step("Persian subtitle cleanup and formatting", prepare)
    if code:
        return code

    reference_caption_ass = workspace / "Out" / "Analysis" / "transcript" / f"{source.stem}_reference_style.ass"
    reference_caption_build = [
        python, str(workspace / "scripts" / "build_reference_caption_ass.py"),
        "--input", str(prepared_subtitle),
        "--output", str(reference_caption_ass),
        "--width", str(args.width), "--height", str(args.height),
        "--font-size", "62", "--margin-v", "185",
    ]
    code = run_step("Build complete reference-style Persian captions", reference_caption_build)
    if code:
        return code

    after_effects_delivery = workspace / "Out" / "Delivery"
    after_effects_delivery.mkdir(parents=True, exist_ok=True)
    try:
        after_effects_source_duration = get_media_duration(source, ffprobe)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    after_effects_subtitles = [
        python, str(workspace / "scripts" / "build_after_effects_subtitles.py"),
        "--srt", str(prepared_subtitle),
        "--input", str(source), "--duration", str(after_effects_source_duration),
        "--output-jsx", str(after_effects_delivery / f"{source.stem}_after_effects_subtitles.jsx"),
        "--output-aep", str(after_effects_delivery / f"{source.stem}_AfterEffects_Subtitles.aep"),
        "--width", str(args.width), "--height", str(args.height), "--fps", "50",
        "--font-size", str({"industrial_documentary": 58, "clinic": 54, "advertising": 62}[args.profile]),
    ]
    code = run_step("Editable After Effects Persian subtitle composition script", after_effects_subtitles)
    if code:
        return code

    phrase_subtitle = workspace / "Out" / "Analysis" / "transcript" / f"{source.stem}_phrase_pop.ass"
    build_phrase_subtitles = [
        python, str(workspace / "scripts" / "build_phrase_pop_ass.py"),
        "--input", str(workspace / "Out" / "Analysis" / "transcript" / f"{source.stem}.json"),
        "--output", str(phrase_subtitle),
        "--width", str(args.width), "--height", str(args.height),
    ]
    code = run_step("Selective animated Persian phrase overlays", build_phrase_subtitles)
    if code:
        print("Animated phrase overlays unavailable; the cleaned Persian transcript will be used.", file=sys.stderr)
        phrase_subtitle = None

    if not args.skip_scenes:
        stem = source.stem
        edit_plan = [
            python, str(workspace / "scripts" / "build_edit_plan.py"),
            "--scenes", str(workspace / "Out" / "Analysis" / "scenes" / f"{stem}_scenes.json"),
            "--transcript", str(workspace / "Out" / "Analysis" / "transcript" / f"{stem}.json"),
            "--audio", str(workspace / "Out" / "Analysis" / "audio" / f"{stem}_audio.json"),
            "--speech-map", str(workspace / "Out" / "Analysis" / "audio" / f"{stem}_speech_map.json"),
            "--output", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_edit_plan.json"),
        ]
        code = run_step("Reviewable edit plan", edit_plan)
        if code:
            return code

        internal_timeline = [
            python, str(workspace / "scripts" / "build_timeline_project.py"),
            "--plan", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_edit_plan.json"),
            "--input", str(source),
            "--output", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_timeline_project.json"),
        ]
        code = run_step("Internal editable multitrack timeline project", internal_timeline)
        if code:
            return code

        if reference is not None:
            reference_review = [
                python, str(workspace / "scripts" / "build_reference_edit_review.py"),
                "--edit-plan", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_edit_plan.json"),
                "--rhythm", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_rhythm_comparison.json"),
                "--visual", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_visual_style_comparison.json"),
                "--output", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_reference_edit_review.json"),
                "--html-output", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_reference_edit_review.html"),
            ]
            code = run_step("Consolidated reference-driven edit review", reference_review)
            if code:
                return code

            decision_packet = [
                python, str(workspace / "scripts" / "build_editorial_decision_packet.py"),
                "--review", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_reference_edit_review.json"),
                "--output", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_editorial_decision_packet.json"),
            ]
            code = run_step("Editorial decision packet", decision_packet)
            if code:
                return code

        remotion_props = [
            python, str(workspace / "scripts" / "build_remotion_timeline.py"),
            "--plan", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_edit_plan.json"),
            "--input", str(source),
            "--subtitles", str(prepared_subtitle),
            "--output", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_remotion_props.json"),
            "--fps", "50", "--width", str(args.width), "--height", str(args.height),
        ]
        if reference is not None:
            remotion_props.extend([
                "--reference-review",
                str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_reference_edit_review.json"),
                "--visual-style",
                str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_visual_style_comparison.json"),
            ])
            if reference_motion_available:
                remotion_props.extend(["--reference-motion", str(reference_motion_report)])
        code = run_step("Reference-aware Remotion timeline export", remotion_props)
        if code:
            return code

        premiere_markers = [
            python, str(workspace / "scripts" / "build_premiere_markers.py"),
            "--plan", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_edit_plan.json"),
            "--output", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_premiere_markers.tsv"),
        ]
        if reference is not None:
            premiere_markers.extend(["--reference-review", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_reference_edit_review.json")])
        code = run_step("Premiere sequence review marker export", premiere_markers)
        if code:
            return code

        try:
            marker_source_duration = get_media_duration(source, ffprobe)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        marker_validation = [
            python, str(workspace / "scripts" / "validate_premiere_markers.py"),
            "--json", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_premiere_markers.json"),
            "--tsv", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_premiere_markers.tsv"),
            "--duration", str(marker_source_duration),
        ]
        code = run_step("Premiere review marker sidecar validation", marker_validation)
        if code:
            return code

        fcpxml_timeline = [
            python, str(workspace / "scripts" / "export_premiere_fcpxml.py"),
            "--plan", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_edit_plan.json"),
            "--input", str(source),
            "--output", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_fcpxml.fcpxml"),
        ]
        code = run_step("FCPXML interchange export", fcpxml_timeline)
        if code:
            return code

        fcpxml_validation = [
            python, str(workspace / "scripts" / "validate_premiere_fcpxml.py"),
            "--fcpxml", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_fcpxml.fcpxml"),
            "--input", str(source),
        ]
        code = run_step("FCPXML interchange structure and media-link validation", fcpxml_validation)
        if code:
            return code

        premiere_timeline = [
            python, str(workspace / "scripts" / "export_premiere_xml.py"),
            "--plan", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_edit_plan.json"),
            "--input", str(source),
            "--output", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_premiere.xml"),
        ]
        code = run_step("Premiere Pro FCP7 XML review timeline export", premiere_timeline)
        if code:
            return code

        premiere_validation = [
            python, str(workspace / "scripts" / "validate_premiere_xml.py"),
            "--xml", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_premiere.xml"),
            "--input", str(source),
        ]
        code = run_step("Premiere FCP7 XML structure and media-link validation", premiere_validation)
        if code:
            return code

        review_otio = [
            python, str(workspace / "scripts" / "export_review_otio.py"),
            "--plan", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_edit_plan.json"),
            "--input", str(source),
            "--output", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_review.otio"),
        ]
        code = run_step("Full-source OpenTimelineIO review timeline export", review_otio)
        if code:
            return code

        review_edl = [
            python, str(workspace / "scripts" / "export_review_edl.py"),
            "--plan", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_edit_plan.json"),
            "--input", str(source),
            "--output", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_review.edl"),
        ]
        code = run_step("CMX 3600 review EDL export", review_edl)
        if code:
            print("WARNING: CMX 3600 EDL export is unavailable for this source frame rate; FCPXML and OTIO exports remain available.", file=sys.stderr)

        pause_proposal = [
            python, str(workspace / "scripts" / "export_pause_trim_otio.py"),
            "--plan", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_edit_plan.json"),
            "--input", str(source),
            "--output", str(workspace / "Out" / "Analysis" / "edit_plan" / f"{stem}_pause_trim_proposal.otio"),
        ]
        code = run_step("Separate human-reviewed pause-trim proposal export", pause_proposal)
        if code:
            return code

    if not args.skip_render:
        rtl_validation = [
            python, str(workspace / "scripts" / "validate_rtl_render.py"),
        ]
        code = run_step("Persian RTL and local subtitle-font render validation", rtl_validation)
        if code:
            return code
        mixed_audio = workspace / "Out" / "Audio" / f"{source.stem}_mix.wav"
        denoised_voice = workspace / "Out" / "Audio" / f"{source.stem}_denoised.wav"
        denoise_command = [
            python, str(workspace / "scripts" / "enhance_audio.py"),
            "--input", str(source), "--output", str(denoised_voice),
        ]
        denoise_code = run_step("DeepFilterNet3 speech denoising", denoise_command)
        use_denoised_voice = denoise_code == 0 and denoised_voice.is_file()
        if denoise_code == 3:
            print("DeepFilterNet3 runtime is not installed; preserving the original voice audio.", file=sys.stderr)
        elif denoise_code == 4:
            print("Source has no audio stream; skipping speech denoising.", file=sys.stderr)
        elif denoise_code != 0:
            return denoise_code

        mix_command = [
            python, str(workspace / "scripts" / "mix_audio.py"),
            "--input", str(source), "--output", str(mixed_audio),
            "--music-gain", str(args.music_gain),
        ]
        if use_denoised_voice:
            mix_command.extend(["--voice-override", str(denoised_voice)])
        if args.music:
            mix_command.extend(["--music", str(args.music.resolve())])
        if args.sfx_config:
            mix_command.extend(["--sfx-config", str(args.sfx_config.resolve())])
        if args.no_music_ducking:
            mix_command.append("--no-music-ducking")
        code = run_step("Background music and timed sound-effects mix", mix_command)
        if code:
            return code
        render = [
            python, str(workspace / "scripts" / "render_draft.py"),
            "--input", str(source), "--subtitle", str(prepared_subtitle),
            "--width", str(args.width), "--height", str(args.height),
            "--fit-mode", args.fit_mode, "--camera-motion", args.camera_motion,
            "--caption-ass", str(reference_caption_ass),
            "--font-size", str({"industrial_documentary": 52, "clinic": 50, "advertising": 58}[args.profile]),
            "--outline", str({"industrial_documentary": 2.5, "clinic": 2.0, "advertising": 3.0}[args.profile]),
            "--shadow", str({"industrial_documentary": 1.0, "clinic": 0.5, "advertising": 1.2}[args.profile]),
            "--margin-v", str({"industrial_documentary": 120, "clinic": 140, "advertising": 115}[args.profile]),
        ]
        if mixed_audio.is_file():
            render.extend(["--audio-override", str(mixed_audio)])
        # The reference-style caption track already contains every subtitle cue.
        # Do not stack the older decorative phrase-pop overlay on top of it.
        if graphics_config is not None:
            try:
                render_duration = get_media_duration(source, ffprobe)
            except ValueError as exc:
                print(str(exc), file=sys.stderr)
                return 2
            graphics_ass = workspace / "Out" / "Analysis" / "graphics" / f"{source.stem}_graphics.ass"
            build_graphics = [
                python, str(workspace / "scripts" / "build_graphics_ass.py"),
                "--input", str(graphics_config), "--duration", str(render_duration),
                "--output", str(graphics_ass),
            ]
            code = run_step("Timed callout graphics generation", build_graphics)
            if code:
                return code
            render.extend(["--graphics-ass", str(graphics_ass)])
        code = run_step("Draft render", render)
        if code:
            return code

    delivery_manifest = [
        python, str(workspace / "scripts" / "build_delivery_manifest.py"),
        "--source", str(source),
        "--workspace", str(workspace),
        "--run-started-at", str(run_started_at),
        "--profile", args.profile, "--width", str(args.width), "--height", str(args.height),
    ]
    if args.skip_analysis:
        delivery_manifest.append("--skip-analysis")
    if args.skip_scenes:
        delivery_manifest.append("--skip-scenes")
    if args.skip_render:
        delivery_manifest.append("--skip-render")
    if reference is not None:
        delivery_manifest.extend(["--reference", str(reference)])
    if args.graphics_config is not None:
        delivery_manifest.append("--has-graphics")
    code = run_step("Delivery artifact inventory and HTML report", delivery_manifest)
    if code:
        return code

    print("\nPIPELINE COMPLETED. Review the transcript and rendered draft before using them.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
