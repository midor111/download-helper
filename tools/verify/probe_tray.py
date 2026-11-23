"""确认托盘/剪贴板/拖放相关 API 在 essentials 中可用。"""
import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_LOGGING_RULES"] = "qt.qpa.fonts.warning=false"

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

checks = []
def has(name, fn):
    try:
        fn()
        checks.append((name, True, ""))
    except Exception as e:
        checks.append((name, False, str(e)[:80]))

from PySide6.QtCore import QMimeData, Qt, QTimer
from PySide6.QtGui import QAction, QGuiApplication, QIcon, QImage, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

app = QApplication.instance() or QApplication([])

has("QSystemTrayIcon", lambda: QSystemTrayIcon)
has("isSystemTrayAvailable", lambda: QSystemTrayIcon.isSystemTrayAvailable())
has("QClipboard", lambda: QGuiApplication.clipboard())
has("clipboard text()", lambda: QGuiApplication.clipboard().text())
has("QMimeData", lambda: QMimeData())
has("QImage", lambda: QImage(8, 8, QImage.Format.Format_ARGB32))
has("QPixmap.fromImage", lambda: QPixmap.fromImage(QImage(8, 8, QImage.Format.Format_ARGB32)))
has("QIcon from pixmap", lambda: QIcon(QPixmap.fromImage(QImage(8, 8, QImage.Format.Format_ARGB32))))
has("QMenu", lambda: QMenu())
has("QAction", lambda: QAction("x"))
has("QTimer", lambda: QTimer())

print("tray available:", QSystemTrayIcon.isSystemTrayAvailable())
print("clipboard text repr:", repr(QGuiApplication.clipboard().text()[:40]))
print()
ok = 0
for name, good, err in checks:
    ok += 1 if good else 0
    print(f"{'✅' if good else '❌'} {name}{('  ' + err) if err else ''}")
print(f"\n{ok}/{len(checks)} 可用")
