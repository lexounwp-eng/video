"""Frame-accurate source-frame lookup for the desktop timeline preview."""

from fractions import Fraction


def resolve_preview_frame(project: dict, clip_id: str, offset_frames: int) -> dict:
    """Resolve a clip-relative frame to its source/timeline positions and exact time."""
    if not isinstance(project, dict) or project.get("schema") != "kaveh-video-timeline":
        raise ValueError("Unsupported timeline project.")
    if project.get("schema_version") != 1:
        raise ValueError("Unsupported timeline schema version.")
    settings = project.get("project")
    if not isinstance(settings, dict):
        raise ValueError("Timeline project metadata is missing.")
    duration = settings.get("duration_frames")
    rate = settings.get("frame_rate")
    if isinstance(duration, bool) or not isinstance(duration, int) or duration <= 0:
        raise ValueError("Timeline duration is invalid.")
    if not isinstance(rate, dict):
        raise ValueError("Timeline frame rate is missing.")
    numerator, denominator = rate.get("numerator"), rate.get("denominator")
    if (isinstance(numerator, bool) or not isinstance(numerator, int)
            or isinstance(denominator, bool) or not isinstance(denominator, int)
            or numerator <= 0 or denominator <= 0):
        raise ValueError("Timeline frame rate is invalid.")
    tracks = project.get("tracks")
    if not isinstance(tracks, list):
        raise ValueError("Timeline tracks are invalid.")
    video_track = next((track for track in tracks
                        if isinstance(track, dict) and track.get("id") == "V1"), None)
    if not isinstance(video_track, dict) or not isinstance(video_track.get("clips"), list):
        raise ValueError("Video track V1 is missing.")
    matches = [clip for clip in video_track["clips"]
               if isinstance(clip, dict) and clip.get("id") == clip_id]
    if len(matches) != 1:
        raise ValueError("Selected video clip is missing or duplicated.")
    clip = matches[0]
    source_start, source_end = clip.get("source_in_frame"), clip.get("source_out_frame")
    timeline_start, timeline_end = clip.get("timeline_in_frame"), clip.get("timeline_out_frame")
    values = (source_start, source_end, timeline_start, timeline_end)
    if any(isinstance(value, bool) or not isinstance(value, int) for value in values):
        raise ValueError("Selected clip frame ranges are invalid.")
    length = source_end - source_start
    if (source_start < 0 or source_end > duration or length <= 0
            or timeline_start < 0 or timeline_end <= timeline_start
            or timeline_end > duration
            or timeline_end - timeline_start != length
            or clip.get("duration_frames") != length):
        raise ValueError("Selected clip frame ranges are inconsistent.")
    if (isinstance(offset_frames, bool) or not isinstance(offset_frames, int)
            or offset_frames < 0 or offset_frames >= length):
        raise ValueError("Preview frame offset is outside the selected clip.")
    source_frame = source_start + offset_frames
    timeline_frame = timeline_start + offset_frames
    return {
        "source_frame": source_frame,
        "timeline_frame": timeline_frame,
        "timestamp_seconds": Fraction(source_frame * denominator, numerator),
        "frame_rate": Fraction(numerator, denominator),
        "clip_duration_frames": length,
    }



def resolve_preview_clip(project: dict, clip_id: str) -> dict:
    """Return exact source start and duration for a clip-level playback proxy."""
    first_frame = resolve_preview_frame(project, clip_id, 0)
    video_track = next(track for track in project["tracks"]
                       if isinstance(track, dict) and track.get("id") == "V1")
    clip = next(item for item in video_track["clips"]
                if isinstance(item, dict) and item.get("id") == clip_id)
    source_start = clip["source_in_frame"]
    duration_frames = clip["source_out_frame"] - source_start
    rate = first_frame["frame_rate"]
    return {
        "source_start_frame": source_start,
        "duration_frames": duration_frames,
        "source_start_seconds": Fraction(source_start, 1) / rate,
        "duration_seconds": Fraction(duration_frames, 1) / rate,
        "frame_rate": rate,
    }



def build_preview_proxy_arguments(source: str, output: str, start_seconds: Fraction,
                                  duration_seconds: Fraction) -> list[str]:
    """Build a low-resolution clip proxy while retaining optional source audio."""
    if not source or not output:
        raise ValueError("Preview source and output paths are required.")
    start = Fraction(start_seconds)
    duration = Fraction(duration_seconds)
    if start < 0 or duration <= 0:
        raise ValueError("Preview proxy timing must be non-negative with positive duration.")
    return [
        "-hide_banner", "-loglevel", "error",
        "-ss", f"{float(start):.9f}",
        "-i", source,
        "-t", f"{float(duration):.9f}",
        "-map", "0:v:0",
        "-map", "0:a:0?",
        "-vf", "scale=960:540:force_original_aspect_ratio=decrease,pad=960:540:(ow-iw)/2:(oh-ih)/2",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart",
        "-y", output,
    ]


def resolve_preview_sequence(project: dict) -> dict:
    """Resolve a continuous V1 sequence and its exactly linked A1 source-audio clips."""
    if not isinstance(project, dict) or project.get("schema") != "kaveh-video-timeline":
        raise ValueError("Unsupported timeline project.")
    if project.get("schema_version") != 1:
        raise ValueError("Unsupported timeline schema version.")
    settings = project.get("project")
    if not isinstance(settings, dict):
        raise ValueError("Timeline project metadata is missing.")
    duration = settings.get("duration_frames")
    rate = settings.get("frame_rate")
    if isinstance(duration, bool) or not isinstance(duration, int) or duration <= 0:
        raise ValueError("Timeline duration is invalid.")
    if not isinstance(rate, dict):
        raise ValueError("Timeline frame rate is missing.")
    numerator, denominator = rate.get("numerator"), rate.get("denominator")
    if (isinstance(numerator, bool) or not isinstance(numerator, int)
            or isinstance(denominator, bool) or not isinstance(denominator, int)
            or numerator <= 0 or denominator <= 0):
        raise ValueError("Timeline frame rate is invalid.")
    frame_rate = Fraction(numerator, denominator)
    sources = project.get("sources")
    tracks = project.get("tracks")
    if not isinstance(sources, list) or not isinstance(tracks, list):
        raise ValueError("Timeline sources or tracks are invalid.")
    source_by_id = {}
    for source in sources:
        if not isinstance(source, dict) or not isinstance(source.get("id"), str):
            raise ValueError("Timeline source entry is invalid.")
        if source["id"] in source_by_id:
            raise ValueError("Timeline source IDs must be unique.")
        if source.get("kind") not in ("video", "audio") or not isinstance(source.get("path"), str) or not source["path"]:
            raise ValueError("Timeline preview requires valid video and audio source paths.")
        source_by_id[source["id"]] = source
    tracks_by_id = {}
    for track in tracks:
        if not isinstance(track, dict) or not isinstance(track.get("id"), str):
            raise ValueError("Timeline track entry is invalid.")
        if track["id"] in tracks_by_id:
            raise ValueError("Timeline track IDs must be unique.")
        tracks_by_id[track["id"]] = track
    video_track = tracks_by_id.get("V1")
    audio_track = tracks_by_id.get("A1")
    if not isinstance(video_track, dict) or not isinstance(video_track.get("clips"), list):
        raise ValueError("Video track V1 is missing.")
    video_clips = video_track["clips"]
    if not video_clips or any(not isinstance(clip, dict) for clip in video_clips):
        raise ValueError("Video track V1 contains no valid clips.")
    ordered = sorted(video_clips, key=lambda clip: clip.get("timeline_in_frame", -1))
    seen_ids = set()
    cursor = 0
    segments = []
    for clip in ordered:
        clip_id = clip.get("id")
        source_ref = clip.get("source_ref")
        source_start, source_end = clip.get("source_in_frame"), clip.get("source_out_frame")
        timeline_start = clip.get("timeline_in_frame")
        timeline_end = clip.get("timeline_out_frame")
        values = (source_start, source_end, timeline_start, timeline_end)
        if (not isinstance(clip_id, str) or not clip_id or clip_id in seen_ids
                or any(isinstance(value, bool) or not isinstance(value, int) for value in values)
                or source_start < 0 or source_end <= source_start
                or timeline_start != cursor or timeline_end - timeline_start != source_end - source_start
                or timeline_end > duration or clip.get("duration_frames") != source_end - source_start
                or source_ref not in source_by_id):
            raise ValueError("V1 clips must have unique IDs, valid sources, and continuous frame-accurate ranges.")
        seen_ids.add(clip_id)
        source = source_by_id[source_ref]
        if source.get("kind") != "video":
            raise ValueError("V1 clips must reference video sources.")
        segments.append({
            "clip_id": clip_id,
            "source_ref": source_ref,
            "source_path": source["path"],
            "source_in_frame": source_start,
            "source_out_frame": source_end,
            "timeline_in_frame": timeline_start,
            "timeline_out_frame": timeline_end,
            "duration_frames": source_end - source_start,
            "source_start_seconds": Fraction(source_start, 1) / frame_rate,
            "duration_seconds": Fraction(source_end - source_start, 1) / frame_rate,
        })
        cursor = timeline_end
    if cursor != duration:
        raise ValueError("V1 must cover the complete project duration without gaps.")
    audio_clips = audio_track.get("clips", []) if isinstance(audio_track, dict) else []
    if not isinstance(audio_clips, list):
        raise ValueError("A1 audio clips are invalid.")
    audio_by_video = {}
    for audio in audio_clips:
        if not isinstance(audio, dict):
            raise ValueError("A1 contains an invalid audio clip.")
        linked = audio.get("linked_video_id")
        if linked not in seen_ids or linked in audio_by_video:
            raise ValueError("A1 must contain at most one valid audio link per V1 clip.")
        audio_by_video[linked] = audio
    if audio_by_video and set(audio_by_video) != seen_ids:
        raise ValueError("A1 must cover every V1 clip when original audio is present.")
    for segment in segments:
        audio = audio_by_video.get(segment["clip_id"])
        if audio is not None:
            for key in ("source_ref", "source_in_frame", "source_out_frame",
                        "timeline_in_frame", "timeline_out_frame", "duration_frames"):
                if audio.get(key) != (segment["source_ref"] if key == "source_ref"
                                      else segment[key]):
                    raise ValueError("A1 audio clip is not frame-aligned with its linked V1 clip.")
            segment["has_audio"] = True
            segment["gain_db"] = audio.get("gain_db", 0.0)
            segment["fade_in_frames"] = audio.get("fade_in_frames", 0)
            segment["fade_out_frames"] = audio.get("fade_out_frames", 0)
        else:
            segment["has_audio"] = False
            segment["gain_db"] = 0.0
            segment["fade_in_frames"] = 0
            segment["fade_out_frames"] = 0
    audio_track = {"frame_rate": frame_rate, "duration_frames": duration, "clips": []}
    try:
        from timeline_audio import resolve_audio_track
        audio_track = resolve_audio_track(project)
    except ImportError:
        pass
    return {
        "frame_rate": frame_rate,
        "duration_frames": duration,
        "duration_seconds": Fraction(duration, 1) / frame_rate,
        "segments": segments,
        "has_audio": bool(audio_by_video),
        "audio_track": audio_track,
    }


def build_sequence_proxy_arguments(sequence: dict, output: str) -> list[str]:
    """Build a frame-accurate sequence proxy with original audio and independent A2 clips."""
    if not isinstance(sequence, dict) or not isinstance(sequence.get("segments"), list):
        raise ValueError("Resolved preview sequence is invalid.")
    segments = sequence["segments"]
    if not segments:
        raise ValueError("Preview sequence has no video segments.")
    frame_rate = Fraction(sequence.get("frame_rate", 0))
    if frame_rate <= 0 or not output:
        raise ValueError("Preview sequence frame rate and output are required.")
    audio_track = sequence.get("audio_track") or {
        "frame_rate": frame_rate, "duration_frames": sequence.get("duration_frames"), "clips": []
    }
    a2_clips = [clip for clip in audio_track.get("clips", [])
                if clip.get("enabled", True) and not clip.get("muted", False)]
    has_a1 = bool(sequence.get("has_audio"))
    has_audio = has_a1 or bool(a2_clips)
    sources = []
    source_indexes = {}

    def register_source(path: str) -> int:
        if not isinstance(path, str) or not path:
            raise ValueError("Preview source path is invalid.")
        if path not in source_indexes:
            source_indexes[path] = len(sources)
            sources.append(path)
        return source_indexes[path]

    for segment in segments:
        register_source(segment.get("source_path"))
        start = Fraction(segment.get("source_start_seconds", 0))
        duration = Fraction(segment.get("duration_seconds", 0))
        if start < 0 or duration <= 0:
            raise ValueError("Preview segment timing is invalid.")
        for key in ("gain_db", "fade_in_frames", "fade_out_frames"):
            value = segment.get(key, 0)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError("Preview audio settings are invalid.")
        if segment.get("fade_in_frames", 0) < 0 or segment.get("fade_out_frames", 0) < 0:
            raise ValueError("Preview audio fades cannot be negative.")
    for clip in a2_clips:
        register_source(clip.get("source_path"))

    args = ["-hide_banner", "-loglevel", "error"]
    for path in sources:
        args.extend(["-i", path])
    filters = []
    concat_inputs = []
    fps_value = f"{frame_rate.numerator}/{frame_rate.denominator}"
    for index, segment in enumerate(segments):
        source_index = source_indexes[segment["source_path"]]
        start = Fraction(segment["source_start_seconds"])
        duration = Fraction(segment["duration_seconds"])
        end = start + duration
        video_label = f"v{index}"
        filters.append(
            f"[{source_index}:v:0]trim=start={float(start):.9f}:end={float(end):.9f},"
            f"setpts=PTS-STARTPTS,fps={fps_value},"
            "scale=960:540:force_original_aspect_ratio=decrease,"
            "pad=960:540:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p"
            f"[{video_label}]"
        )
        concat_inputs.append(f"[{video_label}]")
        if has_audio:
            audio_label = f"a{index}"
            if segment.get("has_audio"):
                audio_filter = (
                    f"[{source_index}:a:0]atrim=start={float(start):.9f}:end={float(end):.9f},"
                    "asetpts=PTS-STARTPTS"
                )
                gain = float(segment.get("gain_db", 0.0))
                if gain:
                    audio_filter += f",volume={gain:.6f}dB"
                fade_in = int(segment.get("fade_in_frames", 0))
                fade_out = int(segment.get("fade_out_frames", 0))
                if fade_in:
                    audio_filter += f",afade=t=in:st=0:d={float(Fraction(fade_in, 1) / frame_rate):.9f}"
                if fade_out:
                    fade_start = max(0.0, float(duration - Fraction(fade_out, 1) / frame_rate))
                    audio_filter += f",afade=t=out:st={fade_start:.9f}:d={float(Fraction(fade_out, 1) / frame_rate):.9f}"
                filters.append(audio_filter + f"[{audio_label}]")
            else:
                filters.append(
                    f"anullsrc=r=48000:cl=stereo,atrim=duration={float(duration):.9f}"
                    f"[{audio_label}]"
                )
            concat_inputs.append(f"[{audio_label}]")
    if has_audio:
        filters.append(
            "".join(concat_inputs) + f"concat=n={len(segments)}:v=1:a=1[outv][outa]"
        )
    else:
        filters.append(
            "".join(concat_inputs) + f"concat=n={len(segments)}:v=1:a=0[outv]"
        )

    if a2_clips:
        from timeline_audio import build_audio_track_filters
        a2_filters, a2_output = build_audio_track_filters(
            audio_track, source_indexes, speech_label="outa" if has_a1 else None
        )
        if a2_filters:
            filters.append(a2_filters)
        if a2_output:
            if has_a1:
                filters.append("[outa][a2mix]amix=inputs=2:duration=first:dropout_transition=0,alimiter=limit=0.95[mixed_audio]")
            else:
                total_duration = Fraction(audio_track["duration_frames"], 1) / frame_rate
                filters.append(
                    f"[a2mix]apad=whole_dur={float(total_duration):.9f},"
                    f"atrim=duration={float(total_duration):.9f}[mixed_audio]"
                )
            audio_output = "[mixed_audio]"
        else:
            audio_output = "[outa]" if has_a1 else None
    else:
        audio_output = "[outa]" if has_a1 else None

    args.extend(["-filter_complex", ";".join(filters), "-map", "[outv]"])
    if audio_output:
        args.extend(["-map", audio_output, "-c:a", "aac", "-b:a", "160k"])
    else:
        args.append("-an")
    args.extend([
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-y", output,
    ])
    return args
