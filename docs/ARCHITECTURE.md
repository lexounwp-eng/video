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
| Whisper | Local speech-to-text, timestamped segments, and word-level timings |
| OpenTimelineIO interchange | Portable review timeline JSON with rational frame rates |
| Kaveh Video Studio timeline project | Versioned frame-accurate multitrack review model for video, linked audio, Persian subtitles, markers, graphics, and music |
| FCP7 XML export + Premiere JSX helper | Premiere-importable review sequence and Premiere-native PRPROJ creation through Premiere's own API |
| Premiere Pro | Final editorial refinement; a JSX helper asks the running application to convert legacy FCP7 XML into a native PRPROJ |
| After Effects | Final motion-graphics work; native project automation is not implemented |
| GitHub | Version control for scripts, documentation, and selected analysis images |

## Data flow

```text
Source video ─┐
              ├─> Metadata + contact sheets + scene boundaries + keyframes + audio analysis
Reference ────┘                                      |
                                                    v
Local Whisper transcript ─────────────────> Reviewable edit plan
                                                    |
                               ┌────────────────────┴───────────────────┐
                               v                                        v
                     Vertical subtitle draft                    EDL / OTIO review timeline
                                                                        |
                                                                        v
                                                          Future editable Adobe project
```

## Current implementation

- Timed callout graphics: optional JSON configuration is converted into a separate ASS overlay and composited after subtitles; fade plus independently timed directional slide-in/slide-out and scale-in/scale-out motion are supported on all graphic layers, custom panel dimensions, opacity/color/accent/typography styling, adaptive body wrapping, canvas coordinates, and rectangle-based collision checks, and all graphic events are checked against source duration.
- Media metadata and contact-sheet generation: implemented.
- FFmpeg scene-boundary detection for source and first reference video: implemented; results are candidate boundaries, not edit decisions.
- Source/reference shot-rhythm comparison: implemented as descriptive review data only.
- Source/reference keyframe visual-style comparison: implemented using RGB histograms, brightness, saturation, warmth, and edge-density descriptors; nearest-shot suggestions include per-dimension differences. A monotonic dynamic-time-warping alignment preserves shot order across the two sequences and is shown in the HTML review page with local source/reference thumbnails. All results are review-only and do not claim semantic understanding.
- One representative midpoint thumbnail per detected scene for source and reference, with JSON manifests and HTML contact sheets: implemented.
- ffprobe audio-stream detection plus FFmpeg silence interval and audio volume analysis: implemented; audio-free media is reported explicitly and real probe/decode failures are not mistaken for missing audio. Intervals are review cues, not automatic edit decisions.
- Transcript-aligned speech interval and pause-candidate map: implemented; merges nearby Whisper cues and annotates pauses with overlapping FFmpeg silence. The report validates audio-presence metadata and handles audio-free media explicitly; this is not neural VAD and never triggers automatic cuts.
- Conservative scene/transcript/audio-silence edit-plan JSON with full source preservation and mandatory human review: implemented; longer detected silences outside transcript timing and transcript-aligned pauses with sufficient FFmpeg silence overlap receive `REVIEW_POSSIBLE_TRIM` suggestions. Configurable duration/overlap thresholds prevent weak candidates from being promoted. Suggestions remain annotations only: the full source timeline is preserved and no automatic cuts are applied.
- CMX 3600 review EDL export with full-timeline and review-flag validation: implemented; supports integer rates, 23.976 non-drop, and 29.97/59.94 drop-frame timecode.
- OpenTimelineIO JSON review timeline export: implemented; stores rational frame-rate numerator/denominator, source media URI, clip source ranges, transcript text, and mandatory human-review metadata. A separate pause-trim proposal OTIO export uses only explicitly flagged silence-backed candidates, preserves the original media, records proposed removed ranges, and requires approval; it never changes the original edit plan or applies cuts to source files.
- Internal Kaveh Video Studio timeline project: implemented; versioned JSON with rational frame rate, frame-indexed video/audio/subtitle/marker tracks, linked source audio, and reserved graphics/music tracks. The desktop app displays the project as a multitrack review table. All source intervals are preserved and no proposed trim is applied automatically.
- Premiere-compatible FCP7 XML review sequence: implemented; exports frame-accurate video/audio clips in XMEML v5 with local media links and full-source/mandatory-review validation. Modern FCPXML 1.10 is exported separately for applications that support it; Premiere does not directly import modern FCPXML.
- Premiere-native PRPROJ creation helper: experimental Premiere-side JSX wrapper around `app.openFCPXML(path, projPath)`. It validates the selected XMEML v5 file and destination safety, but Adobe's API reference does not explicitly confirm XMEML v5 dialect support. Static tests do not establish import compatibility; a real import must be verified in the installed Premiere version. Manual Premiere File → Import remains the fallback.
- Local Whisper transcription to JSON, SRT, and TXT with word-level timestamps enabled by default: implemented.
- Word-highlight ASS subtitle generation and draft rendering: implemented; active word is highlighted separately while the phrase remains visible. Persian ASS events use libass whole-text layout (`Encoding: -1`) and `Language: fa` so bidirectional layout is applied across word-color override tags; actual glyph appearance still requires local visual review with the selected font.
- One-command runner for inventory, source/reference scene analysis, keyframes, audio analysis, transcription, transcript-aligned pause mapping, edit planning, automatic FCP7 XML/FCPXML interchange export, and draft rendering: implemented.
- Full-length vertical H.264/AAC subtitle draft: implemented; requires FFmpeg/libass and applies configurable single-pass loudness normalization by default (off switch available). Optional digital pan/zoom camera movement uses FFmpeg `zoompan` with subtle, documentary, and dynamic profiles; it is a controlled reframe, not optical-flow stabilization.
- Optional soundtrack mix: Openverse search/download supports CC0 and CC BY audio with a manual license-confirmation gate and creator/source attribution metadata. The pipeline discovers selected music, applies voice-driven sidechain ducking, mixes timed sound effects, and preserves source audio. Media assets remain local and are not committed.
- Persian subtitle normalization, line wrapping, and timing-preserving cue splitting: implemented.
- Automatic semantic reference matching, intelligent cut selection, and complex reference-matched animated graphics: not implemented yet. Music discovery/mixing is implemented with license checks. After Effects subtitle-composition generation is available through a generated JSX script: it imports the source footage/audio and creates separately editable RTL text layers, but requires the installed After Effects application and user confirmation. Native Premiere PRPROJ creation remains an experimental Premiere-side JSX helper, not a headless pipeline stage.

## Local data and privacy

The `خام` and `رفرنس` folders contain local source media. Video/audio extensions are ignored by Git. Transcripts and render outputs are local by default; only commit files that are intentionally shared for review. OTIO exports reference source media by local file URI and do not embed or upload the source video.


## Desktop production controls
The desktop controller exposes horizontal 16:9, vertical 9:16, and square 1:1 output presets. Editorial profiles apply restrained profile-specific subtitle sizing/outline settings to the draft and After Effects subtitle composition. During FFmpeg rendering, the controller reads the encoder's `out_time_us` progress stream; earlier analysis phases are reported as stage progress rather than fabricated frame percentages.


- Portable Node.js 22.24.0 installation: implemented through a checksum-verified Windows x64 archive extracted under `tools/node/22.24.0`; npm cache and Remotion dependencies are project-local. The desktop tool center can install Node, install Remotion dependencies, and launch Remotion without modifying a system-wide Node installation.
