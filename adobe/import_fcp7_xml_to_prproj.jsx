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

        var fcp7XmlFile = File.openDialog(
            "Select the generated Premiere FCP7 XML timeline",
            function (file) {
                return file instanceof Folder || /\.xml$/i.test(file.name);
            }
        );
        if (!fcp7XmlFile) {
            return;
        }
        fcp7XmlFile.encoding = "UTF-8";
        if (!fcp7XmlFile.exists || !fcp7XmlFile.open("r")) {
            fail("The selected FCP7 XML file cannot be read.");
            return;
        }
        var xmlText = fcp7XmlFile.read();
        fcp7XmlFile.close();
        if (!/<xmeml\b[^>]*\bversion\s*=\s*["']5["'][^>]*>/i.test(xmlText)) {
            fail("The selected file is not a valid Final Cut Pro 7 XML (XMEML version 5) timeline. Modern FCPXML and unrelated XML files are not accepted.");
            return;
        }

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

        var opened = app.openFCPXML(fcp7XmlFile.fsName, projectFile.fsName);
        if (opened !== true) {
            fail("Premiere did not accept the FCP7 XML file. No success is reported. Check the XML and media path, then try importing manually.");
            return;
        }

        if (!projectFile.exists || projectFile.length <= 0) {
            fail("Premiere accepted the FCP7 XML, but the expected PRPROJ file was not verified. Check the destination in Premiere before continuing.");
            return;
        }

        if (!app.project || !app.project.sequences
                || typeof app.project.sequences.numSequences !== "number"
                || app.project.sequences.numSequences < 1) {
            fail("Premiere created a project file, but no editable sequence was detected in the active project. Do not treat this as a successful timeline import.");
            return;
        }

        if (!app.project.path) {
            fail("Premiere opened a project, but its active project path could not be verified.");
            return;
        }
        var normalizePath = function (value) {
            return String(value).replace(/\\/g, "/").toLowerCase();
        };
        if (normalizePath(app.project.path) !== normalizePath(projectFile.fsName)) {
            fail("Premiere opened a project, but it is not the requested destination project. Check the active project before continuing.");
            return;
        }

        var sequence = app.project.sequences[0];
        if (!sequence.videoTracks || typeof sequence.videoTracks.numTracks !== "number") {
            fail("The project was created, but Premiere did not expose video tracks for verification.");
            return;
        }
        var videoClipCount = 0;
        for (var trackIndex = 0; trackIndex < sequence.videoTracks.numTracks; trackIndex++) {
            var videoTrack = sequence.videoTracks[trackIndex];
            if (videoTrack && videoTrack.clips
                    && typeof videoTrack.clips.numItems === "number") {
                videoClipCount += videoTrack.clips.numItems;
            }
        }
        if (videoClipCount < 1) {
            fail("The project was created, but no video clips were detected in its sequence. Do not treat this as a successful timeline import.");
            return;
        }

        var expectedA2ClipCount = (xmlText.match(/id=["']clipitem-a2-/g) || []).length;
        var expectedOriginalAudioClipCount = (xmlText.match(/id=["']clipitem-audio-/g) || []).length;
        if (expectedA2ClipCount > 0) {
            if (!sequence.audioTracks || typeof sequence.audioTracks.numTracks !== "number") {
                fail("Premiere imported the video, but its audio tracks could not be inspected. A2 audio verification failed.");
                return;
            }
            var importedAudioClipCount = 0;
            for (var audioTrackIndex = 0; audioTrackIndex < sequence.audioTracks.numTracks; audioTrackIndex++) {
                var importedAudioTrack = sequence.audioTracks[audioTrackIndex];
                if (importedAudioTrack && importedAudioTrack.clips
                        && typeof importedAudioTrack.clips.numItems === "number") {
                    importedAudioClipCount += importedAudioTrack.clips.numItems;
                }
            }
            if (importedAudioClipCount < expectedA2ClipCount + expectedOriginalAudioClipCount) {
                fail("Premiere created the sequence, but fewer audio clips were detected than the XML declared for A1 and A2. Check audio media relinking before treating the import as complete.");
                return;
            }
        }

        var markerCount = 0;
        var markerFile = File.openDialog(
            "Optionally select the generated review markers TSV (Cancel to skip)",
            function (file) {
                return file instanceof Folder || /\.tsv$/i.test(file.name);
            }
        );
        if (markerFile) {
            markerFile.encoding = "UTF-8";
            if (!markerFile.exists || !markerFile.open("r")) {
                fail("The project was created, but the marker sidecar could not be opened.");
                return;
            }
            var markerText = markerFile.read();
            markerFile.close();

            if (!sequence || !sequence.markers
                    || typeof sequence.markers.createMarker !== "function") {
                fail("The project was created, but sequence marker creation is unavailable in this Premiere version.");
                return;
            }

            var sequenceEndTicks = Number(sequence.end);
            var ticksPerSecond = 254016000000;
            if (isNaN(sequenceEndTicks) || !isFinite(sequenceEndTicks)
                    || sequenceEndTicks <= 0) {
                fail("The project was created, but Premiere did not expose a valid sequence duration. Markers were not imported.");
                return;
            }
            var sequenceDurationSeconds = sequenceEndTicks / ticksPerSecond;
            var markerCountBefore = sequence.markers.numMarkers;
            var markerLines = markerText.split(/\r\n|\n|\r/);
            var parsedMarkers = [];
            for (var markerIndex = 0; markerIndex < markerLines.length; markerIndex++) {
                if (!markerLines[markerIndex]) {
                    continue;
                }
                if (parsedMarkers.length >= 500) {
                    fail("The project was created, but the marker sidecar exceeds the 500-marker safety limit.");
                    return;
                }
                var fields = markerLines[markerIndex].split("\t");
                if (fields.length !== 4) {
                    fail("The project was created, but marker row " + (markerIndex + 1) + " is malformed.");
                    return;
                }
                var markerTime = Number(fields[0]);
                var markerDuration = Number(fields[1]);
                var markerEnd = markerTime + markerDuration;
                if (isNaN(markerTime) || !isFinite(markerTime)
                        || isNaN(markerDuration) || !isFinite(markerDuration)
                        || !isFinite(markerEnd) || markerTime < 0 || markerDuration < 0
                        || markerTime > sequenceDurationSeconds + 0.001
                        || markerEnd > sequenceDurationSeconds + 0.001
                        || !fields[2] || !fields[3]) {
                    fail("The project was created, but marker row " + (markerIndex + 1) +
                        " has invalid fields or falls outside the sequence duration. No markers were imported.");
                    return;
                }
                parsedMarkers.push({
                    time: markerTime,
                    duration: markerDuration,
                    name: fields[2],
                    comments: fields[3]
                });
            }

            var createdMarkers = [];
            try {
                for (var createIndex = 0; createIndex < parsedMarkers.length; createIndex++) {
                    var markerData = parsedMarkers[createIndex];
                    var marker = sequence.markers.createMarker(markerData.time);
                    if (!marker) {
                        throw new Error("Premiere could not create marker row " + (createIndex + 1) + ".");
                    }
                    createdMarkers.push(marker);
                    marker.name = markerData.name;
                    marker.comments = markerData.comments;
                    marker.end = markerData.time + markerData.duration;
                    var actualStart = Number(marker.start.seconds);
                    var actualEnd = Number(marker.end.seconds);
                    var expectedEnd = markerData.time + markerData.duration;
                    if (marker.name !== markerData.name
                            || marker.comments !== markerData.comments
                            || isNaN(actualStart) || !isFinite(actualStart)
                            || isNaN(actualEnd) || !isFinite(actualEnd)
                            || Math.abs(actualStart - markerData.time) > 0.001
                            || Math.abs(actualEnd - expectedEnd) > 0.001) {
                        throw new Error("Premiere did not preserve marker row " +
                            (createIndex + 1) + " exactly.");
                    }
                    markerCount++;
                }
                if (sequence.markers.numMarkers - markerCountBefore !== markerCount) {
                    throw new Error("Premiere's marker count does not match the requested import.");
                }
            } catch (markerImportError) {
                var rollbackFailures = 0;
                for (var rollbackIndex = createdMarkers.length - 1; rollbackIndex >= 0; rollbackIndex--) {
                    try {
                        if (sequence.markers.deleteMarker(createdMarkers[rollbackIndex]) === false) {
                            rollbackFailures++;
                        }
                    } catch (rollbackError) {
                        rollbackFailures++;
                    }
                }
                markerCount = 0;
                var rollbackVerified = sequence.markers.numMarkers === markerCountBefore;
                if (!rollbackVerified) {
                    rollbackFailures++;
                }
                fail("The project was created, but marker import failed. " +
                    (rollbackFailures === 0
                        ? "All newly created markers were removed and the original marker count was restored. "
                        : "WARNING: marker rollback could not be fully verified; " + rollbackFailures +
                          " rollback check(s) failed. Inspect the sequence markers manually. ") +
                    markerImportError.toString());
                return;
            }
        }

        alert(
            "Native Premiere project created and verified.\n" +
            "Active project path verified.\n" +
            "Sequence count: " + app.project.sequences.numSequences + "\n" +
            "Video clips verified: " + videoClipCount + "\n" +
            "Review markers imported: " + markerCount + "\n\n" +
            projectFile.fsName +
            "\n\nOpen the project and review the sequence, media links, frame rate, audio, and captions before editing."
        );
    } catch (error) {
        fail("Import failed: " + error.toString());
    }
})();
