"""应用图标：托盘与窗口共用。

抽出来的原因（2026-12-11 重构）：`main_window.py` 原来写的是

    from .tray import app_icon     # 窗口 → 托盘

而 `tray.py` 又 `from .main_window import MainWindow`，形成环。
环的后果是「先 import 哪个决定行为」，打包后尤其难查。

图标是**共用的资源**，不属于任何一方。放到独立模块后两边都依赖它，
谁也不用依赖谁。
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap


def _asset_dir() -> Path | None:
    """定位图标资源目录。

    打包后资源被解到 `sys._MEIPASS/assets`；源码运行时在仓库根 `assets/`。
    """
    candidates = []
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        candidates.append(Path(meipass) / "assets")
    here = Path(__file__).resolve()
    candidates.append(here.parents[2] / "assets")   # src/dlhelper -> 仓库根
    candidates.append(here.parent / "assets")
    for path in candidates:
        if path.is_dir():
            return path
    return None


def app_icon() -> QIcon:
    """应用图标：优先用 assets/icon.ico，缺失时退回代码绘制。

    ico 内含 16~256 各档，Windows 会在托盘、任务栏、Alt-Tab 里
    自动挑合适的那一档，不用自己缩放。
    """
    base = _asset_dir()
    if base is not None:
        for name in ("icon.ico", "icon_256.png", "icon.png"):
            candidate = base / name
            if candidate.is_file():
                icon = QIcon(str(candidate))
                if not icon.isNull():
                    return icon
    return make_icon()


def make_icon(color: str = "#2d7ff9", size: int = 64) -> QIcon:
    """兜底图标：资源缺失时用代码画一个，避免托盘出现空白。"""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor(color))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(2, 2, size - 4, size - 4, 14, 14)

    # 向下箭头
    painter.setBrush(QColor("white"))
    cx = size / 2
    painter.drawRect(int(cx - 4), 14, 8, int(size * 0.34))
    # 底部托盘
    painter.drawRoundedRect(int(cx - 14), int(size * 0.52), 28, 6, 2, 2)
    painter.drawRect(int(cx - 8), int(size * 0.52), 4, 10)
    painter.drawRect(int(cx + 4), int(size * 0.52), 4, 10)
    painter.end()

    return QIcon(pixmap)
