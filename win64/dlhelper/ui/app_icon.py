from __future__ import annotations
import sys
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
def _asset_dir() -> Path | None:
    candidates = []
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        candidates.append(Path(meipass) / "assets")
    here = Path(__file__).resolve()
    candidates.append(here.parents[2] / "assets")
    candidates.append(here.parent / "assets")
    for path in candidates:
        if path.is_dir():
            return path
    return None
def app_icon() -> QIcon:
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
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor(color))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(2, 2, size - 4, size - 4, 14, 14)
    painter.setBrush(QColor("white"))
    cx = size / 2
    painter.drawRect(int(cx - 4), 14, 8, int(size * 0.34))
    painter.drawRoundedRect(int(cx - 14), int(size * 0.52), 28, 6, 2, 2)
    painter.drawRect(int(cx - 8), int(size * 0.52), 4, 10)
    painter.drawRect(int(cx + 4), int(size * 0.52), 4, 10)
    painter.end()
    return QIcon(pixmap)
