"""libmpv RENDER API surface (OpenGL), used when libmpv is installed."""
from __future__ import annotations

import ctypes
import logging
import os

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QOpenGLContext, QPainter, QSurfaceFormat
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
        self._gl_context = None
        self._connected_context = None
        self._frameReady.connect(self.update, Qt.ConnectionType.QueuedConnection)
        surface_format = QSurfaceFormat.defaultFormat()
        surface_format.setSwapInterval(0)
        QSurfaceFormat.setDefaultFormat(surface_format)
        self.setFormat(surface_format)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setStyleSheet("background:#000;")

    def initializeGL(self) -> None:
        if not self.controller.is_real:
            return
        try:
            import mpv  # type: ignore

            context = self.context()
            if context is None:
                log.warning("QOpenGLWidget has no OpenGL context")
                return
            if self._ctx is not None and self._gl_context is context:
                self.update()
                return
            if self._ctx is not None:
                self._free_ctx()
            if self._connected_context is not context:
                context.aboutToBeDestroyed.connect(
                    self._free_ctx,
                    Qt.ConnectionType.DirectConnection,
                )
                self._connected_context = context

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
            self._gl_context = context
            self._ctx.update_cb = self._frameReady.emit
            self.update()
        except Exception as exc:
            log.warning("MpvRenderContext unavailable: %s", exc)
            self._free_ctx()

    def paintGL(self) -> None:
        if self._ctx is not None:
            try:
                dpr = self.devicePixelRatioF()
                w = max(1, int(self.width() * dpr))
                h = max(1, int(self.height() * dpr))
                fbo = int(self.defaultFramebufferObject())
                render_args = {
                    "flip_y": True,
                    "opengl_fbo": {"w": w, "h": h, "fbo": fbo},
                }
                try:
                    self._ctx.render(block_for_target_time=False, **render_args)
                except TypeError:
                    self._ctx.render(**render_args)
                return
            except Exception as exc:
                log.debug("mpv render failed: %s", exc)
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)
        painter.end()

    def _free_ctx(self) -> None:
        render_context = self._ctx
        self._ctx = None
        self._gl_context = None
        if render_context is not None:
            made_current = False
            if QOpenGLContext.currentContext() is not self.context():
                try:
                    self.makeCurrent()
                    made_current = True
                except Exception as exc:
                    log.debug("Could not make OpenGL context current for cleanup: %s", exc)
            try:
                render_context.update_cb = None
            except Exception as exc:
                log.debug("Could not detach mpv render callback: %s", exc)
            try:
                render_context.free()
            except Exception as exc:
                log.debug("MpvRenderContext cleanup failed: %s", exc)
            if made_current:
                self.doneCurrent()
        self._proc_cb = None

    def cleanup(self) -> None:
        self._free_ctx()

    def shutdown(self) -> None:
        self._free_ctx()


def embed_mode_enabled() -> bool:
    return os.environ.get("AR_PLAYER_EMBED", "0") == "1"
