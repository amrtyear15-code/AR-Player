"""libmpv RENDER API surface (OpenGL), used when libmpv is installed."""
from __future__ import annotations

import ctypes
import logging
import os

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QOpenGLContext, QPainter
from PyQt6.QtOpenGLWidgets import QOpenGLWidget

log = logging.getLogger(__name__)

_GET_PROC_TYPE = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p)


class MpvRenderWidget(QOpenGLWidget):
    """Hardware-accelerated QOpenGLWidget driven by libmpv's render API."""

    _frameReady = pyqtSignal()

    def __init__(self, controller, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._ctx = None
        self._proc_cb = None
        self._frameReady.connect(self.update, Qt.ConnectionType.QueuedConnection)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setStyleSheet("background:#000;")

    def initializeGL(self) -> None:
        self.shutdown()
        if not self.controller.is_real:
            return
        try:
            import mpv  # type: ignore

            context = QOpenGLContext.currentContext()
            if context is None:
                log.warning("No current QOpenGLContext")
                return

            def _resolve(_ctx, name):
                if not name:
                    return 0
                ptr = context.getProcAddress(name)
                return int(ptr) if ptr is not None else 0

            self._proc_cb = _GET_PROC_TYPE(_resolve)
            self._ctx = mpv.MpvRenderContext(
                self.controller.mpv,
                "opengl",
                opengl_init_params={"get_proc_address": self._proc_cb},
            )
            self._ctx.update_cb = self._frameReady.emit
        except Exception as exc:
            log.warning("MpvRenderContext unavailable: %s", exc)
            self._ctx = None

    def paintGL(self) -> None:
        if self._ctx is not None:
            try:
                dpr = self.devicePixelRatioF()
                w = max(1, int(self.width() * dpr))
                h = max(1, int(self.height() * dpr))
                fbo = int(self.defaultFramebufferObject())
                self._ctx.render(flip_y=True, opengl_fbo={"w": w, "h": h, "fbo": fbo})
                return
            except Exception as exc:
                log.debug("mpv render failed: %s", exc)
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)
        painter.end()

    def shutdown(self) -> None:
        if self._ctx is not None:
            try:
                self._ctx.update_cb = None
                self._ctx.free()
            except Exception:
                pass
            self._ctx = None
        self._proc_cb = None


def embed_mode_enabled() -> bool:
    return os.environ.get("AR_PLAYER_EMBED", "0") == "1"
