"""Fluent 风格的文件行组件：一行一张卡片，替代传统表格行。

为什么不用 QTableWidget：
传统表格的行是「格子」，很难做出独立卡片的圆角、间距和悬浮效果。
Ghost Downloader 的观感来自「每个任务一个白色圆角卡片」，
因此这里用 QWidget 自绘 + QListWidget 承载。
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .models import RemoteFile
from .theme import Palette, get_palette


class CheckBox(QPushButton):
    """自绘复选框：避免 QSS 里 indicator 在部分平台渲染出缺口的问题。"""

    toggled = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(20, 20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("background: transparent; border: none;")
        self._hover = False

    def paintEvent(self, event) -> None:  # noqa: N802
        from PySide6.QtCore import QRectF

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        p: Palette = self._palette
        rect = QRectF(2, 2, 16, 16)

        if self.isChecked():
            painter.setBrush(QColor(p.accent))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(rect, 4, 4)
            # 对勾
            pen = QPen(QColor(p.check_mark))
            pen.setWidthF(2.0)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.drawLine(6, 10, 9, 13)
            painter.drawLine(9, 13, 14, 6)
        else:
            pen = QPen(QColor(p.accent if self._hover else p.text_secondary))
            pen.setWidthF(1.3)
            painter.setPen(pen)
            painter.setBrush(QColor(p.surface))
            painter.drawRoundedRect(rect, 4, 4)
        painter.end()

    @property
    def _palette(self) -> Palette:
        parent = self.parent()
        if parent is not None and hasattr(parent, "palette_"):
            return parent.palette_  # type: ignore[return-value]
        return get_palette(False)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()


class FileRow(QWidget):
    """单个文件的一行卡片。"""

    check_changed = Signal()

    def __init__(self, index: int, item: RemoteFile, palette: Palette, parent=None) -> None:
        super().__init__(parent)
        self.index = index
        self.item = item
        self.palette_ = palette
        self._hover = False
        self.setMinimumHeight(52)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 14, 0)
        layout.setSpacing(12)

        self.checkbox = CheckBox(self)
        self.checkbox.toggled.connect(lambda _checked: self.check_changed.emit())
        layout.addWidget(self.checkbox)

        # 文件名 + 副标题（大小 / 目录）
        text_box = QVBoxLayout()
        text_box.setSpacing(0)
        text_box.setContentsMargins(0, 0, 0, 0)

        self.name_label = QLabel(item.name)
        self.name_label.setWordWrap(False)
        name_font = QFont()
        name_font.setPointSize(10)
        self.name_label.setFont(name_font)
        self.name_label.setStyleSheet(f"color: {palette.text};")
        self.name_label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        text_box.addWidget(self.name_label)

        meta_parts = [item.size_text]
        if item.parent_path:
            meta_parts.append(item.parent_path)
        self.meta_label = QLabel("　·　".join(meta_parts))
        meta_font = QFont()
        meta_font.setPointSize(8)
        self.meta_label.setFont(meta_font)
        self.meta_label.setStyleSheet(f"color: {palette.text_secondary};")
        text_box.addWidget(self.meta_label)

        layout.addLayout(text_box, 1)

    @property
    def checked(self) -> bool:
        return self.checkbox.isChecked()

    def set_checked(self, value: bool) -> None:
        """外部设置勾选状态。

        刻意不阻断信号：批量操作（全选/反选）之后界面统计必须立刻更新，
        否则「已选 N 项」和开始按钮状态会与实际情况不符。
        """
        if self.checkbox.isChecked() == value:
            return
        self.checkbox.setChecked(value)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        from PySide6.QtCore import QRectF

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(2, 1, -2, -1)

        # 阴影层：往下偏移 1px 画一层极淡的灰，模拟卡片浮起
        shadow = QRectF(rect).adjusted(0, 1.5, 0, 1.5)
        painter.setBrush(QColor(self.palette_.border_soft))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(shadow, 7, 7)

        if self.checked:
            painter.setBrush(QColor(self.palette_.accent_soft))
            pen = QPen(QColor(self.palette_.accent))
            pen.setWidthF(1.0)
        elif self._hover:
            painter.setBrush(QColor("#FFFFFF"))
            pen = QPen(QColor(self.palette_.border_strong))
            pen.setWidthF(1.0)
        else:
            painter.setBrush(QColor(self.palette_.surface))
            pen = QPen(QColor(self.palette_.border))
            pen.setWidthF(1.0)
        painter.setPen(pen)
        painter.drawRoundedRect(rect, 7, 7)
        painter.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()