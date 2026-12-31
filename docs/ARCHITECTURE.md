# Architecture

## Design principles

- Local-first: source media stays on the user's computer.
- Non-destructive: never overwrite source footage.
- Reproducible: analysis, transcripts, and render reports are saved as files.
- Reference-driven: editorial decisions must be based on measured reference properties, not assumptions.
- Editable delivery: preserve a path to an Adobe project alongside the rendered video.

## Components

| Component | Responsibility |
|---|---|
| Python | Orchestration, metadata, transcription, and render pipeline |
| FFmpeg / ffprobe | Media inspection, frame sampling, audio/video processing |
| Whisper | Local speech-to-text and timestamped segments |
| Premiere Pro / After Effects | Final editorial refinement; project automation is not implemented |
| GitHub | Version control for scripts, documentation, and selected analysis images |

## Data flow

```text
Source video ─┐
              ├─> Metadata + contact sheets + scene boundaries + scene keyframes + audio analysis ─> Reviewable edit plan
Reference ────┘                                      |
                                                    v
Local Whisper transcript ─────────────────> Review transcript
                                                    |
                                                    v
                                      Current vertical subtitle draft
                                                    |
                                                    v
                              Review EDL + future graphics + Adobe project
```

## Current implementation

- Media metadata and contact-sheet generation: implemented.
- FFmpeg scene-boundary detection with configurable threshold and minimum gap for source and first reference video: implemented; results are candidate boundaries, not edit decisions.\n- Source/reference shot-rhythm comparison (cuts per minute, average/median shot length, and duration buckets): implemented as descriptive review data only. 
- One representative midpoint thumbnail per detected scene for both source and reference, each with a local JSON manifest and HTML contact sheet: implemented. 
- FFmpeg silence interval and audio volume analysis with local JSON report: implemented; intervals are review cues, not automatic edit decisions.
- Conservative scene/transcript/audio-silence edit-plan JSON with full source preservation and mandatory human review: implemented.\n- CMX 3600 review EDL export with full-timeline and review-flag validation: implemented for integer non-drop rates, 23.976 non-drop, and 29.97/59.94 drop-frame rates; fractional rates are not supported yet.
- Local Whisper transcription to JSON, SRT, and TXT: implemented.
- One-command runner for inventory, source/reference scene analysis, keyframes, audio analysis, transcription, edit planning, and draft rendering: implemented.
- Full-length vertical H.264/AAC subtitle draft: implemented; requires FFmpeg/libass.\n- Persian subtitle normalization, line wrapping, and timing-preserving cue splitting: implemented.
- Automatic reference matching, intelligent cut selection, animated graphics, music design, and Adobe project generation: not implemented yet.

## Local data and privacy

The `خام` and `رفرنس` folders contain local source media. Video/audio extensions are ignored by Git. Transcripts and render outputs are local by default; only commit files that are intentionally shared for review.
