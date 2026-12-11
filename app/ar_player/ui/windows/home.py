"""Home dashboard: continue watching, listen again, folders and playlists."""
from __future__ import annotations

import time
from pathlib import Path

from PyQt6.QtCore import QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtWidgets import (QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                             QPushButton, QScrollArea, QSizePolicy, QVBoxLayout,
                             QWidget)

from ...db.repositories import RepositoryHub
from ...i18n import translate_widget_tree, translator
from ..theme import theme
from ..theme.icons import IconFactory
from ..widgets.artwork import paint_artwork
from ..widgets.common import Divider, IconButton, SectionTitle, short_clock
from ..widgets.media_card import MediaCard


class AlbumTile(QWidget):
    activated = pyqtSignal(dict)

    def __init__(self, row: dict, size: int = 140, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.row = dict(row)
        self.size = size
        self.hovered = False
        self.setFixedSize(size, size + 48)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(str(row.get("album") or row.get("title") or ""))

    def enterEvent(self, event) -> None:
        self.hovered = True
        self.update()

    def leaveEvent(self, event) -> None:
        self.hovered = False
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.activated.emit(self.row)

    def paintEvent(self, event) -> None:
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cover = QRectF(0, 0, self.size, self.size)
        seed = str(self.row.get("artwork") or self.row.get("album") or "vinyl")
        paint_artwork(p, cover, seed, rounded=5)
        if self.hovered:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(10, 10, 10, 150))
            p.drawRoundedRect(cover, 5, 5)
            box = QRectF(cover.center().x() - 16, cover.center().y() - 16, 32, 32)
            p.setBrush(QColor(t.accent))
            p.drawRoundedRect(box, 4, 4)
            p.drawPixmap(int(box.x() + 8), int(box.y() + 8),
                         IconFactory.pixmap("play", 16, t.on_accent, t.accent))
        p.setPen(QColor(t.text))
        font = p.font()
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        fm = p.fontMetrics()
        title = str(self.row.get("album") or self.row.get("title") or "Untitled")
        p.drawText(QRectF(0, self.size + 7, self.size, 17), Qt.AlignmentFlag.AlignVCenter,
                   fm.elidedText(title, Qt.TextElideMode.ElideRight, self.size))
        p.setPen(QColor(t.muted))
        font.setPixelSize(10)
        font.setWeight(QFont.Weight.Normal)
        p.setFont(font)
        artist = str(self.row.get("artist") or self.row.get("series") or "Various artists")
        p.drawText(QRectF(0, self.size + 24, self.size, 15), Qt.AlignmentFlag.AlignVCenter,
                   fm.elidedText(artist, Qt.TextElideMode.ElideRight, self.size))
        p.end()


class FolderRow(QWidget):
    activated = pyqtSignal(str)

    def __init__(self, icon: str, title: str, meta: str, badge: str = "",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.icon_name = icon
        self.title = title
        self.meta = meta
        self.badge = badge
        self.hovered = False
        self.setFixedHeight(48)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def enterEvent(self, event) -> None:
        self.hovered = True
        self.update()

    def leaveEvent(self, event) -> None:
        self.hovered = False
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.activated.emit(self.title)

    def paintEvent(self, event) -> None:
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.hovered:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t.hover))
            p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 4, 4)
        box = QRectF(0, 8, 32, 32)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.elevated))
        p.drawRoundedRect(box, 4, 4)
        p.drawPixmap(int(box.x() + 7), int(box.y() + 7),
                     IconFactory.pixmap(self.icon_name, 18, t.muted, t.accent))
        p.setPen(QColor(t.text))
        font = p.font()
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        p.drawText(QRectF(42, 8, self.width() - 150, 18), Qt.AlignmentFlag.AlignVCenter, self.title)
        p.setPen(QColor(t.muted))
        font.setPixelSize(10)
        font.setWeight(QFont.Weight.Normal)
        p.setFont(font)
        p.drawText(QRectF(42, 25, self.width() - 150, 15), Qt.AlignmentFlag.AlignVCenter, self.meta)
        if self.badge:
            p.setPen(QColor(t.accent))
            font.setPixelSize(10)
            font.setWeight(QFont.Weight.DemiBold)
            p.setFont(font)
            p.drawText(QRectF(self.width() - 100, 0, 82, self.height()),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, self.badge)
        p.drawPixmap(self.width() - 16, 18, IconFactory.pixmap(
            "chevron_left" if translator().is_rtl else "chevron_right",
            12, t.muted, t.accent))
        p.end()


class HomePage(QWidget):
    filesSelected = pyqtSignal(list)
    playMedia = pyqtSignal(dict)
    openLibrary = pyqtSignal(str)
    folderRequested = pyqtSignal(str)
    settingsRequested = pyqtSignal()
    searchRequested = pyqtSignal(str)
    playlistActivated = pyqtSignal(str)

    def __init__(self, hub: RepositoryHub, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.hub = hub
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll)
        self.content = QWidget()
        self.scroll.setWidget(self.content)
        self.layout_ = QVBoxLayout(self.content)
        self.layout_.setContentsMargins(28, 76, 28, 36)
        self.layout_.setSpacing(14)

        header = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(1)
        self.greeting = QLabel("Good evening")
        self.greeting.setObjectName("H1")
        self.date = QLabel("")
        self.date.setObjectName("Meta")
        titles.addWidget(self.greeting)
        titles.addWidget(self.date)
        header.addLayout(titles)
        header.addStretch(1)
        self.search = QLineEdit()
        self.search.setObjectName("SearchBar")
        self.search.setPlaceholderText("Search your library…")
        self.search.setFixedWidth(238)
        self.search.setClearButtonEnabled(True)
        self.search.addAction(IconFactory.icon("search", 14, theme().muted, theme().accent),
                              QLineEdit.ActionPosition.LeadingPosition)
        self.search.returnPressed.connect(lambda: self.searchRequested.emit(self.search.text()))
        header.addWidget(self.search)
        add = QPushButton("  Add media")
        add.setProperty("variant", "outline")
        add.setIcon(IconFactory.icon("plus", 13, theme().text, theme().accent))
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.clicked.connect(self._add_media)
        header.addWidget(add)
        self.layout_.addLayout(header)

        self.continue_title = SectionTitle("Continue Watching  ›", "See all")
        self.continue_title.action_button.clicked.connect(lambda: self.openLibrary.emit("recent"))
        self.layout_.addWidget(self.continue_title)
        self.continue_scroll, self.continue_row = self._shelf(214)
        self.layout_.addWidget(self.continue_scroll)

        self.listen_title = SectionTitle("Listen Again  ›", "Open music")
        self.listen_title.action_button.clicked.connect(lambda: self.openLibrary.emit("music"))
        self.layout_.addWidget(self.listen_title)
        self.listen_scroll, self.listen_row = self._shelf(186)
        self.layout_.addWidget(self.listen_scroll)

        self.artists_title = SectionTitle("Frequently Listened Artists  ›", "All artists")
        self.artists_title.action_button.clicked.connect(lambda: self.openLibrary.emit("music"))
        self.layout_.addWidget(self.artists_title)
        self.artists_scroll, self.artists_row = self._shelf(110)
        self.layout_.addWidget(self.artists_scroll)

        bottom = QHBoxLayout()
        bottom.setSpacing(24)
        left_col = QVBoxLayout()
        left_col.setSpacing(4)
        left_title = QLabel("Frequently visited folders  ›")
        left_title.setObjectName("H3")
        left_col.addWidget(left_title)
        self.folders_box = QWidget()
        self.folders_layout = QVBoxLayout(self.folders_box)
        self.folders_layout.setContentsMargins(0, 0, 0, 0)
        self.folders_layout.setSpacing(2)
        left_col.addWidget(self.folders_box)
        bottom.addLayout(left_col, 1)
        right_col = QVBoxLayout()
        right_col.setSpacing(4)
        right_title = QLabel("Frequently visited playlists")
        right_title.setObjectName("H3")
        right_col.addWidget(right_title)
        self.playlists_box = QWidget()
        self.playlists_layout = QVBoxLayout(self.playlists_box)
        self.playlists_layout.setContentsMargins(0, 0, 0, 0)
        self.playlists_layout.setSpacing(2)
        right_col.addWidget(self.playlists_box)
        bottom.addLayout(right_col, 1)
        self.layout_.addLayout(bottom)
        self.layout_.addStretch(1)
        self.refresh()

    def _shelf(self, height: int) -> tuple[QScrollArea, QHBoxLayout]:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedHeight(height)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        body = QWidget()
        row = QHBoxLayout(body)
        row.setContentsMargins(0, 0, 0, 4)
        row.setSpacing(16)
        scroll.setWidget(body)
        return scroll, row

    def refresh(self) -> None:
        now = time.localtime()
        hour = now.tm_hour
        greeting = ("Good morning" if hour < 12 else
                    "Good afternoon" if hour < 18 else "Good evening")
        labels = {"greeting": greeting, "date": time.strftime("%A, %d %B")}
        self.greeting.setText(labels["greeting"])
        self.date.setText(f"{labels['date']}  ·  \u2066Your library, exactly where you left it.\u2069")
        self._clear(self.continue_row)
        rows = self.hub.watch.continue_watching(8)
        for row in rows[:6]:
            card = MediaCard(dict(row), width=278)
            card.activated.connect(self.playMedia)
            card.bookmarkClicked.connect(self._toggle_bookmark)
            card.queueClicked.connect(lambda r: self._queue(r))
            self.continue_row.addWidget(card)
        self.continue_row.addStretch(1)

        self._clear(self.listen_row)
        albums = self.hub.db.query(
            """SELECT album, artist, artwork, MIN(m.id) AS id, MIN(m.duration_sec) AS duration_sec,
                      MAX(year) AS year, COUNT(*) AS tracks,
                      COALESCE(MAX(h.last_played), 0) AS last_played
               FROM media m LEFT JOIN watch_history h ON h.media_id=m.id
               WHERE m.kind='audio' AND m.is_demo=0 AND m.album IS NOT NULL
               GROUP BY album HAVING MAX(h.last_played)>0
               ORDER BY last_played DESC LIMIT 8""")
        for album in albums:
            tile = AlbumTile(dict(album), 128)
            tile.activated.connect(self.playMedia)
            self.listen_row.addWidget(tile)
        if not albums:
            hint = QLabel("Add a music folder to build your listening history.")
            hint.setObjectName("Muted")
            self.listen_row.addWidget(hint)
        self.listen_row.addStretch(1)

        self._clear(self.artists_row)
        artists = self.hub.db.query(
            """SELECT artist, artwork, MIN(m.id) AS id, COUNT(*) AS tracks,
                      COALESCE(MAX(h.last_played), 0) AS last_played
               FROM media m LEFT JOIN watch_history h ON h.media_id=m.id
               WHERE m.kind='audio' AND m.is_demo=0 AND m.artist IS NOT NULL
                 AND TRIM(m.artist) != ''
               GROUP BY artist ORDER BY last_played DESC, tracks DESC LIMIT 8""")
        for art in artists:
            chip = QPushButton(f"{art['artist']}  ·  {art['tracks']} tracks")
            chip.setProperty("variant", "outline")
            chip.setIcon(IconFactory.icon("user", 14, theme().accent, theme().accent))
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.setFixedHeight(44)
            chip.clicked.connect(lambda checked=False, a=str(art["artist"]): self.searchRequested.emit(a))
            self.artists_row.addWidget(chip)
        if not artists:
            hint = QLabel("No artists indexed yet.")
            hint.setObjectName("Muted")
            self.artists_row.addWidget(hint)
        self.artists_row.addStretch(1)

        self._clear(self.folders_layout)
        folders: dict[str, tuple[int, float]] = {}
        for item in self.hub.watch.history(500):
            path = Path(str(item["path"] or ""))
            if not path.is_file():
                continue
            folder = str(path.parent)
            count, last = folders.get(folder, (0, 0.0))
            folders[folder] = (count + 1, max(last, float(item["last_played"] or 0)))
        frequent = sorted(folders.items(), key=lambda entry: (entry[1][0], entry[1][1]),
                          reverse=True)[:5]
        for folder, (plays, _last) in frequent:
            row = FolderRow("folder", Path(folder).name or folder,
                            f"{plays} plays  ·  {folder}", "Open")
            row.activated.connect(
                lambda _text, selected=folder: self.folderRequested.emit(selected))
            self.folders_layout.addWidget(row)
        if not frequent:
            self.folders_layout.addWidget(QLabel("No frequently visited folders yet."))

        self._clear(self.playlists_layout)
        for playlist in self.hub.playlists.tabs()[:3]:
            count = self.hub.db.one(
                "SELECT COUNT(*) AS n FROM playlist_items WHERE playlist_id=?",
                (playlist["id"],))["n"]
            row = FolderRow("queue", str(playlist["name"]),
                            f"{count} items  ·  Multi-tab playlist",
                            "Playlist")
            row.activated.connect(lambda name, pid=playlist["id"]: self._open_playlist(int(pid)))
            self.playlists_layout.addWidget(row)
        translate_widget_tree(self)

    def _open_playlist(self, playlist_id: int) -> None:
        self.hub.playlists.open(playlist_id)
        self.playlistActivated.emit("playlist")

    def _add_media(self) -> None:
        media_filter = (
            "Media files (*.mp4 *.mkv *.avi *.webm *.mov *.m4v *.mp3 *.flac *.wav *.ogg *.m4a *.m3u *.m3u8);;"
            "All files (*)"
        )
        files, _ = QFileDialog.getOpenFileNames(self, "Open Media", "", media_filter)
        if not files:
            return
        if self.receivers(self.filesSelected) > 0:
            self.filesSelected.emit(files)
        else:
            for f in files:
                self.hub.media.get_or_create(f)
            self.openLibrary.emit("videos")
        self.refresh()

    def _clear(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _toggle_bookmark(self, row: dict) -> None:
        media_id = int(row.get("id") or 0)
        if not media_id:
            return
        self.hub.bookmarks.add(media_id, float(row.get("resume_sec") or 0), "Saved from Home")

    def _queue(self, row: dict) -> None:
        media_id = int(row.get("id") or 0)
        if media_id:
            self.hub.queue.add(media_id)
