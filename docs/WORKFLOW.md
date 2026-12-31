# Workflow

## Stage 1 — Media inventory

- Put original footage in the sibling folder `خام`.
- Put one or more style references in `رفرنس`.
- Run `python scripts/analyze_media.py`.
- Review the JSON metadata and contact sheets in `Out/Analysis`.

## Stage 2 — Reference breakdown

For each reference, record:
- aspect ratio, resolution, frame rate, duration, and audio properties;
- shot boundaries and approximate cut times;
- on-screen text, typography, placement, and animation;
- framing, crop/scale changes, color treatment, and transitions;
- music, sound effects, and speech timing.

Do not infer exact edit timing from a single contact sheet. Use sampled frames and audio/timeline analysis.

## Stage 3 — Speech and edit planning

- Transcribe speech with Whisper when audio is clear enough.
- Check the transcript manually; ASR output is not authoritative.
- Create a timestamped edit decision list (EDL) describing source ranges, order, overlays, and audio.

## Stage 4 — First draft

Use FFmpeg for deterministic media operations and draft rendering. Keep all source files unchanged. Store generated files under `Out`.

## Stage 5 — Editable Adobe project

The target is an editable Premiere Pro or After Effects project, not only a flattened MP4. Adobe automation will be implemented after the edit data model and a small test are validated. Do not assume that every Premiere feature can be generated through a public scripting API.

## Acceptance checks

- Output duration and orientation are correct.
- Speech is not unintentionally cut off.
- Text is readable and within safe margins.
- Audio levels are consistent.
- The rendered result is compared with the reference.
- The editable project opens and its media links resolve.
