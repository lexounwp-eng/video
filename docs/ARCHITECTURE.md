# Architecture

## Design principles

- Local-first: source media stays on the user's computer.
- Non-destructive: never overwrite source footage.
- Reproducible: analysis and edit decisions are saved as JSON.
- Reference-driven: decisions are based on measured reference properties, not assumptions.
- Editable delivery: preserve a path to an Adobe project alongside the rendered video.

## Components

| Component | Responsibility |
|---|---|
| Python | Orchestration, metadata, transcription, edit-plan generation |
| FFmpeg / ffprobe | Media inspection, frame sampling, audio/video processing |
| Whisper | Local speech-to-text and timestamped segments |
| Premiere Pro / After Effects | Final editorial refinement; project automation is not implemented |
| GitHub | Version control for scripts, documentation, and selected analysis images |

## Workspace

The repository root is `E:\\AI Video Editing`. The `خام` and `رفرنس` folders contain local source videos and are never uploaded. Video/audio extensions are ignored by Git. `Out/Analysis` contains JSON and contact-sheet images; those images may be committed for remote review. Transcription outputs remain local unless explicitly selected for sharing.

## Data flow

```text
Source video ─┐
              ├─> Metadata + contact sheets ─> Reference breakdown
Reference ────┘                                      │
                                                    v
Local Whisper transcript ─────────────────────> Edit decision list
                                                    │
                                         ┌──────────┴──────────┐
                                         v                     v
                                    FFmpeg draft         Adobe project
                                         └──────────┬──────────┘
                                                    v
                                             Review / revision
```

## Current implementation

- Media metadata and contact-sheet generation: implemented.
- Local Whisper transcription to JSON, SRT, and TXT: implemented.
- Automatic reference matching, EDL generation, rendering templates, and Adobe project generation: not implemented yet.
