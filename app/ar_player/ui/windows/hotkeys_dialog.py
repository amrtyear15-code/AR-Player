"""Searchable keyboard shortcut editor with live conflict detection."""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QKeySequence
from PyQt6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit,
                             QPushButton, QTreeWidget, QTreeWidgetItem,
                             QVBoxLayout, QWidget)
from PyQt6.QtWidgets import QKeySequenceEdit

from ...core.hotkeys import (ACTION_DESCRIPTIONS, DEFAULT_HOTKEYS, canonical,
                             default_map, find_conflicts)
from ...db.repositories import RepositoryHub
from ...ui.theme import theme
from ..theme.icons import IconFactory
from .dialogs import FramedDialog


class KeyCaptureDialog(FramedDialog):
    def __init__(self, action: str, sequence: str, parent=None) -> None:
        super().__init__("Edit shortcut", ACTION_DESCRIPTIONS.get(action, action),
                         parent, width=430, height=220)
        self.action = action
        self.edit = QKeySequenceEdit(QKeySequence(sequence))
        self.edit.setClearButtonEnabled(True)
        self.body_layout.addWidget(self.edit)
        hint = QLabel("Click the field, then press the new key combination. Backspace clears it.")
        hint.setObjectName("Tiny")
        hint.setWordWrap(True)
        self.body_layout.addWidget(hint)
        self.body_layout.addStretch(1)
        self.add_button("Cancel", False, self.reject)
        self.add_button("Use shortcut", True, self.accept)

    def sequence(self) -> str:
        value = self.edit.keySequence().toString(QKeySequence.SequenceFormat.PortableText)
        return value


class HotkeysDialog(FramedDialog):
    changed = pyqtSignal()

    def __init__(self, hub: RepositoryHub, parent=None) -> None:
        super().__init__("Keyboard Shortcuts", "Search, inspect and rebind every action",
                         parent, width=780, height=660)
        self.hub = hub
        self.mapping = dict(default_map())
        self.mapping.update(hub.settings.hotkeys())
        search_row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setObjectName("SearchBar")
        self.search.setPlaceholderText("Search actions or keys…")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(IconFactory.icon("search", 13, theme().muted, theme().accent),
                              QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self._filter)
        search_row.addWidget(self.search, 1)
        self.conflict_label = QLabel("")
        self.conflict_label.setObjectName("Tiny")
        search_row.addWidget(self.conflict_label)
        self.body_layout.addLayout(search_row)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(2)
        self.tree.setHeaderLabels(["Action", "Shortcut"])
        self.tree.setRootIsDecorated(True)
        self.tree.setAlternatingRowColors(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setColumnWidth(0, 470)
        self.tree.itemDoubleClicked.connect(lambda item, _column: self._edit(item))
        self.body_layout.addWidget(self.tree, 1)

        edit = QPushButton("  Change shortcut…")
        edit.setProperty("variant", "outline")
        edit.setIcon(IconFactory.icon("keyboard", 13, theme().text, theme().accent))
        edit.clicked.connect(lambda: self._edit(self.tree.currentItem()))
        self.footer_layout.insertWidget(0, edit)
        reset = QPushButton("Reset defaults")
        reset.setProperty("variant", "ghost")
        reset.clicked.connect(self._reset)
        self.footer_layout.insertWidget(1, reset)
        self.add_button("Cancel", False, self.reject)
        self.add_button("Save shortcuts", True, self._save)
        self._populate()
        self._update_conflicts()

    def _populate(self) -> None:
        self.tree.clear()
        groups: dict[str, QTreeWidgetItem] = {}
        order = ["Playback", "Window", "File"]
        for hotkey in DEFAULT_HOTKEYS:
            group_name = hotkey.category
            if group_name not in groups:
                group = QTreeWidgetItem([group_name.upper(), ""])
                group.setFlags(group.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                font = group.font(0)
                font.setPixelSize(9)
                font.setBold(True)
                group.setFont(0, font)
                group.setForeground(0, QColor(theme().muted))
                self.tree.addTopLevelItem(group)
                groups[group_name] = group
            item = QTreeWidgetItem([hotkey.description, self.mapping.get(hotkey.action, "")])
            item.setData(0, Qt.ItemDataRole.UserRole, hotkey.action)
            item.setToolTip(0, hotkey.action)
            groups[group_name].addChild(item)
        for group in groups.values():
            group.setExpanded(True)
        if self.tree.topLevelItemCount():
            first = self.tree.topLevelItem(0)
            if first.childCount():
                self.tree.setCurrentItem(first.child(0))

    def _filter(self, text: str) -> None:
        needle = text.strip().lower()
        for index in range(self.tree.topLevelItemCount()):
            group = self.tree.topLevelItem(index)
            visible = 0
            for child_index in range(group.childCount()):
                child = group.child(child_index)
                haystack = (child.text(0) + " " + child.text(1)).lower()
                match = not needle or needle in haystack
                child.setHidden(not match)
                visible += int(match)
            group.setHidden(visible == 0)
            group.setExpanded(True)

    def _edit(self, item: QTreeWidgetItem | None) -> None:
        if item is None:
            return
        action = item.data(0, Qt.ItemDataRole.UserRole)
        if not action:
            return
        dialog = KeyCaptureDialog(action, self.mapping.get(action, ""), self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.mapping[action] = dialog.sequence()
            item.setText(1, self.mapping[action])
            self._update_conflicts()

    def _reset(self) -> None:
        self.mapping = dict(default_map())
        self._populate()
        self._update_conflicts()
        self.set_status("Default shortcut map restored. Save to apply.")

    def _update_conflicts(self) -> None:
        conflicts = find_conflicts(self.mapping)
        for index in range(self.tree.topLevelItemCount()):
            group = self.tree.topLevelItem(index)
            for child_index in range(group.childCount()):
                child = group.child(child_index)
                action = child.data(0, Qt.ItemDataRole.UserRole)
                sequence = self.mapping.get(action, "")
                conflict = bool(sequence) and canonical(sequence) in conflicts
                child.setForeground(1, QColor(theme().danger if conflict else theme().text))
                child.setToolTip(1, "Conflicts with another action" if conflict else sequence)
        if conflicts:
            count = sum(len(actions) for actions in conflicts.values())
            self.conflict_label.setText(f"⚠ {count} conflicting bindings")
            self.conflict_label.setStyleSheet(f"color:{theme().danger};")
        else:
            self.conflict_label.setText("No conflicts")
            self.conflict_label.setStyleSheet(f"color:{theme().success};")

    def _save(self) -> None:
        for action, sequence in self.mapping.items():
            self.hub.settings.set_hotkey(action, sequence)
        self.changed.emit()
        self.accept()
