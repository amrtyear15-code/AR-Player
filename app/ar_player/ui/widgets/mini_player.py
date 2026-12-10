"""Floating docked mini-player shown while browsing the library (Player-1 & Player-2)."""
from __future__ import annotations

from pathlib import Path
from PyQt6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QImage, QPainter
from PyQt6.QtOpenGLWidgets import QOpenGLWidget
from PyQt6.QtWidgets import QWidget

from ..theme import theme
from ..theme.icons import IconFactory
from .artwork import paint_artwork


class MiniPlayer(QWidget):
    playPauseClicked = pyqtSignal()
    expandClicked = pyqtSignal()
    queueClicked = pyqtSignal()
    closeClicked = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(348, 250)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.media: dict = {}
        self.position = 0.0
        self.duration = 0.0
        self.paused = False
        self.queue_count = 4
        self._dock_side = "right"
        self._drag_offset: QPoint | None = None
        self._live_frame: QImage | None = None
        self.setStyleSheet("background: transparent;")
        self.hide()

        self._grab_timer = QTimer(self)
        self._grab_timer.setInterval(45)
        self._grab_timer.timeout.connect(self._grab_live)

    def _grab_live(self) -> None:
        if not self.isVisible() or self.paused:
            return
        win = self.window()
        stage = getattr(win, "stage", None)
        renderer = getattr(stage, "_renderer", None) if stage is not None else None
        try:
            if isinstance(renderer, QOpenGLWidget):
                img = renderer.grabFramebuffer()
                if not img.isNull():
                    self._live_frame = img
                    self.update()
        except Exception:
            pass

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._grab_live()
        self._grab_timer.start()

    def hideEvent(self, event) -> None:
        if hasattr(self, '_grab_timer'): self._grab_timer.stop()
        super().hideEvent(event)

    def set_media(self, media: dict, position: float, duration: float,
                  paused: bool, queue_count: int = 0) -> None:
        self.media = dict(media or {})
        self.position = position
        self.duration = duration
        self.paused = paused
        self.queue_count = queue_count
        if self.media:
            self.show()
            self.raise_()
        self.update()

    def paintEvent(self, event) -> None:
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        card = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(QColor(t.border))
        p.setBrush(QColor(t.sidebar))
        p.drawRoundedRect(card, 10, 10)

        thumb = QRectF(10, 10, self.width() - 20, 168)
        if self._live_frame is not None and not self._live_frame.isNull():
            p.save()
            p.drawImage(thumb.toRect(), self._live_frame)
            p.restore()
        else:
            seed = str(self.media.get("artwork") or "harbour")
            paint_artwork(p, thumb, seed, rounded=6)

        # Progress bar right under video frame
        progress = self.position / self.duration if self.duration > 0 else 0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.track))
        p.drawRoundedRect(QRectF(10, 184, self.width() - 20, 4), 2, 2)
        p.setBrush(QColor(t.accent))
        p.drawRoundedRect(QRectF(10, 184, (self.width() - 20) * max(0.0, min(1.0, progress)), 4), 2, 2)

        # File name
        p.setPen(QColor(t.text))
        font = p.font()
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.Medium)
        p.setFont(font)
        ps = str(self.media.get("path") or "")
        title = Path(ps).name if (ps and not ps.startswith("demo://")) else str(self.media.get("title") or "Nothing playing")
        fm = p.fontMetrics()
        p.drawText(QRectF(12, 194, self.width() - 24, 20), Qt.AlignmentFlag.AlignVCenter,
                   fm.elidedText(title, Qt.TextElideMode.ElideRight, self.width() - 24))

        # Folder & Series pills + Queue icon on bottom right
        p.setPen(QColor(t.muted))
        font.setPixelSize(11)
        font.setWeight(QFont.Weight.Normal)
        p.setFont(font)
        folder_name = Path(ps).parent.name if (ps and not ps.startswith("demo://")) else f"S{int(self.media.get('season') or 1):02d}"
        series_name = str(self.media.get("series") or folder_name)
        p.drawPixmap(12, 221, IconFactory.pixmap("folder", 14, t.muted, t.accent))
        p.drawText(QRectF(30, 218, 110, 20), Qt.AlignmentFlag.AlignVCenter, folder_name)
        p.drawPixmap(110, 221, IconFactory.pixmap("user", 14, t.muted, t.accent))
        p.drawText(QRectF(128, 218, 120, 20), Qt.AlignmentFlag.AlignVCenter, series_name)

        p.drawPixmap(self.width() - 28, 221, IconFactory.pixmap("playlists", 15, t.muted, t.accent))
        p.end()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            if pos.x() > self.width() - 38 and pos.y() > 210:
                self.queueClicked.emit()
                return
            self._drag_offset = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            parent = self.parentWidget()
            if parent is not None:
                nx = max(12, min(parent.width() - self.width() - 12, self.x() + event.position().toPoint().x() - self._drag_offset.x()))
                self.move(nx, self.y())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._drag_offset is not None:
            parent = self.parentWidget()
            moved = abs(event.position().toPoint().x() - self._drag_offset.x()) > 12
            self._drag_offset = None
            if parent is not None and moved:
                if self.x() + self.width() // 2 < parent.width() // 2:
                    self._dock_side = "left"
                    self.move(16, parent.height() - self.height() - 16)
                else:
                    self._dock_side = "right"
                    self.move(parent.width() - self.width() - 16, parent.height() - self.height() - 16)
                return
            if event.position().y() < 180:
                self.expandClicked.emit()
        super().mouseReleaseEvent(event)
