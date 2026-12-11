"""Frameless main window: floating chrome, theater, library and studios."""
from __future__ import annotations

import logging
import random
import signal
import time
from pathlib import Path
from urllib.parse import urlparse

from PyQt6.QtCore import (QEvent, QObject, QPoint, QProcess, QRect, QRectF, QRunnable,
                          QSize, Qt, QThreadPool, QTimer, pyqtSignal)
from PyQt6.QtGui import QAction, QColor, QGuiApplication, QIcon, QKeySequence
from PyQt6.QtWidgets import (QAbstractScrollArea, QAbstractSpinBox, QApplication,
                             QComboBox, QDialog, QFileDialog, QGridLayout,
                             QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMenu,
                             QMessageBox, QPushButton, QSlider, QStackedWidget,
                             QTextEdit, QVBoxLayout, QWidget)

from ...constants import (APP_NAME, APP_VERSION, AUDIO_EXTENSIONS, SUBTITLE_EXTENSIONS,
                          VIDEO_EXTENSIONS, ffmpeg_available, install_hint,
                          libmpv_available)
from ...core.hotkeys import (ACTION_DESCRIPTIONS, canonical, default_map, match_action)
from ...core.osd import OsdOverlay, PerformanceOverlay
from ...db.repositories import RepositoryHub
from ...i18n import translate_widget_tree
from ...services import ffmpeg
from ...services.filename_parser import parse_filename
from ...services.recorder import ClipRecorder
from ...services.screenshots import copy_frame, save_screenshot
from ...ui.theme import theme
from ...ui.theme.icons import IconFactory, emblem_pixmap
from ...ui.widgets.common import clock, exec_anchored_menu, exec_menu_at
from ...ui.widgets.resume_pill import ResumePill
from ...ui.widgets.stage import VideoStage
from ...ui.widgets.toast import Toast
from .bottom_bar import BottomBar
from .dialogs import (AboutDialog, AddStreamDialog, ConfirmDialog, FramedDialog,
                      GoToTimeDialog, NewPlaylistDialog)
from ..dialogs.properties_dialog import PropertiesDialog as PropertiesMetadataDialog
from .drawer import LibraryDrawer
from .home import HomePage
from .hotkeys_dialog import HotkeysDialog
from .library_view import LibraryPage
from .nav_rail import NavRail
from .onboarding import Onboarding
from .pip_window import PipWindow
from .settings import SettingsWindow
from .sidebar import RightSidebar
from .subtitle_batch_dialog import SubtitleBatchDialog
from .toolbar_customizer import ToolbarCustomizer
from .top_bar import TopBar

log = logging.getLogger(__name__)


class _ProbeSignals(QObject):
    done = pyqtSignal(str, dict)
    failed = pyqtSignal(str)


class _ProbeTask(QRunnable):
    """ffprobe one file off the GUI thread, then update its metadata."""

    def __init__(self, path: str) -> None:
        super().__init__()
        self.path = path
        self.signals = _ProbeSignals()
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
            info = ffmpeg.probe_media(self.path)
            self.signals.done.emit(self.path, info)
        except Exception as exc:
            self.signals.failed.emit(str(exc))


class ConvertDialog(FramedDialog):
    """Small, honest FFmpeg converter for the active real file."""

    def __init__(self, media: dict, parent=None) -> None:
        super().__init__("Convert Media", "Remux or transcode with FFmpeg",
                         parent, width=600, height=340)
        self.media = dict(media or {})
        self.process: QProcess | None = None
        source = str(self.media.get("path") or "")
        self.real = bool(source and Path(source).is_file())
        form = QHBoxLayout()
        form.setSpacing(8)
        form.addWidget(QLabel("Format"))
        self.format = QComboBox()
        self.format.addItems(["MP4 · H.264 + AAC", "MKV · stream copy", "MP3 · 320 kb/s"])
        form.addWidget(self.format, 1)
        self.body_layout.addLayout(form)
        output_row = QHBoxLayout()
        output_row.setSpacing(8)
        self.output = QLineEdit()
        default = Path(source).with_suffix(".converted.mp4") if self.real else Path.home() / "converted.mp4"
        self.output.setText(str(default))
        output_row.addWidget(self.output, 1)
        browse = QPushButton("  Choose")
        browse.setProperty("variant", "outline")
        browse.clicked.connect(self._browse)
        output_row.addWidget(browse)
        self.body_layout.addLayout(output_row)
        self.note = QLabel(
            "Conversion runs in the background. Stream copy keeps the original codecs; "
            "MP4 re-encodes for compatibility." if self.real else
            "Open a local media file first; network streams cannot be converted.")
        self.note.setObjectName("Tiny")
        self.note.setWordWrap(True)
        self.body_layout.addWidget(self.note)
        self.progress = QLabel("")
        self.progress.setObjectName("Meta")
        self.body_layout.addWidget(self.progress)
        self.body_layout.addStretch(1)
        self.add_button("Close", False, self.reject)
        self.start = self.add_button("Start conversion", True, self._start)
        self.start.setEnabled(self.real and ffmpeg_available())

    def _browse(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save converted file", self.output.text(),
            "Media (*.mp4 *.mkv *.mp3)")
        if path:
            self.output.setText(path)

    def _start(self) -> None:
        if not self.real:
            return
        executable = ffmpeg.ffmpeg_path()
        if not executable:
            self.set_status("FFmpeg is not installed.", True)
            return
        destination = self.output.text().strip()
        if not destination:
            self.set_status("Choose an output file.", True)
            return
        mode = self.format.currentIndex()
        if mode == 2:
            args = ["-y", "-i", str(self.media["path"]), "-vn", "-c:a", "libmp3lame",
                    "-b:a", "320k", destination]
        elif mode == 1:
            args = ["-y", "-i", str(self.media["path"]), "-c", "copy", destination]
        else:
            args = ["-y", "-i", str(self.media["path"]), "-c:v", "libx264",
                    "-preset", "medium", "-crf", "20", "-c:a", "aac", "-b:a", "192k",
                    destination]
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._read)
        self.process.finished.connect(self._done)
        self.process.errorOccurred.connect(self._failed)
        self.process.start(executable, args)
        self.start.setEnabled(False)
        self.set_status("Converting…")
        self.progress.setText("FFmpeg is running in the background.")

    def _read(self) -> None:
        if self.process is None:
            return
        text = bytes(self.process.readAllStandardOutput()).decode("utf-8", "replace")
        tail = text.strip().splitlines()[-1] if text.strip() else ""
        if tail:
            self.progress.setText(tail[-160:])

    def _done(self, code: int, _status) -> None:
        self.start.setEnabled(True)
        if code == 0:
            self.set_status("Conversion complete.")
            self.progress.setText(self.output.text())
        else:
            self.set_status(f"FFmpeg exited with code {code}.", True)

    def _failed(self, _error) -> None:
        self.start.setEnabled(True)
        self.set_status("Could not start FFmpeg.", True)


class CaptureDialog(FramedDialog):
    """Pick a V4L2 capture device (Linux webcams / capture cards)."""

    def __init__(self, parent=None) -> None:
        super().__init__("Open Capture Device", "V4L2 devices detected on this system",
                         parent, width=520, height=330)
        self.chosen = ""
        devices = sorted(Path("/dev").glob("video*"))
        header = QLabel("DEVICE" if devices else "No V4L2 devices found under /dev/video*.")
        header.setObjectName("SectionHeader")
        self.body_layout.addWidget(header)
        self.combo = QComboBox()
        for device in devices:
            try:
                label = f"{device}  ·  {device.name}"
            except OSError:
                label = str(device)
            self.combo.addItem(label, f"av://v4l2:{device}")
        if not devices:
            self.combo.addItem("No capture device available", "")
        self.body_layout.addWidget(self.combo)
        hint = QLabel("Capture opens through mpv's V4L2 input. Webcams usually expose "
                      "/dev/video0; permission is granted by the video group.")
        hint.setObjectName("Tiny")
        hint.setWordWrap(True)
        self.body_layout.addWidget(hint)
        self.body_layout.addStretch(1)
        self.add_button("Cancel", False, self.reject)
        button = self.add_button("Open device", True, self._accept)
        button.setEnabled(bool(devices))

    def _accept(self) -> None:
        value = str(self.combo.currentData() or "")
        if not value:
            self.set_status("No capture device to open.", True)
            return
        self.chosen = value
        self.accept()





class MainWindow(QMainWindow):
    """One frameless window with a theater stage and browse pages."""

    themeReloadRequested = pyqtSignal()

    def __init__(self, context, screenshot_mode: bool = False) -> None:
        super().__init__()
        self.context = context
        self.hub: RepositoryHub = context.hub
        self.controller = context.controller
        self.events = context.events
        self.indexer = context.indexer
        self.translator = context.translator
        self.settings = self.hub.settings
        self.mpris = context.mpris
        self._screenshot_mode = screenshot_mode
        self._media: dict = {}
        self._media_id = 0
        self._pending_resume = 0.0
        self._view = "home"
        self._sidebar_open = False
        self._ui_hidden = False
        self._fullscreen = False
        self._was_maximized = False
        self._scrubbing = False
        self._menu_open = False
        self._controls_visible = True
        self._setting_volume = False
        self._last_mini_update = 0.0
        self._settings_window: SettingsWindow | None = None
        self._pip: PipWindow | None = None
        self._pip_active = False
        self._closing = False
        self._bar_anims: dict[QWidget, object] = {}
        self._probe_workers: set[_ProbeTask] = set()
        self._last_probe: dict[str, float] = {}

        self.setWindowTitle(self.translator.t(APP_NAME, APP_NAME))
        self.setWindowIcon(QIcon(emblem_pixmap(32)))
        flags = Qt.WindowType.Window
        if not self.settings.get_bool("native_decorations"):
            flags |= Qt.WindowType.FramelessWindowHint
        if self.settings.get_bool("always_on_top"):
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setMinimumSize(980, 620)
        self._hotkeys = {**default_map(), **self.hub.settings.hotkeys()}

        self._build_shell()
        self._restore_geometry()

        self._flush_timer = QTimer(self)
        self._flush_timer.setInterval(5000)
        self._flush_timer.timeout.connect(self._periodic_flush)
        self._flush_timer.start()

        self._idle_timer = QTimer(self)
        self._idle_timer.setSingleShot(True)
        self._idle_timer.timeout.connect(self._maybe_hide_controls)

        self._volume_save_timer = QTimer(self)
        self._volume_save_timer.setSingleShot(True)
        self._volume_save_timer.timeout.connect(
            lambda: self.settings.set("volume", self.controller.volume))
        self._volume_save_timer.setInterval(350)

        self._connect_controller()
        self._connect_events()
        self._connect_indexer()
        self._connect_mpris()

        self.recorder = ClipRecorder(self)
        self.recorder.started.connect(lambda path: self._osd("Recording clip", "Alt+C"))
        self.recorder.finished.connect(self._record_finished)
        self.recorder.failed.connect(lambda message: self._toast(message, "!"))

        self.controller.set_volume(self.settings.get_int("volume", 82))
        self.controller.set_muted(self.settings.get_bool("muted"))
        self.bottom.volume.setValue(self.controller.volume)
        self.bottom.set_playback(True, self.controller.speed)

        QApplication.instance().installEventFilter(self)
        if not screenshot_mode:
            self._startup_notices()

    # ------------------------------------------------------------------
    # Shell
    def _build_shell(self) -> None:
        old = self.takeCentralWidget()
        if old is not None:
            old.deleteLater()
        root = QWidget()
        root.setObjectName("Root")
        self._root = root
        root.setMouseTracking(True)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.content = QWidget()
        content_layout = QHBoxLayout(self.content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        self.nav = NavRail()
        content_layout.addWidget(self.nav)
        self.stack = QStackedWidget()
        content_layout.addWidget(self.stack, 1)
        outer.addWidget(self.content, 1)
        self.setCentralWidget(root)

        self.home = HomePage(self.hub)
        self.library = LibraryPage(self.hub)
        self.library.mini.setParent(root)
        self.theater = QWidget()
        self.theater_layout = QVBoxLayout(self.theater)
        self.theater_layout.setContentsMargins(0, 0, 0, 0)
        self.stage_placeholder = QWidget(self.theater)
        self.stage_placeholder.setMinimumSize(320, 200)
        self.theater_layout.addWidget(self.stage_placeholder)
        self.stage = VideoStage(self.controller, root)
        self.stage.hide()
        self.stage.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.stage.customContextMenuRequested.connect(
            lambda pos: self.show_context_menu(self.stage.mapToGlobal(pos)))

        self.pip_placeholder = QWidget(self.theater)
        self.pip_placeholder.setStyleSheet("background:#070707;")
        ph_layout = QVBoxLayout(self.pip_placeholder)
        ph_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ph_layout.setSpacing(10)
        ph_label = QLabel("Playing in Picture-in-Picture")
        ph_label.setObjectName("H2")
        ph_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ph_btn = QPushButton("Return video here")
        ph_btn.setProperty("variant", "outline")
        ph_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        ph_btn.clicked.connect(self._restore_from_pip)
        ph_layout.addWidget(ph_label)
        ph_layout.addWidget(ph_btn, alignment=Qt.AlignmentFlag.AlignCenter)
        self.pip_placeholder.hide()
        self.stack.addWidget(self.home)
        self.stack.addWidget(self.library)
        self.stack.addWidget(self.theater)

        # Floating chrome (children of Root, positioned manually)
        self.top = TopBar(root)
        self.bottom = BottomBar(root)
        self.bottom.attach_overlay(root)
        self.sidebar = RightSidebar(self.hub, self.controller, root)
        self.sidebar.hide()
        self.drawer = LibraryDrawer(self.hub, root)
        self.drawer.hide()
        self.resume = ResumePill(root)
        self.toast = Toast(root)
        self.osd = OsdOverlay(root)
        self.perf = PerformanceOverlay(root)

        self._connect_widgets()
        self.nav.set_profile_name(self.settings.get("default_profile", "Movies"))
        # [Removed by Fix] Layout handled by BottomBar)
        self._apply_read_direction()
        self._refresh_drawer_series()
        if self._media:
            self._apply_media_to_shell()
        self._update_overlay_geometry()
        translate_widget_tree(self, self.translator)

    def _apply_read_direction(self) -> None:
        rtl = bool(getattr(self.translator, "is_rtl", False))
        direction = (Qt.LayoutDirection.RightToLeft if rtl
                     else Qt.LayoutDirection.LeftToRight)
        self._root.setLayoutDirection(direction)
        self.content.setLayoutDirection(direction)
        for widget in (self.home, self.library, self.nav, self.top,
                       self.sidebar, self.drawer):
            widget.setLayoutDirection(direction)
        self.top.setLayoutDirection(direction)
        self.stage.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.bottom.setLayoutDirection(direction)
        self.bottom.seekbar.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        for widget in (self.bottom.time_left, self.bottom.time_right,
                       self.bottom.time_label):
            widget.setLayoutDirection(Qt.LayoutDirection.LeftToRight)

    def _connect_widgets(self) -> None:
        self.nav.navigate.connect(self._navigate)
        self.nav.newPlaylist.connect(self._new_playlist)
        self.nav.profileClicked.connect(self._show_profile_menu)
        self.home.playMedia.connect(self.play_media)
        self.home.openLibrary.connect(self.show_library)
        self.home.filesSelected.connect(self._open_paths)
        self.home.settingsRequested.connect(self.open_settings)
        self.home.searchRequested.connect(self._search_library)
        self.home.folderRequested.connect(self._browse_home_folder)
        self.home.playlistActivated.connect(lambda _key: self.show_library("playlists"))
        self.library.playMedia.connect(self.play_media)
        self.library.settingsRequested.connect(self.open_settings)
        self.library.queueChanged.connect(self._refresh_queues)
        self.library.openDrawer.connect(self.toggle_drawer)
        self.library.addRequested.connect(self._library_add)
        self.library.actionRequested.connect(self._library_action)
        self.library.networkAddRequested.connect(self._add_network_stream)
        self.library.mini.expandClicked.connect(self.show_theater)
        self.library.mini.fullscreenClicked.connect(self.enter_theater_fullscreen)
        self.library.mini.playPauseClicked.connect(self.controller.toggle_pause)
        self.library.mini.muteClicked.connect(self._toggle_mute)
        self.library.mini.seekRequested.connect(self._seek_to)
        self.library.mini.closeClicked.connect(self._stop_playback)
        self.library.mini.geometryChanged.connect(self._update_overlay_geometry)
        self.stage.doubleClicked.connect(self.toggle_fullscreen)
        self.stage.singleClicked.connect(self._stage_clicked)
        self.top.backClicked.connect(lambda: self.show_library("videos"))
        self.top.menuClicked.connect(self.show_main_menu)
        self.top.folderClicked.connect(self.toggle_drawer)
        self.top.sidebarClicked.connect(lambda: self.toggle_sidebar())
        self.top.pinToggled.connect(self._toggle_on_top)
        self.top.opacityChanged.connect(self._set_opacity)
        self.top.pipClicked.connect(self.toggle_pip)
        self.top.minimizeClicked.connect(self.showMinimized)
        self.top.maximizeClicked.connect(self._toggle_maximized)
        self.top.closeClicked.connect(self.close)
        self.bottom.actionRequested.connect(self._handle_action)
        self.bottom.seekRequested.connect(self._seek_to)
        self.bottom.scrubStarted.connect(self._scrub_started)
        self.bottom.scrubEnded.connect(self._scrub_ended)
        self.bottom.volumeChanged.connect(self._set_volume)
        self.sidebar.closeRequested.connect(lambda: self.toggle_sidebar(False))
        self.sidebar.playMedia.connect(self.play_media)
        self.sidebar.seekRequested.connect(self._seek_to)
        self.sidebar.queueChanged.connect(self._refresh_queues)
        self.sidebar.openBatchSubtitles.connect(self.open_subtitle_batch)
        self.sidebar.statusMessage.connect(self._toast)
        self.drawer.playMedia.connect(self.play_media)
        self.drawer.closeRequested.connect(lambda: self.toggle_drawer(False))
        self.drawer.queueChanged.connect(self._refresh_queues)
        self.drawer.openFilesRequested.connect(self.open_files)
        self.drawer.openFolderRequested.connect(self.open_folder)
        if hasattr(self.drawer, 'openStreamRequested'):
            self.drawer.openStreamRequested.connect(lambda: getattr(self, 'open_url_dialog', getattr(self, '_open_stream', self.open_files))())
        if hasattr(self.drawer, 'newPlaylistRequested'):
            self.drawer.newPlaylistRequested.connect(lambda: getattr(self, '_new_playlist', getattr(self, 'new_playlist', lambda: None))())
        self.resume.resume.connect(self._resume_now)
        self.resume.dismissed.connect(lambda: setattr(self, "_pending_resume", 0.0))

    def _connect_controller(self) -> None:
        c = self.controller
        c.positionChanged.connect(self._on_position)
        c.durationChanged.connect(self._on_duration)
        c.pausedChanged.connect(self._on_paused)
        c.volumeChanged.connect(self._on_volume)
        c.mediaLoaded.connect(self._on_media_loaded)
        c.chaptersChanged.connect(self._on_chapters)
        c.tracksChanged.connect(self._on_tracks_changed)
        c.eofReached.connect(self._on_eof)
        c.error.connect(lambda message: self._toast(message, "!"))
        c.playbackStateChanged.connect(self._on_playback_state)

    def _connect_events(self) -> None:
        self.events.toast.connect(self._toast)
        self.events.osd.connect(self._osd)
        self.events.error.connect(lambda message: self._toast(message, "!"))

    def _connect_indexer(self) -> None:
        if self.indexer is None:
            return
        self.indexer.progress.connect(lambda text: self._toast(text, ""))
        self.indexer.finished.connect(self._index_finished)

    def _connect_mpris(self) -> None:
        if self.mpris is None:
            return
        self.mpris.control.connect(self._mpris_control)
        self.mpris.raise_requested.connect(self._raise_window)
        self.mpris.quit_requested.connect(self.close)

    # ------------------------------------------------------------------
    # Chrome layout and auto-hide
    def _update_overlay_geometry(self) -> None:
        if hasattr(self, 'pip_placeholder') and hasattr(self, 'theater'):
            self.pip_placeholder.setGeometry(self.theater.rect())
        if getattr(self, "_root", None) is None:
            return
        pip_active = (self._pip_active
                      or (self._pip is not None and self._pip.isVisible()))
        width = self._root.width()
        height = self._root.height()
        margin = 0 if self._fullscreen else 10
        bar_width = width - margin * 2
        if self.top.isVisible() or self._controls_visible:
            self.top.setGeometry(margin, margin, bar_width, self.top.height())
        bottom_height = self.bottom.height()
        show_bottom = (self._view == "theater" and not pip_active
                       and (self.bottom.isVisible() or self._controls_visible))
        if show_bottom:
            nav_offset = self.nav.width() if (self._view != "theater" and self.nav.isVisible()) else 0
            self.bottom.setGeometry(margin + nav_offset, height - bottom_height - margin,
                                    max(260, bar_width - nav_offset), bottom_height)
            if not self.bottom.isVisible():
                self.bottom.show()
        else:
            self.bottom.hide()
        panel_top = margin + (self.top.height() + 4 if (self.top.isVisible() or self._controls_visible) else 0)
        panel_bottom = height - margin - (bottom_height + 4 if (self.bottom.isVisible() or self._controls_visible) else 0)
        panel_h = max(200, panel_bottom - panel_top)
        self.sidebar.setGeometry(max(0, width - self.sidebar.width() - margin),
                                 panel_top, self.sidebar.width(), panel_h)
        if self.drawer.isVisible():
            self.drawer.setGeometry(margin, panel_top, self.drawer.width(), panel_h)
        self.resume.move(max(0, (width - self.resume.width()) // 2),
                         max(0, height - bottom_height - self.resume.height() - 26))
        self.perf.move(max(0, width - self.perf.width() - 28), 82)
        if self.toast.isVisible():
            self.toast.move(max(0, (width - self.toast.width()) // 2),
                            max(0, height - 168))
        if self.osd.isVisible():
            self.osd.move(max(0, (width - self.osd.width()) // 2), 64)
        if self._view != "theater" and self.library.mini.isVisible():
            mini = self.library.mini
            if not getattr(mini, "_positioned", False):
                if not mini.restore_saved_position(self._root):
                    mini.move(width - mini.width() - 18,
                              height - mini.height() - 18)
                mini._positioned = True
            else:
                mini._clamp_to_parent(self._root)
            mini.raise_()
        mini = self.library.mini
        if self._view == "theater" and not pip_active:
            self._ensure_theater_surface()
            self.stage.raise_()
        elif (self._view != "theater" and mini.isVisible()
              and mini._has_video_surface and not pip_active):
            video_rect = mini._video_rect().toRect()
            origin = mini.mapTo(self._root, video_rect.topLeft())
            self.stage.setGeometry(origin.x(), origin.y(),
                                   video_rect.width(), video_rect.height())
            self.stage.show()
            self.stage.raise_()
        elif pip_active:
            self.stage.hide()
        else:
            self.stage.hide()
        if mini.isVisible():
            mini.raise_()
        for overlay in (self.top, self.bottom, self.sidebar, self.drawer,
                        self.resume, self.toast, self.osd, self.perf):
            if overlay.isVisible():
                overlay.raise_()

    def _ensure_theater_surface(self) -> None:
        origin = self.stage_placeholder.mapTo(self._root, QPoint(0, 0))
        self.stage.setGeometry(origin.x(), origin.y(),
                               self.stage_placeholder.width(),
                               self.stage_placeholder.height())
        self.stage.show()
        renderer = self.stage._renderer
        if renderer is not None and self.stage._has_video:
            renderer.show()
            renderer.raise_()
            renderer.update()
        self.stage.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_overlay_geometry()

    def _show_controls(self, animate: bool = True) -> None:
        if self._ui_hidden or self._pip_active:
            return
        self._controls_visible = True
        if not self.top.isVisible():
            self.top.show()
        self._animate_bar(self.top, 1.0, animate)
        if self._view == "theater":
            if not self.bottom.isVisible():
                self.bottom.show()
            self._animate_bar(self.bottom, 1.0, animate)
        else:
            self.bottom.hide()
        self.top.raise_()
        self.bottom.raise_()
        self._update_overlay_geometry()
        if self._sidebar_open:
            self.sidebar.raise_()
        if self.drawer.is_open:
            self.drawer.raise_()
        self._reset_idle_timer()

    def _animate_bar(self, bar: QWidget, target: float, animate: bool = True) -> None:
        from PyQt6.QtCore import QEasingCurve, QPropertyAnimation
        from PyQt6.QtWidgets import QGraphicsOpacityEffect
        effect = bar.graphicsEffect()
        if not isinstance(effect, QGraphicsOpacityEffect):
            effect = QGraphicsOpacityEffect(bar)
            effect.setOpacity(1.0)
            bar.setGraphicsEffect(effect)
        previous = self._bar_anims.pop(bar, None)
        if previous is not None:
            previous.stop()
        if not animate or self._screenshot_mode:
            effect.setOpacity(target)
            bar.setVisible(target > 0.01)
            return
        animation = QPropertyAnimation(effect, b"opacity", self)
        animation.setDuration(150)
        animation.setStartValue(effect.opacity())
        animation.setEndValue(target)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        if target <= 0.01:
            animation.finished.connect(lambda b=bar: b.hide())
        self._bar_anims[bar] = animation
        animation.start()

    def _reset_idle_timer(self) -> None:
        if self._screenshot_mode:
            return
        delay = max(400, self.settings.get_int("autohide_delay", 2000))
        self._idle_timer.start(delay)

    def _maybe_hide_controls(self) -> None:
        if (self._screenshot_mode or self._ui_hidden or self._pip_active
                or self._view != "theater"
                or self._menu_open or self._scrubbing or self._sidebar_open
                or self.drawer.is_open):
            self._reset_idle_timer() if self._view == "theater" else None
            return
        hide_paused = self.settings.get_bool("autohide_paused")
        if self.controller.paused and not hide_paused:
            return
        self._controls_visible = False
        self._animate_bar(self.top, 0.0)
        self._animate_bar(self.bottom, 0.0)
        self.bottom._hide_thumb()
        if self._fullscreen:
            self.setCursor(Qt.CursorShape.BlankCursor)

    def _activity(self) -> None:
        if self._ui_hidden:
            return
        if self._fullscreen:
            self.unsetCursor()
        self._show_controls()
        if self.view_page() == "theater":
            self._reset_idle_timer()

    def eventFilter(self, watched, event) -> bool:
        try:
            kind = event.type()
        except Exception:
            return super().eventFilter(watched, event)
        if kind in (QEvent.Type.MouseMove, QEvent.Type.HoverMove):
            try:
                if QApplication.activePopupWidget() is None and self._point_inside(
                        event.globalPosition().toPoint()):
                    self._activity()
            except Exception:
                pass
        elif kind == QEvent.Type.MouseButtonPress:
            try:
                if QApplication.activePopupWidget() is None and self._point_inside(
                        event.globalPosition().toPoint()):
                    self._activity()
            except Exception:
                pass
        elif kind == QEvent.Type.Wheel:
            if isinstance(watched, (QComboBox, QAbstractSpinBox, QSlider)):
                if isinstance(watched, QComboBox) and watched.view().isVisible():
                    return super().eventFilter(watched, event)
                event.ignore()
                parent = watched.parentWidget()
                while parent is not None:
                    if isinstance(parent, QAbstractScrollArea):
                        QApplication.sendEvent(parent, event)
                        if event.isAccepted():
                            break
                    parent = parent.parentWidget()
                return True
        elif kind == QEvent.Type.KeyPress:
            if self._should_handle_key(watched):
                if self._handle_key(event):
                    return True
        return super().eventFilter(watched, event)

    def _point_inside(self, point: QPoint) -> bool:
        return self.isVisible() and self.frameGeometry().contains(point)

    def _should_handle_key(self, watched) -> bool:
        if QApplication.activeModalWidget() is not None:
            return False
        active = QApplication.activeWindow()
        if active is not None and active is not self and not isinstance(active, QMainWindow):
            return False
        widget = QApplication.focusWidget()
        if isinstance(widget, (QLineEdit, QTextEdit, QAbstractSpinBox)):
            # Let text entry keep its keys; only Escape reaches the window.
            return False
        return self.isActiveWindow() or QGuiApplication.platformName() == "offscreen"

    # ------------------------------------------------------------------
    # Navigation
    def view_page(self) -> str:
        if self.stack.currentWidget() is self.theater:
            return "theater"
        if self.stack.currentWidget() is self.library:
            return "library"
        return "home"

    def show_home(self) -> None:
        self._view = "home"
        self._dock_renderer_for_browse()
        self.stack.setCurrentWidget(self.home)
        self.nav.show()
        self.nav.set_active("home")
        self.top.set_theater_mode(False)
        self.home.refresh()
        self._show_controls()
        self._update_overlay_geometry()
        self.settings.set("last_tab", "home")

    def _browse_home_folder(self, path: str) -> None:
        self.show_library("videos")
        self.library.browse_folder(path)

    def show_library(self, kind: str = "videos") -> None:
        if kind == "settings":
            self.open_settings()
            return
        if kind in {"pinned_show", "pinned_playlist"}:
            kind = "videos" if kind == "pinned_show" else "playlists"
        self._view = "library"
        self._dock_renderer_for_browse()
        self.library.set_kind(kind)
        self.stack.setCurrentWidget(self.library)
        self.nav.show()
        self.nav.set_active(kind if kind in {"home", "videos", "music", "network",
                                             "playlists", "recent"} else "videos")
        self.top.set_theater_mode(False)
        if kind == "playlists":
            self.hub.playlists.set_active(int(self.hub.playlists.active_tab()["id"])) if \
                self.hub.playlists.active_tab() else None
        self._show_controls()
        self._update_overlay_geometry()
        self.settings.set("last_tab", kind)

    def show_theater(self) -> None:
        if self._pip is not None and self._pip.isVisible():
            self._pip.hide()
            self.pip_placeholder.hide()
        if self._pip_active:
            self._set_pip_active(False)
        self.stage.restore_renderer()
        self.library.mini.set_video_surface(False)
        self.library.mini.hide()
        self._view = "theater"
        self.stack.setCurrentWidget(self.theater)
        self.nav.hide()
        self.top.set_theater_mode(True)
        self._show_controls()
        self._update_overlay_geometry()
        self._ensure_theater_surface()
        self.stage.setFocus(Qt.FocusReason.OtherFocusReason)

    def enter_theater_fullscreen(self) -> None:
        if self._pip is not None and self._pip.isVisible():
            self._pip.close()
        self.pip_placeholder.hide()
        self.show_theater()
        self.toggle_fullscreen(True)

    def _dock_renderer_for_browse(self) -> None:
        if not self._media or (self._pip is not None and self._pip.isVisible()):
            return
        is_audio = self._is_audio_only_media()
        renderer = getattr(self.stage, "_renderer", None)
        if is_audio or renderer is None:
            self.library.mini.set_video_surface(False)
        else:
            self.library.mini.set_video_surface(True)
        self.library.mini.show()
        self.library.mini.raise_()
        self.stage.update()

    def _first_local_video(self):
        for row in self.hub.media.with_progress("video", 500):
            path = str(row["path"] or "")
            if path and Path(path).is_file():
                return row
        return None

    def _is_audio_only_media(self) -> bool:
        if self._media.get("kind") == "audio":
            return True
        if not self.controller.is_real or self.controller.mpv is None:
            return False
        try:
            loaded_path = str(self.controller.mpv.path or "")
            current_path = str(self._media.get("path") or "")
            if loaded_path and current_path and loaded_path != current_path:
                return False
            tracks = self.controller.mpv.track_list or []
        except Exception as exc:
            log.debug("Could not inspect media tracks: %s", exc)
            return False
        return bool(tracks) and not any(track.get("type") == "video"
                                        for track in tracks)

    def _library_add(self, kind: str) -> None:
        if kind == "network":
            self.open_network()
        elif kind == "playlists":
            self._new_playlist()
        else:
            self.open_files()

    def _library_action(self, action: str, row: dict) -> None:
        if action == "open_network":
            self.open_network()
        elif action == "convert":
            if row:
                ConvertDialog(row, self).exec()
            else:
                self.open_convert()
        elif action in ("subtitles", "audio"):
            self._handle_action(action)
        elif action == "properties":
            self._show_properties(row)

    def _show_properties(self, media: dict | None = None) -> None:
        selected = dict(media or self._media or {})
        media_id = int(selected.get("id") or 0)
        if media_id:
            row = self.hub.media.get(media_id)
            if row:
                selected = dict(row)
        if not selected.get("path"):
            self._toast("Select or play a library item to view its properties", "!")
            return
        dialog = PropertiesMetadataDialog(self.hub, selected, self)
        dialog.saved.connect(self._properties_saved)
        dialog.exec()

    def _properties_saved(self, media_id: int, _metadata: dict) -> None:
        row = self.hub.media.get(media_id)
        if row is None:
            return
        self.library.refresh()
        self.home.refresh()
        if media_id == self._media_id:
            self._media = dict(row)
            self._apply_media_to_shell()
        self._toast("Metadata saved", "✓")

    def _navigate(self, key: str) -> None:
        if key == "home":
            self.show_home()
        elif key == "settings":
            self.open_settings()
        elif key == "playlists":
            self.show_library("playlists")
            self.sidebar.set_active_playlist()
        else:
            self.show_library(key)

    def _search_library(self, text: str) -> None:
        self.show_library("videos")
        self.library.search.setText(text)
        self.library.refresh()

    # ------------------------------------------------------------------
    # Media transport
    def play_media(self, media, offer_resume: bool = False,
                   play_from_beginning: bool = False) -> None:
        if not media:
            row = self._first_local_video()
            if row is None:
                return
            media = dict(row)
        if isinstance(media, int):
            row = self.hub.media.get(media)
            if not row:
                return
            media = dict(row)
        media = dict(media)
        media_id = int(media.get("id") or 0)
        if not media_id:
            path = str(media.get("path") or "")
            if not path:
                return
            media_id = self.hub.media.get_or_create(path, **media)
            media["id"] = media_id
        if media_id == self._media_id:
            self.controller.toggle_pause()
            return
        self._save_progress(force=True)
        resume = 0.0
        if not play_from_beginning and self.settings.get_bool("resume_enabled"):
            resume = self.hub.watch.resume_position(media_id)
        self._pending_resume = 0.0
        self._media = media
        self._media_id = media_id
        self.stage.set_media(media, has_video=not self._is_audio_only_media())
        self.show_theater()
        QApplication.processEvents()
        self.controller.load_media(media, autoplay=True, start_at=resume)
        self._ensure_in_queue(media_id)
        self._apply_media_to_shell()
        self.resume.hide()
        if self.sidebar.isVisible():
            self.sidebar.refresh_all()
        if self._pip is not None and self._pip.isVisible():
            self._pip.set_media(media)

    def _apply_media_to_shell(self) -> None:
        media = self._media or {}
        self.stage.set_media(media, has_video=not self._is_audio_only_media())
        self.top.set_media(str(media.get("title") or "Nothing playing"),
                           str(media.get("series") or ""),
                           media.get("season"), media.get("episode"))
        self.bottom.set_media(media, audio_only=self._is_audio_only_media())
        self.bottom.set_duration(self.controller.duration)
        self.bottom.set_position(self.controller.position)
        self.bottom.set_chapters(self.controller.chapters)
        self.sidebar.set_media(media)
        self.drawer.set_media(media)
        self.library.set_now_playing(media, self.controller.position,
                                     self.controller.duration, self.controller.paused,
                                     self.controller.muted)
        if self.mpris is not None:
            self.mpris.update(media=media, position=self.controller.position,
                              paused=self.controller.paused, volume=self.controller.volume)
        self._refresh_drawer_series()
        self._update_bookmarks()

    def _refresh_drawer_series(self) -> None:
        series = str((self._media or {}).get("series") or "Library")
        self.drawer.refresh()

    def _stage_clicked(self) -> None:
        if self.settings.get_bool("single_click_play"):
            self.controller.toggle_pause()

    def _ensure_in_queue(self, media_id: int) -> None:
        row = self.hub.db.one("SELECT id FROM queue WHERE media_id=? LIMIT 1", (media_id,))
        if not row:
            self.hub.queue.add(media_id)

    def _seek_to(self, seconds: float) -> None:
        self.controller.seek(max(0.0, float(seconds)))
        self._save_progress(force=True)

    def _seek_relative(self, seconds: float) -> None:
        self.controller.seek(seconds, relative=True)
        self._save_progress(force=True)

    def _scrub_started(self) -> None:
        self._scrubbing = True
        self._show_controls()

    def _scrub_ended(self) -> None:
        self._scrubbing = False
        self._save_progress(force=True)
        self._reset_idle_timer()

    def _set_volume(self, value: int) -> None:
        self._setting_volume = True
        self.controller.set_volume(value)
        if value > 0 and self.controller.muted:
            self.controller.set_muted(False)
        self._setting_volume = False
        self.bottom.volume.setValue(self.controller.volume)
        self._volume_save_timer.start()

    def _toggle_mute(self) -> None:
        self.controller.set_muted(not self.controller.muted)
        self.settings.set("muted", 1 if self.controller.muted else 0)
        self.bottom.volume.blockSignals(True)
        self.bottom.set_volume(self.controller.volume, self.controller.muted)
        self.bottom.volume.blockSignals(False)
        self.library.set_now_playing(
            self._media, self.controller.position, self.controller.duration,
            self.controller.paused, self.controller.muted)
        if self._pip is not None:
            self._pip.set_muted(self.controller.muted)

    def _stop_playback(self) -> None:
        self._save_progress(force=True)
        if self._pip is not None and self._pip.isVisible():
            self._pip.hide()
        if self._pip_active:
            self._set_pip_active(False)
        self.pip_placeholder.hide()
        self._media = {}
        self._media_id = 0
        self._pending_resume = 0.0
        self.stage.restore_renderer()
        self.stage.set_media({})
        self.controller.stop()
        self.library.set_now_playing({}, 0.0, 0.0, True)
        self.resume.hide()
        self._apply_media_to_shell()
        self._update_overlay_geometry()

    def _resume_now(self) -> None:
        if self._pending_resume > 0:
            self.controller.seek(self._pending_resume)
            self._osd(f"Resumed at {clock(self._pending_resume)}", "▶")
            self._pending_resume = 0.0
        self.controller.play()

    def _next_media(self) -> None:
        next_id = self.hub.queue.next_media_id(self._media_id or None)
        row = self.hub.media.get(next_id) if next_id else None
        if row is None:
            self._toast("End of queue", "→")
            return
        self.play_media(dict(row), offer_resume=False)

    def _previous_media(self) -> None:
        if self.controller.position > 5:
            self._seek_to(0)
            return
        items = [dict(r) for r in self.hub.queue.items()]
        if not items:
            self._seek_to(0)
            return
        ids = [int(r["id"]) for r in items]
        try:
            index = ids.index(self._media_id)
        except ValueError:
            index = 0
        previous = ids[index - 1] if index > 0 else ids[-1]
        row = self.hub.media.get(previous)
        if row:
            self.play_media(dict(row), offer_resume=False)

    def _cycle_repeat(self) -> None:
        modes = ["off", "all", "one"]
        current = self.settings.get("repeat_mode", "off")
        mode = modes[(modes.index(current) + 1) % len(modes)] if current in modes else "off"
        self.settings.set("repeat_mode", mode)
        self._osd({"off": "Repeat: Off", "all": "Repeat: All", "one": "Repeat: One"}[mode], "L")

    def _toggle_shuffle(self) -> None:
        value = not self.settings.get_bool("shuffle")
        self.settings.set("shuffle", 1 if value else 0)
        self._osd(f"Shuffle: {'On' if value else 'Off'}", "S")

    def _on_eof(self) -> None:
        mode = self.settings.get("repeat_mode", "off")
        if mode == "one":
            self.controller.seek(0)
            self.controller.play()
            return
        if mode == "all":
            self._play_random_or_next(wrap=True)
            return
        items = self.hub.queue.items()
        if len(items) > 1:
            self._next_media()
            return
        self.controller.stop()
        after = self.settings.get("after_playback", "Nothing")
        if after == "Quit AR Player":
            QTimer.singleShot(400, self.close)
        elif after == "Close player":
            QTimer.singleShot(400, self.show_home)
        elif after == "Sleep":
            self._osd("Sleep after playback", "Z")

    def _play_random_or_next(self, wrap: bool = False) -> None:
        items = [dict(r) for r in self.hub.queue.items()]
        if not items:
            self._next_media()
            return
        if self.settings.get_bool("shuffle"):
            choice = random.choice(items)
            self.play_media(choice, offer_resume=False)
            return
        next_id = self.hub.queue.next_media_id(self._media_id or None)
        row = self.hub.media.get(next_id) if next_id else None
        if row is None and wrap:
            row = self.hub.media.get(int(items[0]["id"]))
        if row:
            self.play_media(dict(row), offer_resume=False)

    def _periodic_flush(self) -> None:
        if self._media_id:
            self._save_progress(force=False)

    def _save_progress(self, force: bool = False) -> None:
        media_id = self._media_id
        if not media_id:
            return
        position = float(self.controller.position or 0)
        duration = float(self.controller.duration or
                         (self._media or {}).get("duration_sec") or 0)
        if not force and position < 5:
            return
        try:
            self.hub.watch.save(media_id, position, duration)
            if duration > 0:
                self.hub.playlists.update_progress(media_id, position, position / duration)
                self.library.update_media_progress(media_id, position, duration)
        except Exception as exc:
            log.warning("Could not save playback progress for media %s: %s", media_id, exc)

    def _on_position(self, position: float) -> None:
        if not self._pip_active:
            self.bottom.set_position(position)
        if self.mpris is not None:
            self.mpris.update(position=position)
        if self._pip_active:
            return
        now = time.time()
        if now - self._last_mini_update > 0.75:
            self._last_mini_update = now
            self.library.set_now_playing(self._media, position, self.controller.duration,
                                         self.controller.paused, self.controller.muted)
            self.library.update_media_progress(self._media_id, position,
                                               self.controller.duration or
                                               float((self._media or {}).get("duration_sec") or 0))
        self.sidebar.update_position(position)

    def _on_duration(self, duration: float) -> None:
        if self._pip_active:
            return
        self.bottom.set_duration(duration)
        self.library.set_now_playing(self._media, self.controller.position, duration,
                                     self.controller.paused, self.controller.muted)

    def _on_paused(self, paused: bool) -> None:
        self._save_progress(force=True)
        if self._pip_active:
            if self._pip is not None:
                self._pip.set_playing(paused)
            return
        self.bottom.set_playback(paused, self.controller.speed)
        self.library.set_now_playing(self._media, self.controller.position,
                                     self.controller.duration, paused, self.controller.muted)
        self._show_controls()
        if paused:
            self._idle_timer.stop()
        if self._pip is not None:
            self._pip.set_playing(paused)

    def _on_volume(self, volume: int) -> None:
        if not self._pip_active:
            self.bottom.volume.blockSignals(True)
            self.bottom.set_volume(volume, self.controller.muted)
            self.bottom.volume.blockSignals(False)
        if not self._setting_volume:
            self._volume_save_timer.start()
        if self.mpris is not None:
            self.mpris.update(volume=volume)

    def _on_media_loaded(self, media: dict) -> None:
        self._media = dict(media or {})
        self._media_id = int(self._media.get("id") or 0)
        self._apply_media_to_shell()

    def _on_chapters(self, chapters: list) -> None:
        if not self._pip_active:
            self.bottom.set_chapters(chapters)
            self.sidebar.refresh_chapters()

    def _on_tracks_changed(self, _tracks) -> None:
        self._refresh_studio()
        audio_only = self._is_audio_only_media()
        self.stage.set_media(self._media, has_video=not audio_only)
        if not self._pip_active:
            self.bottom.set_media(self._media, audio_only=audio_only)
        if self._view != "theater":
            self._dock_renderer_for_browse()

    def _on_playback_state(self, state: str) -> None:
        if self.mpris is not None:
            self.mpris.update(paused=state != "playing")

    def _refresh_studio(self) -> None:
        self.sidebar.refresh_all()

    # ------------------------------------------------------------------
    # Hotkeys and actions
    def _load_hotkeys(self) -> None:
        self._hotkeys = {**default_map(), **self.hub.settings.hotkeys()}

    def _handle_key(self, event) -> bool:
        sequence = QKeySequence(event.keyCombination()).toString(
            QKeySequence.SequenceFormat.PortableText)
        if not sequence:
            return False
        if sequence == "Esc" and self._fullscreen:
            self.toggle_fullscreen(False)
            return True
        action = match_action(self._hotkeys, event)
        if action is None:
            return False
        if action == "copy_frame" and not self._media:
            action = "open_capture"
        if action == "frame_next" and not self.controller.paused:
            return False
        self._handle_action(action)
        return True

    def _collect_tracks(self, mpv_type: str, fallback: list[dict],
                        default_prefix: str) -> list[dict]:
        tracks = []
        if self.controller.is_real and self.controller.mpv is not None:
            try:
                raw_tracks = self.controller.mpv.track_list or []
                for tr in raw_tracks:
                    if tr.get("type") == mpv_type:
                        tid = int(tr.get("id") or 0)
                        lang = tr.get("lang") or ""
                        title = tr.get("title") or ""
                        codec = tr.get("codec") or ""
                        parts = [f"Track {tid}"]
                        if title:
                            parts.append(title)
                        if lang:
                            parts.append(f"[{lang}]")
                        if codec:
                            parts.append(f"({codec})")
                        tracks.append({
                            "id": tid,
                            "label": " - ".join(parts),
                            "selected": bool(tr.get("selected")),
                        })
            except Exception:
                pass
        if not tracks:
            for tr in fallback:
                tracks.append({
                    "id": int(tr.get("id") or 1),
                    "label": str(tr.get("title") or f"{default_prefix} {tr.get('id', 1)}"),
                    "selected": bool(tr.get("selected")),
                })
        return tracks

    def _show_audio_menu(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(QApplication.instance().styleSheet())
        tracks = self._collect_tracks("audio", self.controller.audio_tracks, "Track")

        hdr = menu.addAction("Audio Tracks")
        hdr.setEnabled(False)
        for tr in tracks:
            act = menu.addAction(tr["label"])
            act.setCheckable(True)
            act.setChecked(tr["selected"])
            act.triggered.connect(
                lambda checked=False, tid=tr["id"], lbl=tr["label"]: (
                    self.controller.set_audio_track(tid),
                    self._osd(f"Audio: {lbl}", "A"),
                )
            )
        mute_act = menu.addAction("Mute Audio")
        mute_act.setCheckable(True)
        mute_act.setChecked(bool(self.controller.muted))
        mute_act.triggered.connect(
            lambda checked=False: (
                self.controller.set_muted(not self.controller.muted),
                self._osd("Muted" if self.controller.muted else "Unmuted", "M"),
            )
        )

        devices = self.controller.audio_devices_list()
        if devices:
            menu.addSeparator()
            dev_menu = menu.addMenu("Audio Output Device")
            dev_menu.setStyleSheet(QApplication.instance().styleSheet())
            current_dev = ""
            if self.controller.is_real and self.controller.mpv is not None:
                try:
                    current_dev = str(self.controller.mpv.audio_device or "")
                except Exception:
                    pass
            for dev in devices[:15]:
                name = str(dev.get("name") or "")
                desc = str(dev.get("description") or name)
                d_act = dev_menu.addAction(desc)
                d_act.setCheckable(True)
                d_act.setChecked(name == current_dev)
                d_act.triggered.connect(
                    lambda checked=False, n=name, d=desc: (
                        self.controller.set_audio_device(n),
                        self._osd(f"Output: {d}", ""),
                    )
                )

        menu.addSeparator()
        eq_act = menu.addAction("Audio Equalizer && Studio...")
        eq_act.triggered.connect(lambda: self.toggle_sidebar(True, 3))
        translate_widget_tree(menu, self.translator)
        exec_anchored_menu(menu, self.bottom.audio_btn)

    def _show_subtitles_menu(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(QApplication.instance().styleSheet())
        tracks = self._collect_tracks("sub", self.controller.subtitle_tracks, "Subtitle")

        hdr = menu.addAction("Subtitle Tracks")
        hdr.setEnabled(False)
        off_act = menu.addAction("Off")
        off_act.setCheckable(True)
        off_act.setChecked(not any(tr["selected"] for tr in tracks))
        off_act.triggered.connect(
            lambda checked=False: (
                self.controller.set_subtitle_track(0),
                self._osd("Subtitles: Off", "F7"),
            )
        )
        for tr in tracks:
            act = menu.addAction(tr["label"])
            act.setCheckable(True)
            act.setChecked(tr["selected"])
            act.triggered.connect(
                lambda checked=False, tid=tr["id"], lbl=tr["label"]: (
                    self.controller.set_subtitle_track(tid),
                    self._osd(f"Subtitle: {lbl}", "F7"),
                )
            )
        sec_act = menu.addAction("Secondary Subtitle Track")
        sec_act.setCheckable(True)
        sec_act.setChecked(bool(self.controller.secondary_sub))
        sec_act.triggered.connect(
            lambda checked=False: (
                self.controller.set_secondary_subtitle(not self.controller.secondary_sub),
                self._osd(
                    "Secondary subtitles: On" if self.controller.secondary_sub else "Secondary subtitles: Off",
                    "",
                ),
            )
        )

        menu.addSeparator()
        load_act = menu.addAction("Load Subtitle File…")
        load_act.triggered.connect(self._load_subtitle_dialog)
        batch_act = menu.addAction("Batch Subtitle Pairing…")
        batch_act.triggered.connect(self.open_subtitle_batch)

        menu.addSeparator()
        studio_act = menu.addAction("Subtitle Studio && Sync...")
        studio_act.triggered.connect(lambda: self.toggle_sidebar(True, 2))
        translate_widget_tree(menu, self.translator)
        exec_anchored_menu(menu, self.bottom.subtitles_button)

    def _load_subtitle_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open subtitle", str(Path.home()),
            "Subtitles (*.srt *.ass *.ssa *.vtt);;All files (*)")
        if not path:
            return
        if self.controller.is_real and self.controller.mpv is not None:
            try:
                self.controller.mpv.sub_add(path)
            except Exception:
                pass
        self.sidebar.load_subtitle_file(path)
        if self._media_id:
            self._attach_subtitle(path)
        else:
            self._toast(f"Loaded subtitle · {Path(path).name}", "J")

    def _handle_action(self, action: str, context=None) -> None:
        key = self._key_for(action)
        if action in ("audio", "audio_tracks", "cycle_audio"):
            self._show_audio_menu()
            return
        if action == "play_pause":
            if not self._media:
                self.play_media(None)
            else:
                self.controller.toggle_pause()
                self._osd("Paused" if self.controller.paused else "Playing", key)
        elif action in ("next", "next_file"):
            self._next_media()
            self._osd("Next", key)
        elif action in ("prev", "prev_file"):
            self._previous_media()
            self._osd("Previous", key)
        elif action == "stop":
            self._stop_playback()
        elif action == "seek_forward":
            self._seek_relative(5)
            self._osd("Seek +5 s", key)
        elif action == "seek_back":
            self._seek_relative(-5)
            self._osd("Seek −5 s", key)
        elif action == "seek_forward_long":
            self._seek_relative(30)
            self._osd("Seek +30 s", key)
        elif action == "seek_back_long":
            self._seek_relative(-30)
            self._osd("Seek −30 s", key)
        elif action in ("seek_back10", "seek_forward15"):
            amount = -10 if action.endswith("10") else 15
            self._seek_relative(amount)
            self._osd(f"Seek {amount:+d} s", "↔")
        elif action == "chapter_next":
            self.controller.next_chapter()
            self._osd("Next chapter", key)
        elif action == "chapter_prev":
            self.controller.previous_chapter()
            self._osd("Previous chapter", key)
        elif action == "volume_up":
            self._set_volume(min(200, self.controller.volume + 5))
            self._osd(f"Volume {self.controller.volume}%", key)
        elif action == "volume_down":
            self._set_volume(max(0, self.controller.volume - 5))
            self._osd(f"Volume {self.controller.volume}%", key)
        elif action == "mute":
            self._toggle_mute()
            self._osd("Muted" if self.controller.muted else "Unmuted", key)
        elif action in ("speed_up", "speed_inc"):
            self.controller.set_speed(min(4.0, self.controller.speed + 0.1))
            self._on_speed()
        elif action in ("speed_down", "speed_dec"):
            self.controller.set_speed(max(0.25, self.controller.speed - 0.1))
            self._on_speed()
        elif action == "speed_reset":
            self.controller.set_speed(1.0)
            self._on_speed()
        elif action == "speed":
            self._show_speed_menu()
        elif action == "fullscreen":
            self.toggle_fullscreen()
        elif action == "exit_fullscreen":
            if self._fullscreen:
                self.toggle_fullscreen(False)
            elif self.drawer.is_open:
                self.toggle_drawer(False)
            elif self._sidebar_open:
                self.toggle_sidebar(False)
            elif self._ui_hidden:
                self._set_ui_hidden(False)
        elif action in ("open_file",):
            self.open_files()
        elif action == "open_folder":
            self.open_folder()
        elif action == "open_network":
            self.open_network()
        elif action == "open_capture":
            self.open_capture()
        elif action == "convert":
            self.open_convert()
        elif action == "settings":
            self.open_settings()
        elif action == "sidebar":
            self.toggle_sidebar()
        elif action == "drawer":
            self.toggle_drawer()
        elif action == "subtitles":
            self._show_subtitles_menu()
        elif action == "audio_menu":
            self.toggle_sidebar(True, tab=3)
        elif action == "subtitle_menu":
            self.toggle_sidebar(True, tab=2)
        elif action == "chapters":
            self.toggle_sidebar(True, tab=1)
        elif action == "playlist":
            self.show_library("playlists")
        elif action == "bookmark_add" or action == "bookmark_add_alt":
            self.add_bookmark()
        elif action == "bookmarks_show" or action == "favorite":
            self.toggle_sidebar(True, tab=1)
        elif action == "ab_start":
            self._set_ab_start()
        elif action == "ab_end":
            self._set_ab_end()
        elif action == "ab_clear":
            self._clear_ab()
        elif action == "loop":
            self._cycle_repeat()
        elif action == "shuffle":
            self._toggle_shuffle()
        elif action == "performance_osd":
            self.perf.toggle(self.controller.state())
        elif action == "goto_time":
            dialog = GoToTimeDialog(self.controller.position, self.controller.duration, self)
            if dialog.exec():
                self._seek_to(dialog.value())
                self._osd(f"Jump to {clock(dialog.value())}", "G")
        elif action == "screenshot":
            self._capture_frame()
        elif action == "copy_frame":
            self._copy_frame()
        elif action == "record":
            self._toggle_recording()
        elif action == "pip":
            self.toggle_pip()
        elif action == "hdr":
            self._cycle_hdr()
        elif action == "zoom":
            self._osd("Zoom is controlled with Alt + wheel", key)
        elif action == "replay":
            self.controller.seek(0)
            self.controller.play()
            self._osd("Replay", key)
        elif action == "home":
            self.show_home()
        elif action == "properties":
            self._show_properties()
        elif action == "thumbnail":
            enabled = not self.settings.get_bool("hover_thumbnails", True)
            self.settings.set("hover_thumbnails", 1 if enabled else 0)
            self._osd(f"Hover thumbnails: {'On' if enabled else 'Off'}", key)
        elif action == "visualizer":
            modes = ["Disabled", "Spectrometer", "Scope", "Spectrum", "Waveform"]
            current = self.settings.get("visualizer", "Spectrometer")
            position = modes.index(current) if current in modes else 1
            value = modes[(position + 1) % len(modes)]
            self.settings.set("visualizer", value)
            self._osd(f"Visualization: {value}", key)
        elif action == "hide_ui":
            self._set_ui_hidden(not self._ui_hidden)
        elif action == "undo":
            self.controller.previous_chapter()
            self._osd("Previous chapter", key)
        elif action == "paste_url":
            self._paste_url()
        elif action == "next_episode":
            self._next_episode()
        elif action == "scene_explorer":
            self._osd("Scene Explorer is available in the Studio sidebar", key)
        elif action == "frame_next":
            self.controller.step_frame(1)
            self._osd("Next frame", key)
        elif action == "frame_prev":
            self.controller.step_frame(-1)
            self._osd("Previous frame", key)
        elif action == "settings_alt":
            self.open_settings()
        elif action == "hotkeys":
            self.open_hotkeys()
        elif action == "customize":
            self.open_toolbar_customizer()
        elif action == "theme_picker":
            self.open_theme_picker()
        elif action == "about":
            self._show_about()
        elif action == "seek_back15":
            self.controller.seek_relative(-15)
        elif action == "seek_forward15":
            self.controller.seek_relative(15)
        elif action == "seek_back10":
            self.controller.seek_relative(-10)
        elif action == "quit":
            self.request_quit()
        elif action in ("zoom_in", "zoom_out"):
            self._osd("Zoom is controlled with Alt + wheel", key)
        elif action in ("pitch_up", "pitch_down"):
            self._osd("Audio pitch is not exposed by the preview engine", key)
        elif action == "reset":
            self.controller.set_speed(1.0)
            self.controller.apply_video_adjustments(
                {"hue": 0, "brightness": 0, "contrast": 0, "saturation": 0,
                 "gamma": 0, "sharpen": 0})
            self._on_speed()
            self._osd("Reset speed, zoom and tuning", key)
        elif action == "rename":
            self._osd("Rename is available from the media properties", key)
        elif action in ("repeat",):
            self._cycle_repeat()
        elif action == "shuffle":
            self._toggle_shuffle()

    def _key_for(self, action: str) -> str:
        for name, sequence in self._hotkeys.items():
            if name == action:
                return sequence
        return ""

    def _on_speed(self) -> None:
        self.bottom.set_playback(self.controller.paused, self.controller.speed)
        self._osd(f"Speed: {self.controller.speed:.2f}×", "C/X")
        if self.mpris is not None:
            self.mpris.update(rate=self.controller.speed)

    def _show_speed_menu(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(QApplication.instance().styleSheet())
        for speed in (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0, 4.0):
            action = menu.addAction(f"{speed:.2f}×")
            action.setCheckable(True)
            action.setChecked(abs(self.controller.speed - speed) < 0.01)
            action.triggered.connect(
                lambda checked=False, s=speed: (self.controller.set_speed(s), self._on_speed()))
        translate_widget_tree(menu, self.translator)
        exec_anchored_menu(menu, self.bottom.speed_button)

    def _set_ab_start(self) -> None:
        self._ab_start = self.controller.position
        self.settings.set("ab_start", self.controller.position)
        self._osd(f"A-B start · {clock(self._ab_start)}", "[")

    def _set_ab_end(self) -> None:
        start = float(self.settings.get_float("ab_start", 0.0))
        if start <= 0:
            self._osd("Set A-B start first", "]")
            return
        self._ab_end = self.controller.position
        self.settings.set("ab_end", self._ab_end)
        self._osd(f"A-B {clock(start)} → {clock(self._ab_end)}", "]")

    def _clear_ab(self) -> None:
        self.settings.set("ab_start", 0)
        self.settings.set("ab_end", 0)
        self._osd("A-B repeat cleared", "\\")

    def _cycle_hdr(self) -> None:
        modes = ["Auto", "Off", "HDR10", "HDR10+", "Dolby Vision", "HLG"]
        current = self.settings.get("hdr_mode", "Auto")
        value = modes[(modes.index(current) + 1) % len(modes)] if current in modes else "Auto"
        self.settings.set("hdr_mode", value)
        self.controller.apply_quality(
            self.settings.get("performance_preset", "High Quality (gpu-hq)"),
            self.settings.get_bool("deband", True),
            self.settings.get_bool("interpolation"), value)
        self._osd(f"HDR tone mapping: {value}", "HDR")

    def _capture_frame(self) -> None:
        directory = self.settings.get("screenshot_dir") or None
        path = save_screenshot(self.controller, directory, self.stage)
        if path:
            self._osd(f"Screenshot saved · {Path(path).name}", "Ctrl+E")
        else:
            self._toast("Could not save a screenshot", "!")

    def _copy_frame(self) -> None:
        if copy_frame(self.controller, self.stage):
            self._osd("Frame copied to clipboard", "Ctrl+C")
        else:
            self._toast("Nothing to copy yet", "!")

    def _toggle_recording(self) -> None:
        if self.recorder.active:
            self.recorder.stop(self.controller)
            return
        directory = self.settings.get("recording_dir") or None
        target = self.recorder.start(self.controller, directory)
        if target:
            self._osd(f"Recording · {Path(target).name}", "Alt+C")
            self.bottom.set_subtitles_active(False)
        else:
            self._toast("Could not start the clip recorder", "!")

    def _record_finished(self, path: str) -> None:
        self._toast(f"Clip saved · {Path(path).name}", "■")

    def _paste_url(self) -> None:
        text = QApplication.clipboard().text().strip()
        if not text.startswith(("http://", "https://")):
            self._toast("Clipboard does not contain a URL", "!")
            return
        self._open_network_url(text)

    def _next_episode(self) -> None:
        series = (self._media or {}).get("series")
        if not series:
            self._next_media()
            return
        season = self._media.get("season")
        episode = self._media.get("episode")
        rows = self.hub.media.series_episodes(str(series), 300)
        for row in rows:
            if row["season"] == season and row["episode"] is not None and episode is not None \
                    and int(row["episode"]) > int(episode):
                self.play_media(dict(row), offer_resume=False)
                return
        self._next_media()

    def _set_ui_hidden(self, hidden: bool) -> None:
        self._ui_hidden = hidden
        if hidden:
            self._osd("UI hidden — Ctrl+\\ to show", "Ctrl+\\")
            self._animate_bar(self.top, 0.0)
            self._animate_bar(self.bottom, 0.0)
            self.nav.hide()
            self.sidebar.hide()
            self._sidebar_open = False
            if self._fullscreen:
                self.setCursor(Qt.CursorShape.BlankCursor)
        else:
            self._show_controls()
            self.nav.show()
            self.unsetCursor()
            self._osd("Interface restored", "Ctrl+\\")

    # ------------------------------------------------------------------
    # Menus
    def _menu_action(self, menu: QMenu, text: str, action: str,
                     shortcut: str = "") -> QAction:
        translated = self.translator.t(text, text)
        label = f"{translated}\t{shortcut}" if shortcut else translated
        item = menu.addAction(label)
        item.triggered.connect(lambda checked=False, a=action: self._handle_action(a))
        return item

    def _submenu(self, menu: QMenu, title: str) -> QMenu:
        child = menu.addMenu(self.translator.t(title, title))
        return child

    def show_main_menu(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(QApplication.instance().styleSheet())
        menu.aboutToHide.connect(lambda: setattr(self, "_menu_open", False))
        self._menu_open = True
        self._show_controls()
        self._menu_action(menu, "Open File(s)", "open_file", "Ctrl+O")
        self._menu_action(menu, "Open Folder", "open_folder", "Ctrl+F")
        self._menu_action(menu, "Open Network Stream", "open_network", "Ctrl+N")
        disc_act = menu.addAction("Open Disc\tCtrl+D")
        disc_act.triggered.connect(lambda: self._toast("No optical disc drive detected", "D"))
        self._menu_action(menu, "Open Capture Device", "open_capture", "Ctrl+C")
        self._menu_action(menu, "Convert…", "convert", "Ctrl+R")
        properties = self._menu_action(menu, "Properties & Metadata", "properties")
        properties.setEnabled(bool(self._media))
        recent = self._submenu(menu, "Open Recent")
        rows = self.hub.watch.history(8)
        if rows:
            for row in rows:
                title = str(row["title"])
                if row["series"]:
                    title = f"{row['series']} · {title}"
                act = recent.addAction(title)
                act.triggered.connect(
                    lambda checked=False, m=dict(row): self.play_media(m, offer_resume=False))
        else:
            recent.addAction("Nothing watched yet").setEnabled(False)
        profiles = self._submenu(menu, "Profile")
        for profile in self.hub.settings.profiles():
            act = profiles.addAction(str(profile["name"]))
            act.triggered.connect(
                lambda checked=False, name=str(profile["name"]): self._apply_profile(name))
        menu.addSeparator()
        self._menu_action(menu, "Keyboard Shortcuts", "hotkeys")
        self._menu_action(menu, "Theme & Color…", "theme_picker")
        self._menu_action(menu, "Customize Player", "customize")
        self._menu_action(menu, "Settings", "settings", "Ctrl+P")
        self._menu_action(menu, "About AR Player", "about")
        menu.addSeparator()
        self._menu_action(menu, "Exit", "quit")
        translate_widget_tree(menu, self.translator)
        exec_anchored_menu(menu, self.top.menu_button,
                           QPoint(0, self.top.menu_button.height() + 4))

    def show_context_menu(self, global_pos: QPoint) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(QApplication.instance().styleSheet())
        menu.aboutToHide.connect(lambda: setattr(self, "_menu_open", False))
        self._menu_open = True
        self._show_controls()

        open_media = self._submenu(menu, "Open Media")
        for text, action, shortcut in (("Open File(s)", "open_file", "Ctrl+O"),
                                       ("Open Folder", "open_folder", "Ctrl+F"),
                                       ("Network Stream", "open_network", "Ctrl+N"),
                                       ("Capture Device", "open_capture", "Ctrl+C")):
            self._menu_action(open_media, text, action, shortcut)

        playback = self._submenu(menu, "Playback")
        self._menu_action(playback, "Play / Pause", "play_pause", "Space")
        self._menu_action(playback, "Stop", "stop")
        self._menu_action(playback, "Previous", "prev", "Ctrl+←")
        self._menu_action(playback, "Next", "next", "Ctrl+→")
        playback.addSeparator()
        self._menu_action(playback, "Back 5 s", "seek_back", "←")
        self._menu_action(playback, "Forward 5 s", "seek_forward", "→")
        speed_menu = self._submenu(playback, "Speed")
        for speed in (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0):
            act = speed_menu.addAction(f"{speed:.2f}×")
            act.triggered.connect(
                lambda checked=False, s=speed: (self.controller.set_speed(s), self._on_speed()))
        self._menu_action(playback, "Repeat", "repeat", "L")
        self._menu_action(playback, "A-B Repeat start", "ab_start", "[")
        self._menu_action(playback, "A-B Repeat end", "ab_end", "]")

        video = self._submenu(menu, "Video")
        self._menu_action(video, "Fullscreen", "fullscreen", "Enter")
        self._menu_action(video, "Picture in Picture", "pip")
        self._menu_action(video, "HDR tone mapping", "hdr")
        self._menu_action(video, "Zoom / pan", "zoom")
        self._menu_action(video, "Save screenshot", "screenshot", "Ctrl+E")
        self._menu_action(video, "Copy frame", "copy_frame", "Ctrl+C")

        audio = self._submenu(menu, "Audio")
        for track in self.controller.audio_tracks:
            act = audio.addAction(str(track.get("title") or "Audio"))
            act.setCheckable(True)
            act.setChecked(bool(track.get("selected")))
            act.triggered.connect(
                lambda checked=False, tid=int(track.get("id") or 0):
                    self.controller.set_audio_track(tid))
        audio.addSeparator()
        self._menu_action(audio, "Audio & EQ Studio", "audio_menu", "A")
        self._menu_action(audio, "Mute", "mute", "M")

        subtitles = self._submenu(menu, "Subtitles")
        for track in self.controller.subtitle_tracks:
            act = subtitles.addAction(str(track.get("title") or "Subtitle"))
            act.setCheckable(True)
            act.setChecked(bool(track.get("selected")))
            act.triggered.connect(
                lambda checked=False, tid=int(track.get("id") or 0):
                    self.controller.set_subtitle_track(tid))
        subtitles.addSeparator()
        self._menu_action(subtitles, "Subtitles Studio", "subtitle_menu", "J")
        pair = subtitles.addAction("Batch pairing…")
        pair.triggered.connect(self.open_subtitle_batch)

        chapters = self._submenu(menu, "Chapters")
        if self.controller.chapters:
            for chapter in self.controller.chapters:
                act = chapters.addAction(f"{clock(chapter.get('start', 0))}  ·  "
                                         f"{chapter.get('title', 'Chapter')}")
                act.triggered.connect(
                    lambda checked=False, t=float(chapter.get("start", 0)): self._seek_to(t))
        else:
            chapters.addAction("No chapters in this file").setEnabled(False)

        bookmarks = self._submenu(menu, "Bookmarks")
        self._menu_action(bookmarks, "Add bookmark", "bookmark_add", "P")
        rows = self.hub.bookmarks.list(self._media_id) if self._media_id else []
        for mark in rows:
            act = bookmarks.addAction(f"{clock(mark['time_sec'])}  ·  {mark['label']}")
            act.triggered.connect(
                lambda checked=False, t=float(mark["time_sec"]): self._seek_to(t))
        self._menu_action(bookmarks, "Manage in sidebar", "bookmarks_show", "H")

        playlist = self._submenu(menu, "Playlist")
        act = playlist.addAction("New playlist…")
        act.triggered.connect(self._new_playlist)
        act = playlist.addAction("Add to queue")
        act.triggered.connect(
            lambda: self._ensure_in_queue(self._media_id) if self._media_id else None)
        self._menu_action(playlist, "Show playlists", "playlist", "F3")
        self._menu_action(playlist, "Show queue", "sidebar", "F6")

        more = self._submenu(menu, "More Settings")
        self._menu_action(more, "Settings", "settings", "F5")
        self._menu_action(more, "Keyboard Shortcuts", "hotkeys")
        self._menu_action(more, "Customize Player", "customize")
        self._menu_action(more, "Properties & Metadata", "properties")
        self._menu_action(more, "About AR Player", "about")
        menu.addSeparator()
        self._menu_action(menu, "Hide UI", "hide_ui", "Ctrl+\\")
        translate_widget_tree(menu, self.translator)
        exec_menu_at(menu, global_pos)

    def _show_profile_menu(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(QApplication.instance().styleSheet())
        for profile in self.hub.settings.profiles():
            act = menu.addAction(str(profile["name"]))
            act.triggered.connect(
                lambda checked=False, name=str(profile["name"]): self._apply_profile(name))
        translate_widget_tree(menu, self.translator)
        exec_anchored_menu(menu, self.nav.profile)

    def _refresh_theme_in_place(self) -> None:
        from ..theme import theme as current_theme
        t = current_theme()
        if hasattr(self, "top") and hasattr(self.top, "separator"):
            self.top.separator.setStyleSheet(f"background:{t.border};")
            self.top.set_pin(self.top.pin.isChecked())
        if hasattr(self, "bottom"):
            self.bottom._style_play_button()
            # [Removed by Fix] Layout handled by BottomBar)
            self.bottom.update()
        if hasattr(self, "nav"):
            self.nav.set_profile_name(self.settings.get("default_profile", "Movies"))
            self.nav.refresh()
        if hasattr(self, "home") and self._view == "home":
            self.home.refresh()
        if hasattr(self, "library") and self._view == "library":
            self.library.refresh()
        if hasattr(self, "sidebar") and self.sidebar.isVisible():
            self.sidebar.refresh_all()
        if hasattr(self, "drawer") and self.drawer.isVisible():
            self.drawer.refresh()
        if hasattr(self, "stage"):
            self.stage.update()
        if self._pip is not None:
            self._pip._restyle()

    def _apply_profile(self, name: str) -> None:
        self.hub.settings.apply_profile(name)
        self.context.apply_theme()
        self._refresh_theme_in_place()
        self._load_hotkeys()
        self.controller.set_volume(self.settings.get_int("volume", self.controller.volume))
        self._toast(f"Profile · {name}", "◉")

    # ------------------------------------------------------------------
    # Sidebar, drawer, PiP
    def toggle_sidebar(self, force: bool | None = None, tab: int | None = None) -> None:
        if force is None:
            force = not self._sidebar_open
        self._sidebar_open = bool(force)
        if force:
            if tab is not None:
                self.sidebar.set_tab(tab)
            self.sidebar.set_media(self._media)
            self.sidebar.refresh_all()
            self.sidebar.show()
            self.sidebar.raise_()
            self._show_controls()
        else:
            self.sidebar.hide()
        self.bottom.set_sidebar_active(self._sidebar_open)
        self.top.set_sidebar_active(self._sidebar_open)
        self._update_overlay_geometry()

    def toggle_drawer(self, force: bool | None = None) -> None:
        if force is None:
            force = not self.drawer.is_open
        if force:
            self.drawer.set_media(self._media or {})
            self.drawer.refresh()
            self.drawer.popup(self._root)
            self.drawer.raise_()
        else:
            self.drawer.dismiss()
        self.bottom.set_drawer_active(self.drawer.is_open)
        
    def toggle_pip(self, force: bool | None = None) -> None:
        if self._pip is None:
            self._pip = PipWindow(self.controller)
            self._pip.restoreRequested.connect(self._restore_from_pip)
            self._pip.fullscreenRequested.connect(self.enter_theater_fullscreen)
            self._pip.muteRequested.connect(self._toggle_mute)
            self._pip.closed.connect(self._pip_closed)
        open_pip = not self._pip.isVisible() if force is None else bool(force)
        if not open_pip:
            if self._pip.isVisible():
                self._restore_from_pip()
            return
        if self._pip.isVisible():
            return
        if not self._media:
            self._toast("Open a video before using Picture in Picture", "!")
            return
        if self._media.get("kind") == "audio":
            self._toast("Picture in Picture is available for video only", "!")
            return
        renderer = getattr(self.stage, "_renderer", None)
        if renderer is None:
            self._toast("The video renderer is unavailable", "!")
            return
        if self._view != "theater":
            self.show_theater()
        self.pip_placeholder.setGeometry(self.theater.rect())
        self.pip_placeholder.show()
        self.pip_placeholder.raise_()
        self.stage.hide()
        self._pip.set_media(self._media)
        self._pip.set_playing(bool(self.controller.paused))
        self._pip.set_muted(bool(self.controller.muted))
        self._pip.attach_renderer(renderer)
        self._set_pip_active(True)
        self._pip.show()
        self._pip.raise_()
        self._pip.activateWindow()
        self._update_overlay_geometry()

    def _restore_from_pip(self) -> None:
        if self._pip is not None:
            self._pip.hide()
        if self._pip_active:
            self._set_pip_active(False)
        self.pip_placeholder.hide()
        self.stage.restore_renderer()
        self.stage.show()
        self.stage.update()
        if self.stage._renderer is not None:
            self.stage._renderer.show()
            self.stage._renderer.raise_()
            self.stage._renderer.update()
        self.show()
        self.raise_()
        self.activateWindow()
        self.show_theater()

    def _pip_closed(self) -> None:
        if self._pip is not None:
            self._pip.hide()
        if self._pip_active:
            self._set_pip_active(False)
        self.pip_placeholder.hide()
        self.stage.restore_renderer()
        if self.stage._renderer is not None:
            self.stage._renderer.show()
            self.stage._renderer.raise_()
            self.stage._renderer.update()
        if not self._closing:
            self.show_theater()

    def _set_pip_active(self, active: bool) -> None:
        active = bool(active)
        if active == self._pip_active:
            return
        self._pip_active = active
        self.bottom.set_pip_active(active)
        if active:
            self._idle_timer.stop()
            animation = self._bar_anims.pop(self.bottom, None)
            if animation is not None:
                animation.stop()
            self.bottom._hide_thumb()
            self.bottom.hide()
            self.bottom.setUpdatesEnabled(False)
            return

        self.bottom.setUpdatesEnabled(True)
        if self._media:
            self.bottom.set_media(self._media, audio_only=self._is_audio_only_media())
            self.bottom.set_duration(self.controller.duration)
            self.bottom.set_position(self.controller.position)
            self.bottom.set_chapters(self.controller.chapters)
            self.bottom.set_playback(self.controller.paused, self.controller.speed)
            self.bottom.set_volume(self.controller.volume, self.controller.muted)
    def open_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Open media", str(Path.home()),
            "Media (*.mp4 *.mkv *.webm *.avi *.mov *.m4v *.mp3 *.flac *.ogg *.opus "
            "*.m4a *.wav *.srt *.ass *.m3u *.m3u8);;All files (*)")
        if paths:
            self._open_paths(paths)

    def open_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Add media folder", str(Path.home()))
        if not folder:
            return
        self.hub.library.add_root(folder)
        self._toast(f"Indexing {folder}…", "＋")
        if self.indexer is not None:
            self.indexer.scan([folder])

    def open_network(self) -> None:
        dialog = AddStreamDialog(self.hub, self)
        dialog.added.connect(self._network_added)
        dialog.exec()

    def _network_added(self, source_id: int, count: int) -> None:
        self._toast(f"Added network source · {count} channels", "◎")
        self.show_library("network")
        self.library.refresh()

    def _add_network_stream(self, url: str) -> bool:
        parsed = urlparse(url.strip())
        if parsed.scheme.lower() not in {"http", "https", "rtsp"} or not parsed.netloc:
            self._toast("Enter a valid HTTP, HTTPS, RTSP, or M3U8 stream URL", "!")
            return False
        url = url.strip()
        title = Path(parsed.path).name or parsed.hostname or url
        self.hub.media.get_or_create(url, title=title, kind="video", uri=url)
        if self._view == "library" and self.library.kind == "network":
            self.library.refresh()
        self._toast("Network stream added", "＋")
        return True

    def _open_network_url(self, url: str) -> None:
        if not self._add_network_stream(url):
            return
        media_id = self.hub.media.get_or_create(url.strip(), kind="video", uri=url.strip())
        row = self.hub.media.get(media_id)
        if row:
            self.play_media(dict(row), offer_resume=False)

    def open_capture(self) -> None:
        dialog = CaptureDialog(self)
        if dialog.exec() and dialog.chosen:
            self._open_network_url(dialog.chosen)

    def open_convert(self) -> None:
        if not self._media:
            self._toast("Open a file before converting", "!")
            return
        dialog = ConvertDialog(self._media, self)
        dialog.exec()

    def _open_paths(self, paths: list[str]) -> None:
        add_ids: list[int] = []
        first_row: dict | None = None
        for raw in paths:
            path = str(raw)
            suffix = Path(path).suffix.lower()
            if path.startswith(("http://", "https://")):
                self._open_network_url(path)
                return
            if suffix in SUBTITLE_EXTENSIONS:
                self._attach_subtitle(path)
                continue
            if suffix in {".m3u", ".m3u8"} and Path(path).is_file():
                self._import_playlist_file(path)
                continue
            candidate = Path(path).expanduser()
            if candidate.is_dir():
                self.hub.library.add_root(str(candidate))
                if self.indexer is not None:
                    self.indexer.scan([str(candidate)])
                self._toast(f"Indexing {candidate.name}…", "＋")
                continue
            if not candidate.is_file():
                continue
            meta = parse_filename(candidate)
            kind = "audio" if suffix in AUDIO_EXTENSIONS else "video"
            meta["kind"] = kind
            meta.setdefault("title", candidate.stem)
            try:
                media_id = self.hub.media.get_or_create(str(candidate), **meta)
            except Exception as exc:
                self._toast(f"Could not add {candidate.name}: {exc}", "!")
                continue
            row = self.hub.media.get(media_id)
            if row is None:
                continue
            add_ids.append(media_id)
            if first_row is None:
                first_row = dict(row)
            self._queue_probe(str(candidate))
        if first_row is not None:
            self.play_media(first_row, offer_resume=False)
        for media_id in add_ids:
            self._ensure_in_queue(media_id)
        if add_ids:
            self._refresh_queues()

    def _queue_probe(self, path: str) -> None:
        now = time.time()
        if now - self._last_probe.get(path, 0) < 2:
            return
        self._last_probe[path] = now
        worker = _ProbeTask(path)
        worker.signals.done.connect(self._probe_done)
        worker.signals.failed.connect(lambda message: log.debug("probe failed: %s", message))
        self._probe_workers.add(worker)
        QThreadPool.globalInstance().start(worker)

    def _probe_done(self, path: str, info: dict) -> None:
        row = self.hub.media.by_path(path)
        if row is None:
            return
        media_id = int(row["id"])
        meta = {
            "duration_sec": float(info.get("duration") or 0),
            "bitrate": int(info.get("bitrate") or 0),
            "width": int(info.get("width") or 0),
            "height": int(info.get("height") or 0),
        }
        self.hub.media.update(media_id, **meta)
        if media_id == self._media_id:
            duration = float(meta["duration_sec"] or 0)
            if duration > 0:
                self.controller.duration = duration
                self.bottom.set_duration(duration)
                self._media["duration_sec"] = duration
        if self.library.isVisible():
            self.library.refresh()

    def _import_playlist_file(self, path: str) -> None:
        try:
            from ..services import iptv
            channels = iptv.load_m3u(path)
        except Exception as exc:
            self._toast(f"Could not read {Path(path).name}: {exc}", "!")
            return
        if not channels:
            self._toast("No channels in that playlist", "!")
            return
        self.hub.iptv.add_source(Path(path).stem, path,
                                 [{"name": c.name, "url": c.url, "group": c.group,
                                   "logo": c.logo, "tvg_id": c.tvg_id} for c in channels])
        self._toast(f"Added {len(channels)} channels", "◎")
        self.show_library("network")

    def _attach_subtitle(self, path: str) -> None:
        if not self._media_id:
            self._toast("Open a video before attaching subtitles", "!")
            return
        try:
            self.hub.subtitles.assign(self._media_id, path, mode="manual")
        except Exception as exc:
            self._toast(f"Could not attach subtitle: {exc}", "!")
            return
        self._toast(f"Subtitle attached · {Path(path).name}", "J")
        self.sidebar.refresh_all()

    # ------------------------------------------------------------------
    # Playlists and queue
    def _new_playlist(self) -> None:
        dialog = NewPlaylistDialog(self.hub, self)
        dialog.created.connect(self._playlist_created)
        dialog.exec()

    def _playlist_created(self, playlist_id: int) -> None:
        self.hub.playlists.set_active(playlist_id)
        self._refresh_queues()
        self.show_library("playlists")
        self._toast("Playlist created", "＋")

    def _refresh_queues(self) -> None:
        self.sidebar.refresh_all()
        self.drawer.refresh()
        if self.library.isVisible():
            self.library.refresh()

    def _index_finished(self, indexed: int, skipped: int) -> None:
        self._toast(f"Indexed {indexed} files · {skipped} unchanged", "✓")
        self.home.refresh()
        self.library.refresh()
        self._refresh_drawer_series()

    # ------------------------------------------------------------------
    # Bookmarks and subtitles
    def add_bookmark(self) -> None:
        if not self._media_id:
            self._toast("Nothing playing to bookmark", "!")
            return
        self.hub.bookmarks.add(self._media_id, self.controller.position)
        self._update_bookmarks()
        self._osd(f"Bookmark added at {clock(self.controller.position)}", "P")

    def _update_bookmarks(self) -> None:
        if not self._media_id:
            self.bottom.set_bookmarks([])
            return
        marks = [float(row["time_sec"]) for row in self.hub.bookmarks.list(self._media_id)]
        self.bottom.set_bookmarks(marks)
        self.sidebar.refresh_bookmarks()

    def open_subtitle_batch(self) -> None:
        dialog = SubtitleBatchDialog(self.hub, self._media, self)
        if dialog.exec():
            self.sidebar.refresh_all()
            self._toast("Subtitle pairing saved", "J")

    # ------------------------------------------------------------------
    # Dialogs
    def open_settings(self) -> None:
        if self._settings_window is not None and self._settings_window.isVisible():
            self._settings_window.raise_()
            self._settings_window.activateWindow()
            return
        window = SettingsWindow(self.hub, self.controller, self)
        window.themeChanged.connect(self._reload_theme)
        window.languageChanged.connect(self._change_language)
        window.hotkeysRequested.connect(self.open_hotkeys)
        window.toolbarRequested.connect(self.open_toolbar_customizer)
        window.batchSubtitlesRequested.connect(self.open_subtitle_batch)
        window.profileApplied.connect(self._apply_profile)
        window.libraryChanged.connect(self._library_changed)
        window.finished.connect(lambda _code: self._settings_closed())
        self._settings_window = window
        window.show()
        window.raise_()
        window.activateWindow()

    def _settings_closed(self) -> None:
        if self._settings_window is not None:
            self._settings_window.deleteLater()
            self._settings_window = None
        # [Removed by Fix] Layout handled by BottomBar)
        self._toast("Settings saved", "✓")

    def _reload_theme(self) -> None:
        self.context.apply_theme()
        self._refresh_theme_in_place()

    def _change_language(self, code: str) -> None:
        self.context.set_language(code)
        self._refresh_theme_in_place()
        self._retranslate_ui()
        self._toast("Language updated", "◉" if code == "en" else "◉")

    def _retranslate_ui(self) -> None:
        translate_widget_tree(self, self.translator)
        self._apply_read_direction()
        self.nav.refresh()
        self.nav.set_profile_name(self.settings.get("default_profile", "Movies"))
        self.top.retranslate()
        self.bottom.retranslate()
        self.library.retranslate()
        self.home.refresh()
        self.sidebar.retranslate()
        self.drawer.refresh()
        self.bottom.set_media(self._media, audio_only=self._is_audio_only_media())
        self.bottom.set_position(self.controller.position)
        self.bottom.set_duration(self.controller.duration)
        self.bottom.set_playback(self.controller.paused, self.controller.speed)
        media = self._media or {}
        self.top.set_media(str(media.get("title") or "Nothing playing"),
                           str(media.get("series") or ""),
                           media.get("season"), media.get("episode"))
        self.top.set_theater_mode(self._view == "theater")
        if self._pip is not None and self._pip.isVisible():
            self._pip.retranslate()
            self._pip.set_media(self._media)
        if self._settings_window is not None:
            self._settings_window.retranslate()
        if getattr(self, "_customizer", None) is not None:
            self._customizer.setLayoutDirection(
                Qt.LayoutDirection.RightToLeft if self.translator.is_rtl
                else Qt.LayoutDirection.LeftToRight)
        self._update_overlay_geometry()

    def _library_changed(self) -> None:
        self.home.refresh()
        self.library.refresh()
        self._refresh_drawer_series()

    def open_hotkeys(self) -> None:
        dialog = HotkeysDialog(self.hub, self)
        dialog.changed.connect(self._hotkeys_changed)
        dialog.exec()

    def _hotkeys_changed(self) -> None:
        self._load_hotkeys()
        self._toast("Keyboard shortcuts saved", "✓")


    def open_theme_picker(self) -> None:
        ob = Onboarding(self.hub, self)
        if hasattr(ob, "stack") and ob.stack.count() > 1:
            ob.stack.setCurrentIndex(1)
        ob.finished.connect(lambda: self._reload_theme())
        ob.exec()

    def open_toolbar_customizer(self) -> None:
        if getattr(self, "_customizer", None) is not None and self._customizer.isVisible():
            self._customizer.raise_()
            return
        self.show_theater()
        self._controls_visible = True
        self._was_playing_before_cust = False
        self.bottom.show()
        self._update_overlay_geometry()
        self._customizer = ToolbarCustomizer(self.hub, self, bottom_bar=self.bottom, top_bar=self.top)
        self._customizer.saved.connect(self._toolbar_saved)
        self._customizer.finished.connect(self._on_customizer_closed)
        self._customizer.adjustSize()
        bar_top = self.bottom.mapToGlobal(QPoint(0, 0))
        x = self.bottom.mapToGlobal(QPoint(0, 0)).x() + (
            self.bottom.width() - self._customizer.width()) // 2
        y = max(0, bar_top.y() - self._customizer.height() - 8)
        self._customizer.move(x, y)
        self._customizer.show()

    def _on_customizer_closed(self) -> None:
        if getattr(self, "_was_playing_before_cust", False):
            self.controller.play()
            self._was_playing_before_cust = False
    def _toolbar_saved(self, tokens: str) -> None:
        # [Removed by Fix] Layout handled by BottomBar
        self._show_controls()
        self._toast("Control bar updated", "✓")

    def open_onboarding(self) -> None:
        wizard = Onboarding(self.hub, self)
        wizard.finishedOnboarding.connect(self._onboarding_finished)
        wizard.exec()

    def _onboarding_finished(self) -> None:
        self.context.apply_theme()
        self.rebuild_shell()
        self._toast("Welcome to AR Player", "✓")

    def _startup_notices(self) -> None:
        if not libmpv_available() or not ffmpeg_available():
            QTimer.singleShot(700, self.show_dependency_dialog)
        if not self.settings.get_bool("onboarded"):
            QTimer.singleShot(350, self.open_onboarding)
        elif self.settings.get("last_tab", "home") == "library":
            pass
        if self.settings.get_bool("start_fullscreen"):
            QTimer.singleShot(80, self.toggle_fullscreen)

    def show_dependency_dialog(self) -> None:
        missing = []
        if not libmpv_available():
            missing.append("libmpv (playback engine)")
        if not ffmpeg_available():
            missing.append("FFmpeg / ffprobe (thumbnails, probing, recording)")
        if not missing:
            return
        dialog = FramedDialog(
            "Optional components missing",
            "AR Player keeps working with a faithful preview engine",
            self, width=600, height=360)
        body = QLabel(
            "The following components were not found on this system:\n\n  •  "
            + "\n  •  ".join(missing)
            + "\n\nReal decoding needs libmpv and FFmpeg. Meanwhile the player runs a "
              "procedural preview engine, so you can explore every screen, setting and "
              "shortcut without a crash.")
        body.setWordWrap(True)
        body.setObjectName("Muted")
        dialog.body_layout.addWidget(body)
        command = QLabel(install_hint())
        command.setStyleSheet(
            f"background:{theme().card}; border:1px solid {theme().border};"
            f"border-radius:4px; padding:9px; color:{theme().accent};")
        command.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        dialog.body_layout.addWidget(command)
        hint = QLabel("Install the packages, then restart AR Player. Settings › Extensions "
                      "reports the live availability at any time.")
        hint.setObjectName("Tiny")
        hint.setWordWrap(True)
        dialog.body_layout.addWidget(hint)
        dialog.body_layout.addStretch(1)
        dialog.add_button("Continue with preview", True, dialog.accept)
        dialog.exec()

    def _show_about(self) -> None:
        AboutDialog(self).exec()

    # ------------------------------------------------------------------
    # Keyboard shortcut actions that are not playback
    # (kept in _handle_action for context-sensitive Ctrl+C)
    # ------------------------------------------------------------------
    def _raise_window(self) -> None:
        self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    def _mpris_control(self, command: str, payload) -> None:
        if command == "play":
            self.controller.play()
        elif command == "pause":
            self.controller.pause()
        elif command == "play_pause":
            self.controller.toggle_pause()
        elif command == "stop":
            self._stop_playback()
        elif command == "next":
            self._next_media()
        elif command == "prev":
            self._previous_media()
        elif command == "seek_relative":
            self._seek_relative(float(payload))
        elif command == "seek":
            self._seek_to(float(payload))
        elif command == "open_uri":
            path = str(payload)
            self._open_network_url(path) if path.startswith(("http://", "https://")) \
                else self._open_paths([path])

    # ------------------------------------------------------------------
    # Window chrome
    def _toggle_maximized(self) -> None:
        if self._fullscreen or self.isFullScreen():
            self.toggle_fullscreen(False)
            return
        maximized = not self.isMaximized()
        self.showMaximized() if maximized else self.showNormal()
        self.top.set_maximized(maximized)

    def _set_opacity(self, value: int) -> None:
        try:
            alpha = max(0.45, min(1.0, value / 100.0))
            self.setWindowOpacity(alpha)
            self.settings.set("window_opacity", value)
            self._osd(f"Window opacity: {value}%", "")
        except Exception:
            pass

    def _toggle_on_top(self, value: bool) -> None:
        if QGuiApplication.platformName() == "wayland":
            self.top.set_pin(False)
            self._toast("Always-on-top is controlled by the Wayland compositor", "!")
            return
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, value)
        self.show()
        self.settings.set("always_on_top", 1 if value else 0)
        self._osd(f"Always on top: {'On' if value else 'Off'}", "")

    def toggle_fullscreen(self, force: bool | None = None) -> None:
        target = (not (self._fullscreen or self.isFullScreen())) \
            if force is None else bool(force)
        if target and (self._view != "theater"
                       or self.stack.currentWidget() is not self.theater):
            self.show_theater()
        if self._pip is not None and self._pip.isVisible():
            self._pip.hide()
            self.pip_placeholder.hide()
            if self._pip_active:
                self._set_pip_active(False)
            self.stage.restore_renderer()
        currently_fullscreen = self._fullscreen or self.isFullScreen()
        if target == currently_fullscreen:
            if target:
                self._ensure_theater_surface()
            return
        if target:
            self._was_maximized = self.isMaximized()
            self._normal_geometry = (self.normalGeometry() if self._was_maximized
                                     else self.geometry())
            self._fullscreen = True
            self.top.set_maximized(True)
            self.showFullScreen()
            self.nav.hide()
            self.setCursor(Qt.CursorShape.BlankCursor)
        else:
            self._fullscreen = False
            if self._was_maximized:
                self.showMaximized()
            else:
                self.showNormal()
                if hasattr(self, "_normal_geometry"):
                    self.setGeometry(self._normal_geometry)
            self.top.set_maximized(self._was_maximized)
            self.nav.show() if self._view != "theater" else self.nav.hide()
            self.unsetCursor()
        self._show_controls()
        self._update_overlay_geometry()
        if target:
            self._ensure_theater_surface()

    def _restore_geometry(self) -> None:
        width = self.settings.get_int("window_w", 1360)
        height = self.settings.get_int("window_h", 820)
        screen = QApplication.primaryScreen()
        available = screen.availableGeometry() if screen else QRect(0, 0, 1360, 820)
        width = min(width, available.width())
        height = min(height, available.height())
        self.resize(max(980, width), max(620, height))
        x = self.settings.get_int("window_x", available.x() + (available.width() - width) // 2)
        y = self.settings.get_int("window_y", available.y() + (available.height() - height) // 2)
        if available.contains(QPoint(x + 40, y + 40)):
            self.move(x, y)
        else:
            self.move(available.x() + 40, available.y() + 40)
        if self.settings.get_bool("window_maximized"):
            self.showMaximized()
        self.top.set_maximized(self.isMaximized())
        try:
            opacity = self.settings.get_int("window_opacity", 100)
            if opacity < 100:
                self.setWindowOpacity(max(0.45, opacity / 100.0))
        except Exception:
            pass
        self.top.set_pin(self.settings.get_bool("always_on_top"))

    def _save_geometry(self) -> None:
        normal = self.normalGeometry() if self.isMaximized() or self._fullscreen else self.geometry()
        self.settings.set_many({
            "window_x": normal.x(),
            "window_y": normal.y(),
            "window_w": normal.width(),
            "window_h": normal.height(),
            "window_maximized": 1 if (self._was_maximized if self._fullscreen
                                        else self.isMaximized()) else 0,
        })

    def rebuild_shell(self) -> None:
        self._save_progress(force=True)
        self._sidebar_open = False
        self._ui_hidden = False
        self._build_shell()
        if self._view == "theater":
            self.show_theater()
        elif self._view == "library":
            self.show_library(getattr(self.library, "kind", "videos"))
        else:
            self.show_home()
        if self._settings_window is not None:
            self._settings_window.raise_()

    # ------------------------------------------------------------------
    # Screenshot + lifecycle
    def prepare_screenshot(self) -> None:
        """Pin the chrome open for a UI capture using available local media."""
        self._screenshot_mode = True
        row = self._first_local_video()
        if row is not None:
            self.play_media(dict(row), offer_resume=False)
        self.show_theater()
        self.toggle_sidebar(True, tab=0)
        self._show_controls(animate=False)
        self.top.set_pin(False)
        self.top.opacity.setValue(100)
        self._idle_timer.stop()
        self._update_overlay_geometry()

    def _toast(self, text: str, key: str = "") -> None:
        self.toast.show_message(self.translator.t(text, text), key)

    def _osd(self, text: str, key: str = "") -> None:
        self.osd.show_message(self.translator.t(text, text), key)

    def _optical(self) -> None:
        pass

    def closeEvent(self, event) -> None:
        self._closing = True
        self._save_geometry()
        self._save_progress(force=True)
        self._flush_timer.stop()
        self._idle_timer.stop()
        if self._pip is not None:
            self._pip.close()
        if self._settings_window is not None:
            self._settings_window.close()
        if self.mpris is not None:
            self.mpris.stop()
        self.recorder.stop(self.controller)
        try:
            QApplication.instance().removeEventFilter(self)
        except Exception:
            pass
        super().closeEvent(event)

    def request_quit(self) -> None:
        self._save_progress(force=True)
        self.close()

    def flush_now(self) -> None:
        self._save_progress(force=True)
        self._save_geometry()
        self.settings.set("volume", self.controller.volume)
        self.hub.db.conn.commit()