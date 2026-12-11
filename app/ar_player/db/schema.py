"""SQLite connection management: WAL, integrity checks, backup and recovery."""
from __future__ import annotations

import logging
import sqlite3
import time
from pathlib import Path

from ..constants import DB_PATH, ensure_dirs
from .migrations import LATEST_VERSION, migrate

log = logging.getLogger(__name__)


class Database:
    def __init__(self, path: Path | str | None = None) -> None:
        ensure_dirs()
        self.path = Path(path) if path else DB_PATH
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = self._open_checked()

    # -- lifecycle -------------------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.isolation_level = None
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    def _open_checked(self) -> sqlite3.Connection:
        conn = self._connect()
        try:
            row = conn.execute("PRAGMA quick_check").fetchone()
            ok = row is not None and str(row[0]).lower() == "ok"
            if ok:
                migrate(conn)
                self._remove_demo_media(conn)
                return conn
            raise sqlite3.DatabaseError("quick_check failed")
        except sqlite3.DatabaseError as exc:
            log.error("Database integrity failure: %s", exc)
            try:
                conn.close()
            except Exception:
                pass
            self._backup_and_reset()
            conn = self._connect()
            migrate(conn)
            self._remove_demo_media(conn)
            return conn

    @staticmethod
    def _remove_demo_media(conn: sqlite3.Connection) -> None:
        demo_ids = "SELECT id FROM media WHERE path LIKE 'demo://%' OR is_demo=1"
        conn.execute("BEGIN IMMEDIATE")
        try:
            for table in ("watch_history", "queue", "playlist_items"):
                conn.execute(
                    f"DELETE FROM {table} WHERE media_id IN ({demo_ids})")
            conn.execute(f"DELETE FROM media WHERE id IN ({demo_ids})")
            conn.commit()
        except sqlite3.Error:
            conn.rollback()
            raise

    def _backup_and_reset(self) -> None:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        for suffix in ("", "-wal", "-shm"):
            src = Path(str(self.path) + suffix)
            if src.exists():
                try:
                    src.replace(self.path.with_name(f"{self.path.name}.corrupt-{stamp}{suffix}"))
                except OSError:
                    pass
        log.warning("Corrupt database backed up and recreated at %s", self.path)

    def close(self) -> None:
        try:
            self.conn.commit()
            self.conn.close()
        except Exception:
            pass

    # -- helpers ---------------------------------------------------------
    def execute(self, sql: str, params: tuple | list = ()) -> sqlite3.Cursor:
        cur = self.conn.execute(sql, tuple(params))
        self.conn.commit()
        return cur

    def executemany(self, sql: str, rows) -> None:
        self.conn.executemany(sql, rows)
        self.conn.commit()

    def query(self, sql: str, params: tuple | list = ()) -> list[sqlite3.Row]:
        return list(self.conn.execute(sql, tuple(params)).fetchall())

    def one(self, sql: str, params: tuple | list = ()):
        return self.conn.execute(sql, tuple(params)).fetchone()

    def vacuum(self) -> None:
        try:
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self.conn.execute("VACUUM")
        except sqlite3.Error as exc:
            log.debug("vacuum skipped: %s", exc)

    @property
    def schema_version(self) -> int:
        row = self.one("SELECT version FROM schema_version LIMIT 1")
        return int(row["version"]) if row else 0
