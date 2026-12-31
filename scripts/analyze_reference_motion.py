#!/usr/bin/env python3
"""Analyze visual motion, cuts, on-screen text animation, and audio in every reference video."""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
from pathlib import Path
from typing import Any

VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".mxf", ".avi", ".mkv", ".webm", ".mpg", ".mpeg"}


def run_json(command: list[str]) -> dict[str, Any]:
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Media probe failed.")
    return json.loads(result.stdout)


def probe_video(path: Path, ffprobe: str) -> dict[str, Any]:
    data = run_json([ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)])
    video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    if not video:
        raise ValueError(f"No video stream: {path.name}")
    audio = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    return {
        "file": path.name,
        "duration_seconds": float(data.get("format", {}).get("duration", 0) or 0),
        "width": int(video.get("width", 0)),
        "height": int(video.get("height", 0)),
        "fps": _fraction(video.get("avg_frame_rate", "0/1")),
        "video_codec": video.get("codec_name"),
        "audio_present": audio is not None,
        "audio_codec": audio.get("codec_name") if audio else None,
    }


def _fraction(value: str) -> float:
    try:
        numerator, denominator = value.split("/", 1)
        return float(numerator) / float(denominator) if float(denominator) else 0.0
    except (ValueError, ZeroDivisionError, AttributeError):
        return 0.0


def _safe_mean(values: list[float]) -> float:
    return round(sum(values) / len(values), 4) if values else 0.0


def group_ocr_words(data: dict[str, Any], frame_width: int, frame_height: int) -> list[dict[str, Any]]:
    """Combine Tesseract word boxes into line-level geometry for reliable text placement."""
    grouped: dict[tuple[int, int, int], list[dict[str, Any]]] = {}
    texts = data.get("text", [])
    for index, raw_text in enumerate(texts):
        text = str(raw_text).strip()
        raw_confidence = data.get("conf", [])[index] if index < len(data.get("conf", [])) else -1
        try:
            confidence = float(raw_confidence)
        except (TypeError, ValueError):
            confidence = -1.0
        if not text or confidence < 35:
            continue
        def number(field: str, default: int = 0) -> int:
            values = data.get(field, [])
            try:
                return int(values[index])
            except (IndexError, TypeError, ValueError):
                return default
        key = (number("block_num", index), number("par_num"), number("line_num"))
        grouped.setdefault(key, []).append({
            "text": text[:100],
            "confidence": confidence,
            "left": number("left"),
            "top": number("top"),
            "width": max(0, number("width")),
            "height": max(0, number("height")),
        })

    boxes = []
    for words in grouped.values():
        left = min(word["left"] for word in words)
        top = min(word["top"] for word in words)
        right = max(word["left"] + word["width"] for word in words)
        bottom = max(word["top"] + word["height"] for word in words)
        if right <= left or bottom <= top:
            continue
        boxes.append({
            "text": " ".join(word["text"] for word in words)[:100],
            "confidence": round(_safe_mean([word["confidence"] for word in words]), 1),
            "x": left, "y": top, "width": right - left, "height": bottom - top,
            "frame_width": max(1, frame_width), "frame_height": max(1, frame_height),
        })
    return boxes


def estimate_text_color(frame: Any, box: dict[str, Any]) -> str | None:
    """Estimate glyph fill color against the local border background; return only clear contrasts."""
    import math
    from statistics import median

    x, y = int(box["x"]), int(box["y"])
    width, height = int(box["width"]), int(box["height"])
    if width < 4 or height < 4:
        return None
    y0, x0 = max(0, y), max(0, x)
    crop = [list(frame[row][x0:x0 + width]) for row in range(y0, y0 + height)]
    if len(crop) < 3 or not crop or len(crop[0]) < 3:
        return None

    border = list(crop[0]) + list(crop[-1])
    border.extend(row[0] for row in crop)
    border.extend(row[-1] for row in crop)
    background = [median(float(pixel[channel]) for pixel in border) for channel in range(3)]
    distances = [
        (math.sqrt(sum((float(pixel[channel]) - background[channel]) ** 2
                       for channel in range(3))), pixel)
        for row in crop for pixel in row
    ]
    ordered = sorted(distance for distance, _ in distances)
    threshold = max(22.0, ordered[min(len(ordered) - 1, int((len(ordered) - 1) * 0.82))])
    glyph_pixels = [pixel for distance, pixel in distances if distance >= threshold]
    if len(glyph_pixels) < max(6, int(len(crop) * len(crop[0]) * 0.015)):
        return None

    color = [median(float(pixel[channel]) for pixel in glyph_pixels) for channel in range(3)]
    bg_luma = 0.114 * background[0] + 0.587 * background[1] + 0.299 * background[2]
    fg_luma = 0.114 * color[0] + 0.587 * color[1] + 0.299 * color[2]
    if abs(fg_luma - bg_luma) < 55:
        return None
    rgb = [int(round(value)) for value in color[::-1]]
    return "#" + "".join(f"{value:02X}" for value in rgb)


def analyze_visual(path: Path, sample_fps: float = 3.0, max_samples: int = 900) -> dict[str, Any]:
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        raise RuntimeError("OpenCV and NumPy are required for visual motion analysis.") from exc

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise RuntimeError(f"OpenCV could not open {path.name}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    duration = total_frames / fps if fps else 0.0
    interval = max(1, int(round(fps / max(sample_fps, 0.2))))
    estimated = math.ceil(total_frames / interval) if total_frames else 0
    if estimated > max_samples:
        interval = max(interval, math.ceil(total_frames / max_samples))

    prev_gray = None
    prev_hist = None
    frame_index = 0
    sampled = 0
    flow_means: list[float] = []
    cut_times: list[float] = []
    brightness: list[float] = []
    contrast: list[float] = []
    text_observations: list[dict[str, Any]] = []
    ocr_available = False
    try:
        import pytesseract
        ocr_available = True
    except ImportError:
        pytesseract = None

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if frame_index % interval == 0:
            height, width = frame.shape[:2]
            scale = min(1.0, 640.0 / max(width, height))
            small = cv2.resize(frame, (max(1, int(width * scale)), max(1, int(height * scale))))
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
            hist = cv2.calcHist([hsv], [0, 1], None, [32, 32], [0, 180, 0, 256])
            cv2.normalize(hist, hist)
            if prev_gray is not None:
                flow = cv2.calcOpticalFlowFarneback(prev_gray, gray, None, 0.5, 3, 15, 3, 5, 1.2, 0)
                magnitude, _ = cv2.cartToPolar(flow[..., 0], flow[..., 1])
                flow_means.append(float(np.mean(magnitude)))
                distance = cv2.compareHist(prev_hist, hist, cv2.HISTCMP_BHATTACHARYYA)
                if distance >= 0.48:
                    cut_times.append(round(frame_index / fps, 3))
            brightness.append(float(np.mean(gray)))
            contrast.append(float(np.std(gray)))

            if ocr_available and sampled % max(1, round(sample_fps * 1.2)) == 0:
                try:
                    data = pytesseract.image_to_data(
                        gray, lang="fas+eng", output_type=pytesseract.Output.DICT,
                        config="--psm 11"
                    )
                    boxes = group_ocr_words(data, int(gray.shape[1]), int(gray.shape[0]))
                    for box in boxes:
                        box["text_color"] = estimate_text_color(small, box)
                    if boxes:
                        text_observations.append({"time_seconds": round(frame_index / fps, 3), "boxes": boxes})
                except Exception:
                    pass

            prev_gray, prev_hist = gray, hist
            sampled += 1
        frame_index += 1
    cap.release()

    # Track recurring text boxes by normalized position to estimate entrances and vertical travel.
    tracks: list[dict[str, Any]] = []
    for observation in text_observations:
        for box in observation["boxes"]:
            fw, fh = max(1, box["frame_width"]), max(1, box["frame_height"])
            cx = (box["x"] + box["width"] / 2) / fw
            cy = (box["y"] + box["height"] / 2) / fh
            match = next((track for track in reversed(tracks)
                          if observation["time_seconds"] - track["last_time"] <= 1.6
                          and abs(cx - track["last_x"]) < 0.18
                          and abs(cy - track["last_y"]) < 0.24), None)
            if match is None:
                tracks.append({
                    "first_seen_seconds": observation["time_seconds"],
                    "last_seen_seconds": observation["time_seconds"],
                    "last_time": observation["time_seconds"],
                    "first_x": round(cx, 3), "first_y": round(cy, 3),
                    "last_x": round(cx, 3), "last_y": round(cy, 3),
                    "width_ratio": round(box["width"] / fw, 4),
                    "height_ratio": round(box["height"] / fh, 4),
                    "average_ocr_confidence": round(box["confidence"], 1),
                    "text_color_samples": [box["text_color"]] if box.get("text_color") else [],
                    "samples": 1, "text_examples": [box["text"]],
                })
            else:
                match["last_time"] = observation["time_seconds"]
                match["last_x"], match["last_y"] = cx, cy
                match["last_seen_seconds"] = observation["time_seconds"]
                sample_count = match["samples"]
                match["width_ratio"] = round(
                    (match["width_ratio"] * sample_count + box["width"] / fw) / (sample_count + 1), 4
                )
                match["height_ratio"] = round(
                    (match["height_ratio"] * sample_count + box["height"] / fh) / (sample_count + 1), 4
                )
                match["average_ocr_confidence"] = round(
                    (match["average_ocr_confidence"] * sample_count + box["confidence"]) / (sample_count + 1), 1
                )
                if box.get("text_color") and len(match["text_color_samples"]) < 12:
                    match["text_color_samples"].append(box["text_color"])
                match["samples"] += 1
                if box["text"] not in match["text_examples"] and len(match["text_examples"]) < 4:
                    match["text_examples"].append(box["text"])
            if match is not None:
                match["last_time"] = observation["time_seconds"]

    for track in tracks:
        track["vertical_delta"] = round(track["last_y"] - track["first_y"], 3)
        if len(track["text_color_samples"]) >= 2:
            colors = [tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
                      for color in track["text_color_samples"]]
            median = [int(round(_safe_mean([color[channel] for color in colors])))
                      for channel in range(3)]
            spread = max(
                max(color[channel] for color in colors) - min(color[channel] for color in colors)
                for channel in range(3)
            )
            if spread <= 65:
                track["text_color"] = "#" + "".join(f"{value:02X}" for value in median)
        track.pop("text_color_samples", None)
        track["estimated_motion"] = (
            "moves_up" if track["vertical_delta"] < -0.035 else
            "moves_down" if track["vertical_delta"] > 0.035 else "mostly_static"
        )
        track.pop("last_time", None)

    return {
        "sample_count": sampled,
        "sampling_interval_seconds": round(interval / fps, 3) if fps else None,
        "estimated_cut_times_seconds": cut_times,
        "estimated_cut_count": len(cut_times),
        "estimated_cuts_per_minute": round(len(cut_times) / (duration / 60), 3) if duration else 0,
        "average_optical_flow_magnitude": _safe_mean(flow_means),
        "average_brightness": _safe_mean(brightness),
        "average_contrast": _safe_mean(contrast),
        "ocr_available": ocr_available,
        "on_screen_text_observations": text_observations,
        "text_motion_tracks": tracks,
        "limitations": [
            "OCR depends on the local Tesseract installation and Persian language data.",
            "Text-motion tracks are estimates; animated typography should be visually reviewed.",
            "Optical flow measures overall frame motion and cannot by itself distinguish camera motion from subject motion.",
        ],
    }


def analyze_audio(path: Path, ffmpeg: str, duration: float) -> dict[str, Any]:
    command = [ffmpeg, "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "8000",
               "-f", "s16le", "-"]
    result = subprocess.run(command, capture_output=True, check=False)
    if result.returncode:
        return {"available": False, "reason": "Audio stream could not be decoded."}
    try:
        import numpy as np
        samples = np.frombuffer(result.stdout, dtype=np.int16).astype(np.float32) / 32768.0
        if not samples.size:
            return {"available": False, "reason": "No decoded audio samples."}
        chunk = 8000 * 2
        rms = [float(np.sqrt(np.mean(np.square(samples[i:i + chunk])))) for i in range(0, len(samples), chunk) if len(samples[i:i + chunk])]
        return {
            "available": True,
            "sample_rate_hz": 8000,
            "mean_rms_by_2s": [round(value, 5) for value in rms],
            "mean_rms": round(float(np.sqrt(np.mean(np.square(samples)))), 5),
            "peak": round(float(np.max(np.abs(samples))), 5),
            "duration_seconds": round(len(samples) / 8000, 3),
            "note": "RMS profile helps locate loudness changes; it does not identify music or sound-effect classes.",
        }
    except ImportError:
        return {"available": False, "reason": "NumPy is unavailable for audio statistics."}


def analyze_reference(path: Path, ffmpeg: str, ffprobe: str, sample_fps: float) -> dict[str, Any]:
    metadata = probe_video(path, ffprobe)
    return {
        "metadata": metadata,
        "visual": analyze_visual(path, sample_fps=sample_fps),
        "audio": analyze_audio(path, ffmpeg, metadata["duration_seconds"]) if metadata["audio_present"] else {"available": False, "reason": "No audio stream."},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, help="Reference folder; defaults to project/رفرنس or project/reference")
    parser.add_argument("--video", type=Path, help="Analyze one selected reference video instead of scanning the folder")
    parser.add_argument("--output-dir", type=Path, help="Output directory; defaults to Out/Analysis/reference_motion")
    parser.add_argument("--sample-fps", type=float, default=3.0, help="Frames analyzed per second (default: 3)")
    args = parser.parse_args()
    workspace = Path(__file__).resolve().parents[1]
    folder = args.folder.resolve() if args.folder else next(
        (workspace / name for name in ("رفرنس", "reference") if (workspace / name).is_dir()),
        workspace / "رفرنس",
    )
    output = args.output_dir.resolve() if args.output_dir else workspace / "Out" / "Analysis" / "reference_motion"
    local_ffmpeg = workspace / "tools" / "ffmpeg" / "bin"
    ffmpeg_name = "ffmpeg.exe" if __import__("os").name == "nt" else "ffmpeg"
    ffprobe_name = "ffprobe.exe" if __import__("os").name == "nt" else "ffprobe"
    ffmpeg = str(local_ffmpeg / ffmpeg_name) if (local_ffmpeg / ffmpeg_name).is_file() else shutil.which("ffmpeg")
    ffprobe = str(local_ffmpeg / ffprobe_name) if (local_ffmpeg / ffprobe_name).is_file() else shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        print("FFmpeg/ffprobe پیدا نشد؛ پوشه tools/ffmpeg/bin یا PATH را بررسی کنید.", flush=True)
        return 2
    if args.video:
        selected_video = args.video.resolve()
        if not selected_video.is_file() or selected_video.suffix.lower() not in VIDEO_EXTENSIONS:
            print(f"Selected reference video is missing or unsupported: {selected_video}", flush=True)
            return 2
        videos = [selected_video]
    else:
        videos = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS) if folder.is_dir() else []
        if not videos:
            print(f"No reference videos found in: {folder}", flush=True)
            return 2
    output.mkdir(parents=True, exist_ok=True)
    results = []
    for index, video in enumerate(videos, start=1):
        print(f"Analyzing reference: {video.name}", flush=True)
        print("KAVEH_PROGRESS:" + json.dumps({"event": "reference_progress", "completed": index - 1, "total": len(videos), "file": video.name}, ensure_ascii=False), flush=True)
        try:
            report = analyze_reference(video, ffmpeg, ffprobe, max(0.2, min(args.sample_fps, 12.0)))
            report["status"] = "completed"
        except Exception as exc:
            report = {"metadata": {"file": video.name}, "status": "failed", "error": str(exc)}
            print(f"Reference analysis failed for {video.name}: {exc}", flush=True)
        destination = output / f"{video.stem}_motion_analysis.json"
        destination.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        results.append({"file": video.name, "status": report["status"], "report": destination.name,
                        **({"error": report["error"]} if report.get("error") else {})})
        print("KAVEH_PROGRESS:" + json.dumps({
            "event": "reference_progress", "completed": index, "total": len(videos),
            "file": video.name, "status": report["status"],
            "error": report.get("error", "")
        }, ensure_ascii=False), flush=True)
    summary = {
        "references_analyzed": len(results),
        "results": results,
        "analysis_scope": ["video metadata", "scene-cut estimates", "optical-flow motion", "OCR text positions and estimated movement", "audio loudness profile"],
        "note": "OCR and motion estimates are analysis aids, not guaranteed recognition of every animated graphic.",
    }
    (output / "references_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Reference analysis reports: {output}", flush=True)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return 0 if all(item["status"] == "completed" for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
