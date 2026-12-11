"""Unified settings window: searchable categories, live theme and profile editing."""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog,
                             QFileDialog, QFormLayout, QFrame, QGridLayout,
                             QHBoxLayout, QLabel, QLineEdit, QListWidget,
                             QListWidgetItem, QMessageBox, QPushButton,
                             QScrollArea, QSlider, QSpinBox, QStackedWidget,
                             QVBoxLayout, QWidget)

from ...constants import (ACCENTS, APP_NAME, CACHE_DIR, DATA_DIR, HDR_MODES,
                          THEMES, VIZ_MODES, ffmpeg_available, install_hint,
                          libmpv_available)
from ...db.repositories import RepositoryHub
from ...i18n import (LANGUAGES, set_language, tr, translate_widget_tree,
                    translator)
from ...services import thumbnails
from ...ui.theme import theme
from ..theme.icons import IconFactory, emblem_pixmap
from ..widgets.common import Divider, IconButton, SwitchToggle
from ..widgets.equalizer import EqualizerWidget
from .dialogs import AddStreamDialog, ConfirmDialog, DragBar, FramedDialog


class _TranslatedFormLayout(QFormLayout):
    def addRow(self, *args) -> None:
        if args and isinstance(args[0], str):
            args = (tr(args[0]), *args[1:])
        super().addRow(*args)


CATEGORIES = [
    ("general", "App", "General", "Startup, language, idle behaviour", "home"),
    ("interface", "App", "Interface", "Theme, accents, typography, window chrome", "layers"),
    ("privacy", "App", "Privacy", "History, caches and stored activity", "eye_off"),
    ("controls", "App", "Controls", "Keyboard, mouse and wheel gestures", "keyboard"),
    ("profiles", "App", "Profiles", "Workspace presets for different media", "profile"),
    ("playback", "Media", "Playback", "Transport, quality and after-playback rules", "play"),
    ("video", "Media", "Video", "Picture, HDR and renderer quality", "video_studio"),
    ("audio", "Media", "Audio", "Output, equalizer and processing", "audio_studio"),
    ("subtitles", "Media", "Subtitles", "Typography, pairing and encoding", "subtitles_studio"),
    ("library", "Media", "Library", "Folders, indexing and thumbnails", "folder"),
    ("network", "System", "Network", "IPTV sources, EPG and reconnect", "network"),
    ("performance", "System", "Performance", "Decoding, cache and diagnostics", "speed"),
    ("recording", "System", "Recording", "Clips, screenshots and destinations", "record"),
    ("extensions", "System", "Extensions", "Optional system components", "layers"),
]


class SettingsWindow(QDialog):
    themeChanged = pyqtSignal()
    languageChanged = pyqtSignal(str)
    hotkeysRequested = pyqtSignal()
    toolbarRequested = pyqtSignal()
    batchSubtitlesRequested = pyqtSignal()
    profileApplied = pyqtSignal(str)
    libraryChanged = pyqtSignal()

    def __init__(self, hub: RepositoryHub, controller, parent=None) -> None:
        super().__init__(parent)
        self.hub = hub
        self.controller = controller
        self.setWindowTitle(f"Settings — {APP_NAME}")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setModal(False)
        self.resize(960, 690)
        self.setMinimumSize(820, 560)
        self._pages: dict[str, QWidget] = {}
        self._categories: list[tuple[str, str, str, str, str]] = CATEGORIES
        self._field_labels: dict[str, list[str]] = {}
        self._active_category = "general"
        self._build()
        self._select("general")
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if translator().is_rtl
            else Qt.LayoutDirection.LeftToRight)
        translate_widget_tree(self)

    # ------------------------------------------------------------------
    def _build(self) -> None:
        t = theme()
        self.setObjectName("SettingsRoot")
        self.setStyleSheet(
            f"QDialog#SettingsRoot {{ background:{t.canvas}; border:1px solid {t.border}; }}")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1, 1)
        outer.setSpacing(0)
        header = DragBar()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(14, 0, 8, 0)
        header_layout.setSpacing(9)
        emblem = QLabel()
        emblem.setPixmap(emblem_pixmap(22))
        header_layout.addWidget(emblem)
        brand = QLabel(tr(f"{APP_NAME}  ·  Settings",
                          f"{APP_NAME}  ·  Settings"))
        brand.setObjectName("H3")
        header_layout.addWidget(brand)
        header_layout.addStretch(1)
        version = QLabel(tr("Changes apply instantly", "Changes apply instantly"))
        version.setObjectName("Tiny")
        header_layout.addWidget(version)
        close = IconButton("close", 13, tr("Close settings", "Close settings"))
        close.clicked.connect(self.accept)
        header_layout.addWidget(close)
        outer.addWidget(header)
        outer.addWidget(Divider())

        content = QWidget()
        content_layout = QHBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        self.rail = QWidget()
        rail = self.rail
        rail.setFixedWidth(232)
        rail.setStyleSheet(f"background:{t.sidebar}; border-right:1px solid {t.border};")
        rail_layout = QVBoxLayout(rail)
        rail_layout.setContentsMargins(12, 12, 12, 12)
        rail_layout.setSpacing(8)
        self.search = QLineEdit()
        self.search.setObjectName("SearchBar")
        self.search.setPlaceholderText(tr("Search settings…", "Search settings…"))
        self.search.setClearButtonEnabled(True)
        self.search.addAction(IconFactory.icon("search", 13, t.muted, t.accent),
                              QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self._filter)
        rail_layout.addWidget(self.search)
        self.list = QListWidget()
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setStyleSheet("QListWidget::item { padding:8px 9px; }")
        rail_layout.addWidget(self.list, 1)
        self.profile_hint = QLabel("Profile: " + self.hub.settings.get("default_profile", "Movies"))
        self.profile_hint.setObjectName("Tiny")
        rail_layout.addWidget(self.profile_hint)
        content_layout.addWidget(rail)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(24, 16, 24, 14)
        right_layout.setSpacing(6)
        self.page_title = QLabel(tr("General", "General"))
        self.page_title.setObjectName("H1")
        right_layout.addWidget(self.page_title)
        self.page_subtitle = QLabel("")
        self.page_subtitle.setObjectName("Meta")
        right_layout.addWidget(self.page_subtitle)
        right_layout.addSpacing(8)
        self.stack = QStackedWidget()
        right_layout.addWidget(self.stack, 1)
        footer = QHBoxLayout()
        self.applied = QLabel(tr("Settings are written to the local database as you change them.",
                                 "Settings are written to the local database as you change them."))
        self.applied.setObjectName("Tiny")
        footer.addWidget(self.applied, 1)
        done = QPushButton(tr("Done", "Done"))
        done.setProperty("variant", "primary")
        done.setCursor(Qt.CursorShape.PointingHandCursor)
        done.clicked.connect(self.accept)
        footer.addWidget(done)
        right_layout.addLayout(footer)
        content_layout.addWidget(right, 1)
        outer.addWidget(content, 1)

        self._build_pages()
        self._populate_list()

    # ------------------------------------------------------------------
    def _populate_list(self) -> None:
        self.list.clear()
        last_group = ""
        for key, group, title, _desc, icon in self._categories:
            if group != last_group:
                header_item = QListWidgetItem(tr(group, group).upper())
                header_item.setFlags(Qt.ItemFlag.NoItemFlags)
                header_item.setForeground(QColor(theme().muted))
                font = header_item.font()
                font.setPixelSize(9)
                font.setBold(True)
                header_item.setFont(font)
                self.list.addItem(header_item)
                last_group = group
            item = QListWidgetItem(
                IconFactory.icon(icon, 15, theme().muted, theme().accent), tr(title, title))
            item.setData(Qt.ItemDataRole.UserRole, key)
            self.list.addItem(item)
        self.list.currentItemChanged.connect(self._on_select)

    def _on_select(self, current, _previous) -> None:
        if current is None:
            return
        key = current.data(Qt.ItemDataRole.UserRole)
        if key:
            self._select(key)

    def _select(self, key: str) -> None:
        self._active_category = key
        for category, _group, title, desc, _icon in self._categories:
            if category == key:
                self.page_title.setText(tr(title, title))
                self.page_subtitle.setText(tr(desc, desc))
                break
        page = self._pages.get(key)
        if page is not None:
            self.stack.setCurrentWidget(page)
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == key:
                self.list.setCurrentItem(item)
                break

    def _filter(self, text: str) -> None:
        needle = text.strip().lower()
        matched_first = ""
        for row in range(self.list.count()):
            item = self.list.item(row)
            key = item.data(Qt.ItemDataRole.UserRole)
            if not key:
                continue
            title = item.text().lower()
            labels = " ".join(self._field_labels.get(key, [])).lower()
            match = not needle or needle in title or needle in labels
            item.setHidden(not match)
            if match and not matched_first and needle:
                matched_first = key
        if matched_first:
            self._select(matched_first)

    # ------------------------------------------------------------------
    # helpers
    def _panel(self, title: str = "") -> tuple[QWidget, QVBoxLayout]:
        box = QWidget()
        box.setObjectName("Panel")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(16, 12, 16, 14)
        layout.setSpacing(7)
        if title:
            label = QLabel(tr(title, title))
            label.setObjectName("SectionHeader")
            layout.addWidget(label)
        return box, layout

    def _form_panel(self, title: str = "") -> tuple[QWidget, QFormLayout, QVBoxLayout]:
        box, outer = self._panel(title)
        form = _TranslatedFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight if translator().is_rtl
                               else Qt.AlignmentFlag.AlignLeft)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(8)
        outer.addLayout(form)
        return box, form, outer

    def _hint(self, text: str) -> QLabel:
        label = QLabel(tr(text, text))
        label.setObjectName("Tiny")
        label.setWordWrap(True)
        return label

    def _register(self, key: str, *labels: str) -> None:
        bucket = self._field_labels.setdefault(key, [])
        for label in labels:
            if label not in bucket:
                bucket.append(label)

    def _check(self, key: str, label: str, default: bool = False) -> QWidget:
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 2, 0, 2)
        row.setSpacing(10)
        translated_label = tr(label, label)
        switch = SwitchToggle(translated_label, self.hub.settings.get_bool(key, default))
        switch.toggled.connect(lambda value, k=key: self._save(k, int(value)))
        row.addWidget(switch)
        text = QLabel(translated_label)
        text.setObjectName("Muted")
        text.setWordWrap(True)
        row.addWidget(text, 1)
        return holder

    def _combo(self, key: str, options: list[str], default: str = "",
               labels: list[str] | None = None) -> QComboBox:
        combo = QComboBox()
        for index, option in enumerate(options):
            label = labels[index] if labels and index < len(labels) else option
            combo.addItem(tr(label, label), option)
        current = self.hub.settings.get(key, default or (options[0] if options else ""))
        pos = combo.findData(current)
        combo.setCurrentIndex(max(0, pos))
        combo.currentIndexChanged.connect(
            lambda _i, c=combo, k=key: self._save(k, c.currentData()))
        return combo

    def _spin(self, key: str, minimum: int, maximum: int, suffix: str = "",
              default: int = 0, step: int = 1) -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(minimum, maximum)
        spin.setSingleStep(step)
        if suffix:
            spin.setSuffix(suffix)
        spin.setValue(self.hub.settings.get_int(key, default))
        spin.valueChanged.connect(lambda value, k=key: self._save(k, value))
        return spin

    def _save(self, key: str, value) -> None:
        self.hub.settings.set(key, value)
        self.applied.setText(
            tr("Saved", "Saved") + "  ·  " + tr(key.replace("_", " "),
                                               key.replace("_", " ")))
        self.applied.setStyleSheet(f"color:{theme().accent};")

    def _page(self, key: str) -> tuple[QWidget, QScrollArea, QVBoxLayout]:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 10, 8)
        layout.setSpacing(12)
        layout.addStretch(1)
        scroll.setWidget(body)
        outer.addWidget(scroll)
        self._pages[key] = page
        self.stack.addWidget(page)
        self._register(key, key)
        return page, scroll, layout

    def _add(self, layout: QVBoxLayout, widget: QWidget) -> None:
        layout.insertWidget(layout.count() - 1, widget)

    # ------------------------------------------------------------------
    def _build_pages(self) -> None:
        self._build_general()
        self._build_interface()
        self._build_privacy()
        self._build_controls()
        self._build_profiles()
        self._build_playback()
        self._build_video()
        self._build_audio()
        self._build_subtitles()
        self._build_library()
        self._build_network()
        self._build_performance()
        self._build_recording()
        self._build_extensions()

    def _build_general(self) -> None:
        _, _, layout = self._page("general")
        box, form, outer = self._form_panel("Startup")
        languages = list(LANGUAGES.values())
        current_lang = self.hub.settings.get("language", "en")
        language_combo = QComboBox()
        for code, name in LANGUAGES.items():
            language_combo.addItem(name, code)
        language_combo.setCurrentIndex(max(0, language_combo.findData(current_lang)))
        language_combo.currentIndexChanged.connect(
            lambda _i, c=language_combo: self._change_language(c.currentData()))
        form.addRow("Language", language_combo)
        form.addRow("Start fullscreen", self._check("start_fullscreen", "Open the player fullscreen"))
        form.addRow("Resume playback", self._check("resume_enabled",
                                                  "Offer to continue partially watched media", True))
        form.addRow("Resume pill timeout", self._spin("resume_autodismiss", 2, 30, " s", 8))
        outer.addWidget(self._hint("Arabic switches menus, settings and the library to right-to-left; "
                                   "transport controls and timecodes stay left-to-right."))
        self._add(layout, box)
        box2, form2, outer2 = self._form_panel("Idle behaviour")
        form2.addRow("Auto-hide bars after", self._spin("autohide_delay", 500, 10000,
                                                        " ms", 2000, 250))
        form2.addRow("Keep bars while paused", self._check("autohide_paused",
                                                          "Do not hide while playback is paused"))
        form2.addRow("Single click", self._check("single_click_play",
                                                "Play / pause with a single click", True))
        form2.addRow("Wheel action", self._combo("wheel_action", ["volume", "seek"],
                                                 "volume", ["Volume", "Seek"]))
        outer2.addWidget(self._hint("Hold Ctrl while scrolling to seek, Alt to zoom. "
                                    "Double-click toggles fullscreen."))
        self._add(layout, box2)
        box3, form3, _ = self._form_panel("Window")
        form3.addRow("Native decorations", self._check("native_decorations",
                                                       "Use the desktop window frame instead of AR Player's bars"))
        form3.addRow("Window opacity", self._spin("window_opacity", 45, 100, " %", 100))
        self._add(layout, box3)
        self._register("general", "language", "fullscreen", "resume", "auto-hide", "idle",
                       "single click", "wheel", "decorations", "opacity")

    def _build_interface(self) -> None:
        _, _, layout = self._page("interface")
        box, form, outer = self._form_panel("Appearance")
        self.theme_combo = self._combo("theme", THEMES, "Dark")
        self.theme_combo.currentIndexChanged.connect(lambda _i: self._theme_changed())
        form.addRow("Base theme", self.theme_combo)
        form.addRow("Font size", self._spin("font_px", 11, 17, " px", 13))
        form.addRow("Audio visualizer", self._combo("visualizer", VIZ_MODES, "Spectrometer"))
        form.addRow("Right sidebar", self._combo("right_sidebar_tab",
                                                 ["0", "1", "2", "3"], "0",
                                                 ["Queue & playlists", "Chapters & bookmarks",
                                                  "Subtitles studio", "Audio / video studio"]))
        self._add(layout, box)
        accent_box, accent_layout = self._panel("Accent colour")
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        self.swatches: list[QPushButton] = []
        current = self.hub.settings.get("accent", "Amber Orange")
        for index, (name, value) in enumerate(ACCENTS.items()):
            button = QPushButton()
            button.setObjectName("Swatch")
            button.setCheckable(True)
            button.setFixedSize(36, 26)
            button.setToolTip(name)
            button.setChecked(name == current)
            button.setStyleSheet(
                f"QPushButton#Swatch {{ background:{value}; border:2px solid "
                f"{theme().text if name == current else theme().border}; border-radius:4px; }}"
                "QPushButton#Swatch:hover { border-color:" + theme().text + "; }")
            button.clicked.connect(lambda checked=False, n=name, v=value: self._set_accent(n, v))
            grid.addWidget(button, index // 5, index % 5)
            self.swatches.append(button)
        custom = QPushButton("  Custom…")
        custom.setProperty("variant", "outline")
        custom.setIcon(IconFactory.icon("edit", 12, theme().text, theme().accent))
        custom.clicked.connect(self._pick_accent)
        grid.addWidget(custom, 2, 0, 1, 5)
        accent_layout.addLayout(grid)
        accent_layout.addWidget(self._hint("Nine curated Figma swatches plus a free colour picker. "
                                           "Geometry stays rectangular with 4–6 px corners."))
        self._add(layout, accent_box)
        action_box, action_layout = self._panel("Toolbar")
        toolbar = QPushButton("  Customize player…")
        toolbar.setProperty("variant", "outline")
        toolbar.setIcon(IconFactory.icon("grip", 13, theme().text, theme().accent))
        toolbar.clicked.connect(self.toolbarRequested)
        action_layout.addWidget(toolbar, alignment=Qt.AlignmentFlag.AlignLeft)
        action_layout.addWidget(self._hint("Drag widgets into the bottom control bar. "
                                           "The layout is stored with the active profile."))
        self._add(layout, action_box)
        self._register("interface", "theme", "accent", "colour", "font", "visualizer",
                       "sidebar", "toolbar", "opacity")

    def _restyle_self(self) -> None:
        t = theme()
        self.setStyleSheet(f"QDialog#SettingsRoot {{ background:{t.canvas}; border:1px solid {t.border}; }}")
        if hasattr(self, "rail"):
            self.rail.setStyleSheet(f"background:{t.sidebar}; border-right:1px solid {t.border};")
        for button in getattr(self, "swatches", []):
            val = ACCENTS.get(button.toolTip(), t.accent)
            border = t.text if button.isChecked() else t.border
            button.setStyleSheet(
                f"QPushButton#Swatch {{ background:{val}; border:2px solid {border}; border-radius:4px; }}"
                f"QPushButton#Swatch:hover {{ border-color:{t.text}; }}")

    def _theme_changed(self) -> None:
        self.hub.settings.set("theme", self.theme_combo.currentData())
        self.themeChanged.emit()
        self._restyle_self()

    def _set_accent(self, name: str, value: str) -> None:
        self.hub.settings.set("accent", name)
        self.hub.settings.set("custom_accent", "")
        for button in self.swatches:
            button.setChecked(button.toolTip() == name)
        self.themeChanged.emit()
        self._restyle_self()

    def _pick_accent(self) -> None:
        current = QColor(self.hub.settings.get("custom_accent") or theme().accent)
        colour = QColorDialog.getColor(current, self, "Custom accent")
        if not colour.isValid():
            return
        self.hub.settings.set("custom_accent", colour.name())
        for button in self.swatches:
            button.setChecked(False)
        self.themeChanged.emit()
        self._restyle_self()

    def _change_language(self, code: str) -> None:
        self.hub.settings.set("language", code)
        set_language(code)
        self.languageChanged.emit(code)

    def retranslate(self) -> None:
        translate_widget_tree(self)
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if translator().is_rtl
            else Qt.LayoutDirection.LeftToRight)
        self._select(self._active_category)

    def _build_privacy(self) -> None:
        _, _, layout = self._page("privacy")
        box, form, outer = self._form_panel("Playback history")
        form.addRow("Remember positions", self._check("resume_enabled",
                                                       "Store exact playback position", True))
        form.addRow("Recent searches", self._check("remember_searches",
                                                    "Keep library search history", True))
        outer.addWidget(self._hint("Watch history powers Continue Watching, resume prompts and "
                                   "the progress badges. Clearing it cannot be undone."))
        clear_history = QPushButton("Clear watch history")
        clear_history.setProperty("variant", "outline")
        clear_history.clicked.connect(self._clear_history)
        outer.addWidget(clear_history, alignment=Qt.AlignmentFlag.AlignLeft)
        self._add(layout, box)
        box2, _, outer2 = self._form_panel("Local data")
        row = QHBoxLayout()
        for text, slot in (("Clear thumbnail cache", self._clear_thumbs),
                           ("Open data folder", self._open_data),
                           ("Reset all settings", self._reset_settings)):
            button = QPushButton(text)
            button.setProperty("variant", "pill")
            button.clicked.connect(slot)
            row.addWidget(button)
        row.addStretch(1)
        outer2.addLayout(row)
        outer2.addWidget(self._hint(f"Database: {DATA_DIR / 'media_state.db'}  ·  "
                                    "All data stays on this computer."))
        self._add(layout, box2)
        self._register("privacy", "history", "cache", "reset", "data", "search history")

    def _clear_history(self) -> None:
        dialog = ConfirmDialog("Clear watch history",
                               "Delete every resume point, watch percentage and recent item?",
                               self, "Clear history", danger=True)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.hub.db.execute("DELETE FROM watch_history")
            self.hub.db.execute("UPDATE playlist_items SET watch_position=0, watch_percent=0")
            self.applied.setText(tr("Watch history cleared.", "Watch history cleared."))
            self.libraryChanged.emit()

    def _clear_thumbs(self) -> None:
        count = thumbnails.clear_cache() if hasattr(thumbnails, "clear_cache") else 0
        self.applied.setText(tr("Thumbnail cache cleared.", "Thumbnail cache cleared."))
        self.applied.setStyleSheet(f"color:{theme().accent};")

    def _open_data(self) -> None:
        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(DATA_DIR)))

    def _reset_settings(self) -> None:
        dialog = ConfirmDialog("Reset settings",
                               "Restore every setting to its factory default? "
                               "Your media library is kept.", self, "Reset", danger=True)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        from ...db.repositories.settings import DEFAULT_SETTINGS
        for key, value in DEFAULT_SETTINGS.items():
            self.hub.settings.set(key, value)
        self.applied.setText(tr("Settings restored.", "Settings restored."))
        self.themeChanged.emit()
        self.libraryChanged.emit()

    def _build_controls(self) -> None:
        _, _, layout = self._page("controls")
        box, form, outer = self._form_panel("Keyboard")
        form.addRow("Shortcut map", self._button_row("Open keyboard shortcuts…",
                                                      self.hotkeysRequested.emit))
        outer.addWidget(self._hint("Every shortcut shows an OSD with its key and action. "
                                   "Search and rebind all PotPlayer defaults in the shortcut editor."))
        self._add(layout, box)
        box2, form2, outer2 = self._form_panel("Mouse")
        form2.addRow("Single click", self._check("single_click_play",
                                                  "Play / pause", True))
        form2.addRow("Wheel", self._combo("wheel_action", ["volume", "seek"], "volume",
                                          ["Volume", "Seek"]))
        form2.addRow("Seek step", self._spin("seek_step", 1, 60, " s", 5))
        outer2.addWidget(self._hint("Double-click: fullscreen  ·  Middle-click: play/pause  ·  "
                                    "Ctrl+wheel: seek  ·  Alt+wheel: zoom"))
        self._add(layout, box2)
        box3, form3, _ = self._form_panel("On-screen display")
        form3.addRow("Performance OSD", self._button_row("Open with Tab", lambda: None))
        form3.addRow("OSD duration", self._spin("osd_duration", 700, 6000, " ms", 1700, 100))
        self._add(layout, box3)
        self._register("controls", "keyboard", "mouse", "wheel", "seek step", "osd")

    def _button_row(self, text: str, slot) -> QPushButton:
        button = QPushButton(text)
        button.setProperty("variant", "outline")
        button.clicked.connect(slot)
        return button

    def _build_profiles(self) -> None:
        _, _, layout = self._page("profiles")
        box, outer = self._panel("Workspace profiles")
        self.profile_list = QVBoxLayout()
        self.profile_list.setSpacing(4)
        outer.addLayout(self.profile_list)
        row = QHBoxLayout()
        new = QPushButton("  New profile")
        new.setProperty("variant", "outline")
        new.setIcon(IconFactory.icon("plus", 12, theme().text, theme().accent))
        new.clicked.connect(self._new_profile)
        row.addWidget(new)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addWidget(self._hint("Profiles store theme, accent, toolbar layout and media defaults. "
                                   "Switch them from the main menu or here."))
        self._add(layout, box)
        self._refresh_profiles()
        self._register("profiles", "profile", "workspace", "theme preset")

    def _refresh_profiles(self) -> None:
        while self.profile_list.count():
            item = self.profile_list.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        active = self.hub.settings.get("default_profile", "Movies")
        for row in self.hub.settings.profiles():
            card = QWidget()
            card.setObjectName("Elevated")
            h = QHBoxLayout(card)
            h.setContentsMargins(10, 7, 8, 7)
            name = QLabel(str(row["name"]))
            name.setObjectName("Title")
            h.addWidget(name)
            if row["name"] == active:
                badge = QLabel("ACTIVE")
                badge.setObjectName("Badge")
                h.addWidget(badge)
            h.addStretch(1)
            if row["name"] != active:
                apply = QPushButton("Apply")
                apply.setProperty("variant", "pill")
                apply.clicked.connect(lambda checked=False, n=row["name"]: self._apply_profile(n))
                h.addWidget(apply)
            self.profile_list.addWidget(card)

    def _apply_profile(self, name: str) -> None:
        self.hub.settings.apply_profile(name)
        if hasattr(self, "profile_hint"):
            self.profile_hint.setText(tr("Profile: ", "Profile: ") + name)
        self.profileApplied.emit(name)
        self._refresh_profiles()
        self._restyle_self()
        self.applied.setText(tr("Profile “{name}” applied.",
                                "Profile “{name}” applied.").format(name=name))

    def _new_profile(self) -> None:
        from PyQt6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, "New profile", "Profile name:")
        if not ok or not name.strip():
            return
        self.hub.settings.create_profile(name.strip(), {
            "theme": self.hub.settings.get("theme", "Dark"),
            "accent": self.hub.settings.get("accent", "Amber Orange"),
            "volume": self.hub.settings.get_int("volume", 82),
        })
        self._refresh_profiles()

    def _build_playback(self) -> None:
        _, _, layout = self._page("playback")
        box, form, outer = self._form_panel("Transport")
        form.addRow("Default speed", self._combo("default_speed",
                                                 ["0.75", "1.0", "1.25", "1.5", "2.0"], "1.0",
                                                 ["0.75×", "1.0×", "1.25×", "1.5×", "2.0×"]))
        form.addRow("Seek step", self._spin("seek_step", 1, 60, " s", 5))
        form.addRow("Repeat", self._combo("repeat_mode", ["off", "one", "all"], "off",
                                          ["Off", "One item", "All items"]))
        form.addRow("Shuffle", self._check("shuffle", "Randomise queue order"))
        form.addRow("After playback", self._combo("after_playback",
                                                  ["Nothing", "Next item", "Close player",
                                                   "Repeat", "Sleep"],
                                                  "Nothing"))
        self._add(layout, box)
        box2, form2, outer2 = self._form_panel("Quality")
        form2.addRow("Performance preset", self._combo("performance_preset",
                                                       ["Fast", "Balanced", "High Quality (gpu-hq)"],
                                                       "High Quality (gpu-hq)"))
        form2.addRow("Hardware decoding", self._combo("hwdec", ["auto", "no", "vaapi", "nvdec"],
                                                      "auto",
                                                      ["Auto", "Off", "VA-API", "NVDEC"]))
        form2.addRow("HDR tone mapping", self._combo("hdr_mode", HDR_MODES, "Auto"))
        form2.addRow("Deband", self._check("deband", "Remove colour banding", True))
        form2.addRow("Interpolation", self._check("interpolation",
                                                   "Display-resample motion smoothing"))
        outer2.addWidget(self._hint("Presets update libmpv's scale filters live. "
                                    "Preview mode remembers them for the next real session."))
        self._add(layout, box2)
        box3, form3, outer3 = self._form_panel("Series")
        form3.addRow("Skip intro", self._spin("skip_intro", 0, 600, " s", 0))
        form3.addRow("Skip outro", self._spin("skip_outro", 0, 600, " s", 0))
        form3.addRow("Sleep timer", self._combo("sleep_timer",
                                                ["0", "15", "30", "45", "60", "90"], "0",
                                                ["Off", "15 minutes", "30 minutes",
                                                 "45 minutes", "60 minutes", "90 minutes"]))
        self._add(layout, box3)
        self._register("playback", "speed", "seek", "repeat", "shuffle", "after playback",
                       "quality", "hardware", "hdr", "deband", "interpolation", "intro",
                       "outro", "sleep")

    def _build_video(self) -> None:
        _, _, layout = self._page("video")
        box, form, outer = self._form_panel("Picture")
        self.picture_sliders = {}
        for name, minimum, maximum, value in (
                ("Hue", -100, 100, 0), ("Brightness", -100, 100, 0),
                ("Contrast", -100, 100, 0), ("Saturation", -100, 100, 0),
                ("Gamma", -100, 100, 0), ("Sharpen sigma", 0, 300, 0)):
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(minimum, maximum)
            slider.setValue(value)
            slider.valueChanged.connect(self._picture_changed)
            self.picture_sliders[name] = slider
            form.addRow(name, slider)
        reset = QPushButton("Reset picture")
        reset.setProperty("variant", "pill")
        reset.clicked.connect(self._reset_picture)
        outer.addWidget(reset, alignment=Qt.AlignmentFlag.AlignLeft)
        self._add(layout, box)
        box2, form2, outer2 = self._form_panel("Render")
        form2.addRow("HDR mode", self._combo("hdr_mode", HDR_MODES, "Auto"))
        form2.addRow("Deband", self._check("deband", "Banding removal", True))
        form2.addRow("Interpolation", self._check("interpolation", "display-resample"))
        form2.addRow("Aspect ratio", self._combo("aspect", ["Auto", "16:9", "4:3", "21:9", "1:1"],
                                                 "Auto"))
        outer2.addWidget(self._hint("Hardware decode and scale filters follow the Performance preset. "
                                    "Tone mapping is passed to libmpv when a real surface is active."))
        self._add(layout, box2)
        self._register("video", "picture", "hue", "brightness", "contrast", "saturation",
                       "gamma", "sharpen", "aspect", "hdr")

    def _picture_changed(self, *_args) -> None:
        values = {name.lower().split()[0]: float(slider.value())
                  for name, slider in self.picture_sliders.items()}
        self.controller.apply_video_adjustments(values)

    def _reset_picture(self) -> None:
        for slider in self.picture_sliders.values():
            slider.blockSignals(True)
            slider.setValue(0)
            slider.blockSignals(False)
        self._picture_changed()

    def _build_audio(self) -> None:
        _, _, layout = self._page("audio")
        box, form, outer = self._form_panel("Output")
        devices = self.controller.audio_devices_list() or [{"name": "auto",
                                                             "description": "Automatic"}]
        device_combo = QComboBox()
        current = self.hub.settings.get("audio_output", "auto")
        for device in devices:
            device_combo.addItem(device.get("description") or device.get("name") or "Output",
                                 device.get("name") or "auto")
        index = device_combo.findData(current)
        device_combo.setCurrentIndex(max(0, index))
        device_combo.currentIndexChanged.connect(
            lambda _i, c=device_combo: self._save("audio_output", c.currentData()))
        form.addRow("Audio device", device_combo)
        form.addRow("Exclusive mode", self._check("audio_exclusive",
                                                  "Reserve the device for AR Player"))
        form.addRow("Volume maximum", self._spin("volume_max", 100, 200, " %", 200))
        self._add(layout, box)
        box2, form2, outer2 = self._form_panel("Processing")
        form2.addRow("Loudness normalization", self._check("loudness",
                                                            "dynaudnorm · target -15 LUFS"))
        form2.addRow("Night mode", self._check("night_mode", "Dialogue-safe compression"))
        form2.addRow("Noise reduction", self._check("noise_reduction", "afftdn speech filter"))
        form2.addRow("Spatial audio", self._check("spatial", "Stereo widening"))
        outer2.addWidget(self._hint("Volume boosts up to 200% with the tapered cone slider."))
        self._add(layout, box2)
        eq_box, eq_layout = self._panel("Equalizer preview")
        self.eq_preview = EqualizerWidget()
        eq_layout.addWidget(self.eq_preview)
        self._add(layout, eq_box)
        self._register("audio", "output", "device", "exclusive", "volume", "loudness",
                       "night", "noise", "spatial", "equalizer")

    def _build_subtitles(self) -> None:
        _, _, layout = self._page("subtitles")
        box, form, outer = self._form_panel("Typography")
        form.addRow("Font family", self._line("subtitle_font", "Inter"))
        form.addRow("Size mode", self._combo("subtitle_size_mode", ["Relative", "Exact px"],
                                             "Relative"))
        form.addRow("Size", self._spin("subtitle_size", 50, 300, " %", 100))
        row = QHBoxLayout()
        self.subtitle_colour = QPushButton()
        self.subtitle_colour.setFixedSize(34, 24)
        self.subtitle_colour.setStyleSheet(
            f"background:{self.hub.settings.get('subtitle_color', '#EFEFEF')};"
            f"border:1px solid {theme().border}; border-radius:3px;")
        self.subtitle_colour.clicked.connect(self._pick_subtitle_colour)
        row.addWidget(self.subtitle_colour)
        row.addWidget(self._spin("subtitle_opacity", 20, 100, " %", 100))
        row.addStretch(1)
        wrapper = QWidget()
        wrapper.setLayout(row)
        form.addRow("Text colour / opacity", wrapper)
        form.addRow("Outline", self._spin("subtitle_outline", 0, 8, " px", 2))
        form.addRow("Shadow", self._check("subtitle_shadow", "Soft drop shadow", True))
        form.addRow("Vertical position", self._spin("subtitle_position", 2, 98, " %", 94))
        form.addRow("Override ASS styles", self._check("subtitle_override_ass",
                                                       "Use AR Player typography for embedded ASS"))
        self._add(layout, box)
        box2, form2, outer2 = self._form_panel("Pairing & encoding")
        form2.addRow("Auto-load match", self._combo("subtitle_autoload",
                                                    ["Off", "Any title", "Contains title",
                                                     "Title with extra characters", "Exact title match"],
                                                    "Any title"))
        form2.addRow("Encoding", self._combo("subtitle_encoding",
                                             ["auto", "utf-8", "cp1256", "windows-1252", "utf-16"],
                                             "auto", ["Auto detect", "UTF-8", "Windows Arabic (cp1256)",
                                                      "Western (cp1252)", "UTF-16"]))
        batch = QPushButton("  Batch subtitle pairing…")
        batch.setProperty("variant", "outline")
        batch.setIcon(IconFactory.icon("subtitles_studio", 13, theme().text, theme().accent))
        batch.clicked.connect(self.batchSubtitlesRequested)
        outer2.addWidget(batch, alignment=Qt.AlignmentFlag.AlignLeft)
        outer2.addWidget(self._hint("3-scope pairing: this file, this folder or this playlist. "
                                    "Pairs are stored permanently in subtitle_assignments."))
        self._add(layout, box2)
        self._register("subtitles", "font", "size", "colour", "outline", "shadow", "position",
                       "encoding", "pairing", "ass", "auto-load")

    def _line(self, key: str, default: str = "") -> QLineEdit:
        edit = QLineEdit(self.hub.settings.get(key, default))
        edit.editingFinished.connect(lambda e=edit, k=key: self._save(k, e.text()))
        return edit

    def _pick_subtitle_colour(self) -> None:
        colour = QColorDialog.getColor(QColor(self.hub.settings.get("subtitle_color", "#EFEFEF")),
                                       self, "Subtitle colour")
        if colour.isValid():
            self.hub.settings.set("subtitle_color", colour.name())
            self.subtitle_colour.setStyleSheet(
                f"background:{colour.name()}; border:1px solid {theme().border}; border-radius:3px;")

    def _build_library(self) -> None:
        _, _, layout = self._page("library")
        box, outer = self._panel("Library folders")
        self.roots_layout = QVBoxLayout()
        self.roots_layout.setSpacing(3)
        outer.addLayout(self.roots_layout)
        row = QHBoxLayout()
        add = QPushButton("  Add folder")
        add.setProperty("variant", "outline")
        add.setIcon(IconFactory.icon("plus", 12, theme().text, theme().accent))
        add.clicked.connect(self._add_root)
        row.addWidget(add)
        scan = QPushButton("  Rescan library")
        scan.setProperty("variant", "outline")
        scan.setIcon(IconFactory.icon("recent", 12, theme().text, theme().accent))
        scan.clicked.connect(self._rescan)
        row.addWidget(scan)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addWidget(self._hint("The indexer runs in a QThreadPool worker and groups episodes "
                                   "from S01E02, 1x02 and folder names. ffprobe reads duration and "
                                   "codecs; mutagen supplies music tags and cover art."))
        self._add(layout, box)
        self._refresh_roots()
        box2, form, outer2 = self._form_panel("Display")
        form.addRow("Library layout", self._combo("library_view", ["grid", "list"], "grid",
                                                  ["Grid view", "List view"]))
        form.addRow("Thumbnail cache", self._spin("thumbnail_cache_mb", 100, 4000, " MB", 500, 50))
        self._add(layout, box2)
        self._register("library", "folder", "index", "rescan", "cache", "thumbnail",
                       "grid", "list")

    def _refresh_roots(self) -> None:
        while self.roots_layout.count():
            item = self.roots_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for row in self.hub.library.roots():
            card = QWidget()
            card.setObjectName("Elevated")
            h = QHBoxLayout(card)
            h.setContentsMargins(9, 5, 6, 5)
            label = QLabel(f"{row['path']}  ·  {row['kind']}")
            label.setObjectName("Muted")
            h.addWidget(label, 1)
            remove = QPushButton()
            remove.setProperty("variant", "ghost")
            remove.setIcon(IconFactory.icon("trash", 12, theme().muted, theme().accent))
            remove.setToolTip("Remove folder")
            remove.clicked.connect(lambda checked=False, p=row["path"]: self._remove_root(p))
            h.addWidget(remove)
            self.roots_layout.addWidget(card)

    def _add_root(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Add library folder", str(Path.home()))
        if path:
            self.hub.library.add_root(path)
            self._refresh_roots()
            self.libraryChanged.emit()

    def _remove_root(self, path: str) -> None:
        self.hub.library.remove_root(path)
        self._refresh_roots()
        self.libraryChanged.emit()

    def _rescan(self) -> None:
        self.libraryChanged.emit()
        self.applied.setText(tr("Library scan queued in the background.",
                                "Library scan queued in the background."))
        self.applied.setStyleSheet(f"color:{theme().accent};")

    def _build_network(self) -> None:
        _, _, layout = self._page("network")
        box, form, outer = self._form_panel("IPTV")
        self.source_count = QLabel("")
        self.source_count.setObjectName("Muted")
        sources = self.hub.db.query("SELECT COUNT(*) AS n FROM iptv_sources")[0]["n"]
        channels = self.hub.db.query("SELECT COUNT(*) AS n FROM iptv_channels")[0]["n"]
        self.source_count.setText(
            tr("{sources} sources  ·  {channels} channels cached",
               "{sources} sources  ·  {channels} channels cached").format(
                   sources=sources, channels=channels))
        outer.insertWidget(0, self.source_count)
        add = QPushButton("  Add network stream…")
        add.setProperty("variant", "outline")
        add.setIcon(IconFactory.icon("plus", 12, theme().text, theme().accent))
        add.clicked.connect(self._add_stream)
        form.addRow("Sources", add)
        form.addRow("EPG / XMLTV URL", self._line("epg_url", ""))
        form.addRow("Auto-reconnect", self._check("iptv_reconnect", "Retry dropped streams", True))
        outer.addWidget(self._hint("M3U/M3U8 playlists are parsed locally. Optional XMLTV gives "
                                   "now/next data in the Network library. yt-dlp powers network URLs "
                                   "when installed."))
        self._add(layout, box)
        box2, form2, outer2 = self._form_panel("Behaviour")
        form2.addRow("Cache network streams", self._check("network_cache",
                                                          "Buffer ahead for unstable sources", True))
        form2.addRow("User agent", self._line("network_user_agent", "AR-Player/1.0"))
        self._add(layout, box2)
        self._register("network", "iptv", "stream", "url", "epg", "reconnect", "xmltv")

    def _add_stream(self) -> None:
        dialog = AddStreamDialog(self.hub, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.source_count.setText(tr("Source added. Open Network in the library.",
                                         "Source added. Open Network in the library."))
            self.libraryChanged.emit()

    def _build_performance(self) -> None:
        _, _, layout = self._page("performance")
        box, form, outer = self._form_panel("Renderer")
        form.addRow("Preset", self._combo("performance_preset",
                                          ["Fast", "Balanced", "High Quality (gpu-hq)"],
                                          "High Quality (gpu-hq)"))
        form.addRow("Hardware decode", self._combo("hwdec", ["auto", "no", "vaapi", "nvdec"],
                                                   "auto", ["Auto", "Off", "VA-API", "NVDEC"]))
        form.addRow("Frame cache", self._spin("cache_seconds", 1, 30, " s", 4))
        self._add(layout, box)
        box2, _, outer2 = self._form_panel("Diagnostics")
        state = self.controller.state()
        for name, value in (("Backend", state.get("backend")),
                            ("Hardware decode", state.get("hwdec")),
                            ("Dropped frames", state.get("dropped")),
                            ("Cache", state.get("cache")),
                            ("Database schema", f"v{self.hub.db.schema_version}")):
            row = QHBoxLayout()
            key = QLabel(name)
            key.setObjectName("Muted")
            val = QLabel(str(value))
            row.addWidget(key)
            row.addStretch(1)
            row.addWidget(val)
            outer2.addLayout(row)
        outer2.addWidget(self._hint("Press Tab during playback for the live performance OSD: "
                                    "container, codecs, resolution, FPS, bitrate, dropped frames, "
                                    "hwdec-current and cache."))
        self._add(layout, box2)
        self._register("performance", "renderer", "decode", "cache", "dropped", "diagnostics",
                       "preset")

    def _build_recording(self) -> None:
        _, _, layout = self._page("recording")
        box, form, outer = self._form_panel("Destinations")
        rec = QHBoxLayout()
        self.record_dir = QLineEdit(self.hub.settings.get("recording_dir", ""))
        self.record_dir.setPlaceholderText(str(DATA_DIR / "recordings"))
        self.record_dir.editingFinished.connect(
            lambda: self._save("recording_dir", self.record_dir.text()))
        rec.addWidget(self.record_dir, 1)
        browse = QPushButton("…")
        browse.setFixedWidth(32)
        browse.clicked.connect(lambda: self._browse_dir(self.record_dir, "recording_dir"))
        rec.addWidget(browse)
        wrapper = QWidget()
        wrapper.setLayout(rec)
        form.addRow("Clip folder", wrapper)
        shot = QHBoxLayout()
        self.shot_dir = QLineEdit(self.hub.settings.get("screenshot_dir", ""))
        self.shot_dir.setPlaceholderText(str(Path.home() / "Pictures" / "AR Player"))
        self.shot_dir.editingFinished.connect(
            lambda: self._save("screenshot_dir", self.shot_dir.text()))
        shot.addWidget(self.shot_dir, 1)
        browse2 = QPushButton("…")
        browse2.setFixedWidth(32)
        browse2.clicked.connect(lambda: self._browse_dir(self.shot_dir, "screenshot_dir"))
        shot.addWidget(browse2)
        wrapper2 = QWidget()
        wrapper2.setLayout(shot)
        form.addRow("Screenshot folder", wrapper2)
        form.addRow("Recording format", self._combo("recording_format", ["mkv", "mp4"], "mkv",
                                                    ["Matroska (.mkv)", "MP4 (.mp4)"]))
        outer.addWidget(self._hint("Recording uses FFmpeg stream copy from the current position, "
                                   "or generates a short test clip for preview content."))
        self._add(layout, box)
        box2, _, outer2 = self._form_panel("Quick actions")
        row = QHBoxLayout()
        for text, slot in (("Take screenshot", self._screenshot),
                           ("Start / stop recording", self._record),
                           ("Clear thumbnail cache", self._clear_thumbs)):
            button = QPushButton(text)
            button.setProperty("variant", "pill")
            button.clicked.connect(slot)
            row.addWidget(button)
        row.addStretch(1)
        outer2.addLayout(row)
        self._add(layout, box2)
        self._register("recording", "record", "clip", "screenshot", "folder", "format")

    def _browse_dir(self, edit: QLineEdit, key: str) -> None:
        path = QFileDialog.getExistingDirectory(self, "Choose folder", str(Path.home()))
        if path:
            edit.setText(path)
            self._save(key, path)

    def _screenshot(self) -> None:
        from ...services.screenshots import save_screenshot
        path = save_screenshot(self.controller, self.hub.settings.get("screenshot_dir") or None)
        message = (tr("Screenshot saved: {name}", "Screenshot saved: {name}").format(
            name=path.name) if path else tr("Screenshot failed.", "Screenshot failed."))
        self.applied.setText(message)
        self.applied.setStyleSheet(f"color:{theme().accent};")

    def _record(self) -> None:
        self.applied.setText(tr("Use Alt+C during playback to start or stop a clip.",
                                "Use Alt+C during playback to start or stop a clip."))
        self.applied.setStyleSheet(f"color:{theme().accent};")

    def _build_extensions(self) -> None:
        _, _, layout = self._page("extensions")
        box, outer = self._panel("System components")
        ytdlp = shutil.which("yt-dlp") is not None
        py = shutil.which("python3") or "python3"
        rows = [
            ("libmpv", libmpv_available(), "Render API video surface",
             install_hint()),
            ("FFmpeg / ffprobe", ffmpeg_available(), "Metadata, thumbnails, screenshots, recording",
             "Install ffmpeg with your package manager."),
            ("yt-dlp", ytdlp, "Network URL extraction for mpv",
             "Optional: pip install yt-dlp"),
            ("python-mpv", _module("mpv"), "libmpv Python binding", "pip install python-mpv"),
            ("PyQt6", _module("PyQt6"), "Window and widget toolkit", "pip install PyQt6"),
            ("pysubs2", _module("pysubs2"), "Advanced subtitle parsing",
             "pip install pysubs2 (built-in SRT/ASS parser is used otherwise)"),
            ("mutagen", _module("mutagen"), "Music tags and cover art", "pip install mutagen"),
        ]
        for name, ok, description, hint in rows:
            card = QWidget()
            card.setObjectName("Elevated")
            h = QHBoxLayout(card)
            h.setContentsMargins(10, 7, 10, 7)
            dot = QLabel("●")
            dot.setStyleSheet(f"color:{theme().success if ok else theme().danger};")
            h.addWidget(dot)
            title = QLabel(name)
            title.setObjectName("Title")
            h.addWidget(title)
            meta = QLabel(description)
            meta.setObjectName("Tiny")
            h.addWidget(meta, 1)
            status = QLabel("Ready" if ok else "Missing")
            status.setStyleSheet(f"color:{theme().success if ok else theme().danger};")
            h.addWidget(status)
            card.setToolTip(hint)
            outer.addWidget(card)
        outer.addWidget(self._hint("Missing components never crash the app. A friendly install dialog "
                                   "appears at startup and the preview engine keeps the interface usable."))
        self._add(layout, box)
        self._register("extensions", "libmpv", "ffmpeg", "yt-dlp", "python", "pysubs2", "mutagen",
                       "install")


def _module(name: str) -> bool:
    import importlib.util
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False
