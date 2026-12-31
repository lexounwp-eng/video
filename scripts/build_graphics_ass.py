#!/usr/bin/env python3
"""Build timed, reviewable callout graphics as an ASS overlay from JSON."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import textwrap
from pathlib import Path

POSITIONS = {
    "top": (70, 170),
    "middle": (70, 820),
    "bottom": (70, 1450),
}
COLOR_RE = re.compile(r"^&H[0-9A-Fa-f]{8}$")


def ass_time(seconds: float) -> str:
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        raise ValueError("ASS time must be finite and non-negative.")
    try:
        seconds = float(seconds)
    except (OverflowError, ValueError):
        raise ValueError("ASS time must be finite and non-negative.") from None
    scaled = seconds * 100
    if seconds < 0 or not math.isfinite(seconds) or not math.isfinite(scaled):
        raise ValueError("ASS time exceeds the supported centisecond range.")
    centiseconds = round(scaled)
    hours, remainder = divmod(centiseconds, 360000)
    minutes, remainder = divmod(remainder, 6000)
    whole, fraction = divmod(remainder, 100)
    return f"{hours}:{minutes:02d}:{whole:02d}.{fraction:02d}"


def safe_text(value, field: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"Callout {field} must be a string.")
    value = " ".join(value.split())
    if not value:
        raise ValueError(f"Callout {field} must not be empty.")
    if any(char in value for char in ("{", "}", "\\", "\r", "\n")):
        raise ValueError(f"Callout {field} contains unsupported ASS control characters.")
    limit = 28 if field == "title" else 70
    if len(value) > limit:
        raise ValueError(f"Callout {field} must be at most {limit} characters.")
    return value


def wrap_ass_text(value: str, width: int) -> str:
    lines = textwrap.wrap(value, width=width, break_long_words=False,
                          break_on_hyphens=False) or [value]
    return r"\N".join(lines)


def _fade_value(item: dict, field: str, index: int) -> int:
    value = item.get(field, 0)
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 2000:
        raise ValueError(f"Callout {index} {field} must be an integer from 0 to 2000.")
    return value


def _animation_tag(item: dict, index: int, x: int, y: int) -> str:
    animation = item.get("entry_animation", "none")
    if not isinstance(animation, str) or animation not in {"none", "slide_left", "slide_right", "slide_up", "slide_down"}:
        raise ValueError(
            f"Callout {index} entry_animation must be none, slide_left, slide_right, slide_up, or slide_down."
        )
    distance = item.get("animation_distance", 60)
    if (isinstance(distance, bool) or not isinstance(distance, int)
            or not 1 <= distance <= 300):
        raise ValueError(f"Callout {index} animation_distance must be an integer from 1 to 300.")
    duration = item.get("animation_duration_ms", 350)
    if (isinstance(duration, bool) or not isinstance(duration, int)
            or not 100 <= duration <= 1500):
        raise ValueError(f"Callout {index} animation_duration_ms must be an integer from 100 to 1500.")
    if animation == "none":
        return ""
    offsets = {
        "slide_left": (distance, 0),
        "slide_right": (-distance, 0),
        "slide_up": (0, distance),
        "slide_down": (0, -distance),
    }
    dx, dy = offsets[animation]
    return rf"\move({x + dx},{y + dy},{x},{y},0,{duration})"


def _exit_animation_tag(item: dict, index: int, x: int, y: int) -> str:
    animation = item.get("exit_animation", "none")
    if not isinstance(animation, str) or animation not in {
        "none", "slide_left", "slide_right", "slide_up", "slide_down"
    }:
        raise ValueError(
            f"Callout {index} exit_animation must be none, slide_left, slide_right, slide_up, or slide_down."
        )
    distance = item.get("exit_animation_distance", 60)
    if (isinstance(distance, bool) or not isinstance(distance, int)
            or not 1 <= distance <= 300):
        raise ValueError(
            f"Callout {index} exit_animation_distance must be an integer from 1 to 300."
        )
    duration = item.get("exit_animation_duration_ms", 350)
    if (isinstance(duration, bool) or not isinstance(duration, int)
            or not 100 <= duration <= 1500):
        raise ValueError(
            f"Callout {index} exit_animation_duration_ms must be an integer from 100 to 1500."
        )
    if animation == "none":
        return ""
    offsets = {
        "slide_left": (-distance, 0),
        "slide_right": (distance, 0),
        "slide_up": (0, -distance),
        "slide_down": (0, distance),
    }
    dx, dy = offsets[animation]
    return rf"\move({x},{y},{x + dx},{y + dy},0,{duration})"


def _coordinate(item: dict, field: str, default: int, maximum: int, index: int) -> int:
    value = item.get(field, default)
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= maximum:
        raise ValueError(
            f"Callout {index} {field} must be an integer from 0 to {maximum}."
        )
    return value


def _panel_dimension(item: dict, field: str, default: int, minimum: int, maximum: int, index: int) -> int:
    value = item.get(field, default)
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise ValueError(
            f"Callout {index} {field} must be an integer from {minimum} to {maximum}."
        )
    return value


def _style_integer(item: dict, field: str, default: int, minimum: int, maximum: int, index: int) -> int:
    value = item.get(field, default)
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise ValueError(
            f"Callout {index} {field} must be an integer from {minimum} to {maximum}."
        )
    return value


def _scale_settings(item: dict, field: str, duration_field: str, index: int) -> tuple[int, int]:
    scale = item.get(field, 100)
    if isinstance(scale, bool) or not isinstance(scale, int) or not 50 <= scale <= 150:
        raise ValueError(f"Callout {index} {field} must be an integer from 50 to 150.")
    duration = item.get(duration_field, 350)
    if (isinstance(duration, bool) or not isinstance(duration, int)
            or not 100 <= duration <= 1500):
        raise ValueError(
            f"Callout {index} {duration_field} must be an integer from 100 to 1500."
        )
    return scale, duration


def _scale_animation_tag(scale: int, duration: int, phase: str) -> str:
    if scale == 100:
        return ""
    if phase == "entry":
        return rf"\fscx{scale}\fscy{scale}\t(0,{duration},\fscx100\fscy100)"
    if phase == "exit":
        return rf"\fscx100\fscy100\t(0,{duration},\fscx{scale}\fscy{scale})"
    return ""


def build_graphics_ass(data: dict, duration: float) -> str:
    if not isinstance(data, dict) or not isinstance(data.get("callouts"), list):
        raise ValueError("Graphics config must be an object containing a callouts list.")
    if isinstance(duration, bool) or not isinstance(duration, (int, float)):
        raise ValueError("Source duration must be finite and positive.")
    try:
        duration = float(duration)
    except (OverflowError, ValueError):
        raise ValueError("Source duration must be finite and positive.") from None
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Source duration must be finite and positive.")
    callouts = data["callouts"]
    if not callouts:
        raise ValueError("Graphics config must contain at least one callout.")
    if len(callouts) > 30:
        raise ValueError("At most 30 callouts are supported.")
    events = []
    occupied_positions = []
    for index, item in enumerate(callouts, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Callout {index} must be an object.")
        raw_start, raw_end = item.get("start"), item.get("end")
        if (isinstance(raw_start, bool) or isinstance(raw_end, bool)
                or not isinstance(raw_start, (int, float))
                or not isinstance(raw_end, (int, float))):
            raise ValueError(f"Callout {index} has invalid start/end timing.")
        try:
            start, end = float(raw_start), float(raw_end)
        except (OverflowError, ValueError):
            raise ValueError(f"Callout {index} has invalid start/end timing.") from None
        if not math.isfinite(start) or not math.isfinite(end) or start < 0 or end <= start or end > duration + 0.001:
            raise ValueError(f"Callout {index} timing is outside the source duration.")
        if not math.isfinite(start * 100) or not math.isfinite(end * 100):
            raise ValueError(f"Callout {index} timing exceeds the supported ASS time range.")
        if round(end * 100) <= round(start * 100):
            raise ValueError(f"Callout {index} duration is below ASS centisecond precision.")
        fade_in_ms = _fade_value(item, "fade_in_ms", index)
        fade_out_ms = _fade_value(item, "fade_out_ms", index)
        if fade_in_ms + fade_out_ms > (end - start) * 1000:
            raise ValueError(f"Callout {index} fade duration exceeds its display duration.")
        fade_tag = (rf"\fad({fade_in_ms},{fade_out_ms})"
                    if fade_in_ms or fade_out_ms else "")
        position = item.get("position", "top")
        if not isinstance(position, str) or position not in POSITIONS:
            raise ValueError(f"Callout {index} position must be top, middle, or bottom.")
        default_x, default_y = POSITIONS[position]
        panel_width = _panel_dimension(item, "panel_width", 940, 850, 1000, index)
        panel_height = _panel_dimension(item, "panel_height", 190, 190, 400, index)
        x = _coordinate(item, "x", default_x, 1080 - panel_width, index)
        y = _coordinate(item, "y", default_y, 1920 - panel_height, index)
        title = safe_text(item.get("title"), "title")
        title_font_size = _style_integer(item, "title_font_size", 48, 28, 72, index)
        body_font_size = _style_integer(item, "body_font_size", 32, 20, 48, index)
        accent_width = _style_integer(item, "accent_width", 12, 4, 24, index)
        panel_opacity = _style_integer(item, "panel_opacity", 33, 0, 100, index)
        panel_color = item.get("panel_color", "&H00101010")
        if not isinstance(panel_color, str) or not re.fullmatch(r"&H[0-9A-Fa-f]{8}", panel_color):
            raise ValueError(f"Callout {index} panel_color must use ASS &HAABBGGRR format.")
        panel_alpha = round((100 - panel_opacity) * 255 / 100)
        panel_alpha_hex = f"{panel_alpha:02X}"
        body_wrap_width = max(12, int((panel_width - 76) / (body_font_size * 0.60)))
        body = wrap_ass_text(safe_text(item.get("body"), "body"), body_wrap_width)
        if len(body.split(r"\N")) * body_font_size * 1.25 + 28 > panel_height - 18:
            raise ValueError(f"Callout {index} body text does not fit panel_height; increase panel_height or reduce body_font_size.")
        accent = item.get("accent_color", "&H0000D7FF")
        if not isinstance(accent, str) or not COLOR_RE.fullmatch(accent):
            raise ValueError(f"Callout {index} accent_color must use ASS &HAABBGGRR format.")
        for previous_x, previous_y, previous_width, previous_height, previous_start, previous_end in occupied_positions:
            overlaps_in_time = start < previous_end and end > previous_start
            overlaps_in_space = (
                x < previous_x + previous_width and x + panel_width > previous_x
                and y < previous_y + previous_height and y + panel_height > previous_y
            )
            if overlaps_in_time and overlaps_in_space:
                raise ValueError(f"Callout {index} overlaps another callout on screen.")
        occupied_positions.append((x, y, panel_width, panel_height, start, end))
        entry_animation = item.get("entry_animation", "none")
        exit_animation = item.get("exit_animation", "none")
        entry_slide_ms = item.get("animation_duration_ms", 350) if entry_animation != "none" else 0
        exit_slide_ms = item.get("exit_animation_duration_ms", 350) if exit_animation != "none" else 0
        entry_scale, entry_scale_ms = _scale_settings(
            item, "entry_scale_percent", "entry_scale_duration_ms", index
        )
        exit_scale, exit_scale_ms = _scale_settings(
            item, "exit_scale_percent", "exit_scale_duration_ms", index
        )
        entry_ms = max(entry_slide_ms, entry_scale_ms if entry_scale != 100 else 0)
        exit_ms = max(exit_slide_ms, exit_scale_ms if exit_scale != 100 else 0)
        if entry_ms + exit_ms > (end - start) * 1000:
            raise ValueError(f"Callout {index} entry and exit animations exceed its display duration.")
        panel_static = rf"\pos({x},{y})"
        title_static = rf"\pos({x + 38},{y + 28})"
        body_y = y + 28 + title_font_size + 26
        body_static = rf"\pos({x + 38},{body_y})"
        panel_entry = _animation_tag(item, index, x, y) or panel_static
        title_entry = _animation_tag(item, index, x + 38, y + 28) or title_static
        body_entry = _animation_tag(item, index, x + 38, y + 102) or body_static
        panel_exit = _exit_animation_tag(item, index, x, y) or panel_static
        title_exit = _exit_animation_tag(item, index, x + 38, y + 28) or title_static
        body_exit = _exit_animation_tag(item, index, x + 38, y + 102) or body_static
        # Split the callout into entry, hold, and exit events for independent motion.
        entry_end = start + entry_ms / 1000
        exit_start = end - exit_ms / 1000
        segments = []
        if entry_ms:
            segments.append((start, entry_end, "entry"))
        if exit_start > entry_end:
            segments.append((entry_end, exit_start, "hold"))
        if exit_ms:
            segments.append((exit_start, end, "exit"))
        if not segments:
            segments.append((start, end, "hold"))
        panel = (r"{\an7" + panel_static + r"\p1\bord0\shad0\1c&H" +
                 panel_color[4:] + r"&\1a&H" + panel_alpha_hex + r"&}" +
                 f"m 0 0 l {panel_width} 0 {panel_width} {panel_height} 0 {panel_height}")
        rail = (r"{\an7" + panel_static + r"\p1\bord0\shad0\1c&H" + accent[4:] +
                r"&\1a&H" + accent[2:4] + r"&}" +
                f"m 0 0 l {accent_width} 0 {accent_width} {panel_height} 0 {panel_height}")
        title_text = (r"{\an7" + title_static +
                      r"\fnVazirmatn\fs" + str(title_font_size) +
                      r"\bold1\bord1.5\shad0\1c&H00FFFFFF&}" + title)
        body_text = (r"{\an7" + body_static +
                     r"\fnVazirmatn\fs" + str(body_font_size) +
                     r"\bold0\bord1\shad0\1c&H00E8E8E8&}" + body)
        for segment_start, segment_end, phase in segments:
            segment_fade_in = fade_in_ms if segment_start == start else 0
            segment_fade_out = fade_out_ms if segment_end == end else 0
            segment_fade = (
                rf"\fad({segment_fade_in},{segment_fade_out})"
                if segment_fade_in or segment_fade_out else ""
            )
            if phase == "entry":
                positions = (panel_entry, title_entry, body_entry)
                scale_tag = _scale_animation_tag(entry_scale, entry_scale_ms, "entry")
            elif phase == "exit":
                positions = (panel_exit, title_exit, body_exit)
                scale_tag = _scale_animation_tag(exit_scale, exit_scale_ms, "exit")
            else:
                positions = (panel_static, title_static, body_static)
                scale_tag = ""
            panel_pos, title_pos, body_pos = positions
            layer_templates = (
                (0, panel, panel_static, panel_pos),
                (1, rail, panel_static, panel_pos),
                (2, title_text, title_static, title_pos),
                (2, body_text, body_static, body_pos),
            )
            for layer, template, static_pos, position_tag in layer_templates:
                event_text = template.replace(r"{\an7", r"{\an7" + segment_fade + scale_tag, 1)
                event_text = event_text.replace(static_pos, position_tag, 1)
                events.append(
                    f"Dialogue: {layer},{ass_time(segment_start)},{ass_time(segment_end)},Default,,0,0,0,,{event_text}"
                )
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
ScaledBorderAndShadow: yes
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Vazirmatn,42,&H00FFFFFF,&H000000FF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,1,0,7,40,40,40,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    return header + "\n".join(events) + ("\n" if events else "")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--duration", type=float, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_text(encoding="utf-8-sig"))
        result = build_graphics_ass(data, args.duration)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(result, encoding="utf-8")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"Graphics overlay: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
