"""Modern Miniplayer / Picture-in-Picture window with hover overlay controls and collapsible Queue."""
from __future__ import annotations

from PyQt6.QtCore import QEvent, QPoint, QRect, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QImage, QPainter
from PyQt6.QtOpenGLWidgets import QOpenGLWidget
from PyQt6.QtWidgets import (QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                             QPushButton, QVBoxLayout, QWidget)

from ..theme import theme
from ..widgets.common import IconButton, clock


class _MiniSeek(QWidget):
    seekRequested = pyqtSignal(float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(6)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.progress = 0.0

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#252525"))
        w = int(self.width() * max(0.0, min(1.0, self.progress)))
        if w > 0:
            p.fillRect(0, 0, w, self.height(), QColor(theme().accent))
        p.end()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.width() > 0:
            self.seekRequested.emit(max(0.0, min(1.0, event.position().x() / self.width())))


class PipSurface(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._frame: QImage | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

    def set_frame(self, img: QImage) -> None:
        if not img.isNull():
            self._frame = img
            self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#121212"))
        if self._frame is not None and not self._frame.isNull():
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            fw, fh = self._frame.width(), self._frame.height()
            if fw > 0 and fh > 0:
                sc = min(self.width() / fw, self.height() / fh)
                dw, dh = int(fw * sc), int(fh * sc)
                p.drawImage(QRect((self.width() - dw) // 2, (self.height() - dh) // 2, dw, dh), self._frame)
        p.end()


class PipWindow(QWidget):
    restoreRequested = pyqtSignal()
    closed = pyqtSignal()
    ASPECT = 16 / 9

    def __init__(self, controller, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._stage = self._gl_widget = self._drag_origin = None
        self._positioned = self._queue_open = False
        self.setWindowTitle("AR Player — Miniplayer")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setMouseTracking(True)
        self.resize(360, 268)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1, 1)
        outer.setSpacing(0)
        self.frame = QWidget()
        self.frame.setObjectName("PipFrame")
        fl = QVBoxLayout(self.frame)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(0)

        self.queue_panel = QWidget()
        self.queue_panel.setFixedHeight(190)
        ql = QVBoxLayout(self.queue_panel)
        ql.setContentsMargins(12, 8, 12, 6)
        ql.setSpacing(4)
        qh = QHBoxLayout()
        qt = QLabel("Queue")
        qt.setStyleSheet("color:#E5E5E5;font-size:12px;font-weight:600;")
        self.qmeta = QLabel("")
        self.qmeta.setStyleSheet("color:#888;font-size:10px;")
        qh.addWidget(qt)
        qh.addStretch(1)
        qh.addWidget(self.qmeta)
        ql.addLayout(qh)
        self.queue_list = QListWidget()
        self.queue_list.setStyleSheet("QListWidget{background:transparent;border:none;color:#CCC;font-size:11px;}")
        self.queue_list.itemDoubleClicked.connect(self._play_q)
        ql.addWidget(self.queue_list, 1)
        self.queue_panel.hide()
        fl.addWidget(self.queue_panel)

        self.surface = PipSurface(self.frame)
        self.surface.setFixedHeight(202)
        self.surface.installEventFilter(self)
        self.overlay = QWidget(self.surface)
        self.overlay.setStyleSheet("background:rgba(0,0,0,115);")
        ov = QVBoxLayout(self.overlay)
        ov.setContentsMargins(10, 10, 10, 10)
        to = QHBoxLayout()
        self.close_button = IconButton("close", 15, "Close")
        self.close_button.clicked.connect(self.close)
        self.restore = IconButton("expand", 15, "Expand")
        self.restore.clicked.connect(self.restoreRequested)
        to.addWidget(self.close_button)
        to.addStretch(1)
        to.addWidget(self.restore)
        ov.addLayout(to)
        ov.addStretch(1)
        mo = QHBoxLayout()
        mo.setSpacing(20)
        mo.addStretch(1)
        self.prev_btn = IconButton("prev", 18, "Prev")
        self.prev_btn.clicked.connect(self.controller.previous)
        self.play_btn = IconButton("pause", 24, "Play/Pause")
        self.play_btn.clicked.connect(self.controller.toggle_pause)
        self.next_btn = IconButton("next", 18, "Next")
        self.next_btn.clicked.connect(self.controller.next)
        for b in (self.prev_btn, self.play_btn, self.next_btn):
            mo.addWidget(b)
        mo.addStretch(1)
        ov.addLayout(mo)
        ov.addStretch(1)
        self.overlay.hide()
        fl.addWidget(self.surface)

        self.mini_seek = _MiniSeek(self.frame)
        self.mini_seek.seekRequested.connect(self._seek_f)
        fl.addWidget(self.mini_seek)

        self.strip = QWidget()
        self.strip.setFixedHeight(58)
        self.strip.installEventFilter(self)
        sl = QVBoxLayout(self.strip)
        sl.setContentsMargins(12, 6, 10, 8)
        sl.setSpacing(4)
        self.title = QLabel("Nothing playing")
        self.title.setStyleSheet("color:#EBEBEB;font-size:12px;font-weight:500;")
        sl.addWidget(self.title)
        mr = QHBoxLayout()
        self.folder_lbl = QLabel("📁 Media")
        self.folder_lbl.setStyleSheet("color:#8A8A8A;font-size:10px;")
        self.queue_btn = IconButton("playlist", 15, "Queue", checkable=True)
        self.queue_btn.clicked.connect(self._toggle_q)
        mr.addWidget(self.folder_lbl)
        mr.addStretch(1)
        mr.addWidget(self.queue_btn)
        sl.addLayout(mr)
        fl.addWidget(self.strip)

        outer.addWidget(self.frame)
        self._timer = QTimer(self)
        self._timer.setInterval(20)
        self._timer.timeout.connect(self._tick)
        self._restyle()

    def attach_stage(self, stage: QWidget | None) -> None:
        if self._gl_widget is not None:
            try:
                self._gl_widget.frameSwapped.disconnect(self._pull)
            except Exception:
                pass
            self._gl_widget = None
        self._stage = stage
        r = getattr(stage, "_renderer", None) if stage is not None else None
        if isinstance(r, QOpenGLWidget):
            self._gl_widget = r
            r.frameSwapped.connect(self._pull)
        self._pull()

    def detach_stage(self) -> None:
        pass

    def set_source_stage(self, stage: QWidget | None) -> None:
        self.attach_stage(stage)

    def _tick(self) -> None:
        self._pull()
        d, p = float(getattr(self.controller, "duration", 0) or 0), float(getattr(self.controller, "position", 0) or 0)
        if d > 0:
            self.mini_seek.progress = p / d
            self.mini_seek.update()

    def _pull(self) -> None:
        if not self.isVisible() or self._stage is None:
            return
        r = getattr(self._stage, "_renderer", None)
        if isinstance(r, QOpenGLWidget) and r.isVisible() and r.width() > 0:
            try:
                img = r.grabFramebuffer()
                if not img.isNull():
                    self.surface.set_frame(img)
            except Exception:
                pass

    def _seek_f(self, f: float) -> None:
        d = float(getattr(self.controller, "duration", 0) or 0)
        if d > 0:
            self.controller.seek(f * d)

    def _toggle_q(self) -> None:
        self._queue_open = not self._queue_open
        self.queue_btn.setActive(self._queue_open)
        self.queue_panel.setVisible(self._queue_open)
        if self._queue_open:
            self.queue_list.clear()
            hub = getattr(self.parentWidget(), "hub", None)
            if hub:
                items = hub.playlists.queue_items()
                self.qmeta.setText(f"{len(items)} items")
                for it in items:
                    li = QListWidgetItem(f"≡  {it.get('title', 'Track')}  ({clock(float(it.get('duration_sec') or 0))})")
                    li.setData(Qt.ItemDataRole.UserRole, dict(it))
                    self.queue_list.addItem(li)
        self.setFixedHeight(458 if self._queue_open else 268)

    def _play_q(self, item: QListWidgetItem) -> None:
        m = item.data(Qt.ItemDataRole.UserRole)
        p = self.parentWidget()
        if m and p and hasattr(p, "play_media"):
            p.play_media(m, offer_resume=False)

    def set_media(self, media: dict) -> None:
        m = dict(media or {})
        self.title.setText(m.get("title") or "Nothing playing")
        self.folder_lbl.setText(f"📁  {m.get('series') or m.get('album') or 'Media'}")

    def set_playing(self, paused: bool) -> None:
        self.play_btn.set_icon_name("play" if paused else "pause")

    def _restyle(self) -> None:
        t = theme()
        self.frame.setStyleSheet(f"QWidget#PipFrame{{background:#161616;border:1px solid {t.border};border-radius:10px;}}")
        for b in (self.prev_btn, self.play_btn, self.next_btn, self.restore, self.close_button, self.queue_btn):
            b.refresh(t)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.overlay.setGeometry(self.surface.rect())
        if not self._positioned and QGuiApplication.primaryScreen():
            a = QGuiApplication.primaryScreen().availableGeometry()
            self.move(a.right() - self.width() - 24, a.bottom() - self.height() - 24)
            self._positioned = True
        self._tick()
        self._timer.start()

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:
        self._timer.stop()
        self.closed.emit()
        super().closeEvent(event)

    def eventFilter(self, watched, event) -> bool:
        et = event.type()
        if watched is self.surface:
            if et == QEvent.Type.Enter:
                self.overlay.setGeometry(self.surface.rect())
                self.overlay.show()
            elif et == QEvent.Type.Leave:
                self.overlay.hide()
            elif et == QEvent.Type.MouseButtonDblClick and event.button() == Qt.MouseButton.LeftButton:
                self.restoreRequested.emit()
                return True
        if watched in (self.surface, self.strip):
            if et == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                if isinstance(watched.childAt(event.position().toPoint()), QPushButton):
                    return False
                if self.windowHandle() and self.windowHandle().startSystemMove():
                    return True
                self._drag_origin = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                return True
            if et == QEvent.Type.MouseMove and self._drag_origin and (event.buttons() & Qt.MouseButton.LeftButton):
                self.move(event.globalPosition().toPoint() - self._drag_origin)
                return True
            if et == QEvent.Type.MouseButtonRelease:
                self._drag_origin = None
        return super().eventFilter(watched, event)
