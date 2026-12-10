"""Ordered schema migrations. Each step is applied once, inside a transaction."""
from __future__ import annotations

import sqlite3

LATEST_VERSION = 4

MIGRATIONS: dict[int, list[str]] = {
    1: [
        """CREATE TABLE IF NOT EXISTS media (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            path TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL DEFAULT '',
            kind TEXT NOT NULL DEFAULT 'video',
            series TEXT, season INTEGER, episode INTEGER,
            duration_sec REAL NOT NULL DEFAULT 0,
            year INTEGER, artist TEXT, album TEXT, track INTEGER, disc INTEGER,
            size INTEGER NOT NULL DEFAULT 0, mtime REAL NOT NULL DEFAULT 0,
            added_at REAL NOT NULL DEFAULT 0,
            artwork TEXT, uri TEXT, is_demo INTEGER NOT NULL DEFAULT 0
        )""",
        """CREATE TABLE IF NOT EXISTS watch_history (
            media_id INTEGER PRIMARY KEY REFERENCES media(id) ON DELETE CASCADE,
            position_sec REAL NOT NULL DEFAULT 0,
            duration_sec REAL NOT NULL DEFAULT 0,
            percent REAL NOT NULL DEFAULT 0,
            last_played REAL NOT NULL DEFAULT 0,
            watched INTEGER NOT NULL DEFAULT 0
        )""",
        """CREATE TABLE IF NOT EXISTS playlists (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            created_at REAL NOT NULL DEFAULT 0,
            updated_at REAL NOT NULL DEFAULT 0,
            is_open INTEGER NOT NULL DEFAULT 0,
            tab_index INTEGER NOT NULL DEFAULT 0
        )""",
        """CREATE TABLE IF NOT EXISTS playlist_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            playlist_id INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
            media_id INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
            position INTEGER NOT NULL DEFAULT 0,
            added_at REAL NOT NULL DEFAULT 0,
            watch_position REAL NOT NULL DEFAULT 0,
            watch_percent REAL NOT NULL DEFAULT 0
        )""",
        """CREATE TABLE IF NOT EXISTS queue (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            media_id INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
            position INTEGER NOT NULL DEFAULT 0,
            added_at REAL NOT NULL DEFAULT 0
        )""",
        """CREATE TABLE IF NOT EXISTS bookmarks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            media_id INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
            time_sec REAL NOT NULL DEFAULT 0,
            label TEXT NOT NULL DEFAULT '',
            created_at REAL NOT NULL DEFAULT 0
        )""",
        """CREATE TABLE IF NOT EXISTS section_repeats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            media_id INTEGER REFERENCES media(id) ON DELETE CASCADE,
            kind TEXT NOT NULL DEFAULT 'ab',
            start_sec REAL NOT NULL DEFAULT 0,
            end_sec REAL NOT NULL DEFAULT 0,
            label TEXT NOT NULL DEFAULT ''
        )""",
        """CREATE TABLE IF NOT EXISTS subtitle_assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            media_id INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
            track_path TEXT NOT NULL DEFAULT '',
            secondary_path TEXT NOT NULL DEFAULT '',
            mode TEXT NOT NULL DEFAULT 'manual',
            encoding TEXT NOT NULL DEFAULT 'auto',
            delay_ms INTEGER NOT NULL DEFAULT 0,
            preset TEXT NOT NULL DEFAULT 'Default Preset',
            updated_at REAL NOT NULL DEFAULT 0
        )""",
        """CREATE TABLE IF NOT EXISTS series_presets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            series_key TEXT NOT NULL,
            name TEXT NOT NULL,
            payload TEXT NOT NULL DEFAULT '{}',
            updated_at REAL NOT NULL DEFAULT 0
        )""",
        """CREATE TABLE IF NOT EXISTS profiles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            builtin INTEGER NOT NULL DEFAULT 0,
            payload TEXT NOT NULL DEFAULT '{}',
            updated_at REAL NOT NULL DEFAULT 0
        )""",
        """CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL DEFAULT ''
        )""",
        """CREATE TABLE IF NOT EXISTS hotkeys (
            action TEXT PRIMARY KEY,
            sequence TEXT NOT NULL DEFAULT ''
        )""",
        """CREATE TABLE IF NOT EXISTS library_roots (
            path TEXT PRIMARY KEY,
            added_at REAL NOT NULL DEFAULT 0,
            kind TEXT NOT NULL DEFAULT 'video'
        )""",
        """CREATE TABLE IF NOT EXISTS iptv_sources (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL DEFAULT '',
            url TEXT NOT NULL DEFAULT '',
            kind TEXT NOT NULL DEFAULT 'm3u',
            added_at REAL NOT NULL DEFAULT 0
        )""",
        """CREATE TABLE IF NOT EXISTS iptv_channels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_id INTEGER REFERENCES iptv_sources(id) ON DELETE CASCADE,
            name TEXT NOT NULL DEFAULT '',
            url TEXT NOT NULL DEFAULT '',
            group_name TEXT NOT NULL DEFAULT '',
            logo TEXT NOT NULL DEFAULT '',
            favorite INTEGER NOT NULL DEFAULT 0,
            epg_id TEXT NOT NULL DEFAULT ''
        )""",
        """CREATE TABLE IF NOT EXISTS thumbnail_index (
            path TEXT PRIMARY KEY,
            mtime REAL NOT NULL DEFAULT 0,
            cache_path TEXT NOT NULL DEFAULT '',
            generated_at REAL NOT NULL DEFAULT 0
        )""",
    ],
    2: [
        """CREATE INDEX IF NOT EXISTS idx_media_series ON media(series, season, episode)""",
        """CREATE INDEX IF NOT EXISTS idx_history_last ON watch_history(last_played DESC)""",
        """CREATE INDEX IF NOT EXISTS idx_queue_position ON queue(position)""",
        """CREATE INDEX IF NOT EXISTS idx_playlist_items ON playlist_items(playlist_id, position)""",
        """CREATE INDEX IF NOT EXISTS idx_bookmarks_media ON bookmarks(media_id, time_sec)""",
        """CREATE INDEX IF NOT EXISTS idx_channels_source ON iptv_channels(source_id)""",
    ],
    3: [
        """CREATE TABLE IF NOT EXISTS lyrics_cache (
            path TEXT PRIMARY KEY, content TEXT NOT NULL DEFAULT '',
            updated_at REAL NOT NULL DEFAULT 0
        )""",
        """ALTER TABLE media ADD COLUMN bitrate INTEGER NOT NULL DEFAULT 0""",
        """ALTER TABLE media ADD COLUMN width INTEGER NOT NULL DEFAULT 0""",
        """ALTER TABLE media ADD COLUMN height INTEGER NOT NULL DEFAULT 0""",
    ],
    4: [
        """CREATE TABLE IF NOT EXISTS tab_state (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            active_playlist INTEGER NOT NULL DEFAULT 0,
            right_sidebar_tab INTEGER NOT NULL DEFAULT 0,
            drawer_open INTEGER NOT NULL DEFAULT 0
        )""",
        """INSERT OR IGNORE INTO tab_state (id) VALUES (1)""",
    ],
}


def migrate(conn: sqlite3.Connection) -> int:
    """Apply pending migrations; returns the resulting schema version."""
    conn.execute("""CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)""")
    row = conn.execute("SELECT version FROM schema_version LIMIT 1").fetchone()
    if row is None:
        conn.execute("INSERT INTO schema_version (version) VALUES (0)")
        current = 0
    else:
        current = int(row[0])
    for version in range(current + 1, LATEST_VERSION + 1):
        steps = MIGRATIONS.get(version, [])
        try:
            conn.execute("BEGIN")
            for sql in steps:
                conn.execute(sql)
            conn.execute("UPDATE schema_version SET version=?", (version,))
            conn.execute("COMMIT")
        except sqlite3.Error:
            conn.execute("ROLLBACK")
            raise
    if current == 0:
        # migrations include the insert, guard duplicates from a partial run
        count = conn.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0]
        if count > 1:
            conn.execute("DELETE FROM schema_version WHERE rowid NOT IN (SELECT rowid FROM schema_version LIMIT 1)")
    conn.commit()
    return LATEST_VERSION
