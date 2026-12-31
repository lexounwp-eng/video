# Adobe integration

Adobe project generation is not implemented yet.

Planned approach:
- Use After Effects scripting (JSX) for compositions, text layers, transforms, and render-queue setup where supported.
- Validate Premiere Pro project creation against the installed Premiere version before choosing an implementation.
- Keep edit decisions in a tool-neutral JSON format so the same plan can drive FFmpeg and Adobe workflows.
- Test with a short clip before attempting a full production timeline.

Do not put media files or Adobe cache files in this repository.
