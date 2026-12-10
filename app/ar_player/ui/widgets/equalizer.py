"""Ten-band vertical equalizer with preset dropdown, painted to the theme."""
from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ...constants import EQ_FREQUENCIES, EQ_PRESETS
from ..theme import theme


class EQBand(QWidget):
    changed = pyqtSignal()

    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = label
        self.value = 0.0
        self.setFixedSize(26, 132)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(f"{label} Hz")

    def set_value(self, value: float) -> None:
        self.value = max(-12.0, min(12.0, value))
        self.update()

    def paintEvent(self, event) -> None:
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(9, 8, 4, self.height() - 38)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.track))
        p.drawRoundedRect(track, 2, 2)
        # zero mark
        zero_y = 8 + track.height() * (12 / 24)
        p.setPen(QPen(QColor(t.border), 1))
        p.drawLine(int(track.left()) - 4, int(zero_y), int(track.right()) + 4, int(zero_y))
        # fill from zero to value
        value_y = 8 + track.height() * ((12 - self.value) / 24)
        fill = QRectF(track.left(), min(zero_y, value_y), track.width(), abs(zero_y - value_y))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.accent))
        p.drawRoundedRect(fill, 2, 2)
        p.setBrush(QColor(t.text))
        p.drawRoundedRect(QRectF(track.center().x() - 5, value_y - 3, 10, 6), 2, 2)
        p.setPen(QColor(t.muted))
        font = p.font()
        font.setPixelSize(9)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        p.drawText(QRectF(0, self.height() - 27, self.width(), 12),
                   Qt.AlignmentFlag.AlignCenter, self.label)
        p.setPen(QColor(t.text if abs(self.value) > 0.05 else t.muted))
        font.setPixelSize(10)
        p.setFont(font)
        p.drawText(QRectF(0, self.height() - 15, self.width(), 14),
                   Qt.AlignmentFlag.AlignCenter, f"{self.value:+.0f}" if abs(self.value) > 0.05 else "0")
        p.end()

    def _apply(self, y: float) -> None:
        track_height = self.height() - 38
        fraction = 1.0 - max(0.0, min(1.0, (y - 8) / track_height))
        self.value = round((fraction * 24 - 12) * 2) / 2
        self.update()
        self.changed.emit()

    def mousePressEvent(self, event) -> None:
        self._apply(event.position().y())

    def mouseMoveEvent(self, event) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._apply(event.position().y())

    def wheelEvent(self, event) -> None:
        step = 0.5 if event.angleDelta().y() > 0 else -0.5
        self.value = max(-12.0, min(12.0, self.value + step))
        self.update()
        self.changed.emit()


class EqualizerWidget(QWidget):
    bandsChanged = pyqtSignal(list)
    presetChanged = pyqtSignal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        top = QHBoxLayout()
        label = QLabel("GRAPHIC EQUALIZER")
        label.setObjectName("SectionHeader")
        top.addWidget(label)
        top.addStretch(1)
        self.preset = QComboBox()
        self.preset.addItems(list(EQ_PRESETS))
        self.preset.setFixedWidth(154)
        top.addWidget(self.preset)
        layout.addLayout(top)
        self.preamp = EQBand("PRE")
        self.preamp.setFixedSize(28, 148)
        self.preamp.setToolTip("Preamp")
        band_row = QHBoxLayout()
        band_row.setSpacing(3)
        band_row.setContentsMargins(0, 0, 0, 0)
        band_row.addWidget(self._vertical(self.preamp, "Preamp"))
        band_row.addSpacing(8)
        self.bands: list[EQBand] = []
        for freq in EQ_FREQUENCIES:
            band = EQBand(freq)
            band.changed.connect(self._emit)
            self.bands.append(band)
            band_row.addWidget(band)
        band_row.addStretch(1)
        layout.addLayout(band_row)
        self.preamp.changed.connect(self._emit)
        self.preset.currentTextChanged.connect(self._apply_preset)

    def _vertical(self, widget: QWidget, label: str) -> QWidget:
        holder = QWidget()
        box = QVBoxLayout(holder)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(2)
        box.addWidget(widget, alignment=Qt.AlignmentFlag.AlignHCenter)
        return holder

    def _emit(self) -> None:
        self.bandsChanged.emit(self.values())

    def values(self) -> list[float]:
        return [b.value for b in self.bands]

    def preamp_value(self) -> float:
        return self.preamp.value

    def set_values(self, values: list[float]) -> None:
        for band, value in zip(self.bands, values):
            band.set_value(value)

    def _apply_preset(self, name: str) -> None:
        values = EQ_PRESETS.get(name)
        if values:
            self.set_values(list(values))
            self._emit()
        self.presetChanged.emit(name)

    def refresh(self) -> None:
        for widget in self.findChildren(EQBand):
            widget.update()
