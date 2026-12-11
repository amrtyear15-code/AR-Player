"""Floating transport card shown while browsing the library."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QPoint, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtWidgets import QSlider, QWidget

from ...i18n import translate_widget_tree, translator
from ..theme import theme
from ..widgets.common import IconButton
from .artwork import paint_artwork


class MiniPlayer(QWidget):
    playPauseClicked = pyqtSignal()
    previousClicked = pyqtSignal()
    nextClicked = pyqtSignal()
    muteClicked = pyqtSignal()
    seekRequested = pyqtSignal(float)
    expandClicked = pyqtSignal()
    queueClicked = pyqtSignal()
    closeClicked = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(348, 250)
        self.media: dict = {}
        self.position = 0.0
        self.duration = 0.0
        self.paused = False
        self.muted = False
        self._has_video_surface = False
        self._drag_offset: QPoint | None = None
        self.setStyleSheet("background: transparent;")

        self.seek = QSlider(Qt.Orientation.Horizontal, self)
        self.seek.setRange(0, 1000)
        self.seek.setFixedHeight(14)
        self.seek.setStyleSheet(
            "QSlider::groove:horizontal{height:4px;background:#353535;border-radius:2px;}"
            "QSlider::sub-page:horizontal{background:#D42A3A;border-radius:2px;}"
            "QSlider::handle:horizontal{width:9px;margin:-3px 0;background:#FFFFFF;"
            "border-radius:5px;}")
        self.seek.sliderReleased.connect(self._seek_released)

        self.previous = IconButton("prev", 15, "Previous")
        self.play_pause = IconButton("pause", 17, "Play/Pause")
        self.next = IconButton("next", 15, "Next")
        self.mute = IconButton("volume", 15, "Mute")
        self.expand = IconButton("expand", 15, "Expand to Theater")
        self.close = IconButton("close", 15, "Stop")
        self.queue = IconButton("playlists", 15, "Queue")
        self.previous.clicked.connect(self.previousClicked)
        self.play_pause.clicked.connect(self.playPauseClicked)
        self.next.clicked.connect(self.nextClicked)
        self.mute.clicked.connect(self.muteClicked)
        self.expand.clicked.connect(self.expandClicked)
        self.close.clicked.connect(self.closeClicked)
        self.queue.clicked.connect(self.queueClicked)
        self.hide()
        translate_widget_tree(self)

    def set_video_surface(self, enabled: bool) -> None:
        self._has_video_surface = enabled
        self.update()

    def set_media(self, media: dict, position: float, duration: float,
                  paused: bool, queue_count: int = 0, muted: bool = False) -> None:
        self.media = dict(media or {})
        self.position = max(0.0, float(position or 0))
        self.duration = max(0.0, float(duration or 0))
        self.paused = paused
        self.muted = muted
        self.play_pause.set_icon_name("play" if paused else "pause")
        self.mute.set_icon_name("volume_mute" if muted else "volume")
        if not self.seek.isSliderDown():
            self.seek.blockSignals(True)
            self.seek.setValue(round(1000 * self.position / self.duration)
                               if self.duration > 0 else 0)
            self.seek.blockSignals(False)
        if not self.media:
            self.hide()
        self.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        width = self.width()
        self.seek.setGeometry(10, 168, width - 20, 14)
        controls = [
            (self.previous, 10, 211, 30),
            (self.play_pause, 42, 207, 34),
            (self.next, 78, 211, 30),
            (self.mute, 115, 211, 30),
            (self.queue, width - 117, 211, 30),
            (self.expand, width - 78, 211, 30),
            (self.close, width - 40, 211, 30),
        ]
        for button, x, y, size in controls:
            button.setGeometry(x, y, size, size)

    def _seek_released(self) -> None:
        if self.duration > 0:
            self.seekRequested.emit(self.duration * self.seek.value() / 1000)

    def paintEvent(self, event) -> None:
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        card = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(QColor(t.border))
        p.setBrush(QColor(t.sidebar))
        p.drawRoundedRect(card, 10, 10)

        thumb = QRectF(10, 10, self.width() - 20, 150)
        if not self._has_video_surface:
            artwork = self.media.get("artwork") or self.media.get("album") or self.media.get("title") or "media"
            paint_artwork(p, thumb, str(artwork), rounded=6)

        path = str(self.media.get("path") or "")
        title = str(self.media.get("title") or Path(path).name or
                    translator().t("Nothing playing", "Nothing playing"))
        p.setPen(QColor(t.text))
        font = p.font()
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.Medium)
        p.setFont(font)
        p.drawText(QRectF(12, 179, self.width() - 24, 21),
                   Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight,
                                              self.width() - 24))
        p.setPen(QColor(t.muted))
        font.setPixelSize(10)
        font.setWeight(QFont.Weight.Normal)
        p.setFont(font)
        album_or_folder = self.media.get("album") or Path(path).parent.name or "Media"
        p.drawText(QRectF(12, 197, self.width() - 130, 14),
                   Qt.AlignmentFlag.AlignVCenter, str(album_or_folder))
        p.end()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            parent = self.parentWidget()
            if parent is not None:
                nx = max(12, min(parent.width() - self.width() - 12,
                                 self.x() + event.position().toPoint().x()
                                 - self._drag_offset.x()))
                self.move(nx, self.y())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._drag_offset is not None:
            parent = self.parentWidget()
            moved = abs(event.position().toPoint().x() - self._drag_offset.x()) > 12
            self._drag_offset = None
            if parent is not None and moved:
                self.move(parent.width() - self.width() - 16 if
                          self.x() + self.width() // 2 >= parent.width() // 2 else 16,
                          parent.height() - self.height() - 16)
        super().mouseReleaseEvent(event)
