"""Floating 'Continue Watching' pill shown when a file resumes."""
from __future__ import annotations

from PyQt6.QtCore import QTimer, Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from ..theme.icons import IconFactory
from .common import clock


class ResumePill(QWidget):
    resume = pyqtSignal()
    dismissed = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ResumePill")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 8, 6)
        layout.setSpacing(10)
        self.label = QLabel("Continue watching")
        self.label.setObjectName("Title")
        layout.addWidget(self.label)
        self.resume_button = QPushButton("Resume")
        self.resume_button.setProperty("variant", "primary")
        self.resume_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.resume_button.clicked.connect(self._resume)
        layout.addWidget(self.resume_button)
        close = QPushButton()
        close.setProperty("variant", "ghost")
        close.setIcon(IconFactory.icon("close", 12, "#9A9A9A"))
        close.setFixedSize(24, 24)
        close.clicked.connect(self.dismiss)
        layout.addWidget(close)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.dismiss)
        self.hide()

    def offer(self, title: str, position: float, timeout_sec: int = 8) -> None:
        self.label.setText(f"Continue watching  ·  {title}  ·  {clock(position)}")
        self.adjustSize()
        self.show()
        self.raise_()
        self.timer.start(max(2, timeout_sec) * 1000)

    def _resume(self) -> None:
        self.timer.stop()
        self.hide()
        self.resume.emit()

    def dismiss(self) -> None:
        self.timer.stop()
        self.hide()
        self.dismissed.emit()
