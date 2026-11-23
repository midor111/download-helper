"""截图：任务运行中 / 结束后，主窗口提示行的真实状态。"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("DLHELPER_HOME", os.path.expandvars(r"%TEMP%\dlhelper_shot"))

from PySide6.QtWidgets import QApplication

from dlhelper.main_window import MainWindow
from dlhelper.task_runner import TaskRunner
from dlhelper.tray import TrayApp

app = QApplication.instance() or QApplication(sys.argv)
tray = TrayApp(auto_clipboard=False)
runner = TaskRunner(max_workers=1)
tray.runner = runner
win = MainWindow(tray)
tray.window = win
win.resize(720, 380)
win.show()

out = Path("docs/images")
out.mkdir(parents=True, exist_ok=True)


def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


# 运行中
tray.set_status("正在下载 1 个文件")
runner.submit("下载 1 个文件", lambda: time.sleep(2.0))
pump(0.8)
hint_running = win.hint.text()
win.grab().save(str(out / "hint_running.png"))
print("running hint:", repr(hint_running))

# 等任务结束，不做任何 set_status
end = time.time() + 4.0
while time.time() < end and runner.busy:
    app.processEvents()
    time.sleep(0.02)
pump(0.8)
hint_after = win.hint.text()
win.grab().save(str(out / "hint_after_finish.png"))
print("after hint:", repr(hint_after))

print("判定:", "PASS" if ("后台有任务在执行" in hint_running and "后台有任务在执行" not in hint_after) else "FAIL")
runner.shutdown()