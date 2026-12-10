"""Playback controller: libmpv when present, a faithful simulation otherwise.

All mpv calls stay on the Qt main thread. Property observers from libmpv are
bridged to Qt signals so the UI is only ever touched on the main thread.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from ..constants import libmpv_available

log = logging.getLogger(__name__)

try:  # pragma: no cover - environment dependent
    import mpv as _mpv  # type: ignore
    MPV_IMPORTED = True
except Exception as exc:  # pragma: no cover
    _mpv = None
    MPV_IMPORTED = False
    log.info("python-mpv unavailable: %s", exc)


DEMO_CHAPTERS = [
    {"title": "Cold Open", "start": 0.0, "end": 178.0},
    {"title": "The Lighthouse", "start": 178.0, "end": 520.0},
    {"title": "Low Tide", "start": 520.0, "end": 905.0},
    {"title": "Signal Fire", "start": 905.0, "end": 1150.0},
    {"title": "End Credits", "start": 1150.0, "end": 1540.0},
]

DEMO_TRACKS = {
    "audio": [
        {"id": 1, "title": "English 5.1", "language": "eng", "selected": True},
        {"id": 2, "title": "English Stereo", "language": "eng", "selected": False},
        {"id": 3, "title": "Director's Commentary", "language": "eng", "selected": False},
    ],
    "subtitle": [
        {"id": 0, "title": "Off", "language": "", "external": False, "selected": True},
        {"id": 1, "title": "English", "language": "eng", "external": False, "selected": False},
        {"id": 2, "title": "العربية", "language": "ara", "external": True, "selected": False},
    ],
}


class PlayerController(QObject):
    positionChanged = pyqtSignal(float)
    durationChanged = pyqtSignal(float)
    pausedChanged = pyqtSignal(bool)
    volumeChanged = pyqtSignal(int)
    mediaLoaded = pyqtSignal(dict)
    tracksChanged = pyqtSignal(dict)
    chaptersChanged = pyqtSignal(list)
    eofReached = pyqtSignal()
    error = pyqtSignal(str)
    playbackStateChanged = pyqtSignal(str)
    recordStateChanged = pyqtSignal(bool)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.backend_name = "libmpv render API"
        self.mpv = None
        self.media: dict[str, Any] = {}
        self.duration = 0.0
        self.position = 0.0
        self.paused = True
        self.volume = 82
        self.muted = False
        self.speed = 1.0
        self.audio_delay = 0.0
        self.sub_delay = 0.0
        self.secondary_sub = False
        self.audio_tracks: list[dict] = []
        self.subtitle_tracks: list[dict] = []
        self.chapters: list[dict] = []
        self.audio_devices: list[dict] = []
        self.start_time = time.time()
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._tick)
        self._real = self._init_mpv()
        if not self._real:
            self.backend_name = "Preview engine (libmpv not installed)"
            self.audio_devices = [
                {"name": "auto", "description": "Automatic (PipeWire / PulseAudio)"},
                {"name": "pulse", "description": "PulseAudio"},
                {"name": "alsa", "description": "ALSA default"},
            ]

    # -- backend startup -------------------------------------------------
    def _init_mpv(self) -> bool:
        if not (MPV_IMPORTED and libmpv_available()):
            return False
        try:  # pragma: no cover - needs libmpv installed
            import locale; locale.setlocale(locale.LC_NUMERIC, "C")
            instance = _mpv.MPV(
                vo="libmpv", 
                ao="pipewire,pulse,alsa,auto", 
                hwdec="auto-safe", 
                keep_open="yes", 
                osc="no",
                input_default_bindings=False, 
                input_vo_keyboard=False,
                ytdl=True, 
                volume_max=200,
                msg_level="all=warn"
            )
            self._real = True
            instance.observe_property("time-pos", self._on_time)
            instance.observe_property("duration", self._on_duration)
            instance.observe_property("pause", self._on_pause)
            instance.observe_property("volume", self._on_volume)
            instance.observe_property("eof-reached", self._on_eof)
            instance.observe_property("track-list", self._on_tracks)
            instance.observe_property("chapter-list", self._on_chapters)
            self.mpv = instance
            self.apply_quality("High Quality (gpu-hq)", True, False, "Auto")
            try:
                self.audio_devices = [
                    {"name": d.get("name", ""), "description": d.get("description", "")}
                    for d in (instance.audio_device_list or [])
                ]
            except Exception:
                self.audio_devices = []
            return True
        except Exception as exc:
            log.warning("libmpv startup failed, using preview engine: %s", exc)
            self.mpv = None
            return False

    @property
    def is_real(self) -> bool:
        return self._real and self.mpv is not None

    # -- observers -------------------------------------------------------
    def _on_time(self, _name, value):
        if value is not None:
            self.position = float(value)
            self.positionChanged.emit(self.position)

    def _on_duration(self, _name, value):
        if value is not None:
            self.duration = float(value)
            self.durationChanged.emit(self.duration)

    def _on_pause(self, _name, value):
        if value is not None:
            self.paused = bool(value)
            self.pausedChanged.emit(self.paused)

    def _on_volume(self, _name, value):
        if value is not None:
            self.volume = int(value)
            self.volumeChanged.emit(self.volume)

    def _on_eof(self, _name, value):
        if value:
            self.eofReached.emit()

    def _on_tracks(self, _name, value):
        if not value:
            return
        audio, subs = [], []
        has_selected_sub = False
        for track in value:
            entry = {"id": track.get("id"), "title": track.get("title") or
                     (track.get("lang") or track.get("type", "")).title(),
                     "language": track.get("lang", ""),
                     "selected": bool(track.get("selected")),
                     "external": bool(track.get("external"))}
            if track.get("type") == "audio":
                audio.append(entry)
            elif track.get("type") == "sub":
                has_selected_sub = has_selected_sub or entry["selected"]
                subs.append(entry)
        subs.insert(0, {"id": 0, "title": "Off", "language": "",
                        "external": False, "selected": not has_selected_sub})
        if audio:
            self.audio_tracks = audio
        if subs:
            self.subtitle_tracks = subs
        self.tracksChanged.emit({"audio": self.audio_tracks, "subtitle": self.subtitle_tracks})

    def _on_chapters(self, _name, value):
        if value:
            self.chapters = [{"title": c.get("title") or f"Chapter {i + 1}",
                              "start": float(c.get("time", 0)), "end": 0.0}
                             for i, c in enumerate(value)]
            self.chaptersChanged.emit(self.chapters)

    # -- media -----------------------------------------------------------
    def load_media(self, media: dict, autoplay: bool = True,
                   start_at: float | None = None) -> None:
        self.media = dict(media)
        self.duration = float(media.get("duration_sec") or 0) or (1540.0 if media.get("is_demo") else 0.0)
        self.position = float(start_at if start_at is not None else media.get("position_sec") or 0)
        demo = bool(media.get("is_demo"))
        self.chapters = [dict(c) for c in DEMO_CHAPTERS] if demo else []
        self.audio_tracks = [dict(t) for t in DEMO_TRACKS["audio"]] if demo else [
            {"id": 1, "title": "Default audio", "language": "und", "selected": True}]
        self.subtitle_tracks = [dict(t) for t in DEMO_TRACKS["subtitle"]] if demo else [
            {"id": 0, "title": "Off", "language": "", "external": False, "selected": True}]
        path = str(media.get("path") or "")
        if self.is_real:
            if path and not path.startswith("demo://"):
                try:  # pragma: no cover
                    self.mpv.start = str(float(start_at)) if start_at else "none"
                    self.mpv.pause = not autoplay
                    self.mpv.loadfile(path, "replace")
                except Exception as exc:
                    self.error.emit(str(exc))
            else:
                try:  # pragma: no cover
                    self.mpv.command("stop")
                except Exception:
                    pass
        if path.startswith("demo://"):
            try:
                from ..services.thumbnails import demo_chapter_marks
                self.chapters = demo_chapter_marks(self.duration)
            except Exception:
                pass
        self.mediaLoaded.emit(self.media)
        self.durationChanged.emit(self.duration)
        self.positionChanged.emit(self.position)
        self.chaptersChanged.emit(self.chapters)
        self.tracksChanged.emit({"audio": self.audio_tracks, "subtitle": self.subtitle_tracks})
        self.paused = not autoplay
        self.pausedChanged.emit(self.paused)
        if autoplay:
            self.play()

    # -- transport -------------------------------------------------------
    def play(self) -> None:
        self.paused = False
        self.pausedChanged.emit(False)
        self.playbackStateChanged.emit("playing")
        if self.is_real:
            try:
                self.mpv.pause = False
            except Exception:
                pass
        if not self._timer.isActive():
            self._timer.start()

    def pause(self) -> None:
        self.paused = True
        self.pausedChanged.emit(True)
        self.playbackStateChanged.emit("paused")
        if self.is_real:
            try:
                self.mpv.pause = True
            except Exception:
                pass
        self._timer.stop()

    def toggle_pause(self) -> None:
        self.pause() if not self.paused else self.play()

    def stop(self) -> None:
        self.position = 0.0
        self.paused = True
        self._timer.stop()
        self.pausedChanged.emit(True)
        self.positionChanged.emit(0.0)
        self.playbackStateChanged.emit("stopped")
        if self.is_real:
            try:
                self.mpv.command("stop")
            except Exception:
                pass

    def seek(self, seconds: float, relative: bool = False) -> None:
        target = self.position + seconds if relative else seconds
        if self.duration > 0:
            target = max(0.0, min(target, self.duration - 0.05))
        else:
            target = max(0.0, target)
        self.position = target
        self.positionChanged.emit(target)
        if self.is_real:
            try:
                self.mpv.command("seek", float(target), "absolute")
            except Exception:
                pass

    def seek_percent(self, fraction: float) -> None:
        if self.duration > 0:
            self.seek(self.duration * max(0.0, min(1.0, fraction)))

    def set_volume(self, value: int) -> None:
        self.volume = max(0, min(200, int(value)))
        if self.is_real:
            try:
                self.mpv.volume = self.volume
            except Exception:
                pass
        self.volumeChanged.emit(self.volume)

    def set_muted(self, muted: bool) -> None:
        self.muted = muted
        if self.is_real:
            try:
                self.mpv.mute = muted
            except Exception:
                pass

    def set_speed(self, speed: float) -> None:
        self.speed = max(0.25, min(4.0, float(speed)))
        if self.is_real:
            try:
                self.mpv.speed = self.speed
            except Exception:
                pass

    def set_audio_track(self, track_id: int) -> None:
        for track in self.audio_tracks:
            track["selected"] = track["id"] == track_id
        if self.is_real:
            try:
                self.mpv.aid = track_id
            except Exception:
                pass
        self.tracksChanged.emit({"audio": self.audio_tracks, "subtitle": self.subtitle_tracks})

    def set_subtitle_track(self, track_id: int) -> None:
        for track in self.subtitle_tracks:
            track["selected"] = track["id"] == track_id
        if self.is_real:
            try:
                self.mpv.sid = track_id or "no"
            except Exception:
                pass
        self.tracksChanged.emit({"audio": self.audio_tracks, "subtitle": self.subtitle_tracks})

    def set_secondary_subtitle(self, enabled: bool) -> None:
        self.secondary_sub = enabled
        if self.is_real:
            try:
                self.mpv.secondary_sid = "auto" if enabled else "no"
            except Exception:
                pass

    def set_subtitle_delay(self, seconds: float) -> None:
        self.sub_delay = seconds
        if self.is_real:
            try:
                self.mpv.sub_delay = seconds
            except Exception:
                pass

    def set_audio_delay(self, seconds: float) -> None:
        self.audio_delay = seconds
        if self.is_real:
            try:
                self.mpv.audio_delay = seconds
            except Exception:
                pass

    def set_audio_device(self, name: str) -> None:
        if self.is_real:
            try:
                self.mpv.audio_device = name
            except Exception:
                pass

    def set_hwdec(self, mode: str) -> None:
        if self.is_real:
            try:
                self.mpv.hwdec = mode
            except Exception:
                pass

    def chapter_index(self) -> int:
        index = 0
        for i, chapter in enumerate(self.chapters):
            if self.position >= float(chapter.get("start", 0)):
                index = i
        return index

    def next_chapter(self) -> None:
        for chapter in self.chapters:
            if float(chapter.get("start", 0)) > self.position + 0.5:
                self.seek(float(chapter["start"]))
                return

    def previous_chapter(self) -> None:
        index = self.chapter_index()
        if self.position - float(self.chapters[index]["start"]) < 3 and index > 0:
            index -= 1
        if self.chapters:
            self.seek(float(self.chapters[index]["start"]))

    def step_frame(self, direction: int = 1) -> None:
        if self.is_real:
            try:
                self.mpv.command("frame-step" if direction > 0 else "frame-back-step")
                return
            except Exception:
                pass
        self.seek(max(0.0, self.position + direction / 24.0))

    def apply_quality(self, preset: str, deband: bool = True,
                      interpolation: bool = False, hdr: str = "Auto") -> None:
        if not self.is_real:
            return
        presets = {
            "Fast": {"profile": "fast", "scale": "bilinear", "cscale": "bilinear",
                     "dscale": "bilinear"},
            "Balanced": {"profile": "default", "scale": "spline36",
                         "cscale": "spline36", "dscale": "mitchell"},
            "High Quality (gpu-hq)": {"profile": "gpu-hq", "scale": "ewa_lanczossharp",
                                       "cscale": "ewa_lanczossharp", "dscale": "mitchell"},
        }
        try:
            self.mpv.command("set", "profile", presets.get(preset, presets["Balanced"])["profile"])
        except Exception:
            pass
        for key in ("scale", "cscale", "dscale"):
            try:
                setattr(self.mpv, key, presets.get(preset, presets["Balanced"])[key])
            except Exception:
                pass
        try:
            self.mpv.deband = bool(deband)
            self.mpv.video_sync = "display-resample" if interpolation else "audio"
            self.mpv.interpolation = bool(interpolation)
        except Exception:
            pass
        tone = {"Auto": "auto", "Off": "clip", "HDR10": "hable", "HDR10+": "bt.2390",
                "Dolby Vision": "mobius", "HLG": "reinhard"}.get(hdr, "auto")
        try:
            self.mpv.tone_mapping = tone
            self.mpv.target_colorspace_hint = hdr == "Auto"
        except Exception:
            pass

    def apply_video_adjustments(self, values: dict[str, float]) -> None:
        if not self.is_real:
            return
        mapping = {"hue": "hue", "brightness": "brightness", "contrast": "contrast",
                   "saturation": "saturation", "gamma": "gamma"}
        for key, prop in mapping.items():
            if key in values:
                try:
                    setattr(self.mpv, prop, float(values[key]))
                except Exception:
                    pass
        if "sharpen" in values:
            try:
                self.mpv.set_property("sharpen", float(values["sharpen"]))
            except Exception:
                pass

    def apply_audio_filters(self, bands: list[float], preamp: float = 0.0,
                            loudness: bool = False, night: bool = False,
                            noise: bool = False) -> None:
        filters = []
        if abs(preamp) > 0.01:
            filters.append(f"volume={preamp}dB")
        freqs = [60, 170, 310, 600, 1000, 3000, 6000, 12000, 14000, 16000]
        for freq, gain in zip(freqs, bands):
            if abs(gain) > 0.05:
                filters.append(f"equalizer=f={freq}:t=q:w=1:g={gain}")
        if loudness:
            filters.append("dynaudnorm=f=200:g=15")
        if night:
            filters.append("acompressor=threshold=-24dB:ratio=6:attack=20:release=300")
        if noise:
            filters.append("afftdn=nr=12")
        if self.is_real:
            try:
                self.mpv.af = ",".join(filters) if filters else "clear"
            except Exception:
                pass

    def audio_devices_list(self) -> list[dict]:
        if self.is_real:
            try:
                return [{"name": d.get("name", ""), "description": d.get("description", "")}
                        for d in (self.mpv.audio_device_list or [])]
            except Exception:
                pass
        return self.audio_devices

    def state(self) -> dict[str, Any]:
        meta = self.media
        width = int(meta.get("width") or 0) or (1920 if meta.get("kind", "video") == "video" else 0)
        height = int(meta.get("height") or 0) or (1080 if width else 0)
        state = {
            "container": Path(str(meta.get("path", ""))).suffix.lstrip(".").upper() or "DEMO",
            "video_codec": meta.get("video_codec") or "hevc",
            "audio_codec": meta.get("audio_codec") or "aac",
            "resolution": f"{width}×{height}" if width else "—",
            "fps": meta.get("fps") or 23.976,
            "bitrate": meta.get("bitrate") or 8_400_000,
            "dropped": 0,
            "hwdec": "no (preview)" if not self.is_real else "auto",
            "cache": "2.4 s",
            "backend": self.backend_name,
        }
        if self.is_real:
            try:
                state["hwdec"] = self.mpv.hwdec_current or "none"
                state["dropped"] = self.mpv.frame_drop_count or 0
                state["cache"] = f"{float(self.mpv.cache_time or 0):.1f} s"
            except Exception:
                pass
        return state

    # -- simulation clock ------------------------------------------------
    def _tick(self) -> None:
        if self.paused:
            return
        path = str(self.media.get("path") or "")
        if not self.is_real or not path or path.startswith("demo://"):
            self.position += 0.1 * self.speed
            if self.duration and self.position >= self.duration:
                self.position = self.duration
                self.positionChanged.emit(self.duration)
                self.pause()
                self.eofReached.emit()
                return
            self.positionChanged.emit(self.position)

    def shutdown(self) -> None:
        self._timer.stop()
        if self.is_real:
            try:
                self.mpv.terminate()
            except Exception:
                pass
