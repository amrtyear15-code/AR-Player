"""On-screen display overlays: key feedback and the detailed performance OSD."""
from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from ..ui.theme import theme


class OsdOverlay(QWidget):
    """Centre-top key feedback card ("[C] Speed: 1.2x")."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self._key = ""
        self._text = ""
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def show_message(self, text: str, key: str = "", duration: int = 1700) -> None:
        self._key = key
        self._text = text
        self._resize_to_text()
        parent = self.parentWidget()
        if parent:
            self.move((parent.width() - self.width()) // 2, 64)
        self.raise_()
        self.show()
        self._timer.start(duration)
        self.update()

    def _resize_to_text(self) -> None:
        metrics = self.fontMetrics()
        width = metrics.horizontalAdvance(self._text) + 40
        if self._key:
            width += metrics.horizontalAdvance(self._key) + 25
        self.setFixedSize(min(560, max(160, width)), 42)

    def paintEvent(self, event) -> None:
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(QPen(QColor(t.border), 1))
        p.setBrush(QColor(18, 18, 18, 238) if t.is_dark else QColor(t.elevated))
        p.drawRoundedRect(rect, 6, 6)
        x = 12.0
        font = p.font()
        if self._key:
            font.setPixelSize(11)
            font.setWeight(QFont.Weight.Bold)
            p.setFont(font)
            key_w = p.fontMetrics().horizontalAdvance(self._key) + 16
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t.accent_ghost))
            p.drawRoundedRect(QRectF(x, 11, key_w, 20), 3, 3)
            p.setPen(QColor(t.accent))
            p.drawText(QRectF(x, 11, key_w, 20), Qt.AlignmentFlag.AlignCenter, self._key)
            x += key_w + 10
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.Medium)
        p.setFont(font)
        p.setPen(QColor(t.text))
        p.drawText(QRectF(x, 0, self.width() - x - 12, self.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self._text)
        p.end()


class PerformanceOverlay(QWidget):
    """Tab OSD with the live decoder statistics from the active backend."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self._state: dict = {}
        self.setFixedSize(316, 248)
        self.hide()

    def toggle(self, state: dict) -> None:
        if self.isVisible():
            self.hide()
            return
        self._state = dict(state or {})
        self.update()
        parent = self.parentWidget()
        if parent:
            self.move(parent.width() - self.width() - 28, 82)
        self.raise_()
        self.show()

    def paintEvent(self, event) -> None:
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(QColor(t.border))
        p.setBrush(QColor(14, 14, 14, 238) if t.is_dark else QColor(t.elevated))
        p.drawRoundedRect(rect, 6, 6)
        p.setPen(QColor(t.accent))
        font = p.font()
        font.setPixelSize(11)
        font.setWeight(QFont.Weight.Bold)
        p.setFont(font)
        p.drawText(QRectF(14, 10, self.width() - 28, 18), Qt.AlignmentFlag.AlignVCenter,
                   "PERFORMANCE")
        p.setPen(QColor(t.border))
        p.drawLine(14, 32, self.width() - 14, 32)
        rows = [
            ("Container", self._state.get("container", "—")),
            ("Video codec", self._state.get("video_codec", "—")),
            ("Audio codec", self._state.get("audio_codec", "—")),
            ("Resolution", self._state.get("resolution", "—")),
            ("Frame rate", f"{float(self._state.get('fps') or 0):.3f} fps"),
            ("Bitrate", f"{int(self._state.get('bitrate') or 0) / 1_000_000:.1f} Mb/s"),
            ("Dropped frames", self._state.get("dropped", 0)),
            ("HW decode", self._state.get("hwdec", "—")),
            ("Cache", self._state.get("cache", "—")),
            ("Backend", self._state.get("backend", "—")),
        ]
        y = 40.0
        label_font = p.font()
        label_font.setPixelSize(10)
        label_font.setWeight(QFont.Weight.Normal)
        for name, value in rows:
            p.setFont(label_font)
            p.setPen(QColor(t.muted))
            p.drawText(QRectF(14, y, 122, 17), Qt.AlignmentFlag.AlignVCenter, name)
            p.setPen(QColor(t.text))
            p.drawText(QRectF(138, y, self.width() - 154, 17),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, str(value))
            y += 19.0
        p.end()
