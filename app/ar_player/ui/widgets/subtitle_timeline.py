"""Interactive visual subtitle timeline with draggable cue blocks."""
from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from ...services.subtitles import Cue
from ..theme import theme


class SubtitleTimeline(QWidget):
    offsetChanged = pyqtSignal(int)
    seekRequested = pyqtSignal(float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(92)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cues: list[Cue] = []
        self.duration_ms = 60_000
        self.position_ms = 0
        self.offset_ms = 0
        self._dragging = False
        self._drag_x = 0

    def set_cues(self, cues: list[Cue], duration_ms: int | None = None) -> None:
        self.cues = cues
        if duration_ms:
            self.duration_ms = max(1000, duration_ms)
        elif cues:
            self.duration_ms = max(1000, max(c.end_ms for c in cues) + 1000)
        self.update()

    def set_position(self, ms: int) -> None:
        self.position_ms = max(0, int(ms))
        self.update()

    def set_offset(self, ms: int) -> None:
        self.offset_ms = int(ms)
        self.update()

    def paintEvent(self, event) -> None:
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0, 0, self.width(), self.height())
        p.setPen(QColor(t.border))
        p.setBrush(QColor(t.card))
        p.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 5, 5)
        strip = QRectF(10, 26, self.width() - 20, 38)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.track))
        p.drawRoundedRect(strip, 3, 3)
        # cue blocks
        for cue in self.cues:
            left = strip.left() + strip.width() * min(1.0, max(0.0, (cue.start_ms + self.offset_ms) / self.duration_ms))
            right = strip.left() + strip.width() * min(1.0, max(0.0, (cue.end_ms + self.offset_ms) / self.duration_ms))
            w = max(3.0, right - left)
            p.setBrush(QColor(t.accent))
            p.setOpacity(0.82)
            p.drawRoundedRect(QRectF(left, strip.top() + 4, w, strip.height() - 8), 2, 2)
            p.setOpacity(1.0)
        # playhead
        if self.duration_ms:
            x = strip.left() + strip.width() * min(1.0, self.position_ms / self.duration_ms)
            p.setPen(QPen(QColor(t.text), 1.5))
            p.drawLine(int(x), int(strip.top()) - 5, int(x), int(strip.bottom()) + 5)
            p.setBrush(QColor(t.text))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(x - 2, strip.top() - 8, 4, 8), 1, 1)
        p.setPen(QColor(t.muted))
        font = p.font()
        font.setPixelSize(10)
        font.setWeight(QFont.Weight.Medium)
        p.setFont(font)
        p.drawText(QRectF(12, 6, 300, 16), Qt.AlignmentFlag.AlignVCenter,
                   "DRAG CUES TO SHIFT TIMING")
        p.setPen(QColor(t.accent if self.offset_ms else t.muted))
        p.drawText(QRectF(self.width() - 170, 6, 158, 16),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   f"{self.offset_ms:+d} ms  ·  {len(self.cues)} cues")
        p.setPen(QColor(t.muted))
        p.setFont(font)
        p.drawText(QRectF(12, self.height() - 20, self.width() - 24, 14),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   _clk(self.position_ms) + " / " + _clk(self.duration_ms))
        p.end()

    def mousePressEvent(self, event) -> None:
        x = event.position().x()
        if x < self.width() * 0.1 or x > self.width() * 0.9:
            self._dragging = False
        else:
            self._dragging = True
            self._drag_x = int(x)
        self.mouseMoveEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._dragging:
            delta_x = event.position().x() - self._drag_x
            self._drag_x = int(event.position().x())
            step_ms = delta_x / max(1.0, self.width() - 20) * self.duration_ms
            self.offset_ms += int(round(step_ms / 10) * 10)
            self.update()
            self.offsetChanged.emit(self.offset_ms)
        else:
            fraction = max(0.0, min(1.0, (event.position().x() - 10) / max(1, self.width() - 20)))
            self.seekRequested.emit(fraction * self.duration_ms / 1000.0)

    def mouseReleaseEvent(self, event) -> None:
        self._dragging = False

    def wheelEvent(self, event) -> None:
        step = 50 if event.angleDelta().y() > 0 else -50
        self.offset_ms += step
        self.update()
        self.offsetChanged.emit(self.offset_ms)


def _clk(ms: int) -> str:
    ms = max(0, int(ms))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, _ = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
