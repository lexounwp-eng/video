#!/usr/bin/env python3
"""Render a short, colorful kinetic-typography motion test over a source video."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path


def ass_time(seconds: float) -> str:
    total = round(seconds * 100)
    hours, rem = divmod(total, 360000)
    minutes, rem = divmod(rem, 6000)
    whole, centis = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{whole:02d}.{centis:02d}"


def event(layer: int, start: float, end: float, text: str) -> str:
    return f"Dialogue: {layer},{ass_time(start)},{ass_time(end)},Default,,0,0,0,,{text}"


def build_ass(width: int, height: int, duration: float) -> str:
    sx, sy = width / 1920, height / 1080
    def p(x: float, y: float) -> tuple[int, int]:
        return round(x * sx), round(y * sy)

    x0, y0 = p(120, 150)
    x1, y1 = p(120, 330)
    x2, y2 = p(120, 450)
    x3, y3 = p(124, 570)
    x4, y4 = p(120, 760)
    x5, y5 = p(120, 850)
    fs_small, fs_big, fs_mid = round(25 * sy), round(116 * sy), round(54 * sy)
    fs_tag = round(20 * sy)
    lines = []
    def add(layer, a, b, txt):
        if a < duration and b > a:
            lines.append(event(layer, max(0, a), min(duration, b), txt))

    # Editorial label: slides in, then stays as a quiet anchor.
    add(3, 0.15, 4.9,
        rf"{{\an7\pos({x0},{y0})\fnArial\fs{fs_small}\b1\c&H00F4D35E&\bord0\blur0.3\fad(180,250)\}}"
        r"FIELD NOTES  /  MOTION STUDY")
    # Main headline arrives with a large overshoot-like scale settle.
    add(4, 0.55, 3.55,
        rf"{{\an7\move({x1-180},{y1},{x1},{y1},0,520)\fscx78\fscy78\t(0,520,\fscx100\fscy100)"
        rf"\fnArial\fs{fs_big}\b1\c&H00FFFFFF&\bord2\3c&H66000000&\shad3\fad(80,180)\}}"
        r"MAKE IT")
    add(5, 0.95, 3.9,
        rf"{{\an7\move({x2+220},{y2},{x2},{y2},0,620)\fscx82\fscy82\t(0,620,\fscx100\fscy100)"
        rf"\fnArial\fs{fs_big}\b1\c&H0056D9FF&\bord2\3c&H66000000&\shad3\fad(80,200)\}}"
        r"MOVE.")
    # Fine supporting copy and a bright kinetic underline.
    add(3, 1.35, 4.05,
        rf"{{\an7\pos({x3},{y3})\fnArial\fs{fs_mid}\b0\c&H00FFFFFF&\bord0\fad(220,250)\}}"
        r"IDEAS IN MOTION")
    bar_x, bar_y = p(124, 650)
    bar_w = round(430 * sx)
    bar_h = max(5, round(8 * sy))
    add(2, 1.2, 3.8,
        rf"{{\an7\pos({bar_x},{bar_y})\p1\bord0\shad0\c&H0000B8FF&\fad(100,250)\}}"
        f"m 0 0 l {bar_w} 0 {bar_w} {bar_h} 0 {bar_h} {{\\p0}}")
    # A second, smaller typographic beat with a different color and direction.
    add(4, 4.25, 6.85,
        rf"{{\an7\move({x4},{y4+100},{x4},{y4},0,450)\fnArial\fs{fs_mid}\b1"
        rf"\c&H0058F2A6&\bord1\3c&H66000000&\fscx90\fscy90\t(0,450,\fscx100\fscy100)\fad(100,180)\}}"
        r"CREATE  /  EXPLORE  /  REPEAT")
    add(3, 4.65, 7.5,
        rf"{{\an7\pos({x5},{y5})\fnArial\fs{fs_tag}\b0\c&H00FFFFFF&\alpha&H22&\bord0\fad(220,250)\}}"
        r"TYPE  •  COLOR  •  RHYTHM")
    # Closing accent: a large, translucent corner marker.
    cx, cy = p(1710, 170)
    fs_mark = round(92 * sy)
    add(1, 0.35, 7.7,
        rf"{{\an7\pos({cx},{cy})\fnArial\fs{fs_mark}\b1\c&H00F4D35E&\alpha&H38&\bord0\fad(250,350)\}}"
        r"+")
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
ScaledBorderAndShadow: yes
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,40,&H00FFFFFF,&H000000FF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,1,0,7,30,30,30,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    return header + "\n".join(lines) + "\n"


def probe(path: Path) -> tuple[int, int]:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("ffprobe was not found on PATH.")
    result = subprocess.run(
        [ffprobe, "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "json", str(path)],
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Could not inspect source video.")
    streams = json.loads(result.stdout).get("streams", [])
    if not streams:
        raise RuntimeError("The input file has no video stream.")
    return int(streams[0]["width"]), int(streams[0]["height"])


def filter_path(path: Path) -> str:
    value = path.resolve().as_posix()
    return value.replace(":", r"\:").replace("'", r"\'").replace(",", r"\,")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Local source video")
    parser.add_argument("--start", type=float, default=0.0, help="Segment start in seconds")
    parser.add_argument("--duration", type=float, default=8.0, help="Test duration in seconds")
    parser.add_argument("--output", type=Path, default=Path("Out/Drafts/motion_test.mp4"))
    args = parser.parse_args()

    source = args.input.resolve()
    if not source.is_file():
        print(f"Input video not found: {source}", file=sys.stderr)
        return 2
    if args.start < 0 or args.duration < 2 or args.duration > 30:
        print("--start must be non-negative and --duration must be 2–30 seconds.", file=sys.stderr)
        return 2
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        print("ffmpeg was not found on PATH.", file=sys.stderr)
        return 2

    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    ass_path = output.with_suffix(".ass")
    try:
        width, height = probe(source)
        ass_path.write_text(build_ass(width, height, args.duration), encoding="utf-8-sig")
        vf = f"subtitles=filename='{filter_path(ass_path)}'"
        command = [
            ffmpeg, "-hide_banner", "-y", "-ss", str(args.start), "-i", str(source),
            "-t", str(args.duration), "-vf", vf, "-map", "0:v:0", "-map", "0:a?",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", str(output),
        ]
        result = subprocess.run(command, check=False)
        if result.returncode:
            print(f"FFmpeg render failed with exit code {result.returncode}.", file=sys.stderr)
            return result.returncode
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2

    print(f"Motion test rendered: {output}")
    print(f"Editable ASS overlay: {ass_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
