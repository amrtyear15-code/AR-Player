import os
from pathlib import Path

print("Fixing files...")

# 1. Clean bottom_bar.py
bb_code = '''from __future__ import annotations
from PyQt6.QtCore import QPoint, QSize, Qt, QTimer, pyqtSignal, QSettings, QPointF
from PyQt6.QtGui import QPixmap, QPainter, QPolygonF, QColor, QLinearGradient, QPen
from PyQt6.QtWidgets import (QSlider, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget)
from ..theme import theme
from ..theme.icons import IconFactory
from ..widgets.common import IconButton, clock
from ..widgets.seekbar import SeekBar
from ..widgets.thumb_card import ThumbCard

DEFAULT_TOKENS = ["drawer", "folder", "title", "spacer", "prev", "back10", "play", "forward10", "next", "stop", "spacer", "speed", "volume", "subtitles", "audio", "sidebar", "fullscreen"]

EXTRA_TOKENS: dict[str, tuple[str, str, str]] = {
    "back10": ("back10", "Back 10 seconds", "seek_back10"), "back15": ("back10", "Back 15 seconds", "seek_back15"),
    "forward15": ("forward10", "Forward 15 seconds", "seek_forward15"), "divider": ("divider", "Divider", "none"),
    "artist": ("info", "Artist Name", "artist"), "playlist_name": ("playlists", "Playlist Name", "playlist_name"),
    "forward10": ("forward10", "Forward 15 seconds", "seek_forward15"), "repeat": ("repeat", "Cycle repeat mode (L)", "repeat"),
    "shuffle": ("shuffle", "Shuffle queue", "shuffle"), "record": ("record", "Clip recorder (Alt+C)", "record"),
    "snapshot": ("screenshot", "Save screenshot (Ctrl+E)", "screenshot"), "pip": ("pip", "Picture in Picture", "pip"),
    "hdr": ("hdr", "HDR tone mapping", "hdr"), "zoom": ("zoom", "Zoom / pan and scan", "zoom"),
    "home": ("home", "Go to Home", "home"), "properties": ("info", "Properties", "properties"),
    "replay": ("replay", "Replay from the start", "replay"), "chapters": ("chapters", "Chapters", "chapters"),
    "favorite": ("star", "Favourite", "favorite"), "bookmark": ("bookmark_add", "Add bookmark (P)", "bookmark_add"),
    "bookmarks": ("bookmark", "Bookmarks (H)", "bookmarks_show"), "playlists": ("playlists", "Playlists", "playlists"),
    "thumbnail": ("monitor", "Hover thumbnail previews", "thumbnail"), "visualizer": ("waveform", "Audio visualisation", "visualizer"),
}

class WedgeVolumeSlider(QSlider):
    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setRange(0, 100)
        self.setValue(100)
        self.setFixedSize(80, 24)
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        ratio = self.value() / 100.0
        p0, p1, p2 = QPointF(0, h/2), QPointF(w, 0), QPointF(w, h)
        polygon = QPolygonF([p0, p1, p2])
        painter.setBrush(QColor("#111111"))
        painter.setPen(QPen(QColor("#333333"), 1.5))
        painter.drawPolygon(polygon)
        if ratio > 0:
            p1_fill, p2_fill = QPointF(w * ratio, 0), QPointF(w * ratio, h)
            polygon_fill = QPolygonF([p0, p1_fill, p2_fill])
            gradient = QLinearGradient(0, 0, w, 0)
            gradient.setColorAt(0.0, QColor("#8CC63F"))
            gradient.setColorAt(0.7, QColor("#D9B63F"))
            gradient.setColorAt(1.0, QColor("#E24A32"))
            painter.setBrush(gradient)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon(polygon_fill)
        painter.end()
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            x = max(0, min(self.width(), int(event.position().x())))
            self.setValue(int((x / self.width()) * 100))
    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            x = max(0, min(self.width(), int(event.position().x())))
            self.setValue(int((x / self.width()) * 100))

class BottomBar(QWidget):
    actionRequested = pyqtSignal(str)
    seekRequested = pyqtSignal(float)
    scrubStarted = pyqtSignal()
    scrubEnded = pyqtSignal()
    volumeChanged = pyqtSignal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("BottomBar")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._duration, self._position = 0.0, 0.0
        self._chapters, self._media, self._extras = [], {}, {}
        
        self.settings = QSettings("ARPlayer", "Layout")
        saved = self.settings.value("toolbar_tokens")
        self._tokens = saved if saved and isinstance(saved, list) else list(DEFAULT_TOKENS)
        self._overlay_parent = None
        self.thumb_card = None

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 8, 16, 12)
        root.setSpacing(4)

        self.seek = SeekBar()
        self.seek.seekRequested.connect(self.seekRequested)
        self.seek.scrubStarted.connect(self.scrubStarted)
        self.seek.scrubEnded.connect(self.scrubEnded)
        root.addWidget(self.seek)

        self.time_row_widget = QWidget()
        time_row = QHBoxLayout(self.time_row_widget)
        time_row.setContentsMargins(0, 0, 0, 0)
        self.elapsed = QLabel("00:00:00"); self.elapsed.setObjectName("SeekTime")
        self.chapter_label = QLabel(""); self.chapter_label.setObjectName("Meta"); self.chapter_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.total = QLabel("00:00:00"); self.total.setObjectName("SeekTimeDim")
        time_row.addWidget(self.elapsed)
        time_row.addWidget(self.chapter_label, 1)
        time_row.addWidget(self.total)
        root.addWidget(self.time_row_widget)

        self.controls = QHBoxLayout()
        self.controls.setSpacing(6)
        self._create_widgets()
        root.addLayout(self.controls)
        self.set_toolbar_layout(self._tokens)

    def _create_widgets(self) -> None:
        self.drawer_button = IconButton("sidebar_left", 17, "Drawer"); self.drawer_button.clicked.connect(lambda: self.actionRequested.emit("drawer"))
        self.folder_pill = QPushButton("S01"); self.folder_pill.setProperty("variant", "pill")
        self.media_title = QLabel("Nothing playing"); self.media_title.setObjectName("Meta"); self.media_title.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self.prev = IconButton("prev", 21, "Previous"); self.prev.clicked.connect(lambda: self.actionRequested.emit("prev"))
        self.back10_btn = IconButton("back10", 20, "Back 10s"); self.back10_btn.clicked.connect(lambda: self.actionRequested.emit("seek_back10"))
        self.play = QPushButton(); self.play.setObjectName("PlayButton"); self.play.setFixedSize(44, 28); self.play.clicked.connect(lambda: self.actionRequested.emit("play_pause"))
        self.forward10_btn = IconButton("forward10", 20, "Forward 10s"); self.forward10_btn.clicked.connect(lambda: self.actionRequested.emit("seek_forward10"))
        self.next = IconButton("next", 21, "Next"); self.next.clicked.connect(lambda: self.actionRequested.emit("next"))
        self.stop = IconButton("stop", 18, "Stop"); self.stop.clicked.connect(lambda: self.actionRequested.emit("stop"))
        self.speed = QPushButton("1.0x"); self.speed.setProperty("variant", "pill")
        
        self.volume_icon = IconButton("volume", 16, "Mute"); self.volume_icon.clicked.connect(lambda: self.actionRequested.emit("mute"))
        self.volume = WedgeVolumeSlider()
        self.volume.valueChanged.connect(self.volumeChanged.emit)
        
        self.subtitles = IconButton("subtitle", 17, "Subtitles", checkable=True); self.subtitles.clicked.connect(lambda: self.actionRequested.emit("subtitles"))
        self.audio = IconButton("audio", 17, "Audio"); self.audio.clicked.connect(lambda: self.actionRequested.emit("audio"))
        self.sidebar = IconButton("sidebar", 17, "Sidebar", checkable=True); self.sidebar.clicked.connect(lambda: self.actionRequested.emit("sidebar"))
        self.fullscreen = IconButton("fullscreen", 17, "Fullscreen"); self.fullscreen.clicked.connect(lambda: self.actionRequested.emit("fullscreen"))

    def _extra(self, token: str) -> QWidget:
        if token in self._extras: return self._extras[token]
        icon, tip, action = EXTRA_TOKENS.get(token, ("chevron_right", token.title(), token))
        button = IconButton(icon, 16, tip)
        button.clicked.connect(lambda checked=False, a=action: self.actionRequested.emit(a))
        self._extras[token] = button
        return button

    def set_toolbar_layout(self, tokens: list[str] | str) -> None:
        if isinstance(tokens, str): tokens = [t.strip() for t in tokens.split(",") if t.strip()]
        self._tokens = list(tokens or DEFAULT_TOKENS)
        self.settings.setValue("toolbar_tokens", self._tokens)
        
        while self.controls.count():
            item = self.controls.takeAt(0)
            if item.widget(): item.widget().hide()
            elif item.layout(): item.layout().deleteLater()

        widgets = {
            "drawer": self.drawer_button, "folder": self.folder_pill, "title": self.media_title,
            "prev": self.prev, "back10": self.back10_btn, "play": self.play,
            "forward10": self.forward10_btn, "next": self.next, "stop": self.stop, "speed": self.speed,
            "volume": self.volume_icon, "subtitles": self.subtitles, "audio": self.audio,
            "sidebar": self.sidebar, "fullscreen": self.fullscreen,
        }
        
        for token in self._tokens:
            if token == "spacer":
                self.controls.addStretch(1)
            elif token == "divider":
                line = QFrame(); line.setFixedSize(1, 18); line.setStyleSheet(f"background:{theme().border};")
                self.controls.addWidget(line)
            elif token == "volume":
                self.volume_icon.show(); self.volume.show()
                self.controls.addWidget(self.volume_icon)
                self.controls.addWidget(self.volume)
            else:
                widget = widgets.get(token)
                if widget is not None:
                    widget.show(); self.controls.addWidget(widget)
                else:
                    self.controls.addWidget(self._extra(token))
        if not any(t == "spacer" for t in self._tokens):
            self.controls.addStretch(1)

    def attach_overlay(self, parent: QWidget) -> None:
        self._overlay_parent = parent
        self.thumb_card = ThumbCard(parent)
        self.thumb_card.hide()

    def set_media(self, media: dict) -> None:
        self._media = dict(media or {})
        self.media_title.setText(str(media.get("title") or "Nothing playing"))
        if media.get("season") is not None:
            self.folder_pill.setText(f"S{int(media['season']):02d}"); self.folder_pill.show()
        else: self.folder_pill.hide()

    def set_duration(self, duration: float) -> None:
        self._duration = max(0.0, float(duration))
        self.seek.duration = self._duration; self.seek.update(); self._update_times()

    def set_position(self, position: float) -> None:
        self._position = max(0.0, float(position))
        self.seek.set_position(self._position); self._update_times(); self._update_chapter()

    def set_chapters(self, chapters: list[dict]) -> None:
        self._chapters = chapters or []; self.seek.set_chapters(self._chapters); self._update_chapter()

    def set_bookmarks(self, marks: list[float]) -> None: self.seek.set_bookmarks(marks)

    def set_playback(self, paused: bool, speed: float = 1.0) -> None:
        t = theme()
        self.play.setStyleSheet(f"QPushButton#PlayButton {{ background:{'#666666' if paused else t.accent}; border:none; border-radius:7px; }}")
        self.speed.setText(f"{speed:.1f}x")

    def set_volume(self, value: int) -> None:
        self.volume.setValue(value)
        self.volume_icon.set_icon_name("volume_off" if value == 0 else "volume")

    def _update_times(self) -> None:
        self.elapsed.setText(clock(self._position, force_hours=True))
        self.total.setText(clock(self._duration, force_hours=True))
        self.seek.set_position(self._position)

    def _update_chapter(self) -> None:
        for chapter in self._chapters:
            if float(chapter.get("start", 0)) <= self._position <= float(chapter.get("end", self._duration)):
                self.chapter_label.setText(str(chapter.get("title", ""))); return
        self.chapter_label.setText("")

    def get_tokens(self) -> list[str]: return list(self._tokens)
    def set_customize_mode(self, enabled: bool) -> None: pass
    def set_seekbar_dimensions(self, thickness_px: int, min_width_px: int) -> None: self.seek.set_track_thickness(thickness_px)
'''
Path("ar_player/ui/windows/bottom_bar.py").write_text(bb_code)
print("bottom_bar.py fixed.")

# 2. Clean toolbar_customizer.py
tc_code = '''from __future__ import annotations
from PyQt6.QtCore import QMimeData, QPoint, QRectF, Qt, pyqtSignal, QSettings
from PyQt6.QtGui import QColor, QDrag, QPainter, QPen
from PyQt6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget, QSlider
from ...db.repositories import RepositoryHub
from ..theme import theme
from ..theme.icons import IconFactory
from .bottom_bar import DEFAULT_TOKENS

GRID_ITEMS = [
    ("Spacer", "spacer", "spacer"), ("Divider", "divider", "divider"), ("Playback Speed", "speed", "speed"),
    ("Forward 10s", "forward10", "forward10"), ("Backward 10s", "back10", "back10"),
    ("Forward 15s", "forward15", "forward10"), ("Backward 15s", "back15", "back10"),
    ("Stop", "stop", "stop"), ("Repeat", "repeat", "repeat"), ("Shuffle", "shuffle", "shuffle"),
    ("Record", "record", "record"), ("Snapshot", "snapshot", "screenshot"),
    ("Picture in Picture", "pip", "pip"), ("HDR", "hdr", "hdr"), ("Zoom", "zoom", "zoom"),
    ("Right Sidebar", "sidebar", "sidebar"), ("Quit AR Player", "quit", "close"),
    ("Settings", "settings", "settings"), ("Go Home", "home", "home"), ("Thumbnail", "thumbnail", "monitor"),
    ("File Name", "title", "info"), ("Artist Name", "artist", "info"), ("Folder Name", "folder", "info"),
    ("Playlist Name", "playlist_name", "info"), ("Properties", "properties", "info"),
    ("Replay", "replay", "replay"), ("Chapters", "chapters", "chapters"), ("Favorite", "favorite", "star"),
    ("Bookmark", "bookmark", "bookmark_add"), ("Bookmarks", "bookmarks", "bookmark"), ("Playlists", "playlists", "playlists"), ("Seek Bar", "seekbar", "timeline"),
]

class _TileBox(QWidget):
    def __init__(self, token: str, icon_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.token, self.icon_name = token, icon_name
        self.setFixedSize(36, 36)

class _DraggableTile(QWidget):
    def __init__(self, label: str, token: str, icon_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.token = token
        self.setFixedSize(76, 74)
        lay = QVBoxLayout(self)
        lay.addWidget(_TileBox(token, icon_name, self), 0, Qt.AlignmentFlag.AlignHCenter)
        lbl = QLabel(label); lbl.setWordWrap(True); lbl.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        lbl.setStyleSheet("color:#9A9A9A; font-size:10px;")
        lay.addWidget(lbl)

class ToolbarCustomizer(QDialog):
    saved = pyqtSignal(str)
    def __init__(self, hub: RepositoryHub, parent: QWidget | None = None, bottom_bar=None, top_bar=None) -> None:
        super().__init__(parent)
        self.bottom_bar = bottom_bar or getattr(parent, "bottom", None)
        self._original_tokens = self.bottom_bar.get_tokens() if self.bottom_bar else []
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        self.setFixedSize(780, 490)
        t = theme()
        self.setStyleSheet(f"QDialog {{ background:#181818; border:1px solid {t.border}; border-radius:12px; }}")
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        hdr = QHBoxLayout()
        title = QLabel("Customize Player"); title.setStyleSheet(f"color:{t.text}; font-size:14px; font-weight:600;")
        hdr.addWidget(title); hdr.addStretch(1)
        close_btn = QPushButton("X"); close_btn.setFixedSize(26, 26); close_btn.clicked.connect(self._cancel)
        close_btn.setStyleSheet("background:transparent; color:#9A9A9A; border:none;")
        hdr.addWidget(close_btn); root.addLayout(hdr)
        grid = QGridLayout()
        for idx, (label, tok, icon_name) in enumerate(GRID_ITEMS):
            r, c = divmod(idx, 9)
            grid.addWidget(_DraggableTile(label, tok, icon_name, self), r, c)
        root.addLayout(grid)
        sr = QHBoxLayout()
        l1 = QLabel("Seekbar Thickness:"); l1.setStyleSheet("color:#9A9A9A;font-size:11px;")
        self.h_slider = QSlider(Qt.Orientation.Horizontal); self.h_slider.setRange(4, 24); self.h_slider.setFixedWidth(120); self.h_slider.setValue(8)
        l2 = QLabel("Seekbar Width:"); l2.setStyleSheet("color:#9A9A9A;font-size:11px;")
        self.w_slider = QSlider(Qt.Orientation.Horizontal); self.w_slider.setRange(160, 900); self.w_slider.setFixedWidth(140); self.w_slider.setValue(260)
        for w in (l1, self.h_slider, l2, self.w_slider): sr.addWidget(w)
        sr.addStretch(1); root.addLayout(sr)
        footer = QHBoxLayout()
        cancel_btn = QPushButton("Cancel"); cancel_btn.setFixedSize(88, 32); cancel_btn.clicked.connect(self._cancel)
        cancel_btn.setStyleSheet("background:#2A2A2A; color:#D4D4D4; border-radius:6px;")
        footer.addWidget(cancel_btn)
        reset_btn = QPushButton("Reset"); reset_btn.setFixedSize(88, 32); reset_btn.clicked.connect(self._reset_defaults)
        reset_btn.setStyleSheet("background:#2A2A2A; color:#E0A84B; border-radius:6px;")
        footer.addWidget(reset_btn)
        footer.addStretch(1)
        save_btn = QPushButton("Save"); save_btn.setFixedSize(88, 32); save_btn.clicked.connect(self._save)
        save_btn.setStyleSheet(f"background:{t.accent}; color:#111111; font-weight:600; border-radius:6px;")
        footer.addWidget(save_btn)
        root.addLayout(footer)

    def _reset_defaults(self) -> None:
        if self.bottom_bar: self.bottom_bar.set_toolbar_layout(list(DEFAULT_TOKENS))
        self.h_slider.setValue(8); self.w_slider.setValue(260)

    def _cancel(self) -> None:
        if self.bottom_bar and self._original_tokens: self.bottom_bar.set_toolbar_layout(self._original_tokens)
        self.close()

    def _save(self) -> None:
        if self.bottom_bar:
            tokens = self.bottom_bar.get_tokens()
            self.saved.emit(",".join(tokens))
        self.close()
'''
Path("ar_player/ui/windows/toolbar_customizer.py").write_text(tc_code)
print("toolbar_customizer.py fixed.")

# 3. Fix main_window.py
mw_path = Path("ar_player/ui/windows/main_window.py")
if mw_path.exists():
    code = mw_path.read_text()
    code = code.replace("volume_slider", "volume")
    code = code.replace("volume.valueChangedChanged", "volume.valueChanged")
    mw_path.write_text(code)
    print("main_window.py fixed.")

print("Done. Run: python -m ar_player")
