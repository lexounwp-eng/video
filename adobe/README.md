# Adobe integration

## Premiere Pro

The pipeline exports an editable, full-source review sequence as FCPXML:
`Out/Analysis/edit_plan/<source>_premiere.fcpxml`.

Import it in Premiere Pro using **File → Import**, select the FCPXML file, and confirm that the source media is online. The FCPXML contains one external media asset and frame-accurate review clips; it does not embed footage or create a native `.prproj` file by itself. After import, use **File → Save As** in Premiere to create the native project.

The pipeline runs `scripts/validate_premiere_fcpxml.py` immediately after export. This checks XML parsing/version, resource references, contiguous clip offsets and source ranges, exact sequence coverage, and existence of the referenced local media. It is a structural preflight only; it cannot prove that a particular Premiere build will accept the file. The first import must still be tested in the installed Premiere version.

Run the validator separately when needed:

```cmd
python scripts\validate_premiere_fcpxml.py --fcpxml "Out\Analysis\edit_plan\<source>_premiere.fcpxml" --input "خام\<source>.mp4"
```

## After Effects

Native After Effects project generation is not implemented yet.

Planned approach:
- Use After Effects scripting (JSX) for compositions, text layers, transforms, and render-queue setup where supported.
- Validate scripting behavior against the installed After Effects version before choosing an implementation.
- Keep edit decisions in a tool-neutral JSON format so the same plan can drive FFmpeg and Adobe workflows.
- Test with a short clip before attempting a full production composition.

Do not put media files or Adobe cache files in this repository.
