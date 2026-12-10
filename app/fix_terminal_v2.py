import re
from pathlib import Path

print("⏳ جاري إصلاح الكود (النسخة الآمنة)...")

# 1. التأكد من إصلاح OpenGL في render.py لو مكنش اتصلح
rp = Path("ar_player/core/render.py")
if rp.exists():
    code = rp.read_text()
    if "import ctypes" not in code:
        code = "import ctypes\n" + code
    if "CFUNCTYPE" not in code:
        code = re.sub(
            r"self\.get_proc_address\s*=\s*self\.context\.getProcAddress",
            "def _get_proc(_, name):\n            return ctypes.cast(self.context.getProcAddress(name), ctypes.c_void_p).value\n        self.get_proc_address = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p)(_get_proc)",
            code
        )
        rp.write_text(code)
        print("✅ تم التأكد من إصلاح OpenGL Context في render.py")

# 2. إضافة Volume Slider في BottomBar (بطريقة آمنة)
bp = Path("ar_player/ui/widgets/bottom_bar.py")
if not bp.exists():
    for p in Path("ar_player").rglob("*.py"):
        if "bottom_bar" in p.name or "control_bar" in p.name:
            bp = p
            break

if bp.exists():
    code = bp.read_text()
    if "volume_slider" not in code:
        # إضافة المكتبات الناقصة
        if "QSlider" not in code:
            if "from PyQt6.QtWidgets import (" in code:
                code = code.replace("from PyQt6.QtWidgets import (", "from PyQt6.QtWidgets import (QSlider,")
            else:
                code = code.replace("from PyQt6.QtWidgets import", "from PyQt6.QtWidgets import QSlider,")
                
        if "from PyQt6.QtCore import" not in code:
            code = "from PyQt6.QtCore import Qt\n" + code
        elif "Qt" not in code:
            code = code.replace("from PyQt6.QtCore import", "from PyQt6.QtCore import Qt,")

        inject = """
        # --- تمت الإضافة بواسطة السكريبت ---
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(100)
        self.volume_slider.setFixedWidth(80)
        self.volume_slider.setStyleSheet("QSlider::handle:horizontal { background: #f39c12; width: 12px; margin: -4px 0; border-radius: 6px; }")
        if hasattr(self, 'player') and self.player:
            self.volume_slider.valueChanged.connect(self.player.set_volume)
        for lname in ['right_layout', 'controls_layout', 'bottom_layout', 'layout']:
            if hasattr(self, lname):
                getattr(self, lname).addWidget(self.volume_slider)
                break
        # ----------------------------------
"""
        # حقن الكود بأمان
        lines = code.split('\n')
        injected = False
        for i, line in enumerate(lines):
            if "def __init__" in line:
                # ندور على نهاية الدالة
                for j in range(i+1, len(lines)):
                    # الشرط الآمن: نتأكد إن j+1 مش خارج حدود الملف
                    if j+1 < len(lines) and lines[j].strip() == "" and not lines[j+1].startswith("    "):
                        lines.insert(j, inject)
                        injected = True
                        break
                break
        
        # لو ملقاش مكان فاضي، نحطها في آخر الملف
        if not injected:
            lines.append(inject)
            
        bp.write_text('\n'.join(lines))
        print(f"✅ تمت إضافة الـ Volume Slider في {bp.name} بنجاح!")
else:
    print("⚠️ لم يتم العثور على ملف BottomBar تلقائياً.")
