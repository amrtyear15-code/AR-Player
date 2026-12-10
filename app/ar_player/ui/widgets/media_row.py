"""Compact media row used by the queue, drawer, playlists and list view."""
from __future__ import annotations

from PyQt6.QtCore import QMimeData, QPoint, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QDrag, QPainter
from PyQt6.QtWidgets import QWidget

from ..theme import theme
from ..theme.icons import IconFactory
from .artwork import paint_artwork
from .common import clock


class MediaRow(QWidget):
    activated = pyqtSignal(dict)
    menuRequested = pyqtSignal(dict, QPoint)
    removeRequested = pyqtSignal(dict)

    def __init__(self, row: dict, height: int = 56, show_index: int = 0,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.row = dict(row)
        self.row_height = height
        self.index = show_index
        self.hovered = False
        self.active = False
        self.setFixedHeight(height)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    @property
    def progress(self) -> float:
        try:
            value = float(self.row.get("progress") or self.row.get("percent") or 0)
        except (TypeError, ValueError):
            value = 0.0
        return max(0.0, min(1.0, value / 100 if value > 1.5 else value))

    def enterEvent(self, event) -> None:
        self.hovered = True
        self.update()

    def leaveEvent(self, event) -> None:
        self.hovered = False
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.activated.emit(self.row)
        elif event.button() == Qt.MouseButton.RightButton:
            self.menuRequested.emit(self.row, event.globalPosition().toPoint())

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.activated.emit(self.row)

    def paintEvent(self, event) -> None:
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0, 0, self.width(), self.height())
        if self.active:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t.accent_ghost))
            p.drawRoundedRect(rect.adjusted(0, 1, 0, -1), 4, 4)
            p.setBrush(QColor(t.accent))
            p.drawRoundedRect(QRectF(0, 8, 2, self.height() - 16), 1, 1)
        elif self.hovered:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t.hover))
            p.drawRoundedRect(rect.adjusted(0, 1, 0, -1), 4, 4)

        if self.index:
            p.setPen(QColor(t.muted))
            font = p.font()
            font.setPixelSize(9)
            p.setFont(font)
            p.drawText(QRectF(6, 0, 16, self.height()), Qt.AlignmentFlag.AlignCenter,
                       str(self.index).zfill(2))
            x_start = 26
        else:
            x_start = 6
        thumb_w = int(self.height() * 1.28)
        thumb_h = int(self.height() * 0.72)
        thumb = QRectF(x_start, (self.height() - thumb_h) / 2, thumb_w, thumb_h)
        seed = str(self.row.get("artwork") or self.row.get("series") or "harbour")
        paint_artwork(p, thumb, seed, rounded=3, grain=False)
        if self.progress > 0:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t.track))
            p.drawRect(QRectF(thumb.left(), thumb.bottom() - 2, thumb.width(), 2))
            p.setBrush(QColor(t.accent))
            p.drawRect(QRectF(thumb.left(), thumb.bottom() - 2,
                              thumb.width() * self.progress, 2))
        text_x = thumb.right() + 9
        text_w = self.width() - text_x - (62 if not self.row.get("show_remove") else 92)
        p.setPen(QColor(t.accent if self.active else t.text))
        font = p.font()
        font.setPixelSize(12)
        font.setWeight(600)
        p.setFont(font)
        fm = p.fontMetrics()
        title = str(self.row.get("title") or "Untitled")
        p.drawText(QRectF(text_x, self.height() / 2 - 17, text_w, 17),
                   Qt.AlignmentFlag.AlignVCenter,
                   fm.elidedText(title, Qt.TextElideMode.ElideRight, int(text_w)))
        p.setPen(QColor(t.muted))
        font.setPixelSize(10)
        font.setWeight(400)
        p.setFont(font)
        fm = p.fontMetrics()
        parts = []
        if self.row.get("series"):
            parts.append(str(self.row["series"]))
        if self.row.get("season") is not None and self.row.get("episode") is not None:
            parts.append(f"S{int(self.row['season']):02d}E{int(self.row['episode']):02d}")
        if self.row.get("artist"):
            parts.append(str(self.row["artist"]))
        seconds = self.row.get("duration_sec")
        if seconds:
            parts.append(clock(float(seconds)))
        meta = "  ·  ".join(parts) or "Media"
        p.drawText(QRectF(text_x, self.height() / 2 + 1, text_w, 15),
                   Qt.AlignmentFlag.AlignVCenter,
                   fm.elidedText(meta, Qt.TextElideMode.ElideRight, int(text_w)))
        # drag handle / remove affordance
        if self.hovered:
            p.drawPixmap(self.width() - 24, int(self.height() / 2 - 8),
                         IconFactory.pixmap("grip", 14, t.muted, t.accent))
        p.end()

    def mouseMoveEvent(self, event) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton:
            self.startDrag()
        super().mouseMoveEvent(event)

    def startDrag(self) -> None:
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData("application/x-ar-media", str(self.row.get("id", "")).encode())
        mime.setData("application/x-ar-row-id", str(self.row.get("item_id") or
                                                    self.row.get("queue_id") or "").encode())
        drag.setMimeData(mime)
        drag.setPixmap(self.grab().scaledToWidth(220, Qt.TransformationMode.SmoothTransformation))
        drag.exec(Qt.DropAction.MoveAction)
