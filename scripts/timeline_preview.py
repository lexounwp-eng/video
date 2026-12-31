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
