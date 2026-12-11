"""Floating hover thumbnail card used above the seek bar."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPixmap
from PyQt6.QtWidgets import QGraphicsDropShadowEffect, QWidget

from ..theme import theme
from .artwork import paint_artwork


class ThumbCard(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(270, 190)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._time = 0.0
        self._chapter = ""
        self._frame: QPixmap | None = None
        self._seed = "harbour"
        self._compact = False
        self._shadow = QGraphicsDropShadowEffect(self)
        self._shadow.setBlurRadius(28)
        self._shadow.setOffset(0, 8)
        self._shadow.setColor(QColor(0, 0, 0, 180))
        self.setGraphicsEffect(self._shadow)
        self.hide()

    def set_compact(self, compact: bool) -> None:
        self._compact = bool(compact)
        self.setFixedSize(112, 42) if compact else self.setFixedSize(270, 190)

    def show_at(self, time_sec: float, chapter: str, x: int, y: int,
                seed: str = "harbour", frame: QPixmap | None = None) -> None:
        self._time = time_sec
        self._chapter = chapter
        self._seed = seed
        self._frame = frame
        self.adjustSize()
        parent = self.parentWidget()
        if parent:
            x = max(6, min(x - self.width() // 2, parent.width() - self.width() - 6))
            y = max(6, y - self.height() - 16)
            self.move(x, y)
        self.raise_()
        self.show()
        self.update()

    def paintEvent(self, event) -> None:
        tokens = theme()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)
        painter.setPen(QColor(tokens.border))
        painter.setBrush(QColor(tokens.elevated))
        painter.drawRoundedRect(rect, 6, 6)
        if self._compact:
            painter.setPen(QColor(tokens.text))
            font = painter.font()
            font.setPixelSize(12)
            font.setWeight(600)
            painter.setFont(font)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter,
                             _clock(self._time, force_hours=True))
            painter.end()
            return
        preview = QRectF(6, 6, self.width() - 12, self.height() - 62)
        if self._frame and not self._frame.isNull():
            painter.save()
            painter.setClipRect(preview)
            scaled = self._frame.scaled(int(preview.width()), int(preview.height()),
                                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                        Qt.TransformationMode.SmoothTransformation)
            painter.drawPixmap(int(preview.x()), int(preview.y()), scaled)
            painter.restore()
        else:
            paint_artwork(painter, preview, self._seed, rounded=4)
            painter.setPen(QColor(255, 255, 255, 190))
            font = painter.font()
            font.setPixelSize(10)
            font.setWeight(600)
            painter.setFont(font)
            painter.drawText(preview.adjusted(0, 0, -8, -8),
                             Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight,
                             "PREVIEW")
        painter.setPen(QColor(tokens.text))
        font = painter.font()
        font.setPixelSize(12)
        font.setWeight(600)
        painter.setFont(font)
        painter.drawText(QRectF(10, self.height() - 54, 100, 22),
                         Qt.AlignmentFlag.AlignVCenter, _clock(self._time))
        painter.setPen(QColor(tokens.accent))
        font.setPixelSize(11)
        font.setWeight(600)
        painter.setFont(font)
        chapter = self._chapter
        if chapter:
            painter.drawText(QRectF(10, self.height() - 32, self.width() - 20, 22),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                             chapter)
        # accent tick under the card
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(tokens.accent))
        painter.drawRoundedRect(QRectF(8, self.height() - 6, 32, 2), 1, 1)
        painter.end()


def _clock(seconds: float, force_hours: bool = False) -> str:
    seconds = max(0, int(seconds or 0))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h or force_hours else f"{m:02d}:{s:02d}"
