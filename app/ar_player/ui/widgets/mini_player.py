"""Floating transport card shown while browsing the library."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QPoint, QRectF, Qt, QSettings, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath
from PyQt6.QtWidgets import QSlider, QWidget

from ...i18n import translate_widget_tree, translator
from ..theme import theme
from ..widgets.common import IconButton
from .artwork import paint_artwork


class MiniPlayer(QWidget):
    playPauseClicked = pyqtSignal()
    muteClicked = pyqtSignal()
    seekRequested = pyqtSignal(float)
    expandClicked = pyqtSignal()
    fullscreenClicked = pyqtSignal()
    closeClicked = pyqtSignal()
    geometryChanged = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(260, 165)
        self.setMaximumSize(560, 340)
        self.resize(400, 250)
        self.media: dict = {}
        self.position = 0.0
        self.duration = 0.0
        self.paused = False
        self.muted = False
        self._has_video_surface = False
        self._drag_offset: QPoint | None = None
        self._user_placed = False
        self._saved_position = QSettings("ARPlayer", "Window").value(
            "mini_player_position", None, type=QPoint)
        self.setStyleSheet("background: transparent;")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self.seek = QSlider(Qt.Orientation.Horizontal, self)
        self.seek.setRange(0, 1000)
        self.seek.setFixedHeight(14)
        self.seek.setStyleSheet(
            "QSlider::groove:horizontal{height:4px;background:#353535;border-radius:2px;}"
            "QSlider::sub-page:horizontal{background:#D42A3A;border-radius:2px;}"
            "QSlider::handle:horizontal{width:9px;margin:-3px 0;background:#FFFFFF;"
            "border-radius:5px;}")
        self.seek.sliderReleased.connect(self._seek_released)

        self.play_pause = IconButton("pause", 17, "Play / Pause", parent=self)
        self.mute = IconButton("volume", 15, "Mute", parent=self)
        self.expand = IconButton("theater", 15, "Expand to Player", parent=self)
        self.fullscreen = IconButton("fullscreen", 15, "Fullscreen", parent=self)
        self.close = IconButton("close", 15, "Stop", parent=self)
        self.play_pause.clicked.connect(self.playPauseClicked)
        self.mute.clicked.connect(self.muteClicked)
        self.expand.clicked.connect(self.expandClicked)
        self.fullscreen.clicked.connect(self.fullscreenClicked)
        self.close.clicked.connect(self.closeClicked)
        self.grip = _MiniResizeGrip(self)
        self.grip.resized.connect(self._resize_from_grip)
        self.hide()
        translate_widget_tree(self)

    def set_video_surface(self, enabled: bool) -> None:
        self._has_video_surface = enabled
        self.update()

    def set_media(self, media: dict, position: float, duration: float,
                  paused: bool, muted: bool = False) -> None:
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
        height = self.height()
        scale = min(width / 400.0, height / 250.0)
        margin = max(8, round(10 * scale))
        artwork_height = max(50, min(round(height * 0.56), height - 112))
        title_y = margin + artwork_height + max(2, round(3 * scale))
        subtitle_y = title_y + max(13, round(15 * scale))
        seek_y = height - max(53, round(58 * scale))
        controls_y = height - max(36, round(40 * scale))
        size = max(26, round(30 * scale))
        play_size = size + max(2, round(4 * scale))
        self.seek.setGeometry(margin, seek_y, width - margin * 2,
                              max(12, round(14 * scale)))
        self._title_rect = QRectF(margin + 2, title_y, width - margin * 2 - 4,
                                  max(16, round(20 * scale)))
        self._subtitle_rect = QRectF(margin + 2, subtitle_y, width - 130,
                                     max(13, round(15 * scale)))
        controls = [
            (self.play_pause, margin + 18, controls_y - 2, play_size),
            (self.mute, margin + play_size + 24, controls_y, size),
            (self.fullscreen, width - margin - size, controls_y, size),
            (self.expand, width - margin - size * 2 - 4, margin, size),
            (self.close, width - margin - size, margin, size),
        ]
        for button, x, y, size in controls:
            button.setGeometry(x, y, size, size)
        self.grip.setGeometry(0, height - 19, 20, 19)
        self.geometryChanged.emit()

    def _seek_released(self) -> None:
        if self.duration > 0:
            self.seekRequested.emit(self.duration * self.seek.value() / 1000)

    def paintEvent(self, event) -> None:
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        card = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(QColor(t.border))
        p.setBrush(Qt.BrushStyle.NoBrush if self._has_video_surface
                   else QColor(t.sidebar))
        p.drawRoundedRect(card, 10, 10)

        if not self._has_video_surface:
            thumb = self._video_rect()
            artwork = self.media.get("artwork") or self.media.get("album") or self.media.get("title") or "media"
            paint_artwork(p, thumb, str(artwork), rounded=6)
        else:
            card_path = QPainterPath()
            card_path.addRoundedRect(card, 10, 10)
            video_path = QPainterPath()
            video_path.addRoundedRect(self._video_rect(), 6, 6)
            p.fillPath(card_path.subtracted(video_path), QColor(t.sidebar))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 145))
        scale = min(self.width() / 400.0, self.height() / 250.0)
        size = max(26, round(30 * scale))
        margin = max(8, round(10 * scale))
        p.drawRoundedRect(QRectF(self.width() - margin - size * 2 - 8,
                                 margin - 2, size * 2 + 10, size + 4), 7, 7)
        p.drawRoundedRect(QRectF(20, self.height() - max(42, round(46 * scale)),
                                 self.width() - 30, max(39, round(43 * scale))),
                          7, 7)

        path = str(self.media.get("path") or "")
        title = str(self.media.get("title") or Path(path).name or
                    translator().t("Nothing playing", "Nothing playing"))
        p.setPen(QColor(t.text))
        font = p.font()
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.Medium)
        p.setFont(font)
        p.drawText(self._title_rect,
                   Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight,
                                              self.width() - 24))
        p.setPen(QColor(t.muted))
        font.setPixelSize(10)
        font.setWeight(QFont.Weight.Normal)
        p.setFont(font)
        album_or_folder = self.media.get("album") or Path(path).parent.name or "Media"
        p.drawText(self._subtitle_rect,
                   Qt.AlignmentFlag.AlignVCenter, str(album_or_folder))
        p.end()

    def mousePressEvent(self, event) -> None:
        if (event.button() == Qt.MouseButton.LeftButton
                and event.position().y() < self.height() - 44):
            self._drag_offset = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            parent = self.parentWidget()
            if parent is not None:
                candidate = QPoint(self.x(), self.y()) + event.position().toPoint() - self._drag_offset
                self.move(max(12, min(parent.width() - self.width() - 12,
                                      candidate.x())),
                          max(12, min(parent.height() - self.height() - 12,
                                      candidate.y())))
                self._user_placed = True
                self.geometryChanged.emit()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._drag_offset is not None:
            parent = self.parentWidget()
            moved = self._user_placed
            self._drag_offset = None
            if parent is not None and moved:
                QSettings("ARPlayer", "Window").setValue(
                    "mini_player_position", self.pos())
        super().mouseReleaseEvent(event)

    def restore_saved_position(self, parent: QWidget) -> bool:
        if self._saved_position is None:
            return False
        self.move(self._saved_position)
        self._clamp_to_parent(parent)
        self._user_placed = True
        return True

    def _clamp_to_parent(self, parent: QWidget) -> None:
        self.move(max(12, min(parent.width() - self.width() - 12, self.x())),
                  max(12, min(parent.height() - self.height() - 12, self.y())))

    def _resize_from_grip(self, delta: QPoint) -> None:
        aspect = 1.6
        width_from_x = self.width() - delta.x()
        width_from_y = (self.height() + delta.y()) * aspect
        width = round(width_from_x if abs(delta.x()) > abs(delta.y())
                      else width_from_y)
        width = max(260, min(560, width))
        height = max(165, min(340, round(width / aspect)))
        parent = self.parentWidget()
        right_edge = self.x() + self.width()
        self.resize(width, height)
        if parent is not None:
            self.move(max(12, min(parent.width() - width - 12,
                                  right_edge - width)), self.y())
        self.geometryChanged.emit()

    def _video_rect(self) -> QRectF:
        margin = max(8, round(10 * min(self.width() / 400.0,
                                      self.height() / 250.0)))
        height = max(50, min(round(self.height() * 0.56),
                             self.height() - 112))
        return QRectF(margin, margin, self.width() - margin * 2, height)


class _MiniResizeGrip(QWidget):
    resized = pyqtSignal(QPoint)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._origin: QPoint | None = None
        self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        self.setToolTip("Resize mini-player")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        translate_widget_tree(self)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor(theme().muted))
        for offset in (5, 9, 13):
            painter.drawLine(2, self.height() - offset,
                             offset - 1, self.height() - 2)
        painter.end()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._origin = event.globalPosition().toPoint()

    def mouseMoveEvent(self, event) -> None:
        if self._origin is not None and event.buttons() & Qt.MouseButton.LeftButton:
            delta = event.globalPosition().toPoint() - self._origin
            self._origin = event.globalPosition().toPoint()
            self.resized.emit(delta)

    def mouseReleaseEvent(self, event) -> None:
        self._origin = None
