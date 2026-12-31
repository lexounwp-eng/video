#!/usr/bin/env python3
"""Search and download openly licensed audio through the Openverse API."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API_ROOT = "https://api.openverse.org/v1"
ALLOWED_LICENSES = {"cc0", "by"}
AUDIO_EXTENSIONS = {"mp3", "wav", "ogg", "flac", "m4a", "aac"}
MAX_DOWNLOAD_BYTES = 100 * 1024 * 1024


def request_json(url: str) -> dict:
    request = urllib.request.Request(
        url, headers={"User-Agent": "AI-Video-Editing-Asset-Manager/1.0"}
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, urllib.error.URLError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Openverse API request failed: {exc}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("Openverse returned an unexpected response.")
    return payload


def search_audio(query: str, limit: int = 10) -> list[dict]:
    if not query.strip():
        raise ValueError("Search query cannot be empty.")
    if not 1 <= limit <= 20:
        raise ValueError("Search limit must be between 1 and 20.")
    params = urllib.parse.urlencode({
        "q": query.strip(),
        "license": "cc0,by",
        "page_size": limit,
        "page": 1,
        "filter_dead": "true",
        "mature": "false",
    })
    payload = request_json(f"{API_ROOT}/audio/?{params}")
    results = payload.get("results", [])
    if not isinstance(results, list):
        raise RuntimeError("Openverse returned an invalid results list.")
    return [
        item for item in results
        if isinstance(item, dict) and str(item.get("license", "")).lower() in ALLOWED_LICENSES
    ]


def safe_slug(value: str, fallback: str = "audio") -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-").lower()
    return slug[:60] or fallback


def allowed_license(value: object) -> bool:
    return isinstance(value, str) and value.lower() in ALLOWED_LICENSES


def asset_extension(detail: dict) -> str:
    filetype = str(detail.get("filetype", "")).lower().strip().lstrip(".")
    if "/" in filetype:
        filetype = filetype.split("/")[-1]
    if filetype == "mpeg":
        filetype = "mp3"
    if filetype in {"x-wav", "wave"}:
        filetype = "wav"
    if filetype not in AUDIO_EXTENSIONS:
        url = str(detail.get("url", ""))
        filetype = Path(urllib.parse.urlparse(url).path).suffix.lower().lstrip(".")
    if filetype not in AUDIO_EXTENSIONS:
        raise ValueError(f"Unsupported audio file type: {filetype or 'unknown'}")
    return filetype


def download_bytes(url: str, destination: Path) -> None:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("Openverse returned a non-HTTPS audio URL; refusing to download.")
    request = urllib.request.Request(
        url, headers={"User-Agent": "AI-Video-Editing-Asset-Manager/1.0"}
    )
    temporary = destination.with_suffix(destination.suffix + ".part")
    total = 0
    try:
        with urllib.request.urlopen(request, timeout=60) as response, temporary.open("wb") as target:
            final_url = urllib.parse.urlparse(response.geturl())
            if final_url.scheme != "https" or not final_url.hostname:
                raise ValueError("Audio download redirected to a non-HTTPS URL.")
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_DOWNLOAD_BYTES:
                    raise ValueError("Audio file exceeds the 100 MB safety limit.")
                target.write(chunk)
        if total == 0:
            raise ValueError("Openverse returned an empty audio file.")
        temporary.replace(destination)
    except Exception:
        if temporary.exists():
            temporary.unlink()
        raise


def append_sfx_config(workspace: Path, relative_file: str, detail: dict,
                      start: float, gain: float) -> None:
    config_path = workspace / "assets" / "audio" / "sfx" / "sfx_config.json"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    if config_path.is_file():
        payload = json.loads(config_path.read_text(encoding="utf-8-sig"))
    else:
        payload = {"effects": []}
    if not isinstance(payload, dict) or not isinstance(payload.get("effects"), list):
        raise ValueError("Existing sound-effects config is invalid.")
    if any(isinstance(item, dict) and item.get("file") == relative_file
           for item in payload["effects"]):
        raise ValueError("This sound effect is already listed in sfx_config.json.")
    payload["effects"].append({
        "file": relative_file,
        "start": start,
        "gain": gain,
        "fade_in": 0.05,
        "creator": str(detail.get("creator", "")),
        "source_url": str(detail.get("foreign_landing_url", "")),
        "license": f"CC {str(detail.get('license', '')).upper()} {detail.get('license_version', '')}".strip(),
        "attribution": str(detail.get("attribution", "")),
    })
    config_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def download_audio(asset_id: str, kind: str, workspace: Path, confirm_license: bool,
                   select: bool = False, start: float | None = None,
                   gain: float = 0.2) -> Path:
    if not confirm_license:
        raise ValueError(
            "Review the original source page and license first, then rerun with --confirm-license."
        )
    if kind not in {"music", "sfx"}:
        raise ValueError("Asset kind must be music or sfx.")
    if select and kind != "music":
        raise ValueError("--select is available only for music.")
    if kind == "sfx" and start is not None:
        if not math.isfinite(start) or not math.isfinite(gain) or start < 0 or not 0 <= gain <= 2:
            raise ValueError("Sound-effect start must be finite and non-negative; gain must be between 0 and 2.")

    detail = request_json(f"{API_ROOT}/audio/{urllib.parse.quote(asset_id, safe='')}/")
    license_code = str(detail.get("license", "")).lower()
    if not allowed_license(license_code):
        raise ValueError(
            f"License '{license_code or 'unknown'}' is not allowed. Only CC0 and CC BY are accepted."
        )
    source_url = str(detail.get("foreign_landing_url", ""))
    download_url = str(detail.get("url", ""))
    if not download_url:
        raise ValueError("Openverse did not provide a direct audio download URL.")
    extension = asset_extension(detail)
    title = str(detail.get("title", "openverse-audio"))
    filename = f"{safe_slug(title)}-{safe_slug(asset_id, 'asset')[:12]}.{extension}"

    if kind == "music":
        folder = workspace / "assets" / "audio" / "music" / ("selected" if select else "library")
        if select and folder.exists() and any(
            item.is_file() and item.suffix.lower() in {f".{ext}" for ext in AUDIO_EXTENSIONS}
            for item in folder.iterdir()
        ):
            raise ValueError("The selected music folder already contains a track; move it to library first.")
    else:
        folder = workspace / "assets" / "audio" / "sfx" / "library"
    folder.mkdir(parents=True, exist_ok=True)
    destination = folder / filename
    if destination.exists():
        raise ValueError(f"Asset already exists: {destination}")

    download_bytes(download_url, destination)
    metadata = {
        "provider": "Openverse",
        "id": asset_id,
        "title": title,
        "creator": detail.get("creator"),
        "creator_url": detail.get("creator_url"),
        "source": detail.get("source"),
        "source_url": source_url,
        "license": license_code,
        "license_version": detail.get("license_version"),
        "license_url": detail.get("license_url"),
        "attribution": detail.get("attribution"),
        "file": str(destination.relative_to(workspace)).replace("\\", "/"),
        "downloaded_at": datetime.now(timezone.utc).isoformat(),
    }
    destination.with_suffix(destination.suffix + ".license.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if kind == "sfx" and start is not None:
        append_sfx_config(workspace, metadata["file"], detail, start, gain)
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    search_parser = subparsers.add_parser("search", help="Search openly licensed music and sound effects")
    search_parser.add_argument("query")
    search_parser.add_argument("--limit", type=int, default=10)
    download_parser = subparsers.add_parser("download", help="Download one selected Openverse audio result")
    download_parser.add_argument("asset_id")
    download_parser.add_argument("--kind", choices=("music", "sfx"), required=True)
    download_parser.add_argument("--confirm-license", action="store_true")
    download_parser.add_argument("--select", action="store_true", help="Place music in the auto-selected music folder")
    download_parser.add_argument("--start", type=float, help="Timeline start in seconds for a sound effect")
    download_parser.add_argument("--gain", type=float, default=0.2)
    args = parser.parse_args()
    workspace = Path(__file__).resolve().parents[1]
    try:
        if args.command == "search":
            results = search_audio(args.query, args.limit)
            for item in results:
                print(json.dumps({
                    "id": item.get("id"),
                    "title": item.get("title"),
                    "creator": item.get("creator"),
                    "license": item.get("license"),
                    "license_version": item.get("license_version"),
                    "duration": item.get("duration"),
                    "source": item.get("source"),
                    "source_url": item.get("foreign_landing_url"),
                    "license_url": item.get("license_url"),
                    "attribution": item.get("attribution"),
                }, ensure_ascii=False))
            if not results:
                print("No CC0 or CC BY audio results found.")
            print("Verify the original source page and license before downloading; Openverse does not verify individual licenses.")
        else:
            destination = download_audio(
                args.asset_id, args.kind, workspace, args.confirm_license,
                args.select, args.start, args.gain,
            )
            print(f"Downloaded: {destination}")
            if args.kind == "music" and args.select:
                print("This track will be picked up automatically by the next pipeline render.")
            if args.kind == "sfx" and args.start is not None:
                print("Sound effect was added to assets/audio/sfx/sfx_config.json.")
    except (OSError, RuntimeError, ValueError, json.JSONDecodeError) as exc:
        print(f"Asset operation failed: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
