#!/usr/bin/env python3
"""Run a local FFmpeg/libass Persian subtitle rasterization smoke test.

This verifies that the subtitles filter produces visible glyph pixels. It does
not certify Persian bidi order or shaping quality; inspect the generated output
visually in the normal draft render for that.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from build_word_highlight_ass import build_ass
from build_graphics_ass import build_graphics_ass


SAMPLE_TEXT = "آزمایش نمایش زیرنویس فارسی"


def filter_path(path: Path) -> str:
    """Escape a filesystem path for use inside an FFmpeg filter argument."""
    value = path.resolve().as_posix()
    return (value.replace("\\", "\\\\")
            .replace(":", r"\:")
            .replace("'", r"\'")
            .replace(",", r"\,")
            .replace("[", r"\[")
            .replace("]", r"\]"))


def supports_subtitles(ffmpeg: str = "ffmpeg") -> bool:
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-filters"],
        capture_output=True, text=True, encoding="utf-8",
    )
    return result.returncode == 0 and " subtitles " in result.stdout


def raw_frame_md5(ffmpeg: str, input_args: list[str]) -> str:
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-loglevel", "error", *input_args,
         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True,
    )
    if result.returncode or not result.stdout:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(detail or "FFmpeg did not produce a decoded test frame.")
    return hashlib.md5(result.stdout).hexdigest()


def run_rtl_smoke_test(ffmpeg: str = "ffmpeg") -> dict:
    if not shutil.which(ffmpeg):
        raise RuntimeError("FFmpeg was not found on PATH.")
    if not supports_subtitles(ffmpeg):
        raise RuntimeError(
            "This FFmpeg build does not expose the subtitles filter; "
            "libass support is required."
        )

    with tempfile.TemporaryDirectory(prefix="persian-rtl-smoke-") as temporary:
        folder = Path(temporary)
        ass_path = folder / "persian_test.ass"
        png_path = folder / "persian_test.png"
        payload = {"segments": [{"words": [
            {"start": 0.00, "end": 0.25, "word": " آزمایش"},
            {"start": 0.25, "end": 0.50, "word": " نمایش"},
            {"start": 0.50, "end": 0.75, "word": " زیرنویس"},
            {"start": 0.75, "end": 1.00, "word": " فارسی"},
        ]}]}
        ass_path.write_text(
            build_ass(payload, font="Arial", font_size=36, margin_v=20),
            encoding="utf-8",
        )
        filter_value = f"subtitles='{filter_path(ass_path)}'"
        render = subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
             "-f", "lavfi", "-i", "color=c=black:s=640x360:d=1:r=1",
             "-vf", filter_value, "-frames:v", "1", str(png_path)],
            capture_output=True,
        )
        if render.returncode or not png_path.is_file() or png_path.stat().st_size == 0:
            detail = render.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(detail or "FFmpeg failed to rasterize the Persian ASS subtitle.")

        rendered_hash = raw_frame_md5(ffmpeg, ["-i", str(png_path)])
        blank_hash = raw_frame_md5(
            ffmpeg, ["-f", "lavfi", "-i", "color=c=black:s=640x360:d=1:r=1"],
        )
        if rendered_hash == blank_hash:
            raise RuntimeError("Subtitle render produced no visible pixels over the black test frame.")

        graphics_path = folder / "graphics_fade_test.ass"
        graphics_png = folder / "graphics_fade_test.png"
        graphics_path.write_text(
            build_graphics_ass({"callouts": [{
                "start": 0, "end": 1, "title": "Fade test",
                "body": "Graphics overlay smoke test",
                "fade_in_ms": 200, "fade_out_ms": 200,
                "entry_animation": "slide_left",
                "exit_animation": "slide_right",
                "exit_animation_duration_ms": 200,
            }]}, 1),
            encoding="utf-8",
        )
        graphics_filter = f"subtitles='{filter_path(graphics_path)}'"
        graphics_render = subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
             "-f", "lavfi", "-i", "color=c=black:s=640x360:d=1:r=10",
             "-ss", "0.5", "-vf", graphics_filter, "-frames:v", "1",
             str(graphics_png)],
            capture_output=True,
        )
        if (graphics_render.returncode or not graphics_png.is_file()
                or graphics_png.stat().st_size == 0):
            detail = graphics_render.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(detail or "FFmpeg failed to render the faded graphics overlay.")
        graphics_hash = raw_frame_md5(ffmpeg, ["-i", str(graphics_png)])
        if graphics_hash == blank_hash:
            raise RuntimeError("Faded graphics overlay produced no visible pixels.")

        graphics_exit_png = folder / "graphics_exit_test.png"
        exit_render = subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
             "-f", "lavfi", "-i", "color=c=black:s=640x360:d=1:r=10",
             "-ss", "0.9", "-vf", graphics_filter, "-frames:v", "1",
             str(graphics_exit_png)],
            capture_output=True,
        )
        if (exit_render.returncode or not graphics_exit_png.is_file()
                or graphics_exit_png.stat().st_size == 0):
            detail = exit_render.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(detail or "FFmpeg failed to render the exit-animation frame.")
        graphics_exit_hash = raw_frame_md5(ffmpeg, ["-i", str(graphics_exit_png)])
        if graphics_exit_hash == graphics_hash:
            raise RuntimeError("Exit animation did not change the rendered graphics frame.")

        scale_path = folder / "graphics_scale_test.ass"
        scale_path.write_text(
            build_graphics_ass({"callouts": [{
                "start": 0, "end": 1, "title": "Scale test",
                "body": "Independent scale animation",
                "entry_scale_percent": 70, "entry_scale_duration_ms": 400,
                "exit_scale_percent": 85, "exit_scale_duration_ms": 300,
            }]}, 1),
            encoding="utf-8",
        )
        scale_filter = f"subtitles='{filter_path(scale_path)}'"
        scale_frames = []
        for timestamp in ("0.2", "0.55", "0.9"):
            frame_hash = raw_frame_md5(ffmpeg, [
                "-f", "lavfi", "-i", "color=c=black:s=640x360:d=1:r=10",
                "-ss", timestamp, "-vf", scale_filter,
            ])
            scale_frames.append(frame_hash)
        if len(set(scale_frames)) != 3:
            raise RuntimeError("Independent entry/exit scale animation did not change all rendered phases.")

    return {
        "status": "passed",
        "filter": "subtitles/libass",
        "sample_text": SAMPLE_TEXT,
        "visible_glyph_pixels": True,
        "graphics_fade_rendered": True,
        "graphics_animation_rendered": True,
        "graphics_exit_animation_rendered": True,
        "graphics_scale_animation_rendered": True,
        "bidi_and_shaping_visually_verified": False,
        "note": "Inspect the normal draft render to confirm Persian word order, glyph shaping, and graphics appearance.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffmpeg", default="ffmpeg", help="FFmpeg executable")
    args = parser.parse_args()
    try:
        result = run_rtl_smoke_test(args.ffmpeg)
    except (OSError, RuntimeError) as exc:
        print(f"Persian subtitle smoke test failed: {exc}", file=sys.stderr)
        return 2
    print("Persian subtitle rasterization smoke test passed.")
    print("Visible glyph pixels were produced; bidi/shaping still needs visual review.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
