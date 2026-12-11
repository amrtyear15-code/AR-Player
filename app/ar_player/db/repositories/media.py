"""Media, watch-history, bookmarks and subtitle assignment persistence."""
from __future__ import annotations

import time
from typing import Any

from ..schema import Database


class MediaRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def get_or_create(self, path: str, **meta: Any) -> int:
        row = self.db.one("SELECT id FROM media WHERE path=?", (path,))
        if row:
            media_id = int(row["id"])
            if meta:
                self.update(media_id, **meta)
            return media_id
        fields = {
            "path": path,
            "title": meta.get("title") or path.rsplit("/", 1)[-1],
            "kind": meta.get("kind", "video"),
            "series": meta.get("series"),
            "season": meta.get("season"),
            "episode": meta.get("episode"),
            "duration_sec": float(meta.get("duration_sec") or 0),
            "year": meta.get("year"),
            "artist": meta.get("artist"),
            "album": meta.get("album"),
            "track": meta.get("track"),
            "disc": meta.get("disc"),
            "size": int(meta.get("size") or 0),
            "mtime": float(meta.get("mtime") or 0),
            "added_at": time.time(),
            "artwork": meta.get("artwork"),
            "uri": meta.get("uri"),
            "is_demo": 0,
            "bitrate": int(meta.get("bitrate") or 0),
            "width": int(meta.get("width") or 0),
            "height": int(meta.get("height") or 0),
        }
        cols = ", ".join(fields)
        marks = ", ".join("?" for _ in fields)
        cur = self.db.execute(f"INSERT INTO media ({cols}) VALUES ({marks})", tuple(fields.values()))
        return int(cur.lastrowid)

    def update(self, media_id: int, **meta: Any) -> None:
        allowed = {"title", "kind", "series", "season", "episode", "duration_sec",
                   "year", "artist", "album", "track", "disc", "size", "mtime",
                   "artwork", "uri", "bitrate", "width", "height"}
        pairs = {k: v for k, v in meta.items() if k in allowed}
        if not pairs:
            return
        clause = ", ".join(f"{k}=?" for k in pairs)
        self.db.execute(f"UPDATE media SET {clause} WHERE id=?", (*pairs.values(), media_id))

    def get(self, media_id: int):
        return self.db.one("SELECT * FROM media WHERE id=?", (media_id,))

    def list(self, kind: str | None = None, search: str = "", limit: int = 500):
        sql = "SELECT * FROM media WHERE is_demo=0"
        params: list[Any] = []
        clauses = []
        if kind:
            clauses.append("kind=?")
            params.append(kind)
        if search:
            clauses.append("(title LIKE ? OR series LIKE ? OR artist LIKE ? OR album LIKE ?)")
            params += [f"%{search}%"] * 4
        if clauses:
            sql += " AND " + " AND ".join(clauses)
        sql += " ORDER BY added_at DESC LIMIT ?"
        params.append(limit)
        return self.db.query(sql, params)

    def series_episodes(self, series: str | None, limit: int = 300):
        if not series:
            return []
        return self.db.query(
            "SELECT * FROM media WHERE series=? ORDER BY season, episode, title LIMIT ?",
            (series, limit),
        )

    def with_progress(self, kind: str | None = None, limit: int = 200):
        sql = """SELECT m.*, h.position_sec, h.duration_sec, h.percent, h.last_played,
                        h.watched
                 FROM media m LEFT JOIN watch_history h ON h.media_id=m.id"""
        params: list[Any] = []
        sql += " WHERE m.is_demo=0"
        if kind:
            sql += " AND m.kind=?"
            params.append(kind)
        sql += " ORDER BY COALESCE(h.last_played, m.added_at) DESC LIMIT ?"
        params.append(limit)
        return self.db.query(sql, params)

    def by_path(self, path: str):
        return self.db.one("SELECT * FROM media WHERE path=?", (path,))


class WatchRepository:
    """Persists position exactly as the player flushes it."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def save(self, media_id: int, position: float, duration: float,
             watched_threshold: float = 0.95) -> dict:
        position = max(0.0, float(position or 0))
        duration = max(0.0, float(duration or 0))
        percent = (position / duration) if duration > 0 else 0.0
        watched = 1 if percent >= watched_threshold and duration > 0 else 0
        stored_position = 0.0 if watched else position
        self.db.execute(
            """INSERT INTO watch_history (media_id, position_sec, duration_sec, percent,
                                          last_played, watched)
               VALUES (?,?,?,?,?,?)
               ON CONFLICT(media_id) DO UPDATE SET
                 position_sec=excluded.position_sec,
                 duration_sec=excluded.duration_sec,
                 percent=excluded.percent,
                 last_played=excluded.last_played,
                 watched=excluded.watched""",
            (media_id, stored_position, duration, percent, time.time(), watched),
        )
        return {"position": stored_position, "percent": percent, "watched": watched}

    def get(self, media_id: int):
        return self.db.one("SELECT * FROM watch_history WHERE media_id=?", (media_id,))

    def resume_position(self, media_id: int) -> float:
        row = self.get(media_id)
        if not row or row["watched"]:
            return 0.0
        if float(row["position_sec"] or 0) <= 5.0:
            return 0.0
        return float(row["position_sec"])

    def continue_watching(self, limit: int = 8):
        return self.db.query(
            """SELECT m.*, h.position_sec, h.duration_sec, h.percent, h.last_played, h.watched
               FROM watch_history h JOIN media m ON m.id=h.media_id
               WHERE h.watched=0 AND h.position_sec>=5 AND m.kind='video'
                 AND m.is_demo=0 AND m.path NOT LIKE 'http://%'
                 AND m.path NOT LIKE 'https://%' AND m.path NOT LIKE 'rtsp://%'
               ORDER BY h.last_played DESC LIMIT ?""", (limit,))

    def history(self, limit: int = 60):
        return self.db.query(
            """SELECT m.*, h.position_sec, h.duration_sec, h.percent, h.last_played,
                      h.watched
               FROM watch_history h JOIN media m ON m.id=h.media_id
               WHERE m.is_demo=0 AND (h.position_sec>0 OR h.watched=1)
               ORDER BY h.last_played DESC LIMIT ?""", (limit,))

    def most_played(self, limit: int = 8):
        return self.db.query(
            """SELECT m.*, COUNT(h.media_id) AS plays, MAX(h.last_played) AS last
               FROM media m LEFT JOIN watch_history h ON h.media_id=m.id
               WHERE m.is_demo=0
               GROUP BY m.id ORDER BY plays DESC, last DESC LIMIT ?""", (limit,))


class BookmarkRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, media_id: int, time_sec: float, label: str = "") -> int:
        cur = self.db.execute(
            "INSERT INTO bookmarks (media_id, time_sec, label, created_at) VALUES (?,?,?,?)",
            (media_id, time_sec, label or f"Bookmark at {_clock(time_sec)}", time.time()),
        )
        return int(cur.lastrowid)

    def list(self, media_id: int):
        return self.db.query(
            "SELECT * FROM bookmarks WHERE media_id=? ORDER BY time_sec", (media_id,))

    def remove(self, bookmark_id: int) -> None:
        self.db.execute("DELETE FROM bookmarks WHERE id=?", (bookmark_id,))


class SubtitleRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def assign(self, media_id: int, track_path: str, secondary: str = "",
               encoding: str = "auto", delay_ms: int = 0,
               preset: str = "Default Preset", mode: str = "manual") -> None:
        existing = self.get(media_id)
        now = time.time()
        if existing:
            self.db.execute(
                """UPDATE subtitle_assignments SET track_path=?, secondary_path=?,
                   mode=?, encoding=?, delay_ms=?, preset=?, updated_at=? WHERE id=?""",
                (track_path, secondary, mode, encoding, delay_ms, preset, now,
                 existing["id"]))
        else:
            self.db.execute(
                """INSERT INTO subtitle_assignments
                   (media_id, track_path, secondary_path, mode, encoding, delay_ms, preset, updated_at)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (media_id, track_path, secondary, mode, encoding, delay_ms, preset, now),
            )

    def get(self, media_id: int):
        return self.db.one(
            "SELECT * FROM subtitle_assignments WHERE media_id=? ORDER BY updated_at DESC",
            (media_id,))

    def save_pairing(self, pairs: list[tuple[int, str, str]], preset: str = "Default Preset") -> None:
        now = time.time()
        for media_id, path, encoding in pairs:
            existing = self.get(media_id)
            if existing:
                self.db.execute(
                    """UPDATE subtitle_assignments
                       SET track_path=?, encoding=?, preset=?, updated_at=? WHERE id=?""",
                    (path, encoding, preset, now, existing["id"]))
            else:
                self.db.execute(
                    """INSERT INTO subtitle_assignments
                       (media_id, track_path, secondary_path, mode, encoding, delay_ms, preset, updated_at)
                       VALUES (?,?,'','manual',?,0,?,?)""",
                    (media_id, path, encoding, preset, now))


class IPTVRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def add_source(self, name: str, url: str, channels: list[dict]) -> int:
        cur = self.db.execute(
            "INSERT INTO iptv_sources (name, url, added_at) VALUES (?,?,?)",
            (name, url, time.time()))
        source_id = int(cur.lastrowid)
        self.db.executemany(
            """INSERT INTO iptv_channels
               (source_id, name, url, group_name, logo, epg_id) VALUES (?,?,?,?,?,?)""",
            [(source_id, c.get("name", ""), c.get("url", ""), c.get("group", ""),
              c.get("logo", ""), c.get("tvg_id", "")) for c in channels if c.get("url")],
        )
        return source_id

    def channels(self, search: str = "", group: str = "", limit: int = 500):
        sql = "SELECT * FROM iptv_channels"
        clauses, params = [], []
        if search:
            clauses.append("(name LIKE ? OR group_name LIKE ?)")
            params += [f"%{search}%", f"%{search}%"]
        if group:
            clauses.append("group_name=?")
            params.append(group)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY favorite DESC, name LIMIT ?"
        params.append(limit)
        return self.db.query(sql, params)

    def groups(self):
        return self.db.query(
            "SELECT group_name, COUNT(*) AS n FROM iptv_channels GROUP BY group_name ORDER BY n DESC")

    def toggle_favorite(self, channel_id: int) -> None:
        self.db.execute(
            "UPDATE iptv_channels SET favorite=1-favorite WHERE id=?", (channel_id,))


def _clock(seconds: float) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
