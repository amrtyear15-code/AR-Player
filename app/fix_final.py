import os
from pathlib import Path

print("Applying final professional fix...")

# 1. The Ultimate bottom_bar.py (Icons + Drag & Drop + Wedge Volume + Auto Height)
bb_code = '''from __future__ import annotations
from PyQt6.QtCore import QPoint, QSize, Qt, QTimer, pyqtSignal, QSettings, QPointF, QEvent, QMimeData
from PyQt6.QtGui import QPixmap, QPainter, QPolygonF, QColor, QLinearGradient, QPen, QDrag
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
        self.setRange(0, 100); self.setValue(100); self.setFixedSize(80, 24)
    def paintEvent(self, event):
        painter = QPainter(self); painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height(); ratio = self.value() / 100.0
        p0, p1, p2 = QPointF(0, h/2), QPointF(w, 0), QPointF(w, h)
        polygon = QPolygonF([p0, p1, p2])
        painter.setBrush(QColor("#111111")); painter.setPen(QPen(QColor("#333333"), 1.5))
        painter.drawPolygon(polygon)
        if ratio > 0:
            p1_fill, p2_fill = QPointF(w * ratio, 0), QPointF(w * ratio, h)
            polygon_fill = QPolygonF([p0, p1_fill, p2_fill])
            gradient = QLinearGradient(0, 0, w, 0)
            gradient.setColorAt(0.0, QColor("#8CC63F")); gradient.setColorAt(0.7, QColor("#D9B63F")); gradient.setColorAt(1.0, QColor("#E24A32"))
            painter.setBrush(gradient); painter.setPen(Qt.PenStyle.NoPen)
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
        self.setMinimumHeight(126) # Ensures no squishing
        self._duration, self._position = 0.0, 0.0
        self._chapters, self._media, self._extras = [], {}, {}
        self._customize_mode = False
        self._drop_index = -1
        self.setAcceptDrops(True)
        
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
        time_row.addWidget(self.elapsed); time_row.addWidget(self.chapter_label, 1); time_row.addWidget(self.total)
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
        self.prev = IconButton("prev", 21, "Previous"); self.prev.setFixedSize(36, 36); self.prev.clicked.connect(lambda: self.actionRequested.emit("prev"))
        self.back10_btn = IconButton("back10", 20, "Back 10s"); self.back10_btn.setFixedSize(36, 36); self.back10_btn.clicked.connect(lambda: self.actionRequested.emit("seek_back10"))
        
        self.play = QPushButton(); self.play.setObjectName("PlayButton"); self.play.setFixedSize(44, 28)
        self.play.setIcon(IconFactory.icon("play", 21, theme().on_accent, theme().accent)) # RESTORED PLAY ICON
        self.play.setIconSize(QSize(16, 16)); self.play.clicked.connect(lambda: self.actionRequested.emit("play_pause"))
        
        self.forward10_btn = IconButton("forward10", 20, "Forward 10s"); self.forward10_btn.setFixedSize(36, 36); self.forward10_btn.clicked.connect(lambda: self.actionRequested.emit("seek_forward10"))
        self.next = IconButton("next", 21, "Next"); self.next.setFixedSize(36, 36); self.next.clicked.connect(lambda: self.actionRequested.emit("next"))
        self.stop = IconButton("stop", 18, "Stop"); self.stop.setFixedSize(34, 34); self.stop.clicked.connect(lambda: self.actionRequested.emit("stop"))
        self.speed = QPushButton("1.0x"); self.speed.setProperty("variant", "pill")
        
        self.volume_icon = IconButton("volume", 16, "Mute"); self.volume_icon.clicked.connect(lambda: self.actionRequested.emit("mute"))
        self.volume = WedgeVolumeSlider(); self.volume.valueChanged.connect(self.volumeChanged.emit)
        
        self.subtitles = IconButton("subtitle", 17, "Subtitles", checkable=True); self.subtitles.clicked.connect(lambda: self.actionRequested.emit("subtitles"))
        self.audio = IconButton("audio", 17, "Audio"); self.audio.clicked.connect(lambda: self.actionRequested.emit("audio"))
        self.sidebar = IconButton("sidebar", 17, "Sidebar", checkable=True); self.sidebar.clicked.connect(lambda: self.actionRequested.emit("sidebar"))
        self.fullscreen = IconButton("fullscreen", 17, "Fullscreen"); self.fullscreen.clicked.connect(lambda: self.actionRequested.emit("fullscreen"))

    def _extra(self, token: str) -> QWidget:
        if token in self._extras: return self._extras[token]
        icon, tip, action = EXTRA_TOKENS.get(token, ("chevron_right", token.title(), token))
        button = IconButton(icon, 16, tip)
        button.clicked.connect(lambda checked=False, a=action: self.actionRequested.emit(a))
        self._extras[token] = button; return button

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
            if token == "spacer": self.controls.addStretch(1)
            elif token == "divider":
                line = QFrame(); line.setFixedSize(1, 18); line.setStyleSheet(f"background:{theme().border};")
                self.controls.addWidget(line)
            elif token == "volume":
                self.volume_icon.show(); self.volume.show()
                self.controls.addWidget(self.volume_icon); self.controls.addWidget(self.volume)
            else:
                widget = widgets.get(token)
                if widget is not None: widget.show(); self.controls.addWidget(widget)
                else: self.controls.addWidget(self._extra(token))
        if not any(t == "spacer" for t in self._tokens): self.controls.addStretch(1)

    def set_customize_mode(self, enabled: bool) -> None:
        self._customize_mode = enabled
        self._drop_index = -1
        for child in self.findChildren(QWidget):
            if enabled: child.installEventFilter(self)
            else: child.removeEventFilter(self)
        self.update()

    def eventFilter(self, watched, event) -> bool:
        if getattr(self, "_customize_mode", False):
            et = event.type()
            if et == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                for idx, tok in enumerate(self._tokens):
                    w = self.controls.itemAt(idx).widget() if idx < self.controls.count() else None
                    if w is not None and (w is watched or w.isAncestorOf(watched)):
                        d = QDrag(self); m = QMimeData(); m.setText(f"bar:{idx}:{tok}"); d.setMimeData(m); d.exec(Qt.DropAction.MoveAction)
                        return True
                return True
            if et in (QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick): return True
        return super().eventFilter(watched, event)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not getattr(self, "_customize_mode", False): return
        p = QPainter(self); p.setPen(QPen(QColor("#6E6E6E"), 1, Qt.PenStyle.DashLine))
        r = self.controls.geometry()
        if r.isValid(): p.drawRoundedRect(r.adjusted(-2, -2, 2, 2), 4, 4)
        for i in range(self.controls.count()):
            w = self.controls.itemAt(i).widget()
            if w is not None and w.isVisible(): p.drawRoundedRect(w.geometry().adjusted(-1, -1, 1, 1), 4, 4)
        if self._drop_index >= 0:
            p.setPen(QPen(QColor(theme().accent), 2))
            x = r.left()
            if self._drop_index < self.controls.count():
                w = self.controls.itemAt(self._drop_index).widget()
                if w is not None: x = w.geometry().left() - 3
            elif self.controls.count() > 0:
                w = self.controls.itemAt(self.controls.count() - 1).widget()
                if w is not None: x = w.geometry().right() + 3
            p.drawLine(x, r.top(), x, r.bottom())
        p.end()

    def _calc_drop_index(self, x: int) -> int: # RESTORED INDEX CALCULATION
        for i in range(self.controls.count()):
            w = self.controls.itemAt(i).widget()
            if w is not None and x < w.geometry().center().x():
                return i
        return len(self._tokens)

    def dragEnterEvent(self, event) -> None:
        if getattr(self, "_customize_mode", False) and event.mimeData().hasText(): event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None: # RESTORED DRAG MOVE
        if getattr(self, "_customize_mode", False) and event.mimeData().hasText():
            self._drop_index = self._calc_drop_index(int(event.position().x()))
            self.update()
            event.acceptProposedAction()

    def dropEvent(self, event) -> None: # RESTORED EXACT DROP LOGIC
        if not getattr(self, "_customize_mode", False) or not event.mimeData().hasText(): return
        raw = event.mimeData().text()
        idx = self._calc_drop_index(int(event.position().x()))
        tokens = list(self._tokens)
        
        if raw.startswith("bar:"):
            _, old_s, tok = raw.split(":", 2)
            old_i = int(old_s)
            if 0 <= old_i < len(tokens):
                tokens.pop(old_i)
                if idx > old_i: idx -= 1
            tokens.insert(max(0, min(len(tokens), idx)), tok)
        elif raw.startswith("palette:"):
            tok = raw.split(":", 1)[1]
            tokens.insert(max(0, min(len(tokens), idx)), tok)
            
        self._drop_index = -1
        self.set_toolbar_layout(tokens)
        event.acceptProposedAction()

    def attach_overlay(self, parent: QWidget) -> None:
        self._overlay_parent = parent; self.thumb_card = ThumbCard(parent); self.thumb_card.hide()

    def set_media(self, media: dict) -> None:
        self._media = dict(media or {}); self.media_title.setText(str(media.get("title") or "Nothing playing"))
        if media.get("season") is not None: self.folder_pill.setText(f"S{int(media['season']):02d}"); self.folder_pill.show()
        else: self.folder_pill.hide()

    def set_duration(self, duration: float) -> None:
        self._duration = max(0.0, float(duration)); self.seek.duration = self._duration; self.seek.update(); self._update_times()

    def set_position(self, position: float) -> None:
        self._position = max(0.0, float(position)); self.seek.set_position(self._position); self._update_times(); self._update_chapter()

    def set_chapters(self, chapters: list[dict]) -> None:
        self._chapters = chapters or []; self.seek.set_chapters(self._chapters); self._update_chapter()

    def set_bookmarks(self, marks: list[float]) -> None: self.seek.set_bookmarks(marks)

    def set_playback(self, paused: bool, speed: float = 1.0) -> None:
        t = theme()
        self.play.setStyleSheet(f"QPushButton#PlayButton {{ background:{'#666666' if paused else t.accent}; border:none; border-radius:7px; }}")
        self.play.setIcon(IconFactory.icon("play" if paused else "pause", 16, t.on_accent, t.accent)) # RESTORED PLAY/PAUSE ICON
        self.speed.setText(f"{speed:.1f}x")

    def set_volume(self, value: int) -> None:
        self.volume.setValue(value); self.volume_icon.set_icon_name("volume_off" if value == 0 else "volume")

    def _update_times(self) -> None:
        self.elapsed.setText(clock(self._position, force_hours=True)); self.total.setText(clock(self._duration, force_hours=True)); self.seek.set_position(self._position)

    def _update_chapter(self) -> None:
        for chapter in self._chapters:
            if float(chapter.get("start", 0)) <= self._position <= float(chapter.get("end", self._duration)):
                self.chapter_label.setText(str(chapter.get("title", ""))); return
        self.chapter_label.setText("")

    def get_tokens(self) -> list[str]: return list(self._tokens)
    def set_seekbar_dimensions(self, thickness_px: int, min_width_px: int) -> None: self.seek.set_track_thickness(thickness_px)
'''
Path("ar_player/ui/windows/bottom_bar.py").write_text(bb_code)
print("bottom_bar.py FIXED with Icons and Drag&Drop.")

# 2. Fix main_window.py variable name
mw_path = Path("ar_player/ui/windows/main_window.py")
if mw_path.exists():
    code = mw_path.read_text()
    code = code.replace("volume_slider", "volume")
    code = code.replace("volume.valueChangedChanged", "volume.valueChanged")
    mw_path.write_text(code)
    print("main_window.py FIXED.")

print("Done! Run: python -m ar_player")
