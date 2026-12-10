"""Custom frameless title bar with menus, now-playing info and window tools."""
from __future__ import annotations

from PyQt6.QtCore import QPoint, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import (QHBoxLayout, QLabel, QPushButton, QSizePolicy,
                             QSlider, QWidget)

from ..theme import theme
from ..theme.icons import IconFactory, paint_emblem
from ..widgets.common import IconButton


class EmblemLabel(QWidget):
    def __init__(self, size: int = 26, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._size = size
        self.setFixedSize(size, size)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        from PyQt6.QtCore import QRectF
        paint_emblem(p, QRectF(0, 0, self._size, self._size))
        p.end()


class TopBar(QWidget):
    menuClicked = pyqtSignal()
    folderClicked = pyqtSignal()
    pinToggled = pyqtSignal(bool)
    opacityChanged = pyqtSignal(int)
    pipClicked = pyqtSignal()
    minimizeClicked = pyqtSignal()
    maximizeClicked = pyqtSignal()
    closeClicked = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TopBar")
        self.setFixedHeight(56)
        self._drag_origin: QPoint | None = None
        t = theme()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 8, 0)
        layout.setSpacing(8)

        self.emblem = EmblemLabel(26)
        layout.addWidget(self.emblem)
        wordmark = QLabel("AR Player")
        wordmark.setObjectName("Wordmark")
        layout.addWidget(wordmark)
        self.menu_button = IconButton("more", 18, "Player menu")
        self.menu_button.clicked.connect(self.menuClicked)
        layout.addWidget(self.menu_button)
        layout.addSpacing(10)

        self.title = QLabel("Nothing playing")
        self.title.setObjectName("Title")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.subtitle = QLabel("")
        self.subtitle.setObjectName("Meta")
        self.folder_pill = QPushButton("S01")
        self.folder_pill.setProperty("variant", "pill")
        self.folder_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.folder_pill.setToolTip("Open compact library drawer (F12)")
        self.folder_pill.clicked.connect(self.folderClicked)
        self.folder_pill.hide()
        center = QHBoxLayout()
        center.setSpacing(8)
        center.addStretch(1)
        center.addWidget(self.title)
        center.addWidget(self.subtitle)
        center.addWidget(self.folder_pill)
        center.addStretch(1)
        layout.addLayout(center, 1)

        self.pin = IconButton("pin", 16, "Always on top", checkable=True)
        self.pin.toggled.connect(self.pinToggled)
        layout.addWidget(self.pin)
        self.opacity = QSlider(Qt.Orientation.Horizontal)
        self.opacity.setRange(45, 100)
        self.opacity.setValue(100)
        self.opacity.setFixedWidth(68)
        self.opacity.setToolTip("Window opacity · 100%")
        self.opacity.valueChanged.connect(self._opacity_changed)
        layout.addWidget(self.opacity)
        self.pip = IconButton("pip", 16, "Picture in Picture")
        self.pip.clicked.connect(self.pipClicked)
        layout.addWidget(self.pip)
        self.separator = QWidget()
        self.separator.setFixedSize(1, 20)
        self.separator.setStyleSheet(f"background:{t.border};")
        layout.addWidget(self.separator)
        self.minimize = IconButton("minimize", 15, "Minimize")
        self.minimize.clicked.connect(self.minimizeClicked)
        layout.addWidget(self.minimize)
        self.maximize = IconButton("maximize", 14, "Maximize")
        self.maximize.clicked.connect(self.maximizeClicked)
        layout.addWidget(self.maximize)
        self.close = IconButton("close", 15, "Close")
        self.close.clicked.connect(self.closeClicked)
        layout.addWidget(self.close)

    def set_media(self, title: str, series: str = "", season: int | None = None,
                  episode: int | None = None) -> None:
        self.title.setText(title or "Nothing playing")
        pieces = []
        if series:
            pieces.append(series)
        if season is not None:
            pill = f"S{int(season):02d}" + (f"E{int(episode):02d}" if episode is not None else "")
            self.folder_pill.setText(pill)
            self.folder_pill.show()
        else:
            self.folder_pill.hide()
        self.subtitle.setText("  ·  ".join(pieces))

    def set_pin(self, value: bool) -> None:
        self.pin.blockSignals(True)
        self.pin.setChecked(value)
        self.pin.refresh(theme())
        self.pin.blockSignals(False)

    def set_wayland_limits(self, on_top_blocked: bool, opacity_blocked: bool) -> None:
        if on_top_blocked:
            self.pin.setEnabled(False)
            self.pin.setToolTip(
                "Always-on-top is controlled by your Wayland compositor and is unavailable here.")
        if opacity_blocked:
            self.opacity.setEnabled(False)
            self.opacity.setToolTip(
                "Window opacity is not provided by this Wayland compositor; "
                "the video remains fully opaque.")

    def _opacity_changed(self, value: int) -> None:
        self.opacity.setToolTip(f"Window opacity · {value}%")
        self.opacityChanged.emit(value)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            window = self.window()
            handle = window.windowHandle()
            if handle is not None and handle.startSystemMove():
                return
            self._drag_origin = event.globalPosition().toPoint() - window.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_origin is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.window().move(event.globalPosition().toPoint() - self._drag_origin)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_origin = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        self.maximizeClicked.emit()
        super().mouseDoubleClickEvent(event)
