#!/usr/bin/env python3
"""Install a pinned portable Node.js runtime inside the project workspace."""

from __future__ import annotations

import argparse
import hashlib
import os
import platform
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

NODE_VERSION = "22.24.0"
ARCHIVE_NAME = f"node-v{NODE_VERSION}-win-x64.zip"
DOWNLOAD_URL = f"https://nodejs.org/dist/v{NODE_VERSION}/{ARCHIVE_NAME}"
EXPECTED_SHA256 = "4263b6f719b291ceec663d4416100e745429f3981e76eb97d362409e635e3366"
ARCHIVE_ROOT = f"node-v{NODE_VERSION}-win-x64"


def safe_archive_target(member_name: str, destination: Path) -> Path:
    member = PurePosixPath(member_name)
    if member.is_absolute() or not member.parts or any(part in {"", ".", ".."} for part in member.parts):
        raise ValueError(f"Unsafe Node archive entry: {member_name}")
    if ":" in member.parts[0]:
        raise ValueError(f"Unsafe Node archive entry: {member_name}")
    target = destination.joinpath(*member.parts)
    resolved_root = destination.resolve()
    resolved_target = target.resolve()
    if resolved_target != resolved_root and resolved_root not in resolved_target.parents:
        raise ValueError(f"Node archive entry escapes the installation folder: {member_name}")
    return target


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_archive(url: str, destination: Path, timeout: int = 60) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "Kaveh-Video-Studio"})
    with urllib.request.urlopen(request, timeout=timeout) as response, destination.open("wb") as output:
        total = int(response.headers.get("Content-Length", "0") or 0)
        received = 0
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            output.write(chunk)
            received += len(chunk)
            if total > 0:
                percent = min(99, round(received / total * 100))
                print(f"DOWNLOAD_PROGRESS:{percent}", flush=True)
    if not destination.is_file() or destination.stat().st_size == 0:
        raise ValueError("Node.js archive download was empty.")


def install_node(workspace: Path, *, url: str = DOWNLOAD_URL,
                 expected_sha256: str = EXPECTED_SHA256) -> Path:
    if os.name != "nt":
        raise RuntimeError("The portable Node.js installer currently supports Windows only.")
    if platform.machine().lower() not in {"amd64", "x86_64"}:
        raise RuntimeError("This pinned runtime is for Windows x64.")
    tools = (workspace.resolve() / "tools")
    node_root = tools / "node"
    destination = node_root / NODE_VERSION
    temp_root = tools / ".node-install-tmp"
    if not (workspace.resolve() in destination.resolve().parents):
        raise ValueError("Node installation path is outside the project workspace.")
    tools.mkdir(parents=True, exist_ok=True)
    if temp_root.exists():
        shutil.rmtree(temp_root)
    temp_root.mkdir(parents=True)
    archive = temp_root / ARCHIVE_NAME
    staging = temp_root / "extract"
    staging.mkdir()

    try:
        print(f"Downloading Node.js {NODE_VERSION} into project tools...", flush=True)
        download_archive(url, archive)
        actual = sha256_file(archive)
        if actual.lower() != expected_sha256.lower():
            raise ValueError(
                f"Node.js archive SHA-256 mismatch: expected {expected_sha256}, got {actual}."
            )
        print("Node.js archive checksum verified.", flush=True)
        with zipfile.ZipFile(archive) as bundle:
            members = bundle.infolist()
            for info in members:
                safe_archive_target(info.filename, staging)
            bundle.extractall(staging)
        extracted = staging / ARCHIVE_ROOT
        required = [
            extracted / "node.exe",
            extracted / "npm.cmd",
            extracted / "node_modules" / "npm" / "bin" / "npm-cli.js",
        ]
        missing = [str(path.relative_to(extracted)) for path in required if not path.is_file()]
        if missing:
            raise ValueError("Node.js archive is missing required files: " + ", ".join(missing))
        node_root.mkdir(parents=True, exist_ok=True)
        staged_destination = node_root / f".{NODE_VERSION}.staging"
        if staged_destination.exists():
            shutil.rmtree(staged_destination)
        shutil.copytree(extracted, staged_destination)
        if destination.exists():
            shutil.rmtree(destination)
        staged_destination.replace(destination)
        print(f"Node.js {NODE_VERSION} installed: {destination}", flush=True)
        return destination
    finally:
        if temp_root.exists():
            shutil.rmtree(temp_root, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    try:
        target = install_node(args.workspace)
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile) as exc:
        print(f"Node.js installation failed: {exc}", file=sys.stderr)
        return 2
    print(f"NODE_RUNTIME_READY:{target}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
