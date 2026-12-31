/*
 * Convert an AI Video Editing FCP7 XML timeline into a native Premiere Pro project.
 * Run inside Premiere Pro through a supported ExtendScript host/debugger or CEP panel.
 * Requires Premiere Pro's app.openFCPXML(path, projPath) API.
 */
(function () {
    function fail(message) {
        alert("AI Video Editing - Premiere Import\n\n" + message);
    }

    try {
        if (typeof app === "undefined" || !app.openFCPXML) {
            fail("This script must run inside Premiere Pro with app.openFCPXML support.");
            return;
        }

        var fcpxmlFile = File.openDialog(
            "Select the generated Premiere FCP7 XML timeline",
            function (file) {
                return file instanceof Folder || /\.xml$/i.test(file.name);
            }
        );
        if (!fcpxmlFile) {
            return;
        }
        if (!fcpxmlFile.exists || !fcpxmlFile.open("r")) {
            fail("The selected FCP7 XML file cannot be read.");
            return;
        }
        fcpxmlFile.close();

        var projectFile = File.saveDialog(
            "Save the native Premiere project as",
            "*.prproj"
        );
        if (!projectFile) {
            return;
        }

        var outputPath = projectFile.fsName;
        if (!/\.prproj$/i.test(outputPath)) {
            outputPath += ".prproj";
            projectFile = new File(outputPath);
        }

        if (projectFile.exists) {
            fail("The destination already exists. Choose a new filename; this tool never overwrites an existing project.");
            return;
        }

        var opened = app.openFCPXML(fcpxmlFile.fsName, projectFile.fsName);
        if (opened !== true) {
            fail("Premiere did not accept the FCP7 XML file. No success is reported. Check the XML and media path, then try importing manually.");
            return;
        }

        if (!projectFile.exists || projectFile.length <= 0) {
            fail("Premiere accepted the FCP7 XML, but the expected PRPROJ file was not verified. Check the destination in Premiere before continuing.");
            return;
        }

        if (typeof app.isDocument === "function" && !app.isDocument(projectFile.fsName)) {
            fail("A file was created, but Premiere does not recognize it as a valid project. Do not use it; inspect the import in Premiere and try again.");
            return;
        }

        if (!app.project || !app.project.sequences
                || typeof app.project.sequences.numSequences !== "number"
                || app.project.sequences.numSequences < 1) {
            fail("Premiere created a project file, but no editable sequence was detected in the active project. Do not treat this as a successful timeline import.");
            return;
        }

        alert(
            "Native Premiere project created and verified.\n" +
            (typeof app.isDocument === "function" ? "Premiere recognizes the project file.\n" : "") +
            "Sequence count: " + app.project.sequences.numSequences + "\n\n" +
            projectFile.fsName +
            "\n\nOpen the project and review the sequence, media links, frame rate, audio, and captions before editing."
        );
    } catch (error) {
        fail("Import failed: " + error.toString());
    }
})();
