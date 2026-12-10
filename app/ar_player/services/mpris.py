"""MPRIS2 over D-Bus with a silent fallback when no session bus is available."""
from __future__ import annotations

import logging
from pathlib import Path

from PyQt6.QtCore import QObject, pyqtClassInfo, pyqtProperty, pyqtSignal, pyqtSlot

log = logging.getLogger(__name__)

try:  # pragma: no cover - depends on a running session bus
    from PyQt6.QtDBus import QDBusAbstractAdaptor, QDBusConnection
    DBUS_AVAILABLE = True
except Exception:  # pragma: no cover
    QDBusAbstractAdaptor = object  # type: ignore
    QDBusConnection = None  # type: ignore
    DBUS_AVAILABLE = False

SERVICE = "org.mpris.MediaPlayer2.ar_player"
PATH = "/org/mpris/MediaPlayer2"
ROOT_IFACE = "org.mpris.MediaPlayer2"
PLAYER_IFACE = "org.mpris.MediaPlayer2.Player"


if DBUS_AVAILABLE:
    class RootAdaptor(QDBusAbstractAdaptor):
        pyqtClassInfo("D-Bus Interface", ROOT_IFACE)

        def __init__(self, service: "MprisService") -> None:
            super().__init__(service)
            self.service = service
            self.setAutoRelaySignals(True)

        @pyqtSlot()
        def Raise(self) -> None:
            self.service.raise_requested.emit()

        @pyqtSlot()
        def Quit(self) -> None:
            self.service.quit_requested.emit()

        @pyqtProperty(bool)
        def CanQuit(self) -> bool:
            return True

        @pyqtProperty(bool)
        def CanRaise(self) -> bool:
            return True

        @pyqtProperty(bool)
        def HasTrackList(self) -> bool:
            return False

        @pyqtProperty(str)
        def Identity(self) -> str:
            return "AR Player"

        @pyqtProperty(str)
        def DesktopEntry(self) -> str:
            return "ar-player"

        @pyqtProperty("QStringList")
        def SupportedUriSchemes(self):
            return ["file", "http", "https", "rtsp", "rtmp"]

        @pyqtProperty("QStringList")
        def SupportedMimeTypes(self):
            return ["video/mp4", "video/x-matroska", "audio/mpeg", "audio/flac", "audio/ogg"]


    class PlayerAdaptor(QDBusAbstractAdaptor):
        pyqtClassInfo("D-Bus Interface", PLAYER_IFACE)

        def __init__(self, service: "MprisService") -> None:
            super().__init__(service)
            self.service = service
            self.setAutoRelaySignals(True)

        @pyqtSlot()
        def Play(self) -> None:
            self.service.control("play")

        @pyqtSlot()
        def Pause(self) -> None:
            self.service.control("pause")

        @pyqtSlot()
        def PlayPause(self) -> None:
            self.service.control("play_pause")

        @pyqtSlot()
        def Stop(self) -> None:
            self.service.control("stop")

        @pyqtSlot()
        def Next(self) -> None:
            self.service.control("next")

        @pyqtSlot()
        def Previous(self) -> None:
            self.service.control("prev")

        @pyqtSlot("qlonglong")
        def Seek(self, offset: int) -> None:
            self.service.control("seek_relative", offset / 1_000_000.0)

        @pyqtSlot("qlonglong")
        def SetPosition(self, track_id, position: int) -> None:
            self.service.control("seek", position / 1_000_000.0)

        @pyqtSlot(str)
        def OpenUri(self, uri: str) -> None:
            self.service.control("open_uri", uri)

        @pyqtSlot()
        def NextTrack(self) -> None:
            self.service.control("next")

        @pyqtSlot()
        def PreviousTrack(self) -> None:
            self.service.control("prev")

        @pyqtProperty(str)
        def PlaybackStatus(self) -> str:
            return self.service.playback_status

        @pyqtProperty("QVariantMap")
        def Metadata(self):
            return self.service.metadata()

        @pyqtProperty("qlonglong")
        def Position(self) -> int:
            return int(self.service.position * 1_000_000)

        @pyqtProperty(float)
        def Rate(self) -> float:
            return self.service.rate

        @pyqtProperty(float)
        def Volume(self) -> float:
            return min(1.0, self.service.volume / 100.0)

        @pyqtProperty(bool)
        def CanPlay(self) -> bool:
            return True

        @pyqtProperty(bool)
        def CanPause(self) -> bool:
            return True

        @pyqtProperty(bool)
        def CanSeek(self) -> bool:
            return True

        @pyqtProperty(bool)
        def CanGoNext(self) -> bool:
            return True

        @pyqtProperty(bool)
        def CanGoPrevious(self) -> bool:
            return True

        @pyqtProperty(bool)
        def CanControl(self) -> bool:
            return True

        @pyqtProperty(str)
        def LoopStatus(self) -> str:
            return self.service.loop_status

        @pyqtProperty(str)
        def Shuffle(self) -> str:
            return self.service.shuffle
else:  # pragma: no cover
    RootAdaptor = None  # type: ignore
    PlayerAdaptor = None  # type: ignore


class MprisService(QObject):
    control = pyqtSignal(str, object)
    raise_requested = pyqtSignal()
    quit_requested = pyqtSignal()
    Seeked = pyqtSignal("qlonglong")
    PropertiesChanged = pyqtSignal(str, str, str)

    def __init__(self, controller, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self.bus = None
        self.registered = False
        self.playback_status = "Paused"
        self.position = 0.0
        self.rate = 1.0
        self.volume = 82
        self.loop_status = "None"
        self.shuffle = "Off"
        self._root = None
        self._player = None

    def start(self) -> bool:
        if not DBUS_AVAILABLE or QDBusConnection is None:
            log.info("MPRIS disabled: QtDBus unavailable")
            return False
        try:
            self.bus = QDBusConnection.sessionBus()
            if not self.bus.isConnected():
                log.info("MPRIS disabled: no session bus")
                return False
            self._root = RootAdaptor(self)
            self._player = PlayerAdaptor(self)
            try:
                self.bus.registerService(SERVICE)
            except Exception as exc:
                log.debug("MPRIS name request failed: %s", exc)
            try:
                self.registered = self.bus.registerObject(PATH, self)
            except TypeError:
                self.registered = self.bus.registerObject(PATH, self)
            if not self.registered:
                log.warning("MPRIS object registration failed")
            return bool(self.registered)
        except Exception as exc:
            log.warning("MPRIS unavailable: %s", exc)
            return False

    # -- state fed by the main window -----------------------------------
    def update(self, media: dict | None = None, position: float | None = None,
               paused: bool | None = None, volume: int | None = None,
               rate: float | None = None) -> None:
        if media is not None:
            self._media = dict(media)
        if position is not None:
            self.position = float(position)
        if paused is not None:
            self.playback_status = "Paused" if paused else "Playing"
        if volume is not None:
            self.volume = int(volume)
        if rate is not None:
            self.rate = float(rate)

    def metadata(self) -> dict:
        media = getattr(self, "_media", {}) or {}
        track_id = str(media.get("id") or "")
        length = int(float(media.get("duration_sec") or 0) * 1_000_000)
        artists = [str(media.get("artist") or media.get("series") or "AR Player")]
        return {
            "mpris:trackid": f"/org/ar_player/track/{track_id}" if track_id else "/org/ar_player/track/0",
            "mpris:length": length,
            "xesam:title": str(media.get("title") or "Nothing playing"),
            "xesam:album": str(media.get("album") or media.get("series") or ""),
            "xesam:artist": artists,
            "xesam:url": str(media.get("uri") or media.get("path") or ""),
        }

    def stop(self) -> None:
        if self.bus is not None and self.registered:
            try:
                self.bus.unregisterObject(PATH)
            except Exception:
                pass
        self.registered = False
