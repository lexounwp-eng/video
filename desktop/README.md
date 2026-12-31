# Kaveh Video Studio

Windows desktop control center for the AI Video Editing workspace.

## Current milestone
- Add/copy reference and source videos into project-local folders.
- Run local reference-motion analysis from the GUI.
- Start the existing video pipeline without opening a terminal.
- Track process output, stage hints, and progress in the GUI.
- Keep per-run session manifests and logs under `Out/Sessions`.
- Export a diagnostic ZIP containing session logs and machine-readable analysis reports.

## Launch
Run `desktop\\Kaveh Video Studio.bat`. The app prefers `tools\\python310\\python.exe`.
Install the desktop dependency once with `python -m pip install -r desktop\\requirements-desktop.txt` if PySide6 is not present. A later packaging milestone will provide a standalone Windows executable.

## Important limitations in this milestone
- The progress bar is based on pipeline stage output, not a fabricated percentage of completed render frames.
- The GUI does not claim OCR text is perfect; OCR observations are evidence for editorial review.
- GitHub upload/sync is not enabled yet. The diagnostic ZIP is created locally; a later authenticated sync action will publish a privacy-filtered diagnostic bundle.
- The GUI does not upload source videos. Session bundles contain logs, JSON, HTML, and text reports only.
