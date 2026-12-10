"""Queue and multi-tab playlist persistence (order and per-item progress)."""
from __future__ import annotations

import time
from pathlib import Path

from ..schema import Database

ITEM_SELECT = """
SELECT pi.id AS item_id, pi.playlist_id, pi.position, pi.watch_position, pi.watch_percent,
       m.*, COALESCE(h.position_sec, pi.watch_position) AS resume_sec,
       COALESCE(h.percent, pi.watch_percent) AS progress,
       h.watched
FROM playlist_items pi
JOIN media m ON m.id = pi.media_id
LEFT JOIN watch_history h ON h.media_id = m.id
"""


class PlaylistRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    # -- tabs ------------------------------------------------------------
    def tabs(self):
        return self.db.query(
            "SELECT * FROM playlists ORDER BY tab_index, id")

    def open_tabs(self):
        return self.db.query(
            "SELECT * FROM playlists WHERE is_open=1 ORDER BY tab_index, id")

    def active_tab(self):
        row = self.db.one("SELECT active_playlist FROM tab_state WHERE id=1")
        if row and row["active_playlist"]:
            tab = self.db.one("SELECT * FROM playlists WHERE id=?", (row["active_playlist"],))
            if tab:
                return tab
        tabs = self.open_tabs()
        return tabs[0] if tabs else None

    def set_active(self, playlist_id: int) -> None:
        self.db.execute("UPDATE tab_state SET active_playlist=? WHERE id=1", (playlist_id,))

    def create(self, name: str, open_tab: bool = True) -> int:
        index = int(self.db.one("SELECT COALESCE(MAX(tab_index),0)+1 FROM playlists")[0])
        cur = self.db.execute(
            """INSERT INTO playlists (name, created_at, updated_at, is_open, tab_index)
               VALUES (?,?,?,?,?)""",
            (name or "Untitled playlist", time.time(), time.time(),
             1 if open_tab else 0, index))
        pid = int(cur.lastrowid)
        if open_tab:
            self.set_active(pid)
        return pid

    def rename(self, playlist_id: int, name: str) -> None:
        self.db.execute("UPDATE playlists SET name=?, updated_at=? WHERE id=?",
                        (name, time.time(), playlist_id))

    def delete(self, playlist_id: int) -> None:
        self.db.execute("DELETE FROM playlists WHERE id=?", (playlist_id,))
        if self.db.one("SELECT active_playlist FROM tab_state WHERE id=1")[0] == playlist_id:
            rest = self.open_tabs()
            self.db.execute("UPDATE tab_state SET active_playlist=? WHERE id=1",
                            (int(rest[0]["id"]) if rest else 0,))

    def open(self, playlist_id: int) -> None:
        self.db.execute("UPDATE playlists SET is_open=1 WHERE id=?", (playlist_id,))
        self.set_active(playlist_id)

    def close(self, playlist_id: int) -> None:
        self.db.execute("UPDATE playlists SET is_open=0 WHERE id=?", (playlist_id,))

    def ensure_defaults(self) -> int:
        tabs = self.tabs()
        if tabs:
            return int(tabs[0]["id"])
        return self.create("Weekend queue")

    # -- items -----------------------------------------------------------
    def add(self, playlist_id: int, media_id: int) -> int:
        row = self.db.one(
            "SELECT COALESCE(MAX(position),0)+1 AS p FROM playlist_items WHERE playlist_id=?",
            (playlist_id,))
        cur = self.db.execute(
            """INSERT INTO playlist_items (playlist_id, media_id, position, added_at)
               VALUES (?,?,?,?)""",
            (playlist_id, media_id, int(row["p"]), time.time()))
        self.db.execute("UPDATE playlists SET updated_at=? WHERE id=?",
                        (time.time(), playlist_id))
        return int(cur.lastrowid)

    def items(self, playlist_id: int):
        return self.db.query(ITEM_SELECT + " WHERE pi.playlist_id=? ORDER BY pi.position",
                             (playlist_id,))

    def remove_item(self, item_id: int) -> None:
        row = self.db.one("SELECT playlist_id, position FROM playlist_items WHERE id=?",
                          (item_id,))
        self.db.execute("DELETE FROM playlist_items WHERE id=?", (item_id,))
        if row:
            self.db.execute(
                "UPDATE playlist_items SET position=position-1 WHERE playlist_id=? AND position>?",
                (row["playlist_id"], row["position"]))

    def move_item(self, item_id: int, new_index: int) -> None:
        row = self.db.one("SELECT playlist_id, position FROM playlist_items WHERE id=?",
                          (item_id,))
        if not row:
            return
        pid = int(row["playlist_id"])
        items = self.items(pid)
        ids = [int(i["item_id"]) for i in items]
        if item_id not in ids:
            return
        ids.remove(item_id)
        new_index = max(0, min(new_index, len(ids)))
        ids.insert(new_index, item_id)
        for pos, iid in enumerate(ids):
            self.db.execute("UPDATE playlist_items SET position=? WHERE id=?", (pos, iid))

    def update_progress(self, media_id: int, position: float, percent: float) -> None:
        self.db.execute(
            """UPDATE playlist_items SET watch_position=?, watch_percent=?
               WHERE media_id=?""", (position, percent, media_id))

    def export_m3u8(self, playlist_id: int, destination: Path) -> Path:
        items = self.items(playlist_id)
        lines = ["#EXTM3U", "#EXT-X-VERSION:3"]
        for item in items:
            duration = int(float(item["duration_sec"] or 0))
            lines.append(f"#EXTINF:{duration},{item['title']}")
            lines.append(str(item["path"]))
        destination.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return destination


class QueueRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, media_id: int) -> int:
        row = self.db.one("SELECT COALESCE(MAX(position),0)+1 AS p FROM queue")
        cur = self.db.execute(
            "INSERT INTO queue (media_id, position, added_at) VALUES (?,?,?)",
            (media_id, int(row["p"]), time.time()))
        return int(cur.lastrowid)

    def add_many(self, media_ids: list[int]) -> None:
        for media_id in media_ids:
            self.add(media_id)

    def items(self):
        return self.db.query(
            """SELECT q.id AS queue_id, q.position, m.*, COALESCE(h.percent,0) AS progress,
                      COALESCE(h.position_sec,0) AS resume_sec, h.watched
               FROM queue q JOIN media m ON m.id=q.media_id
               LEFT JOIN watch_history h ON h.media_id=m.id
               ORDER BY q.position, q.id""")

    def count(self):
        return int(self.db.one("SELECT COUNT(*) AS n FROM queue")["n"])

    def total_duration(self) -> float:
        row = self.db.one(
            """SELECT COALESCE(SUM(m.duration_sec),0) AS d FROM queue q
               JOIN media m ON m.id=q.media_id""")
        return float(row["d"] or 0)

    def remove(self, queue_id: int) -> None:
        row = self.db.one("SELECT position FROM queue WHERE id=?", (queue_id,))
        self.db.execute("DELETE FROM queue WHERE id=?", (queue_id,))
        if row:
            self.db.execute("UPDATE queue SET position=position-1 WHERE position>?",
                            (row["position"],))

    def move(self, queue_id: int, new_index: int) -> None:
        rows = self.items()
        ids = [int(r["queue_id"]) for r in rows]
        if queue_id not in ids:
            return
        ids.remove(queue_id)
        ids.insert(max(0, min(new_index, len(ids))), queue_id)
        for pos, qid in enumerate(ids):
            self.db.execute("UPDATE queue SET position=? WHERE id=?", (pos, qid))

    def clear(self) -> None:
        self.db.execute("DELETE FROM queue")

    def next_media_id(self, after_media_id: int | None = None) -> int | None:
        rows = self.items()
        if not rows:
            return None
        if after_media_id is None:
            return int(rows[0]["id"])
        found = False
        for row in rows:
            if found:
                return int(row["id"])
            if int(row["id"]) == after_media_id:
                found = True
        return int(rows[0]["id"]) if len(rows) > 1 else None
