"""Two-pane Left Sidebar matching the hierarchical media explorer design."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QEasingCurve, QPropertyAnimation, QRect, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QLineEdit,
                             QMenu, QPushButton, QScrollArea, QToolButton, QVBoxLayout, QWidget)

from ...constants import AUDIO_EXTENSIONS, VIDEO_EXTENSIONS
from ...db.repositories import RepositoryHub
from ...services.filename_parser import parse_filename
from ..theme import theme
from ..theme.icons import IconFactory
from ..widgets.common import IconButton
from ..widgets.media_row import MediaRow


class _RailIconBtn(QToolButton):
    def __init__(self, key: str, icon: str, tip: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key, self.icon_name = key, icon
        self.setCheckable(True)
        self.setToolTip(tip)
        self.setFixedSize(34, 34)
        self.setIconSize(QSize(17, 17))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.refresh()

    def refresh(self) -> None:
        t = theme()
        on = self.isChecked()
        self.setStyleSheet(
            f"QToolButton {{ background:{t.elevated if on else 'transparent'}; border:none; border-radius:6px; }}"
            f"QToolButton:hover {{ background:{t.elevated}; }}"
        )
        self.setIcon(IconFactory.icon(self.icon_name, 17, t.accent if on else t.muted, t.accent))

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self.isChecked():
            p = QPainter(self)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme().accent))
            p.drawRoundedRect(0, 7, 3, self.height() - 14, 1.5, 1.5)
            p.end()


class _SidebarTile(QWidget):
    clicked = pyqtSignal()

    def __init__(self, icon_name: str, title: str, accent_icon: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(36)
        t = theme()
        self.setStyleSheet(f"QWidget {{ background:transparent; border-radius:5px; }} QWidget:hover {{ background:{t.elevated}; }}")
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 4, 8, 4)
        row.setSpacing(10)
        ico = QLabel()
        ico.setFixedSize(20, 20)
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ico.setStyleSheet("background:transparent;")
        ico.setPixmap(IconFactory.icon(icon_name, 16, t.accent if accent_icon else t.muted, t.accent).pixmap(16, 16))
        row.addWidget(ico)
        lbl = QLabel(title)
        lbl.setStyleSheet(f"background:transparent; color:{t.text}; font-size:12px;")
        row.addWidget(lbl, 1)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class LibraryDrawer(QWidget):
    playMedia = pyqtSignal(dict)
    closeRequested = pyqtSignal()
    queueChanged = pyqtSignal()
    openFilesRequested = pyqtSignal()
    openFolderRequested = pyqtSignal()
    openStreamRequested = pyqtSignal()
    newPlaylistRequested = pyqtSignal()
    RAIL_ITEMS = [("home", "home", "Home"), ("videos", "videos", "Videos"), ("music", "music", "Music"),
                  ("network", "network", "Network"), ("playlists", "playlists", "Playlists"), ("recent", "recent", "Recent")]

    def __init__(self, hub: RepositoryHub, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.hub = hub
        self.setObjectName("Drawer")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(342)
        self._open, self._media, self._section = False, {}, "videos"
        self._trail: list[tuple[str, str]] = []
        self._history: list[tuple[str, list[tuple[str, str]]]] = []
        self._hist_idx, self._sort_mode, self._compact, self._search_vis = -1, "name_asc", False, False
        self._current_items: list[dict] = []
        self._anim = QPropertyAnimation(self, b"geometry", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.rail = QWidget()
        self.rail.setFixedWidth(46)
        rl = QVBoxLayout(self.rail)
        rl.setContentsMargins(6, 10, 6, 10)
        rl.setSpacing(6)
        self._rail_btns: dict[str, _RailIconBtn] = {}
        grp = QButtonGroup(self)
        grp.setExclusive(True)
        for k, ic, tip in self.RAIL_ITEMS:
            b = _RailIconBtn(k, ic, tip)
            b.clicked.connect(lambda checked=False, key=k: self._navigate_section(key))
            grp.addButton(b)
            rl.addWidget(b, alignment=Qt.AlignmentFlag.AlignHCenter)
            self._rail_btns[k] = b
        self.add_rail_btn = _RailIconBtn("add", "plus", "Add media, stream, or playlist")
        self.add_rail_btn.setCheckable(False)
        self.add_rail_btn.clicked.connect(self._show_add_menu)
        rl.addWidget(self.add_rail_btn, alignment=Qt.AlignmentFlag.AlignHCenter)
        rl.addStretch(1)
        root.addWidget(self.rail)

        self.vdiv = QFrame()
        self.vdiv.setFixedWidth(1)
        root.addWidget(self.vdiv)

        pane = QWidget()
        pl = QVBoxLayout(pane)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(0)
        nav = QHBoxLayout()
        nav.setContentsMargins(8, 10, 8, 4)
        nav.setSpacing(2)
        self.back_btn = IconButton("chevron_left", 14, "Back")
        self.back_btn.setFixedSize(24, 24)
        self.back_btn.clicked.connect(self._go_back)
        nav.addWidget(self.back_btn)
        self.fwd_btn = IconButton("chevron_right", 14, "Forward")
        self.fwd_btn.setFixedSize(24, 24)
        self.fwd_btn.clicked.connect(self._go_forward)
        nav.addWidget(self.fwd_btn)
        self.crumbs_holder = QHBoxLayout()
        self.crumbs_holder.setContentsMargins(4, 0, 4, 0)
        self.crumbs_holder.setSpacing(3)
        nav.addLayout(self.crumbs_holder, 1)
        self.more_btn = IconButton("more", 14, "Options")
        self.more_btn.setFixedSize(24, 24)
        self.more_btn.clicked.connect(self._show_add_menu)
        nav.addWidget(self.more_btn)
        self.close_btn = IconButton("close", 13, "Close sidebar (F12)")
        self.close_btn.setFixedSize(24, 24)
        self.close_btn.clicked.connect(self.closeRequested)
        nav.addWidget(self.close_btn)
        pl.addLayout(nav)

        meta = QHBoxLayout()
        meta.setContentsMargins(12, 2, 8, 6)
        meta.setSpacing(4)
        self.count_label = QLabel("0 items")
        self.count_label.setObjectName("Tiny")
        meta.addWidget(self.count_label, 1)
        self.sort_btn = IconButton("sort", 14, "Sort")
        self.sort_btn.setFixedSize(24, 24)
        self.sort_btn.clicked.connect(self._show_sort_menu)
        meta.addWidget(self.sort_btn)
        self.view_btn = IconButton("list_music", 14, "Compact / Detailed")
        self.view_btn.setFixedSize(24, 24)
        self.view_btn.clicked.connect(self._toggle_compact)
        meta.addWidget(self.view_btn)
        self.search_btn = IconButton("search", 14, "Search")
        self.search_btn.setFixedSize(24, 24)
        self.search_btn.clicked.connect(self._toggle_search)
        meta.addWidget(self.search_btn)
        pl.addLayout(meta)

        self.search_wrap = QWidget()
        sw = QHBoxLayout(self.search_wrap)
        sw.setContentsMargins(10, 0, 10, 8)
        self.search = QLineEdit()
        self.search.setObjectName("SearchBar")
        self.search.setPlaceholderText("Filter items...")
        self.search.setFixedHeight(28)
        self.search.textChanged.connect(self.refresh)
        sw.addWidget(self.search)
        self.search_wrap.hide()
        pl.addWidget(self.search_wrap)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body = QWidget()
        self.rows = QVBoxLayout(self.body)
        self.rows.setContentsMargins(8, 2, 8, 12)
        self.rows.setSpacing(2)
        self.scroll.setWidget(self.body)
        pl.addWidget(self.scroll, 1)
        root.addWidget(pane, 1)
        self._navigate_section("videos", record=True)

    @property
    def is_open(self) -> bool:
        return self._open

    def _style_chrome(self) -> None:
        t = theme()
        self.rail.setStyleSheet(f"background:{t.sidebar};")
        self.vdiv.setStyleSheet(f"background:{t.border};")
        for b in self._rail_btns.values():
            b.refresh()
        self.add_rail_btn.refresh()

    def set_media(self, media: dict) -> None:
        self._media = dict(media or {})
        ps = str(self._media.get("path") or "")
        if ps and not ps.startswith("demo://"):
            fd = Path(ps).parent
            tr = [(fd.parent.name, f"dir:{fd.parent}")] if fd.parent.name not in ("", "/") else []
            tr.append((fd.name or "Folder", f"dir:{fd}"))
            self._section = "music" if self._media.get("kind") == "audio" else "videos"
            self._trail = tr
            self._sync_rail()
        if self.isVisible():
            self.refresh()

    def _sync_rail(self) -> None:
        if self._section in self._rail_btns:
            self._rail_btns[self._section].setChecked(True)
        for b in self._rail_btns.values():
            b.refresh()

    def _navigate_section(self, sec: str, trail: list[tuple[str, str]] | None = None, record: bool = True) -> None:
        self._section, self._trail = sec, list(trail or [])
        self._sync_rail()
        if record:
            self._push_hist()
        self.refresh()

    def _push_trail(self, lbl: str, key: str) -> None:
        self._trail.append((lbl, key))
        self._push_hist()
        self.refresh()

    def _push_hist(self) -> None:
        st = (self._section, list(self._trail))
        if 0 <= self._hist_idx < len(self._history) and self._history[self._hist_idx] == st:
            return
        self._history = self._history[: self._hist_idx + 1] + [st]
        self._hist_idx = len(self._history) - 1
        self.back_btn.setEnabled(self._hist_idx > 0)
        self.fwd_btn.setEnabled(False)

    def _go_back(self) -> None:
        if self._hist_idx > 0:
            self._hist_idx -= 1
            self._section, tr = self._history[self._hist_idx]
            self._trail = list(tr)
            self._sync_rail()
            self.back_btn.setEnabled(self._hist_idx > 0)
            self.fwd_btn.setEnabled(True)
            self.refresh()

    def _go_forward(self) -> None:
        if self._hist_idx < len(self._history) - 1:
            self._hist_idx += 1
            self._section, tr = self._history[self._hist_idx]
            self._trail = list(tr)
            self._sync_rail()
            self.back_btn.setEnabled(True)
            self.fwd_btn.setEnabled(self._hist_idx < len(self._history) - 1)
            self.refresh()

    def _rebuild_crumbs(self) -> None:
        while self.crumbs_holder.count():
            it = self.crumbs_holder.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        t = theme()
        names = {"home": "Home", "videos": "Videos", "music": "Music", "network": "Network", "playlists": "Playlists", "recent": "Recent"}
        parts = [(names.get(self._section, "Library"), -1)] + [(l, i) for i, (l, _) in enumerate(self._trail)]
        if len(parts) > 3:
            parts = [("...", parts[-3][1]), parts[-2], parts[-1]]
        for i, (txt, ti) in enumerate(parts):
            if i > 0:
                s = QLabel("▸")
                s.setStyleSheet(f"color:{t.muted}; font-size:10px;")
                self.crumbs_holder.addWidget(s)
            b = QPushButton(txt)
            b.setFlat(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            last = i == len(parts) - 1
            b.setStyleSheet(f"QPushButton {{ border:none; background:transparent; padding:1px 2px; font-size:12px; color:{t.text if last else t.muted}; font-weight:{'600' if last else '400'}; }} QPushButton:hover {{ color:{t.accent}; }}")
            b.clicked.connect(lambda checked=False, idx=ti: self._jump(idx))
            self.crumbs_holder.addWidget(b)
        self.crumbs_holder.addStretch(1)

    def _jump(self, idx: int) -> None:
        self._trail = [] if idx < 0 else self._trail[: idx + 1]
        self._push_hist()
        self.refresh()

    def _toggle_search(self) -> None:
        self._search_vis = not self._search_vis
        self.search_wrap.setVisible(self._search_vis)
        if self._search_vis:
            self.search.setFocus()
        else:
            self.search.clear()

    def _toggle_compact(self) -> None:
        self._compact = not self._compact
        self.refresh()

    def _show_add_menu(self) -> None:
        m = QMenu(self)
        af = m.addAction("Open Media Files...")
        ad = m.addAction("Add Media Folder...")
        as_ = m.addAction("Add Network Stream...")
        ap = m.addAction("Create Playlist...")
        m.addSeparator()
        aq = m.addAction("Queue All Visible Items")
        ch = m.exec(self.add_rail_btn.mapToGlobal(self.add_rail_btn.rect().bottomRight()))
        if ch == af: self.openFilesRequested.emit()
        elif ch == ad: self.openFolderRequested.emit()
        elif ch == as_: self.openStreamRequested.emit()
        elif ch == ap: self.newPlaylistRequested.emit()
        elif ch == aq: self._queue_all()

    def _show_sort_menu(self) -> None:
        m = QMenu(self)
        for k, lb in (("name_asc", "Name (A → Z)"), ("name_desc", "Name (Z → A)"), ("duration_desc", "Longest First")):
            a = m.addAction(lb)
            a.setCheckable(True)
            a.setChecked(self._sort_mode == k)
            a.triggered.connect(lambda checked=False, mode=k: (setattr(self, "_sort_mode", mode), self.refresh()))
        m.exec(self.sort_btn.mapToGlobal(self.sort_btn.rect().bottomLeft()))

    def _scan_dir(self, folder: Path) -> tuple[list[Path], list[dict]]:
        subs, files, allowed = [], [], VIDEO_EXTENSIONS | AUDIO_EXTENSIONS
        try:
            for e in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
                if e.name.startswith("."): continue
                if e.is_dir(): subs.append(e)
                elif e.is_file() and e.suffix.lower() in allowed:
                    r = self.hub.media.by_path(str(e))
                    if r is not None: files.append(dict(r))
                    else:
                        meta = parse_filename(e)
                        meta["path"], meta["kind"] = str(e), ("audio" if e.suffix.lower() in AUDIO_EXTENSIONS else "video")
                        meta.setdefault("title", e.name)
                        files.append(meta)
        except OSError:
            pass
        return subs, files

    def _add_hdr(self, title: str, sec: str) -> None:
        t = theme()
        b = QPushButton(f"{title}   ›")
        b.setFlat(True)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setStyleSheet(f"QPushButton {{ text-align:left; border:none; background:transparent; color:{t.text}; font-size:12px; font-weight:600; padding:10px 6px 4px 6px; }} QPushButton:hover {{ color:{t.accent}; }}")
        b.clicked.connect(lambda: self._navigate_section(sec))
        self.rows.addWidget(b)

    def _add_item(self, d: dict) -> None:
        disp = dict(d)
        ps = str(disp.get("path") or "")
        if ps and not ps.startswith("demo://"):
            disp["title"] = Path(ps).name
        elif disp.get("season") is not None and disp.get("episode") is not None:
            disp["title"] = f"{int(disp['season']):02d}x{int(disp['episode']):02d}  {disp['title']}"
        it = MediaRow(disp, 34 if self._compact else 46)
        if str(self._media.get("path") or "") == ps and ps:
            it.setStyleSheet(f"background:{theme().elevated}; border-left:2px solid {theme().accent};")
        it.activated.connect(self.playMedia)
        self.rows.addWidget(it)

    def refresh(self) -> None:
        self._style_chrome()
        self._rebuild_crumbs()
        while self.rows.count():
            it = self.rows.takeAt(0)
            if it.widget(): it.widget().deleteLater()
        needle, self._current_items, total = self.search.text().strip().lower(), [], 0
        leaf = self._trail[-1][1] if self._trail else ""

        if leaf.startswith("dir:"):
            subs, files = self._scan_dir(Path(leaf[4:]))
            t = _SidebarTile("plus", "Add", True)
            t.clicked.connect(self.openFolderRequested)
            self.rows.addWidget(t)
            for sd in subs:
                if not needle or needle in sd.name.lower():
                    tile = _SidebarTile("folder", sd.name)
                    tile.clicked.connect(lambda p=sd: self._push_trail(p.name, f"dir:{p}"))
                    self.rows.addWidget(tile); total += 1
            for f in self._sort(files):
                if not needle or needle in str(f.get("title") or "").lower():
                    self._current_items.append(f); self._add_item(f); total += 1
        elif self._section == "home":
            vids = [dict(r) for r in self.hub.media.with_progress("video", 30)]
            auds = [dict(r) for r in self.hub.media.with_progress("audio", 20)]
            self._current_items, total = vids[:3] + auds[:3], len(vids) + len(auds)
            self._add_hdr("Continue Watching", "videos")
            for v in vids[:3]: self._add_item(v)
            self._add_hdr("Listen Again", "music")
            for a in auds[:3]: self._add_item(a)
            self._add_hdr("Frequently Visited Folders", "videos")
            seen = []
            for m in vids + auds:
                p = str(m.get("path") or "")
                if p and not p.startswith("demo://") and Path(p).parent not in seen and Path(p).parent.is_dir():
                    seen.append(Path(p).parent)
            for fd in seen[:3]:
                tile = _SidebarTile("folder", fd.name)
                tile.clicked.connect(lambda p=fd: self._navigate_section("videos", [(p.name, f"dir:{p}")]))
                self.rows.addWidget(tile)
        elif self._section == "videos":
            t = _SidebarTile("plus", "Add", True)
            t.clicked.connect(self.openFolderRequested)
            self.rows.addWidget(t)
            vids = self._sort([dict(r) for r in self.hub.media.with_progress("video", 150)])
            if not leaf:
                fds, sers = {}, {}
                for v in vids:
                    p = str(v.get("path") or "")
                    if p and not p.startswith("demo://"): fds.setdefault(Path(p).parent, []).append(v)
                    else: sers.setdefault(str(v.get("series") or "Films"), []).append(v)
                for fd in sorted(fds, key=lambda x: x.name.lower()):
                    if not needle or needle in fd.name.lower():
                        tile = _SidebarTile("folder", fd.name)
                        tile.clicked.connect(lambda p=fd: self._push_trail(p.name, f"dir:{p}"))
                        self.rows.addWidget(tile); total += 1
                for sn in sorted(sers):
                    if not needle or needle in sn.lower():
                        tile = _SidebarTile("folder", sn)
                        tile.clicked.connect(lambda s=sn: self._push_trail(s, f"series:{s}"))
                        self.rows.addWidget(tile); total += 1
            else:
                for v in [x for x in vids if not leaf.startswith("series:") or str(x.get("series") or "Films") == leaf[7:]]:
                    if not needle or needle in str(v.get("title") or "").lower():
                        self._current_items.append(v); self._add_item(v); total += 1
        elif self._section == "music":
            t = _SidebarTile("plus", "Add", True)
            t.clicked.connect(self.openFilesRequested)
            self.rows.addWidget(t)
            auds = self._sort([dict(r) for r in self.hub.media.with_progress("audio", 150)])
            if not leaf:
                for k, ic, lb in (("mcat:songs", "music", "Songs"), ("mcat:albums", "disc", "Albums"), ("mcat:artists", "user", "Artists"), ("mcat:genres", "waveform", "Genres")):
                    tile = _SidebarTile(ic, lb)
                    tile.clicked.connect(lambda l=lb, key=k: self._push_trail(l, key))
                    self.rows.addWidget(tile); total += 1
            else:
                for a in auds:
                    if not needle or needle in str(a.get("title") or "").lower():
                        self._current_items.append(a); self._add_item(a); total += 1
        elif self._section == "network":
            t = _SidebarTile("plus", "Add Network Stream", True)
            t.clicked.connect(self.openStreamRequested)
            self.rows.addWidget(t)
            for lb in ("Podcasts", "Radio"):
                tile = _SidebarTile("network", lb); tile.clicked.connect(self.openStreamRequested)
                self.rows.addWidget(tile); total += 1
        elif self._section == "playlists":
            t = _SidebarTile("plus", "Create playlist", True)
            t.clicked.connect(self.newPlaylistRequested)
            self.rows.addWidget(t)
            pls = [dict(r) for r in self.hub.playlists.all()] if hasattr(self.hub, "playlists") and hasattr(self.hub.playlists, "all") else []
            for pl in pls:
                nm = str(pl.get("name") or "Playlist")
                if not needle or needle in nm.lower():
                    tile = _SidebarTile("playlists", nm)
                    tile.clicked.connect(lambda p=pl: self._push_trail(str(p.get("name")), f"pl:{p.get('id')}"))
                    self.rows.addWidget(tile); total += 1
        elif self._section == "recent":
            for r in [dict(x) for x in self.hub.media.with_progress(None, 50)]:
                if not needle or needle in str(r.get("title") or "").lower():
                    self._current_items.append(r); self._add_item(r); total += 1
        self.count_label.setText(f"{total} item{'s' if total != 1 else ''}")
        self.rows.addStretch(1)

    def _sort(self, items: list[dict]) -> list[dict]:
        if self._sort_mode == "name_desc": items.sort(key=lambda x: str(x.get("title") or "").lower(), reverse=True)
        elif self._sort_mode == "duration_desc": items.sort(key=lambda x: float(x.get("duration_sec") or 0), reverse=True)
        else: items.sort(key=lambda x: str(x.get("title") or "").lower())
        return items

    def _queue_all(self) -> None:
        added = 0
        for it in self._current_items:
            mid = int(it.get("id") or 0) or (self.hub.media.get_or_create(str(it["path"]), **it) if it.get("path") else 0)
            if mid: self.hub.queue.add(mid); added += 1
        if added: self.queueChanged.emit()

    def _target_rect(self, parent: QWidget, visible: bool) -> QRect:
        win = self.window()
        m = 0 if getattr(win, "_fullscreen", False) else 8
        tb, bb, vis = getattr(win, "top", None), getattr(win, "bottom", None), getattr(win, "_controls_visible", True)
        ty = m + (tb.height() + 4 if (tb and (tb.isVisible() or vis)) else 0)
        by = parent.height() - m - (bb.height() + 4 if (bb and (bb.isVisible() or vis)) else 0)
        return QRect(m if visible else -self.width(), ty, self.width(), max(220, by - ty))

    def popup(self, parent: QWidget) -> None:
        if self._open: return
        self.refresh()
        h, s = self._target_rect(parent, False), self._target_rect(parent, True)
        self.setGeometry(h); self.show(); self.raise_(); self._open = True
        self._anim.stop(); self._anim.setStartValue(h); self._anim.setEndValue(s); self._anim.start()

    def dismiss(self) -> None:
        if not self._open: return
        p = self.parentWidget()
        if not p: self.hide(); self._open = False; return
        s = self.geometry(); h = QRect(-self.width(), s.y(), self.width(), s.height())
        self._anim.stop(); self._anim.setStartValue(s); self._anim.setEndValue(h)
        self._anim.finished.connect(self._after_hide); self._anim.start(); self._open = False

    def _after_hide(self) -> None:
        self.hide()
        try: self._anim.finished.disconnect(self._after_hide)
        except TypeError: pass
