# AI Video Editing

A local-first video-editing automation project. Source videos stay on the local computer; GitHub stores code, documentation, and selected visual analysis images.

## Workspace

The repository root is `E:\\AI Video Editing`:

```text
AI Video Editing/
├── scripts/              # Analysis, transcription, rendering, pipeline runner
├── docs/
├── خام/                   # Original source video (local only)
├── رفرنس/                 # Reference video (local only)
├── raw/                   # Optional English alias
├── reference/             # Optional English alias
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

## Install the local video toolchain

Run in Windows PowerShell 5.1 from the repository root. This installs project-local Node.js, yt-dlp, Remotion, HyperFrames, their browser runtimes, and Codex skills without replacing system Python or Node:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install_video_toolchain.ps1
```

All runtime downloads, browser binaries, npm packages, and caches are kept under the project.

## Environment preflight

Before running the pipeline, check required local dependencies in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\\scripts\\check_environment.ps1
```

The check verifies Python 3.10+, `openai-whisper`, FFmpeg/ffprobe/Git, and FFmpeg's libass subtitle filter. Premiere Pro and After Effects are reported as optional because the analysis/render pipeline can run without Adobe applications.

## One-command pipeline

Run in Windows PowerShell 5.1 from the project root:

```powershell
Set-Location "E:\\AI Video Editing"
& ".\\tools\\python310\\python.exe" ".\\scripts\\run_pipeline.py"
```

The default draft profile is full-HD landscape (1920×1080); use `--width 1080 --height 1920` for vertical social video. The pipeline analyzes source footage and, when exactly one reference is present, compares its scene rhythm and visual style. If multiple source or reference videos are present, it asks for an explicit `--input` or `--reference` path rather than silently choosing the wrong file.

The pipeline performs media inventory, scene-boundary analysis, reference rhythm/style comparison, keyframe extraction, audio level and silence analysis, Persian transcription with Whisper `small`, speech/pause mapping, a reviewable edit plan, Premiere-compatible interchange exports, subtitle cleanup and word-level highlighting, audio mixing, and a full-length draft render. First use may download Whisper model weights. The source video is never overwritten and video/audio files remain local.

Useful alternatives:

```powershell
& ".\\tools\\python310\\python.exe" ".\\scripts\\run_pipeline.py" --model base
& ".\\tools\\python310\\python.exe" ".\\scripts\\run_pipeline.py" --skip-analysis
& ".\\tools\\python310\\python.exe" ".\\scripts\\run_pipeline.py" --skip-render
& ".\\tools\\python310\\python.exe" ".\\scripts\\run_pipeline.py" --input "E:\\path\\to\\source.mp4"
& ".\\tools\\python310\\python.exe" ".\\scripts\\run_pipeline.py" --reference "E:\\path\\to\\reference.mp4"
& ".\\tools\\python310\\python.exe" ".\\scripts\\run_pipeline.py" --width 1080 --height 1920
```

## Individual stages

```powershell
& ".\\tools\\python310\\python.exe" ".\\scripts\\analyze_media.py"
& ".\\tools\\python310\\python.exe" ".\\scripts\\transcribe_media.py" --model small
& ".\\tools\\python310\\python.exe" ".\\scripts\\render_draft.py" --width 1920 --height 1080 --font "Vazirmatn" --font-size 58 --primary-color "&H0000FFFF" --outline-color "&H00101010" --outline 3 --shadow 1 --alignment 2 --margin-v 115
```

Scene boundaries are saved as JSON under `Out\\Analysis\\scenes`; the first supported reference video is analyzed by default (or choose one explicitly with `--reference "E:\\path\\to\\reference.mp4"`) separately under `Out\\Analysis\\reference`. A shot-rhythm comparison report records cut rate, average/median shot duration, and shot-length buckets for source and reference under `Out\\Analysis\\edit_plan`. Midpoint keyframes, a `keyframes.json` manifest, and a browser-viewable `contact_sheet.html` are generated for both source and reference under `Out\\Analysis\\keyframes`. Manifests are validated for ordered scene IDs/timestamps, complete and contiguous scene intervals, midpoint consistency, and declared-duration coverage before visual comparison. The reference assets are stored separately with a `_reference` suffix. Open both HTML files to compare scene framing and visual continuity. These images and the shot-rhythm metrics are descriptive review aids, not automatic cut instructions. Audio stream presence is checked explicitly with ffprobe before silence analysis; sources without an audio stream receive a valid `has_audio: false` report, while real FFmpeg decoding failures remain errors. Audio silence intervals and volume estimates are saved under `Out\\Analysis\\audio`. After transcription, `build_speech_map.py` validates the transcript/audio report schemas, records whether an audio stream exists, aligns Whisper timestamp ranges with detected silence when available, and saves `<source>_speech_map.json` in the same folder. Audio-free reports must explicitly contain `has_audio: false` and no silence intervals. It highlights leading, between-cue, and trailing pause candidates and how much FFmpeg-detected silence overlaps each pause; it is a review aid, not a neural voice-activity detector or automatic cut instruction. A reviewable edit plan combining scene intervals, transcript cues, detected silence overlaps, and transcript-aligned speech pauses is saved under `Out\\Analysis\\edit_plan`; pauses crossing scene boundaries are split proportionally and retained as review-only annotations. The plan preserves all source footage and marks every segment for human review. Silence intervals of at least 0.6 seconds that do not overlap Whisper transcript timings are separately flagged as possible trim candidates. The edit-plan `review_summary` reports candidate count, total candidate duration, scene count, mandatory review count, preserved source coverage, and confirms that zero automatic cuts were applied; these are advisory only and never alter the timeline. Transcription files are saved under `Out\\Analysis\\transcript` as JSON, SRT, and TXT; the JSON includes Whisper word-level timestamps for active-word highlighting. A normalized, wrapped `_clean.srt` plus a preparation report is generated separately; the original Whisper transcript remains unchanged. Word-level timestamps are converted into `_word_highlight.ass`, with the active word highlighted in red while the rest of the phrase remains white. Long Whisper segments are split into short word groups (34 characters by default) to keep captions readable; this ASS file is used for draft rendering. Premiere-compatible Final Cut Pro 7 XML (XMEML v5) is saved under `Out\\Analysis\\edit_plan` as `<source>_premiere.xml`; modern FCPXML 1.10 interchange is saved separately as `<source>_fcpxml.fcpxml`. Premiere's documented import path uses the legacy FCP XML format; modern `.fcpxml` is not directly importable by Premiere. The linked source media remains local. Draft MP4 and its verification report are saved under `Out\\Drafts`. At the end of each successful pipeline run, `build_delivery_manifest.py` writes a JSON inventory and an HTML report under `Out\\Delivery`. The report distinguishes available, missing, empty, invalid JSON, stale, optional, and skipped artifacts; required outputs must have been created or updated during the current run, so leftovers from an earlier run cannot falsely make a delivery appear complete. It never copies source/reference media and flags the remaining manual review requirements.

## Timed callout graphics

Create a copy of `config/graphics.example.json`, edit each callout's start/end time, Persian title/body, position (`top`, `middle`, or `bottom`), and ASS accent color, then run:

```powershell
& ".\tools\python310\python.exe" ".\scripts\\run_pipeline.py" --graphics-config "config\\graphics.json"
```

The pipeline validates the complete graphics JSON and every callout's timing, text, position, canvas coordinates, panel dimensions, panel/typography styling, color, and actual on-screen overlap against the probed source duration before starting media analysis, so invalid configurations fail early without spending time on transcription or rendering. The graphics generator creates a separate ASS overlay with a translucent panel, accent rail, title, and body. Each callout may set `fade_in_ms` and `fade_out_ms` (0–2000 ms; both default to 0); the fade durations must fit inside the callout interval. Optional `entry_animation` supports `slide_left`, `slide_right`, `slide_up`, and `slide_down` (default `none`), with `animation_distance` from 1–300 pixels (default 60) and `animation_duration_ms` from 100–1500 ms (default 350). Optional `exit_animation` supports the same four directions independently; set `exit_animation_distance` (1–300 pixels, default 60) and `exit_animation_duration_ms` (100–1500 ms, default 350). Entry and exit durations combined must fit within the callout interval. Optional `entry_scale_percent` and `exit_scale_percent` independently animate size from/to 50–150% (100% disables scaling); `entry_scale_duration_ms` and `exit_scale_duration_ms` accept 100–1500 ms. Scale and slide effects run together, using the longer phase duration, and both phases must fit the callout interval. The renderer layers it over the subtitle track. Graphics are optional; the normal pipeline remains unchanged when no config is supplied. Keep text concise and inspect the rendered result, especially Persian shaping and overlap with captions.

## Review timeline exports

Export a CMX 3600 EDL:

```powershell
& ".\tools\python310\python.exe" ".\scripts\\export_review_edl.py" --plan "Out\\Analysis\\edit_plan\\<source>_edit_plan.json" --input "خام\\<source>.mp4" --output "Out\\Analysis\\edit_plan\\<source>_review.edl"
```

Export an OpenTimelineIO JSON timeline (no Python package dependency required by the exporter):

```powershell
& ".\tools\python310\python.exe" ".\scripts\\export_review_otio.py" --plan "Out\\Analysis\\edit_plan\\<source>_edit_plan.json" --input "خام\\<source>.mp4" --output "Out\\Analysis\\edit_plan\\<source>_review.otio"
```

The pipeline now generates full-source OTIO and CMX 3600 EDL automatically alongside both Premiere-compatible FCP7 XML and modern FCPXML interchange. Both review exports preserve the full source and require human review for every clip. The separate pause-trim OTIO is also generated automatically and is explicitly a proposal only; it never changes the original edit plan or source file. The EDL requires a finite source duration and validates zero-based, gap-free, overlap-free, complete source coverage at frame precision before writing; segments outside the source duration are rejected. The EDL uses SMPTE drop-frame timecode for 29.97/59.94 and non-drop for 23.976; unsupported fractional rates are rejected by CMX export. The OTIO exporter stores the exact rational frame-rate numerator/denominator and supports fractional rates without converting them to integer frame rates. Import the resulting `.otio` file into an OpenTimelineIO-compatible editor or convert it with the OpenTimelineIO tools. The OTIO export is an interchange/review timeline, not a finished edit.

Export a Premiere-compatible Final Cut Pro 7 XML (XMEML v5) timeline:

```powershell
& ".\tools\python310\python.exe" ".\scripts\\export_premiere_xml.py" --plan "Out\\Analysis\\edit_plan\\<source>_edit_plan.json" --input "خام\\<source>.mp4" --output "Out\\Analysis\\edit_plan\\<source>_premiere.xml"
```

The Premiere XML exporter writes legacy Final Cut Pro 7 XML (XMEML v5), which is the XML interchange format Adobe documents for Premiere import. It probes the first usable video stream, validates audio metadata, writes separate frame-accurate video/audio review clips, preserves the complete source timeline, and references the original media through a local file URL. The internal timeline exporter also writes each A2 music or sound-effect clip as an independent, overlapping-safe audio lane with its own local media reference; A2-only projects are supported even when the original video has no audio. The JSX import helper checks that Premiere exposes the expected imported audio clip count. Clip gain and fade-in/fade-out are also encoded as the standard XMEML Audio Levels effect with frame-based keyframes, while mute is represented by the clip enabled flag. Music ducking remains a preview-mix feature and should be configured in Premiere after import. Modern FCPXML 1.10 is retained as a separate interchange artifact for compatible applications; Adobe's current help states that Premiere cannot directly import modern FCPXML. The pipeline also writes `<source>_premiere_markers.tsv` and a JSON report, then validates their schema, row-for-row consistency, marker ordering, safety limits, and source-duration bounds before continuing. The marker sidecar contains scene-start navigation markers plus duration markers for silence/speech-pause candidates flagged `REVIEW_POSSIBLE_TRIM`. The Premiere JSX helper can optionally import these into the first sequence; cancel the marker-file prompt to skip them. Every trim marker is labelled as unapproved and requires human review. Markers do not alter clip timing or apply edits. The pipeline also writes `<source>_pause_trim_proposal.otio`, a separate OTIO proposal that excludes only ranges explicitly flagged `REVIEW_POSSIBLE_TRIM`. Its metadata lists each proposed removal in source frames and requires human approval. The original plan and full-source XML exports are not changed; when no pause qualifies, the proposal keeps the full source.

## Premiere FCP7 XML preflight

After exporting the Premiere review timeline, the pipeline automatically runs `validate_premiere_xml.py`. It verifies XMEML v5 structure, sequence and clip frame ranges, complete source/timeline coverage, and that the referenced local source file exists. Run it manually with:

```powershell
& ".\tools\python310\python.exe" ".\scripts\\validate_premiere_xml.py" --xml "Out\\Analysis\\edit_plan\\<source>_premiere.xml" --input "خام\\<source>.mp4"
```

This is a structural preflight, not a substitute for importing the file in the installed Premiere Pro version. To create a native `.prproj`, run `adobe/import_fcp7_xml_to_prproj.jsx` inside Premiere through a supported ExtendScript host, then select `<source>_premiere.xml` and a new project destination. The helper verifies the input is XMEML v5 and refuses to overwrite an existing project. Its use of `app.openFCPXML(path, projPath)` with XMEML v5 is experimental: Adobe's API reference does not explicitly confirm support for this dialect. A successful static test does not prove Premiere compatibility; verify the import in the installed Premiere version. If the helper rejects the file, use Premiere's **File → Import** workflow and then **File → Save As**. See `adobe/README.md`. Native After Effects project generation remains unimplemented.

## Current limits

Before rendering, the pipeline validates the selected subtitle format against source duration: SRT syntax and cue timing, or ASS event timing, overlaps, and empty events. Invalid subtitles stop the render. The renderer normalizes audio by default with FFmpeg `loudnorm` to -16 LUFS and -1.5 dBTP (single-pass); use `--audio-normalization loudnorm-two-pass` for measured two-pass normalization, or `--audio-normalization off` to preserve original levels. Two-pass analysis uses measured input loudness/peak/range values and falls back to single-pass if FFmpeg cannot provide valid measurements. Set `--target-lufs` and `--true-peak` to adjust targets. Normalization is skipped automatically when the source has no audio. The renderer then verifies the output with ffprobe: expected dimensions, duration within one second of the source, audio preservation when the source has audio, and non-empty output. A JSON report is written beside the draft. The first draft defaults to a full-HD landscape (1920×1080) center crop, configurable subtitles, subtle digital pan/zoom camera movement, and optional automatic background music/sound-effect mixing. Before rendering, the pipeline automatically smoke-tests Persian right-to-left word placement and uses the local DanaFaNum Bold font when present. Search CC0/CC BY music and sound effects with `scripts/fetch_openverse_audio.py`; selected music is automatically mixed beneath source audio, with voice-driven ducking. Sound effects can be downloaded and placed on the timeline by specifying their start time. Use `--camera-motion off` to disable it, or select `subtle`, `documentary`, or `dynamic` for stronger movement. This is a restrained digital reframe, not optical-flow camera stabilization or a replacement for real camera movement. Use `--fit-mode pad` with the pipeline to preserve the complete source frame inside the output canvas (letterboxing/pillarboxing); `--fit-mode crop` retains the fill-and-crop behavior. For example, a 1920×1080 landscape draft can be rendered directly with `& ".\\tools\\python310\\python.exe" ".\\scripts\\render_draft.py" --width 1920 --height 1080 --fit-mode pad` after transcription. Subtitle appearance can be set with `--font`, `--font-size`, `--primary-color`, `--outline-color`, `--outline`, `--shadow`, `--alignment` (ASS values 1–9), `--margin-v`, and `--no-bold`. Colors use ASS `&HAABBGGRR` notation; defaults are bold white text with a dark outline near the bottom. Subtitle and audio-processing settings are recorded in the render JSON report. It does not yet reproduce the reference's animated graphics, music design, or exact cut pattern. Native Premiere PRPROJ creation is available through the user-run JSX helper documented in `adobe/README.md`; native After Effects project generation remains a future stage. Review the Persian transcript before judging the render.


## Persian subtitle render smoke test

Run this local check to confirm that the installed FFmpeg exposes its libass-backed `subtitles` filter and can rasterize Persian ASS text into visible pixels:

```powershell
& ".\tools\python310\python.exe" ".\scripts\\validate_rtl_render.py"
```

The check creates a temporary one-frame test image and removes it afterward; it does not touch source footage. Its automated checks confirm visible subtitle pixels and verify right-to-left word placement by tracking the highlighted first and last words across rendered frames. Connected glyph shaping, exact DanaFaNum appearance, punctuation, and final readability still require visual inspection on the target Windows machine.


## Reference-derived pacing review

When both source and reference scene reports are available, `analyze_edit_rhythm.py` adds `pacing_guidance` to the rhythm comparison JSON. It calculates the reference shot-duration Q1, median, and Q3, then labels each source shot as shorter than, within, or longer than the reference middle range and supplies a human-review hint. This is a duration-only comparison: it does not identify matching content, choose cut points, or apply edits. Every suggestion is marked `REVIEW`; `automatic_cuts_applied` remains zero.


## Consolidated reference edit review

When a reference video is available, the pipeline combines the edit plan, shot-rhythm guidance, visual-neighbor candidates, sequence alignment, transcript text, and speech-pause annotations into `Out/Analysis/edit_plan/<source>_reference_edit_review.json` and a browser-viewable HTML report. Each source scene shows its transcript, reference pacing category, sequence-aligned reference scene, closest visual candidates, and pause review notes in one place. The report validates complete contiguous source coverage and exact scene coverage across its input reports. It is strictly review-only: all source intervals are retained and no automatic edits are applied.

## Visual style comparison

When both source and reference keyframe manifests exist, the pipeline writes `Out/Analysis/edit_plan/<source>_visual_style_comparison.json` and a browser-viewable `<source>_visual_style_comparison.html` report with source thumbnails and the three closest reference thumbnails for each shot. It compares small-frame RGB histograms, brightness, saturation, red/blue warmth, and luminance edge density, then lists the three closest reference shots for each source shot. It also computes a monotonic sequence-level alignment with dynamic time warping, preserving source/reference shot order. When scene intervals are available, the alignment combines visual descriptor distance (85%) with relative shot duration against each video's median (15%); otherwise it falls back to visual-only alignment. The HTML report exposes per-pair visual, relative-duration, and combined distances, plus path length and scene coverage. This is broad appearance-and-pacing guidance, not semantic matching or cut selection. Each candidate also includes a normalized per-dimension distance breakdown (histogram/color, brightness, saturation, warmth, and edge density) so reviewers can see which broad visual properties differ most; these values are diagnostics, not semantic confidence scores. These are broad visual-style matches only—not subject recognition, semantic matching, or cut instructions. All results require human review and no edits are applied.


## Optional motion-graphics and reference-download toolchain

The project supports two isolated motion engines without replacing the existing FFmpeg/Whisper pipeline:

- **Remotion** — React-based programmatic video and motion graphics.
- **HyperFrames** — HTML/CSS/GSAP compositions rendered to video.
- **yt-dlp** — standalone Windows reference downloader; it does not depend on system Python.

Install all three into the project workspace (including a project-local Node.js LTS runtime and npm cache):

```powershell
powershell -ExecutionPolicy Bypass -File .\\scripts\\install_video_toolchain.ps1
```

Download a permitted reference video into `رفرنس/`:

```powershell
.\\scripts\\download_reference.ps1 "https://example.com/video"
```

Implementation and usage notes are in [motion/README.md](motion/README.md). Remotion and HyperFrames dependencies are isolated in separate project folders. Their `node_modules`, Node runtime, npm cache, yt-dlp binary, and media files are local-only and ignored by Git.

The two engines are optional composition/rendering backends. They do not replace the conservative analysis/edit-plan workflow or authorize destructive automatic cuts. Original source footage is preserved.


## Quick kinetic typography motion test

To test colorful animated typography over a real clip without running the full editing pipeline:

```powershell
Set-Location "E:\\AI Video Editing"
& ".\\tools\\python310\\python.exe" ".\\scripts\\render_motion_test.py" --input ".\\reference\\IMG_4087.mp4" --start 4 --duration 8
```

The renderer creates `Out\\Drafts\\motion_test.mp4` and an editable `motion_test.ass` overlay. It uses FFmpeg/libass and does not modify the source video. Replace `--input` with any local video path to test on other footage.


## Persian kinetic typography test

Render a short Persian motion-graphics test over the original local footage (the source video stays untouched):

```powershell
Set-Location "E:\\AI Video Editing"
& ".\\tools\\python310\\python.exe" -m pytest tests\\test_render_persian_motion_test.py -q
if ($LASTEXITCODE -ne 0) { throw "Persian motion tests failed" }
& ".\\tools\\python310\\python.exe" ".\\scripts\\render_persian_motion_test.py" --input ".\\reference\\IMG_4087.mp4" --start 4 --duration 8
```

Output: `Out\\Drafts\\persian_motion_test.mp4` and editable `persian_motion_test.ass`. The overlay uses the bundled DanaFaNum Bold font when `assets/fonts` is present. Inspect the rendered video for Persian letter joining, RTL order, placement, and motion quality; automated tests validate overlay generation, not visual quality.
