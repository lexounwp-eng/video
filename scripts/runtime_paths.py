"""Resolve project-local Python and media tools before system installations."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def configure_project_runtime(workspace: Path) -> None:
    """Put the project's FFmpeg directory first on PATH for this process tree."""
    ffmpeg_bin = (workspace / "tools" / "ffmpeg" / "bin").resolve()
    if not ffmpeg_bin.is_dir():
        return

    current = os.environ.get("PATH", "")
    entries = current.split(os.pathsep) if current else []
    normalized = os.path.normcase(str(ffmpeg_bin))
    if entries and os.path.normcase(os.path.abspath(entries[0])) == normalized:
        return
    if any(os.path.normcase(os.path.abspath(entry)) == normalized for entry in entries if entry):
        entries = [entry for entry in entries if os.path.normcase(os.path.abspath(entry)) != normalized]
    os.environ["PATH"] = os.pathsep.join([str(ffmpeg_bin), *entries])


def resolve_project_python(workspace: Path, fallback: str | None = None) -> str:
    """Prefer the copied project interpreter; otherwise retain the active interpreter."""
    project_python = workspace / "tools" / "python310" / "python.exe"
    if project_python.is_file():
        return str(project_python.resolve())
    return fallback or sys.executable


def resolve_project_tool(workspace: Path, name: str) -> str | None:
    """Resolve a tool from the project bundle first, then from the existing system PATH."""
    suffix = ".exe" if os.name == "nt" else ""
    candidate = workspace / "tools" / "ffmpeg" / "bin" / f"{name}{suffix}"
    if candidate.is_file():
        return str(candidate.resolve())
    return shutil.which(name)
