# Adobe integration

## Premiere Pro

The pipeline now exports two distinct interchange formats:

- `Out/Analysis/edit_plan/<source>_premiere.xml`: Final Cut Pro 7 XML (XMEML v5), the legacy XML interchange format Premiere Pro documents as importable.
- `Out/Analysis/edit_plan/<source>_fcpxml.fcpxml`: modern FCPXML 1.10 interchange for applications that support that format. Premiere Pro does not directly import modern FCPXML.

### Create a native PRPROJ

A Premiere-side helper is available at `adobe/import_fcp7_xml_to_prproj.jsx`. Despite the historical API name `app.openFCPXML`, this helper deliberately selects the legacy FCP7 `.xml` output, not the modern `.fcpxml` interchange file.

1. Run the pipeline and confirm the Premiere FCP7 XML passed local preflight.
2. Open Premiere Pro.
3. Execute the JSX inside Premiere using a supported ExtendScript host, such as the VS Code Adobe ExtendScript Debugger or a CEP panel. Adobe recommends CEP panels for deployed ExtendScript workflows.
4. Select `<source>_premiere.xml` when prompted.
5. Choose a new `.prproj` destination. The helper reads the selected XML as UTF-8 and verifies that its root is `xmeml` version `5` before calling Premiere; modern FCPXML and unrelated XML files are rejected. It also refuses to overwrite an existing project.
6. When prompted, optionally select `<source>_premiere_markers.tsv` for the initial review markers, or `<source>_premiere_review_decisions.tsv` generated from the desktop timeline after human approvals/rejections. Cancel to skip markers.
7. Wait for the success message. It is shown only after Premiere reports success, the destination project exists and is non-empty, and the active project contains at least one sequence with at least one video clip. The helper counts clips across the sequence's video tracks and reports that count before declaring success.
8. Open/review the resulting project. Verify that media is online and inspect sequence dimensions, frame rate, audio, clip boundaries, captions, and the imported markers.

The helper calls Premiere's `app.openFCPXML(path, projPath)` API. Adobe documents this method as opening an FCP XML file as a Premiere project at the requested project path, but the API reference does not explicitly identify which FCP XML dialects are accepted. Therefore, acceptance of this generated XMEML v5 file remains an unverified compatibility assumption until tested in the installed Premiere version. The helper does not write the proprietary PRPROJ format itself, modify source media, or overwrite an existing project. It verifies that Premiere's active project path matches the requested destination and that the active project contains at least one sequence. The optional marker sidecar adds scene-start markers and duration markers for possible silence/speech-pause trims. Every trim marker is explicitly labelled as unapproved and requires human review; no edits are applied. Before creating any markers, the helper validates every row and checks that both marker start and end fall within Premiere's reported sequence duration (using the documented ticks-per-second timebase). After each marker is created, it writes the requested end time even for zero-duration point markers, then reads back and verifies its name, comments, start, and end values; a count match alone is not treated as proof that marker metadata was applied. If the sequence duration is unavailable, a marker is out of bounds, or any marker property fails read-back verification, the marker import is stopped. If Premiere fails while creating or verifying the marker set, the helper attempts to remove every marker created by that import before reporting failure; pre-existing sequence markers are left untouched.

The helper is experimental and is not a headless build: Premiere must be installed and running. Automated Python tests check its file-selection and safety contract, but do not execute Premiere or prove that `app.openFCPXML` accepts XMEML v5. Confirm this with a real import in the installed Premiere version. If the API rejects the file, use Premiere's **File → Import** workflow for `<source>_premiere.xml`, then save with **File → Save As**.

### Premiere XML preflight

The exporter writes drop-frame sequence timecode for 29.97/59.94 fps and non-drop-frame timecode for other supported rates. It also preserves supported source pixel-aspect classes (square, NTSC/PAL CCIR-601) and progressive/upper-field/lower-field dominance in both sequence and source-file video metadata. Missing or unknown field-order metadata is rejected rather than being silently treated as progressive. Unsupported or ambiguous widescreen pixel-aspect ratios are rejected rather than silently exported under a different XMEML preset. The preflight compares sequence and source-file dimensions, pixel aspect, anamorphic flag, and field dominance. The pipeline runs `scripts/validate_premiere_xml.py` after export. It checks XMEML version, sequence and clip structure, contiguous frame ranges, full-source coverage, local media existence, optional expected-source matching, source audio-stream presence, channel count, and sample rate (using FFprobe when `--input` is supplied). Audio is represented as one sequence track per source channel, with each clip's `sourcetrack/trackindex` mapped to its matching source channel. Each video clip also carries explicit XMEML link entries for its matching video and audio clip items, so Premiere can treat the synchronized items as a linked group; the preflight checks those links, every channel mapping, output-channel index, clip count, and exact audio/video frame-timing alignment. For stereo sources this produces separate left/right source-channel tracks instead of referring to source channel 1 twice or silently omitting channel 2. The current exporter supports one audio stream per source file; sources containing multiple language/commentary audio streams are rejected during export and preflight rather than silently choosing the first stream. Select or consolidate the intended audio stream before running the pipeline.

```cmd
python scripts\validate_premiere_xml.py --xml "Out\Analysis\edit_plan\<source>_premiere.xml" --input "خام\<source>.mp4"
```

The XMEML exporter does not currently write an explicit clip-rotation transform. When `--input` is supplied, preflight reads FFprobe display-matrix/legacy rotation metadata and reports the normalized source rotation in its console warning (for example, 270 degrees for a -90-degree display-matrix value). Rotation metadata remains in the linked source media, so the imported orientation must be checked in Premiere; apply a manual rotation if Premiere does not honor the source metadata. This behavior has not yet been verified in the installed Premiere version. This is a structural preflight, not a substitute for importing the file in the installed Premiere Pro version. The pipeline also writes `<source>_premiere_markers.tsv` and a JSON report beside the XML. The pipeline validates the JSON/TSV pair for row-for-row consistency, ordering, marker limits, and source-duration bounds before delivery. These are optional sequence-navigation markers; they do not change clip timing or approve suggested trims. After recording decisions in Kaveh Video Studio, use **خروجی وضعیت بازبینی برای Premiere** in the timeline tab to create `<source>_premiere_review_decisions.tsv` plus a structured JSON companion. Scene markers include approved/rejected/pending status and reviewer notes; pause markers remain unapproved. The JSX helper can import this TSV through the same optional marker prompt. This transfers review metadata only; it does not cut, move, or otherwise modify clips.

## UXP direction

Adobe's newer extensibility platform is UXP. The current helper remains ExtendScript-based because the documented `app.openFCPXML` operation is exposed there. A dedicated UXP panel can be added after confirming that the installed Premiere UXP API exposes an equivalent FCP7 XML-to-project operation.

## After Effects

Native After Effects project generation is not implemented yet. The next safe approach is to generate compositions and text layers through After Effects scripting or UXP, validated against the installed version, and to keep edit decisions in a tool-neutral JSON format.


## Editable After Effects subtitle composition

After the pipeline prepares the cleaned Persian SRT, it generates:
- `Out/Delivery/<source>_after_effects_subtitles.jsx`
- Intended native project destination: `Out/Delivery/<source>_AfterEffects_Subtitles.aep`

Use the **Kaveh Video Studio → Tool Center → Adobe → Create editable subtitle project** action. The app invokes the configured After Effects executable with Adobe's documented `-r` script switch. After Effects asks for confirmation, imports the original source footage (including its available audio) as the base layer, creates one editable text layer per subtitle cue, applies a restrained fade, and saves a new AEP file. It refuses to overwrite an existing destination.

The generated composition is a starting point, not a claim of final typographic correctness. The generator sets After Effects' paragraph direction to right-to-left, selects Farsi digits, and requests the Universal Type Engine where supported. Check the installed font, actual Persian shaping, line breaks, safe margins, and cue timing. Save any open After Effects project before accepting the new-project confirmation. The source layer is scaled to fill the composition and remains editable. This generator currently creates the source-footage base plus subtitle layers; complex kinetic titles, branded lower-thirds, shape animations, and motion matched to reference footage remain later milestones.
