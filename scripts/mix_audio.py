#!/usr/bin/env python3
"""Mix local background music and timed sound effects under source audio."""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}


def finite_number(value: object, label: str) -> float:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{label} must be a finite number.")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{label} must be a finite number.") from exc
    if not math.isfinite(number):
        raise ValueError(f"{label} must be a finite number.")
    return number


def probe_source(path: Path) -> tuple[float, bool]:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type", "-of", "json", str(path)],
        capture_output=True, text=True, encoding="utf-8",
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "ffprobe failed.")
    payload = json.loads(result.stdout)
    duration = finite_number(payload.get("format", {}).get("duration"), "Source duration")
    if duration <= 0:
        raise ValueError("Source duration must be positive.")
    streams = payload.get("streams", [])
    if not isinstance(streams, list):
        streams = []
    has_audio = any(isinstance(item, dict) and item.get("codec_type") == "audio" for item in streams)
    return duration, has_audio


def discover_music(workspace: Path, explicit: Path | None = None) -> Path | None:
    if explicit is not None:
        path = explicit.resolve()
        if not path.is_file() or path.suffix.lower() not in AUDIO_EXTENSIONS:
            raise ValueError(f"Music file is missing or unsupported: {path}")
        return path
    folder = workspace / "assets" / "audio" / "music" / "selected"
    if not folder.is_dir():
        return None
    files = sorted(path.resolve() for path in folder.iterdir()
                   if path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS)
    if len(files) > 1:
        raise ValueError(
            "Place only one music file in assets/audio/music/selected, "
            "or select one explicitly with --music."
        )
    return files[0] if files else None


def load_effects(config_path: Path | None, workspace: Path, duration: float) -> list[dict]:
    if config_path is None:
        return []
    try:
        payload = json.loads(config_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read sound-effects config: {exc}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("effects"), list):
        raise ValueError("Sound-effects config must contain an effects list.")
    if len(payload["effects"]) > 24:
        raise ValueError("A maximum of 24 sound effects may be mixed in one render.")
    effects = []
    for index, item in enumerate(payload["effects"], start=1):
        if not isinstance(item, dict) or not isinstance(item.get("file"), str):
            raise ValueError(f"Sound effect {index} must contain a file path.")
        path = Path(item["file"])
        if not path.is_absolute():
            path = workspace / path
        path = path.resolve()
        if not path.is_file() or path.suffix.lower() not in AUDIO_EXTENSIONS:
            raise ValueError(f"Sound effect {index} is missing or unsupported: {path}")
        start = finite_number(item.get("start"), f"Sound effect {index} start")
        gain = finite_number(item.get("gain", 0.2), f"Sound effect {index} gain")
        fade_in = finite_number(item.get("fade_in", 0.0), f"Sound effect {index} fade_in")
        clip_duration = item.get("duration")
        if clip_duration is not None:
            clip_duration = finite_number(clip_duration, f"Sound effect {index} duration")
        if start < 0 or start >= duration:
            raise ValueError(f"Sound effect {index} starts outside the source duration.")
        if not 0 <= gain <= 2 or not 0 <= fade_in <= 5:
            raise ValueError(f"Sound effect {index} gain or fade_in is outside its supported range.")
        if clip_duration is not None and (clip_duration <= 0 or clip_duration > duration - start):
            raise ValueError(f"Sound effect {index} duration exceeds the remaining source duration.")
        if clip_duration is not None and fade_in > clip_duration:
            raise ValueError(f"Sound effect {index} fade_in exceeds its duration.")
        effects.append({
            "file": path, "start": start, "gain": gain, "fade_in": fade_in,
            "duration": clip_duration, "creator": str(item.get("creator", "")),
            "source_url": str(item.get("source_url", "")), "license": str(item.get("license", "")),
            "attribution": str(item.get("attribution", "")),
        })
    return effects


def build_mix_filter(duration: float, has_source_audio: bool, music_index: int | None,
                     effects: list[dict], music_gain: float = 0.12,
                     ducking: bool = True, source_audio_index: int = 0) -> str:
    duration = finite_number(duration, "Mix duration")
    music_gain = finite_number(music_gain, "Music gain")
    if duration <= 0 or not 0 <= music_gain <= 1:
        raise ValueError("Mix duration must be positive and music gain must be between 0 and 1.")
    filters = []
    tracks = []
    if has_source_audio:
        filters.append(
            f"[{source_audio_index}:a]apad=whole_dur={duration:.3f},atrim=duration={duration:.3f},"
            "asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo[original]"
        )
        tracks.append("[original]")
    if music_index is not None:
        fade_in = min(1.2, duration / 3)
        fade_out_duration = min(1.8, duration / 3)
        fade_out_start = max(0.0, duration - fade_out_duration)
        filters.append(
            f"[{music_index}:a]atrim=duration={duration:.3f},asetpts=PTS-STARTPTS,"
            f"aformat=sample_rates=48000:channel_layouts=stereo,volume={music_gain:.4f},"
            f"afade=t=in:st=0:d={fade_in:.3f},"
            f"afade=t=out:st={fade_out_start:.3f}:d={fade_out_duration:.3f}[music]"
        )
        if has_source_audio and ducking:
            filters.append(
                "[music][original]sidechaincompress=threshold=0.025:ratio=8:"
                "attack=20:release=450[music_ducked]"
            )
            tracks.append("[music_ducked]")
        else:
            tracks.append("[music]")
    if not tracks:
        filters.append(
            f"anullsrc=r=48000:cl=stereo,atrim=duration={duration:.3f},"
            "asetpts=PTS-STARTPTS[silence]"
        )
        tracks.append("[silence]")

    for index, effect in enumerate(effects):
        input_index = effect["input_index"]
        start_ms = round(effect["start"] * 1000)
        remaining = duration - effect["start"]
        clip_duration = min(effect["duration"] or remaining, remaining)
        chain = (
            f"[{input_index}:a]atrim=duration={clip_duration:.3f},asetpts=PTS-STARTPTS,"
            "aformat=sample_rates=48000:channel_layouts=stereo,"
            f"volume={effect['gain']:.4f}"
        )
        if effect["fade_in"] > 0:
            chain += f",afade=t=in:st=0:d={effect['fade_in']:.3f}"
        chain += f",adelay=delays={start_ms}:all=1[sfx{index}]"
        filters.append(chain)
        tracks.append(f"[sfx{index}]")

    filters.append(
        f"{''.join(tracks)}amix=inputs={len(tracks)}:duration=first:dropout_transition=2,"
        "alimiter=limit=0.95[aout]"
    )
    return ";".join(filters)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--music", type=Path)
    parser.add_argument("--voice-override", type=Path,
                        help="Optional denoised voice WAV used instead of the source video's audio")
    parser.add_argument("--sfx-config", type=Path)
    parser.add_argument("--music-gain", type=float, default=0.12)
    parser.add_argument("--no-music-ducking", action="store_true")
    args = parser.parse_args()

    workspace = Path(__file__).resolve().parents[1]
    source = args.input.resolve()
    output = args.output.resolve()
    if not source.is_file():
        print(f"Source video not found: {source}", file=sys.stderr)
        return 2
    if source == output:
        print("Audio mix output must not overwrite the source video.", file=sys.stderr)
        return 2
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        print("FFmpeg and ffprobe must both be available on PATH.", file=sys.stderr)
        return 2
    try:
        duration, has_source_audio = probe_source(source)
        music = discover_music(workspace, args.music)
        voice_override = args.voice_override.resolve() if args.voice_override else None
        if voice_override is not None and not voice_override.is_file():
            raise ValueError(f"Voice override file not found: {voice_override}")
        if voice_override is not None and not has_source_audio:
            raise ValueError("A voice override was provided, but the source video has no audio stream.")
        source_audio_index = 1 if voice_override else 0
        sfx_config = args.sfx_config.resolve() if args.sfx_config else None
        if sfx_config is None:
            candidate = workspace / "assets" / "audio" / "sfx" / "sfx_config.json"
            sfx_config = candidate if candidate.is_file() else None
        effects = load_effects(sfx_config, workspace, duration)
        if music is None and not effects and voice_override is None:
            if output.exists():
                output.unlink()
            stale_report = output.with_suffix(".json")
            if stale_report.exists():
                stale_report.unlink()
            print("No selected music or sound effects found; source audio will be used unchanged.")
            return 0
        if not 0 <= args.music_gain <= 1:
            raise ValueError("Music gain must be between 0 and 1.")
        music_index = source_audio_index + 1 if music else None
        next_input = source_audio_index + 1 + (1 if music else 0)
        for effect in effects:
            effect["input_index"] = next_input
            next_input += 1
        graph = build_mix_filter(
            duration, has_source_audio, music_index, effects,
            args.music_gain, not args.no_music_ducking, source_audio_index,
        )
        command = ["ffmpeg", "-hide_banner", "-y", "-i", str(source)]
        if voice_override:
            command.extend(["-i", str(voice_override)])
        if music:
            command.extend(["-stream_loop", "-1", "-i", str(music)])
        for effect in effects:
            command.extend(["-i", str(effect["file"])])
        output.parent.mkdir(parents=True, exist_ok=True)
        command.extend([
            "-filter_complex", graph, "-map", "[aout]", "-t", f"{duration:.3f}",
            "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", str(output),
        ])
        result = subprocess.run(command)
        if result.returncode:
            print("FFmpeg audio mixing failed.", file=sys.stderr)
            return result.returncode
        music_license = {}
        if music:
            license_sidecar = music.with_suffix(music.suffix + ".license.json")
            if license_sidecar.is_file():
                music_license = json.loads(license_sidecar.read_text(encoding="utf-8-sig"))
        report = {
            "source": str(source), "duration": duration,
            "music": {
                "file": str(music) if music else None,
                "gain": args.music_gain if music else None,
                "ducking": not args.no_music_ducking if music and has_source_audio else False,
                "license_metadata": music_license,
            },
            "effects": [
                {"file": str(item["file"]), "start": item["start"], "gain": item["gain"],
                 "creator": item["creator"], "source_url": item["source_url"],
                 "license": item["license"], "attribution": item["attribution"]}
                for item in effects
            ],
            "output": str(output),
        }
        output.with_suffix(".json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        credits = []
        if str(music_license.get("license", "")).lower() == "by":
            credits.append(music_license.get("attribution") or
                           f"{music_license.get('title', 'Music')} by {music_license.get('creator', 'unknown creator')}: {music_license.get('source_url', '')}")
        for item in effects:
            if "CC BY" in item["license"].upper():
                credits.append(item["attribution"] or
                               f"{item['file'].name} by {item['creator']}: {item['source_url']}")
        credits_path = output.with_name(output.stem + "_credits.txt")
        if credits:
            credits_path.write_text("\n".join(credits) + "\n", encoding="utf-8")
        elif credits_path.exists():
            credits_path.unlink()
    except (OSError, UnicodeError, json.JSONDecodeError, RuntimeError, ValueError) as exc:
        print(f"Audio mixing failed: {exc}", file=sys.stderr)
        return 2
    print(f"Audio mix: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
