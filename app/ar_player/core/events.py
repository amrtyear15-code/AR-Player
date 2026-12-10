"""Small application event bus for OSD, toasts and status messages.

The bus keeps widgets from owning each other: any component can emit a
message and the main window decides where it is rendered.
"""
from __future__ import annotations

from PyQt6.QtCore import QObject, pyqtSignal


class EventBus(QObject):
    toast = pyqtSignal(str, str)          # text, key hint
    osd = pyqtSignal(str, str)            # text, key hint
    status = pyqtSignal(str, str)         # text, accent category
    error = pyqtSignal(str)               # human-readable error
    request = pyqtSignal(str, object)     # action, payload

    def notify(self, text: str, key: str = "") -> None:
        self.toast.emit(text, key)

    def show_key(self, sequence: str, text: str) -> None:
        self.osd.emit(text, sequence)

    def fail(self, message: str) -> None:
        self.error.emit(message)

    def ask(self, action: str, payload=None) -> None:
        self.request.emit(action, payload)
