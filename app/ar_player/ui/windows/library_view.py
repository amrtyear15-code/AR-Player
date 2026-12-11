"""Full-window dual-mode library with docked mini-player and 16 sort orders."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

from PyQt6.QtCore import QPoint, QRect, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QDragEnterEvent, QDropEvent
from PyQt6.QtWidgets import (QButtonGroup, QGridLayout, QHBoxLayout, QLabel,
                             QLineEdit, QMenu, QPushButton, QScrollArea,
                             QSizePolicy, QVBoxLayout, QWidget)

from ...constants import SORT_OPTIONS
from ...db.repositories import RepositoryHub
from ...i18n import translate_widget_tree, translator
from ..theme import theme
from ..theme.icons import IconFactory
from ..widgets.artwork import paint_artwork
from ..widgets.common import (Divider, IconButton, TagLabel, exec_anchored_menu,
                              exec_menu_at)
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
    networkAddRequested = pyqtSignal(str)

    def __init__(self, hub: RepositoryHub, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.hub = hub
        self.kind = "videos"
        self.sort_name = "Unwatched First"
        self.view_mode = "grid"
        self.filter_name = "All"
        self.search_text = ""
        self._selected_playlist_id = 0
        self._folder_path: str | None = None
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
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.timeout.connect(self._relayout)
        self.set_kind("videos")
        translate_widget_tree(self)

    # -- public ----------------------------------------------------------
    def set_kind(self, kind: str) -> None:
        self.kind = kind
        if hasattr(self, "back"):
            self.back.set_icon_name("forward" if translator().is_rtl else "back")
            self.forward.set_icon_name("back" if translator().is_rtl else "forward")
        titles = {"videos": "Videos", "music": "Music", "recent": "Recent",
                  "network": "Network Streams", "playlists": "Playlists",
                  "home": "Library"}
        self.heading.setText(titles.get(kind, "Library"))
        special = kind in {"network", "playlists"}
        self.view_group.setExclusive(True)
        for widget in (self.grid_button, self.list_button, self.sort_button,
                       self.filter_button, self.add_button):
            widget.setVisible(not special)
        self.search.setVisible(kind in {"videos", "music", "recent", "network"})
        self._selected_playlist_id = 0
        if kind != "videos":
            self._folder_path = None
        self.refresh()

    def retranslate(self) -> None:
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if translator().is_rtl
            else Qt.LayoutDirection.LeftToRight)
        self.back.set_icon_name("forward" if translator().is_rtl else "back")
        self.forward.set_icon_name("back" if translator().is_rtl else "forward")
        translate_widget_tree(self)
        self.refresh()

    def set_now_playing(self, media: dict, position: float, duration: float,
                        paused: bool, muted: bool = False) -> None:
        self.mini.set_media(media, position, duration, paused, muted)

    def update_media_progress(self, media_id: int, position: float, duration: float) -> None:
        if duration <= 0:
            return
        percent = position / duration
        for card in self._cards:
            if int(card.row.get("id") or 0) == media_id:
                row = dict(card.row)
                row.update(position_sec=position, duration_sec=duration,
                           percent=percent, progress=percent)
                card.set_row(row)

    def refresh(self) -> None:
        self._rebuild_crumbs()
        self._rebuild_chips()
        rows = self._load_rows()
        self._rows = rows if self.kind == "playlists" else self._sorted(rows)
        self.count_label.setText(
            translator().t("{count} items", "{count} items").format(count=len(self._rows)))
        self._populate()
        translate_widget_tree(self)

    def _load_rows(self) -> list:
        if self.kind == "network":
            return self._network_rows()
        if self.kind == "playlists":
            tabs = self.hub.playlists.tabs()
            if not tabs:
                return []
            if not any(int(tab["id"]) == self._selected_playlist_id for tab in tabs):
                active = self.hub.playlists.active_tab()
                self._selected_playlist_id = int(
                    active["id"] if active else tabs[0]["id"])
            rows = self.hub.playlists.items(self._selected_playlist_id)
            search = self.search_text.lower().strip()
            return [row for row in rows if not search or search in str(
                row["title"] or "").lower()]

        kind = "audio" if self.kind == "music" else "video"
        rows = self.hub.media.with_progress(kind, 400)
        if self.kind in {"videos", "music"}:
            rows = [row for row in rows if row["path"] and Path(row["path"]).is_file()]
        if self.kind == "videos" and self._folder_path:
            folder = Path(self._folder_path)
            rows = [row for row in rows if self._is_in_folder(Path(row["path"]), folder)]
        search = self.search_text.lower().strip()
        if search:
            rows = [r for r in rows if search in " ".join(
                str(r[k] or "") for k in ("title", "series", "artist", "album")).lower()]
        if self.kind == "recent":
            rows = self.hub.watch.history(80)
            if search:
                rows = [r for r in rows if search in " ".join(
                    str(r[k] or "") for k in ("title", "series", "artist", "album")).lower()]
        if self.filter_name == "Unwatched":
            rows = [r for r in rows if not r["watched"] and (r["percent"] or 0) < 0.95]
        elif self.filter_name == "Watched":
            rows = [r for r in rows if r["watched"]]
        elif self.filter_name == "Series":
            rows = [r for r in rows if r["series"]]
        elif self.filter_name == "Movies":
            rows = [r for r in rows if not r["series"]]
        return list(rows)

    def _network_rows(self) -> list[dict]:
        rows: list[dict] = []
        seen: set[str] = set()
        for row in self.hub.media.with_progress(None, 500):
            url = str(row["uri"] or row["path"] or "")
            if urlparse(url).scheme.lower() not in {"http", "https", "rtsp"}:
                continue
            seen.add(url)
            rows.append(dict(row))
        for channel in self.hub.iptv.channels():
            url = str(channel["url"] or "")
            if not url or url in seen:
                continue
            rows.append({
                "id": 0, "title": channel["name"] or url, "path": url, "uri": url,
                "kind": "video", "series": channel["group_name"], "duration_sec": 0,
                "position_sec": 0, "percent": 0, "watched": 0,
            })
        search = self.search_text.lower().strip()
        if search:
            rows = [row for row in rows if search in " ".join(
                (str(row.get("title") or ""), str(row.get("series") or ""),
                 str(row.get("path") or "")).lower())]
        return rows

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
        if self.kind == "network":
            self.section_label.hide()
            self._populate_network()
            return
        if self.kind == "playlists":
            self.section_label.hide()
            self._populate_playlists()
            return
        self.section_label.show()
        if self.kind == "music":
            self.section_label.setText("Albums & tracks")
        elif self._rows and self._rows[0]["series"]:
            series = self._rows[0]["series"]
            season = translator().t("Season {number}", "Season {number}").format(number=1)
            self.section_label.setText(f"{series}  ·  {season}")
        else:
            self.section_label.setText("All media" if self._rows else "Nothing here yet")
        self.section_label.setVisible(bool(self._rows))
        if self.kind == "music" and self.filter_name in {"Albums", "Artists"}:
            self._populate_music_groups()
            return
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
            row_offset = self._populate_video_folders(columns)
            for index, row in enumerate(self._rows):
                card = MediaCard(dict(row), width=int((width - (columns - 1) * 16) / columns))
                card.activated.connect(self.playMedia)
                card.bookmarkClicked.connect(self._toggle_bookmark)
                card.queueClicked.connect(self._queue_row)
                card.menuRequested.connect(self._row_menu)
                is_bookmarked = bool(self.hub.bookmarks.list(int(row["id"])))
                card.set_bookmarked(is_bookmarked)
                self.grid.addWidget(card, row_offset + index // columns, index % columns)
                self._cards.append(card)
            for column in range(columns):
                self.grid.setColumnStretch(column, 1)
        else:
            row_offset = self._populate_video_folders(1)
            for index, row in enumerate(self._rows):
                item = MediaRow(dict(row), 62)
                item.activated.connect(self.playMedia)
                item.menuRequested.connect(self._row_menu)
                self.grid.addWidget(item, row_offset + index, 0)
            self.grid.setColumnStretch(0, 1)

    @staticmethod
    def _is_in_folder(path: Path, folder: Path) -> bool:
        try:
            return path.parent == folder or folder in path.parents
        except (OSError, ValueError):
            return False

    def _populate_video_folders(self, columns: int) -> int:
        if self.kind != "videos":
            return 0
        roots = [Path(root["path"]).expanduser() for root in self.hub.library.roots()]
        folders: set[Path] = set()
        current = Path(self._folder_path).expanduser() if self._folder_path else None
        for row in self._rows:
            parent = Path(row["path"]).parent
            if current is not None:
                try:
                    relative = parent.relative_to(current)
                except ValueError:
                    continue
                if relative.parts:
                    folders.add(current / relative.parts[0])
                continue
            matching_roots = [root for root in roots if parent == root or root in parent.parents]
            if matching_roots:
                root = max(matching_roots, key=lambda item: len(item.parts))
                try:
                    relative = parent.relative_to(root)
                    folders.add(root if not relative.parts else root / relative.parts[0])
                except ValueError:
                    continue
        if not folders:
            return 0
        panel = QWidget()
        layout = QHBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 6)
        layout.setSpacing(8)
        for folder in sorted(folders, key=lambda value: str(value).lower()):
            button = QPushButton(f"📁  {folder.name or str(folder)}")
            button.setProperty("variant", "outline")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(
                lambda checked=False, selected=str(folder): self._browse_folder(selected))
            layout.addWidget(button)
        layout.addStretch(1)
        self.grid.addWidget(panel, 0, 0, 1, max(1, columns))
        return 1

    def _browse_folder(self, path: str) -> None:
        self._folder_path = path
        self.refresh()

    def browse_folder(self, path: str) -> None:
        self.set_kind("videos")
        self._browse_folder(path)

    def _browse_parent_folder(self) -> None:
        if not self._folder_path:
            return
        parent = Path(self._folder_path).parent
        roots = {Path(root["path"]).expanduser()
                 for root in self.hub.library.roots()}
        self._folder_path = None if parent in roots else str(parent)
        self.refresh()

    def _populate_music_groups(self) -> None:
        field = "album" if self.filter_name == "Albums" else "artist"
        groups: dict[str, list[dict]] = {}
        for row in self._rows:
            name = str(row[field] or "").strip()
            if name:
                groups.setdefault(name, []).append(dict(row))
        if not groups:
            label = translator().t("No {filter} found in your music library.",
                                   "No {filter} found in your music library.")
            filter_label = translator().t(self.filter_name, self.filter_name).lower()
            hint = QLabel(label.format(filter=filter_label))
            hint.setObjectName("Muted")
            self.grid.addWidget(hint, 0, 0)
            return
        for index, (name, tracks) in enumerate(sorted(groups.items())):
            count = translator().t("{count} tracks", "{count} tracks").format(
                count=len(tracks))
            label = f"{name}  ·  {count}" if field == "album" else name
            button = QPushButton(label)
            button.setProperty("variant", "outline")
            button.setMinimumHeight(72)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda checked=False, value=name: self._open_music_group(value))
            self.grid.addWidget(button, index // 3, index % 3)
        for column in range(3):
            self.grid.setColumnStretch(column, 1)

    def _open_music_group(self, name: str) -> None:
        self.filter_name = "All"
        self.search.setText(name)
        if self.search.text() == name:
            self.refresh()

    def _populate_network(self) -> None:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        form = QHBoxLayout()
        self.network_url = QLineEdit()
        self.network_url.setPlaceholderText("Enter a stream URL (HTTP, HTTPS, RTSP, M3U8)")
        self.network_url.returnPressed.connect(self._add_network_stream)
        add = QPushButton("+ Add Network Stream")
        add.setProperty("variant", "primary")
        add.clicked.connect(self._add_network_stream)
        form.addWidget(self.network_url, 1)
        form.addWidget(add)
        layout.addLayout(form)
        for row in self._rows:
                item = MediaRow(dict(row), 62)
                item.activated.connect(self.playMedia)
                layout.addWidget(item)
        if not self._rows:
                hint = QLabel("No saved network streams yet. Add a URL above.")
                hint.setObjectName("Muted")
                layout.addWidget(hint)
        layout.addStretch(1)
        self.grid.addWidget(panel, 0, 0, 1, max(1, self._grid_columns))
        self.grid.setColumnStretch(0, 1)

    def _add_network_stream(self) -> None:
        url = self.network_url.text().strip()
        if url:
                self.networkAddRequested.emit(url)

    def _populate_playlists(self) -> None:
        panel = QWidget()
        layout = QHBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(18)
        playlist_column = QVBoxLayout()
        create = QPushButton("+ Create Playlist")
        create.setProperty("variant", "primary")
        create.clicked.connect(lambda: self.addRequested.emit("playlists"))
        playlist_column.addWidget(create)
        tabs = self.hub.playlists.tabs()
        for tab in tabs:
                playlist_id = int(tab["id"])
                button = QPushButton(str(tab["name"]))
                button.setCheckable(True)
                button.setChecked(playlist_id == self._selected_playlist_id)
                button.setProperty("variant", "ghost")
                button.clicked.connect(
                    lambda checked=False, selected=playlist_id: self._select_playlist(selected))
                playlist_column.addWidget(button)
        playlist_column.addStretch(1)
        layout.addLayout(playlist_column, 1)

        tracks = QVBoxLayout()
        selected = next((tab for tab in tabs
                             if int(tab["id"]) == self._selected_playlist_id), None)
        title = QLabel(str(selected["name"]) if selected else "Your playlists")
        title.setObjectName("H2")
        tracks.addWidget(title)
        for row in self._rows:
                item = MediaRow(dict(row), 62)
                item.activated.connect(self.playMedia)
                item.menuRequested.connect(self._playlist_item_menu)
                tracks.addWidget(item)
        if not self._rows:
                hint = QLabel("This playlist is empty. Add tracks from a media item's menu.")
                hint.setObjectName("Muted")
                tracks.addWidget(hint)
        tracks.addStretch(1)
        layout.addLayout(tracks, 3)
        self.grid.addWidget(panel, 0, 0, 1, max(1, self._grid_columns))
        self.grid.setColumnStretch(0, 1)

    def _select_playlist(self, playlist_id: int) -> None:
        self._selected_playlist_id = playlist_id
        self.refresh()

    def _playlist_item_menu(self, row: dict, position) -> None:
        item_id = int(row.get("item_id") or 0)
        if not item_id:
                return
        menu = QMenu(self)
        remove = menu.addAction("Remove from Playlist")
        if exec_menu_at(menu, position) is remove:
                self.hub.playlists.remove_item(item_id)
                self.refresh()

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
        if self.kind == "videos" and self._folder_path:
            parts.append(Path(self._folder_path).name or self._folder_path)
        if self._rows and self._rows[0]["series"]:
            parts += [str(self._rows[0]["series"]), "S01"]
        for index, part in enumerate(parts):
            button = QPushButton(part)
            button.setProperty("variant", "ghost")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet("padding:3px 5px; font-size:12px;")
            if self.kind == "videos" and self._folder_path and index == len(parts) - 1:
                button.clicked.connect(self._browse_parent_folder)
            else:
                button.clicked.connect(lambda checked=False, p=part: self._breadcrumb(p))
            self.crumbs_layout.addWidget(button)
            if index < len(parts) - 1:
                chevron = QLabel()
                chevron.setPixmap(IconFactory.pixmap(
                    "chevron_left" if translator().is_rtl else "chevron_right",
                    10, theme().muted, theme().accent))
                self.crumbs_layout.addWidget(chevron)

    def _rebuild_chips(self) -> None:
        while self.chips_layout.count():
            item = self.chips_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        if self.kind in {"network", "playlists"}:
            chips = ()
        elif self.kind == "music":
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
            self._folder_path = None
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
        translate_widget_tree(menu)
        exec_anchored_menu(menu, self.sort_button)

    def _apply_sort(self, name: str) -> None:
        self.sort_name = name
        self.sort_button.setText(f"  {translator().t(name, name)}")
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
        translate_widget_tree(menu)
        exec_anchored_menu(menu, self.filter_button)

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
        show_folder.setEnabled(bool(path and Path(path).exists()))
        add_sub = menu.addAction("Add Subtitle Tracks")
        add_aud = menu.addAction("Add Audio Tracks")
        menu.addSeparator()
        details = menu.addAction("Properties && Metadata")
        translate_widget_tree(menu)
        chosen = exec_menu_at(menu, position)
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
            self.hub.playlists.add(pl_actions[chosen], media_id)
        elif chosen is show_folder and path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))
        elif chosen is add_sub:
            self.actionRequested.emit("subtitles", row)
        elif chosen is add_aud:
            self.actionRequested.emit("audio", row)
        elif chosen is details:
            self.actionRequested.emit("properties", row)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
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
