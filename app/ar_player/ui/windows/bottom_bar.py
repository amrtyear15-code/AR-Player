"""Floating player control bar with dual-row drag-and-drop customization & smart scaling."""
from __future__ import annotations

import threading
from pathlib import Path

from PyQt6.QtCore import QEvent, QMimeData, QPoint, QRect, QSettings, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QDrag, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSizePolicy,
    QSpacerItem,
    QVBoxLayout,
    QWidget,
)

from ...i18n import translate_widget_tree, translator
from ..theme import theme
from ..theme.icons import IconFactory
from ..widgets.common import IconButton, clock, exec_menu_at
from ..widgets.seekbar import SeekBar
from ..widgets.thumb_card import ThumbCard
from ..widgets.volume_cone import VolumeCone

DEFAULT_TOP_ORDER: list[str] = []

DEFAULT_BOTTOM_ORDER = [
    "prev",
    "play",
    "next",
    "time_left",
    "seekbar",
    "time_right",
    "mute",
    "volume_cone",
    "audio",
    "subtitles",
    "settings",
    "sidebar",
]


class _ToolbarDivider(QFrame):
    """Vertical visual separator between toolbar control groups."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(8, 20)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setPen(QPen(QColor(theme().border), 1.2))
        x = self.width() // 2
        p.drawLine(x, 3, x, self.height() - 3)
        p.end()


class BottomBar(QWidget):
    actionRequested = pyqtSignal(str)
    seekRequested = pyqtSignal(float)
    scrubStarted = pyqtSignal()
    scrubEnded = pyqtSignal()
    volumeChanged = pyqtSignal(int)
    customizeToolbarClicked = pyqtSignal()
    _previewReady = pyqtSignal(str, float, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("BottomBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAcceptDrops(True)

        self._customize_mode = False
        self._drag_source_id: str | None = None
        self._drop_target_row: str | None = None  # "top" or "bottom"
        self._drop_indicator_x: int | None = None

        self._paused = True
        self._position = 0.0
        self._duration = 0.0
        self._media: dict = {}
        self._audio_only = False
        self._is_fullscreen = False
        self._base_seekbar_thickness = 8
        self._base_seekbar_width = 340
        self._flip_rows = False

        self.thumb_card: ThumbCard | None = None
        self._preview_cache: dict[tuple[str, int], QPixmap] = {}
        self._preview_pending: set[tuple[str, int]] = set()
        self._last_hover_sec = 0.0
        self._last_hover_x = 0

        self._previewReady.connect(self._on_preview_ready)

        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(16, 6, 16, 10)
        self._root_layout.setSpacing(6)

        self._top_row = QHBoxLayout()
        self._top_row.setContentsMargins(0, 0, 0, 0)
        self._top_row.setSpacing(6)

        self._btn_row = QHBoxLayout()
        self._btn_row.setContentsMargins(0, 0, 0, 0)
        self._btn_row.setSpacing(6)

        self._root_layout.addLayout(self._top_row)
        self._root_layout.addLayout(self._btn_row)

        self.seekbar = SeekBar(self)
        self.seekbar.seekRequested.connect(self.seekRequested)
        self.seekbar.scrubStarted.connect(self.scrubStarted)
        self.seekbar.scrubEnded.connect(self.scrubEnded)
        self.seekbar.hoverTime.connect(self._on_seek_hover)
        self.seekbar.hoverLeft.connect(self._hide_thumb)

        self._build_controls()
        self._load_layout()
        if translator().is_rtl:
            self.drawer_button.set_icon_name("sidebar_right")
        self.seekbar.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        translate_widget_tree(self)

    # -- Overlay & Real Video Frame Preview -----------------------------
    def attach_overlay(self, overlay_parent: QWidget) -> None:
        self.thumb_card = ThumbCard(overlay_parent)

    def _hide_thumb(self) -> None:
        if self.thumb_card is not None:
            self.thumb_card.hide()

    def _request_preview_frame(self, path: str, bucket: int, sec: float) -> None:
        key = (path, bucket)
        if key in self._preview_cache or key in self._preview_pending:
            return
        if not path or not Path(path).is_file():
            return
        self._preview_pending.add(key)

        def _worker() -> None:
            try:
                from ...services.thumbnails import hover_frame

                img = hover_frame(path, sec, 320, 180)
                self._previewReady.emit(path, float(bucket), str(img) if img and img.exists() else "")
            except Exception:
                self._previewReady.emit(path, float(bucket), "")

        threading.Thread(target=_worker, daemon=True).start()

    def _on_preview_ready(self, path: str, bucket_f: float, img_path: str) -> None:
        key = (path, int(bucket_f))
        self._preview_pending.discard(key)
        if img_path:
            pix = QPixmap(img_path)
            if not pix.isNull():
                self._preview_cache[key] = pix
                if (
                    self.thumb_card is not None
                    and self.thumb_card.isVisible()
                    and str(self._media.get("path") or "") == path
                    and int(self._last_hover_sec // 5) == int(bucket_f)
                ):
                    self._on_seek_hover(self._last_hover_sec, self._last_hover_x, 0)

    def _on_seek_hover(self, sec: float, x: int, _y: int) -> None:
        if self.thumb_card is None or self._duration <= 0:
            return
        self._last_hover_sec = sec
        self._last_hover_x = x
        audio_only = self._audio_only or self._media.get("kind") == "audio"
        self.thumb_card.set_compact(audio_only)
        chapter_title = ""
        for index, ch in enumerate(self.seekbar.chapters):
            start = float(ch.get("start", 0))
            end = float(ch.get("end", self._duration))
            covers_time = (start <= sec < end or
                           (index == len(self.seekbar.chapters) - 1
                            and start <= sec <= end))
            if covers_time:
                title = str(ch.get("title") or "").strip()
                if title:
                    if title.lower().startswith("chapter "):
                        chapter_title = title
                    else:
                        chapter_title = translator().t(
                            "Chapter {number} · {title}",
                            "Chapter {number} · {title}").format(
                                number=index + 1, title=title)
                break
        path = str(self._media.get("path") or "")
        bucket = int(sec // 5)
        frame = None
        if not audio_only:
            frame = self._preview_cache.get((path, bucket))
            if frame is None:
                self._request_preview_frame(path, bucket, sec)
        global_pos = self.seekbar.mapTo(self.thumb_card.parentWidget(), QPoint(x, 0))
        seed = str(self._media.get("artwork") or self._media.get("series") or "harbour")
        self.thumb_card.show_at(sec, "" if audio_only else chapter_title,
                                global_pos.x(), global_pos.y(), seed=seed, frame=frame)

    # -- Control Registry -----------------------------------------------
    def _build_controls(self) -> None:
        self._controls: dict[str, QWidget] = {}

        def _reg(key: str, w: QWidget, action: str | None = None) -> QWidget:
            w.setProperty("toolbar_id", key)
            w.installEventFilter(self)
            self._controls[key] = w
            if action and hasattr(w, "clicked"):
                w.clicked.connect(lambda _=False, a=action: self.actionRequested.emit(a))
            return w

        self.drawer_button = _reg("drawer", IconButton("sidebar_left", 17, "Left Library Sidebar (F12)", checkable=True), "drawer")
        self.open_btn = _reg("open", IconButton("folder", 17, "Open File (Ctrl+O)"), "open_file")

        self.media_badge = QWidget()
        mb_lay = QHBoxLayout(self.media_badge)
        mb_lay.setContentsMargins(2, 0, 4, 0)
        mb_lay.setSpacing(6)
        self.series_pill = QLabel("")
        self.series_pill.setObjectName("Pill")
        self.series_pill.hide()
        mb_lay.addWidget(self.series_pill)
        self.media_title_lbl = QLabel("Nothing playing")
        self.media_title_lbl.setObjectName("Meta")
        self.media_title_lbl.setMaximumWidth(210)
        mb_lay.addWidget(self.media_title_lbl)
        _reg("media_title", self.media_badge)

        self.play_btn = _reg("play", IconButton("play", 18, "Play / Pause (Space)"), "play_pause")
        self.play_btn.setObjectName("PlayButton")
        self.play_btn.setFixedSize(36, 36)
        self.stop_btn = _reg("stop", IconButton("stop", 17, "Stop (Ctrl+.)"), "stop")
        self.prev_btn = _reg("prev", IconButton("prev", 17, "Previous (Ctrl+Left)"), "prev")
        self.next_btn = _reg("next", IconButton("next", 17, "Next (Ctrl+Right)"), "next")
        self.seek_back_btn = _reg("seek_back", IconButton("skip_back", 17, "Back 10s (Left)"), "seek_back10")
        self.seek_fwd_btn = _reg("seek_fwd", IconButton("skip_forward", 17, "Forward 10s (Right)"), "seek_forward15")
        self.frame_back_btn = _reg("frame_back", IconButton("frame_back", 17, "Previous Frame (D)"), "frame_prev")
        self.frame_fwd_btn = _reg("frame_fwd", IconButton("frame_forward", 17, "Next Frame (F)"), "frame_next")
        self.mute_btn = _reg("mute", IconButton("volume", 17, "Mute (M)"), "mute")

        self.volume = _reg("volume_cone", VolumeCone())
        self.volume.volumeChanged.connect(self.volumeChanged)

        self.time_left = QLabel("00:00")
        self.time_left.setObjectName("Timecode")
        self.time_left.setStyleSheet("font-size: 11px; font-weight: 500; padding: 0 4px;")
        _reg("time_left", self.time_left)

        self.time_right = QLabel("00:00 / -00:00")
        self.time_right.setObjectName("SeekTimeDim")
        self.time_right.setStyleSheet("font-size: 11px; font-weight: 500; padding: 0 4px;")
        _reg("time_right", self.time_right)

        self.time_label = QLabel("00:00 / 00:00")
        self.time_label.setObjectName("Timecode")
        self.time_label.setStyleSheet("font-size: 12px; font-weight: 500; padding: 0 6px;")
        _reg("time", self.time_label)

        self.speed_button = QPushButton("1.0×")
        self.speed_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.speed_button.setToolTip("Playback Speed")
        self.speed_button.setFixedHeight(26)
        self.speed_button.setStyleSheet(
            "QPushButton { background: transparent; border: 1px solid rgba(255,255,255,0.14); "
            "border-radius: 5px; padding: 0 8px; font-size: 11px; font-weight: 600; }"
        )
        _reg("speed", self.speed_button, "speed")

        self.ab_btn = _reg("ab_loop", IconButton("ab_loop", 17, "A-B Loop"), "ab_start")
        self.bookmark_btn = _reg("bookmark", IconButton("bookmark", 17, "Add Bookmark (P)"), "bookmark_add")
        self.screenshot_btn = _reg("screenshot", IconButton("screenshot", 17, "Screenshot (Ctrl+E)"), "screenshot")
        self.subtitles_button = _reg("subtitles", IconButton("subtitles", 17, "Subtitles (F7)"), "subtitles")
        self.audio_btn = _reg("audio", IconButton("audio", 17, "Audio Track (A)"), "audio")
        self.pip_button = _reg("pip", IconButton("pip", 17, "Picture-in-Picture", checkable=True), "pip")
        self.fullscreen_button = _reg("fullscreen", IconButton("fullscreen", 17, "Fullscreen (Enter)", checkable=True), "fullscreen")
        self.playlist_btn = _reg("playlist", IconButton("playlists", 17, "Playlist / Queue (F3)"), "playlist")
        self.settings_btn = _reg("settings", IconButton("settings", 17, "Preferences (Ctrl+P)"), "settings")
        self.sidebar_button = _reg("sidebar", IconButton("sidebar_right", 17, "Right Studio Sidebar (F6)", checkable=True), "sidebar")
        self.seek_back15_btn = _reg("seek_back15", IconButton("skip_back", 17, "Backward 15s"), "seek_back15")
        self.seek_fwd15_btn = _reg("seek_fwd15", IconButton("skip_forward", 17, "Forward 15s"), "seek_forward15")
        self.repeat_btn = _reg("repeat", IconButton("repeat", 17, "Repeat (L)"), "repeat")
        self.shuffle_btn = _reg("shuffle", IconButton("shuffle", 17, "Shuffle"), "shuffle")
        self.record_btn = _reg("record", IconButton("record", 17, "Record (Alt+C)"), "record")
        self.hdr_btn = _reg("hdr", IconButton("hdr", 17, "HDR Tone Mapping"), "hdr")
        self.zoom_btn = _reg("zoom", IconButton("zoom", 17, "Zoom"), "zoom")
        self.quit_btn = _reg("quit", IconButton("power", 17, "Quit (Ctrl+Q)"), "quit")
        self.home_btn = _reg("home", IconButton("home", 17, "Go Home"), "home")
        self.thumb_btn = _reg("thumbnail", IconButton("camera", 17, "Toggle Hover Thumbnails"), "thumbnail")
        self.properties_btn = _reg("properties", IconButton("info", 17, "Properties"), "properties")
        self.replay_btn = _reg("replay", IconButton("repeat", 17, "Replay"), "replay")
        self.chapters_btn = _reg("chapters", IconButton("chapters", 17, "Chapters"), "chapters")
        self.favorite_btn = _reg("favorite", IconButton("star", 17, "Favorite"), "favorite")
        self.bookmarks_btn = _reg("bookmarks", IconButton("bookmark_solid", 17, "Bookmarks (H)"), "bookmarks_show")
        self.artist_lbl = _reg("artist_name", QLabel("Artist"))
        self.folder_lbl = _reg("folder_name", QLabel("Folder"))
        self.playlist_lbl = _reg("playlist_name", QLabel("Playlist"))

        _reg("sep_1", _ToolbarDivider())
        _reg("sep_2", _ToolbarDivider())
        _reg("sep_3", _ToolbarDivider())

        self.seekbar.setProperty("toolbar_id", "seekbar")
        self.seekbar.installEventFilter(self)
        self._controls["seekbar"] = self.seekbar

    # -- Persistence & Layout Construction ------------------------------
    def _load_layout(self) -> None:
        settings = QSettings("ARPlayer", "Toolbar")
        customized = bool(settings.value("user_customized", False, type=bool))
        saved_top = settings.value("top_order", None)
        saved_bottom = settings.value("bottom_order", None)

        if customized and isinstance(saved_top, list):
            self._top_order = [str(x) for x in saved_top]
        else:
            self._top_order = list(DEFAULT_TOP_ORDER)

        if customized and isinstance(saved_bottom, list) and saved_bottom:
            self._bottom_order = [str(x) for x in saved_bottom]
        else:
            self._bottom_order = list(DEFAULT_BOTTOM_ORDER)

        self._flip_rows = bool(settings.value("flip_rows", False, type=bool))
        self._base_seekbar_thickness = int(settings.value("seekbar_thickness", 8))
        self._base_seekbar_width = int(settings.value("seekbar_width", 340))

        self._rebuild_rows()

    def _save_layout(self) -> None:
        settings = QSettings("ARPlayer", "Toolbar")
        settings.setValue("user_customized", True)
        settings.setValue("top_order", self._top_order)
        settings.setValue("bottom_order", self._bottom_order)
        settings.setValue("flip_rows", self._flip_rows)
        settings.setValue("seekbar_thickness", self._base_seekbar_thickness)
        settings.setValue("seekbar_width", self._base_seekbar_width)

    def reload_custom_layout(self) -> None:
        self._load_layout()

    def set_flip_rows(self, flipped: bool) -> None:
        self._flip_rows = bool(flipped)
        self._save_layout()
        self._rebuild_rows()

    def is_rows_flipped(self) -> bool:
        return self._flip_rows

    def toggle_seekbar_slot(self) -> None:
        self.set_two_row_layout("seekbar" not in self._top_order)

    def set_two_row_layout(self, enabled: bool) -> None:
        controls = ("time_left", "seekbar", "time_right")
        if enabled:
            for key in controls:
                self._remove_from_all(key)
            self._top_order.extend(controls)
        else:
            for key in controls:
                self._remove_from_all(key)
            index = self._bottom_order.index("next") + 1 if "next" in self._bottom_order else 0
            self._bottom_order[index:index] = controls
        self._save_layout()
        self._rebuild_rows()

    def apply_seekbar_geometry(self, thickness: int, width_px: int) -> None:
        self._base_seekbar_thickness = max(4, min(26, int(thickness)))
        self._base_seekbar_width = max(120, min(1200, int(width_px)))
        self._apply_smart_scaling()
        self._sync_height()

    def _apply_smart_scaling(self) -> None:
        self.seekbar.set_track_thickness(self._base_seekbar_thickness)
        in_bottom_with_controls = ("seekbar" in self._bottom_order) and (len(self._bottom_order) > 1)
        in_top_with_controls = ("seekbar" in self._top_order) and (len(self._top_order) > 1)

        if in_bottom_with_controls or in_top_with_controls:
            bar_w = max(640, self.width())
            scale = max(0.65, min(1.85, bar_w / 1280.0))
            if self._is_fullscreen:
                scale = max(scale, 1.15)
            scaled_w = int(self._base_seekbar_width * scale)
            max_allowed = max(140, bar_w - 420)
            final_w = max(120, min(scaled_w, max_allowed))
            self.seekbar.setMinimumWidth(final_w)
            self.seekbar.setMaximumWidth(final_w + 180)
        else:
            self.seekbar.setMinimumWidth(200)
            self.seekbar.setMaximumWidth(16777215)
        self.seekbar.updateGeometry()

    def _clear_box(self, box: QHBoxLayout) -> None:
        while box.count():
            item = box.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()

    def _populate_box(self, box: QHBoxLayout, order: list[str]) -> None:
        for key in order:
            if key.startswith("spacer"):
                box.addItem(
                    QSpacerItem(24, 10, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
                )
            elif key == "seekbar":
                self.seekbar.show()
                box.addWidget(self.seekbar, 1)
            elif key in self._controls:
                w = self._controls[key]
                w.show()
                box.addWidget(w)

    def _sync_height(self) -> None:
        self._root_layout.activate()
        h = self._root_layout.sizeHint().height()
        if h > 0:
            self.setFixedHeight(h)
        self.updateGeometry()

    def _rebuild_rows(self) -> None:
        self._clear_box(self._top_row)
        self._clear_box(self._btn_row)

        # Reinsert only active rows so the compact layout remains a true single row.
        self._root_layout.removeItem(self._top_row)
        self._root_layout.removeItem(self._btn_row)

        rows = ([(self._btn_row, self._bottom_order),
                 (self._top_row, self._top_order)] if self._flip_rows else
                [(self._top_row, self._top_order),
                 (self._btn_row, self._bottom_order)])
        for box, order in rows:
            if order or (self._customize_mode and box is self._top_row):
                self._root_layout.addLayout(box)
                if self._customize_mode and box is self._top_row and not order:
                    box.addItem(QSpacerItem(
                        20, 26, QSizePolicy.Policy.Expanding,
                        QSizePolicy.Policy.Fixed))

        self._populate_box(self._top_row, self._top_order)
        self._populate_box(self._btn_row, self._bottom_order)

        self._apply_smart_scaling()
        self._sync_height()
        self.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_smart_scaling()

    # -- Customize Mode & Drag-and-Drop ---------------------------------
    def set_customize_mode(self, active: bool) -> None:
        self._customize_mode = active
        self._rebuild_rows()
        self.update()

    def _find_item_at(self, pos: QPoint) -> tuple[str | None, str | None]:
        for row_name, box, order in (
            ("top", self._top_row, self._top_order),
            ("bottom", self._btn_row, self._bottom_order),
        ):
            for idx in range(box.count()):
                item = box.itemAt(idx)
                if item is not None and item.geometry().contains(pos) and idx < len(order):
                    return row_name, order[idx]
        return None, None

    def _remove_from_all(self, key: str) -> None:
        if key in self._top_order:
            self._top_order.remove(key)
        if key in self._bottom_order:
            self._bottom_order.remove(key)

    def _start_item_drag(self, key: str, source_widget: QWidget | None = None) -> None:
        self._drag_source_id = key
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData("application/x-ar-toolbar-item", key.encode("utf-8"))
        drag.setMimeData(mime)
        if source_widget is not None:
            pix = source_widget.grab()
        else:
            pix = QPixmap(64, 24)
            pix.fill(QColor(theme().accent))
        drag.setPixmap(pix)
        drag.setHotSpot(QPoint(pix.width() // 2, pix.height() // 2))
        result = drag.exec(Qt.DropAction.MoveAction)
        if result == Qt.DropAction.IgnoreAction and self._drag_source_id:
            self._remove_from_all(self._drag_source_id)
            self._save_layout()
            self._rebuild_rows()
            if self._customize_mode:
                self.set_customize_mode(True)
        self._drag_source_id = None
        self._drop_target_row = None
        self._drop_indicator_x = None
        self.update()

    def eventFilter(self, obj, event) -> bool:
        if self._customize_mode and isinstance(obj, QWidget):
            key = obj.property("toolbar_id")
            if key:
                if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                    self._start_item_drag(str(key), obj)
                    return True
                if event.type() in (
                    QEvent.Type.MouseButtonRelease,
                    QEvent.Type.MouseMove,
                    QEvent.Type.MouseButtonDblClick,
                ):
                    return True
        return super().eventFilter(obj, event)

    def mousePressEvent(self, event) -> None:
        if self._customize_mode and event.button() == Qt.MouseButton.LeftButton:
            _row, key = self._find_item_at(event.position().toPoint())
            if key:
                self._start_item_drag(key, None)
                return
        super().mousePressEvent(event)

    def _target_row_for_y(self, y: int) -> tuple[str, QHBoxLayout, list[str]]:
        top_geom = self._top_row.geometry()
        bot_geom = self._btn_row.geometry()
        top_dist = abs(y - top_geom.center().y())
        bot_dist = abs(y - bot_geom.center().y())
        if top_dist <= bot_dist:
            return "top", self._top_row, self._top_order
        return "bottom", self._btn_row, self._bottom_order

    def dragEnterEvent(self, event) -> None:
        if self._customize_mode and event.mimeData().hasFormat("application/x-ar-toolbar-item"):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if self._customize_mode and event.mimeData().hasFormat("application/x-ar-toolbar-item"):
            pos = event.position().toPoint()
            row_name, _box, _order = self._target_row_for_y(pos.y())
            self._drop_target_row = row_name
            self._drop_indicator_x = pos.x()
            self.update()
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dragLeaveEvent(self, event) -> None:
        self._drop_target_row = None
        self._drop_indicator_x = None
        self.update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        if self._customize_mode and event.mimeData().hasFormat("application/x-ar-toolbar-item"):
            key = bytes(event.mimeData().data("application/x-ar-toolbar-item")).decode("utf-8")
            pos = event.position().toPoint()
            _row_name, box, target_order = self._target_row_for_y(pos.y())

            # Allow multiple spacers/separators if dragged from palette, otherwise move unique item
            if key == "spacer":
                key = f"spacer_{len(self._top_order) + len(self._bottom_order) + 1}"
            elif key == "separator":
                for sep_id in ("sep_1", "sep_2", "sep_3"):
                    if sep_id not in self._top_order and sep_id not in self._bottom_order:
                        key = sep_id
                        break
                else:
                    key = "sep_1"

            self._remove_from_all(key)

            insert_idx = len(target_order)
            for idx in range(box.count()):
                item = box.itemAt(idx)
                if item is None:
                    continue
                if pos.x() < item.geometry().center().x():
                    insert_idx = min(idx, len(target_order))
                    break

            target_order.insert(insert_idx, key)
            self._drop_target_row = None
            self._drop_indicator_x = None
            self._save_layout()
            self._rebuild_rows()
            if self._customize_mode:
                self.set_customize_mode(True)
            event.acceptProposedAction()
            return
        super().dropEvent(event)

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        act_custom = menu.addAction("Customize Toolbar…")
        act_custom.triggered.connect(lambda: self.actionRequested.emit("customize_toolbar"))

        act_flip = menu.addAction("Flip Rows (Seekbar / Controls)")
        act_flip.setCheckable(True)
        act_flip.setChecked(self._flip_rows)
        act_flip.triggered.connect(self.set_flip_rows)

        act_inline = menu.addAction("Two-Row Layout")
        act_inline.setCheckable(True)
        act_inline.setChecked("seekbar" in self._top_order)
        act_inline.triggered.connect(self.toggle_seekbar_slot)

        translate_widget_tree(menu)
        exec_menu_at(menu, event.globalPos())

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self._customize_mode:
            return
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        slot_pen = QPen(QColor(t.accent), 1.0, Qt.PenStyle.DotLine)
        p.setPen(slot_pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for box in (self._top_row, self._btn_row):
            g = box.geometry().adjusted(-2, -1, 2, 1)
            if g.height() > 4:
                p.drawRoundedRect(g, 5, 5)

        item_pen = QPen(QColor(t.accent), 1.2, Qt.PenStyle.DashLine)
        p.setPen(item_pen)
        for box in (self._top_row, self._btn_row):
            for idx in range(box.count()):
                item = box.itemAt(idx)
                if item is not None:
                    r = item.geometry().adjusted(1, 1, -1, -1)
                    if r.width() > 4 and r.height() > 4:
                        p.drawRoundedRect(r, 4, 4)

        if self._drop_indicator_x is not None and self._drop_target_row is not None:
            p.setPen(QPen(QColor(t.accent), 2.5))
            target_box = self._top_row if self._drop_target_row == "top" else self._btn_row
            row_rect = target_box.geometry()
            p.drawLine(
                self._drop_indicator_x,
                row_rect.top(),
                self._drop_indicator_x,
                row_rect.bottom(),
            )
        p.end()

    # -- Public State Setters Used by MainWindow ------------------------
    def _style_play_button(self, paused: bool | None = None) -> None:
        if paused is not None:
            self._paused = bool(paused)
        t = theme()
        self.play_btn.setIcon(IconFactory.icon(
            "play" if self._paused else "pause", 18, t.on_accent, t.accent))
        self.play_btn.setStyleSheet(
            f"QPushButton#PlayButton {{ background: {t.accent}; border: none; border-radius: 6px; padding: 0; }}"
            f"QPushButton#PlayButton:hover {{ background: {t.accent_hover}; }}"
            f"QPushButton#PlayButton:pressed {{ background: {t.accent_pressed}; }}"
        )

    def set_playback(self, paused: bool, speed: float = 1.0) -> None:
        self._style_play_button(paused)
        self.set_speed(speed)

    def set_playing(self, playing: bool) -> None:
        self._style_play_button(not playing)

    def set_media(self, media: dict, audio_only: bool | None = None) -> None:
        self._media = dict(media or {})
        self._audio_only = (self._media.get("kind") == "audio"
                            if audio_only is None else bool(audio_only))
        self.seekbar.show_waveform = self._audio_only
        if self.thumb_card is not None:
            self.thumb_card.set_compact(self._audio_only)
        self.seekbar.update()
        title = str(self._media.get("title") or
                    translator().t("Nothing playing", "Nothing playing"))
        fm = self.media_title_lbl.fontMetrics()
        self.media_title_lbl.setText(fm.elidedText(title, Qt.TextElideMode.ElideRight, 200))
        season = self._media.get("season")
        episode = self._media.get("episode")
        if season is not None:
            pill = f"S{int(season):02d}" + (f"E{int(episode):02d}" if episode is not None else "")
            self.series_pill.setText(pill)
            self.series_pill.show()
        else:
            self.series_pill.hide()
        self.seekbar.set_media(self._duration, self.seekbar.chapters, self.seekbar.bookmarks)

    def set_duration(self, duration: float) -> None:
        self._duration = max(0.0, float(duration or 0.0))
        self.seekbar.duration = self._duration
        self.seekbar.update()
        self.set_time(self._position, self._duration)

    def set_position(self, position: float) -> None:
        self._position = max(0.0, float(position or 0.0))
        self.seekbar.set_position(self._position)
        self.set_time(self._position, self._duration)

    def set_chapters(self, chapters: list[dict]) -> None:
        self.seekbar.set_chapters(chapters or [])

    def set_bookmarks(self, marks: list[float]) -> None:
        self.seekbar.set_bookmarks(marks or [])

    def set_time(self, position: float, duration: float) -> None:
        cur = clock(position, force_hours=True)
        tot = clock(duration, force_hours=True)
        self.time_label.setText(f"{cur} / {tot}")
        self.time_left.setText(cur)
        self.time_right.setText(tot)

    def set_volume(self, value: int, muted: bool) -> None:
        self.volume.setValue(0 if muted else value)
        if muted or value == 0:
            icon = "volume_mute"
        elif value < 45:
            icon = "volume_low"
        else:
            icon = "volume"
        self.mute_btn.set_icon_name(icon)

    def set_speed(self, rate: float) -> None:
        self.speed_button.setText(f"{rate:.2f}".rstrip("0").rstrip(".") + "×")

    def set_fullscreen(self, fullscreen: bool) -> None:
        self._is_fullscreen = bool(fullscreen)
        self.fullscreen_button.setActive(fullscreen)
        self.fullscreen_button.set_icon_name("fullscreen_exit" if fullscreen else "fullscreen")
        self._apply_smart_scaling()

    def set_pip_active(self, active: bool) -> None:
        self.pip_button.setActive(active)

    def set_sidebar_active(self, active: bool) -> None:
        self.sidebar_button.setActive(active)

    def set_drawer_active(self, active: bool) -> None:
        self.drawer_button.setActive(active)

    def retranslate(self) -> None:
        translate_widget_tree(self)
        direction = (Qt.LayoutDirection.RightToLeft if translator().is_rtl
                     else Qt.LayoutDirection.LeftToRight)
        self.setLayoutDirection(direction)
        self.seekbar.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        for label in (self.time_left, self.time_right, self.time_label):
            label.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.drawer_button.set_icon_name("sidebar_right" if translator().is_rtl
                                         else "sidebar_left")
        self.volume.retranslate()

    def set_subtitles_active(self, active: bool) -> None:
        self.subtitles_button.setActive(active)

    def refresh(self, tokens) -> None:
        for btn in self.findChildren(IconButton):
            btn.refresh(tokens)
        self._style_play_button(self._paused)
        self.time_label.setStyleSheet(
            f"color: {tokens.text}; font-size: 12px; font-weight: 500; padding: 0 6px;"
        )
        self.speed_button.setStyleSheet(
            f"QPushButton {{ color: {tokens.text}; background: transparent; "
            f"border: 1px solid {tokens.border}; border-radius: 5px; "
            f"padding: 0 8px; font-size: 11px; font-weight: 600; }}"
        )
        self.seekbar.update()
        self.volume.update()
        self.update()
