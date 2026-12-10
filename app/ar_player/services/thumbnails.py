"""Thumbnail and frame-preview cache with a bounded LRU disk budget."""
from __future__ import annotations

import hashlib
import logging
import time
from pathlib import Path

from ..constants import THUMB_CACHE_DIR, THUMB_CACHE_LIMIT_BYTES
from . import ffmpeg

log = logging.getLogger(__name__)


def file_key(path: str | Path) -> str:
    digest = hashlib.sha1(str(path).encode("utf-8", "replace")).hexdigest()[:18]
    return digest


def cache_dir(path: str | Path) -> Path:
    return THUMB_CACHE_DIR / file_key(path)


def hover_frame(path: str | Path, time_sec: float, width: int = 320,
                height: int = 180) -> Path:
    """Frame at a timestamp, cached by 2-second bucket."""
    bucket = int(max(0, time_sec) // 2) * 2
    destination = cache_dir(path) / f"{bucket:06d}.jpg"
    if destination.exists() and destination.stat().st_size > 0:
        return destination
    if not ffmpeg.extract_frame(path, bucket, destination, width, height):
        destination = cache_dir(path) / "fallback.jpg"
    evict_if_needed()
    return destination


def sprite_strip(path: str | Path, count: int = 12, width: int = 160,
                 height: int = 90) -> list[Path]:
    directory = cache_dir(path)
    frames = []
    for index in range(count):
        frames.append(directory / f"sprite_{index:03d}.jpg")
    if all(f.exists() for f in frames):
        return frames
    meta = ffmpeg.probe_media(path)
    duration = float(meta.get("duration") or 0)
    if duration <= 0:
        return [f for f in frames if f.exists()]
    step = duration / max(1, count)
    for index, frame in enumerate(frames):
        if not frame.exists():
            ffmpeg.extract_frame(path, index * step, frame, width, height)
    evict_if_needed()
    return frames


def scene_frames(path: str | Path, count: int = 24) -> list[Path]:
    return sprite_strip(path, count, 260, 146)


def cached_size() -> int:
    total = 0
    if not THUMB_CACHE_DIR.exists():
        return 0
    for file in THUMB_CACHE_DIR.rglob("*"):
        try:
            if file.is_file():
                total += file.stat().st_size
        except OSError:
            pass
    return total


def evict_if_needed(limit_bytes: int = THUMB_CACHE_LIMIT_BYTES) -> None:
    if not THUMB_CACHE_DIR.exists():
        return
    files = []
    total = 0
    for file in THUMB_CACHE_DIR.rglob("*"):
        try:
            if file.is_file():
                stat = file.stat()
                files.append((stat.st_atime, stat.st_size, file))
                total += stat.st_size
        except OSError:
            continue
    if total <= limit_bytes:
        return
    files.sort()
    for _, size, file in files:
        try:
            file.unlink()
            total -= size
        except OSError:
            continue
        if total <= limit_bytes:
            break


def demo_chapter_marks(duration: float) -> list[dict]:
    if duration <= 0:
        duration = 1540.0
    ratios = [0.0, 0.13, 0.34, 0.60, 0.82, 1.0]
    titles = ["Cold Open", "The Lighthouse", "Low Tide", "Signal Fire", "End Credits", ""]
    marks = []
    for i, title in enumerate(titles[:-1]):
        marks.append({"title": title, "start": round(duration * ratios[i], 2),
                      "end": round(duration * ratios[i + 1], 2)})
    return marks


def clear_cache() -> None:
    if not THUMB_CACHE_DIR.exists():
        return
    for file in THUMB_CACHE_DIR.rglob("*"):
        try:
            if file.is_file():
                file.unlink()
        except OSError:
            pass


def format_bytes(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit in {"B", "KB"} else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"
