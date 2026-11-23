"""主窗口：双击启动/双击托盘时看到的界面。

设计目标（对照用户反馈「双击打不开界面」）：
- 双击 exe 立刻能看到一个窗口，明确显示「已就绪」「正在解析」「正在下载」
- 窗口关闭时只收进托盘，不退出程序
- 窗口本身就是操作入口：粘贴链接、从剪贴板解析、从图片识别、打开下载目录
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .theme import build_stylesheet, get_palette


class MainWindow(QWidget):
    """托盘程序的主窗口。"""

    closed_to_tray = Signal()

    def __init__(self, tray_app, dark: bool | None = None) -> None:
        super().__init__()
        self.tray_app = tray_app
        self.palette_ = get_palette(dark)

        self.setWindowTitle("Download Helper")
        self.resize(720, 380)
        self.setStyleSheet(build_stylesheet(self.palette_))
        self._build_ui()

    # ---------- 界面 ----------

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        title = QLabel("Download Helper")
        title.setObjectName("TitleLabel")
        root.addWidget(title)

        subtitle = QLabel("复制夸克分享链接即自动处理，也可以直接粘贴到下面")
        subtitle.setObjectName("HintLabel")
        root.addWidget(subtitle)

        # 输入行
        input_row = QHBoxLayout()
        input_row.setSpacing(10)
        self.input = QLineEdit()
        self.input.setPlaceholderText("粘贴分享链接，例如 https://pan.quark.cn/s/xxxx")
        self.input.returnPressed.connect(self._on_parse_clicked)
        input_row.addWidget(self.input, 1)

        self.parse_btn = QPushButton("解析")
        self.parse_btn.setObjectName("AccentButton")
        self.parse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.parse_btn.clicked.connect(self._on_parse_clicked)
        input_row.addWidget(self.parse_btn)
        root.addLayout(input_row)

        # 快捷操作
        actions = QHBoxLayout()
        actions.setSpacing(10)
        for text, tip, slot in (
            ("从剪贴板解析", "读取剪贴板里的链接或截图", self._on_clipboard),
            ("从图片识别…", "选择一张含分享链接的图片", self._on_image),
            ("打开下载目录", "在资源管理器中打开输出目录", self._on_open_folder),
        ):
            btn = QPushButton(text)
            btn.setToolTip(tip)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(slot)
            actions.addWidget(btn)
        actions.addStretch(1)
        root.addLayout(actions)

        line = QFrame()
        line.setObjectName("Separator")
        line.setFixedHeight(1)
        root.addWidget(line)

        # 状态区
        status_row = QVBoxLayout()
        status_row.setSpacing(2)
        caption = QLabel("当前状态")
        caption.setObjectName("CaptionLabel")
        status_row.addWidget(caption)
        self.status_label = QLabel("就绪")
        self.status_label.setObjectName("StatLabel")
        self.status_label.setWordWrap(True)
        status_row.addWidget(self.status_label)

        self.hint = QLabel()
        self.hint.setObjectName("HintLabel")
        self.hint.setWordWrap(True)
        status_row.addWidget(self.hint)
        root.addLayout(status_row)

        root.addStretch(1)

        # 底部
        bottom = QHBoxLayout()
        self.folder_label = QLabel(self.tray_app.folder or "（下载器默认目录）")
        self.folder_label.setObjectName("HintLabel")
        self.folder_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        bottom.addWidget(self.folder_label, 1)

        hide_btn = QPushButton("收进托盘")
        hide_btn.clicked.connect(self.hide)
        bottom.addWidget(hide_btn)

        quit_btn = QPushButton("退出程序")
        quit_btn.clicked.connect(self.tray_app.quit)
        bottom.addWidget(quit_btn)
        root.addLayout(bottom)

        self._refresh_hint()

    def _refresh_hint(self) -> None:
        parts = []
        w = getattr(self.tray_app, "window", None)
        if w is not None and w is not self:
            parts.append("窗口已打开")
        runner = getattr(self.tray_app, "runner", None)
        if runner is not None and getattr(runner, "busy", False):
            parts.append("后台有任务在执行")
        self.hint.setText("　·　".join(parts) if parts else "")

    # ---------- 状态 ----------

    def set_status(self, text: str) -> None:
        self.status_label.setText(text)
        self._refresh_hint()

    # ---------- 动作 ----------

    def _on_parse_clicked(self) -> None:
        text = self.input.text().strip()
        if not text:
            self.set_status("请先粘贴一条分享链接")
            return
        from .extract import extract_from_text

        result = extract_from_text(text, source="window")
        if not result.ok:
            self.set_status(f"无法识别：{result.reason}")
            return
        for ref in result.items:
            self.tray_app._dispatch(ref)

    def _on_clipboard(self) -> None:
        from . import extract as ex

        result = ex.extract_from_clipboard()
        if not result.ok:
            self.set_status(f"剪贴板里没有可用链接：{result.reason}")
            return
        for ref in result.items:
            self.tray_app._dispatch(ref)

    def _on_image(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getOpenFileName(
            self, "选择含分享链接的图片", "",
            "图片 (*.png *.jpg *.jpeg *.webp *.bmp)",
        )
        if path:
            self.tray_app.handle_image(path)

    def _on_open_folder(self) -> None:
        self.tray_app._open_folder()

    # ---------- 关闭行为 ----------

    def closeEvent(self, event) -> None:  # noqa: N802
        """关闭窗口只收进托盘，程序继续在后台监听。"""
        event.ignore()
        self.hide()
        self.closed_to_tray.emit()
        try:
            self.tray_app.notify("仍在后台运行", "双击托盘图标可重新打开窗口")
        except Exception:
            pass
