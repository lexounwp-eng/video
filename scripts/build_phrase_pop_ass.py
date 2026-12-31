#!/usr/bin/env python3
"""Build selective, animated Persian phrase callouts from Whisper transcript confidence."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

from prepare_subtitles import normalize_text

STOP_WORDS = {
    "از", "به", "با", "برای", "در", "را", "و", "یا", "که", "این", "آن",
    "یک", "هم", "اما", "اگر", "تا", "من", "ما", "شما", "او", "است", "هست",
    "بود", "شد", "می", "نمی", "های", "ها", "روی", "بعد", "قبل", "مثل",
}
PERSIAN_WORD = re.compile(r"[آ-ی]+(?:‌[آ-ی]+)*")


def ass_time(seconds: float) -> str:
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        raise ValueError("Timestamp must be finite and positive.")
    try:
        value = float(seconds)
    except (OverflowError, TypeError, ValueError):
        raise ValueError("Timestamp must be finite and positive.") from None
    if not math.isfinite(value) or value < 0 or value * 100 > 359999999:
        raise ValueError("Timestamp is outside the supported ASS range.")
    cs = round(value * 100)
    hours, rem = divmod(cs, 360000)
    minutes, rem = divmod(rem, 6000)
    whole, fraction = divmod(rem, 100)
    return f"{hours}:{minutes:02}:{whole:02}.{fraction:02}"


def _safe_ass_text(value: str) -> str:
    value = normalize_text(value)
    if any(char in value for char in ("{", "}", "\\", "\r", "\n")):
        raise ValueError("Phrase contains unsupported ASS control characters.")
    return value


def _candidate(segment: dict, index: int, min_confidence: float) -> dict | None:
    text = segment.get("text")
    words = segment.get("words")
    if not isinstance(text, str) or not isinstance(words, list) or not words:
        return None
    try:
        start, end = float(segment["start"]), float(segment["end"])
        probabilities = [float(word["probability"]) for word in words]
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if (not math.isfinite(start) or not math.isfinite(end) or start < 0
            or end <= start or end - start < 0.8 or end - start > 5.0):
        return None
    if any(not math.isfinite(p) or not 0 <= p <= 1 for p in probabilities):
        return None
    average = sum(probabilities) / len(probabilities)
    phrase = _safe_ass_text(text)
    tokens = PERSIAN_WORD.findall(phrase)
    content = [word for word in tokens if word not in STOP_WORDS and len(word) >= 3]
    if average < min_confidence or len(content) < 2 or not 10 <= len(phrase) <= 48:
        return None
    if len(tokens) > 10:
        return None
    score = average + min(len(content), 5) * 0.025
    return {
        "segment": index, "start": start, "end": end, "text": phrase,
        "confidence": round(average, 4), "score": round(score, 4),
        "emphasis_word": max(content, key=len),
    }


def select_phrases(payload: dict, min_confidence: float = 0.72,
                   min_gap: float = 7.0, max_phrases: int = 12) -> list[dict]:
    if not isinstance(payload, dict) or not isinstance(payload.get("segments"), list):
        raise ValueError("Transcript JSON must contain a segments list.")
    if not 0 <= min_confidence <= 1 or min_gap < 0 or max_phrases < 1:
        raise ValueError("Invalid phrase-selection settings.")
    candidates = []
    for index, segment in enumerate(payload["segments"], start=1):
        if isinstance(segment, dict):
            item = _candidate(segment, index, min_confidence)
            if item:
                candidates.append(item)
    # Keep the strongest phrase in each time neighborhood, then restore chronology.
    selected = []
    for item in sorted(candidates, key=lambda x: (-x["score"], x["start"], x["segment"])):
        if all(abs(item["start"] - prior["start"]) >= min_gap for prior in selected):
            selected.append(item)
            if len(selected) >= max_phrases:
                break
    return sorted(selected, key=lambda x: (x["start"], x["segment"]))


def build_ass(phrases: list[dict], width: int = 1920, height: int = 1080,
              font: str = "DanaFaNum Bold", font_size: int = 82) -> str:
    if width < 640 or height < 360 or not font or any(c in font for c in ",:{}\\\r\n"):
        raise ValueError("Invalid phrase overlay dimensions or font.")
    if isinstance(font_size, bool) or not isinstance(font_size, int) or not 36 <= font_size <= 140:
        raise ValueError("Phrase font size must be an integer from 36 to 140.")
    header = f"""[Script Info]
ScriptType: v4.00+
WrapStyle: 2
ScaledBorderAndShadow: yes
Language: fa
PlayResX: {width}
PlayResY: {height}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{font_size},&H00FFFFFF,&H0000D7FF,&H00101010,&H80000000,-1,0,1,5,2,2,100,100,150,-1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    for item in phrases:
        start, end = ass_time(item["start"]), ass_time(item["end"])
        text = _safe_ass_text(item["text"])
        emphasis = item["emphasis_word"]
        # One phrase per event: animate once, not once per spoken word.
        escaped = text.replace(emphasis, r"{\c&H0000D7FF&}" + emphasis + r"{\c&H00FFFFFF&}", 1)
        icon = "⚙" if any(word in text for word in ("تولید", "دستگاه", "سرعت")) else (
            "✚" if any(word in text for word in ("دندان", "درمان", "پزشک", "لبخند")) else "✦"
        )
        icon_text = r"{\fnSegoe UI Symbol\c&H0000D7FF&}" + icon + r"{\rDefault}  "
        animation = (
            rf"{{\an2\move({width // 2},{height - 24},{width // 2},{height - 170},0,340)"
            rf"\fscx82\fscy82\t(0,340,\fscx100\fscy100)\fad(90,160)}}"
        )
        events.append(
            f"Dialogue: 0,{start},{end},Default,,0,0,0,,{animation}{icon_text}{escaped}"
        )
    return header + "\n".join(events) + ("\n" if events else "")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--min-confidence", type=float, default=0.72)
    parser.add_argument("--min-gap", type=float, default=7.0)
    parser.add_argument("--max-phrases", type=int, default=12)
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--font-size", type=int, default=82)
    args = parser.parse_args()
    try:
        payload = json.loads(args.input.read_text(encoding="utf-8-sig"))
        phrases = select_phrases(payload, args.min_confidence, args.min_gap, args.max_phrases)
        output = build_ass(phrases, args.width, args.height, font_size=args.font_size)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output, encoding="utf-8-sig")
        review_path = args.output.with_suffix(".json")
        review_path.write_text(json.dumps({
            "selection_method": "high-confidence short speech segments; editorial review recommended",
            "human_review_required": True,
            "phrases": phrases,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"Animated emphasis phrases: {len(phrases)}")
    print(f"ASS overlay: {args.output}")
    print(f"Review list: {review_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
