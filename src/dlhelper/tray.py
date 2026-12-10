"""托盘常驻主程序：复制链接即自动开始下载。

工作方式：
1. 常驻系统托盘，监听剪贴板变化（只在内容变化时处理，避免重复触发）。
2. 拿到链接后：解析 → 勾选 → 推送下载器 → 气泡通知。
3. 拖图：把图片拖到托盘图标上，走 OCR 提取链接。
4. 托盘菜单：立即粘贴解析 / 打开输出目录 / 查看队列 / 退出。

设计约束（都来自实测教训）：
- 绝不使用模态对话框：托盘程序常无人值守，模态会卡死整个进程。
- 剪贴板监听要节流：某些应用会高频改写剪贴板。
- 同一链接短时间内不重复处理：避免复制一次触发多次下载。
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QMenu,
    QSystemTrayIcon,
    QWidget,
)

from . import extract as ex
from .extract import ShareRef
from .models import human_size
from .picker import load_last_folder, save_last_folder

# 剪贴板轮询间隔：太快浪费 CPU，太慢手感差
CLIPBOARD_INTERVAL_MS = 900
# 同一链接的最小处理间隔（秒）
DEDUPE_SECONDS = 30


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
    triangle = [
        (cx - 13, size * 0.46),
        (cx + 13, size * 0.46),
        (cx, size * 0.66),
    ]
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPolygonF

    painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in triangle]))

    # 底部横线（托盘/下载托盘）
    painter.drawRect(14, int(size * 0.72), int(size - 28), 6)
    painter.end()
    return QIcon(pixmap)


class DropTrayIcon(QSystemTrayIcon):
    """托盘图标：在支持的平台上额外提供一个可接收拖放的隐藏窗口。

    QSystemTrayIcon 本身不支持拖放（没有 setAcceptDrops），
    所以真正的落点是它内部持有的一个 1x1 透明窗口。
    Windows 的通知区域本来也很少把拖放事件传给托盘图标，
    因此这只是「尽力而为」的入口；菜单里的「从图片文件识别…」始终可用。
    """

    files_dropped = Signal(list)

    def __init__(self, icon: QIcon, parent: QObject | None = None) -> None:
        super().__init__(icon, parent)
        self._drop_target = _DropTarget(self)

    def drop_files(self, paths: list) -> None:
        """供拖放窗口或其他入口调用。"""
        if paths:
            self.files_dropped.emit(paths)


class _DropTarget(QWidget):
    """1x1 的透明窗口，只用来接收拖放。"""

    def __init__(self, owner: "DropTrayIcon") -> None:
        super().__init__(None)
        self._owner = owner
        self.setAcceptDrops(True)
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(1, 1)
        # 不主动显示，仅作为落点存在

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self._owner.drop_files(paths)
            event.acceptProposedAction()


class TrayApp(QObject):
    """托盘应用。业务动作通过信号回到主线程，保证线程安全。"""

    share_detected = Signal(object)     # ShareRef
    status_changed = Signal(str)
    _call_requested = Signal()          # 后台线程请求在主线程执行回调

    def __init__(self, *, auto_clipboard: bool = True, folder: str = "") -> None:
        super().__init__()
        self.auto_clipboard = auto_clipboard
        # 用户在勾选窗口里改过的目录要能延续到下一次，
        # 否则「记住输出目录」只是单次生效的假功能。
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

        # 剪贴板监听
        self.timer = QTimer(self)
        self.timer.setInterval(CLIPBOARD_INTERVAL_MS)
        self.timer.timeout.connect(self._poll_clipboard)
        if auto_clipboard:
            self.timer.start()

        # 记住当前剪贴板，避免启动时把旧内容当新输入
        self._last_text = self._clipboard_text()

        # 重复双击 exe 时，新实例会写一个信号文件；这里定期检查并唤起窗口
        self._activate_timer = QTimer(self)
        self._activate_timer.setInterval(800)
        self._activate_timer.timeout.connect(self._check_activate_signal)
        self._activate_timer.start()

        # 后台执行器由外部注入（tray_main 会设置）；退出时要确保被关闭，
        # 否则非守护线程会让进程挂住不退。
        self.runner = None
        self.app.aboutToQuit.connect(self._on_quit)

    # ---------- 菜单 ----------

    def _build_menu(self) -> None:
        menu = QMenu()

        act_paste = QAction("立即解析剪贴板", menu)
        act_paste.triggered.connect(lambda: self.handle_clipboard(manual=True))
        menu.addAction(act_paste)

        act_image = QAction("从图片文件识别…", menu)
        act_image.triggered.connect(self._pick_image)
        menu.addAction(act_image)

        menu.addSeparator()

        # 登录态那一项拆到 login_panel（单文件 20KB 上限），文案与行为在那边
        from .login_panel import attach_to_menu

        attach_to_menu(menu, self)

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
        """托盘菜单：打开百度登录态配置面板。

        与 exe 的 --login 共用同一个面板（login_panel.py）。
        菜单接线与实现都在那边，这里只留一个稳定入口。
        """
        from .login_panel import open_login_panel

        open_login_panel(self, runner=getattr(self, "runner", None))

    def _on_tray_activated(self, reason) -> None:
        """双击托盘图标 → 打开主窗口。"""
        try:
            if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
                self.show_main_window()
        except Exception:
            pass

    # ---------- 通知 ----------

    def notify(self, title: str, message: str) -> None:
        """气泡通知。失败不影响主流程。"""
        try:
            self.tray.showMessage(title, message, self.icon, 4000)
        except Exception:
            pass

    # ---------- 剪贴板 ----------

    def _clipboard_text(self) -> str:
        from PySide6.QtGui import QGuiApplication

        clipboard = QGuiApplication.clipboard()
        if clipboard is None:
            return ""
        try:
            return clipboard.text() or ""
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

        result = ex.extract_from_clipboard()
        if not result.ok:
            self.notify("没有可用链接", result.reason)
            return
        for ref in result.items:
            self._dispatch(ref)

    def handle_text(self, text: str) -> None:
        result = ex.extract_from_text(text, source="clipboard")
        if not result.ok:
            return
        for ref in result.items:
            self._dispatch(ref)

    # ---------- 分派 ----------

    def _dispatch(self, ref: ShareRef) -> None:
        key = f"{ref.key}:{ref.password}"
        now = time.time()
        last = self._recent.get(key, 0.0)
        if now - last < DEDUPE_SECONDS:
            return
        self._recent[key] = now

        # 清理过老的记录
        for k in [k for k, t in self._recent.items() if now - t > DEDUPE_SECONDS * 4]:
            self._recent.pop(k, None)

        self.notify("发现分享", str(ref))
        self.share_detected.emit(ref)

    # ---------- 图片 ----------

    def _pick_image(self) -> None:
        """托盘菜单里的选图。非模态，且识别在后台跑。"""
        from .picker import ImagePicker

        picker = getattr(self, "_image_picker", None)
        if picker is None:
            picker = ImagePicker(None)
            self._image_picker = picker
        picker.pick(lambda path: self.handle_image(path) if path else None)

    def _on_files_dropped(self, paths: list) -> None:
        """处理拖到托盘上的文件：图片走 OCR，文本文件读内容找链接，链接文件直接当链接。"""
        for raw in paths:
            path = Path(str(raw))
            if not path.exists():
                continue
            suffix = path.suffix.lower()
            if suffix in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
                self.handle_image(str(path))
                continue
            if suffix in {".txt", ".md", ".url", ".html", ".htm", ""}:
                try:
                    text = path.read_text(encoding="utf-8", errors="ignore")
                except OSError as exc:
                    self.notify("读取失败", f"{path.name}: {exc}")
                    continue
                result = ex.extract_from_text(text, source="drag")
                if result.ok:
                    for ref in result.items:
                        self._dispatch(ref)
                else:
                    self.set_status(f"没有找到链接：{result.reason}")
                    self.notify("没有找到链接", f"{path.name}：{result.reason}")
                continue
            self.set_status(f"不支持的文件：{path.name}（支持图片与文本）")
            self.notify("不支持的文件", f"{path.name}（支持图片与文本）")

    def handle_image(self, path: str) -> None:
        """识别图片里的分享链接。

        必须立刻给反馈、并且把识别放进后台（真实事故 2026-12-10）：
        OCR 首次加载引擎要 1~2 秒，主线程里同步跑这段时间界面完全不动，
        用户看到的「点了没反应」就是这么来的。识别结果再回主线程分派。
        """
        name = Path(path).name
        self.set_status(f"正在识别图片：{name}")
        self.notify("正在识别图片…", name)

        def work() -> None:
            result = ex.extract_from_image(path)
            self.after(lambda: self._finish_image(path, result))

        runner = getattr(self, "runner", None)
        if runner is None:
            # 没有后台执行器（测试/纯脚本）时退化成同步，行为不变
            work()
            return
        runner.submit(f"识别图片 {name}", work)

    def _finish_image(self, path: str, result) -> None:
        """主线程：把识别结果报到界面并分派。"""
        name = Path(path).name
        if not result.ok:
            self.set_status(f"图片识别失败：{result.reason}")
            self.notify("识别失败", result.reason)
            return
        self.set_status(f"已从图片识别到 {len(result.items)} 个链接")
        for ref in result.items:
            self._dispatch(ref)

    # ---------- 其他 ----------

    def _on_quit(self) -> None:
        """退出清理：停定时器、关线程池、关窗口，避免进程残留。"""
        try:
            self.timer.stop()
        except Exception:
            pass
        try:
            self._activate_timer.stop()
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
        for recent in (self._recent,):
            recent.clear()

    def _check_activate_signal(self) -> None:
        """另一个实例请求唤起窗口时，把主窗口显示到前台。"""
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
        """把回调排到主线程执行。

        后台线程绝不能直接碰 Qt 控件，必须经这里转一次。

        实现说明（踩过的坑）：不能用 QMetaObject.invokeMethod + Q_ARG(object, func)
        —— Qt 元系统没有 "object" 这个 QMetaType，会抛
        "Unable to find a QMetaType for object"，回调静默丢失。
        改用信号 + 队列：self._call_requested 是 Qt 信号，
        跨线程发射时自动排队到接收者所在线程（主线程）执行。
        """
        if self._is_main_thread():
            try:
                func()
            except Exception:
                pass
            return

        # 暂存回调，发射信号；真正执行在 _run_queued_call（主线程）
        self._pending_calls.append(func)
        try:
            self._call_requested.emit()
        except RuntimeError:
            # 对象已销毁
            self._pending_calls.clear()

    @Slot()
    def _run_queued_call(self) -> None:
        """在主线程里消费挂起的回调。"""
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
        """更新状态（托盘提示 + 主窗口）。"""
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
        """显示主窗口（首次启动、双击托盘、重复启动都会调）。"""
        from .main_window import MainWindow

        if getattr(self, "window", None) is None:
            self.window = MainWindow(self)
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def sync_folder(self, folder: str) -> None:
        """勾选窗口可能改了输出目录，这里同步回托盘并持久化。"""
        if folder and folder != self.folder:
            self.folder = folder
            save_last_folder(folder)

    def _open_folder(self) -> None:
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl

        from .ghd import download_folder

        target = self.folder or download_folder() or str(Path.home() / "Downloads")
        QDesktopServices.openUrl(QUrl.fromLocalFile(target))

    def quit(self) -> None:
        """有序退出：先清理再结束事件循环。"""
        self._on_quit()
        self.tray.hide()
        self.app.quit()

    def run(self) -> int:
        self.notify("Download Helper 已启动", "复制夸克或百度分享链接即可自动处理")
        return self.app.exec()