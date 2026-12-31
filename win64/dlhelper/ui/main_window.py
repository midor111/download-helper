from __future__ import annotations
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget
from dlhelper.ui.app_icon import app_icon
from dlhelper.ui.theme import build_stylesheet, get_palette
class MainWindow(QWidget):
    closed_to_tray = Signal()
    def __init__(self, tray_app, dark: bool | None = None) -> None:
        super().__init__()
        self.tray_app = tray_app
        self.palette_ = get_palette(dark)
        self.setWindowTitle("Download Helper")
        self.resize(720, 380)
        self.setWindowIcon(app_icon())
        self.setStyleSheet(build_stylesheet(self.palette_))
        self._build_ui()
        self._hint_timer = QTimer(self)
        self._hint_timer.setInterval(500)
        self._hint_timer.timeout.connect(self._refresh_hint)
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)
        title = QLabel("Download Helper")
        title.setObjectName("TitleLabel")
        root.addWidget(title)
        subtitle = QLabel(
            "复制夸克 / 百度 / UC / 蓝奏云 / 蓝奏云优享 / 小飞机盘 分享链接即自动处理，也可以直接粘贴到下面"
        )
        subtitle.setObjectName("HintLabel")
        root.addWidget(subtitle)
        input_row = QHBoxLayout()
        input_row.setSpacing(10)
        self.input = QLineEdit()
        self.input.setPlaceholderText(
            "粘贴分享链接，例如 https://pan.quark.cn/s/xxxx、https://drive.uc.cn/s/xxxx、https://www.lanzou.com/xxxx"
        )
        self.input.returnPressed.connect(self._on_parse_clicked)
        input_row.addWidget(self.input, 1)
        self.parse_btn = QPushButton("解析")
        self.parse_btn.setObjectName("AccentButton")
        self.parse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.parse_btn.clicked.connect(self._on_parse_clicked)
        input_row.addWidget(self.parse_btn)
        root.addLayout(input_row)
        actions = QHBoxLayout()
        actions.setSpacing(10)
        for text, tip, slot in (
            ("从剪贴板解析", "读取剪贴板里的链接或截图", self._on_clipboard),
            ("从图片识别…", "选择一张含分享链接的图片", self._on_image),
            ("配置百度登录态…", "百度大文件需要 BDUSS / STOKEN；配一次即可", self._on_baidu_login),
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
        folder_row = QHBoxLayout()
        folder_row.setSpacing(10)
        folder_caption = QLabel("输出目录")
        folder_caption.setObjectName("CaptionLabel")
        folder_row.addWidget(folder_caption)
        self.folder_label = QLabel(self.tray_app.folder or "（下载器默认目录）")
        self.folder_label.setObjectName("HintLabel")
        self.folder_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        folder_row.addWidget(self.folder_label, 1)
        self.choose_folder_button = QPushButton("选择输出目录…")
        self.choose_folder_button.setToolTip("选择后续下载的输出目录")
        self.choose_folder_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.choose_folder_button.clicked.connect(self._on_choose_folder)
        folder_row.addWidget(self.choose_folder_button)
        root.addLayout(folder_row)
        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        self.baidu_state = QLabel()
        self.baidu_state.setObjectName("HintLabel")
        bottom.addWidget(self.baidu_state)
        bottom.addStretch(1)
        self._refresh_baidu_state()
        hide_btn = QPushButton("收进托盘")
        hide_btn.clicked.connect(self.hide)
        bottom.addWidget(hide_btn)
        quit_btn = QPushButton("退出程序")
        quit_btn.clicked.connect(self.tray_app.quit)
        bottom.addWidget(quit_btn)
        root.addLayout(bottom)
        self._refresh_hint()
    def _bind_runner(self) -> None:
        runner = getattr(self.tray_app, "runner", None)
        if runner is None or runner is getattr(self, "_bound_runner", None):
            return
        self._bound_runner = runner
        for name in ("started", "finished", "failed"):
            signal = getattr(runner, name, None)
            if signal is not None:
                try:
                    signal.connect(self._refresh_hint)
                except (RuntimeError, TypeError):
                    pass
    def _refresh_hint(self, *_ignored) -> None:
        self._bind_runner()
        parts = []
        w = getattr(self.tray_app, "window", None)
        if w is not None and w is not self:
            parts.append("窗口已打开")
        runner = getattr(self.tray_app, "runner", None)
        if runner is not None and getattr(runner, "busy", False):
            parts.append("后台有任务在执行")
        text = "　·　".join(parts)
        if self.hint.text() != text:
            self.hint.setText(text)
    def set_status(self, text: str) -> None:
        self.status_label.setText(text)
        self._refresh_hint()
    def _on_parse_clicked(self) -> None:
        text = self.input.text().strip()
        if not text:
            self.set_status("请先粘贴一条分享链接")
            return
        from dlhelper.extract import extract_from_text
        result = extract_from_text(text, source="window")
        if not result.ok:
            self.set_status(f"无法识别：{result.reason}")
            return
        for ref in result.items:
            self.tray_app._dispatch(ref, manual=True)
    def _on_clipboard(self) -> None:
        from dlhelper import extract as ex
        result = ex.extract_from_clipboard()
        if not result.ok:
            self.set_status(f"剪贴板里没有可用链接：{result.reason}")
            return
        for ref in result.items:
            self.tray_app._dispatch(ref, manual=True)
    def _on_image(self) -> None:
        from dlhelper.ui.picker import ImagePicker
        picker = getattr(self, "_image_picker", None)
        if picker is None:
            picker = ImagePicker(self)
            self._image_picker = picker
        picker.pick(self._on_image_picked)
    def _on_image_picked(self, path: str) -> None:
        if not path:
            self.set_status("已取消选择图片")
            return
        from pathlib import Path
        self.set_status(f"正在识别图片：{Path(path).name}")
        self.tray_app.handle_image(path)
    def _on_baidu_login(self) -> None:
        from dlhelper.ui.login_panel import open_login_panel
        panel = open_login_panel(self.tray_app, runner=getattr(self.tray_app, "runner", None), parent=self)
        if not getattr(panel, "_main_window_hooked", False):
            panel.status_changed.connect(self._refresh_baidu_state)
            panel._main_window_hooked = True
        self._refresh_baidu_state()
    def _refresh_baidu_state(self, *_ignored) -> None:
        from dlhelper.credential_store import has_baidu_login
        configured = has_baidu_login()
        text = "百度登录态：已配置" if configured else "百度登录态：未配置（大文件需要）"
        if self.baidu_state.text() != text:
            self.baidu_state.setText(text)
            color = self.palette_.success if configured else self.palette_.text_secondary
            self.baidu_state.setStyleSheet(f"color: {color};")
    def _on_open_folder(self) -> None:
        self.tray_app._open_folder()
    def _on_choose_folder(self) -> None:
        from dlhelper.ui.picker import DirectoryPicker
        picker = getattr(self, "_folder_picker", None)
        if picker is None:
            picker = DirectoryPicker(self)
            self._folder_picker = picker
        picker.pick(self.tray_app.folder or "", self._on_folder_picked)
    def _on_folder_picked(self, chosen: str) -> None:
        if not chosen:
            return
        self.tray_app.sync_folder(chosen)
        self.refresh_folder()
        self.set_status(f"输出目录已设为：{chosen}")
    def refresh_folder(self) -> None:
        self.folder_label.setText(self.tray_app.folder or "（下载器默认目录）")
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._refresh_hint()
        self._hint_timer.start()
    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._hint_timer.stop()
    def closeEvent(self, event) -> None:  # noqa: N802
        event.ignore()
        self.hide()
        self.closed_to_tray.emit()
        try:
            self.tray_app.notify("仍在后台运行", "双击托盘图标可重新打开窗口")
        except Exception:
            pass
