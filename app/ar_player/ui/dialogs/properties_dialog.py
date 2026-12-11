"""Editable technical properties for one library item."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QObject, QUrl, Qt, QRunnable, QThreadPool, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                             QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from ...db.repositories import RepositoryHub
from ...i18n import translate_widget_tree, translator
from ...services import ffmpeg
from ...ui.widgets.common import clock


class _ProbeSignals(QObject):
    completed = pyqtSignal(dict)


class _ProbeTask(QRunnable):
    def __init__(self, path: str) -> None:
        super().__init__()
        self.path = path
        self.signals = _ProbeSignals()
        self.setAutoDelete(True)

    def run(self) -> None:
        self.signals.completed.emit(ffmpeg.probe_media(self.path))


class PropertiesDialog(QDialog):
    """Show file and stream information and save editable library metadata."""

    saved = pyqtSignal(int, dict)

    def __init__(self, hub: RepositoryHub, media: dict, parent=None) -> None:
        super().__init__(parent)
        self.hub = hub
        self.media = dict(media or {})
        self.media_id = int(self.media.get("id") or 0)
        self.path = str(self.media.get("path") or "")
        self._probe_task: _ProbeTask | None = None
        self._technical: dict[str, QLabel] = {}
        self.setWindowTitle(self._t("Properties & Metadata"))
        self.setModal(True)
        self.resize(680, 650)
        self.setMinimumSize(580, 540)
        self.setStyleSheet("""
            QDialog { background: #181818; color: #eeeeee; }
            QLabel { color: #eeeeee; }
            QLabel#Muted { color: #aaaaaa; }
            QLineEdit, QSpinBox {
                background: #222222; color: #eeeeee; border: 1px solid #393939;
                border-radius: 4px; padding: 6px;
            }
            QLineEdit:read-only { color: #aaaaaa; }
            QPushButton {
                background: #282828; color: #eeeeee; border: 1px solid #444444;
                border-radius: 5px; padding: 7px 12px;
            }
            QPushButton:hover { background: #353535; }
            QPushButton#Save { background: #d42a3a; border-color: #d42a3a; }
            QScrollArea { border: none; }
        """)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 16)
        outer.setSpacing(12)
        heading = QLabel(self._t("Properties & Metadata"))
        heading.setStyleSheet("font-size:18px;font-weight:600;")
        outer.addWidget(heading)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(2, 2, 8, 2)
        content_layout.setSpacing(16)

        editable = QWidget()
        edit_form = QFormLayout(editable)
        edit_form.setContentsMargins(0, 0, 0, 0)
        edit_form.setHorizontalSpacing(14)
        edit_form.setVerticalSpacing(9)
        self.title_edit = QLineEdit(str(self.media.get("title") or Path(self.path).name))
        self.series_edit = QLineEdit(str(self.media.get("series") or ""))
        self.season_edit = self._number_field(self.media.get("season"))
        self.episode_edit = self._number_field(self.media.get("episode"))
        edit_form.addRow(self._label("Title"), self.title_edit)
        edit_form.addRow(self._label("Series Name", "Series"), self.series_edit)
        edit_form.addRow(self._label("Season"), self.season_edit)
        edit_form.addRow(self._label("Episode"), self.episode_edit)
        content_layout.addWidget(editable)

        file_group, file_form = self._section(content_layout, "File information")
        filename = self._readonly(Path(self.path).name if self.path else "")
        folder = self._readonly(str(Path(self.path).parent) if self.path else "")
        folder_row = QWidget()
        folder_layout = QHBoxLayout(folder_row)
        folder_layout.setContentsMargins(0, 0, 0, 0)
        folder_layout.setSpacing(8)
        folder_layout.addWidget(folder, 1)
        self.show_folder = QPushButton(self._t("Show in Folder"))
        self.show_folder.clicked.connect(self._show_folder)
        self.show_folder.setEnabled(bool(self.path and Path(self.path).parent.is_dir()))
        folder_layout.addWidget(self.show_folder)
        self.file_size = self._value_label(self._format_size(self._file_size()))
        self.duration = self._value_label(
            self._format_duration(float(self.media.get("duration_sec") or 0)))
        self.container = self._value_label(Path(self.path).suffix.lstrip(".").upper()
                                           if self.path else "")
        file_form.addRow(self._label("File Name"), filename)
        file_form.addRow(self._label("Full Folder Path"), folder_row)
        file_form.addRow(self._label("File Size"), self.file_size)
        file_form.addRow(self._label("Duration"), self.duration)
        file_form.addRow(self._label("Container format"), self.container)

        _stream_group, stream_form = self._section(content_layout, "Streams")
        for key, label in (
            ("video_codec", "Video Codec"),
            ("resolution", "Resolution & Aspect Ratio"),
            ("fps", "Frame Rate"),
            ("bitrate", "Bitrate"),
            ("audio_codec", "Audio Codec"),
            ("audio", "Sample Rate & Channels"),
            ("subtitles", "Embedded Subtitle tracks"),
        ):
            value = self._value_label(self._t("Reading file metadata…"))
            self._technical[key] = value
            stream_form.addRow(self._label(label), value)
        content_layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        self.status = QLabel("")
        self.status.setObjectName("Muted")
        footer.addWidget(self.status, 1)
        cancel = QPushButton(self._t("Cancel"))
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)
        self.save_button = QPushButton(self._t("Save"))
        self.save_button.setObjectName("Save")
        self.save_button.clicked.connect(self._save)
        footer.addWidget(self.save_button)
        outer.addLayout(footer)

        translate_widget_tree(self)
        if self.path and Path(self.path).is_file():
            self._start_probe()
        else:
            self._set_probe_info({})

    def _t(self, key: str) -> str:
        return translator().t(key, key)

    def _label(self, text: str, default: str | None = None) -> QLabel:
        label = QLabel(translator().t(text, default or text))
        label.setObjectName("Muted")
        return label

    def _readonly(self, text: str) -> QLineEdit:
        edit = QLineEdit(text)
        edit.setReadOnly(True)
        return edit

    def _value_label(self, value: str) -> QLabel:
        label = QLabel(value or "—")
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return label

    def _number_field(self, value) -> QSpinBox:
        field = QSpinBox()
        field.setRange(0, 9999)
        field.setSpecialValueText("—")
        field.setValue(int(value or 0))
        return field

    def _section(self, parent_layout: QVBoxLayout, title: str):
        group = QWidget()
        group.setObjectName("PropertiesSection")
        group.setStyleSheet(
            "QWidget#PropertiesSection{background:#202020;border:1px solid #303030;"
            "border-radius:6px;}")
        layout = QFormLayout(group)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setHorizontalSpacing(14)
        layout.setVerticalSpacing(8)
        heading = QLabel(self._t(title))
        heading.setStyleSheet("font-weight:600;background:transparent;border:none;")
        layout.addRow(heading)
        parent_layout.addWidget(group)
        return group, layout

    def _file_size(self) -> int:
        try:
            if self.path and Path(self.path).is_file():
                return Path(self.path).stat().st_size
        except OSError:
            pass
        return int(self.media.get("size") or 0)

    @staticmethod
    def _format_size(size: int) -> str:
        if size <= 0:
            return "—"
        megabytes = size / (1024 * 1024)
        if megabytes >= 1024:
            return f"{megabytes / 1024:.2f} GB"
        return f"{megabytes:.1f} MB"

    def _format_duration(self, seconds: float) -> str:
        return clock(seconds, force_hours=seconds >= 3600) if seconds > 0 else "—"

    def _show_folder(self) -> None:
        folder = Path(self.path).parent
        if folder.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _start_probe(self) -> None:
        self._probe_task = _ProbeTask(self.path)
        self._probe_task.signals.completed.connect(self._set_probe_info)
        QThreadPool.globalInstance().start(self._probe_task)

    def _set_probe_info(self, info: dict) -> None:
        if self._probe_task is not None:
            self._probe_task = None
        if not info:
            for label in self._technical.values():
                label.setText("—")
            return
        duration = float(info.get("duration") or self.media.get("duration_sec") or 0)
        if duration > 0:
            self.duration.setText(self._format_duration(duration))
        self.container.setText(str(info.get("format_name") or
                                   Path(self.path).suffix.lstrip(".").upper() or "—"))
        self._technical["video_codec"].setText(
            str(info.get("video_codec") or info.get("codec") or "—"))
        width, height = int(info.get("width") or 0), int(info.get("height") or 0)
        resolution = f"{width} × {height}" if width and height else ""
        aspect = str(info.get("aspect_ratio") or "")
        self._technical["resolution"].setText(
            f"{resolution} ({aspect})" if resolution and aspect else resolution or "—")
        fps = float(info.get("fps") or 0)
        self._technical["fps"].setText(f"{fps:.3f} fps" if fps else "—")
        bitrate = int(info.get("bitrate") or 0)
        self._technical["bitrate"].setText(self._format_bitrate(bitrate))
        self._technical["audio_codec"].setText(str(info.get("audio_codec") or "—"))
        sample_rate = int(info.get("sample_rate") or 0)
        channels = int(info.get("channels") or 0)
        channel_layout = str(info.get("channel_layout") or "")
        audio_info = []
        if sample_rate:
            audio_info.append(f"{sample_rate / 1000:g} kHz")
        if channels:
            audio_info.append(f"{channels} ch" +
                              (f" · {channel_layout}" if channel_layout else ""))
        self._technical["audio"].setText(" · ".join(audio_info) or "—")
        subtitles = [
            " · ".join(filter(None, (track.get("title"), track.get("language"),
                                     track.get("codec"))))
            for track in info.get("subtitle_tracks", [])
        ]
        self._technical["subtitles"].setText("\n".join(subtitles) or "—")

    @staticmethod
    def _format_bitrate(bitrate: int) -> str:
        if bitrate <= 0:
            return "—"
        return f"{bitrate / 1_000_000:.2f} Mb/s" if bitrate >= 1_000_000 \
            else f"{bitrate / 1000:.0f} kb/s"

    def _save(self) -> None:
        if not self.media_id:
            self.status.setText(self._t("This item is not in the library."))
            return
        title = self.title_edit.text().strip()
        if not title:
            title = Path(self.path).name or self._t("Untitled")
        metadata = {
            "title": title,
            "series": self.series_edit.text().strip() or None,
            "season": self.season_edit.value() or None,
            "episode": self.episode_edit.value() or None,
        }
        self.hub.media.update(self.media_id, **metadata)
        self.saved.emit(self.media_id, metadata)
        self.accept()


__all__ = ["PropertiesDialog"]
