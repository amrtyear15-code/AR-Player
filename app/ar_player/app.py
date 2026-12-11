"""Bootstrap for AR Player: platform setup, CLI, single instance and capture."""
from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

# Qt platform selection must happen before PyQt6 is imported.
def _prepare_environment() -> None:
    if not sys.platform.startswith("linux"):
        return
    if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    elif os.environ.get("WAYLAND_DISPLAY") and os.environ.get("DISPLAY"):
        os.environ.setdefault("QT_QPA_PLATFORM", "xcb")
    os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.*=false")
    os.environ.setdefault("PULSE_PROP_media.role", "video")
    if not os.environ.get("XDG_RUNTIME_DIR"):
        runtime = Path("/tmp") / f"ar-player-runtime-{os.getuid()}"
        runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.environ["XDG_RUNTIME_DIR"] = str(runtime)


_prepare_environment()

from PyQt6.QtCore import QCoreApplication, QObject, QTimer, Qt, pyqtSignal  # noqa: E402
from PyQt6.QtGui import QIcon, QSurfaceFormat  # noqa: E402
from PyQt6.QtNetwork import QLocalServer, QLocalSocket  # noqa: E402
from PyQt6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from .constants import (APP_NAME, APP_VERSION, LOG_PATH, ORG_NAME, ensure_dirs)  # noqa: E402
from .context import AppContext  # noqa: E402
from .core.hotkeys import default_map  # noqa: E402
from .ui.theme.icons import emblem_pixmap, ensure_icon_files  # noqa: E402
from .ui.windows.main_window import MainWindow  # noqa: E402

log = logging.getLogger(__name__)

FRAME_COUNT = 120
FRAME_INTERVAL_MS = 16
_started = time.monotonic()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="ar-player", description=f"{APP_NAME} — a PotPlayer-class media player")
    parser.add_argument("media", nargs="*", help="files, folders, .m3u playlists or URLs")
    parser.add_argument("--fullscreen", action="store_true", help="start in fullscreen")
    parser.add_argument("--profile", metavar="NAME", help="apply a workspace profile")
    parser.add_argument("--screenshot", metavar="PATH",
                        help="render a short demo scene, save a PNG and exit")
    parser.add_argument("--db", metavar="PATH", help="use an alternate library database")
    parser.add_argument("--no-mpris", action="store_true", help="disable MPRIS/D-Bus")
    parser.add_argument("--version", action="version",
                        version=f"{APP_NAME} {APP_VERSION}")
    parser.add_argument("--screenshot-size", default="1600x900",
                        help="WIDTHxHEIGHT for --screenshot (default 1600x900)")
    return parser.parse_args(argv)


def configure_logging(verbose: bool = False) -> None:
    ensure_dirs()
    level = logging.DEBUG if verbose or os.environ.get("AR_PLAYER_DEBUG") else logging.INFO
    root = logging.getLogger()
    root.setLevel(level)
    if root.handlers:
        return
    formatter = logging.Formatter("%(asctime)s  %(levelname)-7s  %(name)s: %(message)s",
                                  "%Y-%m-%d %H:%M:%S")
    try:
        handler = RotatingFileHandler(LOG_PATH, maxBytes=2 * 1024 * 1024,
                                      backupCount=3, encoding="utf-8")
        handler.setFormatter(formatter)
        root.addHandler(handler)
    except OSError:
        pass
    if sys.stderr.isatty():
        console = logging.StreamHandler()
        console.setFormatter(formatter)
        root.addHandler(console)


class InstanceServer(QObject):
    """Forward second-launch arguments to the window that is already open."""

    activated = pyqtSignal(list)

    def __init__(self, key: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.key = key
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        QLocalServer.removeServer(key)
        self.server.newConnection.connect(self._read)
        self.listening = self.server.listen(key)
        if not self.listening:
            log.debug("single-instance socket unavailable: %s", self.server.errorString())

    def notify(self, arguments: list[str]) -> bool:
        if not arguments or not self.listening:
            return False
        socket = QLocalSocket()
        socket.connectToServer(self.key)
        if not socket.waitForConnected(300):
            return False
        socket.write("\n".join(arguments).encode("utf-8"))
        socket.flush()
        socket.waitForBytesWritten(300)
        socket.disconnectFromServer()
        return True

    def _read(self) -> None:
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            if socket is None:
                continue
            socket.waitForReadyRead(250)
            data = bytes(socket.readAll()).decode("utf-8", "replace").strip()
            socket.disconnectFromServer()
            if data:
                self.activated.emit(data.split("\n"))


def _server_key(args: argparse.Namespace) -> str:
    base = f"ar-player-{os.getuid()}"
    if args.db:
        base += "-" + str(abs(hash(str(Path(args.db).expanduser()))))
    if os.environ.get("AR_PLAYER_PROFILE_KEY"):
        base += "-" + os.environ["AR_PLAYER_PROFILE_KEY"]
    return base


def _seed_hotkeys(context: AppContext) -> None:
    stored = context.hub.settings.hotkeys()
    for action, sequence in default_map().items():
        if action not in stored:
            context.hub.settings.set_hotkey(action, sequence)


def _parse_size(text: str) -> tuple[int, int]:
    try:
        width, height = (int(part) for part in str(text).lower().split("x", 1))
        return max(640, width), max(400, height)
    except (ValueError, TypeError):
        return 1600, 900


def _open_arguments(window: MainWindow, arguments: list[str]) -> None:
    if not arguments:
        return
    files = [arg for arg in arguments if not arg.startswith("--")]
    if files:
        window._open_paths(files)
        window.raise_()


def _run_screenshot(app: QApplication, context: AppContext, args: argparse.Namespace) -> int:
    """Render a deterministic demo frame with chrome open, then quit."""
    width, height = _parse_size(args.screenshot_size)
    window = MainWindow(context, screenshot_mode=True)
    window.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    window.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips, False)
    window.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
    window.resize(width, height)
    window.move(0, 0)
    window.show()
    window.prepare_screenshot()

    state = {"frames": 0, "saved": False}
    destination = Path(args.screenshot).expanduser()
    if not destination.is_absolute():
        destination = (Path.cwd() / destination).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)

    def tick() -> None:
        state["frames"] += 1
        if state["frames"] >= FRAME_COUNT:
            timer.stop()
            pixmap = window.grab()
            if pixmap.isNull() or not pixmap.save(str(destination), "PNG"):
                log.error("screenshot could not be saved to %s", destination)
                state["saved"] = False
            else:
                state["saved"] = True
                log.info("screenshot saved to %s (%dx%d), %d frames",
                         destination, pixmap.width(), pixmap.height(), state["frames"])
            window.flush_now()
            window.close()
            context.shutdown()
            app.quit()

    timer = QTimer()
    timer.setInterval(FRAME_INTERVAL_MS)
    timer.timeout.connect(tick)
    timer.start()
    app.exec()
    return 0 if state["saved"] else 1


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    configure_logging()
    log.info("%s %s starting (Qt %s)", APP_NAME, APP_VERSION,
             os.environ.get("QT_QPA_PLATFORM", "default"))

    QCoreApplication.setAttribute(
        Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
    surface_format = QSurfaceFormat.defaultFormat()
    surface_format.setSwapInterval(0)
    QSurfaceFormat.setDefaultFormat(surface_format)
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName(ORG_NAME)
    app.setDesktopFileName("ar-player")
    app.setQuitOnLastWindowClosed(True)
    try:
        ensure_icon_files()
        app.setWindowIcon(QIcon(emblem_pixmap(64)))
    except Exception as exc:
        log.debug("icon setup failed: %s", exc)

    screenshot_mode = bool(args.screenshot)
    server: InstanceServer | None = None
    if not screenshot_mode:
        server = InstanceServer(_server_key(args), app)
        if server.notify(list(args.media)):
            log.info("forwarded request to the running instance")
            return 0

    context: AppContext | None = None
    try:
        context = AppContext.create(args.db, with_mpris=not args.no_mpris
                                    and not screenshot_mode, parent=app)
        _seed_hotkeys(context)
    except Exception as exc:
        log.exception("startup failed")
        if QApplication.instance() is not None:
            QMessageBox.critical(
                None, APP_NAME,
                f"{APP_NAME} could not open its library database.\n\n{exc}\n\n"
                "Check that ~/.local/share/ar-player is writable, then relaunch.")
        return 1

    assert context is not None
    if screenshot_mode:
        return _run_screenshot(app, context, args)

    window = MainWindow(context)
    context.start_services(scan_library=True)
    window.show()
    if args.fullscreen:
        QTimer.singleShot(0, window.toggle_fullscreen)
    if args.profile:
        window._apply_profile(args.profile)
    if server is not None:
        server.activated.connect(
            lambda arguments: _open_arguments(window, list(arguments)))
    if args.media:
        QTimer.singleShot(40, lambda: _open_arguments(window, list(args.media)))

    def _about_to_quit() -> None:
        try:
            window.flush_now()
        finally:
            if context is not None:
                context.shutdown()

    app.aboutToQuit.connect(_about_to_quit)
    log.info("window shown after %.2fs", time.monotonic() - _started)
    return app.exec()


def run() -> None:
    """Console entry point used by pyproject and scripts/run.sh."""
    raise SystemExit(main())


if __name__ == "__main__":  # pragma: no cover
    run()
