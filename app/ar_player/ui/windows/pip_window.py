"""Frameless, live-rendered picture-in-picture window."""
from __future__ import annotations

from PyQt6.QtCore import QEvent, QPoint, QSize, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ...i18n import translate_widget_tree, translator
from ..theme import theme
from ..widgets.common import IconButton


class _ResizeGrip(QWidget):
    resizeStarted = pyqtSignal()
    resized = pyqtSignal(QPoint)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._origin: QPoint | None = None
        self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        self.setToolTip("Resize Picture in Picture")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        translate_widget_tree(self)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor(230, 230, 230, 180))
        painter.drawLine(7, 18, 18, 7)
        painter.drawLine(13, 18, 18, 13)
        painter.end()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._origin = event.globalPosition().toPoint()
            self.resizeStarted.emit()

    def mouseMoveEvent(self, event) -> None:
        if self._origin is not None and event.buttons() & Qt.MouseButton.LeftButton:
            current = event.globalPosition().toPoint()
            self.resized.emit(current - self._origin)

    def mouseReleaseEvent(self, event) -> None:
        self._origin = None


class PipWindow(QWidget):
    restoreRequested = pyqtSignal()
    fullscreenRequested = pyqtSignal()
    muteRequested = pyqtSignal()
    closed = pyqtSignal()

    def __init__(self, controller) -> None:
        super().__init__(None)
        self.controller = controller
        self._renderer: QWidget | None = None
        self._drag_offset: QPoint | None = None
        self._resize_start_size = QSize(448, 252)
        self._positioned = False
        self._hud_hide_timer = QTimer(self)
        self._hud_hide_timer.setSingleShot(True)
        self._hud_hide_timer.setInterval(1500)
        self._hud_hide_timer.timeout.connect(self._hide_hud_if_outside)

        self.setWindowTitle("AR Player — Picture in Picture")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumSize(288, 162)
        self.setMaximumSize(768, 432)
        self.resize(448, 252)
        self.setMouseTracking(True)

        self.video_holder = QWidget(self)
        self.video_holder.setObjectName("PipVideoHolder")
        self.video_holder.setStyleSheet("background:#080808;")
        self.video_holder.installEventFilter(self)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self.video_holder)

        self.hud = QWidget(self.video_holder)
        self.hud.setObjectName("PipHud")
        self.hud.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.hud.installEventFilter(self)
        layout = QVBoxLayout(self.hud)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(0)

        header = QHBoxLayout()
        header.setSpacing(4)
        self.title = QLabel("Picture in Picture")
        self.title.setStyleSheet("color:#F2F2F2;font-size:11px;font-weight:600;")
        header.addWidget(self.title)
        header.addStretch(1)
        self.fullscreen_button = IconButton("fullscreen", 15, "Fullscreen")
        self.fullscreen_button.clicked.connect(self.fullscreenRequested)
        self.return_button = IconButton("theater", 15, "Return video here")
        self.return_button.clicked.connect(self.restoreRequested)
        self.close_button = IconButton("close", 15, "Close")
        self.close_button.clicked.connect(self.close)
        for button in (self.fullscreen_button, self.return_button, self.close_button):
            header.addWidget(button)
        layout.addLayout(header)
        layout.addStretch(1)

        control_bar = QWidget(self.hud)
        control_bar.setObjectName("PipControlBar")
        control_layout = QHBoxLayout(control_bar)
        control_layout.setContentsMargins(5, 2, 5, 2)
        control_layout.setSpacing(8)
        self.play_pause = IconButton("pause", 19, "Play/Pause")
        self.play_pause.clicked.connect(self.controller.toggle_pause)
        self.mute = IconButton("volume", 16, "Mute")
        self.mute.clicked.connect(self.muteRequested)
        control_layout.addWidget(self.play_pause)
        control_layout.addWidget(self.mute)
        control_layout.addStretch(1)
        self.status = QLabel("Playing")
        self.status.setStyleSheet("color:#DDDDDD;font-size:10px;")
        control_layout.addWidget(self.status)
        layout.addWidget(control_bar, 0, Qt.AlignmentFlag.AlignLeft)

        self.resize_grip = _ResizeGrip(self.video_holder)
        self.resize_grip.resizeStarted.connect(self._begin_resize)
        self.resize_grip.resized.connect(self._resize_from_grip)
        self.resize_grip.raise_()
        self.hud.hide()
        for child in self.hud.findChildren(QWidget):
            child.setMouseTracking(True)
            child.installEventFilter(self)
        self.hud.setMouseTracking(True)
        self.video_holder.setMouseTracking(True)
        self._restyle()
        translate_widget_tree(self)

    def attach_renderer(self, renderer: QWidget | None) -> None:
        if renderer is None:
            self._renderer = None
            return
        self._renderer = renderer
        renderer.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        renderer.setParent(self.video_holder)
        renderer.setGeometry(self.video_holder.rect())
        renderer.show()
        renderer.raise_()
        renderer.update()
        self.hud.raise_()
        self.resize_grip.raise_()
        renderer.update()

    def set_media(self, media: dict) -> None:
        self.title.setText(str(media.get("title") or
                               translator().t("Picture in Picture", "Picture in Picture")))

    def set_playing(self, paused: bool) -> None:
        self.play_pause.set_icon_name("play" if paused else "pause")
        status = "Paused" if paused else "Playing"
        self.status.setText(translator().t(status, status))

    def set_muted(self, muted: bool) -> None:
        self.mute.set_icon_name("volume_mute" if muted else "volume")

    def retranslate(self) -> None:
        translate_widget_tree(self)
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if translator().is_rtl
            else Qt.LayoutDirection.LeftToRight)

    def _restyle(self) -> None:
        t = theme()
        self.setStyleSheet("QWidget#PipVideoHolder{background:#080808;}")
        self.hud.setStyleSheet(
            "QWidget#PipHud{background:transparent;}"
            "QWidget#PipControlBar{background:rgba(0,0,0,160);border-radius:7px;}")
        for button in (self.fullscreen_button, self.return_button, self.close_button,
                       self.play_pause, self.mute):
            button.refresh(t)

    def _set_hud_visible(self, visible: bool) -> None:
        if visible:
            self._hud_hide_timer.stop()
        self.hud.setGeometry(self.video_holder.rect())
        self.hud.setVisible(visible)
        if visible:
            self.hud.raise_()
            self.resize_grip.raise_()

    def _hide_hud_if_outside(self) -> None:
        if not self.underMouse() and self._drag_offset is None:
            self._set_hud_visible(False)

    def _begin_drag(self, event) -> None:
        self._drag_offset = (
            event.globalPosition().toPoint() - self.frameGeometry().topLeft())
        self.grabMouse()

    def _move_drag(self, event) -> bool:
        if (self._drag_offset is not None
                and event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            return True
        return False

    def _end_drag(self) -> None:
        self._drag_offset = None
        if QWidget.mouseGrabber() is self:
            self.releaseMouse()

    def enterEvent(self, event) -> None:
        self._set_hud_visible(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hud_hide_timer.start()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._begin_drag(event)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        self._set_hud_visible(True)
        if self._move_drag(event):
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._end_drag()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._positioned:
            screen = self.screen()
            if screen is not None:
                available = screen.availableGeometry()
                self.move(available.right() - self.width() - 24,
                          available.bottom() - self.height() - 24)
            self._positioned = True
        self.video_holder.show()
        self._set_hud_visible(self.underMouse())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.video_holder.setGeometry(0, 0, self.width(), self.height())
        if self._renderer is not None:
            self._renderer.setGeometry(0, 0, self.width(), self.height())
            self._renderer.raise_()
            self._renderer.update()
        self.hud.setGeometry(0, 0, self.width(), self.height())
        self.resize_grip.setGeometry(self.width() - 20, self.height() - 20, 20, 20)
        if self.hud.isVisible():
            self.hud.raise_()
        self.resize_grip.raise_()

    def closeEvent(self, event) -> None:
        self._hud_hide_timer.stop()
        self.closed.emit()
        super().closeEvent(event)

    def eventFilter(self, watched, event) -> bool:
        event_type = event.type()
        hud = getattr(self, "hud", None)
        if hud is None:
            return super().eventFilter(watched, event)
        in_hud = watched is hud or hud.isAncestorOf(watched)
        if watched is self.video_holder or in_hud:
            if event_type in (QEvent.Type.Enter, QEvent.Type.MouseMove):
                self._set_hud_visible(True)
            elif event_type == QEvent.Type.Leave and not self.underMouse():
                self._hud_hide_timer.start()
            resize_grip = getattr(self, "resize_grip", None)
            if watched is not resize_grip and not isinstance(watched, QPushButton):
                if (event_type == QEvent.Type.MouseButtonPress
                        and event.button() == Qt.MouseButton.LeftButton):
                    self._begin_drag(event)
                    return True
                if event_type == QEvent.Type.MouseMove and self._move_drag(event):
                    return True
                if event_type == QEvent.Type.MouseButtonRelease:
                    self._end_drag()
        return super().eventFilter(watched, event)

    def _begin_resize(self) -> None:
        self._resize_start_size = self.size()

    def _resize_from_grip(self, delta: QPoint) -> None:
        width_delta = delta.x()
        height_as_width = delta.y() * 16 / 9
        target_width = (self._resize_start_size.width() + width_delta
                        if abs(width_delta) >= abs(height_as_width)
                        else self._resize_start_size.width() + height_as_width)
        width = round(target_width / 16) * 16
        width = max(288, min(768, width))
        self.resize(width, width * 9 // 16)


__all__ = ["PipWindow"]
