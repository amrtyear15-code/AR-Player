"""Background library indexing (ffprobe + mutagen)."""
from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal

from ..constants import AUDIO_EXTENSIONS, CACHE_DIR, VIDEO_EXTENSIONS
from ..db.repositories import RepositoryHub
from ..db.repositories.media import _clock
from . import ffmpeg
from .filename_parser import parse_filename

log = logging.getLogger(__name__)


class IndexSignals(QObject):
    progress = pyqtSignal(str)
    finished = pyqtSignal(int, int)


class IndexWorker(QRunnable):
    def __init__(self, hub: RepositoryHub, roots: list[str]) -> None:
        super().__init__()
        self.hub = hub
        self.roots = roots
        self.signals = IndexSignals()
        self.setAutoDelete(True)

    def run(self) -> None:
        indexed = 0
        skipped = 0
        for root in self.roots:
            base = Path(root).expanduser()
            if not base.exists():
                continue
            for path in self._walk(base):
                if self._index_file(path):
                    indexed += 1
                else:
                    skipped += 1
                if indexed and indexed % 12 == 0:
                    self.signals.progress.emit(f"Indexed {indexed} files…")
        self.signals.finished.emit(indexed, skipped)

    def _walk(self, base: Path):
        try:
            for entry in base.rglob("*"):
                if entry.is_file() and entry.suffix.lower() in (VIDEO_EXTENSIONS | AUDIO_EXTENSIONS):
                    yield entry
        except OSError:
            return

    def _index_file(self, path: Path) -> bool:
        try:
            stat = path.stat()
        except OSError:
            return False
        existing = self.hub.media.by_path(str(path))
        if existing and abs(float(existing["mtime"]) - stat.st_mtime) < 1:
            return False
        meta = parse_filename(path)
        kind = meta.get("kind", "video")
        info = ffmpeg.probe_media(path)
        duration = float(info.get("duration") or 0)
        meta.update({
            "duration_sec": duration, "size": stat.st_size, "mtime": stat.st_mtime,
            "bitrate": info.get("bitrate", 0), "width": info.get("width", 0),
            "height": info.get("height", 0), "kind": info.get("kind", kind),
        })
        if meta["kind"] == "audio":
            self._read_music_tags(path, meta)
        self.hub.media.get_or_create(str(path), **meta)
        return True

    def _read_music_tags(self, path: Path, meta: dict) -> None:
        try:
            from mutagen import File as MutagenFile
            tags = MutagenFile(str(path), easy=True)
            if not tags:
                return
            meta["artist"] = (tags.get("artist") or [meta.get("artist")])[0]
            meta["album"] = (tags.get("album") or [None])[0]
            meta["title"] = (tags.get("title") or [meta.get("title")])[0]
            meta["track"] = int(str((tags.get("tracknumber") or ["0"])[0]).split("/")[0] or 0)
            meta["disc"] = int(str((tags.get("discnumber") or ["0"])[0]).split("/")[0] or 0)
            cover = tags.get("covr")
            if cover:
                directory = CACHE_DIR / "covers"
                directory.mkdir(parents=True, exist_ok=True)
                from PyQt6.QtCore import QByteArray
                from PyQt6.QtGui import QImage
                image = QImage.fromData(QByteArray(bytes(cover[0])))
                key = hashlib.sha1(str(path).encode()).hexdigest()[:16]
                destination = directory / f"{key}.jpg"
                if not image.isNull() and image.save(str(destination), "JPG"):
                    meta["artwork"] = str(destination)
        except Exception as exc:
            log.debug("music tags failed for %s: %s", path, exc)


class LibraryIndexer(QObject):
    progress = pyqtSignal(str)
    finished = pyqtSignal(int, int)

    def __init__(self, hub: RepositoryHub, parent=None) -> None:
        super().__init__(parent)
        self.hub = hub
        self.pool = QThreadPool.globalInstance()
        self.worker: IndexWorker | None = None

    def scan(self, roots: list[str] | None = None) -> None:
        if self.worker is not None:
            return
        if roots is None:
            roots = [r["path"] for r in self.hub.library.roots()]
        worker = IndexWorker(self.hub, roots)
        worker.signals.progress.connect(self.progress)
        worker.signals.finished.connect(self._done)
        self.worker = worker
        self.pool.start(worker)

    def _done(self, indexed: int, skipped: int) -> None:
        self.worker = None
        self.finished.emit(indexed, skipped)


def human_duration(seconds: float) -> str:
    seconds = max(0, int(seconds or 0))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m}m"
    if m:
        return f"{m}m {s}s"
    return f"{s}s"


def clock(seconds: float) -> str:
    return _clock(seconds)
