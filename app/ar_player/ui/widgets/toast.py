"""OSD toast: a compact dark card with key hint and action label."""
from __future__ import annotations

from PyQt6.QtCore import (QEasingCurve, QPropertyAnimation, QRectF, Qt, QTimer,
                          pyqtSignal)
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QGraphicsOpacityEffect, QWidget

from ..theme import theme


class Toast(QWidget):
    dismissed = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFixedHeight(38)
        self._key = ""
        self._text = ""
        self._opacity = QGraphicsOpacityEffect(self)
        self._opacity.setOpacity(1.0)
        self.setGraphicsEffect(self._opacity)
        self._anim = QPropertyAnimation(self._opacity, b"opacity", self)
        self._anim.setDuration(180)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.fade_out)
        self.hide()

    def show_message(self, text: str, key: str = "", duration: int = 2200) -> None:
        self._text = text
        self._key = key
        self.adjustSize()
        width = self.fontMetrics().horizontalAdvance(text) + (58 if key else 34)
        self.setFixedWidth(min(520, max(160, width)))
        parent = self.parentWidget()
        if parent:
            self.move((parent.width() - self.width()) // 2, parent.height() - 168)
        self.raise_()
        self.show()
        self._opacity.setOpacity(1.0)
        self._hide_timer.start(duration)
        self.update()

    def fade_out(self) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._opacity.opacity())
        self._anim.setEndValue(0.0)
        self._anim.setEasingCurve(QEasingCurve.Type.InCubic)
        try:
            self._anim.finished.disconnect(self._after)
        except TypeError:
            pass
        self._anim.finished.connect(self._after)
        self._anim.start()

    def _after(self) -> None:
        if self._opacity.opacity() <= 0.01:
            self.hide()
            self.dismissed.emit()

    def paintEvent(self, event) -> None:
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(QColor(t.border))
        p.setBrush(QColor(t.elevated))
        p.drawRoundedRect(rect, 6, 6)
        x = 12.0
        if self._key:
            from PyQt6.QtGui import QFont
            font = p.font()
            font.setPixelSize(11)
            font.setWeight(QFont.Weight.Bold)
            p.setFont(font)
            key_w = p.fontMetrics().horizontalAdvance(self._key) + 14
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t.accent_ghost))
            p.drawRoundedRect(QRectF(x, 9, key_w, 20), 3, 3)
            p.setPen(QColor(t.accent))
            p.drawText(QRectF(x, 9, key_w, 20), Qt.AlignmentFlag.AlignCenter, self._key)
            x += key_w + 9
        font = p.font()
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.Medium)
        p.setFont(font)
        p.setPen(QColor(t.text))
        p.drawText(QRectF(x, 0, self.width() - x - 12, self.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self._text)
        p.end()
