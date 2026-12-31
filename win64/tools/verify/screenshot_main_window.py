"""把主窗口真实渲染成 PNG，核对新增网盘文案后的布局。

为什么必须看图（AGENTS.md 的硬要求）：
主窗口的副标题与输入框占位符都变长了（多了 UC / 蓝奏云 / 优享 / 小飞机盘）。
文本变长最容易出的问题是**高度写死导致中文被裁掉上半截**，
而 `test_login_panel.py` 的布局断言全绿时，截图里仍然可能已经裁了。

用法：uv run python win64/tools/verify/screenshot_main_window.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# 不要 offscreen：那个平台没有字体，中文会变成方块，截图看不出问题
os.environ.pop("QT_QPA_PLATFORM", None)

OUT = Path("docs/images")
OUT.mkdir(parents=True, exist_ok=True)

from PySide6.QtWidgets import QApplication

from dlhelper.main_window import MainWindow


class _FakeTray:
    """只需要主窗口读取的那几个属性，不启动托盘。"""

    folder = ""
    runner = None
    window = None

    def _open_folder(self) -> None:
        pass

    def quit(self) -> None:
        pass

    def notify(self, *_args, **_kwargs) -> None:
        pass


app = QApplication.instance() or QApplication([])


def shot(window, name: str) -> None:
    app.processEvents()
    path = OUT / name
    ok = window.grab().save(str(path))
    size = path.stat().st_size if path.exists() else 0
    print(f"saved: {path} {'OK' if ok else 'FAILED'} {size} bytes")
    print(f"  window size: {window.width()}x{window.height()}")
    labels = window.findChildren(type(window.status_label))
    for label in labels[:3]:
        print(f"  label: {label.text()[:70]}")


window = MainWindow(_FakeTray())
window.show()
app.processEvents()

# 高度不能写死：内容变多时要能撑开，否则底部按钮会被裁掉
print(f"sizeHint height: {window.sizeHint().height()}")
shot(window, "main_window_netdisks.png")

window.close()
print("done")