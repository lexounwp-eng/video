# Kaveh Video Studio

Kaveh Video Studio is the Windows control center for the complete AI Video Editing workspace.

## Project-wide control center
- One interface for the reference library, source footage, analysis, editing pipeline, reports, project folders, AI models, local runtimes, Remotion, and configured Adobe applications.
- Workspace discovery supports the executable inside the project root or its `dist` folder.
- Local Adobe executable paths are stored in `config/desktop_apps.json`; this file is machine-specific and must not be committed.
- Tool health checks inspect project-local Python, FFmpeg, models, Remotion dependencies, and pipeline files.
- Remotion Studio can be launched from the tool center when the project-local Node/npm runtime and dependencies are installed.

## Media and project storage
- References: `رفرنس/`
- Source footage: `خام/`
- Models: `models/`
- Local runtimes and tools: `tools/`
- Analysis and renders: `Out/`
- Session logs and manifests: `Out/Sessions/`
- Application settings: `config/`

Keep large runtimes, model weights, caches, and source media inside the workspace where practical. They are intentionally excluded from Git where appropriate.

## Build and launch
The Windows desktop application is published as `Kaveh-Video-Studio-Windows.zip` by GitHub Actions workflow `.github/workflows/build-desktop.yml`. Extract the ZIP into the project root's `dist/` folder, then launch `Kaveh Video Studio.exe` from that folder. The application searches the executable's parent folders for the workspace root, where `scripts/run_pipeline.py` is located.

The ZIP contains the desktop application and its bundled Python GUI dependencies. It does not contain the multi-gigabyte AI runtime, Whisper model weights, or the workspace FFmpeg toolchain. Keep the existing project-local Python, FFmpeg, models, and other pipeline dependencies in their respective project folders.

## Diagnostics and privacy
- Each run creates a session folder with a manifest and application log.
- Diagnostic ZIPs include reports and logs, not raw source videos.
- Before uploading, review the bundle. Absolute workspace paths are replaced with `<PROJECT_ROOT>` in supported text and JSON report content.
- GitHub upload requires a Fine-grained token with Contents read/write permission for the private `lexounwp-eng/video` repository. The token is used only in memory and is not saved.
- Never include credentials, private source footage, or unrelated personal files in diagnostic reports.

## Current limitations
- Analysis progress is stage-based; render progress is measured from FFmpeg's actual output timestamps.
- Reference OCR and motion measurements are analytical evidence and may need visual confirmation.
- Adobe applications are launched through their configured executable paths; direct timeline/project automation is a separate integration milestone.
- The tool center only launches Remotion when project-local Node/npm and its dependencies are present.


## Production profiles and render progress
- The production screen offers horizontal 16:9, vertical 9:16, and square 1:1 output presets.
- Industrial documentary, clinic, and advertising profiles select different restrained subtitle typography settings for the rendered draft and After Effects subtitle composition.
- The desktop progress bar consumes FFmpeg's actual `out_time_us` progress during rendering. Earlier analysis steps remain stage-based because their tools do not yet expose reliable fractional progress.


## Project-local Node.js and Remotion
The tool center can install the pinned Node.js 22.24.0 Windows x64 portable archive into `tools/node/22.24.0`. The installer verifies the official archive SHA-256 before extraction. Node, npm's runtime, npm cache, and Remotion's `node_modules` stay inside the workspace; no system-wide Node installation is modified. The Remotion launcher installs dependencies into `motion/remotion/node_modules` on first use, then starts the development studio from the same central interface.


The After Effects subtitle composition includes the original video/audio as a base footage layer and a separate editable text layer for each cleaned SRT cue. The script applies right-to-left paragraph direction, Farsi digits, and the Universal Type Engine where supported; final Persian shaping and typography still require visual review in the installed AE version.


## Production controls
The production screen exposes the pipeline's crop-or-pad fit mode and optional local background music selection. Music is passed to the existing voice-aware mix stage at a conservative default gain of 0.12; leaving the music field empty preserves the original soundtrack path. The desktop process prepends the bundled FFmpeg directory to its child-process PATH and consumes structured stage events emitted by the pipeline. Render progress remains tied to FFmpeg's actual output-time progress.


## Internal multitrack timeline
Each full analysis run now writes `Out/Analysis/edit_plan/<source>_timeline_project.json`. The versioned project stores frame-indexed video clips, linked original-audio clips, cleaned Persian subtitle cues, review markers, and reserved graphics/music tracks. Open the **تایم‌لاین تدوین** tab and choose **بارگذاری آخرین تایم‌لاین** to inspect the latest project. This is a review/inspection surface, not a full non-linear editor yet; source intervals remain intact and suggested trims are never applied automatically.

The timeline review tab also supports per-item **approve**, **reject** (with an optional reason), and **return to pending** decisions. Decisions are stored in a separate `.reviews.json` sidecar with a UTC review timestamp, then restored whenever the timeline is reopened or rebuilt. This keeps human review history separate from generated timeline data. Approval records editorial review only: it does not apply cuts, change source ranges, or render media.

### Premiere review-decision handoff
After approving or rejecting timeline items in the desktop review tab, use **خروجی وضعیت بازبینی برای Premiere**. The exporter validates the timeline and its `.reviews.json` sidecar, then creates matching JSON/TSV marker sidecars beside the timeline project. Scene markers carry the human review status and note; speech-pause markers remain review-only. Import these marker sidecars alongside the existing FCP7 XML/OTIO interchange timeline to inspect decisions in Premiere. The export never changes clip timing, applies cuts, or renders media. The JSON is the structured source of truth; TSV is the marker-import interchange.


### Frame-accurate cut adjustment
The timeline editor can adjust the start or end cut of a selected video scene by a signed whole-frame amount. This is a ripple adjustment shared with the immediately adjacent scene in original source order, so the complete source frame coverage and overall sequence duration are preserved. Original audio remains linked and synchronized. Subtitle cues and review markers are remapped by their source-frame positions; an adjustment is rejected atomically if it would trim through one of those items or if the adjacent scenes are no longer source-contiguous (for example, after a reorder). Review decisions remain separate in the sidecar.


### Video preview in the internal timeline
Selecting a V1 clip extracts an actual source frame through the workspace FFmpeg binary. The frame slider navigates at the project's rational frame rate. The **پخش نما** control builds a lightweight H.264/AAC proxy for the selected source interval, then plays and pauses it in the embedded Qt video surface; optional source audio is retained and can be muted/unmuted with the separate preview-audio control. The proxy is cached under `Out/PreviewCache/` and excluded from Git. Preview audio is the original source audio only: timeline A1 gain/fades, A2 music and sound effects, and T2 graphics are not mixed or composited. This is clip-level preview only; it does not yet play the full multitrack sequence. The internal timeline remains a review and editing-decision surface, not a full drag-and-drop NLE.


### Full-sequence timeline preview
The **پخش کل تایم‌لاین** control builds a cached, continuous H.264 preview from every V1 segment in timeline order. It uses the frame-accurate sequence resolver, keeps the project's rational frame rate, and concatenates linked A1 source audio with its gain and fade settings; segments without linked audio receive duration-matched silence when an A1 mix is present. The timeline frame slider seeks through the full sequence while this preview mode is active. The preview is a lightweight review proxy, not the final editable Premiere sequence. It mixes A2 music and sound effects with the linked A1 audio; music ducking is applied when configured and speech audio is available. Reserved T2 graphics are not yet composited. Cache entries are keyed to the timeline and source-file modification times.
