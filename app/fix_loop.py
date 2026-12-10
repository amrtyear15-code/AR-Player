from pathlib import Path

print("Fixing Infinite Loop (RecursionError)...")

# 1. Fix bottom_bar.py to NOT emit if value didn't change
bb_path = Path("ar_player/ui/windows/bottom_bar.py")
bb_code = bb_path.read_text()

old_setValue = '''    def setValue(self, val):
        self._value = max(0, min(100, val))
        self.update()
        self.valueChanged.emit(self._value)'''

new_setValue = '''    def setValue(self, val):
        val = max(0, min(100, val))
        if self._value != val:
            self._value = val
            self.update()
            self.valueChanged.emit(self._value)'''

bb_code = bb_code.replace(old_setValue, new_setValue)
bb_path.write_text(bb_code)
print("✅ bottom_bar.py fixed (Stopped loop)")

# 2. Fix main_window.py to block signals when updating UI
mw_path = Path("ar_player/ui/windows/main_window.py")
mw_code = mw_path.read_text()

# Block signals when the player tells the UI to update
mw_code = mw_code.replace(
    "self.bottom.volume.setValue(volume)",
    "self.bottom.volume.blockSignals(True)\n        self.bottom.volume.setValue(volume)\n        self.bottom.volume.blockSignals(False)"
)
mw_path.write_text(mw_code)
print("✅ main_window.py fixed (Blocked signals)")

print("Done! Run: python -m ar_player")

