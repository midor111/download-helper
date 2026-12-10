"""百度登录态配置面板（非模态）。

为什么单独成模块：托盘菜单的「配置百度登录态」和 exe 的 --login 入口
必须是同一套界面与同一套写入逻辑，两处各写一份必然漂移
（credential_store 的模块注释也点了这条）。

为什么非模态（真实教训）：
- 项目规则禁止模态对话框：托盘程序常无人值守，模态会卡死整个进程。
- --login 原先用 QDialog.exec() + QMessageBox，验证期间窗口完全不动，
  用户看到的就是「点了没反应」。现在改成 show() + 就地提示标签。

线程约定：验证要联网（1~2 秒），必须走 TaskRunner 到后台，
结果经 Qt 信号回主线程再动控件；没有执行器时才同步执行（测试/脚本）。
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .theme import build_stylesheet, get_palette

# 验证任务在 TaskRunner 里的名字
VERIFY_TASK = "验证百度登录态"

HOWTO = (
    "大文件（>50MB）需要你的登录态。取法：浏览器登录 pan.baidu.com → "
    "F12 → Application → Cookies → https://pan.baidu.com，"
    "复制 BDUSS 与 STOKEN 两行的 Value（整段 Cookie 也可以直接粘）。"
)

# 提示配色跟着结果走，避免「看着像成功其实是失败」
_TONE_COLOR = {
    "ok": "success",
    "warn": "accent",
    "error": "danger",
    "busy": "accent",
    "muted": "text_secondary",
}


class BaiduLoginPanel(QWidget):
    """收 BDUSS / STOKEN → 验证 → 写入用户环境变量。

    status_changed 是给托盘用的：状态栏/托盘提示必须跟着真实结果走，
    不能只写面板里那行小字。
    """

    status_changed = Signal(str)
    closed = Signal()
    # 验证结果回主线程的通道。后台线程只 emit，绝不直接动控件。
    # 用 AutoConnection：主线程 emit（无执行器的同步路径）直接调用，
    # 跨线程 emit 自动排队到面板所在线程，正好是项目要求的那条路。
    _verified = Signal(bool, str)

    def __init__(self, *, runner=None, parent: QWidget | None = None, dark: bool | None = None) -> None:
        super().__init__(parent)
        self.runner = runner
        self.palette_ = get_palette(dark)
        self._busy = False
        # 点保存时归一化后的值：验证在后台跑，回来时输入框可能已被改过，
        # 写入必须用用户当时提交的那一份，不能读现在的控件
        self._last_input: tuple[str, str] = ("", "")

        self._verified.connect(self._finish_verify)

        self.setWindowTitle("配置百度登录态")
        self.setStyleSheet(build_stylesheet(self.palette_))
        self._build_ui()
        # 高度按内容算，不硬编码：写死 300 时布局会把输入框压扁，
        # 中文只剩上半截（截图核对时发现，用户看到的就是半截字）。
        self.resize(620, max(380, self.sizeHint().height()))

    # ---------- 界面 ----------

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 16)
        root.setSpacing(12)

        title = QLabel("配置百度登录态")
        title.setObjectName("TitleLabel")
        root.addWidget(title)

        hint = QLabel(HOWTO)
        hint.setObjectName("HintLabel")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self.bduss_edit = QLineEdit()
        self.bduss_edit.setPlaceholderText("粘贴 BDUSS（或整段 Cookie）")
        self.stoken_edit = QLineEdit()
        self.stoken_edit.setPlaceholderText("粘贴 STOKEN（或整段 Cookie）")
        # 输入框是这两行唯一的信息载体，被压扁就等于用户看不清自己粘了什么
        for edit in (self.bduss_edit, self.stoken_edit):
            edit.setMinimumHeight(34)
        root.addWidget(self._field("BDUSS", self.bduss_edit))
        root.addWidget(self._field("STOKEN", self.stoken_edit))

        self.state_label = QLabel()
        self.state_label.setObjectName("HintLabel")
        self.state_label.setWordWrap(True)
        root.addWidget(self.state_label)

        line = QFrame()
        line.setObjectName("Separator")
        line.setFixedHeight(1)
        root.addWidget(line)

        # 提示单独占一行，不和按钮同排：实测同排时 QHBoxLayout 按单行算高度，
        # 换行的第二行会被裁掉（成功态那句两行提示，第二行直接看不见）。
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setMinimumHeight(36)
        root.addWidget(self.message)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        actions.addStretch(1)

        self.clear_button = QPushButton("清除登录态")
        self.clear_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_button.clicked.connect(self._on_clear)
        actions.addWidget(self.clear_button)

        self.cancel_button = QPushButton("关闭")
        self.cancel_button.clicked.connect(self.hide)
        actions.addWidget(self.cancel_button)

        self.save_button = QPushButton("验证并保存")
        self.save_button.setObjectName("AccentButton")
        self.save_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self._on_save)
        actions.addWidget(self.save_button)
        root.addLayout(actions)

        root.addStretch(1)
        self.refresh_state()

    def _field(self, caption: str, edit: QLineEdit) -> QWidget:
        box = QWidget()
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(3)
        label = QLabel(caption)
        label.setObjectName("CaptionLabel")
        column.addWidget(label)
        column.addWidget(edit)
        return box

    # ---------- 状态 ----------

    def set_message(self, text: str, *, tone: str = "muted") -> None:
        """就地提示，绝不弹模态框。tone: ok / warn / error / busy / muted。"""
        color = getattr(self.palette_, _TONE_COLOR.get(tone, "text_secondary"))
        self.message.setText(f'<span style="color:{color}">{text}</span>')
        self.message.setTextFormat(Qt.TextFormat.RichText)

    def refresh_state(self) -> None:
        """登录态是否已配置：读真实环境变量，不猜。"""
        from .credential_store import has_baidu_login

        if has_baidu_login():
            self.state_label.setText("当前：已配置登录态")
        else:
            self.state_label.setText("当前：未配置（匿名也能解析小文件，大文件需要登录态）")

    def status_text(self) -> str:
        return self.message.text()

    def set_busy(self, busy: bool) -> None:
        """验证进行中：按钮禁用 + 文案说清楚在干什么，避免重复点击。"""
        self._busy = busy
        for widget in (self.save_button, self.clear_button, self.bduss_edit, self.stoken_edit):
            widget.setEnabled(not busy)
        self.save_button.setText("正在验证…" if busy else "验证并保存")

    def show_panel(self) -> None:
        """打开面板并聚焦第一个输入框。"""
        self.refresh_state()
        self.show()
        self.raise_()
        self.activateWindow()
        self.bduss_edit.setFocus()

    def closeEvent(self, event) -> None:  # noqa: N802
        """关面板只发信号，不退出进程。

        --login 靠这个信号结束事件循环（它没有托盘常驻兜底）；
        托盘模式下面板只是收起来，程序继续监听剪贴板。
        """
        super().closeEvent(event)
        self.closed.emit()

    # ---------- 动作 ----------

    def _on_save(self) -> None:
        if self._busy:
            return
        from .baidu import _normalize_bduss, _normalize_cookie_value

        bduss = _normalize_bduss(self.bduss_edit.text())
        stoken = _normalize_cookie_value(self.stoken_edit.text(), "STOKEN")
        if not bduss or not stoken:
            self.set_message("BDUSS 和 STOKEN 都要填，两个缺一个登录态就不完整。", tone="error")
            return

        self._last_input = (bduss, stoken)
        self.set_busy(True)
        self.set_message("正在验证登录态…（要联网，几秒）", tone="busy")
        self.status_changed.emit("正在验证百度登录态")

        def work() -> None:
            from .credential_store import verify_baidu_login

            verified, detail = verify_baidu_login(bduss, stoken)
            # 后台线程只算结果，控件一律回主线程再动
            self._deliver(verified, detail)

        runner = getattr(self, "runner", None)
        if runner is None:
            work()
            return
        runner.submit(VERIFY_TASK, work)

    def _deliver(self, verified: bool, detail: str) -> None:
        """把验证结果交回主线程（后台线程里只发信号，不碰控件）。"""
        self._verified.emit(verified, detail)

    def _finish_verify(self, verified: bool, detail: str) -> None:
        """主线程：写入并如实报告结果。

        验证没通过也写入（cookie 可能只是复制不全，用户想先存着），
        但必须说清「写进去了、能不能用不确定」——
        不能把失败写成成功（状态提示不能撒谎）。
        """
        from .credential_store import save_baidu_login

        saved, save_detail = save_baidu_login(*self._last_input)
        self.set_busy(False)
        self.refresh_state()

        if not saved:
            self.set_message(save_detail, tone="error")
            self.status_changed.emit("百度登录态写入失败")
            return

        if verified:
            self.set_message(f"已保存。{detail} 新开的程序会自动读到，开着的托盘要重启一次。", tone="ok")
            self.status_changed.emit("百度登录态已保存")
        else:
            self.set_message(
                f"已写入，但验证没通过：{detail} 大文件可能仍然用不了。",
                tone="warn",
            )
            self.status_changed.emit("百度登录态已写入，但验证未通过")

    def _on_clear(self) -> None:
        if self._busy:
            return
        from .credential_store import clear_baidu_login

        cleared, detail = clear_baidu_login()
        self.refresh_state()
        if cleared:
            self.set_message("已清除登录态，之后按匿名方式解析。", tone="ok")
            self.status_changed.emit("已清除百度登录态")
        else:
            self.set_message(detail, tone="error")
            self.status_changed.emit("清除百度登录态失败")


def attach_to_menu(menu: QMenu, tray) -> QAction:
    """把「配置百度登录态…」接到托盘菜单上。

    文案就是行为契约：点它要打开面板并真的保存，不是只打开文档。
    接线放在这里而不是 tray.py，是为了守住单文件 20KB 上限。
    """
    action = QAction("配置百度登录态…", menu)
    action.setToolTip("百度大文件需要 BDUSS / STOKEN；配一次即可")
    action.triggered.connect(tray.configure_baidu_login)
    menu.addAction(action)
    return action


def open_login_panel(tray, *, runner=None, parent: QWidget | None = None) -> BaiduLoginPanel:
    """打开面板。

    parent 只用于生命周期归属，不能真的当 Qt 父控件传进去：
    有了父控件它就是子控件，show() 不会产生独立窗口（实测：面板建了但看不见）。
    """
    """托盘菜单与 --login 共用的入口：一个常驻面板，重复点击只是唤到前台。"""
    panel = getattr(tray, "_login_panel", None)
    if panel is None:
        # 不传 parent：传了就是子控件，show() 出不来窗口
        panel = BaiduLoginPanel(runner=runner)
        panel.tray = tray
        tray._login_panel = panel
    elif runner is not None and getattr(panel, "runner", None) is None:
        panel.runner = runner
    # 状态要报到托盘提示区：窗口后面就是托盘常驻，用户看得见的是那里
    # --login 的最小 host 也有 set_status，所以这条连接两条入口都生效。
    # 没接上时面板自己的提示标签仍然是权威的，不会静默吞掉结果。
    if hasattr(tray, "set_status"):
        try:
            panel.status_changed.connect(tray.set_status)
        except (RuntimeError, TypeError):
            pass
    panel.show_panel()
    return panel
