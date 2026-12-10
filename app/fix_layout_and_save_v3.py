import re
from pathlib import Path

print("⏳ جاري إصلاح تداخل الشريط السفلي وإضافة الحفظ التلقائي...")

# ==========================================
# 1. إصلاح ملف bottom_bar.py
# ==========================================
bp = Path("ar_player/ui/windows/bottom_bar.py")
if bp.exists():
    code = bp.read_text()

    # إضافة QSettings لو مش موجود
    if "from PyQt6.QtCore import QSettings" not in code and "QSettings" not in code:
        code = code.replace("from PyQt6.QtCore import", "from PyQt6.QtCore import QSettings,")

    # إزالة الطول الثابت اللي بيخنق الأزرار
    code = code.replace("self.setFixedHeight(126)", "self.setMinimumHeight(110)")

    # إضافة كود تحميل الإعدادات في الـ __init__
    if "QSettings('ARPlayer', 'Layout')" not in code and 'QSettings("ARPlayer", "Layout")' not in code:
        init_inject = """
        # --- تحميل الإعدادات المحفوظة ---
        self.settings = QSettings("ARPlayer", "Layout")
        saved = self.settings.value("toolbar_tokens")
        if saved:
            if isinstance(saved, str):
                self._tokens = saved.split(",")
            elif isinstance(saved, list):
                self._tokens = saved
        # --------------------------------
"""
        code = code.replace("self._tokens: list[str] = [", init_inject + "        self._tokens: list[str] = [", 1)

    # إضافة كود الحفظ في دالة set_toolbar_layout
    code = re.sub(
        r"(def set_toolbar_layout\(self, tokens: list\[str\] \| str\) -> None:\n)",
        r"\1        if hasattr(self, 'settings'):\n            if isinstance(tokens, str):\n                tokens = [t.strip() for t in tokens.split(',') if t.strip()]\n            self.settings.setValue('toolbar_tokens', tokens)\n",
        code
    )

    # تنظيف تكرار دالة flip_rows_order (مسح النسخ الزيادة)
    parts = code.split("def flip_rows_order(self) -> None:")
    if len(parts) > 2:
        code = parts[0] + "def flip_rows_order(self) -> None:" + parts[1] + parts[-1]

    bp.write_text(code)
    print("✅ تم إصلاح Layout والحفظ في bottom_bar.py")

# ==========================================
# 2. إصلاح ملف toolbar_customizer.py (لحفظ العرض والسُمك)
# ==========================================
tc = Path("ar_player/ui/windows/toolbar_customizer.py")
if tc.exists():
    code = tc.read_text()
    if "from PyQt6.QtCore import QSettings" not in code:
        code = code.replace("from PyQt6.QtCore import", "from PyQt6.QtCore import QSettings,")
        
    # تعديل دالة الحفظ عشان تسجل كل حاجة
    if "QSettings('ARPlayer', 'Layout').setValue('toolbar_tokens'" not in code:
        save_inject = """
        settings = QSettings("ARPlayer", "Layout")
        settings.setValue("toolbar_tokens", tokens)
        if hasattr(self, "h_slider"):
            settings.setValue("seekbar_thickness", self.h_slider.value())
        if hasattr(self, "w_slider"):
            settings.setValue("seekbar_width", self.w_slider.value())
"""
        code = code.replace("        self.saved.emit(\",\".join(tokens))", save_inject + "        self.saved.emit(\",\".join(tokens))")
        
    tc.write_text(code)
    print("✅ تم إصلاح الحفظ في toolbar_customizer.py")

print("🎉 تم الانتهاء بنجاح! اقفل البرنامج وشغله تاني وجرب الحفظ.")
