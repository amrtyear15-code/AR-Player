"""Custom frameless title bar with menus, now-playing info and window tools."""
from __future__ import annotations

from PyQt6.QtCore import QPoint, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import (QHBoxLayout, QLabel, QPushButton, QSizePolicy,
                             QSlider, QWidget)

from ...i18n import translate_widget_tree, translator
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
    backClicked = pyqtSignal()
    menuClicked = pyqtSignal()
    folderClicked = pyqtSignal()
    sidebarClicked = pyqtSignal()
    pinToggled = pyqtSignal(bool)
    opacityChanged = pyqtSignal(int)
    pipClicked = pyqtSignal()
    minimizeClicked = pyqtSignal()
    maximizeClicked = pyqtSignal()
    closeClicked = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TopBar")
        self.setFixedHeight(52)
        self._drag_origin: QPoint | None = None
        t = theme()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 8, 0)
        layout.setSpacing(8)

        self.back_button = IconButton("back", 16, "Back to Library")
        self.back_button.clicked.connect(self.backClicked)
        self.back_button.hide()
        layout.addWidget(self.back_button)

        self.emblem = EmblemLabel(24)
        layout.addWidget(self.emblem)
        wordmark = QLabel("AR Player")
        wordmark.setObjectName("Wordmark")
        layout.addWidget(wordmark)
        self.crumb_sep = QLabel("/")
        self.crumb_sep.setObjectName("Muted")
        self.crumb_sep.hide()
        layout.addWidget(self.crumb_sep)
        self.crumb_media = QLabel("")
        self.crumb_media.setObjectName("Meta")
        self.crumb_media.setMaximumWidth(200)
        self.crumb_media.hide()
        layout.addWidget(self.crumb_media)
        self.menu_button = IconButton("more", 18, "Player menu")
        self.menu_button.clicked.connect(self.menuClicked)
        layout.addWidget(self.menu_button)
        layout.addSpacing(8)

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
        center.addWidget(self.folder_pill)
        center.addWidget(self.title)
        center.addWidget(self.subtitle)
        center.addStretch(1)
        layout.addLayout(center, 1)

        self.sidebar_button = IconButton("sidebar_right", 16, "Right Studio Sidebar (F6)", checkable=True)
        self.sidebar_button.clicked.connect(self.sidebarClicked)
        layout.addWidget(self.sidebar_button)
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
        translate_widget_tree(self)

    def set_theater_mode(self, theater: bool) -> None:
        self.back_button.setVisible(bool(theater))
        self.back_button.set_icon_name("forward" if translator().is_rtl else "back")

    def set_sidebar_active(self, active: bool) -> None:
        self.sidebar_button.setActive(bool(active))

    def set_maximized(self, maximized: bool) -> None:
        self.maximize.set_icon_name("restore" if maximized else "maximize")
        label = "Restore" if maximized else "Maximize"
        self.maximize.setToolTip(translator().t(label, label))

    def set_media(self, title: str, series: str = "", season: int | None = None,
                  episode: int | None = None) -> None:
        text = title or translator().t("Nothing playing", "Nothing playing")
        self.title.setText(text)
        has_media = bool(title and title != "Nothing playing")
        self.crumb_sep.setVisible(has_media)
        self.crumb_media.setVisible(has_media)
        if has_media:
            fm = self.crumb_media.fontMetrics()
            self.crumb_media.setText(fm.elidedText(text, Qt.TextElideMode.ElideRight, 190))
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

    def retranslate(self) -> None:
        translate_widget_tree(self)
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if translator().is_rtl
            else Qt.LayoutDirection.LeftToRight)
        if self.opacity.isEnabled():
            self.opacity.setToolTip(
                translator().t("Window opacity · {value}%",
                               "Window opacity · {value}%").format(
                                   value=self.opacity.value()))

    def set_pin(self, value: bool) -> None:
        self.pin.blockSignals(True)
        self.pin.setChecked(value)
        self.pin.refresh(theme())
        self.pin.blockSignals(False)

    def set_wayland_limits(self, on_top_blocked: bool, opacity_blocked: bool) -> None:
        if on_top_blocked:
            self.pin.setEnabled(False)
            message = ("Always-on-top is controlled by your Wayland compositor and is unavailable here.")
            self.pin.setToolTip(translator().t(message, message))
        if opacity_blocked:
            self.opacity.setEnabled(False)
            message = ("Window opacity is not provided by this Wayland compositor; "
                       "the video remains fully opaque.")
            self.opacity.setToolTip(translator().t(message, message))

    def _opacity_changed(self, value: int) -> None:
        tooltip = translator().t("Window opacity · {value}%",
                                 "Window opacity · {value}%").format(value=value)
        self.opacity.setToolTip(tooltip)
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
