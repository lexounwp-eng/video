#!/usr/bin/env python3
"""Prepare readable Persian SRT captions without changing the source transcript."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from validate_subtitles import parse_srt, validate_srt


PERSIAN_REPLACEMENTS = str.maketrans({
    "ي": "ی",
    "ك": "ک",
    "ۀ": "ه",
    "ة": "ه",
    "ؤ": "و",
    "إ": "ا",
    "أ": "ا",
    "ـ": "",
})


def normalize_text(value: str) -> str:
    value = value.translate(PERSIAN_REPLACEMENTS)
    value = value.replace(",", "،").replace(";", "؛")
    value = re.sub(r"[\t\u00a0 ]+", " ", value)
    value = re.sub(r"\s+([،؛؟.!:])", r"\1", value)
    value = re.sub(r"([،؛؟.!:])(?=\S)", r"\1 ", value)
    # Normalize common Persian prefixes and suffixes with a ZWNJ without
    # rewriting the lexical content produced by speech recognition.
    value = re.sub(
        r"(?<!\S)(نمی|می) +(?=[آ-ی])",
        lambda match: match.group(1) + "\u200c", value,
    )
    value = re.sub(
        r"(?<=[آ-ی]) +(ها|های|تر|ترین)(?=$|[ ،؛؟.!:])",
        lambda match: "\u200c" + match.group(1), value,
    )
    value = re.sub(r" {2,}", " ", value)
    return value.strip()

def wrap_caption(text: str, max_chars: int = 34, max_lines: int = 2) -> list[str]:
    if max_chars < 10 or max_lines < 1:
        raise ValueError("Caption width must be at least 10 and max lines at least 1.")
    words = text.split()
    if not words:
        return []
    lines = []
    current = ""
    for word in words:
        if len(word) > max_chars:
            if current:
                lines.append(current)
                current = ""
            for offset in range(0, len(word), max_chars):
                lines.append(word[offset:offset + max_chars])
            continue
        candidate = f"{current} {word}".strip()
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return ["\n".join(lines[index:index + max_lines])
            for index in range(0, len(lines), max_lines)]


def prepare_captions(content: str, max_chars: int = 34, max_lines: int = 2) -> tuple[str, dict]:
    cues = parse_srt(content)
    output_cues = []
    split_count = 0
    for cue in cues:
        normalized = normalize_text(cue["text"])
        chunks = wrap_caption(normalized, max_chars, max_lines)
        if not chunks:
            continue
        if len(chunks) > 1:
            split_count += 1
        start_ms = round(cue["start"] * 1000)
        end_ms = round(cue["end"] * 1000)
        duration_ms = end_ms - start_ms
        if duration_ms < len(chunks):
            raise ValueError(
                "Subtitle cue is too short to split into distinct millisecond timestamps."
            )
        weights = [max(1, len(re.sub(r"\s+", "", chunk))) for chunk in chunks]
        total_weight = sum(weights)
        cursor_ms = start_ms
        remaining_ms = duration_ms
        for index, (chunk, weight) in enumerate(zip(chunks, weights)):
            remaining_chunks = len(chunks) - index - 1
            if remaining_chunks == 0:
                chunk_duration_ms = remaining_ms
            else:
                chunk_duration_ms = round(duration_ms * weight / total_weight)
                chunk_duration_ms = min(
                    max(1, chunk_duration_ms),
                    remaining_ms - remaining_chunks,
                )
            next_ms = cursor_ms + chunk_duration_ms
            output_cues.append({
                "start": cursor_ms / 1000,
                "end": next_ms / 1000,
                "text": chunk,
            })
            cursor_ms = next_ms
            remaining_ms -= chunk_duration_ms

    lines = []
    for index, cue in enumerate(output_cues, start=1):
        start_ms = max(0, round(cue["start"] * 1000))
        end_ms = max(start_ms + 1, round(cue["end"] * 1000))
        def stamp(ms: int) -> str:
            hours, rem = divmod(ms, 3_600_000)
            minutes, rem = divmod(rem, 60_000)
            seconds, millis = divmod(rem, 1000)
            return f"{hours:02}:{minutes:02}:{seconds:02},{millis:03}"
        lines.extend([
            str(index),
            f"{stamp(start_ms)} --> {stamp(end_ms)}",
            cue["text"],
            "",
        ])
    srt = "\n".join(lines)
    errors = validate_srt(srt)
    if errors:
        raise ValueError("Prepared subtitles failed validation: " + "; ".join(errors))
    return srt, {
        "input_cues": len(cues),
        "output_cues": len(output_cues),
        "split_cues": split_count,
        "max_chars_per_line": max_chars,
        "max_lines_per_cue": max_lines,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--max-chars", type=int, default=34)
    parser.add_argument("--max-lines", type=int, default=2)
    args = parser.parse_args()
    try:
        content = args.input.read_text(encoding="utf-8-sig")
        srt, report = prepare_captions(content, args.max_chars, args.max_lines)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text("\ufeff" + srt, encoding="utf-8")
        report["input_file"] = str(args.input.resolve())
        report["output_file"] = str(args.output.resolve())
        report_path = args.output.with_suffix(".json")
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    except (OSError, UnicodeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"Prepared {report['output_cues']} caption cue(s): {args.output}")
    print(f"Preparation report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
