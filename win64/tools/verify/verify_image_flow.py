"""端到端验证：窗口「从图片识别…」真的能出结果（无头可跑）。

复现用户事故（2026-12-10）：点按钮 → 选一张二维码截图 → 什么都没有。
这里走真实按钮回调，只在「用户选择文件」这一步用代码代替。
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QT_LOGGING_RULES"] = "qt.qpa.fonts.warning=false"

for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = Path(__file__).resolve().parents[3]
IMAGE = ROOT / "win64/tests" / "assets" / "qr_quark.png"


def main() -> int:
    from PySide6.QtWidgets import QApplication

    app = QApplication([])

    from dlhelper.main_window import MainWindow
    from dlhelper.task_runner import TaskRunner
    from dlhelper.tray import TrayApp

    tray = TrayApp(auto_clipboard=False)
    runner = TaskRunner(max_workers=1)
    tray.runner = runner
    win = MainWindow(tray)
    tray.window = win
    win.show()
    app.processEvents()

    started = time.time()
    win._on_image()          # 点按钮：必须立刻返回，不能阻塞
    elapsed = time.time() - started
    print(f"点击后返回耗时 {elapsed:.3f}s")
    if elapsed > 0.5:
        print("❌ 点击被阻塞了，界面会像死掉")
        return 1

    dialog = win._image_picker._dialog
    print(f"选择器可见={dialog.isVisible()} 模态={dialog.isModal()}")
    if dialog.isModal():
        print("❌ 用了模态对话框")
        return 1

    dialog.selectFile(str(IMAGE))
    dialog.accept()
    app.processEvents()
    print(f"选完状态：{win.status_label.text()!r}")
    if "识别图片" not in win.status_label.text():
        print("❌ 选完图状态没有变化，用户只会觉得按钮坏了")
        return 1

    got = []
    tray.share_detected.connect(lambda r: got.append(r))
    end = time.time() + 8
    while time.time() < end and not got:
        app.processEvents()
        time.sleep(0.02)

    print(f"分派结果：{[str(r) for r in got]}")
    print(f"最终状态：{win.status_label.text()!r}")
    runner.shutdown()
    if not got:
        print("❌ 识别完没有分派分享")
        return 1
    print("✅ 图片 → 二维码 → 分享引用，链路通了")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
