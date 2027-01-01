# Evidence packet test

This test creates a compact review bundle from a local video without uploading the source video.

## Run on Windows PowerShell

```powershell
Set-Location "E:\AI Video Editing"
git pull origin main

# Use the reference clip first. This samples 2 frames/second, analyzes motion at 8 fps,
# and exports speech excerpts in 12-second MP3 chunks.
.\tools\python310\python.exe scripts\build_evidence_packet.py --video ".\reference\IMG_4087.mp4"

# Or test the other known reference:
.\tools\python310\python.exe scripts\build_evidence_packet.py --video ".\reference\video_2026-12-31_21-29-03.mp4"
```

The packet is written to `Out\Analysis\evidence_packet\<video-name>\` and contains:
- `frames\`: individually timestamped JPEG frames at the requested sampling rate (default 2 fps).
- `contact_sheet.jpg`: first-page preview.\n- `contact_sheet_001.jpg`, `contact_sheet_002.jpg`, etc.: paginated contact sheets covering **all** extracted frames (16 per page).
- `audio\`: short mono MP3 excerpts, with their original timeline offsets in the manifest.
- `*_motion_analysis.json`: optical-flow, estimated cut, image and OCR observations from the existing analyzer.
- `evidence_manifest.json`: index of every frame and audio excerpt.

The source video remains local. Do not commit the generated packet or source media to the repository by default.

## Sharing test

First inspect the packet locally. This repository is currently public, so do not attach real speech, source video, or other private media to its issues/comments. The connected GitHub reader can retrieve image/video attachments, but audio attachment retrieval and playback are **not yet verified**. To test actual listening safely, upload one short MP3 excerpt directly in this ChatGPT conversation. If you want the audio handoff to stay entirely on GitHub, first use a private repository and verify that its attachment URL can be retrieved and played; do not commit audio into this public repository. Do not treat transcript text or audio-level statistics as a substitute for hearing the speech.
