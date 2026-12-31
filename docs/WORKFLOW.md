# Workflow

## Stage 1 — Media inventory

- Keep original footage in `خام` and style references in `رفرنس`.
- Run `python scripts/analyze_media.py`.
- Review metadata and contact sheets in `Out/Analysis`.

## Stage 2 — Reference breakdown

Inspect aspect ratio, resolution, frame rate, duration, cut rhythm, framing, text style, graphics, transitions, music, and speech timing. A contact sheet is only a visual overview; use detailed frame and audio analysis before deciding exact timings.

## Stage 3 — Local Persian transcription

Run the complete test with:

```cmd
python scripts/run_pipeline.py
```

The runner performs inventory, FFmpeg scene-boundary analysis for the source and first reference video, quantitative shot-rhythm comparison (cuts/minute, average/median shot duration, and shot-length buckets), source scene keyframe extraction, audio silence/level analysis, Whisper transcription, transcript-aligned speech/pause mapping, Persian subtitle preparation, reviewable edit-plan generation, Premiere-importable FCPXML review timeline export, and optional draft rendering. The default model is `small`; first use may download model weights. Use `--model base` for a faster preliminary test, `--skip-analysis` to reuse the current inventory, `--skip-scenes` to skip scene/keyframe/audio/edit-plan analysis, `--skip-render` to skip only the final render while retaining the analysis and transcription stages, or `--input "full\\path\\to\\video.mp4"` to select a source explicitly.

Source scene boundaries are written to `Out/Analysis/scenes`; reference scene boundaries are written to `Out/Analysis/reference`. A source/reference rhythm report is written to `Out/Analysis/edit_plan` and compares cut rate and shot-duration statistics. This is descriptive analysis only: motion or lighting changes can be mistaken for edits, so it must not be treated as an automatic cutting recipe. One representative midpoint thumbnail per scene, a `keyframes.json` manifest, and a browser-viewable `contact_sheet.html` are generated for both source and reference under `Out/Analysis/keyframes`. The reference folder uses a `_reference` suffix to keep its assets separate. Open both HTML contact sheets to compare framing, visual continuity, and shot selection. ffprobe explicitly checks for an audio stream before FFmpeg analysis; media without audio receives a valid `has_audio: false` report, while actual probe or decode errors stop the stage. FFmpeg audio analysis writes silence intervals and mean/peak volume estimates to `Out/Analysis/audio`; silence detection is only a signal for review, not an instruction to cut speech. After Whisper transcription, `build_speech_map.py` merges nearby transcript cues into speech intervals and marks leading, inter-cue, and trailing pause candidates. It overlays detected FFmpeg silence on those pauses and writes `<source>_speech_map.json` beside the audio report. This is transcript-timestamp alignment plus threshold-based silence detection, not a neural voice-activity detector; the report validates audio-presence metadata and handles audio-free media without claiming silence detection. Candidates must be reviewed and are never cut automatically. A conservative edit plan is then built under `Out/Analysis/edit_plan`, matching transcript cues, detected audio-silence overlaps, and the transcript-aligned speech/pause map to scene intervals. Speech-map pauses crossing scene boundaries are split proportionally. Pauses meeting the configurable minimum duration and FFmpeg-silence-overlap ratio receive `REVIEW_POSSIBLE_TRIM`; weaker matches remain `KEEP_OR_REVIEW`. These are suggestions only and never alter the source timeline. The plan summary reports pause count and duration separately from possible audio-silence trim candidates. Its `review_summary` also reports scene/review counts, full source-coverage status, and zero automatic cuts. It preserves the complete source timeline and marks every segment for human review; it does not make automatic removal decisions. Transcript outputs are written to `Out/Analysis/transcript` as timestamped JSON, SRT, and TXT. Whisper word-level timestamps are enabled by default and included in the JSON. A separate subtitle-preparation stage normalizes common Arabic/Persian character variants and whitespace, wraps captions to a configurable line width, and splits unusually long cues while distributing their original duration. It writes `_clean.srt` and a report without changing the original Whisper output. The cleaned SRT remains available as a readable fallback. The pipeline also creates an ASS subtitle file with one timed phrase event per word; the currently spoken word is red and the remaining words are white. Long transcript segments are split into groups of at most 34 characters by default, and overlapping or out-of-order word timings are rejected. The ASS file is used for draft rendering. Use `--no-word-timestamps` only when word-level timing is not needed. Review the Persian text manually; automatic speech recognition is not authoritative.

## Stage 4 — First-pass draft

Before rendering, the selected subtitle file is validated against source duration. SRT files are checked for syntax, cue ordering, overlaps, empty cues, and end times; ASS files are checked for valid event times, overlaps, empty events, and source-duration bounds. Invalid subtitle files stop the render. The renderer creates a full-length vertical H.264/AAC MP4 with word-highlight ASS captions when word timestamps are available, otherwise it uses the cleaned SRT fallback. It uses a center crop and keeps the original audio stream. Audio is normalized by default with FFmpeg `loudnorm` to -16 LUFS and -1.5 dBTP in single-pass mode; use `--audio-normalization loudnorm-two-pass` for measured two-pass normalization, or `--audio-normalization off` to retain source levels. The two-pass mode measures input loudness, true peak, loudness range, and threshold before applying a linear second-pass filter; if analysis fails or measurements are invalid, it safely falls back to single-pass and records the mode used. Adjust `--target-lufs` and `--true-peak` to change targets. Normalization is skipped for sources without audio. The render report records the selected audio settings. Subtitle typography is configurable through font family/size, primary and outline colors (ASS `&HAABBGGRR` notation), outline thickness, shadow, alignment, vertical margin, and bold toggle. Defaults are bold white captions with a dark outline near the bottom; the exact settings are saved in the render report. Example: `python scripts/render_draft.py --font "Vazirmatn" --font-size 58 --primary-color "&H0000FFFF" --alignment 2 --margin-v 115`. Output is written to `Out/Drafts`; source footage is never overwritten. The renderer requires an FFmpeg build with libass support. When scene analysis is enabled, the runner also exports `<source>_premiere.fcpxml` beside the edit plan; import this file into Premiere Pro while keeping the source video at its original path.

This is a technical pipeline test, not a finished reference-matched edit. Word-level active-word emphasis is implemented using Whisper timestamps and ASS events. Timed callout panels are available through an optional JSON configuration; animated graphic sequences, music/SFX, intelligent cut selection, and precise reference matching are not yet implemented.

## Stage 4A — Timed callout graphics

Copy `config/graphics.example.json` to `config/graphics.json`. For each callout, set source-relative `start` and `end` seconds, a short `title`, a short `body`, and a position of `top`, `middle`, or `bottom`. The optional `accent_color` uses ASS `&HAABBGGRR` notation. Run `python scripts/run_pipeline.py --graphics-config "config\\graphics.json"`. The generator creates a separate ASS layer containing a translucent panel, accent rail, and text; the renderer checks every event against source duration before compositing it above the subtitle layer. This is a configurable first-pass callout system, not automatic graphic recognition or a recreation of all reference animations. Review text rendering, placement, and caption collisions in the output.

## Stage 5 — Review timeline interchange

Generate a CMX 3600 EDL with `scripts/export_review_edl.py`, an OpenTimelineIO JSON timeline with `scripts/export_review_otio.py`, or a Premiere-importable FCPXML sequence with `scripts/export_premiere_fcpxml.py`. Both consume the reviewable edit-plan JSON, preserve the complete source sequence, and reject segments that are not explicitly marked for human review. The OTIO exporter records rational frame-rate metadata (including rates such as 30000/1001 and 60000/1001) and stores the source media as an external reference. It does not copy media into the repository. The OTIO file can be opened or converted with OpenTimelineIO-compatible tools. FCPXML export creates one linked media asset and frame-accurate review clips, and can be imported into Premiere Pro; the source file must remain at its referenced local path. These are editable review assemblies, not final creative edits. The pipeline also creates a separate `<source>_pause_trim_proposal.otio` using only pause candidates explicitly marked `REVIEW_POSSIBLE_TRIM`. It contains the proposed kept ranges and a manifest of proposed removals with frame-accurate source positions. The original full-preservation edit plan and FCPXML remain unchanged. Treat this as a separate review option: every proposed removal requires approval, and no source media is modified. If no candidates qualify, the proposal retains the full source.

## Stage 6 — Reference-matched edit and Adobe project

Next stages: compare reference shot timing, review and refine the edit decisions, add designed subtitle/graphic treatments, then generate and validate an editable Premiere Pro or After Effects project.

## Acceptance checks

- Output duration and orientation are correct.
- Speech is not unintentionally cut off.
- Persian subtitles are accurate and readable within safe margins.
- Audio levels are consistent.
- The rendered result is compared with the reference.
- The editable project opens and its media links resolve.


## Stage 4B — Persian subtitle rasterization check

On the target editing computer, run `python scripts/validate_rtl_render.py`. This local smoke test checks whether FFmpeg exposes the libass `subtitles` filter and whether the production word-highlight ASS generator produces visible Persian subtitle pixels. It uses a temporary image and does not modify source media. A passing result confirms rasterization only; it does **not** prove correct right-to-left ordering, joining, or shaping. Inspect the actual rendered draft at normal playback size and verify Persian word order and letter connections before accepting the captions.
