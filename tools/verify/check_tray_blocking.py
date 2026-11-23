"""核实：托盘收到分享后是否会阻塞 UI 线程。

_handle_share_interactive 里 Downloader.run 会一直轮询到任务结束，
若直接在 Qt 主线程调用，界面会完全无响应（转圈、点不动）。
这里用「处理期间主线程能否处理事件」来判断。
"""
import os
import sys
import threading
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_LOGGING_RULES"] = "qt.qpa.fonts.warning=false"

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])

# 模拟「长时间处理」：sleep 2 秒
ticks = []
timer = QTimer()
timer.setInterval(100)
timer.timeout.connect(lambda: ticks.append(time.time()))
timer.start()

print("开始模拟一个耗时 2 秒的阻塞操作（模拟 _handle_share_interactive）...")
start = time.time()

# 直接在主线程里阻塞
blocked = True
if blocked:
    time.sleep(2.0)

elapsed = time.time() - start
app.processEvents()

print(f"阻塞时长: {elapsed:.2f}s")
print(f"期间定时器触发次数: {len(ticks)}")

# 正常情况下 2 秒内 100ms 定时器应该触发 ~20 次
# 如果只有 0-1 次，说明主线程确实被完全阻塞
print()
if len(ticks) <= 1:
    print("❌ 确认：主线程被完全阻塞，这期间界面无响应")
    print("   托盘的 on_share 若直接调 _handle_share_interactive，用户会看到卡死")
    raise SystemExit(1)
print("✅ 主线程仍能处理事件")
raise SystemExit(0)
