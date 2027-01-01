/*
 * Kaveh Video Studio - editable Persian subtitle composition for After Effects.
 * Review typography, RTL shaping, font availability, and timing after generation.
 * This script creates a NEW AE project; save any currently open project first.
 */
(function () {
    var cues = [{"start":1.72,"end":5.82,"text":"چند جا در افتنم برین که این پیلنم\nنجام برین بس آوردنشه گفتنم نیمیشه."},{"start":6.0,"end":10.948,"text":"تا اخر با این مجمونا رشتون شادم\nخیلی تشکون کنه خمین را از سومیم که"},{"start":10.948,"end":12.28,"text":"خیلی زنانکشی دن."},{"start":12.78,"end":16.388,"text":"های دوکترگ و الچین‌های دوکترگ و\nدنزه خیلی محابت کنه خیلی راز"},{"start":16.388,"end":17.86,"text":"رمزشون بس ایشون در دکنه."},{"start":18.24,"end":21.2,"text":"هم به موقعه بود خارشون هم زود و\nخوبه خیلی عالی بود."},{"start":22.2,"end":23.14,"text":"چکر یه جام دادیشون."},{"start":23.14,"end":24.26,"text":"افتنم چی نا جام داده."},{"start":24.66,"end":26.1,"text":"یه لفکن میزنین."},{"start":26.72,"end":30.06,"text":"اشون افتنم چی فکر بارارا جام داده."},{"start":30.54,"end":32.5,"text":"یه لفکن داده بیشتن."},{"start":33.68,"end":35.44,"text":"نیرسیم و بارا کتون باشه."},{"start":36.0,"end":36.78,"text":"خیلی شکنه."}];
    var outputPath = "E:\\AI Video Editing\\Out\\Delivery\\20260623_133727_AfterEffects_Subtitles.aep";
    var sourcePath = "E:\\AI Video Editing\\raw\\20260623_133727.mp4";
    var compWidth = 1080;
    var compHeight = 1920;
    var frameRate = 50.0;
    var compDuration = 37.431;
    var preferredFont = "DanaFaNum Bold";
    var fontSize = 58;

    var projectFile = new File(outputPath);
    if (projectFile.exists) {
        alert("The destination project already exists; refusing to overwrite it:\n" + outputPath);
        return;
    }
    if (!confirm("Create a new After Effects project with " + cues.length +
                 " editable Persian subtitle layers?\n\nSave any currently open project first.")) {
        return;
    }

    app.beginUndoGroup("Kaveh Video Studio - Persian Subtitles");
    try {
        if (app.project) {
            var projectCreated = app.newProject();
            if (projectCreated === false) {
                throw new Error("After Effects cancelled creation of the new project.");
            }
        }
        var comp = app.project.items.addComp(
            "Kaveh - Persian Subtitles", compWidth, compHeight, 1,
            compDuration, frameRate
        );
        comp.workAreaStart = 0;
        comp.workAreaDuration = compDuration;

        if (sourcePath) {
            var sourceFile = new File(sourcePath);
            if (!sourceFile.exists) {
                throw new Error("Source video is missing: " + sourcePath);
            }
            var footage = app.project.importFile(new ImportOptions(sourceFile));
            if (!footage) {
                throw new Error("After Effects could not import the source video.");
            }
            var footageLayer = comp.layers.add(footage);
            footageLayer.name = "SOURCE FOOTAGE - " + footage.name;
            footageLayer.startTime = 0;
            footageLayer.inPoint = 0;
            footageLayer.outPoint = compDuration;
            var fitScale = Math.max(compWidth / footage.width, compHeight / footage.height) * 100;
            footageLayer.property("Transform").property("Scale").setValue([fitScale, fitScale]);
            footageLayer.property("Transform").property("Position").setValue([compWidth / 2, compHeight / 2]);
        }

        for (var i = 0; i < cues.length; i++) {
            var cue = cues[i];
            var layer = comp.layers.addText(cue.text);
            layer.name = "Subtitle " + ("0000" + (i + 1)).slice(-4);
            layer.startTime = cue.start;
            layer.inPoint = cue.start;
            layer.outPoint = cue.end;

            var sourceText = layer.property("Source Text");
            var document = sourceText.value;
            document.text = cue.text;
            document.fontSize = fontSize;
            document.justification = ParagraphJustification.CENTER_JUSTIFY;
            try { document.direction = ParagraphDirection.DIRECTION_RIGHT_TO_LEFT; } catch (rtlError) {}
            try { document.digitSet = DigitSet.FARSI_DIGITS; } catch (digitError) {}
            try { document.composerEngine = ComposerEngine.UNIVERSAL_TYPE_ENGINE; } catch (composerError) {}
            document.fillColor = [1, 1, 1];
            document.applyFill = true;
            document.applyStroke = true;
            document.strokeColor = [0, 0, 0];
            document.strokeWidth = 2.5;
            document.boxText = true;
            document.boxTextSize = [compWidth - 160, 180];
            document.autoLeading = false;
            document.leading = fontSize * 1.35;
            try { document.font = preferredFont; } catch (fontError) {
                throw new Error("Required font '" + preferredFont + "' is unavailable. Install the bundled DanaFaNum font in Windows, then restart After Effects.");
            }
            sourceText.setValue(document);

            var transform = layer.property("Transform");
            transform.property("Position").setValue([80, compHeight - 245]);
            var opacity = transform.property("Opacity");
            var fade = Math.min(0.12, (cue.end - cue.start) / 3);
            opacity.setValueAtTime(cue.start, 0);
            opacity.setValueAtTime(cue.start + fade, 100);
            opacity.setValueAtTime(cue.end - fade, 100);
            opacity.setValueAtTime(cue.end, 0);
            layer.label = 9;
        }

        app.project.save(projectFile);
        if (!projectFile.exists || projectFile.length <= 0) {
            throw new Error("After Effects did not create a verifiable project file.");
        }
        alert("After Effects subtitle project created.\nEditable text layers: " + cues.length +
              "\n\n" + projectFile.fsName +
              "\n\nCheck Persian RTL shaping, font, line breaks, and subtitle placement.");
    } catch (error) {
        alert("After Effects project generation failed:\n" + error.toString());
    } finally {
        app.endUndoGroup();
    }
}());
