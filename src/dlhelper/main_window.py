"""主窗口：双击启动/双击托盘时看到的界面。

设计目标（对照用户反馈「双击打不开界面」）：
- 双击 exe 立刻能看到一个窗口，明确显示「已就绪」「正在解析」「正在下载」
- 窗口关闭时只收进托盘，不退出程序
- 窗口本身就是操作入口：粘贴链接、从剪贴板解析、从图片识别、打开下载目录
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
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
from .app_icon import app_icon


class MainWindow(QWidget):
    """托盘程序的主窗口。"""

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

        # 提示行反映的是 runner.busy，而任务结束不会主动通知界面。
        # 只靠 set_status 刷新会让「后台有任务在执行」一直挂着（实测复现），
        # 所以用一个低频定时器跟着真实状态走。
        # 定时器只在窗口可见时运行：托盘常驻时窗口是隐藏的，不必空转。
        self._hint_timer = QTimer(self)
        self._hint_timer.setInterval(500)
        self._hint_timer.timeout.connect(self._refresh_hint)

    # ---------- 界面 ----------

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        title = QLabel("Download Helper")
        title.setObjectName("TitleLabel")
        root.addWidget(title)

        # 文案必须与实际支持一致：这里写「夸克或百度」会让用户以为
        # 贴了蓝奏云 / UC 链接不会生效（而它其实会）。
        subtitle = QLabel(
            "复制夸克 / 百度 / UC / 蓝奏云 / 蓝奏云优享 / 小飞机盘 分享链接即自动处理，"
            "也可以直接粘贴到下面"
        )
        subtitle.setObjectName("HintLabel")
        root.addWidget(subtitle)

        # 输入行
        input_row = QHBoxLayout()
        input_row.setSpacing(10)
        self.input = QLineEdit()
        self.input.setPlaceholderText(
            "粘贴分享链接，例如 https://pan.quark.cn/s/xxxx、"
            "https://drive.uc.cn/s/xxxx、https://www.lanzou.com/xxxx"
        )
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

        # 输出目录：显示当前目录 + 直接选择（非模态）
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

        # 底部
        bottom = QHBoxLayout()
        bottom.setSpacing(10)

        # 登录态是否配了，一眼可见：不用点开面板才知道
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
        """订阅后台执行器的状态变化，让提示即时更新。

        只靠 _hint_timer 轮询也能收敛，但有 500ms 延迟；任务开始/结束时
        这两条信号能把提示立刻推到正确状态。接收者是本窗口（主线程 QObject），
        跨线程 emit 会自动排队，不需要额外处理。
        """
        runner = getattr(self.tray_app, "runner", None)
        if runner is None or runner is getattr(self, "_bound_runner", None):
            return
        self._bound_runner = runner
        for name in ("started", "finished", "failed"):
            signal = getattr(runner, name, None)
            if signal is None:
                continue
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
        # Qt 对相同文本不发 events，这里手动比对：任务结束后必须能把旧提示清掉，
        # 否则「后台有任务在执行」会一直留到下次 set_status 为止（实测卡死）。
        if self.hint.text() != text:
            self.hint.setText(text)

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
        # manual=True：用户点了按钮就是明确要重来，不能被 30 秒去重挡掉
        for ref in result.items:
            self.tray_app._dispatch(ref, manual=True)

    def _on_clipboard(self) -> None:
        from . import extract as ex

        result = ex.extract_from_clipboard()
        if not result.ok:
            self.set_status(f"剪贴板里没有可用链接：{result.reason}")
            return
        for ref in result.items:
            self.tray_app._dispatch(ref, manual=True)

    def _on_image(self) -> None:
        """选图识别。

        两个都不能省（都踩过）：
        - 不能弹模态框：项目规则禁止模态对话框，模态框还会把主窗口卡住，
          实测选完图后界面像死了一样。改用内存文件选择器 + 回调。
        - 必须先把状态写出去：「正在识别图片…」要立刻可见，
          识别本身在后台跑，结果再回主线程落状态区。
        """
        from .picker import ImagePicker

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
        """打开百度登录态配置面板。

        必须放在主窗口上，不能只在托盘右键菜单里：用户双击 exe 看到的就是
        这个窗口，托盘菜单要右键图标才出来，等于藏起来了
        （真实反馈：「我这个界面没有找到 login」）。
        """
        from .login_panel import open_login_panel

        panel = open_login_panel(
            self.tray_app, runner=getattr(self.tray_app, "runner", None), parent=self
        )
        # 面板改完登录态，主窗口这行提示要跟着变，不能等重启
        if not getattr(panel, "_main_window_hooked", False):
            panel.status_changed.connect(self._refresh_baidu_state)
            panel._main_window_hooked = True
        self._refresh_baidu_state()

    def _refresh_baidu_state(self, *_ignored) -> None:
        """登录态是否已配置：读真实环境变量，不猜。"""
        from .credential_store import has_baidu_login

        configured = has_baidu_login()
        text = "百度登录态：已配置" if configured else "百度登录态：未配置（大文件需要）"
        if self.baidu_state.text() != text:
            self.baidu_state.setText(text)
            color = self.palette_.success if configured else self.palette_.text_secondary
            self.baidu_state.setStyleSheet(f"color: {color};")

    def _on_open_folder(self) -> None:
        self.tray_app._open_folder()

    def _on_choose_folder(self) -> None:
        """打开非模态目录选择器；选完写回配置并立刻刷新界面。"""
        from .picker import DirectoryPicker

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

    # ---------- 显隐 ----------

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._refresh_hint()
        self._hint_timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._hint_timer.stop()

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