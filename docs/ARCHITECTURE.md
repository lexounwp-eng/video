# Architecture

## Design principles

- Local-first: media stays on the user's computer.
- Non-destructive: never overwrite source footage.
- Reproducible: analysis and edit decisions are saved as JSON.
- Reference-driven: decisions are based on measured reference properties, not assumptions.
- Editable delivery: preserve a path to an Adobe project alongside the rendered video.

## Components

| Component | Responsibility |
|---|---|
| Python | Orchestration, metadata, edit-plan generation |
| FFmpeg / ffprobe | Media inspection, frame sampling, audio/video processing |
| Whisper (optional) | Speech-to-text and timestamped segments |
| Premiere Pro / After Effects | Final editorial refinement and editable project |
| GitHub | Version control for scripts and documentation only |

## Workspace

The Git repository lives in `AI Video Editing/video`. The sibling folders `خام`, `رفرنس`, and `Out` are local runtime data and are excluded from version control.

## Planned data flow

```text
Source footage ─┐
                ├─> Media analysis ─> Reference breakdown
Reference video ┘                         │
                                         v
Speech transcript ─────────────────> Edit decision list
                                         │
                              ┌──────────┴──────────┐
                              v                     v
                         FFmpeg draft         Adobe project
                              └──────────┬──────────┘
                                         v
                                  Review / revision
```

## Current implementation

Only media inventory and contact-sheet generation are implemented initially. Automatic reference matching, EDL generation, rendering templates, and Adobe project generation remain planned work and must be validated independently.
