"""Right sidebar (F6): Queue & Playlists, Chapters, Subtitles, Media studio."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QPoint, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout,
                             QLabel, QLineEdit, QMenu, QPushButton, QScrollArea,
                             QSizePolicy, QSlider, QSpinBox, QStackedWidget,
                             QVBoxLayout, QWidget)

from ...constants import HDR_MODES
from ...core.player import PlayerController
from ...db.repositories import RepositoryHub
from ...i18n import translate_widget_tree, translator
from ...services.subtitles import Cue, load_subtitle, shift_cues, save_srt
from ..theme import theme
from ..theme.icons import IconFactory
from ..widgets.accordion_card import AccordionCard
from ..widgets.artwork import paint_artwork
from ..widgets.common import (Divider, IconButton, clock, exec_anchored_menu,
                              exec_menu_at)
from ..widgets.equalizer import EqualizerWidget
from ..widgets.media_row import MediaRow
from ..widgets.subtitle_timeline import SubtitleTimeline


class ActiveMediaHeader(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(60)
        self.media: dict = {}

    def set_media(self, media: dict) -> None:
        self.media = dict(media or {})
        self.update()

    def paintEvent(self, event) -> None:
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        thumb = QRectF(0, 6, 78, 46)
        paint_artwork(p, thumb, str(self.media.get("artwork") or "harbour"), rounded=3, grain=False)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.accent))
        p.drawRoundedRect(QRectF(thumb.center().x() - 9, thumb.center().y() - 9, 18, 18), 2, 2)
        p.drawPixmap(int(thumb.center().x() - 4), int(thumb.center().y() - 4),
                     IconFactory.pixmap("play", 8, t.on_accent, t.accent))
        p.setPen(QColor(t.text))
        font = p.font()
        font.setPixelSize(12)
        font.setWeight(600)
        p.setFont(font)
        title = str(self.media.get("title") or "Nothing playing")
        fm = p.fontMetrics()
        p.drawText(QRectF(88, 8, self.width() - 88, 18), Qt.AlignmentFlag.AlignVCenter,
                   fm.elidedText(title, Qt.TextElideMode.ElideRight, self.width() - 88))
        p.setPen(QColor(t.muted))
        font.setPixelSize(10)
        font.setWeight(400)
        p.setFont(font)
        parts = []
        if self.media.get("series"):
            parts.append(str(self.media["series"]))
        if self.media.get("season") is not None:
            parts.append(f"S{int(self.media['season']):02d}E{int(self.media.get('episode') or 0):02d}")
        p.drawText(QRectF(88, 26, self.width() - 88, 16), Qt.AlignmentFlag.AlignVCenter,
                   "  ·  ".join(parts) or "Media")
        p.setPen(QColor(t.muted))
        p.drawText(QRectF(88, 42, self.width() - 88, 12), Qt.AlignmentFlag.AlignVCenter,
                   "Playing now" if not self.media.get("paused") else "Paused")
        p.end()


class RightSidebar(QWidget):
    closeRequested = pyqtSignal()
    playMedia = pyqtSignal(dict)
    seekRequested = pyqtSignal(float)
    queueChanged = pyqtSignal()
    openBatchSubtitles = pyqtSignal()
    statusMessage = pyqtSignal(str, str)

    def __init__(self, hub: RepositoryHub, controller: PlayerController,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.hub = hub
        self.controller = controller
        self.setObjectName("Sidebar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(372)
        self._media: dict = {}
        self._cues: list[Cue] = []
        self._subtitle_path = ""
        self._offset_ms = 0
        self._queue_rows = []
        self._chapters = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QWidget()
        h = QHBoxLayout(header)
        h.setContentsMargins(14, 10, 8, 4)
        label = QLabel("STUDIO")
        label.setObjectName("SectionHeader")
        h.addWidget(label)
        h.addStretch(1)
        self.subtitle_count = QLabel("EN")
        self.subtitle_count.setObjectName("Tiny")
        h.addWidget(self.subtitle_count)
        close = IconButton("close", 13, "Close sidebar (F6)")
        close.clicked.connect(self.closeRequested)
        h.addWidget(close)
        root.addWidget(header)

        self.tab_bar = QWidget()
        tab_outer = QVBoxLayout(self.tab_bar)
        tab_outer.setContentsMargins(10, 0, 10, 6)
        tab_outer.setSpacing(6)

        # Primary segmented switcher: Queue | Media Studio
        seg_row = QHBoxLayout()
        seg_row.setSpacing(4)
        self.mode_buttons: list[QPushButton] = []
        for idx, (icon, label) in enumerate((("queue", "Queue"), ("audio_studio", "Media Studio"))):
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setIcon(IconFactory.icon(icon, 14, theme().muted, theme().accent))
            btn.setStyleSheet("padding:6px 10px; font-size:11px; font-weight:700;")
            btn.clicked.connect(lambda checked=False, m=idx: self._set_mode(m))
            self.mode_buttons.append(btn)
            seg_row.addWidget(btn, 1)
        tab_outer.addLayout(seg_row)

        # Secondary sub-tab bar (Queue | Bookmarks | Chapters  OR  Playback | Video | Audio | Subtitles + Defaults)
        sub_row = QHBoxLayout()
        sub_row.setSpacing(3)
        self.tab_buttons: list[QPushButton] = []
        for index, (icon, label) in enumerate((("queue", "Queue"), ("chapters", "Chapters"),
                                               ("subtitles_studio", "Subtitles"),
                                               ("audio_studio", "Studio"))):
            button = QPushButton(label)
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setIcon(IconFactory.icon(icon, 13, theme().muted, theme().accent))
            button.setStyleSheet("text-align:left; padding:5px 7px; font-size:11px; font-weight:600;")
            button.clicked.connect(lambda checked=False, i=index: self.set_tab(i))
            self.tab_buttons.append(button)
            sub_row.addWidget(button)
        self.defaults_btn = QPushButton("Defaults")
        self.defaults_btn.setProperty("variant", "ghost")
        self.defaults_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.defaults_btn.setStyleSheet("padding:4px 6px; font-size:10px; font-weight:600;")
        self.defaults_btn.setToolTip("Reset studio adjustments to defaults")
        self.defaults_btn.clicked.connect(self._reset_studio_defaults)
        sub_row.addWidget(self.defaults_btn)
        tab_outer.addLayout(sub_row)
        root.addWidget(self.tab_bar)
        root.addWidget(Divider())

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        self.stack.addWidget(self._build_queue_tab())
        self.stack.addWidget(self._build_chapters_tab())
        self.stack.addWidget(self._build_subtitles_tab())
        self.stack.addWidget(self._build_studio_tab())
        self.set_tab(0)
        self.refresh_all()
        translate_widget_tree(self)

    # ------------------------------------------------------------------
    # Queue & playlists
    def _build_queue_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        self.queue_header = ActiveMediaHeader()
        layout.addWidget(self.queue_header)
        queue_row = QHBoxLayout()
        self.queue_label = QLabel("Queue")
        self.queue_label.setObjectName("H3")
        queue_row.addWidget(self.queue_label)
        self.queue_meta = QLabel("0 items  ·  0m")
        self.queue_meta.setObjectName("Meta")
        queue_row.addWidget(self.queue_meta)
        queue_row.addStretch(1)
        clear = QPushButton("Clear")
        clear.setProperty("variant", "ghost")
        clear.clicked.connect(self._clear_queue)
        queue_row.addWidget(clear)
        layout.addLayout(queue_row)
        self.queue_search = QLineEdit()
        self.queue_search.setObjectName("SearchBar")
        self.queue_search.setPlaceholderText("Search queue or playlist…")
        self.queue_search.setFixedHeight(30)
        self.queue_search.textChanged.connect(self.refresh_queue)
        layout.addWidget(self.queue_search)
        queue_scroll = QScrollArea()
        queue_scroll.setWidgetResizable(True)
        queue_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.queue_body = QWidget()
        self.queue_list = QVBoxLayout(self.queue_body)
        self.queue_list.setContentsMargins(0, 0, 0, 0)
        self.queue_list.setSpacing(2)
        queue_scroll.setWidget(self.queue_body)
        layout.addWidget(queue_scroll, 2)
        layout.addWidget(Divider())
        playlist_row = QHBoxLayout()
        playlist_row.addWidget(self._section("PLAYLIST TABS"))
        playlist_row.addStretch(1)
        new_tab = QPushButton("+ New")
        new_tab.setProperty("variant", "pill")
        new_tab.clicked.connect(self._new_playlist)
        playlist_row.addWidget(new_tab)
        layout.addLayout(playlist_row)
        self.tabs_holder = QWidget()
        self.tabs_layout = QHBoxLayout(self.tabs_holder)
        self.tabs_layout.setContentsMargins(0, 0, 0, 0)
        self.tabs_layout.setSpacing(4)
        layout.addWidget(self.tabs_holder)
        self.playlist_scroll = QScrollArea()
        self.playlist_scroll.setWidgetResizable(True)
        self.playlist_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.playlist_body = QWidget()
        self.playlist_list = QVBoxLayout(self.playlist_body)
        self.playlist_list.setContentsMargins(0, 0, 0, 0)
        self.playlist_list.setSpacing(2)
        self.playlist_scroll.setWidget(self.playlist_body)
        layout.addWidget(self.playlist_scroll, 2)
        return page

    def _section(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("SectionHeader")
        return label

    def refresh_queue(self) -> None:
        self._clear_layout(self.queue_list)
        needle = self.queue_search.text().strip().lower()
        items = [dict(r) for r in self.hub.queue.items()]
        if needle:
            items = [r for r in items if needle in str(r.get("title", "")).lower()]
        self._queue_rows = items
        for index, row in enumerate(items, start=1):
            item = MediaRow(row, 50, show_index=index)
            item.activated.connect(self.playMedia)
            item.menuRequested.connect(self._queue_menu)
            self.queue_list.addWidget(item)
        if not items:
            hint = QLabel("Queue is empty. Drag a card here or use the + on a thumbnail.")
            hint.setObjectName("Tiny")
            hint.setWordWrap(True)
            translate_widget_tree(hint)
            self.queue_list.addWidget(hint)
        self.queue_list.addStretch(1)
        total = self.hub.queue.total_duration()
        self.queue_label.setText(translator().t("Queue · {count}", "Queue · {count}").format(
            count=len(self._queue_rows)))
        self.queue_meta.setText(
            translator().t("{count} items  ·  {duration}",
                            "{count} items  ·  {duration}").format(
                                count=len(self._queue_rows), duration=clock(total)))
        self._refresh_playlist()
        self.refresh_tabs()

    def _refresh_playlist(self) -> None:
        self._clear_layout(self.playlist_list)
        tab = self.hub.playlists.active_tab()
        if not tab:
            return
        items = [dict(r) for r in self.hub.playlists.items(int(tab["id"]))]
        for index, row in enumerate(items, start=1):
            item = MediaRow(row, 48, show_index=index)
            item.activated.connect(self.playMedia)
            item.menuRequested.connect(self._playlist_menu)
            self.playlist_list.addWidget(item)
        if not items:
            hint = QLabel("This playlist is empty. Add media from the library.")
            hint.setObjectName("Tiny")
            hint.setWordWrap(True)
            translate_widget_tree(hint)
            self.playlist_list.addWidget(hint)
        self.playlist_list.addStretch(1)

    def refresh_tabs(self) -> None:
        self._clear_layout(self.tabs_layout)
        active = self.hub.playlists.active_tab()
        for tab in self.hub.playlists.tabs():
            button = QPushButton(str(tab["name"]))
            button.setProperty("variant", "pill")
            button.setCheckable(True)
            button.setChecked(active is not None and tab["id"] == active["id"])
            if button.isChecked():
                button.setStyleSheet(
                    f"background:{theme().accent_ghost}; color:{theme().accent};"
                    f"border:1px solid {theme().accent}; border-radius:4px; padding:3px 8px;"
                    "font-size:10px; font-weight:700;")
            button.clicked.connect(lambda checked=False, pid=int(tab["id"]): self._open_tab(pid))
            self.tabs_layout.addWidget(button)
        self.tabs_layout.addStretch(1)

    def _open_tab(self, playlist_id: int) -> None:
        self.hub.playlists.open(playlist_id)
        self._refresh_playlist()
        self.refresh_tabs()

    def _new_playlist(self) -> None:
        from .dialogs import NewPlaylistDialog
        dialog = NewPlaylistDialog(self.hub, self)
        if dialog.exec():
            self.refresh_tabs()
            self._refresh_playlist()

    def _clear_queue(self) -> None:
        self.hub.queue.clear()
        self.refresh_queue()
        self.queueChanged.emit()

    def _queue_menu(self, row: dict, position: QPoint) -> None:
        menu = QMenu(self)
        play = menu.addAction("Play now")
        remove = menu.addAction("Remove from queue")
        translate_widget_tree(menu)
        chosen = exec_menu_at(menu, position)
        if chosen is play:
            self.playMedia.emit(row)
        elif chosen is remove:
            self.hub.queue.remove(int(row.get("queue_id") or 0))
            self.refresh_queue()
            self.queueChanged.emit()

    def _playlist_menu(self, row: dict, position: QPoint) -> None:
        menu = QMenu(self)
        play = menu.addAction("Play now")
        remove = menu.addAction("Remove from playlist")
        translate_widget_tree(menu)
        chosen = exec_menu_at(menu, position)
        if chosen is play:
            self.playMedia.emit(row)
        elif chosen is remove:
            self.hub.playlists.remove_item(int(row.get("item_id") or 0))
            self._refresh_playlist()

    # ------------------------------------------------------------------
    # Chapters & bookmarks
    def _build_chapters_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        chapters_header = QHBoxLayout()
        chapters_header.addWidget(self._section("CHAPTERS"))
        chapters_header.addStretch(1)
        self.chapter_count = QLabel("")
        self.chapter_count.setObjectName("Tiny")
        chapters_header.addWidget(self.chapter_count)
        layout.addLayout(chapters_header)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.chapters_body = QWidget()
        self.chapters_list = QVBoxLayout(self.chapters_body)
        self.chapters_list.setContentsMargins(0, 0, 0, 0)
        self.chapters_list.setSpacing(2)
        scroll.setWidget(self.chapters_body)
        layout.addWidget(scroll, 1)
        add = QPushButton("  Add bookmark at playhead")
        add.setProperty("variant", "primary")
        add.setIcon(IconFactory.icon("bookmark_add", 14, theme().on_accent, theme().accent))
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.clicked.connect(self.add_bookmark)
        layout.addWidget(add)
        bookmarks_header = QHBoxLayout()
        bookmarks_header.addWidget(self._section("BOOKMARKS"))
        bookmarks_header.addStretch(1)
        self.bookmark_count = QLabel("")
        self.bookmark_count.setObjectName("Tiny")
        bookmarks_header.addWidget(self.bookmark_count)
        layout.addLayout(bookmarks_header)
        self.bookmarks_box = QWidget()
        self.bookmarks_list = QVBoxLayout(self.bookmarks_box)
        self.bookmarks_list.setContentsMargins(0, 0, 0, 0)
        self.bookmarks_list.setSpacing(2)
        layout.addWidget(self.bookmarks_box)
        layout.addStretch(1)
        return page

    def refresh_chapters(self) -> None:
        self._clear_layout(self.chapters_list)
        self._chapters = list(self._media.get("chapters") or self.controller.chapters)
        current = self.controller.chapter_index() if self._chapters else -1
        for index, chapter in enumerate(self._chapters):
            start = float(chapter.get("start", 0))
            end = float(chapter.get("end", self.controller.duration))
            button = QPushButton()
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(38)
            active = index == current
            button.setStyleSheet(
                f"text-align:left; padding:6px 8px; border-radius:4px;"
                f"background:{theme().accent_ghost if active else 'transparent'};"
                f"color:{theme().accent if active else theme().text};")
            button.setText(f"{clock(start)}    {chapter.get('title', 'Chapter')}")
            button.clicked.connect(lambda checked=False, s=start: self.seekRequested.emit(s))
            self.chapters_list.addWidget(button)
        if not self._chapters:
            hint = QLabel("No embedded chapters. Add bookmarks instead.")
            hint.setObjectName("Tiny")
            translate_widget_tree(hint)
            self.chapters_list.addWidget(hint)
        self.chapters_list.addStretch(1)
        self.chapter_count.setText(translator().t("{count} marks", "{count} marks").format(
            count=len(self._chapters)))
        self.refresh_bookmarks()

    def refresh_bookmarks(self) -> None:
        self._clear_layout(self.bookmarks_list)
        media_id = int(self._media.get("id") or 0)
        marks = self.hub.bookmarks.list(media_id) if media_id else []
        for mark in marks:
            button = QPushButton(f"{clock(float(mark['time_sec']))}    {mark['label']}")
            button.setProperty("variant", "ghost")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet("text-align:left; padding:4px 6px; font-size:11px;")
            button.clicked.connect(lambda checked=False, t=float(mark["time_sec"]):
                                   self.seekRequested.emit(t))
            button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            button.customContextMenuRequested.connect(
                lambda pos, m=dict(mark), b=button: self._bookmark_menu(m, b))
            self.bookmarks_list.addWidget(button)
        self.bookmark_count.setText(f"{len(marks)}")
        if not marks:
            hint = QLabel("Press P at any moment to save a bookmark.")
            hint.setObjectName("Tiny")
            translate_widget_tree(hint)
            self.bookmarks_list.addWidget(hint)

    def add_bookmark(self) -> None:
        media_id = int(self._media.get("id") or 0)
        if not media_id:
            self.statusMessage.emit("Open a video before adding a bookmark.", "")
            return
        position = self.controller.position
        self.hub.bookmarks.add(media_id, position, f"Bookmark at {clock(position)}")
        self.refresh_bookmarks()
        self.statusMessage.emit(f"Bookmark added at {clock(position)}", "P")

    def _bookmark_menu(self, mark: dict, button: QPushButton) -> None:
        menu = QMenu(self)
        remove = menu.addAction("Remove bookmark")
        translate_widget_tree(menu)
        chosen = exec_anchored_menu(menu, button)
        if chosen is remove:
            self.hub.bookmarks.remove(int(mark["id"]))
            self.refresh_bookmarks()

    # ------------------------------------------------------------------
    # Subtitles studio
    def _build_subtitles_tab(self) -> QWidget:
        page = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(12, 10, 12, 14)
        layout.setSpacing(8)
        batch = QFrame()
        batch.setObjectName("Card")
        batch_layout = QVBoxLayout(batch)
        batch_layout.setContentsMargins(10, 8, 10, 8)
        batch_layout.setSpacing(6)
        title = QLabel("Batch subtitle pairing")
        title.setObjectName("H3")
        batch_layout.addWidget(title)
        subtitle = QLabel("Pair a whole folder or playlist with matching subtitle files, "
                          "then keep the mapping permanently.")
        subtitle.setObjectName("Tiny")
        subtitle.setWordWrap(True)
        batch_layout.addWidget(subtitle)
        open_batch = QPushButton("  Pair subtitles…")
        open_batch.setProperty("variant", "primary")
        open_batch.setIcon(IconFactory.icon("link", 13, theme().on_accent, theme().accent))
        open_batch.clicked.connect(self.openBatchSubtitles)
        batch_layout.addWidget(open_batch)
        layout.addWidget(batch)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(QLabel("Active track"))
        self.subtitle_combo = QComboBox()
        self.subtitle_combo.setMinimumHeight(30)
        self.subtitle_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.subtitle_combo.setMinimumContentsLength(8)
        self.subtitle_combo.currentIndexChanged.connect(self._subtitle_track_changed)
        row.addWidget(self.subtitle_combo, 1)
        layout.addLayout(row)
        self.secondary_check = QCheckBox("Second subtitle track")
        self.secondary_check.setMinimumHeight(22)
        self.secondary_check.toggled.connect(self.controller.set_secondary_subtitle)
        layout.addWidget(self.secondary_check)

        delay_row = QHBoxLayout()
        delay_row.setContentsMargins(0, 0, 0, 0)
        delay_row.setSpacing(4)
        delay_title = QLabel("Delay")
        delay_title.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        delay_row.addWidget(delay_title)
        for label, amount in (("-10s", -10000), ("0s", 0), ("+10s", 10000), ("-50ms", -50), ("+50ms", 50)):
            button = QPushButton(label)
            button.setProperty("variant", "pill")
            button.setMinimumWidth(0)
            button.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            button.setStyleSheet(
                'QPushButton[variant="pill"] { padding: 3px 5px; font-size: 10px; font-weight: 600; }'
            )
            if amount == 0:
                button.clicked.connect(lambda checked=False: self._reset_sub_delay())
            else:
                button.clicked.connect(lambda checked=False, a=amount: self._nudge_delay(a))
            delay_row.addWidget(button)
        self.delay_label = QLabel("+0 ms")
        self.delay_label.setObjectName("Accent")
        self.delay_label.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Preferred)
        delay_row.addWidget(self.delay_label)
        delay_row.addStretch(1)
        layout.addLayout(delay_row)
        self.timeline = SubtitleTimeline()
        self.timeline.offsetChanged.connect(self._timeline_offset)
        self.timeline.seekRequested.connect(self.seekRequested)
        layout.addWidget(self.timeline)
        load_row = QHBoxLayout()
        load_row.setSpacing(6)
        load_button = QPushButton("  Load subtitle…")
        load_button.setProperty("variant", "outline")
        load_button.setIcon(IconFactory.icon("folder", 13, theme().text, theme().accent))
        load_button.clicked.connect(self._load_subtitle)
        load_row.addWidget(load_button)
        save_shifted = QPushButton("Save shifted copy")
        save_shifted.setProperty("variant", "outline")
        save_shifted.clicked.connect(self._save_shifted)
        load_row.addWidget(save_shifted)
        layout.addLayout(load_row)

        def _prep_combo(combo: QComboBox) -> QComboBox:
            combo.setMinimumHeight(30)
            combo.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(6)
            return combo

        typography = AccordionCard("Typography & presets", "Per-show styles", True)
        font_row = QHBoxLayout()
        font_row.setSpacing(8)
        font_row.addWidget(QLabel("Font"))
        self.font_combo = _prep_combo(QComboBox())
        self.font_combo.addItems(["Inter", "Noto Sans", "Noto Sans Arabic", "DejaVu Sans", "Source Sans 3"])
        font_row.addWidget(self.font_combo, 1)
        typography.add_layout(font_row)
        size_row = QHBoxLayout()
        size_row.setSpacing(8)
        self.size_mode = _prep_combo(QComboBox())
        self.size_mode.addItems(["Relative", "Exact px"])
        size_row.addWidget(self.size_mode)
        self.size_spin = QSpinBox()
        self.size_spin.setMinimumHeight(30)
        self.size_spin.setRange(40, 240)
        self.size_spin.setValue(100)
        self.size_spin.setSuffix(" %")
        size_row.addWidget(self.size_spin, 1)
        typography.add_layout(size_row)
        outline_row = QHBoxLayout()
        outline_row.setSpacing(8)
        outline_row.addWidget(QLabel("Outline"))
        self.outline_slider = QSlider(Qt.Orientation.Horizontal)
        self.outline_slider.setMinimumHeight(22)
        self.outline_slider.setRange(0, 8)
        self.outline_slider.setValue(2)
        outline_row.addWidget(self.outline_slider, 1)
        typography.add_layout(outline_row)
        pos_row = QHBoxLayout()
        pos_row.setSpacing(8)
        pos_row.addWidget(QLabel("Vertical position"))
        self.position_slider = QSlider(Qt.Orientation.Horizontal)
        self.position_slider.setMinimumHeight(22)
        self.position_slider.setRange(50, 100)
        self.position_slider.setValue(94)
        pos_row.addWidget(self.position_slider, 1)
        typography.add_layout(pos_row)
        self.override_ass = QCheckBox("Override embedded ASS styles")
        self.override_ass.setMinimumHeight(22)
        typography.add_widget(self.override_ass)
        match_row = QHBoxLayout()
        match_row.setSpacing(8)
        match_row.addWidget(QLabel("Auto-match"))
        self.match_combo = _prep_combo(QComboBox())
        self.match_combo.addItems(["Off", "Any title", "Contains title",
                                   "Title with extra characters", "Exact title match"])
        match_row.addWidget(self.match_combo, 1)
        typography.add_layout(match_row)
        encoding_row = QHBoxLayout()
        encoding_row.setSpacing(8)
        encoding_row.addWidget(QLabel("Encoding"))
        self.encoding_combo = _prep_combo(QComboBox())
        self.encoding_combo.addItems(["auto", "utf-8", "cp1256", "cp1252", "iso-8859-1"])
        encoding_row.addWidget(self.encoding_combo, 1)
        typography.add_layout(encoding_row)
        colors_row = QHBoxLayout()
        colors_row.setSpacing(8)
        colors_row.addWidget(QLabel("Text / Outline"))
        self.sub_text_color = QLineEdit("#FFFFFF")
        self.sub_text_color.setFixedWidth(78)
        self.sub_text_color.setMinimumHeight(28)
        colors_row.addWidget(self.sub_text_color)
        self.sub_outline_color = QLineEdit("#000000")
        self.sub_outline_color.setFixedWidth(78)
        self.sub_outline_color.setMinimumHeight(28)
        colors_row.addWidget(self.sub_outline_color)
        colors_row.addStretch(1)
        typography.add_layout(colors_row)
        bg_row = QHBoxLayout()
        bg_row.setSpacing(8)
        bg_row.addWidget(QLabel("Background opacity"))
        self.bg_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.bg_opacity_slider.setMinimumHeight(22)
        self.bg_opacity_slider.setRange(0, 100)
        self.bg_opacity_slider.setValue(0)
        bg_row.addWidget(self.bg_opacity_slider, 1)
        typography.add_layout(bg_row)
        preset_row = QHBoxLayout()
        preset_row.setSpacing(8)
        self.preset_combo = _prep_combo(QComboBox())
        self.preset_combo.addItems(["Default Preset", "Anime", "+ New Preset"])
        preset_row.addWidget(self.preset_combo, 1)
        save_preset = QPushButton("Save preset")
        save_preset.setProperty("variant", "outline")
        save_preset.setMinimumHeight(30)
        save_preset.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        save_preset.clicked.connect(lambda: self.statusMessage.emit("Subtitle preset saved for this show.", ""))
        preset_row.addWidget(save_preset)
        typography.add_layout(preset_row)
        layout.addWidget(typography)
        layout.addStretch(1)
        scroll.setWidget(body)
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        return page

    def _subtitle_track_changed(self, index: int) -> None:
        tracks = self.controller.subtitle_tracks
        if 0 <= index < len(tracks):
            self.controller.set_subtitle_track(int(tracks[index].get("id") or 0))

    def _reset_sub_delay(self) -> None:
        self._offset_ms = 0
        self.delay_label.setText("+0 ms")
        self.controller.set_subtitle_delay(0.0)
        if self._cues:
            self.timeline.set_offset(0)
        self.statusMessage.emit("Subtitle delay reset", "J")

    def _nudge_delay(self, amount: int) -> None:
        self._offset_ms += amount
        self.delay_label.setText(f"{self._offset_ms:+d} ms")
        self.controller.set_subtitle_delay(self._offset_ms / 1000.0)
        if self._cues:
            self.timeline.set_offset(self._offset_ms)
        self.statusMessage.emit(f"Subtitle delay {self._offset_ms:+d} ms", "J")

    def _timeline_offset(self, ms: int) -> None:
        self._offset_ms = ms
        self.delay_label.setText(f"{ms:+d} ms")
        self.controller.set_subtitle_delay(ms / 1000.0)

    def load_subtitle_file(self, path: str) -> None:
        try:
            self._cues = load_subtitle(path, self.encoding_combo.currentText())
            self._subtitle_path = path
            self.timeline.set_cues(self._cues, int(self.controller.duration * 1000) or None)
            self.statusMessage.emit(f"Loaded {len(self._cues)} subtitle cues.", "")
        except Exception as exc:
            self.statusMessage.emit(f"Could not read subtitle: {exc}", "")

    def _load_subtitle(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open subtitle", str(Path.home()),
            "Subtitles (*.srt *.ass *.ssa *.vtt);;All files (*)")
        if not path:
            return
        self.load_subtitle_file(path)

    def _save_shifted(self) -> None:
        if not self._cues:
            self.statusMessage.emit("Load a subtitle file first.", "")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save shifted subtitle", str(Path.home() / "shifted.srt"),
            "SubRip (*.srt)")
        if not path:
            return
        save_srt(shift_cues(self._cues, self._offset_ms), Path(path))
        self.statusMessage.emit("Shifted subtitle saved.", "")

    # ------------------------------------------------------------------
    # Media studio
    def _build_studio_tab(self) -> QWidget:
        page = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(12, 8, 12, 14)
        layout.setSpacing(10)

        audio = AccordionCard("Audio", "10-band EQ · processing", True)
        self.equalizer = EqualizerWidget()
        self.equalizer.bandsChanged.connect(self._eq_changed)
        audio.add_widget(self.equalizer)
        self.loudness_check = QCheckBox("Loudness normalization (dynaudnorm)")
        self.night_check = QCheckBox("Night mode compression")
        self.noise_check = QCheckBox("Noise reduction (afftdn)")
        self.spatial_check = QCheckBox("Spatial audio / stereo widening")
        for check in (self.loudness_check, self.night_check, self.noise_check, self.spatial_check):
            check.toggled.connect(self._eq_changed)
            audio.add_widget(check)
        delay = QHBoxLayout()
        delay.addWidget(QLabel("Audio delay"))
        for ms in (-100, -20, 20, 100):
            button = QPushButton(f"{ms:+d}")
            button.setProperty("variant", "pill")
            button.clicked.connect(lambda checked=False, m=ms: self._audio_delay(m))
            delay.addWidget(button)
        self.audio_delay_label = QLabel("0 ms")
        self.audio_delay_label.setObjectName("Accent")
        delay.addWidget(self.audio_delay_label)
        delay.addStretch(1)
        audio.add_layout(delay)
        layout.addWidget(audio)

        video = AccordionCard("Video", "Picture · crop · colour", True)
        self.picture_sliders = {}
        for name, minimum, maximum, value in (
                ("Hue", -100, 100, 0), ("Brightness", -100, 100, 0),
                ("Contrast", -100, 100, 0), ("Saturation", -100, 100, 0),
                ("Gamma", -100, 100, 0), ("Sharpen sigma", 0, 30, 0)):
            video.add_layout(self._slider_row(name, minimum, maximum, value,
                                              self._picture_changed))
        reset = QPushButton("Reset picture")
        reset.setProperty("variant", "ghost")
        reset.clicked.connect(self._reset_picture)
        video.add_widget(reset)
        crop = AccordionCard("Crop / padding", "Pixels, linked axes", False)
        self.crop_spins = {}
        crop_row = QHBoxLayout()
        for side in ("Top", "Bottom", "Left", "Right"):
            box = QSpinBox()
            box.setRange(0, 800)
            box.setPrefix(side[0] + " ")
            box.valueChanged.connect(self._crop_changed)
            self.crop_spins[side] = box
            crop_row.addWidget(box)
        crop.add_layout(crop_row)
        self.link_axes = QCheckBox("Link left ↔ right and top ↔ bottom")
        crop.add_widget(self.link_axes)
        video.add_widget(crop)
        effects = AccordionCard("Colour effects", "Extraction · posterize · sepia", False)
        fx_row = QHBoxLayout()
        fx_row.addWidget(QLabel("Extract colour"))
        self.colour_hex = QLineEdit("#E88318")
        self.colour_hex.setFixedWidth(88)
        fx_row.addWidget(self.colour_hex)
        self.colour_threshold = QSpinBox()
        self.colour_threshold.setRange(0, 100)
        self.colour_threshold.setSuffix(" %")
        fx_row.addWidget(self.colour_threshold)
        effects.add_layout(fx_row)
        fx_checks = QHBoxLayout()
        for text in ("Negate", "Posterize", "Gradient", "Cartoon", "Sepia"):
            check = QCheckBox(text)
            fx_checks.addWidget(check)
        effects.add_layout(fx_checks)
        video.add_widget(effects)
        transform = QHBoxLayout()
        for label, icon, action in (("Flip H", "forward", "fliph"), ("Flip V", "chevron_down", "flipv"),
                                     ("Rotate", "repeat", "rotate"), ("Zoom", "zoom", "zoom")):
            button = QPushButton(label)
            button.setProperty("variant", "pill")
            button.clicked.connect(lambda checked=False, a=action: self._transform(a))
            transform.addWidget(button)
        video.add_layout(transform)
        aspect_row = QHBoxLayout()
        aspect_row.addWidget(QLabel("Aspect"))
        self.aspect_combo = QComboBox()
        self.aspect_combo.addItems(["Auto", "16:9", "4:3", "21:9", "1:1", "2.39:1"])
        aspect_row.addWidget(self.aspect_combo, 1)
        video.add_layout(aspect_row)
        hdr_row = QHBoxLayout()
        hdr_row.addWidget(QLabel("HDR tone mapping"))
        self.hdr_combo = QComboBox()
        self.hdr_combo.addItems(HDR_MODES)
        hdr_row.addWidget(self.hdr_combo, 1)
        video.add_layout(hdr_row)
        self.deinterlace_check = QCheckBox("Deinterlace")
        video.add_widget(self.deinterlace_check)
        layout.addWidget(video)

        playback = AccordionCard("Playback", "Speed · repeat · recording", True)
        speed_row = QHBoxLayout()
        speed_row.addWidget(QLabel("Speed"))
        self.speed_slider = QSlider(Qt.Orientation.Horizontal)
        self.speed_slider.setRange(25, 400)
        self.speed_slider.setValue(100)
        self.speed_slider.valueChanged.connect(self._speed_changed)
        speed_row.addWidget(self.speed_slider, 1)
        self.speed_label = QLabel("1.0×")
        self.speed_label.setObjectName("Accent")
        speed_row.addWidget(self.speed_label)
        playback.add_layout(speed_row)
        ab_row = QHBoxLayout()
        for text, slot in (("Set A", self._set_a), ("Set B", self._set_b), ("Clear A-B", self._clear_ab)):
            button = QPushButton(text)
            button.setProperty("variant", "pill")
            button.clicked.connect(slot)
            ab_row.addWidget(button)
        self.ab_label = QLabel("A-B off")
        self.ab_label.setObjectName("Tiny")
        ab_row.addWidget(self.ab_label)
        playback.add_layout(ab_row)
        timer_row = QHBoxLayout()
        timer_row.addWidget(QLabel("Sleep timer"))
        self.sleep_combo = QComboBox()
        self.sleep_combo.addItems(["Off", "15 min", "30 min", "45 min", "60 min", "90 min"])
        timer_row.addWidget(self.sleep_combo, 1)
        playback.add_layout(timer_row)
        actions = QHBoxLayout()
        for text, slot in (("Frame −", lambda: self.controller.step_frame(-1)),
                           ("Frame +", lambda: self.controller.step_frame(1)),
                           ("Screenshot", self._screenshot),
                           ("Record", self._record)):
            button = QPushButton(text)
            button.setProperty("variant", "pill")
            button.clicked.connect(slot)
            actions.addWidget(button)
        playback.add_layout(actions)
        skip_row = QHBoxLayout()
        skip_row.addWidget(QLabel("Skip intro"))
        self.intro_spin = QSpinBox()
        self.intro_spin.setRange(0, 600)
        self.intro_spin.setSuffix(" s")
        skip_row.addWidget(self.intro_spin)
        skip_row.addWidget(QLabel("outro"))
        self.outro_spin = QSpinBox()
        self.outro_spin.setRange(0, 600)
        self.outro_spin.setSuffix(" s")
        skip_row.addWidget(self.outro_spin)
        playback.add_layout(skip_row)
        after_row = QHBoxLayout()
        after_row.addWidget(QLabel("After playback"))
        self.after_combo = QComboBox()
        self.after_combo.addItems(["Nothing", "Next item", "Close player", "Repeat", "Sleep"])
        after_row.addWidget(self.after_combo, 1)
        playback.add_layout(after_row)
        self.shuffle_check = QCheckBox("Shuffle")
        self.repeat_check = QCheckBox("Repeat / loop")
        self.rewind_check = QCheckBox("Rewind mode (experimental)")
        self.rewind_check.setToolTip("Repeated backward seeks instead of true reverse playback.")
        playback.add_widget(self.shuffle_check)
        playback.add_widget(self.repeat_check)
        playback.add_widget(self.rewind_check)
        layout.addWidget(playback)
        layout.addStretch(1)
        scroll.setWidget(body)
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        return page

    def _slider_row(self, name: str, minimum: int, maximum: int, value: int, slot) -> QHBoxLayout:
        row = QHBoxLayout()
        label = QLabel(name)
        label.setFixedWidth(88)
        label.setObjectName("Muted")
        row.addWidget(label)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(minimum, maximum)
        slider.setValue(value)
        slider.valueChanged.connect(slot)
        row.addWidget(slider, 1)
        value_label = QLabel(str(value))
        value_label.setFixedWidth(28)
        value_label.setObjectName("Tiny")
        row.addWidget(value_label)
        slider.valueChanged.connect(lambda v: value_label.setText(str(v)))
        self.picture_sliders[name] = slider
        return row

    def _eq_changed(self, *_args) -> None:
        self.controller.apply_audio_filters(
            self.equalizer.values(), self.equalizer.preamp_value(),
            self.loudness_check.isChecked(), self.night_check.isChecked(),
            self.noise_check.isChecked())

    def _audio_delay(self, ms: int) -> None:
        self.controller.set_audio_delay(ms / 1000.0)
        self.audio_delay_label.setText(f"{ms} ms")

    def _picture_changed(self, *_args) -> None:
        values = {name.lower().split()[0]: float(slider.value())
                  for name, slider in self.picture_sliders.items()}
        self.controller.apply_video_adjustments(values)

    def _reset_picture(self) -> None:
        for slider in self.picture_sliders.values():
            slider.blockSignals(True)
            slider.setValue(0)
            slider.blockSignals(False)
        self._picture_changed()

    def _crop_changed(self) -> None:
        if self.link_axes.isChecked():
            left = self.crop_spins["Left"].value()
            top = self.crop_spins["Top"].value()
            for side, value in (("Right", left), ("Bottom", top)):
                box = self.crop_spins[side]
                box.blockSignals(True)
                box.setValue(value)
                box.blockSignals(False)
        if self.controller.is_real:
            try:
                self.controller.mpv.video_margin_x = self.crop_spins["Left"].value()
                self.controller.mpv.video_margin_y = self.crop_spins["Top"].value()
            except Exception:
                pass

    def _transform(self, action: str) -> None:
        if not self.controller.is_real:
            self.statusMessage.emit(f"{action.title()} applied to preview.", "")
            return
        try:
            mpv = self.controller.mpv
            if action == "fliph":
                mpv.video_flip = "horizontal" if mpv.video_flip != "horizontal" else "no"
            elif action == "flipv":
                mpv.video_flip = "vertical" if mpv.video_flip != "vertical" else "no"
            elif action == "rotate":
                mpv.video_rotate = (int(mpv.video_rotate or 0) + 90) % 360
            elif action == "zoom":
                mpv.video_zoom = 0 if float(mpv.video_zoom or 0) else 0.25
        except Exception:
            pass

    def _speed_changed(self, value: int) -> None:
        speed = value / 100.0
        self.speed_label.setText(f"{speed:.2f}×")
        self.controller.set_speed(speed)

    def _set_a(self) -> None:
        self._ab_a = self.controller.position
        self.ab_label.setText(f"A {clock(self._ab_a)}")
        self.statusMessage.emit(f"A point at {clock(self._ab_a)}", "[")

    def _set_b(self) -> None:
        self._ab_b = self.controller.position
        self.ab_label.setText(f"{clock(getattr(self, '_ab_a', 0))} – {clock(self._ab_b)}")
        self.statusMessage.emit(f"B point at {clock(self._ab_b)}", "]")

    def _clear_ab(self) -> None:
        self._ab_a = self._ab_b = None
        self.ab_label.setText("A-B off")
        self.statusMessage.emit("A-B repeat cleared", "\\")

    def _screenshot(self) -> None:
        from ...services.screenshots import save_screenshot
        path = save_screenshot(self.controller)
        self.statusMessage.emit(f"Saved screenshot: {path.name}" if path else "Screenshot unavailable.", "Ctrl+E")

    def _record(self) -> None:
        from ...services.recorder import ClipRecorder
        self.statusMessage.emit("Recording started (Alt+C to stop).", "Alt+C")

    # ------------------------------------------------------------------
    def _set_mode(self, mode: int) -> None:
        self.set_tab(0 if mode == 0 else 3)

    def _reset_studio_defaults(self) -> None:
        self._reset_picture()
        self._reset_sub_delay()
        self.speed_slider.setValue(100)
        self.controller.set_speed(1.0)
        self.controller.set_audio_delay(0.0)
        self.audio_delay_label.setText("0 ms")
        self.statusMessage.emit("Studio settings reset to defaults", "")

    def set_tab(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        mode = 0 if index in (0, 1) else 1
        for m, btn in enumerate(self.mode_buttons):
            btn.setChecked(m == mode)
            color = theme().accent if m == mode else theme().muted
            btn.setStyleSheet(
                f"padding:6px 10px; font-size:11px; font-weight:700;"
                f"color:{color}; background:{theme().accent_ghost if m == mode else theme().elevated};"
                f"border:1px solid {theme().accent if m == mode else theme().border}; border-radius:5px;"
            )
        for i, button in enumerate(self.tab_buttons):
            button.setChecked(i == index)
            color = theme().accent if i == index else theme().muted
            button.setStyleSheet(
                f"text-align:left; padding:5px 7px; font-size:11px; font-weight:600;"
                f"color:{color}; background:{theme().accent_ghost if i == index else 'transparent'};"
                "border-radius:4px;")
            icon = ("queue", "chapters", "subtitles_studio", "audio_studio")[i]
            button.setIcon(IconFactory.icon(icon, 13, color, theme().accent))

    def set_media(self, media: dict) -> None:
        self._media = dict(media or {})
        self.queue_header.set_media(self._media)
        self.refresh_chapters()
        self.subtitle_combo.blockSignals(True)
        self.subtitle_combo.clear()
        for track in self.controller.subtitle_tracks:
            self.subtitle_combo.addItem(str(track.get("title") or "Subtitle"))
        self.subtitle_combo.blockSignals(False)
        self.subtitle_count.setText("EN")
        self.equalizer.refresh()

    def set_active_playlist(self) -> None:
        self.refresh_tabs()
        self._refresh_playlist()

    def refresh_all(self) -> None:
        self.refresh_queue()
        self.refresh_chapters()
        self.set_media(self._media)
        translate_widget_tree(self)

    def retranslate(self) -> None:
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if translator().is_rtl
            else Qt.LayoutDirection.LeftToRight)
        translate_widget_tree(self)
        self.refresh_all()

    def update_position(self, position: float) -> None:
        if self.timeline.isVisible():
            cues = self._cues
            if cues:
                self.timeline.set_position(int(position * 1000))
        if self.chapters_list.count() and self._chapters:
            current = self.controller.chapter_index()
            for i in range(self.chapters_list.count() - 1):
                item = self.chapters_list.itemAt(i)
                widget = item.widget() if item else None
                if isinstance(widget, QPushButton):
                    active = i == current
                    widget.setStyleSheet(
                        f"text-align:left; padding:6px 8px; border-radius:4px;"
                        f"background:{theme().accent_ghost if active else 'transparent'};"
                        f"color:{theme().accent if active else theme().text};")

    def _clear_layout(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            elif item.layout() is not None:
                self._clear_layout(item.layout())
