from pathlib import Path
from ar_player.db.schema import Database
from ar_player.db.repositories import RepositoryHub
from ar_player.services.filename_parser import parse_filename
from ar_player.services import iptv
from ar_player.core.hotkeys import default_map, canonical


def test_db_persistence(tmp_path: Path):
    db = Database(tmp_path / "test.db")
    hub = RepositoryHub(db)
    mid = hub.media.get_or_create("/tmp/movie.mp4", title="Movie", kind="video")
    hub.watch.save(mid, 125.0, 600.0)
    assert abs(hub.watch.resume_position(mid) - 125.0) < 0.1
    getattr(db, "close", lambda: db.conn.close())()


def test_resume_position_requires_more_than_five_seconds(tmp_path: Path):
    db = Database(tmp_path / "resume.db")
    hub = RepositoryHub(db)
    media_id = hub.media.get_or_create("/tmp/threshold.mp4", title="Threshold")

    hub.watch.save(media_id, 5.0, 100.0)
    assert hub.watch.resume_position(media_id) == 0.0

    hub.watch.save(media_id, 5.1, 100.0)
    assert hub.watch.resume_position(media_id) == 5.1
    db.close()


def test_database_removes_legacy_demo_media_and_relations(tmp_path: Path):
    database_path = tmp_path / "legacy.db"
    db = Database(database_path)
    hub = RepositoryHub(db)
    legacy_id = hub.media.get_or_create(
        "demo://video/legacy", title="Legacy", is_demo=1)
    real_id = hub.media.get_or_create("/media/movie.mp4", title="Movie")
    playlist_id = hub.playlists.create("Favorites")
    hub.playlists.add(playlist_id, legacy_id)
    hub.playlists.add(playlist_id, real_id)
    hub.queue.add(legacy_id)
    hub.watch.save(legacy_id, 30, 120)
    hub.watch.save(real_id, 30, 120)
    db.close()

    reopened = Database(database_path)
    assert reopened.one("SELECT id FROM media WHERE id=?", (legacy_id,)) is None
    assert reopened.one("SELECT id FROM media WHERE id=?", (real_id,)) is not None
    assert reopened.one("SELECT media_id FROM watch_history WHERE media_id=?",
                        (legacy_id,)) is None
    assert reopened.one("SELECT media_id FROM queue WHERE media_id=?", (legacy_id,)) is None
    assert reopened.one("SELECT media_id FROM playlist_items WHERE media_id=?",
                        (legacy_id,)) is None
    assert reopened.one("SELECT media_id FROM playlist_items WHERE media_id=?",
                        (real_id,)) is not None
    reopened.close()


def test_filename_parser():
    meta = parse_filename(Path("Breaking.Bad.S02E05.1080p.mkv"))
    assert meta.get("season") == 2
    assert meta.get("episode") == 5


def test_m3u_parser(tmp_path: Path):
    m3u = tmp_path / "channels.m3u"
    m3u.write_text("#EXTM3U\n#EXTINF:-1 group-title=\"News\",Al Jazeera\nhttp://example.com/live.m3u8\n", encoding="utf-8")
    channels = iptv.load_m3u(str(m3u))
    assert len(channels) == 1
    assert channels[0].name == "Al Jazeera"


def test_hotkeys_canonical():
    mapping = default_map()
    assert "play_pause" in mapping
    assert canonical("space") == "Space"
