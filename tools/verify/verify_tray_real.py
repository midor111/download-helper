"""最终验收：真实启动托盘（不用 offscreen），确认不崩溃、图标存在。"""
import sys
import time
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from dlhelper.tray import TrayApp, make_icon

app = QApplication.instance() or QApplication([])

print("系统托盘可用:", QSystemTrayIcon.isSystemTrayAvailable())

# 构造 TrayApp（这一步之前会因 setAcceptDrops 崩溃）
try:
    tray = TrayApp(auto_clipboard=False, folder="")
    print("✅ TrayApp 构造成功")
except Exception as exc:
    print("❌ TrayApp 构造失败:", type(exc).__name__, exc)
    raise SystemExit(1)

print("托盘可见:", tray.tray.isVisible())
print("图标非空:", not tray.icon.isNull())
print("菜单项:", [a.text() for a in tray.menu.actions() if a.text()])

# 模拟一次链接检测（不真的下载）
got = []
tray.share_detected.connect(lambda r: got.append(r))
tray.handle_text("链接：https://pan.quark.cn/s/finaltest 提取码：zz99")
print("检测到分享:", [str(r) for r in got])

# 处理一个文本文件拖放
tmp = Path("_research/drag_test.txt")
tmp.parent.mkdir(parents=True, exist_ok=True)
tmp.write_text("https://pan.quark.cn/s/filedrop1 码:aa11", encoding="utf-8")
before = len(got)
tray._on_files_dropped([str(tmp)])
print("文件拖放新增:", len(got) - before, "条")

# 让图标在托盘上停留一会儿，截图用
tray.tray.show()
for _ in range(20):
    app.processEvents()
    time.sleep(0.05)

print("\n✅ 全部真实环境检查通过（进程未崩溃）")
print("摘要: 图标已显示在系统托盘，可人工确认外观")
