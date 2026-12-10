"""Collapsible studio card used by the Audio / Video / Playback tabs."""
from __future__ import annotations

from PyQt6.QtCore import QEasingCurve, QPropertyAnimation, Qt, pyqtSignal
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLayout, QPushButton,
                             QSizePolicy, QVBoxLayout, QWidget)

from ..theme import theme
from ..theme.icons import IconFactory


class AccordionCard(QFrame):
    toggled = pyqtSignal(bool)

    def __init__(self, title: str, subtitle: str = "", expanded: bool = True,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._expanded = expanded
        self._title = title
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.header = QPushButton()
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header.setCheckable(True)
        self.header.setChecked(expanded)
        self.header.setFixedHeight(42)
        self.header.setStyleSheet("text-align:left; border:none; border-radius:5px; padding:0 10px;")
        self.header.clicked.connect(self._toggle)
        layout.addWidget(self.header)
        self._header_layout = QHBoxLayout(self.header)
        self._header_layout.setContentsMargins(10, 0, 10, 0)
        self._header_layout.setSpacing(8)
        self._title_label = QLabel(title)
        self._title_label.setStyleSheet("font-weight:600; background:transparent;")
        self._subtitle_label = QLabel(subtitle)
        self._subtitle_label.setObjectName("Tiny")
        self._header_layout.addWidget(self._title_label)
        if subtitle:
            self._header_layout.addWidget(self._subtitle_label)
        self._header_layout.addStretch(1)
        self._chevron = QLabel()
        self._header_layout.addWidget(self._chevron)
        self.body = QWidget()
        self.body.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(12, 4, 12, 12)
        self.body_layout.setSpacing(8)
        self.body_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        layout.addWidget(self.body)
        self.body.setVisible(expanded)
        self.refresh()

    def add_widget(self, widget: QWidget) -> None:
        self.body_layout.addWidget(widget)

    def add_layout(self, layout) -> None:
        self.body_layout.addLayout(layout)

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = expanded
        self.header.setChecked(expanded)
        self.body.setVisible(expanded)
        self.body.updateGeometry()
        self.updateGeometry()
        self.refresh()
        self.toggled.emit(expanded)

    def _toggle(self) -> None:
        self.set_expanded(not self._expanded)

    def refresh(self) -> None:
        t = theme()
        color = t.accent if self._expanded else t.muted
        self._chevron.setPixmap(IconFactory.pixmap(
            "chevron_up" if self._expanded else "chevron_down", 14, color, t.accent))
        self._subtitle_label.setStyleSheet(f"color:{t.muted}; font-size:10px; background:transparent;")
