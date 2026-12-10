"""Floating 'Customize Toolbar' grid window with row flipping & seekbar controls."""
from __future__ import annotations

from PyQt6.QtCore import QMimeData, QPoint, QSettings, Qt, pyqtSignal
from PyQt6.QtGui import QDrag, QFont
from PyQt6.QtWidgets import (
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..theme import theme
from ..theme.icons import IconFactory
from .bottom_bar import DEFAULT_BOTTOM_ORDER, DEFAULT_TOP_ORDER

ALL_ITEMS: list[tuple[str, str, str]] = [
    ("drawer", "Left Sidebar", "sidebar_left"),
    ("open", "Open File", "folder"),
    ("play", "Play / Pause", "play"),
    ("stop", "Stop", "stop"),
    ("prev", "Previous", "prev"),
    ("next", "Next", "next"),
    ("seek_back", "Back 10s", "skip_back"),
    ("seek_fwd", "Forward 10s", "skip_forward"),
    ("frame_back", "Prev Frame", "frame_back"),
    ("frame_fwd", "Next Frame", "frame_forward"),
    ("mute", "Mute", "volume"),
    ("volume_cone", "Volume Meter", "volume"),
    ("seekbar", "Seek Bar", "sliders"),
    ("time", "Timecode", "clock"),
    ("speed", "Speed", "gauge"),
    ("ab_loop", "A-B Loop", "ab_loop"),
    ("bookmark", "Bookmark", "bookmark"),
    ("screenshot", "Screenshot", "screenshot"),
    ("subtitles", "Subtitles", "subtitles"),
    ("audio", "Audio Track", "audio"),
    ("pip", "Mini-Player", "pip"),
    ("fullscreen", "Fullscreen", "fullscreen"),
    ("playlist", "Playlist", "playlists"),
    ("settings", "Preferences", "settings"),
    ("sidebar", "Right Sidebar", "sidebar_right"),
    ("separator", "Divider Line", "grip"),
    ("spacer", "Flexible Space", "grip"),
]


class _PaletteTile(QFrame):
    """Single draggable button tile in the Toolbar Customizer grid."""

    def __init__(self, item_id: str, label: str, icon_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.item_id = item_id
        self.label_text = label
        self.icon_name = icon_name
        self.setFixedSize(112, 74)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._drag_start: QPoint | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 8, 6, 6)
        lay.setSpacing(6)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._icon_lbl = QLabel()
        self._icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        lay.addWidget(self._icon_lbl)

        self._text_lbl = QLabel(label)
        self._text_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._text_lbl.setWordWrap(True)
        self._text_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        font = QFont()
        font.setPixelSize(11)
        self._text_lbl.setFont(font)
        lay.addWidget(self._text_lbl)

        self.refresh()

    def refresh(self) -> None:
        t = theme()
        self.setStyleSheet(
            f"_PaletteTile {{"
            f"  background: {t.elevated};"
            f"  border: 1px solid {t.border};"
            f"  border-radius: 8px;"
            f"}}"
            f"_PaletteTile:hover {{"
            f"  border-color: {t.accent};"
            f"  background: {t.hover};"
            f"}}"
        )
        self._text_lbl.setStyleSheet(f"color: {t.text}; background: transparent;")
        if self.item_id == "spacer":
            self._icon_lbl.setText("⟷")
            self._icon_lbl.setStyleSheet(f"color: {t.accent}; font-size: 16px; font-weight: bold;")
        elif self.item_id == "separator":
            self._icon_lbl.setText("│")
            self._icon_lbl.setStyleSheet(f"color: {t.accent}; font-size: 18px; font-weight: bold;")
        elif self.item_id == "volume_cone":
            self._icon_lbl.setText("◢")
            self._icon_lbl.setStyleSheet(f"color: {t.accent}; font-size: 16px; font-weight: bold;")
        elif self.item_id == "seekbar":
            self._icon_lbl.setText("━━●━━")
            self._icon_lbl.setStyleSheet(f"color: {t.accent}; font-size: 13px; font-weight: bold;")
        elif self.item_id == "time":
            self._icon_lbl.setText("00:00")
            self._icon_lbl.setStyleSheet(f"color: {t.text}; font-size: 12px; font-weight: 600;")
        elif self.item_id == "speed":
            self._icon_lbl.setText("1.0×")
            self._icon_lbl.setStyleSheet(f"color: {t.text}; font-size: 12px; font-weight: 600;")
        else:
            pix = IconFactory.pixmap(self.icon_name, 20, t.text, t.accent)
            self._icon_lbl.setPixmap(pix)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start = event.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_start is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            if (event.position().toPoint() - self._drag_start).manhattanLength() >= 6:
                self._drag_start = None
                self.setCursor(Qt.CursorShape.OpenHandCursor)
                drag = QDrag(self)
                mime = QMimeData()
                mime.setData("application/x-ar-toolbar-item", self.item_id.encode("utf-8"))
                drag.setMimeData(mime)
                pix = self.grab()
                drag.setPixmap(pix)
                drag.setHotSpot(QPoint(pix.width() // 2, pix.height() // 2))
                drag.exec(Qt.DropAction.CopyAction | Qt.DropAction.MoveAction)
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_start = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().mouseReleaseEvent(event)


class ToolbarCustomizer(QWidget):
    """Floating palette dialog for dragging controls onto/off top & bottom rows."""

    closed = pyqtSignal()
    seekbarStyleChanged = pyqtSignal(int, int)

    def __init__(
        self,
        hub=None,
        parent: QWidget | None = None,
        *,
        bottom_bar=None,
        top_bar=None,
    ) -> None:
        super().__init__(parent)
        self.hub = hub
        self.bottom_bar = bottom_bar
        self.top_bar = top_bar
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAcceptDrops(True)
        self.setFixedSize(650, 515)
        self._win_drag_pos: QPoint | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("Customize Toolbar")
        title.setStyleSheet("font-size: 15px; font-weight: 700;")
        header.addWidget(title)
        header.addStretch(1)

        hint = QLabel("Drag items into the Top or Bottom row below, or drag off to remove")
        hint.setStyleSheet("font-size: 11px; opacity: 0.72;")
        header.addWidget(hint)
        root.addLayout(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent;")

        grid_host = QWidget()
        grid_host.setStyleSheet("background: transparent;")
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(2, 4, 2, 4)
        grid.setSpacing(10)

        self._tiles: list[_PaletteTile] = []
        cols = 5
        for idx, (item_id, label, icon_name) in enumerate(ALL_ITEMS):
            tile = _PaletteTile(item_id, label, icon_name)
            self._tiles.append(tile)
            grid.addWidget(tile, idx // cols, idx % cols)

        scroll.setWidget(grid_host)
        root.addWidget(scroll, 1)

        settings = QSettings("ARPlayer", "Toolbar")
        saved_thickness = int(settings.value("seekbar_thickness", 8))
        saved_width = int(settings.value("seekbar_width", 340))
        saved_flip = bool(settings.value("flip_rows", False, type=bool))

        # Row 1: Seekbar Thickness & Inline Width
        sb_row = QHBoxLayout()
        sb_row.setSpacing(10)
        sb_lbl = QLabel("Seek Bar Thickness:")
        sb_lbl.setStyleSheet("font-size: 12px; font-weight: 600;")
        sb_row.addWidget(sb_lbl)

        self.sb_height = QSpinBox()
        self.sb_height.setRange(4, 24)
        self.sb_height.setValue(saved_thickness)
        self.sb_height.setSuffix(" px")
        self.sb_height.setFixedWidth(78)
        sb_row.addWidget(self.sb_height)

        sb_w_lbl = QLabel("Inline Width:")
        sb_w_lbl.setStyleSheet("font-size: 12px; font-weight: 600;")
        sb_row.addWidget(sb_w_lbl)

        self.sb_width = QSpinBox()
        self.sb_width.setRange(140, 1000)
        self.sb_width.setSingleStep(20)
        self.sb_width.setValue(saved_width)
        self.sb_width.setSuffix(" px")
        self.sb_width.setFixedWidth(94)
        sb_row.addWidget(self.sb_width)

        sb_row.addStretch(1)

        self.flip_chk = QCheckBox("Flip Rows")
        self.flip_chk.setChecked(saved_flip)
        self.flip_chk.setCursor(Qt.CursorShape.PointingHandCursor)
        self.flip_chk.setStyleSheet("font-size: 12px; font-weight: 600;")
        self.flip_chk.toggled.connect(self._on_flip_toggled)
        sb_row.addWidget(self.flip_chk)

        root.addLayout(sb_row)

        def _on_sb_changed() -> None:
            h = self.sb_height.value()
            w = self.sb_width.value()
            st = QSettings("ARPlayer", "Toolbar")
            st.setValue("seekbar_thickness", h)
            st.setValue("seekbar_width", w)
            self.seekbarStyleChanged.emit(h, w)
            if self.bottom_bar is not None and hasattr(self.bottom_bar, "apply_seekbar_geometry"):
                self.bottom_bar.apply_seekbar_geometry(h, w)

        self.sb_height.valueChanged.connect(_on_sb_changed)
        self.sb_width.valueChanged.connect(_on_sb_changed)

        # Footer buttons
        footer = QHBoxLayout()
        self.reset_btn = QPushButton("Restore Defaults")
        self.reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_btn.clicked.connect(self._restore_defaults)
        footer.addWidget(self.reset_btn)

        self.inline_btn = QPushButton("Toggle Seekbar Slot")
        self.inline_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.inline_btn.clicked.connect(self._toggle_seekbar_slot)
        footer.addWidget(self.inline_btn)

        footer.addStretch(1)

        self.done_btn = QPushButton("Done")
        self.done_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.done_btn.clicked.connect(self.finish)
        footer.addWidget(self.done_btn)
        root.addLayout(footer)

        self.refresh()

    def _on_flip_toggled(self, checked: bool) -> None:
        if self.bottom_bar is not None and hasattr(self.bottom_bar, "set_flip_rows"):
            self.bottom_bar.set_flip_rows(checked)
            self.bottom_bar.set_customize_mode(True)

    def _toggle_seekbar_slot(self) -> None:
        if self.bottom_bar is not None and hasattr(self.bottom_bar, "toggle_seekbar_slot"):
            self.bottom_bar.toggle_seekbar_slot()
            self.bottom_bar.set_customize_mode(True)

    def refresh(self) -> None:
        t = theme()
        self.setStyleSheet(
            f"ToolbarCustomizer {{"
            f"  background: {t.sidebar};"
            f"  border: 1px solid {t.accent};"
            f"  border-radius: 12px;"
            f"  color: {t.text};"
            f"}}"
            f"QPushButton {{"
            f"  background: {t.elevated};"
            f"  color: {t.text};"
            f"  border: 1px solid {t.border};"
            f"  border-radius: 6px;"
            f"  padding: 6px 14px;"
            f"  font-weight: 600;"
            f"}}"
            f"QPushButton:hover {{ border-color: {t.accent}; }}"
        )
        self.done_btn.setStyleSheet(
            f"QPushButton {{"
            f"  background: {t.accent};"
            f"  color: {t.on_accent};"
            f"  border: none;"
            f"  border-radius: 6px;"
            f"  padding: 6px 20px;"
            f"  font-weight: 700;"
            f"}}"
        )
        for tile in self._tiles:
            tile.refresh()

    def _restore_defaults(self) -> None:
        settings = QSettings("ARPlayer", "Toolbar")
        settings.setValue("top_order", list(DEFAULT_TOP_ORDER))
        settings.setValue("bottom_order", list(DEFAULT_BOTTOM_ORDER))
        settings.setValue("flip_rows", False)
        settings.setValue("seekbar_thickness", 8)
        settings.setValue("seekbar_width", 340)

        self.sb_height.blockSignals(True)
        self.sb_width.blockSignals(True)
        self.flip_chk.blockSignals(True)
        self.sb_height.setValue(8)
        self.sb_width.setValue(340)
        self.flip_chk.setChecked(False)
        self.sb_height.blockSignals(False)
        self.sb_width.blockSignals(False)
        self.flip_chk.blockSignals(False)

        if self.bottom_bar is not None:
            self.bottom_bar.reload_custom_layout()
            self.bottom_bar.set_customize_mode(True)

    def finish(self) -> None:
        settings = QSettings("ARPlayer", "Toolbar")
        settings.setValue("seekbar_thickness", self.sb_height.value())
        settings.setValue("seekbar_width", self.sb_width.value())
        settings.setValue("flip_rows", self.flip_chk.isChecked())
        if self.bottom_bar is not None:
            self.bottom_bar.set_customize_mode(False)
        self.closed.emit()
        self.close()

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasFormat("application/x-ar-toolbar-item"):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event) -> None:
        if event.mimeData().hasFormat("application/x-ar-toolbar-item"):
            key = bytes(event.mimeData().data("application/x-ar-toolbar-item")).decode("utf-8")
            if self.bottom_bar is not None:
                self.bottom_bar._remove_from_all(key)
                self.bottom_bar._save_layout()
                self.bottom_bar._rebuild_rows()
                self.bottom_bar.set_customize_mode(True)
            event.acceptProposedAction()
            return
        super().dropEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() < 42:
            self._win_drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._win_drag_pos is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._win_drag_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._win_drag_pos = None
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.finish()
            return
        super().keyPressEvent(event)