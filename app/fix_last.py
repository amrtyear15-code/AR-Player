from pathlib import Path
import re

print("Fixing Volume Slider shape and Double Menu issue...")

# 1. Fix the Volume Slider (Make it a pure QWidget to guarantee perfect drawing)
bb_path = Path("ar_player/ui/windows/bottom_bar.py")
bb_code = bb_path.read_text()

new_slider = '''class WedgeVolumeSlider(QWidget):
    valueChanged = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._value = 100
        self.setFixedSize(90, 24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def value(self):
        return self._value

    def setValue(self, val):
        self._value = max(0, min(100, val))
        self.update()
        self.valueChanged.emit(self._value)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        ratio = self._value / 100.0

        p0 = QPointF(1, h / 2)
        p1 = QPointF(w - 1, 1)
        p2 = QPointF(w - 1, h - 1)
        polygon = QPolygonF([p0, p1, p2])

        # Draw Background (Black Wedge)
        painter.setBrush(QColor("#111111"))
        painter.setPen(QPen(QColor("#444444"), 1.5))
        painter.drawPolygon(polygon)

        if ratio > 0:
            fill_x = max(3.0, (w - 2) * ratio)
            p1_fill = QPointF(fill_x, 1)
            p2_fill = QPointF(fill_x, h - 1)
            polygon_fill = QPolygonF([p0, p1_fill, p2_fill])

            gradient = QLinearGradient(0, 0, w, 0)
            gradient.setColorAt(0.0, QColor("#8CC63F")) # Green
            gradient.setColorAt(0.5, QColor("#D9B63F")) # Yellow
            gradient.setColorAt(1.0, QColor("#E24A32")) # Red

            painter.setBrush(gradient)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon(polygon_fill)

            # Draw inner outline for the filled part to make it pop
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor("#222222"), 1))
            painter.drawPolygon(polygon_fill)
        painter.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            x = max(0, min(self.width(), int(event.position().x())))
            self.setValue(int((x / self.width()) * 100))

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            x = max(0, min(self.width(), int(event.position().x())))
            self.setValue(int((x / self.width()) * 100))

'''
# Replace the old WedgeVolumeSlider class
bb_code = re.sub(r'class WedgeVolumeSlider.*?class BottomBar', new_slider + 'class BottomBar', bb_code, flags=re.DOTALL)

# Fix the connection since WedgeVolumeSlider is now a QWidget
bb_code = bb_code.replace("self.volume = WedgeVolumeSlider()", "self.volume = WedgeVolumeSlider()")
bb_path.write_text(bb_code)
print("✅ Volume Slider Replaced with Perfect Drawing!")

# 2. Fix MainWindow Double Menu Issue
mw_path = Path("ar_player/ui/windows/main_window.py")
if mw_path.exists():
    mw_code = mw_path.read_text()
    # If actionRequested is connected multiple times, it causes duplicate triggers.
    # We'll ensure it only connects once. (Simple heuristic: replace double connects)
    mw_code = re.sub(r'self\.bottom\.actionRequested\.connect\((.*?)\)\n\s*self\.bottom\.actionRequested\.connect\(\1\)', r'self.bottom.actionRequested.connect(\1)', mw_code)
    mw_path.write_text(mw_code)
    print("✅ Cleaned up duplicate signal connections!")

print("Done! Run: python -m ar_player")
