# Adobe integration

## Premiere Pro

The pipeline exports an editable, full-source review sequence as FCPXML:
`Out/Analysis/edit_plan/<source>_premiere.fcpxml`.

### Create a native PRPROJ automatically

A Premiere-side helper is available at `adobe/import_fcpxml_to_prproj.jsx`.

1. Run the pipeline and confirm that the generated FCPXML passed the local preflight.
2. Open Premiere Pro.
3. Execute the JSX inside Premiere using a supported ExtendScript host, such as the VS Code Adobe ExtendScript Debugger or a CEP panel. Premiere Pro does not provide the same built-in **File → Scripts → Run Script File** workflow as After Effects.
4. Select the generated `.fcpxml` file when prompted.
5. Choose a new `.prproj` destination. The helper refuses to overwrite an existing project.
6. Wait for the success message, which is shown only after Premiere reports that it opened the FCPXML and the destination PRPROJ exists with non-zero size.
7. Open/review the resulting project. Verify that media is online and inspect sequence dimensions, frame rate, audio, clip boundaries, and Persian captions.

The helper calls Premiere's `app.openFCPXML(path, projPath)` API. This asks Premiere itself to open the FCPXML as a project at the requested PRPROJ path; it does not attempt to reverse-engineer or write the proprietary PRPROJ format. The helper does not modify source media or overwrite an existing project. It verifies that the output is non-empty, asks Premiere to confirm that the file is a valid project when `app.isDocument` is available, and checks that the active project contains at least one sequence. Automated Python contract tests protect these safety checks; they do not replace a real import test in Premiere.

The helper is an integration step, not a headless build: Premiere must be installed and running, and the first real import must be verified in the installed Premiere version. If the API rejects the file, use **File → Import** as a manual fallback and save the project with **File → Save As**.

### Structural preflight

The pipeline runs `scripts/validate_premiere_fcpxml.py` immediately after export. This checks XML parsing/version, resource references, contiguous clip offsets and source ranges, exact sequence coverage, and existence of the referenced local media. It is a structural preflight only; it cannot prove that a particular Premiere build will accept the file.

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
