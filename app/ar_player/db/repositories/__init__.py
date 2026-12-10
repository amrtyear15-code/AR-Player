"""Repository facade used by the UI and services."""
from __future__ import annotations

from ..schema import Database
from .media import (BookmarkRepository, IPTVRepository, MediaRepository,
                    SubtitleRepository, WatchRepository)
from .playlists import PlaylistRepository, QueueRepository
from .settings import LibraryRepository, SettingsRepository


class RepositoryHub:
    def __init__(self, db: Database) -> None:
        self.db = db
        self.media = MediaRepository(db)
        self.watch = WatchRepository(db)
        self.bookmarks = BookmarkRepository(db)
        self.subtitles = SubtitleRepository(db)
        self.iptv = IPTVRepository(db)
        self.playlists = PlaylistRepository(db)
        self.queue = QueueRepository(db)
        self.settings = SettingsRepository(db)
        self.library = LibraryRepository(db)

    def seed(self) -> None:
        self.settings.seed()
        self.library.seed()
        self.playlists.ensure_defaults()


__all__ = [
    "RepositoryHub", "MediaRepository", "WatchRepository", "BookmarkRepository",
    "SubtitleRepository", "IPTVRepository", "PlaylistRepository",
    "QueueRepository", "SettingsRepository", "LibraryRepository",
]
