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

def resolve_smoke_font(workspace: Path) -> tuple[str, Path | None]:
    font_folder = workspace / "assets" / "fonts"
    dana_font = font_folder / "DanaFaNum-Bold.ttf"
    if dana_font.is_file():
        return "DanaFaNum Bold", font_folder
    return "Arial", font_folder if font_folder.is_dir() else None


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

def red_pixel_centroid_x(frame: bytes, width: int, height: int) -> float | None:
    if len(frame) != width * height * 3:
        raise ValueError("Unexpected RGB frame size.")
    total_x = 0
    count = 0
    for pixel_index in range(width * height):
        offset = pixel_index * 3
        red, green, blue = frame[offset:offset + 3]
        if red > 160 and green < 100 and blue < 100:
            total_x += pixel_index % width
            count += 1
    return total_x / count if count else None


def verify_rtl_word_order(ffmpeg: str, ass_path: Path, fonts_option: str = "") -> bool:
    width, height, fps, frame_count = 640, 360, 10, 10
    rtl_ass_path = ass_path.with_name("rtl_direction_test.ass")
    ass_content = ass_path.read_text(encoding="utf-8-sig")
    ass_content = ass_content.replace("PlayResX: 1080", f"PlayResX: {width}")
    ass_content = ass_content.replace("PlayResY: 1920", f"PlayResY: {height}")
    rtl_ass_path.write_text(ass_content, encoding="utf-8")
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-loglevel", "error",
         "-f", "lavfi", "-i", f"color=c=black:s={width}x{height}:r={fps}:d=1",
         "-vf", f"subtitles='{filter_path(rtl_ass_path)}'{fonts_option}",
         "-frames:v", str(frame_count), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True,
    )
    frame_size = width * height * 3
    if result.returncode or len(result.stdout) != frame_size * frame_count:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(detail or "FFmpeg did not produce all RTL verification frames.")
    first_word_x = red_pixel_centroid_x(result.stdout[frame_size:2 * frame_size], width, height)
    last_word_offset = 8 * frame_size
    last_word_x = red_pixel_centroid_x(
        result.stdout[last_word_offset:last_word_offset + frame_size], width, height
    )
    if first_word_x is None or last_word_x is None:
        raise RuntimeError("Could not locate highlighted Persian words in the RTL verification frames.")
    if first_word_x <= last_word_x + 10:
        raise RuntimeError(
            "Persian word order is not right-to-left: the first word should render to the right of the last word."
        )
    return True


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
        workspace = Path(__file__).resolve().parents[1]
        font_name, font_folder = resolve_smoke_font(workspace)
        fonts_option = f":fontsdir='{filter_path(font_folder)}'" if font_folder else ""
        payload = {"segments": [{"words": [
            {"start": 0.00, "end": 0.25, "word": " آزمایش"},
            {"start": 0.25, "end": 0.50, "word": " نمایش"},
            {"start": 0.50, "end": 0.75, "word": " زیرنویس"},
            {"start": 0.75, "end": 1.00, "word": " فارسی"},
        ]}]}
        ass_path.write_text(
            build_ass(payload, font=font_name, font_size=36, margin_v=20),
            encoding="utf-8",
        )
        filter_value = f"subtitles='{filter_path(ass_path)}'{fonts_option}"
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
        rtl_word_order_verified = verify_rtl_word_order(ffmpeg, ass_path, fonts_option)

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
        "font": font_name,
        "local_dana_font_found": font_name == "DanaFaNum Bold",
        "sample_text": SAMPLE_TEXT,
        "visible_glyph_pixels": True,
        "rtl_word_order_verified": rtl_word_order_verified,
        "graphics_fade_rendered": True,
        "graphics_animation_rendered": True,
        "graphics_exit_animation_rendered": True,
        "graphics_scale_animation_rendered": True,
        "bidi_and_shaping_visually_verified": False,
        "note": "RTL word placement is pixel-verified; inspect connected glyph shaping, the DanaFaNum font, and graphics appearance in the local draft.",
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
    print("Visible glyphs and right-to-left word placement were verified; inspect connected glyph shaping and the local font visually.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
