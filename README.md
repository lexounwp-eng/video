# AI Video Editing

A local-first video-editing automation project. Source videos stay on the local computer; GitHub stores code, documentation, and selected visual analysis images.

## Workspace

The repository root is `E:\\AI Video Editing`:

```text
AI Video Editing/
├── .git/
├── scripts/
├── docs/
├── خام/                 # Original source video (local only)
├── رفرنس/              # Reference video (local only)
└── Out/Analysis/        # JSON + contact-sheet images
```

Video and audio formats are ignored by Git. Analysis images can be committed so they can be reviewed remotely.

## Requirements

- Python 3.10+
- FFmpeg and ffprobe available on PATH
- Python package `openai-whisper` for transcription
- Adobe Premiere Pro / After Effects for manual refinement (automated project generation is not implemented yet)

## Run analysis

From CMD:

```cmd
cd /d "E:\\AI Video Editing"
python scripts\\analyze_media.py
```

## Run Persian transcription

```cmd
cd /d "E:\\AI Video Editing"
python scripts\\transcribe_media.py
```

The default Whisper model is `small`; the first run may download model weights. Outputs are saved under `Out\\Analysis\\transcript` as JSON, SRT, and TXT. Use `--model base` for a quicker preliminary run.

## Current status

Media metadata and contact-sheet generation are implemented. Local Whisper transcription is implemented. Automatic reference matching, edit-decision-list generation, draft rendering, and Adobe project generation are still future stages and must be tested before being described as automatic.

See [docs/WORKFLOW.md](docs/WORKFLOW.md) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
