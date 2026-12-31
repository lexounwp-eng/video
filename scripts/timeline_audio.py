"""Frame-accurate validation and FFmpeg filter construction for timeline A2 audio clips."""

from __future__ import annotations

import math
from fractions import Fraction


def _integer(value: object, message: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(message)
    return value


def resolve_audio_track(project: dict) -> dict:
    """Validate A2 clips and resolve their source paths and exact frame timing."""
    if not isinstance(project, dict) or project.get("schema") != "kaveh-video-timeline":
        raise ValueError("Unsupported timeline project.")
    if project.get("schema_version") != 1:
        raise ValueError("Unsupported timeline schema version.")
    settings = project.get("project")
    if not isinstance(settings, dict):
        raise ValueError("Timeline project metadata is missing.")
    duration = _integer(settings.get("duration_frames"), "Timeline duration is invalid.")
    rate = settings.get("frame_rate")
    if duration <= 0 or not isinstance(rate, dict):
        raise ValueError("Timeline duration or frame rate is invalid.")
    numerator = _integer(rate.get("numerator"), "Timeline frame rate is invalid.")
    denominator = _integer(rate.get("denominator"), "Timeline frame rate is invalid.")
    if numerator <= 0 or denominator <= 0:
        raise ValueError("Timeline frame rate is invalid.")
    frame_rate = Fraction(numerator, denominator)
    tracks = project.get("tracks")
    sources = project.get("sources")
    if not isinstance(tracks, list) or not isinstance(sources, list):
        raise ValueError("Timeline tracks or sources are invalid.")
    audio_tracks = [item for item in tracks if isinstance(item, dict) and item.get("id") == "A2"]
    if len(audio_tracks) > 1:
        raise ValueError("Timeline contains duplicate A2 tracks.")
    clips = audio_tracks[0].get("clips", []) if audio_tracks else []
    if not isinstance(clips, list):
        raise ValueError("A2 audio clips are invalid.")
    source_map = {}
    for source in sources:
        if not isinstance(source, dict) or not isinstance(source.get("id"), str):
            raise ValueError("Timeline source entry is invalid.")
        if source["id"] in source_map:
            raise ValueError("Timeline source IDs must be unique.")
        if source.get("kind") not in ("video", "audio") or not isinstance(source.get("path"), str) or not source["path"]:
            raise ValueError("Timeline source path or media kind is invalid.")
        source_map[source["id"]] = source

    resolved = []
    seen_ids = set()
    for index, clip in enumerate(clips, 1):
        if not isinstance(clip, dict):
            raise ValueError(f"A2 clip {index} is invalid.")
        clip_id = clip.get("id")
        source_ref = clip.get("source_ref")
        if not isinstance(clip_id, str) or not clip_id or clip_id in seen_ids:
            raise ValueError("A2 clip IDs must be unique non-empty strings.")
        seen_ids.add(clip_id)
        source = source_map.get(source_ref)
        if source is None or source.get("kind") != "audio":
            raise ValueError(f"A2 clip {clip_id} must reference a valid audio source.")
        role = clip.get("role")
        if role not in ("music", "sfx"):
            raise ValueError(f"A2 clip {clip_id} has an unsupported audio role.")
        source_in = _integer(clip.get("source_in_frame"), f"A2 clip {clip_id} source in is invalid.")
        source_out = _integer(clip.get("source_out_frame"), f"A2 clip {clip_id} source out is invalid.")
        timeline_in = _integer(clip.get("timeline_in_frame"), f"A2 clip {clip_id} timeline in is invalid.")
        timeline_out = _integer(clip.get("timeline_out_frame"), f"A2 clip {clip_id} timeline out is invalid.")
        length = source_out - source_in
        if (source_in < 0 or length <= 0 or timeline_in < 0 or timeline_out <= timeline_in
                or timeline_out > duration or timeline_out - timeline_in != length):
            raise ValueError(f"A2 clip {clip_id} has invalid or inconsistent frame timing.")
        gain = clip.get("gain_db", 0.0)
        if isinstance(gain, bool) or not isinstance(gain, (int, float)) or not math.isfinite(gain) or not -60 <= gain <= 12:
            raise ValueError(f"A2 clip {clip_id} gain must be between -60 and +12 dB.")
        fade_in = _integer(clip.get("fade_in_frames", 0), f"A2 clip {clip_id} fade-in is invalid.")
        fade_out = _integer(clip.get("fade_out_frames", 0), f"A2 clip {clip_id} fade-out is invalid.")
        if fade_in < 0 or fade_out < 0 or fade_in > length or fade_out > length:
            raise ValueError(f"A2 clip {clip_id} fades cannot exceed its duration.")
        enabled = clip.get("enabled", True)
        muted = clip.get("muted", False)
        ducking = clip.get("ducking", role == "music")
        if not all(isinstance(value, bool) for value in (enabled, muted, ducking)):
            raise ValueError(f"A2 clip {clip_id} enable, mute, and ducking flags must be boolean.")
        resolved.append({
            "clip_id": clip_id, "source_ref": source_ref, "source_path": source["path"],
            "role": role, "source_in_frame": source_in, "source_out_frame": source_out,
            "timeline_in_frame": timeline_in, "timeline_out_frame": timeline_out,
            "duration_frames": length, "source_in_seconds": Fraction(source_in, 1) / frame_rate,
            "timeline_in_seconds": Fraction(timeline_in, 1) / frame_rate,
            "duration_seconds": Fraction(length, 1) / frame_rate,
            "gain_db": float(gain), "fade_in_frames": fade_in, "fade_out_frames": fade_out,
            "enabled": enabled, "muted": muted, "ducking": ducking,
        })
    resolved.sort(key=lambda item: (item["timeline_in_frame"], item["clip_id"]))
    return {"frame_rate": frame_rate, "duration_frames": duration, "clips": resolved}


def build_audio_track_filters(audio_track: dict, input_indexes: dict,
                              speech_label: str | None = None) -> tuple[str, str | None]:
    """Return FFmpeg filters and the final A2 mix label; A2 clips remain independent."""
    if not isinstance(audio_track, dict) or not isinstance(audio_track.get("clips"), list):
        raise ValueError("Resolved A2 audio track is invalid.")
    filters = []
    labels = []
    for index, clip in enumerate(audio_track["clips"]):
        if not clip.get("enabled", True) or clip.get("muted", False):
            continue
        path = clip.get("source_path")
        if path not in input_indexes:
            raise ValueError(f"A2 source input is missing for {clip.get('clip_id')}.")
        input_index = input_indexes[path]
        start = Fraction(clip["source_in_seconds"])
        duration = Fraction(clip["duration_seconds"])
        timeline_start = Fraction(clip["timeline_in_seconds"])
        gain = float(clip["gain_db"])
        fade_in = Fraction(clip["fade_in_frames"], 1) / audio_track["frame_rate"]
        fade_out = Fraction(clip["fade_out_frames"], 1) / audio_track["frame_rate"]
        label = f"a2_{index}"
        chain = (
            f"[{input_index}:a:0]atrim=start={float(start):.9f}:duration={float(duration):.9f},"
            f"asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo,"
            f"volume={gain:.6f}dB"
        )
        if fade_in:
            chain += f",afade=t=in:st=0:d={float(fade_in):.9f}"
        if fade_out:
            fade_start = max(Fraction(0), duration - fade_out)
            chain += f",afade=t=out:st={float(fade_start):.9f}:d={float(fade_out):.9f}"
        delay_ms = round(float(timeline_start) * 1000)
        chain += f",adelay=delays={delay_ms}:all=1"
        if clip.get("role") == "music" and clip.get("ducking", True) and speech_label:
            ducked = f"{label}_ducked"
            filters.append(chain + f"[{label}_raw]")
            filters.append(f"[{label}_raw][{speech_label}]sidechaincompress=threshold=0.025:ratio=8:attack=20:release=450[{ducked}]")
            labels.append(f"[{ducked}]")
        else:
            filters.append(chain + f"[{label}]")
            labels.append(f"[{label}]")
    if not labels:
        return ";".join(filters), None
    filters.append(
        "".join(labels) + f"amix=inputs={len(labels)}:duration=longest:dropout_transition=0,"
        "alimiter=limit=0.95[a2mix]"
    )
    return ";".join(filters), "[a2mix]"
