# AI Video Editing

A local-first video editing automation project that studies a reference video and helps build an editable edit from source footage.

## Local workspace

Keep media outside this repository in the parent folder:

```text
AI Video Editing/
├── خام/          # Source footage
├── رفرنس/        # Reference videos
├── Out/           # Analysis and rendered outputs
└── video/         # This Git repository
```

Media files are intentionally excluded from Git.

## Project status

The repository currently provides the initial project structure and a media-inspection tool. It does not yet claim to automatically reproduce a reference edit. The workflow will be developed and validated in stages.

## Requirements

- Python 3.10+
- FFmpeg (both `ffmpeg` and `ffprobe`) available on PATH
- Optional: OpenAI Whisper CLI for speech transcription
- Adobe Premiere Pro / After Effects for editable project generation (integration is planned, not yet implemented)

## First analysis

From PowerShell:

```powershell
cd "E:\AI Video Editing\video"
python scripts\analyze_media.py
```

The script reads videos from the sibling `خام` and `رفرنس` folders and writes metadata and contact sheets to `Out\Analysis`.

## Planned workflow

1. Inspect source and reference media.
2. Extract video metadata, representative frames, and audio.
3. Transcribe speech and align text to the timeline.
4. Derive an edit decision list from the reference.
5. Build and render a first draft with FFmpeg.
6. Generate an editable Adobe project where supported.
7. Review and refine against the reference.

See [docs/WORKFLOW.md](docs/WORKFLOW.md) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
