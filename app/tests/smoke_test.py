from ar_player.ui.windows.main_window import MainWindow
from ar_player.context import AppContext
import os
import sys
from PyQt6.QtWidgets import QApplication


def test_playback(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication(sys.argv)
    context = AppContext.create(tmp_path / "smoke.db", with_mpris=False)
    player = MainWindow(context)
    player.controller.load_media({"title": "Playback Test", "kind": "video"},
                                 autoplay=True)

    assert player.controller.paused is False
    player.controller.seek(10.0)
    assert abs(player.controller.position - 10.0) < 0.5

    player.controller.stop()
    assert player.controller.paused is True
    assert player.controller.position == 0.0
    player.close()
    context.shutdown()
