#!/usr/bin/env python3
"""Create word-by-word highlighted ASS subtitles from Whisper word timestamps."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import unicodedata
from pathlib import Path


def ass_time(seconds: float) -> str:
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        raise ValueError("ASS timestamp must be a finite number.")
    try:
        seconds = float(seconds)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError("ASS timestamp must be a finite number.") from exc
    if not math.isfinite(seconds):
        raise ValueError("ASS timestamp must be a finite number.")
    try:
        centiseconds = max(0, round(seconds * 100))
    except (OverflowError, ValueError) as exc:
        raise ValueError("ASS timestamp is outside the supported range.") from exc
    hours, remainder = divmod(centiseconds, 360000)
    minutes, remainder = divmod(remainder, 6000)
    secs, cs = divmod(remainder, 100)
    return f"{hours}:{minutes:02}:{secs:02}.{cs:02}"


def ass_escape(value: str) -> str:
    return value.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}").replace("\n", r"\N")


def build_ass(payload: dict, font: str = "DanaFaNum Bold", font_size: int = 58,
              primary: str = "&H00FFFFFF", highlight: str = "&H000000FF",
              outline: str = "&H00101010", outline_width: int = 3,
              margin_v: int = 115, max_chars: int = 34) -> str:
    if not isinstance(payload, dict) or not isinstance(payload.get("segments"), list):
        raise ValueError("Transcript JSON must contain a segments list.")
    if not font or any(char in font for char in {",", ":", "'", "{", "}", chr(10), chr(13)}):
        raise ValueError("Invalid font name.")
    style_values = (font_size, outline_width, margin_v)
    if (any(isinstance(value, bool) or not isinstance(value, int) for value in style_values)
            or not 8 <= font_size <= 200 or not 0 <= outline_width <= 20
            or not 0 <= margin_v <= 1000):
        raise ValueError("Subtitle style values must be integers within their supported ranges.")
    color_re = re.compile(r"^&H[0-9A-Fa-f]{8}$")
    if not all(color_re.fullmatch(color) for color in (primary, highlight, outline)):
        raise ValueError("ASS colors must use &HAABBGGRR format.")

    header = f"""[Script Info]
ScriptType: v4.00+
WrapStyle: 0
ScaledBorderAndShadow: yes
Language: fa
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{font_size},{primary},{highlight},{outline},&H80000000,-1,0,1,{outline_width},1,2,50,50,{margin_v},-1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    for segment_index, segment in enumerate(payload["segments"], start=1):
        if not isinstance(segment, dict):
            raise ValueError(f"Invalid transcript segment {segment_index}; expected an object.")
        words = segment.get("words")
        if not isinstance(words, list) or not words:
            continue
        clean_words = []
        for word in words:
            if not isinstance(word, dict):
                raise ValueError(f"Invalid word entry in segment {segment_index}; expected an object.")
            start_value, end_value, text = word.get("start"), word.get("end"), word.get("word")
            if (isinstance(start_value, bool) or not isinstance(start_value, (int, float))
                    or isinstance(end_value, bool) or not isinstance(end_value, (int, float))
                    or not isinstance(text, str)):
                raise ValueError(f"Invalid word data in segment {segment_index}.")
            try:
                start, end = float(start_value), float(end_value)
            except (OverflowError, TypeError, ValueError) as exc:
                raise ValueError(f"Invalid word timing in segment {segment_index}.") from exc
            if not math.isfinite(start) or not math.isfinite(end) or start < 0 or end <= start or not text.strip():
                raise ValueError(f"Invalid word timing in segment {segment_index}.")
            clean_words.append({"start": start, "end": end, "text": text.strip()})
        if any(current["start"] < previous["start"] or current["start"] < previous["end"] - 0.05
               for previous, current in zip(clean_words, clean_words[1:])):
            raise ValueError(f"Word timestamps overlap or are out of order in segment {segment_index}.")
        if isinstance(max_chars, bool) or not isinstance(max_chars, int) or max_chars < 8:
            raise ValueError("Maximum subtitle line length must be at least 8 characters.")

        chunks = []
        current_chunk = []
        current_length = 0
        for word in clean_words:
            word_length = len(word["text"].strip())
            separator_length = 1 if current_chunk else 0
            if current_chunk and current_length + separator_length + word_length > max_chars:
                chunks.append(current_chunk)
                current_chunk = []
                current_length = 0
                separator_length = 0
            current_chunk.append(word)
            current_length += separator_length + word_length
        if current_chunk:
            chunks.append(current_chunk)

        for chunk in chunks:
            for active_index, active in enumerate(chunk):
                start = active["start"]
                end = active["end"]
                if active_index + 1 < len(chunk):
                    end = chunk[active_index + 1]["start"]
                if end <= start:
                    continue
                highlighted = []
                for index, word in enumerate(chunk):
                    text = word["text"]
                    if index:
                        first_category = unicodedata.category(text[0])
                        previous_last_category = unicodedata.category(chunk[index - 1]["text"][-1])
                        if not first_category.startswith("P") or first_category in {"Ps", "Pi"}:
                            if previous_last_category not in {"Ps", "Pi"}:
                                highlighted.append(" ")
                    value = ass_escape(text)
                    color = highlight if index == active_index else primary
                    highlighted.append(r"{\c" + color + "}" + value + r"{\c" + primary + "}")
                line = "".join(highlighted)
                events.append(
                    f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Default,,0,0,0,,{line}"
                )
    if not events:
        raise ValueError("No word-level timestamps found. Re-run transcription with word timestamps enabled.")
    return header + "\n".join(events) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--font", default="DanaFaNum Bold")
    parser.add_argument("--font-size", type=int, default=58)
    parser.add_argument("--primary-color", default="&H00FFFFFF")
    parser.add_argument("--highlight-color", default="&H000000FF")
    parser.add_argument("--outline-color", default="&H00101010")
    parser.add_argument("--outline", type=int, default=3)
    parser.add_argument("--margin-v", type=int, default=115)
    args = parser.parse_args()
    try:
        payload = json.loads(args.input.read_text(encoding="utf-8-sig"))
        result = build_ass(payload, args.font, args.font_size, args.primary_color,
                           args.highlight_color, args.outline_color, args.outline, args.margin_v)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(result, encoding="utf-8-sig")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"Word-highlight subtitles: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
