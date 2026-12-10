import os
from pathlib import Path

print("Restoring Hover Preview...")

# We will inject the hover preview logic into the current bottom_bar.py safely
bp = Path("ar_player/ui/windows/bottom_bar.py")
if bp.exists():
    code = bp.read_text()
    
    # 1. Add imports
    if "import threading" not in code:
        code = "import threading\n" + code
    if "from pathlib import Path" not in code:
        code = "from pathlib import Path\n" + code
        
    # 2. Add signals and variables in __init__
    if "_previewFrameReady" not in code:
        code = code.replace(
            "volumeChanged = pyqtSignal(int)",
            "volumeChanged = pyqtSignal(int)\n    _previewFrameReady = pyqtSignal(str, int, str)"
        )
        
        init_vars = """
        self._frame_cache = {}
        self._pending_frames = set()
        self._last_hover = None
        self._hover_fetch_timer = QTimer(self)
        self._hover_fetch_timer.setSingleShot(True)
        self._hover_fetch_timer.setInterval(55)
        self._hover_fetch_timer.timeout.connect(self._fetch_hover_frame)
        self._previewFrameReady.connect(self._on_preview_frame_ready)
"""
        code = code.replace(
            "self._overlay_parent = None\n        self.thumb_card = None",
            "self._overlay_parent = None\n        self.thumb_card = None\n" + init_vars
        )

    # 3. Add connections in __init__ (after self.seek = SeekBar())
    if "self.seek.hoverTime.connect" not in code:
        code = code.replace(
            "self.seek.scrubEnded.connect(self.scrubEnded)",
            "self.seek.scrubEnded.connect(self.scrubEnded)\n        self.seek.hoverTime.connect(self._hover_time)\n        self.seek.hoverLeft.connect(self._hide_thumb)"
        )

    # 4. Add the actual methods before attach_overlay
    methods_code = '''
    def _hover_time(self, seconds: float, x: int, y: int) -> None:
        if not self.thumb_card or not self._overlay_parent: return
        self._last_hover = (seconds, x, y)
        chapter = ""
        for item in self._chapters:
            if float(item.get("start", 0)) <= seconds <= float(item.get("end", self._duration)):
                chapter = str(item.get("title", ""))
                break
        seed = getattr(self, "thumb_card_seed", "harbour")
        path = str(self._media.get("path") or "")
        bucket = int(max(0.0, seconds) // 2) * 2
        frame = self._frame_cache.get((path, bucket))
        if frame is None and path and not path.startswith("demo://") and self._media.get("kind") != "audio":
            self._hover_fetch_timer.start()
        global_pos = self.seek.mapTo(self._overlay_parent, QPoint(x, 0))
        self.thumb_card.show_at(seconds, chapter, global_pos.x(), self._overlay_parent.height() - self.height() - 8, seed, frame=frame)

    def _fetch_hover_frame(self) -> None:
        if not self._last_hover: return
        seconds, _, _ = self._last_hover
        path = str(self._media.get("path") or "")
        if not path or path.startswith("demo://") or not Path(path).is_file(): return
        bucket = int(max(0.0, seconds) // 2) * 2
        key = (path, bucket)
        if key in self._frame_cache or key in self._pending_frames: return
        self._pending_frames.add(key)
        def _worker() -> None:
            try:
                from ...services.thumbnails import hover_frame
                img_path = hover_frame(path, float(bucket), 320, 180)
                self._previewFrameReady.emit(path, bucket, str(img_path) if img_path and img_path.exists() else "")
            except Exception:
                self._previewFrameReady.emit(path, bucket, "")
        threading.Thread(target=_worker, daemon=True).start()

    def _on_preview_frame_ready(self, path: str, bucket: int, img_path: str) -> None:
        self._pending_frames.discard((path, bucket))
        if img_path:
            pix = QPixmap(img_path)
            if not pix.isNull():
                self._frame_cache[(path, bucket)] = pix
                if self._last_hover and str(self._media.get("path") or "") == path:
                    sec, x, y = self._last_hover
                    if int(max(0.0, sec) // 2) * 2 == bucket:
                        self._hover_time(sec, x, y)

    def _hide_thumb(self) -> None:
        self._last_hover = None
        if self.thumb_card: self.thumb_card.hide()

    def attach_overlay(self, parent: QWidget) -> None:
'''
    if "_hover_time" not in code:
        code = code.replace("    def attach_overlay(self, parent: QWidget) -> None:\n", methods_code)

    # 5. Fix set_media_art (to enable audio waveform and thumb seed)
    if "def set_media_art" not in code:
        media_art_code = '''
    def set_media_art(self, media: dict) -> None:
        self._media = dict(media or {})
        self.thumb_card_seed = str((media or {}).get("artwork") or "harbour")
        path = str(self._media.get("path") or "")
        is_audio = (self._media.get("kind") == "audio") or path.startswith("demo://audio") or path.lower().endswith((".mp3", ".flac", ".wav", ".ogg", ".m4a", ".aac"))
        if hasattr(self.seek, 'show_waveform'):
            self.seek.show_waveform = bool(is_audio)
            self.seek.update()

    def set_customize_mode(self, enabled: bool) -> None:
'''
        code = code.replace("    def set_customize_mode(self, enabled: bool) -> None:\n", media_art_code)

    bp.write_text(code)
    print("✅ Hover Preview restored successfully!")

print("Done! Run: python -m ar_player")
