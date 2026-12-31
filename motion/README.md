# Motion toolchain

The two motion engines are isolated so their JavaScript dependencies cannot conflict:

- `remotion/`: React-based programmatic video and motion graphics.
- `hyperframes/`: HTML/CSS/GSAP compositions rendered to video.

The setup script installs project-local Node.js LTS (>=22.20), yt-dlp's official Windows standalone executable, and each engine's own npm dependencies. Node, npm cache, browser runtimes, and dependencies stay inside this repository; system Python and system Node are not modified.

## Install

Run in Windows PowerShell 5.1 from the repository root:

```powershell
powershell -ExecutionPolicy Bypass -File .\\scripts\\install_video_toolchain.ps1
```

Optional selective setup:

```powershell
.\\scripts\\install_video_toolchain.ps1 -SkipRemotion
.\\scripts\\install_video_toolchain.ps1 -SkipHyperFrames
.\\scripts\\install_video_toolchain.ps1 -SkipYtDlp
```

## Download a reference

```powershell
.\\scripts\\download_reference.ps1 "https://example.com/video"
```

The video is saved into `رفرنس/`. The downloader uses project-local yt-dlp and FFmpeg. Download only sources and media you have permission to use.

## Render engines

Open the visual editor/preview using the project-local runtime:

```powershell
.\scripts\open_motion_studio.ps1 -Engine Remotion
.\scripts\open_motion_studio.ps1 -Engine HyperFrames
```

Render with the unified entry point below. It invokes the project-local CLI and keeps the browser/cache paths inside the workspace.

Keep the two engines' dependencies isolated. Generated `node_modules`, browser caches, downloaded videos, and rendered media are local-only and must never be committed.

## Editorial safety

These are additional composition/rendering engines, not automatic editorial authorities. The existing Python analysis and edit-plan pipeline remains responsible for source/reference analysis. Generated cuts, timing, transitions, camera movement, music, and sound effects must remain reviewable; never overwrite source footage.

## Unified render entry point

After installation, render from the repository root:

```powershell
.\scripts\render_motion.ps1 -Engine HyperFrames
.\scripts\render_motion.ps1 -Engine Remotion -Composition Starter
```

After the Python pipeline has created an edit plan, it also exports a Remotion props file. Render the source-preserving scene timeline with:

```powershell
.\scripts\render_motion.ps1 -Engine Remotion -Composition ReferenceTimeline -Props "Out\Analysis\edit_plan\<source>_remotion_props.json"
```

Replace `<source>` with the source video's filename without its extension. When a reference is present, the Remotion timeline displays the closest matched reference scene, visual similarity, pacing category, and the reference shot-duration median/range. Transcript-pause and detected-silence candidates are carried into each scene as review cues and counted in the preview overlay; cue timings are validated against their source scene. These are editorial review markers only: the timeline keeps every source interval in its original order and duration and does not apply trims or remove footage automatically. It is an editable review assembly, not yet a fully reference-directed creative edit. Both engines write to `Out/Drafts` by default and refuse to claim success unless an output file exists.

## Codex skills

The installer also installs project-scoped Remotion and HyperFrames Agent Skills for Codex under the repository root at `.agents/skills/`. This teaches Codex the supported composition formats and render workflows. Remotion's Playwright Chromium runtime and HyperFrames font/browser cache are stored under `tools/browsers/remotion/` and `cache/hyperframes/`, not in the Windows user cache. The skill files remain local-only; `skills-lock.json` records their sources for later restoration. Restart the Codex session after installation so the new skills are discovered.

## Licensing note

Remotion is governed by its own license, not a permissive open-source license. Its current v4 terms allow free use by individuals and for-profit organizations with up to three people; larger organizations may need a Company License. Remotion distinguishes low-volume creator use from automated rendering, so confirm the correct category before production use. See the [official pricing](https://www.remotion.dev/docs/license/pricing) and [license FAQ](https://www.remotion.dev/docs/license/faq). Installing the package does not grant a commercial license.
