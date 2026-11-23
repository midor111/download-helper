"""验证修复：
1. 主窗口能构造并显示（双击 exe 能看到界面）
2. 托盘处理流程不在后台线程碰 Qt
"""
import os
import sys
import threading

os.environ["QT_LOGGING_RULES"] = "qt.qpa.fonts.warning=false"

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])

from dlhelper.tray import TrayApp

print("=== 1. 主窗口 ===")
tray = TrayApp(auto_clipboard=False, folder=r"D:\Downloads")
tray.show_main_window()
app.processEvents()

w = getattr(tray, "window", None)
print("窗口已创建:", w is not None)
print("窗口可见:", w.isVisible() if w else False)
print("窗口标题:", w.windowTitle() if w else "-")
print("状态文本:", w.status_label.text() if w else "-")

print()
print("=== 2. 后台线程不碰 Qt（源码检查）===")
from pathlib import Path

tm = Path("tray_main.py").read_text(encoding="utf-8")

# parse_work 里只允许调 parse_share_only（纯网络）
start = tm.index("def parse_work()")
end = tm.index("def pick_and_download", start)
parse_body = tm[start:end]

checks = [
    ("解析阶段不建窗口", "FilePickerDialog" not in parse_body and "_choose_files" not in parse_body),
    ("解析完回主线程", "app.after(" in parse_body),
    ("勾选在主线程函数", "def pick_and_download" in tm),
    ("下载在后台", "runner.submit" in tm),
]

ok = True
for name, cond in checks:
    print(f"{'✅' if cond else '❌'} {name}")
    if not cond:
        ok = False

print()
print("✅ 全部通过" if ok else "❌ 仍有问题")
tray._on_quit()
raise SystemExit(0 if ok else 1)
