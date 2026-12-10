"""ffmpeg / ffprobe helpers. Always called from worker threads, never the UI."""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
from pathlib import Path

log = logging.getLogger(__name__)
_CREATE_NO_WINDOW = 0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0


def ffmpeg_path() -> str | None:
    return shutil.which("ffmpeg")


def ffprobe_path() -> str | None:
    return shutil.which("ffprobe")


def _run(cmd: list[str], timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        timeout=timeout, check=False, creationflags=_CREATE_NO_WINDOW)


def probe_media(path: str | Path) -> dict:
    """Return normalized metadata from ffprobe. Empty dict when unavailable."""
    exe = ffprobe_path()
    if not exe:
        return {}
    cmd = [exe, "-v", "error", "-print_format", "json",
           "-show_format", "-show_streams", str(path)]
    try:
        result = _run(cmd, timeout=25)
        if result.returncode != 0:
            return {}
        data = json.loads(result.stdout.decode("utf-8", errors="replace") or "{}")
    except Exception as exc:
        log.debug("ffprobe failed for %s: %s", path, exc)
        return {}
    info: dict = {"duration": 0.0, "width": 0, "height": 0, "bitrate": 0,
                  "codec": "", "audio_codec": "", "fps": 0.0, "kind": "video",
                  "chapters": []}
    fmt = data.get("format", {})
    try:
        info["duration"] = float(fmt.get("duration") or 0)
        info["bitrate"] = int(float(fmt.get("bit_rate") or 0))
    except (TypeError, ValueError):
        pass
    for stream in data.get("streams", []):
        if stream.get("codec_type") == "video" and not info["codec"]:
            info["codec"] = stream.get("codec_name", "")
            info["width"] = int(stream.get("width") or 0)
            info["height"] = int(stream.get("height") or 0)
            rate = stream.get("avg_frame_rate", "0/1")
            try:
                num, den = rate.split("/")
                info["fps"] = round(float(num) / float(den), 3) if float(den) else 0.0
            except Exception:
                info["fps"] = 0.0
        elif stream.get("codec_type") == "audio" and not info["audio_codec"]:
            info["audio_codec"] = stream.get("codec_name", "")
    if not info["width"]:
        info["kind"] = "audio"
    info["chapters"] = probe_chapters(path)
    return info


def probe_chapters(path: str | Path) -> list[dict]:
    exe = ffprobe_path()
    if not exe:
        return []
    try:
        result = _run([exe, "-v", "error", "-print_format", "json",
                       "-show_chapters", str(path)], timeout=20)
        data = json.loads(result.stdout.decode("utf-8", errors="replace") or "{}")
    except Exception:
        return []
    chapters = []
    for ch in data.get("chapters", []):
        try:
            start = float(ch.get("start_time") or 0)
            end = float(ch.get("end_time") or 0)
        except ValueError:
            continue
        chapters.append({"title": ch.get("tags", {}).get("title") or "Chapter",
                         "start": start, "end": end})
    return chapters


def extract_frame(path: str | Path, time_sec: float, destination: Path,
                  width: int = 320, height: int = 180) -> bool:
    exe = ffmpeg_path()
    if not exe:
        return False
    destination.parent.mkdir(parents=True, exist_ok=True)
    cmd = [exe, "-y", "-ss", f"{max(0, time_sec):.2f}", "-i", str(path),
           "-frames:v", "1", "-vf", f"scale={width}:{height}:force_original_aspect_ratio=increase,"
           f"crop={width}:{height}", "-q:v", "3", str(destination)]
    try:
        result = _run(cmd, timeout=25)
        return result.returncode == 0 and destination.exists()
    except Exception as exc:
        log.debug("thumbnail failed: %s", exc)
        return False


def waveform_peaks(path: str | Path, samples: int = 300) -> list[float]:
    exe = ffmpeg_path()
    if not exe:
        return []
    cmd = [exe, "-v", "error", "-i", str(path), "-ac", "1", "-ar", "800",
           "-f", "s16le", "-"]
    try:
        result = _run(cmd, timeout=45)
        pcm = result.stdout
    except Exception:
        return []
    if not pcm:
        return []
    values = memoryview(pcm).cast("h")
    if not values:
        return []
    bucket = max(1, len(values) // samples)
    peaks = []
    for i in range(0, len(values) - bucket + 1, bucket):
        chunk = values[i:i + bucket]
        peak = max(abs(v) for v in chunk) / 32768.0
        peaks.append(round(min(1.0, peak), 3))
    return peaks[:samples]


def screenshot(path: str | Path, time_sec: float, destination: Path) -> bool:
    exe = ffmpeg_path()
    if not exe:
        return False
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        result = _run([exe, "-y", "-ss", f"{max(0, time_sec):.2f}", "-i", str(path),
                       "-frames:v", "1", "-q:v", "2", str(destination)], timeout=30)
        return result.returncode == 0 and destination.exists()
    except Exception:
        return False


def extract_cover(path: str | Path, destination: Path) -> bool:
    exe = ffmpeg_path()
    if not exe:
        return False
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        result = _run([exe, "-y", "-i", str(path), "-an", "-vcodec", "copy",
                       str(destination)], timeout=20)
        return result.returncode == 0 and destination.exists()
    except Exception:
        return False
