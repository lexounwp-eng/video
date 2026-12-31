#!/usr/bin/env python3
"""Create a complete reference-style Persian caption track from the cleaned SRT."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from validate_subtitles import parse_srt, validate_srt

STOP_WORDS = {
    "از", "به", "با", "برای", "در", "را", "و", "یا", "که", "این", "آن",
    "یک", "هم", "اما", "اگر", "تا", "من", "ما", "شما", "او", "است", "هست",
    "بود", "شد", "می", "نمی", "های", "ها", "روی", "بعد", "قبل", "مثل",
    "هستند", "باشد", "شود", "کرد", "کنند", "کردن", "دارند", "دارد", "بده", "بدهید", "بکن", "بکنید",
}
WORD_RE = re.compile(r"[آ-ی]+(?:‌[آ-ی]+)*")


def ass_time(seconds: float) -> str:
    total = max(0, round(seconds * 100))
    hours, remainder = divmod(total, 360000)
    minutes, remainder = divmod(remainder, 6000)
    whole, centiseconds = divmod(remainder, 100)
    return f"{hours}:{minutes:02}:{whole:02}.{centiseconds:02}"


def choose_emphasis_word(text: str) -> str | None:
    words = [word for word in WORD_RE.findall(text)
             if len(word) >= 3 and word not in STOP_WORDS]
    if not words:
        return None
    # Stable deterministic fallback: emphasize one meaningful-looking content word,
    # never the entire sentence. This is deliberately conservative and reviewable.
    return max(dict.fromkeys(words), key=lambda word: (len(word), -words.index(word)))


def escape_ass_text(text: str) -> str:
    if any(char in text for char in ("{", "}", "\\", "\r")):
        raise ValueError("Caption contains unsupported ASS control characters.")
    return text.replace("\n", r"\N")


def build_caption_ass(srt_content: str, width: int = 1080, height: int = 1920,
                      font: str = "DanaFaNum Bold", font_size: int = 62,
                      margin_v: int = 185) -> tuple[str, dict[str, Any]]:
    if width < 640 or height < 960 or width >= height or width % 2 or height % 2:
        raise ValueError("Caption canvas must be an even portrait frame of at least 640x960.")
    if not font or any(char in font for char in ",:{}\\\r\n"):
        raise ValueError("Invalid caption font.")
    if not 24 <= font_size <= 120 or not 0 <= margin_v <= 500:
        raise ValueError("Invalid caption font size or vertical margin.")
    errors = validate_srt(srt_content)
    if errors:
        raise ValueError("Input SRT is invalid: " + "; ".join(errors))
    cues = parse_srt(srt_content)
    header = f"""[Script Info]
ScriptType: v4.00+
WrapStyle: 2
ScaledBorderAndShadow: yes
Language: fa
PlayResX: {width}
PlayResY: {height}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{font_size},&H00FFFFFF,&H0000D7FF,&H00000000,&H80000000,-1,0,1,4.2,1.4,2,75,75,{margin_v},-1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    emphasized = []
    for cue in cues:
        text = escape_ass_text(str(cue["text"]).strip())
        if not text:
            continue
        word = choose_emphasis_word(text)
        if word:
            escaped_word = re.escape(word)
            text, count = re.subn(
                rf"(?<![آ-ی])({escaped_word})(?![آ-ی])",
                lambda match: r"{\c&H0000D7FF&}" + match.group(1) + r"{\c&H00FFFFFF&}",
                text, count=1
            )
            if count:
                emphasized.append({"start": cue["start"], "word": word})
        events.append(
            f"Dialogue: 0,{ass_time(cue['start'])},{ass_time(cue['end'])},Default,,0,0,0,,{text}"
        )
    output = header + "\n".join(events) + ("\n" if events else "")
    return output, {
        "caption_count": len(events),
        "emphasized_words": emphasized,
        "style": {
            "canvas": [width, height], "font": font, "font_size": font_size,
            "font_color": "#FFFFFF", "emphasis_color": "#FFD700",
            "outline_color": "#000000", "outline": 4.2, "shadow": 1.4,
            "alignment": "bottom_center", "margin_v": margin_v,
            "animation": "none; timed caption cuts only",
        },
        "source": "cleaned SRT; wording and timing are not rewritten",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--width", type=int, default=1080)
    parser.add_argument("--height", type=int, default=1920)
    parser.add_argument("--font-size", type=int, default=62)
    parser.add_argument("--margin-v", type=int, default=185)
    args = parser.parse_args()
    try:
        content = args.input.read_text(encoding="utf-8-sig")
        ass, report = build_caption_ass(content, args.width, args.height,
                                        font_size=args.font_size, margin_v=args.margin_v)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(ass, encoding="utf-8-sig")
        report_path = args.output.with_suffix(".json")
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    except (OSError, UnicodeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"Complete reference-style captions: {report['caption_count']}")
    print(f"ASS: {args.output}")
    print(f"Style report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
