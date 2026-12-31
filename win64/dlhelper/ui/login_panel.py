from __future__ import annotations
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QVBoxLayout, QWidget,
)
from dlhelper.ui.theme import build_stylesheet, get_palette
VERIFY_TASK = "验证百度登录态"
HOWTO = (
    "大文件（>50MB）需要你的登录态。取法：浏览器登录 pan.baidu.com → "
    "F12 → Application → Cookies → https://pan.baidu.com，"
    "复制 BDUSS 与 STOKEN 两行的 Value（整段 Cookie 也可以直接粘）。"
)
_TONE_COLOR = {
    "ok": "success", "warn": "accent", "error": "danger",
    "busy": "accent", "muted": "text_secondary",
}
class BaiduLoginPanel(QWidget):
    status_changed = Signal(str)
    closed = Signal()
    _verified = Signal(bool, str)
    def __init__(self, *, runner=None, parent: QWidget | None = None, dark: bool | None = None) -> None:
        super().__init__(parent)
        self.runner = runner
        self.palette_ = get_palette(dark)
        self._busy = False
        self._last_input: tuple[str, str] = ("", "")
        self._verified.connect(self._finish_verify)
        self.setWindowTitle("配置百度登录态")
        self.setStyleSheet(build_stylesheet(self.palette_))
        self._build_ui()
        self.resize(620, max(380, self.sizeHint().height()))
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
    def set_message(self, text: str, *, tone: str = "muted") -> None:
        color = getattr(self.palette_, _TONE_COLOR.get(tone, "text_secondary"))
        self.message.setText(f'<span style="color:{color}">{text}</span>')
        self.message.setTextFormat(Qt.TextFormat.RichText)
    def refresh_state(self) -> None:
        from dlhelper.credential_store import has_baidu_login
        if has_baidu_login():
            self.state_label.setText("当前：已配置登录态")
        else:
            self.state_label.setText("当前：未配置（匿名也能解析小文件，大文件需要登录态）")
    def status_text(self) -> str:
        return self.message.text()
    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        for widget in (self.save_button, self.clear_button, self.bduss_edit, self.stoken_edit):
            widget.setEnabled(not busy)
        self.save_button.setText("正在验证…" if busy else "验证并保存")
    def show_panel(self) -> None:
        self.refresh_state()
        self.show()
        self.raise_()
        self.activateWindow()
        self.bduss_edit.setFocus()
    def closeEvent(self, event) -> None:  # noqa: N802
        super().closeEvent(event)
        self.closed.emit()
    def _on_save(self) -> None:
        if self._busy:
            return
        from dlhelper.baidu import _normalize_bduss, _normalize_cookie_value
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
            from dlhelper.credential_store import verify_baidu_login
            verified, detail = verify_baidu_login(bduss, stoken)
            self._deliver(verified, detail)
        runner = getattr(self, "runner", None)
        if runner is None:
            work()
            return
        runner.submit(VERIFY_TASK, work)
    def _deliver(self, verified: bool, detail: str) -> None:
        self._verified.emit(verified, detail)
    def _finish_verify(self, verified: bool, detail: str) -> None:
        from dlhelper.credential_store import save_baidu_login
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
            self.set_message(f"已写入，但验证没通过：{detail} 大文件可能仍然用不了。", tone="warn")
            self.status_changed.emit("百度登录态已写入，但验证未通过")
    def _on_clear(self) -> None:
        if self._busy:
            return
        from dlhelper.credential_store import clear_baidu_login
        cleared, detail = clear_baidu_login()
        self.refresh_state()
        if cleared:
            self.set_message("已清除登录态，之后按匿名方式解析。", tone="ok")
            self.status_changed.emit("已清除百度登录态")
        else:
            self.set_message(detail, tone="error")
            self.status_changed.emit("清除百度登录态失败")
def attach_to_menu(menu: QMenu, tray) -> QAction:
    action = QAction("配置百度登录态…", menu)
    action.setToolTip("百度大文件需要 BDUSS / STOKEN；配一次即可")
    action.triggered.connect(tray.configure_baidu_login)
    menu.addAction(action)
    return action
def open_login_panel(tray, *, runner=None, parent: QWidget | None = None) -> BaiduLoginPanel:
    panel = getattr(tray, "_login_panel", None)
    if panel is None:
        panel = BaiduLoginPanel(runner=runner)
        panel.tray = tray
        tray._login_panel = panel
    elif runner is not None and getattr(panel, "runner", None) is None:
        panel.runner = runner
    if hasattr(tray, "set_status"):
        try:
            panel.status_changed.connect(tray.set_status)
        except (RuntimeError, TypeError):
            pass
    panel.show_panel()
    return panel
