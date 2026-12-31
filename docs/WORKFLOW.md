# Workflow

## Stage 1 — Media inventory

- Keep original footage in the workspace folder `خام`.
- Keep style references in `رفرنس`.
- Run `python scripts/analyze_media.py`.
- Review metadata and contact sheets in `Out/Analysis`.

## Stage 2 — Reference breakdown

For each reference, inspect:
- aspect ratio, resolution, frame rate, duration, and audio properties;
- shot boundaries and approximate cut times;
- on-screen text, typography, placement, and animation;
- framing, crop/scale changes, color treatment, and transitions;
- music, sound effects, and speech timing.

A contact sheet is only a visual overview; use detailed frame and audio analysis before deciding exact timings.

## Stage 3 — Speech transcription

Run `python scripts/transcribe_media.py` from the repository root.
- The script uses the locally installed Whisper package and defaults to the Persian `small` model.
- First use may download the model weights.
- It writes timestamped JSON, SRT, and plain text under `Out/Analysis/transcript`.
- Use `--model base` for a faster preliminary test, or `--input "full\\path\\to\\video.mp4"` to select a specific source.
- Review Persian text manually; automatic speech recognition is not authoritative.

## Stage 4 — Edit planning and draft

Create a timestamped edit decision list (EDL) from the reviewed transcript and reference breakdown. Use FFmpeg for deterministic media operations and draft rendering. Never overwrite source footage.

## Stage 5 — Editable Adobe project

The target is an editable Premiere Pro or After Effects project, not only a flattened MP4. Adobe project generation is not implemented yet and must be validated separately.

## Acceptance checks

- Output duration and orientation are correct.
- Speech is not unintentionally cut off.
- Text is readable and within safe margins.
- Audio levels are consistent.
- The rendered result is compared with the reference.
- The editable project opens and its media links resolve.
