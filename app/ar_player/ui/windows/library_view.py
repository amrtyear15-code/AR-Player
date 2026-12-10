"""Full-window dual-mode library with docked mini-player and 16 sort orders."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QPoint, QRect, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QDragEnterEvent, QDropEvent
from PyQt6.QtWidgets import (QButtonGroup, QGridLayout, QHBoxLayout, QLabel,
                             QLineEdit, QMenu, QPushButton, QScrollArea,
                             QSizePolicy, QVBoxLayout, QWidget)

from ...constants import SORT_OPTIONS
from ...db.repositories import RepositoryHub
from ..theme import theme
from ..theme.icons import IconFactory
from ..widgets.artwork import paint_artwork
from ..widgets.common import Divider, IconButton, TagLabel
from ..widgets.media_card import MediaCard
from ..widgets.media_row import MediaRow
from ..widgets.mini_player import MiniPlayer


class LibraryPage(QWidget):
    playMedia = pyqtSignal(dict)
    settingsRequested = pyqtSignal()
    queueChanged = pyqtSignal()
    openDrawer = pyqtSignal()
    addRequested = pyqtSignal(str)
    actionRequested = pyqtSignal(str, dict)

    def __init__(self, hub: RepositoryHub, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.hub = hub
        self.kind = "videos"
        self.sort_name = "Unwatched First"
        self.view_mode = "grid"
        self.filter_name = "All"
        self.search_text = ""
        self._rows: list[dict] = []
        self._cards: list[MediaCard] = []
        self._grid_columns = 0
        self.setAcceptDrops(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 76, 0, 114)
        root.setSpacing(0)

        top = QWidget()
        top_layout = QVBoxLayout(top)
        top_layout.setContentsMargins(24, 12, 24, 8)
        top_layout.setSpacing(8)

        nav_row = QHBoxLayout()
        nav_row.setSpacing(4)
        self.back = IconButton("back", 16, "Back")
        self.forward = IconButton("forward", 16, "Forward")
        self.back.clicked.connect(lambda: self._breadcrumb("Library"))
        self.forward.clicked.connect(lambda: self._breadcrumb("Videos"))
        nav_row.addWidget(self.back)
        nav_row.addWidget(self.forward)
        nav_row.addSpacing(6)
        self.crumbs_layout = QHBoxLayout()
        self.crumbs_layout.setSpacing(2)
        nav_row.addLayout(self.crumbs_layout)
        nav_row.addStretch(1)
        self.search = QLineEdit()
        self.search.setObjectName("SearchBar")
        self.search.setPlaceholderText("Search in library…")
        self.search.setFixedWidth(210)
        self.search.setClearButtonEnabled(True)
        self.search.addAction(IconFactory.icon("search", 14, theme().muted, theme().accent),
                              QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self._on_search)
        nav_row.addWidget(self.search)
        self.view_group = QButtonGroup(self)
        self.view_group.setExclusive(True)
        self.grid_button = IconButton("grid", 15, "Grid View", checkable=True)
        self.list_button = IconButton("list", 15, "List View", checkable=True)
        self.grid_button.setChecked(True)
        self.view_group.addButton(self.grid_button)
        self.view_group.addButton(self.list_button)
        self.grid_button.clicked.connect(lambda: self._set_view("grid"))
        self.list_button.clicked.connect(lambda: self._set_view("list"))
        nav_row.addWidget(self.grid_button)
        nav_row.addWidget(self.list_button)
        self.sort_button = QPushButton("  Sort")
        self.sort_button.setProperty("variant", "outline")
        self.sort_button.setIcon(IconFactory.icon("sort", 13, theme().text, theme().accent))
        self.sort_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sort_button.clicked.connect(self._show_sort_menu)
        nav_row.addWidget(self.sort_button)
        self.filter_button = IconButton("filter", 15, "Filters", checkable=True)
        self.filter_button.clicked.connect(self._show_filter_menu)
        nav_row.addWidget(self.filter_button)
        self.add_button = IconButton("plus", 15, "Add Media / Stream / Playlist")
        self.add_button.clicked.connect(lambda: self.addRequested.emit(self.kind))
        nav_row.addWidget(self.add_button)
        top_layout.addLayout(nav_row)

        title_row = QHBoxLayout()
        self.heading = QLabel("Videos")
        self.heading.setObjectName("H1")
        title_row.addWidget(self.heading)
        self.count_label = QLabel("0 items")
        self.count_label.setObjectName("Meta")
        self.count_label.setStyleSheet(f"color:{theme().accent}; font-weight:600;")
        title_row.addWidget(self.count_label)
        title_row.addStretch(1)
        self.chips_layout = QHBoxLayout()
        self.chips_layout.setSpacing(6)
        title_row.addLayout(self.chips_layout)
        top_layout.addLayout(title_row)
        root.addWidget(top)
        root.addWidget(Divider())

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.content = QWidget()
        self.scroll.setWidget(self.content)
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(24, 14, 24, 160)
        self.content_layout.setSpacing(10)
        self.section_label = QLabel("")
        self.section_label.setObjectName("H3")
        self.content_layout.addWidget(self.section_label)
        self.grid = QGridLayout()
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(16)
        self.grid.setVerticalSpacing(18)
        self.content_layout.addLayout(self.grid)
        self.content_layout.addStretch(1)
        root.addWidget(self.scroll, 1)

        self.mini = MiniPlayer(self)
        self.mini.hide()
        self.mini.expandClicked.connect(lambda: self.playMedia.emit({}))
        self.mini.playPauseClicked.connect(lambda: self._mini_action("play"))
        self.mini.queueClicked.connect(self.openDrawer)
        self.mini.closeClicked.connect(self.mini.hide)
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.timeout.connect(self._relayout)
        self.set_kind("videos")

    # -- public ----------------------------------------------------------
    def set_kind(self, kind: str) -> None:
        self.kind = kind
        titles = {"videos": "Videos", "music": "Music", "recent": "Recent",
                  "network": "Network", "playlists": "Playlists", "home": "Library"}
        self.heading.setText(titles.get(kind, "Library"))
        self.refresh()

    def set_now_playing(self, media: dict, position: float, duration: float,
                        paused: bool) -> None:
        self.mini.set_media(media, position, duration, paused, self.hub.queue.count())

    def refresh(self) -> None:
        self._rebuild_crumbs()
        self._rebuild_chips()
        rows = self._load_rows()
        self._rows = self._sorted(rows)
        self.count_label.setText(f"{len(self._rows)} items")
        self._populate()

    def _load_rows(self) -> list:
        kind = "audio" if self.kind == "music" else "video"
        rows = self.hub.media.with_progress(kind, 400)
        search = self.search_text.lower().strip()
        if search:
            rows = [r for r in rows if search in " ".join(
                str(r[k] or "") for k in ("title", "series", "artist", "album")).lower()]
        if self.kind == "recent":
            rows = self.hub.watch.history(80)
        if self.filter_name == "Unwatched":
            rows = [r for r in rows if not r["watched"] and (r["percent"] or 0) < 0.95]
        elif self.filter_name == "Watched":
            rows = [r for r in rows if r["watched"]]
        elif self.filter_name == "Series":
            rows = [r for r in rows if r["series"]]
        elif self.filter_name == "Movies":
            rows = [r for r in rows if not r["series"]]
        return list(rows)

    def _sorted(self, rows: list) -> list:
        name = self.sort_name
        key_map = {
            "Title A-Z": lambda r: str(r["title"] or "").lower(),
            "Title Z-A": lambda r: str(r["title"] or "").lower(),
            "Artist A-Z": lambda r: str(r["artist"] or "").lower(),
            "Artist Z-A": lambda r: str(r["artist"] or "").lower(),
            "Album A-Z": lambda r: str(r["album"] or "").lower(),
            "Album Z-A": lambda r: str(r["album"] or "").lower(),
            "Track Number": lambda r: (r["album"] or "", r["disc"] or 0, r["track"] or 0),
            "Disc Number": lambda r: (r["disc"] or 0, r["track"] or 0),
            "URI": lambda r: str(r["path"] or "").lower(),
            "Duration": lambda r: float(r["duration_sec"] or 0),
            "Newest First": lambda r: float(r["added_at"] or 0),
            "Oldest First": lambda r: float(r["added_at"] or 0),
            "Progress": lambda r: float(r["percent"] or 0),
            "Unwatched First": lambda r: (bool(r["watched"]), -(float(r["percent"] or 0))),
            "Watched First": lambda r: (not bool(r["watched"]), -float(r["percent"] or 0)),
            "Date Added": lambda r: float(r["added_at"] or 0),
        }
        reverse = name in {"Title Z-A", "Artist Z-A", "Album Z-A", "Newest First",
                           "Oldest First", "Date Added"}
        try:
            return sorted(rows, key=key_map.get(name, lambda r: r["title"]), reverse=reverse)
        except Exception:
            return list(rows)

    def _populate(self) -> None:
        self._clear_grid()
        if self.kind == "music":
            self.section_label.setText("Albums & tracks")
        elif self._rows and self._rows[0]["series"]:
            series = self._rows[0]["series"]
            self.section_label.setText(f"{series}  ·  Season 1")
        else:
            self.section_label.setText("All media" if self._rows else "Nothing here yet")
        self.section_label.setVisible(bool(self._rows))
        if not self._rows:
            hint = QLabel("Nothing in this view yet. Add a folder in Settings → Library, "
                          "or open a file with Ctrl+O.")
            hint.setObjectName("Muted")
            hint.setWordWrap(True)
            self.grid.addWidget(hint, 0, 0)
            return
        if self.view_mode == "grid":
            width = max(660, self.scroll.viewport().width() - 48)
            columns = max(2, min(5, width // 292))
            self._grid_columns = columns
            for index, row in enumerate(self._rows):
                card = MediaCard(dict(row), width=int((width - (columns - 1) * 16) / columns))
                card.activated.connect(self.playMedia)
                card.bookmarkClicked.connect(self._toggle_bookmark)
                card.queueClicked.connect(self._queue_row)
                card.menuRequested.connect(self._row_menu)
                is_bookmarked = bool(self.hub.bookmarks.list(int(row["id"])))
                card.set_bookmarked(is_bookmarked)
                self.grid.addWidget(card, index // columns, index % columns)
                self._cards.append(card)
            for column in range(columns):
                self.grid.setColumnStretch(column, 1)
        else:
            for row in self._rows:
                item = MediaRow(dict(row), 62)
                item.activated.connect(self.playMedia)
                item.menuRequested.connect(self._row_menu)
                self.grid.addWidget(item, self.grid.rowCount(), 0)
            self.grid.setColumnStretch(0, 1)

    def _clear_grid(self) -> None:
        while self.grid.count():
            item = self.grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._cards = []

    def _rebuild_crumbs(self) -> None:
        while self.crumbs_layout.count():
            item = self.crumbs_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        parts = ["Videos"] if self.kind == "videos" else [self.heading.text()]
        if self._rows and self._rows[0]["series"]:
            parts += [str(self._rows[0]["series"]), "S01"]
        for index, part in enumerate(parts):
            button = QPushButton(part)
            button.setProperty("variant", "ghost")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet("padding:3px 5px; font-size:12px;")
            button.clicked.connect(lambda checked=False, p=part: self._breadcrumb(p))
            self.crumbs_layout.addWidget(button)
            if index < len(parts) - 1:
                chevron = QLabel()
                chevron.setPixmap(IconFactory.pixmap("chevron_right", 10, theme().muted, theme().accent))
                self.crumbs_layout.addWidget(chevron)

    def _rebuild_chips(self) -> None:
        while self.chips_layout.count():
            item = self.chips_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        if self.kind == "music":
            chips = ("All", "Songs", "Albums", "Podcasts", "Radio", "Genres")
        elif self.kind == "network":
            chips = ("All", "+ Add Network Stream")
        elif self.kind == "playlists":
            chips = ("All", "+ Create playlist")
        else:
            chips = ("All", "Unwatched", "Watched", "Series", "Movies")
        for name in chips:
            chip = QPushButton(name)
            chip.setProperty("variant", "pill")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            if name == self.filter_name:
                chip.setStyleSheet(
                    f"background:{theme().accent_ghost}; color:{theme().accent};"
                    f"border:1px solid {theme().accent}; border-radius:4px;"
                    "padding:3px 9px; font-size:11px; font-weight:700;")
            if name.startswith("+ "):
                chip.clicked.connect(lambda checked=False: self.addRequested.emit(self.kind))
            else:
                chip.clicked.connect(lambda checked=False, n=name: self._set_filter(n))
            self.chips_layout.addWidget(chip)

    def _breadcrumb(self, part: str) -> None:
        if part in {"Videos", "Music"}:
            self.kind = "music" if part == "Music" else "videos"
            self.search.setText("")
            self.refresh()

    def _set_filter(self, name: str) -> None:
        self.filter_name = name
        self.filter_button.setActive(name != "All")
        self.refresh()

    def _on_search(self, text: str) -> None:
        self.search_text = text
        self.refresh()

    def _set_view(self, mode: str) -> None:
        self.view_mode = mode
        self.grid_button.setChecked(mode == "grid")
        self.list_button.setChecked(mode == "list")
        self.refresh()

    def _show_sort_menu(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(f"QMenu {{ min-width: 230px; }}")
        for name in SORT_OPTIONS:
            action = menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(name == self.sort_name)
            action.triggered.connect(lambda checked=False, n=name: self._apply_sort(n))
        menu.exec(self.sort_button.mapToGlobal(QPoint(0, self.sort_button.height() + 4)))

    def _apply_sort(self, name: str) -> None:
        self.sort_name = name
        self.sort_button.setText(f"  {name}")
        self.sort_button.setStyleSheet(
            f"QPushButton {{ border:1px solid {theme().accent}; color:{theme().accent};"
            f"border-radius:4px; padding:6px 12px; background:{theme().accent_ghost}; }}")
        self.refresh()

    def _show_filter_menu(self) -> None:
        menu = QMenu(self)
        for name in ("All", "Unwatched", "Watched", "Series", "Movies"):
            action = menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(name == self.filter_name)
            action.triggered.connect(lambda checked=False, n=name: self._set_filter(n))
        menu.exec(self.filter_button.mapToGlobal(QPoint(0, self.filter_button.height() + 4)))

    def _toggle_bookmark(self, row: dict) -> None:
        media_id = int(row.get("id") or 0)
        if not media_id:
            return
        marks = self.hub.bookmarks.list(media_id)
        if marks:
            for mark in marks:
                self.hub.bookmarks.remove(int(mark["id"]))
        else:
            self.hub.bookmarks.add(media_id, float(row.get("resume_sec") or 0), "Saved")
        self.refresh()

    def _queue_row(self, row: dict) -> None:
        media_id = int(row.get("id") or 0)
        if media_id:
            self.hub.queue.add(media_id)
            self.queueChanged.emit()

    def _row_menu(self, row: dict, position) -> None:
        menu = QMenu(self)
        play = menu.addAction("Play")
        watched = menu.addAction("Unmark as Watched" if row.get("watched") else "Mark as Watched")
        fav = menu.addAction("Favorite")
        menu.addSeparator()
        stream = menu.addAction("Stream")
        convert = menu.addAction("Convert")
        menu.addSeparator()
        queue = menu.addAction("Add to Queue")
        pl_menu = menu.addMenu("Add to Playlist")
        pl_actions = {}
        for tab in self.hub.playlists.tabs():
            act = pl_menu.addAction(str(tab["name"]))
            pl_actions[act] = int(tab["id"])
        menu.addSeparator()
        show_folder = menu.addAction("Show in File Explorer")
        path = str(row.get("path") or "")
        show_folder.setEnabled(bool(path and not path.startswith("demo://") and Path(path).exists()))
        add_sub = menu.addAction("Add Subtitle Tracks")
        add_aud = menu.addAction("Add Audio Tracks")
        menu.addSeparator()
        details = menu.addAction("Properties && Metadata")
        chosen = menu.exec(position)
        media_id = int(row.get("id") or 0)
        if chosen is play:
            self.playMedia.emit(row)
        elif chosen is watched and media_id:
            new_val = 0 if row.get("watched") else 1
            self.hub.db.execute("UPDATE watch_history SET watched=? WHERE media_id=?", (new_val, media_id))
            self.refresh()
        elif chosen is fav:
            self._toggle_bookmark(row)
        elif chosen is stream:
            self.actionRequested.emit("open_network", row)
        elif chosen is convert:
            self.actionRequested.emit("convert", row)
        elif chosen is queue:
            self._queue_row(row)
        elif chosen in pl_actions and media_id:
            self.hub.playlists.add_item(pl_actions[chosen], media_id)
        elif chosen is show_folder and path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))
        elif chosen is add_sub:
            self.actionRequested.emit("subtitles", row)
        elif chosen is add_aud:
            self.actionRequested.emit("audio", row)
        elif chosen is details:
            from ..windows.dialogs import MediaPropertiesDialog
            MediaPropertiesDialog(row, self).exec()

    def _mini_action(self, action: str) -> None:
        self.playMedia.emit({"__action": action})

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.mini.move(self.width() - self.mini.width() - 22,
                       max(18, self.height() - self.mini.height() - 108))
        if self.view_mode == "grid" and self.width() > 0:
            self._resize_timer.start(80)

    def _relayout(self) -> None:
        width = max(660, self.scroll.viewport().width() - 48)
        columns = max(2, min(5, width // 292))
        if columns != self._grid_columns:
            self._populate()

    # -- drag and drop ---------------------------------------------------
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasFormat("application/x-ar-media"):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        if event.mimeData().hasFormat("application/x-ar-media"):
            try:
                media_id = int(bytes(event.mimeData().data("application/x-ar-media")).decode())
            except ValueError:
                media_id = 0
            if media_id:
                self.hub.queue.add(media_id)
                self.queueChanged.emit()
                event.acceptProposedAction()
