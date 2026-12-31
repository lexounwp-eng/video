# Evidence packet test

This test creates a compact review bundle from a local video without uploading the source video.

## Run on Windows PowerShell

```powershell
Set-Location "E:\AI Video Editing"
git pull origin main

# Use the reference clip first. This samples 1.5 frames/second, analyzes motion at 8 fps,
# and exports speech excerpts in 12-second MP3 chunks.
.\tools\python310\python.exe scripts\build_evidence_packet.py --video ".\reference\IMG_4087.mp4"

# Or test the other known reference:
.\tools\python310\python.exe scripts\build_evidence_packet.py --video ".\reference\video_2026-12-31_21-29-03.mp4"
```

The packet is written to `Out\Analysis\evidence_packet\<video-name>\` and contains:
- `frames\`: individually timestamped JPEG frames at the requested sampling rate.
- `contact_sheet.jpg`: a visual overview of the extracted frames.
- `audio\`: short mono MP3 excerpts, with their original timeline offsets in the manifest.
- `*_motion_analysis.json`: optical-flow, estimated cut, image and OCR observations from the existing analyzer.
- `evidence_manifest.json`: index of every frame and audio excerpt.

The source video remains local. Do not commit the generated packet or source media to the repository by default.

## Sharing test

First inspect the packet locally. For the GitHub handoff experiment, attach the contact sheet and one MP3 excerpt to a private test issue/comment in this repository, if GitHub's attachment UI accepts the MP3. Then provide the exact issue/comment URL. Image/video attachment retrieval is supported by the connected GitHub reader; audio attachment retrieval/playback is **not yet verified**. If GitHub does not accept or expose the MP3 to the reader, upload only the short excerpt directly in this ChatGPT conversation for listening. Do not treat transcript text or audio-level statistics as a substitute for hearing the speech.
