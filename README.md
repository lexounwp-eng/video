# AI Video Editing

A local-first video-editing automation project. Source videos stay on the local computer; GitHub stores code, documentation, and selected visual analysis images.

## Workspace

The repository root is `E:\\AI Video Editing`:

```text
AI Video Editing/
├── scripts/              # Analysis, transcription, rendering, pipeline runner
├── docs/
├── خام/                  # Original source video (local only)
├── رفرنس/               # Reference video (local only)
└── Out/
    ├── Analysis/         # Metadata, contact sheets, transcript
    └── Drafts/           # Rendered test output (local only)
```

Video and audio formats are ignored by Git. Analysis images and text reports can be committed for review.

## Requirements

- Python 3.10+
- FFmpeg and ffprobe available on PATH
- Python package `openai-whisper`
- FFmpeg build with libass support for burned-in subtitles

## One-command test

From CMD:

```cmd
cd /d "E:\\AI Video Editing"
python scripts\\run_pipeline.py
```

This runs media inventory, FFmpeg scene-boundary analysis for the source and first reference video, quantitative shot-rhythm comparison, one midpoint keyframe per source scene, audio level and silence analysis, Persian transcription with Whisper `small`, a conservative reviewable edit plan, Persian subtitle cleanup/wrapping, and a full-length vertical draft with burned-in subtitles. First use may download Whisper model weights. The source video is never overwritten and video/audio files remain local.

Useful alternatives:

```cmd
python scripts\\run_pipeline.py --model base
python scripts\\run_pipeline.py --skip-analysis
python scripts\\run_pipeline.py --skip-render
python scripts\\run_pipeline.py --input "E:\\path\\to\\source.mp4"
```

## Individual stages

```cmd
python scripts\\analyze_media.py
python scripts\\transcribe_media.py --model small
python scripts\\render_draft.py
```

Scene boundaries are saved as JSON under `Out\\Analysis\\scenes`; the first reference video is analyzed separately under `Out\\Analysis\\reference`. A shot-rhythm comparison report records cut rate, average/median shot duration, and shot-length buckets for source and reference under `Out\\Analysis\\edit_plan`. Midpoint keyframes, a `keyframes.json` manifest, and a browser-viewable `contact_sheet.html` are generated for both source and reference under `Out\\Analysis\\keyframes`. The reference assets are stored separately with a `_reference` suffix. Open both HTML files to compare scene framing and visual continuity. These images and the shot-rhythm metrics are descriptive review aids, not automatic cut instructions. Audio silence intervals and volume estimates are saved under `Out\\Analysis\\audio`. A reviewable edit plan combining scene intervals, transcript cues, and detected silence overlaps is saved under `Out\\Analysis\\edit_plan`; it preserves all source footage and marks every segment for human review. Transcription files are saved under `Out\\Analysis\\transcript` as JSON, SRT, and TXT. A normalized, wrapped `_clean.srt` plus a preparation report is generated separately; the original Whisper transcript remains unchanged and the cleaned SRT is used for draft rendering. Draft MP4 and its verification report are saved under `Out\\Drafts`.

## Current limits

Before rendering, the pipeline validates SRT syntax, cue ordering, overlaps, empty cues, and subtitle end times against source duration. Invalid subtitles stop the render. The renderer then verifies the output with ffprobe: expected dimensions, duration within one second of the source, audio preservation when the source has audio, and non-empty output. A JSON report is written beside the draft. The first draft applies a vertical crop and readable subtitles. It does not yet reproduce the reference's animated graphics, dynamic word highlighting, music design, or exact cut pattern. A conservative CMX 3600 review EDL can be exported from the edit plan for integer-frame-rate sources with `python scripts\\export_review_edl.py --plan Out\\Analysis\\edit_plan\\<source>_edit_plan.json --input خام\\<source>.mp4 --output Out\\Analysis\\edit_plan\\<source>_review.edl`. The EDL preserves all source intervals and labels every event for human review; 29.97 and 59.94 fps use SMPTE drop-frame timecode; other fractional rates are not supported yet. Editable Premiere/After Effects project generation remains a future stage. Review the Persian transcript before judging the render.
