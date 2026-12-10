from ar_player.ui.windows.main_window import MainWindow
from ar_player.context import AppContext
import sys
from PyQt6.QtWidgets import QApplication

def test_playback():
    app = QApplication(sys.argv)
    context = AppContext.create(None, with_mpris=False)
    # The MainWindow constructor requires a context.
    # The controller is part of the context in your architecture.
    player = MainWindow(context)
    # Mock media
    player.controller.load_media({
        "path": "demo://video/test",
        "title": "Playback Test",
        "kind": "video",
        "is_demo": True
    }, autoplay=True)
    
    assert player.controller.paused is False
    player.controller.seek(10.0)
    assert abs(player.controller.position - 10.0) < 0.5
    
    player.controller.stop()
    assert player.controller.paused is True
    assert player.controller.position == 0.0
    print("Playback smoke test passed")

if __name__ == "__main__":
    test_playback()
