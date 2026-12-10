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
