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


SAMPLE_TEXT = "آزمایش نمایش زیرنویس فارسی"


def filter_path(path: Path) -> str:
    """Escape a filesystem path for use inside an FFmpeg filter argument."""
    value = path.resolve().as_posix()
    return (value.replace("\\", "\\\\")
            .replace(":", r"\\:")
            .replace("'", r"\\'")
            .replace(",", r"\\,")
            .replace("[", r"\\[")
            .replace("]", r"\\]"))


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
        ass_path.write_text(
            """[Script Info]
ScriptType: v4.00+
PlayResX: 640
PlayResY: 360
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,36,&H00FFFFFF,&H000000FF,&H00101010,&H80000000,1,0,1,2,0,5,30,30,20,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,{SAMPLE_TEXT}
""",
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

    return {
        "status": "passed",
        "filter": "subtitles/libass",
        "sample_text": SAMPLE_TEXT,
        "visible_glyph_pixels": True,
        "bidi_and_shaping_visually_verified": False,
        "note": "Inspect the normal draft render to confirm Persian word order and glyph shaping.",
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
