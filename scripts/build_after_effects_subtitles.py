#!/usr/bin/env python3
"""Generate an editable After Effects subtitle-composition script from cleaned SRT."""

from __future__ import annotations

import argparse
import html
import json
import math
import re
import sys
from pathlib import Path

TIMESTAMP = re.compile(
    r"^(?P<start>\d{2}:\d{2}:\d{2}[,.]\d{3})\s*-->\s*"
    r"(?P<end>\d{2}:\d{2}:\d{2}[,.]\d{3})(?:\s+.*)?$"
)
TAG = re.compile(r"<[^>]*>")


def parse_timestamp(value: str) -> float:
    hours, minutes, rest = value.replace(",", ".").split(":")
    seconds, milliseconds = rest.split(".")
    return int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int(milliseconds) / 1000


def parse_srt(content: str, duration: float | None = None, max_cues: int = 2000) -> list[dict]:
    if not isinstance(content, str):
        raise ValueError("SRT content must be text.")
    normalized = content.replace("\ufeff", "").replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n\s*\n", normalized.strip()) if normalized.strip() else []
    cues = []
    for block_index, block in enumerate(blocks, 1):
        lines = block.splitlines()
        timing_index = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if timing_index is None:
            raise ValueError(f"SRT block {block_index} has no timing line.")
        match = TIMESTAMP.match(lines[timing_index].strip())
        if not match:
            raise ValueError(f"SRT block {block_index} has invalid timing.")
        start = parse_timestamp(match.group("start"))
        end = parse_timestamp(match.group("end"))
        if start < 0 or end <= start:
            raise ValueError(f"SRT block {block_index} has invalid timing (in/out points).")
        text = "\n".join(lines[timing_index + 1:]).strip()
        text = html.unescape(TAG.sub("", text)).strip()
        text = "\n".join(line.strip() for line in text.splitlines() if line.strip())
        if not text:
            continue
        if duration is not None and end > duration + 0.05:
            raise ValueError(f"SRT block {block_index} exceeds source duration.")
        cues.append({"start": round(start, 3), "end": round(end, 3), "text": text})
        if len(cues) > max_cues:
            raise ValueError(f"SRT contains more than {max_cues} subtitle cues.")
    if not cues:
        raise ValueError("SRT contains no usable subtitle cues.")
    return cues


def build_after_effects_script(
    cues: list[dict],
    output_project: Path,
    width: int = 1920,
    height: int = 1080,
    fps: float = 50.0,
    font: str = "DanaFaNum Bold",
    font_size: int = 58,
    source_media: Path | None = None,
    duration: float | None = None,
) -> str:
    if not isinstance(cues, list) or not cues:
        raise ValueError("At least one subtitle cue is required.")
    if isinstance(width, bool) or not isinstance(width, int) or width < 2 or width % 2:
        raise ValueError("Composition width must be a positive even integer.")
    if isinstance(height, bool) or not isinstance(height, int) or height < 2 or height % 2:
        raise ValueError("Composition height must be a positive even integer.")
    if isinstance(fps, bool) or not isinstance(fps, (int, float)) or not 1 <= fps <= 120:
        raise ValueError("Frame rate must be between 1 and 120.")
    if isinstance(font_size, bool) or not isinstance(font_size, int) or not 12 <= font_size <= 200:
        raise ValueError("Font size must be between 12 and 200.")
    previous_start = -1.0
    normalized = []
    for index, cue in enumerate(cues, 1):
        if not isinstance(cue, dict) or not isinstance(cue.get("text"), str):
            raise ValueError(f"Subtitle cue {index} is invalid.")
        start, end = cue.get("start"), cue.get("end")
        if (isinstance(start, bool) or not isinstance(start, (int, float))
                or isinstance(end, bool) or not isinstance(end, (int, float))
                or start < 0 or end <= start or start < previous_start):
            raise ValueError(f"Subtitle cue {index} has invalid or unordered timing.")
        text = cue["text"].strip()
        if not text:
            raise ValueError(f"Subtitle cue {index} has empty text.")
        normalized.append({"start": round(float(start), 3), "end": round(float(end), 3), "text": text})
        previous_start = float(start)

    cue_duration = max(item["end"] for item in normalized)
    if duration is not None:
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(duration) or duration <= 0:
            raise ValueError("Composition duration must be finite and positive.")
        if cue_duration > duration + 0.05:
            raise ValueError("A subtitle cue exceeds the source composition duration.")
    comp_duration = max(cue_duration, float(duration) if duration is not None else cue_duration)
    source_path = None
    if source_media is not None:
        source_media = source_media.resolve()
        if not source_media.is_file():
            raise ValueError("Source video for the After Effects composition does not exist.")
        source_path = str(source_media)
    data = json.dumps(normalized, ensure_ascii=False, separators=(",", ":"))
    output = json.dumps(str(output_project.resolve()), ensure_ascii=False)
    source_js = json.dumps(source_path, ensure_ascii=False)
    font_js = json.dumps(font, ensure_ascii=False)
    return f'''/*
 * Kaveh Video Studio - editable Persian subtitle composition for After Effects.
 * Review typography, RTL shaping, font availability, and timing after generation.
 * This script creates a NEW AE project; save any currently open project first.
 */
(function () {{
    var cues = {data};
    var outputPath = {output};
    var sourcePath = {source_js};
    var compWidth = {width};
    var compHeight = {height};
    var frameRate = {float(fps)};
    var compDuration = {comp_duration:.3f};
    var preferredFont = {font_js};
    var fontSize = {font_size};

    var projectFile = new File(outputPath);
    if (projectFile.exists) {{
        alert("The destination project already exists; refusing to overwrite it:\\n" + outputPath);
        return;
    }}
    if (!confirm("Create a new After Effects project with " + cues.length +
                 " editable Persian subtitle layers?\\n\\nSave any currently open project first.")) {{
        return;
    }}

    app.beginUndoGroup("Kaveh Video Studio - Persian Subtitles");
    try {{
        if (app.project) {{
            var projectCreated = app.newProject();
            if (projectCreated === false) {{
                throw new Error("After Effects cancelled creation of the new project.");
            }}
        }}
        var comp = app.project.items.addComp(
            "Kaveh - Persian Subtitles", compWidth, compHeight, 1,
            compDuration, frameRate
        );
        comp.workAreaStart = 0;
        comp.workAreaDuration = compDuration;

        if (sourcePath) {{
            var sourceFile = new File(sourcePath);
            if (!sourceFile.exists) {{
                throw new Error("Source video is missing: " + sourcePath);
            }}
            var footage = app.project.importFile(new ImportOptions(sourceFile));
            if (!footage) {{
                throw new Error("After Effects could not import the source video.");
            }}
            var footageLayer = comp.layers.add(footage);
            footageLayer.name = "SOURCE FOOTAGE - " + footage.name;
            footageLayer.startTime = 0;
            footageLayer.inPoint = 0;
            footageLayer.outPoint = compDuration;
            var fitScale = Math.max(compWidth / footage.width, compHeight / footage.height) * 100;
            footageLayer.property("Transform").property("Scale").setValue([fitScale, fitScale]);
            footageLayer.property("Transform").property("Position").setValue([compWidth / 2, compHeight / 2]);
        }}

        for (var i = 0; i < cues.length; i++) {{
            var cue = cues[i];
            var layer = comp.layers.addText(cue.text);
            layer.name = "Subtitle " + ("0000" + (i + 1)).slice(-4);
            layer.startTime = cue.start;
            layer.inPoint = cue.start;
            layer.outPoint = cue.end;

            var sourceText = layer.property("Source Text");
            var document = sourceText.value;
            document.text = cue.text;
            document.fontSize = fontSize;
            document.justification = ParagraphJustification.CENTER_JUSTIFY;
            try {{ document.direction = ParagraphDirection.DIRECTION_RIGHT_TO_LEFT; }} catch (rtlError) {{}}
            try {{ document.digitSet = DigitSet.FARSI_DIGITS; }} catch (digitError) {{}}
            try {{ document.composerEngine = ComposerEngine.UNIVERSAL_TYPE_ENGINE; }} catch (composerError) {{}}
            document.fillColor = [1, 1, 1];
            document.applyFill = true;
            document.applyStroke = true;
            document.strokeColor = [0, 0, 0];
            document.strokeWidth = 2.5;
            document.boxText = true;
            document.boxTextSize = [compWidth - 160, 180];
            document.autoLeading = false;
            document.leading = fontSize * 1.35;
            try {{ document.font = preferredFont; }} catch (fontError) {{\n                throw new Error("Required font \'" + preferredFont + "\' is unavailable. Install the bundled DanaFaNum font in Windows, then restart After Effects.");\n            }}
            sourceText.setValue(document);

            var transform = layer.property("Transform");
            transform.property("Position").setValue([80, compHeight - 245]);
            var opacity = transform.property("Opacity");
            var fade = Math.min(0.12, (cue.end - cue.start) / 3);
            opacity.setValueAtTime(cue.start, 0);
            opacity.setValueAtTime(cue.start + fade, 100);
            opacity.setValueAtTime(cue.end - fade, 100);
            opacity.setValueAtTime(cue.end, 0);
            layer.label = 9;
        }}

        app.project.save(projectFile);
        if (!projectFile.exists || projectFile.length <= 0) {{
            throw new Error("After Effects did not create a verifiable project file.");
        }}
        alert("After Effects subtitle project created.\\nEditable text layers: " + cues.length +
              "\\n\\n" + projectFile.fsName +
              "\\n\\nCheck Persian RTL shaping, font, line breaks, and subtitle placement.");
    }} catch (error) {{
        alert("After Effects project generation failed:\\n" + error.toString());
    }} finally {{
        app.endUndoGroup();
    }}
}}());
'''


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--srt", type=Path, required=True)
    parser.add_argument("--output-jsx", type=Path, required=True)
    parser.add_argument("--output-aep", type=Path, required=True)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--duration", type=float)
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--fps", type=float, default=50)
    parser.add_argument("--font", default="DanaFaNum Bold")
    parser.add_argument("--font-size", type=int, default=58)
    args = parser.parse_args()
    try:
        cues = parse_srt(args.srt.read_text(encoding="utf-8-sig"), args.duration)
        script = build_after_effects_script(
            cues, args.output_aep, args.width, args.height, args.fps, args.font,
            args.font_size, args.input, args.duration
        )
        args.output_jsx.parent.mkdir(parents=True, exist_ok=True)
        args.output_jsx.write_text(script, encoding="utf-8-sig")
    except (OSError, UnicodeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"After Effects JSX: {args.output_jsx.resolve()}")
    print(f"Editable subtitle layers: {len(cues)}; project target: {args.output_aep.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
