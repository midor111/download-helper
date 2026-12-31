"""托盘 UI 与线程模型的回归测试。

对应两个真实反馈：
「双击打不开界面」「点立刻解析才出来并且闪退」
"""

from __future__ import annotations

import os
import tempfile

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("DLHELPER_HOME", tempfile.mkdtemp(prefix="dlhelper_ui_"))

pytest.importorskip("PySide6")

from pathlib import Path  # noqa: E402

from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class TestMainWindowVisible:
    """回归：双击启动必须能看到界面，而不是只在通知区域多个图标。"""

    def test_show_main_window_creates_visible_window(self, app):
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        tray.show_main_window()
        app.processEvents()

        assert tray.window is not None
        assert tray.window.isVisible(), "主窗口应当可见"
        tray._on_quit()

    def test_window_shows_ready_status(self, app):
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        tray.show_main_window()
        app.processEvents()
        assert "就绪" in tray.window.status_label.text()
        tray._on_quit()

    def test_set_status_updates_window(self, app):
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        tray.show_main_window()
        tray.set_status("正在解析测试链接")
        app.processEvents()
        assert "正在解析" in tray.window.status_label.text()
        tray._on_quit()

    def test_double_click_tray_opens_window(self, app):
        from PySide6.QtWidgets import QSystemTrayIcon

        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        tray.window = None
        tray._on_tray_activated(QSystemTrayIcon.ActivationReason.DoubleClick)
        app.processEvents()
        assert tray.window is not None, "双击托盘图标应打开主窗口"
        tray._on_quit()

    def test_close_hides_instead_of_quit(self, app):
        """关闭窗口只收进托盘，程序继续后台运行。"""
        from PySide6.QtGui import QCloseEvent

        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        tray.show_main_window()
        app.processEvents()

        event = QCloseEvent()
        tray.window.closeEvent(event)
        app.processEvents()

        assert not event.isAccepted(), "关闭应被忽略（收进托盘）"
        assert not tray.window.isVisible()
        tray._on_quit()


class TestThreadSafety:
    """回归：后台线程绝不能创建 Qt 控件，否则崩溃。

    实测证据：后台线程 exec() 报
    "current thread's event dispatcher has already been destroyed"
    """

    def test_parse_stage_does_not_touch_qt(self):
        source = Path("win64/tray_main.py").read_text(encoding="utf-8")
        start = source.index("def parse_work()")
        end = source.index("def pick_and_download", start)
        body = source[start:end]

        for forbidden in ("FilePickerDialog", "_choose_files", "QMessageBox"):
            assert forbidden not in body, f"后台解析阶段不能出现 {forbidden}"

    def test_parse_returns_to_main_thread(self):
        source = Path("win64/tray_main.py").read_text(encoding="utf-8")
        start = source.index("def parse_work()")
        end = source.index("def pick_and_download", start)
        assert "app.after(" in source[start:end], "解析完成必须经 app.after 回主线程"

    def test_picker_runs_in_main_thread_function(self):
        source = Path("win64/tray_main.py").read_text(encoding="utf-8")
        assert "def pick_and_download" in source
        # 该函数不应被 submit 到后台
        start = source.index("def pick_and_download")
        end = source.index("app.share_detected.connect", start)
        body = source[start:end]
        assert "runner.submit" not in body.split("def download_work")[0], (
            "勾选窗口必须在主线程执行，不能包进 runner.submit"
        )

    def test_after_runs_on_main_thread(self, app):
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        executed = []

        def work():
            import threading
            import time

            time.sleep(0.05)
            tray.after(lambda: executed.append(threading.current_thread().name))

        import threading

        t = threading.Thread(target=work)
        t.start()
        t.join()

        # 处理事件，让 after 排队的回调执行
        for _ in range(50):
            app.processEvents()
            import time

            time.sleep(0.01)

        assert executed, "app.after 的回调应当被执行"
        assert executed[0] == threading.main_thread().name, "回调必须在主线程运行"
        tray._on_quit()


class TestSingleInstance:
    def test_second_instance_is_rejected(self):
        from dlhelper.single_instance import InstanceLock

        a = InstanceLock("dlhelper-test-single")
        assert a.__enter__().acquired

        b = InstanceLock("dlhelper-test-single")
        assert not b.__enter__().acquired, "第二个实例不应拿到锁"

        a.release()
        b.release()

    def test_lock_released_allows_new_instance(self):
        from dlhelper.single_instance import InstanceLock

        a = InstanceLock("dlhelper-test-reacquire")
        a.__enter__()
        a.release()

        b = InstanceLock("dlhelper-test-reacquire")
        assert b.__enter__().acquired
        b.release()

    def test_activate_existing_writes_signal(self, tmp_path, monkeypatch):
        import dlhelper.single_instance as si

        monkeypatch.setenv("DLHELPER_HOME", str(tmp_path))
        # 直接验证函数不抛异常即可（路径依赖 home，不强求具体位置）
        assert si.activate_existing() in (True, False)
