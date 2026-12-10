"""Clip recorder.

For real files the clip is cut from the source on stop (stream copy, so it is
fast and lossless). For preview/demo media a short ffmpeg testsrc clip is
written instead. The approximation is documented in KNOWN_LIMITATIONS.md.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

from PyQt6.QtCore import QObject, QProcess, pyqtSignal

from ..constants import DATA_DIR
from ..ui.widgets.common import clock
from . import ffmpeg

log = logging.getLogger(__name__)


class ClipRecorder(QObject):
    started = pyqtSignal(str)
    finished = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.process: QProcess | None = None
        self.source = ""
        self.start_position = 0.0
        self.destination: Path | None = None
        self._pending_seconds = 8.0
        self._demo = False

    @property
    def active(self) -> bool:
        return self.process is not None

    def start(self, controller, directory: str | Path | None = None) -> Path | None:
        if self.process is not None:
            return None
        media = getattr(controller, "media", {}) or {}
        source = str(media.get("path") or "")
        base = Path(directory).expanduser() if directory else DATA_DIR / "recordings"
        base.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        suffix = ".mkv" if source.lower().endswith(".mkv") else ".mp4"
        self.destination = base / f"clip-{stamp}{suffix}"
        self.source = source
        self.start_position = float(getattr(controller, "position", 0.0))
        self._demo = not source or source.startswith("demo://") or not Path(source).exists()
        self.started.emit(str(self.destination))
        return self.destination

    def stop(self, controller=None) -> None:
        if self.process is not None or self.destination is None:
            return
        end = float(getattr(controller, "position", self.start_position + 8.0))
        duration = max(1.5, min(600.0, end - self.start_position))
        executable = ffmpeg.ffmpeg_path()
        if not executable:
            self.failed.emit("FFmpeg is not installed, so recording is unavailable.")
            self.destination = None
            return
        if self._demo:
            arguments = [
                "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
                "-t", f"{duration:.2f}", "-c:v", "libx264", "-preset", "veryfast",
                "-c:a", "aac", "-shortest", str(self.destination),
            ]
        else:
            arguments = [
                "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{self.start_position:.3f}", "-i", self.source,
                "-t", f"{duration:.2f}", "-c", "copy", "-avoid_negative_ts", "make_zero",
                str(self.destination),
            ]
        self.process = QProcess(self)
        self.process.finished.connect(self._done)
        self.process.errorOccurred.connect(self._error)
        self.process.start(executable, arguments)

    def _done(self, exit_code: int, _status) -> None:
        path = str(self.destination or "")
        self.process = None
        self.destination = None
        if exit_code == 0 and path and Path(path).exists():
            self.finished.emit(path)
        else:
            self.failed.emit("Recording could not be written.")

    def _error(self, _error) -> None:
        self.process = None
        self.failed.emit("FFmpeg could not be started for recording.")
