"""Framed dialogs: properties, streams, playlists, go-to-time and about."""
from __future__ import annotations

import time
from pathlib import Path

from PyQt6.QtCore import QPoint, Qt, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout,
                             QFrame, QGridLayout, QHBoxLayout, QLabel,
                             QLineEdit, QListWidget, QListWidgetItem, QPushButton,
                             QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from ...constants import (APP_NAME, APP_VERSION, CACHE_DIR, DB_PATH, ffmpeg_available,
                          libmpv_available)
from ...db.repositories import RepositoryHub
from ...services import iptv
from ...services.ffmpeg import probe_media
from ...ui.theme import theme
from ..theme.icons import IconFactory, emblem_pixmap
from ..widgets.common import Divider, IconButton, clock


class DragBar(QWidget):
    """Header strip that moves the frameless dialog."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._origin: QPoint | None = None
        self.setFixedHeight(48)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._origin = event.globalPosition().toPoint() - self.window().frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._origin is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.window().move(event.globalPosition().toPoint() - self._origin)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._origin = None
        super().mouseReleaseEvent(event)


class FramedDialog(QDialog):
    """Original, frameless dialog shell with title, subtitle and close button."""

    def __init__(self, title: str, subtitle: str = "", parent: QWidget | None = None,
                 width: int = 560, height: int = 420) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{title} — {APP_NAME}")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setModal(True)
        self.setMinimumSize(width, height)
        self.resize(width, height)
        self.setObjectName("DialogRoot")
        t = theme()
        self.setStyleSheet(
            f"QDialog#DialogRoot {{ background:{t.card}; border:1px solid {t.border}; }}")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.header = DragBar()
        header_layout = QHBoxLayout(self.header)
        header_layout.setContentsMargins(16, 0, 8, 0)
        header_layout.setSpacing(9)
        badge = QLabel()
        badge.setPixmap(emblem_pixmap(22))
        header_layout.addWidget(badge)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("H3")
        titles.addWidget(self.title_label)
        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("Tiny")
        self.subtitle_label.setVisible(bool(subtitle))
        titles.addWidget(self.subtitle_label)
        header_layout.addLayout(titles, 1)
        close = IconButton("close", 13, "Close")
        close.clicked.connect(self.reject)
        header_layout.addWidget(close)
        outer.addWidget(self.header)
        outer.addWidget(Divider())
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(18, 14, 18, 16)
        self.body_layout.setSpacing(10)
        outer.addWidget(self.body, 1)
        self.footer = QWidget()
        self.footer_layout = QHBoxLayout(self.footer)
        self.footer_layout.setContentsMargins(18, 10, 18, 14)
        self.footer_layout.setSpacing(8)
        self.footer_layout.addStretch(1)
        outer.addWidget(self.footer)
        self.status = QLabel("")
        self.status.setObjectName("Tiny")
        self.body_layout.addWidget(self.status)

    def add_button(self, text: str, primary: bool = False, slot=None) -> QPushButton:
        button = QPushButton(text)
        button.setProperty("variant", "primary" if primary else "outline")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        if slot is not None:
            button.clicked.connect(slot)
        self.footer_layout.addWidget(button)
        return button

    def set_status(self, text: str, error: bool = False) -> None:
        self.status.setText(text)
        self.status.setStyleSheet(f"color:{theme().danger if error else theme().accent};")

    def showEvent(self, event) -> None:
        super().showEvent(event)
        parent = self.parentWidget()
        if parent is not None:
            centre = parent.window().frameGeometry().center()
            self.move(centre.x() - self.width() // 2, centre.y() - self.height() // 2)


def info_row(label: str, value: str) -> tuple[QLabel, QLabel]:
    key = QLabel(label)
    key.setObjectName("Muted")
    val = QLabel(str(value) if value not in (None, "") else "—")
    val.setWordWrap(True)
    val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return key, val


class PropertiesDialog(FramedDialog):
    def __init__(self, hub: RepositoryHub, controller, parent=None) -> None:
        super().__init__("Properties", "Read-only details for the active media", parent,
                         width=600, height=620)
        media = dict(controller.media or {})
        state = controller.state()
        self.add_button("Close", True, self.accept)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 8, 0)
        layout.setSpacing(12)
        file_box = QWidget()
        file_box.setObjectName("Panel")
        form = QFormLayout(file_box)
        form.setContentsMargins(14, 12, 14, 12)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(8)
        duration = float(media.get("duration_sec") or controller.duration or 0)
        size = int(media.get("size") or 0)
        history = hub.watch.get(int(media.get("id") or 0)) if media.get("id") else None
        rows = [
            ("Title", media.get("title", "Nothing playing")),
            ("Series", media.get("series", "")),
            ("Season / episode", (f"S{int(media['season']):02d}E{int(media.get('episode') or 0):02d}"
                                  if media.get("season") is not None else "")),
            ("Location", media.get("path", "")),
            ("Kind", media.get("kind", "")),
            ("Duration", clock(duration, force_hours=duration >= 3600)),
            ("File size", f"{size / (1024 * 1024):.1f} MB" if size else ""),
            ("Resolution", state.get("resolution", "")),
            ("Video codec", state.get("video_codec", "")),
            ("Audio codec", state.get("audio_codec", "")),
            ("Bitrate", f"{int(state.get('bitrate') or 0) / 1_000_000:.2f} Mb/s"),
            ("Frame rate", f"{float(state.get('fps') or 0):.3f} fps"),
            ("Hardware decode", state.get("hwdec", "")),
            ("Backend", state.get("backend", "")),
            ("Watch progress", (f"{float(history['percent'] or 0):.1f}%  ·  "
                                f"{clock(float(history['position_sec'] or 0))}")
             if history else "Not watched yet"),
            ("Watched", "Yes" if history and history["watched"] else "No"),
        ]
        for label, value in rows:
            key, val = info_row(label, value)
            form.addRow(key, val)
        layout.addWidget(file_box)

        streams = QWidget()
        streams.setObjectName("Panel")
        stream_layout = QVBoxLayout(streams)
        stream_layout.setContentsMargins(14, 12, 14, 12)
        stream_layout.setSpacing(5)
        title = QLabel("Tracks")
        title.setObjectName("SectionHeader")
        stream_layout.addWidget(title)
        for track in controller.audio_tracks:
            row = QLabel(f"Audio  ·  {track.get('title')}  ({track.get('language') or 'und'})"
                         + ("  — selected" if track.get("selected") else ""))
            row.setObjectName("Muted")
            stream_layout.addWidget(row)
        for track in controller.subtitle_tracks:
            row = QLabel(f"Subtitle  ·  {track.get('title')}  ({track.get('language') or '—'})"
                         + ("  — selected" if track.get("selected") else ""))
            row.setObjectName("Muted")
            stream_layout.addWidget(row)
        if not controller.audio_tracks and not controller.subtitle_tracks:
            stream_layout.addWidget(QLabel("No track list reported by the backend."))
        layout.addWidget(streams)
        layout.addStretch(1)
        scroll.setWidget(content)
        self.body_layout.insertWidget(0, scroll)


class AddStreamDialog(FramedDialog):
    added = pyqtSignal(int, int)

    def __init__(self, hub: RepositoryHub, parent=None, url: str = "") -> None:
        super().__init__("Open Network Stream", "M3U playlist, M3U8 stream or channel list",
                         parent, width=620, height=360)
        self.hub = hub
        form = QFormLayout()
        form.setSpacing(10)
        self.name = QLineEdit()
        self.name.setPlaceholderText("My IPTV source")
        form.addRow("Playlist name", self.name)
        self.url = QLineEdit(url)
        self.url.setPlaceholderText("https://example.com/playlist.m3u  or  /home/me/list.m3u")
        form.addRow("Stream URL", self.url)
        self.group = QLineEdit()
        self.group.setPlaceholderText("Optional group hint (Sports, News…)")
        form.addRow("Group hint", self.group)
        self.body_layout.addLayout(form)
        browse = QPushButton("  Choose local .m3u file")
        browse.setProperty("variant", "outline")
        browse.setIcon(IconFactory.icon("folder", 13, theme().text, theme().accent))
        browse.clicked.connect(self._browse)
        self.body_layout.addWidget(browse)
        self.add_button("Cancel", False, self.reject)
        self.add_button("Add stream", True, self._add)
        self.body_layout.addStretch(1)

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose playlist", str(Path.home()), "Playlists (*.m3u *.m3u8);;All files (*)")
        if path:
            self.url.setText(path)
            if not self.name.text():
                self.name.setText(Path(path).stem)

    def _add(self) -> None:
        source = self.url.text().strip()
        if not source:
            self.set_status("Enter a URL or choose a playlist file.", True)
            return
        name = self.name.text().strip() or Path(source).stem or "Network stream"
        try:
            if source.startswith(("http://", "https://")) and not source.lower().split("?")[0].endswith(
                    (".m3u", ".m3u8")):
                channels = [{"name": name, "url": source, "group": self.group.text().strip() or "Streams"}]
            else:
                channels = [{"name": c.name, "url": c.url, "group": c.group or self.group.text().strip(),
                             "logo": c.logo, "tvg_id": c.tvg_id}
                            for c in iptv.load_m3u(source)]
        except Exception as exc:
            self.set_status(f"Could not read that playlist: {exc}", True)
            return
        if not channels:
            self.set_status("That playlist did not contain any playable entries.", True)
            return
        source_id = self.hub.iptv.add_source(name, source, channels)
        self.added.emit(source_id, len(channels))
        self.accept()


class NewPlaylistDialog(FramedDialog):
    created = pyqtSignal(int)

    def __init__(self, hub: RepositoryHub, parent=None, preset_ids: list[int] | None = None) -> None:
        super().__init__("New Playlist", "Multi-tab playlist with drag-and-drop file box",
                         parent, width=560, height=470)
        self.hub = hub
        self.setAcceptDrops(True)
        self._paths: list[str] = []
        self.preset_ids = list(preset_ids or [])
        self.name = QLineEdit()
        self.name.setPlaceholderText("Friday night")
        self.body_layout.addWidget(self.name)
        self.drop = QLabel("Drop video, audio or subtitle files here\nor use Add files")
        self.drop.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.drop.setMinimumHeight(112)
        self.drop.setStyleSheet(
            f"border:1px dashed {theme().border}; border-radius:6px;"
            f"color:{theme().muted}; background:{theme().elevated};")
        self.body_layout.addWidget(self.drop)
        add = QPushButton("  Add files")
        add.setProperty("variant", "outline")
        add.setIcon(IconFactory.icon("plus", 13, theme().text, theme().accent))
        add.clicked.connect(self._browse)
        self.body_layout.addWidget(add, alignment=Qt.AlignmentFlag.AlignLeft)
        self.list = QListWidget()
        self.list.setMinimumHeight(96)
        self.body_layout.addWidget(self.list, 1)
        self.add_button("Cancel", False, self.reject)
        self.add_button("Create playlist", True, self._create)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path:
                self._paths.append(path)
                self.list.addItem(path)
        event.acceptProposedAction()

    def _browse(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Add to playlist", str(Path.home()),
            "Media (*.mp4 *.mkv *.webm *.avi *.mov *.mp3 *.flac *.ogg *.m4a);;All files (*)")
        for path in paths:
            self._paths.append(path)
            self.list.addItem(path)

    def _create(self) -> None:
        playlist_id = self.hub.playlists.create(self.name.text().strip() or "Untitled playlist")
        media_ids = list(self.preset_ids)
        for path in self._paths:
            if not Path(path).is_file():
                continue
            try:
                media_ids.append(self.hub.media.get_or_create(
                    path, title=Path(path).stem, kind="audio"
                    if Path(path).suffix.lower() in {".mp3", ".flac", ".ogg", ".m4a", ".wav", ".opus"}
                    else "video"))
            except Exception:
                continue
        for media_id in media_ids:
            self.hub.playlists.add(playlist_id, int(media_id))
        self.created.emit(int(playlist_id))
        self.accept()


class GoToTimeDialog(FramedDialog):
    def __init__(self, current: float = 0.0, duration: float = 0.0, parent=None) -> None:
        super().__init__("Go to Time", "Jump to an exact hour, minute and second",
                         parent, width=430, height=250)
        self._value = 0.0
        self.duration = max(0.0, duration)
        row = QHBoxLayout()
        row.setSpacing(8)
        current = max(0, int(current))
        self.hours = QSpinBox()
        self.hours.setRange(0, 99)
        self.hours.setSuffix(" h")
        self.hours.setValue(current // 3600)
        self.minutes = QSpinBox()
        self.minutes.setRange(0, 59)
        self.minutes.setSuffix(" m")
        self.minutes.setValue((current % 3600) // 60)
        self.seconds = QSpinBox()
        self.seconds.setRange(0, 59)
        self.seconds.setSuffix(" s")
        self.seconds.setValue(current % 60)
        for box in (self.hours, self.minutes, self.seconds):
            box.setFixedWidth(108)
            row.addWidget(box)
        row.addStretch(1)
        self.body_layout.addLayout(row)
        hint = QLabel("Position is clamped to the current media duration.")
        hint.setObjectName("Tiny")
        self.body_layout.addWidget(hint)
        self.body_layout.addStretch(1)
        self.add_button("Cancel", False, self.reject)
        self.add_button("Go", True, self._ok)

    def _ok(self) -> None:
        self._value = (self.hours.value() * 3600 + self.minutes.value() * 60
                       + self.seconds.value())
        if self.duration:
            self._value = min(self._value, self.duration - 0.05)
        self.accept()

    def value(self) -> float:
        return self._value


class AboutDialog(FramedDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(f"About {APP_NAME}", f"Version {APP_VERSION}  ·  Linux media player",
                         parent, width=560, height=430)
        self.add_button("Close", True, self.accept)
        emblem = QLabel()
        emblem.setPixmap(emblem_pixmap(74))
        emblem.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.body_layout.addWidget(emblem)
        name = QLabel(APP_NAME)
        name.setObjectName("H1")
        name.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.body_layout.addWidget(name)
        tagline = QLabel("A quiet, exact media player. Built with PyQt6, libmpv and SQLite.")
        tagline.setObjectName("Muted")
        tagline.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.body_layout.addWidget(tagline)
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(6)
        pieces = [
            ("Video surface", "libmpv render API + OpenGL (fallback: preview engine)"),
            ("Libmpv", "available" if libmpv_available() else "not installed — preview engine active"),
            ("FFmpeg", "available" if ffmpeg_available() else "not installed"),
            ("Database", str(DB_PATH)),
            ("Cache", str(CACHE_DIR)),
            ("License", "Original clean-room implementation"),
        ]
        for index, (key, value) in enumerate(pieces):
            k = QLabel(key)
            k.setObjectName("Muted")
            v = QLabel(value)
            v.setWordWrap(True)
            grid.addWidget(k, index, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(v, index, 1)
        box = QWidget()
        box.setObjectName("Panel")
        box.setLayout(grid)
        grid.setContentsMargins(14, 12, 14, 12)
        self.body_layout.addWidget(box)
        hint = QLabel("Shortcuts: F5 settings  ·  F6 studio  ·  F12 library drawer  ·  Tab performance")
        hint.setObjectName("Tiny")
        hint.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.body_layout.addWidget(hint)
        self.body_layout.addStretch(1)


class ConfirmDialog(FramedDialog):
    def __init__(self, title: str, message: str, parent=None,
                 confirm: str = "Confirm", danger: bool = False) -> None:
        super().__init__(title, "", parent, width=460, height=230)
        label = QLabel(message)
        label.setWordWrap(True)
        self.body_layout.addWidget(label)
        self.body_layout.addStretch(1)
        self.add_button("Cancel", False, self.reject)
        self.add_button(confirm, True, self.accept)
        if danger:
            for button in self.footer.findChildren(QPushButton):
                if button.text() == confirm:
                    button.setProperty("variant", "danger")
                    button.style().unpolish(button)
                    button.style().polish(button)
