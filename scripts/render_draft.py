#!/usr/bin/env python3
"""Render a conservative first-pass video draft with burned-in Persian subtitles."""

from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
from fractions import Fraction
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
         "format=duration,size:stream=codec_type,width,height,codec_name,avg_frame_rate",
         "-of", "json", str(path)],
        capture_output=True, text=True, encoding="utf-8",
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"ffprobe failed for {path}")
    return json.loads(result.stdout)


def parse_ass_time(value: str) -> float:
    match = re.fullmatch(r"(\d+):(\d{2}):(\d{2})\.(\d{2})", value)
    if not match:
        raise ValueError(f"Invalid ASS timestamp: {value}")
    hours, minutes, seconds, centiseconds = map(int, match.groups())
    if minutes >= 60 or seconds >= 60:
        raise ValueError(f"Invalid ASS timestamp: {value}")
    return hours * 3600 + minutes * 60 + seconds + centiseconds / 100


def validate_ass_file(path: Path, duration: float) -> list[str]:
    errors = []
    try:
        content = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        return [f"Could not read ASS subtitles: {exc}"]
    events = []
    in_events = False
    for line_number, line in enumerate(content.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("["):
            in_events = stripped.lower() == "[events]"
            continue
        if not in_events or not stripped.startswith("Dialogue:"):
            continue
        fields = stripped.split(",", 9)
        if len(fields) != 10:
            errors.append(f"ASS line {line_number} has an invalid Dialogue record.")
            continue
        try:
            start, end = parse_ass_time(fields[1]), parse_ass_time(fields[2])
        except ValueError as exc:
            errors.append(f"ASS line {line_number}: {exc}")
            continue
        if start < 0 or end <= start:
            errors.append(f"ASS line {line_number} has invalid cue timing.")
        elif end > duration + 0.05:
            errors.append(f"ASS line {line_number} ends after the source duration.")
        if not fields[9].strip():
            errors.append(f"ASS line {line_number} has empty subtitle text.")
        events.append((start, end, line_number))
    if not events:
        errors.append("ASS file contains no Dialogue events.")
    events.sort()
    for previous, current in zip(events, events[1:]):
        if current[0] < previous[1] - 0.01:
            errors.append(f"ASS events overlap at lines {previous[2]} and {current[2]}.")
    return errors


def validate_graphics_ass_file(path: Path, duration: float) -> list[str]:
    errors = []
    try:
        content = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        return [f"Could not read graphics ASS: {exc}"]
    in_events = False
    count = 0
    for line_number, line in enumerate(content.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("["):
            in_events = stripped.lower() == "[events]"
            continue
        if not in_events or not stripped.startswith("Dialogue:"):
            continue
        fields = stripped.split(",", 9)
        if len(fields) != 10:
            errors.append(f"Graphics ASS line {line_number} has an invalid Dialogue record.")
            continue
        try:
            start, end = parse_ass_time(fields[1]), parse_ass_time(fields[2])
        except ValueError as exc:
            errors.append(f"Graphics ASS line {line_number}: {exc}")
            continue
        if start < 0 or end <= start or end > duration + 0.05:
            errors.append(f"Graphics ASS line {line_number} has timing outside the source duration.")
        if not fields[9].strip():
            errors.append(f"Graphics ASS line {line_number} has empty drawing/text.")
        count += 1
    if count == 0:
        errors.append("Graphics ASS file contains no Dialogue events.")
    return errors


def build_camera_motion_filter(width: int, height: int, duration: float,
                               fps: str | int | float = "30/1",
                               mode: str = "subtle") -> str | None:
    profiles = {
        "subtle": {"zoom": 1.035, "pan_x": 0.18, "pan_y": 0.08, "cycle": 22.0},
        "documentary": {"zoom": 1.055, "pan_x": 0.30, "pan_y": 0.14, "cycle": 14.0},
        "dynamic": {"zoom": 1.08, "pan_x": 0.42, "pan_y": 0.20, "cycle": 9.0},
    }
    if mode == "off":
        return None
    if mode not in profiles:
        raise ValueError("Camera motion must be 'off', 'subtle', 'documentary', or 'dynamic'.")
    if width <= 0 or height <= 0 or width % 2 or height % 2:
        raise ValueError("Camera-motion dimensions must be positive even integers.")
    try:
        duration_value = float(duration)
        frame_rate = Fraction(str(fps)).limit_denominator(100000)
    except (TypeError, ValueError, ZeroDivisionError, OverflowError) as exc:
        raise ValueError("Camera-motion duration and frame rate must be valid numbers.") from exc
    if not math.isfinite(duration_value) or duration_value <= 0 or frame_rate <= 0:
        raise ValueError("Camera-motion duration and frame rate must be positive and finite.")

    profile = profiles[mode]
    fps_value = float(frame_rate)
    total_frames = max(1.0, duration_value * fps_value)
    progress = f"min(on/{total_frames:.6f},1)"
    zoom = f"1+{profile['zoom'] - 1:.4f}*({progress})"
    phase = f"on/({fps_value:.6f}*{profile['cycle']:.3f})"
    x = f"(iw-iw/zoom)*(0.5+{profile['pan_x']:.3f}*sin({phase}))"
    y = f"(ih-ih/zoom)*(0.5+{profile['pan_y']:.3f}*cos({phase}))"
    return (
        f"zoompan=z='{zoom}':x='{x}':y='{y}':d=1:"
        f"s={width}x{height}:fps={frame_rate.numerator}/{frame_rate.denominator}"
    )


def build_video_filter(width: int, height: int, subtitle_filter: str,
                       graphics_filter: str | None = None, fit_mode: str = "crop",
                       camera_motion_filter: str | None = None) -> str:
    if width <= 0 or height <= 0:
        raise ValueError("Output dimensions must be positive.")
    if width % 2 or height % 2:
        raise ValueError("Output dimensions must be even for yuv420p encoding.")
    if fit_mode not in {"crop", "pad"}:
        raise ValueError("Fit mode must be 'crop' or 'pad'.")
    if fit_mode == "crop":
        fit = (f"scale={width}:{height}:force_original_aspect_ratio=increase,"
               f"crop={width}:{height}")
    else:
        fit = (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
               f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black")
    filters = [fit]
    if camera_motion_filter:
        filters.append(camera_motion_filter)
    filters.append(subtitle_filter)
    if graphics_filter:
        filters.append(graphics_filter)
    return ",".join(filters)


def build_subtitle_filter_chain(subtitle_path: Path, fonts_option: str, style: str,
                                ass_overlay: Path | None = None,
                                graphics_ass: Path | None = None,
                                caption_ass: Path | None = None) -> tuple[str, str | None]:
    """Use a complete styled ASS caption track when supplied; otherwise render SRT."""
    if caption_ass is not None:
        base = f"subtitles='{ffmpeg_filter_path(caption_ass)}'{fonts_option}"
    else:
        base = (
            f"subtitles='{ffmpeg_filter_path(subtitle_path)}'{fonts_option}:force_style='{style}'"
        )
    overlays = []
    if ass_overlay is not None:
        overlays.append(f"subtitles='{ffmpeg_filter_path(ass_overlay)}'{fonts_option}")
    if graphics_ass is not None:
        overlays.append(f"subtitles='{ffmpeg_filter_path(graphics_ass)}'{fonts_option}")
    return base, ",".join(overlays) if overlays else None


def validate_output_path(source: Path, output: Path) -> None:
    if source.resolve() == output.resolve():
        raise ValueError("Output path must differ from the source video; refusing to overwrite original media.")


def validate_render(source: dict, rendered: dict, width: int, height: int) -> list[str]:
    errors = []

    def read_positive_duration(metadata: dict) -> float | None:
        try:
            value = float(metadata.get("format", {}).get("duration", 0))
        except (AttributeError, TypeError, ValueError):
            return None
        return value if math.isfinite(value) and value > 0 else None

    source_duration = read_positive_duration(source)
    render_duration = read_positive_duration(rendered)
    source_streams = source.get("streams", []) if isinstance(source, dict) else []
    render_streams = rendered.get("streams", []) if isinstance(rendered, dict) else []
    source_streams = source_streams if isinstance(source_streams, list) else []
    render_streams = render_streams if isinstance(render_streams, list) else []
    video = next((stream for stream in render_streams
                  if isinstance(stream, dict) and stream.get("codec_type") == "video"), None)
    source_has_audio = any(isinstance(stream, dict) and stream.get("codec_type") == "audio"
                           for stream in source_streams)
    render_has_audio = any(isinstance(stream, dict) and stream.get("codec_type") == "audio"
                           for stream in render_streams)
    if not video:
        errors.append("Rendered file has no video stream.")
    elif (video.get("width"), video.get("height")) != (width, height):
        errors.append(f"Unexpected video dimensions: {video.get('width')}x{video.get('height')}; expected {width}x{height}.")
    if source_duration is None or render_duration is None:
        errors.append("Could not determine finite positive source or rendered duration.")
    elif abs(source_duration - render_duration) > 1.0:
        errors.append(f"Duration mismatch: source {source_duration:.2f}s, render {render_duration:.2f}s.")
    if source_has_audio and not render_has_audio:
        errors.append("Source has audio, but rendered file has no audio stream.")
    try:
        output_size = int(rendered.get("format", {}).get("size", 0) or 0)
    except (AttributeError, TypeError, ValueError):
        output_size = 0
    if output_size <= 0:
        errors.append("Rendered file is empty or has an invalid reported size.")
    return errors


ASS_COLOR_RE = re.compile(r"^&H[0-9A-Fa-f]{8}$")


def build_subtitle_style(font="Arial", font_size=54, primary_color="&H00FFFFFF",
                         outline_color="&H00101010", outline=3.0, shadow=1.0,
                         alignment=2, margin_v=115, bold=True):
    if not font or any(char in font for char in {",", ":", "'", chr(10), chr(13)}):
        raise ValueError("Invalid font name.")
    if not 8 <= font_size <= 200:
        raise ValueError("Font size must be between 8 and 200.")
    if not ASS_COLOR_RE.fullmatch(primary_color) or not ASS_COLOR_RE.fullmatch(outline_color):
        raise ValueError("ASS colors must use &HAABBGGRR format.")
    if not 0 <= outline <= 20 or not 0 <= shadow <= 20:
        raise ValueError("Outline and shadow must be between 0 and 20.")
    if alignment not in range(1, 10) or not 0 <= margin_v <= 1000:
        raise ValueError("Invalid subtitle alignment or vertical margin.")
    return (f"FontName={font},FontSize={font_size},PrimaryColour={primary_color},"
            f"OutlineColour={outline_color},BorderStyle=1,Outline={outline:g},"
            f"Shadow={shadow:g},Alignment={alignment},MarginV={margin_v},"
            f"Bold={1 if bold else 0},WrapStyle=2")


LOUDNORM_MEASUREMENTS = ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")


def build_audio_filter(mode: str = "loudnorm", target_lufs: float = -16.0,
                      true_peak: float = -1.5) -> str | None:
    if mode not in {"off", "loudnorm", "loudnorm-two-pass"}:
        raise ValueError("Audio normalization must be 'off', 'loudnorm', or 'loudnorm-two-pass'.")
    if not math.isfinite(target_lufs) or not -30 <= target_lufs <= -5:
        raise ValueError("Target loudness must be between -30 and -5 LUFS.")
    if not math.isfinite(true_peak) or not -9 <= true_peak <= 0:
        raise ValueError("True peak must be between -9 and 0 dBTP.")
    if mode == "off":
        return None
    return f"loudnorm=I={target_lufs:g}:TP={true_peak:g}:LRA=11"


def parse_loudnorm_measurements(log: str) -> dict[str, float]:
    decoder = json.JSONDecoder()
    measurements = None
    for index, character in enumerate(log):
        if character != "{":
            continue
        try:
            candidate, _ = decoder.raw_decode(log[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(candidate, dict) and all(key in candidate for key in LOUDNORM_MEASUREMENTS):
            measurements = candidate
    if measurements is None:
        raise ValueError("FFmpeg loudnorm analysis did not return all required measurements.")
    parsed = {}
    for key in LOUDNORM_MEASUREMENTS:
        try:
            value = float(measurements[key])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid loudnorm measurement: {key}.") from exc
        if not math.isfinite(value):
            raise ValueError(f"Non-finite loudnorm measurement: {key}.")
        parsed[key] = value
    return parsed


def build_two_pass_audio_filter(target_lufs: float, true_peak: float,
                                measurements: dict[str, float]) -> str:
    base = build_audio_filter("loudnorm-two-pass", target_lufs, true_peak)
    required = set(LOUDNORM_MEASUREMENTS)
    if not isinstance(measurements, dict) or not required.issubset(measurements):
        raise ValueError("Incomplete loudnorm measurements for second pass.")
    values = {}
    for key in LOUDNORM_MEASUREMENTS:
        try:
            value = float(measurements[key])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid loudnorm measurement: {key}.") from exc
        if not math.isfinite(value):
            raise ValueError(f"Non-finite loudnorm measurement: {key}.")
        values[key] = value
    return (f"{base}:measured_I={values['input_i']:g}:measured_TP={values['input_tp']:g}:"
            f"measured_LRA={values['input_lra']:g}:measured_thresh={values['input_thresh']:g}:"
            f"offset={values['target_offset']:g}:linear=true:print_format=summary")


def measure_loudnorm(source: Path, target_lufs: float, true_peak: float) -> dict[str, float]:
    analysis_filter = f"{build_audio_filter('loudnorm', target_lufs, true_peak)}:print_format=json"
    result = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(source), "-vn",
         "-af", analysis_filter, "-f", "null", "-"],
        capture_output=True, text=True, encoding="utf-8",
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip()[-2000:] or "FFmpeg loudnorm analysis failed.")
    return parse_loudnorm_measurements(result.stderr)


def run_ffmpeg_with_progress(command: list[str], duration: float) -> int:
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Render duration must be finite and positive.")
    progress_command = [command[0], "-progress", "pipe:1", "-nostats", *command[1:]]
    process = subprocess.Popen(
        progress_command,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    if process.stdout is None:
        return process.wait()
    for line in process.stdout:
        key, separator, raw_value = line.strip().partition("=")
        if not separator:
            continue
        if key in {"out_time_us", "out_time_ms"}:
            try:
                seconds = int(raw_value) / 1_000_000
            except (TypeError, ValueError, OverflowError):
                continue
            percent = max(0, min(99, round(seconds / duration * 100)))
            print(
                "KAVEH_PROGRESS:" + json.dumps({
                    "event": "render_progress",
                    "percent": percent,
                    "elapsed_seconds": round(seconds, 3),
                    "duration_seconds": round(duration, 3),
                }),
                flush=True,
            )
    return_code = process.wait()
    if return_code == 0:
        print(
            "KAVEH_PROGRESS:" + json.dumps({
                "event": "render_progress",
                "percent": 100,
                "elapsed_seconds": round(duration, 3),
                "duration_seconds": round(duration, 3),
            }),
            flush=True,
        )
    return return_code


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--subtitle", type=Path)
    parser.add_argument("--caption-ass", type=Path, help="Complete styled ASS caption track; replaces SRT rendering while retaining SRT validation")
    parser.add_argument("--ass", type=Path, help="Optional additional ASS overlay rendered above the complete captions")
    parser.add_argument("--graphics-ass", type=Path, help="Optional timed ASS callout graphics overlay")
    parser.add_argument("--audio-override", type=Path, help="Optional pre-mixed audio track to use instead of source audio")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--width", type=int, default=1080, help="Output width in pixels (default: 1080, portrait)")
    parser.add_argument("--height", type=int, default=1920, help="Output height in pixels (default: 1920, portrait)")
    parser.add_argument("--fit-mode", choices=("crop", "pad"), default="crop",
                        help="Crop to fill the output frame or pad to preserve the full source frame")
    parser.add_argument("--camera-motion", choices=("off", "subtle", "documentary", "dynamic"),
                        default="subtle", help="Apply gentle digital pan/zoom movement before captions")
    parser.add_argument("--font", default="DanaFaNum Bold")
    parser.add_argument("--font-size", type=int, default=54)
    parser.add_argument("--primary-color", default="&H00FFFFFF")
    parser.add_argument("--outline-color", default="&H00101010")
    parser.add_argument("--outline", type=float, default=3.0)
    parser.add_argument("--shadow", type=float, default=1.0)
    parser.add_argument("--alignment", type=int, choices=range(1, 10), default=2)
    parser.add_argument("--margin-v", type=int, default=115)
    parser.add_argument("--no-bold", action="store_true")
    parser.add_argument("--audio-normalization", choices=("off", "loudnorm", "loudnorm-two-pass"), default="loudnorm")
    parser.add_argument("--target-lufs", type=float, default=-16.0)
    parser.add_argument("--true-peak", type=float, default=-1.5)
    args = parser.parse_args()

    workspace = Path(__file__).resolve().parents[1]
    analysis = workspace / "Out" / "Analysis"
    transcript_dir = analysis / "transcript"
    source = args.input.resolve() if args.input else find_source(workspace / "خام")
    subtitle = args.subtitle.resolve() if args.subtitle else transcript_dir / f"{source.stem}.srt"
    ass_subtitle = args.ass.resolve() if args.ass else None
    caption_ass = args.caption_ass.resolve() if args.caption_ass else None
    graphics_ass = args.graphics_ass.resolve() if args.graphics_ass else None
    audio_override = args.audio_override.resolve() if args.audio_override else None
    output = args.output.resolve() if args.output else workspace / "Out" / "Drafts" / f"{source.stem}_draft.mp4"

    try:
        validate_output_path(source, output)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2

    if not source.is_file():
        print(f"Input video not found: {source}", file=sys.stderr)
        return 2
    if ass_subtitle is not None and not ass_subtitle.is_file():
        print(f"ASS subtitle file not found: {ass_subtitle}", file=sys.stderr)
        return 2
    if caption_ass is not None and not caption_ass.is_file():
        print(f"Complete caption ASS file not found: {caption_ass}", file=sys.stderr)
        return 2
    if graphics_ass is not None and not graphics_ass.is_file():
        print(f"Graphics ASS file not found: {graphics_ass}", file=sys.stderr)
        return 2
    if audio_override is not None and not audio_override.is_file():
        print(f"Audio override file not found: {audio_override}", file=sys.stderr)
        return 2
    if not subtitle.is_file():
        print(f"Subtitle file not found: {subtitle}", file=sys.stderr)
        print("Run scripts/transcribe_media.py first, then review the SRT.", file=sys.stderr)
        return 2
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        print("FFmpeg and ffprobe must both be available on PATH.", file=sys.stderr)
        return 2
    if args.width <= 0 or args.height <= 0 or args.width % 2 or args.height % 2:
        print("Width and height must be positive even numbers for yuv420p output.", file=sys.stderr)
        return 2
    try:
        audio_filter = build_audio_filter(args.audio_normalization, args.target_lufs, args.true_peak)
        style = build_subtitle_style(args.font, args.font_size, args.primary_color,
                                     args.outline_color, args.outline, args.shadow,
                                     args.alignment, args.margin_v, not args.no_bold)
    except ValueError as error:
        print(f"Invalid subtitle style: {error}", file=sys.stderr)
        return 2

    try:
        source_metadata = probe_media(source)
    except (RuntimeError, json.JSONDecodeError) as error:
        print(f"Could not inspect source media: {error}", file=sys.stderr)
        return 2

    audio_measurements = None
    audio_mode_used = args.audio_normalization
    has_source_audio = any(stream.get("codec_type") == "audio"
                           for stream in source_metadata.get("streams", []))
    has_render_audio = has_source_audio or audio_override is not None
    if not has_render_audio and args.audio_normalization != "off":
        audio_mode_used = "skipped_no_audio"
        audio_filter = None
    if args.audio_normalization == "loudnorm-two-pass" and has_render_audio:
        try:
            audio_measurements = measure_loudnorm(audio_override or source, args.target_lufs, args.true_peak)
            audio_filter = build_two_pass_audio_filter(args.target_lufs, args.true_peak, audio_measurements)
        except (RuntimeError, ValueError) as error:
            audio_mode_used = "loudnorm"
            audio_filter = build_audio_filter("loudnorm", args.target_lufs, args.true_peak)
            print(f"Two-pass loudness analysis unavailable; falling back to single-pass: {error}",
                  file=sys.stderr)

    source_duration = float(source_metadata.get("format", {}).get("duration", 0))
    subtitle_errors = validate_srt_file(subtitle, source_duration)
    if caption_ass is not None:
        subtitle_errors.extend(validate_ass_file(caption_ass, source_duration))
    if ass_subtitle is not None:
        subtitle_errors.extend(validate_ass_file(ass_subtitle, source_duration))
    if graphics_ass is not None:
        subtitle_errors.extend(validate_graphics_ass_file(graphics_ass, source_duration))
    if subtitle_errors:
        print("Subtitle validation failed; render was not started:", file=sys.stderr)
        for error in subtitle_errors:
            print(f"- {error}", file=sys.stderr)
        return 2

    output.parent.mkdir(parents=True, exist_ok=True)
    subtitle_path = ffmpeg_filter_path(subtitle)
    fonts_dir = workspace / "assets" / "fonts"
    fonts_option = (
        f":fontsdir='{ffmpeg_filter_path(fonts_dir)}'"
        if fonts_dir.is_dir() else ""
    )
    subtitle_filter, graphics_filter = build_subtitle_filter_chain(
        subtitle, fonts_option, style, ass_subtitle, graphics_ass, caption_ass
    )
    video_stream = next((stream for stream in source_metadata.get("streams", [])
                         if stream.get("codec_type") == "video"), {})
    source_fps = video_stream.get("avg_frame_rate")
    if not source_fps or source_fps in {"0/0", "0/1"}:
        source_fps = video_stream.get("r_frame_rate") or "30/1"
    try:
        camera_filter = build_camera_motion_filter(
            args.width, args.height, source_duration, source_fps, args.camera_motion
        )
    except ValueError as error:
        print(f"Invalid camera-motion settings: {error}", file=sys.stderr)
        return 2
    video_filter = build_video_filter(
        args.width, args.height, subtitle_filter, graphics_filter, args.fit_mode, camera_filter
    )
    command = ["ffmpeg", "-hide_banner", "-y", "-i", str(source)]
    if audio_override is not None:
        command.extend(["-i", str(audio_override)])
        command.extend(["-map", "0:v:0", "-map", "1:a:0"])
    else:
        command.extend(["-map", "0:v:0", "-map", "0:a?"])
    command.extend([
        "-vf", video_filter,
        "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
    ])
    if audio_filter and has_render_audio:
        command.extend(["-af", audio_filter])
    command.extend(["-movflags", "+faststart", str(output)])
    print(f"Rendering a full-length {args.width}x{args.height} draft ({args.fit_mode} fit, camera motion: {args.camera_motion}). Source media will not be changed.")
    try:
        render_return_code = run_ffmpeg_with_progress(command, source_duration)
    except (OSError, ValueError) as error:
        print(f"Could not start FFmpeg progress monitoring: {error}", file=sys.stderr)
        return 2
    if render_return_code:
        print("FFmpeg render failed. Check that this FFmpeg build includes libass.", file=sys.stderr)
        return render_return_code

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
        "subtitle_format": "ass" if caption_ass else "srt",
        "complete_caption_ass": str(caption_ass) if caption_ass else None,
        "animated_ass_overlay": str(ass_subtitle) if ass_subtitle else None,
        "graphics_ass": str(graphics_ass) if graphics_ass else None,
        "audio_override": str(audio_override) if audio_override else None,
        "audio_processing": {"mode": audio_mode_used, "requested_mode": args.audio_normalization, "filter": audio_filter, "measurements": audio_measurements,
                             "target_lufs": args.target_lufs, "true_peak_dbtp": args.true_peak},
        "output": str(output),
        "output_profile": {"width": args.width, "height": args.height, "fit_mode": args.fit_mode,
                          "camera_motion": args.camera_motion},
        "source_probe": source_metadata,
        "render": metadata,
        "subtitle_style": {"format": "ASS" if caption_ass else "SRT", "font": args.font, "font_size": args.font_size,
             "primary_color": args.primary_color, "outline_color": args.outline_color,
             "outline": args.outline, "shadow": args.shadow, "alignment": args.alignment,
             "margin_v": args.margin_v, "bold": not args.no_bold,
             "animated_ass_overlay": str(ass_subtitle) if ass_subtitle else None},
        "validation": {"passed": True, "checks": ["video_stream", "dimensions", "duration", "audio_preservation", "non_empty_output"]},
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Draft: {output}")
    print(f"Report: {report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
