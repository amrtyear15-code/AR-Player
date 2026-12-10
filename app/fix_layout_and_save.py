import re
from pathlib import Path

print("⏳ جاري إصلاح تداخل الشريط السفلي وإضافة الحفظ التلقائي...")

# 1. إصلاح ملف BottomBar (إضافة الحفظ والتحميل)
bp = Path("ar_player/ui/widgets/bottom_bar.py")
if bp.exists():
    code = bp.read_text()
    
    # إضافة QSettings لو مش موجود
    if "QSettings" not in code:
        code = code.replace("from PyQt6.QtWidgets import", "from PyQt6.QtWidgets import QSettings,")
    
    # حفظ الشكل عند التغيير
    if "def set_toolbar_layout(self, tokens" in code:
        # البحث عن الدالة وإضافة كود الحفظ جواها
        code = re.sub(
            r"def set_toolbar_layout\(self, tokens.*?\):\n",
            "def set_toolbar_layout(self, tokens: list) -> None:\n        QSettings('ARPlayer', 'Layout').setValue('toolbar_tokens', tokens)\n",
            code
        )
        
    # تحميل الشكل المحفوظ في الـ __init__
    if "def __init__" in code and "QSettings('ARPlayer', 'Layout').value('toolbar_tokens')" not in code:
        inject_load = """
        # --- تحميل الشكل المحفوظ ---
        try:
            saved = QSettings('ARPlayer', 'Layout').value('toolbar_tokens')
            if saved and isinstance(saved, list):
                self.set_toolbar_layout(saved)
        except Exception:
            pass
        # ---------------------------
"""
        lines = code.split('\n')
        for i, line in enumerate(lines):
            if "def __init__" in line:
                lines.insert(i + 1, inject_load)
                break
        code = '\n'.join(lines)
        
    bp.write_text(code)
    print("✅ تم إضافة الحفظ التلقائي في BottomBar")

# 2. إصلاح MainWindow (عشان الأزرار متطلعش برة الشاشة)
mw = Path("ar_player/ui/windows/main_window.py")
if mw.exists():
    code = mw.read_text()
    
    # البحث عن مكان إضافة الـ BottomBar وتظبيط الـ Margins
    if "self.bottom_bar" in code:
        # إجبار الـ Layout إنه يحترم المساحات (مش هيبوظ حاجة بس هيمنع الطفو)
        code = code.replace("self.main_layout.addWidget(self.bottom_bar)", 
                            "self.bottom_layout_wrapper = QWidget()\n        self.bottom_layout_wrapper.setLayout(self.bottom_bar.layout())\n        self.main_layout.addWidget(self.bottom_layout_wrapper, 0)")
        
        # لو في كود قديم بيحدد مسافة سالبة أو ارتفاع غلط
        code = re.sub(r"self\.bottom_bar\.setFixedHeight\(\d+\)", "", code)
        
        mw.write_text(code)
        print("✅ تم إصلاح تداخل الشريط السفلي في MainWindow")

print("🎉 تم الانتهاء! جرب تشغل البرنامج تاني.")
