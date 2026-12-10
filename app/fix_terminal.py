import re
from pathlib import Path

print("⏳ جاري إصلاح الكود...")

# 1. إصلاح مشكلة MpvRenderContext في render.py
rp = Path("ar_player/core/render.py")
if rp.exists():
    code = rp.read_text()
    if "import ctypes" not in code:
        code = "import ctypes\n" + code
    
    if "CFUNCTYPE" not in code:
        # إصلاح getProcAddress ليعمل مع OpenGL
        code = re.sub(
            r"self\.get_proc_address\s*=\s*self\.context\.getProcAddress",
            "def _get_proc(_, name):\n            return ctypes.cast(self.context.getProcAddress(name), ctypes.c_void_p).value\n        self.get_proc_address = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p)(_get_proc)",
            code
        )
        code = re.sub(
            r"get_proc_address\s*=\s*context\.getProcAddress",
            "def _get_proc(_, name):\n            return ctypes.cast(context.getProcAddress(name), ctypes.c_void_p).value\n        get_proc_address = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p)(_get_proc)",
            code
        )
        rp.write_text(code)
        print("✅ تم إصلاح OpenGL Context في render.py")

# 2. إضافة Volume Slider في BottomBar
bp = Path("ar_player/ui/widgets/bottom_bar.py")
if not bp.exists():
    for p in Path("ar_player").rglob("*.py"):
        if "bottom_bar" in p.name or "control_bar" in p.name:
            bp = p
            break

if bp.exists():
    code = bp.read_text()
    if "volume_slider" not in code:
        if "QSlider" not in code:
            code = code.replace("from PyQt6.QtWidgets import", "from PyQt6.QtWidgets import QSlider,")
        
        inject = """
        # --- تمت الإضافة تلقائياً بواسطة AR Player Fixer ---
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(100)
        self.volume_slider.setFixedWidth(80)
        self.volume_slider.setStyleSheet("QSlider::handle:horizontal { background: #f39c12; width: 12px; margin: -4px 0; border-radius: 6px; }")
        if hasattr(self, 'player') and self.player:
            self.volume_slider.valueChanged.connect(self.player.set_volume)
        
        # البحث عن الـ Layout المناسب لإضافة الـ Slider
        for lname in ['right_layout', 'controls_layout', 'bottom_layout', 'layout']:
            if hasattr(self, lname):
                getattr(self, lname).addWidget(self.volume_slider)
                break
        # ----------------------------------------------------
"""
        # حقن الكود في نهاية دالة __init__
        lines = code.split('\n')
        for i, line in enumerate(lines):
            if "def __init__" in line:
                for j in range(i+1, len(lines)):
                    if lines[j].strip() == "" and not lines[j+1].startswith("    "):
                        lines.insert(j, inject)
                        break
                break
        bp.write_text('\n'.join(lines))
        print(f"✅ تمت إضافة الـ Volume Slider في {bp.name}")
else:
    print("⚠️ لم يتم العثور على ملف BottomBar تلقائياً.")
