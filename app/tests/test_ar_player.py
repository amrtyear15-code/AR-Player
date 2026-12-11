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


def test_properties_dialog_saves_editable_library_metadata(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication
    from ar_player.ui.dialogs.properties_dialog import PropertiesDialog
    from ar_player.ui.dialogs import properties_dialog

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(properties_dialog.ffmpeg, "probe_media", lambda _path: {})
    media_path = tmp_path / "Episode.mkv"
    media_path.write_bytes(b"x" * (2 * 1024 * 1024))
    db = Database(tmp_path / "properties.db")
    hub = RepositoryHub(db)
    media_id = hub.media.get_or_create(
        str(media_path), title="Episode", kind="video", size=media_path.stat().st_size)

    dialog = PropertiesDialog(hub, dict(hub.media.get(media_id)))
    assert dialog.file_size.text() == "2.0 MB"
    assert dialog.show_folder.isEnabled()
    dialog._set_probe_info({
        "duration": 125,
        "format_name": "matroska",
        "video_codec": "h264",
        "width": 1920,
        "height": 1080,
        "aspect_ratio": "16:9",
        "fps": 23.976,
        "bitrate": 5_000_000,
        "audio_codec": "aac",
        "sample_rate": 48_000,
        "channels": 2,
        "channel_layout": "stereo",
        "subtitle_tracks": [{"title": "English", "language": "en", "codec": "subrip"}],
    })
    assert dialog.container.text() == "matroska"
    assert dialog._technical["resolution"].text() == "1920 × 1080 (16:9)"
    assert dialog._technical["fps"].text() == "23.976 fps"
    assert dialog._technical["audio"].text() == "48 kHz · 2 ch · stereo"
    assert dialog._technical["subtitles"].text() == "English · en · subrip"
    dialog.title_edit.setText("The Vault")
    dialog.series_edit.setText("Example Series")
    dialog.season_edit.setValue(2)
    dialog.episode_edit.setValue(4)
    dialog._save()

    saved = dict(hub.media.get(media_id))
    assert saved["title"] == "The Vault"
    assert saved["series"] == "Example Series"
    assert saved["season"] == 2
    assert saved["episode"] == 4
    assert dialog.result() == dialog.DialogCode.Accepted
    dialog.deleteLater()
    app.processEvents()
    db.close()
