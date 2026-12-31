"""核实：TrayApp 的目录优先级是否符合预期。

预期优先级：用户上次选的 > 调用方传入的默认值。
这样托盘重启后能沿用上次目录，而不是回到下载器默认。
"""
import os, sys
from pathlib import Path
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_LOGGING_RULES"] = "qt.qpa.fonts.warning=false"
for s in (sys.stdout, sys.stderr):
    try: s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])

import dlhelper.picker as pk
from dlhelper.tray import TrayApp

cfg = Path.home() / ".dlhelper" / "ui.json"
print("配置文件:", cfg)
print("存在:", cfg.exists())
if cfg.exists():
    print("内容:", cfg.read_text(encoding="utf-8")[:200])

# 情况1：有记住的目录
print("\n--- 有记住的目录时 ---")
pk.save_last_folder(r"D:\remembered")
t = TrayApp(auto_clipboard=False, folder=r"E:\fallback")
print("tray.folder =", t.folder)

# 情况2：清掉记忆
print("\n--- 无记住的目录时 ---")
cfg.unlink(missing_ok=True)
t2 = TrayApp(auto_clipboard=False, folder=r"E:\fallback")
print("tray.folder =", t2.folder)

ok = True
if t.folder != r"D:\remembered":
    print("❌ 记住了的目录没被优先使用")
    ok = False
if t2.folder != r"E:\fallback":
    print("❌ 无记忆时应回落到传入的默认值")
    ok = False
print("\n✅ 优先级符合预期" if ok else "\n❌ 优先级有问题")
raise SystemExit(0 if ok else 1)
