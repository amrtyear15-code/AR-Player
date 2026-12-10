"""Background library indexing (ffprobe + mutagen) and first-run demo content."""
from __future__ import annotations

import hashlib
import logging
import time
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


DEMO_ITEMS = [
    {"key": "nh3", "title": "Low Tide", "series": "Neon Harbour", "season": 1,
     "episode": 3, "duration": 1540, "progress": 130, "art": "harbour", "year": 2026},
    {"key": "nh2", "title": "Signal Fire", "series": "Neon Harbour", "season": 1,
     "episode": 2, "duration": 1480, "progress": 611, "art": "signal", "year": 2026},
    {"key": "nh1", "title": "The Lighthouse", "series": "Neon Harbour", "season": 1,
     "episode": 1, "duration": 1512, "progress": 1460, "art": "lighthouse", "year": 2026},
    {"key": "pm1", "title": "Paper Moons", "series": "Paper Moons", "season": 1,
     "episode": 1, "duration": 1320, "progress": 898, "art": "moons", "year": 2025},
    {"key": "sb", "title": "Static Bloom", "series": None, "season": None,
     "episode": None, "duration": 6420, "progress": 742, "art": "bloom", "year": 2024},
    {"key": "fn", "title": "Field Notes: Coastlines", "series": "Field Notes",
     "season": 1, "episode": 4, "duration": 2640, "progress": 0, "art": "coast",
     "year": 2025},
    {"key": "mv1", "title": "Night Signal", "series": None, "season": None,
     "episode": None, "duration": 5220, "progress": 0, "art": "night", "year": 2023},
]

DEMO_ALBUMS = [
    {"album": "Northbound", "artist": "Halcyon Era", "year": 2025, "art": "vinyl",
     "tracks": [("Glass Coast", 218), ("Low Beams", 245), ("Northbound", 302),
                ("Every Hour", 227)]},
    {"album": "Glass Hours", "artist": "Mira Vale", "year": 2026, "art": "glass",
     "tracks": [("Amber Room", 201), ("Quiet Machine", 256), ("Glass Hours", 288)]},
]


def seed_demo_content(hub: RepositoryHub) -> None:
    """First-run content so every screen is alive before a real library is added."""
    if hub.db.one("SELECT id FROM media WHERE is_demo=1 LIMIT 1"):
        return
    media_ids: list[int] = []
    for item in DEMO_ITEMS:
        path = f"demo://video/{item['key']}"
        media_id = hub.media.get_or_create(
            path, title=item["title"], kind="video", series=item["series"],
            season=item["season"], episode=item["episode"],
            duration_sec=item["duration"], artwork=item["art"], year=item["year"],
            is_demo=1, width=1920, height=1080, bitrate=8_600_000)
        media_ids.append(media_id)
        progress = float(item["progress"])
        if progress > 0:
            hub.watch.save(media_id, progress, float(item["duration"]))
    for album in DEMO_ALBUMS:
        for index, (title, duration) in enumerate(album["tracks"], start=1):
            path = f"demo://audio/{album['art']}/{index}"
            media_id = hub.media.get_or_create(
                path, title=title, kind="audio", artist=album["artist"],
                album=album["album"], track=index, disc=1,
                duration_sec=duration, artwork=album["art"], year=album["year"],
                is_demo=1)
            if index in (1, 3):
                hub.watch.save(media_id, duration * (0.25 + index * 0.08), duration)
    tab = hub.playlists.tabs()[0]
    for media_id in media_ids[:3]:
        if not hub.db.one("SELECT id FROM playlist_items WHERE playlist_id=? AND media_id=?",
                          (tab["id"], media_id)):
            hub.playlists.add(int(tab["id"]), media_id)
    for media_id in media_ids[1:4]:
        hub.queue.add(media_id)
    hub.db.execute("UPDATE settings SET value='8' WHERE key='resume_autodismiss'")
    log.info("Seeded demo library")


def demo_home_labels() -> dict[str, str]:
    now = time.localtime()
    hour = now.tm_hour
    greeting = "Good morning" if hour < 12 else ("Good afternoon" if hour < 18 else "Good evening")
    return {"greeting": greeting, "date": time.strftime("%A, %d %B")}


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
