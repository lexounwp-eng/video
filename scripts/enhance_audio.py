#!/usr/bin/env python3
"""Denoise source speech with the project-local DeepFilterNet3 checkpoint."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def validate_model_directory(path: Path) -> None:
    config = path / "config.ini"
    checkpoint = path / "checkpoints" / "model_120.ckpt.best"
    if not config.is_file() or not checkpoint.is_file():
        raise FileNotFoundError(
            f"DeepFilterNet3 model is incomplete: expected {config} and {checkpoint}"
        )


def has_audio_stream(source: Path, ffprobe: str) -> bool:
    result = subprocess.run(
        [ffprobe, "-v", "error", "-select_streams", "a:0",
         "-show_entries", "stream=index", "-of", "csv=p=0", str(source)],
        capture_output=True, text=True, encoding="utf-8",
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Could not inspect source audio streams.")
    return bool(result.stdout.strip())


def enhance_audio(source: Path, output: Path, model_dir: Path) -> dict:
    validate_model_directory(model_dir)
    try:
        from df.enhance import enhance, init_df
        from df.io import load_audio
        import soundfile as sf
    except ImportError as exc:
        raise RuntimeError(
            "DeepFilterNet Python runtime is missing. Install deepfilternet and soundfile "
            "in tools/python310 before enabling model denoising."
        ) from exc

    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise RuntimeError("FFmpeg and ffprobe are required for DeepFilterNet audio enhancement.")
    if not has_audio_stream(source, ffprobe):
        raise RuntimeError("Source video has no audio stream.")

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="deepfilternet-", dir=str(output.parent)) as temp_dir:
        wav_path = Path(temp_dir) / "source_voice.wav"
        command = [
            ffmpeg, "-hide_banner", "-y", "-i", str(source), "-vn",
            "-ac", "1", "-ar", "48000", "-c:a", "pcm_f32le", str(wav_path),
        ]
        extracted = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
        if extracted.returncode:
            raise RuntimeError(extracted.stderr[-3000:] or "Could not extract source audio.")

        model, state, _, epoch = init_df(
            model_base_dir=str(model_dir),
            post_filter=False,
            log_level="ERROR",
            log_file=None,
            config_allow_defaults=True,
            epoch="best",
        )
        audio, metadata = load_audio(str(wav_path), state.sr(), "cpu")
        enhanced = enhance(model, state, audio, pad=True, atten_lim_db=12)
        samples = enhanced.detach().to("cpu").numpy()
        if samples.ndim == 2:
            samples = samples.T
        output.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(output), samples, int(metadata.sample_rate), subtype="PCM_16")
        return {
            "source": str(source), "output": str(output), "model": "DeepFilterNet3",
            "model_directory": str(model_dir), "checkpoint_epoch": epoch,
            "sample_rate": int(metadata.sample_rate), "samples": int(samples.shape[0]),
            "attenuation_limit_db": 12, "post_filter": False,
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model-dir", type=Path)
    args = parser.parse_args()
    workspace = Path(__file__).resolve().parents[1]
    source = args.input.resolve()
    output = args.output.resolve()
    model_dir = (args.model_dir or workspace / "models" / "audio" / "DeepFilterNet3").resolve()
    if not source.is_file():
        print(f"Source video not found: {source}", file=sys.stderr)
        return 2
    if source == output:
        print("Enhanced audio output must not overwrite the source video.", file=sys.stderr)
        return 2
    try:
        report = enhance_audio(source, output, model_dir)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        if "runtime is missing" in str(exc):
            return 3
        if "no audio stream" in str(exc):
            return 4
        return 2
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    report_path = output.with_suffix(".json")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"DeepFilterNet3 speech enhancement complete: {output}")
    print(f"Report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
