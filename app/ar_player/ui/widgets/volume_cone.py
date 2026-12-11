"""Tapered wedge volume meter with green-to-red gradient fill."""
from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

from ...i18n import translator

class VolumeCone(QWidget):
    volumeChanged = pyqtSignal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(82, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._value = 82
        self._dragging = False
        self._update_tooltip()

    def value(self) -> int:
        return self._value

    def setValue(self, value: int) -> None:
        clamped = max(0, min(200, int(value)))
        if clamped != self._value:
            self._value = clamped
            self._update_tooltip()
            self.update()

    def _value_at(self, x: float) -> int:
        left = 2.0
        right = max(left + 1.0, float(self.width()) - 2.0)
        ratio = max(0.0, min(1.0, (x - left) / (right - left)))
        return int(round(ratio * 100))

    def _apply_from_x(self, x: float) -> None:
        new_val = self._value_at(x)
        if new_val != self._value:
            self._value = new_val
            self._update_tooltip()
            self.update()
            self.volumeChanged.emit(self._value)

    def _update_tooltip(self) -> None:
        self.setToolTip(translator().t("Volume: {value}%", "Volume: {value}%").format(
            value=self._value))

    def retranslate(self) -> None:
        self._update_tooltip()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._apply_from_x(event.position().x())
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._dragging:
            self._apply_from_x(event.position().x())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._dragging:
            self._dragging = False
            self._apply_from_x(event.position().x())
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event) -> None:
        step = 5 if event.angleDelta().y() > 0 else -5
        new_val = max(0, min(100, self._value + step))
        if new_val != self._value:
            self._value = new_val
            self._update_tooltip()
            self.update()
            self.volumeChanged.emit(self._value)
        event.accept()

    def _wedge_path(self) -> QPainterPath:
        w = float(self.width())
        h = float(self.height())
        cy = h / 2.0
        x_l = 2.0
        x_r = w - 2.0
        h_l = 6.0
        h_r = 16.0
        r_l = h_l / 2.0
        r_r = 3.0

        path = QPainterPath()
        path.moveTo(x_l + r_l, cy - h_l / 2.0)
        path.lineTo(x_r - r_r, cy - h_r / 2.0)
        path.quadTo(x_r, cy - h_r / 2.0, x_r, cy - h_r / 2.0 + r_r)
        path.lineTo(x_r, cy + h_r / 2.0 - r_r)
        path.quadTo(x_r, cy + h_r / 2.0, x_r - r_r, cy + h_r / 2.0)
        path.lineTo(x_l + r_l, cy + h_l / 2.0)
        path.quadTo(x_l, cy + h_l / 2.0, x_l, cy)
        path.quadTo(x_l, cy - h_l / 2.0, x_l + r_l, cy - h_l / 2.0)
        path.closeSubpath()
        return path

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        path = self._wedge_path()
        x_l = 2.0
        x_r = float(self.width()) - 2.0
        h = float(self.height())

        # Dark unfilled track
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(17, 17, 17))
        painter.drawPath(path)

        # Gradient fill clipped to wedge
        fraction = max(0.0, min(1.0, self._value / 100.0))
        if fraction > 0.0:
            painter.save()
            painter.setClipPath(path)
            grad = QLinearGradient(x_l, 0.0, x_r, 0.0)
            grad.setColorAt(0.00, QColor("#82B81A"))
            grad.setColorAt(0.45, QColor("#8E8A16"))
            grad.setColorAt(0.78, QColor("#B85A16"))
            grad.setColorAt(1.00, QColor("#D9381E"))
            painter.setBrush(grad)
            painter.drawRect(QRectF(x_l, 0.0, (x_r - x_l) * fraction, h))
            painter.restore()

        # Crisp outline
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(0, 0, 0, 230), 1.2))
        painter.drawPath(path)
        painter.end()
