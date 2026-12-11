"""Frameless, live-rendered picture-in-picture window."""
from __future__ import annotations

from PyQt6.QtCore import QEvent, QPoint, QRect, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ...i18n import translate_widget_tree, translator
from ..theme import theme
from ..widgets.common import IconButton


class PipWindow(QWidget):
    restoreRequested = pyqtSignal()
    previousRequested = pyqtSignal()
    nextRequested = pyqtSignal()
    muteRequested = pyqtSignal()
    closed = pyqtSignal()

    def __init__(self, controller, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._positioned = False
        self._drag_origin: QPoint | None = None
        self._resize_origin: QPoint | None = None
        self._resize_geometry: QRect | None = None
        self._renderer: QWidget | None = None
        self._media: dict = {}
        self._muted = False
        self.setWindowTitle("AR Player — Picture in Picture")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumSize(300, 210)
        self.resize(360, 248)
        self.setMouseTracking(True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1, 1)
        outer.setSpacing(0)
        self.frame = QWidget(self)
        self.frame.setObjectName("PipFrame")
        frame_layout = QVBoxLayout(self.frame)
        frame_layout.setContentsMargins(0, 0, 0, 0)
        frame_layout.setSpacing(0)

        self.video_host = QWidget(self.frame)
        self.video_host.setObjectName("PipVideoHost")
        self.video_host.setMouseTracking(True)
        self.video_host.installEventFilter(self)
        self.video_host.setMinimumHeight(140)
        frame_layout.addWidget(self.video_host, 1)

        self.overlay = QWidget(self.video_host)
        self.overlay.setObjectName("PipControls")
        self.overlay.installEventFilter(self)
        controls = QVBoxLayout(self.overlay)
        controls.setContentsMargins(10, 8, 10, 8)
        header = QHBoxLayout()
        self.title = QLabel("Picture in Picture")
        self.title.setStyleSheet("color:#F2F2F2;font-size:11px;font-weight:600;")
        self.return_button = IconButton("expand", 15, "Return video here")
        self.return_button.clicked.connect(self.restoreRequested)
        header.addWidget(self.title)
        header.addStretch(1)
        header.addWidget(self.return_button)
        controls.addLayout(header)
        controls.addStretch(1)
        transport = QHBoxLayout()
        transport.setSpacing(16)
        self.previous = IconButton("prev", 17, "Previous")
        self.play_pause = IconButton("pause", 23, "Play/Pause")
        self.next = IconButton("next", 17, "Next")
        self.mute = IconButton("volume", 16, "Mute")
        self.previous.clicked.connect(self.previousRequested)
        self.play_pause.clicked.connect(self.controller.toggle_pause)
        self.next.clicked.connect(self.nextRequested)
        self.mute.clicked.connect(self.muteRequested)
        transport.addStretch(1)
        for button in (self.previous, self.play_pause, self.next, self.mute):
            transport.addWidget(button)
        transport.addStretch(1)
        controls.addLayout(transport)
        self.overlay.hide()

        self.strip = QWidget(self.frame)
        self.strip.installEventFilter(self)
        strip_layout = QHBoxLayout(self.strip)
        strip_layout.setContentsMargins(10, 4, 10, 4)
        self.status = QLabel("Playing")
        self.status.setStyleSheet("color:#AAAAAA;font-size:10px;")
        strip_layout.addWidget(self.status)
        strip_layout.addStretch(1)
        self.return_label = QLabel("Return video here")
        self.return_label.setStyleSheet("color:#AAAAAA;font-size:10px;")
        strip_layout.addWidget(self.return_label)
        frame_layout.addWidget(self.strip)
        outer.addWidget(self.frame)

        self._overlay_timer = QTimer(self)
        self._overlay_timer.setSingleShot(True)
        self._overlay_timer.setInterval(650)
        self._overlay_timer.timeout.connect(self._hide_overlay_if_outside)
        self._restyle()
        translate_widget_tree(self)

    def attach_renderer(self, renderer: QWidget | None) -> None:
        if renderer is None:
            return
        self._renderer = renderer
        renderer.setParent(self.video_host)
        renderer.setGeometry(self.video_host.rect())
        renderer.show()
        renderer.raise_()
        self.overlay.raise_()

    def set_media(self, media: dict) -> None:
        self._media = dict(media or {})
        self.title.setText(str(media.get("title") or
                               translator().t("Picture in Picture", "Picture in Picture")))

    def set_playing(self, paused: bool) -> None:
        self.play_pause.set_icon_name("play" if paused else "pause")
        status = "Paused" if paused else "Playing"
        self.status.setText(translator().t(status, status))

    def set_muted(self, muted: bool) -> None:
        self._muted = muted
        self.mute.set_icon_name("volume_mute" if muted else "volume")

    def _restyle(self) -> None:
        t = theme()
        self.frame.setStyleSheet(
            f"QWidget#PipFrame{{background:#161616;border:1px solid {t.border};"
            "border-radius:8px;}")
        self.video_host.setStyleSheet("background:#080808;")
        self.overlay.setStyleSheet(
            "QWidget#PipControls{background:rgba(0,0,0,150);border-radius:6px;}")
        for button in (self.previous, self.play_pause, self.next, self.mute,
                       self.return_button):
            button.refresh(t)

    def _set_overlay_visible(self, visible: bool) -> None:
        self.overlay.setGeometry(self.video_host.rect())
        self.overlay.setVisible(visible)
        if visible:
            self.overlay.raise_()

    def _hide_overlay_if_outside(self) -> None:
        if not self.underMouse():
            self._set_overlay_visible(False)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._positioned and QGuiApplication.primaryScreen():
            available = QGuiApplication.primaryScreen().availableGeometry()
            self.move(available.right() - self.width() - 24,
                      available.bottom() - self.height() - 24)
            self._positioned = True
        self._set_overlay_visible(self.underMouse())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.overlay.setGeometry(self.video_host.rect())
        if self._renderer is not None:
            self._renderer.setGeometry(self.video_host.rect())
            self._renderer.raise_()
        if self.overlay.isVisible():
            self.overlay.raise_()

    def closeEvent(self, event) -> None:
        self.closed.emit()
        super().closeEvent(event)

    def eventFilter(self, watched, event) -> bool:
        event_type = event.type()
        if watched in (self.video_host, self.overlay):
            if event_type in (QEvent.Type.Enter, QEvent.Type.MouseMove):
                self._overlay_timer.stop()
                self._set_overlay_visible(True)
            elif event_type == QEvent.Type.Leave:
                self._overlay_timer.start()

        if watched in (self.video_host, self.strip):
            if event_type == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                local = watched.mapTo(self, event.position().toPoint())
                if local.x() >= self.width() - 20 and local.y() >= self.height() - 20:
                    self._resize_origin = event.globalPosition().toPoint()
                    self._resize_geometry = self.geometry()
                    return True
                self._drag_origin = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                return True
            if event_type == QEvent.Type.MouseMove:
                local = watched.mapTo(self, event.position().toPoint())
                if local.x() >= self.width() - 20 and local.y() >= self.height() - 20:
                    self.setCursor(Qt.CursorShape.SizeFDiagCursor)
                else:
                    self.unsetCursor()
                if self._resize_origin is not None and self._resize_geometry is not None:
                    delta = event.globalPosition().toPoint() - self._resize_origin
                    self.resize(max(self.minimumWidth(), self._resize_geometry.width() + delta.x()),
                                max(self.minimumHeight(), self._resize_geometry.height() + delta.y()))
                    return True
                if self._drag_origin is not None and event.buttons() & Qt.MouseButton.LeftButton:
                    self.move(event.globalPosition().toPoint() - self._drag_origin)
                    return True
            if event_type == QEvent.Type.MouseButtonRelease:
                self._drag_origin = None
                self._resize_origin = None
                self._resize_geometry = None
        return super().eventFilter(watched, event)
