#!/usr/bin/env python3
"""Render a short Persian kinetic-typography test over local source footage."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path


def ts(seconds: float) -> str:
    value = round(seconds * 100)
    h, value = divmod(value, 360000)
    m, value = divmod(value, 6000)
    s, cs = divmod(value, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def ass_text(width: int, height: int, duration: float) -> str:
    sx, sy = width / 1920, height / 1080
    def xy(x: float, y: float) -> tuple[int, int]:
        return round(x * sx), round(y * sy)

    # Editorial composition: restrained dark plate, vivid cyan accent, staggered Persian type.
    left, top = xy(112, 610)
    title_size, sub_size, tag_size = round(82 * sy), round(34 * sy), round(22 * sy)
    accent_w, accent_h = round(8 * sx), round(128 * sy)
    events: list[str] = []

    def add(layer: int, start: float, end: float, body: str) -> None:
        if start < duration and end > start:
            events.append(
                f"Dialogue: {layer},{ts(max(0, start))},{ts(min(duration, end))},Default,,0,0,0,,{body}"
            )

    # Thin accent rail grows vertically; its motion is deliberately separate from the text.
    ax, ay = xy(112, 584)
    add(0, 0.18, 3.55,
        rf"{{\an7\pos({ax},{ay})\p1\bord0\shad0\1c&H00E7C35A&\fad(120,260)}}"
        + f"m 0 0 l {accent_w} 0 {accent_w} {accent_h} 0 {accent_h}{{\p0}}")

    # Small editorial eyebrow.
    ex, ey = xy(145, 590)
    add(2, 0.28, 3.55,
        rf"{{\an7\pos({ex},{ey})\fnDanaFaNum Bold\fs{tag_size}\b1\1c&H00E7C35A&\bord0\fad(180,220)}}"
        "روایت تصویری  /  تست موشن")

    # Main headline enters with a short masked-style reveal and easing.
    tx, ty = xy(145, 660)
    add(4, 0.55, 3.5,
        rf"{{\an7\move({tx+90},{ty},{tx},{ty},0,620)\fnDanaFaNum Bold\fs{title_size}\b1"
        rf"\1c&H00FFFFFF&\bord1\3c&H55000000&\shad1\fscx94\fscy94"
        rf"\t(0,620,2,\fscx100\fscy100)\fad(80,220)}}"
        "از ایده تا حرکت")

    # Secondary line is smaller and delayed, with a different accent.
    sx0, sy0 = xy(148, 790)
    add(3, 1.05, 4.05,
        rf"{{\an7\move({sx0-55},{sy0},{sx0},{sy0},0,520)\fnDanaFaNum Bold\fs{sub_size}\b0"
        rf"\1c&H00E7E7E7&\bord0\t(0,520,2,\fscx100)\fad(100,240)}}"
        "هر جزئیات، یک روایت")

    # A second beat at the end; distinct position, scale and accent.
    bx, by = xy(145, 680)
    add(4, 4.15, 7.75,
        rf"{{\an7\move({bx},{by+70},{bx},{by},0,540)\fnDanaFaNum Bold\fs{round(66*sy)}\b1"
        rf"\1c&H00E7C35A&\bord1\3c&H55000000&\fscx88\fscy88"
        rf"\t(0,540,2,\fscx100\fscy100)\fad(100,250)}}"
        "دقیق‌تر ببین")

    # Quiet footer appears last; keeps the frame from feeling like a title-card template.
    fx, fy = xy(148, 790)
    add(2, 4.75, 7.8,
        rf"{{\an7\pos({fx},{fy})\fnDanaFaNum Bold\fs{tag_size}\b0\1c&H00FFFFFF&"
        rf"\alpha&H22&\bord0\fad(220,260)}}"
        "تصویر  •  ریتم  •  معنا")

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
ScaledBorderAndShadow: yes
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,DanaFaNum Bold,40,&H00FFFFFF,&H000000FF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,1,0,7,30,30,30,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    return header + "\n".join(events) + "\n"


def probe(source: Path) -> tuple[int, int]:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "json", str(source)],
        capture_output=True, text=True, encoding="utf-8",
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "ffprobe failed")
    streams = json.loads(result.stdout).get("streams", [])
    if not streams:
        raise RuntimeError("No video stream found")
    return int(streams[0]["width"]), int(streams[0]["height"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--start", type=float, default=4.0)
    parser.add_argument("--duration", type=float, default=8.0)
    parser.add_argument("--output", type=Path, default=Path("Out/Drafts/persian_motion_test.mp4"))
    args = parser.parse_args()
    source = args.input.resolve()
    if not source.is_file():
        print(f"Video not found: {source}", file=sys.stderr)
        return 2
    if args.start < 0 or not 2 <= args.duration <= 30:
        print("Invalid start/duration.", file=sys.stderr)
        return 2
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        print("FFmpeg and ffprobe must be available on PATH.", file=sys.stderr)
        return 2
    output = args.output.resolve()
    if output == source:
        print("Refusing to overwrite source video.", file=sys.stderr)
        return 2
    output.parent.mkdir(parents=True, exist_ok=True)
    ass = output.with_suffix(".ass")
    try:
        width, height = probe(source)
        ass.write_text(ass_text(width, height, args.duration), encoding="utf-8-sig")
        fonts = Path(__file__).resolve().parents[1] / "assets" / "fonts"
        escaped_fonts = fonts.as_posix().replace(":", r"\:")
        font_arg = f":fontsdir='{escaped_fonts}'" if fonts.is_dir() else ""
        ass_path = ass.resolve().as_posix().replace(":", r"\:").replace("'", r"\'")
        vf = f"subtitles=filename='{ass_path}'{font_arg}"
        cmd = [ffmpeg, "-hide_banner", "-y", "-ss", str(args.start), "-i", str(source),
               "-t", str(args.duration), "-vf", vf, "-map", "0:v:0", "-map", "0:a?",
               "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(output)]
        result = subprocess.run(cmd, check=False)
        if result.returncode:
            return result.returncode
        if not output.is_file() or output.stat().st_size == 0:
            raise RuntimeError("FFmpeg returned success but output is missing/empty.")
    except (OSError, RuntimeError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"Persian motion test: {output}")
    print(f"Editable overlay: {ass}")
    print("Font requested: DanaFaNum Bold (assets/fonts is supplied to libass when present)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
