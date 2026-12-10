"""Three-scope subtitle pairing table: file, folder or playlist.

The dialog scans sibling folders for ``.srt`` / ``.ass`` files, guesses an
episode pairing from the file names, and stores the result in
``subtitle_assignments`` so it survives restarts.
"""
from __future__ import annotations

import re
import urllib.request
from pathlib import Path

from PyQt6.QtCore import QObject, QRunnable, Qt, QThreadPool, pyqtSignal
from PyQt6.QtWidgets import (QButtonGroup, QComboBox, QFileDialog, QHBoxLayout,
                             QHeaderView, QLabel, QLineEdit, QPushButton,
                             QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ...constants import CACHE_DIR, SUBTITLE_EXTENSIONS
from ...db.repositories import RepositoryHub
from ..theme import theme
from ..theme.icons import IconFactory
from .dialogs import FramedDialog


class _FetchSignals(QObject):
    done = pyqtSignal(str)
    failed = pyqtSignal(str)


class _SubtitleFetch(QRunnable):
    """Download a subtitle link into the cache (used by *From Link…*)."""

    def __init__(self, url: str) -> None:
        super().__init__()
        self.url = url
        self.signals = _FetchSignals()

    def run(self) -> None:
        try:
            request = urllib.request.Request(
                self.url, headers={"User-Agent": "AR-Player/1.0 (+subtitle pairing)"})
            with urllib.request.urlopen(request, timeout=15) as response:  # noqa: S310
                data = response.read(8 * 1024 * 1024)
            name = Path(self.url.split("?")[0]).name or "downloaded.srt"
            if not Path(name).suffix:
                name += ".srt"
            target = CACHE_DIR / "subtitles" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            self.signals.done.emit(str(target))
        except Exception as exc:  # network and disk errors are user-facing
            self.signals.failed.emit(str(exc))


def _episode_code(text: str) -> tuple[int, int] | None:
    lowered = text.lower()
    patterns = [r"s(\d{1,2})[\s._-]*e(\d{1,3})", r"(\d{1,2})x(\d{1,3})",
                r"season[\s._-]*(\d{1,2})[\s._-]*episode[\s._-]*(\d{1,3})"]
    for pattern in patterns:
        match = re.search(pattern, lowered)
        if match:
            return int(match.group(1)), int(match.group(2))
    return None


def _episode_only(text: str) -> int | None:
    lowered = Path(text).stem.lower()
    match = re.search(r"(?:^|[^a-z])e(?:p|pisode)?[\s._-]*(\d{1,3})(?:[^0-9]|$)", lowered)
    if match:
        return int(match.group(1))
    match = re.search(r"(?:^|[^0-9])(\d{1,3})(?:[^0-9]|$)", lowered)
    return int(match.group(1)) if match else None


class SubtitleBatchDialog(FramedDialog):
    """Pair every episode in a scope with a subtitle file."""

    saved = pyqtSignal(int)

    def __init__(self, hub: RepositoryHub, media: dict | None = None, parent=None) -> None:
        super().__init__(
            "Subtitle Pairing", "Match episodes to .srt / .ass files — saved permanently",
            parent, width=820, height=660)
        self.hub = hub
        self.media = dict(media or {})
        self._rows: list[dict] = []
        self._options: list[str] = []
        self._build()
        self._reload_scope()

    # -- construction ----------------------------------------------------
    def _build(self) -> None:
        scope_row = QHBoxLayout()
        scope_row.setSpacing(4)
        scope_row.addWidget(QLabel("Apply to"))
        self.scope_group = QButtonGroup(self)
        self.scope_group.setExclusive(True)
        self.scope_buttons: dict[str, QPushButton] = {}
        for key, label in (("file", "To This File"), ("folder", "To This Folder"),
                           ("playlist", "To This Playlist")):
            button = QPushButton(label)
            button.setCheckable(True)
            button.setProperty("variant", "pill")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda checked=False, k=key: self._set_scope(k))
            self.scope_group.addButton(button)
            self.scope_buttons[key] = button
            scope_row.addWidget(button)
        scope_row.addStretch(1)
        self.body_layout.addLayout(scope_row)

        source_row = QHBoxLayout()
        source_row.setSpacing(8)
        source_row.addWidget(QLabel("Source"))
        self.source = QComboBox()
        self.source.addItems(["From Computer", "From OpenSubtitles", "From Link…"])
        self.source.currentIndexChanged.connect(self._source_changed)
        source_row.addWidget(self.source, 1)
        self.scan_button = QPushButton("  Scan folder")
        self.scan_button.setProperty("variant", "outline")
        self.scan_button.setIcon(IconFactory.icon("folder", 13, theme().text, theme().accent))
        self.scan_button.clicked.connect(self._scan_folder)
        source_row.addWidget(self.scan_button)
        self.body_layout.addLayout(source_row)

        self.link_row = QWidget()
        link_layout = QHBoxLayout(self.link_row)
        link_layout.setContentsMargins(0, 0, 0, 0)
        link_layout.setSpacing(8)
        self.link_edit = QLineEdit()
        self.link_edit.setPlaceholderText("https://example.com/episode.srt")
        link_layout.addWidget(self.link_edit, 1)
        self.fetch_button = QPushButton("Fetch")
        self.fetch_button.setProperty("variant", "outline")
        self.fetch_button.clicked.connect(self._fetch_link)
        link_layout.addWidget(self.fetch_button)
        self.link_row.hide()
        self.body_layout.addWidget(self.link_row)

        self.hint = QLabel("")
        self.hint.setObjectName("Tiny")
        self.hint.setWordWrap(True)
        self.body_layout.addWidget(self.hint)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Episode", "", "Subtitle file"])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(1, 28)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.body_layout.addWidget(self.table, 1)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(8)
        preset_row.addWidget(QLabel("Preset"))
        self.preset = QComboBox()
        self.preset.setEditable(True)
        self.preset.addItems(["Default Preset", "Anime", "Foreign Dialogue", "+ New Preset"])
        preset_row.addWidget(self.preset, 1)
        auto = QPushButton("Auto-pair episodes")
        auto.setProperty("variant", "outline")
        auto.clicked.connect(self._auto_pair)
        preset_row.addWidget(auto)
        clear = QPushButton("Clear links")
        clear.setProperty("variant", "ghost")
        clear.clicked.connect(self._clear_links)
        preset_row.addWidget(clear)
        self.body_layout.addLayout(preset_row)

        self.body_layout.addStretch(0)
        self.add_button("Cancel", False, self.reject)
        self.add_button("Save pairing", True, self._save)

    # -- data ------------------------------------------------------------
    def _set_scope(self, key: str) -> None:
        self._scope = key
        self.scope_buttons[key].setChecked(True)
        self._reload_scope()

    def _scope_key(self) -> str:
        return getattr(self, "_scope", "file")

    def _scope_rows(self) -> list[dict]:
        scope = self._scope_key()
        if scope == "file":
            rows = [self.media] if self.media else []
        elif scope == "playlist":
            active = self.hub.playlists.active_tab()
            rows = [dict(r) for r in self.hub.playlists.items(int(active["id"]))] if active else []
        else:
            series = self.media.get("series")
            if series:
                rows = [dict(r) for r in self.hub.media.series_episodes(str(series), 300)]
            else:
                parent = str(Path(str(self.media.get("path") or "")).parent)
                rows = [dict(r) for r in self.hub.db.query(
                    "SELECT * FROM media WHERE kind='video' AND path LIKE ? "
                    "ORDER BY title LIMIT 300", (parent + "%",))]
        return [row for row in rows if row.get("id")]

    def _subtitle_files(self) -> list[str]:
        folders: set[Path] = set()
        for row in self._rows:
            path = Path(str(row.get("path") or ""))
            if path.parent.is_dir():
                folders.add(path.parent)
        files: set[str] = set()
        for folder in folders:
            try:
                for candidate in folder.iterdir():
                    if candidate.is_file() and candidate.suffix.lower() in SUBTITLE_EXTENSIONS:
                        files.add(str(candidate))
            except OSError:
                continue
        extra = CACHE_DIR / "subtitles"
        if extra.is_dir():
            for candidate in extra.iterdir():
                if candidate.is_file() and candidate.suffix.lower() in SUBTITLE_EXTENSIONS:
                    files.add(str(candidate))
        return sorted(files, key=lambda p: p.lower())

    def _reload_scope(self) -> None:
        self._rows = self._scope_rows()
        self._options = self._subtitle_files()
        self.table.setRowCount(0)
        for row in self._rows:
            index = self.table.rowCount()
            self.table.insertRow(index)
            label = self._row_label(row)
            item = QTableWidgetItem(label)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.table.setItem(index, 0, item)
            link = QTableWidgetItem("—")
            link.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            link.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(index, 1, link)
            combo = QComboBox()
            combo.addItem("— none —", "")
            for path in self._options:
                combo.addItem(Path(path).name, path)
            existing = None
            try:
                existing = self.hub.subtitles.get(int(row["id"]))
            except Exception:
                existing = None
            if existing and existing["track_path"]:
                position = combo.findData(existing["track_path"])
                if position >= 0:
                    combo.setCurrentIndex(position)
            combo.currentIndexChanged.connect(
                lambda _idx, r=index: self._link_changed(r))
            self.table.setCellWidget(index, 2, combo)
        self.table.resizeRowsToContents()
        self._link_changed()
        scope = self._scope_key()
        if scope == "file" and not self._rows:
            self.set_status("Open a file first, then pair its subtitles.", True)
        elif not self._options:
            self.set_status(
                "No subtitle files found next to these episodes. Use Scan folder or From Link…")
        else:
            self.set_status(f"{len(self._options)} subtitle files available for "
                            f"{len(self._rows)} episodes.")
        self._update_hint()

    def _row_label(self, row: dict) -> str:
        season, episode = row.get("season"), row.get("episode")
        title = str(row.get("title") or Path(str(row.get("path") or "")).stem)
        if season is not None and episode is not None:
            return f"S{int(season):02d}E{int(episode):02d}  ·  {title}"
        code = _episode_code(title)
        if code:
            return f"S{code[0]:02d}E{code[1]:02d}  ·  {title}"
        return title

    def _combo(self, index: int) -> QComboBox | None:
        widget = self.table.cellWidget(index, 2)
        return widget if isinstance(widget, QComboBox) else None

    def _link_changed(self, *_args) -> None:
        for index in range(self.table.rowCount()):
            combo = self._combo(index)
            item = self.table.item(index, 1)
            if combo is None or item is None:
                continue
            linked = bool(combo.currentData())
            item.setText("=" if linked else "—")
            item.setForeground(Qt.GlobalColor.transparent)
            if linked:
                from PyQt6.QtGui import QColor
                item.setForeground(QColor(theme().accent))

    # -- actions ---------------------------------------------------------
    def _source_changed(self, index: int) -> None:
        self.link_row.setVisible(index == 2)
        self._update_hint()

    def _update_hint(self) -> None:
        index = self.source.currentIndex()
        if index == 1:
            self.hint.setText(
                "OpenSubtitles search uses the public REST API. Add OPENSUBTITLES_API_KEY "
                "to your environment (or paste a downloaded file with From Link…) so the "
                "player can look up matches for this series.")
        elif index == 2:
            self.hint.setText(
                "Paste a direct .srt / .ass link. The file is cached locally, then offered "
                "in the pairing table for every episode in scope.")
        else:
            self.hint.setText(
                "Subtitles are matched by S01E02 / 1x02 / E02 markers, then by title words. "
                "Use the dropdown on each row to override a match.")

    def _scan_folder(self) -> None:
        start = str(Path.home())
        if self._rows:
            candidate = Path(str(self._rows[0].get("path") or "")).parent
            if candidate.is_dir():
                start = str(candidate)
        folder = QFileDialog.getExistingDirectory(self, "Folder with subtitle files", start)
        if not folder:
            return
        found = 0
        try:
            for candidate in Path(folder).iterdir():
                if candidate.is_file() and candidate.suffix.lower() in SUBTITLE_EXTENSIONS:
                    found += 1
        except OSError as exc:
            self.set_status(f"Could not read that folder: {exc}", True)
            return
        self._reload_scope()
        self.set_status(f"Scanned {folder} — {found} subtitle files found.")

    def _fetch_link(self) -> None:
        url = self.link_edit.text().strip()
        if not url:
            self.set_status("Paste a subtitle link first.", True)
            return
        local = Path(url[7:]) if url.startswith("file://") else Path(url)
        if local.is_file():
            target = CACHE_DIR / "subtitles" / local.name
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                target.write_bytes(local.read_bytes())
            except OSError as exc:
                self.set_status(f"Could not copy that file: {exc}", True)
                return
            self._reload_scope()
            self.set_status(f"Added {local.name} to the pairing list.")
            return
        if not url.startswith(("http://", "https://")):
            self.set_status("Enter an http(s) link or a local path.", True)
            return
        self.fetch_button.setEnabled(False)
        self.set_status("Fetching subtitle…")
        worker = _SubtitleFetch(url)
        worker.signals.done.connect(self._fetch_done)
        worker.signals.failed.connect(self._fetch_failed)
        self._fetch_worker = worker
        QThreadPool.globalInstance().start(worker)

    def _fetch_done(self, path: str) -> None:
        self.fetch_button.setEnabled(True)
        self._reload_scope()
        self.set_status(f"Downloaded {Path(path).name}.")

    def _fetch_failed(self, message: str) -> None:
        self.fetch_button.setEnabled(True)
        self.set_status(f"Download failed: {message}", True)

    def _auto_pair(self) -> None:
        options = self._options
        if not options or not self._rows:
            self.set_status("Nothing to pair yet — scan a folder or fetch a subtitle first.", True)
            return
        used: set[str] = set()
        paired = 0
        for index, row in enumerate(self._rows):
            combo = self._combo(index)
            if combo is None:
                continue
            code = _episode_code(self._row_label(row)) or _episode_code(
                str(row.get("path") or ""))
            season, episode = code if code else (None, None)
            title_words = [w for w in re.split(r"\W+", str(row.get("title") or "").lower())
                           if len(w) > 2]
            best, best_score = "", 0
            for option in options:
                if option in used:
                    continue
                name = Path(option).name.lower()
                score = 0
                file_code = _episode_code(name)
                if code and file_code == code:
                    score += 12
                elif episode is not None and _episode_only(name) == episode:
                    score += 8
                if any(word in name for word in title_words):
                    score += 3
                if season is not None and f"s{season:02d}" in name:
                    score += 1
                if score > best_score:
                    best_score, best = score, option
            if best and best_score >= 3:
                position = combo.findData(best)
                if position >= 0:
                    combo.setCurrentIndex(position)
                    used.add(best)
                    paired += 1
        self._link_changed()
        self.set_status(f"Auto-paired {paired} of {len(self._rows)} episodes. "
                        "Review the table before saving.")

    def _clear_links(self) -> None:
        for index in range(self.table.rowCount()):
            combo = self._combo(index)
            if combo is not None:
                combo.setCurrentIndex(0)
        self._link_changed()
        self.set_status("Links cleared — choose subtitle files manually.")

    def _save(self) -> None:
        pairs: list[tuple[int, str, str]] = []
        for index, row in enumerate(self._rows):
            combo = self._combo(index)
            if combo is None:
                continue
            path = str(combo.currentData() or "")
            if path:
                pairs.append((int(row["id"]), path, "auto"))
        if not pairs:
            self.set_status("Choose at least one subtitle file before saving.", True)
            return
        preset = self.preset.currentText().strip() or "Default Preset"
        try:
            self.hub.subtitles.save_pairing(pairs, preset)
        except Exception as exc:
            self.set_status(f"Could not save pairing: {exc}", True)
            return
        self.saved.emit(len(pairs))
        self.set_status(f"Saved {len(pairs)} subtitle links.")
        self.accept()
