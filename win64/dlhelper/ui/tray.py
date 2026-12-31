from __future__ import annotations
import sys
import time
from pathlib import Path
from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget
from dlhelper.infra.config import load_last_folder, save_last_folder
from dlhelper.ui.app_icon import _asset_dir, app_icon, make_icon  # noqa: F401
CLIPBOARD_INTERVAL_MS = 900
DEDUPE_SECONDS = 30
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
_TEXT_SUFFIXES = {".txt", ".md", ".url", ".html", ".htm", ""}
class DropTrayIcon(QSystemTrayIcon):
    files_dropped = Signal(list)
    def __init__(self, icon: QIcon, parent: QObject | None = None) -> None:
        super().__init__(icon, parent)
        self._drop_target = _DropTarget(self)
    def drop_files(self, paths: list) -> None:
        if paths:
            self.files_dropped.emit(paths)
class _DropTarget(QWidget):
    def __init__(self, owner: DropTrayIcon) -> None:
        super().__init__(None)
        self._owner = owner
        self.setAcceptDrops(True)
        self.setWindowFlags(
            Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(1, 1)
    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
    dragMoveEvent = dragEnterEvent
    def dropEvent(self, event) -> None:  # noqa: N802
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self._owner.drop_files(paths)
            event.acceptProposedAction()
class TrayApp(QObject):
    share_detected = Signal(object)
    status_changed = Signal(str)
    _call_requested = Signal()
    def __init__(self, *, auto_clipboard: bool = True, folder: str = "") -> None:
        super().__init__()
        self.auto_clipboard = auto_clipboard
        self.folder = load_last_folder() or folder
        self._last_text = ""
        self._recent: dict[str, float] = {}
        self._pending_calls: list = []
        self.app = QApplication.instance() or QApplication(sys.argv)
        self.app.setQuitOnLastWindowClosed(False)
        self._call_requested.connect(self._run_queued_call, Qt.ConnectionType.QueuedConnection)
        self.icon = app_icon()
        self.tray = DropTrayIcon(self.icon, self)
        self.tray.setToolTip("Download Helper — 复制夸克/百度链接即可")
        self.tray.files_dropped.connect(self._on_files_dropped)
        self._build_menu()
        self.tray.show()
        self.timer = QTimer(self)
        self.timer.setInterval(CLIPBOARD_INTERVAL_MS)
        self.timer.timeout.connect(self._poll_clipboard)
        if auto_clipboard:
            self.timer.start()
        self._last_text = self._clipboard_text()
        self._activate_timer = QTimer(self)
        self._activate_timer.setInterval(800)
        self._activate_timer.timeout.connect(self._check_activate_signal)
        self._activate_timer.start()
        self.runner = None
        self.app.aboutToQuit.connect(self._on_quit)
    def _build_menu(self) -> None:
        menu = QMenu()
        act_paste = QAction("立即解析剪贴板", menu)
        act_paste.triggered.connect(lambda: self.handle_clipboard(manual=True))
        menu.addAction(act_paste)
        act_image = QAction("从图片文件识别…", menu)
        act_image.triggered.connect(self._pick_image)
        menu.addAction(act_image)
        menu.addSeparator()
        act_login = QAction("配置百度登录态…", menu)
        act_login.setToolTip("百度大文件需要 BDUSS / STOKEN；配一次即可")
        act_login.triggered.connect(self.configure_baidu_login)
        menu.addAction(act_login)
        act_folder = QAction("打开输出目录", menu)
        act_folder.triggered.connect(self._open_folder)
        menu.addAction(act_folder)
        act_toggle = QAction("暂停剪贴板监听", menu)
        act_toggle.setCheckable(True)
        def toggle(checked: bool) -> None:
            if checked:
                self.timer.stop()
                act_toggle.setText("恢复剪贴板监听")
                self.notify("已暂停", "不会自动处理剪贴板内容")
            else:
                self.timer.start()
                act_toggle.setText("暂停剪贴板监听")
                self.notify("已恢复", "复制链接即自动处理")
        act_toggle.toggled.connect(toggle)
        menu.addAction(act_toggle)
        menu.addSeparator()
        act_quit = QAction("退出", menu)
        act_quit.triggered.connect(self.quit)
        menu.addAction(act_quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.menu = menu
    def configure_baidu_login(self) -> None:
        from dlhelper.ui.login_panel import open_login_panel
        open_login_panel(self, runner=getattr(self, "runner", None))
    def _on_tray_activated(self, reason) -> None:
        try:
            if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
                self.show_main_window()
        except Exception:
            pass
    def notify(self, title: str, message: str) -> None:
        try:
            self.tray.showMessage(title, message, self.icon, 4000)
        except Exception:
            pass
    def _clipboard_text(self) -> str:
        from PySide6.QtGui import QGuiApplication
        try:
            clipboard = QGuiApplication.clipboard()
            return (clipboard.text() or "") if clipboard is not None else ""
        except Exception:
            return ""
    def _poll_clipboard(self) -> None:
        text = self._clipboard_text()
        if not text or text == self._last_text:
            return
        self._last_text = text
        self.handle_text(text)
    def handle_clipboard(self, *, manual: bool = False) -> None:
        self._last_text = self._clipboard_text()
        if not manual:
            self.handle_text(self._last_text)
            return
        from dlhelper import extract as ex
        result = ex.extract_from_clipboard()
        if not result.ok:
            self.notify("没有可用链接", result.reason)
            return
        for ref in result.items:
            self._dispatch(ref, manual=True)
    def handle_text(self, text: str, *, manual: bool = False) -> None:
        from dlhelper import extract as ex
        result = ex.extract_from_text(text, source="clipboard")
        if not result.ok:
            return
        for ref in result.items:
            self._dispatch(ref, manual=manual)
    def _dispatch(self, ref, *, manual: bool = False) -> None:
        key = f"{ref.key}:{ref.password}"
        now = time.time()
        last = self._recent.get(key, 0.0)
        if not manual and now - last < DEDUPE_SECONDS:
            return
        self._recent[key] = now
        for k, t in list(self._recent.items()):
            if now - t > DEDUPE_SECONDS * 4:
                self._recent.pop(k, None)
        self.notify("发现分享", str(ref))
        self.share_detected.emit(ref)
    def forget(self, ref) -> None:
        self._recent.pop(f"{ref.key}:{ref.password}", None)
    def _pick_image(self) -> None:
        from dlhelper.ui.picker import ImagePicker
        picker = getattr(self, "_image_picker", None)
        if picker is None:
            picker = ImagePicker(None)
            self._image_picker = picker
        picker.pick(lambda path: self.handle_image(path) if path else None)
    def _on_files_dropped(self, paths: list) -> None:
        from dlhelper import extract as ex
        for raw in paths:
            path = Path(str(raw))
            if not path.exists():
                continue
            suffix = path.suffix.lower()
            if suffix in _IMAGE_SUFFIXES:
                self.handle_image(str(path))
                continue
            if suffix in _TEXT_SUFFIXES:
                try:
                    text = path.read_text(encoding="utf-8", errors="ignore")
                except OSError as exc:
                    self.notify("读取失败", f"{path.name}: {exc}")
                    continue
                result = ex.extract_from_text(text, source="drag")
                if result.ok:
                    for ref in result.items:
                        self._dispatch(ref, manual=True)
                else:
                    self.set_status(f"没有找到链接：{result.reason}")
                    self.notify("没有找到链接", f"{path.name}：{result.reason}")
                continue
            self.set_status(f"不支持的文件：{path.name}（支持图片与文本）")
            self.notify("不支持的文件", f"{path.name}（支持图片与文本）")
    def handle_image(self, path: str) -> None:
        name = Path(path).name
        self.set_status(f"正在识别图片：{name}")
        self.notify("正在识别图片…", name)
        def work() -> None:
            from dlhelper import extract as ex
            result = ex.extract_from_image(path)
            self.after(lambda: self._finish_image(path, result))
        runner = getattr(self, "runner", None)
        if runner is None:
            work()
            return
        runner.submit(f"识别图片 {name}", work)
    def _finish_image(self, path: str, result) -> None:
        if not result.ok:
            self.set_status(f"图片识别失败：{result.reason}")
            self.notify("识别失败", result.reason)
            return
        self.set_status(f"已从图片识别到 {len(result.items)} 个链接")
        for ref in result.items:
            self._dispatch(ref, manual=True)
    def _on_quit(self) -> None:
        for timer in (getattr(self, "timer", None), getattr(self, "_activate_timer", None)):
            if timer is not None:
                try:
                    timer.stop()
                except Exception:
                    pass
        window = getattr(self, "window", None)
        if window is not None:
            try:
                window.hide()
            except Exception:
                pass
        runner = getattr(self, "runner", None)
        if runner is not None:
            try:
                runner.shutdown(wait=False)
            except Exception:
                pass
        self._recent.clear()
    def _check_activate_signal(self) -> None:
        try:
            marker = Path.home() / ".dlhelper" / "activate.signal"
            if not marker.exists():
                return
            marker.unlink()
            self.show_main_window()
            self.notify("已唤起", "程序已在运行")
        except OSError:
            pass
    def after(self, func) -> None:
        if self._is_main_thread():
            try:
                func()
            except Exception:
                pass
            return
        self._pending_calls.append(func)
        try:
            self._call_requested.emit()
        except RuntimeError:
            self._pending_calls.clear()
    @Slot()
    def _run_queued_call(self) -> None:
        pending, self._pending_calls = self._pending_calls, []
        for func in pending:
            try:
                func()
            except Exception:
                pass
    @staticmethod
    def _is_main_thread() -> bool:
        import threading
        return threading.current_thread() is threading.main_thread()
    def set_status(self, text: str) -> None:
        self.status_changed.emit(text)
        try:
            self.tray.setToolTip(f"Download Helper — {text}")
        except Exception:
            pass
        window = getattr(self, "window", None)
        if window is not None:
            try:
                window.set_status(text)
            except Exception:
                pass
    def show_main_window(self) -> None:
        from dlhelper.ui.main_window import MainWindow
        if getattr(self, "window", None) is None:
            self.window = MainWindow(self)
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()
    def sync_folder(self, folder: str) -> None:
        if folder and folder != self.folder:
            self.folder = folder
            save_last_folder(folder)
            window = getattr(self, "window", None)
            if window is not None:
                refresh = getattr(window, "refresh_folder", None)
                if refresh is not None:
                    self.after(refresh)
    def _open_folder(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from dlhelper.adapters.download.ghd import download_folder
        target = self.folder or download_folder() or str(Path.home() / "Downloads")
        QDesktopServices.openUrl(QUrl.fromLocalFile(target))
    def quit(self) -> None:
        self._on_quit()
        self.tray.hide()
        self.app.quit()
    def run(self) -> int:
        self.notify(
            "Download Helper 已启动",
            "复制夸克 / 百度 / UC / 蓝奏云 / 优享 / 小飞机盘 分享链接即可自动处理",
        )
        return self.app.exec()
