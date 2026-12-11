from ar_player.ui.windows.main_window import MainWindow
from ar_player.context import AppContext
import os
import sys
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtWidgets import QApplication, QWidget
from ar_player.ui.widgets.common import IconButton


def test_playback(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication(sys.argv)
    context = AppContext.create(tmp_path / "smoke.db", with_mpris=False)
    player = MainWindow(context)
    assert player.stage.parentWidget() is player._root
    assert player.library.mini.fullscreen.parentWidget() is player.library.mini
    assert not hasattr(player.library.mini, "previous")
    assert not hasattr(player.library.mini, "queue")
    assert len(player.library.mini.findChildren(IconButton)) == 5
    assert player.library.mini.expand.icon_name == "theater"
    assert player.library.mini.fullscreen.icon_name == "fullscreen"
    player.controller.load_media({"title": "Playback Test", "kind": "video"},
                                 autoplay=True)

    assert player.controller.paused is False
    player.controller.seek(10.0)
    assert abs(player.controller.position - 10.0) < 0.5

    position = player.controller.position
    player.show_library("videos")
    assert player.stage.parentWidget() is player._root
    player.show_theater()
    assert player.controller.position == position

    controller = player.controller
    player.open_settings()
    settings_window = player._settings_window
    player._change_language("ar")
    assert player._settings_window is settings_window
    assert settings_window.isVisible()
    assert player.controller is controller
    assert player.controller.paused is False
    assert player.nav._buttons["home"].toolTip() == "الرئيسية"
    assert player.nav.layoutDirection() == Qt.LayoutDirection.RightToLeft
    player._change_language("en")
    assert player.nav._buttons["home"].toolTip() == "Home"
    assert player.nav.layoutDirection() == Qt.LayoutDirection.LeftToRight

    player.controller.stop()
    assert player.controller.paused is True
    assert player.controller.position == 0.0
    player.close()
    context.shutdown()


def test_pip_return_and_fullscreen_keep_renderer_attached(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication(sys.argv)
    context = AppContext.create(tmp_path / "pip.db", with_mpris=False)
    player = MainWindow(context, screenshot_mode=True)
    try:
        media_id = context.hub.media.get_or_create(
            str(tmp_path / "movie.mkv"), title="Movie", kind="video")
        player._media = dict(context.hub.media.get(media_id))
        player._media_id = media_id
        renderer = QWidget(player.stage)
        player.stage._renderer = renderer
        player.stage.set_media(player._media, has_video=True)
        player.showMaximized()
        app.processEvents()
        was_maximized = player.isMaximized()
        player.show_theater()
        player.controller.load_media(player._media, autoplay=True)
        player.controller.seek(37)
        app.processEvents()
        position = player.controller.position

        player.toggle_pip()
        app.processEvents()
        assert player._pip.isVisible()
        assert player._pip.parentWidget() is None
        assert renderer.parentWidget() is player._pip.video_holder
        assert renderer.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        assert player._pip_active
        assert not player.bottom.updatesEnabled()
        assert not player.stage.isVisible()
        assert player.pip_placeholder.isVisible()
        assert not hasattr(player._pip, "_capture_timer")
        assert player._pip.size().width() == 448
        assert player._pip.size().height() == 252
        assert player._pip.video_holder.geometry() == player._pip.rect()
        assert player.controller.position == position
        player._pip._resize_from_grip(QPoint(32, 18))
        assert (player._pip.width(), player._pip.height()) == (480, 270)
        player._pip._resize_from_grip(QPoint(10000, 10000))
        assert (player._pip.width(), player._pip.height()) == (768, 432)
        player._pip._resize_from_grip(QPoint(-10000, -10000))
        assert (player._pip.width(), player._pip.height()) == (288, 162)

        player._restore_from_pip()
        app.processEvents()
        assert renderer.parentWidget() is player.stage
        assert not player.pip_placeholder.isVisible()
        assert player.stage.isVisible()
        assert not player._pip_active
        assert player.bottom.updatesEnabled()
        assert player.controller.position == position

        player.toggle_pip()
        player._pip.fullscreen_button.click()
        app.processEvents()
        assert player._fullscreen
        assert player.top.maximize.icon_name == "restore"
        assert not player._pip.isVisible()
        assert player.stack.currentWidget() is player.theater
        assert renderer.parentWidget() is player.stage
        player.top.maximize.click()
        assert not player._fullscreen
        assert player.isMaximized() == was_maximized
        assert player.top.maximize.icon_name == ("restore" if was_maximized else "maximize")
        assert player.controller.position == position
    finally:
        player.close()
        context.shutdown()
