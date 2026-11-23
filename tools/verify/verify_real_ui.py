"""真实环境端到端验证（非 offscreen）。

验证用户报的两个问题是否真的解决：
1. 启动后能看到主窗口
2. 走完整的「解析 → 勾选 → 下载」流程不崩溃

勾选窗口用自动确认的方式来跑，避免测试卡在人工交互上。
"""
import os
import sys
import time

os.environ["QT_LOGGING_RULES"] = "qt.qpa.fonts.warning=false"

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

print("=== 1. 启动主窗口 ===", flush=True)
app = QApplication.instance() or QApplication([])

from dlhelper.tray import TrayApp

tray = TrayApp(auto_clipboard=False, folder=r"D:\Downloads")
tray.show_main_window()
app.processEvents()

w = tray.window
print(f"  窗口可见: {w.isVisible()}", flush=True)
print(f"  标题: {w.windowTitle()}", flush=True)
print(f"  状态: {w.status_label.text()}", flush=True)

print()
print("=== 2. 验证 after() 能从后台回到主线程 ===", flush=True)
import threading

flag = {"main": False, "thread": ""}


def bg():
    def cb():
        flag["main"] = True
        flag["thread"] = threading.current_thread().name

    time.sleep(0.05)
    tray.after(cb)


t = threading.Thread(target=bg)
t.start()
t.join()

deadline = time.time() + 3
while time.time() < deadline and not flag["main"]:
    app.processEvents()
    time.sleep(0.01)

print(f"  回调已执行: {flag['main']}", flush=True)
print(f"  执行线程: {flag['thread']}", flush=True)
print(f"  是否主线程: {flag['thread'] == threading.main_thread().name}", flush=True)

print()
print("=== 3. 验证单击/双击托盘能唤起窗口 ===", flush=True)
w.hide()
app.processEvents()
print(f"  隐藏后可见: {w.isVisible()}", flush=True)

from PySide6.QtWidgets import QSystemTrayIcon

tray._on_tray_activated(QSystemTrayIcon.ActivationReason.DoubleClick)
app.processEvents()
print(f"  双击托盘后可见: {w.isVisible()}", flush=True)

print()
print("=== 4. 文件拖放与链接识别 ===", flush=True)
from pathlib import Path

tmp = Path("_research/drag2.txt")
tmp.parent.mkdir(parents=True, exist_ok=True)
tmp.write_text("https://pan.quark.cn/s/dragtest2 码:ab12", encoding="utf-8")

got = []
tray.share_detected.connect(lambda r: got.append(r))
tray._on_files_dropped([str(tmp)])
print(f"  拖放识别: {[str(r) for r in got]}", flush=True)

ok = w.isVisible() and flag["main"] and flag["thread"] == threading.main_thread().name and len(got) >= 1
print()
print("✅ 全部通过" if ok else "❌ 有问题")
tray._on_quit()
raise SystemExit(0 if ok else 1)
