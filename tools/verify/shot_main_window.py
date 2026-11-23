"""渲染主窗口截图，确认「双击能看到界面」的实际观感。"""
import os
import sys
from pathlib import Path

os.environ["QT_LOGGING_RULES"] = "qt.qpa.fonts.warning=false"

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])

from dlhelper.tray import TrayApp

OUT = Path("_research/screenshots")
OUT.mkdir(parents=True, exist_ok=True)

tray = TrayApp(auto_clipboard=False, folder=r"C:\Users\midor\Downloads\Archives")
tray.show_main_window()
app.processEvents()
w = tray.window

# 就绪态
w.set_status("就绪")
app.processEvents()
p1 = OUT / "main_window_ready.png"
w.grab().save(str(p1))
print("saved:", p1, p1.stat().st_size, "bytes")

# 解析中
w.set_status("正在解析 https://pan.quark.cn/s/18d3d2c6c007")
w.input.setText("https://pan.quark.cn/s/18d3d2c6c007")
app.processEvents()
p2 = OUT / "main_window_parsing.png"
w.grab().save(str(p2))
print("saved:", p2, p2.stat().st_size, "bytes")

# 下载中
w.set_status("正在下载 8 个文件（后台进行，界面不会卡住）")
app.processEvents()
p3 = OUT / "main_window_downloading.png"
w.grab().save(str(p3))
print("saved:", p3, p3.stat().st_size, "bytes")

print("\n窗口尺寸:", w.width(), "x", w.height())
tray._on_quit()
